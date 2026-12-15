"""Standalone Newgrounds audio downloader used by CatchEtude."""

from __future__ import annotations

import ctypes
import os
import re
import sys
from pathlib import Path

from PyQt6 import QtCore, QtWidgets
from PyQt6.QtGui import QIcon

import config
from appearance_settings import configure_application_appearance
from ngd_worker import NGDownloadWorker


APP_DIR = Path(__file__).resolve().parent
ICON_PATH = APP_DIR / "assets" / "newgrounds.ico"
APP_USER_MODEL_ID = "etudetools.catch_etude.newgrounds_downloader.1.0"


def normalize_base_folder(value: str | None = None) -> str:
    """Resolve and create the fixed Downloads destination passed by CatchEtude."""
    base = Path(value).expanduser() if value else Path(config.DOWNLOADS)
    if base.exists() and base.is_file():
        base = base.parent
    base.mkdir(parents=True, exist_ok=True)
    return str(base.resolve())


class NGDownloadDialog(QtWidgets.QDialog):
    def __init__(self, base_folder: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Newgrounds Downloader")
        self.resize(640, 360)
        self.setWindowIcon(QIcon(str(ICON_PATH)))

        self.base_folder = normalize_base_folder(base_folder)
        self.worker: NGDownloadWorker | None = None
        self.thread: QtCore.QThread | None = None

        self.input_label = QtWidgets.QLabel("URL o ID:")
        self.input_edit = QtWidgets.QLineEdit()
        self.input_edit.setPlaceholderText(
            "Pega una URL de Newgrounds o solo el ID"
        )
        self.input_edit.returnPressed.connect(self.start_download)

        self.folder_label = QtWidgets.QLabel("Carpeta de destino:")
        self.folder_edit = QtWidgets.QLineEdit(self.base_folder)
        self.folder_edit.setReadOnly(True)
        self.folder_edit.setToolTip(
            "La carpeta Downloads es vigilada directamente por CatchEtude."
        )
        self.open_folder_btn = QtWidgets.QPushButton("Abrir carpeta")
        self.open_folder_btn.clicked.connect(self.open_download_folder)

        folder_row = QtWidgets.QHBoxLayout()
        folder_row.addWidget(self.folder_edit, 1)
        folder_row.addWidget(self.open_folder_btn)

        self.progress_bar = QtWidgets.QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)

        self.log_box = QtWidgets.QPlainTextEdit()
        self.log_box.setReadOnly(True)

        self.clear_logs_btn = QtWidgets.QPushButton("Limpiar logs")
        self.clear_logs_btn.clicked.connect(self.log_box.clear)

        self.download_btn = QtWidgets.QPushButton("Descargar")
        self.download_btn.clicked.connect(self.start_download)

        bottom_row = QtWidgets.QHBoxLayout()
        bottom_row.addWidget(self.clear_logs_btn)
        bottom_row.addStretch(1)
        bottom_row.addWidget(self.download_btn)

        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(self.input_label)
        layout.addWidget(self.input_edit)
        layout.addWidget(self.folder_label)
        layout.addLayout(folder_row)
        layout.addWidget(self.progress_bar)
        layout.addWidget(self.log_box, 1)
        layout.addLayout(bottom_row)

        self._log(f"Carpeta vigilada por CatchEtude: {self.base_folder}")

    def _log(self, message: str) -> None:
        self.log_box.appendPlainText(str(message))

    def _set_busy(self, busy: bool) -> None:
        self.download_btn.setEnabled(not busy)
        self.input_edit.setEnabled(not busy)
        self.open_folder_btn.setEnabled(not busy)
        self.clear_logs_btn.setEnabled(not busy)

    @staticmethod
    def extract_song_id(value: str) -> str | None:
        value = str(value or "").strip()
        if value.isdigit():
            return value

        match = re.search(
            r"(?:newgrounds\\.com)?/audio/listen/(\\d+)",
            value,
            flags=re.IGNORECASE,
        )
        return match.group(1) if match else None

    def start_download(self) -> None:
        if self.thread is not None and self.thread.isRunning():
            return

        song_id = self.extract_song_id(self.input_edit.text())
        if not song_id:
            self._log("Entrada no válida. Usa un ID numérico o una URL /audio/listen/ID.")
            return

        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self._set_busy(True)
        self._log(f"Preparando descarga del audio {song_id}...")

        self.thread = QtCore.QThread(self)
        self.worker = NGDownloadWorker(
            task_id=1,
            song_id=song_id,
            dest_path=self.base_folder,
        )
        self.worker.moveToThread(self.thread)

        self.thread.started.connect(self.worker.run)
        self.worker.started.connect(lambda: self._log("Proceso iniciado."))
        self.worker.log.connect(self._log)
        self.worker.progress.connect(self.on_progress)
        self.worker.finished.connect(self.on_finished)
        self.worker.failed.connect(self.on_failed)

        self.worker.finished.connect(self.thread.quit)
        self.worker.failed.connect(self.thread.quit)
        self.thread.finished.connect(self.worker.deleteLater)
        self.thread.finished.connect(self._on_thread_finished)
        self.thread.finished.connect(self.thread.deleteLater)

        self.thread.start()

    @QtCore.pyqtSlot(int, int)
    def on_progress(self, downloaded: int, total: int) -> None:
        if total > 0:
            self.progress_bar.setRange(0, 100)
            percentage = int((downloaded / total) * 100)
            self.progress_bar.setValue(min(100, max(0, percentage)))
        else:
            self.progress_bar.setRange(0, 0)

    @QtCore.pyqtSlot(dict)
    def on_finished(self, result: dict) -> None:
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(
            0 if result.get("cancelled") else 100
        )
        if not result.get("cancelled") and result.get("filepath"):
            self._log(f"Guardado: {result['filepath']}")
        elif result.get("cancelled"):
            self._log("Descarga cancelada.")
        self._set_busy(False)

    @QtCore.pyqtSlot(str)
    def on_failed(self, message: str) -> None:
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self._set_busy(False)
        self._log(f"Error: {message}")

    @QtCore.pyqtSlot()
    def _on_thread_finished(self) -> None:
        self.worker = None
        self.thread = None

    def open_download_folder(self) -> None:
        try:
            os.startfile(self.base_folder)
        except OSError as exc:
            self._log(f"No se pudo abrir Downloads: {exc}")

    def closeEvent(self, event) -> None:
        if self.thread is not None and self.thread.isRunning():
            self._log("Espera a que termine la descarga antes de cerrar el diálogo.")
            event.ignore()
            return
        event.accept()


def main() -> int:
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            APP_USER_MODEL_ID
        )
    except Exception:
        pass

    application = QtWidgets.QApplication(sys.argv)
    configure_application_appearance(application, config.CONFIG_PATH)
    if ICON_PATH.exists():
        application.setWindowIcon(QIcon(str(ICON_PATH)))

    base_argument = sys.argv[1] if len(sys.argv) > 1 else str(config.DOWNLOADS)
    dialog = NGDownloadDialog(normalize_base_folder(base_argument))
    dialog.show()
    return application.exec()


if __name__ == "__main__":
    raise SystemExit(main())
