"""Patch interface and discovery registry."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol


class PatchError(RuntimeError):
    """Raised when a patch precondition or application step fails."""


@dataclass
class PatchContext:
    """Shared context passed to patch preconditions and apply hooks."""

    bundle_root: Path
    info_plist: dict
    allow_bundle_mismatch: bool = False
    verbose: bool = False
    modified_macho_paths: list[Path] = field(default_factory=list)
    modified_bundle_paths: list[Path] = field(default_factory=list)

    @property
    def bundle_id(self) -> str:
        return str(self.info_plist.get("CFBundleIdentifier", ""))


class Patch(Protocol):
    """Contract implemented by each modular patch."""

    name: str
    description: str
    enabled_by_default: bool

    def check_preconditions(self, ctx: PatchContext) -> None:
        """Raise PatchError if the target bundle is incompatible."""

    def apply(self, ctx: PatchContext) -> None:
        """Apply the patch to ctx.bundle_root in staging."""


def discover_patches() -> list[Patch]:
    """Return all registered patches in application order."""
    patches: list[Patch] = []
    try:
        from patches.fullscreen_titlebar.patch import FullscreenTitlebarPatch

        patches.append(FullscreenTitlebarPatch())
    except ImportError:
        pass
    return patches
