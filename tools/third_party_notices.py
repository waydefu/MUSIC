"""產生隨發行檔附上的第三方授權清單。

為什麼要在打包時現做，而不是放一份寫好的檔案：授權全文與版本號都已經在
安裝好的套件裡，抄一份進版控只會在下次升級相依時默默過期。

凍結的執行檔裡看不到這些套件的授權（PyInstaller 不會主動收），所以必須
另外附上。**缺任何一份就讓發行失敗** —— 少附授權是散布條款的問題，不能
只印一行警告。
"""

from __future__ import annotations

import sys
import sysconfig
from importlib.metadata import distribution
from pathlib import Path

#: 會被打包進執行檔的發行套件 → 專案網址。
BUNDLED = {
    "mutagen": "https://github.com/quodlibet/mutagen",
    "miniaudio": "https://github.com/irmen/pyminiaudio",
    "numpy": "https://numpy.org",
    "cffi": "https://cffi.readthedocs.io",
    "pyinstaller": "https://pyinstaller.org",
}

#: 授權全文就是本專案 LICENSE.txt 的套件。wheel 裡頂多附一張 Qt 商業授權的
#: 說明（只有 Windows 版有），那不是我們採用的條款，附上去反而誤導。
COVERED_BY_PROJECT_LICENSE = {
    "pyside6": "https://doc.qt.io/qtforpython-6/",
    "shiboken6": "https://doc.qt.io/qtforpython-6/",
}

#: Python 直譯器自帶、會跟著被收進執行檔，但它的 LICENSE.txt 沒有附全文的函式庫。
#: 全文放在 packaging/licenses/，因為沒有任何套件的 metadata 可以讀。
VENDORED = {
    "OpenSSL 3": ("OpenSSL-3.txt", "Apache-2.0", "https://openssl-library.org"),
    "libffi": ("libffi.txt", "MIT", "https://sourceware.org/libffi/"),
}
LICENSES = Path(__file__).resolve().parents[1] / "packaging" / "licenses"

_HEADER = """\
第三方授權清單 / Third-party licenses
=====================================

Novahusk 本身以 GNU GPL v3.0 釋出，全文見 LICENSE.txt。
原始碼：https://github.com/waydefu/MUSIC

這份發行檔同時包含下列第三方元件，各自依其授權散布。

"""

_NOTE = """\
Qt 6（隨 PySide6 附帶的函式庫）
  三擇一授權中，本專案採用 GPL-3.0，全文見 LICENSE.txt。
  Qt 自身使用的第三方元件與授權：https://doc.qt.io/qt-6/licenses-used-in-qt.html
  Qt 的原始碼：https://download.qt.io/official_releases/qt/{minor}/{version}/
  PySide6／Shiboken6 的原始碼：
  https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-{version}-src/

Python 自帶的其他函式庫（zlib、expat、libmpdec 等）
  授權見 https://docs.python.org/3.11/license.html

miniaudio 內含的 C 函式庫
  miniaudio（David Reid，公有領域或 MIT-0）、dr_libs（公有領域或 MIT-0）、
  stb_vorbis（Sean Barrett，公有領域或 MIT）。

"""


def _license_texts(name: str) -> list[tuple[str, str]]:
    package = distribution(name)
    found: list[tuple[str, str]] = []
    for item in package.files or ():
        # 只取 dist-info 裡宣告的授權；套件內其他同名檔案是同一批的重複。
        if ".dist-info/" not in item.as_posix():
            continue
        if not any(word in item.name.upper() for word in ("LICENSE", "COPYING")):
            continue
        text = Path(str(item.locate())).read_text(encoding="utf-8", errors="replace")
        if text.strip():
            found.append((item.as_posix().split(".dist-info/", 1)[1], text))
    if not found:
        raise FileNotFoundError(f"{name} 沒有附授權全文，無法產生第三方授權清單")
    return found


def _python_license() -> str:
    stdlib = Path(sysconfig.get_path("stdlib"))
    for folder in (stdlib, stdlib.parent, Path(sys.base_prefix)):
        for name in ("LICENSE.txt", "LICENSE"):
            if (folder / name).is_file():
                return (folder / name).read_text(encoding="utf-8", errors="replace")
    raise FileNotFoundError("找不到 Python 直譯器的授權全文")


def render() -> str:
    """整份清單的文字。任何一份授權找不到都會拋例外。"""
    summary = [f"  Python {sys.version.split()[0]} — PSF-2.0 — https://www.python.org"]
    sections = [f"Python {sys.version.split()[0]}\n{'=' * 70}\n\n{_python_license()}"]
    for name, url in {**COVERED_BY_PROJECT_LICENSE, **BUNDLED}.items():
        package = distribution(name)
        # PyInstaller 把授權寫在舊的 License 欄位，其餘用 SPDX 的新欄位。
        license_name = package.metadata.get("License-Expression") or package.metadata.get("License")
        summary.append(f"  {package.metadata['Name']} {package.version} — {license_name} — {url}")
        if name in COVERED_BY_PROJECT_LICENSE:
            continue
        for relative, text in _license_texts(name):
            title = f"{package.metadata['Name']} {package.version} — {relative}"
            sections.append(f"{title}\n{'=' * 70}\n\n{text}")
    for name, (filename, license_name, url) in VENDORED.items():
        summary.append(f"  {name} — {license_name} — {url}")
        text = (LICENSES / filename).read_text(encoding="utf-8")
        sections.append(f"{name}\n{'=' * 70}\n\n{text}")
    # Qt 的版本號與 PySide6 相同；原始碼連結跟著版本走，升級時才不會指錯。
    qt = distribution("pyside6").version
    note = _NOTE.format(version=qt, minor=qt.rsplit(".", 1)[0])
    return _HEADER + "\n".join(summary) + "\n\n" + note + "\n\n".join(sections).rstrip() + "\n"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    print(render())
