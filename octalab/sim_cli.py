# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless CLI runner called by Octave's sim(), get_param(), and set_param().

Uses the unmodified vendor/octalink simulation engine directly so MATLAB-style
Simulink commands work identically from the Command Window and .m scripts.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
VENDOR_OCTALINK = REPO_ROOT / "vendor" / "octalink"


def _ensure_octalink_path() -> Path:
    if not VENDOR_OCTALINK.is_dir():
        raise FileNotFoundError(
            f"OctaLink submodule not found at {VENDOR_OCTALINK}. Run: git submodule update --init"
        )
    s = str(VENDOR_OCTALINK)
    if s not in sys.path:
        sys.path.insert(0, s)
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    from octalab import libresolve_bridge, modelica_bridge

    modelica_bridge.activate()  # the JModelica that Modelica blocks are compiled with
    libresolve_bridge.activate()  # the LibreSolvE CLI that LibreSolvE blocks evaluate with
    return VENDOR_OCTALINK


def resolve_model_path(model_spec: str, cwd: str | None = None) -> Path:
    """Resolve a MATLAB-style model name ('mwe_dc_motor') or file path to a .json model."""
    octalink_dir = _ensure_octalink_path()
    search_bases = []
    if cwd:
        search_bases.append(Path(cwd))
    search_bases.extend([Path.cwd(), octalink_dir / "examples", REPO_ROOT / "examples"])

    raw = Path(model_spec)
    if raw.is_file():
        return raw.resolve()

    names = [model_spec]
    if not model_spec.lower().endswith((".json", ".slx")):
        names.append(f"{model_spec}.json")
        names.append(f"{model_spec}.slx")
    if model_spec.lower().endswith((".slx", ".mdl")):
        names.append(f"{raw.stem}.json")

    for base in search_bases:
        for name in names:
            cand = base / name
            if cand.is_file():
                return cand.resolve()

    raise FileNotFoundError(
        f"Model '{model_spec}' not found. Searched CWD and {octalink_dir / 'examples'}."
    )


def _sanitize_field(name: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9_]", "_", str(name)).strip("_")
    if not clean or clean[0].isdigit():
        clean = f"sig_{clean}"
    return clean


def _index_blocks_by_id(scene_dict: dict[str, Any], prefix: str = "") -> dict[int, tuple[str, dict[str, Any]]]:
    out: dict[int, tuple[str, dict[str, Any]]] = {}
    for b in scene_dict.get("blocks", []):
        name = b.get("name") or b.get("type", "Block")
        full = f"{prefix}/{name}" if prefix else name
        out[int(b["id"])] = (full, b)
        if b.get("type") == "Subsystem" and isinstance(b.get("sub_scene"), dict):
            out.update(_index_blocks_by_id(b["sub_scene"], full))
    return out


def _find_block(scene_dict: dict[str, Any], block_path: str) -> dict[str, Any] | None:
    parts = [p for p in block_path.split("/") if p]
    if not parts:
        return None
    curr = scene_dict
    for i, part in enumerate(parts):
        hit = None
        for b in curr.get("blocks", []):
            if b.get("name") == part or str(b.get("id")) == part:
                hit = b
                break
        if hit is None:
            return None
        if i == len(parts) - 1:
            return hit
        if hit.get("type") == "Subsystem" and isinstance(hit.get("sub_scene"), dict):
            curr = hit["sub_scene"]
        else:
            return None
    return None


# ---- Modelica Model blocks (their ports and parameters come from the compiled model)
_MODELICA_KEYS = {
    "modelfile": "model file", "filename": "model file", "fmu": "model file",
    "modelclass": "model class", "class": "model class", "extraoutputs": "extra outputs",
}


def _is_modelica(block: dict[str, Any]) -> bool:
    return block.get("type") == "Modelica Model"


def _scene_of(scene_dict: dict[str, Any], block: dict[str, Any]) -> dict[str, Any]:
    """The scene (root or subsystem) that directly holds ``block``."""
    if any(b is block for b in scene_dict.get("blocks", [])):
        return scene_dict
    for b in scene_dict.get("blocks", []):
        if isinstance(b.get("sub_scene"), dict):
            hit = _scene_of(b["sub_scene"], block)
            if hit:
                return hit
    return {}


def _set_modelica_params(root: dict[str, Any], block: dict[str, Any], changes: dict[str, str]) -> None:
    """Change a Modelica block, compile it, and keep its wires by port name."""
    import modelica_support as support

    params = dict(block.get("params") or {})
    own = False
    for key, value in changes.items():
        name = _MODELICA_KEYS.get(key.lower().replace(" ", "").replace("_", ""), "")
        if key in {p["name"] for p in support.read_interface(params)["parameters"]}:
            name = ""  # a parameter of the model wins over an option's alias
        if not name:
            if str(value).strip():
                params[key] = value
            else:
                params.pop(key, None)  # back to the model's own value
            continue
        own = True
        if name == "model file" and str(value).strip():
            path = Path(value).expanduser()
            value = str(path if path.is_absolute() else Path.cwd() / path)
        params[name] = value
    file = str(params.get("model file", ""))
    if own and file.lower().endswith(".fmu"):
        params["model class"] = ""
    elif own and file.lower().endswith(".mo") and Path(file).is_file():
        classes = support.classes_in(Path(file).read_text(encoding="utf-8-sig", errors="replace"))
        if params.get("model class") not in classes:
            if "modelclass" in {k.lower().replace(" ", "") for k in changes}:
                pass  # the compiler explains what is wrong with a class that was asked for
            elif len(classes) == 1:
                params["model class"] = classes[0]
            else:
                raise ValueError(f"{Path(file).name} defines {', '.join(classes) or 'no model'}; "
                                 "set ModelFile and ModelClass together.")
    lost = support.update_block(_scene_of(root, block), block, params)
    if lost:
        print(f"Removed the lines of ports the model no longer has: {', '.join(lost)}")


def _modelica_param(block: dict[str, Any], name: str) -> str:
    """A parameter of a Modelica block: as set, or the model's own value."""
    import modelica_support as support

    params, interface = block.get("params") or {}, support.read_interface(block.get("params") or {})
    if name in params:
        return str(params[name])
    values = {p["name"]: p["start"] for p in interface["parameters"]}
    if name in values:
        return values[name]
    key = name.lower().replace(" ", "").replace("_", "")
    if key in _MODELICA_KEYS:
        return str(params.get(_MODELICA_KEYS[key], ""))
    if key in ("inputs", "outputs"):
        return ", ".join(port["name"] for port in interface[key])
    if key == "blocktype":
        return str(block["type"])
    raise KeyError(f"Parameter '{name}' not found on '{block['name']}'. Available: "
                   f"{sorted([*values, 'ModelFile', 'ModelClass', 'ExtraOutputs', 'Inputs', 'Outputs'])}")


def run_sim_command(req_path: Path, res_path: Path) -> int:
    _ensure_octalink_path()
    import numpy as np
    import mvp_model
    import octalink_gui
    import simulation_service

    specs = octalink_gui.BLOCK_SPECS
    req = json.loads(req_path.read_text(encoding="utf-8"))
    model_spec = req["model"]
    cwd = req.get("cwd")
    params = req.get("params") or {}
    ws_vars = req.get("workspace") or {}

    try:
        model_path = resolve_model_path(model_spec, cwd)
        doc = mvp_model.read_document(str(model_path), specs)

        if "StopTime" in params:
            doc["stop_time"] = str(float(params["StopTime"]))
        if "FixedStep" in params:
            doc["dt"] = str(float(params["FixedStep"]))
        if "Solver" in params:
            doc["solver"] = str(params["Solver"]).lower()
        if "Backend" in params:
            doc["backend"] = str(params["Backend"]).lower()

        # Sync caller Octave workspace variables into OctaLink Model Workspace ("variables" dict)
        variables = dict(doc.get("variables") or {})
        override_ws = str(params.get("SyncWorkspace", "")).lower() == "override"
        for k, v in ws_vars.items():
            if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", str(k)):
                continue
            if k in variables and not override_ws:
                continue
            if isinstance(v, list):
                variables[k] = "[" + " ".join(repr(float(x)) for x in v) + "]"
            elif isinstance(v, (int, float)):
                variables[k] = repr(float(v))
        if variables:
            doc["variables"] = variables

        octave_exe = os.environ.get("OCTALAB_OCTAVE") or os.environ.get("OCTALINK_OCTAVE")
        results = simulation_service.simulate_document(
            doc, specs, backend=doc.get("backend"), executable=octave_exe
        )

        block_index = _index_blocks_by_id(doc.get("root", doc))
        tout: list[float] = []
        signals: dict[str, list[float]] = {}
        primary_cols: list[list[float]] = []

        for bid, record in sorted(results.items()):
            time_arr, values_arr, labels = record
            if not tout and time_arr is not None:
                tout = [float(x) for x in time_arr]
            bname = block_index.get(int(bid), (f"Scope_{bid}", {}))[0]
            arr = np.asarray(values_arr, dtype=float)
            if arr.ndim == 1:
                vals = arr.tolist()
                lbl = labels[0] if labels else bname
                signals[_sanitize_field(f"{bname}_{lbl}" if lbl != bname else bname)] = vals
                primary_cols.append(vals)
            elif arr.ndim == 2:
                # OctaLink stores values either as (N_steps, N_channels) or (N_channels, N_steps)
                n_t = len(time_arr)
                if arr.shape[0] == n_t:
                    mat = arr
                elif arr.shape[1] == n_t:
                    mat = arr.T
                else:
                    mat = arr
                for ci in range(mat.shape[1]):
                    vals = mat[:, ci].tolist()
                    lbl = labels[ci] if labels and ci < len(labels) else f"ch{ci + 1}"
                    key = _sanitize_field(f"{bname}_{lbl}")
                    if key in signals:
                        key = f"{key}_{ci + 1}"
                    signals[key] = vals
                    primary_cols.append(vals)

        yout: list[list[float]] = []
        if primary_cols:
            n = min(len(c) for c in primary_cols)
            if not tout:
                tout = [float(i) * float(doc.get("dt", 0.01)) for i in range(n)]
            yout = [[col[i] for col in primary_cols] for i in range(n)]

        payload: dict[str, Any] = {
            "ok": True,
            "model_name": model_path.stem,
            "model_path": str(model_path),
            "stop_time": float(doc.get("stop_time", 10.0)),
            "solver": str(doc.get("solver", "rk4")),
            "backend": str(doc.get("backend", "python")),
            "tout": tout,
            "yout": yout,
            "signals": signals,
        }
        res_path.write_text(json.dumps(payload), encoding="utf-8")
        return 0
    except Exception as exc:
        res_path.write_text(json.dumps({"ok": False, "error": str(exc)}), encoding="utf-8")
        return 0


def _split_target(target: str) -> tuple[str, str | None]:
    # Full path to an existing model file has no block suffix.
    if Path(target).is_file():
        return target, None
    # Explicit ".json/Block/Subblock" path (including Windows drive paths like C:/.../m.json/Gain)
    low = target.lower()
    idx = low.find(".json/")
    if idx >= 0:
        return target[: idx + 5], target[idx + 6 :]
    if "/" in target:
        model_part, block_part = target.split("/", 1)
        return model_part, block_part
    return target, None


def get_param_command(target: str, param_name: str, res_path: Path) -> int:
    _ensure_octalink_path()
    import mvp_model
    import octalink_gui

    specs = octalink_gui.BLOCK_SPECS
    try:
        model_part, block_part = _split_target(target)
        model_path = resolve_model_path(model_part)
        doc = mvp_model.read_document(str(model_path), specs)

        if block_part is None:
            top_map = {
                "stoptime": str(doc.get("stop_time", 10.0)),
                "fixedstep": str(doc.get("dt", 0.01)),
                "solver": str(doc.get("solver", "rk4")),
                "backend": str(doc.get("backend", "python")),
                "name": model_path.stem,
            }
            key = param_name.lower()
            if key not in top_map:
                raise KeyError(f"Unknown model parameter '{param_name}'. Valid: {sorted(top_map)}")
            val: Any = top_map[key]
        else:
            hit = _find_block(doc.get("root", doc), block_part)
            if hit is None:
                raise KeyError(f"Block '{block_part}' not found in '{model_part}'.")
            bparams = dict(specs[hit["type"]]["params"])
            bparams.update(hit.get("params", {}))
            if _is_modelica(hit):
                val = _modelica_param(hit, param_name)
            elif param_name in bparams:
                val = bparams[param_name]
            else:
                low = {k.lower(): v for k, v in bparams.items()}
                if param_name.lower() in low:
                    val = low[param_name.lower()]
                elif param_name.lower() == "blocktype":
                    val = hit.get("type", "")
                else:
                    raise KeyError(
                        f"Parameter '{param_name}' not found on '{block_part}'. Available: {sorted(bparams)}"
                    )

        res_path.write_text(json.dumps({"ok": True, "value": val}), encoding="utf-8")
        return 0
    except Exception as exc:
        res_path.write_text(json.dumps({"ok": False, "error": str(exc)}), encoding="utf-8")
        return 0


def set_param_command(target: str, param_name: str, param_value: str) -> int:
    _ensure_octalink_path()
    import mvp_model
    import octalink_gui

    specs = octalink_gui.BLOCK_SPECS
    model_part, block_part = _split_target(target)
    model_path = resolve_model_path(model_part)
    doc = mvp_model.read_document(str(model_path), specs)

    if block_part is None:
        key = param_name.lower()
        if key == "stoptime":
            doc["stop_time"] = str(float(param_value))
        elif key == "fixedstep":
            doc["dt"] = str(float(param_value))
        elif key == "solver":
            doc["solver"] = str(param_value).lower()
        elif key == "backend":
            doc["backend"] = str(param_value).lower()
        else:
            print(f"Unknown model parameter '{param_name}'", file=sys.stderr)
            return 1
    else:
        hit = _find_block(doc.get("root", doc), block_part)
        if hit is None:
            print(f"Block '{block_part}' not found in '{model_part}'", file=sys.stderr)
            return 1
        if _is_modelica(hit):
            _set_modelica_params(doc.get("root", doc), hit, {param_name: param_value})
        else:
            bparams = hit.setdefault("params", {})
            spec_params = specs[hit["type"]]["params"]
            matched_key = next(
                (k for k in list(bparams) + list(spec_params) if k.lower() == param_name.lower()),
                param_name,
            )
            bparams[matched_key] = param_value

    mvp_model.save_document(str(model_path), doc, specs)
    return 0


_LIB_BLOCK_ALIASES = {
    "step": "Step",
    "sine wave": "Sine Wave",
    "sine": "Sine Wave",
    "constant": "Constant",
    "pulse generator": "Pulse Generator",
    "ramp": "Ramp",
    "clock": "Clock",
    "chirp signal": "Chirp Signal",
    "chirp": "Chirp Signal",
    "uniform random number": "Uniform Random",
    "uniform random": "Uniform Random",
    "band-limited white noise": "Band-Limited White Noise",
    "repeating sequence": "Repeating Sequence",
    "counter limited": "Counter Limited",
    "sum": "Sum",
    "add": "Sum",
    "product": "Product",
    "gain": "Gain",
    "trigonometric function": "Trig",
    "trig": "Trig",
    "abs": "Abs",
    "sign": "Sign",
    "bias": "Bias",
    "minmax": "MinMax",
    "math function": "Math Function",
    "matlab function": "Octave Function",
    "octave function": "Octave Function",
    "fcn": "Octave Function",
    "saturation": "Saturation",
    "saturation dynamic": "Saturation Dynamic",
    "dead zone": "Dead Zone",
    "rate limiter": "Rate Limiter",
    "backlash": "Backlash",
    "relay": "Relay",
    "quantizer": "Quantizer",
    "coulomb & viscous friction": "Coulomb & Viscous Friction",
    "wrap to zero": "Wrap To Zero",
    "integrator": "Integrator",
    "derivative": "Derivative",
    "transfer fcn": "Transfer Fcn",
    "state-space": "State-Space",
    "pid controller": "PID Controller",
    "transport delay": "Transport Delay",
    "memory": "Memory",
    "unit delay": "Unit Delay",
    "integer delay": "Integer Delay",
    "delay": "Integer Delay",
    "zero-order hold": "Zero-Order Hold",
    "discrete-time integrator": "Discrete-Time Integrator",
    "discrete transfer fcn": "Discrete Transfer Fcn",
    "discrete zero-pole": "Discrete Zero-Pole",
    "switch": "Switch",
    "manual switch": "Manual Switch",
    "relational operator": "Relational Operator",
    "logical operator": "Logical Operator",
    "compare to constant": "Compare To Constant",
    "compare to zero": "Compare To Zero",
    "detect change": "Detect Change",
    "detect increase": "Detect Increase",
    "detect decrease": "Detect Decrease",
    "1-d lookup table": "1-D Lookup Table",
    "mux": "Mux",
    "demux": "Demux",
    "goto": "Goto",
    "from": "From",
    "in1": "Inport",
    "inport": "Inport",
    "out1": "Outport",
    "outport": "Outport",
    "subsystem": "Subsystem",
    "scope": "Scope",
    "display": "Display",
    "xy graph": "XY Graph",
    "to workspace": "To Workspace",
    "to file": "To CSV",
    "to csv": "To CSV",
    "terminator": "Terminator",
    "assertion": "Assertion",
    "modelica model": "Modelica Model",
    "modelica": "Modelica Model",
    "fmu": "Modelica Model",
}


def _resolve_block_type(lib_path: str, specs: dict[str, Any]) -> str:
    raw = lib_path.strip()
    if raw in specs:
        return raw
    tail = raw.replace("\\", "/").split("/")[-1].strip()
    if tail in specs:
        return tail
    key = tail.lower()
    if key in _LIB_BLOCK_ALIASES and _LIB_BLOCK_ALIASES[key] in specs:
        return _LIB_BLOCK_ALIASES[key]
    for k in specs:
        if k.lower() == key:
            return k
    raise ValueError(f"Unknown Simulink library block '{lib_path}'.")


def _parse_port_spec(port_spec: str, root: dict[str, Any] | None = None, output: bool = False) -> tuple[str, int]:
    parts = port_spec.strip().rsplit("/", 1)
    if len(parts) == 2 and not parts[1].isdigit():
        block = _find_block(root or {}, parts[0])
        if block is not None and _is_modelica(block):  # its ports have names: 'Motor/w'
            from modelica_support import port_names

            names = port_names(block["params"])[1 if output else 0]
            if parts[1] in names:
                return parts[0], names.index(parts[1])
            raise ValueError(f"'{parts[0]}' has no {'output' if output else 'input'} '{parts[1]}'. "
                             f"It has: {', '.join(names) or 'none'}.")
    if len(parts) != 2 or not parts[1].isdigit():
        raise ValueError(f"Expected 'BlockName/PortNumber', got '{port_spec}'.")
    return parts[0], max(0, int(parts[1]) - 1)


def new_system_command(model_name: str, res_path: Path) -> int:
    _ensure_octalink_path()
    import mvp_model
    import octalink_gui

    raw = Path(model_name)
    out_path = raw if raw.suffix.lower() == ".json" else Path.cwd() / f"{model_name}.json"
    doc = {
        "version": "4.1",
        "stop_time": "10.0",
        "dt": "0.01",
        "solver": "ode45",
        "backend": "python",
        "root": {"blocks": [], "wires": []},
    }
    saved = mvp_model.save_document(str(out_path), doc, octalink_gui.BLOCK_SPECS)
    res_path.write_text(json.dumps({"ok": True, "path": str(saved), "name": saved.stem}), encoding="utf-8")
    return 0


def save_system_command(model_spec: str, dest_spec: str | None) -> int:
    _ensure_octalink_path()
    import mvp_model
    import octalink_gui

    src_path = resolve_model_path(model_spec)
    doc = mvp_model.read_document(str(src_path), octalink_gui.BLOCK_SPECS)
    if dest_spec:
        dest = Path(dest_spec)
        if dest.suffix.lower() != ".json":
            dest = Path.cwd() / f"{dest_spec}.json"
    else:
        dest = src_path if src_path.suffix.lower() == ".json" else src_path.with_suffix(".json")
    mvp_model.save_document(str(dest), doc, octalink_gui.BLOCK_SPECS)
    return 0


def add_block_command(lib_path: str, dest_block_path: str, params_json: str | None) -> int:
    _ensure_octalink_path()
    import mvp_model
    import octalink_gui

    specs = octalink_gui.BLOCK_SPECS
    model_part, block_part = _split_target(dest_block_path)
    if not block_part:
        raise ValueError(f"Destination must be 'model/block', got '{dest_block_path}'.")
    model_path = resolve_model_path(model_part)
    doc = mvp_model.read_document(str(model_path), specs)
    root = doc.get("root", doc)
    blocks = root.setdefault("blocks", [])

    btype = _resolve_block_type(lib_path, specs)
    next_id = max((int(b.get("id", 0)) for b in blocks), default=0) + 1
    bname = block_part.split("/")[-1]
    if any(b.get("name") == bname for b in blocks):
        raise ValueError(f"Block '{bname}' already exists in '{model_part}'.")

    bparams = dict(specs[btype]["params"])
    modelica_changes = json.loads(params_json) if params_json and btype == "Modelica Model" else {}
    if params_json and not modelica_changes:
        extra = json.loads(params_json)
        for k, v in extra.items():
            matched = next((ek for ek in bparams if ek.lower() == k.lower()), k)
            bparams[matched] = str(v)

    col = len(blocks) % 6
    row = len(blocks) // 6
    blocks.append({
        "id": next_id,
        "type": btype,
        "name": bname,
        "x": 80 + col * 170,
        "y": 100 + row * 110,
        "params": bparams,
    })
    if modelica_changes:
        _set_modelica_params(root, blocks[-1], modelica_changes)
    mvp_model.save_document(str(model_path), doc, specs)
    return 0


def delete_block_command(target: str) -> int:
    _ensure_octalink_path()
    import mvp_model
    import octalink_gui

    specs = octalink_gui.BLOCK_SPECS
    model_part, block_part = _split_target(target)
    if not block_part:
        raise ValueError(f"Expected 'model/block', got '{target}'.")
    model_path = resolve_model_path(model_part)
    doc = mvp_model.read_document(str(model_path), specs)
    root = doc.get("root", doc)
    hit = _find_block(root, block_part)
    if hit is None:
        raise ValueError(f"Block '{block_part}' not found in '{model_part}'.")
    bid = hit["id"]
    root["blocks"] = [b for b in root.get("blocks", []) if b.get("id") != bid]
    root["wires"] = [
        w for w in root.get("wires", [])
        if w.get("from_block") != bid and w.get("to_block") != bid
    ]
    mvp_model.save_document(str(model_path), doc, specs)
    return 0


def add_line_command(model_spec: str, src_spec: str, dst_spec: str, label: str = "") -> int:
    _ensure_octalink_path()
    import mvp_model
    import octalink_gui

    specs = octalink_gui.BLOCK_SPECS
    model_path = resolve_model_path(model_spec)
    doc = mvp_model.read_document(str(model_path), specs)
    root = doc.get("root", doc)
    src_name, src_port = _parse_port_spec(src_spec, root, output=True)
    dst_name, dst_port = _parse_port_spec(dst_spec, root)
    src_blk = _find_block(root, src_name)
    dst_blk = _find_block(root, dst_name)
    if src_blk is None:
        raise ValueError(f"Source block '{src_name}' not found in '{model_spec}'.")
    if dst_blk is None:
        raise ValueError(f"Destination block '{dst_name}' not found in '{model_spec}'.")
    wires = root.setdefault("wires", [])
    wires[:] = [w for w in wires if not (w.get("to_block") == dst_blk["id"] and w.get("to_port") == dst_port)]
    wrec: dict[str, Any] = {
        "from_block": src_blk["id"],
        "from_port": src_port,
        "to_block": dst_blk["id"],
        "to_port": dst_port,
    }
    if label:
        wrec["label"] = label
    wires.append(wrec)
    mvp_model.save_document(str(model_path), doc, specs)
    return 0


def delete_line_command(model_spec: str, src_spec: str, dst_spec: str) -> int:
    _ensure_octalink_path()
    import mvp_model
    import octalink_gui

    specs = octalink_gui.BLOCK_SPECS
    model_path = resolve_model_path(model_spec)
    doc = mvp_model.read_document(str(model_path), specs)
    root = doc.get("root", doc)
    src_name, src_port = _parse_port_spec(src_spec, root, output=True)
    dst_name, dst_port = _parse_port_spec(dst_spec, root)
    src_blk = _find_block(root, src_name)
    dst_blk = _find_block(root, dst_name)
    if src_blk and dst_blk:
        root["wires"] = [
            w for w in root.get("wires", [])
            if not (
                w.get("from_block") == src_blk["id"]
                and w.get("from_port") == src_port
                and w.get("to_block") == dst_blk["id"]
                and w.get("to_port") == dst_port
            )
        ]
    mvp_model.save_document(str(model_path), doc, specs)
    return 0


def find_system_command(model_spec: str, res_path: Path, block_type: str = "") -> int:
    try:
        _ensure_octalink_path()
        import mvp_model
        import octalink_gui

        model_path = resolve_model_path(model_spec)
        doc = mvp_model.read_document(str(model_path), octalink_gui.BLOCK_SPECS)
        stem = model_path.stem
        indexed = _index_blocks_by_id(doc.get("root", doc))
        paths = [stem] if not block_type else []
        for _bid, (bpath, bdict) in indexed.items():
            if not block_type or bdict.get("type", "").lower() == block_type.lower():
                paths.append(f"{stem}/{bpath}")
        res_path.write_text(json.dumps({"ok": True, "paths": paths}), encoding="utf-8")
        return 0
    except Exception as exc:
        res_path.write_text(json.dumps({"ok": False, "error": str(exc)}), encoding="utf-8")
        return 0


def linmod_command(model_spec: str, res_path: Path) -> int:
    try:
        _ensure_octalink_path()
        import linear_analysis
        import mvp_model
        import octalink_gui

        model_path = resolve_model_path(model_spec)
        doc = mvp_model.read_document(str(model_path), octalink_gui.BLOCK_SPECS)
        data = linear_analysis.analyze_model(doc, octalink_gui.BLOCK_SPECS)
        A = data["A"].tolist()
        B = data["B"].tolist()
        C = data["C"].tolist()
        D_val = data["D"]
        D = D_val.tolist() if hasattr(D_val, "tolist") else [[float(D_val)]]
        res_path.write_text(json.dumps({"ok": True, "A": A, "B": B, "C": C, "D": D}), encoding="utf-8")
        return 0
    except Exception as exc:
        res_path.write_text(json.dumps({"ok": False, "error": str(exc)}), encoding="utf-8")
        return 0


def slbuild_command(model_spec: str, out_base: str, res_path: Path) -> int:
    try:
        _ensure_octalink_path()
        import c_export
        import mvp_model
        import octalink_gui

        model_path = resolve_model_path(model_spec)
        doc = mvp_model.read_document(str(model_path), octalink_gui.BLOCK_SPECS)
        dt = float(doc.get("dt", 0.01))
        base = Path(out_base) if out_base else (Path.cwd() / f"{model_path.stem}_ert_rtw" / model_path.stem)
        base.parent.mkdir(parents=True, exist_ok=True)
        hdr, src = c_export.export_c_model(doc, octalink_gui.BLOCK_SPECS, dt, base)
        res_path.write_text(json.dumps({"ok": True, "header": str(hdr), "source": str(src)}), encoding="utf-8")
        return 0
    except Exception as exc:
        res_path.write_text(json.dumps({"ok": False, "error": str(exc)}), encoding="utf-8")
        return 0


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if not args:
        print("Usage: sim_cli.py <run|get_param|set_param|new_system|save_system|add_block|delete_block|add_line|delete_line|find_system|linmod|slbuild> ...", file=sys.stderr)
        return 2
    cmd = args[0]
    try:
        if cmd == "run" and len(args) == 3:
            return run_sim_command(Path(args[1]), Path(args[2]))
        if cmd == "get_param" and len(args) == 4:
            return get_param_command(args[1], args[2], Path(args[3]))
        if cmd == "set_param" and len(args) == 4:
            return set_param_command(args[1], args[2], args[3])
        if cmd == "new_system" and len(args) == 3:
            return new_system_command(args[1], Path(args[2]))
        if cmd == "save_system" and len(args) in (2, 3):
            return save_system_command(args[1], args[2] if len(args) == 3 else None)
        if cmd == "add_block" and len(args) in (3, 4):
            return add_block_command(args[1], args[2], args[3] if len(args) == 4 else None)
        if cmd == "delete_block" and len(args) == 2:
            return delete_block_command(args[1])
        if cmd == "add_line" and len(args) in (4, 5):
            return add_line_command(args[1], args[2], args[3], args[4] if len(args) == 5 else "")
        if cmd == "delete_line" and len(args) == 4:
            return delete_line_command(args[1], args[2], args[3])
        if cmd == "find_system" and len(args) in (3, 4):
            return find_system_command(args[1], Path(args[2]), args[3] if len(args) == 4 else "")
        if cmd == "linmod" and len(args) == 3:
            return linmod_command(args[1], Path(args[2]))
        if cmd == "slbuild" and len(args) == 4:
            return slbuild_command(args[1], args[2], Path(args[3]))
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"Invalid arguments: {args}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
