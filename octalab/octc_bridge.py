# SPDX-License-Identifier: GPL-3.0-or-later
"""Integration bridge for `octc` (https://github.com/Foadsf/octc).

Provides MATLAB Compiler (`mcc`) and MATLAB Coder (`codegen`) capabilities on
top of unmodified GNU Octave + `octc`:
- Zero-fork discovery: explicit override -> isolated OctaLab tools dir ->
  vendor/octc build tree -> system PATH.
- Verified SHA-256 release installer into `%LOCALAPPDATA%/OctaLab/tools/octc/`
  (never touches the user's global PATH or vanilla Octave).
- Translators for MATLAB `mcc` and `codegen` flags into `octc build` / `emit-c`.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from octalab.discovery import REPO_ROOT, find_octc_dir
from octalab.profile import default_profiles_root

OCTC_RELEASES_API = "https://api.github.com/repos/Foadsf/octc/releases/latest"
OCTC_TAG_API = "https://api.github.com/repos/Foadsf/octc/releases/tags/{tag}"

OCTC_TARGETS: tuple[str, ...] = (
    "native",
    "windows-x64",
    "windows-arm64",
    "windows-x86",
    "linux-x64",
    "linux-arm64",
    "linux-armv7",
    "linux-riscv64",
    "macos-arm64",
    "macos-x64",
    "all",
)

OCTC_OPT_LEVELS: tuple[str, ...] = ("-O2", "-O3", "-O1", "-O0", "-Os")
OCTC_COMPILERS: tuple[str, ...] = ("auto", "bundled", "zig", "clang", "gcc", "cl")


@dataclass(frozen=True)
class OctcInstall:
    exe: Path
    version: str
    source: str


@dataclass(frozen=True)
class OctcRunResult:
    ok: bool
    returncode: int
    command: list[str]
    stdout: str
    stderr: str
    output_path: str = ""


def tools_octc_dir() -> Path:
    return default_profiles_root() / "tools" / "octc"


def _octc_exe_name() -> str:
    return "octc.exe" if os.name == "nt" else "octc"


def _probe_octc_version(exe: Path) -> str:
    try:
        out = subprocess.run(
            [str(exe), "--version"],
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        txt = (out.stdout + "\n" + out.stderr).strip()
        m = re.search(r"v?\d+\.\d+(?:\.\d+)?", txt)
        if m:
            return m.group(0)
        first = txt.splitlines()[0].strip() if txt else ""
        return first or "installed"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def discover_octc(explicit: str | Path | None = None) -> OctcInstall | None:
    """Discover an unmodified `octc` binary. Explicit overrides never fall back."""
    override = explicit or os.environ.get("OCTALAB_OCTC") or os.environ.get("OCTC_BIN")
    if override:
        raw = shutil.which(str(override)) or str(override)
        p = Path(raw)
        if not p.is_file():
            return None
        resolved = p.resolve()
        return OctcInstall(exe=resolved, version=_probe_octc_version(resolved), source="explicit")

    exe_name = _octc_exe_name()
    candidates: list[tuple[Path, str]] = [
        (tools_octc_dir() / exe_name, "octalab-profile-tools"),
    ]
    sub = find_octc_dir()
    if sub:
        for rel in (
            f"build/{exe_name}",
            f"build/Release/{exe_name}",
            f"build/RelWithDebInfo/{exe_name}",
            exe_name,
        ):
            candidates.append((sub / rel, "vendor-submodule-build"))

    which = shutil.which("octc")
    if which:
        candidates.append((Path(which), "PATH"))

    for cand, src in candidates:
        if cand.is_file():
            resolved = cand.resolve()
            return OctcInstall(exe=resolved, version=_probe_octc_version(resolved), source=src)
    return None


def platform_asset_name() -> str:
    """Map current OS + CPU architecture to the official Foadsf/octc release asset name."""
    sys_name = sys.platform
    arch = platform.machine().lower()
    is_arm64 = arch in ("arm64", "aarch64")
    is_x64 = arch in ("amd64", "x86_64", "x64")

    if sys_name == "win32":
        return "octc-windows-arm64.exe" if is_arm64 else "octc-windows-x64.exe"
    if sys_name == "darwin":
        return "octc-macos-arm64" if is_arm64 else "octc-macos-x64"
    if is_arm64:
        return "octc-linux-arm64"
    if arch.startswith("riscv64"):
        return "octc-linux-riscv64"
    if arch.startswith("arm"):
        return "octc-linux-armv7"
    if is_x64:
        return "octc-linux-x64"
    return "octc-linux-x64"


def _http_get_bytes(url: str, timeout: float = 120.0) -> bytes:
    headers = {"User-Agent": "OctaLab-octc-installer/0.1"}
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token and url.startswith("https://api.github.com/"):
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _download_file(url: str, dest: Path, progress_cb: Callable[[int, int], None] | None = None) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "OctaLab-octc-installer/0.1"})
    with urllib.request.urlopen(req, timeout=300.0) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        with open(dest, "wb") as out:
            while True:
                chunk = resp.read(262144)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                if progress_cb:
                    progress_cb(done, total)


def install_octc_release(
    tag: str = "latest",
    dest_dir: Path | None = None,
    progress_cb: Callable[[int, int], None] | None = None,
) -> OctcInstall:
    """Download and SHA-256-verify the official Foadsf/octc monolithic binary."""
    asset_name = platform_asset_name()
    api_url = OCTC_RELEASES_API if tag == "latest" else OCTC_TAG_API.format(tag=tag)
    try:
        meta = json.loads(_http_get_bytes(api_url, timeout=30.0).decode("utf-8"))
        rel_tag = str(meta.get("tag_name", tag))
        assets = {a["name"]: a["browser_download_url"] for a in meta.get("assets", [])}
    except urllib.error.HTTPError as exc:
        if exc.code != 403:
            raise
        # Fallback to direct GitHub release download URLs (never API rate-limited).
        rel_tag = tag
        base = (
            "https://github.com/Foadsf/octc/releases/latest/download"
            if tag == "latest"
            else f"https://github.com/Foadsf/octc/releases/download/{tag}"
        )
        assets = {
            asset_name: f"{base}/{asset_name}",
            "SHA256SUMS": f"{base}/SHA256SUMS",
        }

    if asset_name not in assets:
        raise RuntimeError(f"Release {rel_tag} has no asset named {asset_name}.")

    expected_sha: str | None = None
    if "SHA256SUMS" in assets:
        sums_txt = _http_get_bytes(assets["SHA256SUMS"], timeout=30.0).decode("utf-8", errors="replace")
        for line in sums_txt.splitlines():
            parts = line.strip().split()
            if len(parts) >= 2 and parts[-1].lstrip("*") == asset_name:
                expected_sha = parts[0].lower()
                break

    target_dir = (dest_dir or tools_octc_dir()).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    final_exe = target_dir / _octc_exe_name()

    fd, tmp_name = tempfile.mkstemp(prefix="octc-dl-", dir=str(target_dir))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        _download_file(assets[asset_name], tmp_path, progress_cb=progress_cb)
        if expected_sha:
            h = hashlib.sha256()
            with open(tmp_path, "rb") as f:
                for chunk in iter(lambda: f.read(1048576), b""):
                    h.update(chunk)
            actual = h.hexdigest().lower()
            if actual != expected_sha:
                raise RuntimeError(
                    f"SHA-256 mismatch for {asset_name}: expected {expected_sha}, got {actual}"
                )
        if os.name != "nt":
            tmp_path.chmod(tmp_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        os.replace(tmp_path, final_exe)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)

    return OctcInstall(exe=final_exe, version=_probe_octc_version(final_exe) or rel_tag, source="octalab-profile-tools")


def _exec_octc(
    install: OctcInstall,
    args: list[str],
    cwd: Path | None = None,
    timeout: float = 300.0,
) -> OctcRunResult:
    cmd = [str(install.exe), *args]
    proc = subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return OctcRunResult(
        ok=(proc.returncode == 0),
        returncode=proc.returncode,
        command=cmd,
        stdout=proc.stdout,
        stderr=proc.stderr,
    )


def run_octc_raw(
    args: list[str],
    *,
    install: OctcInstall | None = None,
    cwd: Path | None = None,
    timeout: float = 300.0,
) -> OctcRunResult:
    inst = install or discover_octc()
    if inst is None:
        return OctcRunResult(
            ok=False,
            returncode=127,
            command=["octc", *args],
            stdout="",
            stderr=(
                "octc binary not found. Install it into OctaLab's isolated tools directory with:\n"
                "  python launch_octalab.py --install-octc\n"
                "or pass --octc PATH / set OCTALAB_OCTC."
            ),
        )
    return _exec_octc(inst, args, cwd=cwd, timeout=timeout)


def build_octc_args(
    source_file: str | Path,
    *,
    mode: str = "build",
    output: str | Path | None = None,
    target: str = "native",
    opt: str = "-O2",
    cc: str = "auto",
    include_dirs: list[str | Path] | None = None,
    gui: bool | None = None,
    windowed: bool = False,
    debug_info: bool = False,
    keep_c: bool = False,
    dynamic: bool = False,
    extra_args: list[str] | None = None,
) -> tuple[list[str], str]:
    """Build exact `octc` CLI arguments and predicted primary output path."""
    src = Path(source_file)
    args: list[str] = [mode, str(src)]
    out_str = ""

    if mode == "emit-c":
        out_path = Path(output) if output else src.with_suffix(".c")
        args.extend(["-o", str(out_path)])
        out_str = str(out_path)
    elif mode == "build":
        if output:
            out_path = Path(output)
            args.extend(["-o", str(out_path)])
            out_str = str(out_path)
        else:
            suffix = ".exe" if (target == "native" and os.name == "nt") or target.startswith("windows-") else ""
            out_str = str(src.with_suffix(suffix))
        if target and target != "native":
            args.extend(["--target", target])
        if opt:
            args.append(opt)
        if cc and cc != "auto":
            args.extend(["--cc", cc])
        if gui is True:
            args.append("--gui")
        elif gui is False:
            args.append("--no-gui")
        if windowed:
            args.append("--windowed")
        if debug_info:
            args.extend(["-g", "--line"])
        if keep_c:
            args.append("--keep")
        if dynamic:
            args.append("--dynamic")
    elif mode == "run":
        if opt:
            args.append(opt)
        if cc and cc != "auto":
            args.extend(["--cc", cc])

    for inc in include_dirs or []:
        args.extend(["-I", str(inc)])

    if extra_args:
        args.extend(extra_args)

    return args, out_str


def translate_mcc_args(raw_args: list[str], cwd: Path) -> tuple[list[str], str]:
    """Translate MATLAB Compiler (`mcc`) syntax into `octc build` arguments.

    Supports:
      mcc -m prog.m [-o appname] [-d outdir] [-I dir] [--target t] [-O3]
      mcc -e prog.m   (Windows GUI-subsystem / --windowed standalone executable)
    """
    source: str | None = None
    out_name: str | None = None
    out_dir: str | None = None
    windowed = False
    include_dirs: list[str] = []
    target = "native"
    opt = "-O2"
    cc = "auto"
    extra: list[str] = []

    i = 0
    while i < len(raw_args):
        tok = raw_args[i]
        if tok in ("-m", "-R", "-v"):
            if tok == "-v":
                extra.append("-v")
            i += 1
        elif tok == "-e":
            windowed = True
            i += 1
        elif tok == "-o" and i + 1 < len(raw_args):
            out_name = raw_args[i + 1]
            i += 2
        elif tok == "-d" and i + 1 < len(raw_args):
            out_dir = raw_args[i + 1]
            i += 2
        elif tok == "-I" and i + 1 < len(raw_args):
            include_dirs.append(raw_args[i + 1])
            i += 2
        elif tok in ("-t", "--target") and i + 1 < len(raw_args):
            target = raw_args[i + 1]
            i += 2
        elif tok == "--cc" and i + 1 < len(raw_args):
            cc = raw_args[i + 1]
            i += 2
        elif tok in ("-O0", "-O1", "-O2", "-O3", "-Os"):
            opt = tok
            i += 1
        elif tok.startswith("-"):
            extra.append(tok)
            i += 1
        else:
            if source is None:
                source = tok
            else:
                extra.append(tok)
            i += 1

    if not source:
        raise ValueError("mcc: specify a .m source file, e.g. mcc('-m', 'prog.m').")

    src_path = Path(source)
    if not src_path.is_absolute():
        cand = cwd / src_path
        if not cand.exists() and cand.suffix == "":
            cand = cand.with_suffix(".m")
        src_path = cand

    output_path: Path | None = None
    suffix = ".exe" if (target == "native" and os.name == "nt") or target.startswith("windows-") else ""
    if out_dir or out_name:
        base_dir = (cwd / out_dir) if out_dir and not Path(out_dir).is_absolute() else (Path(out_dir) if out_dir else src_path.parent)
        base_dir.mkdir(parents=True, exist_ok=True)
        fname = out_name or src_path.stem
        if suffix and not fname.lower().endswith(suffix) and target != "all":
            fname += suffix
        output_path = base_dir / fname

    return build_octc_args(
        src_path,
        mode="build",
        output=output_path,
        target=target,
        opt=opt,
        cc=cc,
        include_dirs=include_dirs,
        windowed=windowed,
        extra_args=extra,
    )


def translate_codegen_args(raw_args: list[str], cwd: Path) -> tuple[list[str], str, bool]:
    """Translate MATLAB Coder (`codegen`) syntax into `octc emit-c` or `octc build`.

    Supports:
      codegen prog.m                    -> emits standalone C11 prog.c
      codegen prog.m -o out.c           -> emits standalone C11 out.c
      codegen prog.m -config:exe        -> builds native standalone executable
      codegen prog.m -report            -> emits C11 and signals IDE to open generated C
    """
    source: str | None = None
    output: str | None = None
    mode = "emit-c"
    want_report = False
    target = "native"
    opt = "-O2"
    include_dirs: list[str] = []
    extra: list[str] = []

    i = 0
    while i < len(raw_args):
        tok = raw_args[i]
        if tok == "-config:exe":
            mode = "build"
            i += 1
        elif tok in ("-config:lib", "-config:c", "-c"):
            mode = "emit-c"
            i += 1
        elif tok == "-report":
            want_report = True
            i += 1
        elif tok == "-o" and i + 1 < len(raw_args):
            output = raw_args[i + 1]
            i += 2
        elif tok == "-I" and i + 1 < len(raw_args):
            include_dirs.append(raw_args[i + 1])
            i += 2
        elif tok in ("-t", "--target") and i + 1 < len(raw_args):
            target = raw_args[i + 1]
            i += 2
        elif tok in ("-O0", "-O1", "-O2", "-O3", "-Os"):
            opt = tok
            i += 1
        elif tok.startswith("-"):
            extra.append(tok)
            i += 1
        else:
            if source is None:
                source = tok
            else:
                extra.append(tok)
            i += 1

    if not source:
        raise ValueError("codegen: specify a .m file, e.g. codegen('prog.m') or codegen('prog.m', '-config:exe').")

    src_path = Path(source)
    if not src_path.is_absolute():
        cand = cwd / src_path
        if not cand.exists() and cand.suffix == "":
            cand = cand.with_suffix(".m")
        src_path = cand

    out_path: Path | None = None
    if output:
        p = Path(output)
        out_path = p if p.is_absolute() else (cwd / p)

    args, predicted = build_octc_args(
        src_path,
        mode=mode,
        output=out_path,
        target=target,
        opt=opt,
        include_dirs=include_dirs,
        extra_args=extra,
    )
    return args, predicted, want_report
