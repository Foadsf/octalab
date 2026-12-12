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
    if not model_spec.lower().endswith(".json"):
        names.append(f"{model_spec}.json")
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
            if param_name in bparams:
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
        bparams = hit.setdefault("params", {})
        spec_params = specs[hit["type"]]["params"]
        matched_key = next(
            (k for k in list(bparams) + list(spec_params) if k.lower() == param_name.lower()),
            param_name,
        )
        bparams[matched_key] = param_value

    mvp_model.save_document(str(model_path), doc, specs)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if not args:
        print("Usage: sim_cli.py <run|get_param|set_param> ...", file=sys.stderr)
        return 2
    cmd = args[0]
    if cmd == "run" and len(args) == 3:
        return run_sim_command(Path(args[1]), Path(args[2]))
    if cmd == "get_param" and len(args) == 4:
        return get_param_command(args[1], args[2], Path(args[3]))
    if cmd == "set_param" and len(args) == 4:
        return set_param_command(args[1], args[2], args[3])
    print(f"Invalid arguments: {args}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
