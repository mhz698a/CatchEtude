"""Unit tests for the native TrayMenuManager actions."""

import sys
import types
import unittest
from unittest.mock import MagicMock, patch


class TestTrayMenuManager(unittest.TestCase):
    def setUp(self):
        self.qt_widgets_mock = MagicMock()
        self.qt_gui_mock = MagicMock()
        self.pdf_task_module = types.ModuleType("pdf_task_mgr")
        self.pdf_task_module.PDF_TASK_DEFINITIONS = {
            "merge_pdfs": {"label": "Unir PDFs"},
            "audio_to_mp3": {"label": "Audio a MP3"},
        }
        self.pdf_task_module.run_pdf_task_from_dialog = MagicMock()

        self.modules_patcher = patch.dict(
            "sys.modules",
            {
                "PyQt6": MagicMock(),
                "PyQt6.QtWidgets": self.qt_widgets_mock,
                "PyQt6.QtGui": self.qt_gui_mock,
                "pdf_task_mgr": self.pdf_task_module,
            },
        )
        self.modules_patcher.start()
        sys.modules.pop("tray_menu_mgr", None)
        import tray_menu_mgr
        self.tray_menu_mgr_module = tray_menu_mgr

    def tearDown(self):
        self.modules_patcher.stop()

    def _window(self):
        mw = MagicMock()
        mw.isVisible.return_value = True
        mw.loc.get.side_effect = lambda key: key
        mw.background_move_mgr._history.get_last_move.return_value = None
        return mw

    def test_update_show_hide_action_visible(self):
        mw = self._window()
        mgr = self.tray_menu_mgr_module.TrayMenuManager(mw)
        mgr.toggle_show_hide_action = MagicMock()
        mgr.update_show_hide_action()
        mgr.toggle_show_hide_action.setText.assert_called_once_with("tray_hide")

    def test_update_show_hide_action_hidden(self):
        mw = self._window()
        mw.isVisible.return_value = False
        mgr = self.tray_menu_mgr_module.TrayMenuManager(mw)
        mgr.toggle_show_hide_action = MagicMock()
        mgr.update_show_hide_action()
        mgr.toggle_show_hide_action.setText.assert_called_once_with("tray_show")

    def test_build_tray_creates_native_conversion_menu(self):
        mw = self._window()
        mgr = self.tray_menu_mgr_module.TrayMenuManager(mw)
        mgr.build_tray()
        self.assertIsNotNone(mgr.tray)
        self.assertIsNotNone(mgr.tray_menu)
        mgr.tray.setContextMenu.assert_called_once_with(mgr.tray_menu)
        mgr.tray.show.assert_called_once()
        menu_labels = [
            call_args.args[0]
            for call_args in self.qt_widgets_mock.QMenu.call_args_list
        ]
        self.assertIn("tray_convert_file", menu_labels)

    def test_order_one_pending_precedes_order_pending(self):
        mw = self._window()
        mgr = self.tray_menu_mgr_module.TrayMenuManager(mw)
        actions = {}

        def create_action(label, parent=None):
            action = MagicMock()
            actions[label] = action
            return action

        with patch.object(self.tray_menu_mgr_module, "QAction", side_effect=create_action):
            mgr.build_tray()

        self.assertLess(
            list(actions).index("tray_order_one_pending"),
            list(actions).index("tray_order_pending"),
        )
        actions["tray_order_one_pending"].triggered.connect.assert_called_once_with(
            mw._on_order_one_pending_clicked
        )

    def test_batch_image_action_launches_independent_dialog(self):
        mw = self._window()
        mgr = self.tray_menu_mgr_module.TrayMenuManager(mw)
        actions = {}

        def create_action(label, parent=None):
            action = MagicMock()
            actions[label] = action
            return action

        with patch.object(self.tray_menu_mgr_module, "QAction", side_effect=create_action):
            mgr.build_tray()

        callback = actions["tray_batch_image_download"].triggered.connect.call_args.args[0]
        callback(False)
        mw._run_batch_image_downloader.assert_called_once_with()

    def test_native_conversion_action_invokes_task_picker(self):
        mw = self._window()
        mgr = self.tray_menu_mgr_module.TrayMenuManager(mw)
        actions = {}

        def create_action(label, parent=None):
            action = MagicMock()
            actions[label] = action
            return action

        with patch.object(self.tray_menu_mgr_module, "QAction", side_effect=create_action):
            mgr.build_tray()

        callback = actions["Unir PDFs"].triggered.connect.call_args.args[0]
        callback(False)
        self.pdf_task_module.run_pdf_task_from_dialog.assert_called_once_with(
            mw, "merge_pdfs"
        )


if __name__ == "__main__":
    unittest.main()
