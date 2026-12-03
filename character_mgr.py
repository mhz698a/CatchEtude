"""Character list model and native in-process data loading for CatchEtude."""

from dataclasses import dataclass
from datetime import datetime
import logging

from PyQt6 import QtCore, QtWidgets
from PyQt6.QtCore import QModelIndex, Qt

from character_service_mgr import CharacterDataService


@dataclass
class CharacterEntry:
    """Data structure for a character folder and its display metadata."""

    year: int
    num: int
    alter: str
    name: str
    birthday_iso: str
    origin_age: int
    file_count: int
    total_size: int
    path: str = ""
    age_str: str = ""
    size_mb_str: str = ""


class CharacterListModel(QtCore.QAbstractListModel):
    """Character list model backed by a bounded in-process worker pool."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.items: list[CharacterEntry] = []
        self.active_generation = 0
        self.data_service = CharacterDataService(self)
        self.data_service.loaded.connect(self._on_characters_loaded)
        self.data_service.failed.connect(self._on_load_failed)

    def clear_data(self):
        self.beginResetModel()
        self.items = []
        self.endResetModel()

    def request_characters(self, year: int, generation: int):
        self.active_generation = int(generation)
        self.data_service.request_load(year, generation)

    def pause_loading(self):
        self.data_service.pause()

    def resume_loading(self):
        self.data_service.resume()

    def shutdown(self, timeout_ms: int = 10000) -> bool:
        return self.data_service.shutdown(timeout_ms)

    @QtCore.pyqtSlot(int, object)
    def _on_characters_loaded(self, generation: int, items_data: list[dict]):
        if generation != self.active_generation:
            return

        try:
            new_items = [CharacterEntry(**item) for item in items_data]
        except (TypeError, KeyError, ValueError):
            logging.exception("Received invalid character data for generation %s", generation)
            return

        self.beginResetModel()
        self.items = new_items
        self.endResetModel()
        logging.log(25, "Character list loaded for year generation %s (%s folders)", generation, len(new_items))

    @QtCore.pyqtSlot(int, str)
    def _on_load_failed(self, generation: int, message: str):
        if generation == self.active_generation:
            logging.error("Character data load failed for generation %s: %s", generation, message)

    def rowCount(self, parent=QModelIndex()):
        return len(self.items)

    def data(self, index, role):
        if not index.isValid():
            return None

        character = self.items[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            return character.name if character.name != "_" else character.alter
        if role == Qt.ItemDataRole.UserRole:
            return character
        return None


class CharacterDelegate(QtWidgets.QStyledItemDelegate):
    """
    Custom delegate for rendering character entries with metadata.
    Delegado personalizado para renderizar entradas de personajes con metadatos.
    """
    def paint(self, painter, option, index):
        painter.save()

        c: CharacterEntry = index.data(Qt.ItemDataRole.UserRole)
        rect = option.rect

        if option.state & QtWidgets.QStyle.StateFlag.State_Selected:
            painter.fillRect(rect, option.palette.highlight())

        # Line 1: Name and basic info
        try:
            birthday = datetime.fromisoformat(c.birthday_iso)
        except Exception:
            birthday = datetime(1970, 1, 1)
            
        birthday_fix = "" if not birthday or birthday.year == 1970 else f" · {birthday.strftime('%Y-%m-%d')}"
        num_char = f" · {c.num:02d}" if c.num != 0 else ""
        alter_sh = f"/{c.alter}" if c.name != '_' else ""
        
        painter.setPen(option.palette.text().color())
        painter.drawText(
            rect.adjusted(8, 4, -8, -rect.height() // 2),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            f"{c.year}{num_char} · {c.name if c.name != '_' else c.alter}{alter_sh}{birthday_fix}"
        )
        
        # Line 2: Compact metadata (Age, Files, Size)
        real_age = f"{c.age_str} | " if c.age_str else ""
        
        distance = "" if c.origin_age == 0 else f"d: {(max(0, c.year - 2003)) - c.origin_age} | "
        oring_age_fix = "" if c.origin_age == 0 else f"a: {c.origin_age} | "       
        
        meta = f"{real_age}{distance}{oring_age_fix}".strip().rstrip("|").strip()
        
        secondary = option.palette.color(option.palette.ColorRole.PlaceholderText)
        painter.setPen(secondary)

        painter.drawText(
            rect.adjusted(8, rect.height() // 2, -8, -4),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            meta
        )

        painter.restore()

    def sizeHint(self, option, index):
        return QtCore.QSize(200, 54)
