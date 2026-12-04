"""Visual file picker for character icons with progressive thumbnails."""
from __future__ import annotations

import ctypes
import os
import re
import stat
import threading
from functools import cmp_to_key
from pathlib import Path

from PyQt6 import QtCore, QtGui, QtWidgets


IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"})

# Match the default Name-ascending order used by Windows Explorer.
# Numeric portions are compared as numbers, not as plain text.
_SHLWAPI = None
_STR_CMP_LOGICAL_W = None
if os.name == "nt":
    try:
        _SHLWAPI = ctypes.WinDLL("shlwapi", use_last_error=True)
        _STR_CMP_LOGICAL_W = _SHLWAPI.StrCmpLogicalW
        _STR_CMP_LOGICAL_W.argtypes = (ctypes.c_wchar_p, ctypes.c_wchar_p)
        _STR_CMP_LOGICAL_W.restype = ctypes.c_int
    except (AttributeError, OSError):
        _SHLWAPI = None
        _STR_CMP_LOGICAL_W = None


def _natural_name_key(name: str) -> tuple:
    """Portable fallback for Windows Explorer's numeric name ordering."""
    return tuple(
        (1, int(part)) if part.isdigit() else (0, part.casefold())
        for part in re.split(r"(\d+)", name)
    )


def _compare_windows_names(left: str, right: str) -> int:
    """Compare names with Windows Explorer-style logical ordering."""
    if _STR_CMP_LOGICAL_W is not None:
        comparison = int(_STR_CMP_LOGICAL_W(left, right))
        if comparison:
            return -1 if comparison < 0 else 1
    left_key = _natural_name_key(left)
    right_key = _natural_name_key(right)
    return (left_key > right_key) - (left_key < right_key)


def _compare_picker_entries(left: tuple, right: tuple) -> int:
    """Sort directories first, then names in Windows logical order."""
    directory_group = int(bool(left[0])) - int(bool(right[0]))
    if directory_group:
        return directory_group
    return _compare_windows_names(str(left[1]), str(right[1]))


def _read_preview(path: Path, limit: int = 512) -> QtGui.QImage:
    """Decode a bounded preview image in the worker thread."""
    reader = QtGui.QImageReader(str(path))
    reader.setAutoTransform(True)
    source_size = reader.size()
    if source_size.isValid():
        reader.setScaledSize(
            source_size.scaled(
                QtCore.QSize(limit, limit),
                QtCore.Qt.AspectRatioMode.KeepAspectRatio,
            )
        )
    return reader.read()


_ACTIVE_WORKERS: set["ImageGalleryWorker"] = set()


class ImageGalleryWorker(QtCore.QThread):
    """Read images from one directory only; never recurse or use the Shell."""

    item_found = QtCore.pyqtSignal(int, str, bool)
    thumbnail_found = QtCore.pyqtSignal(int, str, object)
    item_removed = QtCore.pyqtSignal(int, str)
    scan_progress = QtCore.pyqtSignal(int, int, int)
    scan_finished = QtCore.pyqtSignal(int, int, str)

    def __init__(self, directory: Path, generation: int):
        super().__init__()
        self.directory = Path(directory)
        self.generation = int(generation)
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    def run(self) -> None:
        count = 0
        error = ""
        try:
            root_info = self.directory.lstat()
            if (
                not stat.S_ISDIR(root_info.st_mode)
                or stat.S_ISLNK(root_info.st_mode)
                or getattr(root_info, "st_file_attributes", 0) & 0x400
            ):
                raise NotADirectoryError(str(self.directory))

            entries = []
            for path in self.directory.iterdir():
                if self._cancel.is_set():
                    return
                try:
                    info = path.lstat()
                except OSError:
                    continue
                if stat.S_ISLNK(info.st_mode) or (
                    getattr(info, "st_file_attributes", 0) & 0x400
                ):
                    continue
                is_directory = stat.S_ISDIR(info.st_mode)
                is_image = (
                    stat.S_ISREG(info.st_mode)
                    and path.suffix.lower() in IMAGE_EXTENSIONS
                )
                if is_directory or is_image:
                    entries.append(
                        (not is_directory, path.name, path, is_directory)
                    )

            # Publish every placeholder in final Explorer order before decoding
            # thumbnails. Decoding latency therefore cannot change grid order.
            entries.sort(key=cmp_to_key(_compare_picker_entries))
            total = len(entries)
            completed = 0
            image_entries = []
            self.scan_progress.emit(self.generation, completed, total)

            for _file_sort, _name_sort, path, is_directory in entries:
                if self._cancel.is_set():
                    return
                self.item_found.emit(
                    self.generation, str(path), bool(is_directory)
                )
                if is_directory:
                    count += 1
                    completed += 1
                    self.scan_progress.emit(
                        self.generation, completed, total
                    )
                else:
                    image_entries.append(path)

            # Replace each file placeholder as soon as its preview is decoded.
            for path in image_entries:
                if self._cancel.is_set():
                    return
                try:
                    image = _read_preview(path)
                except OSError:
                    image = QtGui.QImage()
                if image.isNull():
                    self.item_removed.emit(self.generation, str(path))
                else:
                    self.thumbnail_found.emit(
                        self.generation, str(path), image
                    )
                    count += 1
                completed += 1
                self.scan_progress.emit(
                    self.generation, completed, total
                )
        except OSError as exc:
            error = str(exc)

        if not self._cancel.is_set():
            self.scan_finished.emit(self.generation, count, error)

class ImageGalleryDialog(QtWidgets.QDialog):
    """Select an image visually with a thumbnail grid and larger preview."""

    def __init__(
        self,
        parent=None,
        start_directory: str | Path | None = None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Seleccionar icono del personaje")
        self.resize(1060, 700)
        self.setMinimumSize(820, 560)
        self.selected_path: Path | None = None
        self.current_directory = Path(start_directory or Path.home())
        self._generation = 0
        self._workers: set[ImageGalleryWorker] = set()
        self._images: dict[str, QtGui.QImage] = {}
        self._items_by_path: dict[str, QtWidgets.QListWidgetItem] = {}

        root = QtWidgets.QVBoxLayout(self)
        navigation = QtWidgets.QHBoxLayout()
        self.path_edit = QtWidgets.QLineEdit()
        self.path_edit.returnPressed.connect(
            lambda: self.load_directory(self.path_edit.text().strip())
        )
        self.up_button = QtWidgets.QPushButton("Arriba")
        self.up_button.clicked.connect(self._navigate_up)
        self.browse_button = QtWidgets.QPushButton("Elegir carpeta")
        self.browse_button.clicked.connect(self._browse_directory)
        self.reload_button = QtWidgets.QPushButton("Recargar")
        self.reload_button.clicked.connect(
            lambda: self.load_directory(self.current_directory)
        )
        navigation.addWidget(self.path_edit, 1)
        navigation.addWidget(self.up_button)
        navigation.addWidget(self.browse_button)
        navigation.addWidget(self.reload_button)
        root.addLayout(navigation)

        splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal, self)
        self.gallery = QtWidgets.QListWidget(splitter)
        self.gallery.setViewMode(QtWidgets.QListWidget.ViewMode.IconMode)
        self.gallery.setMovement(QtWidgets.QListWidget.Movement.Static)
        self.gallery.setResizeMode(QtWidgets.QListWidget.ResizeMode.Adjust)
        self.gallery.setFlow(QtWidgets.QListView.Flow.LeftToRight)
        self.gallery.setWrapping(True)
        self.gallery.setIconSize(QtCore.QSize(104, 104))
        self.gallery.setGridSize(QtCore.QSize(140, 150))
        self.gallery.setSelectionMode(
            QtWidgets.QAbstractItemView.SelectionMode.SingleSelection
        )
        self.gallery.currentItemChanged.connect(self._selection_changed)
        self.gallery.itemDoubleClicked.connect(self._double_clicked)

        preview_panel = QtWidgets.QWidget(splitter)
        preview_layout = QtWidgets.QVBoxLayout(preview_panel)
        self.preview = QtWidgets.QLabel(
            "Selecciona una miniatura para ver la vista previa"
        )
        self.preview.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(280, 280)
        self.preview.setWordWrap(True)
        self.preview.setStyleSheet(
            "background:#171717;color:#eeeeee;border:1px solid #555;padding:8px;"
        )
        self.preview_name = QtWidgets.QLabel("")
        self.preview_name.setWordWrap(True)
        self.preview_name.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        preview_layout.addWidget(self.preview, 1)
        preview_layout.addWidget(self.preview_name)
        splitter.addWidget(self.gallery)
        splitter.addWidget(preview_panel)
        splitter.setSizes([650, 380])
        root.addWidget(splitter, 1)

        footer = QtWidgets.QHBoxLayout()
        self.status = QtWidgets.QLabel("Preparando carpeta…")
        self.cancel_button = QtWidgets.QPushButton("Cancelar")
        self.cancel_button.clicked.connect(self.reject)
        self.select_button = QtWidgets.QPushButton("Seleccionar imagen")
        self.select_button.setEnabled(False)
        self.select_button.clicked.connect(self._accept_selection)
        footer.addWidget(self.status, 1)
        footer.addWidget(self.cancel_button)
        footer.addWidget(self.select_button)
        root.addLayout(footer)

        self.load_directory(self.current_directory)

    def load_directory(self, directory: str | Path) -> None:
        self._generation += 1
        generation = self._generation
        for worker in tuple(self._workers):
            worker.cancel()

        self.current_directory = Path(
            os.path.abspath(str(Path(directory).expanduser()))
        )
        self.path_edit.setText(str(self.current_directory))
        self.gallery.clear()
        self._images.clear()
        self._items_by_path.clear()
        self.selected_path = None
        self.preview.setText("Cargando miniaturas…")
        self.preview_name.clear()
        self.select_button.setEnabled(False)
        self.status.setText("Leyendo únicamente esta carpeta…")
        self.up_button.setEnabled(
            self.current_directory.parent != self.current_directory
        )

        worker = ImageGalleryWorker(self.current_directory, generation)
        self._workers.add(worker)
        _ACTIVE_WORKERS.add(worker)
        worker.item_found.connect(self._on_item_found)
        worker.thumbnail_found.connect(self._on_thumbnail_found)
        worker.item_removed.connect(self._on_item_removed)
        worker.scan_progress.connect(self._on_scan_progress)
        worker.scan_finished.connect(self._on_scan_finished)
        worker.finished.connect(self._worker_finished)
        worker.finished.connect(
            lambda current=worker: _ACTIVE_WORKERS.discard(current)
        )
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def _worker_finished(self) -> None:
        worker = self.sender()
        if worker is not None:
            self._workers.discard(worker)

    def _on_item_found(
        self,
        generation: int,
        path_value: str,
        is_directory: bool,
    ) -> None:
        if generation != self._generation:
            return
        path = Path(path_value)
        item = QtWidgets.QListWidgetItem(path.name)
        item.setData(QtCore.Qt.ItemDataRole.UserRole, path_value)
        item.setData(QtCore.Qt.ItemDataRole.UserRole + 1, bool(is_directory))
        if is_directory:
            item.setIcon(self.style().standardIcon(
                QtWidgets.QStyle.StandardPixmap.SP_DirIcon
            ))
            item.setToolTip("Doble clic para entrar en la carpeta")
        else:
            # Keep the cell in its final position while its image is decoded.
            item.setIcon(self.style().standardIcon(
                QtWidgets.QStyle.StandardPixmap.SP_FileIcon
            ))
            item.setToolTip(path.name)
        self._items_by_path[path_value] = item
        self.gallery.addItem(item)

    def _on_thumbnail_found(
        self,
        generation: int,
        path_value: str,
        image: QtGui.QImage,
    ) -> None:
        if generation != self._generation or image.isNull():
            return
        item = self._items_by_path.get(path_value)
        if item is None:
            return
        preview = QtGui.QImage(image)
        self._images[path_value] = preview
        thumbnail = preview.scaled(
            QtCore.QSize(104, 104),
            QtCore.Qt.AspectRatioMode.KeepAspectRatio,
            QtCore.Qt.TransformationMode.SmoothTransformation,
        )
        item.setIcon(QtGui.QIcon(QtGui.QPixmap.fromImage(thumbnail)))
        if self.gallery.currentItem() is item:
            self._selection_changed(item, None)

    def _on_item_removed(self, generation: int, path_value: str) -> None:
        if generation != self._generation:
            return
        item = self._items_by_path.pop(path_value, None)
        if item is None:
            return
        self._images.pop(path_value, None)
        row = self.gallery.row(item)
        if row >= 0:
            self.gallery.takeItem(row)

    def _on_scan_finished(self, generation: int, count: int, error: str) -> None:
        if generation != self._generation:
            return
        if error:
            self.status.setText(f"No se pudo leer la carpeta: {error}")
        elif count:
            self.status.setText(
                f"{count} elementos visibles. Doble clic en una imagen para elegir."
            )
        else:
            self.status.setText("No hay imágenes compatibles en esta carpeta.")
        if self.gallery.currentItem() is None:
            self.preview.setText("Selecciona una miniatura para ver la vista previa")

    def _on_scan_progress(
        self,
        generation: int,
        completed: int,
        total: int,
    ) -> None:
        if generation != self._generation:
            return
        self.status.setText(
            f"[{completed}/{total}] Leyendo únicamente esta carpeta…"
        )

    def _selection_changed(self, current, _previous) -> None:
        self.selected_path = None
        self.select_button.setEnabled(False)
        if current is None:
            self.preview.setText("Selecciona una miniatura para ver la vista previa")
            self.preview_name.clear()
            return
        path_value = str(current.data(QtCore.Qt.ItemDataRole.UserRole) or "")
        if current.data(QtCore.Qt.ItemDataRole.UserRole + 1):
            self.preview.setText("Carpeta. Doble clic para entrar.")
            self.preview_name.setText(path_value)
            return
        image = self._images.get(path_value)
        if image is None or image.isNull():
            return
        self.selected_path = Path(path_value)
        pixmap = QtGui.QPixmap.fromImage(image)
        self._show_preview(pixmap)
        self.preview_name.setText(Path(path_value).name)
        self.select_button.setEnabled(True)

    def _show_preview(self, pixmap: QtGui.QPixmap) -> None:
        self.preview.setPixmap(
            pixmap.scaled(
                self.preview.size(),
                QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                QtCore.Qt.TransformationMode.SmoothTransformation,
            )
        )

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        current = self.gallery.currentItem()
        if current is not None and not current.data(
            QtCore.Qt.ItemDataRole.UserRole + 1
        ):
            image = self._images.get(
                str(current.data(QtCore.Qt.ItemDataRole.UserRole) or "")
            )
            if image is not None:
                self._show_preview(QtGui.QPixmap.fromImage(image))

    def _double_clicked(self, item) -> None:
        path_value = str(item.data(QtCore.Qt.ItemDataRole.UserRole) or "")
        if item.data(QtCore.Qt.ItemDataRole.UserRole + 1):
            self.load_directory(path_value)
        else:
            self._accept_selection()

    def _accept_selection(self) -> None:
        if self.selected_path is not None:
            self.accept()

    def _navigate_up(self) -> None:
        parent = self.current_directory.parent
        if parent != self.current_directory:
            self.load_directory(parent)

    def _browse_directory(self) -> None:
        dialog = QtWidgets.QFileDialog(
            self, "Elegir carpeta", str(self.current_directory)
        )
        dialog.setOption(QtWidgets.QFileDialog.Option.DontUseNativeDialog, True)
        dialog.setFileMode(QtWidgets.QFileDialog.FileMode.Directory)
        dialog.setOption(QtWidgets.QFileDialog.Option.ShowDirsOnly, True)
        if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            folders = dialog.selectedFiles()
            if folders:
                self.load_directory(folders[0])

    def done(self, result: int) -> None:
        for worker in tuple(self._workers):
            worker.cancel()
        super().done(result)

    def closeEvent(self, event) -> None:
        for worker in tuple(self._workers):
            worker.cancel()
        super().closeEvent(event)
