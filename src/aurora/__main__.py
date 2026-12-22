"""Novahusk 的 Qt 應用程式進入點。"""

from __future__ import annotations

import argparse
import contextlib
import sys
from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import QPoint, QRect, Qt, QUrl
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow
from PySide6.QtQuickControls2 import QQuickStyle

from aurora import APP_DISPLAY_NAME, APP_NAME
from aurora.bridge.motion import MotionController
from aurora.bridge.player import PlayerController
from aurora.core.config import Config, load_config
from aurora.core.constants import AUDIO_EXTENSIONS
from aurora.core.legacy import load_startup_config
from aurora.core.paths import data_file, qml_root
from aurora.library.scanner import iter_audio_files
from aurora.platform import adapter


def _configure_engine(
    engine: QQmlApplicationEngine,
    player: PlayerController,
    motion: MotionController,
) -> None:
    engine.addImportPath(str(qml_root()))
    context = engine.rootContext()
    context.setContextProperty("player", player)
    context.setContextProperty("motion", motion)
    engine.load(QUrl.fromLocalFile(str(qml_root() / "Main.qml")))


#: 與 Main.qml 的 minimumWidth / minimumHeight 保持一致。
_MIN_WIDTH = 880
_MIN_HEIGHT = 560


def _fit_geometry(rect: QRect, available: QRect, min_width: int, min_height: int) -> QRect:
    """最小尺寸不能比工作區大，負螢幕座標仍是合法的位置。"""
    width = min(available.width(), max(min_width, rect.width()))
    height = min(available.height(), max(min_height, rect.height()))
    x = min(max(rect.x(), available.left()), available.right() - width + 1)
    y = min(max(rect.y(), available.top()), available.bottom() - height + 1)
    return QRect(x, y, width, height)


def _restore_window_geometry(config: Config, engine: QQmlApplicationEngine) -> None:
    """還原常態視窗；迷你模式只有呈現尺寸不同，不覆蓋常態位置及大小。"""
    if not engine.rootObjects():
        return
    window = engine.rootObjects()[0]
    if not isinstance(window, QQuickWindow):
        return
    geometry = config.window
    screen = None
    if geometry.is_placed:
        screen = QGuiApplication.screenAt(QPoint(geometry.x + 60, geometry.y + 20))
    screen = screen or QGuiApplication.primaryScreen()
    if screen is None:
        return
    available = screen.availableGeometry()
    # 使用同一個工作區來夾限，不能把 virtual desktop 當單一螢幕。
    window.setScreen(screen)
    window.setProperty("workAreaWidth", available.width())
    window.setProperty("workAreaHeight", available.height())
    normal = _fit_geometry(
        QRect(
            geometry.x if geometry.is_placed else window.x(),
            geometry.y if geometry.is_placed else window.y(),
            geometry.width,
            geometry.height,
        ),
        available,
        _MIN_WIDTH,
        _MIN_HEIGHT,
    )
    window.setProperty("normalX", normal.x())
    window.setProperty("normalY", normal.y())
    window.setProperty("normalWidth", normal.width())
    window.setProperty("normalHeight", normal.height())
    target = normal
    if bool(window.property("miniMode")):
        target = _fit_geometry(
            QRect(normal.x(), normal.y(), 540, 180), available, 360, 150
        )
    window.setGeometry(target)

    def refresh_work_area() -> None:
        current = window.screen()
        if current is None:
            return
        area = current.availableGeometry()
        window.setProperty("workAreaWidth", area.width())
        window.setProperty("workAreaHeight", area.height())
        window.setProperty("workAreaX", area.x())
        window.setProperty("workAreaY", area.y())
        if not bool(window.property("fullScreen")):
            mini = bool(window.property("miniMode"))
            fitted = _fit_geometry(
                window.geometry(), area, 360 if mini else _MIN_WIDTH,
                150 if mini else _MIN_HEIGHT,
            )
            if fitted != window.geometry():
                window.setGeometry(fitted)

    # 只監視當前/已知螢幕；離開全螢幕前的常態尺寸另存於 QML。
    # 每次螢幕變更時重新連接當前工作區訊號，避免舊螢幕改變位置時誤夾限。
    current_screen = screen
    current_screen.availableGeometryChanged.connect(refresh_work_area)

    def screen_changed(new_screen: object) -> None:
        nonlocal current_screen
        with contextlib.suppress(RuntimeError, TypeError):
            current_screen.availableGeometryChanged.disconnect(refresh_work_area)
        replacement = window.screen()
        if replacement is not None:
            current_screen = replacement
            current_screen.availableGeometryChanged.connect(refresh_work_area)
            refresh_work_area()

    window.screenChanged.connect(screen_changed)
    refresh_work_area()


def _save_window_geometry(config: Config, engine: QQmlApplicationEngine) -> None:
    if not engine.rootObjects():
        return
    window = engine.rootObjects()[0]
    temporary = bool(window.property("miniMode")) or bool(window.property("fullScreen"))
    # 迷你/全螢幕關閉時也保存進入前修改過的常態視窗。
    prefix = "normal" if temporary else ""
    keys = ("X", "Y", "Width", "Height") if prefix else ("x", "y", "width", "height")
    x, y, width, height = (int(window.property(prefix + key)) for key in keys)
    config.window.x = x
    config.window.y = y
    config.window.width = width
    config.window.height = height
    config.window.placed = True


def _openable_paths(candidates: Sequence[str]) -> list[str]:
    """篩出真的能播的檔案，資料夾則展開。

    檔案關聯把路徑當命令列參數丟進來，內容完全不可信 —— 可能是已被刪除的
    捷徑目標、也可能是使用者手滑選到的文字檔。過濾掉之後至少不會開起來就當掉。
    """
    resolved: list[str] = []
    for candidate in candidates:
        path = Path(candidate)
        if path.is_dir():
            resolved.extend(str(found) for found in iter_audio_files([str(path)]))
        elif path.is_file() and path.suffix.lower() in AUDIO_EXTENSIONS:
            resolved.append(str(path))
    return resolved


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=APP_DISPLAY_NAME)
    parser.add_argument(
        "--validate-qml",
        action="store_true",
        help="只載入並驗證 QML，不開啟音訊裝置。",
    )
    parser.add_argument(
        "--register-file-types",
        action="store_true",
        help=f"把 {APP_NAME} 註冊為音訊檔的開啟方式，然後結束。",
    )
    parser.add_argument(
        "--unregister-file-types",
        action="store_true",
        help="移除檔案關聯，然後結束。解除安裝時使用。",
    )
    parser.add_argument(
        "files",
        nargs="*",
        help="要播放的音訊檔或資料夾。檔案關聯與「開啟方式」會用到。",
    )
    options = parser.parse_args(argv)

    # 這兩個是安裝／解除安裝腳本用的，不需要建立視窗，做完就結束。
    if options.register_file_types:
        return 0 if adapter().register_file_types() else 1
    if options.unregister_file_types:
        return 0 if adapter().unregister_file_types() else 1

    # Qt Quick Controls 在 Windows 上預設走原生樣式，而原生樣式**不允許**
    # 覆寫 background / handle 之類的內部項目 —— 自訂寫了也會被靜靜忽略，
    # 只在主控台留下一行 "The current style does not support customization"。
    # Basic 樣式沒有這個限制，是自繪介面的正確選擇。必須在載入 QML 前設定。
    QQuickStyle.setStyle("Basic")

    app = QGuiApplication(sys.argv[:1])
    app.setWindowIcon(QIcon(str(data_file("aurora-icon.png"))))
    # 驗證模式不接手舊設定：那會在建置機器上寫進使用者的資料夾。
    config = load_config() if options.validate_qml else load_startup_config()
    engine = QQmlApplicationEngine()
    # Context properties must have explicit C++ ownership.  Leaving these
    # QObjects parentless lets QML/PySide ownership heuristics differ between
    # platforms; macOS offscreen validation has observed "motion" becoming
    # null while bindings are evaluated.
    player = PlayerController(config, engine)
    motion = MotionController(config, engine)
    qml_warnings: list[object] = []
    engine.warnings.connect(qml_warnings.extend)
    _configure_engine(engine, player, motion)

    if not engine.rootObjects():
        for warning in qml_warnings:
            print(warning, file=sys.stderr)
        return 1
    if options.validate_qml:
        app.processEvents()
        # QQmlApplicationEngine.warnings 也會收到載入後才發生的 binding /
        # JavaScript 錯誤。以前只在 rootObjects() 為空時檢查，結果 TypeError
        # 明明出現在 CI log，命令仍 exit 0。驗證模式的契約改成：任何 QML
        # warning 都是失敗；平台/字型等非 QML 訊息不在這個 signal 裡。
        if qml_warnings:
            for warning in qml_warnings:
                print(warning, file=sys.stderr)
            return 1
        # 印出實際選到的 platform adapter。這一行是給打包驗證用的：
        # adapter() 在找不到平台實作時會**安靜地**退回 NullAdapter，
        # 播放器照樣啟動、QML 照樣載入、exit code 照樣是 0 —— 只有音質
        # 面板變成一片「未知」。tools/build_exe.py 會比對這行輸出，
        # 否則 hiddenimports 漏掉 aurora.platform.windows 這種事
        # 在打包驗證裡完全看不出來。
        print(f"platform adapter: {adapter().name}")
        return 0

    _restore_window_geometry(config, engine)
    window = engine.rootObjects()[0]
    if isinstance(window, QQuickWindow):
        motion.bind_window(window, lambda: bool(player.playing))
        # frameSwapped 在 threaded render loop 可能由算繪執行緒發射。
        # 只在 GUI thread 更新 Qt property，不從 render thread 呼叫控制器。
        window.frameSwapped.connect(motion.note_frame, Qt.ConnectionType.QueuedConnection)
    player.start(_openable_paths(options.files))

    def shutdown() -> None:
        _save_window_geometry(config, engine)
        player.shutdown()

    app.aboutToQuit.connect(shutdown)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
