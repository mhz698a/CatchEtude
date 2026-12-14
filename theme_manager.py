"""Central theme contracts and palette primitives for CatchEtude.

This module deliberately separates structural colors from accent colors.
It defines the built-in Dark and White foundations without coupling them to
the Windows appearance or applying a theme as a side effect of importing it.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
from typing import Final, Mapping

from PyQt6.QtGui import QColor, QPalette


class AppearanceMode(str, Enum):
    """Stable identifiers for the five appearance modes in the roadmap."""

    DARK = "dark"
    WHITE = "white"
    SYSTEM = "system"
    WINDOWS_ACCENT = "windows_accent"
    CUSTOM_COLOR = "custom_color"


DEFAULT_APPEARANCE_MODE: Final[str] = AppearanceMode.DARK.value
SUPPORTED_BASE_MODES: Final[tuple[AppearanceMode, ...]] = (
    AppearanceMode.DARK,
    AppearanceMode.WHITE,
)


@dataclass(frozen=True, slots=True)
class StructuralTokens:
    """Colors that define the application's visual structure.

    These values must not be replaced by the Windows/custom accent color.
    """

    window: str
    surface: str
    surface_alt: str
    surface_raised: str
    input_background: str
    text_primary: str
    text_secondary: str
    text_muted: str
    border: str
    separator: str
    tooltip_background: str
    tooltip_text: str


@dataclass(frozen=True, slots=True)
class AccentTokens:
    """Colors reserved for interactive emphasis and selection."""

    primary: str
    hover: str
    pressed: str
    soft: str
    selection_background: str
    selection_text: str
    focus: str


@dataclass(frozen=True, slots=True)
class SemanticTokens:
    """Status colors; independent from the appearance accent."""

    success: str
    warning: str
    danger: str
    info: str


@dataclass(frozen=True, slots=True)
class ThemeTokens:
    """Immutable resolved colors for one built-in base theme."""

    mode: AppearanceMode
    structure: StructuralTokens
    accent: AccentTokens
    semantic: SemanticTokens


_DEFAULT_ACCENT = AccentTokens(
    primary="#547DBD",
    hover="#6590D0",
    pressed="#3E6198",
    soft="#263A58",
    selection_background="#345B8B",
    selection_text="#FFFFFF",
    focus="#78A4E8",
)

DARK_THEME: Final[ThemeTokens] = ThemeTokens(
    mode=AppearanceMode.DARK,
    structure=StructuralTokens(
        window="#1B1D20",
        surface="#22252A",
        surface_alt="#292D33",
        surface_raised="#30353C",
        input_background="#17191D",
        text_primary="#F3F5F7",
        text_secondary="#C1C7D0",
        text_muted="#8C949F",
        border="#3C424B",
        separator="#30363D",
        tooltip_background="#F5F7FA",
        tooltip_text="#1B1D20",
    ),
    accent=_DEFAULT_ACCENT,
    semantic=SemanticTokens(
        success="#3C9B71",
        warning="#D49C3A",
        danger="#D35D64",
        info="#5B91D0",
    ),
)

WHITE_THEME: Final[ThemeTokens] = ThemeTokens(
    mode=AppearanceMode.WHITE,
    structure=StructuralTokens(
        window="#F4F6F8",
        surface="#FFFFFF",
        surface_alt="#EDEFF2",
        surface_raised="#FFFFFF",
        input_background="#FFFFFF",
        text_primary="#20252B",
        text_secondary="#525B66",
        text_muted="#747E89",
        border="#D1D7DF",
        separator="#E2E6EB",
        tooltip_background="#20252B",
        tooltip_text="#F7F9FC",
    ),
    accent=AccentTokens(
        primary=_DEFAULT_ACCENT.primary,
        hover=_DEFAULT_ACCENT.hover,
        pressed=_DEFAULT_ACCENT.pressed,
        soft="#E6EFFB",
        selection_background="#D8E7FA",
        selection_text="#17283E",
        focus="#477FC8",
    ),
    semantic=SemanticTokens(
        success="#247A52",
        warning="#98620B",
        danger="#B8323B",
        info="#2867A7",
    ),
)

BUILTIN_THEMES: Final[Mapping[AppearanceMode, ThemeTokens]] = {
    AppearanceMode.DARK: DARK_THEME,
    AppearanceMode.WHITE: WHITE_THEME,
}


def normalize_color(value: str | QColor) -> str:
    """Validate a QColor-compatible value and return canonical #RRGGBB."""

    color = QColor(value) if isinstance(value, str) else QColor(value)
    if not color.isValid():
        raise ValueError(f"Invalid theme color: {value!r}")
    return color.name(QColor.NameFormat.HexRgb).upper()


def contrasting_text_color(background: str | QColor) -> str:
    """Return strictly black or white using WCAG relative luminance."""

    color = QColor(background) if isinstance(background, str) else QColor(background)
    if not color.isValid():
        raise ValueError(f"Invalid background color: {background!r}")

    def linearize(channel: float) -> float:
        return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4

    red, green, blue, _alpha = color.getRgbF()
    luminance = (
        0.2126 * linearize(red)
        + 0.7152 * linearize(green)
        + 0.0722 * linearize(blue)
    )
    white_contrast = 1.05 / (luminance + 0.05)
    black_contrast = (luminance + 0.05) / 0.05
    return "#FFFFFF" if white_contrast >= black_contrast else "#000000"


def _accent_variant(color_hex: str, *, factor: int, lighter: bool) -> str:
    color = QColor(color_hex)
    variant = color.lighter(factor) if lighter else color.darker(factor)
    return variant.name(QColor.NameFormat.HexRgb).upper()


def resolve_theme_tokens(
    mode: AppearanceMode | str = DEFAULT_APPEARANCE_MODE,
    *,
    accent_color: str | QColor | None = None,
) -> ThemeTokens:
    """Resolve a built-in base theme, optionally replacing its accent.

    Only Dark and White are active in this foundation stage. System, Windows
    Accent and Custom Color are reserved identifiers for later roadmap stages;
    they intentionally do not perform OS detection or color-picker work here.
    """

    try:
        normalized_mode = mode if isinstance(mode, AppearanceMode) else AppearanceMode(mode)
    except ValueError as exc:
        raise ValueError(f"Unknown appearance mode: {mode!r}") from exc

    if normalized_mode not in BUILTIN_THEMES:
        raise NotImplementedError(
            f"Appearance mode {normalized_mode.value!r} is reserved for a later stage."
        )

    tokens = BUILTIN_THEMES[normalized_mode]
    if accent_color is None:
        return tokens

    primary = normalize_color(accent_color)
    accent = AccentTokens(
        primary=primary,
        hover=_accent_variant(primary, factor=112, lighter=True),
        pressed=_accent_variant(primary, factor=112, lighter=False),
        soft=_accent_variant(primary, factor=185, lighter=True),
        selection_background=primary,
        selection_text=contrasting_text_color(primary),
        focus=_accent_variant(primary, factor=125, lighter=True),
    )
    return replace(tokens, accent=accent)


def create_palette(tokens: ThemeTokens) -> QPalette:
    """Build a Qt palette from resolved tokens without applying it globally."""

    structure = tokens.structure
    accent = tokens.accent
    semantic = tokens.semantic

    palette = QPalette()
    colors = {
        QPalette.ColorRole.Window: structure.window,
        QPalette.ColorRole.WindowText: structure.text_primary,
        QPalette.ColorRole.Base: structure.input_background,
        QPalette.ColorRole.AlternateBase: structure.surface_alt,
        QPalette.ColorRole.ToolTipBase: structure.tooltip_background,
        QPalette.ColorRole.ToolTipText: structure.tooltip_text,
        QPalette.ColorRole.Text: structure.text_primary,
        QPalette.ColorRole.Button: structure.surface,
        QPalette.ColorRole.ButtonText: structure.text_primary,
        QPalette.ColorRole.BrightText: semantic.danger,
        QPalette.ColorRole.Highlight: accent.selection_background,
        QPalette.ColorRole.HighlightedText: accent.selection_text,
        QPalette.ColorRole.Link: accent.primary,
        QPalette.ColorRole.LinkVisited: accent.pressed,
        QPalette.ColorRole.PlaceholderText: structure.text_muted,
        QPalette.ColorRole.Light: structure.surface_raised,
        QPalette.ColorRole.Midlight: structure.surface_alt,
        QPalette.ColorRole.Dark: structure.border,
        QPalette.ColorRole.Mid: structure.separator,
        QPalette.ColorRole.Shadow: structure.border,
    }

    for role, color in colors.items():
        palette.setColor(role, QColor(color))

    disabled_colors = {
        QPalette.ColorRole.WindowText: structure.text_muted,
        QPalette.ColorRole.Text: structure.text_muted,
        QPalette.ColorRole.ButtonText: structure.text_muted,
        QPalette.ColorRole.Highlight: structure.border,
        QPalette.ColorRole.HighlightedText: structure.text_secondary,
        QPalette.ColorRole.PlaceholderText: structure.text_muted,
    }
    for role, color in disabled_colors.items():
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(color))

    return palette


class ThemeManager:
    """Small state holder for resolved tokens and their Qt palette."""

    def __init__(
        self,
        mode: AppearanceMode | str = DEFAULT_APPEARANCE_MODE,
        *,
        accent_color: str | QColor | None = None,
    ) -> None:
        self._tokens = resolve_theme_tokens(mode, accent_color=accent_color)

    @property
    def mode(self) -> AppearanceMode:
        return self._tokens.mode

    @property
    def tokens(self) -> ThemeTokens:
        return self._tokens

    def set_theme(
        self,
        mode: AppearanceMode | str,
        *,
        accent_color: str | QColor | None = None,
    ) -> ThemeTokens:
        """Resolve and store a new theme only after all values are valid."""

        resolved = resolve_theme_tokens(mode, accent_color=accent_color)
        self._tokens = resolved
        return self._tokens

    def create_palette(self) -> QPalette:
        return create_palette(self._tokens)

    def apply_to(self, target) -> None:
        """Apply this palette to a QApplication or QWidget supplied by caller."""

        if not callable(getattr(target, "setPalette", None)):
            raise TypeError("Theme target must provide setPalette(QPalette).")
        target.setPalette(self.create_palette())
