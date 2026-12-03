"""
Lightweight external process monitor for CatchEtude.
Monitor externo y ligero del proceso principal de CatchEtude.
"""
import ctypes
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import subprocess
import sys
import threading

import win32api
import win32event
from PyQt6 import QtCore, QtNetwork

import config

WATCHDOG_NAME = "CatchEtudeWatchdog"
# Retain the historical local socket name for upgrade/shutdown compatibility.
CONTROL_SERVER_NAME = "CatchEtudeLogServer"
ERROR_ALREADY_EXISTS = 183
MONITOR_POLL_MS = 250


def _configure_watchdog_logging() -> None:
    """Write bounded diagnostics without creating a GUI or forwarding app logs."""
    logger = logging.getLogger("watchdog")
    logger.setLevel(logging.INFO)
    if any(getattr(handler, "_catch_etude_watchdog", False) for handler in logger.handlers):
        return
    handler = RotatingFileHandler(
        Path(config.LOG_DIR) / "watchdog.log",
        maxBytes=1024 * 1024,
        backupCount=2,
        encoding="utf-8",
    )
    handler._catch_etude_watchdog = True
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s: %(message)s"))
    logger.addHandler(handler)


def log_watchdog(message: str) -> None:
    logging.getLogger("watchdog").info("%s", message)


class ProcessMonitorThread(QtCore.QThread):
    """Wait for the main application mutex using bounded, cancellable waits."""

    main_process_terminated = QtCore.pyqtSignal()

    def __init__(self, stop_event: threading.Event, parent=None):
        super().__init__(parent)
        self._stop_event = stop_event

    def run(self) -> None:
        handle = None
        try:
            handle = win32event.OpenMutex(
                win32event.SYNCHRONIZE, False, config.APP_NAME
            )
        except Exception as exc:
            if not self._stop_event.is_set():
                log_watchdog(f"Main application mutex is unavailable: {exc}")
                self.main_process_terminated.emit()
            return

        try:
            wait_abandoned = getattr(win32event, "WAIT_ABANDONED_0", 0x80)
            while not self._stop_event.is_set():
                result = win32event.WaitForSingleObject(handle, MONITOR_POLL_MS)
                if result == win32event.WAIT_TIMEOUT:
                    continue
                if result in (win32event.WAIT_OBJECT_0, wait_abandoned):
                    if not self._stop_event.is_set():
                        log_watchdog("Main process mutex released; process terminated.")
                        self.main_process_terminated.emit()
                    return
                if not self._stop_event.is_set():
                    log_watchdog(f"Unexpected mutex wait result {result}; restarting.")
                    self.main_process_terminated.emit()
                return
        except Exception:
            if not self._stop_event.is_set():
                logging.getLogger("watchdog").exception(
                    "Error while monitoring the main application mutex"
                )
                self.main_process_terminated.emit()
        finally:
            if handle:
                try:
                    win32api.CloseHandle(handle)
                except Exception:
                    logging.getLogger("watchdog").exception(
                        "Could not close the main application mutex handle"
                    )


class WatchdogService(QtCore.QObject):
    """Control endpoint and automatic restart for unexpected main-process exits."""

    def __init__(self):
        super().__init__()
        self._closing = False
        self._restart_sent = False
        self._stop_event = threading.Event()

        self.server = QtNetwork.QLocalServer(self)
        self.server.newConnection.connect(self._on_new_connection)
        QtNetwork.QLocalServer.removeServer(CONTROL_SERVER_NAME)
        if not self.server.listen(CONTROL_SERVER_NAME):
            log_watchdog(
                f"Watchdog control endpoint could not start: {self.server.errorString()}"
            )

        self.monitor_thread = ProcessMonitorThread(self._stop_event, self)
        self.monitor_thread.main_process_terminated.connect(
            self._on_main_process_terminated
        )
        self.monitor_thread.start()

        app = QtCore.QCoreApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._cleanup)
        log_watchdog("Watchdog started; monitoring CatchEtude.")

    def _on_new_connection(self) -> None:
        while self.server.hasPendingConnections():
            socket = self.server.nextPendingConnection()
            socket.readyRead.connect(lambda current=socket: self._read_socket(current))
            socket.disconnected.connect(socket.deleteLater)

    def _send_response(self, socket, status: str) -> None:
        try:
            socket.write(json.dumps({"status": status}).encode("utf-8"))
            socket.waitForBytesWritten(250)
        except Exception:
            logging.getLogger("watchdog").exception(
                "Could not send a Watchdog control response"
            )
        finally:
            socket.disconnectFromServer()

    def _read_socket(self, socket) -> None:
        raw = socket.readAll().data().decode("utf-8", errors="replace")
        try:
            message = json.loads(raw)
            command = message.get("cmd")
            if command == "ping":
                self._send_response(socket, "ok")
                return
            if command == "quit":
                log_watchdog("Received orderly shutdown request.")
                self._send_response(socket, "ok")
                self._cleanup()
                QtCore.QCoreApplication.quit()
                return
            log_watchdog(f"Ignoring unsupported control command: {command!r}")
            self._send_response(socket, "unsupported")
        except (json.JSONDecodeError, AttributeError, TypeError):
            log_watchdog("Received an invalid control message.")
            self._send_response(socket, "invalid")
        except Exception:
            logging.getLogger("watchdog").exception(
                "Error processing a Watchdog control message"
            )
            self._send_response(socket, "error")

    @QtCore.pyqtSlot()
    def _on_main_process_terminated(self) -> None:
        if self._closing or self._restart_sent:
            return
        log_watchdog("Unexpected main process termination detected.")
        self._launch_restart()
        self._cleanup()
        QtCore.QCoreApplication.quit()

    def _cleanup(self) -> None:
        if self._closing:
            return
        self._closing = True
        self._stop_event.set()
        try:
            if self.server.isListening():
                self.server.close()
        except Exception:
            logging.getLogger("watchdog").exception(
                "Could not close the Watchdog control endpoint"
            )
        try:
            QtNetwork.QLocalServer.removeServer(CONTROL_SERVER_NAME)
        except Exception:
            logging.getLogger("watchdog").exception(
                "Could not remove the Watchdog control endpoint"
            )
        if self.monitor_thread.isRunning() and not self.monitor_thread.wait(1500):
            log_watchdog("Monitor thread did not stop within 1.5 seconds.")
        log_watchdog("Watchdog stopped.")

    def _pythonw_executable(self) -> str:
        executable = Path(sys.executable)
        if executable.name.lower() == "python.exe":
            candidate = executable.with_name("pythonw.exe")
            if candidate.exists():
                return str(candidate)
        return sys.executable

    def _launch_restart(self) -> None:
        if self._restart_sent:
            return
        self._restart_sent = True
        try:
            main_script = str(Path(__file__).resolve().parent / "catchetude.pyw")
            subprocess.Popen(
                [
                    self._pythonw_executable(),
                    config.RESTART_APP_DIR,
                    str(os.getpid()),
                    main_script,
                ],
                creationflags=0x00000010,
            )
            log_watchdog("Restart helper launched.")
        except Exception:
            logging.getLogger("watchdog").exception("Failed to launch restart helper")


def main() -> None:
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(config.MYAPPID)
    except Exception:
        logging.getLogger("watchdog").debug(
            "Could not set the Watchdog AppUserModelID", exc_info=True
        )

    _configure_watchdog_logging()
    mutex = win32event.CreateMutex(None, False, WATCHDOG_NAME)
    if win32api.GetLastError() == ERROR_ALREADY_EXISTS:
        win32api.CloseHandle(mutex)
        return

    app = QtCore.QCoreApplication(sys.argv)
    service = WatchdogService()
    exit_code = app.exec()
    service._cleanup()
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
