"""Central appearance themes and Qt application styling for CatchEtude.

Dark and White are rendered from application-owned tokens, not from the
active Windows light/dark preference or Windows accent color.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path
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
    """Colors that define the resolved application canvas and its foreground.

    Dark/White provide the independent base values. Windows Accent and Custom
    Color intentionally replace the structural surfaces with the active accent.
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
    """Colors for emphasis, selection and accent-mode structural backgrounds."""

    primary: str
    hover: str
    pressed: str
    soft: str
    selection_background: str
    selection_text: str
    focus: str
    hover_text: str
    pressed_text: str
    soft_text: str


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
    hover_text="#000000",
    pressed_text="#FFFFFF",
    soft_text="#FFFFFF",
)

DARK_THEME: Final[ThemeTokens] = ThemeTokens(
    mode=AppearanceMode.DARK,
    structure=StructuralTokens(
        window="#1B1D20",
        surface="#24282E",
        surface_alt="#343B44",
        surface_raised="#2D333B",
        input_background="#2C323A",
        text_primary="#F3F5F7",
        text_secondary="#C1C7D0",
        text_muted="#8C949F",
        border="#3C424B",
        separator="#30363D",
        tooltip_background="#30353C",
        tooltip_text="#FFFFFF",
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
        surface="#E9EDF2",
        surface_alt="#E0E5EB",
        surface_raised="#E7EBF0",
        input_background="#E4E9EF",
        text_primary="#20252B",
        text_secondary="#525B66",
        text_muted="#747E89",
        border="#D1D7DF",
        separator="#E2E6EB",
        tooltip_background="#FFFFFF",
        tooltip_text="#000000",
    ),
    accent=AccentTokens(
        primary=_DEFAULT_ACCENT.primary,
        hover=_DEFAULT_ACCENT.hover,
        pressed=_DEFAULT_ACCENT.pressed,
        soft="#E6EFFB",
        selection_background="#D8E7FA",
        selection_text="#000000",
        focus="#477FC8",
        hover_text="#000000",
        pressed_text="#FFFFFF",
        soft_text="#000000",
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


def _mix_color(color_hex: str, target_hex: str, target_weight: float) -> str:
    """Blend two colors in RGB space and return a canonical hex value."""

    source = QColor(color_hex)
    target = QColor(target_hex)
    weight = max(0.0, min(1.0, float(target_weight)))
    inverse = 1.0 - weight
    mixed = QColor(
        round(source.red() * inverse + target.red() * weight),
        round(source.green() * inverse + target.green() * weight),
        round(source.blue() * inverse + target.blue() * weight),
    )
    return mixed.name(QColor.NameFormat.HexRgb).upper()


def resolve_theme_tokens(
    mode: AppearanceMode | str = DEFAULT_APPEARANCE_MODE,
    *,
    accent_color: str | QColor | None = None,
) -> ThemeTokens:
    """Resolve a built-in base theme, optionally replacing its accent.

    Dark and White are the structural base themes. System and Windows Accent are
    resolved by the Windows controller; Windows Accent and Custom Color use
    their selected accent as the full structural canvas, not merely an overlay.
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
    hover = _accent_variant(primary, factor=112, lighter=True)
    pressed = _accent_variant(primary, factor=112, lighter=False)
    soft = _accent_variant(primary, factor=185, lighter=True)
    # The selection highlight must remain visually distinct from the
    # full-window accent. Blend it toward the accent's contrasting foreground
    # so even pure black/white accents produce a clearly visible selection.
    accent_foreground = contrasting_text_color(primary)
    selection_background = _mix_color(primary, accent_foreground, 0.55)
    selection_foreground = contrasting_text_color(selection_background)
    accent = AccentTokens(
        primary=primary,
        hover=hover,
        pressed=pressed,
        soft=soft,
        selection_background=selection_background,
        selection_text=selection_foreground,
        focus=_accent_variant(primary, factor=125, lighter=True),
        hover_text=contrasting_text_color(hover),
        pressed_text=contrasting_text_color(pressed),
        soft_text=contrasting_text_color(soft),
    )
    # In accent modes the selected accent is the structural canvas, not a
    # subtle tint. Apply it across every shared surface and calculate a
    # strictly black/white foreground for the full-window color.
    accent_is_dark = accent_foreground == "#FFFFFF"
    border_variant = _accent_variant(
        primary, factor=145, lighter=accent_is_dark
    )
    separator_variant = _accent_variant(
        primary, factor=125, lighter=accent_is_dark
    )
    structure = replace(
        tokens.structure,
        window=primary,
        surface=_mix_color(primary, accent_foreground, 0.10),
        surface_alt=_mix_color(primary, accent_foreground, 0.18),
        surface_raised=_mix_color(primary, accent_foreground, 0.14),
        input_background=_mix_color(primary, accent_foreground, 0.12),
        text_primary=accent_foreground,
        text_secondary=accent_foreground,
        text_muted=_mix_color(accent_foreground, primary, 0.28),
        border=border_variant,
        separator=separator_variant,
        tooltip_background=primary,
        tooltip_text=accent_foreground,
    )
    return replace(tokens, structure=structure, accent=accent)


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

    # Active and Inactive groups must agree so focus changes and background
    # windows do not fall back to colors supplied by the platform style.
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        for role, color in colors.items():
            palette.setColor(group, role, QColor(color))

    disabled_surface = _mix_color(
        structure.surface_alt, structure.window, 0.55
    )
    disabled_text = _mix_color(
        structure.text_primary, disabled_surface, 0.38
    )
    disabled_border = _mix_color(
        structure.border, structure.window, 0.45
    )
    disabled_colors = {
        QPalette.ColorRole.WindowText: disabled_text,
        QPalette.ColorRole.Text: disabled_text,
        QPalette.ColorRole.ButtonText: disabled_text,
        QPalette.ColorRole.Button: disabled_surface,
        QPalette.ColorRole.Base: disabled_surface,
        QPalette.ColorRole.AlternateBase: disabled_surface,
        QPalette.ColorRole.Highlight: disabled_border,
        QPalette.ColorRole.HighlightedText: disabled_text,
        QPalette.ColorRole.PlaceholderText: disabled_text,
        QPalette.ColorRole.Light: disabled_surface,
        QPalette.ColorRole.Midlight: disabled_surface,
        QPalette.ColorRole.Mid: disabled_border,
        QPalette.ColorRole.Dark: disabled_border,
        QPalette.ColorRole.Shadow: disabled_border,
    }
    for role, color in disabled_colors.items():
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(color))

    return palette


def build_application_stylesheet(tokens: ThemeTokens) -> str:
    """Create the shared QSS layer for common Qt controls.

    Component-specific stylesheets retain priority over this application
    stylesheet. Existing one-off visual treatments are therefore preserved
    until their dedicated migration in the global-adaptation stage.
    """

    structure = tokens.structure
    accent = tokens.accent
    semantic = tokens.semantic
    svg_dir = Path(__file__).resolve().parent / "assets" / "svg"
    # Qt's QSS SVG loader does not reliably resolve SVG currentColor.
    # Use explicit monochrome variants so spinner arrows always contrast with
    # their normal, hovered and pressed button backgrounds.
    def caret_variant_for(foreground: str) -> str:
        return "white" if foreground.upper() == "#FFFFFF" else "black"

    base_arrow_variant = caret_variant_for(
        contrasting_text_color(structure.surface_alt)
    )
    hover_arrow_variant = caret_variant_for(accent.soft_text)
    pressed_arrow_variant = caret_variant_for(accent.pressed_text)

    up_caret_svg = (svg_dir / f"caret-up-{base_arrow_variant}.svg").as_posix()
    down_caret_svg = (svg_dir / f"caret-down-{base_arrow_variant}.svg").as_posix()
    up_caret_hover_svg = (svg_dir / f"caret-up-{hover_arrow_variant}.svg").as_posix()
    down_caret_hover_svg = (svg_dir / f"caret-down-{hover_arrow_variant}.svg").as_posix()
    up_caret_pressed_svg = (svg_dir / f"caret-up-{pressed_arrow_variant}.svg").as_posix()
    down_caret_pressed_svg = (svg_dir / f"caret-down-{pressed_arrow_variant}.svg").as_posix()
    # Only top-level windows use the exact canvas color. Inner controls and
    # containers receive their own contrasting surfaces.
    accent_fills_window = structure.window.upper() == accent.primary.upper()
    button_text = contrasting_text_color(structure.surface_alt)
    button_hover_background = _mix_color(
        structure.surface_alt, structure.text_primary, 0.14
    )
    button_hover_text = contrasting_text_color(button_hover_background)
    button_pressed_background = _mix_color(
        structure.surface_alt, structure.window, 0.22
    )
    button_pressed_text = contrasting_text_color(button_pressed_background)
    disabled_surface = _mix_color(
        structure.surface_alt, structure.window, 0.55
    )
    disabled_text = _mix_color(
        structure.text_primary, disabled_surface, 0.38
    )
    disabled_border = _mix_color(
        structure.border, structure.window, 0.45
    )
    progress_chunk_color = accent.pressed if accent_fills_window else accent.primary

    success_text = contrasting_text_color(semantic.success)
    warning_text = contrasting_text_color(semantic.warning)
    danger_text = contrasting_text_color(semantic.danger)
    semantic_surface_text = (
        structure.text_primary if accent_fills_window else semantic.success
    )

    return f"""
QWidget {{
    color: {structure.text_primary};
    selection-background-color: {accent.selection_background};
    selection-color: {accent.selection_text};
}}
QWidget:window, QWidget#CatchEtudeMainWindow, QMainWindow, QDialog {{
    background-color: {structure.window};
}}
QMenuBar, QMenu {{
    background-color: {structure.surface};
    color: {structure.text_primary};
    border: 1px solid {structure.border};
}}
QMenuBar::item {{
    background: transparent;
    padding: 5px 9px;
}}
QMenuBar::item:selected, QMenu::item:selected {{
    background-color: {accent.soft};
    color: {accent.soft_text};
}}
QMenu::item {{
    padding: 5px 24px 5px 10px;
}}
QMenu::separator {{
    height: 1px;
    background-color: {structure.separator};
    margin: 4px 7px;
}}
QPushButton, QToolButton {{
    background-color: {structure.surface_alt};
    color: {button_text};
    border: 1px solid {structure.border};
    border-radius: 4px;
    padding: 5px 10px;
}}
QPushButton:hover, QToolButton:hover {{
    background-color: {button_hover_background};
    color: {button_hover_text};
    border-color: {accent.focus};
}}
QPushButton:pressed, QToolButton:pressed {{
    background-color: {button_pressed_background};
    color: {button_pressed_text};
}}
QWidget:disabled {{
    color: {disabled_text};
}}
QPushButton:disabled, QToolButton:disabled {{
    background-color: {disabled_surface};
    color: {disabled_text};
    border: 1px dashed {disabled_border};
}}
QLineEdit:disabled, QTextEdit:disabled, QPlainTextEdit:disabled,
QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled,
QTimeEdit:disabled, QDateEdit:disabled {{
    background-color: {disabled_surface};
    color: {disabled_text};
    border: 1px dashed {disabled_border};
}}
QListWidget:disabled, QListView:disabled, QTreeView:disabled,
QTableWidget:disabled, QTableView:disabled, QTreeWidget:disabled {{
    background-color: {disabled_surface};
    color: {disabled_text};
    border: 1px dashed {disabled_border};
}}
QProgressBar:disabled {{
    background-color: {disabled_surface};
    color: {disabled_text};
    border: 1px dashed {disabled_border};
}}
QLineEdit, QTextEdit, QPlainTextEdit, QComboBox,
QSpinBox, QDoubleSpinBox, QTimeEdit, QDateEdit {{
    background-color: {structure.input_background};
    color: {structure.text_primary};
    border: 1px solid {structure.border};
    border-radius: 4px;
    padding: 4px 6px;
    selection-background-color: {accent.selection_background};
    selection-color: {accent.selection_text};
}}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus,
QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus,
QTimeEdit:focus, QDateEdit:focus {{
    border-color: {accent.focus};
}}
QSpinBox::up-button, QDoubleSpinBox::up-button, QTimeEdit::up-button, QDateEdit::up-button {{
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 18px;
    border-left: 1px solid {structure.border};
    background-color: {structure.surface_alt};
}}
QSpinBox::down-button, QDoubleSpinBox::down-button, QTimeEdit::down-button, QDateEdit::down-button {{
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 18px;
    border-left: 1px solid {structure.border};
    background-color: {structure.surface_alt};
}}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover, QTimeEdit::up-button:hover, QDateEdit::up-button:hover, QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover, QTimeEdit::down-button:hover, QDateEdit::down-button:hover {{
    background-color: {accent.soft};
}}
QSpinBox::up-button:pressed, QDoubleSpinBox::up-button:pressed, QTimeEdit::up-button:pressed, QDateEdit::up-button:pressed, QSpinBox::down-button:pressed, QDoubleSpinBox::down-button:pressed, QTimeEdit::down-button:pressed, QDateEdit::down-button:pressed {{
    background-color: {accent.pressed};
}}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow, QTimeEdit::up-arrow, QDateEdit::up-arrow {{
    image: url("{up_caret_svg}");
    width: 10px;
    height: 10px;
}}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow, QTimeEdit::down-arrow, QDateEdit::down-arrow {{
    image: url("{down_caret_svg}");
    width: 10px;
    height: 10px;
}}
QSpinBox::up-arrow:hover, QDoubleSpinBox::up-arrow:hover, QTimeEdit::up-arrow:hover, QDateEdit::up-arrow:hover {{
    image: url("{up_caret_hover_svg}");
}}
QSpinBox::down-arrow:hover, QDoubleSpinBox::down-arrow:hover, QTimeEdit::down-arrow:hover, QDateEdit::down-arrow:hover {{
    image: url("{down_caret_hover_svg}");
}}
QSpinBox::up-arrow:pressed, QDoubleSpinBox::up-arrow:pressed, QTimeEdit::up-arrow:pressed, QDateEdit::up-arrow:pressed {{
    image: url("{up_caret_pressed_svg}");
}}
QSpinBox::down-arrow:pressed, QDoubleSpinBox::down-arrow:pressed, QTimeEdit::down-arrow:pressed, QDateEdit::down-arrow:pressed {{
    image: url("{down_caret_pressed_svg}");
}}
QComboBox QAbstractItemView {{
    background-color: {structure.surface};
    color: {structure.text_primary};
    border: 1px solid {structure.border};
    selection-background-color: {accent.selection_background};
    selection-color: {accent.selection_text};
}}
QGroupBox {{
    background-color: {structure.surface};
    color: {structure.text_primary};
    border: 1px solid {structure.border};
    border-radius: 5px;
    margin-top: 10px;
    padding-top: 8px;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 8px;
    padding: 0 4px;
}}
QTabWidget::pane {{
    background-color: {structure.surface};
    border: 1px solid {structure.border};
}}
QTabBar::tab {{
    background-color: {structure.surface_alt};
    color: {structure.text_secondary};
    border: 1px solid {structure.border};
    padding: 6px 12px;
}}
QTabBar::tab:selected {{
    background-color: {structure.surface};
    color: {structure.text_primary};
    border-bottom-color: {accent.primary};
}}
QTableView, QTreeView, QListView, QTableWidget,
QTreeWidget, QListWidget {{
    background-color: {structure.surface};
    alternate-background-color: {structure.surface_alt};
    color: {structure.text_primary};
    border: 1px solid {structure.border};
    gridline-color: {structure.separator};
    selection-background-color: {accent.selection_background};
    selection-color: {accent.selection_text};
}}
QHeaderView::section {{
    background-color: {structure.surface_alt};
    color: {structure.text_secondary};
    border: 0;
    border-right: 1px solid {structure.separator};
    border-bottom: 1px solid {structure.border};
    padding: 5px 7px;
}}
QCheckBox, QRadioButton {{
    color: {structure.text_primary};
    spacing: 6px;
}}
QProgressBar {{
    background-color: {structure.surface_alt};
    color: {structure.text_primary};
    border: 1px solid {structure.border};
    border-radius: 4px;
    text-align: center;
}}
QProgressBar::chunk {{
    background-color: {progress_chunk_color};
    border-radius: 3px;
}}
QWidget#SelectionPanel, QWidget#ActionPanel, QWidget#QueuePanel {{
    background-color: {structure.surface};
}}
QWidget#ActionPanelInfoContainer {{
    background-color: {structure.surface_raised};
    border: 1px solid {structure.border};
    border-radius: 4px;
}}
QLabel#ActionPanelFileInfo {{
    background-color: {structure.input_background};
    color: {structure.text_primary};
    border: 1px solid {structure.border};
    border-radius: 3px;
    padding: 4px 6px;
}}
QListWidget#DownloadQueueList, QListWidget#QueueMovingsList {{
    background-color: {structure.surface_alt};
    color: {structure.text_primary};
    border: 1px solid {structure.border};
}}
QStatusBar {{
    background-color: {structure.surface_alt};
    color: {structure.text_primary};
    border-top: 1px solid {structure.separator};
}}
QToolTip {{
    background-color: {structure.tooltip_background};
    color: {structure.tooltip_text};
    border: 1px solid {accent.focus};
    border-radius: 4px;
    padding: 4px 6px;
}}
QScrollBar:vertical {{
    background-color: {structure.surface};
    width: 12px;
    margin: 0;
}}
QScrollBar:horizontal {{
    background-color: {structure.surface};
    height: 12px;
    margin: 0;
}}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{
    background-color: {structure.surface_raised};
    border: 1px solid {structure.border};
    border-radius: 5px;
    min-height: 24px;
    min-width: 24px;
}}
QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {{
    background-color: {accent.hover};
}}
QScrollBar::add-line, QScrollBar::sub-line {{
    background: transparent;
    border: none;
    width: 0;
    height: 0;
}}
QSplitter::handle {{
    background-color: {structure.separator};
}}
QWidget#FastImageViewerBottomBar {{
    background-color: {structure.surface};
    color: {structure.text_secondary};
    border-top: 1px solid {structure.separator};
}}
QWidget#container {{
    background-color: {structure.surface};
    border: 2px solid {accent.primary};
    border-radius: 12px;
}}
QWidget#container[themeRole="info"] {{
    border-color: {semantic.info};
}}
QDialog[themeRole="success"], QDialog[themeRole="danger"] {{
    background-color: {structure.window};
    border-radius: 8px;
}}
QDialog[themeRole="success"] {{
    border: 5px solid {semantic.success};
}}
QDialog[themeRole="danger"] {{
    border: 6px solid {semantic.danger};
}}
QWidget[themeRole="warning"] {{
    background-color: {semantic.warning};
    color: {warning_text};
    border: 2px solid {semantic.warning};
}}
QLabel[themeRole="success"] {{
    color: {semantic_surface_text};
    font-weight: bold;
}}
QLabel[themeRole="warning"] {{
    color: {warning_text};
    font-weight: 600;
}}
QLabel[themeRole="danger"] {{
    color: {structure.text_primary if accent_fills_window else semantic.danger};
    font-weight: bold;
}}
QLabel[themeRole="info"] {{
    color: {structure.text_primary if accent_fills_window else semantic.info};
}}
QPushButton[themeRole="success"] {{
    background-color: {semantic.success};
    color: {success_text};
    border: none;
    border-radius: 4px;
    padding: 8px 16px;
    font-weight: bold;
}}
QPushButton[themeRole="danger"] {{
    background-color: {semantic.danger};
    color: {danger_text};
    border: none;
    border-radius: 4px;
    padding: 8px 24px;
    font-weight: bold;
}}
QPushButton[themeRole="warning"] {{
    background-color: {structure.surface};
    color: {structure.text_primary};
    border: 1px solid {semantic.warning};
    border-radius: 6px;
    padding: 6px 14px;
    font-weight: 700;
}}
QPushButton[themeRole="warning"]:hover {{
    background-color: {accent.soft};
    color: {accent.soft_text};
}}
QPlainTextEdit[themeRole="danger"] {{
    color: {structure.text_primary if accent_fills_window else semantic.danger};
    border-color: {semantic.danger};
}}
"""


class ThemeManager:
    """Small state holder for resolved tokens and their Qt palette."""

    def __init__(
        self,
        mode: AppearanceMode | str = DEFAULT_APPEARANCE_MODE,
        *,
        accent_color: str | QColor | None = None,
    ) -> None:
        self._tokens = resolve_theme_tokens(mode, accent_color=accent_color)
        self._target = None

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
        if self._target is not None:
            self.apply_to(self._target)
        return self._tokens

    def create_palette(self) -> QPalette:
        return create_palette(self._tokens)

    def create_stylesheet(self) -> str:
        return build_application_stylesheet(self._tokens)

    def apply_to(self, target) -> None:
        """Apply the resolved palette and shared QSS to a QApplication/widget."""

        if not callable(getattr(target, "setPalette", None)):
            raise TypeError("Theme target must provide setPalette(QPalette).")
        if not callable(getattr(target, "setStyleSheet", None)):
            raise TypeError("Theme target must provide setStyleSheet(str).")

        self._target = target
        target.setPalette(self.create_palette())
        target.setStyleSheet(self.create_stylesheet())

        set_property = getattr(target, "setProperty", None)
        if callable(set_property):
            set_property("catchEtudeAppearanceMode", self.mode.value)
