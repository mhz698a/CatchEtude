# CatchEtude appearance theme foundation

## Purpose

This document records the contracts introduced by PR #67's first appearance stage.
The system is intended to support five user-facing modes over later stages:

- **Dark** — built-in dark appearance, independent of Windows.
- **White** — built-in light appearance, independent of Windows.
- **System default** — select Dark or White from the Windows light/dark preference.
- **Windows accent (Automatic)** — use the Windows accent color for emphasis while retaining structural surfaces.
- **Custom color** — use a user-selected color for emphasis while retaining structural surfaces.

Only the Dark and White token sets are active in this stage. The other mode identifiers are reserved and must not be presented as working options until their corresponding implementation stages are complete.

## Token contract

`theme_manager.py` is the single source of truth for theme primitives.

- `StructuralTokens` define window/surface/input backgrounds, text hierarchy, borders, separators and tooltip colors.
- `AccentTokens` define interactive emphasis, hover/pressed states, selection and focus.
- `SemanticTokens` define success, warning, danger and informational status colors.

An accent must never replace all structural colors. Later Windows/custom accent integration is limited to accent tokens; window and surface hierarchy remains intact.

## Qt integration contract

`resolve_theme_tokens()` resolves immutable definitions. `create_palette()` converts them to a `QPalette` but does not apply it automatically. `ThemeManager.apply_to()` is an explicit operation, so importing the module has no UI side effects.

Existing component-level QSS files and hard-coded widget styles remain untouched in this stage. Their migration to shared tokens is incremental and belongs to the later global-adaptation stage.

## Color contrast contract

`contrasting_text_color()` returns only `#000000` or `#FFFFFF`, selected by relative luminance. This provides the shared primitive required by Windows Accent and Custom Color modes.

## Stage boundaries

This stage creates the theme vocabulary, built-in base definitions, palette conversion and resolver API. It does not add appearance controls to Settings, detect Windows preferences, read the Windows accent, open a color picker, or migrate existing component QSS.
