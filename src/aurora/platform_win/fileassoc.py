"""把 Novahusk 註冊成音訊檔的開啟方式。

全部寫在 ``HKEY_CURRENT_USER`` 底下 —— 只影響目前這個使用者，不需要
系統管理員權限，解除註冊也是刪掉自己建的那幾個鍵而已。

註冊的內容分三層：

``HKCU\\Software\\Classes\\Novahusk.AudioFile``
    ProgID 本體：顯示名稱、圖示、以及 ``shell\\open\\command``。
``HKCU\\Software\\Classes\\.mp3\\OpenWithProgids``
    讓 Novahusk 出現在檔案總管的「開啟方式」清單裡。這是**加入**而不是
    搶佔 —— 其他播放器原本的關聯不會被動到。
``HKCU\\Software\\Novahusk\\Capabilities`` + ``RegisteredApplications``
    讓 Novahusk 出現在 Windows 的「預設應用程式」設定頁面。

關於「設為預設」：Windows 10 之後**不允許**程式自行把自己設成預設處理常式，
那是刻意的防呆設計，任何宣稱做得到的方法都是在鑽漏洞而且會被系統重設。
所以這裡只做到「隨時可以用 Novahusk 開啟」，要不要當預設由使用者在
Windows 設定裡自己決定，:func:`open_default_apps_settings` 會幫他開到那一頁。

**改名前的項目（AURORA）**：使用者可能已經把舊名稱設成預設播放器，而那個
選擇（``UserChoice``）有雜湊保護，程式改不動。所以註冊時不刪舊的 ProgID，
而是讓它改指向新的執行檔 —— 雙擊音樂檔照樣會開，不必重選一次。
**舊執行檔還在就不接手**：有人只是試用新版，或舊版是免安裝的另一份，搶走之後
再取消註冊就還不回去了。安裝腳本移除舊版之後會再註冊一次，接手發生在那時。
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import winreg
from contextlib import suppress
from pathlib import Path

from aurora import APP_DISPLAY_NAME, APP_NAME
from aurora.core.constants import AUDIO_EXTENSIONS
from aurora.core.paths import is_frozen

#: ProgID。加上廠商前綴避免與其他程式相撞。
PROG_ID = f"{APP_NAME}.AudioFile"
_APP_KEY = rf"Software\{APP_NAME}"
_CAPABILITIES_KEY = rf"{_APP_KEY}\Capabilities"
_REGISTERED_APPS = r"Software\RegisteredApplications"
_CLASSES = r"Software\Classes"

# 改名前寫過的名稱。
_LEGACY_NAME = "AURORA"
_LEGACY_PROG_ID = "AURORA.AudioFile"
_LEGACY_EXE = "AURORA.exe"
#: 舊版安裝腳本固定裝在這裡（比對用，小寫）。
_LEGACY_INSTALL = r"\programs\aurora\aurora.exe"
_FILE_EXTS = r"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts"
_LEGACY_CAPABILITIES_KEY = r"Software\AURORA\Capabilities"


def executable_path() -> str:
    """要寫進註冊表的執行檔路徑。

    打包後 ``sys.executable`` 就是 Novahusk.exe；開發模式下它是 python.exe，
    這時要連同 ``-m aurora`` 一起寫進命令列，否則關聯會叫起一個空的直譯器。
    """
    return str(Path(sys.executable).resolve())


def _open_command() -> str:
    executable = executable_path()
    if is_frozen():
        return f'"{executable}" "%1"'
    return f'"{executable}" -m aurora "%1"'


def _set(key_path: str, name: str | None, value: str) -> None:
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
        winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)


def repair_open_with_entry() -> bool:
    """修正檔案總管自動建立的 ``Applications\\Novahusk.exe`` 項目。

    使用者第一次用「開啟方式」手動挑選執行檔時，檔案總管會自己建一個
    ``HKCU\\Software\\Classes\\Applications\\<檔名>`` 項目，並把 ``UserChoice``
    指向它。那個項目記的是**當時挑選的絕對路徑**。

    問題在於 ``UserChoice`` 受雜湊保護，程式改不動；一旦執行檔被搬移或重新
    安裝到別的位置，這個項目就指向不存在的檔案，雙擊音樂檔會失敗或跳出
    選取視窗，而且使用者完全看不出原因。

    我們不能改 ``UserChoice``，但可以把它指向的那個項目的命令列修正過來 ——
    效果一樣，而且不必請使用者重新挑一次。順便補上 FriendlyAppName，
    否則清單裡只會顯示冷冰冰的「Novahusk.exe」。
    """
    if not _repoint_application(Path(executable_path()).name):
        return False
    _notify_shell()
    return True


def _repoint_application(name: str) -> bool:
    """讓 ``Applications\\<name>`` 改用目前這個執行檔。項目不存在就不建立。"""
    key_path = rf"{_CLASSES}\Applications\{name}"
    if not _key_exists(key_path):
        return False  # 使用者從沒手動挑過，沒有需要修的東西

    try:
        _set(rf"{key_path}\shell\open\command", None, _open_command())
        _set(key_path, "FriendlyAppName", APP_DISPLAY_NAME)
        _set(rf"{key_path}\SupportedTypes", ".mp3", "")
        for extension in sorted(AUDIO_EXTENSIONS):
            _set(rf"{key_path}\SupportedTypes", extension, "")
    except OSError:
        return False
    return True


def _adopt_legacy_entries() -> None:
    """接手改名前的註冊：保留使用者的預設選擇，收掉會重複出現的清單項目。

    只碰認得出是自己的：舊 ProgID、使用者的預設選擇仍指名它，或舊安裝路徑
    底下的 AURORA.exe。AURORA 這個名字很多程式在用，不能看到同名的鍵就當成
    自己的。盡力而為：失敗只是舊項目留著，不影響新註冊，所以不回報成錯誤。
    """
    legacy = rf"{_CLASSES}\{_LEGACY_PROG_ID}"
    old_command = _command_of(legacy)
    legacy_application = rf"{_CLASSES}\Applications\{_LEGACY_EXE}"
    application = _command_of(legacy_application)
    if _is_abandoned(application) and (
        application == old_command or _LEGACY_INSTALL in application
    ):
        _repoint_application(_LEGACY_EXE)

    if _key_exists(legacy):
        if not _is_abandoned(old_command):
            return
    elif not _legacy_is_user_choice():
        return
    with suppress(OSError):
        _set(legacy, None, f"{APP_DISPLAY_NAME} 音訊檔")
        _set(rf"{legacy}\DefaultIcon", None, f"{executable_path()},0")
        _set(rf"{legacy}\shell\open\command", None, _open_command())
        _set(rf"{legacy}\shell\open", "FriendlyAppName", APP_DISPLAY_NAME)
    with suppress(OSError):
        for extension in sorted(AUDIO_EXTENSIONS):
            _delete_value(rf"{_CLASSES}\{extension}\OpenWithProgids", _LEGACY_PROG_ID)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _REGISTERED_APPS) as key:
            pointer, _ = winreg.QueryValueEx(key, _LEGACY_NAME)
        if pointer == _LEGACY_CAPABILITIES_KEY:
            _delete_value(_REGISTERED_APPS, _LEGACY_NAME)
            _delete_tree(_LEGACY_CAPABILITIES_KEY)


def _is_abandoned(command: str) -> bool:
    """命令指向的執行檔已經不在了，或早就是目前這個執行檔。"""
    if executable_path().lower() in command:
        return True
    match = re.match(r'"([^"]+)"', command)
    return match is not None and not os.path.exists(match.group(1))


def _legacy_is_user_choice() -> bool:
    """有沒有任何音訊格式的預設程式仍指名舊 ProgID（唯讀查詢）。

    取消註冊會把接手過的 ProgID 刪掉，但使用者的選擇還在；重新註冊時
    要靠它知道該把 ProgID 建回來。
    """
    for extension in AUDIO_EXTENSIONS:
        with suppress(OSError), winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, rf"{_FILE_EXTS}\{extension}\UserChoice"
        ) as key:
            if winreg.QueryValueEx(key, "ProgId")[0] == _LEGACY_PROG_ID:
                return True
    return False


def _remove_legacy_entries() -> None:
    """移除已經接手過的舊項目。指向別的執行檔的（例如舊版還裝著）不動。"""
    for key_path in (
        rf"{_CLASSES}\{_LEGACY_PROG_ID}",
        rf"{_CLASSES}\Applications\{_LEGACY_EXE}",
    ):
        if _command_is_ours(key_path):
            _delete_tree(key_path)


def register_file_types() -> bool:
    """建立 ProgID 與副檔名關聯。回傳是否全部成功。

    只做「可以用 Novahusk 開啟」，不搶其他程式的既有關聯。
    """
    executable = executable_path()
    icon = f"{executable},0"

    try:
        # ProgID 本體
        _set(rf"{_CLASSES}\{PROG_ID}", None, f"{APP_DISPLAY_NAME} 音訊檔")
        _set(rf"{_CLASSES}\{PROG_ID}\DefaultIcon", None, icon)
        _set(rf"{_CLASSES}\{PROG_ID}\shell\open\command", None, _open_command())
        # 讓「開啟方式」選單顯示得體的名稱
        _set(rf"{_CLASSES}\{PROG_ID}\shell\open", "FriendlyAppName", APP_DISPLAY_NAME)

        # 每個副檔名掛上 OpenWithProgids —— 這是「加入選項」而非「奪取關聯」
        for extension in sorted(AUDIO_EXTENSIONS):
            with winreg.CreateKey(
                winreg.HKEY_CURRENT_USER, rf"{_CLASSES}\{extension}\OpenWithProgids"
            ) as key:
                winreg.SetValueEx(key, PROG_ID, 0, winreg.REG_NONE, b"")

        # 讓 Novahusk 出現在 Windows 的「預設應用程式」頁面
        _set(_CAPABILITIES_KEY, "ApplicationName", APP_DISPLAY_NAME)
        _set(
            _CAPABILITIES_KEY,
            "ApplicationDescription",
            "本機音樂播放器，支援 MP3、FLAC、WAV、OGG，並顯示實際輸出音質。",
        )
        _set(_CAPABILITIES_KEY, "ApplicationIcon", icon)
        for extension in sorted(AUDIO_EXTENSIONS):
            _set(rf"{_CAPABILITIES_KEY}\FileAssociations", extension, PROG_ID)

        _set(_REGISTERED_APPS, APP_NAME, _CAPABILITIES_KEY)
    except OSError:
        return False

    # 使用者可能早就手動挑過執行檔，而那個項目記的是舊路徑。
    # 重新註冊時順手修好，否則新舊兩個項目會同時出現在「開啟方式」清單裡，
    # 其中一個還是死的。
    repair_open_with_entry()
    _adopt_legacy_entries()

    _notify_shell()
    return True


def unregister_file_types() -> bool:
    """移除所有註冊過的鍵。留下乾淨的系統。"""
    try:
        for extension in sorted(AUDIO_EXTENSIONS):
            _delete_value(rf"{_CLASSES}\{extension}\OpenWithProgids", PROG_ID)
        _delete_value(_REGISTERED_APPS, APP_NAME)
        _delete_tree(rf"{_CLASSES}\{PROG_ID}")
        _delete_tree(_APP_KEY)
        _remove_legacy_entries()
    except OSError:
        return False
    _notify_shell()
    return True


def is_registered() -> bool:
    # 執行檔搬過家的話要視為未註冊，否則關聯會指向不存在的路徑
    return _command_is_ours(rf"{_CLASSES}\{PROG_ID}")


def _command_is_ours(key_path: str) -> bool:
    """這個項目的開啟命令是不是目前這個執行檔。"""
    return executable_path().lower() in _command_of(key_path)


def _command_of(key_path: str) -> str:
    """項目的開啟命令，轉成小寫方便比對；讀不到就是空字串。"""
    try:
        # QueryValue（不帶 Ex）讀的就是預設值，不必傳 None 當名稱
        command = winreg.QueryValue(
            winreg.HKEY_CURRENT_USER, rf"{key_path}\shell\open\command"
        )
    except OSError:
        return ""
    return str(command).lower()


def open_default_apps_settings() -> bool:
    """開啟 Windows 的「預設應用程式」設定頁。

    Windows 10 之後只有使用者能指定預設處理常式，程式不行。
    我們能做的就是把他直接帶到那一頁。
    """
    try:
        subprocess.Popen(["cmd", "/c", "start", "", "ms-settings:defaultapps"], shell=False)
    except OSError:
        return False
    return True


# ---------------------------------------------------------------- 內部


def _key_exists(key_path: str) -> bool:
    try:
        winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path).Close()
    except OSError:
        return False
    return True


def _delete_value(key_path: str, name: str) -> None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, name)
    except FileNotFoundError:
        pass


def _delete_tree(key_path: str) -> None:
    """遞迴刪除。winreg.DeleteKey 不會刪有子鍵的鍵，得自己走一遍。"""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            children = []
            index = 0
            while True:
                try:
                    children.append(winreg.EnumKey(key, index))
                except OSError:
                    break
                index += 1
    except FileNotFoundError:
        return

    for child in children:
        _delete_tree(rf"{key_path}\{child}")
    with suppress(FileNotFoundError):
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key_path)


def _notify_shell() -> None:
    """通知檔案總管關聯變了，否則要重開機才會生效。"""
    try:
        import ctypes

        # SHCNE_ASSOCCHANGED = 0x08000000, SHCNF_IDLIST = 0x0000
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0x0000, None, None)
    except (OSError, AttributeError):
        pass
