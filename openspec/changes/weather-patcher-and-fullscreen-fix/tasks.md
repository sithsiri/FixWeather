# Tasks

## 1. Repository Hygiene & Patcher CLI Core

- [x] 1.1 Update `.gitignore` to ignore extracted Apple bundle payloads and outputs (`Contents/`, `dist/`, `build/`, `*.app/`) and verify with `git status` that `Contents/` is no longer reported as untracked
- [x] 1.2 Implement the Mach-O `LC_LOAD_DYLIB` injector and bundle inspection utilities (`patcher/macho.py`) with unit tests verifying fat (`arm64e`/`arm64e.x1`) header parsing, idempotent `LC_LOAD_DYLIB` detection, and clean error reporting on invalid binaries
- [x] 1.3 Implement the main patcher CLI (`patch_weather.py`) supporting `--source` (default `/System/Applications/Weather.app`, also accepting an extracted bundle root), `--output` (default `./dist/Weather.app`), `--force`, `--list`, `--patch`, `--sign`, and `--entitlements` (`strip-private`, `preserve`, `none`), including atomic temporary-directory staging (`ditto` bundle cloning + cleanup on error) and precondition checks; verify with CLI tests (`--list`, missing source failure, existing output without `--force` failure, cleanup on failure, and non-Weather bundle rejection)
- [x] 1.4 Implement bottom-up `codesign` re-signing and entitlement handling in `patch_weather.py`, and verify `codesign --verify --deep --strict` passes on a patched copy produced from the local `Weather.app` bundle

## 2. Full-Screen Titlebar Transparency Fix (`fullscreen-titlebar-fix`)

- [x] 2.1 Implement the Objective-C runtime fix dylib (`patches/fullscreen_titlebar/WeatherFullscreenFix.m`) that hooks window/fullscreen notifications and `AppKitPlugin` `ToolbarUI` (`hideTitle` / `showTitle:`), sets `titlebarAppearsTransparentWhenFullscreen = YES`, and clears full-screen `NSTitlebarContainerView` / `NSToolbarFullScreenWindow` backdrop views (with optional `WEATHER_FIX_DEBUG=1` logging); verify compilation with `clang` for matching `arm64e`/`arm64` slices
- [x] 2.2 Implement the `fullscreen-titlebar-fix` patch module (`patches/fullscreen_titlebar/patch.py`) to verify `CFBundleIdentifier == "com.apple.weather"`, compile `WeatherFullscreenFix` into `Contents/PlugIns/AppKitPlugin.bundle/Contents/MacOS/`, and inject `@loader_path/libWeatherFullscreenFix.dylib` idempotently into `AppKitPlugin`; verify via `otool -L` and re-running the patcher idempotently
- [x] 2.3 Document usage, `--entitlements` / macOS signing caveats, and patch architecture in `README.md`, add a clean-room Apple Feedback submission write-up in `docs/apple-feedback-report.md`, and verify the documented `--list` and patch commands run cleanly as written

## 3. End-to-End Verification

- [x] 3.1 Run the full patcher against the local `Weather.app` bundle to produce a patched `dist/Weather.app`, verify `codesign` validity and `otool -L` load commands, launch the patched app, and verify in macOS Full Screen that the gray top bar is resolved (or capture runtime `WEATHER_FIX_DEBUG=1` diagnostics if macOS entitlement/glass behavior requires adjustment)
