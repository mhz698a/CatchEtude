"""
Action panel component for CatchEtude.
Componente del panel de acción para CatchEtude.
"""

import os
import logging
from pathlib import Path
from datetime import datetime
from PyQt6 import QtCore, QtWidgets, QtGui
from PyQt6.QtWidgets import QWidget, QFrame, QVBoxLayout, QHBoxLayout, QLabel, QFileIconProvider
from PyQt6.QtCore import Qt

import config
from localization import LocalizationManager
from ui_utils_mgr import apply_secure_blur, load_stylesheet
from shell_video_thumbnail_pyqt6 import get_shell_thumbnail_pixmap, should_use_shell_thumbnail
from drag_label_widget import DragLabel
from rename_dialog import RenameDialog
from action_toolbar import ActionToolBar
from fast_image_viewer import open_image_viewer, SUPPORTED_IMAGE_EXTENSIONS
from pdf_task_mgr import run_pdf_task


# Ancho máximo de la columna central (panel de acciones), en píxeles.
# Este es el valor principal que se puede ajustar para cambiar su anchura.
ACTION_PANEL_MAX_WIDTH = 370


class ActionPanel(QWidget):
    """
    Panel for previewing and applying actions to the current file.
    Panel para previsualizar y aplicar acciones al archivo actual.
    """
    delete_clicked = QtCore.pyqtSignal()
    flat_folder_clicked = QtCore.pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("ActionPanel")
        self.loc = LocalizationManager()
        self.filepath = None
        self._metadata_dialogs = {}
        self.preview_hidden = False
        self._hide_secure = False
        self._preview_generation = 0
        self._preview_loading_suspended = False
        self._build_ui()

    def _build_ui(self):
        self.setMaximumWidth(ACTION_PANEL_MAX_WIDTH)
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 0, 0, 0)
        
        self.action_toolbar = ActionToolBar()
        
        self.action_toolbar.open_clicked.connect(self._open_file)
        self.action_toolbar.delete_clicked.connect(self._show_delete_menu)
        self.action_toolbar.flat_folder_clicked.connect(self.flat_folder_clicked.emit)
        self.action_toolbar.edit_metadata_clicked.connect(self._open_metadata_editor)
        
        top_action_panel_row = QHBoxLayout()
        top_action_panel_row.setSpacing(10)
        top_action_panel_row.setContentsMargins(5, 15, 5, 5) 
        top_action_panel_row.addWidget(self.action_toolbar)
        top_action_panel_row.addStretch()
        
        layout.addLayout(top_action_panel_row)
        
        self.preview_label = QLabel()
        self.preview_label.setFixedHeight(180)
        self.preview_label.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding,
            QtWidgets.QSizePolicy.Policy.Fixed
        )
        self.preview_label.setFrameShape(QtWidgets.QFrame.Shape.Box)
        self.preview_label.setFrameShadow(QtWidgets.QFrame.Shadow.Sunken)
        self.preview_label.setBackgroundRole(QtGui.QPalette.ColorRole.Base)
        self.preview_label.setScaledContents(False)
        self.preview_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.preview_label.mousePressEvent = self._toggle_preview
        layout.addWidget(self.preview_label)
        
        info_container = QFrame()
        info_container.setObjectName("ActionPanelInfoContainer")
        info_container.setMinimumHeight(80)
        info_container.setFrameShape(QtWidgets.QFrame.Shape.Box)
        info_container.setFrameShadow(QtWidgets.QFrame.Shadow.Sunken)
        info_container.setBackgroundRole(QtGui.QPalette.ColorRole.Base)
        info_container.setAutoFillBackground(True)
        info_container.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Preferred,
            QtWidgets.QSizePolicy.Policy.Expanding
        )

        self.lbl_file_info = QLabel("Waiting for files...")
        self.lbl_file_info.setObjectName("ActionPanelFileInfo")
        self.lbl_file_info.setWordWrap(True)
        self.lbl_file_info.setAlignment(QtCore.Qt.AlignmentFlag.AlignTop | QtCore.Qt.AlignmentFlag.AlignLeft)
        self.lbl_file_info.setStyleSheet(load_stylesheet("action_panel_file_info.css"))
        self.lbl_file_info.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Preferred,
            QtWidgets.QSizePolicy.Policy.Expanding
        )

        info_layout = QVBoxLayout(info_container)
        info_layout.setContentsMargins(0, 0, 0, 0)
        info_layout.addWidget(self.lbl_file_info)

        layout.addWidget(info_container)

        # Buttons
        footer = QVBoxLayout()
        footer.setSpacing(6)
        layout.addLayout(footer)

    def retranslate_ui(self):
        self.action_toolbar.retranslate_ui()

    def set_file(self, p: Path, hide_secure: bool):
        self._preview_generation += 1
        self._preview_loading_suspended = False
        self.filepath = p
        self._hide_secure = hide_secure
    
        if p.is_dir():
            self._update_folder_info_label()
            self.load_preview()
            self.action_toolbar.set_file(p)
            self.action_toolbar.action_open.setEnabled(True)
            self.action_toolbar.action_flat_folder.setVisible(True)
            self.action_toolbar.action_delete.setEnabled(False)
            self._update_metadata_button_visibility()
            self._update_native_file_actions()
            return

        self.action_toolbar.action_flat_folder.setVisible(False)
        self.action_toolbar.action_open.setEnabled(True)
        self.action_toolbar.action_delete.setEnabled(True)
        self._update_file_info_label()        
        self.load_preview()
        self.action_toolbar.set_file(p)
        self._update_metadata_button_visibility()
        self._update_native_file_actions()

    def _update_folder_info_label(self):
        if not self.filepath:
            self.lbl_file_info.setText("")
            return

        p = self.filepath

        try:
            created = datetime.fromtimestamp(p.stat().st_ctime)
            created_text = created.strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            created_text = "-"

        try:
            modified = datetime.fromtimestamp(p.stat().st_mtime)
            modified_text = modified.strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            modified_text = "-"

        try:
            item_count = len(list(p.iterdir()))
            count_text = f"{item_count} elementos"
        except Exception:
            count_text = "-"

        self.lbl_file_info.setText(
            "\n".join([
                "Tipo: Carpeta",
                f"Contenido: {count_text}",
                f"Creación: {created_text}",
                f"Modificación: {modified_text}",
            ])
        )

    def _update_file_info_label(self):

        if not self.filepath:
            self.lbl_file_info.setText("")
            return

        p = self.filepath

        folder_name = p.parent.name

        try:
            created = datetime.fromtimestamp(p.stat().st_ctime)
            created_text = created.strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            created_text = "-"

        try:
            modified = datetime.fromtimestamp(p.stat().st_mtime)
            modified_text = modified.strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            modified_text = "-"

        image_exts = {
            ".png", ".jpg", ".jpeg",
            ".webp", ".gif", ".bmp",
            ".tif", ".tiff", ".svg"
        }

        file_type = "Archivo"

        if p.suffix.lower() in image_exts:
            try:
                reader = QtGui.QImageReader(str(p))
                size = reader.size()

                if size.isValid():
                    file_type = (
                        f"Imagen ({size.width()} x {size.height()})"
                    )
                else:
                    file_type = "Imagen"

            except Exception:
                file_type = "Imagen"

        else:
            mime = QtCore.QMimeDatabase().mimeTypeForFile(str(p)).name()

            group = mime.split("/", 1)[0] if "/" in mime else ""

            type_map = {
                "audio": "Audio",
                "video": "Video",
                "image": "Imagen",
                "text": "Texto",
                "application": "Aplicación",
            }

            file_type = type_map.get(group, "Archivo")

        self.lbl_file_info.setText(
            "\n".join([
                f"Tipo: {file_type}",
                f"Carpeta: {folder_name}",
                f"Creación: {created_text}",
                f"Modificación: {modified_text}",
            ])
        )

    def suspend_preview_loading(self, p: Path | None = None):
        """Stops any pending preview result from being applied to the UI."""
        if p is None or p == self.filepath:
            self._preview_generation += 1
            self._preview_loading_suspended = True
            self.preview_label.clear()

    def _preview_request_is_current(self, p: Path, generation: int) -> bool:
        return (
            not self._preview_loading_suspended
            and generation == self._preview_generation
            and self.filepath == p
            and p.exists()
        )

    def load_preview(self):
        if not self.filepath or self._preview_loading_suspended:
            return
        p = self.filepath
        generation = self._preview_generation
        try:
            if not p.exists():
                return

            ext = p.suffix.lower()
            target = self.preview_label.size()

            if should_use_shell_thumbnail(ext):
                shell_pixmap = get_shell_thumbnail_pixmap(str(p), max(target.width(), target.height()))
                if not self._preview_request_is_current(p, generation):
                    return
                if shell_pixmap and not shell_pixmap.isNull():
                    if self._hide_secure:
                        img = apply_secure_blur(shell_pixmap.toImage())
                        shell_pixmap = QtGui.QPixmap.fromImage(img)

                    if not self._preview_request_is_current(p, generation):
                        return
                    self.preview_label.setPixmap(
                        shell_pixmap.scaled(
                            target,
                            Qt.AspectRatioMode.KeepAspectRatio,
                            Qt.TransformationMode.SmoothTransformation,
                        )
                    )
                    return

            if ext in {'.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp'}:
                reader = QtGui.QImageReader(str(p))
                reader.setAutoTransform(True)
                img_size = reader.size()
                if img_size.isValid():
                    reader.setScaledSize(img_size.scaled(target, Qt.AspectRatioMode.KeepAspectRatio))
                img = reader.read()
                if not self._preview_request_is_current(p, generation):
                    return
                if not img.isNull():
                    if self._hide_secure:
                        img = apply_secure_blur(img)
                    if not self._preview_request_is_current(p, generation):
                        return
                    self.preview_label.setPixmap(QtGui.QPixmap.fromImage(img))
                    return

            if not self._preview_request_is_current(p, generation):
                return

            if p.is_dir():
                provider = QFileIconProvider()
                pixmap = provider.icon(QFileIconProvider.IconType.Folder).pixmap(64, 64)
                if self._hide_secure:
                    img = pixmap.toImage()
                    img = apply_secure_blur(img)
                    pixmap = QtGui.QPixmap.fromImage(img)
                if self._preview_request_is_current(p, generation):
                    self.preview_label.setPixmap(pixmap)
                return

            provider = QFileIconProvider()
            pixmap = provider.icon(QtCore.QFileInfo(str(p))).pixmap(64, 64)
            if self._hide_secure:
                img = pixmap.toImage()
                img = apply_secure_blur(img)
                pixmap = QtGui.QPixmap.fromImage(img)
            if self._preview_request_is_current(p, generation):
                self.preview_label.setPixmap(pixmap)
            
        except Exception:
            logging.exception("Error loading preview")

    def _toggle_preview(self, event):
        if not self.filepath: return
        self.preview_hidden = not self.preview_hidden
        if self.preview_hidden:
            self.preview_label.clear()
            self.preview_label.setPixmap(QFileIconProvider().icon(QtCore.QFileInfo(str(self.filepath))).pixmap(32, 32))
        else:
            self.load_preview()

    def _open_file(self):
        if self.filepath:
            os.startfile(str(self.filepath))

    def _is_metadata_editable(self) -> bool:
        return bool(self.filepath) and self.filepath.suffix.lower() in config.METADATA_EDIT_EXTS

    def _update_metadata_button_visibility(self):
        visible = self._is_metadata_editable()
        self.action_toolbar.action_edit_metadata.setVisible(visible)
        self.action_toolbar.action_edit_metadata.setEnabled(visible)

    def _open_metadata_editor(self):
        if not self._is_metadata_editable():
            return

        file_key = str(self.filepath.resolve())

        try:
            dialog = RenameDialog(file_key)
            self._metadata_dialogs[file_key] = dialog
            dialog.destroyed.connect(
                lambda *_args, key=file_key: self._metadata_dialogs.pop(key, None)
            )
            dialog.show()
            dialog.raise_()
            dialog.activateWindow()
        except Exception:
            self._metadata_dialogs.pop(file_key, None)
            logging.exception("Error opening embedded metadata editor")


    def get_new_name(self):
        pass

    def clear(self):
        self._preview_generation += 1
        self._preview_loading_suspended = True
        self.filepath = None
        self.preview_label.clear()
        self.lbl_file_info.setText(self.loc.get("msg_no_file"))
        self.action_toolbar.set_file(None)
        self.action_toolbar.action_flat_folder.setVisible(False)
        self.action_toolbar.action_delete.setEnabled(False)
        self._update_metadata_button_visibility()
        self._update_native_file_actions()

    def _update_native_file_actions(self):
        """Show built-in file actions based on the currently selected file."""
        self.action_toolbar.clear_feature_actions()
        if not self.filepath or not self.filepath.is_file():
            return

        path = self.filepath
        ext = path.suffix.lower()

        if ext in SUPPORTED_IMAGE_EXTENSIONS:
            view_action = self.action_toolbar.add_feature_action("View")
            view_action.setToolTip("Abrir en Fast Image Viewer")
            view_action.triggered.connect(
                lambda checked=False, selected=path:
                    open_image_viewer(selected, self.window())
            )

        def add_menu(label, commands):
            action = self.action_toolbar.add_feature_action(label)
            menu = QtWidgets.QMenu(self.action_toolbar)
            for item_label, task_type, title in commands:
                item_action = menu.addAction(item_label)
                item_action.triggered.connect(
                    lambda checked=False, task=task_type, task_title=title, selected=path:
                        run_pdf_task(self.window(), task, [selected], task_title)
                )
            self.action_toolbar.set_feature_action_menu(action, menu)
            return action

        if ext == ".pdf":
            add_menu("Gestionar PDF", [
                ("Páginas a JPG", "pdf_to_jpeg", "Páginas a JPG"),
                ("Extraer imágenes de PDF", "extract_images", "Extraer imágenes de PDF"),
            ])

        raster_extensions = {
            ".png", ".apng", ".jpg", ".jpeg", ".jpe", ".jfif", ".webp",
            ".bmp", ".dib", ".tif", ".tiff", ".gif", ".ico", ".icns",
            ".cur", ".avif", ".heic", ".heif", ".jp2", ".j2k", ".j2c",
            ".jpc", ".jpf", ".jpx", ".dds", ".pcx", ".msp", ".tga",
            ".ppm", ".pbm", ".pgm", ".pnm", ".psd", ".eps", ".ps",
            ".xbm", ".xpm", ".sgi", ".ras", ".rgb", ".rgba", ".bw",
            ".im", ".fli", ".flc", ".qoi",
        }
        if ext in raster_extensions:
            add_menu("Convertir imagen", [
                ("Imagen a ICO", "images_to_ico", "Imágenes a ICO"),
                ("Imagen a PNG", "images_to_png", "Imágenes a PNG"),
                ("Imagen a JPG", "images_to_jpg", "Imágenes a JPG"),
            ])

        elif ext == ".svg":
            add_menu("Convertir SVG", [
                ("SVG a PNG", "svg_to_png", "SVG a PNG"),
                ("SVG a ICO", "svg_to_ico", "SVG a ICO"),
            ])

        audio_extensions = {
            ".mp3", ".wav", ".wave", ".flac", ".ogg", ".oga", ".opus",
            ".spx", ".m4a", ".m4b", ".m4p", ".aac", ".wma", ".aiff",
            ".aif", ".aifc", ".ape", ".mpc", ".wv", ".tta", ".mka",
            ".3gp", ".amr", ".ac3", ".dts", ".au", ".snd", ".caf",
            ".ra", ".rm", ".voc", ".tak", ".dsf", ".dff",
        }
        if ext in audio_extensions:
            add_menu("Convertir audio", [
                ("Audio a MP3", "audio_to_mp3", "Audio a MP3"),
            ])

        word_extensions = {
            ".doc", ".docx", ".docm", ".dot", ".dotx", ".dotm", ".rtf",
        }
        if ext in word_extensions:
            add_menu("Word a PDF", [
                ("Convertir a PDF", "word_to_pdf", "Word a PDF"),
            ])

    def _show_delete_menu(self):
        if not self.filepath:
            return

        menu = QtWidgets.QMenu(self)

        title_action = QtGui.QAction("¿Eliminar archivo?", self)
        title_action.setEnabled(False)
        menu.addAction(title_action)
        menu.addSeparator()

        act_yes = QtGui.QAction("Sí", self)
        act_yes.triggered.connect(self.delete_clicked.emit)
        menu.addAction(act_yes)

        act_no = QtGui.QAction("No", self)
        menu.addAction(act_no)

        widget = self.action_toolbar.widgetForAction(self.action_toolbar.action_delete)
        if widget:
            menu.exec(widget.mapToGlobal(QtCore.QPoint(0, widget.height())))
        else:
            menu.exec(QtGui.QCursor.pos())

