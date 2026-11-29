"""檔案身份與完整 metadata 的持久化快取。

快取 miss 只能使載入較慢，不得讓錯歌、錯路徑或壞資料進入播放清單。
檔案路徑的大小寫與 Unicode 表示屬於檔案系統語意，不能無條件 lower/NFC。
"""

from __future__ import annotations

import contextlib
import json
import math
import os
import stat
import tempfile
from dataclasses import asdict, fields, replace
from pathlib import Path
from typing import Any

from aurora.core.constants import MAX_LIBRARY_CACHE_BYTES
from aurora.core.models import AudioFormat, Track
from aurora.core.paths import library_file

# v3 採完整 path case、ns mtime、檔案系統身份及嚴格 runtime schema。
_SCHEMA_VERSION = 3
_TRACK_FIELDS = frozenset(field.name for field in fields(Track))
_FORMAT_FIELDS = frozenset(field.name for field in fields(AudioFormat))


def _path_identity(path: Path) -> str:
    return os.path.normpath(os.path.abspath(path))


def _cache_key(
    path: Path,
    mtime: float,
    size: int,
    *,
    mtime_ns: int | None = None,
    file_dev: int = 0,
    file_ino: int = 0,
) -> str:
    # 舊測試／呼叫者可傳 float；實際讀取與 metadata 使用 stat.st_mtime_ns。
    stamp = round(mtime * 1_000_000_000) if mtime_ns is None else mtime_ns
    return f"{_path_identity(path)}|{stamp}|{size}|{file_dev}|{file_ino}"


def _valid_int(value: object, *, minimum: int = 0) -> bool:
    return type(value) is int and value >= minimum


def _valid_float(value: object, *, minimum: float = 0.0) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value >= minimum
    )


def _track_to_dict(track: Track) -> dict[str, Any]:
    return asdict(track)


def _track_from_dict(raw: dict[str, Any]) -> Track | None:
    """只接收 runtime 可安全使用的值物件；annotation 不具執行期防護。"""
    try:
        if not set(raw) <= _TRACK_FIELDS:
            return None
        if not isinstance(raw.get("path"), str) or not raw["path"]:
            return None
        if not isinstance(raw.get("title"), str):
            return None
        for name in ("artist", "album", "codec", "year"):
            if not isinstance(raw.get(name, ""), str):
                return None
        if not isinstance(raw.get("lossless", False), bool):
            return None
        if not _valid_float(raw.get("duration_sec", 0.0)):
            return None
        if not _valid_float(raw.get("mtime", 0.0)):
            return None
        for name in ("size", "mtime_ns", "file_dev", "file_ino"):
            if not _valid_int(raw.get(name, 0)):
                return None
        for name in ("bitrate_kbps", "track_no"):
            optional = raw.get(name)
            if optional is not None and not _valid_int(optional, minimum=1):
                return None
        cover = raw.get("cover_path")
        if cover is not None and not isinstance(cover, str):
            return None
        fmt_raw = raw.get("fmt")
        fmt: AudioFormat | None = None
        if fmt_raw is not None:
            if not isinstance(fmt_raw, dict) or not set(fmt_raw) <= _FORMAT_FIELDS:
                return None
            if not all(
                _valid_int(fmt_raw.get(key), minimum=1)
                for key in ("sample_rate", "channels", "bits_per_sample")
            ):
                return None
            if not isinstance(fmt_raw.get("is_float", False), bool):
                return None
            fmt = AudioFormat(**fmt_raw)
        return Track(**{**raw, "fmt": fmt})
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


class LibraryCache:
    """檔案內容未變動時沿用完整 Track 的可丟棄快取。"""

    def __init__(self) -> None:
        self._entries: dict[str, Track] = {}
        # 同一路徑的最新 cache key；避免每個背景結果都 O(全庫) 掃描。
        self._path_keys: dict[str, str] = {}
        self._dirty = False

    def __len__(self) -> int:
        return len(self._entries)

    @property
    def tracks(self) -> tuple[Track, ...]:
        return tuple(self._entries.values())

    def get(self, path: Path) -> Track | None:
        try:
            file_stat = path.stat()
        except OSError:
            return None
        if not stat.S_ISREG(file_stat.st_mode):
            return None
        key = _cache_key(
            path, file_stat.st_mtime, file_stat.st_size,
            mtime_ns=file_stat.st_mtime_ns,
            file_dev=file_stat.st_dev,
            file_ino=file_stat.st_ino,
        )
        track = self._entries.get(key)
        if track is not None and _path_identity(Path(track.path)) == _path_identity(path):
            return track
        return None

    def put(self, track: Track) -> None:
        """只快取與磁碟當下同一版本的結果，防止慢工作覆蓋新檔案。"""
        path = Path(track.path)
        try:
            file_stat = path.stat()
        except OSError:
            return
        if not stat.S_ISREG(file_stat.st_mode) or file_stat.st_size != track.size:
            return
        if track.mtime_ns:
            if track.mtime_ns != file_stat.st_mtime_ns:
                return
        elif track.mtime != file_stat.st_mtime:
            return
        if track.file_dev and track.file_dev != file_stat.st_dev:
            return
        if track.file_ino and track.file_ino != file_stat.st_ino:
            return
        current = replace(
            track,
            mtime_ns=file_stat.st_mtime_ns,
            file_dev=file_stat.st_dev,
            file_ino=file_stat.st_ino,
        )
        key = _cache_key(
            path, current.mtime, current.size,
            mtime_ns=current.mtime_ns,
            file_dev=current.file_dev,
            file_ino=current.file_ino,
        )
        # 只保留同一個精確 path 的最新版本，不保留舊修改時刻的殘骸。
        path_id = _path_identity(path)
        old_key = self._path_keys.get(path_id)
        if old_key is not None and old_key != key:
            self._entries.pop(old_key, None)
            self._dirty = True
        self._path_keys[path_id] = key
        if self._entries.get(key) != current:
            self._entries[key] = current
            self._dirty = True

    def prune_missing(self) -> int:
        gone = [key for key, track in self._entries.items() if not Path(track.path).is_file()]
        for key in gone:
            self._path_keys.pop(_path_identity(Path(self._entries[key].path)), None)
            del self._entries[key]
        self._dirty = self._dirty or bool(gone)
        return len(gone)

    def load(self, path: Path | None = None) -> bool:
        try:
            target = path if path is not None else library_file()
            with target.open("rb") as stream:
                content = stream.read(MAX_LIBRARY_CACHE_BYTES + 1)
            if len(content) > MAX_LIBRARY_CACHE_BYTES:
                return False
            raw = json.loads(content.decode("utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            return False
        if not isinstance(raw, dict) or raw.get("version") != _SCHEMA_VERSION:
            return False
        entries = raw.get("tracks")
        if not isinstance(entries, dict):
            return False
        loaded: dict[str, Track] = {}
        for key, value in entries.items():
            if not isinstance(key, str) or not isinstance(value, dict):
                continue
            track = _track_from_dict(value)
            if track is None:
                continue
            if not track.mtime_ns or not track.file_dev:
                continue
            expected = _cache_key(
                Path(track.path), track.mtime, track.size,
                mtime_ns=track.mtime_ns,
                file_dev=track.file_dev,
                file_ino=track.file_ino,
            )
            if key == expected:
                loaded[key] = track
        self._entries = loaded
        self._path_keys = {
            _path_identity(Path(track.path)): key for key, track in loaded.items()
        }
        self._dirty = False
        return True

    def save(self, path: Path | None = None, force: bool = False) -> bool:
        if not self._dirty and not force:
            return True
        temporary: str | None = None
        try:
            target = path if path is not None else library_file()
            target.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "version": _SCHEMA_VERSION,
                "tracks": {key: _track_to_dict(track) for key, track in self._entries.items()},
            }
            # 同目錄獨立暫存檔；不同進程不可覆寫彼此未完成的 .tmp。
            descriptor, temporary = tempfile.mkstemp(prefix=f".{target.name}-", dir=target.parent)
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False)
            os.replace(temporary, target)
        except (OSError, TypeError, ValueError, OverflowError):
            return False
        finally:
            if temporary is not None:
                with contextlib.suppress(OSError):
                    os.unlink(temporary)
        self._dirty = False
        return True
