# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless CLI runner called by Octave's `solveees()`, `eesprop()`, `buckinghampi()` and `libresolve()` shims."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from octalab import libresolve_bridge as bridge


def _sanitize_field(name: str, used: set[str]) -> str:
    clean = re.sub(r"[^A-Za-z0-9_]", "_", name).strip("_")
    clean = clean if re.match(r"^[A-Za-z]", clean) else f"v_{clean}"
    cand, n = clean, 2
    while cand in used:
        cand, n = f"{clean}_{n}", n + 1
    used.add(cand)
    return cand


def _parse_pairs(records: Any) -> dict[str, Any]:
    if isinstance(records, dict):
        records = [records]
    out: dict[str, Any] = {}
    for rec in records or []:
        name = str(rec["name"])
        kind, text = rec["kind"], rec["text"]
        out[name] = float(text) if kind == "number" else text
    return out


def _cmd_solve(req: dict[str, Any], cwd: Path) -> dict[str, Any]:
    params = _parse_pairs(req.get("parameters"))
    opts = {k.lower(): v for k, v in _parse_pairs(req.get("options")).items()}
    auto_units = bool(opts.get("autounits", False))
    strict_units = bool(opts.get("strictunits", False))
    res = bridge.solve_model(
        req["model"],
        parameters={k: float(v) for k, v in params.items()},
        auto_units=auto_units,
        strict_units=strict_units,
        cwd=cwd,
    )
    used: set[str] = set()
    names, fields, values, units = [], [], [], []
    for var_name, meta in (res.get("variables") or {}).items():
        names.append(var_name)
        fields.append(_sanitize_field(var_name, used))
        values.append(float(meta["value"]))
        units.append(str(meta.get("unit", "-")))
    return {
        "model": res.get("model", ""),
        "elapsed_ms": float(res.get("elapsedMs", 0.0)),
        "unit_system": str(res.get("unitSystem", "")),
        "units_consistent": bool(res.get("unitsConsistent", True)),
        "names": names,
        "fields": fields,
        "values": values,
        "units": units,
        "pi_groups": res.get("piGroups", []),
    }


def _cmd_prop(req: dict[str, Any]) -> dict[str, Any]:
    inputs = {k: float(v) for k, v in _parse_pairs(req.get("inputs")).items()}
    return bridge.fluid_properties(req["fluid"], inputs, str(req.get("unit_system", "")))


def _cmd_pi(req: dict[str, Any]) -> dict[str, Any]:
    rep_raw = str(req.get("repeating", "") or "").strip()
    rep = [p.strip() for p in re.split(r"[,;\s]+", rep_raw) if p.strip()] if rep_raw else None
    return bridge.buckingham_pi(req["spec"], rep)


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if len(args) != 3 or args[0] not in ("solve", "prop", "pi", "status", "install"):
        print("Usage: libresolve_cli.py <solve|prop|pi|status|install> <req.json> <res.json>", file=sys.stderr)
        return 2
    mode, req_path, res_path = args[0], Path(args[1]), Path(args[2])
    try:
        request = json.loads(req_path.read_text(encoding="utf-8"))
        cwd = Path(request.get("cwd") or ".").resolve()
        bridge.activate()
        if mode == "solve":
            payload = _cmd_solve(request, cwd)
        elif mode == "prop":
            payload = _cmd_prop(request)
        elif mode == "pi":
            payload = _cmd_pi(request)
        elif mode == "install":
            payload = bridge.install_libresolve_release()
        else:
            payload = bridge.status()
        payload = {"ok": True, **payload}
    except Exception as exc:
        payload = {"ok": False, "error": str(exc) or type(exc).__name__}
    res_path.write_text(json.dumps(payload), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
