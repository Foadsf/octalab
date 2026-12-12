# SPDX-License-Identifier: GPL-3.0-or-later
"""Discover unmodified GNU Octave installations and OctaLink vendor checkout.

Mirrors freecad-nxstyle's zero-fork discovery architecture:
- Finds vanilla GNU Octave across Windows, Linux, and macOS without modifying it.
- Explicit --octave / OCTALAB_OCTAVE overrides never silently fall back.
- Locates vendor/octalink (git submodule) or an installed octalink package.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

VERSION_RE = re.compile(r"GNU Octave.*?version\s+(\d+)\.(\d+)(?:\.(\d+))?", re.IGNORECASE)
PATH_VERSION_RE = re.compile(r"Octave[-_ ]?(\d+)\.(\d+)(?:\.(\d+))?", re.IGNORECASE)

PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_ROOT.parent


@dataclass(frozen=True)
class OctaveInstall:
    cli_exe: Path
    gui_exe: Path | None
    version: tuple[int, int, int] | None

    @property
    def version_str(self) -> str:
        return ".".join(map(str, self.version)) if self.version else "unknown"

    @property
    def profile_tag(self) -> str:
        if self.version:
            return f"{self.version[0]}.{self.version[1]}"
        return "default"


def _clean_env() -> dict[str, str]:
    env = dict(os.environ)
    for key in (
        "OCTAVE_SITE_INITFILE",
        "OCTAVE_VERSION_INITFILE",
        "OCTAVE_INITFILE",
        "OCTAVE_HISTFILE",
    ):
        env.pop(key, None)
    return env


def version_from_output(text: str) -> tuple[int, int, int] | None:
    m = VERSION_RE.search(text)
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0))


def version_from_path(exe: Path) -> tuple[int, int, int] | None:
    for part in (exe.name, *exe.parts[::-1][:4]):
        m = PATH_VERSION_RE.search(part)
        if m:
            return (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0))
    return None


def probe_octave_version(cli_exe: Path) -> tuple[int, int, int] | None:
    try:
        out = subprocess.run(
            [str(cli_exe), "--version"],
            capture_output=True,
            text=True,
            timeout=15,
            env=_clean_env(),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        found = version_from_output(out.stdout + "\n" + out.stderr)
        if found:
            return found
    except (OSError, subprocess.SubprocessError):
        pass
    return version_from_path(cli_exe)


def _sibling_gui(cli_exe: Path) -> Path | None:
    names = ("octave-gui.exe", "octave.exe") if os.name == "nt" else ("octave-gui", "octave")
    for name in names:
        cand = cli_exe.parent / name
        if cand.is_file() and cand.resolve() != cli_exe.resolve():
            return cand
    return None


def _windows_registry_dirs() -> list[Path]:
    dirs: list[Path] = []
    if os.name != "nt":
        return dirs
    try:
        import winreg
    except ImportError:
        return dirs
    roots = [
        (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    for hive, subkey in roots:
        try:
            key = winreg.OpenKey(hive, subkey)
        except OSError:
            continue
        with key:
            for i in range(winreg.QueryInfoKey(key)[0]):
                try:
                    name = winreg.EnumKey(key, i)
                    with winreg.OpenKey(key, name) as entry:
                        disp, _ = winreg.QueryValueEx(entry, "DisplayName")
                        if "octave" not in str(disp).lower():
                            continue
                        loc, _ = winreg.QueryValueEx(entry, "InstallLocation")
                        if loc:
                            dirs.append(Path(str(loc)))
                except OSError:
                    continue
    return dirs


def _candidate_cli_paths() -> list[Path]:
    candidates: list[Path] = []
    seen: set[str] = set()

    def add(p: Path | None) -> None:
        if not p:
            return
        try:
            resolved = p.resolve()
        except OSError:
            resolved = p
        key = str(resolved).lower() if os.name == "nt" else str(resolved)
        if key not in seen and resolved.is_file():
            seen.add(key)
            candidates.append(resolved)

    for exe_name in ("octave-cli", "octave"):
        found = shutil.which(exe_name)
        if found:
            add(Path(found))

    if os.name == "nt":
        roots: list[Path] = []
        for var in ("LOCALAPPDATA", "ProgramFiles", "ProgramFiles(x86)"):
            val = os.environ.get(var)
            if val:
                roots.append(Path(val))
        roots.append(Path.home() / "AppData" / "Local")
        roots.append(Path("C:/Octave"))
        roots.extend(_windows_registry_dirs())

        patterns = (
            "Programs/GNU Octave/Octave-*/mingw64/bin/octave-cli.exe",
            "GNU Octave/Octave-*/mingw64/bin/octave-cli.exe",
            "GNU Octave/Octave-*/bin/octave-cli.exe",
            "Octave-*/mingw64/bin/octave-cli.exe",
            "mingw64/bin/octave-cli.exe",
            "bin/octave-cli.exe",
        )
        for root in roots:
            if not root.exists():
                continue
            for pat in patterns:
                for hit in sorted(root.glob(pat), reverse=True):
                    add(hit)
    elif sys.platform == "darwin":
        for p in (
            "/opt/homebrew/bin/octave-cli",
            "/usr/local/bin/octave-cli",
            "/Applications/Octave.app/Contents/Resources/usr/bin/octave-cli",
        ):
            add(Path(p))
    else:
        for p in ("/usr/bin/octave-cli", "/usr/local/bin/octave-cli", "/snap/bin/octave"):
            add(Path(p))

    return candidates


def discover_octaves(explicit: str | Path | None = None) -> list[OctaveInstall]:
    """Return discovered GNU Octave installs, newest version first.

    If *explicit* (or OCTALAB_OCTAVE) is provided, only that path is checked;
    it never silently falls back to another install.
    """
    override = explicit or os.environ.get("OCTALAB_OCTAVE") or os.environ.get("OCTALINK_OCTAVE")
    if override:
        raw = shutil.which(str(override)) or str(override)
        p = Path(raw)
        if not p.is_file():
            return []
        return [OctaveInstall(cli_exe=p.resolve(), gui_exe=_sibling_gui(p.resolve()), version=probe_octave_version(p.resolve()))]

    installs = [
        OctaveInstall(cli_exe=c, gui_exe=_sibling_gui(c), version=probe_octave_version(c))
        for c in _candidate_cli_paths()
    ]
    installs.sort(key=lambda inst: inst.version or (0, 0, 0), reverse=True)
    return installs


def find_octalink_dir() -> Path | None:
    """Locate the unmodified vendor/octalink submodule (or sibling checkout)."""
    for cand in (
        REPO_ROOT / "vendor" / "octalink",
        PACKAGE_ROOT / "vendor" / "octalink",
        REPO_ROOT.parent / "octalink",
    ):
        if (cand / "octalink_gui.py").is_file() and (cand / "mvp_editor.py").is_file():
            return cand.resolve()
    return None


def find_octc_dir() -> Path | None:
    """Locate the unmodified vendor/octc submodule (or sibling checkout)."""
    for cand in (
        REPO_ROOT / "vendor" / "octc",
        PACKAGE_ROOT / "vendor" / "octc",
        REPO_ROOT.parent / "octc",
    ):
        if (cand / "CMakeLists.txt").is_file() and (cand / "src" / "main.cpp").is_file():
            return cand.resolve()
    return None
