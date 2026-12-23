#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check a finished OctaLab-<version>-macos-<arch> without a Mac.

    check_dist.py FILE --arch arm64|x86_64 --version 0.1.2 --min-macos 15.0
                  --prefix DIR --build-root DIR [--unpack DIR] [--manifest FILE]

Reads the executable the way macOS does: architecture, minimum macOS version, libraries,
code signature with all its hashes, embedded payload. Then unpacks the payload with the rules
of octalab_launcher.c and checks every Mach-O file in it. This cannot show that the program
runs; the verify-macos job of release.yml does that on a real Mac.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import struct
import sys
import tempfile
from pathlib import Path
from typing import BinaryIO

import macho

SFX_MAGIC = b"OCTALAB_SFX_V01\x00"
SECTION = ("__DATA", "__octalab_sfx")
SYSTEM_PREFIXES = ("/usr/lib/", "/System/Library/")
QT_WHEEL = "/site-packages/PyQt6/Qt6/"
REQUIRED = (
    "env/bin/python3",
    "env/bin/octave-cli",
    "env/bin/gnuplot",
    "octc/octc",
    "octalab/launch_octalab.py",
    "octalab/vendor/octalink/octalink_gui.py",
    "env/lib/python3.12/site-packages/PyQt6/QtWidgets.abi3.so",
    "env/lib/python3.12/site-packages/numpy/__init__.py",
    "env/lib/python3.12/site-packages/matplotlib/__init__.py",
    "env/lib/python3.12/site-packages/scipy/__init__.py",
    "env/lib/python3.12/site-packages/sympy/__init__.py",
    "env/lib/python3.12/site-packages/zstandard/__init__.py",
)


def version_tuple(text: str) -> tuple[int, int, int]:
    parts = [int(p) for p in text.split(".")]
    return tuple((parts + [0, 0])[:3])


def unpack(stream: BinaryIO, dest: Path) -> dict[str, dict]:
    """Unpack the payload stream; returns {path: {kind, mode, size, sha256 | target}}."""
    import zstandard

    entries: dict[str, dict] = {}
    # Buffered: thousands of tiny reads straight from the decompressor take many minutes.
    with io.BufferedReader(zstandard.ZstdDecompressor().stream_reader(stream), 1 << 20) as src:

        def read(n: int) -> bytes:
            out = bytearray()
            while len(out) < n:
                block = src.read(n - len(out))
                if not block:
                    raise ValueError("payload ends early")
                out += block
            return bytes(out)

        while (kind := read(1)) != b"\0":
            mode, path_len, data_len = struct.unpack("<IIQ", read(16))
            rel = read(path_len).decode("utf-8")
            if rel.startswith("/") or ".." in rel.split("/"):
                raise ValueError(f"unsafe path in payload: {rel}")
            full = dest / rel
            entry = {"kind": kind.decode(), "mode": mode}
            if kind == b"D":
                full.mkdir(parents=True, exist_ok=True)
            elif kind == b"L":
                entry["target"] = read(data_len).decode("utf-8")
                full.parent.mkdir(parents=True, exist_ok=True)
                os.symlink(entry["target"], full)
            elif kind == b"F":
                full.parent.mkdir(parents=True, exist_ok=True)
                digest = hashlib.sha256()
                left = data_len
                with open(full, "wb") as fp:
                    while left:
                        block = read(min(left, 1 << 20))
                        fp.write(block)
                        digest.update(block)
                        left -= len(block)
                full.chmod(mode & 0o777)
                entry |= {"size": data_len, "sha256": digest.hexdigest()}
            else:
                raise ValueError(f"unknown entry type {kind!r} at {rel}")
            if rel in entries:
                raise ValueError(f"{rel} is packed twice")
            entries[rel] = entry
    return entries


def missing_libraries(s: macho.Slice, path: Path, fallback: list[Path], main_dir: Path) -> list[str]:
    """Libraries dyld would not find. Weak or not, a dangling path is worth knowing."""

    def expand(name: str) -> Path | None:
        for token, base in (("@loader_path", path.parent), ("@executable_path", main_dir)):
            if name == token or name.startswith(token + "/"):
                return base / name[len(token):].lstrip("/")
        return Path(name) if name.startswith("/") else None

    missing = []
    for name in s.dylibs:
        if name.startswith(SYSTEM_PREFIXES):
            continue
        if name.startswith("@rpath/"):
            roots = [r for r in (expand(rp) for rp in s.rpaths) if r is not None]
            candidates = [r / name[len("@rpath/"):] for r in roots]
        else:
            candidates = [c for c in [expand(name)] if c is not None]
        candidates += [d / name.rsplit("/", 1)[-1] for d in fallback]
        if not any(c.exists() for c in candidates):
            missing.append(name)
    return missing


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", type=Path)
    ap.add_argument("--arch", required=True, choices=("arm64", "x86_64"))
    ap.add_argument("--version", required=True)
    ap.add_argument("--min-macos", required=True, help="exact minimum macOS version of the executable")
    ap.add_argument("--prefix", help="compiled-in install path, which no library path may name")
    ap.add_argument("--build-root", action="append", default=[], help="directory that no file may name")
    ap.add_argument("--unpack", type=Path, help="unpack here (new directory) and keep it")
    ap.add_argument("--manifest", type=Path, help="write the payload contents as JSON")
    args = ap.parse_args()
    problems: list[str] = []

    def check(ok: bool, message: str) -> None:
        if not ok:
            problems.append(message)

    # 1. The executable
    image = open(args.file, "rb")
    found = macho.slices(image)
    check(len(found) == 1, f"expected one architecture, found {[s.arch for s in found]}")
    exe = found[0]
    check(exe.arch == args.arch, f"built for {exe.arch}, not {args.arch}")
    check(exe.filetype == "execute", f"is a {exe.filetype}, not an executable")
    limit = version_tuple(args.min_macos)
    check(exe.minos == limit, f"needs macOS {exe.minos}, expected {limit}")
    check(exe.dylibs == ["/usr/lib/libSystem.B.dylib"], f"links {exe.dylibs}")
    check(not exe.rpaths, f"has rpaths {exe.rpaths}")
    signature = macho.check_signature(image, exe)
    check(signature is not None, "is not signed")
    if signature:
        check(signature.adhoc, "signature is not ad hoc")
        problems += [f"signature {p}" for p in signature.problems]
        print(f"signature: identifier={signature.identifier} entitlements={signature.entitlements}")
    print(f"executable: {exe.arch} macOS {'.'.join(map(str, exe.minos))} {args.file.stat().st_size / 1e6:.1f} MB")

    # 2. The payload
    if SECTION not in exe.sections:
        print("FAILED: no section __DATA,__octalab_sfx")
        return 1
    offset, size = exe.sections[SECTION]
    image.seek(offset)
    head = image.read(48)
    check(head[:16] == SFX_MAGIC, "payload magic is wrong")
    key = head[16:48].split(b"\0", 1)[0].decode()
    check(key.startswith(args.version + "-"), f"runtime key is {key}")
    scratch = None
    if args.unpack:
        args.unpack.mkdir(parents=True)
        root = args.unpack.resolve()
    else:
        scratch = tempfile.TemporaryDirectory(prefix="octalab-macos-")
        root = Path(scratch.name).resolve()
    entries = unpack(image, root)
    print(f"payload: {size / 1e6:.1f} MB, {len(entries)} entries, key {key}")

    for rel in REQUIRED:
        check((root / rel).is_file(), f"payload lacks {rel}")
    for rel in ("env/bin/python3", "env/bin/octave-cli", "octc/octc"):
        check(os.access(root / rel, os.X_OK), f"{rel} is not executable")
    # The default macOS file system ignores case: of two such names one would replace the other.
    lower: dict[str, str] = {}
    for rel in entries:
        other = lower.setdefault(rel.lower(), rel)
        check(other == rel, f"{rel} and {other} are one file on macOS")
    for rel, entry in entries.items():
        if entry["kind"] == "L":
            target = entry["target"]
            check(not target.startswith("/"), f"{rel} links to {target}")
            check((root / rel).exists(), f"{rel} links to {target}, which is missing")

    # A compiled-in path of the build machine is looked up on the user's Mac, where it can stall.
    roots = [b.rstrip("/").encode() for b in args.build_root]
    for rel, entry in entries.items():
        if entry["kind"] == "F" and not rel.startswith("env/conda-meta/"):
            data = (root / rel).read_bytes()
            check(not any(b in data for b in roots), f"{rel}: names the build directory")

    # 3. Every Mach-O file inside
    images = signed = incomplete = 0
    newest = ((0, 0, 0), "")
    fallback = [root / "env/lib", *sorted((root / "env/lib/octave").glob("*"))]
    for rel, entry in entries.items():
        path = root / rel
        if entry["kind"] != "F" or not entry["size"] or not macho.is_macho(path):
            continue
        with open(path, "rb") as fp:
            parts = macho.slices(fp)
            s = next((p for p in parts if p.arch == args.arch), None)
            sig = macho.check_signature(fp, s) if s else None
        if s is None:
            problems.append(f"{rel}: built for {[p.arch for p in parts]}")
            continue
        if s.filetype not in macho.IMAGE_TYPES:
            continue
        images += 1
        newest = max(newest, (s.minos, rel))
        check(s.minos <= limit, f"{rel}: needs macOS {s.minos}")
        entry["macho"] = {"minos": s.minos, "dylibs": s.dylibs, "rpaths": s.rpaths,
                          "signed": sig is not None, "entitlements": sig.entitlements if sig else {}}
        if sig is None:
            problems.append(f"{rel}: not signed")
        else:
            signed += not sig.problems
            problems += [f"{rel}: signature {p}" for p in sig.problems]
        for name in [*s.dylibs, *s.rpaths, s.install_name]:
            if args.prefix and name.startswith(args.prefix.rstrip("/") + "/"):
                problems.append(f"{rel}: names the install path: {name}")
        absent = missing_libraries(s, path, fallback, root / "env/bin")
        if QT_WHEEL in rel:
            incomplete += bool(absent)
        else:
            problems += [f"{rel}: cannot find {name}" for name in absent]
    print(f"Mach-O files inside: {images}, validly signed {signed}, "
          f"newest macOS needed {'.'.join(map(str, newest[0]))} ({newest[1]})")
    if incomplete:
        print(f"PyQt6 ships {incomplete} plugins for Qt modules it leaves out; OctaLab does not load them")
    check(images > 0, "no Mach-O files in the payload")

    if args.manifest:
        args.manifest.write_text(json.dumps(entries, indent=0, sort_keys=True), encoding="utf-8")
    if scratch:
        scratch.cleanup()
    if problems:
        print(f"FAILED: {len(problems)} problem(s)")
        for p in problems[:200]:
            print(f"  {p}")
        return 1
    print(f"OK: {args.file.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
