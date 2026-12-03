"""Resolve and load character icon images from each character's credential JSON.

The loader follows AnuarySignature's credential format:
  <character folder>/__<name>__.json
  {"character_data": {"icon_path": "relative-or-absolute-image-path"}}

Image decoding runs on a worker thread and returns QImage objects. QPixmap
creation remains in the GUI thread.
"""
from __future__ import annotations

import json
import logging
import threading
from pathlib import Path

from PyQt6 import QtCore, QtGui

from character_metadata import parse_character_folder_metadata


ICON_SIZE = 40
ICON_CACHE_READ_SIZE = 96


def resolve_character_credential_path(character_folder: str | Path) -> Path | None:
    """Find a readable character credential, even when the folder name is noncanonical.

    Character metadata classifications may point to different folder trees whose
    directory names are not encoded in the standard character format. The
    character_data object inside __*.json is the reliable identity check.
    """
    folder = Path(character_folder).expanduser()
    if not folder.is_dir():
        return None

    metadata = parse_character_folder_metadata(folder.name)
    character_name = str(metadata.get("name") or "").strip()
    candidates: list[Path] = []

    if character_name and character_name != "_":
        expected = folder / f"__{character_name}__.json"
        if expected.is_file():
            candidates.append(expected)

    try:
        candidates.extend(
            path
            for path in sorted(
                (path for path in folder.glob("__*.json") if path.is_file()),
                key=lambda path: path.name.casefold(),
            )
            if path not in candidates
        )
    except OSError:
        return None

    for credential_path in candidates:
        try:
            payload = json.loads(credential_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            logging.debug(
                "Could not read character credential: %s",
                credential_path,
                exc_info=True,
            )
            continue

        character_data = (
            payload.get("character_data") if isinstance(payload, dict) else None
        )
        if isinstance(character_data, dict):
            return credential_path

    return None


def resolve_character_icon_path(character_folder: str | Path) -> Path | None:
    """Resolve the icon referenced by a character credential JSON."""
    credential_path = resolve_character_credential_path(character_folder)
    if credential_path is None:
        return None

    try:
        payload = json.loads(credential_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        logging.debug(
            "Could not read character credential: %s",
            credential_path,
            exc_info=True,
        )
        return None

    character_data = payload.get("character_data") if isinstance(payload, dict) else None
    if not isinstance(character_data, dict):
        return None

    raw_icon_path = str(character_data.get("icon_path") or "").strip()
    if not raw_icon_path:
        return None

    icon_path = Path(raw_icon_path).expanduser()
    if not icon_path.is_absolute():
        icon_path = credential_path.parent / icon_path

    try:
        icon_path = icon_path.resolve()
    except OSError:
        return None

    return icon_path if icon_path.is_file() else None


def load_character_icon_image(
    character_folder: str | Path,
    size: int = ICON_SIZE,
) -> QtGui.QImage:
    """Decode the configured character icon into a centered square thumbnail."""
    icon_path = resolve_character_icon_path(character_folder)
    if icon_path is None:
        return QtGui.QImage()

    reader = QtGui.QImageReader(str(icon_path))
    reader.setAutoTransform(True)

    source_size = reader.size()
    if source_size.isValid():
        # Decode a bounded thumbnail rather than loading a full-resolution
        # character image into memory for every subfolder row.
        scaled_size = source_size.scaled(
            QtCore.QSize(ICON_CACHE_READ_SIZE, ICON_CACHE_READ_SIZE),
            QtCore.Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        )
        reader.setScaledSize(scaled_size)

    image = reader.read()
    if image.isNull():
        return QtGui.QImage()

    side = min(image.width(), image.height())
    x = max(0, (image.width() - side) // 2)
    y = max(0, (image.height() - side) // 2)
    square = image.copy(QtCore.QRect(x, y, side, side))
    if square.isNull():
        return QtGui.QImage()

    return square.scaled(
        QtCore.QSize(max(1, int(size)), max(1, int(size))),
        QtCore.Qt.AspectRatioMode.IgnoreAspectRatio,
        QtCore.Qt.TransformationMode.SmoothTransformation,
    )


class CharacterIconScanWorker(QtCore.QThread):
    """Load icon thumbnails for one subfolder view without blocking the UI."""

    icon_ready = QtCore.pyqtSignal(int, int, str, object)

    def __init__(
        self,
        folders: list[str | Path],
        generation: int,
        decision_id: int,
        parent=None,
    ):
        super().__init__(parent)
        self.folders = [Path(folder) for folder in folders]
        self.generation = int(generation)
        self.decision_id = int(decision_id)
        self._cancel_event = threading.Event()

    def abort(self) -> None:
        """Stop the scan without waiting for filesystem or image decoding on the UI thread."""
        self._cancel_event.set()

    def run(self) -> None:
        for folder in self.folders:
            if self._cancel_event.is_set():
                return
            try:
                image = load_character_icon_image(folder)
            except Exception:
                logging.exception("Could not load character icon from %s", folder)
                continue

            if self._cancel_event.is_set():
                return
            if not image.isNull():
                self.icon_ready.emit(
                    self.generation, self.decision_id, folder.name, image
                )
