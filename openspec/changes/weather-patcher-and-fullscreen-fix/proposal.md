# Proposal

## Why

Apple's macOS `Weather.app` (macOS 27.2 / Catalyst) displays a solid translucent gray titlebar/toolbar strip across the top of the window when entered into Full Screen, because `AppKitPlugin.bundle` only configures `setTitlebarAppearsTransparentWhenFullscreen:` and `NSTitlebarContainerView` backdrop clearing inside `ToolbarSearchUI`, which no longer runs now that Search lives in the sidebar rather than `NSToolbar`. Modifying and redistributing `Weather.app` directly is not legally or practically viable because the bundle contains copyrighted Apple binaries and lives on the Sealed System Volume; instead, we need a local patcher script that copies the user's installed `Weather.app`, applies clean patches, and re-signs the resulting bundle locally.

## What Changes

- Introduce a self-contained macOS `.app` bundle patcher CLI/script that takes a user-supplied local `Weather.app` (defaulting to `/System/Applications/Weather.app`), stages an on-device copy in a temporary workspace, applies declared clean-room patches, re-signs the copy, and atomically places it at a writable destination bundle (defaulting to `./dist/Weather.app`) without touching `/System/Applications/Weather.app` or storing/redistributing any Apple binaries.
- Update repository hygiene (`.gitignore`) so extracted Apple `.app` contents (`Contents/`) and generated build/output bundles are never committed.
- Implement a `fullscreen-titlebar-fix` patch using the patcher framework that ensures `Weather.app`'s full-screen window titlebar/toolbar becomes transparent instead of rendering a gray strip (setting `titlebarAppearsTransparentWhenFullscreen` and clearing full-screen titlebar/toolbar backdrop views).
- Add a clean-room Apple Feedback report (`docs/apple-feedback-report.md`) documenting the root cause and suggested official AppKit/Catalyst fix for submission to Apple without sharing proprietary binaries.

## Capabilities

### New Capabilities
- `app-bundle-patcher`: Local `.app` bundle copying, modular patch discovery/execution, verification, and macOS code re-signing without redistributing copyrighted Apple software.
- `fullscreen-titlebar-fix`: Patch module that fixes the gray full-screen top titlebar/toolbar in `Weather.app` via `AppKitPlugin` / runtime AppKit window hooks.

### Modified Capabilities
<!-- No existing capabilities exist yet. -->

## Impact

- **Repository files**: Adds patcher script(s), patch module source/build tooling (e.g., Objective-C/Swift dylib or binary patcher), documentation, and `.gitignore` exclusions for Apple bundle contents (`Contents/`) and output artifacts.
- **Target system**: Operates strictly on a user-specified or copied local `Weather.app` bundle (never mutating `/System/Applications/Weather.app` in place).
- **Dependencies & macOS constraints**: Relies on standard macOS developer/CLI tools (`ditto`, `codesign`, `clang`/`swiftc`, `install_name_tool`/Mach-O tools); re-signing a modified Apple system app requires handling private/restricted entitlements and macOS code-signing rules on the target host.
