from pathlib import Path
import os
from functools import cmp_to_key

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6 import QtCore, QtGui, QtWidgets

from image_picker_dialog import (
    ImageGalleryDialog,
    ImageGalleryWorker,
    _compare_picker_entries,
)


def _make_image(path: Path, color="blue") -> None:
    image = QtGui.QImage(32, 32, QtGui.QImage.Format.Format_RGB32)
    image.fill(QtGui.QColor(color))
    assert image.save(str(path))


def test_image_gallery_worker_scans_only_the_current_directory(tmp_path):
    image_path = tmp_path / "icon.png"
    _make_image(image_path)
    nested = tmp_path / "nested"
    nested.mkdir()
    nested_image = nested / "hidden.png"
    _make_image(nested_image)
    worker = ImageGalleryWorker(tmp_path, generation=7)
    entries, batches, finished = [], [], []
    worker.entries_ready.connect(lambda generation, values: entries.append((generation, values)))
    worker.thumbnails_ready.connect(lambda generation, values: batches.append((generation, values)))
    worker.scan_finished.connect(lambda *values: finished.append(values))
    worker.run()
    assert entries[0][0] == 7
    paths = {Path(path).resolve() for path, _is_dir in entries[0][1]}
    assert image_path.resolve() in paths
    assert nested.resolve() in paths
    assert nested_image.resolve() not in paths
    assert len(batches) == 1
    assert Path(batches[0][1][0][0]).resolve() == image_path.resolve()
    assert not batches[0][1][0][1].isNull()
    assert finished == [(7, 2, "")]


def test_image_gallery_orders_folders_and_files_like_windows_explorer():
    entries = [
        (True, "Imagen 10.png", None, False),
        (False, "Carpeta 10", None, True),
        (True, "Imagen 2.png", None, False),
        (False, "Carpeta 2", None, True),
    ]
    entries.sort(key=cmp_to_key(_compare_picker_entries))
    assert [entry[1] for entry in entries] == [
        "Carpeta 2", "Carpeta 10", "Imagen 2.png", "Imagen 10.png"
    ]


def test_image_gallery_batches_thumbnails_and_reports_unreadable_images(tmp_path):
    _make_image(tmp_path / "valid.png", "green")
    (tmp_path / "broken.png").write_text("not an image", encoding="utf-8")
    worker = ImageGalleryWorker(tmp_path, generation=3)
    entries, batches = [], []
    worker.entries_ready.connect(lambda generation, values: entries.append(values))
    worker.thumbnails_ready.connect(lambda generation, values: batches.append(values))
    worker.run()
    assert len(entries[0]) == 2
    assert len(batches) == 1
    decoded = {Path(path).name: image for path, image in batches[0]}
    assert not decoded["valid.png"].isNull()
    assert decoded["broken.png"].isNull()


def test_image_gallery_ui_processes_entries_in_small_event_loop_batches(tmp_path):
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    for index in range(60):
        (tmp_path / f"Carpeta {index + 1}").mkdir()
    for index in range(8):
        _make_image(tmp_path / f"Imagen {index + 1}.png", "blue")
    dialog = ImageGalleryDialog(start_directory=tmp_path)
    worker = next(iter(dialog._workers))
    loop = QtCore.QEventLoop()
    heartbeat = {"count": 0}
    ticker = QtCore.QTimer()
    ticker.setInterval(1)
    ticker.timeout.connect(lambda: heartbeat.__setitem__("count", heartbeat["count"] + 1))
    ticker.start()
    worker.scan_finished.connect(loop.quit)
    QtCore.QTimer.singleShot(5000, loop.quit)
    try:
        dialog.show()
        loop.exec()
        assert worker.wait(1000)
        assert not worker.isRunning()
        assert dialog.gallery.count() == 68
        assert heartbeat["count"] >= 2
    finally:
        ticker.stop()
        dialog.reject()
        for current in tuple(dialog._workers):
            current.wait(3000)
        app.processEvents()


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
