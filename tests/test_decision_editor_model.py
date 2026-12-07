"""Unit tests for the non-Qt classification editor model."""
import copy
import json
import tempfile
import unittest
from pathlib import Path

from classification_registry import ClassificationRegistry, DEFAULT_DECISIONS
from decision_editor_model import (
    DecisionEditorModel,
    validate_decision_configuration,
)


class TestDecisionEditorModel(unittest.TestCase):
    def setUp(self):
        self.original = copy.deepcopy(DEFAULT_DECISIONS)
        self.model = DecisionEditorModel(self.original)

    def test_add_assigns_new_monotonic_id_and_valid_default_definition(self):
        new_id = self.model.add("Archivos personales")
        decisions = self.model.snapshot()
        created = next(item for item in decisions if item["id"] == new_id)

        self.assertEqual(new_id, 9)
        self.assertEqual(created["handler"], "move_to_subfolder")
        self.assertEqual(created["base_path"], "{BASE_INTERNAL}")
        self.assertEqual(created["folder_source"], "filesystem")
        self.assertEqual(created["order"], len(decisions))
        ClassificationRegistry.validate_decisions(decisions)

    def test_duplicate_is_independent_and_inserted_after_source(self):
        new_id = self.model.duplicate(3, "Copia de Episodios")
        decisions = self.model.snapshot()
        ids = [item["id"] for item in decisions]
        duplicate = next(item for item in decisions if item["id"] == new_id)

        self.assertEqual(new_id, 9)
        self.assertEqual(ids[2:4], [3, 9])
        self.assertEqual(duplicate["name"], "Copia de Episodios")
        self.assertEqual(duplicate["folder_contains"], "___[")
        self.assertEqual(duplicate["behaviour_second_line"], "last_file")
        self.assertEqual(
            next(item for item in self.original if item["id"] == 3)["name_key"],
            "type_3",
        )
        ClassificationRegistry.validate_decisions(decisions)

    def test_pinned_destinations_cannot_be_deleted_or_duplicated(self):
        self.assertEqual(self.model.get_decision(1)["handler"], "pinned_destinations")
        with self.assertRaisesRegex(ValueError, "pinned destinations"):
            self.model.delete(1)
        with self.assertRaisesRegex(ValueError, "pinned destinations"):
            self.model.duplicate(1, "Copy of pinned destinations")
        self.assertIsNotNone(self.model.get_decision(1))

    def test_pinned_destinations_cannot_be_disabled(self):
        with self.assertRaisesRegex(ValueError, "cannot be disabled"):
            self.model.set_enabled(1, False)
        self.assertTrue(self.model.get_decision(1)["enabled"])

    def test_delete_removes_decision_and_reindexes_order(self):
        self.model.add("Temporal")
        self.model.delete(4)
        decisions = self.model.snapshot()

        self.assertFalse(any(item["id"] == 4 for item in decisions))
        self.assertTrue(any(item["id"] == 9 for item in decisions))
        self.assertEqual(
            [item["order"] for item in decisions],
            list(range(1, len(decisions) + 1)),
        )
        ClassificationRegistry.validate_decisions(decisions)

    def test_enabled_flag_is_modified_without_changing_order(self):
        before = self.model.snapshot()
        self.model.set_enabled(3, False)
        after = self.model.snapshot()
        self.assertFalse(next(item for item in after if item["id"] == 3)["enabled"])
        self.assertEqual(
            [item["order"] for item in before],
            [item["order"] for item in after],
        )

    def test_move_changes_order_but_not_ids(self):
        self.model.move(4, -1)
        decisions = self.model.snapshot()

        self.assertEqual([item["id"] for item in decisions][2:4], [4, 3])
        self.assertEqual(
            [item["order"] for item in decisions],
            list(range(1, len(decisions) + 1)),
        )
        self.assertEqual(
            {item["id"] for item in decisions},
            {item["id"] for item in self.original},
        )

    def test_update_fields_changes_route_and_behavior(self):
        self.model.update_fields(3, {
            "name": "Series",
            "base_path": "{BASE_INTERNAL}/{year}",
            "folder_contains": "___[",
            "folder_fallback": "{BASE_INTERNAL}/{year}",
            "behaviour_second_line": "last_file",
        })
        episode = self.model.get_decision(3)
        self.assertEqual(episode["name"], "Series")
        self.assertEqual(episode["folder_contains"], "___[")
        self.assertEqual(episode["behaviour_second_line"], "last_file")
        validate_decision_configuration(episode)

    def test_character_icon_visibility_is_enabled_by_default_and_editable(self):
        decision = self.model.get_decision(2)
        self.assertTrue(decision["show_character_icons"])

        self.model.update_fields(2, {"show_character_icons": False})
        updated = self.model.get_decision(2)
        self.assertFalse(updated["show_character_icons"])
        validate_decision_configuration(updated)
        ClassificationRegistry.validate_decisions(self.model.snapshot())

    def test_character_icon_visibility_must_be_boolean(self):
        decision = copy.deepcopy(self.model.get_decision(2))
        decision["show_character_icons"] = "false"
        with self.assertRaisesRegex(ValueError, "show_character_icons"):
            validate_decision_configuration(decision)

    def test_primary_character_icon_source_is_editable_and_boolean(self):
        dependent = copy.deepcopy(self.model.get_decision(2))
        dependent.update({"id": 9, "name": "Dependent characters", "order": 9})
        self.model._decisions.append(dependent)

        self.model.update_fields(9, {"use_primary_character_icons": True})
        updated = self.model.get_decision(9)
        self.assertTrue(updated["use_primary_character_icons"])
        validate_decision_configuration(updated)
        ClassificationRegistry.validate_decisions(self.model.snapshot())

        invalid = copy.deepcopy(updated)
        invalid["use_primary_character_icons"] = "yes"
        with self.assertRaisesRegex(ValueError, "use_primary_character_icons"):
            validate_decision_configuration(invalid)
        invalid_decisions = self.model.snapshot()
        invalid_decisions[-1] = invalid
        with self.assertRaisesRegex(ValueError, "use_primary_character_icons"):
            ClassificationRegistry.validate_decisions(invalid_decisions)

    def test_background_color_is_editable_and_validated(self):
        self.model.update_fields(2, {"background_color": "#336699"})
        character_decision = self.model.get_decision(2)
        self.assertEqual(character_decision["background_color"], "#336699")
        validate_decision_configuration(character_decision)
        ClassificationRegistry.validate_decisions(self.model.snapshot())

        with self.assertRaisesRegex(ValueError, "background color"):
            self.model.update_fields(2, {"background_color": "not-a-color"})
            validate_decision_configuration(self.model.get_decision(2))

    def test_background_color_can_be_cleared(self):
        self.model.update_fields(2, {"background_color": "#336699"})
        self.model.update_fields(2, {"background_color": None})
        self.assertNotIn("background_color", self.model.get_decision(2))

    def test_update_fields_can_clear_optional_folder_rules(self):
        self.model.update_fields(3, {
            "folder_contains": None,
            "folder_fallback": None,
            "behaviour_second_line": None,
        })
        episode = self.model.get_decision(3)
        self.assertNotIn("folder_contains", episode)
        self.assertNotIn("folder_fallback", episode)
        self.assertNotIn("behaviour_second_line", episode)
        validate_decision_configuration(episode)

    def test_all_builtin_decisions_pass_editor_validation(self):
        for decision in DEFAULT_DECISIONS:
            with self.subTest(decision_id=decision["id"]):
                validate_decision_configuration(decision)

    def test_localized_names_are_valid(self):
        episode = copy.deepcopy(self.model.get_decision(3))
        episode["name"] = {"es": "Episodios", "en": "Episodes"}
        validate_decision_configuration(episode)

    def test_year_placeholder_requires_year_mode(self):
        episode = copy.deepcopy(self.model.get_decision(3))
        episode["year_mode"] = "none"
        with self.assertRaisesRegex(ValueError, "year variables require"):
            validate_decision_configuration(episode)

    def test_unknown_path_placeholder_is_rejected(self):
        episode = copy.deepcopy(self.model.get_decision(3))
        episode["base_path"] = "{BASE_INTERNAL}/{unknown_value}"
        with self.assertRaisesRegex(ValueError, "unknown path variable"):
            validate_decision_configuration(episode)

    def test_folder_fallback_requires_folder_contains(self):
        episode = copy.deepcopy(self.model.get_decision(3))
        episode.pop("folder_contains", None)
        episode["folder_fallback"] = "{BASE_INTERNAL}/{year}"
        with self.assertRaisesRegex(ValueError, "fallback requires"):
            validate_decision_configuration(episode)

    def test_linear_docs_must_keep_year_selection(self):
        linear = copy.deepcopy(self.model.get_decision(7))
        linear["year_mode"] = "none"
        with self.assertRaisesRegex(ValueError, "requires year selection"):
            validate_decision_configuration(linear)

    def test_character_metadata_requires_year_and_filesystem_subfolders(self):
        decision = copy.deepcopy(self.model.get_decision(2))
        decision["year_mode"] = "none"
        with self.assertRaisesRegex(ValueError, "requires year selection"):
            validate_decision_configuration(decision)

        decision["year_mode"] = "required"
        decision["folder_contains"] = None
        decision["folder_fallback"] = None
        decision["folder_source"] = "none"
        with self.assertRaisesRegex(ValueError, "requires filesystem subfolders"):
            validate_decision_configuration(decision)

    def test_overworld_metadata_requires_year_and_filesystem_subfolders(self):
        decision = copy.deepcopy(self.model.get_decision(8))
        decision["year_mode"] = "none"
        with self.assertRaisesRegex(ValueError, "requires year selection"):
            validate_decision_configuration(decision)

    def test_file_date_placeholders_only_work_in_linear_base_path(self):
        linear = copy.deepcopy(self.model.get_decision(7))
        linear["base_path"] = "{BASE_INTERNAL}/{mtime_year}/{mtime_month}"
        validate_decision_configuration(linear)
        linear["folder_source"] = "filesystem"
        linear["folder_contains"] = "archive"
        linear["folder_fallback"] = "{BASE_INTERNAL}/{mtime_year}"
        with self.assertRaisesRegex(ValueError, "only supported in the base path"):
            validate_decision_configuration(linear)

    def test_base_internal_path_requires_internal_drive_flag(self):
        decision = copy.deepcopy(self.model.get_decision(3))
        decision["requires_internal"] = False
        with self.assertRaisesRegex(ValueError, "requires the internal drive"):
            validate_decision_configuration(decision)

    def test_model_does_not_mutate_registry_input(self):
        self.model.add("No debe modificar el original")
        self.assertEqual(self.original, DEFAULT_DECISIONS)


class TestClassificationRegistryPersistence(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.config_path = Path(self.temp.name) / "classifications.json"
        self.registry = ClassificationRegistry(self.config_path)
        self.initial_fingerprint = self.registry.get_config_fingerprint()

    def tearDown(self):
        self.temp.cleanup()

    def test_save_config_uses_atomic_json_and_updates_fingerprint(self):
        decisions = self.registry.decisions
        decisions[0]["enabled"] = False
        self.registry.decisions = decisions

        self.assertTrue(
            self.registry.save_config(expected_fingerprint=self.initial_fingerprint)
        )
        self.assertIsNone(self.registry.last_save_error)
        self.assertNotEqual(
            self.registry.get_config_fingerprint(), self.initial_fingerprint
        )
        stored = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.assertFalse(stored["decisions"][0]["enabled"])
        self.assertEqual(stored["schema_version"], ClassificationRegistry.SCHEMA_VERSION)
        self.assertFalse(list(self.config_path.parent.glob("classifications.json.*.tmp")))

    def test_save_refuses_to_overwrite_external_changes(self):
        external_data = json.loads(self.config_path.read_text(encoding="utf-8"))
        external_data["external_marker"] = "preserve me"
        self.config_path.write_text(
            json.dumps(external_data, ensure_ascii=False), encoding="utf-8"
        )
        external_bytes = self.config_path.read_bytes()

        decisions = self.registry.decisions
        decisions[0]["enabled"] = False
        self.registry.decisions = decisions
        result = self.registry.save_config(
            expected_fingerprint=self.initial_fingerprint
        )

        self.assertFalse(result)
        self.assertEqual(self.registry.last_save_error, "conflict")
        self.assertEqual(self.config_path.read_bytes(), external_bytes)
        self.assertEqual(
            json.loads(self.config_path.read_text(encoding="utf-8"))["external_marker"],
            "preserve me",
        )

    def test_save_without_expected_fingerprint_remains_backward_compatible(self):
        decisions = self.registry.decisions
        decisions[0]["enabled"] = False
        self.registry.decisions = decisions
        self.assertTrue(self.registry.save_config())
        reloaded = ClassificationRegistry(self.config_path)
        self.assertFalse(reloaded.get_decision(1)["enabled"])

    def test_schema_two_classifications_migrate_with_default_background_color(self):
        legacy_decisions = copy.deepcopy(DEFAULT_DECISIONS)
        for decision in legacy_decisions:
            decision.pop("background_color", None)
            decision.pop("show_character_icons", None)
            decision.pop("use_primary_character_icons", None)
        legacy_decisions.append({
            "id": 9,
            "name": "Custom Characters",
            "order": 9,
            "enabled": True,
            "handler": "move_to_subfolder",
            "year_mode": "required",
            "base_path": "{BASE_INTERNAL}/{year}",
            "folder_source": "filesystem",
            "requires_internal": True,
            "allow_create": True,
            "allow_rename": True,
            "allow_delete": True,
            "behaviour_second_line": "character_metadata",
        })
        self.config_path.write_text(
            json.dumps({"schema_version": 4, "decisions": legacy_decisions}),
            encoding="utf-8",
        )

        migrated = ClassificationRegistry(self.config_path)

        self.assertEqual(migrated.SCHEMA_VERSION, 6)
        self.assertEqual(migrated.get_decision(2)["background_color"], "")
        self.assertTrue(migrated.get_decision(2)["show_character_icons"])
        self.assertTrue(migrated.get_decision(9)["show_character_icons"])
        self.assertFalse(migrated.get_decision(2)["use_primary_character_icons"])
        self.assertFalse(migrated.get_decision(9)["use_primary_character_icons"])
        stored = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.assertEqual(stored["schema_version"], 6)
        self.assertEqual(
            next(item for item in stored["decisions"] if item["id"] == 2)["background_color"],
            "",
        )

    def test_invalid_background_color_is_rejected_by_registry(self):
        decisions = copy.deepcopy(self.registry.decisions)
        decisions[1]["background_color"] = "blue"
        with self.assertRaisesRegex(ValueError, "background_color"):
            ClassificationRegistry.validate_decisions(decisions)

    def test_corrupt_file_is_reported_and_preserved_on_load(self):
        self.config_path.write_text("{broken", encoding="utf-8")
        registry = ClassificationRegistry(self.config_path)
        self.assertTrue(registry.load_error)
        self.assertEqual(self.config_path.read_text(encoding="utf-8"), "{broken")
        self.assertEqual(len(registry.decisions), len(DEFAULT_DECISIONS))




if __name__ == "__main__":
    unittest.main()