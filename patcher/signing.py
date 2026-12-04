"""Bottom-up macOS code-signing and entitlement management utilities."""

from __future__ import annotations

from pathlib import Path
import plistlib
import subprocess
import tempfile

ENTITLEMENT_MODES = ("strip-private", "preserve", "none")

# Only retain non-restricted entitlements safe for local ad-hoc/third-party re-signing.
# Note: com.apple.security.app-sandbox is excluded here because Weather.app's sandbox
# depends on Apple-private Mach-lookup exceptions (com.apple.weatherd.*) that AMFI
# rejects on non-Apple signatures; keeping app-sandbox without them blocks startup.
_ALLOWED_PUBLIC_ENTITLEMENTS = {
    "com.apple.security.network.client",
    "com.apple.security.network.server",
    "com.apple.security.files.user-selected.read-only",
    "com.apple.security.files.user-selected.read-write",
    "com.apple.security.files.downloads.read-only",
    "com.apple.security.files.downloads.read-write",
    "com.apple.security.personal-information.location",
    "com.apple.security.personal-information.addressbook",
}


class SigningError(RuntimeError):
    """Raised when codesign inspection, signing, or verification fails."""


def _run(cmd: list[str]) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)


def extract_entitlements(target: Path) -> dict | None:
    """Extract embedded XML entitlements from a signed Mach-O or bundle, if any."""
    proc = _run(["codesign", "-d", "--entitlements", "-", "--xml", str(target)])
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    try:
        parsed = plistlib.loads(proc.stdout)
    except Exception:
        return None
    return parsed if isinstance(parsed, dict) else None


def filter_entitlements(entitlements: dict, mode: str) -> tuple[dict | None, list[str]]:
    """Filter entitlements according to mode, returning (kept_dict_or_none, stripped_keys)."""
    if mode == "none":
        return None, sorted(entitlements.keys())
    if mode == "preserve":
        return dict(entitlements), []
    if mode != "strip-private":
        raise SigningError(f"Unsupported entitlement mode: {mode}")

    kept: dict = {}
    stripped: list[str] = []
    for key, value in entitlements.items():
        if key in _ALLOWED_PUBLIC_ENTITLEMENTS:
            kept[key] = value
        else:
            stripped.append(key)
    return (kept if kept else None), sorted(stripped)


def remove_signature(target: Path) -> None:
    """Strip an existing Mach-O code signature if present (no-op if unsigned)."""
    proc = _run(["codesign", "--remove-signature", str(target)])
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        if "not signed at all" not in err.lower():
            raise SigningError(f"Failed to remove signature on {target}: {err}")


def sign_target(
    target: Path,
    identity: str = "-",
    entitlements: dict | None = None,
    preserve_identifier: str | None = None,
) -> None:
    """Code-sign a single Mach-O file or bundle."""
    cmd = ["codesign", "--force", "--sign", identity]
    if preserve_identifier:
        cmd.extend(["--identifier", preserve_identifier])

    tmp_plist: Path | None = None
    try:
        if entitlements:
            with tempfile.NamedTemporaryFile("wb", suffix=".plist", delete=False) as tf:
                plistlib.dump(entitlements, tf)
                tmp_plist = Path(tf.name)
            cmd.extend(["--entitlements", str(tmp_plist)])
        cmd.append(str(target))
        proc = _run(cmd)
        if proc.returncode != 0:
            err = proc.stderr.decode("utf-8", errors="replace").strip()
            raise SigningError(f"codesign failed for {target}: {err}")
    finally:
        if tmp_plist and tmp_plist.exists():
            tmp_plist.unlink(missing_ok=True)


def _find_nested_bundles(bundle_root: Path) -> list[Path]:
    """Return nested bundles (.app, .appex, .bundle, .framework, .xpc) sorted deepest-first."""
    suffixes = {".app", ".appex", ".bundle", ".framework", ".xpc"}
    contents = bundle_root / "Contents"
    found: list[Path] = []
    if not contents.exists():
        return found
    for path in contents.rglob("*"):
        if path.is_dir() and path.suffix in suffixes:
            found.append(path)
    found.sort(key=lambda p: len(p.parts), reverse=True)
    return found


def resign_bundle_bottom_up(
    bundle_root: Path,
    identity: str = "-",
    entitlements_mode: str = "strip-private",
    extra_macho_paths: list[Path] | None = None,
) -> dict[str, list[str]]:
    """Re-sign modified binaries, nested bundles bottom-up, and the outer bundle.

    Returns a summary mapping target names to any stripped entitlement keys.
    """
    stripped_summary: dict[str, list[str]] = {}

    for macho in extra_macho_paths or []:
        if macho.exists():
            sign_target(macho, identity=identity)

    for nested in _find_nested_bundles(bundle_root):
        raw_ent = extract_entitlements(nested)
        kept: dict | None = None
        if raw_ent:
            kept, stripped = filter_entitlements(raw_ent, entitlements_mode)
            if stripped:
                stripped_summary[nested.name] = stripped
        sign_target(nested, identity=identity, entitlements=kept)

    outer_ent = extract_entitlements(bundle_root)
    outer_kept: dict | None = None
    if outer_ent:
        outer_kept, stripped = filter_entitlements(outer_ent, entitlements_mode)
        if stripped:
            stripped_summary[bundle_root.name] = stripped

    sign_target(bundle_root, identity=identity, entitlements=outer_kept)
    return stripped_summary


def verify_bundle_signature(bundle_root: Path) -> None:
    """Run strict deep codesign verification on a bundle."""
    proc = _run(["codesign", "--verify", "--deep", "--strict", "--verbose=2", str(bundle_root)])
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise SigningError(f"Signature verification failed for {bundle_root}: {err}")
