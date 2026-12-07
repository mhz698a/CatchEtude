"""Tests for the independent pinned-folder registry."""
import json
import tempfile
import unittest
from pathlib import Path

from pinned_folders_registry import PinnedFolderRegistry


class TestPinnedFolderRegistry(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.conflicts = self.root / "_conflicts"
        self.conflicts.mkdir()
        self.settings = self.root / "appdata" / "pinned_folders.json"

    def tearDown(self):
        self.temp.cleanup()

    def make_registry(self):
        return PinnedFolderRegistry(self.settings, self.conflicts)

    def test_first_run_registers_conflicts_as_factory_folder(self):
        registry = self.make_registry()
        folders = registry.get_folders()

        self.assertEqual(len(folders), 1)
        self.assertEqual(folders[0]["id"], PinnedFolderRegistry.FACTORY_CONFLICTS_ID)
        self.assertEqual(folders[0]["kind"], "conflicts")
        self.assertEqual(Path(folders[0]["path"]).resolve(), self.conflicts.resolve())
        self.assertTrue(self.settings.is_file())

    def test_factory_folder_can_be_unpinned_without_deleting_directory(self):
        registry = self.make_registry()
        removed = registry.unpin_folder(PinnedFolderRegistry.FACTORY_CONFLICTS_ID)

        self.assertEqual(removed["kind"], "conflicts")
        self.assertTrue(self.conflicts.is_dir())
        self.assertEqual(registry.get_folders(), [])
        self.assertEqual(self.make_registry().get_folders(), [])

    def test_custom_folder_is_persisted_with_stable_id(self):
        registry = self.make_registry()
        custom = self.root / "Archive"
        custom.mkdir()

        added = registry.add_folder(custom)
        reloaded = self.make_registry().get_folder(added["id"])

        self.assertEqual(reloaded["path"], str(custom.resolve()))
        self.assertEqual(reloaded["name"], "Archive")
        self.assertEqual(reloaded["kind"], "custom")

    def test_nonexistent_and_non_directory_paths_are_rejected(self):
        registry = self.make_registry()
        with self.assertRaises(FileNotFoundError):
            registry.add_folder(self.root / "missing")

        file_path = self.root / "not-a-folder.txt"
        file_path.write_text("x", encoding="utf-8")
        with self.assertRaises(NotADirectoryError):
            registry.add_folder(file_path)

    def test_duplicate_path_is_rejected_case_insensitively(self):
        registry = self.make_registry()
        with self.assertRaises(ValueError):
            registry.add_folder(self.conflicts)

    def test_unpin_custom_folder_keeps_its_contents(self):
        registry = self.make_registry()
        custom = self.root / "Archive"
        custom.mkdir()
        payload = custom / "keep.txt"
        payload.write_text("preserve", encoding="utf-8")

        added = registry.add_folder(custom)
        registry.unpin_folder(added["id"])

        self.assertTrue(payload.is_file())
        self.assertEqual(payload.read_text(encoding="utf-8"), "preserve")

    def test_corrupt_registry_is_not_overwritten(self):
        self.settings.parent.mkdir(parents=True)
        original = '{"schema_version": 999, "folders": []}'
        self.settings.write_text(original, encoding="utf-8")

        registry = self.make_registry()

        self.assertIsNotNone(registry.load_error)
        self.assertEqual(self.settings.read_text(encoding="utf-8"), original)
        self.assertEqual(
            registry.get_folders()[0]["id"],
            PinnedFolderRegistry.FACTORY_CONFLICTS_ID,
        )

    def test_registry_file_contains_only_metadata_not_folder_contents(self):
        registry = self.make_registry()
        custom = self.root / "Archive"
        custom.mkdir()
        (custom / "data.bin").write_bytes(b"payload")
        registry.add_folder(custom)

        data = json.loads(self.settings.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(len(data["folders"]), 2)
        self.assertNotIn("data.bin", self.settings.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
