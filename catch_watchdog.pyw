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

MAX_AUTOMATIC_RESTART_ATTEMPTS = 3
STABLE_RUNTIME_RESET_MS = 120_000
RESTART_STATE_PATH = Path(config.APPDATA_DIR) / "watchdog_restart_state.json"


def _automatic_restart_enabled() -> bool:
    """Read the current preference so Settings changes apply to the running Watchdog."""
    try:
        settings = config.load_settings()
        return settings.get("AUTO_RESTART_ON_ERROR", False) is True
    except Exception:
        logging.getLogger("watchdog").exception(
            "Could not read automatic restart preference; keeping recovery disabled"
        )
        return False


def _load_restart_attempts() -> int:
    """Load the consecutive recovery count, failing closed on corrupted state."""
    if not RESTART_STATE_PATH.exists():
        return 0
    try:
        payload = json.loads(RESTART_STATE_PATH.read_text(encoding="utf-8"))
        attempts = int(payload.get("attempts", 0))
        return max(0, min(attempts, MAX_AUTOMATIC_RESTART_ATTEMPTS))
    except Exception:
        logging.getLogger("watchdog").exception(
            "Could not read automatic restart state; treating the retry limit as exhausted"
        )
        return MAX_AUTOMATIC_RESTART_ATTEMPTS


def _store_restart_attempts(attempts: int) -> bool:
    """Atomically persist a consecutive automatic restart count."""
    temporary_path = RESTART_STATE_PATH.with_name(
        RESTART_STATE_PATH.name + ".tmp"
    )
    try:
        RESTART_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        temporary_path.write_text(
            json.dumps({"attempts": int(attempts)}, ensure_ascii=False),
            encoding="utf-8",
        )
        temporary_path.replace(RESTART_STATE_PATH)
        return True
    except Exception:
        logging.getLogger("watchdog").exception(
            "Could not persist automatic restart state"
        )
        try:
            temporary_path.unlink(missing_ok=True)
        except Exception:
            logging.getLogger("watchdog").debug(
                "Could not remove temporary automatic restart state",
                exc_info=True,
            )
        return False


def _clear_restart_attempts() -> None:
    try:
        RESTART_STATE_PATH.unlink(missing_ok=True)
    except Exception:
        logging.getLogger("watchdog").exception(
            "Could not clear automatic restart state"
        )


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

        self._stable_runtime_timer = QtCore.QTimer(self)
        self._stable_runtime_timer.setSingleShot(True)
        self._stable_runtime_timer.setInterval(STABLE_RUNTIME_RESET_MS)
        self._stable_runtime_timer.timeout.connect(
            self._reset_restart_attempts_after_stable_runtime
        )
        self._stable_runtime_timer.start()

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
        if not _automatic_restart_enabled():
            log_watchdog(
                "Automatic restart is disabled in Settings; no recovery attempt will be made."
            )
            _clear_restart_attempts()
        else:
            attempts = _load_restart_attempts()
            if attempts >= MAX_AUTOMATIC_RESTART_ATTEMPTS:
                log_watchdog(
                    "Automatic restart limit reached "
                    f"({MAX_AUTOMATIC_RESTART_ATTEMPTS}/{MAX_AUTOMATIC_RESTART_ATTEMPTS}); "
                    "leaving CatchEtude stopped."
                )
            else:
                next_attempt = attempts + 1
                if _store_restart_attempts(next_attempt):
                    log_watchdog(
                        f"Launching automatic recovery attempt "
                        f"{next_attempt}/{MAX_AUTOMATIC_RESTART_ATTEMPTS}."
                    )
                    if not self._launch_restart(next_attempt):
                        _store_restart_attempts(attempts)
                else:
                    log_watchdog(
                        "Automatic restart cancelled because the retry count could not be saved safely."
                    )

        self._cleanup()
        QtCore.QCoreApplication.quit()

    def _reset_restart_attempts_after_stable_runtime(self) -> None:
        attempts = _load_restart_attempts()
        if attempts:
            _clear_restart_attempts()
            log_watchdog(
                "CatchEtude remained stable; automatic restart counter reset."
            )

    def _cleanup(self) -> None:
        if self._closing:
            return
        self._closing = True
        self._stop_event.set()
        self._stable_runtime_timer.stop()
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

    def _launch_restart(self, attempt: int) -> bool:
        if self._restart_sent:
            return False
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
            log_watchdog(
                f"Restart helper launched for automatic recovery attempt "
                f"{attempt}/{MAX_AUTOMATIC_RESTART_ATTEMPTS}."
            )
            return True
        except Exception:
            self._restart_sent = False
            logging.getLogger("watchdog").exception("Failed to launch restart helper")
            return False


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
