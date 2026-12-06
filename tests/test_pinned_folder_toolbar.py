"""UI integration tests for the pinned destination toolbar."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6 import QtWidgets

from pinned_folders_registry import PinnedFolderRegistry
from selection_panel_mgr import SelectionPanel


class TestPinnedFolderToolbar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        conflicts = root / "_conflicts"
        conflicts.mkdir()
        self.settings = root / "appdata" / "pinned_folders.json"
        self.registry = PinnedFolderRegistry(self.settings, conflicts)
        self.custom_folder = root / "Archive"
        self.custom_folder.mkdir()
        self.custom_record = self.registry.add_folder(self.custom_folder)

        self.registry_patch = patch(
            "selection_panel_mgr.PinnedFolderRegistry",
            return_value=self.registry,
        )
        self.registry_patch.start()
        self.panel = SelectionPanel()

    def tearDown(self):
        self.panel.close()
        self.registry_patch.stop()
        self.temp.cleanup()

    def test_toolbar_is_visible_only_for_decision_one(self):
        self.assertEqual(self.panel._selected_type_id(), 1)
        self.assertFalse(self.panel.pinned_toolbar.isHidden())

        self.panel.list_type.setCurrentRow(0)
        self.assertTrue(self.panel.pinned_toolbar.isHidden())

        self.panel.list_type.setCurrentRow(1)
        self.assertFalse(self.panel.pinned_toolbar.isHidden())

    def test_pinned_destinations_are_menu_actions_not_subfolder_buttons(self):
        menu_ids = {
            action.data()
            for action in self.panel.pinned_destinations_menu.actions()
            if action.data()
        }
        self.assertIn(PinnedFolderRegistry.FACTORY_CONFLICTS_ID, menu_ids)
        self.assertIn(self.custom_record["id"], menu_ids)
        self.assertNotIn(self.custom_record["name"], self.panel.list_sub._buttons)

    def test_toolbar_options_start_unchecked(self):
        self.assertFalse(self.panel.pinned_open_after_move_cb.isChecked())
        self.assertFalse(self.panel.pinned_move_all_queue_cb.isChecked())

    def test_toolbar_follows_selection_lock(self):
        self.panel.set_subfolders_enabled(False)
        self.assertFalse(self.panel.pinned_toolbar.isEnabled())
        self.panel.set_subfolders_enabled(True)
        self.assertTrue(self.panel.pinned_toolbar.isEnabled())


if __name__ == "__main__":
    unittest.main()
