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

    def test_decision_one_is_the_pinned_destinations_hub(self):
        decision = self.panel.classification_registry.get_decision(1)
        self.assertEqual(decision["handler"], "pinned_destinations")
        self.assertFalse(self.panel.pinned_toolbar.isHidden())
        self.assertFalse(self.panel.list_sub.isEnabled())
        self.assertEqual(self.panel.list_sub._buttons, {})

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

    def test_pinned_move_options_reset_when_leaving_decision_one(self):
        self.panel.pinned_open_after_move_cb.setChecked(True)
        self.panel.pinned_move_all_queue_cb.setChecked(True)

        self.panel.list_type.setCurrentRow(0)

        self.assertTrue(self.panel.pinned_toolbar.isHidden())
        self.assertFalse(self.panel.pinned_open_after_move_cb.isChecked())
        self.assertFalse(self.panel.pinned_move_all_queue_cb.isChecked())

    def test_pinned_move_options_reset_after_action_dispatch(self):
        self.panel.pinned_open_after_move_cb.setChecked(True)
        self.panel.pinned_move_all_queue_cb.setChecked(True)

        self.panel.reset_pinned_move_options()

        self.assertFalse(self.panel.pinned_open_after_move_cb.isChecked())
        self.assertFalse(self.panel.pinned_move_all_queue_cb.isChecked())

    def test_character_icon_opens_in_shared_fast_view(self):
        icon_path = self.custom_folder / "character-icon.png"
        icon_path.write_bytes(b"test image payload")
        viewer = object()

        with patch(
            "selection_panel_mgr.open_image_viewer",
            return_value=viewer,
        ) as open_viewer:
            result = self.panel._open_character_icon_in_fast_view(icon_path)

        self.assertIs(result, viewer)
        open_viewer.assert_called_once_with(icon_path, self.panel.window())
        self.assertTrue(icon_path.is_file())

    def test_missing_character_icon_does_not_open_fast_view(self):
        missing_path = self.custom_folder / "missing-icon.png"

        with patch("selection_panel_mgr.open_image_viewer") as open_viewer:
            result = self.panel._open_character_icon_in_fast_view(missing_path)

        self.assertIsNone(result)
        open_viewer.assert_not_called()

    def test_unpin_context_action_keeps_physical_folder(self):
        record = self.registry.get_folder(self.custom_record["id"])
        self.panel._unpin_pinned_folder(record)

        self.assertTrue(self.custom_folder.is_dir())
        self.assertIsNone(self.registry.get_folder(self.custom_record["id"]))

    def test_busy_folder_cannot_be_renamed_or_unpinned(self):
        record = self.registry.get_folder(self.custom_record["id"])
        self.panel.set_pinned_folder_busy(record["id"], True)

        with patch(
            "selection_panel_mgr.QtWidgets.QInputDialog.getText"
        ) as get_text:
            self.panel._rename_pinned_folder(record)
            get_text.assert_not_called()

        self.panel._unpin_pinned_folder(record)
        self.assertTrue(self.custom_folder.is_dir())
        self.assertIsNotNone(self.registry.get_folder(record["id"]))

    def test_rename_rejects_existing_destination_without_moving_source(self):
        record = self.registry.get_folder(self.custom_record["id"])
        conflicting = self.custom_folder.parent / "Archive Existing"
        conflicting.mkdir()

        with patch(
            "selection_panel_mgr.QtWidgets.QInputDialog.getText",
            return_value=("Archive Existing", True),
        ):
            self.panel._rename_pinned_folder(record)

        self.assertTrue(self.custom_folder.is_dir())
        self.assertTrue(conflicting.is_dir())
        unchanged = self.registry.get_folder(record["id"])
        self.assertEqual(Path(unchanged["path"]), self.custom_folder.resolve())

    def test_busy_state_can_be_released_after_move(self):
        folder_id = self.custom_record["id"]
        self.panel.set_pinned_folder_busy(folder_id, True)
        self.assertTrue(self.panel._is_pinned_folder_busy(folder_id))

        self.panel.set_pinned_folder_busy(folder_id, False)
        self.assertFalse(self.panel._is_pinned_folder_busy(folder_id))

    def test_rename_rejects_reserved_windows_folder_name(self):
        record = self.registry.get_folder(self.custom_record["id"])
        with patch(
            "selection_panel_mgr.QtWidgets.QInputDialog.getText",
            return_value=("CON.txt", True),
        ):
            self.panel._rename_pinned_folder(record)

        self.assertTrue(self.custom_folder.is_dir())
        unchanged = self.registry.get_folder(record["id"])
        self.assertEqual(Path(unchanged["path"]), self.custom_folder.resolve())

    def test_rename_context_action_updates_path_and_preserves_id(self):
        record = self.registry.get_folder(self.custom_record["id"])
        renamed = self.custom_folder.with_name("Archive Renamed")
        with patch(
            "selection_panel_mgr.QtWidgets.QInputDialog.getText",
            return_value=("Archive Renamed", True),
        ):
            self.panel._rename_pinned_folder(record)

        self.assertFalse(self.custom_folder.exists())
        self.assertTrue(renamed.is_dir())
        updated = self.registry.get_folder(self.custom_record["id"])
        self.assertEqual(updated["id"], self.custom_record["id"])
        self.assertEqual(Path(updated["path"]), renamed.resolve())


if __name__ == "__main__":
    unittest.main()
