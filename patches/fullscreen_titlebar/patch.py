"""fullscreen-titlebar-fix patch implementation."""

from __future__ import annotations

from pathlib import Path
import subprocess

from patcher.macho import MachOError, inject_load_dylib, inspect_macho
from patcher.registry import PatchContext, PatchError
from patcher.signing import SigningError, remove_signature

DYLIB_FILENAME = "libWeatherFullscreenFix.dylib"
DYLIB_INSTALL_NAME = f"@loader_path/{DYLIB_FILENAME}"
SOURCE_OBJC = Path(__file__).with_name("WeatherFullscreenFix.m")
APPKIT_PLUGIN_REL = Path("Contents/PlugIns/AppKitPlugin.bundle/Contents/MacOS/AppKitPlugin")


class FullscreenTitlebarPatch:
    """Fix the gray full-screen titlebar/toolbar bar in macOS Weather.app."""

    name = "fullscreen-titlebar-fix"
    description = (
        "Injects an AppKit runtime fix into AppKitPlugin.bundle to enable "
        "transparent full-screen titlebars and clear full-screen backdrop views."
    )
    enabled_by_default = True

    def check_preconditions(self, ctx: PatchContext) -> None:
        if not ctx.allow_bundle_mismatch and ctx.bundle_id != "com.apple.weather":
            raise PatchError(
                f"{self.name}: expected CFBundleIdentifier 'com.apple.weather', "
                f"found '{ctx.bundle_id or '<missing>'}' (pass --allow-bundle-mismatch to override)."
            )

        appkit_bin = ctx.bundle_root / APPKIT_PLUGIN_REL
        if not appkit_bin.is_file():
            raise PatchError(
                f"{self.name}: missing expected Catalyst plugin binary at {appkit_bin}"
            )
        if not SOURCE_OBJC.is_file():
            raise PatchError(f"{self.name}: missing Objective-C source at {SOURCE_OBJC}")

        try:
            slices = inspect_macho(appkit_bin)
        except MachOError as exc:
            raise PatchError(f"{self.name}: invalid AppKitPlugin Mach-O binary: {exc}") from exc
        if not slices:
            raise PatchError(f"{self.name}: no Mach-O slices found in {appkit_bin}")

    def apply(self, ctx: PatchContext) -> None:
        appkit_bin = ctx.bundle_root / APPKIT_PLUGIN_REL
        dylib_dest = appkit_bin.parent / DYLIB_FILENAME

        # Remove old Apple signature before adding LC_LOAD_DYLIB so header/LINKEDIT stay clean.
        try:
            remove_signature(appkit_bin)
        except SigningError as exc:
            raise PatchError(f"{self.name}: {exc}") from exc

        cmd = [
            "clang",
            "-shared",
            "-fobjc-arc",
            "-O2",
            "-Wall",
            "-Wextra",
            "-arch",
            "arm64",
            "-arch",
            "arm64e",
            "-framework",
            "AppKit",
            "-framework",
            "QuartzCore",
            "-install_name",
            DYLIB_INSTALL_NAME,
            str(SOURCE_OBJC),
            "-o",
            str(dylib_dest),
        ]
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
        if proc.returncode != 0:
            err = proc.stderr.decode("utf-8", errors="replace").strip()
            raise PatchError(f"{self.name}: clang failed building {DYLIB_FILENAME}: {err}")

        try:
            inject_load_dylib(appkit_bin, DYLIB_INSTALL_NAME)
        except MachOError as exc:
            raise PatchError(f"{self.name}: failed injecting LC_LOAD_DYLIB: {exc}") from exc

        ctx.modified_macho_paths.extend([dylib_dest, appkit_bin])
        ctx.modified_bundle_paths.append(ctx.bundle_root / "Contents/PlugIns/AppKitPlugin.bundle")
