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
            image = QtGui.QImage(200, 50, QtGui.QImage.Format.Format_ARGB32)
            image.fill(QtGui.QColor("white"))
            painter = QtGui.QPainter(image)
            option = QtWidgets.QStyleOptionViewItem()
            option.rect = QtCore.QRect(0, 0, 200, 50)

            class _Index:
                def data(self, role):
                    if role == QtCore.Qt.ItemDataRole.UserRole:
                        return str(exe_path)
                    if role == QtCore.Qt.ItemDataRole.UserRole + 1:
                        return False
                    return None

            try:
                with (
                    patch("ui_utils_mgr.QFileIconProvider", _FakeIconProvider),
                    patch(
                        "ui_utils_mgr.apply_secure_blur",
                        side_effect=lambda source: source,
                    ) as blur,
                ):
                    delegate.paint(painter, option, _Index())
            finally:
                painter.end()

            blur.assert_called_once()
            self.assertEqual(blur.call_args.args[0].size(), QtCore.QSize(40, 40))

    def test_missing_non_media_file_icon_also_receives_secure_blur(self):
        missing_path = Path(tempfile.gettempdir()) / "missing-catch-etude-file.exe"
        delegate = QueueDelegate()
        delegate.set_hide_secure(True)
        image = QtGui.QImage(200, 50, QtGui.QImage.Format.Format_ARGB32)
        image.fill(QtGui.QColor("white"))
        painter = QtGui.QPainter(image)
        option = QtWidgets.QStyleOptionViewItem()
        option.rect = QtCore.QRect(0, 0, 200, 50)

        class _Index:
            def data(self, role):
                if role == QtCore.Qt.ItemDataRole.UserRole:
                    return str(missing_path)
                if role == QtCore.Qt.ItemDataRole.UserRole + 1:
                    return False
                return None

        try:
            with (
                patch("ui_utils_mgr.QFileIconProvider", _FakeIconProvider),
                patch(
                    "ui_utils_mgr.apply_secure_blur",
                    side_effect=lambda source: source,
                ) as blur,
            ):
                delegate.paint(painter, option, _Index())
        finally:
            painter.end()

        blur.assert_called_once()
        self.assertEqual(blur.call_args.args[0].size(), QtCore.QSize(40, 40))



if __name__ == "__main__":
    unittest.main()
