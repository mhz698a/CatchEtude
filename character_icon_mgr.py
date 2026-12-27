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
from functools import lru_cache

from PyQt6 import QtCore, QtGui

from character_metadata import parse_character_folder_metadata


ICON_SIZE = 40
ICON_CACHE_READ_SIZE = 96


@lru_cache(maxsize=1024)
def _read_character_credential_data(
    credential_path: str,
    modified_ns: int,
    file_size: int,
) -> dict | None:
    """Cache parsed credentials by file identity; mtime/size changes invalidate it."""
    try:
        payload = json.loads(Path(credential_path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        logging.debug(
            "Could not read character credential: %s",
            credential_path,
            exc_info=True,
        )
        return None

    character_data = payload.get("character_data") if isinstance(payload, dict) else None
    return character_data if isinstance(character_data, dict) else None


def _resolve_character_credential(
    character_folder: str | Path,
) -> tuple[Path, dict] | None:
    """Prefer the name-derived JSON, using a directory scan only as fallback."""
    folder = Path(character_folder).expanduser()
    if not folder.is_dir():
        return None

    metadata = parse_character_folder_metadata(folder.name)
    character_name = str(metadata.get("name") or "").strip()
    preferred = (
        folder / f"__{character_name}__.json"
        if character_name and character_name != "_"
        else None
    )

    def read_candidate(path: Path) -> dict | None:
        try:
            stat = path.stat()
            canonical_path = str(path.resolve())
        except OSError:
            return None
        return _read_character_credential_data(
            canonical_path, stat.st_mtime_ns, stat.st_size
        )

    if preferred is not None and preferred.is_file():
        data = read_candidate(preferred)
        if data is not None:
            return preferred, data

    # Noncanonical directory names and missing preferred JSON use the fallback.
    try:
        fallback_candidates = sorted(
            (
                path for path in folder.glob("__*.json")
                if path.is_file() and path != preferred
            ),
            key=lambda path: path.name.casefold(),
        )
    except OSError:
        return None

    for candidate in fallback_candidates:
        data = read_candidate(candidate)
        if data is not None:
            return candidate, data

    return None


def resolve_character_credential_path(character_folder: str | Path) -> Path | None:
    """Find a credential containing character_data, regardless of folder naming."""
    resolved = _resolve_character_credential(character_folder)
    return resolved[0] if resolved is not None else None


def resolve_character_icon_path(
    character_folder: str | Path,
    icon_field: str = "icon_path",
) -> Path | None:
    """Resolve one supported icon field using the already-read credential data."""
    if icon_field not in {"icon_path", "icon_snd_path"}:
        raise ValueError(f"Campo de icono no permitido: {icon_field}")
    resolved = _resolve_character_credential(character_folder)
    if resolved is None:
        return None
    credential_path, character_data = resolved

    raw_icon_path = str(character_data.get(icon_field) or "").strip()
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


def build_character_icon_scan_folders(
    folder_names: list[str],
    source_base: str | Path,
) -> list[Path]:
    """Map visible folder names to matching directories in the selected icon source."""
    source_root = Path(source_base)
    result: list[Path] = []
    for name in folder_names:
        if not name or Path(name).name != name:
            continue
        source_folder = source_root / name
        try:
            if source_folder.is_dir():
                result.append(source_folder)
        except OSError:
            continue
    return result


@lru_cache(maxsize=2048)
def _load_character_icon_thumbnail(
    icon_path: str,
    modified_ns: int,
    file_size: int,
    size: int,
) -> QtGui.QImage:
    """Decode and cache a bounded thumbnail, invalidated by file changes."""
    reader = QtGui.QImageReader(icon_path)
    reader.setAutoTransform(True)
    source_size = reader.size()
    if source_size.isValid():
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


def load_character_icon_image(
    character_folder: str | Path,
    size: int = ICON_SIZE,
    icon_field: str = "icon_path",
) -> QtGui.QImage:
    """Resolve one icon field and return its cached square thumbnail."""
    icon_path = resolve_character_icon_path(character_folder, icon_field=icon_field)
    if icon_path is None:
        return QtGui.QImage()
    try:
        stat = icon_path.stat()
    except OSError:
        return QtGui.QImage()
    image = _load_character_icon_thumbnail(
        str(icon_path),
        stat.st_mtime_ns,
        stat.st_size,
        max(1, int(size)),
    )
    return image.copy()


class CharacterIconScanWorker(QtCore.QThread):
    """Load icon thumbnails for one subfolder view without blocking the UI."""

    icon_ready = QtCore.pyqtSignal(int, int, str, object)

    def __init__(
        self,
        folders: list[str | Path],
        generation: int,
        decision_id: int,
        parent=None,
        icon_field: str = "icon_path",
    ):
        super().__init__(parent)
        self.folders = [Path(folder) for folder in folders]
        self.generation = int(generation)
        self.decision_id = int(decision_id)
        self.icon_field = str(icon_field or "icon_path").strip()
        if self.icon_field not in {"icon_path", "icon_snd_path"}:
            raise ValueError(f"Campo de icono no permitido: {self.icon_field}")
        self._cancel_event = threading.Event()

    def abort(self) -> None:
        """Stop the scan without waiting for filesystem or image decoding on the UI thread."""
        self._cancel_event.set()

    def run(self) -> None:
        for folder in self.folders:
            if self._cancel_event.is_set():
                return
            try:
                image = load_character_icon_image(
                    folder, icon_field=self.icon_field
                )
            except Exception:
                logging.exception("Could not load character icon from %s", folder)
                continue

            if self._cancel_event.is_set():
                return
            if not image.isNull():
                self.icon_ready.emit(
                    self.generation, self.decision_id, folder.name, image
                )
