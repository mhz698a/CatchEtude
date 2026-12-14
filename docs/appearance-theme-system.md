# CatchEtude appearance theme system

## Purpose

The appearance system provides five user-facing modes:

- **Dark** — built-in dark appearance, independent of Windows.
- **White** — built-in light appearance, independent of Windows.
- **System default** — select Dark or White from the Windows application light/dark preference.
- **Windows accent (Automatic)** — use the current Windows accent for interactive emphasis while retaining structural surfaces.
- **Custom color** — use a user-selected color for interactive emphasis while retaining structural surfaces.

Dark and White are platform-independent structural bases. System and Windows Accent follow Windows preferences through the native appearance controller. Custom Color applies a validated `#RRGGBB` accent to the selected Dark or White base.

## Central token contract

`theme_manager.py` is the single source of truth for shared theme primitives:

- `StructuralTokens`: window, surfaces, inputs, text hierarchy, borders, separators and tooltip colors.
- `AccentTokens`: interactive emphasis, hover/pressed states, selection, focus and foreground colors for colored states.
- `SemanticTokens`: success, warning, danger and informational status colors.

Accent colors never replace structural colors. Windows and custom accent modes alter only accent tokens. Semantic status colors remain independent from the active accent.

`resolve_theme_tokens()` resolves immutable Dark/White definitions and optional accent overrides. `create_palette()` creates a Qt `QPalette`; `build_application_stylesheet()` creates the shared QSS layer; `ThemeManager.apply_to()` applies both to a Qt application or widget. Calling `ThemeManager.set_theme()` after application reapplies the palette and stylesheet to its target.

Foreground text on the primary, hover, pressed, soft and selection accent backgrounds is calculated independently from relative luminance and resolves strictly to `#000000` or `#FFFFFF`.

## Windows integration

`windows_appearance.py` reads the current user's Windows appearance preferences without writing to the registry:

- `AppsUseLightTheme` selects the application base mode; `SystemUsesLightTheme` is the fallback.
- `Explorer\\Accent\\AccentColorMenu` supplies the Windows accent; `DwmGetColorizationColor` is the fallback.
- `WindowsAppearanceController.set_mode("system")` resolves Dark or White from the Windows app-mode preference.
- `set_mode("windows_accent")` overlays the current Windows accent on emphasis tokens only.
- The controller responds to `WM_SETTINGCHANGE`, `WM_THEMECHANGED`, `WM_SYSCOLORCHANGE` and `WM_DWMCOLORIZATIONCOLORCHANGED`, with debounced updates on the Qt event loop.
- Dark and White remain pinned and do not follow Windows changes.

## Custom color

`WindowsAppearanceController.choose_custom_color(parent)` opens Qt's native color picker. Canceling leaves the current selection unchanged. `set_custom_color(color)` validates and normalizes the selected value, retains the selected Dark/White structural base, and activates Custom Color mode.

Only accent tokens are changed. Structural surfaces and semantic status tokens remain unchanged.

## Settings and persistence

`appearance_settings.py` reads and normalizes the following keys in the existing per-user `config.json`:

- `appearance_mode`: `dark`, `white`, `system`, `windows_accent` or `custom_color`.
- `custom_accent_color`: the user's canonical `#RRGGBB` selection.
- `custom_base_mode`: `dark` or `white`, used as the structural base for Custom Color.

Settings exposes the five modes, the native color picker and a color preview. Both the main process and the standalone Settings process restore the saved preference. The main window reuses its existing `QFileSystemWatcher` to apply changes saved from the separate Settings process immediately.

`configure_application_appearance(application, config_path)` is the shared bootstrap for auxiliary Qt processes. It applies Fusion, restores the same saved mode and attaches the central theme manager and Windows appearance controller.

## Global component adaptation

The shared QSS layer covers common Qt widgets and is now supplemented by palette-based component styles. The migration includes:

- Main status bar, classification selector, year table, subfolder metadata and pinned-folder toolbar.
- Queue delegate active-item highlight and queue progress controls.
- Pending, warning-banner, restart and crash dialogs.
- Fast Image Viewer bottom bar and image-picker preview.
- Rename dialogs, cover-art placeholder, queue-rename errors and split-folder preview.
- Context-menu prototype and the shared rename QSS definitions.
- Auxiliary GUI processes use the persisted appearance bootstrap rather than an independent hard-coded Dark palette.
- The ActionPanel toolbar keeps the native Qt overflow menu and uses a compact `…` control fixed at 28 × 26 px. The toolbar can shrink within the central panel so the overflow control stays inside its bounds.
- DragLabel uses a 2 px dashed border in strict white or black, selected from the toolbar surface luminance. The border uses the Active palette group so disabling the drag widget does not turn it gray, and it recalculates when the palette or parent changes.

Component-specific typography, spacing, geometry, icon sizes and interaction behavior are preserved. A classification's configured color is applied directly to its subfolder buttons (including their text contrast) and remains unchanged when the application switches between Dark, White, System, Windows Accent or Custom Color. A button-only display adjustment slightly increases saturation and brightness for dark classification colors, and slightly reduces both for light colors; it does not modify the saved classification color. Text contrast is recalculated against the adjusted button color. Theme accent tokens continue to style general controls and selection states; they do not override classification-colored subfolder buttons. Classification colors therefore remain user data, independent of the application theme. Semantic success/warning/danger treatments use semantic tokens, while ordinary selection and focus use accent/palette roles.

### Adjusting classification-button saturation and brightness

The four editable HSV deltas are defined near the top of `subfolder_list_mgr.py`:

```python
CLASSIFICATION_DARK_SATURATION_DELTA = 14
CLASSIFICATION_DARK_BRIGHTNESS_DELTA = 12
CLASSIFICATION_LIGHT_SATURATION_DELTA = -12
CLASSIFICATION_LIGHT_BRIGHTNESS_DELTA = -10
```

Positive values increase the corresponding HSV component; negative values reduce it. Qt's HSV saturation and value (brightness) components use a 0–255 scale, not percentages. These adjustments affect only the displayed subfolder buttons, not the saved classification color. Smaller deltas produce subtler changes.

## Stage boundaries

- **Stage 1 — Centralized infrastructure:** completed.
- **Stage 2 — Dark and White:** completed.
- **Stage 3 — Windows preferences and accent integration:** completed.
- **Stage 4 — Custom color and strict black/white contrast:** completed.
- **Stage 5 — Settings selector and persistence:** completed.
- **Stage 6 — Global adaptation of panels, dialogs, menus and controls:** completed.

No se ejecutaron pruebas.
