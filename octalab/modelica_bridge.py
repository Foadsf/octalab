# SPDX-License-Identifier: GPL-3.0-or-later
"""Integration bridge for JModelica (https://github.com/JModelica/JModelica).

JModelica compiles Modelica models to FMUs. OctaLink's Modelica Model block does
the compiling and simulating; this module adds what an OctaLab user needs around it:

- A verified installer into OctaLab's isolated tools directory: one pinned release,
  the wheel for this platform, checked against the SHA-256 below before it is unpacked.
- Discovery: explicit override -> OctaLink's own variables -> the tools directory ->
  everything OctaLink looks for (Python package, PATH, unpacked bundles).
- Compiling and simulating a model for the Command Window, the editor and the
  Current Folder, by putting it in a one-block OctaLink diagram. So these give the
  same results as the block in a diagram, in either simulation engine.
"""

from __future__ import annotations

import contextlib
import hashlib
import math
import os
import platform
import shutil
import sys
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from xml.etree import ElementTree

from octalab.discovery import find_octalink_dir
from octalab.profile import default_profiles_root

JMODELICA_RELEASE = "2.15.0-rc1"
_BASE_URL = f"https://github.com/JModelica/JModelica/releases/download/{JMODELICA_RELEASE}/"
_PREFIX = "jmodelica-2.15.0rc1-py3-none-"


@dataclass(frozen=True)
class Asset:
    name: str
    sha256: str
    megabytes: int

    @property
    def url(self) -> str:
        return _BASE_URL + self.name


ASSETS: dict[str, Asset] = {
    "windows-x86_64": Asset(f"{_PREFIX}win_amd64.whl", "0ded3bc82b718f22315f34b3e4f016bf72fe0762ee92fd7ad4dd16d5e2166e02", 193),
    "linux-x86_64": Asset(f"{_PREFIX}manylinux_2_28_x86_64.whl", "ae9df1bf2e9e2ee02dd78feaeb1f86ae954fe559b638bd9fb055b47e8ea3951b", 61),
    "linux-aarch64": Asset(f"{_PREFIX}manylinux_2_28_aarch64.whl", "860c7c7f8a49570c080045014acc4fdafe0e93deb473349719d96de338fc49f0", 60),
    "macos-arm64": Asset(f"{_PREFIX}macosx_11_0_arm64.whl", "4621860490fead9c3788d40d66bddc96296e3e3a3adc8db6b41070e3448fea54", 56),
    "macos-x86_64": Asset(f"{_PREFIX}macosx_11_0_x86_64.whl", "f932db435a93aadf2ea8ff4a7444cbec4f0d0db583c46da213fe090b43b207e9", 57),
}

INSTALL_HINT = (
    "JModelica is not installed. Install it into OctaLab's isolated tools directory with\n"
    "  python launch_octalab.py --install-jmodelica\n"
    "or 'jmodelica install' in the Command Window, or Apps -> JModelica."
)


def tools_jmodelica_dir() -> Path:
    return default_profiles_root() / "tools" / "jmodelica"


def platform_asset() -> Asset:
    """The release asset for this computer."""
    arm = platform.machine().lower() in ("arm64", "aarch64")
    if sys.platform == "win32":
        # Windows on Arm runs the x86-64 build, like OctaLab's own bundled Octave and Python.
        return ASSETS["windows-x86_64"]
    if sys.platform == "darwin":
        return ASSETS["macos-arm64" if arm else "macos-x86_64"]
    if sys.platform.startswith("linux") and (arm or platform.machine().lower() in ("x86_64", "amd64")):
        return ASSETS["linux-aarch64" if arm else "linux-x86_64"]
    raise RuntimeError(f"JModelica {JMODELICA_RELEASE} has no build for {sys.platform} on {platform.machine()}.")


# ----------------------------------------------------------------------
# Discovery
# ----------------------------------------------------------------------
def octalink_support():
    """OctaLink's ``modelica_support`` module."""
    directory = find_octalink_dir()
    if directory is None or not (directory / "modelica_support.py").is_file():
        raise FileNotFoundError("OctaLink with Modelica support not found. Run: git submodule update --init")
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
    import modelica_support

    return modelica_support


def activate() -> None:
    """Tell OctaLink, here and in child processes, which JModelica OctaLab uses.

    OCTALAB_JMODELICA wins. Otherwise OctaLink's own variables are left alone, and
    without them the installation in the tools directory is used.
    """
    override = os.environ.get("OCTALAB_JMODELICA")
    if override:
        os.environ["OCTALINK_JMODELICA"] = override
    elif not os.environ.get("OCTALINK_JMODELICA") and not os.environ.get("JMODELICA_HOME"):
        if (tools_jmodelica_dir() / "pymodelica").is_dir():
            os.environ["OCTALINK_JMODELICA"] = str(tools_jmodelica_dir())


def discover_jmodelica():
    """The JModelica OctaLab compiles with, or None. An explicit choice never falls back."""
    activate()
    return octalink_support().discover_jmodelica()


def status() -> dict[str, Any]:
    """What is installed, and whether models can be compiled with it."""
    support = octalink_support()
    found = discover_jmodelica()
    if found is None:
        for variable in ("OCTALAB_JMODELICA", "OCTALINK_JMODELICA", "JMODELICA_HOME"):
            if os.environ.get(variable):
                return {"installed": False, "text": f"{variable} is set to {os.environ[variable]}, which is not a "
                                                    "JModelica installation. Correct it or unset it."}
        return {"installed": False, "text": INSTALL_HINT}
    source = "octalab-profile-tools" if found.home.is_relative_to(tools_jmodelica_dir().resolve()) else found.source
    problem = support.missing_c_compiler(found)
    return {"installed": True, "version": found.version, "source": source, "home": str(found.home), "problem": problem,
            "text": f"{found.version} ({source}): {found.home}" + (f"\n{problem}" if problem else "")}


# ----------------------------------------------------------------------
# Installation
# ----------------------------------------------------------------------
def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _tls_context():
    """The usual certificate checks, also in the release executables.

    Their Python looks for the CA certificates where it was built, which is not where it
    is unpacked. Then use the certificates that come with it, or those of the system.
    """
    import ssl

    context = ssl.create_default_context()
    if not context.cert_store_stats()["x509_ca"]:
        for bundle in (Path(sys.prefix) / "ssl" / "cacert.pem", Path("/etc/ssl/certs/ca-certificates.crt"),
                       Path("/etc/pki/tls/certs/ca-bundle.crt"), Path("/etc/ssl/cert.pem")):
            if bundle.is_file():
                context.load_verify_locations(cafile=str(bundle))
                break
    return context


def _download(url: str, dest: Path, progress_cb: Callable[[int, int], None] | None) -> None:
    import urllib.request  # slow to import, and only needed here

    request = urllib.request.Request(url, headers={"User-Agent": "OctaLab-jmodelica-installer/0.1"})
    with urllib.request.urlopen(request, timeout=60.0, context=_tls_context()) as response, open(dest, "wb") as out:
        total, done = int(response.headers.get("Content-Length") or 0), 0
        for chunk in iter(lambda: response.read(1 << 18), b""):
            out.write(chunk)
            done += len(chunk)
            if progress_cb:
                progress_cb(done, total)


def _long(path: Path) -> str:
    """A path that Windows accepts beyond 260 characters."""
    return "\\\\?\\" + str(path.resolve()) if os.name == "nt" else str(path)


def _unpack(wheel: Path, dest: Path) -> None:
    root = Path(_long(dest))
    with zipfile.ZipFile(wheel) as archive:
        for member in archive.infolist():
            parts = Path(member.filename).parts
            if member.filename.startswith(("/", "\\")) or ".." in parts or ":" in member.filename:
                raise RuntimeError(f"{wheel.name} contains an unsafe path: {member.filename}")
            target = Path(archive.extract(member, root))
            mode = (member.external_attr >> 16) & 0o777
            if os.name != "nt" and mode and target.is_file():
                target.chmod(mode | 0o600)              # the Java runtime and scripts need their x bit


def install_jmodelica_release(
    wheel: str | Path | None = None,
    progress_cb: Callable[[int, int], None] | None = None,
) -> dict[str, Any]:
    """Install the pinned release into the tools directory; returns :func:`status`.

    ``wheel`` is a file downloaded before, for computers without internet access.
    It has to be the same file: its SHA-256 is checked like that of a download.
    An installation that is already there is replaced only when the new one is complete.
    """
    asset = platform_asset()
    final = tools_jmodelica_dir()
    final.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="jm-", dir=final.parent, ignore_cleanup_errors=True) as work:
        if wheel:
            archive = Path(wheel)
            if not archive.is_file():
                raise FileNotFoundError(f"{archive} does not exist.")
        else:
            archive = Path(work) / asset.name
            _download(asset.url, archive, progress_cb)
        actual = _sha256(archive)
        if actual != asset.sha256:
            raise RuntimeError(f"SHA-256 mismatch for {asset.name}: expected {asset.sha256}, got {actual}. "
                               "Nothing was installed.")
        fresh = Path(work) / "new"
        _unpack(archive, fresh)
        if not (fresh / "pymodelica" / "home" / "lib" / "Compiler.jar").is_file():
            raise RuntimeError(f"{asset.name} does not contain JModelica.")
        old = Path(work) / "old"
        if final.exists():
            try:
                final.rename(old)
            except OSError as exc:
                raise RuntimeError(f"{final} is in use. Close running simulations and try again. ({exc})") from None
        try:
            fresh.rename(final)
        except OSError:
            if old.exists():
                old.rename(final)
            raise
        if old.exists():
            shutil.rmtree(_long(old), ignore_errors=True)
    return status()


# ----------------------------------------------------------------------
# Models
# ----------------------------------------------------------------------
def resolve_model(spec: str, model_class: str = "", cwd: Path | None = None) -> tuple[str, str]:
    """``(file, class)`` for what a user typed: a file, a file without extension, or a library class.

    The class may be left out when the file defines one class.
    """
    support = octalink_support()
    base, spec, model_class = (cwd or Path.cwd()), str(spec).strip(), str(model_class).strip()
    if not spec:
        raise ValueError("name a Modelica file, an .fmu file or a library class.")
    candidates = [base / spec, base / f"{spec}.mo", base / f"{spec}.fmu"]
    examples = find_octalink_dir()
    if examples is not None:
        candidates += [examples / "examples" / "modelica" / name for name in (spec, f"{spec}.mo")]
    path = next((c for c in candidates if c.is_file() or (c / "package.mo").is_file()), None)
    if path is None:
        if "." in spec and not model_class and not spec.lower().endswith((".mo", ".fmu")) and not set(spec) & set("/\\"):
            return "", spec
        raise FileNotFoundError(f"Model '{spec}' not found in {base}.")
    path = path.resolve()
    if path.suffix.lower() == ".fmu":
        return str(path), ""
    if not model_class:
        source = path / "package.mo" if path.is_dir() else path
        classes = support.classes_in(source.read_text(encoding="utf-8-sig", errors="replace"))
        if len(classes) != 1:
            raise ValueError(f"{path.name} defines {', '.join(classes) or 'no model'}. Name the class to use.")
        model_class = classes[0]
    return str(path), model_class


def build(file: str, model_class: str, extra: str = "") -> tuple[Path, dict[str, Any]]:
    """Compile a model with OctaLink's cache: ``(directory of the unpacked FMU, description)``."""
    support = octalink_support()
    if discover_jmodelica() is None and not file.lower().endswith(".fmu"):
        raise support.ModelicaError(status()["text"])
    return support.build(file, model_class, extra=extra)


def compile_model(spec: str, model_class: str = "", output: str = "", cwd: Path | None = None) -> dict[str, Any]:
    """Compile to an .fmu file; an .fmu file is only described."""
    support = octalink_support()
    base = cwd or Path.cwd()
    file, name = resolve_model(spec, model_class, base)
    directory, description = build(file, name)
    if file.lower().endswith(".fmu"):
        target = Path(file)
    else:
        target = base / (output or name.replace(".", "_").replace("'", "") + ".fmu")
        if target.suffix.lower() != ".fmu":
            target = target.with_name(target.name + ".fmu")
        support.save_fmu(directory, target)

    def ports(records: list[dict[str, Any]], *keys: str) -> list[dict[str, Any]]:
        return [{key: record[key] for key in ("name", "type", *keys)} for record in records]
    return {"fmu": str(target), "model_class": name, "states": description["states"],
            "inputs": ports(description["inputs"]), "outputs": ports(description["outputs"]),
            "parameters": ports(description["parameters"], "start", "unit", "description")}


def _default_stop_time(directory: Path) -> float:
    """The model's ``experiment(StopTime=...)``, else Modelica's default of 1 s."""
    experiment = ElementTree.parse(directory / "modelDescription.xml").getroot().find("DefaultExperiment")
    with contextlib.suppress(AttributeError, TypeError, ValueError):
        value = float(experiment.get("stopTime"))
        if math.isfinite(value) and value > 0:
            return value
    return 1.0


def _number(value: Any) -> str:
    return repr(float(value))


def _recorded(support, directory: Path, description: dict[str, Any], variables: list[str] | None) -> tuple[list[str], str]:
    """Internal variables to record beside the outputs, and a note when there were too many."""
    outputs = {port["name"] for port in description["outputs"]}
    room = support.MAX_PORTS - len(outputs)
    if variables is not None:
        return [name for name in variables if name not in outputs], ""
    # Without a choice: the states, and what the model itself declares (names without a dot).
    names = sorted((n for n, state in support.internal_variables(directory) if n not in outputs and (state or "." not in n)),
                   key=lambda n: "." in n)
    if len(names) <= room:
        return names, ""
    return names[:room], (f"recorded {room} of {len(names)} internal variables; "
                          "choose others with the 'Variables' option.")


def simulate_model(
    spec: str,
    model_class: str = "",
    *,
    stop_time: float | None = None,
    step: float | None = None,
    solver: str = "ode45",
    backend: str = "python",
    parameters: dict[str, Any] | None = None,
    inputs: dict[str, Any] | None = None,
    variables: list[str] | None = None,
    cwd: Path | None = None,
    octave_executable: str | None = None,
) -> dict[str, Any]:
    """Simulate one model on its own and return its outputs and internal variables over time.

    An input is a number, a list of ``(time, value)`` pairs with linear interpolation, or
    an expression of ``t``. An input that is not given keeps the model's start value.
    """
    support = octalink_support()
    import octalink_gui
    import simulation_service

    file, name = resolve_model(spec, model_class, cwd)
    directory, description = build(file, name)
    recorded, note = _recorded(support, directory, description, variables)
    extra = ", ".join(recorded)
    _, description = build(file, name, extra)
    columns = [port["name"] for port in description["outputs"]]
    if variables is not None:
        missing = [v for v in variables if v not in columns]
        if missing:
            raise ValueError(f"the model has no variable {', '.join(missing)}.")
    if not columns:
        raise ValueError("the model has no output and no variable that can be recorded.")
    stop = _default_stop_time(directory) if stop_time is None else float(stop_time)
    params = {support.FILE_KEY: file, support.CLASS_KEY: name, support.EXTRA_KEY: extra,
              support.INTERFACE_KEY: support.stored_interface(description)}
    for key, value in (parameters or {}).items():
        params[key] = value if isinstance(value, str) else _number(value)
    support.check_parameter_names(params, description)

    blocks: list[dict[str, Any]] = [{"id": 1, "type": support.BLOCK_TYPE, "name": name or Path(file).stem, "params": params}]
    wires: list[dict[str, int]] = []

    def add(kind: str, label: str, values: dict[str, str]) -> int:
        blocks.append({"id": len(blocks) + 1, "type": kind, "name": label, "params": values})
        return len(blocks)

    def wire(source: int, source_port: int, target: int, target_port: int) -> None:
        wires.append({"from_block": source, "from_port": source_port, "to_block": target, "to_port": target_port})

    given = dict(inputs or {})
    clock = 0
    for index, port in enumerate(description["inputs"]):
        value = given.pop(port["name"], port["start"])
        if isinstance(value, (int, float)):
            wire(add("Constant", port["name"], {"value": _number(value)}), 0, 1, index)
            continue
        clock = clock or add("Clock", "time", {})
        if isinstance(value, str):
            source = add("Octave Function", port["name"], {"expression": value})
        else:
            times, values = zip(*value)
            source = add("1-D Lookup Table", port["name"],
                         {"breakpoints": "[" + " ".join(map(_number, times)) + "]",
                          "table_data": "[" + " ".join(map(_number, values)) + "]"})
        wire(clock, 0, source, 0)
        wire(source, 0, 1, index)
    if given:
        raise ValueError(f"the model has no input {', '.join(given)}. "
                         f"It has: {', '.join(p['name'] for p in description['inputs']) or 'none'}.")
    scope = add("Scope", "Scope", {})
    if len(columns) == 1:
        wire(1, 0, scope, 0)
    else:
        mux = add("Mux", "Mux", {"inputs": str(len(columns))})
        for index in range(len(columns)):
            wire(1, index, mux, index)
        wire(mux, 0, scope, 0)
    for index, block in enumerate(blocks):
        block.update(x=80 + 170 * (index % 6), y=100 + 110 * (index // 6))
    document = {"version": "4.1", "stop_time": _number(stop), "dt": _number(step or stop / 500), "solver": solver.lower(),
                "backend": backend.lower(), "root": {"blocks": blocks, "wires": wires}}
    times, values, _ = simulation_service.simulate_document(
        document, octalink_gui.BLOCK_SPECS, backend=backend.lower(), executable=octave_executable)[scope]
    return {"model_name": name or Path(file).stem, "model_path": file, "stop_time": stop, "solver": solver.lower(),
            "backend": backend.lower(), "tout": [float(t) for t in times],
            "yout": [[float(v) for v in row] for row in values], "names": columns, "note": note}
