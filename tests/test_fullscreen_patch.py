"""Integration tests for the fullscreen-titlebar-fix patch module."""

from __future__ import annotations

from pathlib import Path
import subprocess
import tempfile
import unittest

import patch_weather
from patcher.macho import has_dylib
from patcher.registry import PatchError
from patches.fullscreen_titlebar.patch import DYLIB_FILENAME, DYLIB_INSTALL_NAME


class FullscreenPatchTests(unittest.TestCase):
    def test_patch_weather_and_idempotent_rerun(self) -> None:
        src = Path(".")
        if not (src / "Contents" / "Info.plist").is_file():
            self.skipTest("Extracted Weather Contents/ not present in workspace")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            out1 = tmp_path / "Weather1.app"
            res1 = patch_weather.run_patcher(src, out1, patch_names=["fullscreen-titlebar-fix"])
            self.assertEqual(res1["patches"], ["fullscreen-titlebar-fix"])

            appkit_bin1 = out1 / "Contents/PlugIns/AppKitPlugin.bundle/Contents/MacOS/AppKitPlugin"
            dylib1 = appkit_bin1.parent / DYLIB_FILENAME
            self.assertTrue(dylib1.is_file())
            self.assertTrue(has_dylib(appkit_bin1, DYLIB_INSTALL_NAME))

            otool_out = subprocess.check_output(["otool", "-L", str(appkit_bin1)], text=True)
            self.assertIn(DYLIB_INSTALL_NAME, otool_out)

            # Re-running against the already-patched bundle must be idempotent and succeed.
            out2 = tmp_path / "Weather2.app"
            res2 = patch_weather.run_patcher(out1, out2, patch_names=["fullscreen-titlebar-fix"])
            self.assertEqual(res2["patches"], ["fullscreen-titlebar-fix"])
            appkit_bin2 = out2 / "Contents/PlugIns/AppKitPlugin.bundle/Contents/MacOS/AppKitPlugin"
            otool_out2 = subprocess.check_output(["otool", "-L", str(appkit_bin2)], text=True)
            self.assertEqual(otool_out2.count(DYLIB_INSTALL_NAME), 1)

    def test_rejects_non_weather_bundle(self) -> None:
        from tests.test_cli import _make_dummy_app

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            dummy = _make_dummy_app(tmp_path, bundle_id="com.example.OtherApp")
            out = tmp_path / "Out.app"
            with self.assertRaises(PatchError) as err:
                patch_weather.run_patcher(dummy, out, patch_names=["fullscreen-titlebar-fix"])
            self.assertIn("com.example.OtherApp", str(err.exception))


if __name__ == "__main__":
    unittest.main()
