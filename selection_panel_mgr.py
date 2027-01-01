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
from fast_image_viewer import open_image_viewer
from character_icon_mgr import (
    CharacterIconScanWorker,
    build_character_icon_scan_folders,
    resolve_character_credential_path,
    resolve_character_icon_path,
)
from utils import is_internal_available, delete_to_recycle_bin, sanitize_windows_filename
from years_selector import YearsTableWidget
from episode_cache_mgr import EpisodeCacheManager
from subfolder_queue_addmore import populate_add_to_queue_menu
from ui_utils_mgr import load_stylesheet
from classification_registry import ClassificationRegistry
from theme_manager import contrasting_text_color
from pinned_folders_registry import PinnedFolderRegistry
from decision_dispatcher import DecisionDispatcher
from character_metadata import (
    format_character_metadata_line,
    is_character_folder_name,
)
from character_folder_sync import (
    PRIMARY_CHARACTER_DECISION_ID,
    get_character_metadata_decisions,
    is_character_metadata_folder,
    sync_character_folder_to_others,
    sync_renamed_character_folder,
    validate_character_folder_name,
)

class ClassificationIconShadowDelegate(QtWidgets.QStyledItemDelegate):
    """Paint classification icons over a genuinely blurred, theme-aware shadow."""

    _SHADOW_MARGIN = 18
    _SHADOW_BLUR_RADIUS = 7.0

    def __init__(self, parent=None, shadow_enabled: bool = True):
        super().__init__(parent)
        self._shadow_cache: dict[tuple, QtGui.QPixmap] = {}
        self._shadow_enabled = bool(shadow_enabled)
        
    def is_shadow_enabled(self) -> bool:
        return self._shadow_enabled
    
    def set_shadow_enabled(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if self._shadow_enabled == enabled:
            return
        self._shadow_enabled = enabled
        # Drop cached pixmaps on either transition: disabling releases them
        # immediately, and enabling rebuilds lazily with the current palette.
        self._shadow_cache.clear()
        parent = self.parent()
        if isinstance(parent, QtWidgets.QWidget):
            parent.viewport().update() if hasattr(parent, "viewport") else parent.update()

    def _blurred_icon_shadow(
        self,
        icon: QtGui.QIcon,
        size: QtCore.QSize,
        color: QtGui.QColor,
    ) -> QtGui.QPixmap:
        """Create and cache a blurred alpha-mask shadow for one classification icon."""
        cache_key = (
            int(icon.cacheKey()),
            size.width(),
            size.height(),
            color.rgba(),
        )
        cached = self._shadow_cache.get(cache_key)
        if cached is not None:
            return cached

        source = icon.pixmap(size, QtGui.QIcon.Mode.Normal, QtGui.QIcon.State.Off)
        if source.isNull():
            return QtGui.QPixmap()

        margin = self._SHADOW_MARGIN
        mask = QtGui.QPixmap(
            size.width() + margin * 2,
            size.height() + margin * 2,
        )
        mask.fill(QtCore.Qt.GlobalColor.transparent)

        mask_painter = QtGui.QPainter(mask)
        mask_painter.drawPixmap(margin, margin, source)
        mask_painter.setCompositionMode(
            QtGui.QPainter.CompositionMode.CompositionMode_SourceIn
        )
        mask_painter.fillRect(mask.rect(), color)
        mask_painter.end()

        scene = QtWidgets.QGraphicsScene()
        shadow_item = QtWidgets.QGraphicsPixmapItem(mask)
        blur = QtWidgets.QGraphicsBlurEffect()
        blur.setBlurRadius(self._SHADOW_BLUR_RADIUS)
        blur.setBlurHints(
            QtWidgets.QGraphicsBlurEffect.BlurHint.QualityHint
        )
        shadow_item.setGraphicsEffect(blur)
        scene.addItem(shadow_item)

        # Give the blur room around the item so the soft edge is not clipped.
        scene_rect = QtCore.QRectF(
            -margin,
            -margin,
            mask.width() + margin * 2,
            mask.height() + margin * 2,
        )
        scene.setSceneRect(scene_rect)
        output_rect = scene_rect.toAlignedRect()
        image = QtGui.QImage(
            output_rect.size(),
            QtGui.QImage.Format.Format_ARGB32_Premultiplied,
        )
        image.fill(QtCore.Qt.GlobalColor.transparent)

        painter = QtGui.QPainter(image)
        scene.render(
            painter,
            QtCore.QRectF(image.rect()),
            scene_rect,
        )
        painter.end()

        # Keep only the blurred pixels outside the original icon silhouette.
        # This makes the effect a true outer halo instead of a tinted layer
        # that can visually cover the icon itself.
        shadow_mask_painter = QtGui.QPainter(image)
        shadow_mask_painter.setCompositionMode(
            QtGui.QPainter.CompositionMode.CompositionMode_DestinationOut
        )
        shadow_mask_painter.drawPixmap(margin * 2, margin * 2, source)
        shadow_mask_painter.end()

        shadow = QtGui.QPixmap.fromImage(image)
        if len(self._shadow_cache) >= 64:
            self._shadow_cache.clear()
        self._shadow_cache[cache_key] = shadow
        return shadow

    def paint(self, painter, option, index):
        icon = index.data(QtCore.Qt.ItemDataRole.DecorationRole)
        if not isinstance(icon, QtGui.QIcon) or icon.isNull():
            super().paint(painter, option, index)
            return

        # Let Qt paint the item background and selection first. The outer
        # halo is drawn next, followed by the untouched icon on top.
        clean_option = QtWidgets.QStyleOptionViewItem(option)
        clean_option.icon = QtGui.QIcon()
        super().paint(painter, clean_option, index)

        icon_size = option.decorationSize
        if not icon_size.isValid() or icon_size.isEmpty():
            icon_size = QtCore.QSize(32, 32)
        icon_rect = QtWidgets.QStyle.alignedRect(
            option.direction,
            QtCore.Qt.AlignmentFlag.AlignCenter,
            icon_size,
            option.rect,
        )

        if self._shadow_enabled:
            background = option.palette.color(QtGui.QPalette.ColorRole.Window)
            # A slightly stronger dark halo remains visible on light surfaces;
            # dark surfaces receive a restrained white glow.
            shadow_color = (
                QtGui.QColor(0, 0, 0, 112)
                if background.lightnessF() >= 0.5
                else QtGui.QColor(255, 255, 255, 72)
            )
            shadow = self._blurred_icon_shadow(icon, icon_size, shadow_color)
            if not shadow.isNull():
                offset = self._SHADOW_MARGIN * 2
                painter.save()
                painter.drawPixmap(
                    icon_rect.topLeft() - QtCore.QPoint(offset, offset),
                    shadow,
                )
                painter.restore()

        mode = QtGui.QIcon.Mode.Normal
        if not (option.state & QtWidgets.QStyle.StateFlag.State_Enabled):
            mode = QtGui.QIcon.Mode.Disabled
        elif option.state & QtWidgets.QStyle.StateFlag.State_Selected:
            mode = QtGui.QIcon.Mode.Selected
        icon.paint(
            painter,
            icon_rect,
            QtCore.Qt.AlignmentFlag.AlignCenter,
            mode,
            QtGui.QIcon.State.Off,
        )

        # Represent the selected classification with an outline, not a fill.
        # Choose strict black/white from the palette surface behind the icons.
        if option.state & QtWidgets.QStyle.StateFlag.State_Selected:
            selection_surface = option.palette.color(
                QtGui.QPalette.ColorRole.Button
            )
            outline_color = QtGui.QColor(
                contrasting_text_color(selection_surface)
            )
            selection_rect = option.rect.adjusted(1, 1, -2, -2)
            painter.save()
            painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
            painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            painter.setPen(QtGui.QPen(outline_color, 2.0))
            painter.drawRoundedRect(selection_rect, 8, 8)
            painter.restore()


class CheckBoxTextLabel(QtWidgets.QLabel):
    """Wrapped checkbox label that toggles its associated checkbox when clicked."""

    def __init__(self, text: str, checkbox: QtWidgets.QCheckBox, parent=None):
        super().__init__(text, parent)
        self._checkbox = checkbox
        self.setBuddy(checkbox)
        self.setWordWrap(True)
        self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Ignored,
            QtWidgets.QSizePolicy.Policy.Preferred,
        )

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self._checkbox.toggle()
            event.accept()
            return
        super().mousePressEvent(event)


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
    linear_docs_action_clicked = QtCore.pyqtSignal(str)
    undo_clicked = QtCore.pyqtSignal()
    status_requested = QtCore.pyqtSignal(str)
    character_icon_changed = QtCore.pyqtSignal(object)
    pinned_folder_clicked = QtCore.pyqtSignal(object)
    pinned_folder_move_and_open_file_clicked = QtCore.pyqtSignal(object)
    another_folder_clicked = QtCore.pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("SelectionPanel")
        self.loc = LocalizationManager()
        self._app_icon = QIcon(config.ICON_PATH)
        self.classification_registry = ClassificationRegistry()
        self.pinned_folder_registry = PinnedFolderRegistry()
        self._pinned_folder_busy_ids: set[str] = set()
        self.decision_dispatcher = DecisionDispatcher(self, self.classification_registry)
        
        self._sub_scanner = None
        self._sub_scanner_workers = set()
        self._episode_list_workers = set()
        self._character_icon_scanner = None
        self._character_icon_workers = set()
        self._character_icon_change_workers = set()
        self._sub_scan_generation = 0
        self._active_subfolder_base: Path | None = None
        self._character_icon_field = "icon_path"
        self._last_loaded_type = None
        self._last_loaded_year = None
        self._recent_subfolders = []
        self._recent_items_by_label = {}
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
                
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
        self.list_type.setStyleSheet(load_stylesheet("clasification_panel.css"))
        
        type_decition_bar.addWidget(self.list_type, 1)
        layout.addLayout(type_decition_bar)
        
        shadow_enabled = bool(
            getattr(config, "CLASSIFICATION_ICON_SHADOW", True)
        )
        self._type_icon_delegate = ClassificationIconShadowDelegate(
            self.list_type,
            shadow_enabled=shadow_enabled,
        )
        self.list_type.setItemDelegate(self._type_icon_delegate)
        
        # ==========================
        # Fila de Desicion y Años (top row)
        # ==========================
        bottom_h_row = QHBoxLayout()
        
        # -------------------
        # Year Column (top row)
        # -------------------
        
        v_year = QVBoxLayout()

        self.list_year = YearsTableWidget(config.YEARS, self)
        self.list_year.setMaximumHeight(440)
        self.list_year.setMaximumWidth(100)
        self.list_year.setStyleSheet(load_stylesheet("year_panel.css"))
        self.list_year.yearChanged.connect(self._on_year_changed)
        self.list_year.setEnabled(False)

        v_year.addWidget(self.list_year)
        bottom_h_row.addLayout(v_year)
        
        
        # ==========================
        # Fila de las subcarpetas
        # ==========================

        # Subfolder Column
        v_sub = QVBoxLayout()
        v_sub.setContentsMargins(0, 0, 0, 0)
        v_sub.setSpacing(0)
        self.list_sub = SubfolderButtonList()
        self._subfolder_list_base_max_height = self.list_sub.maximumHeight()
        self.list_sub.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding,
            QtWidgets.QSizePolicy.Policy.Expanding,
        )
        self.list_sub.setEnabled(False)
        self.list_sub.clicked.connect(self._on_subfolder_clicked)
        self.list_sub.rightClicked.connect(self._on_subfolder_right_clicked)
        self.list_sub.emptyCreateClicked.connect(self._on_empty_create_folder_clicked)
        self.list_sub.emptyOpenBaseClicked.connect(self._on_empty_open_base_folder_clicked)
        self.subfolder_column_layout = v_sub
        v_sub.addWidget(self.list_sub, 1)

        # Decision 1 displays pinned destinations directly in the standard
        # subfolder list. Keep this toolbar within that same column width.
        self.pinned_toolbar = QtWidgets.QWidget(self)
        self.pinned_toolbar.setObjectName("PinnedFoldersToolbar")
        self.pinned_toolbar.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding,
            QtWidgets.QSizePolicy.Policy.Fixed,
        )
        self.pinned_toolbar.setStyleSheet(
            "#PinnedFoldersToolbar { background-color: palette(window); }"
        )
        pinned_toolbar_layout = QtWidgets.QVBoxLayout(self.pinned_toolbar)
        pinned_toolbar_layout.setContentsMargins(0, 0, 0, 0)
        pinned_toolbar_layout.setSpacing(4)

        self.pinned_button_row = QtWidgets.QWidget(self.pinned_toolbar)
        pinned_button_row_layout = QHBoxLayout(self.pinned_button_row)
        pinned_button_row_layout.setContentsMargins(0, 0, 0, 0)
        pinned_button_row_layout.setSpacing(3)

        self.pinned_add_button = QtWidgets.QPushButton(
            self.loc.get("pinned_add_folder"), self.pinned_button_row
        )
        self.pinned_add_button.setObjectName("PinnedAddFolderButton")
        self.pinned_add_button.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Maximum,
            QtWidgets.QSizePolicy.Policy.Fixed,
        )
        self.pinned_add_button.clicked.connect(self._add_pinned_folder)
        pinned_button_row_layout.addWidget(self.pinned_add_button)

        self.pinned_another_button = QtWidgets.QPushButton(
            self.loc.get("pinned_another_folder"), self.pinned_button_row
        )
        self.pinned_another_button.setObjectName("PinnedAnotherFolderButton")
        self.pinned_another_button.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Maximum,
            QtWidgets.QSizePolicy.Policy.Fixed,
        )
        self.pinned_another_button.clicked.connect(self._choose_another_folder)
        pinned_button_row_layout.addWidget(self.pinned_another_button)
        pinned_button_row_layout.addStretch(1)
        pinned_toolbar_layout.addWidget(self.pinned_button_row)

        self.pinned_open_after_move_cb = QtWidgets.QCheckBox(
            "",
            self.pinned_toolbar,
        )
        self.pinned_open_after_move_label = CheckBoxTextLabel(
            self.loc.get("pinned_open_after_move"),
            self.pinned_open_after_move_cb,
            self.pinned_toolbar,
        )
        self.pinned_open_after_move_cb.setToolTip(
            self.loc.get("pinned_open_after_move")
        )
        self.pinned_open_after_move_cb.setAccessibleName(
            self.loc.get("pinned_open_after_move")
        )
        pinned_toolbar_layout.addWidget(
            self._build_pinned_option_row(
                self.pinned_open_after_move_cb,
                self.pinned_open_after_move_label,
            ),
        )

        self.pinned_move_all_queue_cb = QtWidgets.QCheckBox(
            "",
            self.pinned_toolbar,
        )
        self.pinned_move_all_queue_label = CheckBoxTextLabel(
            self.loc.get("pinned_move_all_queue"),
            self.pinned_move_all_queue_cb,
            self.pinned_toolbar,
        )
        self.pinned_move_all_queue_cb.setToolTip(
            self.loc.get("pinned_move_all_queue")
        )
        self.pinned_move_all_queue_cb.setAccessibleName(
            self.loc.get("pinned_move_all_queue")
        )
        pinned_toolbar_layout.addWidget(
            self._build_pinned_option_row(
                self.pinned_move_all_queue_cb,
                self.pinned_move_all_queue_label,
            ),
        )
        self.pinned_toolbar.hide()
        self._refresh_pinned_folder_list()
        self._update_pinned_toolbar_visibility()
        v_sub.addWidget(self.pinned_toolbar, 0)
        
        # adding final
        bottom_h_row.addLayout(v_sub)
        layout.addLayout(bottom_h_row)
    
    def set_character_icon_field(self, icon_field: str) -> None:
        """Switch the thumbnail source between Alterego and Normal character icons."""
        if icon_field not in {"icon_path", "icon_snd_path"}:
            raise ValueError(f"Campo de icono no permitido: {icon_field}")
        if self._character_icon_field == icon_field:
            return
        self._character_icon_field = icon_field
        decision = self.get_current_decision()
        if decision and decision.get("behaviour_second_line") == "character_metadata":
            self.refresh_classification_ui(force=True)

    def set_classification_icon_shadow_enabled(self, enabled: bool) -> None:
        """Enable or disable the blurred backdrop shadow behind classification icons."""
        self._type_icon_delegate.set_shadow_enabled(enabled)
    
    def apply_icon_shadow_setting(self) -> None:
        """Synchronize the live delegate with the persisted configuration flag."""
        self._type_icon_delegate.set_shadow_enabled(
            bool(getattr(config, "CLASSIFICATION_ICON_SHADOW", True))
        )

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
        self.pinned_add_button.setText(self.loc.get("pinned_add_folder"))
        self.pinned_another_button.setText(self.loc.get("pinned_another_folder"))
        self.pinned_open_after_move_label.setText(self.loc.get("pinned_open_after_move"))
        self.pinned_open_after_move_cb.setToolTip(self.loc.get("pinned_open_after_move"))
        self.pinned_open_after_move_cb.setAccessibleName(self.loc.get("pinned_open_after_move"))
        self.pinned_move_all_queue_label.setText(self.loc.get("pinned_move_all_queue"))
        self.pinned_move_all_queue_cb.setToolTip(self.loc.get("pinned_move_all_queue"))
        self.pinned_move_all_queue_cb.setAccessibleName(self.loc.get("pinned_move_all_queue"))
        self._refresh_pinned_folder_list()
        self._update_pinned_toolbar_visibility()
        if self._selected_type_id() == 0:
            self._populate_recent_subfolders()
        else:
            self.refresh_classification_ui(force=True)
            
    def _update_pinned_toolbar_visibility(self) -> None:
        """Show controls only in decision 1 and discard options when leaving it."""
        if not hasattr(self, "pinned_toolbar"):
            return
        is_pinned_decision = self._selected_type_id() == 1
        self.pinned_toolbar.setVisible(is_pinned_decision)
        self.list_sub.setMaximumHeight(
            QtWidgets.QWIDGETSIZE_MAX
            if is_pinned_decision
            else self._subfolder_list_base_max_height
        )
        if not is_pinned_decision:
            self.reset_pinned_move_options()

    def reset_pinned_move_options(self) -> None:
        """Clear the one-shot options after dispatch or when leaving decision 1."""
        self.pinned_open_after_move_cb.setChecked(False)
        self.pinned_move_all_queue_cb.setChecked(False)

    def set_pinned_folder_busy(self, folder_id: str, busy: bool) -> None:
        """Track destinations currently used by background moves."""
        if not folder_id:
            return
        if busy:
            self._pinned_folder_busy_ids.add(folder_id)
        else:
            self._pinned_folder_busy_ids.discard(folder_id)

    def _is_pinned_folder_busy(self, folder_id: str) -> bool:
        return folder_id in self._pinned_folder_busy_ids

    def _build_pinned_option_row(
        self,
        checkbox: QtWidgets.QCheckBox,
        label: CheckBoxTextLabel,
    ) -> QtWidgets.QWidget:
        """Create a compact, wrapping checkbox row inside the pinned toolbar."""
        row = QtWidgets.QWidget(self.pinned_toolbar)
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(6)
        row_layout.addWidget(checkbox, 0, QtCore.Qt.AlignmentFlag.AlignTop)
        row_layout.addWidget(label, 1)
        return row

    def _refresh_pinned_folder_list(self) -> None:
        """Render every registered destination as a regular subfolder-list row."""
        if self._selected_type_id() != 1 or not hasattr(self, "list_sub"):
            return

        self._active_subfolder_base = None
        folders = self.pinned_folder_registry.get_folders()
        if folders:
            self.list_sub.add_items(folders)
        else:
            self.list_sub.show_message_placeholder(
                self.loc.get("pinned_no_destinations")
            )
        self.list_sub.setEnabled(True)
        self.subfolders_refreshed.emit()

    def _add_pinned_folder(self) -> None:
        """Register an existing folder without changing its physical contents."""
        selected = QtWidgets.QFileDialog.getExistingDirectory(
            self,
            self.loc.get("pinned_add_folder"),
            str(config.DOWNLOADS),
        )
        if not selected:
            return
        try:
            folder = self.pinned_folder_registry.add_folder(selected)
        except (OSError, ValueError) as exc:
            logging.warning("Could not pin folder %s: %s", selected, exc)
            self.status_requested.emit(
                self.loc.get("pinned_folder_add_failed").format(error=exc)
            )
            return

        self._refresh_pinned_folder_list()
        self.status_requested.emit(
            self.loc.get("pinned_folder_added").format(name=folder["name"])
        )

    def _choose_another_folder(self) -> None:
        """Choose an ad-hoc destination and dispatch it through the existing move flow."""
        selected = QtWidgets.QFileDialog.getExistingDirectory(
            self,
            self.loc.get("pinned_another_folder"),
            str(config.DOWNLOADS),
            QtWidgets.QFileDialog.Option.ShowDirsOnly,
        )
        if not selected:
            self.reset_pinned_move_options()
            return

        target_folder = Path(selected).resolve()
        if not target_folder.is_dir():
            self.status_requested.emit(
                self.loc.get("destination_folder_missing").format(path=target_folder)
            )
            self.reset_pinned_move_options()
            return

        self.another_folder_clicked.emit({
            "id": None,
            "name": target_folder.name,
            "path": str(target_folder),
        })

    def _on_pinned_folder_context_menu(
        self, folder_id: str, global_position: QtCore.QPoint
    ) -> None:
        """Show management actions for the pinned folder under the pointer."""
        folder = self.pinned_folder_registry.get_folder(folder_id)
        if folder is None:
            self._refresh_pinned_folder_list()
            return

        folder_path = Path(folder["path"])
        if not folder_path.is_dir():
            self.status_requested.emit(
                self.loc.get("pinned_folder_missing").format(path=folder_path)
            )
            return

        menu = QtWidgets.QMenu(self)
        open_action = menu.addAction(self.loc.get("pinned_open_folder"))
        move_and_open_file_action = menu.addAction(
            self.loc.get("menu_move_and_open_file")
        )
        menu.addSeparator()
        rename_action = menu.addAction(self.loc.get("pinned_rename_folder"))
        unpin_action = menu.addAction(self.loc.get("pinned_unpin_folder"))
        folder_busy = self._is_pinned_folder_busy(folder_id)
        rename_action.setEnabled(not folder_busy)
        unpin_action.setEnabled(not folder_busy)
        if folder_busy:
            busy_text = self.loc.get("pinned_folder_busy")
            rename_action.setToolTip(busy_text)
            unpin_action.setToolTip(busy_text)
        selected = menu.exec(global_position)

        if selected == open_action:
            try:
                os.startfile(str(folder_path))
            except OSError as exc:
                logging.exception("Could not open pinned folder: %s", folder_path)
                self.status_requested.emit(
                    self.loc.get("pinned_folder_action_failed").format(error=exc)
                )
        elif selected == move_and_open_file_action:
            self.pinned_folder_move_and_open_file_clicked.emit(folder)
        elif selected == rename_action:
            self._rename_pinned_folder(folder)
        elif selected == unpin_action:
            self._unpin_pinned_folder(folder)

    def _rename_pinned_folder(self, folder: dict) -> None:
        """Rename the physical directory and then persist its new path."""
        folder_id = str(folder.get("id", ""))
        if self._is_pinned_folder_busy(folder_id):
            self.status_requested.emit(self.loc.get("pinned_folder_busy"))
            return

        old_path = Path(folder["path"])
        if not old_path.is_dir():
            self.status_requested.emit(
                self.loc.get("pinned_folder_missing").format(path=old_path)
            )
            return

        name, accepted = QtWidgets.QInputDialog.getText(
            self,
            self.loc.get("pinned_rename_title"),
            self.loc.get("pinned_rename_label"),
            text=old_path.name,
        )
        if not accepted:
            return

        name = sanitize_windows_filename(str(name or "").strip())
        reserved_names = {
            "CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$",
            *(f"COM{index}" for index in range(1, 10)),
            *(f"LPT{index}" for index in range(1, 10)),
        }
        if (
            not name
            or name in {".", ".."}
            or Path(name).name != name
            or name.endswith((".", " "))
            or name.split(".", 1)[0].upper() in reserved_names
        ):
            self.status_requested.emit(self.loc.get("pinned_folder_invalid_name"))
            return
        new_path = old_path.with_name(name)
        if name.casefold() == old_path.name.casefold():
            return
        if self._is_pinned_folder_busy(folder_id):
            self.status_requested.emit(self.loc.get("pinned_folder_busy"))
            return
        if not old_path.is_dir():
            self.status_requested.emit(
                self.loc.get("pinned_folder_missing").format(path=old_path)
            )
            return
        if new_path.exists():
            self.status_requested.emit(
                self.loc.get("pinned_folder_action_failed").format(
                    error=f"Ya existe una carpeta con ese nombre: {new_path}"
                )
            )
            return

        try:
            old_path.rename(new_path)
            try:
                self.pinned_folder_registry.update_folder_path(
                    folder["id"], new_path
                )
            except Exception:
                new_path.rename(old_path)
                raise
        except Exception as exc:
            logging.exception("Could not rename pinned folder %s", old_path)
            self.status_requested.emit(
                self.loc.get("pinned_folder_action_failed").format(error=exc)
            )
            return

        self._refresh_pinned_folder_list()
        self.status_requested.emit(
            self.loc.get("pinned_folder_renamed").format(name=new_path.name)
        )

    def _unpin_pinned_folder(self, folder: dict) -> None:
        """Remove the registry entry only; the physical directory remains untouched."""
        folder_id = str(folder.get("id", ""))
        if self._is_pinned_folder_busy(folder_id):
            self.status_requested.emit(self.loc.get("pinned_folder_busy"))
            return
        try:
            removed = self.pinned_folder_registry.unpin_folder(folder["id"])
        except Exception as exc:
            logging.exception("Could not unpin folder %s", folder.get("path"))
            self.status_requested.emit(
                self.loc.get("pinned_folder_action_failed").format(error=exc)
            )
            return

        if removed is None:
            return
        self._refresh_pinned_folder_list()
        self.status_requested.emit(
            self.loc.get("pinned_folder_unpinned").format(name=removed["name"])
        )

    def _on_pinned_folder_selected(self, folder_id: str) -> None:
        """Resolve the current registry entry before handing it to the move controller."""
        folder = self.pinned_folder_registry.get_folder(folder_id)
        if folder is None:
            self._refresh_pinned_folder_list()
            return
        folder_path = Path(folder["path"])
        if not folder_path.is_dir():
            self.status_requested.emit(
                self.loc.get("pinned_folder_missing").format(path=folder_path)
            )
            return
        self.pinned_folder_clicked.emit(folder)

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
        if decision is None:
            return
        if decision.get("handler") == "pinned_destinations":
            self._on_pinned_folder_selected(name)
            return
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
        self._update_pinned_toolbar_visibility()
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
            self.list_year._select_year(year)
        self._on_subfolder_clicked(name)

    def _on_type_changed(self, idx):
        if idx < 0:
            return
        self._update_pinned_toolbar_visibility()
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
        self._update_pinned_toolbar_visibility()
        decision = self.get_current_decision()
        # Classifications can provide a separate folder-list surface for
        # light themes. When it is not configured, use the base theme surface.
        window_color = self.palette().color(QtGui.QPalette.ColorRole.Window)
        is_light_appearance = window_color.lightnessF() >= 0.5
        background_key = (
            "background_color_light"
            if is_light_appearance
            else "background_color"
        )
        self.list_sub.set_background_color(
            decision.get(background_key) if decision else None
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

        if handler == "pinned_destinations":
            self._cancel_subfolder_scans()
            self._active_subfolder_base = None
            self.list_year.setEnabled(False)
            self._refresh_pinned_folder_list()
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
                    self.list_sub.show_empty_placeholder(self.loc.get("menu_create_folder"), self.loc.get("menu_open_container_folder"))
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
                self.list_sub.show_empty_placeholder(self.loc.get("menu_create_folder"), self.loc.get("menu_open_container_folder"))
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
                self.list_sub.show_empty_placeholder(self.loc.get("menu_create_folder"), self.loc.get("menu_open_container_folder"))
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

    def _character_icon_source_base(
        self,
        decision: dict,
        local_base: Path,
    ) -> Path | None:
        """Resolve the character folder tree used as this classification's icon source."""
        if (
            decision.get("id") == PRIMARY_CHARACTER_DECISION_ID
            or not decision.get("use_primary_character_icons", False)
        ):
            return Path(local_base)

        primary = self.classification_registry.get_decision(
            PRIMARY_CHARACTER_DECISION_ID
        )
        if (
            not primary
            or primary.get("behaviour_second_line") != "character_metadata"
            or primary.get("handler") != "move_to_subfolder"
            or primary.get("folder_source") != "filesystem"
        ):
            logging.warning(
                "Primary character classification is not configured; icons are unavailable"
            )
            return None

        primary_year = (
            self.list_year.current_year()
            if self.decision_dispatcher.requires_year(primary)
            else None
        )
        if self.decision_dispatcher.requires_year(primary) and primary_year is None:
            return None

        try:
            return self.decision_dispatcher.resolve_base_path(primary, primary_year)
        except (OSError, TypeError, ValueError):
            logging.exception("Could not resolve the primary character icon source")
            return None

    def _start_character_icon_scan(
        self,
        base: Path,
        folder_names: list[str],
        generation: int,
        decision_id: int,
    ) -> None:
        """Load icons from this classification or its configured primary source."""
        decision = self.classification_registry.get_decision(decision_id)
        if (
            not decision
            or decision.get("behaviour_second_line") != "character_metadata"
            or not decision.get("show_character_icons", True)
        ):
            return

        source_base = self._character_icon_source_base(decision, base)
        if source_base is None:
            return

        # The primary character tree has canonical folder names. Avoid probing
        # unrelated folders there; dependent trees only map matching folder names.
        uses_primary_source = (
            decision_id != PRIMARY_CHARACTER_DECISION_ID
            and decision.get("use_primary_character_icons", False)
        )
        candidate_names = folder_names
        if decision_id == PRIMARY_CHARACTER_DECISION_ID or uses_primary_source:
            candidate_names = [
                name for name in folder_names if is_character_folder_name(name)
            ]

        character_folders = build_character_icon_scan_folders(
            candidate_names, source_base
        )
        if not character_folders:
            return

        worker = CharacterIconScanWorker(
            character_folders,
            generation,
            decision_id,
            self,
            icon_field=self._character_icon_field,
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

        change_workers = tuple(self._character_icon_change_workers)
        for worker in change_workers:
            if worker.isRunning():
                worker.wait()
        self._character_icon_change_workers.clear()


    def _change_character_icon(
        self,
        character_folder: Path,
        folder_name: str,
        year: int | None,
        decision_id: int,
        display_base: Path,
        icon_field: str = "icon_path",
    ) -> None:
        """Choose an image with the gallery and assign one character icon field."""
        from image_picker_dialog import ImageGalleryDialog

        picker = ImageGalleryDialog(
            self,
            start_directory=character_folder,
        )
        if icon_field == "icon_snd_path":
            picker.setWindowTitle("Seleccionar icono secundario del personaje")
        if picker.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return
        if picker.selected_path is None:
            return

        self._assign_character_icon_from_path(
            Path(picker.selected_path).expanduser(),
            character_folder,
            folder_name,
            year,
            decision_id,
            display_base,
            active_queue_move=False,
            icon_field=icon_field,
        )

    def _use_active_image_as_character_icon(
        self,
        character_folder: Path,
        folder_name: str,
        year: int | None,
        decision_id: int,
        display_base: Path,
        icon_field: str = "icon_path",
    ) -> None:
        """Move the active queue image to this folder and assign one icon field."""
        from character_icon_change import get_active_image_path

        source = get_active_image_path(self.window())
        if source is None:
            self.status_requested.emit(
                "No hay una imagen activa compatible para asignar como "
                + ("icono secundario." if icon_field == "icon_snd_path" else "icono.")
            )
            return

        self._assign_character_icon_from_path(
            source,
            character_folder,
            folder_name,
            year,
            decision_id,
            display_base,
            active_queue_move=True,
            icon_field=icon_field,
        )

    def _assign_character_icon_from_path(
        self,
        source: Path,
        character_folder: Path,
        folder_name: str,
        year: int | None,
        decision_id: int,
        display_base: Path,
        *,
        active_queue_move: bool,
        icon_field: str = "icon_path",
    ) -> None:
        """Confirm, move and persist one character icon using the shared worker."""
        from character_icon_change import (
            CharacterIconMoveWorker,
            get_active_image_path,
        )

        source = Path(source).expanduser()
        icon_label = "icono secundario" if icon_field == "icon_snd_path" else "icono"
        source_path = os.path.normcase(os.path.abspath(str(source)))
        character_root = os.path.normcase(os.path.abspath(str(character_folder)))
        try:
            source_is_internal = (
                os.path.commonpath((source_path, character_root))
                == character_root
            )
        except ValueError:
            source_is_internal = False

        if active_queue_move:
            confirmation_text = (
                "La imagen activa de CatchEtude se moverá a la carpeta del "
                f"personaje y se asignará como su {icon_label}. El archivo se retirará "
                "de la cola cuando termine correctamente.\n\n"
                f"Imagen: {source}\nDestino: {character_folder}\n\n"
                "El movimiento y el cambio de icono quedarán registrados para "
                "poder deshacerlos."
            )
            confirmation_title = "Usar imagen activa como " + icon_label
        elif source_is_internal:
            confirmation_text = (
                f"La imagen ya está dentro de la carpeta del personaje. "
                f"Se conservará el archivo y solo se actualizará {icon_field}.\n\n"
                f"Imagen: {source}\nCarpeta: {character_folder}\n\n"
                "El cambio quedará registrado para poder deshacerlo."
            )
            confirmation_title = "Asignar imagen interna como " + icon_label
        else:
            confirmation_text = (
                "La imagen seleccionada se moverá a la carpeta del personaje "
                f"y se actualizará {icon_field} en su credencial.\n\n"
                f"Origen: {source}\nDestino: {character_folder}\n\n"
                "El movimiento quedará registrado para poder deshacerlo."
            )
            confirmation_title = "Mover imagen para " + icon_label

        reply = QtWidgets.QMessageBox.question(
            self,
            confirmation_title,
            confirmation_text,
            QtWidgets.QMessageBox.StandardButton.Yes
            | QtWidgets.QMessageBox.StandardButton.No,
            QtWidgets.QMessageBox.StandardButton.No,
        )
        if reply != QtWidgets.QMessageBox.StandardButton.Yes:
            return

        main_window = self.window()
        state_mgr = getattr(main_window, "state_manager", None)
        if active_queue_move:
            # Revalidate after the confirmation dialog. The active item may
            # have changed while the user was reading the confirmation.
            active_now = get_active_image_path(main_window)
            if active_now is None or active_now != source or state_mgr is None:
                self.status_requested.emit(
                    "El archivo activo cambió; no se inició el cambio de icono."
                )
                return

            # Stop preview access and release its pixmap while the queue is
            # still in USER_DECIDING. Only then hand the source to background I/O.
            action_panel = getattr(main_window, "action_panel", None)
            panel_has_source = (
                action_panel is not None
                and getattr(action_panel, "filepath", None) == source
            )
            if panel_has_source:
                action_panel.suspend_preview_loading(source)
                action_panel.clear()

            main_window_had_source = getattr(main_window, "filepath", None) == source
            if main_window_had_source:
                main_window.filepath = None

            if not state_mgr.start_background_move(source):
                if main_window_had_source:
                    main_window.filepath = source
                if panel_has_source:
                    action_panel.set_file(
                        source,
                        getattr(action_panel, "_hide_secure", False),
                    )
                self.status_requested.emit(
                    "No se pudo reservar el archivo activo para moverlo."
                )
                return

            queue_panel = getattr(main_window, "queue_panel", None)
            if queue_panel is not None:
                queue_panel.set_progress(0)

        worker = CharacterIconMoveWorker(
            source,
            character_folder,
            decision_id,
            display_base,
            self,
            require_valid_image=active_queue_move,
            icon_field=icon_field,
        )
        self._character_icon_change_workers.add(worker)
        if active_queue_move:
            worker.completed.connect(
                lambda result: self.character_icon_changed.emit(
                    {
                        **result,
                        "active_queue_move": True,
                        "active_queue_source": str(source),
                    }
                )
            )
        else:
            worker.completed.connect(self.character_icon_changed.emit)
        worker.failed.connect(
            lambda message, current_source=source, active=active_queue_move:
                self._on_character_icon_move_failed(
                    message,
                    current_source,
                    active,
                )
        )
        worker.finished.connect(
            lambda current=worker: self._finish_character_icon_change(current)
        )
        if active_queue_move:
            self.status_requested.emit(
                "Moviendo la imagen activa y asignándola como " + icon_label + "…"
            )
        else:
            self.status_requested.emit(
                "Asignando imagen interna como " + icon_label + "…"
                if source_is_internal
                else "Moviendo imagen y actualizando " + icon_field + "…"
            )
        try:
            worker.start()
        except Exception as error:
            self._character_icon_change_workers.discard(worker)
            worker.deleteLater()
            if active_queue_move and state_mgr is not None:
                state_mgr.fail_background_move(source)
            self.status_requested.emit(
                "No se pudo iniciar el cambio de icono: " + str(error)
            )

    def _on_character_icon_move_failed(
        self,
        message: str,
        source: Path,
        active_queue_move: bool,
    ) -> None:
        if active_queue_move:
            main_window = self.window()
            state_mgr = getattr(main_window, "state_manager", None)
            if state_mgr is not None:
                state_mgr.fail_background_move(source)
        self.status_requested.emit(
            "No se pudo cambiar el icono: " + str(message)
        )

    def _finish_character_icon_change(self, worker) -> None:
        self._character_icon_change_workers.discard(worker)
        worker.deleteLater()

    def refresh_character_icon(
        self,
        folder_name: str,
        decision_id: int,
        display_base: str | Path | None = None,
    ) -> None:
        """Reload one visible thumbnail without cancelling the active folder scan."""
        if self._selected_type_id() != int(decision_id):
            return
        base = (
            Path(display_base)
            if display_base is not None
            else self._active_subfolder_base
        )
        if base is None:
            return
        decision = self.classification_registry.get_decision(int(decision_id))
        if (
            not decision
            or decision.get("behaviour_second_line") != "character_metadata"
            or not decision.get("show_character_icons", True)
        ):
            return

        source_base = self._character_icon_source_base(decision, base)
        if source_base is None:
            return
        character_folders = build_character_icon_scan_folders(
            [str(folder_name)],
            source_base,
        )
        if not character_folders:
            return

        try:
            from character_icon_mgr import (
                _read_character_credential_data,
                _load_character_icon_thumbnail,
            )
            _read_character_credential_data.cache_clear()
            _load_character_icon_thumbnail.cache_clear()
        except Exception:
            pass

        worker = CharacterIconScanWorker(
            character_folders,
            self._sub_scan_generation,
            int(decision_id),
            self,
            icon_field=self._character_icon_field,
        )
        worker.icon_ready.connect(self._on_character_icon_ready)
        worker.finished.connect(self._on_character_icon_scan_finished)
        self._character_icon_workers.add(worker)
        if self._character_icon_scanner is None:
            self._character_icon_scanner = worker
        worker.start()


    def _on_empty_open_base_folder_clicked(self):
        """Open the resolved folder that contains the classification subfolders."""
        base = self._active_subfolder_base
        if base is None:
            return

        target = Path(base)
        # If the configured destination does not exist yet, open the nearest
        # existing ancestor so the user can inspect or create the expected path.
        while not target.is_dir() and target != target.parent:
            target = target.parent
        if not target.is_dir():
            self.status_requested.emit(
                self.loc.get("status_container_folder_missing").format(path=base)
            )
            return

        try:
            os.startfile(str(target))
        except (AttributeError, OSError) as exc:
            logging.exception("Could not open classification container %s", target)
            self.status_requested.emit(
                self.loc.get("status_container_folder_open_failed").format(error=exc)
            )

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
        self.pinned_toolbar.setEnabled(enabled)


    def _open_character_icon_in_fast_view(self, icon_path):
        """Open the resolved character icon in the shared native Fast View window."""
        if icon_path is None:
            return None
        path = Path(icon_path)
        if not path.is_file():
            return None
        try:
            return open_image_viewer(path, self.window())
        except Exception as exc:
            logging.exception("Could not open the character icon in Fast View: %s", path)
            QtWidgets.QMessageBox.warning(
                self,
                self.loc.get("menu_open_character_icon_primary"),
                str(exc),
            )
            return None

    def _on_subfolder_right_clicked(self, name, pos):
        if self._selected_type_id() == 0:
            return
        decision = self.get_current_decision()
        if not decision:
            return
        if decision.get("handler") == "pinned_destinations":
            self._on_pinned_folder_context_menu(name, pos)
            return
        if decision.get("folder_source") == "none" or not decision.get("context_menu", True):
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
        main_window = self.window()
        state_mgr = getattr(main_window, "state_manager", None)
        from character_icon_change import get_active_image_path
        active_image_path = get_active_image_path(main_window)
        act_open = menu.addAction(self.loc.get("menu_open_folder"))
        character_metadata_enabled = (
            decision.get("behaviour_second_line") == "character_metadata"
        )
        icon_source_folder = None
        if character_metadata_enabled:
            icon_source_base = self._character_icon_source_base(decision, base)
            icon_source_folder = (
                icon_source_base / name if icon_source_base is not None else None
            )
            if icon_source_folder is not None and not icon_source_folder.is_dir():
                icon_source_folder = None

        act_open_character_icon = None
        act_open_secondary_character_icon = None
        act_change_character_icon = None
        act_change_secondary_character_icon = None
        act_use_active_image_as_icon = None
        act_use_active_image_as_secondary_icon = None
        character_icon_path = None
        secondary_character_icon_path = None
        is_encoded_character = (
            character_metadata_enabled
            and is_character_metadata_folder(decision, name)
        )
        has_source_credential = (
            character_metadata_enabled
            and icon_source_folder is not None
            and resolve_character_credential_path(icon_source_folder) is not None
        )
        if is_encoded_character or has_source_credential:
            character_icon_path = (
                resolve_character_icon_path(icon_source_folder)
                if icon_source_folder is not None
                else None
            )
            secondary_character_icon_path = (
                resolve_character_icon_path(icon_source_folder, icon_field="icon_snd_path")
                if icon_source_folder is not None
                else None
            )
            act_open_character_icon = menu.addAction(
                self.loc.get("menu_open_character_icon_primary")
            )
            act_open_character_icon.setEnabled(character_icon_path is not None)
            act_open_secondary_character_icon = menu.addAction(
                self.loc.get("menu_open_character_icon_secundary")
            )
            act_open_secondary_character_icon.setEnabled(
                secondary_character_icon_path is not None
            )
            act_change_character_icon = menu.addAction(
                "Seleccionar icono primario del personaje"
            )
            act_change_character_icon.setEnabled(
                is_encoded_character
                and icon_source_folder is not None
                and has_source_credential
            )
            act_change_secondary_character_icon = menu.addAction(
                "Seleccionar icono secundario del personaje"
            )
            act_change_secondary_character_icon.setEnabled(
                is_encoded_character
                and icon_source_folder is not None
                and has_source_credential
            )
            act_use_active_image_as_icon = menu.addAction(
                "Usar esta imagen activa como icono de esta carpeta"
            )
            act_use_active_image_as_icon.setEnabled(
                is_encoded_character
                and icon_source_folder is not None
                and has_source_credential
                and active_image_path is not None
            )
            act_use_active_image_as_secondary_icon = menu.addAction(
                "Usar esta imagen activa como icono secundario de esta carpeta"
            )
            act_use_active_image_as_secondary_icon.setEnabled(
                is_encoded_character
                and icon_source_folder is not None
                and has_source_credential
                and active_image_path is not None
            )
            if active_image_path is None:
                tooltip = "Requiere un archivo de imagen activo en CatchEtude."
                act_use_active_image_as_icon.setToolTip(tooltip)
                act_use_active_image_as_secondary_icon.setToolTip(tooltip)
            menu.addSeparator()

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
        if state_mgr:
            populate_add_to_queue_menu(self, menu, target_folder, state_mgr, status_callback=self.status_requested.emit)
        act_delete = None
        if decision.get("allow_delete", False) and self._is_folder_empty(target_folder):
            act_delete = menu.addAction(self.loc.get("menu_delete_folder"))

        menu.addSeparator()
        act_move_open_file = menu.addAction(self.loc.get("menu_move_and_open_file"))
        act_move_open_folder = menu.addAction(self.loc.get("menu_move_and_open_folder"))
        act_move_all_open_folder = menu.addAction(self.loc.get("menu_move_all_and_open_folder"))
        menu.addSeparator()
        act_hide_temporal = menu.addAction(self.loc.get("menu_hide_temporal"))
        menu.addSeparator()
        act_move_and_secure = menu.addAction(self.loc.get("menu_move_and_active_secure"))
        menu.addSeparator()
        act_properties = menu.addAction(self.loc.get("menu_properties"))
        act_undo = menu.addAction(self.loc.get("tray_undo"))
        action = menu.exec(pos)

        if action == act_open:
            os.startfile(target_folder)
        elif (
            act_open_character_icon is not None
            and action == act_open_character_icon
        ):
            self._open_character_icon_in_fast_view(character_icon_path)
        elif (
            act_open_secondary_character_icon is not None
            and action == act_open_secondary_character_icon
        ):
            self._open_character_icon_in_fast_view(secondary_character_icon_path)
        elif (
            act_change_character_icon is not None
            and action == act_change_character_icon
        ):
            self._change_character_icon(
                icon_source_folder,
                name,
                year,
                int(decision.get("id")),
                base,
                icon_field="icon_path",
            )
        elif (
            act_change_secondary_character_icon is not None
            and action == act_change_secondary_character_icon
        ):
            self._change_character_icon(
                icon_source_folder,
                name,
                year,
                int(decision.get("id")),
                base,
                icon_field="icon_snd_path",
            )
        elif (
            act_use_active_image_as_icon is not None
            and action == act_use_active_image_as_icon
        ):
            self._use_active_image_as_character_icon(
                icon_source_folder,
                name,
                year,
                int(decision.get("id")),
                base,
                icon_field="icon_path",
            )
        elif (
            act_use_active_image_as_secondary_icon is not None
            and action == act_use_active_image_as_secondary_icon
        ):
            self._use_active_image_as_character_icon(
                icon_source_folder,
                name,
                year,
                int(decision.get("id")),
                base,
                icon_field="icon_snd_path",
            )
        elif act_galleryanuary is not None and action == act_galleryanuary:
            self._open_with_galleryanuary(target_folder)
        elif act_create is not None and action == act_create:
            self._handle_create_folder(base)
        elif action == act_move_all:
            self.move_all_in_folder_clicked.emit(name)
        elif action == act_copy_to_folder:
            self.copy_to_subfolder_clicked.emit(str(target_folder))
        elif action == act_divide:
            from divition_subfolder import divide_subfolder
            divide_subfolder(target_folder, self.window())
        elif act_rename is not None and action == act_rename:
            self._handle_rename_folder(target_folder)
        elif act_sync_characters is not None and action == act_sync_characters:
            self._synchronize_character_folder(
                name, year, decision["id"], base
            )
        elif act_delete is not None and action == act_delete:
            self._handle_delete_folder(target_folder)
        elif action == act_move_open_file:
            self.move_and_open_file_clicked.emit(name)
        elif action == act_move_open_folder:
            self.move_and_open_folder_clicked.emit(name)
        elif action == act_move_all_open_folder:
            self.move_all_and_open_folder_clicked.emit(name)
        elif action == act_hide_temporal:
            self.hide_temporal_clicked.emit()
        elif action == act_move_and_secure:
            self.move_and_enable_secure_clicked.emit(name)
        elif action == act_properties:
            self._show_folder_properties(target_folder, name)
        elif action == act_undo:
            self.undo_clicked.emit()
        else:
            return

    def _open_with_galleryanuary(self, target_folder: Path):
        configured_path = str(getattr(config, "GALLERYANUARY_PATH", "") or "").strip()
        if not configured_path:
            return

        executable = Path(os.path.expandvars(configured_path)).expanduser()
        if not executable.is_file():
            QtWidgets.QMessageBox.warning(
                self,
                "GalleryAnuary",
                f"No se encontró el ejecutable o script configurado:\\n{executable}",
            )
            return

        command = [str(executable), str(target_folder.resolve())]
        if executable.suffix.lower() in {".py", ".pyw"}:
            command.insert(0, sys.executable)

        try:
            subprocess.Popen(command, cwd=str(executable.parent), close_fds=True)
        except Exception as exc:
            logging.exception("Error opening folder with GalleryAnuary")
            QtWidgets.QMessageBox.critical(
                self,
                "GalleryAnuary",
                f"No se pudo iniciar GalleryAnuary:\\n{exc}",
            )


    def _show_folder_properties(self, target_folder: Path, name: str):
        from folder_properties_dialog import FolderPropertiesDialog
        decision = self.get_current_decision() or {}
        secondary = decision.get("behaviour_second_line")
        year = self.list_year.current_year()
        overworld_year = year if secondary == "overworld_metadata" else None
        char_entry = None
        if secondary == "character_metadata" and hasattr(self.window(), "queue_panel"):
            target_path = os.path.normcase(os.path.abspath(str(target_folder)))
            for character in self.window().queue_panel.get_characters():
                character_path = os.path.normcase(
                    os.path.abspath(str(character.path))
                )
                if character_path == target_path:
                    char_entry = character
                    break
        dialog = FolderPropertiesDialog(target_folder,char_entry=char_entry,parent=self,loc=self.loc,overworld_year=overworld_year)
        dialog.exec()
    def _is_folder_empty(self, path: Path) -> bool:
        try:
            with os.scandir(path) as it:
                for entry in it:
                    if entry.name.lower() not in ('desktop.ini', 'thumbs.db'):
                        return False
            return True
        except Exception:
            return False


    def _handle_create_folder(self, base_path: Path):
        name, ok = QtWidgets.QInputDialog.getText(
            self, self.loc.get("dlg_create_title"), self.loc.get("dlg_create_label")
        )
        if ok and name:            
            new_path = base_path / name
            try:
                new_path.mkdir(parents=True, exist_ok=True)
                self.refresh_classification_ui(force=True)
                self.folder_structure_changed.emit()
            except Exception:
                logging.exception(f"Failed to create folder: {new_path}")

    def _show_character_folder_sync_report(self, report):
        message = self.loc.get("status_character_folder_sync").format(
            created=len(report.created),
            renamed=len(report.renamed),
            existing=len(report.existing),
            failed=report.failed_count,
        )
        for detail in report.conflicts + report.errors:
            logging.warning("Character folder synchronization issue: %s", detail)
        self.status_requested.emit(message)

    def _synchronize_character_folder(
        self, folder_name: str, year: int | None, source_decision_id: int,
        source_base: Path,
    ):
        if year is None:
            self.status_requested.emit(
                self.loc.get("status_character_folder_sync_requires_year")
            )
            return

        try:
            report = sync_character_folder_to_others(
                self.classification_registry,
                self.decision_dispatcher,
                year,
                folder_name,
                source_decision_id,
                source_base,
            )
        except (OSError, ValueError) as exc:
            logging.exception("Could not synchronize character folder %s", folder_name)
            self.status_requested.emit(
                self.loc.get("status_character_folder_sync_failed").format(error=exc)
            )
            return

        self._show_character_folder_sync_report(report)
        self.refresh_classification_ui(force=True)
        self.folder_structure_changed.emit()

    def _handle_rename_folder(self, folder_path: Path):
        name, ok = QtWidgets.QInputDialog.getText(
            self, self.loc.get("dlg_rename_title"), self.loc.get("dlg_rename_label"),
            text=folder_path.name
        )
        if not ok or not name:
            return

        decision = self.get_current_decision() or {}
        # Only folders that already follow the character naming convention
        # propagate their rename. Generic folders still keep their metadata
        # second line but do not participate in character synchronization.
        is_character_folder = is_character_metadata_folder(
            decision, folder_path.name
        )
        year = self.list_year.current_year() if is_character_folder else None
        if is_character_folder:
            try:
                name = validate_character_folder_name(name)
            except ValueError:
                self.status_requested.emit(
                    self.loc.get("status_character_folder_sync_invalid_name")
                )
                return
            if year is None:
                self.status_requested.emit(
                    self.loc.get("status_character_folder_sync_requires_year")
                )
                return

        old_name = folder_path.name
        if name == old_name:
            return

        new_path = folder_path.parent / name
        try:
            folder_path.rename(new_path)
        except Exception as exc:
            logging.exception("Failed to rename folder: %s -> %s", folder_path, new_path)
            self.status_requested.emit(
                self.loc.get("status_character_folder_rename_failed").format(error=exc)
            )
            return

        if is_character_folder:
            try:
                report = sync_renamed_character_folder(
                    self.classification_registry,
                    self.decision_dispatcher,
                    year,
                    old_name,
                    name,
                    decision["id"],
                    folder_path.parent,
                )
                self._show_character_folder_sync_report(report)
            except Exception as exc:
                logging.exception("Folder was renamed but synchronization failed: %s", new_path)
                self.status_requested.emit(
                    self.loc.get("status_character_folder_sync_failed").format(error=exc)
                )

        self.refresh_classification_ui(force=True)
        self.folder_structure_changed.emit()

    def _handle_delete_folder(self, folder_path: Path):
        res = QtWidgets.QMessageBox.question(
            self, self.loc.get("dlg_delete_title"), self.loc.get("dlg_delete_confirm"),
            QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No
        )
        if res == QtWidgets.QMessageBox.StandardButton.Yes:
            try:
                if delete_to_recycle_bin(folder_path):
                    self.refresh_classification_ui(force=True)
                else:
                    # Fallback to shutil if recycle bin fails for some reason
                    shutil.rmtree(folder_path)
                    self.refresh_classification_ui(force=True)
                self.folder_structure_changed.emit()
            except Exception:
                logging.exception(f"Failed to delete folder: {folder_path}")

    def _type_icon_for(self, decision: dict) -> QIcon:
        icon_name = decision.get("icon")
        if icon_name:
            path = Path(config.APP_DIR) / "assets" / str(icon_name)
            if path.is_file():
                return QIcon(str(path))
        return self._app_icon

    def _fill_type_list(self, selected_type_id: int | None = None):
        active = self.classification_registry.get_active_decisions()
        active_ids = {d["id"] for d in active}
        if selected_type_id is None and self.list_type.currentRow() >= 0:
            selected_type_id = self._selected_type_id()
        if selected_type_id is None:
            selected_type_id = active[0]["id"] if active else 0
        if selected_type_id not in active_ids and selected_type_id != 0:
            selected_type_id = active[0]["id"] if active else 0

        recent_path = Path(config.APP_DIR) / "assets" / "recently.png"
        recent_icon = QIcon(str(recent_path)) if recent_path.is_file() else self._app_icon
        self.list_type.blockSignals(True)
        self.list_type.clear()
        recent = QListWidgetItem(recent_icon, "")
        recent.setData(QtCore.Qt.ItemDataRole.UserRole, 0)
        recent.setToolTip(self.loc.get("btn_recently"))
        self.list_type.addItem(recent)

        selected_row = 0 if selected_type_id == 0 else None
        for decision in active:
            type_id = decision["id"]
            label = self.classification_registry.get_decision_name(decision,self.loc.current_lang(),self.loc)
            item = QListWidgetItem(self._type_icon_for(decision), "")
            item.setData(QtCore.Qt.ItemDataRole.UserRole, type_id)
            item.setToolTip(label)
            self.list_type.addItem(item)
            if type_id == selected_type_id:
                selected_row = self.list_type.count()-1

        if selected_row is None:
            selected_row = 1 if self.list_type.count()>1 else 0
        self.list_type.setCurrentRow(selected_row)
        if selected_type_id in active_ids:
            self._last_non_recent_type_id = selected_type_id
        elif getattr(self, "_last_non_recent_type_id", None) not in active_ids:
            self._last_non_recent_type_id = active[0]["id"] if active else None
        self.list_type.blockSignals(False)
