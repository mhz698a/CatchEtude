"""Architecture and monitor behaviour tests for the lightweight external Watchdog."""

from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path
import threading
import unittest
from unittest.mock import patch

from PyQt6 import QtCore


ROOT = Path(__file__).resolve().parents[1]


class TestWatchdogService(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtCore.QCoreApplication.instance() or QtCore.QCoreApplication([])
        loader = SourceFileLoader(
            "catch_watchdog_monitor_test",
            str(ROOT / "catch_watchdog.pyw"),
        )
        spec = spec_from_loader(loader.name, loader)
        cls.watchdog = module_from_spec(spec)
        loader.exec_module(cls.watchdog)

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

    def test_orderly_shutdown_cancels_monitor_without_restart_signal(self):
        stop_event = threading.Event()
        monitor = self.watchdog.ProcessMonitorThread(stop_event)
        termination_seen = threading.Event()

        class Receiver(QtCore.QObject):
            @QtCore.pyqtSlot()
            def on_terminated(self):
                termination_seen.set()

        receiver = Receiver()
        monitor.main_process_terminated.connect(receiver.on_terminated)

        def wait_until_stopped(handle, timeout_ms):
            stop_event.set()
            return self.watchdog.win32event.WAIT_TIMEOUT

        with patch.object(
            self.watchdog.win32event, "OpenMutex", return_value="fake-mutex"
        ), patch.object(
            self.watchdog.win32event, "WaitForSingleObject", side_effect=wait_until_stopped
        ), patch.object(self.watchdog.win32api, "CloseHandle") as close_handle:
            monitor.start()
            self.assertTrue(monitor.wait(2000))
            self.app.processEvents()

        self.assertFalse(termination_seen.is_set())
        close_handle.assert_called_once_with("fake-mutex")

    def test_unexpected_mutex_release_emits_restart_signal(self):
        monitor = self.watchdog.ProcessMonitorThread(threading.Event())
        termination_seen = threading.Event()

        class Receiver(QtCore.QObject):
            @QtCore.pyqtSlot()
            def on_terminated(self):
                termination_seen.set()

        receiver = Receiver()
        monitor.main_process_terminated.connect(receiver.on_terminated)

        with patch.object(
            self.watchdog.win32event, "OpenMutex", return_value="fake-mutex"
        ), patch.object(
            self.watchdog.win32event,
            "WaitForSingleObject",
            return_value=self.watchdog.win32event.WAIT_OBJECT_0,
        ), patch.object(self.watchdog.win32api, "CloseHandle") as close_handle:
            monitor.start()
            self.assertTrue(monitor.wait(2000))
            self.app.processEvents()

        self.assertTrue(termination_seen.is_set())
        close_handle.assert_called_once_with("fake-mutex")


if __name__ == "__main__":
    unittest.main()
