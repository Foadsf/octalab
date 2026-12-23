#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pack a staged runtime directory into a zstd-compressed OctaLab SFX payload.

Modes:
  1. PE/ELF overlay mode (`--stub launcher.exe --out OctaLab.exe`):
     Copies stub binary, appends zstd stream, and writes the 96-byte footer.
  2. Mach-O section mode (`--macho-section --out payload.sect`):
     Writes 48-byte header (magic + runtime_key) + zstd stream, which
     `packaging/macos/payload.S` puts into section __DATA,__octalab_sfx.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import stat
import struct
import sys
from pathlib import Path

SFX_MAGIC = b"OCTALAB_SFX_V01\x00"
SFX_FOOTER_SIZE = 96


def _iter_entries(root: Path):
    """Yield (rel_posix, kind, mode, path_or_linktarget) deterministically."""
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames.sort()
        filenames.sort()
        base = Path(dirpath)
        rel_dir = base.relative_to(root)
        if rel_dir != Path("."):
            st = os.lstat(base)
            yield (rel_dir.as_posix(), "D", stat.S_IMODE(st.st_mode), base)
        # Preserve directory symlinks (e.g. macOS QtCore.framework/Versions/Current -> A)
        kept_dirs: list[str] = []
        for dname in dirnames:
            dp = base / dname
            st = os.lstat(dp)
            if stat.S_ISLNK(st.st_mode):
                yield (dp.relative_to(root).as_posix(), "L", 0o777, os.readlink(dp))
            else:
                kept_dirs.append(dname)
        dirnames[:] = kept_dirs
        for name in filenames:
            p = base / name
            rel = p.relative_to(root).as_posix()
            st = os.lstat(p)
            if stat.S_ISLNK(st.st_mode):
                yield (rel, "L", 0o777, os.readlink(p))
            elif stat.S_ISREG(st.st_mode):
                yield (rel, "F", stat.S_IMODE(st.st_mode), p)


def pack_directory(root: Path, level: int = 15) -> tuple[bytes, int, str]:
    """Serialize *root* and compress with zstd. Returns (compressed, raw_size, sha256_prefix)."""
    import zstandard as zstd

    cctx = zstd.ZstdCompressor(level=level, threads=-1)
    hasher = hashlib.sha256()
    raw_bytes = 0

    chunks: list[bytes] = []
    stream_writer = cctx.compressobj()

    def feed(data: bytes) -> None:
        nonlocal raw_bytes
        raw_bytes += len(data)
        hasher.update(data)
        out = stream_writer.compress(data)
        if out:
            chunks.append(out)

    for rel, kind, mode, payload in _iter_entries(root):
        rel_b = rel.encode("utf-8")
        if kind == "D":
            feed(b"D" + struct.pack("<IIQ", mode, len(rel_b), 0) + rel_b)
        elif kind == "L":
            tgt_b = str(payload).encode("utf-8")
            feed(b"L" + struct.pack("<IIQ", mode, len(rel_b), len(tgt_b)) + rel_b + tgt_b)
        elif kind == "F":
            size = Path(payload).stat().st_size
            feed(b"F" + struct.pack("<IIQ", mode, len(rel_b), size) + rel_b)
            with open(payload, "rb") as fp:
                while True:
                    block = fp.read(262144)
                    if not block:
                        break
                    feed(block)

    feed(b"\x00")
    tail = stream_writer.flush(zstd.COMPRESSOBJ_FLUSH_FINISH)
    if tail:
        chunks.append(tail)

    return b"".join(chunks), raw_bytes, hasher.hexdigest()[:12]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Pack OctaLab runtime directory into a monolithic SFX executable.")
    ap.add_argument("--src", required=True, help="Staged runtime directory to pack.")
    ap.add_argument("--version", required=True, help="OctaLab version string (e.g. 0.1.0).")
    ap.add_argument("--out", required=True, help="Output executable (or Mach-O section payload).")
    ap.add_argument("--stub", help="Compiled launcher stub binary (for PE/ELF overlay mode).")
    ap.add_argument("--macho-section", action="store_true", help="Emit 48-byte header + zstd payload for the macOS section.")
    ap.add_argument("--level", type=int, default=15, help="Zstd compression level (1..19, default 15).")
    args = ap.parse_args(argv)

    src = Path(args.src).resolve()
    out = Path(args.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)

    compressed, raw_size, digest12 = pack_directory(src, level=args.level)
    runtime_key = f"{args.version}-{digest12}"[:31].encode("ascii")
    runtime_key_padded = runtime_key.ljust(32, b"\x00")

    if args.macho_section:
        with open(out, "wb") as fp:
            fp.write(SFX_MAGIC)
            fp.write(runtime_key_padded)
            fp.write(compressed)
        print(f"Mach-O section payload written: {out} ({len(compressed)/1e6:.1f} MB zstd from {raw_size/1e6:.1f} MB, key={runtime_key.decode()})")
        return 0

    if not args.stub:
        ap.error("--stub is required unless --macho-section is set.")
    stub_bytes = Path(args.stub).read_bytes()
    payload_offset = len(stub_bytes)
    footer = (
        SFX_MAGIC
        + struct.pack("<QQQ", payload_offset, len(compressed), raw_size)
        + runtime_key_padded
        + (b"\x00" * 24)
    )
    assert len(footer) == SFX_FOOTER_SIZE

    with open(out, "wb") as fp:
        fp.write(stub_bytes)
        fp.write(compressed)
        fp.write(footer)

    if os.name != "nt":
        out.chmod(out.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    print(
        f"Monolithic executable written: {out} "
        f"({out.stat().st_size/1e6:.1f} MB total, {len(compressed)/1e6:.1f} MB zstd from {raw_size/1e6:.1f} MB, key={runtime_key.decode()})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
