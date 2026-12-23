#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Adapted from tools/bootstrap.py of https://github.com/Foadsf/floss-macos-gui-mwe
# (MIT, see LICENSE.floss-macos-gui-mwe). Changed: only the tools OctaLab needs, Linux only.
"""Fetch the pinned tools of toolchain.toml into a directory, verifying SHA-256.

    bootstrap.py <tools-dir>

Creates <tools-dir>/bin with a link to each tool. Needs Linux x86_64 and Python 3.12+.
"""

from __future__ import annotations

import hashlib
import platform
import shutil
import sys
import tarfile
import tomllib
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent


def sha256(path: Path) -> str:
    with open(path, "rb") as fp:
        return hashlib.file_digest(fp, "sha256").hexdigest()


def fetch(name: str, spec: dict, tools: Path) -> Path:
    archive = tools / "downloads" / spec["url"].rsplit("/", 1)[-1]
    archive.parent.mkdir(parents=True, exist_ok=True)
    if not archive.exists() or sha256(archive) != spec["sha256"]:
        req = urllib.request.Request(spec["url"], headers={"User-Agent": "OctaLab-bundle/0.1"})
        with urllib.request.urlopen(req, timeout=300) as resp, open(archive, "wb") as fp:
            shutil.copyfileobj(resp, fp)
    got = sha256(archive)
    if got != spec["sha256"]:
        archive.unlink()
        sys.exit(f"{name}: SHA-256 mismatch\n  expected {spec['sha256']}\n  got      {got}")
    dest = tools / f"{name}-{spec['version']}"
    binary = dest / spec["bin"]
    if not binary.exists():
        with tarfile.open(archive) as tar:
            tar.extractall(dest, filter="data")
        binary.chmod(binary.stat().st_mode | 0o111)
    link = tools / "bin" / name
    link.parent.mkdir(exist_ok=True)
    link.unlink(missing_ok=True)
    link.symlink_to(binary)
    print(f"Verified {name} {spec['version']} -> {link}")
    return link


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    if (platform.system(), platform.machine()) != ("Linux", "x86_64"):
        sys.exit(f"The macOS build needs Linux x86_64, not {platform.system()} {platform.machine()}.")
    tools = Path(sys.argv[1]).resolve()
    for name, spec in tomllib.loads((HERE / "toolchain.toml").read_text(encoding="utf-8")).items():
        fetch(name, spec, tools)


if __name__ == "__main__":
    main()
