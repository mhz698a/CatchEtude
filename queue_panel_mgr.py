"""
Queue and character panel component for CatchEtude.
Componente del panel de cola y personajes para CatchEtude.
"""

from pathlib import Path
from PyQt6 import QtCore, QtWidgets, QtGui
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QListWidget, QPushButton, QSizePolicy
from PyQt6.QtCore import Qt

from localization import LocalizationManager
from ui_utils_mgr import QueueDelegate
from character_mgr import CharacterListModel
from queue_movings_widget import QueueMovingsWidget

MAX_VISIBLE_DOWNLOAD_QUEUE_ITEMS = 200

class QueuePanel(QWidget):
    """
    Panel for showing the download queue and managing character data.
    Panel para mostrar la cola de descargas y gestionar los datos de personajes.
    """
    characters_updated = QtCore.pyqtSignal()
    character_updated = QtCore.pyqtSignal(object)
    file_double_clicked = QtCore.pyqtSignal(str)
    queue_file_rename_requested = QtCore.pyqtSignal(str)
    movings_minimized_changed = QtCore.pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("QueuePanel")
        self.loc = LocalizationManager()
        self._hide_secure = False
        self._queue_pending = 0
        self._queue_total = 0
        self._queue_non_shown = 0
        self._movings_minimized = False
        self._queue_selection_guard = False
        self._last_active_path_str: str | None = None
        self._build_ui()

    def _build_ui(self):
        self.setFixedWidth(380)
        layout = QVBoxLayout(self)
        
        # Download Queue
        self.lbl_queue = QLabel()
        self._refresh_queue_label()
        layout.addWidget(self.lbl_queue)
        
        self.queue_list_widget = QListWidget()
        self.queue_list_widget.setObjectName("DownloadQueueList")
        self.queue_list_widget.setItemDelegate(QueueDelegate(self))
        self.queue_list_widget.setSelectionMode(
            QtWidgets.QAbstractItemView.SelectionMode.MultiSelection
        )
        self.queue_list_widget.itemSelectionChanged.connect(
            self._ensure_first_queue_item_selected
        )
        self.queue_list_widget.setVerticalScrollMode(QtWidgets.QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.queue_list_widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.queue_list_widget.customContextMenuRequested.connect(self._on_queue_context_menu)
        self.queue_list_widget.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.queue_list_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout.addWidget(self.queue_list_widget, 1)

        # Pending Movements Row (Label + Minimize Button)
        movings_header_row = QHBoxLayout()
        movings_header_row.setContentsMargins(0, 0, 0, 0)

        self.lbl_movings = QLabel()
        self.lbl_movings.setText(self.loc.get("lbl_queue_movings"))
        movings_header_row.addWidget(self.lbl_movings)
        movings_header_row.addStretch()

        self.btn_toggle_movings = QPushButton()
        self.btn_toggle_movings.setObjectName("TogglePendingMovementsButton")
        self.btn_toggle_movings.setFixedSize(26, 22)
        self.btn_toggle_movings.setIconSize(QtCore.QSize(13, 13))
        self.btn_toggle_movings.setToolTip("Ocultar/Mostrar movimientos pendientes")
        self.btn_toggle_movings.setAccessibleName(
            "Mostrar u ocultar movimientos pendientes"
        )
        self.btn_toggle_movings.clicked.connect(self.toggle_movings_minimized)
        self._update_movings_toggle_icon()
        movings_header_row.addWidget(self.btn_toggle_movings)

        layout.addLayout(movings_header_row)

        self.queue_movings_widget = QueueMovingsWidget(self)
        self.queue_movings_widget.setMaximumHeight(200)
        layout.addWidget(self.queue_movings_widget)

        # Global Progress Bar (Deprecated and Unused)
        self.progress = QtWidgets.QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setVisible(False)
        layout.addWidget(self.progress)

        # Character Model
        self.char_model = CharacterListModel(self)
        self.char_model.modelReset.connect(self.characters_updated.emit)
        self.char_model.dataChanged.connect(self._on_char_data_changed)

    def _on_item_double_clicked(self, item: QtWidgets.QListWidgetItem):
        path_str = item.data(Qt.ItemDataRole.UserRole)
        is_active = item.data(Qt.ItemDataRole.UserRole + 1)
        if path_str and not is_active:
            self.file_double_clicked.emit(path_str)

    def get_selected_paths(self) -> list[Path]:
        """Returns selected queue paths in the same order as the visible queue."""
        selected = []
        for row in range(self.queue_list_widget.count()):
            item = self.queue_list_widget.item(row)
            path_str = item.data(Qt.ItemDataRole.UserRole)
            if item.isSelected() and path_str:
                selected.append(Path(path_str))
        return selected

    def _ensure_first_queue_item_selected(self):
        """The first queue item is the active item and cannot be deselected."""
        if self._queue_selection_guard or self.queue_list_widget.count() == 0:
            return

        first_item = self.queue_list_widget.item(0)
        if first_item.isSelected():
            return

        self._queue_selection_guard = True
        try:
            first_item.setSelected(True)
        finally:
            self._queue_selection_guard = False

    @staticmethod
    def _queue_move_action_states(selected_index: int, total_count: int) -> tuple[bool, bool]:
        """Return whether the selected queue item can move up or down."""
        if total_count <= 1:
            return False, False
        if selected_index == 0:
            return False, True
        if selected_index == total_count - 1:
            return True, False
        return True, True

    def _on_queue_context_menu(self, pos: QtCore.QPoint):
        item = self.queue_list_widget.itemAt(pos)
        if not item:
            return

        path_str = item.data(Qt.ItemDataRole.UserRole)
        is_active = item.data(Qt.ItemDataRole.UserRole + 1)
        if not path_str:
            return

        p = Path(path_str)
        window = self.window()
        state_mgr = getattr(window, "state_manager", None)

        menu = QtWidgets.QMenu(self)

        act_rename = menu.addAction(self.loc.get("menu_queue_rename_file"))
        act_rename.setEnabled(p.is_file())
        menu.addSeparator()

        act_activate = menu.addAction(self.loc.get("menu_queue_activate"))
        if is_active:
            act_activate.setEnabled(False)

        act_send_top = menu.addAction(self.loc.get("menu_queue_send_to_top"))
        act_send_bottom = menu.addAction(self.loc.get("menu_queue_send_to_bottom"))

        selected_index = self.queue_list_widget.row(item)
        total_count = self.queue_list_widget.count()

        send_top_enabled, send_bottom_enabled = self._queue_move_action_states(
            selected_index,
            total_count,
        )
        act_send_top.setEnabled(send_top_enabled)
        act_send_bottom.setEnabled(send_bottom_enabled)

        chosen = menu.exec(self.queue_list_widget.mapToGlobal(pos))
        if not chosen:
            return

        if chosen == act_rename:
            self.queue_file_rename_requested.emit(path_str)
            return

        if not state_mgr:
            return

        if chosen == act_activate:
            state_mgr.select_queued_file(p)
        elif chosen == act_send_top:
            state_mgr.move_queued_file_to_top(p)
        elif chosen == act_send_bottom:
            state_mgr.move_queued_file_to_bottom(p)

    def toggle_movings_minimized(self):
        self.set_movings_minimized(not self._movings_minimized)

    def _update_movings_toggle_icon(self) -> None:
        """Use the project caret SVGs, tinted with the current theme text color."""
        icon_name = (
            "caret-down-fill.svg" if self._movings_minimized
            else "caret-up-fill.svg"
        )
        icon_path = Path(__file__).resolve().parent / "assets" / "svg" / icon_name
        icon = QtGui.QIcon(str(icon_path))
        pixmap = icon.pixmap(QtCore.QSize(13, 13)) if not icon.isNull() else QtGui.QPixmap()
        if not pixmap.isNull():
            # SVGs are stored as monochrome masks. Tint their alpha with the
            # palette so the glyph remains visible in both Dark and White.
            painter = QtGui.QPainter(pixmap)
            painter.setCompositionMode(
                QtGui.QPainter.CompositionMode.CompositionMode_SourceIn
            )
            painter.fillRect(
                pixmap.rect(),
                self.palette().color(QtGui.QPalette.ColorRole.ButtonText),
            )
            painter.end()
            self.btn_toggle_movings.setIcon(QtGui.QIcon(pixmap))
            self.btn_toggle_movings.setText("")
        else:
            self.btn_toggle_movings.setIcon(QtGui.QIcon())
            self.btn_toggle_movings.setText(
                "▼" if self._movings_minimized else "▲"
            )
        self.btn_toggle_movings.update()

    def set_movings_minimized(self, minimized: bool):
        self._movings_minimized = minimized
        if minimized:
            self.queue_movings_widget.hide()
        else:
            self.queue_movings_widget.show()
        self._update_movings_toggle_icon()
        self.movings_minimized_changed.emit(minimized)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (
            QtCore.QEvent.Type.PaletteChange,
            QtCore.QEvent.Type.ApplicationPaletteChange,
            QtCore.QEvent.Type.StyleChange,
        ) and hasattr(self, "btn_toggle_movings"):
            self._update_movings_toggle_icon()

    def is_movings_minimized(self) -> bool:
        return self._movings_minimized

    def _on_char_data_changed(self, topLeft, bottomRight, roles=None):
        for row in range(topLeft.row(), bottomRight.row() + 1):
            if 0 <= row < len(self.char_model.items):
                char_entry = self.char_model.items[row]
                self.character_updated.emit(char_entry)

    def retranslate_ui(self):
        self._refresh_queue_label()
        if hasattr(self, 'lbl_movings'):
            self.lbl_movings.setText(self.loc.get("lbl_queue_movings"))

    def set_progress(self, val: int):
        self.progress.setValue(val)

    def set_hide_secure(self, enabled: bool):
        self._hide_secure = enabled
        self.queue_list_widget.itemDelegate().set_hide_secure(enabled)
        self.queue_list_widget.viewport().update()

    def update_queue(self, queue_list: list[Path], active_path_str: str):
        """Update queue selection, dropping the file that stopped being active."""
        selected_paths = {str(path) for path in self.get_selected_paths()}

        # The first item is selected automatically while active. When Undo or
        # queue activation changes the active file, don't carry the old active
        # item's automatic selection into the new queue rendering.
        previous_active = self._last_active_path_str
        if previous_active and previous_active != active_path_str:
            selected_paths.discard(previous_active)
        self._last_active_path_str = active_path_str or None

        self.queue_list_widget.blockSignals(True)
        try:
            self.queue_list_widget.clear()
            total = len(queue_list)
            pending = sum(1 for p in queue_list if str(p) != active_path_str)
            visible_queue = queue_list[:MAX_VISIBLE_DOWNLOAD_QUEUE_ITEMS]
            non_shown = max(0, total - len(visible_queue))
            self._refresh_queue_label(pending, total, non_shown)

            for row, p in enumerate(visible_queue):
                path_str = str(p)
                item = QtWidgets.QListWidgetItem()
                item.setData(Qt.ItemDataRole.UserRole, path_str)
                item.setData(Qt.ItemDataRole.UserRole + 1, path_str == active_path_str)
                self.queue_list_widget.addItem(item)
                if row == 0 or path_str == active_path_str or path_str in selected_paths:
                    item.setSelected(True)
        finally:
            self.queue_list_widget.blockSignals(False)

        self._ensure_first_queue_item_selected()

    def request_characters(self, year: int, generation: int):
        self.char_model.clear_data()
        self.char_model.request_characters(year, generation)

    def get_characters(self):
        return self.char_model.items

    def pause_character_scanning(self):
        """Temporarily pause directory enumeration during file mutations."""
        self.char_model.pause_loading()

    def resume_character_scanning(self):
        """Resume a paused in-process character directory scan."""
        self.char_model.resume_loading()

    def shutdown_character_scanning(self, timeout_ms: int = 10000) -> bool:
        """Cancel active character scans and wait for the worker pool to stop."""
        return self.char_model.shutdown(timeout_ms)

    def _refresh_queue_label(
        self,
        pending: int | None = None,
        total: int | None = None,
        non_shown: int | None = None,
    ):
        if pending is not None:
            self._queue_pending = pending
        if total is not None:
            self._queue_total = total
        if non_shown is not None:
            self._queue_non_shown = non_shown

        # {self._queue_pending:02d}/
        self.lbl_queue.setText(
            f"{self.loc.get('lbl_queue')} - Left: {self._queue_total:02d} "
            f"- Non show: {self._queue_non_shown:02d}"
        )
