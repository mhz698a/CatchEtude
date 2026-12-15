import json
import logging
import sys
import ctypes
from PyQt6.QtWidgets import (
    QApplication, QDialog, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QFormLayout, QScrollArea, QWidget,
    QGroupBox, QCheckBox, QTimeEdit, QMessageBox, QComboBox
)
from PyQt6.QtGui import QIcon
from PyQt6.QtCore import Qt, QTime
import config
from localization import LocalizationManager
from theme_manager import ThemeManager, AppearanceMode, contrasting_text_color
from windows_appearance import WindowsAppearanceController
from appearance_settings import (
    load_appearance_preferences,
    normalize_appearance_preferences,
)

class SettingsDialog(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"Ajustes - {config.APP_NAME}")
        self.setWindowIcon(QIcon(config.ICON_PATH))
        self.setMinimumWidth(800)
        
        self.settings = config.load_settings()
        self.app_config = self._load_app_config()
        self.appearance_preferences = normalize_appearance_preferences(self.app_config)
        self._custom_appearance_color = self.appearance_preferences.custom_color
        self._last_appearance_mode = self.appearance_preferences.mode
        self.loc = LocalizationManager()
        self.inputs = {}
        self.language_combo = None
        self._language_label = None

        self.init_ui()
        
    def _load_app_config(self):
        try:
            if config.CONFIG_PATH.exists():
                with config.CONFIG_PATH.open("r", encoding="utf-8") as stream:
                    data = json.load(stream)
                    return data if isinstance(data, dict) else {}
        except Exception:
            logging.exception("Failed to load CatchEtude app config for SettingsDialog")
        return {}

    def init_ui(self):
        layout = QVBoxLayout(self)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll_content = QWidget()
        form_layout = QFormLayout(scroll_content)

        self._language_label = QLabel(self.loc.get("settings_language"))
        self.language_combo = QComboBox()
        self.language_combo.addItem("Español", "es")
        self.language_combo.addItem("English", "en")
        current_index = self.language_combo.findData(self.loc.current_lang())
        self.language_combo.setCurrentIndex(max(0, current_index))
        form_layout.addRow(self._language_label, self.language_combo)

        for key in config.DEFAULT_SETTINGS.keys():
            value = self.settings.get(key, config.DEFAULT_SETTINGS[key])
            if key == "CLASSIFICATION_ICON_SHADOW":
                shadow_checkbox = QCheckBox(
                    "Sombra y desenfoque de iconos de clasificación"
                )
                shadow_checkbox.setChecked(bool(value))
                form_layout.addRow(shadow_checkbox)
                self.inputs[key] = shadow_checkbox
                continue

            if key == "AUTO_RESTART_ON_ERROR":
                auto_restart_checkbox = QCheckBox(
                    self.loc.get("settings_auto_restart_on_error")
                )
                auto_restart_checkbox.setChecked(bool(value))
                form_layout.addRow(auto_restart_checkbox)
                self.auto_restart_on_error_checkbox = auto_restart_checkbox
                self.inputs[key] = auto_restart_checkbox
                continue

            line_edit = QLineEdit(str(value))
            label_text = key
            if key == "AUTOFLAT_FOLDERS":
                label_text = "Autoflat folders with this words"
                line_edit.setPlaceholderText("example_folder/other_folder")
            elif key == "GALLERYANUARY_PATH":
                label_text = "Open with GalleryAnuary"
                line_edit.setPlaceholderText("Path to GalleryAnuary executable or main script")
            form_layout.addRow(QLabel(label_text), line_edit)
            self.inputs[key] = line_edit
            
        scroll.setWidget(scroll_content)
        layout.addWidget(scroll)

        self.appearance_group = QGroupBox("Apariencia")
        appearance_layout = QFormLayout(self.appearance_group)

        self.appearance_mode_combo = QComboBox()
        self.appearance_mode_combo.addItem("Oscuro (Dark)", AppearanceMode.DARK.value)
        self.appearance_mode_combo.addItem("Blanco (White)", AppearanceMode.WHITE.value)
        self.appearance_mode_combo.addItem(
            "Por defecto del sistema", AppearanceMode.SYSTEM.value
        )
        self.appearance_mode_combo.addItem(
            "Color de énfasis de Windows (Automático)",
            AppearanceMode.WINDOWS_ACCENT.value,
        )
        self.appearance_mode_combo.addItem(
            "Color personalizado", AppearanceMode.CUSTOM_COLOR.value
        )
        selected_appearance_index = self.appearance_mode_combo.findData(
            self.appearance_preferences.mode
        )
        self.appearance_mode_combo.setCurrentIndex(
            max(0, selected_appearance_index)
        )
        appearance_layout.addRow(
            QLabel("Modalidad de apariencia"),
            self.appearance_mode_combo,
        )

        custom_color_row = QWidget()
        custom_color_layout = QHBoxLayout(custom_color_row)
        custom_color_layout.setContentsMargins(0, 0, 0, 0)
        self.custom_color_button = QPushButton("Elegir color...")
        self.custom_color_preview = QLabel()
        self.custom_color_preview.setMinimumWidth(100)
        self.custom_color_preview.setMinimumHeight(26)
        self.custom_color_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        custom_color_layout.addWidget(self.custom_color_button)
        custom_color_layout.addWidget(self.custom_color_preview)
        custom_color_layout.addStretch()
        appearance_layout.addRow(QLabel("Color personalizado"), custom_color_row)
        layout.addWidget(self.appearance_group)

        self._update_custom_color_preview()
        self.appearance_mode_combo.currentIndexChanged.connect(
            self._on_appearance_mode_changed
        )
        self.custom_color_button.clicked.connect(
            self._choose_custom_appearance_color
        )

        self.confirm_undo_group = QGroupBox(self.loc.get("settings_undo_group"))
        confirm_undo_layout = QVBoxLayout(self.confirm_undo_group)
        self.confirm_undo_checkbox = QCheckBox(
            self.loc.get("settings_confirm_undo")
        )
        self.confirm_undo_checkbox.setChecked(
            bool(self.app_config.get("confirm_undo", True))
        )
        confirm_undo_layout.addWidget(self.confirm_undo_checkbox)
        layout.addWidget(self.confirm_undo_group)

        schedule_group = QGroupBox(self.loc.get("settings_schedule_group"))
        self.schedule_group = schedule_group
        schedule_layout = QFormLayout(schedule_group)

        self.schedule_pendings_checkbox = QCheckBox(
            self.loc.get("settings_schedule_enabled")
        )
        self.schedule_pendings_checkbox.setChecked(
            bool(self.app_config.get("auto_run_pendings", False))
        )

        self.schedule_pendings_time = QTimeEdit()
        self.schedule_pendings_time.setDisplayFormat("HH:mm")
        schedule_time = QTime.fromString(
            self.app_config.get("auto_run_pendings_time", "20:15"), "HH:mm"
        )
        self.schedule_pendings_time.setTime(
            schedule_time if schedule_time.isValid() else QTime(20, 15)
        )
        self.schedule_pendings_time.setEnabled(
            self.schedule_pendings_checkbox.isChecked()
        )
        self.schedule_pendings_checkbox.toggled.connect(
            self.schedule_pendings_time.setEnabled
        )

        schedule_layout.addRow(self.schedule_pendings_checkbox)
        self.schedule_time_label = QLabel(self.loc.get("settings_schedule_time"))
        schedule_layout.addRow(
            self.schedule_time_label,
            self.schedule_pendings_time,
        )
        layout.addWidget(schedule_group)

        buttons_layout = QHBoxLayout()
        self.btn_save = QPushButton(self.loc.get("settings_save_button"))
        self.btn_save.clicked.connect(self.save)
        self.btn_discard = QPushButton(self.loc.get("settings_discard_button"))
        self.btn_discard.clicked.connect(self.reject)

        buttons_layout.addStretch()
        buttons_layout.addWidget(self.btn_save)
        buttons_layout.addWidget(self.btn_discard)
        layout.addLayout(buttons_layout)

        self.language_combo.currentIndexChanged.connect(
            self._on_language_preview_changed
        )
        self._retranslate_ui()
        
    def _update_custom_color_preview(self) -> None:
        color = self._custom_appearance_color
        if not color:
            self.custom_color_preview.setText("Sin seleccionar")
            self.custom_color_preview.setStyleSheet(
                "background-color: transparent; border: 1px solid palette(mid);"
            )
            return

        foreground = contrasting_text_color(color)
        self.custom_color_preview.setText(color)
        self.custom_color_preview.setStyleSheet(
            f"background-color: {color}; color: {foreground}; "
            "border: 1px solid palette(mid); padding: 2px 8px;"
        )

    def _restore_appearance_mode_combo(self) -> None:
        self.appearance_mode_combo.blockSignals(True)
        index = self.appearance_mode_combo.findData(self._last_appearance_mode)
        self.appearance_mode_combo.setCurrentIndex(max(0, index))
        self.appearance_mode_combo.blockSignals(False)

    def _on_appearance_mode_changed(self, _index: int) -> None:
        mode = str(self.appearance_mode_combo.currentData() or AppearanceMode.DARK.value)
        application = QApplication.instance()
        controller = getattr(application, "windows_appearance", None)
        if controller is None:
            return

        try:
            if mode == AppearanceMode.CUSTOM_COLOR.value:
                if not self._custom_appearance_color:
                    selected = controller.choose_custom_color(self)
                    if selected is None:
                        self._restore_appearance_mode_combo()
                        return
                    self._custom_appearance_color = selected
                    self._update_custom_color_preview()
                else:
                    controller.set_mode(AppearanceMode.CUSTOM_COLOR)
            else:
                controller.set_mode(mode)

            self._last_appearance_mode = mode
        except (TypeError, ValueError, NotImplementedError):
            logging.exception("Could not apply selected appearance mode")
            self._restore_appearance_mode_combo()

    def _choose_custom_appearance_color(self) -> None:
        application = QApplication.instance()
        controller = getattr(application, "windows_appearance", None)
        if controller is None:
            return

        selected = controller.choose_custom_color(self)
        if selected is None:
            return

        self._custom_appearance_color = selected
        self._last_appearance_mode = AppearanceMode.CUSTOM_COLOR.value
        self.appearance_mode_combo.blockSignals(True)
        self.appearance_mode_combo.setCurrentIndex(
            self.appearance_mode_combo.findData(AppearanceMode.CUSTOM_COLOR.value)
        )
        self.appearance_mode_combo.blockSignals(False)
        self._update_custom_color_preview()

    def _on_language_preview_changed(self, _index: int) -> None:
        language = self.language_combo.currentData()
        self.loc.set_lang(str(language or "es"), persist=False)
        self._retranslate_ui()

    def _retranslate_ui(self) -> None:
        self.setWindowTitle(self.loc.get("settings_title"))
        self._language_label.setText(self.loc.get("settings_language"))
        self.confirm_undo_group.setTitle(self.loc.get("settings_undo_group"))
        self.confirm_undo_checkbox.setText(self.loc.get("settings_confirm_undo"))
        self.auto_restart_on_error_checkbox.setText(
            self.loc.get("settings_auto_restart_on_error")
        )
        self.schedule_group.setTitle(self.loc.get("settings_schedule_group"))
        self.schedule_pendings_checkbox.setText(
            self.loc.get("settings_schedule_enabled")
        )
        self.schedule_time_label.setText(self.loc.get("settings_schedule_time"))
        self.btn_save.setText(self.loc.get("settings_save_button"))
        self.btn_discard.setText(self.loc.get("settings_discard_button"))

    def save(self):
        new_settings = {}
        for key, control in self.inputs.items():
            if isinstance(control, QCheckBox):
                value = control.isChecked()
            else:
                value = control.text()
                # bool is a subclass of int, so preserve boolean settings first.
                default_value = config.DEFAULT_SETTINGS[key]
                if isinstance(default_value, bool):
                    value = value.strip().lower() == "true"
                elif isinstance(default_value, int):
                    try:
                        value = int(value)
                    except ValueError:
                        logging.debug("Int Value is not int value")
            new_settings[key] = value

        try:
            config.save_settings(new_settings)

            app_config = self._load_app_config()
            app_config["auto_run_pendings"] = (
                self.schedule_pendings_checkbox.isChecked()
            )
            app_config["auto_run_pendings_time"] = (
                self.schedule_pendings_time.time().toString("HH:mm")
            )
            app_config["confirm_undo"] = (
                self.confirm_undo_checkbox.isChecked()
            )
            selected_appearance_mode = str(
                self.appearance_mode_combo.currentData() or AppearanceMode.DARK.value
            )
            app_config["appearance_mode"] = selected_appearance_mode
            if self._custom_appearance_color:
                app_config["custom_accent_color"] = self._custom_appearance_color
            application = QApplication.instance()
            theme_manager = getattr(application, "theme_manager", None)
            if theme_manager is not None:
                app_config["custom_base_mode"] = theme_manager.mode.value

            config.CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
            with config.CONFIG_PATH.open("w", encoding="utf-8") as stream:
                json.dump(app_config, stream, indent=4, ensure_ascii=False)

            selected_language = str(self.language_combo.currentData() or "es")
            if not self.loc.set_lang(selected_language, persist=True):
                raise ValueError("Unsupported language selection")
        except Exception:
            logging.exception("Failed to save CatchEtude settings")
            QMessageBox.critical(
                self,
                self.loc.get("settings_save_error_title"),
                self.loc.get("settings_save_error"),
            )
            return

        self.accept()

def main():
    try:
        # Use the same MYAPPID to group with the main application and share the icon
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(config.MYAPPID)
    except OSError as e:
        logging.debug(f"Failed to set AppUserModelID (Windows integration): {e}")
    except Exception as e:
        logging.debug(f"Unexpected error setting AppUserModelID: {e}")
    
    app = QApplication(sys.argv)
    preferences = load_appearance_preferences(config.CONFIG_PATH)
    app.setStyle("Fusion")
    initial_base = (
        preferences.base_mode
        if preferences.mode == AppearanceMode.CUSTOM_COLOR.value
        else AppearanceMode.DARK.value
    )
    theme_manager = ThemeManager(initial_base)
    theme_manager.apply_to(app)
    app.theme_manager = theme_manager
    app.windows_appearance = WindowsAppearanceController(
        app,
        theme_manager,
        initial_mode=preferences.mode,
        initial_custom_color=preferences.custom_color,
    )
    app.setWindowIcon(QIcon(config.ICON_PATH))
    dialog = SettingsDialog()
    dialog.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
