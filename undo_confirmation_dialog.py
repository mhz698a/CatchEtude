"""Confirmation dialog shown before reverting the latest file operation."""
from __future__ import annotations

from pathlib import Path

from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QImageReader, QPixmap
from PyQt6.QtWidgets import (
    QDialog,
    QFileIconProvider,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from localization import LocalizationManager
from ui_utils_mgr import apply_secure_blur


PREVIEW_SIZE = QtCore.QSize(168, 128)
IMAGE_EXTENSIONS = frozenset({
    ".png", ".apng", ".jpg", ".jpeg", ".jpe", ".jfif", ".webp",
    ".gif", ".bmp", ".tif", ".tiff", ".ico", ".avif", ".heic",
})


def build_undo_preview(path: Path | None, hide_secure: bool) -> QPixmap:
    """Load a file thumbnail/icon and apply the active secure blur setting."""
    image = QtGui.QImage()
    if path is not None and path.exists() and path.is_file():
        if path.suffix.lower() in IMAGE_EXTENSIONS:
            reader = QImageReader(str(path))
            reader.setAutoTransform(True)
            source_size = reader.size()
            if source_size.isValid():
                reader.setScaledSize(
                    source_size.scaled(
                        PREVIEW_SIZE,
                        Qt.AspectRatioMode.KeepAspectRatio,
                    )
                )
            image = reader.read()

    if image.isNull():
        provider = QFileIconProvider()
        icon = (
            provider.icon(QtCore.QFileInfo(str(path)))
            if path is not None
            else provider.icon(QFileIconProvider.IconType.File)
        )
        icon_pixmap = icon.pixmap(PREVIEW_SIZE)
        image = icon_pixmap.toImage()

    if image.isNull():
        return QPixmap()

    if hide_secure:
        image = apply_secure_blur(image)

    return QPixmap.fromImage(image)


class UndoConfirmationDialog(QDialog):
    """Displays the item that will be affected and requires an explicit choice."""

    def __init__(
        self,
        entry: dict,
        hide_secure: bool,
        loc: LocalizationManager,
        parent: QtWidgets.QWidget | None = None,
    ):
        super().__init__(parent)
        self.entry = dict(entry or {})
        self.loc = loc
        raw_path = str(self.entry.get("dst") or "").strip()
        self.file_path = Path(raw_path) if raw_path else None

        self.setWindowTitle(self.loc.get("undo_confirm_title"))
        self.setModal(True)
        self.setMinimumWidth(360)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 14)
        root.setSpacing(10)

        self.message_label = QLabel(self.loc.get("undo_confirm_message"))
        self.message_label.setWordWrap(True)
        root.addWidget(self.message_label)

        preview_row = QHBoxLayout()
        self.preview_label = QLabel()
        self.preview_label.setFixedSize(PREVIEW_SIZE)
        self.preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_label.setStyleSheet(
            "QLabel { background: palette(base); border: 1px solid palette(mid); }"
        )
        self.preview_pixmap = build_undo_preview(self.file_path, hide_secure)
        if not self.preview_pixmap.isNull():
            self.preview_label.setPixmap(
                self.preview_pixmap.scaled(
                    PREVIEW_SIZE,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
        else:
            self.preview_label.setText(self.loc.get("undo_confirm_message"))
        preview_row.addWidget(self.preview_label)

        details = QVBoxLayout()
        self.file_name_label = QLabel(
            self.file_path.name if self.file_path is not None else ""
        )
        self.file_name_label.setWordWrap(True)
        self.file_name_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.file_path_label = QLabel(
            str(self.file_path) if self.file_path is not None else ""
        )
        self.file_path_label.setWordWrap(True)
        self.file_path_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        details.addWidget(self.file_name_label)
        details.addWidget(self.file_path_label)
        details.addStretch()
        preview_row.addLayout(details, 1)
        root.addLayout(preview_row)

        buttons = QHBoxLayout()
        buttons.addStretch()
        self.undo_button = QPushButton(self.loc.get("undo_confirm_undo"))
        self.cancel_button = QPushButton(self.loc.get("undo_confirm_cancel"))
        self.undo_button.clicked.connect(self.accept)
        self.cancel_button.clicked.connect(self.reject)
        # Cancel is the keyboard default to reduce accidental confirmation.
        self.undo_button.setAutoDefault(False)
        self.undo_button.setDefault(False)
        self.cancel_button.setAutoDefault(True)
        self.cancel_button.setDefault(True)
        buttons.addWidget(self.undo_button)
        buttons.addWidget(self.cancel_button)
        root.addLayout(buttons)
