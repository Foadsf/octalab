# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless CLI runner called by Octave's `simmodelica()`, `compilemodelica()` and `jmodelica()` shims."""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from octalab import modelica_bridge as bridge


def _value(record: dict[str, str]) -> Any:
    """A number, a matrix or a text as octalab_modelica_invoke.m writes it."""
    kind, text = record["kind"], record["text"]
    if kind == "number":
        return float(text)
    if kind == "matrix":
        return [[float(cell) for cell in row.split()] for row in text.strip("[]").split(";")]
    return text


def _named(records: Any) -> dict[str, Any]:
    if isinstance(records, dict):
        records = [records]                     # jsonencode writes a 1x1 struct array as an object
    return {str(record["name"]): _value(record) for record in records or []}


def _field_names(names: list[str]) -> list[str]:
    """Octave field names for Modelica names, unique in the struct."""
    fields: list[str] = []
    for name in names:
        clean = re.sub(r"[^A-Za-z0-9_]", "_", name).strip("_")
        clean = clean if re.match(r"[A-Za-z]", clean) else f"v_{clean}"
        unique, number = clean, 2
        while unique in fields:
            unique, number = f"{clean}_{number}", number + 1
        fields.append(unique)
    return fields


def _simulate(request: dict[str, Any], cwd: Path) -> dict[str, Any]:
    given = _named(request.get("options"))
    unknown = [key for key in given if key.lower() not in ("stoptime", "fixedstep", "solver", "backend", "variables")]
    options = {key.lower(): value for key, value in given.items()}
    if unknown:
        raise ValueError(f"unknown option {', '.join(unknown)}. Use StopTime, FixedStep, Solver, Backend, "
                         "Variables, Parameters or Inputs.")
    support = bridge.octalink_support()
    inputs = _named(request.get("inputs"))
    for name, value in inputs.items():
        if isinstance(value, list) and (len(value) < 2 or any(len(row) != 2 for row in value)):
            raise ValueError(f"input {name}: give a number, a two-column matrix [time, value] or an expression of t.")
    result = bridge.simulate_model(
        request["model"], request.get("class", ""),
        stop_time=options.get("stoptime"), step=options.get("fixedstep"),
        solver=str(options.get("solver", "ode45")), backend=str(options.get("backend", "python")),
        parameters=_named(request.get("parameters")), inputs=inputs,
        variables=support.names_in(options["variables"]) if "variables" in options else None,
        cwd=cwd, octave_executable=os.environ.get("OCTALAB_OCTAVE") or os.environ.get("OCTALINK_OCTAVE"),
    )
    result["fields"] = _field_names(result["names"])
    return result


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if len(args) != 3 or args[0] not in ("simulate", "compile", "status", "install"):
        print("Usage: modelica_cli.py <simulate|compile|status|install> <req.json> <res.json>", file=sys.stderr)
        return 2
    mode, req_path, res_path = args[0], Path(args[1]), Path(args[2])
    try:
        request = json.loads(req_path.read_text(encoding="utf-8"))
        cwd = Path(request.get("cwd") or ".").resolve()
        bridge.activate()
        if mode == "simulate":
            payload = _simulate(request, cwd)
        elif mode == "compile":
            payload = bridge.compile_model(request["model"], request.get("class", ""), request.get("output", ""), cwd)
        elif mode == "install":
            payload = bridge.install_jmodelica_release()
        else:
            payload = bridge.status()
        payload = {"ok": True, **payload}
    except Exception as exc:
        payload = {"ok": False, "error": str(exc) or type(exc).__name__}
    res_path.write_text(json.dumps(payload), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
