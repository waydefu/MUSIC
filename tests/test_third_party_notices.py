"""發行檔必須附上所有打包進去的第三方元件的授權。"""

from __future__ import annotations

import re
import tomllib
from importlib.metadata import version
from pathlib import Path

import pytest

import third_party_notices as notices

ROOT = Path(__file__).resolve().parents[1]


def test_every_runtime_dependency_is_listed() -> None:
    """新增執行期相依卻忘了補授權時，要在這裡紅，不是等到發行之後。"""
    with (ROOT / "pyproject.toml").open("rb") as handle:
        declared = tomllib.load(handle)["project"]["dependencies"]
    names = {re.split(r"[<>=!~\[; ]", item, maxsplit=1)[0].lower() for item in declared}
    assert names <= notices.BUNDLED.keys() | notices.COVERED_BY_PROJECT_LICENSE.keys()


def test_rendered_notice_contains_versions_and_full_texts() -> None:
    text = notices.render()
    for name in (*notices.BUNDLED, *notices.COVERED_BY_PROJECT_LICENSE):
        assert f"{name} {version(name)}".lower() in text.lower()
    assert "PYTHON SOFTWARE FOUNDATION LICENSE" in text.upper()
    assert "Permission is hereby granted" in text  # MIT 全文，不是只有名稱
    assert "GNU GENERAL PUBLIC LICENSE" in text


def test_missing_license_text_stops_the_release(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(notices.BUNDLED, "pyside6", "https://example.invalid")
    monkeypatch.delitem(notices.COVERED_BY_PROJECT_LICENSE, "pyside6")
    with pytest.raises(FileNotFoundError):
        notices.render()
