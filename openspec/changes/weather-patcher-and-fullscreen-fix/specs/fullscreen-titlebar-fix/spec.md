# Spec Delta

## Purpose

Fixes the gray horizontal titlebar/toolbar bar shown at the top of `Weather.app` when the window enters macOS Full Screen, allowing the animated sky background to extend transparently behind the full-screen toolbar area.

## ADDED Requirements

### Requirement: Full-screen titlebar transparency
When the patched `Weather.app` is in macOS Full Screen mode, the window's titlebar and toolbar region SHALL appear transparent rather than displaying an opaque or translucent gray horizontal bar above the weather canvas.

#### Scenario: Entering Full Screen from windowed mode
- **WHEN** the user puts the patched `Weather.app` into macOS Full Screen
- **THEN** the top bar area containing the window controls and sidebar toggle does not render a solid or gray translucent backdrop strip across the detail view, and the weather background remains visible behind it

#### Scenario: Exiting Full Screen back to windowed mode
- **WHEN** the user exits macOS Full Screen back to a normal window
- **THEN** the window continues to render its transparent titlebar and sidebar cleanly without visual artifacts or missing toolbar controls

### Requirement: Full-screen toolbar backdrop clearing
The patch SHALL ensure full-screen titlebar transparency is applied independently of whether a search field exists in the window toolbar, and SHALL clear any opaque or translucent backdrop layers created by macOS in the full-screen titlebar container.

#### Scenario: Sidebar search layout without toolbar search item
- **WHEN** `Weather.app` launches with its search field in the sidebar rather than in the top toolbar
- **THEN** full-screen titlebar transparency and backdrop clearing are still applied to the main window

### Requirement: Patch idempotency and target verification
The `fullscreen-titlebar-fix` patch SHALL verify that the target bundle is `com.apple.weather` before modifying it, and re-running the patcher on an already-patched intermediate or fresh source bundle SHALL produce a valid patched bundle without duplicate hooks or load commands.

#### Scenario: Target bundle verification
- **WHEN** the `fullscreen-titlebar-fix` patch is run against a bundle whose identifier is not `com.apple.weather`
- **THEN** the patcher rejects the bundle unless explicitly overridden and reports the mismatched bundle identifier
