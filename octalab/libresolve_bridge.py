# SPDX-License-Identifier: GPL-3.0-or-later
"""Integration bridge for LibreSolvE (https://github.com/Foadsf/LibreSolvE).

LibreSolvE is a canonical EES (Engineering Equation Solver) superset CLI (`lse`) with
nonlinear algebraic/ODE/PDE solving, 70+ pure-managed thermophysical fluids, exact
Buckingham Pi dimensional analysis, and coherent-SI Auto-Units.

This bridge mirrors ``octalab.modelica_bridge``:
- Verified installer into OctaLab's isolated tools directory: pinned monolithic
  single-file release binary checked against its SHA-256 before activation (zero
  unpacking or external runtime required).
- Strict discovery: OCTALAB_LIBRESOLVE -> OCTALINK_LIBRESOLVE / LIBRESOLVE_HOME ->
  OctaLab tools directory -> PATH (explicit overrides never silently fall back).
- Headless execution helpers for Octave shims (`solveees`, `eesprop`, `buckinghampi`,
  `libresolve`), the Editor, Current Folder, and OctaLink's `LibreSolvE Model` block.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from octalab.discovery import find_octalink_dir
from octalab.profile import default_profiles_root

LIBRESOLVE_RELEASE = "v2.1.1"
_BASE_URL = f"https://github.com/Foadsf/LibreSolvE/releases/download/{LIBRESOLVE_RELEASE}/"


@dataclass(frozen=True)
class Asset:
    name: str
    sha256: str
    megabytes: int

    @property
    def url(self) -> str:
        return _BASE_URL + self.name


ASSETS: dict[str, Asset] = {
    "windows-x86_64": Asset("lse-win-x64.exe", "3908587974f5603f5be321f6dda22bc91c75b085ba68b08be27e6245eccdd9ab", 35),
    "windows-arm64": Asset("lse-win-arm64.exe", "76e3d13c2ec8331d17592aee74a89cfa704a690342607eaa43919a8613a1f8b1", 35),
    "linux-x86_64": Asset("lse-linux-x64", "ea3618764d0c484e9115d61954983f0ca72ff350957931670e4a07f4b19c32a0", 36),
    "linux-aarch64": Asset("lse-linux-arm64", "1a2dece12363ec935752f9330764bb9c317b411effa9cdcb3fbe80faac05a986", 35),
    "macos-arm64": Asset("lse-osx-arm64", "3d5d6259f1b79f13daff264bdb79a27b5aef1483b3fd77227c25646d0fc2ee8e", 35),
    "macos-x86_64": Asset("lse-osx-x64", "1d29348c370941fdf9053954e4bf9b99e0b23b94d7ff3e413fb1ba377e41224a", 36),
}

INSTALL_HINT = (
    "LibreSolvE CLI ('lse') is not installed. Install it into OctaLab's isolated tools directory with\n"
    "  python launch_octalab.py --install-libresolve\n"
    "or 'libresolve install' in the Command Window, or Apps -> LibreSolvE."
)


def tools_libresolve_dir() -> Path:
    return default_profiles_root() / "tools" / "libresolve"


def tools_libresolve_exe() -> Path:
    return tools_libresolve_dir() / ("lse.exe" if os.name == "nt" else "lse")


def platform_asset() -> Asset:
    """The monolithic portable `lse` CLI release asset for this computer."""
    arch = platform.machine().lower()
    arm = arch in ("arm64", "aarch64")
    if sys.platform == "win32":
        return ASSETS["windows-arm64" if arm else "windows-x86_64"]
    if sys.platform == "darwin":
        return ASSETS["macos-arm64" if arm else "macos-x86_64"]
    if sys.platform.startswith("linux") and (arm or arch in ("x86_64", "amd64")):
        return ASSETS["linux-aarch64" if arm else "linux-x86_64"]
    raise RuntimeError(f"LibreSolvE {LIBRESOLVE_RELEASE} has no prebuilt CLI binary for {sys.platform} on {platform.machine()}.")


# ----------------------------------------------------------------------
# Discovery
# ----------------------------------------------------------------------
def octalink_support():
    """OctaLink's ``libresolve_support`` module."""
    directory = find_octalink_dir()
    if directory is None or not (directory / "libresolve_support.py").is_file():
        raise FileNotFoundError("OctaLink with LibreSolvE support not found. Run: git submodule update --init")
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
    import libresolve_support

    return libresolve_support


def activate() -> None:
    """Tell OctaLink (and child Octave processes) which `lse` CLI OctaLab uses."""
    override = os.environ.get("OCTALAB_LIBRESOLVE")
    if override:
        os.environ["OCTALINK_LIBRESOLVE"] = override
    elif not os.environ.get("OCTALINK_LIBRESOLVE") and not os.environ.get("LIBRESOLVE_HOME"):
        exe = tools_libresolve_exe()
        if exe.is_file():
            os.environ["OCTALINK_LIBRESOLVE"] = str(exe)


def discover_libresolve():
    """The LibreSolvE CLI OctaLab uses, or None. An explicit choice never falls back."""
    activate()
    return octalink_support().discover_libresolve()


def status() -> dict[str, Any]:
    """Return installation status and version details."""
    found = discover_libresolve()
    if found is None:
        for variable in ("OCTALAB_LIBRESOLVE", "OCTALINK_LIBRESOLVE", "LIBRESOLVE_HOME"):
            if os.environ.get(variable):
                return {
                    "installed": False,
                    "text": f"{variable} is set to {os.environ[variable]}, which is not a LibreSolvE CLI executable. "
                            "Correct it or unset it.",
                }
        return {"installed": False, "text": INSTALL_HINT}
    tools_root = tools_libresolve_dir().resolve()
    try:
        in_tools = found.executable.is_relative_to(tools_root)
    except ValueError:
        in_tools = False
    source = "octalab-profile-tools" if in_tools else found.source
    return {
        "installed": True,
        "version": found.version,
        "source": source,
        "executable": str(found.executable),
        "text": f"{found.version} ({source}): {found.executable}",
    }


# ----------------------------------------------------------------------
# Verified Monolithic Installer
# ----------------------------------------------------------------------
def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _tls_context():
    import ssl

    context = ssl.create_default_context()
    if not context.cert_store_stats()["x509_ca"]:
        for bundle in (
            Path(sys.prefix) / "ssl" / "cacert.pem",
            Path("/etc/ssl/certs/ca-certificates.crt"),
            Path("/etc/pki/tls/certs/ca-bundle.crt"),
            Path("/etc/ssl/cert.pem"),
        ):
            if bundle.is_file():
                context.load_verify_locations(cafile=str(bundle))
                break
    return context


def _download(url: str, dest: Path, progress_cb: Callable[[int, int], None] | None) -> None:
    import urllib.request

    request = urllib.request.Request(url, headers={"User-Agent": "OctaLab-libresolve-installer/0.1"})
    with urllib.request.urlopen(request, timeout=60.0, context=_tls_context()) as response, open(dest, "wb") as out:
        total, done = int(response.headers.get("Content-Length") or 0), 0
        for chunk in iter(lambda: response.read(1 << 18), b""):
            out.write(chunk)
            done += len(chunk)
            if progress_cb:
                progress_cb(done, total)


def install_libresolve_release(
    binary: str | Path | None = None,
    progress_cb: Callable[[int, int], None] | None = None,
) -> dict[str, Any]:
    """Download, SHA-256-verify, and atomically install the pinned monolithic `lse` CLI."""
    asset = platform_asset()
    dest_dir = tools_libresolve_dir()
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = tools_libresolve_exe()

    with tempfile.TemporaryDirectory(prefix="lse-", dir=dest_dir, ignore_cleanup_errors=True) as work:
        staged = Path(work) / target.name
        if binary:
            src = Path(binary)
            if not src.is_file():
                raise FileNotFoundError(f"{src} does not exist.")
            shutil.copy2(src, staged)
        else:
            _download(asset.url, staged, progress_cb)
        actual = _sha256(staged)
        if actual != asset.sha256:
            raise RuntimeError(
                f"SHA-256 mismatch for {asset.name}: expected {asset.sha256}, got {actual}. Nothing was installed."
            )
        if os.name != "nt":
            staged.chmod(0o755)
        os.replace(staged, target)

    os.environ["OCTALINK_LIBRESOLVE"] = str(target)
    return status()


# ----------------------------------------------------------------------
# Model Resolution & RPC Execution
# ----------------------------------------------------------------------
def _require_exe() -> Path:
    found = discover_libresolve()
    if found is None:
        raise RuntimeError(status()["text"])
    return found.executable


def _run_serve_once(payload: dict[str, Any]) -> dict[str, Any]:
    exe = _require_exe()
    body = json.dumps(payload, separators=(",", ":")) + '\n{"op":"quit"}\n'
    proc = subprocess.run(
        [str(exe), "serve"],
        input=body,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    first_line = next((ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip()), "")
    if not first_line:
        raise RuntimeError((proc.stderr or proc.stdout or f"lse exited with code {proc.returncode}").strip())
    reply = json.loads(first_line)
    if not reply.get("ok"):
        raise RuntimeError(reply.get("error") or "LibreSolvE command failed.")
    return reply


def resolve_model(spec: str, cwd: Path | None = None) -> tuple[str, Path | None, str]:
    """Return ``(source_text, base_dir, label)`` for a .lse/.ees/.ris file or inline equation string."""
    base = (cwd or Path.cwd()).resolve()
    raw = str(spec or "").strip()
    if not raw:
        raise ValueError("Provide a .lse/.ees file path or inline EES equations.")

    # Direct file or named example lookup when it does not look like multi-line / equation code
    if "\n" not in raw and "=" not in raw:
        candidates = [base / raw, base / f"{raw}.lse", base / f"{raw}.ees"]
        ol = find_octalink_dir()
        if ol is not None:
            candidates += [ol / "examples" / "libresolve" / name for name in (raw, f"{raw}.lse", f"{raw}.ees")]
        for cand in candidates:
            if cand.is_file():
                p = cand.resolve()
                return p.read_text(encoding="utf-8-sig"), p.parent, p.name
        raise FileNotFoundError(f"LibreSolvE model '{raw}' not found in {base}.")

    # Could still be a path containing '='? Only treat as file if it exists on disk.
    cand_path = Path(raw)
    if not cand_path.is_absolute():
        cand_path = base / cand_path
    if "\n" not in raw and cand_path.is_file():
        p = cand_path.resolve()
        return p.read_text(encoding="utf-8-sig"), p.parent, p.name

    return raw, base, "<inline>"


def solve_model(
    spec: str,
    parameters: dict[str, float] | None = None,
    auto_units: bool = False,
    strict_units: bool = False,
    cwd: Path | None = None,
) -> dict[str, Any]:
    source, base_dir, label = resolve_model(spec, cwd=cwd)
    req: dict[str, Any] = {
        "op": "solve",
        "source": source,
        "autoUnits": bool(auto_units),
        "strictUnits": bool(strict_units),
        "baseDir": str(base_dir) if base_dir else "",
    }
    if parameters:
        req["overrides"] = {str(k): float(v) for k, v in parameters.items()}
    reply = _run_serve_once(req)
    reply["model"] = label
    return reply


def fluid_properties(
    fluid: str,
    inputs: dict[str, float],
    unit_system: str = "",
) -> dict[str, Any]:
    req: dict[str, Any] = {"op": "prop", "fluid": str(fluid).strip(), "inputs": {str(k): float(v) for k, v in inputs.items()}}
    if unit_system:
        req["unitSystem"] = str(unit_system).strip()
    return _run_serve_once(req)


def buckingham_pi(spec: str, repeating: list[str] | None = None) -> dict[str, Any]:
    req: dict[str, Any] = {"op": "pi", "spec": str(spec).strip()}
    if repeating:
        req["repeating"] = [str(r).strip() for r in repeating if str(r).strip()]
    return _run_serve_once(req)
