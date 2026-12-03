"""Tests for resolving and loading icons from character credential JSON."""
import json
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6 import QtCore, QtGui

from character_icon_mgr import (
    CharacterIconScanWorker,
    load_character_icon_image,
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
