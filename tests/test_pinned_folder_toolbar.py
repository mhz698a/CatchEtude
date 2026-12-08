"""UI integration tests for pinned destinations in the subfolder list."""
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

    def test_decision_one_displays_pinned_folders_in_the_subfolder_list(self):
        decision = self.panel.classification_registry.get_decision(1)
        self.assertEqual(decision["handler"], "pinned_destinations")
        self.assertFalse(self.panel.pinned_toolbar.isHidden())
        self.assertTrue(self.panel.list_sub.isEnabled())
        self.assertIn(
            PinnedFolderRegistry.FACTORY_CONFLICTS_ID,
            self.panel.list_sub._buttons,
        )
        self.assertIn(self.custom_record["id"], self.panel.list_sub._buttons)

    def test_pinned_folder_rows_use_names_and_paths_from_the_registry(self):
        button = self.panel.list_sub._buttons[self.custom_record["id"]]
        self.assertEqual(button.lbl_name.text(), self.custom_record["name"])
        self.assertEqual(button.toolTip(), self.custom_record["path"])

    def test_duplicate_folder_names_keep_distinct_rows(self):
        second_parent = self.custom_folder.parent / "Other"
        second_parent.mkdir()
        second_archive = second_parent / "Archive"
        second_archive.mkdir()
        second_record = self.registry.add_folder(second_archive)
        self.panel._refresh_pinned_folder_list()

        first_button = self.panel.list_sub._buttons[self.custom_record["id"]]
        second_button = self.panel.list_sub._buttons[second_record["id"]]
        self.assertEqual(first_button.lbl_name.text(), "Archive")
        self.assertEqual(second_button.lbl_name.text(), "Archive")
        self.assertNotEqual(
            self.custom_record["id"],
            second_record["id"],
        )

    def test_clicking_pinned_folder_row_emits_its_registry_record(self):
        emitted = []
        self.panel.pinned_folder_clicked.connect(emitted.append)

        self.panel.list_sub._buttons[self.custom_record["id"]].click()

        self.assertEqual(
            emitted,
            [self.registry.get_folder(self.custom_record["id"])],
        )

    def test_right_clicking_pinned_folder_row_opens_its_management_menu(self):
        from PyQt6 import QtCore

        position = QtCore.QPoint(10, 10)
        with patch.object(
            self.panel, "_on_pinned_folder_context_menu"
        ) as show_menu:
            self.panel._on_subfolder_right_clicked(
                self.custom_record["id"], position
            )

        show_menu.assert_called_once_with(self.custom_record["id"], position)

    def test_pinned_context_menu_moves_active_file_and_opens_it(self):
        from PyQt6 import QtCore

        emitted = []
        self.panel.pinned_folder_move_and_open_file_clicked.connect(emitted.append)
        expected_folder = self.registry.get_folder(self.custom_record["id"])

        def choose_move_and_open_file(menu, _position):
            actions = menu.actions()
            matching = [
                action for action in actions
                if action.text() == self.panel.loc.get("menu_move_and_open_file")
            ]
            self.assertEqual(len(matching), 1)
            return matching[0]

        with patch(
            "selection_panel_mgr.QtWidgets.QMenu.exec",
            new=choose_move_and_open_file,
        ):
            self.panel._on_pinned_folder_context_menu(
                self.custom_record["id"], QtCore.QPoint(10, 10)
            )

        self.assertEqual(emitted, [expected_folder])

    def test_empty_registry_shows_placeholder_in_the_subfolder_list(self):
        self.registry.unpin_folder(self.custom_record["id"])
        self.registry.unpin_folder(PinnedFolderRegistry.FACTORY_CONFLICTS_ID)
        self.panel._refresh_pinned_folder_list()

        self.assertTrue(self.panel.list_sub.isEnabled())
        self.assertEqual(self.panel.list_sub._buttons, {})
        self.assertIsNotNone(self.panel.list_sub._empty_button)
        self.assertEqual(
            self.panel.list_sub._empty_button.text(),
            self.panel.loc.get("pinned_no_destinations"),
        )

    def test_subfolder_list_expands_above_flush_pinned_toolbar(self):
        layout = self.panel.subfolder_column_layout

        self.assertEqual(layout.spacing(), 0)
        self.assertIs(layout.itemAt(0).widget(), self.panel.list_sub)
        self.assertIs(layout.itemAt(1).widget(), self.panel.pinned_toolbar)
        self.assertEqual(layout.itemAt(0).stretch(), 1)
        self.assertEqual(layout.itemAt(1).stretch(), 0)
        self.assertEqual(
            self.panel.list_sub.maximumHeight(),
            QtWidgets.QWIDGETSIZE_MAX,
        )

    def test_subfolder_list_restores_its_standard_height_limit_outside_decision_one(self):
        base_max_height = self.panel._subfolder_list_base_max_height
        self.assertEqual(base_max_height, 430)

        self.panel.list_type.setCurrentRow(0)
        self.assertTrue(self.panel.pinned_toolbar.isHidden())
        self.assertEqual(self.panel.list_sub.maximumHeight(), base_max_height)

        self.panel.list_type.setCurrentRow(1)
        self.assertFalse(self.panel.pinned_toolbar.isHidden())
        self.assertEqual(
            self.panel.list_sub.maximumHeight(),
            QtWidgets.QWIDGETSIZE_MAX,
        )

    def test_pinned_toolbar_fills_the_subfolder_list_width(self):
        toolbar_layout = self.panel.pinned_toolbar.layout()

        self.assertIsInstance(toolbar_layout, QtWidgets.QVBoxLayout)
        self.assertEqual(
            self.panel.pinned_toolbar.sizePolicy().horizontalPolicy(),
            QtWidgets.QSizePolicy.Policy.Expanding,
        )
        self.assertEqual(
            self.panel.pinned_toolbar.maximumWidth(),
            QtWidgets.QWIDGETSIZE_MAX,
        )
        self.assertEqual(
            self.panel.list_sub.sizePolicy().horizontalPolicy(),
            QtWidgets.QSizePolicy.Policy.Expanding,
        )
        self.assertTrue(self.panel.pinned_open_after_move_label.wordWrap())
        self.assertTrue(self.panel.pinned_move_all_queue_label.wordWrap())
        self.assertEqual(
            self.panel.pinned_move_all_queue_label.sizePolicy().horizontalPolicy(),
            QtWidgets.QSizePolicy.Policy.Ignored,
        )

        self.panel.resize(900, 700)
        self.panel.show()
        self.app.processEvents()
        self.assertEqual(
            self.panel.pinned_toolbar.width(),
            self.panel.list_sub.width(),
        )

    def test_another_folder_button_follows_add_folder(self):
        layout = self.panel.pinned_button_row.layout()
        self.assertIs(layout.itemAt(0).widget(), self.panel.pinned_add_button)
        self.assertIs(layout.itemAt(1).widget(), self.panel.pinned_another_button)
        self.assertEqual(
            self.panel.pinned_another_button.text(),
            self.panel.loc.get("pinned_another_folder"),
        )

    def test_another_folder_picker_emits_temporary_destination(self):
        another = Path(self.temp.name) / "Temporary Destination"
        another.mkdir()
        emitted = []
        self.panel.another_folder_clicked.connect(emitted.append)
        self.panel.pinned_open_after_move_cb.setChecked(True)
        self.panel.pinned_move_all_queue_cb.setChecked(True)

        with patch(
            "selection_panel_mgr.QtWidgets.QFileDialog.getExistingDirectory",
            return_value=str(another),
        ) as picker:
            self.panel._choose_another_folder()

        picker.assert_called_once()
        self.assertEqual(
            emitted,
            [{
                "id": None,
                "name": another.name,
                "path": str(another.resolve()),
            }],
        )
        self.assertTrue(self.panel.pinned_open_after_move_cb.isChecked())
        self.assertTrue(self.panel.pinned_move_all_queue_cb.isChecked())

    def test_canceling_another_folder_picker_resets_one_shot_options(self):
        emitted = []
        self.panel.another_folder_clicked.connect(emitted.append)
        self.panel.pinned_open_after_move_cb.setChecked(True)
        self.panel.pinned_move_all_queue_cb.setChecked(True)

        with patch(
            "selection_panel_mgr.QtWidgets.QFileDialog.getExistingDirectory",
            return_value="",
        ):
            self.panel._choose_another_folder()

        self.assertEqual(emitted, [])
        self.assertFalse(self.panel.pinned_open_after_move_cb.isChecked())
        self.assertFalse(self.panel.pinned_move_all_queue_cb.isChecked())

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
