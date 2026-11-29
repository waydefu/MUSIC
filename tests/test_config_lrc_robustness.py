"""非可信設定、資料目錄與極端歌詞保證可恢復。"""

from __future__ import annotations

from pathlib import Path

import pytest

from aurora.core.config import Config, load_config, save_config
from aurora.core.lrc import active_line_index, parse_lrc
from aurora.core.paths import app_data_dir


def test_wrong_playlist_and_false_strings_do_not_become_truthy() -> None:
    config = Config.from_dict({
        "playlist": "abc", "library_folders": {"unexpected": "map"},
        "muted": "false", "shuffle": "false", "eq_enabled": "false",
        "mini_mode": "false", "cinema_mode": "false", "binaural": "yes",
    })
    assert config.playlist == []
    assert config.library_folders == []
    assert not config.muted and not config.shuffle
    assert not config.eq_enabled and not config.mini_mode and not config.cinema_mode
    assert config.binaural is True


def test_unwritable_appdata_path_does_not_crash_config_or_cache(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    from aurora.library.store import LibraryCache

    blocked = tmp_path / "regular-file"
    blocked.write_text("not a directory", encoding="utf-8")
    # macOS 使用 ~/Library/Application Support 而非 APPDATA；兩條路徑
    # 都必須落在同一個「父層其實是普通檔案」的可重現故障模型中。
    monkeypatch.setenv("APPDATA", str(blocked))
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: blocked))
    assert load_config() == Config()
    assert save_config(Config()) is False
    cache = LibraryCache()
    assert not cache.load()
    assert cache.save(force=True) is False
    with pytest.raises(OSError):
        app_data_dir()  # 對直接要求 mkdir 的呼叫者仍會誠實回報錯誤


def test_huge_lyrics_offset_is_ignored_without_overflow() -> None:
    lyrics = parse_lrc("[offset:" + "9" * 1000 + "]\n[00:00.00]hello")
    assert active_line_index(lyrics, 0) == 0
    assert lyrics.offset_ms == 0


def test_negative_screen_coordinates_survive_explicit_placement() -> None:
    window = {"x": -1500, "y": -100, "width": 1200, "height": 800, "placed": True}
    config = Config.from_dict({"window": window})
    assert config.window.is_placed
    assert config.window.x == -1500 and config.window.y == -100
    assert Config.from_dict({"window": {"x": -1, "y": -1}}).window.is_placed is False
