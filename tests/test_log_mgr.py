import logging
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PyQt6 import QtCore

import log_mgr


class TestLogManager(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtCore.QCoreApplication.instance() or QtCore.QCoreApplication([])

    def setUp(self):
        with log_mgr._log_lock:
            log_mgr._log_history.clear()
            log_mgr._last_thread_log.clear()

    def test_handler_emits_locally_without_watchdog_socket_calls(self):
        signals = log_mgr.LogSignals()
        received = []
        signals.new_log.connect(lambda level, message: received.append((level, message)))
        handler = log_mgr.QtLogHandler(signals)
        handler.setFormatter(logging.Formatter("%(message)s"))

        record = logging.LogRecord(
            "catch_etude.test", logging.INFO, "test.py", 1, "local log", (), None
        )
        record.threadName = "Worker-1"
        handler.emit(record)

        self.assertEqual(received, [("INFO", "local log")])
        self.assertEqual(log_mgr.get_log_history()[-1], ("INFO", "local log"))
        self.assertEqual(log_mgr.get_thread_log_snapshot()["Worker-1"], "local log")
        self.assertFalse(hasattr(handler, "_send_to_watchdog"))

    def test_history_is_bounded_and_returned_as_a_snapshot(self):
        signals = log_mgr.LogSignals()
        handler = log_mgr.QtLogHandler(signals)
        handler.setFormatter(logging.Formatter("%(message)s"))

        for index in range(log_mgr.MAX_LOG_HISTORY + 25):
            record = logging.LogRecord(
                "catch_etude.test", logging.INFO, "test.py", 1,
                f"message-{index}", (), None,
            )
            record.threadName = "Worker"
            handler.emit(record)

        history = log_mgr.get_log_history()
        self.assertEqual(len(history), log_mgr.MAX_LOG_HISTORY)
        self.assertEqual(history[0][1], "message-25")
        history.clear()
        self.assertEqual(len(log_mgr.get_log_history()), log_mgr.MAX_LOG_HISTORY)

    def test_previous_crash_report_is_logged_and_consumed(self):
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "crash.txt"
            report.write_text("previous traceback", encoding="utf-8")
            with patch("log_mgr.logging.error") as log_error:
                consumed = log_mgr.consume_previous_crash_report(report)

        self.assertTrue(consumed)
        self.assertFalse(report.exists())
        log_error.assert_called_once()
        self.assertIn("CRASH DETECTED", log_error.call_args.args[0])
        self.assertIn("previous traceback", log_error.call_args.args[1])


if __name__ == "__main__":
    unittest.main()
