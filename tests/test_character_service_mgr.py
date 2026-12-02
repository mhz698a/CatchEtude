"""Tests for the native in-process Character data service."""

import tempfile
import unittest
from pathlib import Path

from PyQt6.QtCore import QCoreApplication

import config
from character_cache_mgr import CharacterCacheManager
from character_service_mgr import CharacterLoadTask, CharacterDataService
from character_mgr import CharacterListModel


_APP = QCoreApplication.instance() or QCoreApplication([])


class TestCharacterLoadTask(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.internal = self.root / "Internal"
        self.cache_dir = self.root / "cache"
        self.internal.mkdir()
        self.cache_dir.mkdir()

        self.original_base = config.BASE_INTERNAL
        self.original_cache = config.CACHE_DIR
        self.original_images = config.IMAGES_FOLDER
        config.BASE_INTERNAL = self.internal
        config.CACHE_DIR = self.cache_dir
        config.IMAGES_FOLDER = "album"

    def tearDown(self):
        config.BASE_INTERNAL = self.original_base
        config.CACHE_DIR = self.original_cache
        config.IMAGES_FOLDER = self.original_images
        self.temp.cleanup()

    def _create_character_root(self):
        year = 2025
        root = self.internal / str(year) / "22. album"
        root.mkdir(parents=True)
        first = root / "22. 03;Mira;Mira Character;1990-04-05;18"
        second = root / "22. _;_;Alias;_;_"
        first.mkdir()
        second.mkdir()
        return root, first, second

    def _run_task(self, year=2025, generation=1, cancel_event=None):
        import threading

        pause_event = threading.Event()
        pause_event.set()
        task = CharacterLoadTask(
            year,
            generation,
            pause_event,
            cancel_event or threading.Event(),
        )
        loaded = []
        failures = []
        task.signals.loaded.connect(lambda gen, items: loaded.append((gen, items)))
        task.signals.failed.connect(lambda gen, message: failures.append((gen, message)))
        task.run()
        return loaded, failures

    def test_loads_folders_in_name_order_and_preserves_parsed_metadata(self):
        _, first, second = self._create_character_root()

        loaded, failures = self._run_task(generation=7)

        self.assertEqual(failures, [])
        self.assertEqual(len(loaded), 1)
        generation, items = loaded[0]
        self.assertEqual(generation, 7)
        self.assertEqual([Path(item["path"]).name for item in items], [
            first.name,
            second.name,
        ])
        self.assertEqual(items[0]["num"], 3)
        self.assertEqual(items[0]["alter"], "Mira")
        self.assertEqual(items[0]["name"], "Mira Character")
        self.assertEqual(items[0]["birthday_iso"], "1990-04-05")
        self.assertEqual(items[0]["origin_age"], 18)
        self.assertEqual(items[0]["file_count"], 0)
        self.assertEqual(items[0]["size_mb_str"], "...")

    def test_reuses_statistics_from_the_shared_character_cache(self):
        _, first, _ = self._create_character_root()
        cache = CharacterCacheManager(2025)
        metadata = {
            "num": 3,
            "alter": "Mira",
            "name": "Mira Character",
            "birthday_iso": "1990-04-05",
            "origin_age": 18,
        }
        cache.update_folder(
            str(first),
            first.stat().st_mtime_ns,
            entry_count=2,
            file_count=17,
            total_size=2048,
            metadata=metadata,
            age_str="cached age",
            size_mb_str="2.0 MB",
        )
        cache.save()

        loaded, failures = self._run_task(generation=8)

        self.assertEqual(failures, [])
        item = next(item for item in loaded[0][1] if item["path"] == str(first))
        self.assertEqual(item["file_count"], 17)
        self.assertEqual(item["total_size"], 2048)
        self.assertEqual(item["age_str"], "cached age")
        self.assertEqual(item["size_mb_str"], "2.0 MB")

    def test_removes_cache_entries_for_folders_that_no_longer_exist(self):
        self._create_character_root()
        cache = CharacterCacheManager(2025)
        cache.data[str(self.root / "missing" / "folder")] = {"file_count": 2}
        cache._dirty = True
        cache.save()

        loaded, failures = self._run_task(generation=9)

        self.assertEqual(failures, [])
        refreshed = CharacterCacheManager(2025)
        self.assertNotIn(str(self.root / "missing" / "folder"), refreshed.data)
        self.assertEqual(len(loaded[0][1]), 2)

    def test_cancelled_request_does_not_emit_a_partial_batch(self):
        import threading

        self._create_character_root()
        cancelled = threading.Event()
        cancelled.set()

        loaded, failures = self._run_task(generation=10, cancel_event=cancelled)

        self.assertEqual(loaded, [])
        self.assertEqual(failures, [])

    def test_missing_character_root_returns_an_empty_batch(self):
        loaded, failures = self._run_task(year=2024, generation=11)
        self.assertEqual(failures, [])
        self.assertEqual(loaded, [(11, [])])


class TestCharacterDataService(unittest.TestCase):
    def test_model_uses_in_process_service_without_local_sockets(self):
        model = CharacterListModel()
        try:
            self.assertFalse(hasattr(model, "server"))
            self.assertIsInstance(model.data_service, CharacterDataService)
            self.assertEqual(model.data_service._pool.maxThreadCount(), 1)
        finally:
            model.shutdown()


if __name__ == "__main__":
    unittest.main()
