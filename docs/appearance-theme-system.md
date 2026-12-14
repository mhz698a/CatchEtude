# CatchEtude appearance theme foundation

## Purpose

This document records the contracts introduced by PR #67's first appearance stage.
The system is intended to support five user-facing modes over later stages:

- **Dark** — built-in dark appearance, independent of Windows.
- **White** — built-in light appearance, independent of Windows.
- **System default** — select Dark or White from the Windows light/dark preference.
- **Windows accent (Automatic)** — use the Windows accent color for emphasis while retaining structural surfaces.
- **Custom color** — use a user-selected color for emphasis while retaining structural surfaces.

Dark and White are implemented as built-in, platform-independent base themes. System and Windows Accent are now backed by a Windows preference reader and live-change controller. Custom Color remains reserved for its later implementation. Dark remains the application default until the appearance selector is added in the Settings stage.

## Token contract

`theme_manager.py` is the single source of truth for theme primitives.

- `StructuralTokens` define window/surface/input backgrounds, text hierarchy, borders, separators and tooltip colors.
- `AccentTokens` define interactive emphasis, hover/pressed states, selection and focus.
- `SemanticTokens` define success, warning, danger and informational status colors.

An accent must never replace all structural colors. Later Windows/custom accent integration is limited to accent tokens; window and surface hierarchy remains intact.

## Qt integration contract

`resolve_theme_tokens()` resolves immutable definitions. `create_palette()` converts them to a `QPalette`, and `build_application_stylesheet()` creates the shared QSS layer for common Qt controls. `ThemeManager.apply_to()` applies both layers explicitly; importing the module has no UI side effects. Calling `ThemeManager.set_theme()` after applying the manager reapplies the new palette and stylesheet to the same target.

The main application, standalone Settings dialog and Command Builder now use the shared theme manager. Qt's Fusion style is selected so widget rendering consumes the application palette rather than inheriting Windows light/dark colors. Dark is active at startup. White is available through `ThemeManager(AppearanceMode.WHITE).apply_to(app)` or by switching an existing manager with `set_theme(AppearanceMode.WHITE)`.

Existing component-specific QSS and hard-coded one-off colors are intentionally preserved where they define a specialized treatment. Their migration to shared tokens is incremental and belongs to the later global-adaptation stage.

## Windows integration contract

`windows_appearance.py` reads the current user's settings without writing to the registry:

- `AppsUseLightTheme` selects the application base mode; `SystemUsesLightTheme` is used only when the app-specific value is absent.
- `Explorer\\Accent\\AccentColorMenu` supplies the Windows accent color. If unavailable, the module falls back to the DWM color returned by `DwmGetColorizationColor`.
- `WindowsAppearanceController.set_mode("system")` resolves only Dark or White from the Windows app-mode preference.
- `WindowsAppearanceController.set_mode("windows_accent")` resolves that same base mode and overlays the current Windows accent on emphasis tokens only.
- Dark and White ignore Windows changes. System and Windows Accent refresh after Windows broadcasts `WM_SETTINGCHANGE`, `WM_THEMECHANGED`, `WM_SYSCOLORCHANGE` or `WM_DWMCOLORIZATIONCOLORCHANGED`. Updates are debounced on the Qt event loop.

The controller is attached to the main application's and the standalone Settings process's `QApplication`. The selector and saved-mode wiring remain in Stage 5; until then both processes continue to start in Dark.


## Color contrast contract

`contrasting_text_color()` returns only `#000000` or `#FFFFFF`, selected by relative luminance. This provides the shared primitive required by Windows Accent and Custom Color modes.

## Stage boundaries

**Completed in Stage 1:** theme vocabulary, built-in base definitions, palette conversion and resolver API.

**Completed in Stage 2:** real application-level Dark and White palettes, shared Qt control styling, explicit runtime switching through `ThemeManager`, and use of a palette-driven Qt style in the main application and standalone Settings/Command Builder processes.

**Completed in Stage 3:** current-user Windows light/dark and accent reading, the System and Windows Accent mode resolver, native change notifications, debounced live refresh, and controller integration in the main and standalone Settings application processes.

**Still deferred:** the custom color picker, appearance controls and persistence in Settings, and systematic migration of every component-specific QSS file.
