"""Mach-O inspection and idempotent LC_LOAD_DYLIB injection utilities."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import struct

MH_MAGIC_64 = 0xFEEDFACF
FAT_MAGIC = 0xCAFEBABE
FAT_MAGIC_64 = 0xCAFEBABF

LC_LOAD_DYLIB = 0xC
LC_LOAD_WEAK_DYLIB = 0x80000018
LC_REEXPORT_DYLIB = 0x8000001F
LC_LAZY_LOAD_DYLIB = 0x20
LC_SEGMENT_64 = 0x19

CPU_TYPE_ARM64 = 0x0100000C
CPU_SUBTYPE_ARM64_ALL = 0
CPU_SUBTYPE_ARM64E = 2
CPU_SUBTYPE_ARM64E_X1 = 12

_DYLIB_LOAD_CMDS = {
    LC_LOAD_DYLIB,
    LC_LOAD_WEAK_DYLIB,
    LC_REEXPORT_DYLIB,
    LC_LAZY_LOAD_DYLIB,
}


class MachOError(RuntimeError):
    """Raised when a Mach-O file cannot be parsed or safely modified."""


@dataclass(frozen=True)
class SliceInfo:
    """Metadata describing a single 64-bit Mach-O slice inside a binary."""

    offset: int
    size: int
    cputype: int
    cpusubtype: int
    ncmds: int
    sizeofcmds: int
    first_section_offset: int
    slack_bytes: int
    dylibs: tuple[str, ...]

    @property
    def arch_name(self) -> str:
        """Return the human-readable Apple architecture name for this slice."""
        if self.cputype == CPU_TYPE_ARM64:
            base = self.cpusubtype & 0x00FFFFFF
            if base == CPU_SUBTYPE_ARM64E:
                return "arm64e"
            if base == CPU_SUBTYPE_ARM64E_X1:
                return "arm64e.x1"
            return "arm64"
        return f"0x{self.cputype:x}"


def _align8(value: int) -> int:
    return (value + 7) & ~7


def _parse_slice(data: bytes, offset: int, size: int) -> SliceInfo:
    if offset + 32 > len(data):
        raise MachOError(f"Truncated Mach-O header at offset {offset}")

    magic, cputype, cpusubtype, _filetype, ncmds, sizeofcmds, _flags, _reserved = (
        struct.unpack_from("<IIIIIIII", data, offset)
    )
    if magic != MH_MAGIC_64:
        raise MachOError(
            f"Unsupported Mach-O magic 0x{magic:08x} at offset {offset} (only 64-bit little-endian Mach-O is supported)"
        )

    cmds_start = offset + 32
    cmds_end = cmds_start + sizeofcmds
    if cmds_end > offset + size:
        raise MachOError(f"Load commands extend past slice end at offset {offset}")

    dylibs: list[str] = []
    first_section_offset: int | None = None
    pos = cmds_start

    for _ in range(ncmds):
        if pos + 8 > cmds_end:
            raise MachOError(f"Truncated load command at file offset {pos}")
        cmd, cmdsize = struct.unpack_from("<II", data, pos)
        if cmdsize < 8 or pos + cmdsize > cmds_end:
            raise MachOError(f"Invalid load command size {cmdsize} at file offset {pos}")

        if cmd in _DYLIB_LOAD_CMDS:
            if cmdsize < 24:
                raise MachOError(f"Truncated dylib load command at file offset {pos}")
            name_offset = struct.unpack_from("<I", data, pos + 8)[0]
            if name_offset >= cmdsize:
                raise MachOError(f"Invalid dylib name offset at file offset {pos}")
            raw_name = data[pos + name_offset : pos + cmdsize]
            dylibs.append(raw_name.split(b"\x00", 1)[0].decode("utf-8", errors="replace"))
        elif cmd == LC_SEGMENT_64 and cmdsize >= 72:
            segname = data[pos + 8 : pos + 24].split(b"\x00", 1)[0].decode("ascii", errors="replace")
            nsects = struct.unpack_from("<I", data, pos + 64)[0]
            if segname == "__TEXT" and nsects > 0 and cmdsize >= 72 + 80:
                sect_offset = struct.unpack_from("<I", data, pos + 72 + 48)[0]
                if sect_offset > 0:
                    first_section_offset = (
                        sect_offset if first_section_offset is None else min(first_section_offset, sect_offset)
                    )

        pos += cmdsize

    if first_section_offset is None:
        first_section_offset = 32 + sizeofcmds

    slack = max(0, first_section_offset - (32 + sizeofcmds))
    return SliceInfo(
        offset=offset,
        size=size,
        cputype=cputype,
        cpusubtype=cpusubtype,
        ncmds=ncmds,
        sizeofcmds=sizeofcmds,
        first_section_offset=first_section_offset,
        slack_bytes=slack,
        dylibs=tuple(dylibs),
    )


def _iter_slices(data: bytes) -> list[SliceInfo]:
    if len(data) < 32:
        raise MachOError("File is too small to be a valid Mach-O binary")

    be_magic = struct.unpack_from(">I", data, 0)[0]
    if be_magic == FAT_MAGIC:
        nfat = struct.unpack_from(">I", data, 4)[0]
        if 8 + nfat * 20 > len(data):
            raise MachOError("Truncated universal Mach-O header")
        slices = []
        for idx in range(nfat):
            _cpu, _sub, offset, size, _align = struct.unpack_from(">IIIII", data, 8 + idx * 20)
            slices.append(_parse_slice(data, offset, size))
        return slices

    if be_magic == FAT_MAGIC_64:
        nfat = struct.unpack_from(">I", data, 4)[0]
        if 8 + nfat * 32 > len(data):
            raise MachOError("Truncated 64-bit universal Mach-O header")
        slices = []
        for idx in range(nfat):
            _cpu, _sub, offset, size, _align, _res = struct.unpack_from(">IIQQII", data, 8 + idx * 32)
            slices.append(_parse_slice(data, offset, size))
        return slices

    return [_parse_slice(data, 0, len(data))]


def inspect_macho(path: Path) -> list[SliceInfo]:
    """Parse a thin or universal Mach-O binary and return metadata per slice."""
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise MachOError(f"Failed to read Mach-O file {path}: {exc}") from exc
    return _iter_slices(data)


def has_dylib(path: Path, dylib_path: str) -> bool:
    """Return True if every slice in the Mach-O binary already loads dylib_path."""
    slices = inspect_macho(path)
    return bool(slices) and all(dylib_path in s.dylibs for s in slices)


def _build_load_dylib_command(dylib_path: str) -> bytes:
    encoded = dylib_path.encode("utf-8") + b"\x00"
    cmdsize = _align8(24 + len(encoded))
    header = struct.pack(
        "<IIIIII",
        LC_LOAD_DYLIB,
        cmdsize,
        24,       # name offset
        2,        # timestamp
        0x10000,  # current_version 1.0.0
        0x10000,  # compatibility_version 1.0.0
    )
    return header + encoded.ljust(cmdsize - 24, b"\x00")


def inject_load_dylib(path: Path, dylib_path: str) -> bool:
    """Inject an LC_LOAD_DYLIB command into all slices that do not already load it.

    Returns True if the binary was modified, or False if all slices already loaded it.
    """
    data = bytearray(path.read_bytes())
    slices = _iter_slices(data)
    if all(dylib_path in sl.dylibs for sl in slices):
        return False

    cmd_bytes = _build_load_dylib_command(dylib_path)
    cmdsize = len(cmd_bytes)

    for sl in slices:
        if dylib_path in sl.dylibs:
            continue
        if sl.slack_bytes < cmdsize:
            raise MachOError(
                f"Insufficient Mach-O header padding in slice at offset {sl.offset}: "
                f"need {cmdsize} bytes, have {sl.slack_bytes}"
            )
        insert_pos = sl.offset + 32 + sl.sizeofcmds
        if any(b != 0 for b in data[insert_pos : insert_pos + cmdsize]):
            raise MachOError(
                f"Expected zero-filled Mach-O header slack at file offset {insert_pos}"
            )
        data[insert_pos : insert_pos + cmdsize] = cmd_bytes
        struct.pack_into("<II", data, sl.offset + 16, sl.ncmds + 1, sl.sizeofcmds + cmdsize)

    path.write_bytes(data)
    return True
