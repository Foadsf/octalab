#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""OctaLab release bundling helper (version, source staging, pinned dependency fetch).

Mirrors freecad-nxstyle's `packaging/bundle.py`:
- `version`: prints OctaLab version from `octalab/__init__.py`
- `stage <dest>`: copies clean OctaLab + unmodified `vendor/octalink` + `vendor/octc`
  (omitting `.git`, `__pycache__`, `artifacts/`, `smoke_out/`)
- `fetch-octc <platform-key> <dest-exe>`: downloads & SHA-256-verifies the official
  monolithic `Foadsf/octc` release binary for that target
- `fetch-zstd <work-dir>`: downloads & SHA-256-verifies pinned zstd 1.5.7 source tarball
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import sys
import tarfile
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

ZSTD_VERSION = "1.5.7"
ZSTD_URL = f"https://github.com/facebook/zstd/releases/download/v{ZSTD_VERSION}/zstd-{ZSTD_VERSION}.tar.gz"
ZSTD_SHA256 = "eb33e51f49a15e023950cd7825ca74a4a2b43db8354825ac24fc1b7ee09e6fa3"

OCTC_ASSETS = {
    "windows-x86_64": "octc-windows-x64.exe",
    "windows-arm64": "octc-windows-arm64.exe",
    "linux-x86_64": "octc-linux-x64",
    "linux-aarch64": "octc-linux-arm64",
    "macos-arm64": "octc-macos-arm64",
    "macos-x86_64": "octc-macos-x64",
}

OCTC_RELEASE_TAG = "v0.11.0"


def read_version() -> str:
    sys.path.insert(0, str(REPO_ROOT))
    import octalab
    return octalab.__version__


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fp:
        for chunk in iter(lambda: fp.read(1048576), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def _download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "OctaLab-bundle/0.1"})
    with urllib.request.urlopen(req, timeout=300.0) as resp, open(dest, "wb") as fp:
        shutil.copyfileobj(resp, fp, length=262144)


def cmd_stage(dest: Path) -> int:
    dest = dest.resolve()
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True, exist_ok=True)

    ignore_common = shutil.ignore_patterns(
        ".git", ".github", "__pycache__", "*.pyc", "*.pyo",
        ".pytest_cache", "artifacts", "smoke_out", "build", "dist",
        "*.tar.gz", "*.whl",
    )

    shutil.copytree(REPO_ROOT / "octalab", dest / "octalab", ignore=ignore_common)
    shutil.copy2(REPO_ROOT / "launch_octalab.py", dest / "launch_octalab.py")
    shutil.copy2(REPO_ROOT / "LICENSE", dest / "LICENSE")
    shutil.copy2(REPO_ROOT / "README.md", dest / "README.md")
    if (REPO_ROOT / "examples").is_dir():
        shutil.copytree(REPO_ROOT / "examples", dest / "examples", ignore=ignore_common)

    # Unmodified OctaLink submodule (runtime Python + examples)
    ol_src = REPO_ROOT / "vendor" / "octalink"
    if not (ol_src / "octalink_gui.py").is_file():
        raise FileNotFoundError(f"vendor/octalink submodule missing at {ol_src}")
    shutil.copytree(ol_src, dest / "vendor" / "octalink", ignore=ignore_common)

    # Keep octc metadata & examples (binary is placed separately in octc/)
    oc_src = REPO_ROOT / "vendor" / "octc"
    if oc_src.is_dir():
        oc_dst = dest / "vendor" / "octc"
        oc_dst.mkdir(parents=True, exist_ok=True)
        for item in ("LICENSE", "README.md", "CMakeLists.txt"):
            if (oc_src / item).is_file():
                shutil.copy2(oc_src / item, oc_dst / item)
        if (oc_src / "examples").is_dir():
            shutil.copytree(oc_src / "examples", oc_dst / "examples", ignore=ignore_common)
        if (oc_src / "src" / "main.cpp").is_file():
            (oc_dst / "src").mkdir(parents=True, exist_ok=True)
            shutil.copy2(oc_src / "src" / "main.cpp", oc_dst / "src" / "main.cpp")

    print(f"Staged OctaLab {read_version()} -> {dest}")
    return 0


def cmd_fetch_octc(plat: str, dest: Path) -> int:
    if plat not in OCTC_ASSETS:
        raise ValueError(f"Unknown platform '{plat}'. Expected one of: {sorted(OCTC_ASSETS)}")
    asset = OCTC_ASSETS[plat]
    base_url = f"https://github.com/Foadsf/octc/releases/download/{OCTC_RELEASE_TAG}"

    sums_req = urllib.request.Request(f"{base_url}/SHA256SUMS", headers={"User-Agent": "OctaLab-bundle/0.1"})
    with urllib.request.urlopen(sums_req, timeout=60.0) as resp:
        sums_text = resp.read().decode("utf-8", errors="replace")

    expected = None
    for line in sums_text.splitlines():
        parts = line.strip().split()
        if len(parts) >= 2 and parts[-1].lstrip("*") == asset:
            expected = parts[0].lower()
            break
    if not expected:
        raise RuntimeError(f"Could not find SHA-256 for {asset} in octc {OCTC_RELEASE_TAG} SHA256SUMS.")

    dest = dest.resolve()
    if not dest.is_file() or _sha256_file(dest) != expected:
        _download(f"{base_url}/{asset}", dest)
        actual = _sha256_file(dest)
        if actual != expected:
            dest.unlink(missing_ok=True)
            raise RuntimeError(f"SHA-256 mismatch for {asset}: expected {expected}, got {actual}")

    if os.name != "nt":
        dest.chmod(dest.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    print(f"Verified octc {OCTC_RELEASE_TAG} ({asset}) -> {dest} (sha256={expected[:16]}...)")
    return 0


def cmd_fetch_zstd(work_dir: Path) -> int:
    work_dir = work_dir.resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    tarball = work_dir / f"zstd-{ZSTD_VERSION}.tar.gz"
    if not tarball.is_file() or _sha256_file(tarball) != ZSTD_SHA256:
        _download(ZSTD_URL, tarball)
        actual = _sha256_file(tarball)
        if actual != ZSTD_SHA256:
            tarball.unlink(missing_ok=True)
            raise RuntimeError(f"zstd SHA-256 mismatch: expected {ZSTD_SHA256}, got {actual}")

    extract_dir = work_dir / f"zstd-{ZSTD_VERSION}"
    if not (extract_dir / "lib" / "zstd.h").is_file():
        with tarfile.open(tarball, "r:gz") as tf:
            members = [
                m for m in tf.getmembers()
                if m.name.startswith((f"zstd-{ZSTD_VERSION}/lib/", f"zstd-{ZSTD_VERSION}/LICENSE"))
            ]
            tf.extractall(work_dir, members=members, filter="data")
    print(f"Verified zstd {ZSTD_VERSION} sources -> {extract_dir}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if not args:
        print("Usage: bundle.py <version|stage DEST|fetch-octc PLAT DEST|fetch-zstd WORK>", file=sys.stderr)
        return 2
    cmd = args[0]
    if cmd == "version":
        print(read_version())
        return 0
    if cmd == "stage" and len(args) == 2:
        return cmd_stage(Path(args[1]))
    if cmd == "fetch-octc" and len(args) == 3:
        return cmd_fetch_octc(args[1], Path(args[2]))
    if cmd == "fetch-zstd" and len(args) == 2:
        return cmd_fetch_zstd(Path(args[1]))
    print(f"Invalid arguments: {args}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
