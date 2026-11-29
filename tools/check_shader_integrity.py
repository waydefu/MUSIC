"""Verify Qt Quick shader packages exactly match the checked-in GLSL.

Unlike a QML offscreen load, this ensures stale or manually edited `.qsb`
assets cannot silently ship. The source tree is never modified by this gate.
The native D3D11/Metal renderer still requires a separate device test.
"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from build_shaders import SHADER_DIR, TARGETS, qsb_executable


def check_shader_integrity() -> int:
    executable = qsb_executable()
    if executable is None:
        print("[error] pyside6-qsb unavailable; shader verification cannot be skipped")
        return 1

    sources = sorted((*SHADER_DIR.glob("*.frag"), *SHADER_DIR.glob("*.vert")))
    if not sources:
        print("[error] no GLSL sources found")
        return 1

    failures: list[str] = []
    with tempfile.TemporaryDirectory(prefix="aurora-shader-verify-") as temp:
        output = Path(temp)
        for source in sources:
            expected = source.with_suffix(source.suffix + ".qsb")
            compiled = output / expected.name
            try:
                result = subprocess.run(
                    [str(executable), *TARGETS, "-o", str(compiled), str(source)],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=30,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                failures.append(f"{source.name}: compiler failed: {exc}")
                continue

            if result.returncode:
                failures.append(f"{source.name}: {result.stderr.strip() or result.stdout.strip()}")
            elif not expected.is_file() or compiled.read_bytes() != expected.read_bytes():
                failures.append(f"{source.name}: compiled QSB differs from checked-in binary")

    generated = {source.with_suffix(source.suffix + ".qsb") for source in sources}
    extras = sorted(set(SHADER_DIR.glob("*.qsb")) - generated)
    failures.extend(f"orphaned shader binary: {path.name}" for path in extras)
    for failure in failures:
        print(f"[error] {failure}")
    if failures:
        return 1
    print(f"shader source/QSB parity PASS ({len(sources)} shaders)")
    return 0


if __name__ == "__main__":
    raise SystemExit(check_shader_integrity())
