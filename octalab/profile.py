# SPDX-License-Identifier: GPL-3.0-or-later
"""Isolated private profile manager for OctaLab.

Directly follows freecad-nxstyle's isolation guarantee:
- Keeps all OctaLab settings, command history, figure cache, temp files,
  and private octaverc inside %LOCALAPPDATA%/OctaLab/profile-<ver>
  (or XDG_DATA_HOME / ~/Library/Application Support on Unix/macOS).
- Never modifies ~/.octaverc or the user's vanilla Octave config.
- Refuses any profile path that overlaps the vanilla Octave config folder.
- Delete the profile folder (or pass --reset-profile) and it is completely gone.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from octalab import APP_ID
from octalab.discovery import PACKAGE_ROOT


def default_profiles_root() -> Path:
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / APP_ID
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_ID
    xdg = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(xdg) / APP_ID.lower()


def _vanilla_octave_paths() -> list[Path]:
    paths = [
        Path.home() / ".octaverc",
        Path.home() / ".config" / "octave",
    ]
    if os.name == "nt":
        for var in ("APPDATA", "LOCALAPPDATA"):
            val = os.environ.get(var)
            if val:
                paths.append(Path(val) / "octave")
    return paths


def _paths_overlap(a: Path, b: Path) -> bool:
    try:
        ra, rb = a.resolve(), b.resolve()
    except OSError:
        ra, rb = a, b
    return ra == rb or rb in ra.parents or ra in rb.parents


@dataclass
class ProfilePaths:
    root: Path
    config_file: Path
    history_file: Path
    octave_histfile: Path
    figures_dir: Path
    tmp_dir: Path
    shims_dir: Path
    octaverc_file: Path
    bridge_dir: Path

    def load_settings(self) -> dict:
        if self.config_file.is_file():
            try:
                return json.loads(self.config_file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return {}
        return {}

    def save_settings(self, data: dict) -> None:
        self.config_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.config_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        tmp.replace(self.config_file)


def ensure_profile(
    version_tag: str = "default",
    custom_root: Path | None = None,
    reset: bool = False,
) -> ProfilePaths:
    """Create (or reset) an isolated profile directory and validate non-overlap."""
    root = (custom_root or (default_profiles_root() / f"profile-{version_tag}")).resolve()

    for forbidden in _vanilla_octave_paths():
        if _paths_overlap(root, forbidden):
            raise ValueError(
                f"Refusing profile path {root} because it overlaps vanilla Octave config {forbidden}."
            )

    if reset and root.exists():
        shutil.rmtree(root, ignore_errors=True)

    figures_dir = root / "figures"
    tmp_dir = root / "tmp"
    bridge_dir = root / "bridge"
    for d in (root, figures_dir, tmp_dir, bridge_dir):
        d.mkdir(parents=True, exist_ok=True)

    shims_dir = (PACKAGE_ROOT / "octave_shims").resolve()
    octaverc = root / "octalab_init.m"
    _write_private_octaverc(octaverc, shims_dir, figures_dir, bridge_dir)

    return ProfilePaths(
        root=root,
        config_file=root / "settings.json",
        history_file=root / "command_history.json",
        octave_histfile=root / "octave_history",
        figures_dir=figures_dir,
        tmp_dir=tmp_dir,
        shims_dir=shims_dir,
        octaverc_file=octaverc,
        bridge_dir=bridge_dir,
    )


def _oct_str(path: Path) -> str:
    return str(path).replace("\\", "/").replace("'", "''")


def _write_private_octaverc(
    octaverc: Path,
    shims_dir: Path,
    figures_dir: Path,
    bridge_dir: Path,
) -> None:
    content = f"""% OctaLab private isolated startup file (auto-generated).
% Vanilla ~/.octaverc is NEVER modified.
more off;
page_screen_output (false);
page_output_immediately (true);
warning ('off', 'Octave:shadowed-function');
warning ('off', 'Octave:possible-matlab-short-circuit-operator');

% Add OctaLab MATLAB-compatibility shims to the path
% Core bridge shims go first; MATLAB compatibility fallbacks go at the end so
% native GNU Octave built-ins always take precedence when available.
addpath ('{_oct_str(shims_dir)}');
if (exist ('{_oct_str(shims_dir / "compat")}', 'dir'))
  addpath ('{_oct_str(shims_dir / "compat")}', '-end');
endif
if (ispc ())
  % print.m there calls GNU Octave's print, which it can only find through this handle
  setappdata (0, 'octalab_original_print', @print);
  addpath ('{_oct_str(shims_dir / "windows")}');
endif

% Export bridge directories for OctaLab kernel & Simulink (OctaLink) integration
setenv ('OCTALAB_FIGURES_DIR', '{_oct_str(figures_dir)}');
setenv ('OCTALAB_BRIDGE_DIR', '{_oct_str(bridge_dir)}');
setenv ('OCTALAB_ACTIVE', '1');

% Prefer headless-safe graphics toolkit when capturing figures into OctaLab
try
  if (strcmp (getenv ('OCTALAB_EMBED_FIGURES'), '1'))
    __octalab_tk__ = available_graphics_toolkits ();
    if (any (strcmp (__octalab_tk__, 'qt')))
      graphics_toolkit ('qt');
    elseif (any (strcmp (__octalab_tk__, 'gnuplot')))
      warning ('off', 'Octave:gnuplot-graphics');
      graphics_toolkit ('gnuplot');
      set (0, 'defaultfigure__graphics_toolkit__', 'gnuplot');
    endif
    clear __octalab_tk__;
    set (0, 'defaultfigurevisible', 'off');
  endif
catch
end_try_catch
"""
    octaverc.write_text(content, encoding="utf-8")
