import json
import logging
import sys
import ctypes
from PyQt6.QtWidgets import (
    QApplication, QDialog, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QFormLayout, QScrollArea, QWidget,
    QGroupBox, QCheckBox, QTimeEdit, QMessageBox
)
from PyQt6.QtGui import QIcon
from PyQt6.QtCore import Qt, QTime
import config
from localization import LocalizationManager

class SettingsDialog(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"Ajustes - {config.APP_NAME}")
        self.setWindowIcon(QIcon(config.ICON_PATH))
        self.setMinimumWidth(800)
        
        self.settings = config.load_settings()
        self.app_config = self._load_app_config()
        self.loc = LocalizationManager()
        self.inputs = {}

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
        
        for key in config.DEFAULT_SETTINGS.keys():
            value = self.settings.get(key, config.DEFAULT_SETTINGS[key])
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

        schedule_group = QGroupBox(self.loc.get("settings_schedule_group"))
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
        schedule_layout.addRow(
            QLabel(self.loc.get("settings_schedule_time")),
            self.schedule_pendings_time,
        )
        layout.addWidget(schedule_group)

        buttons_layout = QHBoxLayout()
        btn_save = QPushButton("Guardar")
        btn_save.clicked.connect(self.save)
        btn_discard = QPushButton("Descartar")
        btn_discard.clicked.connect(self.reject)
        
        buttons_layout.addStretch()
        buttons_layout.addWidget(btn_save)
        buttons_layout.addWidget(btn_discard)
        layout.addLayout(buttons_layout)
        
    def save(self):
        new_settings = {}
        for key, line_edit in self.inputs.items():
            value = line_edit.text()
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
            config.CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
            with config.CONFIG_PATH.open("w", encoding="utf-8") as stream:
                json.dump(app_config, stream, indent=4, ensure_ascii=False)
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
    app.setWindowIcon(QIcon(config.ICON_PATH))
    dialog = SettingsDialog()
    dialog.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
