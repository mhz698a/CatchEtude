"""Architecture regression tests for the lightweight external Watchdog."""

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class TestWatchdogService(unittest.TestCase):
    def setUp(self):
        self.source = (ROOT / "catch_watchdog.pyw").read_text(encoding="utf-8")

    def test_watchdog_has_no_gui_or_log_viewer_dependency(self):
        self.assertNotIn("QApplication", self.source)
        self.assertNotIn("QtWidgets", self.source)
        self.assertNotIn("LogViewerWindow", self.source)
        self.assertIn("QCoreApplication", self.source)

    def test_watchdog_keeps_a_control_only_local_endpoint(self):
        self.assertIn("QLocalServer", self.source)
        self.assertIn('command == "ping"', self.source)
        self.assertIn('command == "quit"', self.source)
        self.assertNotIn('command == "log"', self.source)
        self.assertNotIn('command == "threads"', self.source)
        self.assertNotIn('command == "show"', self.source)

    def test_monitor_uses_bounded_waits_and_a_cooperative_stop_event(self):
        self.assertIn("MONITOR_POLL_MS = 250", self.source)
        self.assertIn("WaitForSingleObject(handle, MONITOR_POLL_MS)", self.source)
        self.assertIn("self._stop_event.is_set()", self.source)
        self.assertIn("self._stop_event.set()", self.source)
        self.assertIn("main_process_terminated", self.source)

    def test_watchdog_diagnostics_use_a_rotating_file(self):
        self.assertIn("RotatingFileHandler", self.source)
        self.assertIn('"watchdog.log"', self.source)
        self.assertIn("backupCount=2", self.source)


if __name__ == "__main__":
    unittest.main()
