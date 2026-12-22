"""Release gate must fail closed on corrupt and placeholder archives."""

from __future__ import annotations

import zipfile
from pathlib import Path

from make_release import verify

REQUIRED = (
    "安裝.bat",
    "install.ps1",
    "uninstall.ps1",
    "LICENSE.txt",
    "THIRD-PARTY-LICENSES.txt",
    "Novahusk/Novahusk.exe",
    "Novahusk/_internal/PySide6/Qt6Quick.dll",
    "Novahusk/_internal/PySide6/plugins/platforms/qwindows.dll",
    "Novahusk/_internal/aurora/qml/Main.qml",
    "Novahusk/_internal/aurora/qml/Aurora/shaders/poststack.frag.qsb",
    "Novahusk/_internal/data/bt_codecs.toml",
    "Novahusk/_internal/_cffi_backend.fake.pyd",
    "Novahusk/_internal/_miniaudio.fake.pyd",
)


def _archive(path: Path, *, placeholder: bool = False, traversal: bool = False) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as file:
        for name in REQUIRED:
            if placeholder:
                contents = b""
            elif name.endswith(".exe"):
                contents = b"MZ" + b"not-a-real-PE-but-valid-signature-fixture"
            else:
                contents = b"nonempty-fixture"
            file.writestr(name, contents)
        if traversal:
            file.writestr("../outside.txt", b"surprise")


def test_release_gate_rejects_empty_placeholder_payloads(tmp_path: Path) -> None:
    archive = tmp_path / "empty.zip"
    _archive(archive, placeholder=True)
    assert verify(archive) == 1


def test_release_gate_rejects_traversal_and_invalid_executable(tmp_path: Path) -> None:
    archive = tmp_path / "path.zip"
    _archive(archive, traversal=True)
    assert verify(archive) == 1

    invalid = tmp_path / "invalid-exe.zip"
    with zipfile.ZipFile(invalid, "w", zipfile.ZIP_DEFLATED) as file:
        for name in REQUIRED:
            file.writestr(name, b"not-MZ")
    assert verify(invalid) == 1


def test_release_gate_accepts_complete_healthy_archive_fixture(tmp_path: Path) -> None:
    archive = tmp_path / "okay.zip"
    _archive(archive)
    assert verify(archive) == 0


def test_release_gate_allows_empty_wheel_metadata_marker_but_not_runtime_binary(
    tmp_path: Path,
) -> None:
    archive = tmp_path / "metadata.zip"
    _archive(archive)
    with zipfile.ZipFile(archive, "a") as file:
        # Observed in the real Windows PyInstaller bundle: pip metadata markers
        # can be zero bytes and are never executable/runtime prerequisites.
        file.writestr("Novahusk/_internal/numpy-2.4.6.dist-info/REQUESTED", b"")
    assert verify(archive) == 0

    with zipfile.ZipFile(archive, "a") as file:
        file.writestr("Novahusk/_internal/other-runtime.dll", b"")
    assert verify(archive) == 1


def test_release_gate_rejects_non_zip(tmp_path: Path) -> None:
    archive = tmp_path / "fake.zip"
    archive.write_text("not a zip", encoding="ascii")
    assert verify(archive) == 1


def test_release_gate_rejects_windows_drive_and_backslash_traversal(tmp_path: Path) -> None:
    for name in (r"C:\temp\out.txt", r"Novahusk\..\escape.txt"):
        archive = tmp_path / "escape.zip"
        _archive(archive)
        with zipfile.ZipFile(archive, "a") as file:
            file.writestr(name, b"bad")
        assert verify(archive) == 1
