# SPDX-License-Identifier: GPL-3.0-or-later
"""Persistent, isolated GNU Octave kernel bridge for OctaLab.

Drives an unmodified vanilla `octave-cli` process with:
- Private isolated init file (never touches ~/.octaverc)
- Sentinel-framed execution supporting multi-line scripts, errors, and live output
- Live Workspace JSON snapshots (`whos`), Variable Editor 2D slices, and Figure capture
- Out-of-band UI events (`simulink`, `open_system`, `openvar`, `edit`, `clc`)
- Clean interrupt / restart recovery without freezing the GUI
"""

from __future__ import annotations

import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from octalab.discovery import OctaveInstall, PACKAGE_ROOT
from octalab.profile import ProfilePaths

EVENT_RE = re.compile(r"__OCTALAB_EVENT__(.*?)__END_EVENT__")
PWD_RE = re.compile(r"__OCTALAB_PWD__(.*?)__END__")
WHOS_RE = re.compile(r"__OCTALAB_WHOS__(.*?)__END__")
FIGS_RE = re.compile(r"__OCTALAB_FIGS__(.*?)__END__")
DONE_RE = re.compile(r"__OCTALAB_DONE__(\d+)__(ok|err)__END__")
VAR_RE = re.compile(r"__OCTALAB_VAR__(\d+)__(.*?)__END__")
PKG_RE = re.compile(r"__OCTALAB_PKG__(\d+)__(.*?)__END__")
READY_MARKER = "__OCTALAB_KERNEL_READY__"


@dataclass
class ExecutionResult:
    seq: int
    ok: bool
    output: str
    error: str
    cwd: str
    workspace: list[dict[str, Any]] = field(default_factory=list)
    figures: list[dict[str, Any]] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)
    elapsed_ms: float = 0.0


class OctaveKernel:
    """Persistent subprocess wrapper around unmodified GNU Octave (`octave-cli`)."""

    def __init__(
        self,
        install: OctaveInstall,
        profile: ProfilePaths,
        cwd: Path | None = None,
        embed_figures: bool = True,
        on_output: Callable[[str, bool], None] | None = None,
        on_event: Callable[[str, dict[str, Any]], None] | None = None,
    ) -> None:
        self.install = install
        self.profile = profile
        self.initial_cwd = (cwd or Path.cwd()).resolve()
        self.embed_figures = embed_figures
        self.on_output = on_output
        self.on_event = on_event

        self._proc: subprocess.Popen[str] | None = None
        self._lock = threading.Lock()
        self._seq = 0
        self._alive = False
        self._cwd = str(self.initial_cwd)
        self._line_queue: queue.Queue[str | None] = queue.Queue()
        self._reader_thread: threading.Thread | None = None

    @property
    def is_alive(self) -> bool:
        return self._alive and self._proc is not None and self._proc.poll() is None

    @property
    def cwd(self) -> str:
        return self._cwd

    def _build_env(self) -> dict[str, str]:
        env = dict(os.environ)
        # Keep vanilla user init files completely out of the session
        for key in ("OCTAVE_SITE_INITFILE", "OCTAVE_VERSION_INITFILE", "OCTAVE_INITFILE"):
            env.pop(key, None)
        env["OCTAVE_HISTFILE"] = str(self.profile.octave_histfile)
        env["OCTALAB_ACTIVE"] = "1"
        env["OCTALAB_EMBED_FIGURES"] = "1" if self.embed_figures else "0"
        env["OCTALAB_FIGURES_DIR"] = str(self.profile.figures_dir)
        env["OCTALAB_BRIDGE_DIR"] = str(self.profile.bridge_dir)
        env["OCTALAB_OCTAVE"] = str(self.install.cli_exe)
        env["OCTALINK_OCTAVE"] = str(self.install.cli_exe)
        env["OCTALAB_PYTHON"] = sys.executable
        env["OCTALAB_SIM_CLI"] = str((PACKAGE_ROOT / "sim_cli.py").resolve())
        env["OCTALAB_OCTC_CLI"] = str((PACKAGE_ROOT / "octc_cli.py").resolve())
        env["OCTALAB_MODELICA_CLI"] = str((PACKAGE_ROOT / "modelica_cli.py").resolve())
        env["OCTALAB_LIBRESOLVE_CLI"] = str((PACKAGE_ROOT / "libresolve_cli.py").resolve())
        try:
            from octalab import libresolve_bridge
            libresolve_bridge.activate()
            if os.environ.get("OCTALINK_LIBRESOLVE"):
                env["OCTALINK_LIBRESOLVE"] = os.environ["OCTALINK_LIBRESOLVE"]
        except Exception:
            pass
        env["PYTHONIOENCODING"] = "utf-8"
        # Isolate GNU Octave's own Qt/plugin runtime from Python's PyQt6 runtime
        env.pop("QT_PLUGIN_PATH", None)
        env.pop("CONDA_DLL_SEARCH_MODIFICATION_ENABLE", None)
        if self.embed_figures:
            env["QT_QPA_PLATFORM"] = "offscreen"
        # Ensure Octave's bundled mingw64/bin is discoverable FIRST for Octave's child process
        oct_bin = str(self.install.cli_exe.parent)
        env["PATH"] = oct_bin + os.pathsep + env.get("PATH", "")
        # On Windows Octave's Qt is told where its plugins are, as Octave's own octave.bat does.
        # Without them octave-svgconvert, which print runs, waits for ever behind a message box.
        if os.name == "nt":
            home = self.install.cli_exe.parent.parent
            for plugins in (home / "qt6" / "plugins", home / "qt5" / "plugins", home / "plugins"):
                if plugins.is_dir():
                    env["QT_PLUGIN_PATH"] = str(plugins)
                    break
        # conda's gnuplot looks for its PostScript files in the folder it was packaged in. In
        # a finished executable that folder is gone, and every figure would be a blank picture.
        for prologue in self.install.cli_exe.parent.parent.glob("share/gnuplot/*/PostScript/prologue.ps"):
            env["GNUPLOT_PS_DIR"] = str(prologue.parent)
        return env

    def start(self, timeout: float = 60.0) -> None:
        with self._lock:
            self._start_locked(timeout=timeout)

    def _start_locked(self, timeout: float = 60.0) -> None:
        self._stop_locked()
        # Use octave-cli when running from a bundled Windows runtime (zero Qt6 GUI
        # startup delay on headless runners; figures fall back to gnuplot/fltk cleanly).
        use_gui = bool(self.embed_figures and self.install.gui_exe)
        if os.name == "nt" and os.environ.get("OCTALAB_BUNDLED") == "1":
            use_gui = False
        exe = self.install.gui_exe if use_gui else self.install.cli_exe
        cmd = [
            str(exe),
            "--no-gui",
            "--no-init-file",
            "--quiet",
            "--no-line-editing",
            "--no-history",
            "--interactive",
        ]
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self._proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            cwd=str(self.initial_cwd),
            env=self._build_env(),
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=creationflags,
        )
        self._line_queue = queue.Queue()
        self._alive = True
        self._reader_thread = threading.Thread(
            target=self._stdout_reader, args=(self._proc,), daemon=True, name="octalab-octave-reader"
        )
        self._reader_thread.start()

        init_path = str(self.profile.octaverc_file).replace("\\", "/").replace("'", "''")
        boot_cmd = (
            "PS1(''); PS2(''); crash_dumps_octave_core(false); "
            "try; warning('off', 'Octave:graphics:fltk'); catch; end; "
            f"source('{init_path}'); "
            f"fprintf('\\n{READY_MARKER}\\n'); fflush(stdout);\n"
        )
        assert self._proc.stdin is not None
        self._proc.stdin.write(boot_cmd)
        self._proc.stdin.flush()

        deadline = time.monotonic() + timeout
        boot_noise: list[str] = []
        while time.monotonic() < deadline:
            remaining = max(0.05, deadline - time.monotonic())
            try:
                line = self._line_queue.get(timeout=min(0.25, remaining))
            except queue.Empty:
                if self._proc.poll() is not None:
                    raise RuntimeError(
                        f"GNU Octave exited during startup (code {self._proc.returncode}): "
                        + "".join(boot_noise[-10:])
                    )
                continue
            if line is None:
                raise RuntimeError("GNU Octave closed stdout during startup.")
            if READY_MARKER in line:
                return
            boot_noise.append(line)
        raise TimeoutError(f"GNU Octave did not become ready within {timeout:.1f}s.")

    def _stdout_reader(self, proc: subprocess.Popen[str]) -> None:
        assert proc.stdout is not None
        try:
            for line in proc.stdout:
                self._line_queue.put(line)
        except Exception:
            pass
        finally:
            self._line_queue.put(None)

    def stop(self) -> None:
        with self._lock:
            self._stop_locked()

    def _stop_locked(self) -> None:
        self._alive = False
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        try:
            if proc.poll() is None:
                try:
                    if proc.stdin:
                        proc.stdin.write("quit;\n")
                        proc.stdin.flush()
                except OSError:
                    pass
                try:
                    proc.wait(timeout=1.5)
                except subprocess.TimeoutExpired:
                    proc.terminate()
                    try:
                        proc.wait(timeout=2.0)
                    except subprocess.TimeoutExpired:
                        proc.kill()
        except Exception:
            pass

    def restart(self) -> None:
        with self._lock:
            self._start_locked()

    def interrupt(self) -> None:
        """Stop a runaway Octave computation and respawn a clean session."""
        # Terminate outside the execution lock so a blocked execute() unblocks immediately.
        proc = self._proc
        self._alive = False
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass

    def _next_seq(self) -> int:
        self._seq += 1
        return self._seq

    def execute(
        self,
        code: str,
        *,
        capture_workspace: bool = True,
        capture_figures: bool = True,
        silent: bool = False,
        timeout: float = 300.0,
    ) -> ExecutionResult:
        """Execute arbitrary MATLAB/Octave code in the persistent base workspace."""
        t0 = time.monotonic()
        with self._lock:
            if not self.is_alive:
                self._start_locked()
            seq = self._next_seq()

            stripped = code.strip()
            # Handle MATLAB-style IDE commands directly for instant responsiveness
            if stripped == "clc" or stripped == "clc;":
                ev = {"kind": "clc", "payload": {}}
                if self.on_event:
                    self.on_event("clc", {})
                return ExecutionResult(
                    seq=seq, ok=True, output="", error="", cwd=self._cwd, events=[ev],
                    elapsed_ms=(time.monotonic() - t0) * 1000.0,
                )

            m_edit = re.match(r"^edit(?:\s+['\"]?([^'\";]+)['\"]?|\(\s*['\"]([^'\"]+)['\"]\s*\))\s*;?$", stripped)
            if m_edit:
                target = (m_edit.group(1) or m_edit.group(2) or "").strip()
                ev = {"kind": "edit", "payload": {"file": target}}
                if self.on_event:
                    self.on_event("edit", ev["payload"])
                return ExecutionResult(
                    seq=seq, ok=True, output="", error="", cwd=self._cwd, events=[ev],
                    elapsed_ms=(time.monotonic() - t0) * 1000.0,
                )

            # Write user snippet to an isolated temporary file and execute via evalin/source
            # so multi-line blocks, strings, comments, and errors never desync the REPL.
            code_file = self.profile.tmp_dir / f"octalab_cmd_{seq}.m"
            code_file.write_text(code + "\n", encoding="utf-8")
            code_path_oct = str(code_file).replace("\\", "/").replace("'", "''")

            whos_stmt = (
                "fprintf('\\n__OCTALAB_WHOS__%s__END__\\n', octalab_whos_json()); "
                if capture_workspace
                else ""
            )
            figs_stmt = (
                f"fprintf('__OCTALAB_FIGS__%s__END__\\n', octalab_capture_figures({seq})); "
                if (capture_figures and self.embed_figures)
                else ""
            )
            # The user's code may contain `clear`, so set the status only after it has run.
            runner = (
                "try\n"
                f"  source('{code_path_oct}');\n"
                "  __octalab_ok__ = 'ok';\n"
                "catch __octalab_err__\n"
                "  __octalab_ok__ = 'err';\n"
                "  fprintf('__OCTALAB_ERR__%s\\n', __octalab_err__.message);\n"
                "  if (isfield(__octalab_err__, 'stack') && ~isempty(__octalab_err__.stack))\n"
                "    for __octalab_k__ = 1:numel(__octalab_err__.stack)\n"
                "      __octalab_st__ = __octalab_err__.stack(__octalab_k__);\n"
                "      if (isempty(strfind(__octalab_st__.file, 'octalab_cmd_')))\n"
                "        fprintf('__OCTALAB_ERR__  at %s (line %d)\\n', __octalab_st__.name, __octalab_st__.line);\n"
                "      endif\n"
                "    endfor\n"
                "  endif\n"
                "end_try_catch\n"
                "fprintf('\\n__OCTALAB_PWD__%s__END__\\n', pwd());\n"
                f"{whos_stmt}"
                f"{figs_stmt}"
                f"fprintf('__OCTALAB_DONE__{seq}__%s__END__\\n', __octalab_ok__);\n"
                "fflush(stdout);\n"
            )
            runner_file = self.profile.tmp_dir / f"octalab_run_{seq}.m"
            runner_file.write_text(runner, encoding="utf-8")
            runner_path_oct = str(runner_file).replace("\\", "/").replace("'", "''")

            assert self._proc is not None and self._proc.stdin is not None
            try:
                self._proc.stdin.write(f"source('{runner_path_oct}');\n")
                self._proc.stdin.flush()
            except OSError as exc:
                self._alive = False
                return ExecutionResult(
                    seq=seq, ok=False, output="", error=f"Octave pipe error: {exc}",
                    cwd=self._cwd, elapsed_ms=(time.monotonic() - t0) * 1000.0,
                )

            out_lines: list[str] = []
            err_lines: list[str] = []
            events: list[dict[str, Any]] = []
            workspace: list[dict[str, Any]] = []
            figures: list[dict[str, Any]] = []
            ok = True
            finished = False

            deadline = time.monotonic() + timeout
            try:
                while time.monotonic() < deadline:
                    try:
                        line = self._line_queue.get(timeout=0.1)
                    except queue.Empty:
                        if not self.is_alive:
                            err_lines.append("Execution interrupted (GNU Octave restarted on next command).")
                            ok = False
                            finished = True
                            break
                        continue

                    if line is None:
                        self._alive = False
                        err_lines.append("GNU Octave process terminated.")
                        ok = False
                        finished = True
                        break

                    # Strip any stray interactive prompts and benign fontconfig/fltk noise
                    clean = re.sub(r"^(?:octave:\d+>\s*)+", "", line)
                    stripped = clean.strip()
                    if stripped.startswith("DEBUG: FC_WEIGHT") or stripped.startswith("warning: using the fltk graphics toolkit") or stripped.startswith("The FLTK graphics toolkit is not actively maintained") or stripped.startswith("of limitations that are unlikely to be fixed") or stripped.startswith("The qt toolkit is recommended instead"):
                        continue

                    m_done = DONE_RE.search(clean)
                    if m_done and int(m_done.group(1)) == seq:
                        ok = m_done.group(2) == "ok" and not err_lines
                        finished = True
                        break

                    m_pwd = PWD_RE.search(clean)
                    if m_pwd:
                        self._cwd = m_pwd.group(1).strip()
                        continue

                    m_whos = WHOS_RE.search(clean)
                    if m_whos:
                        try:
                            parsed = json.loads(m_whos.group(1))
                            workspace = parsed if isinstance(parsed, list) else []
                        except ValueError:
                            workspace = []
                        continue

                    m_figs = FIGS_RE.search(clean)
                    if m_figs:
                        try:
                            parsed = json.loads(m_figs.group(1))
                            figures = parsed if isinstance(parsed, list) else []
                        except ValueError:
                            figures = []
                        continue

                    m_ev = EVENT_RE.search(clean)
                    if m_ev:
                        try:
                            ev_obj = json.loads(m_ev.group(1))
                            events.append(ev_obj)
                            if self.on_event:
                                self.on_event(ev_obj.get("kind", ""), ev_obj.get("payload", {}))
                        except ValueError:
                            pass
                        continue

                    if clean.startswith("__OCTALAB_ERR__"):
                        msg = clean[len("__OCTALAB_ERR__"):]
                        err_lines.append(msg)
                        if self.on_output and not silent:
                            self.on_output(msg, True)
                        continue

                    if clean:
                        out_lines.append(clean)
                        if self.on_output and not silent:
                            self.on_output(clean, False)

                if not finished:
                    self.interrupt()
                    err_lines.append(f"Execution timed out after {timeout:.1f}s.")
                    ok = False
            finally:
                for tmpf in (code_file, runner_file):
                    try:
                        tmpf.unlink(missing_ok=True)
                    except OSError:
                        pass

            return ExecutionResult(
                seq=seq,
                ok=ok,
                output="".join(out_lines),
                error="".join(err_lines),
                cwd=self._cwd,
                workspace=workspace,
                figures=figures,
                events=events,
                elapsed_ms=(time.monotonic() - t0) * 1000.0,
            )

    def fetch_variable(self, name: str, max_rows: int = 200, max_cols: int = 50) -> dict[str, Any]:
        """Fetch a 2D slice of a workspace variable for the Variable Editor."""
        safe = re.sub(r"[^A-Za-z0-9_]", "", name)
        if not safe:
            return {"ok": False, "error": "Invalid variable name."}
        res = self.execute(
            f"fprintf('__OCTALAB_VAR__{self._seq + 1}__%s__END__\\n', octalab_getvar_json('{safe}', {max_rows}, {max_cols}));",
            capture_workspace=False,
            capture_figures=False,
            silent=True,
        )
        m = VAR_RE.search(res.output)
        if not m:
            return {"ok": False, "error": res.error or "Variable not found."}
        try:
            return json.loads(m.group(2))
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}

    def list_packages(self) -> list[dict[str, Any]]:
        """Query installed Octave Forge packages and their loaded state."""
        res = self.execute(
            f"fprintf('__OCTALAB_PKG__{self._seq + 1}__%s__END__\\n', octalab_pkg_json());",
            capture_workspace=False,
            capture_figures=False,
            silent=True,
        )
        m = PKG_RE.search(res.output)
        if not m:
            return []
        try:
            data = json.loads(m.group(2))
            return data if isinstance(data, list) else []
        except ValueError:
            return []

    def list_completions(self, prefix: str) -> list[str]:
        """Ask GNU Octave's native `completion_matches` for tab completions."""
        if not prefix or not re.match(r"^[A-Za-z_][A-Za-z0-9_.]*$", prefix):
            return []
        escaped = prefix.replace("'", "''")
        res = self.execute(
            f"__octalab_c__ = completion_matches('{escaped}'); "
            "if (iscell(__octalab_c__)); fprintf('%s\\n', jsonencode(__octalab_c__(1:min(end, 40)))); "
            "elseif (ischar(__octalab_c__)); fprintf('%s\\n', jsonencode(cellstr(__octalab_c__)(1:min(end, 40)))); "
            "else; fprintf('[]\\n'); endif; clear __octalab_c__;",
            capture_workspace=False,
            capture_figures=False,
            silent=True,
            timeout=5.0,
        )
        for line in res.output.splitlines():
            line = line.strip()
            if line.startswith("["):
                try:
                    items = json.loads(line)
                    if isinstance(items, list):
                        return sorted({str(x).strip() for x in items if str(x).strip()})
                except ValueError:
                    pass
        return []
