"""Regression tests for JSON-driven classification routing."""
import os
import sys
import ctypes
import json
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# The application has Windows APIs, but these tests only exercise path resolution.
if not hasattr(ctypes, "windll"):
    class MockWinDLL:
        def __getattr__(self, name):
            class MockDLL:
                def __getattr__(self, func):
                    return lambda *args, **kwargs: 1
            return MockDLL()
    ctypes.windll = MockWinDLL()
    ctypes.WinDLL = lambda name, **kwargs: MockWinDLL()
if not hasattr(ctypes, "WINFUNCTYPE"):
    ctypes.WINFUNCTYPE = ctypes.CFUNCTYPE

for module_name in ("win32file", "win32con"):
    try:
        __import__(module_name)
    except ImportError:
        sys.modules[module_name] = type("Mock" + module_name, (), {})()
try:
    import pywintypes
except ImportError:
    sys.modules["pywintypes"] = type("MockPyWinTypes", (), {"error": Exception})
try:
    import send2trash
except ImportError:
    sys.modules["send2trash"] = type(
        "MockSend2Trash", (), {"send2trash": staticmethod(lambda path: True)}
    )

import config
from classification_registry import ClassificationRegistry
from decision_dispatcher import DecisionDispatcher
from fallback_utils import compute_destination

class TestDecisionDispatcher(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.internal=self.root/"Internal"
        self.internal.mkdir()
        self.conflicts=self.root/"Conflicts"
        self.docs=self.root/"Documents"
        self.family=self.root/"Family"
        self.config_path=self.root/"classifications.json"
        self.original={k:getattr(config,k) for k in ("CLASSIFICATIONS_JSON_PATH","BASE_INTERNAL","CONFLICTS","ONEDRIVE_DOCS","ONEDRIVE_DOCTOS_FAMILIA","IMAGES_FOLDER","MUSIC_FOLDER","OVERWORLD_FOLDER")}
        config.CLASSIFICATIONS_JSON_PATH=self.config_path
        config.BASE_INTERNAL=self.internal
        config.CONFLICTS=self.conflicts
        config.ONEDRIVE_DOCS=self.docs
        config.ONEDRIVE_DOCTOS_FAMILIA=self.family

    def tearDown(self):
        for key,value in self.original.items():
            setattr(config,key,value)
        self.temp.cleanup()

    def _write_decisions(self,decisions):
        self.config_path.write_text(json.dumps({"schema_version":4,"decisions":decisions}),encoding="utf-8")
        return ClassificationRegistry(self.config_path)

    def test_legacy_config_migrates_handlers_and_preserves_custom_decisions(self):
        legacy_decisions = [
            {
                "id": 2,
                "name": "Personajes",
                "name_key": "type_2",
                "icon": "me-gusta.png",
                "enabled": True,
                "order": 2,
                "handler": "subfolder_year",
                "year_mode": "required",
                "base_path": "{BASE_INTERNAL}/{year}/{year_prefix}. album",
                "folder_source": "filesystem",
            },
            {
                "id": 3,
                "name": "Episodios",
                "name_key": "type_3",
                "icon": "película.png",
                "enabled": True,
                "order": 3,
                "handler": "episode",
                "year_mode": "required",
                "folder_source": "filesystem",
            },
            {
                "id": 5,
                "name": "Academico",
                "name_key": "type_5",
                "icon": "aula-de-google.png",
                "enabled": True,
                "order": 5,
                "handler": "docs",
                "year_mode": "none",
                "folder_source": "onedrive",
                "allow_create": False,
            },
            {
                "id": 6,
                "name": "Tramites",
                "name_key": "type_6",
                "icon": "identificación-verificada.png",
                "enabled": True,
                "order": 6,
                "handler": "docs",
                "year_mode": "none",
                "folder_source": "onedrive",
                "allow_create": False,
            },
            {
                "id": 99,
                "name": "Custom",
                "handler": "move_to_subfolder",
                "year_mode": "none",
                "base_path": "D:/Custom",
                "folder_source": "filesystem",
            },
        ]
        self.config_path.write_text(
            json.dumps({"schema_version": 1, "decisions": legacy_decisions}),
            encoding="utf-8",
        )

        registry = ClassificationRegistry(self.config_path)

        characters = registry.get_decision(2)
        episodes = registry.get_decision(3)
        custom = registry.get_decision(99)
        self.assertEqual(characters["handler"], "move_to_subfolder")
        self.assertEqual(characters["folder_contains"], "{IMAGES_FOLDER}")
        self.assertEqual(
            characters["base_path"], "{BASE_INTERNAL}/{year}"
        )
        self.assertEqual(episodes["handler"], "move_to_subfolder")
        self.assertEqual(episodes["folder_contains"], "___[")
        self.assertEqual(episodes["behaviour_second_line"], "last_file")
        academic = registry.get_decision(5)
        family = registry.get_decision(6)
        self.assertEqual(academic["handler"], "move_to_subfolder")
        self.assertEqual(academic["folder_source"], "filesystem")
        self.assertEqual(academic["base_path"], "{ONEDRIVE_DOCS}")
        self.assertEqual(family["handler"], "move_to_subfolder")
        self.assertEqual(family["folder_source"], "filesystem")
        self.assertEqual(family["base_path"], "{ONEDRIVE_DOCTOS_FAMILIA}")
        self.assertIsNotNone(custom)
        self.assertEqual(custom["base_path"], "D:/Custom")

        saved = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["schema_version"], 6)

    def test_legacy_keep_decision_migrates_to_pinned_destinations(self):
        legacy = {
            "id": 1,
            "name": "Keep in downloads",
            "name_key": "type_1",
            "icon": "descargas.png",
            "enabled": True,
            "order": 1,
            "handler": "keep",
            "year_mode": "none",
            "folder_source": "none",
        }
        registry = self._write_decisions([legacy])
        decision = registry.get_decision(1)

        self.assertEqual(decision["handler"], "pinned_destinations")
        self.assertNotIn("name", decision)
        saved = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["schema_version"], 6)

        source = self.root / "pending.txt"
        source.write_text("pending", encoding="utf-8")
        destination = DecisionDispatcher(registry=registry).resolve_destination(
            decision, source, new_name="renamed"
        )
        self.assertEqual(destination, self.conflicts / "renamed.txt")

    def test_episode_default_declares_folder_contains_and_secondary_line(self):
        episode=ClassificationRegistry(self.config_path).get_decision(3)
        self.assertEqual(episode["folder_contains"],"___[")
        self.assertEqual(episode["behaviour_second_line"],"last_file")
        self.assertEqual(episode["handler"],"move_to_subfolder")

    def test_default_episode_folder_matches_literal_marker_anywhere_in_name(self):
        year_dir = self.internal / "2010"
        year_dir.mkdir()
        non_match = year_dir / "07. [No marker]"
        expected = year_dir / "99. Archive ___[Any content can go here]"
        non_match.mkdir()
        expected.mkdir()

        registry = ClassificationRegistry(self.config_path)
        decision = registry.get_decision(3)

        self.assertEqual(decision["folder_contains"], "___[")
        self.assertEqual(
            decision["folder_fallback"],
            "{BASE_INTERNAL}/{year}",
        )
        self.assertEqual(
            DecisionDispatcher(registry=registry).resolve_base_path(decision, 2010),
            expected,
        )

    def test_previous_incorrect_episode_pattern_is_migrated_back_to_literal_marker(self):
        decision = {
            "id": 3,
            "name_key": "type_3",
            "icon": "película.png",
            "enabled": True,
            "order": 3,
            "handler": "move_to_subfolder",
            "year_mode": "required",
            "base_path": "{BASE_INTERNAL}/{year}",
            "folder_contains": "{year_prefix}. __[",
            "folder_fallback": "{BASE_INTERNAL}/{year}",
            "folder_source": "filesystem",
            "requires_internal": True,
            "allow_create": True,
            "allow_rename": True,
            "allow_delete": True,
            "behaviour_second_line": "last_file",
        }
        registry = self._write_decisions([decision])
        self.assertEqual(registry.get_decision(3)["folder_contains"], "___[")

        saved = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["decisions"][0]["folder_contains"], "___[")

    def test_folder_contains_resolves_episode_parent_without_fixed_id(self):
        year_dir=self.internal/"2025"
        year_dir.mkdir()
        (year_dir/"22. Other folder").mkdir()
        expected=year_dir/"22. ___[Series]"
        expected.mkdir()
        decision={"id":99,"name":"Custom episodes","handler":"move_to_subfolder","year_mode":"required","base_path":"{BASE_INTERNAL}/{year}","folder_contains":"___[","folder_fallback":"{BASE_INTERNAL}/{year}"}
        registry=self._write_decisions([decision])
        self.assertEqual(DecisionDispatcher(registry=registry).resolve_base_path(decision,2025),expected)

    def test_compute_destination_uses_custom_id_and_folder_contains(self):
        year_dir=self.internal/"2025"
        year_dir.mkdir()
        episode_parent=year_dir/"22. ___[Series]"
        episode_parent.mkdir()
        source=self.root/"episode.mkv"
        source.write_bytes(b"video")
        definition={"id":99,"name":"Custom episodes","handler":"move_to_subfolder","year_mode":"required","base_path":"{BASE_INTERNAL}/{year}","folder_contains":"___[","folder_fallback":"{BASE_INTERNAL}/{year}","folder_source":"filesystem","enabled":True,"order":1}
        self._write_decisions([definition])
        destination=compute_destination({"movement_type":99,"year":2025,"sub":"Season 01","new_name":"episode-renamed"},source)
        expected=episode_parent/"Season 01"/"episode-renamed.mkv"
        self.assertEqual(destination,expected)
        self.assertTrue(expected.parent.is_dir())

    def test_default_folder_contains_uses_configurable_folder_names(self):
        year_dir = self.internal / "2025"
        year_dir.mkdir()
        configured_values = {
            "IMAGES_FOLDER": "custom-images",
            "MUSIC_FOLDER": "custom-audio",
            "OVERWORLD_FOLDER": "custom-overworld",
        }
        for key, value in configured_values.items():
            setattr(config, key, value)
            (year_dir / f"22. {value}").mkdir()

        registry = ClassificationRegistry(self.config_path)
        dispatcher = DecisionDispatcher(registry=registry)
        for decision_id, key in (
            (2, "IMAGES_FOLDER"),
            (4, "MUSIC_FOLDER"),
            (8, "OVERWORLD_FOLDER"),
        ):
            decision = registry.get_decision(decision_id)
            self.assertEqual(
                dispatcher.resolve_base_path(decision, 2025),
                year_dir / f"22. {configured_values[key]}",
            )

    def test_stale_music_fallback_is_migrated_without_changing_episode_fallback(self):
        stale_music = {
            "id": 4,
            "name_key": "type_4",
            "icon": "música.png",
            "enabled": True,
            "order": 4,
            "handler": "move_to_subfolder",
            "year_mode": "required",
            "base_path": "{BASE_INTERNAL}/{year}",
            "folder_contains": "{MUSIC_FOLDER}",
            "folder_fallback": "{BASE_INTERNAL}/{year}",
            "folder_source": "filesystem",
            "requires_internal": True,
            "allow_create": True,
            "allow_rename": True,
            "allow_delete": True,
        }
        registry = self._write_decisions([stale_music])
        decision = registry.get_decision(4)

        self.assertEqual(
            decision["folder_fallback"],
            "{BASE_INTERNAL}/{year}/{year_prefix}. {MUSIC_FOLDER}",
        )

        year_dir = self.internal / "2010"
        year_dir.mkdir()
        (year_dir / "03. music archive").mkdir()
        expected = year_dir / "07. music"
        expected.mkdir()
        config.MUSIC_FOLDER = "music"

        self.assertEqual(
            DecisionDispatcher(registry=registry).resolve_base_path(decision, 2010),
            expected,
        )

        episode = ClassificationRegistry._default_by_id()[3]
        migrated_episode = ClassificationRegistry._migrate_decision(
            registry, episode
        )
        self.assertEqual(migrated_episode["folder_fallback"], "{BASE_INTERNAL}/{year}")
        self.assertEqual(migrated_episode["folder_contains"], "___[")

    def test_default_music_2010_uses_numbered_fallback_before_partial_matches(self):
        year_dir = self.internal / "2010"
        year_dir.mkdir()
        (year_dir / "03. music archive").mkdir()
        expected = year_dir / "07. music"
        expected.mkdir()

        config.MUSIC_FOLDER = "music"
        registry = ClassificationRegistry(self.config_path)
        decision = registry.get_decision(4)

        self.assertEqual(decision["folder_contains"], "{MUSIC_FOLDER}")
        self.assertEqual(
            decision["folder_fallback"],
            "{BASE_INTERNAL}/{year}/{year_prefix}. {MUSIC_FOLDER}",
        )
        self.assertEqual(
            DecisionDispatcher(registry=registry).resolve_base_path(decision, 2010),
            expected,
        )

    def test_music_container_resolution_stays_at_year_level_for_all_years(self):
        config.MUSIC_FOLDER = "music"
        registry = ClassificationRegistry(self.config_path)
        decision = registry.get_decision(4)
        decision["base_path"] = "{BASE_INTERNAL}/{year}/{year_prefix}. {MUSIC_FOLDER}"
        # Simulate a stale nested fallback that points to a music-named
        # subfolder inside the real container. It must never become the base.
        decision["folder_fallback"] = (
            "{BASE_INTERNAL}/{year}/{year_prefix}. {MUSIC_FOLDER}/"
            "{year_prefix}. b.r.baby_music_box"
        )

        dispatcher = DecisionDispatcher(registry=registry)
        for year in (2010, 2027):
            with self.subTest(year=year):
                year_dir = self.internal / str(year)
                prefix = f"{year - 2003:02d}"
                music_container = year_dir / f"{prefix}. music"
                nested_music_named_folder = (
                    music_container / f"{prefix}. b.r.baby_music_box"
                )
                nested_music_named_folder.mkdir(parents=True)

                resolved = dispatcher.resolve_base_path(decision, year)

                self.assertEqual(resolved, music_container)
                self.assertNotEqual(resolved, nested_music_named_folder)

    def test_music_does_not_treat_baby_music_folder_as_year_container(self):
        year_dir = self.internal / "2010"
        year_dir.mkdir()
        misleading = year_dir / "07. b.r.baby_music_box"
        misleading.mkdir()

        decision = {
            "id": 4,
            "handler": "move_to_subfolder",
            "year_mode": "required",
            "base_path": "{BASE_INTERNAL}/{year}",
            "folder_contains": "music",
            "folder_fallback": "{BASE_INTERNAL}/{year}/07. b.r.baby_music_box",
        }

        resolved = DecisionDispatcher().resolve_base_path(decision, 2010)

        self.assertEqual(resolved, year_dir / "07. music")
        self.assertNotEqual(resolved, misleading)

    def test_existing_music_fallback_is_used_before_optional_folder_matcher(self):
        year_dir = self.internal / "2010"
        year_dir.mkdir()
        expected = year_dir / "07. music"
        expected.mkdir()
        decision = {
            "id": 4,
            "handler": "move_to_subfolder",
            "year_mode": "required",
            "base_path": "{BASE_INTERNAL}/{year}",
            "folder_contains": "",
            "folder_fallback": "{BASE_INTERNAL}/{year}/{year_prefix}. music",
        }

        self.assertEqual(
            DecisionDispatcher().resolve_base_path(decision, 2010),
            expected,
        )

    def test_existing_configured_fallback_wins_over_other_partial_matches(self):
        year_dir = self.internal / "2010"
        year_dir.mkdir()
        unrelated = year_dir / "03. music archive"
        expected = year_dir / "07. music"
        unrelated.mkdir()
        expected.mkdir()
        decision = {
            "id": 4,
            "handler": "move_to_subfolder",
            "year_mode": "required",
            "base_path": "{BASE_INTERNAL}/{year}",
            "folder_contains": "music",
            "folder_fallback": "{BASE_INTERNAL}/{year}/{year_prefix}. music",
        }

        resolved = DecisionDispatcher().resolve_base_path(decision, 2010)

        self.assertEqual(resolved, expected)

    def test_ambiguous_partial_matches_use_configured_fallback(self):
        year_dir = self.internal / "2010"
        year_dir.mkdir()
        (year_dir / "03. music archive").mkdir()
        (year_dir / "08. music extras").mkdir()
        fallback = year_dir / "07. music"
        decision = {
            "id": 4,
            "handler": "move_to_subfolder",
            "year_mode": "required",
            "base_path": "{BASE_INTERNAL}/{year}",
            "folder_contains": "music",
            "folder_fallback": "{BASE_INTERNAL}/{year}/{year_prefix}. music",
        }

        resolved = DecisionDispatcher().resolve_base_path(decision, 2010)

        self.assertEqual(resolved, fallback)

    def test_folder_contains_is_case_insensitive_and_has_fallback(self):
        year_dir=self.internal/"2024"
        year_dir.mkdir()
        matched=year_dir/"18. ___[ARCHIVE]"
        matched.mkdir()
        decision={"id":91,"handler":"move_to_subfolder","year_mode":"required","base_path":"{BASE_INTERNAL}/{year}","folder_contains":"archive","folder_fallback":"{BASE_INTERNAL}/{year}/fallback"}
        dispatcher=DecisionDispatcher(registry=ClassificationRegistry(self.config_path))
        self.assertEqual(dispatcher.resolve_base_path(decision,2024),matched)
        matched.rmdir()
        self.assertEqual(dispatcher.resolve_base_path(decision,2024),year_dir/"fallback")

    def test_documents_use_the_configured_path_without_id_rules(self):
        decision={"id":42,"handler":"move_to_subfolder","year_mode":"none","base_path":"{ONEDRIVE_DOCS}","folder_source":"filesystem"}
        source=self.root/"notes.txt"
        source.write_text("notes",encoding="utf-8")
        destination=DecisionDispatcher(registry=ClassificationRegistry(self.config_path)).resolve_destination(decision,source,new_name="notes")
        self.assertEqual(destination,self.docs/"notes.txt")
        self.assertTrue(self.docs.is_dir())

if __name__=="__main__":
    unittest.main()