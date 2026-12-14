"""
Native Divition SubFolder feature for CatchEtude.
Splits files in a directory across generated subfolders (_000, _001, ...) with progress feedback.
"""

import logging
import shutil
import threading
from pathlib import Path
from PyQt6 import QtCore, QtWidgets
from PyQt6.QtCore import Qt


class SplitFolderWorker(QtCore.QObject):
    """Worker object that executes the folder splitting in a background QThread."""

    progress_changed = QtCore.pyqtSignal(int, int)  # current, total
    finished_signal = QtCore.pyqtSignal(bool, str)  # success, message
    error_signal = QtCore.pyqtSignal(str)

    def __init__(
        self,
        target_folder: Path,
        parts_count: int,
        parent=None,
        files: list[Path] | None = None,
    ):
        super().__init__(parent)
        self.target_folder = target_folder
        self.parts_count = parts_count
        self.files = files
        self._cancel_event = threading.Event()

    def stop(self):
        self._cancel_event.set()

    def do_work(self):
        try:
            # Gather files only (not subdirectories)
            files = self.files or [f for f in sorted(self.target_folder.iterdir()) if f.is_file()]
            total_files = len(files)
            if total_files == 0:
                self.finished_signal.emit(False, "La carpeta no contiene archivos.")
                return

            base_name = self.target_folder.name
            parent_dir = self.target_folder.parent

            # Create destination folders with _000, _001...
            subfolders = []
            for i in range(self.parts_count):
                part_dir = parent_dir / f"{base_name}_{i:03d}"
                part_dir.mkdir(parents=True, exist_ok=True)
                subfolders.append(part_dir)

            # Move files equitably
            processed = 0
            for idx, file_path in enumerate(files):
                if self._cancel_event.is_set():
                    self.finished_signal.emit(False, "Operación cancelada por el usuario.")
                    return

                dest_dir = subfolders[idx % self.parts_count]
                dest_file = dest_dir / file_path.name
                shutil.move(str(file_path), str(dest_file))

                processed += 1
                self.progress_changed.emit(processed, total_files)

            self.finished_signal.emit(True, f"Se dividieron {total_files} archivos en {self.parts_count} carpetas.")
        except Exception as e:
            self.error_signal.emit(str(e))
            self.finished_signal.emit(False, f"Error dividiendo la carpeta: {e}")


class SplitFolderDialog(QtWidgets.QDialog):
    """Counter dialog to choose the number of divisions."""

    def __init__(self, total_files: int, parent=None):
        super().__init__(parent)
        self.total_files = total_files

        # Determine limits based on rules:
        # min = 2
        # max = 4 if total_files < 100 else max(2, total_files // 50)
        self.min_parts = 2
        if total_files < 100:
            self.max_parts = 4
        else:
            self.max_parts = max(2, total_files // 50)

        self._build_ui()

    def _build_ui(self):
        self.setWindowTitle("Dividir carpeta / Divide folder")
        self.setFixedWidth(350)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)

        layout = QtWidgets.QVBoxLayout(self)

        lbl_info = QtWidgets.QLabel(f"Archivos encontrados: {self.total_files}")
        lbl_info.setStyleSheet("font-weight: bold;")
        layout.addWidget(lbl_info)

        spin_row = QtWidgets.QHBoxLayout()
        spin_row.addWidget(QtWidgets.QLabel("Número de carpetas:"))

        self.spin_parts = QtWidgets.QSpinBox()
        self.spin_parts.setRange(self.min_parts, self.max_parts)
        self.spin_parts.setValue(self.min_parts)
        self.spin_parts.valueChanged.connect(self._update_preview)
        spin_row.addWidget(self.spin_parts)

        layout.addLayout(spin_row)

        self.lbl_preview = QtWidgets.QLabel()
        self.lbl_preview.setWordWrap(True)
        self.lbl_preview.setStyleSheet(
            "color: palette(link); font-weight: bold;"
        )
        layout.addWidget(self.lbl_preview)

        self._update_preview(self.spin_parts.value())

        btn_box = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel
        )
        btn_box.accepted.connect(self.accept)
        btn_box.rejected.connect(self.reject)
        layout.addWidget(btn_box)

    def _update_preview(self, parts: int):
        if parts <= 0:
            return
        base_count = self.total_files // parts
        remainder = self.total_files % parts
        if remainder == 0:
            text = f"Cada carpeta contendrá {base_count} archivos."
        else:
            text = f"{remainder} carpetas contendrán {base_count + 1} archivos y {parts - remainder} carpetas contendrán {base_count} archivos."
        self.lbl_preview.setText(text)

    def get_parts_count(self) -> int:
        return self.spin_parts.value()



_ACTIVE_SPLIT_TASKS = set()


class SplitFolderTaskController(QtCore.QObject):
    """Receives worker notifications on the GUI thread and owns task cleanup."""

    def __init__(self, thread, worker, progress_dialog, task_ref, parent=None):
        super().__init__(parent)
        self.thread = thread
        self.worker = worker
        self.progress_dialog = progress_dialog
        self.task_ref = task_ref

    @QtCore.pyqtSlot(int, int)
    def on_progress(self, current: int, total: int):
        self.progress_dialog.setMaximum(total)
        self.progress_dialog.setValue(current)

    @QtCore.pyqtSlot(str)
    def on_error(self, message: str):
        logging.error("Divition SubFolder failed: %s", message)

    @QtCore.pyqtSlot(bool, str)
    def on_finished(self, success: bool, message: str):
        self.progress_dialog.close()
        self.thread.quit()
        if success:
            QtWidgets.QMessageBox.information(
                self.progress_dialog.parentWidget(),
                "Dividir carpeta",
                message,
            )
        elif "cancelada" not in message.lower():
            QtWidgets.QMessageBox.warning(
                self.progress_dialog.parentWidget(),
                "Dividir carpeta",
                message,
            )

    @QtCore.pyqtSlot()
    def on_thread_finished(self):
        _ACTIVE_SPLIT_TASKS.discard(self.task_ref)



def divide_subfolder(target_path: Path | str, parent=None):
    """Show the native split workflow and run its file moves in a QThread."""
    target_folder = Path(target_path)
    if not target_folder.is_dir():
        QtWidgets.QMessageBox.warning(
            parent,
            "Dividir carpeta",
            "La carpeta seleccionada ya no existe o no es válida.",
        )
        return None

    try:
        files = [entry for entry in sorted(target_folder.iterdir()) if entry.is_file()]
    except OSError as exc:
        QtWidgets.QMessageBox.critical(
            parent,
            "Dividir carpeta",
            f"No se pudo leer la carpeta seleccionada:\n{exc}",
        )
        return None

    total_files = len(files)
    if total_files == 0:
        QtWidgets.QMessageBox.information(
            parent,
            "Dividir carpeta",
            "La carpeta no contiene archivos para dividir.",
        )
        return None

    dialog = SplitFolderDialog(total_files, parent)
    if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
        return None

    parts_count = dialog.get_parts_count()
    progress_dialog = QtWidgets.QProgressDialog(
        f"Dividiendo '{target_folder.name}'...",
        "Cancelar",
        0,
        total_files,
        parent,
    )
    progress_dialog.setWindowTitle("Procesando división")
    progress_dialog.setWindowModality(Qt.WindowModality.ApplicationModal)
    progress_dialog.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
    progress_dialog.setAutoClose(True)
    progress_dialog.setAutoReset(False)


    thread = QtCore.QThread(parent)
    worker = SplitFolderWorker(
        target_folder,
        parts_count,
        files=files,
    )
    worker.moveToThread(thread)
    task_ref = (thread, worker, progress_dialog)
    controller = SplitFolderTaskController(
        thread,
        worker,
        progress_dialog,
        task_ref,
        parent,
    )
    task_ref = (thread, worker, progress_dialog, controller)
    controller.task_ref = task_ref
    _ACTIVE_SPLIT_TASKS.add(task_ref)

    thread.started.connect(worker.do_work)
    # Event.set() is thread-safe and runs immediately on the GUI thread; it
    # avoids queueing cancellation behind the worker's long-running do_work().
    progress_dialog.canceled.connect(worker._cancel_event.set)
    worker.progress_changed.connect(controller.on_progress)
    worker.error_signal.connect(controller.on_error)
    worker.finished_signal.connect(controller.on_finished)
    thread.finished.connect(controller.on_thread_finished)
    thread.finished.connect(worker.deleteLater)
    thread.finished.connect(thread.deleteLater)
    thread.finished.connect(controller.deleteLater)

    progress_dialog.show()
    thread.start()
    return thread
