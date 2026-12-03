import importlib.machinery
import json
import shutil
import tempfile
import threading
import unittest
from pathlib import Path

from PyQt6 import QtCore, QtWidgets

import config
from pending_scheduler_mgr import PendingScheduler


SETTINGS_DIALOG_PATH = Path(__file__).resolve().parents[1] / "settings_dialog.pyw"
loader = importlib.machinery.SourceFileLoader(
    "catch_etude_settings_dialog_for_test", str(SETTINGS_DIALOG_PATH)
)
settings_dialog_module = loader.load_module()
SettingsDialog = settings_dialog_module.SettingsDialog


class TestPendingScheduler(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def _create_scheduler(self, callback):
        scheduler = PendingScheduler(callback, check_interval_ms=60_000)
        scheduler._timer.stop()
        scheduler.configure(True, QtCore.QTime.currentTime())
        return scheduler

    def test_disabled_schedule_never_calls_callback(self):
        calls = []
        scheduler = self._create_scheduler(lambda: calls.append("run"))
        scheduler.configure(False, QtCore.QTime.currentTime())

        scheduler._tick()

        self.assertEqual(calls, [])
        scheduler._timer.stop()

    def test_enabled_schedule_calls_callback_only_once_per_day_on_qt_thread(self):
        callback_threads = []
        current_thread = threading.get_ident()
        scheduler = self._create_scheduler(
            lambda: callback_threads.append(threading.get_ident())
        )

        scheduler._tick()
        scheduler._tick()

        self.assertEqual(callback_threads, [current_thread])
        scheduler._timer.stop()

    def test_main_window_does_not_discard_scheduler_reference_after_build(self):
        main_window_path = Path(__file__).resolve().parents[1] / "main_window_mgr.py"
        source = main_window_path.read_text(encoding="utf-8")

        self.assertIn(
            "self._pending_scheduler = PendingScheduler(",
            source,
        )
        self.assertNotIn("self._pending_scheduler = None", source)


class TestPendingScheduleSettingsDialog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.temp_dir = Path(tempfile.mkdtemp())
        self.original_settings_path = config.SETTINGS_PATH
        self.original_config_path = config.CONFIG_PATH
        config.SETTINGS_PATH = self.temp_dir / "settings.toml"
        config.CONFIG_PATH = self.temp_dir / "config.json"

    def tearDown(self):
        config.SETTINGS_PATH = self.original_settings_path
        config.CONFIG_PATH = self.original_config_path
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_settings_dialog_defaults_schedule_to_disabled(self):
        dialog = SettingsDialog()

        self.assertFalse(dialog.schedule_pendings_checkbox.isChecked())
        self.assertEqual(
            dialog.schedule_pendings_time.time().toString("HH:mm"), "20:15"
        )
        self.assertFalse(dialog.schedule_pendings_time.isEnabled())
        dialog.close()

    def test_settings_dialog_saves_schedule_and_preserves_other_app_config(self):
        config.CONFIG_PATH.write_text(
            json.dumps({
                "hide_secure": True,
                "post_action_mode": "open_folder",
                "auto_run_pendings": False,
                "auto_run_pendings_time": "19:30",
            }),
            encoding="utf-8",
        )
        dialog = SettingsDialog()

        self.assertEqual(
            dialog.schedule_pendings_time.time().toString("HH:mm"), "19:30"
        )
        self.assertFalse(dialog.schedule_pendings_checkbox.isChecked())

        dialog.schedule_pendings_checkbox.setChecked(True)
        dialog.schedule_pendings_time.setTime(QtCore.QTime(21, 45))
        dialog.save()

        saved = json.loads(config.CONFIG_PATH.read_text(encoding="utf-8"))
        self.assertTrue(saved["auto_run_pendings"])
        self.assertEqual(saved["auto_run_pendings_time"], "21:45")
        self.assertTrue(saved["hide_secure"])
        self.assertEqual(saved["post_action_mode"], "open_folder")
        self.assertTrue(config.SETTINGS_PATH.exists())


if __name__ == "__main__":
    unittest.main()
