"""
Native Fast Image Viewer for CatchEtude.
Displays images in the current application process with zoom and saved window geometry.
"""

import json
import os
import shutil
from pathlib import Path

from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QGraphicsPixmapItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QSlider,
    QVBoxLayout,
    QWidget,
)


class FastImageViewerWindow(QMainWindow):
    """Interactive Image Viewer Window with zoom slider and wheel controls."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.config_file = self._get_config_path()

        self.zoom_level = 100  # percentage
        self.pixmap_item = None
        self._updating_slider = False

        self._build_ui()
        self._load_window_settings()

    def _get_config_path(self) -> Path:
        """Use a feature-owned settings file and migrate existing viewer geometry."""
        appdata = Path(os.getenv("APPDATA", Path.home() / "AppData" / "Roaming"))
        config_dir = appdata / "CatchEtude"
        config_dir.mkdir(parents=True, exist_ok=True)
        config_file = config_dir / "fast-image-viewer.json"

        legacy_file = (
            config_dir / "plugins-config" / "catchetude.fast-image-viewer.json"
        )
        if not config_file.exists() and legacy_file.is_file():
            try:
                shutil.copy2(legacy_file, config_file)
            except OSError:
                # The viewer can still use defaults when legacy settings cannot be copied.
                pass
        return config_file

    def _build_ui(self):
        self.setWindowTitle("Fast Image Viewer")
        self.setMinimumSize(400, 300)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)

        central_widget = QWidget(self)
        self.setCentralWidget(central_widget)

        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Graphics Scene & View
        self.scene = QGraphicsScene(self)
        self.view = QGraphicsView(self.scene)
        self.view.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.view.setRenderHints(
            QtGui.QPainter.RenderHint.Antialiasing
            | QtGui.QPainter.RenderHint.SmoothPixmapTransform
        )
        self.view.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.view.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.view.viewport().installEventFilter(self)

        main_layout.addWidget(self.view, 1)

        # Bottom Bar
        bottom_bar = QWidget(self)
        bottom_bar.setObjectName("FastImageViewerBottomBar")
        bottom_bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        bottom_bar.setFixedHeight(36)

        bottom_layout = QHBoxLayout(bottom_bar)
        bottom_layout.setContentsMargins(10, 0, 10, 0)
        bottom_layout.setSpacing(10)

        self.lbl_info = QLabel("No image loaded", bottom_bar)
        bottom_layout.addWidget(self.lbl_info)

        bottom_layout.addStretch()

        self.lbl_zoom = QLabel("100%", bottom_bar)
        self.lbl_zoom.setFixedWidth(45)
        self.lbl_zoom.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        bottom_layout.addWidget(self.lbl_zoom)

        self.zoom_slider = QSlider(Qt.Orientation.Horizontal, bottom_bar)
        self.zoom_slider.setRange(10, 500)
        self.zoom_slider.setValue(100)
        self.zoom_slider.setFixedWidth(150)
        self.zoom_slider.valueChanged.connect(self._on_slider_value_changed)
        bottom_layout.addWidget(self.zoom_slider)

        main_layout.addWidget(bottom_bar)

    def load_image(self, file_path: Path):
        self.scene.clear()
        self.pixmap_item = None

        if not file_path.exists():
            self.lbl_info.setText("File does not exist")
            return

        reader = QtGui.QImageReader(str(file_path))
        reader.setAutoTransform(True)
        img = reader.read()

        if img.isNull():
            self.lbl_info.setText(f"Failed to load image: {file_path.name}")
            return

        pixmap = QtGui.QPixmap.fromImage(img)
        self.pixmap_item = QGraphicsPixmapItem(pixmap)
        self.scene.addItem(self.pixmap_item)
        self.scene.setSceneRect(0, 0, pixmap.width(), pixmap.height())

        self.setWindowTitle(f"Fast Image Viewer - {file_path.name}")
        self.lbl_info.setText(f"{file_path.name} ({pixmap.width()} x {pixmap.height()})")

        # Fit image in view initially if larger than view
        self.view.resetTransform()
        self._updating_slider = True
        self.zoom_level = 100
        self.zoom_slider.setValue(100)
        self.lbl_zoom.setText("100%")
        self._updating_slider = False

    def _on_slider_value_changed(self, value: int):
        if self._updating_slider:
            return

        self.zoom_level = value
        self.lbl_zoom.setText(f"{value}%")
        self._apply_zoom()

    def _apply_zoom(self):
        scale = self.zoom_level / 100.0
        self.view.resetTransform()
        self.view.scale(scale, scale)

    def eventFilter(self, source, event):
        if source == self.view.viewport() and event.type() == QtCore.QEvent.Type.Wheel:
            delta = event.angleDelta().y()
            if delta != 0:
                factor = 1.1 if delta > 0 else 0.9
                new_zoom = int(self.zoom_level * factor)
                new_zoom = max(10, min(500, new_zoom))
                if new_zoom != self.zoom_level:
                    self.zoom_level = new_zoom
                    self._updating_slider = True
                    self.zoom_slider.setValue(new_zoom)
                    self.lbl_zoom.setText(f"{new_zoom}%")
                    self._updating_slider = False
                    self._apply_zoom()
            return True
        return super().eventFilter(source, event)

    def _load_window_settings(self):
        try:
            if self.config_file.exists():
                with open(self.config_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                w = data.get("width", 800)
                h = data.get("height", 600)
                is_max = data.get("is_maximized", False)
                self.resize(w, h)
                if is_max:
                    self.showMaximized()
        except Exception:
            pass

    def _save_window_settings(self):
        try:
            data = {}
            if self.config_file.exists():
                with open(self.config_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
            if not self.isMaximized():
                data["width"] = self.width()
                data["height"] = self.height()
            data["is_maximized"] = self.isMaximized()

            tmp_file = self.config_file.with_suffix(".tmp")
            with open(tmp_file, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            tmp_file.replace(self.config_file)
        except Exception:
            pass

    def keyPressEvent(self, event: QtGui.QKeyEvent):
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event):
        self._save_window_settings()
        # The window is reused after closing, but a hidden viewer must not keep
        # a potentially large decoded image resident in memory.
        self.scene.clear()
        self.pixmap_item = None
        self.lbl_info.setText("No image loaded")
        self.setWindowTitle("Fast Image Viewer")
        super().closeEvent(event)

    def resizeEvent(self, event):
        if not self.isMaximized():
            self._save_window_settings()
        super().resizeEvent(event)


SUPPORTED_IMAGE_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp",
    ".tif", ".tiff", ".svg",
}

_viewer_window: FastImageViewerWindow | None = None


def open_image_viewer(file_path: Path | str, parent=None):
    """Open or reuse the single native image viewer window."""
    global _viewer_window

    path = Path(file_path)
    if not path.is_file():
        QtWidgets.QMessageBox.warning(
            parent,
            "Fast Image Viewer",
            f"No se encontró el archivo de imagen:\n{path}",
        )
        return None

    if _viewer_window is None:
        _viewer_window = FastImageViewerWindow(parent)

    _viewer_window.load_image(path)
    _viewer_window.show()
    _viewer_window.raise_()
    _viewer_window.activateWindow()
    return _viewer_window
