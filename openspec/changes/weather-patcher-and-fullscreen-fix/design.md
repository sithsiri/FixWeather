# Design

## Context

See `proposal.md` for motivation and `specs/` for the behavioral contract.

Analysis of the extracted macOS `Weather.app` (`com.apple.weather`, `6.0` build `1474.0.1`, SDK `macosx27.2.internal`, universal `arm64e`/`arm64e.x1`) shows:
- `Weather` is a Mac Catalyst app bridging to AppKit via `Contents/PlugIns/AppKitPlugin.bundle`.
- Inside `AppKitPlugin`, `ToolbarUI.hideTitle` sets `window.titleVisibility = .hidden` and `window.titlebarAppearsTransparent = true`, while `ToolbarUI.showTitle:` sets `titlebarAppearsTransparent = false`.
- Neither `ToolbarUI.hideTitle` nor `ToolbarUI.init` sets `NSWindow.titlebarAppearsTransparentWhenFullscreen = true` (which defaults to `false` on macOS `27.2.1` even when `titlebarAppearsTransparent` is `true`).
- The only call to `setTitlebarAppearsTransparentWhenFullscreen:YES` and the `NSTitlebarContainerView` subview backdrop-clearing loop (`setAppearance:` + `NSVisualEffectView._setClear:YES`) live inside `ToolbarSearchUI.setupWith:`, which is only invoked if `com.apple.weather.search` (`NSSearchToolbarItem`) is inserted into `NSToolbar`. In the current `Weather.app`, Search has been moved into the sidebar and `ToolbarUI.toolbarDefaultItemIdentifiers:` only includes flexible space, toggle sidebar, and tracking separator—so `ToolbarSearchUI.setupWith:` never executes.
- Additionally, on macOS `27.2.1` (Liquid Glass / Tahoe), full-screen windows move toolbar chrome into AppKit's full-screen titlebar/toolbar window (`NSToolbarFullScreenWindow` / `NSTitlebarContainerView`), which may use newer glass/backdrop views beyond `NSVisualEffectView`.

## Goals / Non-Goals

**Goals:**
- Provide a clean, reproducible CLI patcher (`patch_weather.py` using Python 3 + standard macOS tools) that stages an on-device copy of `Weather.app` in a temporary directory, applies patches, verifies signatures, and atomically moves the completed bundle to `./dist/Weather.app` (or `--output`) while keeping the git repository 100% free of Apple binaries.
- Fix the full-screen gray bar reliably across `Weather.app` builds using 100% original AppKit runtime code without relying on fragile hardcoded file offsets alone.
- Document and handle macOS code-signing, `arm64e` slice compatibility, and entitlement trade-offs transparently without weakening SIP/AMFI.
- Provide an Apple Feedback-ready root-cause & official-fix summary (`docs/apple-feedback-report.md`) suitable for submitting directly to Apple.

**Non-Goals:**
- Modifying `/System/Applications/Weather.app` on the Sealed System Volume in place.
- Bypassing SIP/AMFI protections automatically or distributing pre-patched Apple binaries.
- Fixing unrelated `Weather.app` UI issues outside the full-screen top bar.

## Decisions

### 1. Patcher Script Architecture: Python 3 CLI + Declarative Patch Registry
- **Choice:** Implement the patcher as a Python 3 script (standard library only, invoking macOS built-in tools `ditto`, `plutil`, `codesign`, `otool`, `lipo`, `install_name_tool`, `clang`) with a `patches/` directory where each patch has metadata, preconditions, and an `apply()` step.
- **Rationale:** Python 3 is ergonomic for plist parsing, subprocess orchestration, Mach-O inspection, and CLI UX, while avoiding third-party package dependencies. Standard macOS tools (`ditto` preserves symlinks/xattrs/bundles; `codesign` handles Mach-O re-signing) are already present with Xcode Command Line Tools.
- **Alternative considered:** Pure `bash` script (harder to structure preconditions, JSON/plist inspection, and Mach-O checks cleanly) or a compiled Swift CLI (requires building the patcher before running it).

### 2. Full-Screen Gray Bar Fix: Injected Objective-C/AppKit Fix Dylib into `AppKitPlugin.bundle`
- **Choice:** Compile a small universal (`arm64e` + `arm64`, or matching target slices) Objective-C dylib (e.g. `libWeatherFullscreenFix.dylib`) at patch time using `clang`, copy it into `Contents/PlugIns/AppKitPlugin.bundle/Contents/MacOS/` (or `Contents/Frameworks/`), and inject an `LC_LOAD_DYLIB` (`@loader_path/...`) load command into `AppKitPlugin.bundle/Contents/MacOS/AppKitPlugin` (using a small Mach-O `LC_LOAD_DYLIB` injector in Python or `insert_dylib` logic).
- **What the dylib does at runtime (`+load` constructor):**
  1. Observes `NSWindowDidBecomeKeyNotification`, `NSWindowWillEnterFullScreenNotification`, and `NSWindowDidEnterFullScreenNotification` (and swizzles `AppKitPlugin`'s `ToolbarUI.hideTitle` / `showTitle:` or `NSWindow.setTitlebarAppearsTransparent:`).
  2. Sets `[window setTitlebarAppearsTransparentWhenFullscreen:YES]` (when `respondsToSelector:`) and `[window setTitlebarAppearsTransparent:YES]` on main Weather windows.
  3. Walks the window's titlebar/toolbar view hierarchy—including any `NSToolbarFullScreenWindow` attached during Full Screen—to locate `NSTitlebarContainerView` / backdrop views (`NSVisualEffectView` via `_setClear:YES`, and modern macOS glass/backdrop layers if present) and neutralize opaque/gray titlebar fill/material while preserving traffic lights and sidebar toggle legibility.
- **Rationale:**
  - Hardcoded binary byte-patching (e.g. overwriting instructions in `AppKitPlugin` at `0x11364` or `0x111fc`) breaks on every minor macOS point update and cannot easily inspect the `NSToolbarFullScreenWindow` hierarchy on macOS 27.2.1.
  - Injecting into `AppKitPlugin.bundle` (which already links `AppKit.framework` and is loaded into the Weather process via `NSBundle`) avoids touching the main `Weather` Catalyst executable's stricter hardened-runtime/Swift metadata, while running natively in AppKit's coordinate/window space.
- **Alternative considered:**
  - Direct ARM64 instruction patching in `AppKitPlugin`: simpler signing footprint (no extra dylib), but brittle across OS updates and insufficient if AppKit's macOS 27.2.1 full-screen container still paints a glass/backdrop view even when `titlebarAppearsTransparentWhenFullscreen` is `YES`.
  - `DYLD_INSERT_LIBRARIES` launcher wrapper only: does not work if launching the `.app` directly from Finder/Spotlight unless wrapped or `LSEnvironment` is honored (Catalyst/hardened-runtime ignores `DYLD_INSERT_LIBRARIES` unless re-signed without hardened runtime / library validation). Including an optional `launch` / `run` helper or bundle injection covers both.

### 3. Code Signing, `arm64e`, and Private Entitlements Strategy
- **Choice:** Because `Weather.app` uses Apple-private entitlements (`com.apple.private.weatherd.*`, `com.apple.private.security.restricted-application-groups`, `com.apple.security.app-sandbox`, etc.) that Apple's AMFI rejects on non-Apple/ad-hoc signatures under default SIP:
  - Support `--entitlements strip-private` (default for ad-hoc signing on standard macOS: preserves safe sandbox/location entitlements or strips restricted `com.apple.private.*` entitlements so the binary passes `codesign` and AMFI exec checks), `--entitlements preserve` (for machines with AMFI/SIP configured to allow private entitlements on ad-hoc/self-signed builds), and `--entitlements none` (unsandboxed test mode).
  - Support `--sign <identity>` (default `-` ad-hoc) and re-sign nested bundles (`AppKitPlugin.bundle`, extensions/login items if modified) bottom-up before signing the outer `.app`.
  - Detect `arm64e` vs `arm64` slices on the host: compile the injected dylib for both `arm64` and `arm64e` (`lipo` fat dylib) or match the target binary's architectures (`arm64e` / `arm64e.x1`).

## Risks / Trade-offs

- **[Apple private entitlements & `weatherd` XPC access]** → Stripping `com.apple.private.weatherd.*` entitlements may prevent a re-signed copy from talking to `weatherd` unless SIP/AMFI allows preserved entitlements or `weatherd` permits the client. **Mitigation:** Provide explicit `--entitlements` modes (`preserve`, `strip-private`, `none`), log exact entitlements kept/stripped, and document/test launch behavior during `apply` verification.
- **[`arm64e` pointer authentication / library validation]** → Re-signing `Weather` / `AppKitPlugin` changes the CDHash and TeamID, which triggers Library Validation if the main binary retains a TeamID mismatch or `arm64e` ABI mismatch. **Mitigation:** Compile the injected dylib with matching `-arch arm64e` (or universal slice matching `AppKitPlugin`) and re-sign all modified bundles consistently with the same identity (`-` or user cert).
- **[macOS 27.2.1 full-screen window hierarchy]** → `setTitlebarAppearsTransparentWhenFullscreen:YES` alone may or may not clear the macOS 27.2.1 Liquid Glass full-screen toolbar strip if `NSToolbarFullScreenWindow` uses a new glass view class instead of `NSVisualEffectView`. **Mitigation:** Have the injected fix dylib both set `titlebarAppearsTransparentWhenFullscreen = YES` AND inspect/clear the full-screen titlebar container's backdrop views/layers dynamically (with optional debug logging via an env var like `WEATHER_FIX_DEBUG=1` to inspect view classes at runtime).
- **[Repo hygiene with existing extracted `Contents/`]** → The workspace currently contains an untracked `Contents/` directory. **Mitigation:** Add `Contents/`, `dist/`, and `build/` to `.gitignore` in the first implementation task so extracted Apple binaries are never staged or committed.
