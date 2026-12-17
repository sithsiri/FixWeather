# FixWeather

Basically I have a friend who could not stop complaining about this gray bar that appears at the top of the Mac Weather app whenever it is placed in fullscreen. For the past few years, every single time a macOS update dropped without a fix, I would receive a screenshot with an attached message containing a lamentation of some sort.

![Weather app screenshot (has huge gray bar)](weather-app-screenshot.png)

Recently, this unnamed friend went on to make their own weather app, which I found quite cool and admirable. However, I did wish that Apple's beautiful Weather app could be just a little more perfect. So, I fixed it:

![Fixed Weather app screenshot (no gray bar!)](fixed-weather-app-screenshot.png)

This fix is confirmed working on macOS 27.2.1; however, funny enough, the bug report I also submitted recently may have been successful, as on macOS 27.3, the issue seems to have been resolved! So basically this repository is only interesting for anyone on macOS 27.2.1 or below. (If you need a fix for this, consider just updating instead of using this repository)

## What is it?

A clean-room, local macOS `.app` bundle patcher for Apple's `Weather.app` — built without redistributing any copyrighted Apple binaries or assets.

`patch_weather.py` clones your locally installed `Weather.app` to an on-device copy, compiles and injects an original AppKit runtime fix (`fullscreen-titlebar-fix`), and re-signs the copy locally. Copying is required because the original is on the Sealed System Volume (SSV).

PLEASE run anything like this ***only*** if you fully understand the risks involved. Carefully inspect the included code and patches before letting it touch your device. I have no ability to test this patch anywhere beyond my exact hardware and software versions, so the patch that works today might create a monstrosity with one Apple update next week.

It's scary out there nowadays; stay safe 🙏

## Requirements

* macOS on Apple Silicon (`arm64` / `arm64e`, I have version 27.2.1)
* Weather app (bundled with the OS, I have version 6.0)
* Python 3.10+
* Xcode Command Line Tools (`clang`, `codesign`, `ditto`, `otool`)

## Quick Start

List available patches:

```bash
python3 -B patch_weather.py --list
```

Create a patched on-device copy from `/System/Applications/Weather.app` (or `./` if working from an extracted bundle) at `~/Applications/Weather.app` (recommended to do this outside an iCloud-synced folder so macOS FileProvider does not re-attach `com.apple.FinderInfo` xattrs) or `./dist/Weather.app`:

```bash
python3 -B patch_weather.py --output ~/Applications/Weather.app --force
```

Or patch from a local extracted `Weather.app` / `Contents/` directory (such as `.`):

```bash
python3 -B patch_weather.py --source . --output ./dist/Weather.app --force
```

To inspect runtime diagnostics from the injected AppKit hook when launching the patched copy:

```bash
WEATHER_FIX_DEBUG=1 ./dist/Weather.app/Contents/MacOS/Weather
```

## How It Works

1. **Non-destructive atomic staging:** `patch_weather.py` clones `Contents/` into a temporary staging directory using `ditto`, clears Finder detritus (`xattr -cr`), applies patches, verifies the code signature, and moves the completed `.app` into `--output` only after everything succeeds.
2. **`fullscreen-titlebar-fix`:** Compiles `patches/fullscreen_titlebar/WeatherFullscreenFix.m` into `libWeatherFullscreenFix.dylib` (`arm64` + `arm64e`) inside `Contents/PlugIns/AppKitPlugin.bundle/Contents/MacOS/` and adds an idempotent `LC_LOAD_DYLIB` (`@loader_path/libWeatherFullscreenFix.dylib`) load command to `AppKitPlugin`.
3. **Runtime AppKit fix:** At load time, `WeatherFullscreenFix.m` hooks `NSWindow` / `ToolbarUI` and full-screen notifications so main Weather windows consistently set `titlebarAppearsTransparentWhenFullscreen = YES`, keep `titlebarAppearsTransparent = YES` in Full Screen, and clear full-screen `NSTitlebarContainerView` backdrop views even when Search lives in the sidebar instead of `NSToolbar`.

## Code Signing & Entitlements

Apple's `Weather.app` is signed as a platform binary with Apple-private entitlements (such as `com.apple.private.weatherd.*`, `com.apple.security.restricted-application-groups`, and `com.apple.security.app-sandbox`). On macOS with default System Integrity Protection (SIP) and AMFI:

* **`--entitlements none` (default):** Re-signs with zero embedded entitlements so the copied app runs locally without Apple's private `weatherd` Mach-lookup sandbox exceptions (which AMFI rejects on non-Apple signatures).
* **`--entitlements strip-private`:** Retains only safe non-sandbox entitlements (`network`, `files.user-selected`, `location`, `addressbook`) and strips Apple-private keys and `com.apple.security.app-sandbox`.
* **`--entitlements preserve`:** Keeps original entitlements verbatim (useful only on development/SIP-disabled environments where AMFI allows private entitlements on re-signed binaries).

## Repository Layout

* `patch_weather.py` — CLI entry point and atomic bundle cloning/orchestration
* `patcher/` — Mach-O `LC_LOAD_DYLIB` injector (`macho.py`), patch registry (`registry.py`), and bottom-up `codesign` helper (`signing.py`)
* `patches/fullscreen_titlebar/` — Objective-C AppKit fix (`WeatherFullscreenFix.m`) and patch module (`patch.py`)
* `docs/detailed-feedback-report.md` — Clean-room root-cause summary
* `tests/` — Unit and integration tests (`python3 -B -m unittest discover -s tests -v`)

## Attributions, Credits, Comments

I have to thank my aforementioned friend for giving me the idea and inspiration to do something like this.

I also note here that AI was used heavily in my learning process and to create this patch. I am quite grateful for this; I learned a lot on this project and honestly without AI I might not have even tried this.

I'm simultaneously excited and terrified at how well an LLM can read and interpret assembly; I thought that was a few years away at the very least.
