"""Regression tests for CatchEtude's native file actions."""

import ctypes
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

if not hasattr(ctypes, "windll"):
    class MockWinDLL:
        def __getattr__(self, name):
            class MockDLL:
                def __getattr__(self, func):
                    return lambda *args, **kwargs: 1
            return MockDLL()
    ctypes.windll = MockWinDLL()
    ctypes.WinDLL = lambda name, **kwargs: MockWinDLL()
if not hasattr(ctypes, "WINFUNCTYPE"):
    ctypes.WINFUNCTYPE = ctypes.CFUNCTYPE

for module_name in ("win32file", "win32con", "win32event", "win32api", "win32process"):
    try:
        __import__(module_name)
    except ImportError:
        sys.modules[module_name] = type("Mock" + module_name, (), {})()
try:
    import pywintypes
except ImportError:
    sys.modules["pywintypes"] = type("MockPyWinTypes", (), {"error": Exception})
try:
    import send2trash
except ImportError:
    sys.modules["send2trash"] = type(
        "MockSend2Trash", (), {"send2trash": staticmethod(lambda path: True)}
    )

from PyQt6 import QtGui, QtWidgets

from action_panel_mgr import ActionPanel

_APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class TestNativeFileActions(unittest.TestCase):
    def _panel_for_file(self, path: Path):
        panel = ActionPanel()
        panel.set_file(path, hide_secure=False)
        return panel

    def _feature_actions(self, panel):
        return [
            action for action in panel.action_toolbar.actions()
            if action.property("catchEtudeFeatureAction")
        ]

    def test_image_file_exposes_viewer_and_conversion_menu(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "image.png"
            image = QtGui.QImage(24, 16, QtGui.QImage.Format.Format_ARGB32)
            image.fill(QtGui.QColor("red"))
            self.assertTrue(image.save(str(path)))

            panel = self._panel_for_file(path)
            try:
                actions = self._feature_actions(panel)
                self.assertEqual([action.text() for action in actions], ["View", "Convertir imagen"])
                self.assertEqual(
                    [item.text() for item in actions[1].menu().actions()],
                    ["Imagen a ICO", "Imagen a PNG", "Imagen a JPG"],
                )
            finally:
                panel.close()

    def test_viewer_action_uses_the_current_application_process(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "image.png"
            image = QtGui.QImage(24, 16, QtGui.QImage.Format.Format_ARGB32)
            image.fill(QtGui.QColor("blue"))
            image.save(str(path))

            panel = self._panel_for_file(path)
            try:
                view_action = self._feature_actions(panel)[0]
                with patch("action_panel_mgr.open_image_viewer") as open_viewer:
                    view_action.trigger()
                open_viewer.assert_called_once_with(path, panel.window())
            finally:
                panel.close()

    def test_pdf_file_exposes_native_pdf_operations(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "document.pdf"
            path.write_bytes(b"%PDF-1.4")
            panel = self._panel_for_file(path)
            try:
                actions = self._feature_actions(panel)
                self.assertEqual([action.text() for action in actions], ["Gestionar PDF"])
                self.assertEqual(
                    [item.text() for item in actions[0].menu().actions()],
                    ["Páginas a JPG", "Extraer imágenes de PDF"],
                )
            finally:
                panel.close()

    def test_file_clear_removes_native_actions(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "sound.flac"
            path.write_bytes(b"audio")
            panel = self._panel_for_file(path)
            try:
                self.assertTrue(self._feature_actions(panel))
                panel.clear()
                self.assertEqual(self._feature_actions(panel), [])
            finally:
                panel.close()


if __name__ == "__main__":
    unittest.main()
