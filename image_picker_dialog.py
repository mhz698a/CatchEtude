"""Visual file picker for character icons with progressive thumbnails."""
from __future__ import annotations

import os
import stat
import threading
from pathlib import Path

from PyQt6 import QtCore, QtGui, QtWidgets


IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"})
_ACTIVE_WORKERS: set["ImageGalleryWorker"] = set()


class ImageGalleryWorker(QtCore.QThread):
    """Read images from one directory only; never recurse or use the Shell."""

    item_found = QtCore.pyqtSignal(int, str, bool, object)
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
                        (not is_directory, path.name.casefold(), path, is_directory)
                    )

            entries.sort(key=lambda entry: (entry[0], entry[1]))
            for _file_sort, _name_sort, path, is_directory in entries:
                if self._cancel.is_set():
                    return
                if is_directory:
                    self.item_found.emit(
                        self.generation, str(path), True, QtGui.QImage()
                    )
                    count += 1
                    continue

                reader = QtGui.QImageReader(str(path))
                reader.setAutoTransform(True)
                source_size = reader.size()
                if source_size.isValid():
                    reader.setScaledSize(
                        source_size.scaled(
                            QtCore.QSize(512, 512),
                            QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                        )
                    )
                image = reader.read()
                if image.isNull():
                    continue
                self.item_found.emit(
                    self.generation, str(path), False, image
                )
                count += 1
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
        image: QtGui.QImage,
    ) -> None:
        if generation != self._generation:
            return
        path = Path(path_value)
        item = QtWidgets.QListWidgetItem(path.name)
        item.setData(QtCore.Qt.ItemDataRole.UserRole, path_value)
        item.setData(QtCore.Qt.ItemDataRole.UserRole + 1, is_directory)
        if is_directory:
            item.setIcon(self.style().standardIcon(
                QtWidgets.QStyle.StandardPixmap.SP_DirIcon
            ))
            item.setToolTip("Doble clic para entrar en la carpeta")
        else:
            preview = QtGui.QImage(image)
            self._images[path_value] = preview
            thumbnail = preview.scaled(
                QtCore.QSize(104, 104),
                QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                QtCore.Qt.TransformationMode.SmoothTransformation,
            )
            item.setIcon(QtGui.QIcon(QtGui.QPixmap.fromImage(thumbnail)))
            item.setToolTip(path.name)
        self.gallery.addItem(item)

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
