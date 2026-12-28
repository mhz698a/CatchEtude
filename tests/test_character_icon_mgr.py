"""Tests for resolving and loading icons from character credential JSON."""
import json
import os
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6 import QtCore, QtGui

from character_icon_mgr import (
    CharacterIconScanWorker,
    build_character_icon_scan_folders,
    load_character_icon_image,
    _load_character_icon_thumbnail,
    resolve_character_credential_path,
    resolve_character_icon_path,
)


class TestCharacterIconResolution(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.folder = self.root / "22. 03;Alias;Name;1990-04-05;18"
        self.folder.mkdir()

        self.image_path = self.folder / "portrait.png"
        image = QtGui.QImage(80, 40, QtGui.QImage.Format.Format_ARGB32)
        image.fill(QtGui.QColor("#336699"))
        self.assertTrue(image.save(str(self.image_path), "PNG"))

        credential = {
            "character_data": {
                "year": 2025,
                "name": "Name",
                "alterego": "Alias",
                "icon_path": "portrait.png",
            }
        }
        (self.folder / "__Name__.json").write_text(
            json.dumps(credential), encoding="utf-8"
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_resolves_relative_icon_path_from_character_json(self):
        self.assertEqual(resolve_character_icon_path(self.folder), self.image_path.resolve())

    def test_resolves_secondary_icon_independently_from_primary_icon(self):
        secondary_path = self.folder / "second.png"
        image = QtGui.QImage(64, 48, QtGui.QImage.Format.Format_ARGB32)
        image.fill(QtGui.QColor("#884422"))
        self.assertTrue(image.save(str(secondary_path), "PNG"))

        credential_path = self.folder / "__Name__.json"
        payload = json.loads(credential_path.read_text(encoding="utf-8"))
        payload["character_data"]["icon_snd_path"] = secondary_path.name
        credential_path.write_text(json.dumps(payload), encoding="utf-8")

        self.assertEqual(resolve_character_icon_path(self.folder), self.image_path.resolve())
        self.assertEqual(
            resolve_character_icon_path(self.folder, "icon_snd_path"),
            secondary_path.resolve(),
        )
        _load_character_icon_thumbnail.cache_clear()
        secondary_thumbnail = load_character_icon_image(
            self.folder,
            icon_field="icon_snd_path",
        )
        self.assertFalse(secondary_thumbnail.isNull())
        cached_thumbnail = load_character_icon_image(
            self.folder,
            icon_field="icon_snd_path",
        )
        self.assertFalse(cached_thumbnail.isNull())
        self.assertEqual(_load_character_icon_thumbnail.cache_info().hits, 1)

    def test_empty_secondary_icon_does_not_fall_back_to_primary(self):
        credential_path = self.folder / "__Name__.json"
        payload = json.loads(credential_path.read_text(encoding="utf-8"))
        payload["character_data"]["icon_snd_path"] = ""
        credential_path.write_text(json.dumps(payload), encoding="utf-8")

        self.assertIsNone(resolve_character_icon_path(self.folder, "icon_snd_path"))
        self.assertTrue(
            load_character_icon_image(self.folder, icon_field="icon_snd_path").isNull()
        )

    def test_loads_square_thumbnail_from_json_icon_path(self):
        image = load_character_icon_image(self.folder, size=40)
        self.assertFalse(image.isNull())
        self.assertEqual(image.size(), QtCore.QSize(40, 40))

    def test_invalid_character_folder_is_not_treated_as_character_icon(self):
        generic = self.root / "Reference documents"
        generic.mkdir()
        self.assertIsNone(resolve_character_icon_path(generic))
        self.assertTrue(load_character_icon_image(generic).isNull())

    def test_missing_image_does_not_produce_a_thumbnail(self):
        payload = json.loads(
            (self.folder / "__Name__.json").read_text(encoding="utf-8")
        )
        payload["character_data"]["icon_path"] = "missing.png"
        (self.folder / "__Name__.json").write_text(
            json.dumps(payload), encoding="utf-8"
        )
        self.assertIsNone(resolve_character_icon_path(self.folder))
        self.assertTrue(load_character_icon_image(self.folder).isNull())

    def test_resolves_character_credentials_in_noncanonical_folder_names(self):
        folder = self.root / "Alternate character storage"
        folder.mkdir()
        image_path = folder / "alternate.png"
        image = QtGui.QImage(32, 32, QtGui.QImage.Format.Format_ARGB32)
        image.fill(QtGui.QColor("#884422"))
        self.assertTrue(image.save(str(image_path), "PNG"))

        credential_path = folder / "__Name__.json"
        credential_path.write_text(
            json.dumps({
                "character_data": {
                    "name": "Name",
                    "icon_path": "alternate.png",
                }
            }),
            encoding="utf-8",
        )

        self.assertEqual(
            resolve_character_credential_path(folder), credential_path
        )
        self.assertEqual(
            resolve_character_icon_path(folder), image_path.resolve()
        )
        loaded = load_character_icon_image(folder)
        self.assertFalse(loaded.isNull())
        self.assertEqual(loaded.size(), QtCore.QSize(40, 40))

    def test_ignores_json_files_without_character_data(self):
        folder = self.root / "Generic folder"
        folder.mkdir()
        (folder / "__settings__.json").write_text(
            json.dumps({"settings": {"icon_path": "portrait.png"}}),
            encoding="utf-8",
        )

        self.assertIsNone(resolve_character_credential_path(folder))
        self.assertIsNone(resolve_character_icon_path(folder))

    def test_icon_worker_scans_noncanonical_character_folder_for_any_decision_id(self):
        folder = self.root / "Additional classification" / "Named character"
        folder.mkdir(parents=True)
        image_path = folder / "portrait.png"
        image = QtGui.QImage(48, 48, QtGui.QImage.Format.Format_ARGB32)
        image.fill(QtGui.QColor("#225588"))
        self.assertTrue(image.save(str(image_path), "PNG"))
        (folder / "__Name__.json").write_text(
            json.dumps({
                "character_data": {"name": "Name", "icon_path": "portrait.png"}
            }),
            encoding="utf-8",
        )

        worker = CharacterIconScanWorker(
            [folder], generation=12, decision_id=47
        )
        received = []
        worker.icon_ready.connect(
            lambda generation, decision_id, name, icon: received.append(
                (generation, decision_id, name, icon)
            )
        )
        worker.run()

        self.assertEqual(len(received), 1)
        self.assertEqual(received[0][:3], (12, 47, "Named character"))
        self.assertFalse(received[0][3].isNull())

    def test_secondary_folders_are_mapped_to_primary_character_tree(self):
        local_base = self.root / "secondary"
        primary_base = self.root / "primary"
        local_names = ["Character A", "Character B"]
        for name in local_names:
            (local_base / name).mkdir(parents=True)
        primary_character = primary_base / "Character A"
        primary_character.mkdir(parents=True)
        image_path = primary_character / "portrait.png"
        image = QtGui.QImage(40, 40, QtGui.QImage.Format.Format_ARGB32)
        image.fill(QtGui.QColor("#446688"))
        self.assertTrue(image.save(str(image_path), "PNG"))
        (primary_character / "__Name__.json").write_text(
            json.dumps({
                "character_data": {
                    "name": "Name",
                    "icon_path": "portrait.png",
                }
            }),
            encoding="utf-8",
        )

        folders = build_character_icon_scan_folders(
            local_names, primary_base
        )

        self.assertEqual(folders, [primary_character])
        self.assertIsNotNone(resolve_character_icon_path(folders[0]))
        self.assertIsNone(
            resolve_character_credential_path(local_base / "Character A")
        )

    def test_primary_source_resolver_uses_expected_json_without_fallback_glob(self):
        with patch("character_icon_mgr.Path.glob", side_effect=AssertionError("fallback scan")):
            self.assertEqual(
                resolve_character_icon_path(self.folder), self.image_path.resolve()
            )

    def test_worker_emits_the_loaded_character_icon(self):
        worker = CharacterIconScanWorker(
            [self.folder], generation=7, decision_id=2
        )
        received = []
        worker.icon_ready.connect(
            lambda generation, decision_id, name, image: received.append(
                (generation, decision_id, name, image)
            )
        )
        worker.run()
        self.assertEqual(len(received), 1)
        self.assertEqual(received[0][0], 7)
        self.assertEqual(received[0][1], 2)
        self.assertEqual(received[0][2], self.folder.name)
        self.assertFalse(received[0][3].isNull())


if __name__ == "__main__":
    unittest.main()
