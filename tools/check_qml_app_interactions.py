"""Real-Main offscreen interaction contract, without opening an audio device.

Run in a standalone GUI process. This is not a real Windows/Metal renderer check.
"""

from __future__ import annotations

import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6.QtCore import QMetaObject, QRect, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickItem, QQuickWindow
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest

from aurora.__main__ import (
    _configure_engine,
    _fit_geometry,
    _restore_window_geometry,
    _save_window_geometry,
)
from aurora.bridge.motion import MotionController
from aurora.bridge.player import PlayerController
from aurora.core.config import Config, WindowGeometry


def find(root: QQuickWindow, type_prefix: str) -> QQuickItem:
    matches = [item for item in root.findChildren(QQuickItem)
               if item.metaObject().className().startswith(type_prefix)]
    if not matches:
        raise AssertionError(f"Could not find {type_prefix}")
    return matches[0]


def main() -> int:
    # QApplication/adapter creation may consult paths; never touch the real user's config.
    with TemporaryDirectory(prefix="aurora-qml-app-") as temp, patch.dict(
        "os.environ", {"APPDATA": temp}
    ):
            QQuickStyle.setStyle("Basic")
            app = QGuiApplication(sys.argv[:1])
            config = Config(
                mini_mode=True, open_panel="effects", reduce_motion=True,
                window=WindowGeometry(x=20, y=20, width=1000, height=700),
            )
            engine = QQmlApplicationEngine()
            player = PlayerController(config, engine)
            motion = MotionController(config, engine)
            warnings: list[object] = []
            engine.warnings.connect(warnings.extend)
            _configure_engine(engine, player, motion)
            roots = engine.rootObjects()
            assert roots and isinstance(roots[0], QQuickWindow), warnings
            window = roots[0]
            try:
                assert window.property("miniMode") is True
                assert (window.width(), window.height()) == (540, 180)
                _restore_window_geometry(config, engine)
                area = window.screen().availableGeometry()
                assert area.contains(window.geometry()), (area, window.geometry())
                assert window.property("openPanel") == "effects"
                _save_window_geometry(config, engine)
                assert (config.window.width, config.window.height) == (
                    window.property("normalWidth"), window.property("normalHeight"))
                QMetaObject.invokeMethod(window, "toggleMiniMode")
                assert window.property("openPanel") == "effects"
                assert not window.property("miniMode")
                window.requestActivate()
                QTest.qWait(1100)

                # Full Main global Shortcut used to intercept focused IconButton Space.
                button = next(item for item in window.findChildren(QQuickItem)
                              if item.metaObject().className().startswith("IconButton")
                              and item.property("icon") == "folder" and item.isVisible())
                button.forceActiveFocus()
                app.processEvents()
                assert button.hasActiveFocus()
                assert window.property("shortcutAllowed") is False
                QTest.keyClick(window, Qt.Key.Key_Space)
                app.processEvents()
                assert window.property("openPanel") == "library", "Focused Space was stolen"
                QTest.keyClick(window, Qt.Key.Key_Return)
                app.processEvents()
                assert window.property("openPanel") == "", "Return must activate exactly once"

                # Production seek/volume custom sliders must expose keyboard actions;
                # visual hover/tap-only controls cannot be navigated with a keyboard.
                seek = window.findChild(QQuickItem, "seekBar")
                assert seek is not None
                seek.setProperty("duration", 100)
                seek.setProperty("progress", 0.5)
                seek_calls: list[float] = []
                seek.seekRequested.connect(seek_calls.append)
                seek.forceActiveFocus()
                app.processEvents()
                QTest.keyClick(window, Qt.Key.Key_Right)
                assert seek_calls and abs(seek_calls[-1] - 0.55) < 0.001
                QTest.keyClick(window, Qt.Key.Key_Home)
                assert seek_calls[-1] == 0

                volume = window.findChild(QQuickItem, "volumeSlider")
                assert volume is not None
                volume_parent = volume.parentItem()
                assert volume_parent is not None
                volume_parent.setProperty("value", 0.6)
                volume_calls: list[float] = []
                volume_parent.volumeChanged.connect(volume_calls.append)
                volume.forceActiveFocus()
                app.processEvents()
                QTest.keyClick(window, Qt.Key.Key_Right)
                assert volume_calls and abs(volume_calls[-1] - 0.65) < 0.001
                QTest.keyClick(window, Qt.Key.Key_End)
                assert volume_calls[-1] == 1

                # Only enabled panel may receive input even while the old panel fades away.
                window.setProperty("openPanel", "effects")
                old_panel = find(window, "EffectsPanel")
                window.setProperty("openPanel", "playlist")
                QTest.qWait(30)
                assert not old_panel.isEnabled(), "Closing panel still accepts input"

                rating = window.findChild(QQuickItem, "qualityRating")
                assert rating is not None
                stars = int(player.quality.stars)
                assert rating.property("text") == (
                    "★" * stars if stars > 0 else "未評級"
                ), "Unknown quality must not silently look like 0/5 bad sound"

                # The notification queue must not replace the first item before its fade-in.
                toast = find(window, "Toast")
                player.toast.emit("ONE")
                player.toast.emit("TWO")
                assert toast.property("_current") == "ONE", "Burst dropped the first toast"
                assert toast.property("_busy") is True
                motion.setReduceMotion(True)
                assert not motion.grainEnabled and not motion.particlesEnabled
                motion.followSystemMotion()

                assert not warnings, f"Unexpected QML warnings: {warnings}"
                assert _fit_geometry(QRect(-100, -90, 1180, 760),
                                     QRect(-1280, 0, 1280, 720), 880, 560) == (
                                         QRect(-1180, 0, 1180, 720)
                                     )
            finally:
                window.close()
                app.processEvents()
            print("QML production-Main interaction gate PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
