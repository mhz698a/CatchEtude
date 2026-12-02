"""Tests for the native Fast Image Viewer."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6 import QtWidgets

_APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

import fast_image_viewer


class TestFastImageViewer(unittest.TestCase):
    def setUp(self):
        fast_image_viewer._viewer_window = None

    def tearDown(self):
        if fast_image_viewer._viewer_window is not None:
            fast_image_viewer._viewer_window.close()
            fast_image_viewer._viewer_window = None

    def test_existing_plugin_window_geometry_is_migrated_when_present(self):
        with tempfile.TemporaryDirectory() as temp:
            appdata = Path(temp)
            old_dir = appdata / "CatchEtude" / "plugins-config"
            old_dir.mkdir(parents=True)
            old_file = old_dir / "catchetude.fast-image-viewer.json"
            expected = {"width": 900, "height": 650, "is_maximized": False}
            old_file.write_text(json.dumps(expected), encoding="utf-8")

            with patch.dict(os.environ, {"APPDATA": str(appdata)}):
                viewer = fast_image_viewer.FastImageViewerWindow()
                try:
                    self.assertEqual(
                        json.loads(viewer.config_file.read_text(encoding="utf-8")),
                        expected,
                    )
                    self.assertEqual(viewer.width(), 900)
                    self.assertEqual(viewer.height(), 650)
                finally:
                    viewer.close()

    def test_open_image_viewer_reuses_a_single_window_in_the_current_process(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "image.png"
            path.write_bytes(b"image")
            window = MagicMock()
            with patch.object(
                fast_image_viewer,
                "FastImageViewerWindow",
                return_value=window,
            ) as factory:
                fast_image_viewer.open_image_viewer(path)
                fast_image_viewer.open_image_viewer(path)

            factory.assert_called_once()
            self.assertEqual(window.load_image.call_count, 2)
            self.assertEqual(window.show.call_count, 2)


if __name__ == "__main__":
    unittest.main()
