# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless CLI runner called by Octave's `octc()`, `mcc()`, and `codegen()` shims."""

from __future__ import annotations

import json
import sys
from pathlib import Path

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from octalab.octc_bridge import (
    discover_octc,
    run_octc_raw,
    translate_codegen_args,
    translate_mcc_args,
)


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if len(args) < 3:
        print("Usage: octc_cli.py <octc|mcc|codegen> <req.json> <res.json>", file=sys.stderr)
        return 2

    mode, req_path, res_path = args[0], Path(args[1]), Path(args[2])
    req = json.loads(req_path.read_text(encoding="utf-8"))
    cwd = Path(req.get("cwd") or ".").resolve()
    raw_args = [str(a) for a in (req.get("args") or [])]

    try:
        inst = discover_octc()
        if inst is None:
            res_path.write_text(
                json.dumps({
                    "ok": False,
                    "error": (
                        "octc binary not found. Run `python launch_octalab.py --install-octc` "
                        "or open Apps -> Application Compiler / Coder to install octc."
                    ),
                }),
                encoding="utf-8",
            )
            return 0

        open_file = ""
        output_path = ""
        if mode == "octc":
            octc_args = raw_args
        elif mode == "mcc":
            octc_args, output_path = translate_mcc_args(raw_args, cwd)
        elif mode == "codegen":
            octc_args, output_path, want_report = translate_codegen_args(raw_args, cwd)
            if want_report and output_path.lower().endswith(".c"):
                open_file = output_path
        else:
            raise ValueError(f"Unknown mode: {mode}")

        run_res = run_octc_raw(octc_args, install=inst, cwd=cwd)
        payload = {
            "ok": run_res.ok,
            "returncode": run_res.returncode,
            "command": " ".join(run_res.command),
            "stdout": run_res.stdout,
            "stderr": run_res.stderr,
            "output_path": output_path,
            "open_file": open_file if run_res.ok else "",
            "error": "" if run_res.ok else (run_res.stderr or run_res.stdout or f"octc exited {run_res.returncode}"),
        }
        res_path.write_text(json.dumps(payload), encoding="utf-8")
        return 0
    except Exception as exc:
        res_path.write_text(json.dumps({"ok": False, "error": str(exc)}), encoding="utf-8")
        return 0


if __name__ == "__main__":
    sys.exit(main())
