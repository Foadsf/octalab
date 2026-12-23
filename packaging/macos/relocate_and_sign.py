#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Make the Mach-O files of a staged runtime relocatable and give each a valid signature.

    relocate_and_sign.py <payload-dir> --prefix PATH --install-name-tool TOOL --rcodesign TOOL

1. octave-cli finds its libraries relative to itself.
2. Library paths that name the install prefix of the conda packages become relative to the file that has them.
3. Every file without a valid signature is signed ad hoc. micromamba and step 1 and 2 change
   files, which breaks their signatures, and Apple Silicon refuses to run such a file.

Any tool failure stops the build.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import macho


def run(cmd: list) -> None:
    done = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError(f"{' '.join(map(str, cmd))} failed ({done.returncode}):\n{done.stdout}{done.stderr}")


def octave_rpaths(env: Path) -> dict[Path, list[str]]:
    versions = [p.name for p in (env / "lib/octave").iterdir() if p.is_dir() and p.name[0].isdigit()]
    if len(versions) != 1:
        raise RuntimeError(f"expected one Octave version in {env}/lib/octave, found {versions}")
    programs = [p for p in (env / "bin").glob("octave-cli*") if p.is_file() and not p.is_symlink()]
    if not programs:
        raise RuntimeError(f"no octave-cli in {env}/bin")
    wanted = ["@executable_path/../lib", f"@executable_path/../lib/octave/{versions[0]}"]
    return {p: wanted for p in programs}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("payload", type=Path)
    ap.add_argument("--prefix", required=True, help="install path compiled into <payload-dir>/env")
    ap.add_argument("--install-name-tool", required=True)
    ap.add_argument("--rcodesign", required=True)
    args = ap.parse_args()
    root = args.payload.resolve()
    rpaths = octave_rpaths(root / "env")

    def process(path: Path) -> tuple[bool, bool] | None:
        with open(path, "rb") as fp:
            parts = macho.slices(fp)
        if not any(s.filetype in macho.IMAGE_TYPES for s in parts):
            return None
        prefix = args.prefix.rstrip("/") + "/"

        def relative(name: str) -> str:
            if not name.startswith(prefix):
                return name
            return "@loader_path/" + os.path.relpath(root / "env" / name.removeprefix(prefix), path.parent)

        changed = macho.rewrite_paths(path, relative)
        for old, new in changed.items():
            print(f"{path.relative_to(root)}: {old} -> {new}")
        add = [r for r in rpaths.get(path, []) if not any(r in s.rpaths for s in parts)]
        if add:
            run([args.install_name_tool, *[a for r in add for a in ("-add_rpath", r)], path])
            print(f"{path.relative_to(root)}: added rpaths {add}")
        with open(path, "rb") as fp:
            signatures = [macho.check_signature(fp, s) for s in macho.slices(fp)]
        sign = any(sig is None or sig.problems for sig in signatures)
        if sign:
            run([args.rcodesign, "sign", path])
        return bool(changed or add), sign

    files = [Path(d) / n for d, _dirs, names in os.walk(root) for n in names]
    files = [p for p in files if p.is_file() and not p.is_symlink() and macho.is_macho(p)]
    with ThreadPoolExecutor(os.cpu_count()) as pool:
        results = [r for r in pool.map(process, files) if r]
    print(f"Mach-O files: {len(results)}, relocated {sum(r[0] for r in results)}, "
          f"signed again {sum(r[1] for r in results)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
