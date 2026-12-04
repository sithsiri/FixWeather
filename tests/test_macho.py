"""Unit tests for Mach-O inspection and LC_LOAD_DYLIB injection."""

from __future__ import annotations

from pathlib import Path
import struct
import tempfile
import unittest

from patcher.macho import (
    CPU_SUBTYPE_ARM64E,
    CPU_TYPE_ARM64,
    FAT_MAGIC,
    LC_SEGMENT_64,
    MH_MAGIC_64,
    MachOError,
    has_dylib,
    inject_load_dylib,
    inspect_macho,
)


def _make_thin_macho(slack: int = 128, cpusubtype: int = CPU_SUBTYPE_ARM64E) -> bytes:
    """Create a minimal valid 64-bit Mach-O slice with one __TEXT segment."""
    sect_struct = bytearray(80)
    sect_struct[0:16] = b"__text".ljust(16, b"\x00")
    sect_struct[16:32] = b"__TEXT".ljust(16, b"\x00")

    seg_header_size = 72 + 80
    first_sect_off = 32 + seg_header_size + slack
    struct.pack_into("<I", sect_struct, 48, first_sect_off)

    seg_cmd = struct.pack(
        "<II16sQQQQIIII",
        LC_SEGMENT_64,
        seg_header_size,
        b"__TEXT".ljust(16, b"\x00"),
        0x100000000,
        0x4000,
        0,
        0x4000,
        5,
        5,
        1,
        0,
    ) + bytes(sect_struct)

    header = struct.pack(
        "<IIIIIIII",
        MH_MAGIC_64,
        CPU_TYPE_ARM64,
        cpusubtype,
        6,  # MH_DYLIB
        1,
        len(seg_cmd),
        0,
        0,
    )
    return header + seg_cmd + (b"\x00" * (slack + 64))


def _make_fat_macho(slice_a: bytes, slice_b: bytes) -> bytes:
    """Wrap two thin slices in a FAT_MAGIC universal binary."""
    off_a = 0x4000
    off_b = 0x8000
    fat_header = struct.pack(">II", FAT_MAGIC, 2)
    arch_a = struct.pack(">IIIII", CPU_TYPE_ARM64, 0x80000002, off_a, len(slice_a), 14)
    arch_b = struct.pack(">IIIII", CPU_TYPE_ARM64, 0x8000000C, off_b, len(slice_b), 14)
    buf = bytearray(off_b + len(slice_b))
    buf[0 : 8 + 40] = fat_header + arch_a + arch_b
    buf[off_a : off_a + len(slice_a)] = slice_a
    buf[off_b : off_b + len(slice_b)] = slice_b
    return bytes(buf)


class MachOTests(unittest.TestCase):
    def test_inject_universal_and_idempotency(self) -> None:
        s1 = _make_thin_macho(slack=128, cpusubtype=0x80000002)
        s2 = _make_thin_macho(slack=128, cpusubtype=0x8000000C)
        fat = _make_fat_macho(s1, s2)
        dylib = "@loader_path/libWeatherFullscreenFix.dylib"

        with tempfile.TemporaryDirectory() as tmp:
            bin_path = Path(tmp) / "AppKitPlugin"
            bin_path.write_bytes(fat)

            slices = inspect_macho(bin_path)
            self.assertEqual(len(slices), 2)
            self.assertEqual([s.arch_name for s in slices], ["arm64e", "arm64e.x1"])
            self.assertFalse(has_dylib(bin_path, dylib))

            changed = inject_load_dylib(bin_path, dylib)
            self.assertTrue(changed)
            self.assertTrue(has_dylib(bin_path, dylib))

            changed_again = inject_load_dylib(bin_path, dylib)
            self.assertFalse(changed_again)

            updated = inspect_macho(bin_path)
            self.assertEqual([s.ncmds for s in updated], [2, 2])
            self.assertEqual([s.dylibs for s in updated], [(dylib,), (dylib,)])

    def test_insufficient_slack_raises(self) -> None:
        thin = _make_thin_macho(slack=16)
        with tempfile.TemporaryDirectory() as tmp:
            bin_path = Path(tmp) / "TightBinary"
            bin_path.write_bytes(thin)
            with self.assertRaises(MachOError):
                inject_load_dylib(bin_path, "@loader_path/libWeatherFullscreenFix.dylib")

    def test_invalid_magic_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "NotMachO"
            bad.write_bytes(b"NOT_A_MACHO_FILE" * 4)
            with self.assertRaises(MachOError):
                inspect_macho(bad)


if __name__ == "__main__":
    unittest.main()
