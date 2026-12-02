"""
GUI Runner and Non-Modal Progress Dialog for PDF Operations in CatchEtude.
Ejecutor GUI y diálogo de progreso no modal para operaciones de PDF en CatchEtude.
"""

import logging
import shutil
import tempfile
import time
from pathlib import Path
from typing import List, Optional

from PyQt6 import QtCore, QtWidgets
from PyQt6.QtCore import Qt, QThread, pyqtSignal, pyqtSlot

import config
from utils import resolve_duplicate


# Conversion engines are imported inside PDFWorkerThread.run() only when a task is requested.

# A non-modal QDialog is not kept alive by Qt after the local Python reference
# disappears.  Keep active tasks here until their dialog is destroyed.
_ACTIVE_PDF_DIALOGS = set()


class PDFWorkerThread(QThread):
    """
    Background worker thread executing PDF tasks without freezing the GUI.
    """
    progress_updated = pyqtSignal(int, int, str, bool)  # current, total, detail, indeterminate
    finished_success = pyqtSignal(list, list)  # produced_files in temp, warning_messages
    finished_error = pyqtSignal(str)
    cancelled = pyqtSignal()

    def __init__(
        self,
        task_type: str,
        files: List[Path],
        dpi: int = 150,
        parent: Optional[QtCore.QObject] = None
    ):
        super().__init__(parent)
        self.task_type = task_type
        self.files = files
        self.dpi = dpi
        self._is_cancelled = False

    def request_cancellation(self):
        self._is_cancelled = True

    def _check_cancelled(self) -> bool:
        return self._is_cancelled

    def cleanup_temp(self):
        if hasattr(self, "temp_dir_obj") and self.temp_dir_obj:
            try:
                self.temp_dir_obj.cleanup()
            except Exception as e:
                logging.debug(f"Error cleaning up temp directory: {e}")
            self.temp_dir_obj = None

    def run(self):
        self.temp_dir_obj = tempfile.TemporaryDirectory()
        temp_dir = Path(self.temp_dir_obj.name)

        try:
            warnings: List[str] = []
            produced_temp_files: List[Path] = []
            if self.task_type in {"imgs_to_pdf", "pdf_to_jpeg", "extract_images", "merge_pdfs"}:
                import pdf_tools_mgr
                file_conversion_mgr = None
            else:
                import file_conversion_mgr
                pdf_tools_mgr = None

            def _progress(cur, tot, message=None, indeterminate=False):
                detail = message or f"Procesando {self.task_type}…"
                self.progress_updated.emit(int(cur), int(tot), str(detail), bool(indeterminate))

            task_labels = {
                "imgs_to_pdf": "Preparando imágenes para PDF…",
                "pdf_to_jpeg": "Preparando renderizado de páginas PDF…",
                "extract_images": "Analizando imágenes incrustadas en PDF…",
                "merge_pdfs": "Preparando unión de documentos PDF…",
                "images_to_ico": "Convirtiendo imágenes a ICO…",
                "images_to_png": "Convirtiendo imágenes a PNG…",
                "images_to_jpg": "Convirtiendo imágenes a JPG…",
                "svg_to_png": "Renderizando SVG como PNG…",
                "svg_to_ico": "Renderizando SVG como ICO…",
                "audio_to_mp3": "Preparando conversión de audio a MP3…",
                "word_to_pdf": "Iniciando conversión de Word a PDF en segundo plano…",
            }
            _progress(0, max(1, len(self.files)), task_labels.get(self.task_type, "Preparando conversión…"), True)

            if self.task_type == "imgs_to_pdf":
                out_file = pdf_tools_mgr.images_to_pdf(
                    self.files,
                    temp_dir,
                    cancel_check=self._check_cancelled,
                    progress_cb=_progress
                )
                produced_temp_files.append(out_file)

            elif self.task_type == "pdf_to_jpeg":
                produced_temp_files = pdf_tools_mgr.pdf_to_jpeg(
                    self.files,
                    temp_dir,
                    dpi=self.dpi,
                    cancel_check=self._check_cancelled,
                    progress_cb=_progress
                )

            elif self.task_type == "extract_images":
                produced_temp_files, warnings = pdf_tools_mgr.extract_pdf_images(
                    self.files,
                    temp_dir,
                    cancel_check=self._check_cancelled,
                    progress_cb=_progress
                )

            elif self.task_type == "merge_pdfs":
                out_file = pdf_tools_mgr.merge_pdfs(
                    self.files,
                    temp_dir,
                    cancel_check=self._check_cancelled,
                    progress_cb=_progress
                )
                produced_temp_files.append(out_file)


            elif self.task_type in {
                "images_to_ico",
                "images_to_png",
                "images_to_jpg",
                "svg_to_png",
                "svg_to_ico",
                "audio_to_mp3",
                "word_to_pdf",
            }:
                produced_temp_files, warnings = file_conversion_mgr.run_file_conversion(
                    self.task_type,
                    self.files,
                    temp_dir,
                    cancel_check=self._check_cancelled,
                    progress_cb=_progress,
                )

            else:
                raise ValueError(f"Unknown PDF task type: {self.task_type}")

            if self._is_cancelled:
                self.cancelled.emit()
                return

            # Publish completed outputs from the worker thread. A cross-volume
            # move may copy large files and must never block CatchEtude's UI.
            published_files: List[Path] = []
            if produced_temp_files:
                downloads_dir = Path(config.DOWNLOADS)
                downloads_dir.mkdir(parents=True, exist_ok=True)
                total_outputs = len(produced_temp_files)
                _progress(0, total_outputs, "Guardando resultados en Descargas…", True)

                for index, source_path in enumerate(produced_temp_files, start=1):
                    if not source_path.exists():
                        continue
                    try:
                        destination_path = resolve_duplicate(
                            downloads_dir / source_path.name
                        )
                        shutil.move(str(source_path), str(destination_path))
                        published_files.append(destination_path)
                    except Exception as exc:
                        logging.exception("Failed to publish conversion output %s", source_path)
                        warnings.append(f"{source_path.name}: no se pudo guardar en Descargas: {exc}")
                    _progress(
                        index,
                        total_outputs,
                        f"Guardando resultados ({index}/{total_outputs})…",
                        False,
                    )

            self.finished_success.emit(published_files, warnings)

        except InterruptedError:
            logging.info("PDF task cancelled by user")
            self.cancelled.emit()
        except Exception as e:
            logging.exception("Error executing PDF task in worker thread")
            if not self._is_cancelled:
                self.finished_error.emit(str(e))
            else:
                self.cancelled.emit()
        finally:
            # Note: TemporaryDirectory will be cleaned up on deletion
            pass


class PDFProgressDialog(QtWidgets.QDialog):
    """
    Non-modal progress dialog allowing CatchEtude to remain interactive.
    """
    def __init__(self, title: str, task_type: str, files: List[Path], parent: Optional[QtWidgets.QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(380)
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowType.WindowContextHelpButtonHint)

        self.task_type = task_type
        self.files = files
        self.worker: Optional[PDFWorkerThread] = None
        self._close_after_worker_stops = False
        self._started_at = None

        self._build_ui()

    def _build_ui(self):
        layout = QtWidgets.QVBoxLayout(self)

        self.lbl_status = QtWidgets.QLabel("Preparando conversión…")
        self.lbl_status.setWordWrap(True)
        layout.addWidget(self.lbl_status)

        self.lbl_elapsed = QtWidgets.QLabel("Tiempo transcurrido: 0 s")
        self.lbl_elapsed.setAlignment(Qt.AlignmentFlag.AlignRight)
        layout.addWidget(self.lbl_elapsed)

        self._elapsed_timer = QtCore.QTimer(self)
        self._elapsed_timer.setInterval(1000)
        self._elapsed_timer.timeout.connect(self._update_elapsed_time)

        self.progress_bar = QtWidgets.QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        layout.addWidget(self.progress_bar)

        btn_layout = QtWidgets.QHBoxLayout()
        btn_layout.addStretch()
        self.btn_cancel = QtWidgets.QPushButton("Cancelar")
        self.btn_cancel.clicked.connect(self._on_cancel_clicked)
        btn_layout.addWidget(self.btn_cancel)

        layout.addLayout(btn_layout)

    def start_task(self, dpi: int = 150):
        self._started_at = time.monotonic()
        self._elapsed_timer.start()
        self._update_elapsed_time()
        self._on_progress_updated(
            0,
            max(1, len(self.files)),
            "Preparando el trabajo en el hilo secundario…",
            True,
        )

        self.worker = PDFWorkerThread(self.task_type, self.files, dpi=dpi, parent=self)
        self.worker.progress_updated.connect(self._on_progress_updated)
        self.worker.finished_success.connect(self._on_finished_success)
        self.worker.finished_error.connect(self._on_finished_error)
        self.worker.cancelled.connect(self._on_cancelled)
        # Result signals can be delivered just before QThread has fully exited.
        # Closing this dialog in a result slot would then destroy its child
        # worker prematurely and abort the host application ("QThread: Destroyed
        # while thread is still running").
        self.worker.finished.connect(self._close_after_worker_finished)
        self.show()
        self.worker.start()

    def _update_elapsed_time(self):
        if self._started_at is None:
            return
        elapsed = max(0, int(time.monotonic() - self._started_at))
        minutes, seconds = divmod(elapsed, 60)
        display = f"{minutes} min {seconds} s" if minutes else f"{seconds} s"
        self.lbl_elapsed.setText(f"Tiempo transcurrido: {display}")

    @pyqtSlot(int, int, str, bool)
    def _on_progress_updated(
        self,
        cur: int,
        tot: int,
        message: str,
        indeterminate: bool = False,
    ):
        self.lbl_status.setText(message)
        if message.startswith("Guardando resultados en Descargas"):
            self.btn_cancel.setEnabled(False)
        if indeterminate:
            self.progress_bar.setRange(0, 0)
            return

        self.progress_bar.setRange(0, 100)
        if tot > 0:
            value = max(0, min(100, int((cur / tot) * 100)))
            self.progress_bar.setValue(value)

    @pyqtSlot(list, list)
    def _on_finished_success(self, output_files: List[Path], warnings: List[str]):
        # Outputs have already been moved to Downloads by PDFWorkerThread.
        # The GUI thread only updates the dialog and releases temporary storage.
        moved_count = sum(1 for output_path in output_files if Path(output_path).is_file())

        if self.worker:
            self.worker.cleanup_temp()

        # Handle UI notifications on main thread
        if self.task_type == "extract_images" and moved_count == 0 and not warnings:
            QtWidgets.QMessageBox.information(
                self.parentWidget(),
                "Extraer imágenes",
                "No se encontraron imágenes incrustadas en el PDF."
            )
        elif warnings:
            warn_msg = "\n".join(warnings)
            QtWidgets.QMessageBox.warning(
                self.parentWidget(),
                "Conversión finalizada con advertencias",
                f"Archivos guardados en Descargas: {moved_count}\n\n{warn_msg}"
            )
        elif moved_count == 0:
            QtWidgets.QMessageBox.information(
                self.parentWidget(),
                "Conversión",
                "No se generaron archivos."
            )

        self._elapsed_timer.stop()
        self._close_when_worker_has_stopped()

    @pyqtSlot(str)
    def _on_finished_error(self, err_msg: str):
        self._elapsed_timer.stop()
        if self.worker:
            self.worker.cleanup_temp()
        QtWidgets.QMessageBox.critical(
            self.parentWidget(),
            "Error en conversión",
            f"No se pudo completar la operación:\n{err_msg}"
        )
        self._close_when_worker_has_stopped()

    @pyqtSlot()
    def _on_cancelled(self):
        self._elapsed_timer.stop()
        if self.worker:
            self.worker.cleanup_temp()
        self._close_when_worker_has_stopped()

    def _close_when_worker_has_stopped(self):
        """Close only after the QThread has stopped and can be safely deleted."""
        if self.worker and self.worker.isRunning():
            self._close_after_worker_stops = True
            return
        self.close()

    def _close_after_worker_finished(self):
        if self._close_after_worker_stops:
            self.close()

    def _on_cancel_clicked(self):
        if self.worker and self.worker.isRunning():
            self.lbl_status.setText(
                "Cancelación solicitada. Se está esperando a que termine la fase "
                "actual; Microsoft Word/FFmpeg pueden necesitar unos segundos para cerrarse…"
            )
            self.progress_bar.setRange(0, 0)
            self.btn_cancel.setEnabled(False)
            self.worker.request_cancellation()

    def closeEvent(self, event):
        if self.worker and self.worker.isRunning():
            # Do not destroy a QThread child while COM or FFmpeg is still running.
            # Word's synchronous SaveAs2 call cannot be interrupted safely mid-call.
            self._close_after_worker_stops = True
            self.worker.request_cancellation()
            self.btn_cancel.setEnabled(False)
            self.lbl_status.setText(
                "Cierre solicitado. La operación finalizará o cancelará su fase activa "
                "antes de cerrar esta ventana…"
            )
            self._elapsed_timer.start()
            event.ignore()
            return

        self._elapsed_timer.stop()
        event.accept()


def run_pdf_task(
    parent_widget: Optional[QtWidgets.QWidget],
    task_type: str,
    files: List[Path],
    title: str
):
    """
    Launches non-modal PDF operation dialog and background worker.
    """
    dpi = getattr(config, "PDF_DPI", 150)
    dialog = PDFProgressDialog(title, task_type, files, parent=parent_widget)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    _ACTIVE_PDF_DIALOGS.add(dialog)
    dialog.destroyed.connect(lambda *_: _ACTIVE_PDF_DIALOGS.discard(dialog))
    dialog.start_task(dpi=dpi)
    return dialog


# Tray actions formerly supplied by the PDF Tools plugin. These are plain
# task definitions consumed directly by CatchEtude's native tray menu.
PDF_TASK_DEFINITIONS = {
    "imgs_to_pdf": {
        "label": "IMGs a PDF",
        "title": "IMGs a PDF",
        "file_filter": "Imágenes (*.jpg *.jpeg *.png *.webp *.bmp *.tif *.tiff)",
        "dialog_title": "Seleccionar imágenes",
    },
    "pdf_to_jpeg": {
        "label": "PDF a JPEG",
        "title": "Páginas a JPG",
        "file_filter": "Archivos PDF (*.pdf)",
        "dialog_title": "Seleccionar PDFs",
    },
    "extract_images": {
        "label": "Extraer imágenes de PDF",
        "title": "Extraer imágenes de PDF",
        "file_filter": "Archivos PDF (*.pdf)",
        "dialog_title": "Seleccionar PDFs",
    },
    "merge_pdfs": {
        "label": "Unir PDFs",
        "title": "Unir PDFs",
        "file_filter": "Archivos PDF (*.pdf)",
        "dialog_title": "Seleccionar PDFs",
    },
    "images_to_ico": {
        "label": "Imagen a ICO",
        "title": "Imágenes a ICO",
        "file_filter": "Todos los archivos (*)",
        "dialog_title": "Seleccionar imágenes",
    },
    "images_to_png": {
        "label": "Imagen a PNG",
        "title": "Imágenes a PNG",
        "file_filter": "Todos los archivos (*)",
        "dialog_title": "Seleccionar imágenes",
    },
    "images_to_jpg": {
        "label": "Imagen a JPG",
        "title": "Imágenes a JPG",
        "file_filter": "Todos los archivos (*)",
        "dialog_title": "Seleccionar imágenes",
    },
    "svg_to_png": {
        "label": "SVG a PNG",
        "title": "SVG a PNG",
        "file_filter": "Archivos SVG (*.svg)",
        "dialog_title": "Seleccionar SVG",
    },
    "svg_to_ico": {
        "label": "SVG a ICO",
        "title": "SVG a ICO",
        "file_filter": "Archivos SVG (*.svg)",
        "dialog_title": "Seleccionar SVG",
    },
    "audio_to_mp3": {
        "label": "Audio a MP3",
        "title": "Audio a MP3",
        "file_filter": "Todos los archivos (*)",
        "dialog_title": "Seleccionar archivos de audio",
    },
    "word_to_pdf": {
        "label": "Word a PDF",
        "title": "Word a PDF",
        "file_filter": "Documentos Word (*.doc *.docx *.docm *.dot *.dotx *.dotm *.rtf)",
        "dialog_title": "Seleccionar documentos Word",
    },
}


def run_pdf_task_from_dialog(
    parent_widget: Optional[QtWidgets.QWidget],
    task_type: str,
):
    """Open the appropriate multi-file picker and launch a native background task."""
    from PyQt6.QtWidgets import QFileDialog

    definition = PDF_TASK_DEFINITIONS.get(task_type)
    if definition is None:
        raise ValueError(f"Unsupported PDF task type: {task_type}")

    files, _selected_filter = QFileDialog.getOpenFileNames(
        parent_widget,
        definition["dialog_title"],
        str(config.DOWNLOADS),
        definition["file_filter"],
    )
    if not files:
        return None

    return run_pdf_task(
        parent_widget,
        task_type,
        [Path(file_path) for file_path in files],
        definition["title"],
    )
