from pathlib import Path

from PyQt6 import QtGui

from image_picker_dialog import ImageGalleryWorker


def test_image_gallery_worker_loads_thumbnails_without_recursing(tmp_path):
    image_path = tmp_path / "icon.png"
    image = QtGui.QImage(32, 32, QtGui.QImage.Format.Format_RGB32)
    image.fill(QtGui.QColor("blue"))
    assert image.save(str(image_path))

    nested = tmp_path / "nested"
    nested.mkdir()
    nested_image = nested / "hidden.png"
    assert image.save(str(nested_image))

    worker = ImageGalleryWorker(tmp_path, generation=7)
    found = []
    worker.item_found.connect(lambda *values: found.append(values))

    worker.run()

    paths = {Path(item[1]).resolve() for item in found}
    assert image_path.resolve() in paths
    assert nested.resolve() in paths
    assert nested_image.resolve() not in paths
    image_items = [item for item in found if not item[2]]
    assert image_items and not image_items[0][3].isNull()
