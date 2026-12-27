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

LIBRESOLVE_RELEASE = "v2.3.0"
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
    "windows-x86_64": Asset("lse-win-x64.exe", "46b0d5a2e32a3ebc2bdb6dcf9c3d9bb947b5f6bb0d54f890b7a35b0fbd1f7364", 35),
    "windows-arm64": Asset("lse-win-arm64.exe", "100d7b5e1c6a811f7e8068ef2880c125e8cb0293e40b8658e076c6403400db9e", 35),
    "linux-x86_64": Asset("lse-linux-x64", "262070a6e9a06f6dee9dab27bed9435907fd0f55fb85ea4dcc42d2914b976f56", 36),
    "linux-aarch64": Asset("lse-linux-arm64", "f27c17a8266099b6c931aa057e161a32d0f34bfbc9ed7427ae8a5e62d828d6f1", 35),
    "macos-arm64": Asset("lse-osx-arm64", "9f53da9206bf882386686d8c8be69a85c6210e673d837c028d9054f396b9f1cf", 35),
    "macos-x86_64": Asset("lse-osx-x64", "4c495ea141bc64aff389fc9c17fc2807a86e5345c9a9201db2d005895892f3b4", 36),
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


def is_binary_ees_file(path: Path) -> bool:
    """Return True if *path* is a compressed F-Chart .EEZ (PKZIP) or binary F-Chart .EES file."""
    try:
        head = path.read_bytes()[:20]
    except OSError:
        return False
    if len(head) >= 4 and head[:4] == b"PK\x03\x04":
        return True
    if len(head) >= 20 and 3 <= head[0] <= 15 and chr(head[1]).isalpha():
        return all(0x20 <= b <= 0x7E for b in head[1 : 1 + head[0]])
    return False


def extract_ees_text(path: Path) -> str:
    """Extract clean plain-text EES equations from a binary .EES/.EEZ file via ``lse extract-ees``."""
    found = discover_libresolve()
    if found is None:
        raise RuntimeError(INSTALL_HINT)
    proc = subprocess.run(
        [str(found.executable), "extract-ees", str(path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
    )
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout).strip() or f"Failed to extract {path.name}")
    return proc.stdout


def patch_ees_file(target_path: Path, equations_text: str) -> None:
    """Losslessly patch equations into an existing binary .EES/.EEZ (or export a new .EEZ)."""
    found = discover_libresolve()
    if found is None:
        raise RuntimeError(INSTALL_HINT)
    with tempfile.NamedTemporaryFile("w", suffix=".lse", encoding="utf-8", delete=False) as tf:
        tf.write(equations_text)
        tmp_eq = Path(tf.name)
    try:
        if target_path.is_file() and is_binary_ees_file(target_path):
            cmd = [str(found.executable), "patch-ees", str(target_path), str(tmp_eq), "-o", str(target_path)]
        else:
            cmd = [str(found.executable), "export-ees", str(tmp_eq), "-o", str(target_path)]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        if proc.returncode != 0:
            raise RuntimeError((proc.stderr or proc.stdout).strip() or f"Failed to save {target_path.name}")
    finally:
        tmp_eq.unlink(missing_ok=True)


def resolve_model_target(spec: str, cwd: Path | None = None) -> tuple[str | None, Path | None, Path | None, str]:
    """Return ``(inline_source, file_path, base_dir, label)`` for a .lse/.ees/.eez/.ris file or inline equations."""
    base = (cwd or Path.cwd()).resolve()
    raw = str(spec or "").strip()
    if not raw:
        raise ValueError("Provide a .lse/.ees/.eez file path or inline EES equations.")

    if "\n" not in raw and "=" not in raw:
        candidates = [base / raw, base / f"{raw}.lse", base / f"{raw}.ees", base / f"{raw}.eez"]
        ol = find_octalink_dir()
        if ol is not None:
            candidates += [ol / "examples" / "libresolve" / name for name in (raw, f"{raw}.lse", f"{raw}.ees", f"{raw}.eez")]
        for cand in candidates:
            if cand.is_file():
                p = cand.resolve()
                return None, p, p.parent, p.name
        raise FileNotFoundError(f"LibreSolvE model '{raw}' not found in {base}.")

    cand_path = Path(raw)
    if not cand_path.is_absolute():
        cand_path = base / cand_path
    if "\n" not in raw and cand_path.is_file():
        p = cand_path.resolve()
        return None, p, p.parent, p.name

    return raw, None, base, "<inline>"


def resolve_model(spec: str, cwd: Path | None = None) -> tuple[str, Path | None, str]:
    """Return ``(source_text, base_dir, label)`` for a .lse/.ees/.eez/.ris file or inline equation string."""
    inline_src, file_path, base_dir, label = resolve_model_target(spec, cwd=cwd)
    if file_path is not None:
        if is_binary_ees_file(file_path):
            return extract_ees_text(file_path), base_dir, label
        return file_path.read_text(encoding="utf-8-sig"), base_dir, label
    return inline_src or "", base_dir, label


def solve_model(
    spec: str,
    parameters: dict[str, float] | None = None,
    auto_units: bool = False,
    strict_units: bool = False,
    cwd: Path | None = None,
) -> dict[str, Any]:
    inline_src, file_path, base_dir, label = resolve_model_target(spec, cwd=cwd)
    req: dict[str, Any] = {
        "op": "solve",
        "autoUnits": bool(auto_units),
        "strictUnits": bool(strict_units),
        "baseDir": str(base_dir) if base_dir else "",
    }
    if file_path is not None:
        req["file"] = str(file_path)
    else:
        req["source"] = inline_src or ""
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
