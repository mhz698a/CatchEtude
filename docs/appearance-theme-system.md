# CatchEtude appearance theme system

## Purpose

The appearance system provides five user-facing modes:

- **Dark** — built-in dark appearance, independent of Windows.
- **White** — built-in light appearance, independent of Windows.
- **System default** — select Dark or White from the Windows application light/dark preference.
- **Windows accent (Automatic)** — use the current Windows accent as the full-window background and interactive emphasis.
- **Custom color** — use a user-selected color as the full-window background and interactive emphasis.

Dark and White are platform-independent structural bases. System and Windows Accent follow Windows preferences through the native appearance controller. Custom Color applies a validated `#RRGGBB` accent to the selected Dark or White base.

## Central token contract

`theme_manager.py` is the single source of truth for shared theme primitives:

- `StructuralTokens`: window, surfaces, inputs, text hierarchy, borders, separators and tooltip colors.
- `AccentTokens`: interactive emphasis, full-canvas accent color, hover/pressed states, selection, focus and foreground colors for colored states.
- `SemanticTokens`: success, warning, danger and informational status colors.

Windows Accent and Custom Color use the exact active accent on the root window canvas and native title bar. Inner panels, controls, inputs, buttons and lists retain that accent hue but use differentiated surfaces blended toward the contrasting black/white foreground: 10% for panels, 12% for inputs, 14% for raised surfaces and 18% for buttons/lists. This preserves the full-window accent while separating components visually. Structural foreground text is recalculated against the canvas and resolves strictly to black or white. Borders and separators use a nearby shade of the accent so component boundaries remain visible. Tooltips retain the exact accent background with strict black/white text. Semantic status buttons retain their own semantic backgrounds and strict contrasting text; semantic labels without a dedicated background use the canvas's black/white foreground to remain legible.

`resolve_theme_tokens()` resolves immutable Dark/White definitions and optional accent overrides. `create_palette()` creates a Qt `QPalette`; `build_application_stylesheet()` creates the shared QSS layer; `ThemeManager.apply_to()` applies both to a Qt application or widget. Calling `ThemeManager.set_theme()` after application reapplies the palette and stylesheet to its target.

Foreground text on the primary, hover, pressed and soft accent backgrounds is calculated independently from relative luminance and resolves strictly to `#000000` or `#FFFFFF`. The text-selection highlight uses a separate, visibly contrasted shade blended toward the opposite black/white foreground, and its selected text also resolves strictly to black or white; it is never identical to the full-window accent.

## Windows integration

`windows_appearance.py` reads the current user's Windows appearance preferences without writing to the registry:

- `AppsUseLightTheme` selects the application base mode; `SystemUsesLightTheme` is the fallback.
- `Explorer\\Accent\\AccentColorMenu` supplies the Windows accent; `DwmGetColorizationColor` is the fallback.
- `WindowsAppearanceController.set_mode("system")` resolves Dark or White from the Windows app-mode preference.
- `set_mode("windows_accent")` applies the current Windows accent to the complete application canvas and updates the native title-bar background, title text contrast and window border through `pywinstyles`.
- The controller responds to `WM_SETTINGCHANGE`, `WM_THEMECHANGED`, `WM_SYSCOLORCHANGE` and `WM_DWMCOLORIZATIONCOLORCHANGED`, with debounced updates on the Qt event loop.
- Dark and White remain pinned and do not follow Windows changes.

## Custom color

`WindowsAppearanceController.choose_custom_color(parent)` opens Qt's native color picker. Canceling leaves the current selection unchanged. `set_custom_color(color)` validates and normalizes the selected value, retains the selected Dark/White structural base, and activates Custom Color mode.

The custom accent becomes the exact background color of the root application window and native title bar. Inner panels, controls, inputs, buttons and lists use differentiated surfaces derived from that accent, while tooltips keep the exact accent background. The controller updates visible and newly opened window title bars and borders through `pywinstyles`, and selects black or white title text from the color's contrast. The selected Dark/White base remains saved for when Custom Color is disabled. Semantic status tokens remain unchanged.

## Settings and persistence

`appearance_settings.py` reads and normalizes the following keys in the existing per-user `config.json`:

- `appearance_mode`: `dark`, `white`, `system`, `windows_accent` or `custom_color`.
- `custom_accent_color`: the user's canonical `#RRGGBB` selection.
- `custom_base_mode`: `dark` or `white`, used as the structural base for Custom Color.

Settings exposes the five modes, the native color picker and a color preview. Both the main process and the standalone Settings process restore the saved preference. The main window reuses its existing `QFileSystemWatcher` to apply changes saved from the separate Settings process immediately.

The general Settings form also exposes `AUTO_RESTART_ON_ERROR`, disabled by default. When enabled, the external Watchdog may relaunch CatchEtude after an unexpected main-process termination, with a hard limit of three consecutive recovery attempts. The counter is stored under the per-user AppData directory and reset after two minutes of stable runtime. The preference is read when an error occurs, so it can be changed without restarting the Watchdog. A manual restart from the tray requires explicit confirmation and is not treated as an error.

`configure_application_appearance(application, config_path)` is the shared bootstrap for auxiliary Qt processes. It applies Fusion, restores the same saved mode and attaches the central theme manager and Windows appearance controller.

On Windows 11, `pywinstyles.change_header_color()` applies the exact active accent to the title bar; `change_title_color()` uses the corresponding strict black/white foreground, and `change_border_color()` colors the native window border. The controller reapplies these colors whenever the appearance changes and when a top-level window is shown. Windows 10 retains its OS-managed title bar because `pywinstyles` does not expose arbitrary custom title-bar colors there.



## Global component adaptation

The shared QSS layer covers common Qt widgets and is now supplemented by palette-based component styles. The migration includes:

- Main status bar, classification selector, year table, subfolder metadata and pinned-folder toolbar.
- Queue delegate active-item highlight and queue progress controls.
- Pending, warning-banner, restart and crash dialogs. The Pending Files dialog uses the strict window contrast pair: its outer border and action button use `palette(window-text)`, while the button text uses `palette(window)`. Hover reverses the button pair. This produces a light border/button over a dark window and a dark border/button over a light window, including accent-based themes.
- Fast Image Viewer bottom bar and image-picker preview.
- Rename dialogs, cover-art placeholder, queue-rename errors and split-folder preview.
- Context-menu prototype and the shared rename QSS definitions.
- Auxiliary GUI processes use the persisted appearance bootstrap rather than an independent hard-coded Dark palette.
- The exact accent is reserved for the root window canvas; inner surfaces are derived slightly lighter for Dark accents and darker for light accents. The three main panels use a shared container surface; buttons and lists use a clearer/darker alternate surface; line edits and the details label use a separate input surface; the download queue, moving-file queue and status bar use the alternate surface. Disabled controls use a subdued fill, muted foreground and dashed border. The global QWidget rule no longer paints child widgets, preserving classification-button backgrounds and hover states. The year selector uses a specialized disabled-cell treatment: black text on a slightly darker surface for light palettes, and white text on a slightly lighter surface for dark palettes. The fill is derived from the active input surface so it also follows System and Custom Color modes.
- The ActionPanel toolbar keeps the native Qt overflow menu and uses a compact `…` control fixed at 28 × 26 px. The toolbar can shrink within the central panel so the overflow control stays inside its bounds.
- DragLabel uses a 2 px dashed border in strict white or black, selected from the toolbar surface luminance. The border uses the Active palette group so disabling the drag widget does not turn it gray, and it recalculates when the palette or parent changes.
- SpinBox, DoubleSpinBox, TimeEdit and DateEdit arrows use explicit white/black SVG variants. The foreground is selected by contrast against the normal, hover and pressed button backgrounds, avoiding unsupported `currentColor` inheritance in Qt's QSS SVG loader.
- The pending-movements toggle uses the same SVG carets and re-tints them when the application palette changes.
- Classification icons use a cached, theme-aware outer halo rendered with `QGraphicsBlurEffect` (7 px blur radius). The icon's original silhouette is removed from the blurred mask and the untouched icon is painted last, so the shadow stays behind the icon. Dark themes use a restrained white glow; light themes use a more visible black shadow. The `CLASSIFICATION_ICON_SHADOW` setting is exposed as a checkbox in Settings; changing it is persisted to `settings.toml` and applied to the running delegate through a debounced settings-file watcher, which waits for the external write to finish before reloading. When disabled, shadow generation is skipped entirely and cached pixmaps are released.
- The selected classification icon is outlined rather than filled. Its border is strictly black over a light list surface and white over a dark surface, calculated from the active palette; the underlying classification background remains unchanged.

Dark-mode buttons and input/list surfaces are brighter than the main canvas; White-mode surfaces are slightly darker than the window. Buttons have separate hover and pressed surface colors. The application stylesheet keeps the root window on the exact accent while allowing child widgets and classification buttons to render their own fills and hover effects. Disabled controls use a muted surface, muted text and a dashed border for a visible disabled state.

Component-specific typography, spacing, geometry, icon sizes and interaction behavior are preserved. A classification stores `background_color` for Dark themes and `background_color_light` for White/light themes. The light value is optional; when it is empty, the subfolder list uses the active theme's default surface instead of reusing the dark color. The selected value colors both the subfolder buttons and their list surface. Button-only saturation/brightness adjustments do not alter either stored color, and text contrast is recalculated against the final displayed button color. Theme accent tokens do not override classification-specific backgrounds. Semantic success/warning/danger treatments use semantic tokens, while ordinary selection and focus use accent/palette roles.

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


## Newgrounds downloader integration

The standalone `ngd_dialog.py` process reuses the Newgrounds audio downloader from the former Activitybar-SMP implementation. Its worker and extractor are isolated in `ngd_worker.py` and `ngd_extract.py`; Windows creation-time handling reuses CatchEtude's existing `wctime.py`, and its window icon is the original `assets/newgrounds.ico`.

The tray menu launches the downloader as a separate `pythonw` process, alongside Command Builder. Its destination is the root `Downloads` directory (`config.DOWNLOADS`), not a child folder, because CatchEtude's existing Downloads observer is intentionally non-recursive. The MP3 is written to a temporary `.part` file and renamed to its final `.mp3` name after completion, allowing the existing watcher to enqueue it when stable. Existing files are never overwritten; a numeric suffix is chosen when a name already exists. The dialog uses CatchEtude's saved appearance preferences.


The Newgrounds downloader uses the original Activitybar-SMP icon stored as `assets/newgrounds.ico`; the same asset is applied to the standalone window and its tray-menu action.


## Shazam desktop-audio recognition

The standalone `shazam_dialog.py` process reuses the desktop-audio recognition dialog from Activitybar-SMP. It captures the default WASAPI loopback device for ten seconds through PyAudioWPatch, writes a temporary WAV in the system temporary directory, and sends that recording to ShazamIO. The temporary recording is deleted after recognition, including when recognition fails or is cancelled.

When a track is recognized, the dialog opens a Google search for its artist and title; when there is no match, it opens the existing NoFound destination. It does not download, rename, or save audio in CatchEtude's Downloads folder. The tray menu starts it as a separate `pythonw` process and applies the same persisted appearance preferences as the main application. The original Activitybar-SMP icon is stored as `assets/shazam.ico`.
