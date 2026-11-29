"""檔案系統大小寫、精細時間及惡意 cache 的邊界。"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication

import aurora.bridge.metadata_loader as loader_module
import aurora.library.store as store_module
from aurora.bridge.metadata_loader import MetadataLoader
from aurora.bridge.models import PlaylistModel
from aurora.core.models import Track
from aurora.library.metadata import read_track_stub
from aurora.library.scanner import iter_audio_files
from aurora.library.store import LibraryCache


def test_distinct_case_paths_never_alias_on_sensitive_filesystem(tmp_path: Path) -> None:
    upper, lower = tmp_path / "Song.flac", tmp_path / "song.flac"
    for path in (upper, lower):
        path.write_bytes(b"test")
        os.utime(path, ns=(1_234_567_890_000_000_000, 1_234_567_890_000_000_000))
    if upper.samefile(lower):
        pytest.skip("此磁碟不區分大小寫")
    cache = LibraryCache()
    track = read_track_stub(upper)
    assert track is not None
    cache.put(track)
    assert cache.get(upper) == track
    assert cache.get(lower) is None


def test_same_size_subsecond_change_invalidates_cache(tmp_path: Path) -> None:
    path = tmp_path / "a.flac"
    path.write_bytes(b"old!")
    os.utime(path, ns=(1_234_567_890_000_000_000, 1_234_567_890_000_000_000))
    track = read_track_stub(path)
    assert track is not None
    cache = LibraryCache()
    cache.put(track)
    path.write_bytes(b"new!")
    os.utime(path, ns=(1_234_567_890_010_000_000, 1_234_567_890_010_000_000))
    assert cache.get(path) is None


def test_inserting_track_is_not_linear_in_existing_library_size(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """10,000 cached songs must not require 10,000 path normalizations per result."""
    path = tmp_path / "fresh.wav"
    path.write_bytes(b"audio")
    track = read_track_stub(path)
    assert track is not None
    cache = LibraryCache()
    cache._entries.update(
        {f"synthetic-key-{index}": Track(f"/synthetic/{index}.wav", str(index))
         for index in range(10_000)}
    )
    cache._path_keys.update(
        {f"/synthetic/{index}.wav": f"synthetic-key-{index}"
         for index in range(10_000)}
    )
    original = store_module._path_identity
    normalized = 0

    def counted(candidate: Path) -> str:
        nonlocal normalized
        normalized += 1
        return original(candidate)

    monkeypatch.setattr(store_module, "_path_identity", counted)
    cache.put(track)
    assert normalized <= 3
    assert len(cache) == 10_001
    assert cache.get(path) == track


def test_case_sensitive_model_updates_only_exact_file(tmp_path: Path) -> None:
    _ = QCoreApplication.instance() or QCoreApplication([])
    path_a, path_b = tmp_path / "a.wav", tmp_path / "A.WAV"
    model = PlaylistModel()
    model.append([Track(str(path_a), "lower"), Track(str(path_b), "upper")])
    rows = model.update_track(Track(str(path_a), "replacement"))
    assert rows == (0,)
    assert model.track_at(1).title == "upper"  # type: ignore[union-attr]


def test_old_cache_schema_and_corrupt_track_are_safely_ignored(tmp_path: Path) -> None:
    path = tmp_path / "library.json"
    cache = LibraryCache()
    path.write_text(json.dumps({"version": 2, "tracks": {}}), encoding="utf-8")
    assert not cache.load(path)
    payload = {
        "version": 3,
        "tracks": {
            "fake": {
                "path": 123,
                "title": None,
                "duration_sec": "wrong",
                "fmt": {"sample_rate": "x", "channels": -2, "bits_per_sample": 16},
            },
        },
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert cache.load(path)
    assert len(cache) == 0


def test_scanner_rejects_nonregular_audio_files(tmp_path: Path) -> None:
    directory = tmp_path / "directory"
    directory.mkdir()
    (tmp_path / "alias.wav").symlink_to(directory, target_is_directory=True)
    (tmp_path / "dangling.flac").symlink_to(tmp_path / "absent")
    if hasattr(os, "mkfifo"):
        os.mkfifo(tmp_path / "pipe.ogg")
    assert list(iter_audio_files([str(tmp_path)])) == []
    assert read_track_stub(tmp_path / "alias.wav") is None
    if hasattr(os, "mkfifo"):
        assert read_track_stub(tmp_path / "pipe.ogg") is None


def test_worker_exception_does_not_stall_later_requests(monkeypatch: pytest.MonkeyPatch) -> None:
    ready_event = threading.Event()

    def parse(path: str) -> Track:
        if path == "bad":
            raise RuntimeError("synthetic failure")
        ready_event.set()
        return Track(path, "ok")

    monkeypatch.setattr(loader_module, "read_track", parse)
    loader = MetadataLoader(batch_size=1)
    try:
        loader.request(["bad", "good"])
        assert ready_event.wait(timeout=3.0)
        assert [track.path for track in loader.take_ready()] == ["good"]
        assert loader.take_failures() == (("bad", "RuntimeError"),)
        assert not loader._pending
    finally:
        loader.close()
