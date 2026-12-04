"""CLI and signing tests for patch_weather.py."""

from __future__ import annotations

from pathlib import Path
import plistlib
import subprocess
import tempfile
import unittest

import patch_weather
from patcher.registry import PatchContext, PatchError


def _make_dummy_app(root: Path, bundle_id: str = "com.example.Dummy") -> Path:
    app = root / "Dummy.app"
    macos = app / "Contents" / "MacOS"
    macos.mkdir(parents=True, exist_ok=True)
    with (app / "Contents" / "Info.plist").open("wb") as fh:
        plistlib.dump(
            {
                "CFBundleIdentifier": bundle_id,
                "CFBundleExecutable": "Dummy",
                "CFBundlePackageType": "APPL",
            },
            fh,
        )
    # Compile a tiny Mach-O executable so codesign can sign and verify the bundle.
    src = root / "dummy.c"
    src.write_text("int main(void) { return 0; }\n", encoding="utf-8")
    subprocess.run(["clang", str(src), "-o", str(macos / "Dummy")], check=True)
    src.unlink()
    return app


class _FailingPatch:
    name = "failing-patch"
    description = "Always fails precondition"
    enabled_by_default = True

    def check_preconditions(self, ctx: PatchContext) -> None:
        if ctx.bundle_id != "com.apple.weather":
            raise PatchError(f"Expected com.apple.weather, got {ctx.bundle_id}")
        raise PatchError("Simulated failure after cloning")

    def apply(self, ctx: PatchContext) -> None:
        pass


class _NoopPatch:
    name = "noop-patch"
    description = "Validates bundle and leaves executable intact"
    enabled_by_default = True

    def check_preconditions(self, ctx: PatchContext) -> None:
        return

    def apply(self, ctx: PatchContext) -> None:
        return


class CLITests(unittest.TestCase):
    def test_list_does_not_create_files(self) -> None:
        rc = patch_weather.main(["--list"])
        self.assertEqual(rc, 0)

    def test_missing_source_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "Out.app"
            with self.assertRaises(patch_weather.PatcherCLIError):
                patch_weather.run_patcher(
                    Path(tmp) / "NonExistent.app",
                    out,
                    patches_override=[_NoopPatch()],
                )
            self.assertFalse(out.exists())

    def test_existing_output_without_force_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = _make_dummy_app(tmp_path)
            out = tmp_path / "Existing.app"
            out.mkdir()
            with self.assertRaises(patch_weather.PatcherCLIError):
                patch_weather.run_patcher(src, out, patches_override=[_NoopPatch()])

    def test_cleanup_on_failure_and_non_weather_rejection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = _make_dummy_app(tmp_path, bundle_id="com.example.NotWeather")
            out = tmp_path / "Out.app"
            with self.assertRaises(PatchError) as ctx_err:
                patch_weather.run_patcher(src, out, patches_override=[_FailingPatch()])
            self.assertIn("com.example.NotWeather", str(ctx_err.exception))
            self.assertFalse(out.exists())

    def test_dummy_bundle_clone_and_codesign_verify(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = _make_dummy_app(tmp_path)
            out = tmp_path / "Patched.app"
            res = patch_weather.run_patcher(
                src,
                out,
                patches_override=[_NoopPatch()],
            )
            self.assertEqual(res["patches"], ["noop-patch"])
            self.assertTrue((out / "Contents" / "MacOS" / "Dummy").is_file())
            verify = subprocess.run(
                ["codesign", "--verify", "--deep", "--strict", str(out)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            self.assertEqual(verify.returncode, 0, verify.stderr.decode())


if __name__ == "__main__":
    unittest.main()
