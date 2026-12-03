"""
Selection panel component for CatchEtude.
Componente del panel de selección para CatchEtude.
"""

import os
import shutil
import logging
import subprocess
import sys
from pathlib import Path
from PyQt6 import QtCore, QtWidgets, QtGui
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QListWidget, QHBoxLayout
from PyQt6.QtGui import QIcon
from PyQt6.QtCore import QSize
from PyQt6.QtWidgets import QListWidgetItem

import config
from localization import LocalizationManager
from subfolder_list_mgr import SubfolderButtonList
from classification_mgr import EpisodeSubfolderListWorker, SubfolderScanner
from character_icon_mgr import CharacterIconScanWorker
from utils import is_internal_available, delete_to_recycle_bin
from years_selector import YearsTableWidget
from episode_cache_mgr import EpisodeCacheManager
from subfolder_queue_addmore import populate_add_to_queue_menu
from ui_utils_mgr import load_stylesheet
from classification_registry import ClassificationRegistry
from decision_dispatcher import DecisionDispatcher
from character_metadata import format_character_metadata_line
from character_folder_sync import (
    get_character_metadata_decisions,
    is_character_metadata_folder,
    sync_character_folder_to_others,
    sync_renamed_character_folder,
    validate_character_folder_name,
)

class SelectionPanel(QWidget):
    """
    Panel for selecting classification type, year, and subfolder.
    Panel para seleccionar el tipo de clasificación, año y subcarpeta.
    """
    subfolder_clicked = QtCore.pyqtSignal(str)
    copy_to_subfolder_clicked = QtCore.pyqtSignal(str)
    subfolders_refreshed = QtCore.pyqtSignal()
    folder_structure_changed = QtCore.pyqtSignal()
    move_all_in_folder_clicked = QtCore.pyqtSignal(str)
    move_and_open_file_clicked = QtCore.pyqtSignal(str)
    move_and_open_folder_clicked = QtCore.pyqtSignal(str)
    move_all_and_open_folder_clicked = QtCore.pyqtSignal(str)
    hide_temporal_clicked = QtCore.pyqtSignal()
    move_and_enable_secure_clicked = QtCore.pyqtSignal(str)
    type_changed = QtCore.pyqtSignal(int)
    year_changed = QtCore.pyqtSignal(int)
    keep_action_clicked = QtCore.pyqtSignal(str)
    linear_docs_action_clicked = QtCore.pyqtSignal(str)
    undo_clicked = QtCore.pyqtSignal()
    status_requested = QtCore.pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.loc = LocalizationManager()
        self._app_icon = QIcon(config.ICON_PATH)
        self.classification_registry = ClassificationRegistry()
        self.decision_dispatcher = DecisionDispatcher(self, self.classification_registry)
        
        self._sub_scanner = None
        self._sub_scanner_workers = set()
        self._episode_list_workers = set()
        self._character_icon_scanner = None
        self._character_icon_workers = set()
        self._sub_scan_generation = 0
        self._active_subfolder_base: Path | None = None
        self._last_loaded_type = None
        self._last_loaded_year = None
        self._recent_subfolders = []
        self._recent_items_by_label = {}
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
                
        # -------------------
        # Type Column
        # -------------------
        type_decition_bar = QHBoxLayout()
        type_decition_bar.setContentsMargins(0, 0, 0, 0)
        type_decition_bar.setSpacing(8)

        self.list_type = QListWidget()
        self.list_type.setMaximumHeight(50)
        self.list_type.setViewMode(QListWidget.ViewMode.IconMode)
        self.list_type.setFlow(QListWidget.Flow.TopToBottom)
        self.list_type.setMovement(QListWidget.Movement.Static)
        self.list_type.setTextElideMode(QtCore.Qt.TextElideMode.ElideNone)
        self.list_type.setIconSize(QSize(32, 32))
        self.list_type.setGridSize(QSize(42, 42))
        self.list_type.setSpacing(10)
        self.list_type.setFixedHeight(45)
        self._fill_type_list()
        self.list_type.currentRowChanged.connect(self._on_type_changed)
        self.list_type.setStyleSheet(load_stylesheet("selection_panel_type.css"))
        
        type_decition_bar.addWidget(self.list_type, 1)
        layout.addLayout(type_decition_bar)
        

        # ==========================
        # Fila de Desicion y Años (top row)
        # ==========================
        bottom_h_row = QHBoxLayout()

        # -------------------
        # Year Column (top row)
        # -------------------
        
        v_year = QVBoxLayout()

        self.list_year = YearsTableWidget(config.YEARS, self)
        self.list_year.setMaximumHeight(430)
        self.list_year.setMaximumWidth(100)
        self.list_year.setStyleSheet(load_stylesheet("selection_panel_year.css"))
        self.list_year.yearChanged.connect(self._on_year_changed)
        self.list_year.setEnabled(False)

        v_year.addWidget(self.list_year)
        bottom_h_row.addLayout(v_year)
        
        
        # ==========================
        # Fila de las subcarpetas
        # ==========================

        # Subfolder Column
        v_sub = QVBoxLayout()
        self.list_sub = SubfolderButtonList()
        self.list_sub.setEnabled(False)
        self.list_sub.clicked.connect(self._on_subfolder_clicked)
        self.list_sub.rightClicked.connect(self._on_subfolder_right_clicked)
        self.list_sub.emptyCreateClicked.connect(self._on_empty_create_folder_clicked)
        v_sub.addWidget(self.list_sub)
        
        bottom_h_row.addLayout(v_sub)
        layout.addLayout(bottom_h_row)
        


    def on_classification_registry_changed(self):
        """Refresh the selection panel after the registry has been saved."""
        selected_type_id = self._selected_type_id()
        existing_ids = {
            decision["id"] for decision in self.classification_registry.decisions
        }
        self._recent_subfolders = [
            recent for recent in self._recent_subfolders
            if recent.get("type") in existing_ids
        ]
        self._recent_items_by_label = {}
        self._last_loaded_type = None
        self._last_loaded_year = None
        self._cancel_subfolder_scans()
        self._fill_type_list(selected_type_id)
        refreshed_type_id = self._selected_type_id()

        if refreshed_type_id == 0:
            self._populate_recent_subfolders()
        elif refreshed_type_id != selected_type_id:
            # Mirror a normal type selection so MainWindow can refresh any
            # type-specific services (for example character metadata).
            self._on_type_changed(self.list_type.currentRow())
        else:
            self.refresh_classification_ui(force=True)

    def retranslate_ui(self):
        selected_type_id = self._selected_type_id()
        self._fill_type_list(selected_type_id)
        if self._selected_type_id() == 0:
            self._populate_recent_subfolders()
        else:
            self.refresh_classification_ui(force=True)
    def _selected_type_id(self) -> int:
        """Return the classification ID stored on the selected decision item."""
        item = self.list_type.currentItem()
        if item is None:
            return 0
        try:
            return int(item.data(QtCore.Qt.ItemDataRole.UserRole) or 0)
        except (TypeError, ValueError):
            return 0


    def _on_subfolder_clicked(self, name: str):
        if self._selected_type_id() == 0:
            recent = self._recent_items_by_label.get(name)
            if recent is not None:
                self._choose_recent_subfolder(recent)
            return
        decision = self.get_current_decision()
        if decision is not None:
            self.decision_dispatcher.dispatch_subfolder_click(decision, name)

    def _remember_recent_subfolder(self, name: str):
        decision = self.get_current_decision()
        if not decision or not name or decision.get("folder_source") == "none":
            return
        needs_year = self.decision_dispatcher.requires_year(decision)
        year = self.list_year.current_year() if needs_year else None
        if needs_year and year is None:
            return
        type_id = decision["id"]
        recent = {"type": type_id, "year": year, "name": name}
        self._recent_subfolders = [
            item for item in self._recent_subfolders
            if not (item.get("type") == type_id and item.get("year") == year and item.get("name") == name)
        ]
        self._recent_subfolders.insert(0, recent)
        del self._recent_subfolders[20:]

    def _recent_subfolder_label(self, recent: dict) -> str:
        type_id = recent.get("type")
        decision = self.classification_registry.get_decision(type_id)
        type_label = (
            self.classification_registry.get_decision_name(decision, self.loc.current_lang(), self.loc)
            if decision else f"type_{type_id}"
        )
        year = recent.get("year")
        classification = f"{type_label} ({year})" if year is not None else type_label
        return f'{recent["name"]} — {classification}'
    def _populate_recent_subfolders(self):
        """Display the MRU folders directly in the subfolder list."""
        self.list_sub.set_background_color(None)
        self._cancel_subfolder_scans()
        self._last_loaded_type = None
        self._last_loaded_year = None
        self.list_year.setEnabled(False)
        self._recent_items_by_label = {}

        if not self._recent_subfolders:
            self.list_sub.show_message_placeholder(
                self.loc.get("menu_no_recently_folders")
            )
            self.list_sub.setEnabled(True)
            self.subfolders_refreshed.emit()
            return

        labels = []
        for recent in self._recent_subfolders[:20]:
            label = self._recent_subfolder_label(recent)
            # The classification/year suffix disambiguates folders with equal names.
            self._recent_items_by_label[label] = recent
            labels.append(label)

        self.list_sub.add_subfolders(labels)
        self.list_sub.setEnabled(True)
        self.subfolders_refreshed.emit()


    def _choose_recent_subfolder(self, recent: dict):
        type_id, year, name = recent.get("type"), recent.get("year"), recent.get("name")
        decision = self.classification_registry.get_decision(type_id)
        if not decision or not decision.get("enabled", True) or decision.get("folder_source") == "none" or not name:
            return
        needs_year = self.decision_dispatcher.requires_year(decision)
        if needs_year and year is None:
            return
        target_row = None
        for row in range(1, self.list_type.count()):
            item = self.list_type.item(row)
            if item and item.data(QtCore.Qt.ItemDataRole.UserRole) == type_id:
                target_row = row
                break
        if target_row is None:
            return
        self.list_type.setCurrentRow(target_row)
        self._last_non_recent_type_id = type_id
        if year is not None:
            if year in getattr(config, "NONCANON_YEARS", ()):
                self.list_year._select_hidden_year(year)
            else:
                self.list_year._select_year(year)
        self._on_subfolder_clicked(name)

    def _on_type_changed(self, idx):
        if idx < 0:
            return
        type_id = self._selected_type_id()
        if type_id == 0:
            self._populate_recent_subfolders()
            return
        decision = self.classification_registry.get_decision(type_id)
        if decision is None:
            self.list_sub.clear()
            self.list_sub.setEnabled(False)
            self.list_year.setEnabled(False)
            return
        self._last_non_recent_type_id = type_id
        self._cancel_subfolder_scans()
        self.type_changed.emit(type_id)
        self.refresh_classification_ui()
    def _on_year_changed(self, year):
        if year >= 0:
            self.year_changed.emit(year)
            self.refresh_classification_ui()


    def get_current_decision(self):
        type_id = self._selected_type_id()
        if type_id == 0:
            type_id = getattr(self, "_last_non_recent_type_id", None)
        return self.classification_registry.get_decision(type_id)

    def get_active_subfolder_base(self) -> Path | None:
        """Return the already-resolved base used by the currently displayed list."""
        return self._active_subfolder_base

    def get_selection(self):
        type_id = self._selected_type_id()
        if type_id == 0:
            type_id = getattr(self, "_last_non_recent_type_id", None)
            if type_id is None:
                active = self.classification_registry.get_active_decisions()
                type_id = active[0]["id"] if active else 1
        decision = self.classification_registry.get_decision(type_id)
        year = self.list_year.current_year() if decision and self.decision_dispatcher.requires_year(decision) else None
        return {"type": type_id, "year": year}

    def refresh_classification_ui(self, force=False):
        decision = self.get_current_decision()
        self.list_sub.set_background_color(
            decision.get("background_color") if decision else None
        )
        if decision is None:
            self.list_sub.clear()
            self.list_sub.setEnabled(False)
            self.list_year.setEnabled(False)
            return
        type_id = decision["id"]
        handler = decision.get("handler")
        needs_year = self.decision_dispatcher.requires_year(decision)
        year = self.list_year.current_year() if needs_year else None
        if not force and type_id == self._last_loaded_type and year == self._last_loaded_year:
            self.list_year.setEnabled(needs_year)
            self.list_sub.setEnabled(not needs_year or year is not None)
            return
        self._last_loaded_type, self._last_loaded_year = type_id, year

        if handler == "keep":
            self.list_sub.add_subfolders([
                self.loc.get("keep_this_file"),
                self.loc.get("keep_this_file_open_file"),
                self.loc.get("keep_this_file_open_folder"),
                self.loc.get("keep_all_files"),
                self.loc.get("keep_all_files_open_folder"),
                self.loc.get("save_another_folder"),
                self.loc.get("save_another_folder_open_file"),
                self.loc.get("save_another_folder_open_folder"),
                self.loc.get("save_all_another_folder"),
                self.loc.get("save_all_another_folder_open_folder"),
            ])
            self.list_sub.setEnabled(True)
            self.list_year.setEnabled(False)
            return
        if handler == "linear_docs":
            self.list_sub.add_subfolders(["Guardar en el año seleccionado","Guardar en el año actual"])
            self.list_sub.setEnabled(True)
            self.list_year.setEnabled(True)
            return
        if handler != "move_to_subfolder" or decision.get("folder_source") == "none":
            self.list_sub.clear()
            self.list_sub.setEnabled(False)
            self.list_year.setEnabled(False)
            return
        self.list_year.setEnabled(needs_year)
        if needs_year and year is None:
            self.list_sub.clear()
            self.list_sub.setEnabled(False)
            return
        base = self.decision_dispatcher.resolve_base_path(decision, year)
        self._populate_subfolders(base, decision)
    def _cancel_subfolder_scans(self):
        """Cancel stale workers without waiting on filesystem I/O in the GUI thread."""
        self._sub_scan_generation += 1

        if self._sub_scanner is not None:
            self._sub_scanner.abort()
            self._sub_scanner = None

        for worker in tuple(self._episode_list_workers):
            worker.abort()

        for scanner in tuple(self._sub_scanner_workers):
            scanner.abort()

        if self._character_icon_scanner is not None:
            self._character_icon_scanner.abort()
            self._character_icon_scanner = None


    def _populate_subfolders(self, base: Path | None, decision: dict | None = None):
        self._cancel_subfolder_scans()
        generation = self._sub_scan_generation
        self.list_sub.clear()
        self._active_subfolder_base = Path(base) if base is not None else None
        if base is None:
            self.list_sub.setEnabled(False)
            return
        decision = decision or self.get_current_decision()
        if decision is None:
            self.list_sub.setEnabled(False)
            return
        if self.decision_dispatcher.requires_internal(decision) and not is_internal_available():
            self.list_sub.setEnabled(False)
            return

        type_id = decision["id"]
        needs_year = self.decision_dispatcher.requires_year(decision)
        year = self.list_year.current_year() if needs_year else None
        secondary = decision.get("behaviour_second_line")
        try:
            if secondary == "last_file":
                self.list_sub.show_loading_placeholder("Cargando...")
                self.list_sub.setEnabled(True)
                worker = EpisodeSubfolderListWorker(base)
                self._episode_list_workers.add(worker)
                worker.folders_ready.connect(
                    lambda paths, gen=generation, folder=base, selected_year=year, selected_type=type_id:
                        self._on_background_subfolders_ready(folder, selected_year, paths, gen, selected_type)
                )
                worker.finished.connect(lambda current=worker: self._episode_list_workers.discard(current))
                worker.start()
                return

            if not base.is_dir():
                if decision.get("allow_create", False):
                    self.list_sub.show_empty_placeholder(self.loc.get("menu_create_folder"))
                    self.list_sub.setEnabled(True)
                    self.subfolders_refreshed.emit()
                else:
                    self.list_sub.setEnabled(False)
                return

            subs = [
                child.name for child in sorted(base.iterdir(), key=lambda p:p.name.casefold())
                if child.is_dir()
            ]
            if subs:
                self.list_sub.add_subfolders(subs)
                self.list_sub.setEnabled(True)
                if secondary == "character_metadata":
                    # Metadata is encoded in each folder name. Parse the active
                    # classification directly so non-character folders never
                    # remain stuck on a placeholder while the async model loads.
                    for folder_name in subs:
                        self.list_sub.update_button(
                            folder_name,
                            format_character_metadata_line(folder_name, year),
                            "",
                        )
                    if decision.get("show_character_icons", True):
                        self._start_character_icon_scan(
                            base,
                            subs,
                            generation,
                            type_id,
                        )
                self.subfolders_refreshed.emit()
                return
            if decision.get("allow_create", False):
                self.list_sub.show_empty_placeholder(self.loc.get("menu_create_folder"))
                self.list_sub.setEnabled(True)
                self.subfolders_refreshed.emit()
                return
        except Exception:
            logging.exception("Failed to populate subfolders from %s", base)
        self.list_sub.setEnabled(False)

    def _on_background_subfolders_ready(self, base: Path, year: int | None, subfolder_paths: list[str], generation: int, decision_id: int):
        """Populate folders first, then scan declared secondary-line metadata."""
        if generation != self._sub_scan_generation:
            return
        decision = self.classification_registry.get_decision(decision_id)
        selected_year = self.list_year.current_year() if decision and self.decision_dispatcher.requires_year(decision) else None
        if self._selected_type_id() != decision_id or selected_year != year or not decision or decision.get("behaviour_second_line") != "last_file":
            return
        if not subfolder_paths:
            self.list_sub.clear()
            if decision.get("allow_create", False):
                self.list_sub.show_empty_placeholder(self.loc.get("menu_create_folder"))
                self.list_sub.setEnabled(True)
            else:
                self.list_sub.setEnabled(False)
            self.subfolders_refreshed.emit()
            return
        self.list_sub.add_subfolders([Path(p).name for p in subfolder_paths])
        self.list_sub.setEnabled(True)
        self.list_sub.set_loading_placeholder("Cargando...", None, reserve_height=45)
        self.subfolders_refreshed.emit()
        scanner = SubfolderScanner(base, subfolders=subfolder_paths, cache_year=year)
        self._sub_scanner = scanner
        self._sub_scanner_workers.add(scanner)
        scanner.result_ready.connect(
            lambda name, secondary, gen=generation, selected_type=decision_id:
                self._on_background_subfolder_result(name, secondary, gen, selected_type)
        )
        scanner.finished.connect(lambda current=scanner: self._on_episode_scanner_finished(current))
        scanner.start()

    def _on_background_subfolder_result(self, name: str, secondary_text: str, generation: int, decision_id: int):
        if generation != self._sub_scan_generation:
            return
        decision = self.classification_registry.get_decision(decision_id)
        if self._selected_type_id() != decision_id or not decision or decision.get("behaviour_second_line") != "last_file":
            return
        self.list_sub.update_button(name, secondary_text)
    def _on_episode_scanner_finished(self, scanner):
        self._sub_scanner_workers.discard(scanner)
        if self._sub_scanner is scanner:
            self._sub_scanner = None

    def _start_character_icon_scan(
        self,
        base: Path,
        folder_names: list[str],
        generation: int,
        decision_id: int,
    ) -> None:
        """Read character credential JSON and decode configured icons in the background."""
        decision = self.classification_registry.get_decision(decision_id)
        if (
            not decision
            or decision.get("behaviour_second_line") != "character_metadata"
            or not decision.get("show_character_icons", True)
        ):
            return

        character_folders = [
            Path(base) / name
            for name in folder_names
            if is_character_metadata_folder(decision, name)
        ]
        if not character_folders:
            return

        worker = CharacterIconScanWorker(
            character_folders, generation, decision_id, self
        )
        worker.icon_ready.connect(self._on_character_icon_ready)
        worker.finished.connect(self._on_character_icon_scan_finished)
        self._character_icon_workers.add(worker)
        self._character_icon_scanner = worker
        worker.start()

    @QtCore.pyqtSlot(int, int, str, object)
    def _on_character_icon_ready(
        self,
        generation: int,
        decision_id: int,
        folder_name: str,
        image,
    ) -> None:
        """Apply a decoded icon only while its originating classification is active."""
        if generation != self._sub_scan_generation:
            return

        decision = self.classification_registry.get_decision(decision_id)
        if (
            self._selected_type_id() != decision_id
            or not decision
            or decision.get("behaviour_second_line") != "character_metadata"
            or not decision.get("show_character_icons", True)
        ):
            return

        if isinstance(image, QtGui.QImage) and not image.isNull():
            self.list_sub.update_button_icon(folder_name, image)

    @QtCore.pyqtSlot()
    def _on_character_icon_scan_finished(self) -> None:
        worker = self.sender()
        if worker is None:
            return
        self._character_icon_workers.discard(worker)
        if self._character_icon_scanner is worker:
            self._character_icon_scanner = None
        worker.deleteLater()

    def shutdown_character_icon_scanning(self) -> None:
        """Cancel and join icon workers before the selection panel is destroyed."""
        self._character_icon_scanner = None
        workers = tuple(self._character_icon_workers)
        for worker in workers:
            worker.abort()
        for worker in workers:
            if worker.isRunning():
                worker.wait()
        self._character_icon_workers.clear()

    def _on_empty_create_folder_clicked(self):
        decision = self.get_current_decision()
        if not decision or not decision.get("allow_create", False):
            return
        needs_year = self.decision_dispatcher.requires_year(decision)
        year = self.list_year.current_year() if needs_year else None
        if needs_year and year is None:
            return
        base = self.decision_dispatcher.resolve_base_path(decision, year)
        if base is not None:
            self._handle_create_folder(base)
    def update_subfolder_button(self, name, line2=None, line3=None):
        self.list_sub.update_button(name, line2, line3)
        
    def set_subfolders_enabled(self, enabled):
        self.list_sub.setEnabled(enabled)


    def _on_subfolder_right_clicked(self, name, pos):
        if self._selected_type_id() == 0:
            return
        decision = self.get_current_decision()
        if not decision or decision.get("folder_source") == "none" or not decision.get("context_menu", True):
            return
        needs_year = self.decision_dispatcher.requires_year(decision)
        year = self.list_year.current_year() if needs_year else None
        if needs_year and year is None:
            return
        base = self.decision_dispatcher.resolve_base_path(decision, year)
        if base is None or Path(name).name != name:
            return
        target_folder = base / name
        if not target_folder.is_dir():
            return

        menu = QtWidgets.QMenu(self)
        act_open = menu.addAction(self.loc.get("menu_open_folder"))
        galleryanuary_path = str(getattr(config, "GALLERYANUARY_PATH", "") or "").strip()
        act_galleryanuary = menu.addAction("Abrir con GalleryAnuary") if galleryanuary_path else None
        menu.addSeparator()
        act_move_all = menu.addAction(self.loc.get("menu_move_all_in_folder"))
        act_copy_to_folder = menu.addAction("Crear una copia para esta carpeta")
        act_divide = menu.addAction(self.loc.get("menu_divide_subfolder"))

        act_create = menu.addAction(self.loc.get("menu_create_folder")) if decision.get("allow_create", False) else None
        act_rename = menu.addAction(self.loc.get("menu_rename_folder")) if decision.get("allow_rename", False) else None
        act_sync_characters = None
        if is_character_metadata_folder(decision, name):
            act_sync_characters = menu.addAction(
                self.loc.get("menu_sync_character_folders")
            )
            act_sync_characters.setEnabled(
                len(get_character_metadata_decisions(self.classification_registry)) > 1
            )
        state_mgr = getattr(self.window(), "state_manager", None)
        if state_mgr:
            populate_add_to_queue_menu(self, menu, target_folder, state_mgr, status_callback=self.status_requested.emit)
        act_delete = None
        if decision.get("allow_delete", False) and self._is_folder_empty(target_folder):
            act_delete = menu.addAction(self.loc.get("menu_delete_folder"))

        menu.addSeparator()