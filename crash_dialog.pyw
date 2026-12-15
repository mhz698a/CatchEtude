"""
Crash Dialog for CatchEtude.
Shows error details and provides a restart button.
"""

import logging
import sys
import os
import ctypes
import subprocess
from pathlib import Path
from PyQt6 import QtWidgets, QtCore, QtGui
import config
from localization import LocalizationManager
from ui_utils_mgr import load_stylesheet
from appearance_settings import configure_application_appearance

class CrashDialog(QtWidgets.QDialog):
    def __init__(self, traceback_text):
        super().__init__(None, QtCore.Qt.WindowType.WindowStaysOnTopHint | QtCore.Qt.WindowType.Tool)
        self.loc = LocalizationManager()
        self.traceback_text = traceback_text
        self._build_ui()
        
    def _build_ui(self):
        self.setWindowTitle(self.loc.get("crash_title"))
        self.setWindowIcon(QtGui.QIcon(config.ICON_PATH))
        self.setFixedSize(600, 450)
        
        layout = QtWidgets.QVBoxLayout(self)
        
        # Icon and Message
        header_layout = QtWidgets.QHBoxLayout()
        icon_label = QtWidgets.QLabel()
        error_icon = self.style().standardIcon(QtWidgets.QStyle.StandardPixmap.SP_MessageBoxCritical)
        icon_label.setPixmap(error_icon.pixmap(48, 48))
        header_layout.addWidget(icon_label)
        
        msg_label = QtWidgets.QLabel(self.loc.get("crash_msg"))
        msg_label.setProperty("themeRole", "danger")
        msg_label.setStyleSheet(load_stylesheet("crash_dialog_msg.css"))
        msg_label.setWordWrap(True)
        header_layout.addWidget(msg_label, 1)
        layout.addLayout(header_layout)
        
        # Traceback area
        layout.addWidget(QtWidgets.QLabel(self.loc.get("lbl_traceback")))
        self.txt_traceback = QtWidgets.QPlainTextEdit()
        self.txt_traceback.setReadOnly(True)
        self.txt_traceback.setPlainText(self.traceback_text)
        self.txt_traceback.setStyleSheet(load_stylesheet("crash_dialog_traceback.css"))
        layout.addWidget(self.txt_traceback)
        
        # Buttons
        btn_layout = QtWidgets.QHBoxLayout()
        btn_layout.addStretch()
        
        self.btn_restart = QtWidgets.QPushButton(self.loc.get("btn_restart_service"))
        self.btn_restart.setIcon(self.style().standardIcon(QtWidgets.QStyle.StandardPixmap.SP_BrowserReload))
        self.btn_restart.setFixedHeight(35)
        self.btn_restart.setFixedWidth(150)
        self.btn_restart.clicked.connect(self._on_restart)
        btn_layout.addWidget(self.btn_restart)
        
        self.btn_close = QtWidgets.QPushButton(self.loc.get("tray_exit"))
        self.btn_close.setFixedHeight(35)
        self.btn_close.clicked.connect(self.close)
        btn_layout.addWidget(self.btn_close)
        
        layout.addLayout(btn_layout)

    def _on_restart(self):
        main_script = str(Path(__file__).resolve().parent / "catchetude.pyw")
        try:
            python_exe = sys.executable
            if python_exe.lower().endswith("python.exe"):
                candidate = Path(python_exe).with_name("pythonw.exe")
                if candidate.exists():
                    python_exe = str(candidate)

            subprocess.Popen(
                [python_exe, main_script],
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "Error", f"Could not restart: {e}")
        self.accept()

def main():
    # Set AppUserModelID
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(config.MYAPPID)
    except OSError as e:
        logging.debug(f"Failed to set AppUserModelID (Windows integration): {e}")
    except Exception as e:
        logging.debug(f"Unexpected error setting AppUserModelID: {e}")

    app = QtWidgets.QApplication(sys.argv)
    configure_application_appearance(app, config.CONFIG_PATH)
    
    traceback_text = "No traceback available."
    if config.CRASH_REPORT_PATH.exists():
        try:
            traceback_text = config.CRASH_REPORT_PATH.read_text(encoding='utf-8')
        except FileNotFoundError:
            logging.warning(f"Crash report file disappeared: {config.CRASH_REPORT_PATH}")
        except UnicodeDecodeError as e:
            logging.warning(f"Crash report has encoding issues: {e}, showing raw")
            traceback_text = config.CRASH_REPORT_PATH.read_text(encoding='utf-8', errors='replace')
        except Exception as e:
            logging.error(f"Failed to read crash report: {e}")
            
    dialog = CrashDialog(traceback_text)
    dialog.exec()

if __name__ == "__main__":
    main()
