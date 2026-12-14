# CatchEtude appearance theme foundation

## Purpose

This document records the contracts introduced by PR #67's appearance stages.
The system supports five user-facing modes:

- **Dark** — built-in dark appearance, independent of Windows.
- **White** — built-in light appearance, independent of Windows.
- **System default** — select Dark or White from the Windows light/dark preference.
- **Windows accent (Automatic)** — use the Windows accent color for emphasis while retaining structural surfaces.
- **Custom color** — use a color selected by the user for emphasis while retaining structural surfaces.

Dark and White are platform-independent structural bases. System and Windows Accent are backed by a Windows preference reader and live-change controller. Custom Color applies a selected color to emphasis tokens on top of the currently resolved Dark or White base. Dark remains the application default until the appearance selector and persistence are added in Stage 5.

## Token contract

`theme_manager.py` is the single source of truth for theme primitives.

- `StructuralTokens` define window/surface/input backgrounds, text hierarchy, borders, separators and tooltip colors.
- `AccentTokens` define interactive emphasis, hover/pressed states, selection and focus, together with foreground colors for colored states.
- `SemanticTokens` define success, warning, danger and informational status colors.

An accent must never replace structural colors. Windows and custom accent modes alter only accent tokens; window, surface, input, border and separator hierarchy remains intact.

## Qt integration contract

`resolve_theme_tokens()` resolves immutable Dark/White base definitions and can overlay a validated accent color. `create_palette()` converts the resolved tokens to a `QPalette`, and `build_application_stylesheet()` creates the shared QSS layer for common Qt controls. `ThemeManager.apply_to()` applies both layers explicitly; importing the module has no UI side effects. Calling `ThemeManager.set_theme()` after applying the manager reapplies the new palette and stylesheet to the same target.

The main application, standalone Settings dialog and Command Builder use the shared theme manager. Qt's Fusion style is selected so widget rendering consumes the application palette rather than inheriting Windows light/dark colors. Dark is active at startup. White is available through `ThemeManager(AppearanceMode.WHITE).apply_to(app)` or by switching an existing manager with `set_theme(AppearanceMode.WHITE)`.

Existing component-specific QSS and hard-coded one-off colors are intentionally preserved where they define a specialized treatment. Their migration to shared tokens is incremental and belongs to the later global-adaptation stage.

## Windows integration contract

`windows_appearance.py` reads the current user's settings without writing to the registry:

- `AppsUseLightTheme` selects the application base mode; `SystemUsesLightTheme` is used only when the app-specific value is absent.
- `Explorer\\Accent\\AccentColorMenu` supplies the Windows accent color. If unavailable, the module falls back to the DWM color returned by `DwmGetColorizationColor`.
- `WindowsAppearanceController.set_mode("system")` resolves only Dark or White from the Windows app-mode preference.
- `WindowsAppearanceController.set_mode("windows_accent")` resolves that same base mode and overlays the current Windows accent on emphasis tokens only.
- Dark and White ignore Windows changes. System and Windows Accent refresh after Windows broadcasts `WM_SETTINGCHANGE`, `WM_THEMECHANGED`, `WM_SYSCOLORCHANGE` or `WM_DWMCOLORIZATIONCOLORCHANGED`. Updates are debounced on the Qt event loop.

## Custom color contract

- `WindowsAppearanceController.choose_custom_color(parent)` opens Qt's native color picker. Canceling the dialog does not change the active mode or color.
- `set_custom_color(color)` validates the selected QColor-compatible value, normalizes it to `#RRGGBB`, stores it in the controller and activates Custom Color mode.
- `set_mode(AppearanceMode.CUSTOM_COLOR)` re-applies the stored custom color to the currently resolved Dark/White base. The optional `initial_custom_color` constructor argument is intended for the persisted value wired in Stage 5.
- Only interactive accent tokens are recolored. Structural surfaces and semantic status colors remain unchanged.
- Foreground text on the custom primary, hover, pressed, soft and selection colors is calculated independently from relative luminance and is always exactly `#000000` or `#FFFFFF`. No tinted or intermediate foreground colors are used.

## Color contrast contract

`contrasting_text_color()` returns only `#000000` or `#FFFFFF`, selected by relative luminance. Accent foregrounds are resolved separately for each colored background rather than reusing the primary color's foreground for every state.

## Stage boundaries

**Completed in Stage 1:** theme vocabulary, built-in base definitions, palette conversion and resolver API.

**Completed in Stage 2:** real application-level Dark and White palettes, shared Qt control styling, explicit runtime switching through `ThemeManager`, and use of a palette-driven Qt style in the main application and standalone Settings/Command Builder processes.

**Completed in Stage 3:** current-user Windows light/dark and accent reading, the System and Windows Accent mode resolver, native change notifications, debounced live refresh, and controller integration in the main and standalone Settings application processes.

**Completed in Stage 4:** user-selected custom accent colors, the native color picker API, validation and normalization, preservation of structural/semantic tokens, and strict black/white foreground resolution for colored states.

**Still deferred:** the appearance selector and persistence in Settings (Stage 5), and systematic migration of every component-specific QSS file (Stage 6).
