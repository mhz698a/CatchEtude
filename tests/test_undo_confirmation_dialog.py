import os
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6 import QtGui, QtWidgets

from localization import LocalizationManager
from undo_confirmation_dialog import UndoConfirmationDialog


_APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _create_image(path):
    image = QtGui.QImage(64, 48, QtGui.QImage.Format.Format_ARGB32)
    image.fill(QtGui.QColor("red"))
    assert image.save(str(path))


def test_dialog_has_localized_undo_cancel_and_file_preview(tmp_path):
    image_path = tmp_path / "portrait.png"
    _create_image(image_path)
    dialog = UndoConfirmationDialog(
        {"src": str(tmp_path / "source.png"), "dst": str(image_path), "meta": {}},
        hide_secure=False,
        loc=LocalizationManager(),
    )
    try:
        assert dialog.undo_button.text() in {"Deshacer", "Undo"}
        assert dialog.cancel_button.text() in {"Cancelar", "Cancel"}
        assert dialog.file_name_label.text() == "portrait.png"
        assert not dialog.preview_pixmap.isNull()
        assert dialog.cancel_button.isDefault()
    finally:
        dialog.close()


def test_dialog_blurs_preview_only_when_secure_mode_is_active(tmp_path):
    image_path = tmp_path / "private.png"
    _create_image(image_path)

    with patch(
        "undo_confirmation_dialog.apply_secure_blur",
        side_effect=lambda image: image,
    ) as blur:
        dialog = UndoConfirmationDialog(
            {"dst": str(image_path)},
            hide_secure=True,
            loc=LocalizationManager(),
        )
        try:
            assert not dialog.preview_pixmap.isNull()
            blur.assert_called_once()
        finally:
            dialog.close()

    with patch("undo_confirmation_dialog.apply_secure_blur") as blur:
        dialog = UndoConfirmationDialog(
            {"dst": str(image_path)},
            hide_secure=False,
            loc=LocalizationManager(),
        )
        try:
            assert not dialog.preview_pixmap.isNull()
            blur.assert_not_called()
        finally:
            dialog.close()

def test_dialog_blurs_generic_file_icon_when_secure_mode_is_active(tmp_path):
    file_path = tmp_path / "application.exe"
    file_path.write_bytes(b"not-a-real-executable")

    with patch(
        "undo_confirmation_dialog.apply_secure_blur",
        side_effect=lambda image: image,
    ) as blur:
        dialog = UndoConfirmationDialog(
            {"dst": str(file_path)},
            hide_secure=True,
            loc=LocalizationManager(),
        )
        try:
            assert not dialog.preview_pixmap.isNull()
            blur.assert_called_once()
        finally:
            dialog.close()

