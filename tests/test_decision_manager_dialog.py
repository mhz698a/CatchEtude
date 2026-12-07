"""Offscreen smoke tests for the visual classification manager."""
import copy
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6 import QtCore, QtGui, QtWidgets

from classification_registry import ClassificationRegistry
from decision_manager_dialog import DecisionManagerDialog
from subfolder_list_mgr import SubfolderButtonList
from localization import STRINGS


class TestLocalization:
    def current_lang(self):
        return "es"

    def get(self, key):
        return STRINGS.get("es", {}).get(key, key)


class TestDecisionManagerDialog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.config_path = self.root / "classifications.json"
        self.registry = ClassificationRegistry(self.config_path)
        self.dialog = DecisionManagerDialog(self.registry, TestLocalization())

    def tearDown(self):
        self.dialog.hide()
        self.dialog.deleteLater()
        self.app.processEvents()
        self.temp.cleanup()

    def _row_for_id(self, decision_id):
        for row in range(self.dialog.list_widget.count()):
            item = self.dialog.list_widget.item(row)
            if item.data(QtCore.Qt.ItemDataRole.UserRole) == decision_id:
                return row
        raise AssertionError(f"Classification {decision_id} was not listed")

    def test_dialog_loads_classifications_and_protects_pinned_destinations(self):
        self.assertEqual(self.dialog.list_widget.count(), len(self.registry.decisions))
        self.dialog.list_widget.setCurrentRow(self._row_for_id(1))
        self.assertFalse(self.dialog.btn_remove.isEnabled())
        self.assertFalse(self.dialog.btn_duplicate.isEnabled())
        self.assertEqual(
            self.dialog.handler_value.text(),
            self.dialog._handler_label("pinned_destinations"),
        )
        item = self.dialog.list_widget.item(self._row_for_id(1))
        self.assertFalse(item.flags() & QtCore.Qt.ItemFlag.ItemIsUserCheckable)

    def test_edits_are_saved_to_registry_and_json(self):
        self.dialog.list_widget.setCurrentRow(self._row_for_id(3))
        self.dialog.name_edit.setText("Series")
        self.dialog._save()

        updated = self.registry.get_decision(3)
        self.assertEqual(updated["name"]["es"], "Series")
        stored = json.loads(self.config_path.read_text(encoding="utf-8"))
        saved = next(item for item in stored["decisions"] if item["id"] == 3)
        self.assertEqual(saved["name"]["es"], "Series")
        self.assertEqual(saved["behaviour_second_line"], "last_file")

    def test_character_icon_visibility_is_enabled_by_default_and_can_be_disabled(self):
        self.dialog.list_widget.setCurrentRow(self._row_for_id(2))
        self.assertTrue(self.dialog.show_character_icons_cb.isChecked())
        self.assertFalse(self.dialog.show_character_icons_cb.isHidden())

        self.dialog.show_character_icons_cb.setChecked(False)
        self.dialog._save()
        self.assertFalse(self.registry.get_decision(2)["show_character_icons"])

    def test_character_icon_visibility_control_is_hidden_for_other_behaviors(self):
        self.dialog.list_widget.setCurrentRow(self._row_for_id(3))
        self.assertTrue(self.dialog.show_character_icons_cb.isHidden())

    def test_primary_character_icon_source_checkbox_is_available_for_dependent_classifications(self):
        decisions = self.registry.decisions
        dependent = copy.deepcopy(self.registry.get_decision(2))
        dependent.update({
            "id": 9,
            "name": "Dependent characters",
            "name_key": None,
            "order": 9,
            "use_primary_character_icons": False,
        })
        decisions.append(dependent)
        self.registry.decisions = decisions
        self.assertTrue(self.registry.save_config())

        self.dialog.hide()
        self.dialog.deleteLater()
        self.app.processEvents()
        self.dialog = DecisionManagerDialog(self.registry, TestLocalization())
        self.dialog.list_widget.setCurrentRow(self._row_for_id(9))

        checkbox = self.dialog.use_primary_character_icons_cb
        self.assertFalse(checkbox.isHidden())
        self.assertFalse(checkbox.isChecked())
        checkbox.setChecked(True)
        self.dialog._save()
        self.assertTrue(
            self.registry.get_decision(9)["use_primary_character_icons"]
        )

    def test_primary_character_icon_source_checkbox_is_hidden_on_primary_classification(self):
        self.dialog.list_widget.setCurrentRow(self._row_for_id(2))
        self.assertTrue(self.dialog.use_primary_character_icons_cb.isHidden())

    def test_primary_character_icon_source_checkbox_is_hidden_for_non_character_metadata(self):
        self.dialog.list_widget.setCurrentRow(self._row_for_id(3))
        self.assertTrue(self.dialog.use_primary_character_icons_cb.isHidden())

    def test_background_color_is_chosen_and_persisted(self):
        self.dialog.list_widget.setCurrentRow(self._row_for_id(2))
        selected = QtGui.QColor("#336699")
        with patch.object(QtWidgets.QColorDialog, "getColor", return_value=selected):
            self.dialog.background_color_button.click()

        self.assertEqual(self.dialog._background_color, "#336699")
        self.dialog._save()
        updated = self.registry.get_decision(2)
        self.assertEqual(updated["background_color"], "#336699")
        stored = json.loads(self.config_path.read_text(encoding="utf-8"))
        saved = next(item for item in stored["decisions"] if item["id"] == 2)
        self.assertEqual(saved["background_color"], "#336699")

    def test_background_color_can_be_cleared_from_manager(self):
        self.dialog.list_widget.setCurrentRow(self._row_for_id(2))
        selected = QtGui.QColor("#336699")
        with patch.object(QtWidgets.QColorDialog, "getColor", return_value=selected):
            self.dialog.background_color_button.click()
        self.dialog.background_color_clear_button.click()
        self.assertIsNone(self.dialog._background_color)

        self.dialog._save()
        self.assertNotIn("background_color", self.registry.get_decision(2))

    def test_subfolder_list_background_can_be_applied_and_reset(self):
        widget = SubfolderButtonList()
        default_color = widget.viewport().palette().color(
            QtGui.QPalette.ColorRole.Window
        )

        self.assertTrue(widget.set_background_color("#336699"))
        self.assertEqual(
            widget.container.palette().color(QtGui.QPalette.ColorRole.Window),
            QtGui.QColor("#336699"),
        )
        self.assertTrue(widget.set_background_color(None))
        self.assertEqual(
            widget.viewport().palette().color(QtGui.QPalette.ColorRole.Window),
            default_color,
        )
        self.assertFalse(widget.set_background_color("not-a-color"))
        widget.deleteLater()

    def test_subfolder_button_displays_character_thumbnail(self):
        widget = SubfolderButtonList()
        widget.add_subfolders(["22. 03;Alias;Name;1990-04-05;18"])
        image = QtGui.QImage(40, 40, QtGui.QImage.Format.Format_ARGB32)
        image.fill(QtGui.QColor("#336699"))

        self.assertTrue(
            widget.update_button_icon(
                "22. 03;Alias;Name;1990-04-05;18", image
            )
        )
        button = widget._buttons["22. 03;Alias;Name;1990-04-05;18"]
        self.assertFalse(button.icon_label.isHidden())
        self.assertGreaterEqual(button.height(), 48)
        widget.deleteLater()

    def test_path_preview_does_not_create_directories(self):
        self.dialog.list_widget.setCurrentRow(self._row_for_id(3))
        preview_path = self.root / "must-not-be-created"
        self.dialog.base_path_edit.setText(str(preview_path))
        self.dialog.folder_source_combo.setCurrentIndex(
            self.dialog.folder_source_combo.findData("none")
        )
        self.dialog._preview_path()

        self.assertFalse(preview_path.exists())
        self.assertIn(str(preview_path), self.dialog.preview_label.text())

    def test_empty_name_blocks_saving(self):
        self.dialog.list_widget.setCurrentRow(self._row_for_id(3))
        original = self.registry.get_decision(3)
        self.dialog.name_edit.clear()

        with patch.object(QtWidgets.QMessageBox, "warning") as warning:
            self.dialog._save()

        self.assertTrue(warning.called)
        self.assertEqual(self.registry.get_decision(3), original)
        self.assertEqual(self.dialog.result(), 0)

    def test_external_config_change_is_not_overwritten(self):
        self.dialog.list_widget.setCurrentRow(self._row_for_id(3))
        self.dialog.name_edit.setText("Local edit")

        external = json.loads(self.config_path.read_text(encoding="utf-8"))
        external["external_marker"] = "preserve"
        self.config_path.write_text(
            json.dumps(external, ensure_ascii=False), encoding="utf-8"
        )
        external_bytes = self.config_path.read_bytes()

        with patch.object(QtWidgets.QMessageBox, "critical") as critical:
            self.dialog._save()

        self.assertTrue(critical.called)
        self.assertEqual(self.config_path.read_bytes(), external_bytes)
        self.assertEqual(
            json.loads(self.config_path.read_text(encoding="utf-8"))["external_marker"],
            "preserve",
        )
        self.assertNotEqual(
            self.registry.get_decision(3).get("name"),
            {"es": "Local edit", "en": "Episodes"},
        )

    def test_switching_classifications_commits_pending_editor_changes(self):
        self.dialog.list_widget.setCurrentRow(self._row_for_id(3))
        self.dialog.name_edit.setText("Episodios alternativos")
        self.dialog.list_widget.setCurrentRow(self._row_for_id(4))

        edited = self.dialog.model.get_decision(3)
        self.assertEqual(edited["name"]["es"], "Episodios alternativos")
        self.assertEqual(self.dialog._current_id(), 4)


if __name__ == "__main__":
    unittest.main()