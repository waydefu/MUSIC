"""Build the distributable release archive.

The archive contains the frozen application plus the install/uninstall
scripts, so a fresh machine only needs to extract it and double-click
``安裝.bat``.  Nothing else has to be present - no Python, no Qt, no VC++
redistributable.

Run with ``--skip-build`` to repackage an existing ``dist/Novahusk`` folder.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from codecs import BOM_UTF8
from pathlib import Path, PurePosixPath, PureWindowsPath

from third_party_notices import render as render_third_party_notices

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from aurora import __version__


def _configure_output() -> None:
    """讓 redirect／CI 下的中文發行日誌不受 Windows ANSI code page 限制。"""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="backslashreplace")


_configure_output()

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "dist" / "Novahusk"
PACKAGING = ROOT / "packaging"
STAGE = ROOT / "dist" / "release-stage"

#: Generated at staging time from the packages actually installed.
THIRD_PARTY_FILE = "THIRD-PARTY-LICENSES.txt"

#: Files copied next to the application folder inside the archive.
INSTALLER_FILES = ("install.ps1", "uninstall.ps1", "安裝.bat", "README.txt")


def build() -> int:
    return subprocess.run(
        [sys.executable, str(ROOT / "tools" / "build_exe.py"), "--verify"],
        cwd=ROOT,
        check=False,
    ).returncode


def check_installer_encoding() -> int:
    """使用者雙擊的兩支腳本，各自有一個「編碼錯了就完全跑不起來」的條件。

    ``.ps1`` —— PowerShell 5.1 沒有 BOM 就用系統 ANSI 代碼頁讀，在繁中
    Windows 上那是 cp950，腳本裡的中文會變成亂碼並讓解析器直接失敗。
    使用者看到的是一整頁 "Unexpected token" 而不是安裝畫面。

    ``.bat`` —— 條件剛好相反，而且更嚴格：**不能有 BOM、不能有非 ASCII、
    行尾必須 CRLF**。cmd.exe 一邊用主控台代碼頁解碼、一邊用位元組位移記住
    讀到哪；只要出現多位元組字元、或少了 CR，兩個計數就對不回來，之後每
    一行都從中間開始讀。BOM 則是另一種壞法 —— 它會把 ``@echo off`` 吃掉。

    0.2.0 就是這樣出去的：``安裝.bat`` 被 ``.gitattributes`` 正規化成 LF，
    在 zh-TW 主控台上整份跑掉，連 ``powershell`` 那一行都沒執行到，使用者
    只看到滿畫面的「不是內部或外部命令」，什麼都沒裝到。當時這個檢查只看
    ``.ps1``，所以完全沒擋住。
    """
    failures = 0
    for name in INSTALLER_FILES:
        source = PACKAGING / name
        if not source.exists():
            continue
        raw = source.read_bytes()
        suffix = source.suffix.lower()

        if suffix == ".ps1":
            if not raw.startswith(BOM_UTF8):
                print(f"  [error] {name} 缺少 UTF-8 BOM，PowerShell 5.1 會解析失敗")
                failures += 1
        elif suffix in (".bat", ".cmd"):
            if raw.startswith(BOM_UTF8):
                print(f"  [error] {name} 不該有 UTF-8 BOM，cmd.exe 會吃掉第一行")
                failures += 1
            try:
                raw.decode("ascii")
            except UnicodeDecodeError:
                print(f"  [error] {name} 含非 ASCII 字元，cmd.exe 會讀到行中間")
                failures += 1
            # 只驗「有沒有裸 LF」，不數 CR —— 檔案結尾可以沒有換行。
            if raw.replace(b"\r\n", b"").count(b"\n"):
                print(f"  [error] {name} 有 LF 行尾，必須是 CRLF")
                failures += 1
    return failures


def stage() -> Path:
    if STAGE.exists():
        shutil.rmtree(STAGE)
    STAGE.mkdir(parents=True)

    shutil.copytree(BUNDLE, STAGE / "Novahusk")
    for name in INSTALLER_FILES:
        source = PACKAGING / name
        if source.exists():
            shutil.copy2(source, STAGE / name)
    shutil.copy2(ROOT / "LICENSE", STAGE / "LICENSE.txt")
    # 使用者會用記事本開：帶 BOM 才不會被當成系統代碼頁。
    (STAGE / THIRD_PARTY_FILE).write_text(render_third_party_notices(), encoding="utf-8-sig")
    return STAGE


def archive(stage_dir: Path) -> Path:
    target = ROOT / "dist" / f"Novahusk-{__version__}-windows-x64.zip"
    target.parent.mkdir(parents=True, exist_ok=True)
    files = sorted(item for item in stage_dir.rglob("*") if item.is_file())
    print(f"壓縮 {len(files)} 個檔案…")
    descriptor, temp_name = tempfile.mkstemp(
        prefix="aurora-release-", suffix=".zip", dir=target.parent
    )
    os.close(descriptor)
    candidate = Path(temp_name)
    try:
        with zipfile.ZipFile(candidate, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as bundle:
            for item in files:
                bundle.write(item, item.relative_to(stage_dir))
    except BaseException:
        candidate.unlink(missing_ok=True)
        raise
    # Caller must verify this temporary candidate before atomically publishing
    # it over the previous release. Never delete a valid release on failure.
    return candidate


def checksum(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify(path: Path) -> int:
    """Validate the complete archive's payload, not just entry names."""
    required = (
        "安裝.bat",
        "install.ps1",
        "uninstall.ps1",
        "LICENSE.txt",
        THIRD_PARTY_FILE,
        "Novahusk/Novahusk.exe",
        "Novahusk/_internal/PySide6/Qt6Quick.dll",
        "Novahusk/_internal/PySide6/plugins/platforms/qwindows.dll",
        "Novahusk/_internal/aurora/qml/Main.qml",
        "Novahusk/_internal/aurora/qml/Aurora/shaders/poststack.frag.qsb",
        "Novahusk/_internal/data/bt_codecs.toml",
    )
    prefixes = ("Novahusk/_internal/_cffi_backend", "Novahusk/_internal/_miniaudio")

    try:
        with zipfile.ZipFile(path) as bundle:
            entries = bundle.infolist()
            names = {entry.filename for entry in entries}
            if len(names) != len(entries):
                print("  [error] 壓縮檔存在重複的 entry，來源不明確")
                return 1
            for entry in entries:
                portable_name = entry.filename.replace("\\", "/")
                pieces = PurePosixPath(portable_name).parts
                # Reject both Unix ZIP-slip paths and Windows drive/UNC paths
                # even when this verifier itself is executed on another OS.
                if (
                    entry.filename.startswith(("/", "\\"))
                    or PureWindowsPath(entry.filename).drive
                    or ".." in pieces
                ):
                    print("  [error] 壓縮檔包含離開 staging 目錄的路徑")
                    return 1
                # Python wheels can legitimately contain empty metadata markers
                # (e.g. numpy-*.dist-info/REQUESTED). Fail closed on *runtime*
                # payloads and explicit release requirements, not harmless marker
                # files: rejecting every empty entry makes genuine Windows builds
                # permanently unshippable while adding no meaningful safety.
                critical_suffixes = (
                    ".exe", ".dll", ".pyd", ".qsb", ".ps1", ".bat", ".qml", ".toml"
                )
                if (
                    not entry.is_dir()
                    and entry.file_size == 0
                    and (
                        entry.filename in required
                        or entry.filename.lower().endswith(critical_suffixes)
                    )
                ):
                    print(f"  [error] 發行必要檔案為空：{entry.filename}")
                    return 1
            bad_file = bundle.testzip()  # CRC-check *all* member payloads.
            if bad_file is not None:
                print(f"  [error] 壓縮檔 checksum 不符合：{bad_file}")
                return 1
            exe = "Novahusk/Novahusk.exe"
            if exe in names and bundle.read(exe)[:2] != b"MZ":
                print("  [error] Novahusk.exe 並非有效 PE 檔案開頭")
                return 1
    except (OSError, zipfile.BadZipFile, EOFError, RuntimeError) as exc:
        print(f"  [error] 發行壓縮檔無法完整讀取：{exc}")
        return 1

    missing = [name for name in required if name not in names]
    for prefix in prefixes:
        if not any(name.startswith(prefix) and name.endswith(".pyd") for name in names):
            missing.append(prefix + "*.pyd")

    if missing:
        for name in missing:
            print(f"  [error] 壓縮檔缺少 {name}")
        return 1
    print(f"  壓縮檔內容檢查通過（{len(names)} 個項目）")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-build", action="store_true")
    options = parser.parse_args()

    if not options.skip_build:
        code = build()
        if code != 0:
            return code

    if not BUNDLE.is_dir():
        print(f"找不到建置產物：{BUNDLE}")
        return 1

    if options.skip_build:
        # Repackaging may skip expensive PyInstaller analysis, but it must not
        # bypass frozen QML/platform verification of the *existing* build.
        check = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "build_exe.py"), "--skip-build", "--verify"],
            cwd=ROOT,
            check=False,
        )
        if check.returncode:
            return check.returncode

    if check_installer_encoding() != 0:
        return 1

    stage_dir = stage()
    try:
        candidate = archive(stage_dir)
    finally:
        shutil.rmtree(stage_dir, ignore_errors=True)

    try:
        if verify(candidate) != 0:
            return 1
        size_mb = candidate.stat().st_size / 1024**2
        digest = checksum(candidate)
        target = ROOT / "dist" / f"Novahusk-{__version__}-windows-x64.zip"
        checksum_target = target.with_suffix(".zip.sha256")
        checksum_candidate = candidate.with_suffix(".sha256")
        checksum_candidate.write_text(f"{digest}  {target.name}\n", encoding="utf-8")
        previous = target.with_name(target.name + ".previous")
        try:
            if previous.exists():
                raise FileExistsError(f"stale previous release backup: {previous}")
            if target.exists():
                os.replace(target, previous)
            os.replace(candidate, target)
            try:
                os.replace(checksum_candidate, checksum_target)
            except BaseException:
                # Do not leave a new archive paired with an old checksum if
                # publishing the manifest failed halfway through.
                target.unlink(missing_ok=True)
                if previous.exists():
                    os.replace(previous, target)
                raise
            try:
                previous.unlink(missing_ok=True)
            except OSError as exc:
                print(f"  [warning] 舊版暫存 ZIP 尚待手動清除：{exc}")
        except BaseException:
            if previous.exists():
                os.replace(previous, target)
            raise
        finally:
            checksum_candidate.unlink(missing_ok=True)
    finally:
        candidate.unlink(missing_ok=True)
    print(f"\n{target.name}")
    print(f"  大小   {size_mb:.0f} MB")
    print(f"  SHA256 {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
