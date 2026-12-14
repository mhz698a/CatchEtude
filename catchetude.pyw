"""
CatchEtude - Main application entry point.
CatchEtude - Punto de entrada principal de la aplicación.

Initializes the application, services, and the main UI window.
Inicializa la aplicación, los servicios y la ventana principal de la interfaz.
"""
import sys
import faulthandler
import logging
from pathlib import Path

from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QIcon

from utils import run_in_threadpool
from state_manager import StateManager
from watcher_mgr import WatcherThread
from app_signals_mgr import AppSignals
from log_mgr import setup_logging, consume_previous_crash_report
from service_mgr import (
    ensure_single_instance, add_to_startup, crash_handler, start_watchdog,
    stop_parallel_services
)
import config
from main_window_mgr import MainWindow
from theme_manager import ThemeManager, AppearanceMode
from windows_appearance import WindowsAppearanceController
from appearance_settings import load_appearance_preferences
from PyQt6 import QtCore
from PyQt6.QtCore import qInstallMessageHandler

DEBUGER = False

def qt_handler(mode, context, message):
    logging.error("QT: %s", message)

if DEBUGER:
    faulthandler.enable(all_threads=True)

    if hasattr(sys, "stderr"):
        faulthandler.dump_traceback_later(10, repeat=True)

    qInstallMessageHandler(qt_handler)

def main():
    # Set exception hook for crash reporting
    sys.excepthook = crash_handler

    # Initialize Application
    app = QApplication(sys.argv)
    # Fusion uses Qt's own palette-driven rendering rather than Windows'
    # light/dark colors. The application always starts with CatchEtude Dark.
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
    app.setQuitOnLastWindowClosed(False)

    try:
        stop_parallel_services(timeout=10.0)
    except TimeoutError:
        logging.warning("Previous services cleanup timed out, proceeding anyway")
    except Exception as e:
        logging.warning(f"Previous services cleanup failed ({type(e).__name__}): {e}, proceeding with startup")

    # Ensure single instance
    mutex = ensure_single_instance()

    # Setup logging and consume a report left by a previous crash.
    setup_logging(config.LOG_PATH)
    previous_crash_report = consume_previous_crash_report(config.CRASH_REPORT_PATH)

    try:
        # Start background services
        start_watchdog()

        # Initialize State and Signals
        state_manager = StateManager()
        signals = AppSignals()
        state_manager.notifier = signals

        # Defer watcher startup until the UI is connected to queue signals.
        watcher = WatcherThread(state_manager.enqueue_file)
        state_manager.recent_path_handler = watcher.watch_candidate

        win = None

        def _cleanup_services():
            if win is not None:
                try:
                    win.queue_panel.shutdown_character_scanning()
                except Exception:
                    logging.exception("Failed to stop in-process Character scanning")
            try:
                stop_parallel_services(
                timeout=10.0,
                include_legacy_character=False,
                include_legacy_overworld=False,
            )
            except Exception:
                logging.exception("Failed to stop parallel services during shutdown")
            try:
                watcher.stop()
                watcher.wait(3000)
            except Exception:
                logging.exception("Failed to stop watcher")

        app.aboutToQuit.connect(_cleanup_services)

        # The application now exposes built-in file features directly.
        win = MainWindow(state_manager, signals)
        if previous_crash_report:
            win._show_logs()

        # Begin monitoring after MainWindow has connected all queue-related signals.
        watcher.start()
        initial_scan_timer = QtCore.QTimer(app)
        initial_scan_timer.setInterval(100)

        def _scan_downloads_when_watcher_is_ready():
            if not watcher.is_watching:
                return
            initial_scan_timer.stop()
            run_in_threadpool(state_manager._run_maintenance_scan)

        initial_scan_timer.timeout.connect(_scan_downloads_when_watcher_is_ready)
        initial_scan_timer.start()

        # Maintenance timers
        maintenance_timer = QtCore.QTimer()
        maintenance_timer.setInterval(3000)
        maintenance_timer.timeout.connect(state_manager.maintenance_tick)
        maintenance_timer.start()

        rescan_timer = QtCore.QTimer()
        rescan_timer.setInterval(30 * 60 * 1000)
        rescan_timer.timeout.connect(lambda: run_in_threadpool(state_manager._run_maintenance_scan))
        rescan_timer.start()

        # Startup registration
        mypath = str(Path(sys.argv[0]).resolve())
        try:
            add_to_startup(config.APP_NAME, mypath, True)
        except Exception:
            logging.exception("add_to_startup failed")

        sys.exit(app.exec())

    except Exception:
        logging.exception("Unhandled exception in main")
        crash_handler(*sys.exc_info())

if __name__ == "__main__":
    main()
