"""Regression tests for classification registry migrations."""
import copy
import json
import tempfile
import unittest
from pathlib import Path

from classification_registry import ClassificationRegistry, DEFAULT_DECISIONS


class TestClassificationRegistryMigration(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "classifications.json"

    def tearDown(self):
        self.temp.cleanup()

    def write_config(self, schema_version, decisions):
        self.path.write_text(
            json.dumps({"schema_version": schema_version, "decisions": decisions}),
            encoding="utf-8",
        )

    def test_migrates_legacy_localized_name_dictionary(self):
        decisions = copy.deepcopy(DEFAULT_DECISIONS)
        decisions[0]["handler"] = "keep"
        decisions[0]["name"] = {
            "en": "Keep in downloads",
            "es": "Mantener en descargas",
        }
        self.write_config(5, decisions)

        registry = ClassificationRegistry(self.path)

        self.assertIsNone(registry.load_error)
        decision = registry.get_decision(1)
        self.assertEqual(decision["handler"], "pinned_destinations")
        self.assertNotIn("name", decision)
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(saved["schema_version"], ClassificationRegistry.SCHEMA_VERSION)

    def test_preserves_custom_localized_name_dictionary(self):
        decisions = copy.deepcopy(DEFAULT_DECISIONS)
        decisions[0]["name"] = {"en": "My destinations", "es": "Mis destinos"}
        self.write_config(ClassificationRegistry.SCHEMA_VERSION, decisions)

        registry = ClassificationRegistry(self.path)

        self.assertIsNone(registry.load_error)
        self.assertEqual(
            registry.get_decision(1)["name"],
            {"en": "My destinations", "es": "Mis destinos"},
        )


if __name__ == "__main__":
    unittest.main()
