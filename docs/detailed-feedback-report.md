# Apple Feedback Assistant Report (Which I don't need to submit anymore because it's fixed already): Weather.app Displays a Gray Titlebar/Toolbar Bar in Full Screen

## Summary
When `Weather.app` (`com.apple.weather`, v6.0 build `1474.0.1`) enters macOS Full Screen on macOS `27.2.1` (`26B131`), a horizontal gray translucent bar renders across the top of the window directly beneath the menu bar instead of allowing the weather sky canvas to extend seamlessly behind the full-screen toolbar controls.

## Environment
* **App:** Weather `6.0` (`1474.0.1`, `com.apple.weather`, Mac Catalyst)
* **OS:** macOS `27.2.1` (`26B131`) on Apple Silicon

## Steps to Reproduce
1. Open `Weather.app` on macOS.
2. Enter Full Screen (green traffic-light button or `Control-Command-F`) while the sidebar and detail view are visible.
3. Observe the top bar directly below the menu bar.

## Expected Result
The full-screen titlebar/toolbar region should appear transparent so the animated sky background fills cleanly behind the window controls and sidebar toggle, matching windowed mode.

## Actual Result
A gray translucent horizontal strip spans the top of the window above the weather sky background across both the sidebar and detail pane.

## Root Cause Analysis (AppKitPlugin / Toolbar Lifecycle)
In `Weather.app/Contents/PlugIns/AppKitPlugin.bundle`:
1. `ToolbarUI.hideTitle` sets `window.titleVisibility = .hidden` and `window.titlebarAppearsTransparent = true`, **but does not set `window.titlebarAppearsTransparentWhenFullscreen = true`** (which defaults to `false` on `NSWindow` even when `titlebarAppearsTransparent` is `true`).
2. `setTitlebarAppearsTransparentWhenFullscreen:YES` and the `NSTitlebarContainerView` backdrop-clearing pass (`NSAppearanceNameVibrantDark` + `NSVisualEffectView._setClear:YES`) are currently coupled exclusively to `ToolbarSearchUI.setupWith:` (which accesses `searchToolBarItem.searchField.window`).
3. Because the Search field now lives inside the sidebar rather than in `NSToolbar` (`ToolbarUI.toolbarDefaultItemIdentifiers:` only registers flexible space, toggle sidebar, and tracking separator), `ToolbarSearchUI.setupWith:` never executes—leaving `titlebarAppearsTransparentWhenFullscreen` unset (`NO`) and the full-screen titlebar backdrop views uncleared.

## Suggested Fix
1. Move `window.titlebarAppearsTransparentWhenFullscreen = true` (and any required full-screen `NSTitlebarContainerView` / full-screen toolbar backdrop transparency configuration) into `ToolbarUI` window setup / `hideTitle` and `NSWindowWillEnterFullScreenNotification` handling, rather than gating it on `NSSearchToolbarItem` insertion in `ToolbarSearchUI`.
2. Ensure `Weather`'s Catalyst `UITitlebar` / SwiftUI `NavigationSplitView` toolbar configuration preserves transparent toolbar background styling across full-screen transitions.
