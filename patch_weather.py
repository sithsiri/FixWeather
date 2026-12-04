#!/usr/bin/env python3
"""Local, non-destructive macOS Weather.app bundle patcher."""

from __future__ import annotations

import argparse
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile

from patcher.registry import Patch, PatchContext, PatchError, discover_patches
from patcher.signing import (
    ENTITLEMENT_MODES,
    SigningError,
    resign_bundle_bottom_up,
    verify_bundle_signature,
)

DEFAULT_SOURCE = Path("/System/Applications/Weather.app")
DEFAULT_OUTPUT = Path("dist/Weather.app")


class PatcherCLIError(RuntimeError):
    """Raised on invalid CLI arguments, paths, or bundle state."""


def resolve_contents_dir(source: Path) -> Path:
    """Validate and return the Contents/ directory for a .app bundle or extracted root."""
    if not source.exists():
        raise PatcherCLIError(f"Source path does not exist: {source}")

    contents = source if source.name == "Contents" else source / "Contents"
    info_plist_path = contents / "Info.plist"
    if not info_plist_path.is_file():
        raise PatcherCLIError(
            f"Invalid macOS app bundle at {source}: missing {info_plist_path}"
        )

    try:
        with info_plist_path.open("rb") as fh:
            info = plistlib.load(fh)
    except Exception as exc:
        raise PatcherCLIError(f"Failed to parse {info_plist_path}: {exc}") from exc

    executable = info.get("CFBundleExecutable")
    if not executable or not (contents / "MacOS" / executable).is_file():
        raise PatcherCLIError(
            f"Invalid macOS app bundle at {source}: missing Contents/MacOS/{executable or '<unknown>'}"
        )
    return contents


def _make_writable_tree(root: Path) -> None:
    subprocess.run(["chmod", "-R", "u+w", str(root)], check=True)


def _clean_bundle_detritus(root: Path) -> None:
    """Strip Finder info, .DS_Store files, and extended attributes that break codesign."""
    for ds_store in root.rglob(".DS_Store"):
        ds_store.unlink(missing_ok=True)
    subprocess.run(["xattr", "-cr", str(root)], check=True)


def clone_bundle_with_ditto(source_contents: Path, staged_bundle: Path) -> None:
    """Clone source_contents into staged_bundle/Contents preserving bundle metadata."""
    staged_contents = staged_bundle / "Contents"
    staged_contents.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["ditto", str(source_contents), str(staged_contents)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise PatcherCLIError(f"ditto failed copying {source_contents}: {err}")
    _make_writable_tree(staged_bundle)
    _clean_bundle_detritus(staged_bundle)


def select_patches(all_patches: list[Patch], requested: list[str] | None) -> list[Patch]:
    """Select requested patches (or all default-enabled patches when omitted)."""
    by_name = {p.name: p for p in all_patches}
    if not requested:
        return [p for p in all_patches if p.enabled_by_default]

    selected: list[Patch] = []
    for raw in requested:
        for name in [item.strip() for item in raw.split(",") if item.strip()]:
            if name not in by_name:
                available = ", ".join(sorted(by_name)) or "(none)"
                raise PatcherCLIError(f"Unknown patch '{name}'. Available patches: {available}")
            if by_name[name] not in selected:
                selected.append(by_name[name])
    return selected


def run_patcher(
    source: Path,
    output: Path,
    *,
    force: bool = False,
    patch_names: list[str] | None = None,
    sign_identity: str = "-",
    entitlements_mode: str = "none",
    allow_bundle_mismatch: bool = False,
    skip_verify: bool = False,
    verbose: bool = False,
    patches_override: list[Patch] | None = None,
) -> dict:
    """Clone, patch, re-sign, and atomically install the patched .app bundle."""
    source_contents = resolve_contents_dir(source.expanduser())
    output_resolved = output.expanduser().resolve()
    source_resolved = source.expanduser().resolve()

    if output_resolved == source_resolved or output_resolved == source_contents.resolve():
        raise PatcherCLIError("Output path must be different from source path; refusing in-place edit.")
    if str(output_resolved).startswith("/System/"):
        raise PatcherCLIError(f"Refusing to write inside protected /System path: {output_resolved}")

    if output_resolved.exists() and not force:
        raise PatcherCLIError(
            f"Destination already exists: {output_resolved}. Pass --force to overwrite or choose another --output."
        )

    all_patches = patches_override if patches_override is not None else discover_patches()
    selected = select_patches(all_patches, patch_names)
    if not selected:
        raise PatcherCLIError("No patches selected or registered.")

    output_resolved.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="weather-patcher-") as tmp_dir:
        staged_bundle = Path(tmp_dir) / output_resolved.name
        clone_bundle_with_ditto(source_contents, staged_bundle)

        with (staged_bundle / "Contents" / "Info.plist").open("rb") as fh:
            info_plist = plistlib.load(fh)

        ctx = PatchContext(
            bundle_root=staged_bundle,
            info_plist=info_plist,
            allow_bundle_mismatch=allow_bundle_mismatch,
            verbose=verbose,
        )

        for patch in selected:
            patch.check_preconditions(ctx)
        for patch in selected:
            patch.apply(ctx)

        _clean_bundle_detritus(staged_bundle)
        stripped_summary = resign_bundle_bottom_up(
            staged_bundle,
            identity=sign_identity,
            entitlements_mode=entitlements_mode,
            extra_macho_paths=ctx.modified_macho_paths,
        )
        if not skip_verify:
            verify_bundle_signature(staged_bundle)

        if output_resolved.exists():
            shutil.rmtree(output_resolved)
        shutil.move(str(staged_bundle), str(output_resolved))
        _clean_bundle_detritus(output_resolved)

    return {
        "source": str(source_resolved),
        "output": str(output_resolved),
        "patches": [p.name for p in selected],
        "stripped_entitlements": stripped_summary,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Clone and patch a local macOS Weather.app copy without modifying system files."
    )
    parser.add_argument(
        "--source",
        type=Path,
        default=DEFAULT_SOURCE,
        help=f"Source .app bundle or Contents/ directory (default: {DEFAULT_SOURCE})",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"Destination path for patched .app copy (default: {DEFAULT_OUTPUT})",
    )
    parser.add_argument(
        "--force",
        "-f",
        action="store_true",
        help="Overwrite destination .app if it already exists",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List available patches and exit without modifying any files",
    )
    parser.add_argument(
        "--patch",
        action="append",
        dest="patches",
        help="Specific patch name(s) to apply (default: all enabled patches)",
    )
    parser.add_argument(
        "--sign",
        default="-",
        help="codesign identity (default: '-' for ad-hoc signing)",
    )
    parser.add_argument(
        "--entitlements",
        choices=ENTITLEMENT_MODES,
        default="none",
        help="Entitlement handling when re-signing (default: none)",
    )
    parser.add_argument(
        "--allow-bundle-mismatch",
        action="store_true",
        help="Allow patching bundles whose CFBundleIdentifier is not com.apple.weather",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Print verbose diagnostics during patching and signing",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list:
        patches = discover_patches()
        if not patches:
            print("No patches registered.")
            return 0
        for p in patches:
            flag = "enabled" if p.enabled_by_default else "optional"
            print(f"{p.name} [{flag}]: {p.description}")
        return 0

    try:
        result = run_patcher(
            source=args.source,
            output=args.output,
            force=args.force,
            patch_names=args.patches,
            sign_identity=args.sign,
            entitlements_mode=args.entitlements,
            allow_bundle_mismatch=args.allow_bundle_mismatch,
            verbose=args.verbose,
        )
    except (PatcherCLIError, PatchError, SigningError, subprocess.CalledProcessError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(f"Patched bundle written to: {result['output']}")
    print(f"Applied patches: {', '.join(result['patches'])}")
    if result["stripped_entitlements"]:
        print(
            "Note: Restricted Apple-private entitlements were stripped for local re-signing "
            f"({', '.join(sorted(result['stripped_entitlements']))}). "
            "If weatherd XPC calls are denied by sandbox/AMFI, inspect --entitlements preserve / none caveats in README.md."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
