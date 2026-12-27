#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Launch OctaLab — MATLAB & Simulink-style IDE on unmodified GNU Octave + OctaLink.

Directly mirrors freecad-nxstyle's zero-fork launcher architecture:
- Discovers vanilla GNU Octave without patching or touching ~/.octaverc
- Creates an isolated private profile under %LOCALAPPDATA%/OctaLab/profile-<ver>
  (or ~/.local/share/octalab/profile-<ver> on Linux, ~/Library/Application Support/OctaLab on macOS)
- Embeds unmodified vendor/octalink for Simulink-style block diagram modeling
- Installs JModelica for Modelica models on request (--install-jmodelica)
- Supports --list, --octave PATH, --reset-profile, --eval CODE, --smoke-test OUTDIR

Usage:
    python launch_octalab.py [files...]
    python launch_octalab.py --list
    python launch_octalab.py --octave PATH
    python launch_octalab.py --reset-profile
    python launch_octalab.py --eval "disp(magic(3))"
    python launch_octalab.py --model mwe_dc_motor
    python launch_octalab.py --install-jmodelica
    python launch_octalab.py --smoke-test smoke_out
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path


def _configure_pyqt6_plugins() -> None:
    """Point Qt6 at PyQt6's own bundled plugins dir (survives SFX/AppImage relocation)."""
    try:
        import PyQt6  # type: ignore
        plug = Path(PyQt6.__file__).resolve().parent / "Qt6" / "plugins"
        if plug.is_dir():
            os.environ["QT_PLUGIN_PATH"] = str(plug)
    except Exception:
        pass


_configure_pyqt6_plugins()

from octalab import __version__, libresolve_bridge, modelica_bridge
from octalab.discovery import discover_octaves, find_octalink_dir, find_octc_dir
from octalab.kernel import OctaveKernel
from octalab.octc_bridge import discover_octc, install_octc_release
from octalab.profile import ensure_profile


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="launch_octalab.py",
        description="Run unmodified GNU Octave + OctaLink inside a MATLAB & Simulink-style IDE.",
    )
    p.add_argument("files", nargs="*", help="Scripts (.m), Live Scripts (.omlx), Modelica (.mo), LibreSolvE (.lse/.ees/.eez), or Simulink models (.json) to open.")
    p.add_argument("--list", action="store_true", help="List discovered GNU Octave installations and OctaLink status.")
    p.add_argument("--octave", metavar="PATH", help="Explicit path to octave-cli / octave executable.")
    p.add_argument("--octc", metavar="PATH", help="Explicit path to octc AOT compiler binary.")
    p.add_argument(
        "--install-octc",
        action="store_true",
        help="Download and SHA-256-verify the official Foadsf/octc release binary into OctaLab's isolated tools dir.",
    )
    p.add_argument("--jmodelica", metavar="DIR", help="Explicit path to an unpacked JModelica bundle or wheel.")
    p.add_argument(
        "--install-jmodelica",
        nargs="?",
        const="",
        metavar="WHEEL",
        help=f"Download and SHA-256-verify JModelica {modelica_bridge.JMODELICA_RELEASE} into OctaLab's isolated tools dir, "
        "or install it from a wheel file downloaded before.",
    )
    p.add_argument("--libresolve", metavar="PATH", help="Explicit path to the LibreSolvE CLI executable (lse).")
    p.add_argument(
        "--install-libresolve",
        nargs="?",
        const="",
        metavar="BINARY",
        help=f"Download and SHA-256-verify LibreSolvE CLI {libresolve_bridge.LIBRESOLVE_RELEASE} into OctaLab's isolated tools dir, "
        "or install it from a local binary downloaded before.",
    )
    p.add_argument("--profile-dir", metavar="DIR", help="Override private profile directory.")
    p.add_argument("--reset-profile", action="store_true", help="Wipe and recreate the private OctaLab profile.")
    p.add_argument("--model", metavar="NAME_OR_PATH", help="Open a Simulink (OctaLink) model on startup.")
    p.add_argument("--theme", choices=("light", "dark"), help="Start with MATLAB Light or R2025a Dark theme.")
    p.add_argument("--eval", metavar="CODE", help="Run MATLAB/Octave code headlessly in the isolated kernel and exit.")
    p.add_argument(
        "--headless-check",
        action="store_true",
        help="Verify bundled GNU Octave, OctaLink, octc, MATLAB compat shims, and PyQt6 headlessly.",
    )
    p.add_argument(
        "--smoke-test",
        metavar="OUTDIR",
        help="Run end-to-end automated self-test (kernel, shims, figure capture, sim(), GUI screenshots) in a throwaway profile.",
    )
    return p


def _cmd_list(explicit: str | None, explicit_octc: str | None = None) -> int:
    installs = discover_octaves(explicit)
    if not installs:
        print("No GNU Octave installation found. Install GNU Octave or pass --octave PATH.")
    else:
        print(f"Discovered {len(installs)} GNU Octave installation(s):")
        for i, inst in enumerate(installs, 1):
            gui_s = f" (gui: {inst.gui_exe})" if inst.gui_exe else ""
            print(f"  {i}. GNU Octave {inst.version_str}: {inst.cli_exe}{gui_s}")
    ol = find_octalink_dir()
    print(f"OctaLink submodule: {ol if ol else 'MISSING (run: git submodule update --init)'}")
    oc_dir = find_octc_dir()
    print(f"octc submodule:     {oc_dir if oc_dir else 'MISSING (run: git submodule update --init)'}")
    oc_bin = discover_octc(explicit_octc)
    if oc_bin:
        print(f"octc binary:        {oc_bin.version} ({oc_bin.source}): {oc_bin.exe}")
    else:
        print("octc binary:        not installed (run: python launch_octalab.py --install-octc)")
    jm = modelica_bridge.status()
    if jm["installed"]:
        print(f"JModelica:          {jm['text']}")
    elif any(os.environ.get(v) for v in ("OCTALAB_JMODELICA", "OCTALINK_JMODELICA", "JMODELICA_HOME")):
        print(f"JModelica:          {jm['text']}")
    else:
        print("JModelica:          not installed (run: python launch_octalab.py --install-jmodelica)")
    lse = libresolve_bridge.status()
    if lse["installed"]:
        print(f"LibreSolvE:         {lse['text']}")
    elif any(os.environ.get(v) for v in ("OCTALAB_LIBRESOLVE", "OCTALINK_LIBRESOLVE", "LIBRESOLVE_HOME")):
        print(f"LibreSolvE:         {lse['text']}")
    else:
        print("LibreSolvE:         not installed (run: python launch_octalab.py --install-libresolve)")
    return 0 if installs else 1


def _cmd_eval(code: str, install, profile) -> int:
    kernel = OctaveKernel(install=install, profile=profile, embed_figures=False)
    try:
        kernel.start()
        res = kernel.execute(code)
        if res.output:
            print(res.output, end="")
        if res.error:
            print(res.error, end="", file=sys.stderr)
        return 0 if res.ok else 1
    finally:
        kernel.stop()


def _cmd_install_jmodelica(wheel: str) -> int:
    asset = modelica_bridge.platform_asset()
    print(f"Installing JModelica {modelica_bridge.JMODELICA_RELEASE} into OctaLab isolated tools dir "
          f"({'from ' + wheel if wheel else f'downloading {asset.megabytes} MB'}, SHA-256 verified)...", flush=True)
    shown = [0]

    def progress(done: int, total: int) -> None:
        percent = 100 * done // total if total else 0
        if percent >= shown[0] + 10:
            shown[0] = percent - percent % 10
            print(f"  {shown[0]} %", flush=True)

    try:
        result = modelica_bridge.install_jmodelica_release(wheel or None, progress)
    except (OSError, RuntimeError) as exc:
        print(f"ERROR: JModelica was not installed: {exc}", file=sys.stderr)
        return 1
    print(f"Installed JModelica {result['text']}")
    return 0


def _cmd_install_libresolve(binary: str) -> int:
    asset = libresolve_bridge.platform_asset()
    print(f"Installing LibreSolvE {libresolve_bridge.LIBRESOLVE_RELEASE} into OctaLab isolated tools dir "
          f"({'from ' + binary if binary else f'downloading {asset.megabytes} MB'}, SHA-256 verified)...", flush=True)
    shown = [0]

    def progress(done: int, total: int) -> None:
        percent = 100 * done // total if total else 0
        if percent >= shown[0] + 10:
            shown[0] = percent - percent % 10
            print(f"  {shown[0]} %", flush=True)

    try:
        result = libresolve_bridge.install_libresolve_release(binary or None, progress)
    except (OSError, RuntimeError) as exc:
        print(f"ERROR: LibreSolvE was not installed: {exc}", file=sys.stderr)
        return 1
    print(f"Installed LibreSolvE {result['text']}")
    return 0


# The same model in both engines, against its exact solution w(t) of the shaft speed.
_MODELICA_CHECK = (
    "p = {'Inputs', struct('v', 1), 'StopTime', 1, 'FixedStep', 0.01}; "
    "a = simmodelica('DCMotor', p{:}); b = simmodelica('DCMotor', p{:}, 'Backend', 'octave'); "
    "A = [-2 -0.2; 10 -10]; s = zeros(numel(a.tout), 2); "
    "for k = 1:numel(a.tout), s(k,:) = (A\\((expm(A*a.tout(k)) - eye(2))*[2; 0])).'; end; "
    "e = [norm(a.signals.w - s(:,2), Inf), norm(b.signals.w - s(:,2), Inf), norm(a.signals.i - s(:,1), Inf)]; "
    "printf('modelica_error=%g %s\\n', max(e), {'BAD','OK'}{1 + (max(e) < 1e-8)});"
)


def _check_modelica(kernel) -> dict:
    """Compile and simulate a real model when JModelica is installed; otherwise say that it is not."""
    state = modelica_bridge.status()
    if not state["installed"]:
        return {"ok": True, "installed": False}
    if state["problem"]:
        return {"ok": True, "installed": True, "skipped": state["problem"]}
    res = kernel.execute(_MODELICA_CHECK)
    return {"ok": bool(res.ok and " OK" in res.output), "installed": True, "version": state["version"],
            "output": (res.output or res.error).strip()[:400]}


def _cmd_headless_check(install) -> int:
    """Fast headless self-check used by CI & release artifact verification."""
    checks: dict = {}
    errors: dict = {}
    notes: dict = {}
    with tempfile.TemporaryDirectory(prefix="octalab-hc-") as td:
        prof = ensure_profile(install.profile_tag, custom_root=Path(td) / "profile", reset=True)
        kernel = OctaveKernel(install=install, profile=prof, embed_figures=False)
        try:
            kernel.start()
            r1 = kernel.execute("disp(trace(magic(3))); disp(clip([-2, 0.5, 9], 0, 1));")
            checks["octave_and_shims"] = bool(r1.ok and "15" in r1.output)
            if not checks["octave_and_shims"]:
                errors["octave_and_shims"] = (r1.error or r1.output)[:400]

            r2 = kernel.execute(
                "out = sim('mwe_dc_motor', 'StopTime', '1', 'Backend', 'python'); "
                "fprintf('n=%d ch=%d\\n', numel(out.tout), columns(out.yout));"
            )
            checks["octalink_sim"] = bool(r2.ok and "n=201" in r2.output and "ch=2" in r2.output)
            if not checks["octalink_sim"]:
                errors["octalink_sim"] = (r2.error or r2.output)[:400]

            oc = discover_octc()
            if oc:
                prog = Path(td) / "hc_octc.m"
                out_c = Path(td) / "hc_octc.c"
                prog.write_text("disp(trace(magic(3)));\n", encoding="utf-8")
                r3 = kernel.execute(
                    f"codegen('{str(prog).replace(chr(92), '/')}', '-o', '{str(out_c).replace(chr(92), '/')}');"
                )
                checks["octc_codegen"] = bool(r3.ok and out_c.is_file() and out_c.stat().st_size > 1000)
                if not checks["octc_codegen"]:
                    errors["octc_codegen"] = (r3.error or r3.output)[:400]
            else:
                checks["octc_codegen"] = False
                errors["octc_codegen"] = "octc binary not discovered"

            modelica = _check_modelica(kernel)
            checks["modelica"] = modelica["ok"]
            if not modelica["installed"] or "skipped" in modelica:
                notes["modelica"] = modelica.get("skipped", "JModelica is not installed; --install-jmodelica installs it.")
            elif modelica["ok"]:
                notes["modelica"] = f"JModelica {modelica['version']}: {modelica['output']}"
            else:
                errors["modelica"] = modelica["output"]
        except Exception as exc:
            errors["kernel_start"] = str(exc)
            checks.setdefault("octave_and_shims", False)
            checks.setdefault("octalink_sim", False)
            checks.setdefault("octc_codegen", False)
            checks.setdefault("modelica", False)
        finally:
            kernel.stop()

    try:
        import PyQt6.QtWidgets  # noqa: F401
        checks["pyqt6"] = True
    except Exception as exc:
        checks["pyqt6"] = False
        errors["pyqt6"] = str(exc)

    ok = all(checks.values())
    payload = {"version": __version__, "octave": install.version_str, "checks": checks, "all_ok": ok}
    if errors:
        payload["errors"] = errors
    if notes:
        payload["notes"] = notes
    print(json.dumps(payload, indent=2))
    return 0 if ok else 1


def _picture_is_drawn(path: Path) -> bool:
    """Whether a captured figure shows something: a failed plot leaves a valid, white picture."""
    from PyQt6.QtGui import QImage

    image = QImage(str(path)).convertToFormat(QImage.Format.Format_Grayscale8)
    if image.isNull():
        return False
    data, stride = image.constBits().asstring(image.sizeInBytes()), image.bytesPerLine()
    pixels = b"".join(data[row * stride:row * stride + image.width()] for row in range(image.height()))  # no padding
    dark = sum(pixels.count(level) for level in range(128))
    return dark > len(pixels) // 1000


def _cmd_smoke_test(outdir: Path, install) -> int:
    outdir = outdir.resolve()
    outdir.mkdir(parents=True, exist_ok=True)
    report: dict = {"version": __version__, "octave": install.version_str, "checks": {}}

    with tempfile.TemporaryDirectory(prefix="octalab-smoke-") as td:
        prof = ensure_profile(install.profile_tag, custom_root=Path(td) / "profile", reset=True)
        kernel = OctaveKernel(install=install, profile=prof, embed_figures=True)
        try:
            kernel.start()
            # 1. Core math + workspace
            r1 = kernel.execute("A = magic(3); x = linspace(0, 2*pi, 120); y = sin(x); s = sum(diag(A)); disp(s);")
            report["checks"]["kernel_math"] = {"ok": r1.ok and "15" in r1.output, "workspace_count": len(r1.workspace)}

            # 2. MATLAB compatibility shims + offscreen figure capture
            r2 = kernel.execute(
                "tiledlayout(2,1); nexttile; plot(x, y, 'LineWidth', 1.6); xline(pi, '--', 'pi'); yline(0); grid on; title('Sine'); "
                "nexttile; plot(x, cos(x), 'r', 'LineWidth', 1.6); grid on; title('Cosine'); "
                "c = clip([-2, 0.5, 5], 0, 1); disp(c);"
            )
            fig_png = r2.figures[0]["png_path"] if r2.figures else ""
            if fig_png and Path(fig_png).is_file():
                (outdir / "smoke_figure.png").write_bytes(Path(fig_png).read_bytes())
            fig_ok = bool(fig_png) and _picture_is_drawn(Path(fig_png))
            report["checks"]["compat_shims_and_figures"] = {"ok": r2.ok and fig_ok, "figures": len(r2.figures)}

            # 2b. The user's own print, in the session that the desktop uses
            saved = outdir / "smoke_print.png"
            r2b = kernel.execute(f"print('{str(saved).replace(chr(92), '/')}', '-dpng');")
            report["checks"]["print_saves_figure"] = {"ok": r2b.ok and _picture_is_drawn(saved), "error": r2b.error.strip()[:400]}

            # 3. Simulink (OctaLink) sim() + get_param() bridge
            r3 = kernel.execute(
                "st = get_param('mwe_dc_motor', 'StopTime'); "
                "out = sim('mwe_dc_motor', 'StopTime', '2', 'Backend', 'python'); "
                "fprintf('st=%s n=%d ch=%d\\n', st, numel(out.tout), columns(out.yout));"
            )
            report["checks"]["simulink_cli_bridge"] = {
                "ok": r3.ok and "n=401" in r3.output and "ch=2" in r3.output,
                "output": r3.output.strip(),
            }

            # 4. Variable Editor fetch + Forge packages
            va = kernel.fetch_variable("A")
            pkgs = kernel.list_packages()
            report["checks"]["variable_editor_and_packages"] = {
                "ok": bool(va.get("ok")) and len(va.get("rows", [])) == 3,
                "installed_packages": len(pkgs),
            }

            # 4b. Modelica: compile and simulate with JModelica, when it is installed
            report["checks"]["modelica"] = _check_modelica(kernel)
        finally:
            kernel.stop()

        # 5. Live GUI + embedded OctaLink screenshot capture
        from PyQt6.QtCore import QTimer
        from PyQt6.QtWidgets import QApplication
        from octalab.ui.main_window import OctaLabMainWindow

        app = QApplication.instance() or QApplication(["octalab-smoke"])
        win = OctaLabMainWindow(install=install, profile=prof)
        win.resize(1400, 860)
        win.show()
        app.processEvents()

        # Run a real script and open Simulink model for screenshots
        captured = {"done": False}

        def capture_stage_1() -> None:
            win.run_command("A = magic(4); t = linspace(0, 4*pi, 250); y = exp(-0.15*t).*sin(2*t); figure('Name','Damped Wave'); plot(t,y,'LineWidth',1.8); grid on; title('Damped Harmonic Wave');")

        def capture_stage_2() -> None:
            app.processEvents()
            win.grab().save(str(outdir / "octalab_desktop_light.png"))
            win.open_simulink_start_page()
            app.processEvents()
            QTimer.singleShot(400, capture_stage_2b)

        def capture_stage_2b() -> None:
            app.processEvents()
            win.grab().save(str(outdir / "octalab_simulink_start.png"))
            win.open_simulink_model("mwe_dc_motor")
            app.processEvents()
            QTimer.singleShot(800, capture_stage_3)

        def capture_stage_3() -> None:
            app.processEvents()
            win.grab().save(str(outdir / "octalab_simulink_embedded.png"))
            model = modelica_bridge.octalink_support().__file__
            win.open_file(Path(model).parent / "examples" / "modelica" / "BouncingBall.mo")
            app.processEvents()
            win.grab().save(str(outdir / "octalab_modelica_editor.png"))
            win.toggle_theme()
            win.center_tabs.setCurrentIndex(0)
            win.toolstrip.setCurrentIndex(0)
            app.processEvents()
            QTimer.singleShot(400, capture_stage_4)

        def capture_stage_4() -> None:
            app.processEvents()
            win.grab().save(str(outdir / "octalab_desktop_dark.png"))
            captured["done"] = True
            win.close()
            app.quit()

        win.bridge.ready.connect(lambda _v: QTimer.singleShot(200, capture_stage_1))
        win.bridge.figures_updated.connect(lambda _f: QTimer.singleShot(400, capture_stage_2))
        QTimer.singleShot(25000, lambda: (win.close(), app.quit()))
        app.exec()

        shots = [
            outdir / "octalab_desktop_light.png",
            outdir / "octalab_simulink_embedded.png",
            outdir / "octalab_modelica_editor.png",
            outdir / "octalab_desktop_dark.png",
        ]
        report["checks"]["gui_and_embedded_octalink"] = {
            "ok": captured["done"] and all(s.is_file() and s.stat().st_size > 5000 for s in shots),
            "screenshots": [str(s) for s in shots if s.is_file()],
        }

    all_ok = all(v.get("ok", False) for v in report["checks"].values())
    report["all_ok"] = all_ok
    (outdir / "smoke_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if all_ok else 1


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.install_octc:
        print("Downloading and verifying Foadsf/octc latest release into OctaLab isolated tools dir...")
        inst_oc = install_octc_release()
        print(f"Installed octc {inst_oc.version} at {inst_oc.exe}")
        return 0
    if args.install_jmodelica is not None:
        return _cmd_install_jmodelica(args.install_jmodelica)
    if args.install_libresolve is not None:
        return _cmd_install_libresolve(args.install_libresolve)
    if args.jmodelica:
        os.environ["OCTALAB_JMODELICA"] = str(Path(args.jmodelica).expanduser().resolve())
    if args.libresolve:
        os.environ["OCTALAB_LIBRESOLVE"] = str(Path(args.libresolve).expanduser().resolve())
    if args.octc:
        os.environ["OCTALAB_OCTC"] = args.octc
    if args.list:
        return _cmd_list(args.octave, args.octc)

    installs = discover_octaves(args.octave)
    if not installs:
        print(
            "ERROR: Could not find a GNU Octave installation.\n"
            "Install GNU Octave or pass --octave PATH (or set OCTALAB_OCTAVE).",
            file=sys.stderr,
        )
        return 1
    install = installs[0]

    if args.headless_check:
        return _cmd_headless_check(install)

    if args.smoke_test:
        return _cmd_smoke_test(Path(args.smoke_test), install)

    custom_prof = Path(args.profile_dir) if args.profile_dir else None
    profile = ensure_profile(install.profile_tag, custom_root=custom_prof, reset=args.reset_profile)

    if args.eval:
        return _cmd_eval(args.eval, install, profile)

    from PyQt6.QtWidgets import QApplication
    from octalab.ui.main_window import OctaLabMainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("OctaLab")
    app.setStyle("Fusion")

    win = OctaLabMainWindow(install=install, profile=profile)
    if args.theme:
        win._apply_theme(args.theme == "dark")
    for f in args.files:
        p = Path(f)
        if p.is_file():
            win.open_file(p)
    if args.model:
        win.open_simulink_model(args.model)
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
