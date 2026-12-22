"""發行檔必須附上所有打包進去的第三方元件的授權。"""

from __future__ import annotations

import re
import tomllib
from importlib.metadata import version
from pathlib import Path
from typing import ClassVar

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
    assert "OpenSSL 3" in text and "Apache License" in text
    assert "libffi - Copyright" in text
    # GPL 要求指得到對應原始碼：Qt 本體與 Python 綁定在不同的地方。
    qt = version("pyside6")
    assert f"/official_releases/qt/{qt.rsplit('.', 1)[0]}/{qt}/" in text
    assert f"/PySide6-{qt}-src/" in text


def test_missing_license_text_stops_the_release(monkeypatch: pytest.MonkeyPatch) -> None:
    # 不能拿真的套件當「沒附授權」的例子：同一版 PySide6 的 Windows wheel 有附檔、
    # Linux 的沒有，測試結果會跟著平台變。
    class Bare:
        files = ()
        metadata: ClassVar = {"Name": "mutagen"}
        version = "0"

    real = notices.distribution
    monkeypatch.setattr(
        notices, "distribution", lambda name: Bare() if name == "mutagen" else real(name)
    )
    with pytest.raises(FileNotFoundError, match="mutagen"):
        notices.render()
