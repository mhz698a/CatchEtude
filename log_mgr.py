"""
Local log capture for CatchEtude.
Captura local de registros para la interfaz de CatchEtude.
"""
from collections import deque
import functools
import logging
from pathlib import Path
import threading
import traceback

from PyQt6.QtCore import QObject, pyqtSignal

CHARS_LEVEL = 25
PLUGINS_LEVEL = 22
OVERWORLD_LEVEL = 21
MAX_LOG_HISTORY = 5000
MAX_THREAD_LOGS = 256

logging.addLevelName(CHARS_LEVEL, "CHARS")
logging.addLevelName(PLUGINS_LEVEL, "PLUGINS")
logging.addLevelName(OVERWORLD_LEVEL, "OVERWORLD")


class LogSignals(QObject):
    """Qt signals consumed by the in-process log viewer."""
    new_log = pyqtSignal(str, str)


_log_lock = threading.RLock()
_log_history = deque(maxlen=MAX_LOG_HISTORY)
_last_thread_log = {}


def get_log_history() -> list[tuple[str, str]]:
    """Return a stable snapshot of recent application log records."""
    with _log_lock:
        return list(_log_history)


def get_thread_log_snapshot() -> dict[str, str]:
    """Return a thread-safe snapshot of the most recent log per thread."""
    with _log_lock:
        return dict(_last_thread_log)


class QtLogHandler(logging.Handler):
    """Capture log records locally without synchronous socket communication."""

    def __init__(self, signals: LogSignals):
        super().__init__()
        self.signals = signals

    def emit(self, record: logging.LogRecord) -> None:
        try:
            message = self.format(record)
            level = "INFO"
            if record.levelno >= logging.ERROR:
                level = "ERROR"
                if record.exc_info:
                    message += "\n" + "".join(
                        traceback.format_exception(*record.exc_info)
                    )
            elif record.levelno >= logging.WARNING:
                level = "WARN"
            elif record.levelno == CHARS_LEVEL:
                level = "CHARS"
            elif (
                record.name.startswith("plugin")
                or record.levelno == PLUGINS_LEVEL
                or "[Plugin:" in message
            ):
                level = "PLUGINS"
            elif (
                record.name.startswith("overworld")
                or record.levelno == OVERWORLD_LEVEL
            ):
                level = "OVERWORLD"

            with _log_lock:
                _log_history.append((level, message))
                _last_thread_log[record.threadName] = message
                if len(_last_thread_log) > MAX_THREAD_LOGS:
                    _last_thread_log.pop(next(iter(_last_thread_log)), None)

            # Cross-thread Qt delivery is queued automatically. The receiver only
            # appends to a bounded queue; widget updates are batched on the GUI timer.
            self.signals.new_log.emit(level, message)
        except Exception:
            self.handleError(record)


log_signals = LogSignals()


def log_char(message: str) -> None:
    logging.log(CHARS_LEVEL, message)


def safe_thread_logger(process_name: str):
    """Log background exceptions with their traceback through the local pipeline."""
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            try:
                return func(*args, **kwargs)
            except Exception as exc:
                logging.error(
                    "[%s] Critical error in background thread/task: %s\n%s",
                    process_name,
                    exc,
                    traceback.format_exc(),
                )
                return None
        return wrapper
    return decorator


def log_plugin(message: str) -> None:
    logging.log(PLUGINS_LEVEL, message)


def log_overworld(message: str) -> None:
    logging.log(OVERWORLD_LEVEL, message)


def setup_logging(log_path) -> None:
    """Install file, local-Qt, and stream handlers without duplicate handlers."""
    logger = logging.getLogger()
    logger.setLevel(logging.DEBUG)

    for handler in tuple(logger.handlers):
        if getattr(handler, "_catch_etude_managed", False):
            logger.removeHandler(handler)
            handler.close()

    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s: %(message)s")
    )
    file_handler._catch_etude_managed = True
    logger.addHandler(file_handler)

    qt_handler = QtLogHandler(log_signals)
    qt_handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s: %(message)s")
    )
    qt_handler._catch_etude_managed = True
    logger.addHandler(qt_handler)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(
        logging.Formatter("%(levelname)s: %(message)s")
    )
    stream_handler._catch_etude_managed = True
    logger.addHandler(stream_handler)


def consume_previous_crash_report(report_path) -> bool:
    """Log a previous crash report and remove it after it has been read."""
    path = Path(report_path)
    try:
        if not path.is_file():
            return False
        crash_data = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return False
    except OSError:
        logging.exception("Could not read previous crash report: %s", path)
        return False

    logging.error("CRASH DETECTED IN MAIN PROCESS:\n%s", crash_data)
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    except OSError:
        logging.exception("Could not remove consumed crash report: %s", path)
    return True
