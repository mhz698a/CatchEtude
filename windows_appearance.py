"""Read Windows appearance preferences and react to live changes.

This module is deliberately separate from the theme token definitions:
it reads the current user's Windows settings and asks ThemeManager to resolve
one of the supported base themes. It does not write to the Windows registry.
"""

from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes
from dataclasses import dataclass
from typing import Optional

from PyQt6.QtCore import QAbstractNativeEventFilter, QEvent, QObject, QTimer, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QColorDialog, QWidget

from theme_manager import (
    AppearanceMode,
    ThemeManager,
    contrasting_text_color,
    normalize_color,
)

try:
    import pywinstyles
except ImportError:
    pywinstyles = None


_PERSONALIZE_KEY = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
_EXPLORER_ACCENT_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Accent"

# Windows messages broadcast when color/theme preferences change.
_WM_SYSCOLORCHANGE = 0x0015
_WM_SETTINGCHANGE = 0x001A
_WM_THEMECHANGED = 0x031A
_WM_DWMCOLORIZATIONCOLORCHANGED = 0x0320
_APPEARANCE_MESSAGES = {
    _WM_SYSCOLORCHANGE,
    _WM_SETTINGCHANGE,
    _WM_THEMECHANGED,
    _WM_DWMCOLORIZATIONCOLORCHANGED,
}


@dataclass(frozen=True, slots=True)
class WindowsAppearanceSnapshot:
    """Read-only snapshot of the current user's Windows appearance settings."""

    is_supported: bool
    apps_use_light_theme: Optional[bool]
    accent_color: Optional[str]
    light_mode_source: str = "unavailable"
    accent_source: str = "unavailable"

    @property
    def base_mode(self) -> AppearanceMode:
        """Resolve the app base from the Windows app-mode preference."""

        if self.apps_use_light_theme is True:
            return AppearanceMode.WHITE
        return AppearanceMode.DARK


def _query_registry_dword(key_path: str, value_name: str) -> Optional[int]:
    """Read one current-user REG_DWORD without changing the registry."""

    if sys.platform != "win32":
        return None

    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            key_path,
            0,
            winreg.KEY_READ,
        ) as key:
            value, value_type = winreg.QueryValueEx(key, value_name)

        if value_type != winreg.REG_DWORD:
            logging.debug(
                "Windows appearance registry value %s is not REG_DWORD",
                value_name,
            )
            return None
        return int(value) & 0xFFFFFFFF
    except FileNotFoundError:
        return None
    except OSError:
        logging.debug(
            "Windows appearance registry value %s could not be read",
            value_name,
            exc_info=True,
        )
        return None


def _decode_explorer_accent_dword(value: int) -> str:
    """Decode Explorer AccentColorMenu's AABBGGRR DWORD as #RRGGBB."""

    red = value & 0xFF
    green = (value >> 8) & 0xFF
    blue = (value >> 16) & 0xFF
    return f"#{red:02X}{green:02X}{blue:02X}"


def _read_dwm_colorization_color() -> Optional[str]:
    """Fallback to DwmGetColorizationColor, whose result is 0xAARRGGBB."""

    if sys.platform != "win32":
        return None

    try:
        dwmapi = ctypes.WinDLL("dwmapi")
        get_color = dwmapi.DwmGetColorizationColor
        get_color.argtypes = [
            ctypes.POINTER(wintypes.DWORD),
            ctypes.POINTER(wintypes.BOOL),
        ]
        get_color.restype = ctypes.c_long

        argb = wintypes.DWORD()
        opaque = wintypes.BOOL()
        result = get_color(ctypes.byref(argb), ctypes.byref(opaque))
        if result < 0:
            return None

        value = int(argb.value)
        red = (value >> 16) & 0xFF
        green = (value >> 8) & 0xFF
        blue = value & 0xFF
        return f"#{red:02X}{green:02X}{blue:02X}"
    except (AttributeError, OSError, TypeError, ValueError):
        logging.debug("DWM accent color could not be read", exc_info=True)
        return None


def read_windows_appearance() -> WindowsAppearanceSnapshot:
    """Read app light/dark mode and accent color for the current Windows user.

    AppsUseLightTheme is preferred because it represents the color mode used
    by applications. SystemUsesLightTheme is the fallback for systems where
    the app-specific value is absent.
    """

    if sys.platform != "win32":
        return WindowsAppearanceSnapshot(
            is_supported=False,
            apps_use_light_theme=None,
            accent_color=None,
        )

    app_light_value = _query_registry_dword(
        _PERSONALIZE_KEY,
        "AppsUseLightTheme",
    )
    system_light_value = _query_registry_dword(
        _PERSONALIZE_KEY,
        "SystemUsesLightTheme",
    )

    if app_light_value in (0, 1):
        apps_use_light_theme = bool(app_light_value)
        light_source = "AppsUseLightTheme"
    elif system_light_value in (0, 1):
        apps_use_light_theme = bool(system_light_value)
        light_source = "SystemUsesLightTheme"
    else:
        apps_use_light_theme = None
        light_source = "unavailable"

    accent_value = _query_registry_dword(
        _EXPLORER_ACCENT_KEY,
        "AccentColorMenu",
    )
    if accent_value is not None:
        accent_color = _decode_explorer_accent_dword(accent_value)
        accent_source = "Explorer\\Accent\\AccentColorMenu"
    else:
        accent_color = _read_dwm_colorization_color()
        accent_source = "DwmGetColorizationColor" if accent_color else "unavailable"

    return WindowsAppearanceSnapshot(
        is_supported=True,
        apps_use_light_theme=apps_use_light_theme,
        accent_color=accent_color,
        light_mode_source=light_source,
        accent_source=accent_source,
    )


class _NativePoint(ctypes.Structure):
    _fields_ = [
        ("x", wintypes.LONG),
        ("y", wintypes.LONG),
    ]


class _NativeMessage(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", ctypes.c_size_t),
        ("lParam", ctypes.c_ssize_t),
        ("time", wintypes.DWORD),
        ("pt", _NativePoint),
    ]


class _NativeAppearanceEventFilter(QAbstractNativeEventFilter):
    """Translate Windows appearance broadcasts into a debounced Qt refresh."""

    def __init__(self, schedule_refresh) -> None:
        super().__init__()
        self._schedule_refresh = schedule_refresh

    def nativeEventFilter(self, event_type, message):
        try:
            message_address = int(message)
            native_message = ctypes.cast(
                message_address,
                ctypes.POINTER(_NativeMessage),
            ).contents.message
            if int(native_message) in _APPEARANCE_MESSAGES:
                self._schedule_refresh()
        except (TypeError, ValueError, OSError):
            logging.debug("Could not inspect native appearance message", exc_info=True)

        return False, 0


class WindowsAppearanceController(QObject):
    """Resolve Windows-dependent modes and refresh them without app restart.

    Dark and White remain pinned to their built-in palettes. System follows
    AppsUseLightTheme (with SystemUsesLightTheme as fallback). Windows Accent
    uses the current Windows accent as the full structural canvas and applies
    that same color to native title bars and window borders.
    """

    snapshot_changed = pyqtSignal(object)

    def __init__(
        self,
        application,
        theme_manager: ThemeManager,
        initial_mode: AppearanceMode | str = AppearanceMode.DARK,
        initial_custom_color: str | None = None,
    ) -> None:
        super().__init__(application)
        self._application = application
        self._theme_manager = theme_manager
        self._mode = self._normalize_mode(initial_mode)
        self._custom_color = (
            normalize_color(initial_custom_color)
            if initial_custom_color is not None
            else None
        )
        self._snapshot: Optional[WindowsAppearanceSnapshot] = None

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(150)
        self._refresh_timer.timeout.connect(self.refresh)

        self._native_filter = None
        if sys.platform == "win32":
            self._native_filter = _NativeAppearanceEventFilter(
                self._schedule_refresh
            )
            self._application.installNativeEventFilter(self._native_filter)

        # Watch top-level windows so dialogs created after startup also receive
        # the active accent on their native Windows title bars.
        self._application.installEventFilter(self)
        self._application.aboutToQuit.connect(self.stop)
        # Resolve the persisted selection immediately, including custom accents.
        self.set_mode(self._mode)

    @staticmethod
    def _normalize_mode(mode: AppearanceMode | str) -> AppearanceMode:
        try:
            return mode if isinstance(mode, AppearanceMode) else AppearanceMode(mode)
        except ValueError as exc:
            raise ValueError(f"Unknown appearance mode: {mode!r}") from exc

    @property
    def mode(self) -> AppearanceMode:
        """The selected appearance mode, not merely its resolved base palette."""

        return self._mode

    @property
    def snapshot(self) -> Optional[WindowsAppearanceSnapshot]:
        return self._snapshot

    def set_mode(self, mode: AppearanceMode | str) -> WindowsAppearanceSnapshot | None:
        """Switch the selected mode and apply its resolved palette immediately."""

        selected_mode = self._normalize_mode(mode)
        if selected_mode is AppearanceMode.CUSTOM_COLOR:
            if self._custom_color is None:
                raise ValueError(
                    "Choose a custom color before activating Custom Color mode."
                )
            self._mode = selected_mode
            self._theme_manager.set_theme(
                self._theme_manager.mode,
                accent_color=self._custom_color,
            )
            self._refresh_visible_titlebars()
            return self._snapshot

        self._mode = selected_mode
        if selected_mode in (AppearanceMode.DARK, AppearanceMode.WHITE):
            self._theme_manager.set_theme(selected_mode)
            self._refresh_visible_titlebars()
            return self._snapshot

        return self.refresh()

    @property
    def custom_color(self) -> Optional[str]:
        """The last valid custom accent, stored as canonical #RRGGBB."""
        return self._custom_color

    def set_custom_color(
        self,
        color: str | QColor,
        *,
        base_mode: AppearanceMode | str | None = None,
    ) -> str:
        """Apply a custom accent while retaining the selected Dark/White base."""
        normalized = normalize_color(color)
        if base_mode is not None:
            normalized_base = self._normalize_mode(base_mode)
            if normalized_base not in (AppearanceMode.DARK, AppearanceMode.WHITE):
                raise ValueError("Custom Color requires a Dark or White structural base.")
            self._theme_manager.set_theme(normalized_base)

        self._custom_color = normalized
        self._mode = AppearanceMode.CUSTOM_COLOR
        self._theme_manager.set_theme(
            self._theme_manager.mode,
            accent_color=normalized,
        )
        self._refresh_visible_titlebars()
        return normalized

    def choose_custom_color(self, parent=None) -> Optional[str]:
        """Open the native color picker; cancellation leaves the current mode unchanged."""
        initial = self._custom_color or self._theme_manager.tokens.accent.primary
        selected = QColorDialog.getColor(
            QColor(initial),
            parent,
            "Seleccionar color personalizado",
        )
        if not selected.isValid():
            return None
        return self.set_custom_color(selected)

    def _schedule_refresh(self) -> None:
        if self._mode in (AppearanceMode.SYSTEM, AppearanceMode.WINDOWS_ACCENT):
            self._refresh_timer.start()

    def refresh(self) -> Optional[WindowsAppearanceSnapshot]:
        """Re-read Windows values and reapply only when the selected mode follows Windows."""

        if self._mode not in (AppearanceMode.SYSTEM, AppearanceMode.WINDOWS_ACCENT):
            return self._snapshot

        snapshot = read_windows_appearance()
        self._snapshot = snapshot
        base_mode = snapshot.base_mode
        accent_color = (
            snapshot.accent_color
            if self._mode is AppearanceMode.WINDOWS_ACCENT
            else None
        )

        # Missing registry values fall back to the existing built-in defaults.
        self._theme_manager.set_theme(base_mode, accent_color=accent_color)
        self._refresh_visible_titlebars()
        self.snapshot_changed.emit(snapshot)
        return snapshot

    def eventFilter(self, watched, event):
        """Apply the current accent to each top-level window after it is shown."""

        if (
            event.type() == QEvent.Type.Show
            and isinstance(watched, QWidget)
            and watched.isWindow()
        ):
            QTimer.singleShot(
                0,
                lambda window=watched: self._apply_titlebar_color(window),
            )
        return False

    def _apply_titlebar_color(self, window) -> None:
        """Synchronize a native Windows title bar with the resolved window color."""

        if pywinstyles is None or sys.platform != "win32" or not isinstance(window, QWidget):
            return
        try:
            if not window.isWindow():
                return
        except RuntimeError:
            # A top-level widget may be destroyed between Show and the queued call.
            return

        background = self._theme_manager.tokens.structure.window
        foreground = contrasting_text_color(background)
        try:
            pywinstyles.change_header_color(window, color=background)
        except Exception:
            logging.debug("Could not apply Windows title-bar background", exc_info=True)
        try:
            pywinstyles.change_title_color(
                window,
                color="white" if foreground == "#FFFFFF" else "black",
            )
        except Exception:
            logging.debug("Could not apply Windows title-bar text color", exc_info=True)
        try:
            pywinstyles.change_border_color(window, color=background)
        except Exception:
            logging.debug("Could not apply Windows window border color", exc_info=True)

    def _refresh_visible_titlebars(self) -> None:
        """Repaint all currently visible top-level windows after a theme change."""

        if pywinstyles is None or sys.platform != "win32":
            return
        for window in self._application.topLevelWidgets():
            if window.isVisible():
                self._apply_titlebar_color(window)

    def stop(self) -> None:
        """Detach the native event filter and stop pending UI refresh work."""

        self._refresh_timer.stop()
        try:
            self._application.removeEventFilter(self)
        except RuntimeError:
            logging.debug("Application event filter was already detached")
        if self._native_filter is not None:
            try:
                self._application.removeNativeEventFilter(self._native_filter)
            except RuntimeError:
                logging.debug("Native appearance event filter was already detached")
            self._native_filter = None
