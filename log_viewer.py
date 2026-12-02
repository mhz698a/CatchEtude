"""
In-process log viewer for CatchEtude.
Visor de registros integrado en el proceso principal de CatchEtude.
"""
from collections import deque
import threading

from PyQt6.QtCore import pyqtSlot, QTimer
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (
    QHeaderView,
    QPlainTextEdit,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

import config
from log_mgr import get_log_history, get_thread_log_snapshot

MAX_PENDING_LOGS = 2000
LOG_FLUSH_INTERVAL_MS = 100
THREAD_REFRESH_INTERVAL_MS = 2000


class LogViewerWindow(QWidget):
    """Display recent application log activity and live local threads."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("CatchEtude - Registros")
        self.setWindowIcon(QIcon(config.ICON_PATH))
        self.resize(800, 500)
        self._pending_logs = deque(maxlen=MAX_PENDING_LOGS)

        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        self.txt_info = self._create_log_view()
        self.txt_warn = self._create_log_view()
        self.txt_error = self._create_log_view()
        self.txt_chars = self._create_log_view()
        self.txt_plugins = self._create_log_view()
        self.txt_overworld = self._create_log_view()

        self.tabs.addTab(self.txt_info, "INFO")
        self.tabs.addTab(self.txt_warn, "WARN")
        self.tabs.addTab(self.txt_error, "ERROR")
        self.tabs.addTab(self.txt_chars, "PERSONAJES")
        self.tabs.addTab(self.txt_plugins, "PLUGINS")
        self.tabs.addTab(self.txt_overworld, "OVERWORLD")

        self.thread_table = QTableWidget()
        self.thread_table.setColumnCount(5)
        self.thread_table.setHorizontalHeaderLabels(
            ["Proceso", "ID Hilo", "Nombre", "Pila configurada", "Último registro"]
        )
        self.thread_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        self.thread_table.horizontalHeader().setSectionResizeMode(
            4, QHeaderView.ResizeMode.Stretch
        )
        self.thread_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tabs.addTab(self.thread_table, "HILOS")
        layout.addWidget(self.tabs)

        self._load_history()

        self.log_flush_timer = QTimer(self)
        self.log_flush_timer.setInterval(LOG_FLUSH_INTERVAL_MS)
        self.log_flush_timer.timeout.connect(self.flush_pending_logs)
        self.log_flush_timer.start()

        self.refresh_timer = QTimer(self)
        self.refresh_timer.setInterval(THREAD_REFRESH_INTERVAL_MS)
        self.refresh_timer.timeout.connect(self._refresh_threads)
        self.refresh_timer.start()
        self._refresh_threads()

    @staticmethod
    def _create_log_view() -> QPlainTextEdit:
        widget = QPlainTextEdit()
        widget.setReadOnly(True)
        widget.setMaximumBlockCount(1000)
        return widget

    def _widget_for_level(self, level: str) -> QPlainTextEdit:
        return {
            "INFO": self.txt_info,
            "WARN": self.txt_warn,
            "ERROR": self.txt_error,
            "CHARS": self.txt_chars,
            "PLUGINS": self.txt_plugins,
            "OVERWORLD": self.txt_overworld,
        }.get(level, self.txt_info)

    def _load_history(self) -> None:
        grouped = {}
        for level, message in get_log_history():
            grouped.setdefault(level, []).append(message)
        for level, messages in grouped.items():
            self._widget_for_level(level).appendPlainText("\n".join(messages))
        if grouped.get("ERROR"):
            self.tabs.setCurrentWidget(self.txt_error)

    @pyqtSlot(str, str)
    def enqueue_log(self, level: str, message: str) -> None:
        """Queue a record; defer widget changes to the batch timer."""
        self._pending_logs.append((level, message))

    @pyqtSlot()
    def flush_pending_logs(self) -> None:
        """Apply queued messages in batches instead of updating widgets per record."""
        if not self._pending_logs:
            return
        grouped = {}
        contains_error = False
        while self._pending_logs:
            level, message = self._pending_logs.popleft()
            grouped.setdefault(level, []).append(message)
            contains_error = contains_error or level == "ERROR"
        for level, messages in grouped.items():
            self._widget_for_level(level).appendPlainText("\n".join(messages))
        if contains_error:
            self.tabs.setCurrentWidget(self.txt_error)
            if not self.isVisible():
                self.show()
                self.raise_()
                self.activateWindow()

    def add_log(self, level: str, message: str) -> None:
        """Compatibility wrapper for callers that forward a record directly."""
        self.enqueue_log(level, message)

    def closeEvent(self, event):
        """Hide the viewer instead of closing the application-owned window."""
        event.ignore()
        self.hide()

    @pyqtSlot()
    def _refresh_threads(self) -> None:
        """Show local threads; configured stack size is not measured RAM usage."""
        try:
            stack_bytes = threading.stack_size() or (1024 * 1024)
            stack_label = f"{stack_bytes / (1024 * 1024):.2f} MB"
            last_logs = get_thread_log_snapshot()
            threads = sorted(
                threading.enumerate(),
                key=lambda thread: (thread.name.casefold(), thread.ident or 0),
            )
        except Exception:
            return
        self.thread_table.setRowCount(len(threads))
        for row, thread in enumerate(threads):
            values = (
                "CatchEtude",
                str(thread.ident or 0),
                thread.name,
                stack_label,
                last_logs.get(thread.name, "Sin registros"),
            )
            for column, value in enumerate(values):
                self.thread_table.setItem(row, column, QTableWidgetItem(value))
