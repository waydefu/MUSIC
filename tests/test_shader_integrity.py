"""Deterministic shader gate behavior without requiring a GPU."""

from pathlib import Path

import check_shader_integrity as integrity


def test_missing_qsb_compiler_is_fail_closed(monkeypatch, capsys) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(integrity, "qsb_executable", lambda: None)
    assert integrity.check_shader_integrity() == 1
    assert "cannot be skipped" in capsys.readouterr().out


def test_no_sources_is_fail_closed(monkeypatch, tmp_path: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(integrity, "qsb_executable", lambda: tmp_path / "unused-qsb")
    monkeypatch.setattr(integrity, "SHADER_DIR", tmp_path)
    assert integrity.check_shader_integrity() == 1
    assert "no GLSL" in capsys.readouterr().out
