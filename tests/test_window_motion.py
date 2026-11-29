"""UI geometry/FPS contract, without graphics context or audio device."""

from __future__ import annotations

from types import SimpleNamespace

from PySide6.QtCore import QCoreApplication, QRect

from aurora.__main__ import _fit_geometry
from aurora.bridge.motion import MotionController
from aurora.core.config import Config


def test_window_rect_fits_single_screen_and_allows_negative_origin() -> None:
    available = QRect(-1280, 0, 1280, 720)
    actual = _fit_geometry(QRect(-100, -90, 1180, 760), available, 880, 560)
    assert actual == QRect(-1180, 0, 1180, 720)
    assert available.contains(actual)


def test_small_screen_overrides_unreachable_normal_minimum() -> None:
    available = QRect(0, 0, 800, 500)
    rect = _fit_geometry(QRect(100, 100, 1180, 760), available, 880, 560)
    assert rect == available


def test_mini_size_does_not_change_saved_normal_geometry() -> None:
    available = QRect(0, 0, 800, 800)
    normal = _fit_geometry(QRect(20, 20, 1000, 700), available, 880, 560)
    mini = _fit_geometry(QRect(normal.x(), normal.y(), 540, 180), available, 360, 150)
    assert normal == QRect(0, 20, 800, 700)
    assert mini == QRect(0, 20, 540, 180)


def test_motion_auto_degrade_requires_sustained_render_frames(monkeypatch) -> None:
    _app = QCoreApplication.instance() or QCoreApplication([])
    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr("aurora.bridge.motion.time.perf_counter", lambda: clock.now)
    config = Config(quality_preset="cinematic")
    motion = MotionController(config)
    mock_screen = SimpleNamespace(refreshRate=lambda: 60.0)
    mock_window = SimpleNamespace(isExposed=lambda: True, screen=lambda: mock_screen)
    motion.bind_window(mock_window, lambda: True)  # type: ignore[arg-type]

    for _ in range(150):
        clock.now += 0.05  # about 20 fps, slower than 45 fps gate
        motion.note_frame()
    assert motion.preset == "balanced"
    assert config.quality_preset == "cinematic"  # runtime downgrade is not persisted
    assert motion.fps < 45
    motion._system_timer.stop()


def test_motion_reduce_grain_and_preference(monkeypatch) -> None:
    _app = QCoreApplication.instance() or QCoreApplication([])
    config = Config(reduce_motion=True)
    motion = MotionController(config)
    assert not motion.particlesEnabled and not motion.grainEnabled
    assert motion.motionPreference == 1
    motion.setReduceMotion(False)
    assert motion.motionPreference == 2 and motion.grainEnabled
    motion.followSystemMotion()
    assert config.reduce_motion is None and motion.motionPreference == 0
    motion._system_timer.stop()
