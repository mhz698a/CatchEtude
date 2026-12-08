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

    def test_high_dpi_queue_icon_is_centered_in_its_slot(self):
        delegate = QueueDelegate()
        pixmap = QtGui.QPixmap(80, 80)
        pixmap.fill(QtGui.QColor("red"))
        pixmap.setDevicePixelRatio(2.0)
        path_str = str(Path(tempfile.gettempdir()) / "high-dpi-icon.exe")
        delegate._thumb_cache[path_str] = pixmap

        image = QtGui.QImage(80, 60, QtGui.QImage.Format.Format_ARGB32)
        image.fill(QtGui.QColor("white"))
        painter = QtGui.QPainter(image)
        option = QtWidgets.QStyleOptionViewItem()
        option.rect = QtCore.QRect(0, 0, 200, 50)

        class _Index:
            def data(self, role):
                if role == QtCore.Qt.ItemDataRole.UserRole:
                    return path_str
                if role == QtCore.Qt.ItemDataRole.UserRole + 1:
                    return False
                return None

        try:
            delegate.paint(painter, option, _Index())
        finally:
            painter.end()

        # The logical 40x40 icon belongs at (5, 5), centered in the 40x40 slot.
        self.assertEqual(image.pixelColor(5, 5), QtGui.QColor("red"))
        self.assertEqual(image.pixelColor(44, 44), QtGui.QColor("red"))
        self.assertEqual(image.pixelColor(0, 0), QtGui.QColor("white"))
        self.assertEqual(image.pixelColor(45, 45), QtGui.QColor("white"))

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
