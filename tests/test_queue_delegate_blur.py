"""Secure blur coverage for non-media file icons in the download queue."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6 import QtCore, QtGui, QtWidgets

from ui_utils_mgr import QueueDelegate


class _FakeIconProvider:
    def icon(self, _file_info):
        pixmap = QtGui.QPixmap(40, 40)
        pixmap.fill(QtGui.QColor("red"))
        return QtGui.QIcon(pixmap)


class TestQueueDelegateIconBlur(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_non_media_file_icon_receives_secure_blur(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            exe_path = Path(temp_dir) / "sample.exe"
            exe_path.write_bytes(b"not a real executable; only an icon lookup target")

            delegate = QueueDelegate()
            delegate.set_hide_secure(True)

            with (
                patch("ui_utils_mgr.QFileIconProvider", _FakeIconProvider),
                patch(
                    "ui_utils_mgr.apply_secure_blur",
                    side_effect=lambda image: image,
                ) as blur,
            ):
                pixmap = delegate._build_file_icon_pixmap(str(exe_path))

            self.assertFalse(pixmap.isNull())
            blur.assert_called_once()
            self.assertEqual(blur.call_args.args[0].size(), QtCore.QSize(40, 40))


if __name__ == "__main__":
    unittest.main()
