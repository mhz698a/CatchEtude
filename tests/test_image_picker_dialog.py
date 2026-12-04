from functools import cmp_to_key
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6 import QtGui, QtWidgets

from image_picker_dialog import (
    ImageGalleryDialog,
    ImageGalleryWorker,
    _compare_picker_entries,
)


def _make_image(path: Path, color="blue") -> None:
    image = QtGui.QImage(32, 32, QtGui.QImage.Format.Format_RGB32)
    image.fill(QtGui.QColor(color))
    assert image.save(str(path))


def test_image_gallery_worker_loads_thumbnails_without_recursing(tmp_path):
    image_path = tmp_path / "icon.png"
    _make_image(image_path)

    nested = tmp_path / "nested"
    nested.mkdir()
    nested_image = nested / "hidden.png"
    _make_image(nested_image)

    worker = ImageGalleryWorker(tmp_path, generation=7)
    found = []
    thumbnails = []
    worker.item_found.connect(lambda *values: found.append(values))
    worker.thumbnail_found.connect(lambda *values: thumbnails.append(values))

    worker.run()

    paths = {Path(item[1]).resolve() for item in found}
    assert image_path.resolve() in paths
    assert nested.resolve() in paths
    assert nested_image.resolve() not in paths
    assert len(thumbnails) == 1
    assert Path(thumbnails[0][1]).resolve() == image_path.resolve()
    assert not thumbnails[0][2].isNull()


def test_image_gallery_orders_folders_and_files_like_windows_explorer():
    entries = [
        (True, "Imagen 10.png", None, False),
        (False, "Carpeta 10", None, True),
        (True, "Imagen 2.png", None, False),
        (False, "Carpeta 2", None, True),
    ]

    entries.sort(key=cmp_to_key(_compare_picker_entries))

    assert [entry[1] for entry in entries] == [
        "Carpeta 2",
        "Carpeta 10",
        "Imagen 2.png",
        "Imagen 10.png",
    ]


def test_image_gallery_publishes_ordered_placeholders_before_thumbnails(tmp_path):
    (tmp_path / "Carpeta 10").mkdir()
    (tmp_path / "Carpeta 2").mkdir()
    _make_image(tmp_path / "Imagen 10.png", "red")
    _make_image(tmp_path / "Imagen 2.png", "green")

    worker = ImageGalleryWorker(tmp_path, generation=7)
    events = []
    progress = []
    worker.scan_progress.connect(
        lambda generation, completed, total: progress.append(
            (generation, completed, total)
        )
    )
    worker.item_found.connect(
        lambda generation, path, is_directory: events.append(
            ("item", generation, Path(path).name, is_directory)
        )
    )
    worker.thumbnail_found.connect(
        lambda generation, path, image: events.append(
            ("thumbnail", generation, Path(path).name, not image.isNull())
        )
    )
    worker.item_removed.connect(
        lambda generation, path: events.append(
            ("removed", generation, Path(path).name)
        )
    )

    worker.run()

    item_events = [event for event in events if event[0] == "item"]
    thumbnail_events = [event for event in events if event[0] == "thumbnail"]
    assert [event[2] for event in item_events] == [
        "Carpeta 2",
        "Carpeta 10",
        "Imagen 2.png",
        "Imagen 10.png",
    ]
    assert all(event[1] == 7 for event in item_events + thumbnail_events)
    assert events[:len(item_events)] == item_events
    assert [event[2] for event in thumbnail_events] == [
        "Imagen 2.png",
        "Imagen 10.png",
    ]
    assert all(event[3] for event in thumbnail_events)
    assert progress == [
        (7, 0, 4),
        (7, 1, 4),
        (7, 2, 4),
        (7, 3, 4),
        (7, 4, 4),
    ]


def test_image_gallery_removes_unreadable_image_placeholders(tmp_path):
    broken_image = tmp_path / "broken.png"
    broken_image.write_text("not an image", encoding="utf-8")

    worker = ImageGalleryWorker(tmp_path, generation=3)
    found = []
    removed = []
    worker.item_found.connect(lambda *values: found.append(values))
    worker.item_removed.connect(lambda *values: removed.append(values))

    worker.run()

    assert len(found) == 1
    assert Path(found[0][1]) == broken_image
    assert removed == [(3, str(broken_image))]
    

def test_image_gallery_opens_in_the_requested_character_folder(tmp_path):
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    character_folder = tmp_path / "2025" / "22. album" / "Demo"
    character_folder.mkdir(parents=True)

    dialog = ImageGalleryDialog(start_directory=character_folder)
    try:
        assert dialog.current_directory == Path(os.path.abspath(character_folder))
    finally:
        dialog.reject()
        for worker in tuple(dialog._workers):
            worker.wait(3000)
        app.processEvents()
