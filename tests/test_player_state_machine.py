"""音檔、歌單與 UI 的跨模組狀態交易回歸。完全不開音訊裝置。"""

from __future__ import annotations

import os
import wave
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication

from aurora.bridge.player import PlayerController
from aurora.core.config import Config
from aurora.library.store import LibraryCache


def _wav(path: Path, *, seconds: int = 2) -> Path:
    with wave.open(str(path), "wb") as output:
        output.setnchannels(2)
        output.setsampwidth(2)
        output.setframerate(44100)
        output.writeframes(b"\0" * 4 * 44100 * seconds)
    return path


@pytest.fixture
def controller(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    app = QCoreApplication.instance() or QCoreApplication([])
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(LibraryCache, "load", lambda self: False)
    player = PlayerController(Config())
    yield player
    player._timer.stop()
    player._cache_save_timer.stop()
    player._metadata_start_timer.stop()
    player._metadata_loader.close()
    player._engine.close()
    assert app is not None


def test_switch_library_unloads_media_and_next_play_selects_new_track(
    controller: PlayerController, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    a, b, c = [_wav(tmp_path / name) for name in ("a.wav", "b.wav", "c.wav")]
    a.with_suffix(".lrc").write_text("[00:00.00]old lyric", encoding="utf-8")
    controller._add_paths([str(a)], autoplay_when_empty=False)
    assert controller._load(0)
    assert controller.lyrics.hasLyrics

    controller._library_playlists["folder"] = (str(b), str(c))
    controller.loadLibraryPlaylist("folder")

    assert controller.index == -1
    assert controller.count == 2
    assert controller.currentPath == ""
    assert controller._engine.path is None
    assert controller.duration == 0
    assert not controller.lyrics.hasLyrics
    assert controller._quality._track is None
    # 不開真音效卡，只檢查按下播放會挑對檔案。
    selected: list[int] = []
    monkeypatch.setattr(controller, "playIndex", selected.append)
    controller.togglePlay()
    assert selected == [0]


def test_remove_current_unloads_and_invalid_row_is_noop(
    controller: PlayerController, tmp_path: Path,
) -> None:
    a, b = [_wav(tmp_path / name) for name in ("a.wav", "b.wav")]
    controller._add_paths([str(a), str(b)], autoplay_when_empty=False)
    assert controller._load(0)
    controller.removeAt(0)
    assert controller.index == -1
    assert controller._engine.path is None
    assert controller.count == 1
    assert controller.currentPath == ""
    assert controller.duration == 0
    assert controller._quality._track is None
    controller.removeAt(-1)
    controller.removeAt(10)
    assert controller.count == 1 and controller.index == -1


def test_missing_files_do_not_shift_restored_selection(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    _ = QCoreApplication.instance() or QCoreApplication([])
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(LibraryCache, "load", lambda self: False)
    missing = tmp_path / "missing.wav"
    a, b, c = [_wav(tmp_path / name) for name in ("a.wav", "b.wav", "c.wav")]
    ctrl = PlayerController(Config(
        playlist=[str(missing), str(a), str(b), str(c)],
        current_index=2,
        current_position=0.5,
    ))
    try:
        ctrl._restore()
        assert ctrl.currentPath == str(b)
        assert ctrl.index == 1
        assert ctrl.position == pytest.approx(0.5, abs=0.03)
    finally:
        ctrl._metadata_loader.close()
        ctrl._engine.close()


def test_missing_files_restore_duplicate_occurrence(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    _ = QCoreApplication.instance() or QCoreApplication([])
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(LibraryCache, "load", lambda self: False)
    a = _wav(tmp_path / "a.wav")
    ctrl = PlayerController(Config(playlist=[str(a), str(a)], current_index=1))
    try:
        ctrl._restore()
        assert ctrl.index == 1
    finally:
        ctrl._metadata_loader.close()
        ctrl._engine.close()


def test_next_with_no_selection_starts_first_track(
    controller: PlayerController, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    a, b = [_wav(tmp_path / name) for name in ("a.wav", "b.wav")]
    controller._add_paths([str(a), str(b)], autoplay_when_empty=False)
    chosen: list[int] = []
    monkeypatch.setattr(controller, "playIndex", chosen.append)
    controller.playNext()
    assert chosen == [0]


def test_paused_seek_updates_lyrics_immediately(
    controller: PlayerController, tmp_path: Path,
) -> None:
    a = _wav(tmp_path / "a.wav")
    a.with_suffix(".lrc").write_text("[00:00.10]one\n[00:01.00]two", encoding="utf-8")
    controller._add_paths([str(a)], autoplay_when_empty=False)
    assert controller._load(0)
    controller.seekTo(1.5)
    controller._tick()
    assert controller.position == pytest.approx(1.5, abs=0.03)
    assert controller.lyrics.activeIndex == 1


def test_broken_audio_does_not_leave_stale_selected_path(
    controller: PlayerController, tmp_path: Path,
) -> None:
    good = _wav(tmp_path / "good.wav")
    bad = tmp_path / "bad.wav"
    bad.write_text("not audio", encoding="utf-8")
    controller._add_paths([str(good), str(bad)], autoplay_when_empty=False)
    assert controller._load(0)
    errors: list[str] = []
    controller.toast.connect(errors.append)
    controller.playIndex(1)
    assert controller.index == -1
    assert controller._engine.path is None
    assert controller.currentPath == ""
    assert controller.duration == 0
    assert errors


def test_failed_device_teardown_preserves_previous_playback_selection(
    controller: PlayerController, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    first, second = (_wav(tmp_path / name) for name in ("first.wav", "second.wav"))
    controller._add_paths([str(first), str(second)], autoplay_when_empty=False)
    assert controller._load(0)
    previous_engine_path = controller._engine.path
    assert previous_engine_path == str(first)
    # Native device close may fail; engine must retain its old generator and path.
    monkeypatch.setattr(controller._engine, "load", lambda *_: False)
    toasts: list[str] = []
    controller.toast.connect(toasts.append)
    assert not controller._load(1)
    assert controller.index == 0
    assert controller.currentPath == str(first)
    assert controller._engine.path == previous_engine_path
    assert toasts and "音訊裝置" in toasts[-1]


def test_stale_background_result_does_not_override_updated_file(
    controller: PlayerController, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _wav(tmp_path / "song.wav")
    controller._add_paths([str(source)], autoplay_when_empty=False)
    assert controller._load(0)
    old = controller._track
    assert old is not None
    new_mtime = source.stat().st_mtime_ns + 1_000_000_000
    os.utime(source, ns=(new_mtime, new_mtime))
    monkeypatch.setattr(controller._metadata_loader, "take_ready", lambda _limit=None: (old,))
    controller._drain_metadata()
    assert controller._playlist.track_at(0) == old
    # 新版本出現後不能把舊資料重新加入 cache。
    assert controller._cache.get(source) is None


@pytest.mark.parametrize("shuffle", [False, True])
def test_next_and_previous_step_over_a_missing_file(
    controller: PlayerController, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, shuffle: bool,
) -> None:
    """載入失敗會變成「沒有選取」；上／下一首仍須從壞檔的位置繼續，不能從頭再來。"""
    monkeypatch.setattr("aurora.bridge.player.random.shuffle", lambda order: None)
    monkeypatch.setattr(controller._engine, "play", lambda: True)
    controller._config.shuffle = shuffle
    files = [_wav(tmp_path / f"{n}.wav") for n in range(5)]
    controller._add_paths([str(path) for path in files], autoplay_when_empty=False)
    files[2].unlink()

    controller.playIndex(0)
    visited = []
    for _ in range(4):
        controller.playNext()
        visited.append(controller.index)
    assert visited == [1, -1, 3, 4]

    controller.playPrevious()
    controller.playPrevious()
    assert controller.index == -1
    controller.playPrevious()
    assert controller.index == 1


def test_removing_rows_keeps_the_position_of_a_missing_file(
    controller: PlayerController, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(controller._engine, "play", lambda: True)
    files = [_wav(tmp_path / f"{n}.wav") for n in range(5)]
    controller._add_paths([str(path) for path in files], autoplay_when_empty=False)
    files[2].unlink()
    controller.playIndex(2)
    assert controller.index == -1
    controller.removeAt(0)
    controller.playNext()
    assert controller.currentPath == str(files[3])


def _play_until_round_ends(player: PlayerController) -> list[int]:
    """從目前這首開始，一路模擬「播完自動接下一首」直到停下，回傳播過的列。"""
    played = [player.index]
    for _ in range(player.count * 2):
        before = player.index
        player._advance(1)
        if player.index == before:
            break
        played.append(player.index)
    return played


@pytest.mark.parametrize("entry", ["toggle", "click", "restore", "append", "previous"])
def test_shuffle_round_plays_every_track_exactly_once(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, entry: str,
) -> None:
    """隨機播放（不循環）的一輪必須不漏、不重複。

    洗牌若不管目前播到哪首，播放時卻從它在洗牌結果中的位置往後走，
    排在它前面的歌整輪都不會播到。前四個入口都會落到清單中段：打開隨機、
    直接點歌、還原上次的進度、播放途中加歌。最後一個是在第一首按「上一首」。
    """
    _ = QCoreApplication.instance() or QCoreApplication([])
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(LibraryCache, "load", lambda self: False)
    # 不靠亂數碰運氣：把最後一首排到最前面，舊寫法每次都會漏歌。
    monkeypatch.setattr("aurora.bridge.player.random.shuffle", lambda order: order.reverse())
    files = [str(_wav(tmp_path / f"{n}.wav", seconds=1)) for n in range(6)]
    config = Config(shuffle=entry != "toggle")
    if entry == "restore":
        config.playlist, config.current_index = files, 2
    ctrl = PlayerController(config)
    monkeypatch.setattr(ctrl._engine, "play", lambda: True)
    try:
        if entry == "restore":
            ctrl._restore()
        elif entry == "append":
            ctrl._add_paths(files[:4], autoplay_when_empty=False)
            ctrl.playIndex(2)
            ctrl._add_paths(files[4:], autoplay_when_empty=False)
        else:
            ctrl._add_paths(files, autoplay_when_empty=False)
            ctrl.playIndex(2)
            if entry == "toggle":
                ctrl.toggleShuffle()
        assert ctrl.index == 2
        if entry == "previous":
            ctrl.playPrevious()
            assert ctrl.index != 2
        assert sorted(_play_until_round_ends(ctrl)) == list(range(6))
    finally:
        ctrl._metadata_loader.close()
        ctrl._engine.close()
