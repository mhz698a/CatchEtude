"""Standalone gallery-dl batch downloader for CatchEtude."""

from __future__ import annotations

import ctypes
import json
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlparse

from PyQt6 import QtWidgets
from PyQt6.QtGui import QFont, QIcon

import config
from appearance_settings import configure_application_appearance
from localization import LocalizationManager


APP_DIR = Path(__file__).resolve().parent
ICON_PATH = APP_DIR / "assets" / "command_line.ico"
APP_USER_MODEL_ID = "etudetools.catch_etude.batch_image_downloader.1.0"


def parse_batch_urls(value: str) -> list[str]:
    """Return non-empty HTTP(S) URLs and reject malformed lines."""
    urls: list[str] = []
    invalid_lines: list[int] = []

    for line_number, raw_line in enumerate(str(value or "").splitlines(), start=1):
        url = raw_line.strip()
        if not url:
            continue

        try:
            parsed = urlparse(url)
        except ValueError:
            invalid_lines.append(line_number)
            continue
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
            invalid_lines.append(line_number)
            continue
        urls.append(url)

    if not urls and not invalid_lines:
        raise ValueError("empty")
    if invalid_lines:
        rendered = ", ".join(str(number) for number in invalid_lines[:8])
        if len(invalid_lines) > 8:
            rendered += ", …"
        raise ValueError(f"invalid:{rendered}")
    return urls


def split_extra_arguments(value: str) -> list[str]:
    """Split additional gallery-dl arguments while honoring quoted values."""
    try:
        return shlex.split(str(value or ""), posix=True)
    except ValueError as exc:
        raise ValueError(str(exc)) from exc


def build_gallery_dl_arguments(
    urls_file: str | Path,
    destination: str | Path,
    *,
    range_value: str = "",
    username: str = "",
    password: str = "",
    browser: str = "",
    write_metadata: bool = True,
    write_tags: bool = False,
    unzip: bool = False,
    sleep_seconds: float = 3.0,
    extra_arguments: str = "",
) -> list[str]:
    """Build gallery-dl argv without passing user input through a shell."""
    command = ["gallery-dl", "-i", str(urls_file)]

    destination_value = str(destination or "").strip()
    if destination_value:
        command.extend(["-d", str(Path(destination_value).expanduser())])

    range_text = str(range_value or "").strip()
    if range_text:
        command.extend(["--range", range_text])

    username_text = str(username or "").strip()
    password_text = str(password or "")
    if username_text:
        command.extend(["-u", username_text])
    if password_text:
        command.extend(["-p", password_text])

    browser_value = str(browser or "").strip()
    if browser_value:
        command.extend(["--cookies-from-browser", browser_value])

    if write_metadata:
        command.append("--write-metadata")
    if write_tags:
        command.append("--write-tags")
    if unzip:
        command.append("--unzip")

    command.extend(["--sleep", f"{float(sleep_seconds):g}"])
    command.extend(split_extra_arguments(extra_arguments))
    return command


def mask_sensitive_arguments(arguments: list[str]) -> list[str]:
    """Mask the gallery-dl password in previews and console command summaries."""
    masked = list(arguments)
    for index, argument in enumerate(masked[:-1]):
        if argument == "-p":
            masked[index + 1] = "********"
    return masked


def format_command(arguments: list[str]) -> str:
    """Render a Windows command line suitable for display and copying."""
    return subprocess.list2cmdline(mask_sensitive_arguments(arguments))


def build_runner_source(arguments: list[str], display_command: str) -> str:
    """Create a temporary runner that streams gallery-dl output to a new CMD."""
    encoded_arguments = json.dumps(arguments, ensure_ascii=True)
    encoded_display = json.dumps(display_command, ensure_ascii=True)
    return f'''"""Temporary console runner for a CatchEtude gallery-dl batch."""

import json
import shutil
import subprocess
from pathlib import Path

COMMAND = json.loads({encoded_arguments!r})
DISPLAY_COMMAND = json.loads({encoded_display!r})
TEMP_DIRECTORY = Path(__file__).resolve().parent


def main():
    exit_code = 1
    print("=" * 72)
    print("CatchEtude — Download Batch Images")
    print("Command: " + DISPLAY_COMMAND)
    print("=" * 72)
    try:
        result = subprocess.run(COMMAND, check=False)
        exit_code = int(result.returncode)
        print()
        print("gallery-dl finished with exit code: " + str(exit_code))
    except KeyboardInterrupt:
        exit_code = 130
        print("\\nDownload interrupted by the user.")
    except FileNotFoundError:
        exit_code = 127
        print("\\nCould not find gallery-dl. Install it or add it to PATH.")
    except Exception as exc:
        exit_code = 1
        print("\\nCould not execute gallery-dl: " + str(exc))

    try:
        input("\\nPress Enter to close this download session...")
    except (EOFError, KeyboardInterrupt):
        pass
    finally:
        shutil.rmtree(TEMP_DIRECTORY, ignore_errors=True)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
'''


def resolve_console_python() -> str:
    """Use python.exe instead of pythonw.exe so the child can write to CMD."""
    executable = Path(sys.executable)
    if executable.name.lower() == "pythonw.exe":
        candidate = executable.with_name("python.exe")
        if candidate.is_file():
            return str(candidate)
    return str(executable)


class BatchImageDownloaderDialog(QtWidgets.QDialog):
    def __init__(self, base_folder: str | Path | None = None, parent=None):
        super().__init__(parent)
        self.loc = LocalizationManager()
        self.base_folder = Path(base_folder or config.DOWNLOADS).expanduser()
        self._processes = []

        self.setWindowTitle(self.loc.get("batch_image_title"))
        self.resize(790, 760)
        self.setMinimumSize(700, 650)
        if ICON_PATH.is_file():
            self.setWindowIcon(QIcon(str(ICON_PATH)))

        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        root.addWidget(QtWidgets.QLabel(
            self.loc.get("batch_image_urls_label")
        ))
        self.urls_edit = QtWidgets.QPlainTextEdit()
        self.urls_edit.setPlaceholderText(
            self.loc.get("batch_image_urls_placeholder")
        )
        self.urls_edit.setMinimumHeight(130)
        root.addWidget(self.urls_edit)

        options_group = QtWidgets.QGroupBox(
            self.loc.get("batch_image_options")
        )
        form = QtWidgets.QFormLayout(options_group)
        form.setSpacing(8)

        destination_row = QtWidgets.QHBoxLayout()
        self.destination_edit = QtWidgets.QLineEdit(str(self.base_folder))
        self.destination_button = QtWidgets.QPushButton(
            self.loc.get("batch_image_browse")
        )
        self.destination_button.clicked.connect(self.browse_destination)
        destination_row.addWidget(self.destination_edit, 1)
        destination_row.addWidget(self.destination_button)
        form.addRow(
            self.loc.get("batch_image_destination_label"),
            destination_row,
        )

        self.range_edit = QtWidgets.QLineEdit()
        self.range_edit.setPlaceholderText(
            self.loc.get("batch_image_range_placeholder")
        )
        form.addRow(self.loc.get("batch_image_range_label"), self.range_edit)

        credentials_row = QtWidgets.QHBoxLayout()
        self.username_edit = QtWidgets.QLineEdit()
        self.username_edit.setPlaceholderText(
            self.loc.get("batch_image_username_placeholder")
        )
        self.password_edit = QtWidgets.QLineEdit()
        self.password_edit.setPlaceholderText(
            self.loc.get("batch_image_password_placeholder")
        )
        self.password_edit.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        credentials_row.addWidget(self.username_edit)
        credentials_row.addWidget(self.password_edit)
        form.addRow(
            self.loc.get("batch_image_credentials_label"),
            credentials_row,
        )

        self.browser_combo = QtWidgets.QComboBox()
        self.browser_combo.addItem(
            self.loc.get("batch_image_browser_none"), ""
        )
        for browser in ("chrome", "firefox", "edge", "opera", "brave", "vivaldi"):
            self.browser_combo.addItem(browser, browser)
        form.addRow(
            self.loc.get("batch_image_browser_label"),
            self.browser_combo,
        )

        self.metadata_checkbox = QtWidgets.QCheckBox(
            self.loc.get("batch_image_metadata")
        )
        self.metadata_checkbox.setChecked(True)
        form.addRow(self.metadata_checkbox)

        self.tags_checkbox = QtWidgets.QCheckBox(
            self.loc.get("batch_image_tags")
        )
        form.addRow(self.tags_checkbox)

        self.unzip_checkbox = QtWidgets.QCheckBox(
            self.loc.get("batch_image_unzip")
        )
        form.addRow(self.unzip_checkbox)

        self.sleep_spin = QtWidgets.QDoubleSpinBox()
        self.sleep_spin.setRange(0.0, 600.0)
        self.sleep_spin.setDecimals(2)
        self.sleep_spin.setSingleStep(0.5)
        self.sleep_spin.setValue(3.0)
        form.addRow(
            self.loc.get("batch_image_sleep_label"),
            self.sleep_spin,
        )

        self.extra_edit = QtWidgets.QLineEdit()
        self.extra_edit.setPlaceholderText(
            self.loc.get("batch_image_extra_placeholder")
        )
        form.addRow(self.loc.get("batch_image_extra_label"), self.extra_edit)
        root.addWidget(options_group)

        root.addWidget(QtWidgets.QLabel(
            self.loc.get("batch_image_command_label")
        ))
        self.command_output = QtWidgets.QPlainTextEdit()
        self.command_output.setReadOnly(True)
        self.command_output.setMaximumHeight(76)
        self.command_output.setFont(QFont("Consolas", 9))
        root.addWidget(self.command_output)

        self.status_label = QtWidgets.QLabel()
        root.addWidget(self.status_label)

        buttons = QtWidgets.QHBoxLayout()
        self.copy_button = QtWidgets.QPushButton(
            self.loc.get("batch_image_copy")
        )
        self.copy_button.clicked.connect(self.copy_command)
        buttons.addWidget(self.copy_button)
        buttons.addStretch(1)

        self.start_button = QtWidgets.QPushButton(
            self.loc.get("batch_image_start")
        )
        self.start_button.setDefault(True)
        self.start_button.clicked.connect(self.start_download)
        buttons.addWidget(self.start_button)
        root.addLayout(buttons)

        self.destination_edit.textChanged.connect(self.update_command_preview)
        self.range_edit.textChanged.connect(self.update_command_preview)
        self.username_edit.textChanged.connect(self.update_command_preview)
        self.password_edit.textChanged.connect(self.update_command_preview)
        self.browser_combo.currentIndexChanged.connect(
            self.update_command_preview
        )
        self.metadata_checkbox.stateChanged.connect(
            self.update_command_preview
        )
        self.tags_checkbox.stateChanged.connect(self.update_command_preview)
        self.unzip_checkbox.stateChanged.connect(self.update_command_preview)
        self.sleep_spin.valueChanged.connect(self.update_command_preview)
        self.extra_edit.textChanged.connect(self.update_command_preview)

        self.update_command_preview()

    def build_arguments(self, urls_file: str | Path) -> list[str]:
        return build_gallery_dl_arguments(
            urls_file,
            self.destination_edit.text(),
            range_value=self.range_edit.text(),
            username=self.username_edit.text(),
            password=self.password_edit.text(),
            browser=self.browser_combo.currentData() or "",
            write_metadata=self.metadata_checkbox.isChecked(),
            write_tags=self.tags_checkbox.isChecked(),
            unzip=self.unzip_checkbox.isChecked(),
            sleep_seconds=self.sleep_spin.value(),
            extra_arguments=self.extra_edit.text(),
        )

    def update_command_preview(self, *_args) -> None:
        try:
            arguments = self.build_arguments("urls.txt")
        except ValueError as exc:
            self.command_output.setPlainText(str(exc))
            self.start_button.setEnabled(False)
            return

        self.command_output.setPlainText(format_command(arguments))
        self.start_button.setEnabled(True)

    def browse_destination(self) -> None:
        selected = QtWidgets.QFileDialog.getExistingDirectory(
            self,
            self.loc.get("batch_image_browse"),
            self.destination_edit.text(),
        )
        if selected:
            self.destination_edit.setText(selected)

    def copy_command(self) -> None:
        QtWidgets.QApplication.clipboard().setText(
            self.command_output.toPlainText()
        )
        self.status_label.setText(self.loc.get("batch_image_copy_done"))

    def start_download(self) -> None:
        try:
            urls = parse_batch_urls(self.urls_edit.toPlainText())
        except ValueError as exc:
            message = str(exc)
            if message == "empty":
                detail = self.loc.get("batch_image_no_urls")
            else:
                detail = self.loc.get("batch_image_invalid_urls").format(
                    lines=message.partition(":")[2]
                )
            QtWidgets.QMessageBox.warning(
                self,
                self.loc.get("batch_image_title"),
                detail,
            )
            return

        destination_text = self.destination_edit.text().strip()
        if not destination_text:
            QtWidgets.QMessageBox.warning(
                self,
                self.loc.get("batch_image_title"),
                self.loc.get("batch_image_invalid_destination"),
            )
            return

        temp_directory = None
        try:
            destination = Path(destination_text).expanduser()
            destination.mkdir(parents=True, exist_ok=True)
            if not destination.is_dir():
                raise NotADirectoryError(str(destination))

            temp_directory = Path(
                tempfile.mkdtemp(prefix="catchetude-gallery-dl-")
            )
            urls_file = temp_directory / "urls.txt"
            urls_file.write_text(
                "\n".join(urls) + "\n",
                encoding="utf-8",
            )

            arguments = self.build_arguments(urls_file)
            display_command = format_command(arguments)
            runner_path = temp_directory / "run_gallery_dl.py"
            runner_path.write_text(
                build_runner_source(arguments, display_command),
                encoding="utf-8",
            )

            python_executable = resolve_console_python()
            runner_command = subprocess.list2cmdline(
                [python_executable, str(runner_path)]
            )
            creation_flags = getattr(
                subprocess, "CREATE_NEW_CONSOLE", 0x00000010
            )
            process = subprocess.Popen(
                f'cmd.exe /s /k "{runner_command}"',
                creationflags=creation_flags,
                cwd=str(APP_DIR),
            )
        except Exception as exc:
            if temp_directory is not None:
                shutil.rmtree(temp_directory, ignore_errors=True)
            QtWidgets.QMessageBox.critical(
                self,
                self.loc.get("batch_image_title"),
                self.loc.get("batch_image_launch_error").format(error=exc),
            )
            return

        self._processes.append(process)
        self.status_label.setText(
            self.loc.get("batch_image_started").format(count=len(urls))
        )


def main() -> int:
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            APP_USER_MODEL_ID
        )
    except Exception:
        pass

    application = QtWidgets.QApplication(sys.argv)
    configure_application_appearance(application, config.CONFIG_PATH)
    if ICON_PATH.is_file():
        application.setWindowIcon(QIcon(str(ICON_PATH)))

    base_folder = (
        Path(sys.argv[1]).expanduser()
        if len(sys.argv) > 1
        else Path(config.DOWNLOADS)
    )
    dialog = BatchImageDownloaderDialog(base_folder)
    dialog.show()
    return application.exec()


if __name__ == "__main__":
    raise SystemExit(main())
