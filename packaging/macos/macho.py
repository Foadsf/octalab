# SPDX-License-Identifier: MIT
# Adapted from tools/macpack/macho.py of https://github.com/Foadsf/floss-macos-gui-mwe
# (MIT, see LICENSE.floss-macos-gui-mwe). Changed: section lookup, LC_VERSION_MIN_MACOSX,
# LC_ID_DYLIB, path rewriting and code signature verification added; universal binary assembly removed.
"""Mach-O inspection without a Mac: architecture, libraries, sections, code signature."""

from __future__ import annotations

import hashlib
import plistlib
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO, Callable

MH_MAGIC_64 = 0xFEEDFACF
FAT_MAGIC = 0xCAFEBABE
CPU_NAMES = {0x01000007: "x86_64", 0x0100000C: "arm64"}
FILETYPES = {1: "object", 2: "execute", 6: "dylib", 8: "bundle", 9: "dylib_stub", 10: "dsym"}
IMAGE_TYPES = ("execute", "dylib", "bundle")  # what dyld loads, so what must be signed

LC_SEGMENT_64 = 0x19
LC_ID_DYLIB = 0x0D
LC_RPATH = 0x8000001C
LC_BUILD_VERSION = 0x32
LC_VERSION_MIN_MACOSX = 0x24
LC_CODE_SIGNATURE = 0x1D
DYLIB_COMMANDS = {0x0C, 0x80000018, 0x8000001F, 0x20, 0x80000023}  # load, weak, reexport, lazy, upward

CSMAGIC_EMBEDDED_SIGNATURE = 0xFADE0CC0
CSMAGIC_CODEDIRECTORY = 0xFADE0C02
CSMAGIC_ENTITLEMENTS = 0xFADE7171
SLOT_ENTITLEMENTS = 5
HASHES = {1: hashlib.sha1, 2: hashlib.sha256, 3: hashlib.sha256, 4: hashlib.sha384}  # 3 is sha256 cut to 20 bytes


@dataclass
class Slice:
    arch: str
    filetype: str
    offset: int = 0
    size: int = 0
    install_name: str = ""
    dylibs: list[str] = field(default_factory=list)
    rpaths: list[str] = field(default_factory=list)
    minos: tuple[int, int, int] = (0, 0, 0)
    sections: dict[tuple[str, str], tuple[int, int]] = field(default_factory=dict)  # name -> file offset, size
    signature: tuple[int, int] | None = None  # file offset in the slice, size


def _version(v: int) -> tuple[int, int, int]:
    return (v >> 16, (v >> 8) & 0xFF, v & 0xFF)


def _name(raw: bytes) -> str:
    return raw.split(b"\0", 1)[0].decode()


def _read(fp: BinaryIO, offset: int, size: int) -> bytes:
    fp.seek(offset)
    return fp.read(size)


def _parse_thin(fp: BinaryIO, base: int, size: int) -> Slice:
    head = _read(fp, base, 32)
    magic, cputype, _sub, filetype, ncmds, sizeofcmds, _flags, _res = struct.unpack("<8I", head)
    if magic != MH_MAGIC_64:
        raise ValueError(f"not a 64-bit little-endian Mach-O (magic {magic:#x})")
    s = Slice(CPU_NAMES.get(cputype, f"cpu{cputype:#x}"), FILETYPES.get(filetype, str(filetype)), base, size)
    data, off = _read(fp, base + 32, sizeofcmds), 0
    for _ in range(ncmds):
        cmd, cmdsize = struct.unpack_from("<2I", data, off)
        if cmd == LC_SEGMENT_64:
            nsects = struct.unpack_from("<I", data, off + 64)[0]
            for i in range(nsects):
                sect = off + 72 + 80 * i
                sect_size, sect_off = struct.unpack_from("<QI", data, sect + 40)
                s.sections[(_name(data[sect + 16: sect + 32]), _name(data[sect: sect + 16]))] = (sect_off, sect_size)
        elif cmd in DYLIB_COMMANDS or cmd in (LC_RPATH, LC_ID_DYLIB):
            name_off = struct.unpack_from("<I", data, off + 8)[0]
            name = _name(data[off + name_off: off + cmdsize])
            if cmd == LC_RPATH:
                s.rpaths.append(name)
            elif cmd == LC_ID_DYLIB:
                s.install_name = name
            else:
                s.dylibs.append(name)
        elif cmd == LC_BUILD_VERSION:
            s.minos = _version(struct.unpack_from("<I", data, off + 12)[0])
        elif cmd == LC_VERSION_MIN_MACOSX:
            s.minos = _version(struct.unpack_from("<I", data, off + 8)[0])
        elif cmd == LC_CODE_SIGNATURE:
            s.signature = struct.unpack_from("<2I", data, off + 8)
        off += cmdsize
    return s


def is_macho(path: Path) -> bool:
    with open(path, "rb") as fp:
        head = fp.read(8)
    if len(head) < 8:
        return False
    if struct.unpack("<I", head[:4])[0] == MH_MAGIC_64:
        return True
    # Java class files share the universal binary magic; their second word is a version above 44.
    magic, count = struct.unpack(">2I", head)
    return magic == FAT_MAGIC and 0 < count < 20


def slices(fp: BinaryIO) -> list[Slice]:
    """All architecture slices of a thin or universal Mach-O."""
    magic, count = struct.unpack(">2I", _read(fp, 0, 8))
    if magic == FAT_MAGIC:
        table = _read(fp, 8, 20 * count)
        entries = [struct.unpack_from(">5I", table, 20 * i) for i in range(count)]
        return [_parse_thin(fp, offset, size) for _cpu, _sub, offset, size, _align in entries]
    return [_parse_thin(fp, 0, fp.seek(0, 2))]



def rewrite_paths(path: Path, change: Callable[[str], str]) -> dict[str, str]:
    """Pass every library path, rpath and install name through *change*; returns what changed.

    Works in place, so a new path must not be longer than the old one. llvm-install-name-tool
    has no such limit, but it stops at LC_REEXPORT_DYLIB.
    """
    done: dict[str, str] = {}
    with open(path, "r+b") as fp:
        for s in slices(fp):
            _magic, _cpu, _sub, _type, ncmds, sizeofcmds = struct.unpack("<6I", _read(fp, s.offset, 24))
            data, off = _read(fp, s.offset + 32, sizeofcmds), 0
            for _ in range(ncmds):
                cmd, cmdsize = struct.unpack_from("<2I", data, off)
                if cmd in DYLIB_COMMANDS or cmd in (LC_RPATH, LC_ID_DYLIB):
                    start = off + struct.unpack_from("<I", data, off + 8)[0]
                    room = off + cmdsize - start
                    old = _name(data[start: off + cmdsize])
                    new = change(old)
                    if new != old:
                        if len(new.encode()) >= room:
                            raise ValueError(f"{path}: no room to change {old} to {new}")
                        fp.seek(s.offset + 32 + start)
                        fp.write(new.encode().ljust(room, b"\0"))
                        done[old] = new
                off += cmdsize
    return done


@dataclass
class Signature:
    identifier: str
    adhoc: bool
    entitlements: dict
    problems: list[str]


def check_signature(fp: BinaryIO, s: Slice) -> Signature | None:
    """Read the embedded signature of *s* and recompute every hash in it, as the macOS kernel does."""
    if s.signature is None:
        return None
    data = _read(fp, s.offset + s.signature[0], s.signature[1])
    magic, _length, count = struct.unpack_from(">3I", data, 0)
    if magic != CSMAGIC_EMBEDDED_SIGNATURE:
        return Signature("", False, {}, [f"signature magic is {magic:#x}"])
    blobs = {}
    for i in range(count):
        slot, off = struct.unpack_from(">2I", data, 12 + 8 * i)
        blob_magic, blob_len = struct.unpack_from(">2I", data, off)
        blobs[slot] = (blob_magic, data[off: off + blob_len])
    result = Signature("", False, {}, [])
    if SLOT_ENTITLEMENTS in blobs and blobs[SLOT_ENTITLEMENTS][0] == CSMAGIC_ENTITLEMENTS:
        result.entitlements = plistlib.loads(blobs[SLOT_ENTITLEMENTS][1][8:])
    directories = [b for m, b in blobs.values() if m == CSMAGIC_CODEDIRECTORY]
    if not directories:
        result.problems.append("no code directory")
    for cd in directories:
        (_m, _l, version, flags, hash_off, ident_off, n_special, n_code, limit,
         hash_size, hash_type, _platform, page_shift) = struct.unpack_from(">9I4B", cd, 0)
        if version >= 0x20300:
            limit = struct.unpack_from(">Q", cd, 56)[0] or limit
        result.identifier = _name(cd[ident_off:])
        result.adhoc = bool(flags & 0x2)
        digest_of = HASHES.get(hash_type)
        if digest_of is None:
            result.problems.append(f"unknown hash type {hash_type}")
            continue
        if limit != s.signature[0]:
            result.problems.append(f"covers {limit} bytes, the signature starts at {s.signature[0]}")
        page = 1 << page_shift if page_shift else limit
        if n_code != (limit + page - 1) // page:
            result.problems.append(f"has {n_code} page hashes for {limit} bytes")
        fp.seek(s.offset)
        bad = 0
        for i in range(n_code):
            digest = digest_of(fp.read(min(page, limit - i * page))).digest()[:hash_size]
            bad += digest != cd[hash_off + i * hash_size: hash_off + (i + 1) * hash_size]
        if bad:
            result.problems.append(f"{bad} of {n_code} page hashes do not match")
        for slot in range(1, n_special + 1):
            want = cd[hash_off - slot * hash_size: hash_off - (slot - 1) * hash_size]
            if slot in blobs and digest_of(blobs[slot][1]).digest()[:hash_size] != want:
                result.problems.append(f"hash of signature part {slot} does not match")
    return result
