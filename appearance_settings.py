"""Load and normalize persisted appearance preferences for CatchEtude."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from theme_manager import AppearanceMode, normalize_color


@dataclass(frozen=True, slots=True)
class AppearancePreferences:
    mode: str = AppearanceMode.DARK.value
    custom_color: str | None = None
    base_mode: str = AppearanceMode.DARK.value


def normalize_appearance_preferences(data: Any) -> AppearancePreferences:
    """Normalize appearance keys while preserving compatibility with old config files."""

    if not isinstance(data, dict):
        data = {}

    try:
        mode = AppearanceMode(str(data.get("appearance_mode", AppearanceMode.DARK.value))).value
    except ValueError:
        logging.warning("Unknown saved appearance mode; using Dark")
        mode = AppearanceMode.DARK.value

    raw_color = data.get("custom_accent_color")
    try:
        custom_color = normalize_color(raw_color) if raw_color else None
    except (TypeError, ValueError):
        logging.warning("Invalid saved custom accent color; ignoring it")
        custom_color = None

    raw_base = data.get("custom_base_mode", AppearanceMode.DARK.value)
    try:
        base_mode = AppearanceMode(str(raw_base)).value
    except ValueError:
        base_mode = AppearanceMode.DARK.value
    if base_mode not in (AppearanceMode.DARK.value, AppearanceMode.WHITE.value):
        base_mode = AppearanceMode.DARK.value

    if mode in (AppearanceMode.DARK.value, AppearanceMode.WHITE.value):
        base_mode = mode
    elif mode == AppearanceMode.CUSTOM_COLOR.value and custom_color is None:
        # A custom mode without a usable color is not restorable.
        mode = AppearanceMode.DARK.value
        base_mode = AppearanceMode.DARK.value

    return AppearancePreferences(
        mode=mode,
        custom_color=custom_color,
        base_mode=base_mode,
    )


def load_appearance_preferences(config_path: str | Path) -> AppearancePreferences:
    """Read appearance preferences from the existing app-level config.json."""

    path = Path(config_path)
    if not path.exists():
        return AppearancePreferences()

    try:
        with path.open("r", encoding="utf-8") as stream:
            data = json.load(stream)
    except (OSError, json.JSONDecodeError):
        logging.exception("Could not load persisted CatchEtude appearance settings")
        return AppearancePreferences()

    return normalize_appearance_preferences(data)


def apply_appearance_preferences(controller, preferences: AppearancePreferences) -> None:
    """Apply normalized preferences to a live WindowsAppearanceController."""

    if preferences.mode == AppearanceMode.CUSTOM_COLOR.value:
        controller.set_custom_color(
            preferences.custom_color,
            base_mode=preferences.base_mode,
        )
    else:
        controller.set_mode(preferences.mode)



def configure_application_appearance(application, config_path: str | Path):
    """Initialize the shared theme engine in a standalone Qt process.

    The main application and Settings may initialize their controllers directly;
    auxiliary GUI processes use this helper so they honor the same saved mode.
    """
    existing = getattr(application, "windows_appearance", None)
    if existing is not None:
        return existing

    from theme_manager import ThemeManager
    from windows_appearance import WindowsAppearanceController

    preferences = load_appearance_preferences(config_path)
    application.setStyle("Fusion")
    initial_base = (
        preferences.base_mode
        if preferences.mode == AppearanceMode.CUSTOM_COLOR.value
        else AppearanceMode.DARK.value
    )
    theme_manager = ThemeManager(initial_base)
    theme_manager.apply_to(application)
    application.theme_manager = theme_manager
    controller = WindowsAppearanceController(
        application,
        theme_manager,
        initial_mode=preferences.mode,
        initial_custom_color=preferences.custom_color,
    )
    application.windows_appearance = controller
    return controller
