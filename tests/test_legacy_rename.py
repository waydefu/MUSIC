"""改名（AURORA → Novahusk）時，舊使用者的東西不能不見。"""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

import aurora.core.legacy as legacy
import aurora.core.paths as paths
from aurora.core.config import Config, load_config, save_config

# ------------------------------------------------------------------ 使用者資料


@pytest.fixture
def roots(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> tuple[Path, Path]:
    monkeypatch.setattr(paths, "_user_data_root", lambda: tmp_path)
    return tmp_path / "Aurora", tmp_path / "Novahusk"


def _write_old_config(directory: Path) -> None:
    config = Config(playlist=["D:/音樂/一.flac"], library_folders=["D:/音樂"], volume=0.3)
    assert save_config(config, directory / "config.json")


def test_old_playlist_and_settings_are_adopted(roots: tuple[Path, Path]) -> None:
    old, new = roots
    _write_old_config(old)
    config = legacy.load_startup_config()
    assert config.playlist == ["D:/音樂/一.flac"]
    assert config.library_folders == ["D:/音樂"]
    assert config.volume == pytest.approx(0.3)
    # 立刻落地，而且舊的原封不動，退回舊版仍然能用。
    assert load_config(new / "config.json").playlist == config.playlist
    assert (old / "config.json").is_file()


def test_existing_new_config_always_wins(roots: tuple[Path, Path]) -> None:
    old, new = roots
    _write_old_config(old)
    save_config(Config(playlist=["new.flac"]), new / "config.json")
    assert legacy.load_startup_config().playlist == ["new.flac"]


def test_failed_first_save_is_retried_next_launch(
    roots: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    old, new = roots
    _write_old_config(old)
    with monkeypatch.context() as patch:
        patch.setattr(legacy, "save_config", lambda _config: False)
        assert legacy.load_startup_config().playlist
    assert not (new / "config.json").exists()
    assert legacy.load_startup_config().playlist
    assert (new / "config.json").is_file()


@pytest.mark.parametrize(
    "content",
    [b"{", b"[]", b"\xff\xfe", json.dumps({"playlist": ["x"], "theme": "dark"}).encode()],
)
def test_other_programs_named_aurora_are_left_alone(
    roots: tuple[Path, Path], content: bytes
) -> None:
    old, new = roots
    old.mkdir()
    (old / "config.json").write_bytes(content)
    (old / "hrtf.npz").write_bytes(b"someone else's")
    assert legacy.load_startup_config() == Config()
    assert not new.exists()


def test_imported_hrtf_profiles_are_copied_but_never_overwritten(
    roots: tuple[Path, Path],
) -> None:
    old, new = roots
    _write_old_config(old)
    (old / "hrtf").mkdir()
    (old / "hrtf.npz").write_bytes(b"single")
    (old / "hrtf" / "ku100.npz").write_bytes(b"old")
    (old / "hrtf" / "mine.npz").write_bytes(b"mine")
    (new / "hrtf").mkdir(parents=True)
    (new / "hrtf" / "ku100.npz").write_bytes(b"new")
    legacy.load_startup_config()
    assert (new / "hrtf.npz").read_bytes() == b"single"
    assert (new / "hrtf" / "ku100.npz").read_bytes() == b"new"
    assert (new / "hrtf" / "mine.npz").read_bytes() == b"mine"
    assert not list(new.rglob(".hrtf-*"))


# ------------------------------------------------------------------ 檔案關聯


class _Key:
    def __init__(self, path: str) -> None:
        self.path = path

    def __enter__(self) -> _Key:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def Close(self) -> None:
        return None


class FakeRegistry(ModuleType):
    """只有這個模組用得到的 winreg 子集。不分大小寫；刪有子鍵的鍵會失敗。"""

    HKEY_CURRENT_USER = 0
    KEY_SET_VALUE = 0
    REG_SZ = 1
    REG_NONE = 0

    def __init__(self) -> None:
        super().__init__("winreg")
        self.keys: dict[str, dict[str, object]] = {}

    def CreateKey(self, _root: int, path: str) -> _Key:
        parts = path.lower().split("\\")
        for end in range(1, len(parts) + 1):
            self.keys.setdefault("\\".join(parts[:end]), {})
        return _Key(path.lower())

    def OpenKey(self, _root: int, path: str, *_: int) -> _Key:
        if path.lower() not in self.keys:
            raise FileNotFoundError(path)
        return _Key(path.lower())

    def SetValueEx(self, key: _Key, name: str | None, *rest: object) -> None:
        self.keys[key.path][(name or "").lower()] = rest[-1]

    def QueryValueEx(self, key: _Key, name: str) -> tuple[object, int]:
        if name.lower() not in self.keys[key.path]:
            raise FileNotFoundError(name)
        return self.keys[key.path][name.lower()], 1

    def QueryValue(self, root: int, path: str) -> object:
        return self.keys[self.OpenKey(root, path).path].get("", "")

    def DeleteValue(self, key: _Key, name: str) -> None:
        if self.keys[key.path].pop(name.lower(), None) is None:
            raise FileNotFoundError(name)

    def _children(self, path: str) -> list[str]:
        prefix = path + "\\"
        return sorted(
            key[len(prefix):] for key in self.keys
            if key.startswith(prefix) and "\\" not in key[len(prefix):]
        )

    def EnumKey(self, key: _Key, index: int) -> str:
        children = self._children(key.path)
        if index >= len(children):
            raise OSError
        return children[index]

    def DeleteKey(self, _root: int, path: str) -> None:
        if path.lower() not in self.keys:
            raise FileNotFoundError(path)
        if self._children(path.lower()):
            raise PermissionError(path)
        del self.keys[path.lower()]


OLD_EXE = r"C:\Programs\AURORA\AURORA.exe"
NEW_EXE = r"C:\Programs\Novahusk\Novahusk.exe"
OLD_PROG = r"Software\Classes\AURORA.AudioFile"
OLD_APPLICATION = r"Software\Classes\Applications\AURORA.exe"


@pytest.fixture
def registry(monkeypatch: pytest.MonkeyPatch):
    fake = FakeRegistry()
    monkeypatch.setitem(sys.modules, "winreg", fake)
    monkeypatch.delitem(sys.modules, "aurora.platform_win.fileassoc", raising=False)
    package = importlib.import_module("aurora.platform_win")
    monkeypatch.setattr(package, "fileassoc", None, raising=False)
    module = importlib.import_module("aurora.platform_win.fileassoc")
    monkeypatch.setattr(module, "executable_path", lambda: NEW_EXE)
    monkeypatch.setattr(module, "is_frozen", lambda: True)
    monkeypatch.setattr(module, "_notify_shell", lambda: None)
    yield fake, module
    sys.modules.pop("aurora.platform_win.fileassoc", None)


def _command(fake: FakeRegistry, key: str) -> object:
    return fake.QueryValue(0, rf"{key}\shell\open\command")


def _old_registration(module: ModuleType) -> None:
    module._set(rf"{OLD_PROG}\shell\open\command", None, f'"{OLD_EXE}" "%1"')
    module._set(r"Software\Classes\.mp3\OpenWithProgids", "AURORA.AudioFile", "")
    module._set(r"Software\Classes\.mp3\OpenWithProgids", "VLC.mp3", "")
    module._set(r"Software\AURORA\Capabilities", "ApplicationName", "AURORA")
    module._set(r"Software\RegisteredApplications", "AURORA", r"Software\AURORA\Capabilities")


def _set_user_choice(module: ModuleType, prog_id: str) -> None:
    module._set(rf"{module._FILE_EXTS}\.flac\UserChoice", "ProgId", prog_id)


def test_register_then_unregister_leaves_nothing(registry) -> None:
    fake, module = registry
    assert module.register_file_types()
    assert module.is_registered()
    assert _command(fake, rf"Software\Classes\{module.PROG_ID}") == f'"{NEW_EXE}" "%1"'
    assert module.unregister_file_types()
    assert not module.is_registered()
    assert not [key for key in fake.keys if "novahusk" in key]
    assert not any("novahusk" in name for values in fake.keys.values() for name in values)


def test_old_default_player_choice_keeps_working(registry) -> None:
    """UserChoice 改不動，所以它指向的舊項目必須改成開新的執行檔。"""
    fake, module = registry
    _old_registration(module)
    module._set(rf"{OLD_APPLICATION}\shell\open\command", None, f'"{OLD_EXE}" "%1"')
    _set_user_choice(module, "AURORA.AudioFile")
    assert module.register_file_types()
    assert _command(fake, OLD_PROG) == f'"{NEW_EXE}" "%1"'
    assert _command(fake, OLD_APPLICATION) == f'"{NEW_EXE}" "%1"'
    # 「開啟方式」清單不能新舊各出現一次，別人的項目則不能動。
    names = fake.keys[r"software\classes\.mp3\openwithprogids"]
    assert "aurora.audiofile" not in names
    assert {"vlc.mp3", "novahusk.audiofile"} <= names.keys()
    assert "aurora" not in fake.keys[r"software\registeredapplications"]

    assert module.unregister_file_types()
    assert not [key for key in fake.keys if "aurora." in key]
    # 使用者的選擇還在，所以重新註冊時要把它指名的項目建回來。
    assert module.register_file_types()
    assert _command(fake, OLD_PROG) == f'"{NEW_EXE}" "%1"'


def test_old_version_still_on_disk_keeps_its_associations(
    registry, monkeypatch: pytest.MonkeyPatch
) -> None:
    """只是試用新版，或舊版是免安裝的另一份：註冊再取消，舊版要完好如初。"""
    fake, module = registry
    _old_registration(module)
    before = {key: dict(values) for key, values in fake.keys.items() if "aurora" in key}
    monkeypatch.setattr(module.os.path, "exists", lambda path: path == OLD_EXE.lower())
    assert module.register_file_types()
    assert module.unregister_file_types()
    assert {key: values for key, values in fake.keys.items() if "aurora" in key} == before
    assert "aurora.audiofile" in fake.keys[r"software\classes\.mp3\openwithprogids"]


def test_hand_picked_old_executable_is_adopted_without_the_old_prog_id(registry) -> None:
    fake, module = registry
    module._set(rf"{OLD_APPLICATION}\shell\open\command", None, f'"{OLD_EXE}" "%1"')
    assert module.register_file_types()
    assert _command(fake, OLD_APPLICATION) == f'"{NEW_EXE}" "%1"'
    assert OLD_PROG.lower() not in fake.keys


def test_unrelated_program_called_aurora_is_untouched(registry) -> None:
    fake, module = registry
    foreign = '"C:\\Other\\AURORA.exe" "%1"'
    _old_registration(module)
    module._set(rf"{OLD_APPLICATION}\shell\open\command", None, foreign)
    module._set(r"Software\RegisteredApplications", "AURORA", r"Software\OtherVendor\Caps")
    assert module.register_file_types()
    assert module.unregister_file_types()
    assert _command(fake, OLD_APPLICATION) == foreign
    assert fake.keys[r"software\registeredapplications"]["aurora"] == r"Software\OtherVendor\Caps"
    assert r"software\aurora\capabilities" in fake.keys


def test_unregister_keeps_an_old_version_that_is_still_installed(registry) -> None:
    fake, module = registry
    _old_registration(module)
    assert module.unregister_file_types()
    assert _command(fake, OLD_PROG) == f'"{OLD_EXE}" "%1"'
