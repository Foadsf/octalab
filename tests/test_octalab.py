# SPDX-License-Identifier: GPL-3.0-or-later
"""End-to-end tests for OctaLab against unmodified GNU Octave + vendor/octalink."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from octalab.discovery import discover_octaves, find_octalink_dir, version_from_output
from octalab.kernel import OctaveKernel
from octalab.profile import ensure_profile
from octalab.toolboxes import lookup_matlab_name


def test_discovery_and_version_parsing():
    assert version_from_output("GNU Octave, version 11.3.0") == (11, 3, 0)
    assert version_from_output("GNU Octave (x86_64) version 9.2") == (9, 2, 0)
    # Explicit bad path must never silently fall back
    assert discover_octaves(explicit="C:/nonexistent/octave-cli.exe") == []
    installs = discover_octaves()
    assert isinstance(installs, list)
    for inst in installs:
        assert inst.cli_exe.is_file()
    ol = find_octalink_dir()
    assert ol is not None and (ol / "octalink_gui.py").is_file()


def test_profile_isolation_and_overlap_guard(tmp_path: Path):
    prof = ensure_profile("test", custom_root=tmp_path / "iso_prof", reset=True)
    assert prof.octaverc_file.is_file()
    assert prof.figures_dir.is_dir()
    assert prof.tmp_dir.is_dir()

    # Refuses overlapping vanilla Octave config
    with pytest.raises(ValueError, match="overlaps vanilla Octave"):
        ensure_profile("bad", custom_root=Path.home() / ".config" / "octave")


def test_toolbox_mapping():
    assert lookup_matlab_name("control") == "Control System Toolbox"
    assert lookup_matlab_name("signal") == "Signal Processing Toolbox"
    assert lookup_matlab_name("symbolic") == "Symbolic Math Toolbox"
    assert "(Octave Forge)" in lookup_matlab_name("unknown_pkg_xyz")


@pytest.fixture(scope="module")
def live_kernel(tmp_path_factory: pytest.TempPathFactory):
    installs = discover_octaves()
    assert installs, "GNU Octave must be installed for live kernel tests."
    root = tmp_path_factory.mktemp("octalab_kernel_prof") / "profile"
    prof = ensure_profile(installs[0].profile_tag, custom_root=root, reset=True)
    k = OctaveKernel(install=installs[0], profile=prof, embed_figures=True)
    k.start()
    yield k
    k.stop()


def test_kernel_math_workspace_and_variable_editor(live_kernel: OctaveKernel):
    r = live_kernel.execute("M = magic(3); v = [1 2 3 4]; txt = 'hello'; disp(trace(M));")
    assert r.ok, r.error
    assert "15" in r.output
    names = {entry["name"] for entry in r.workspace}
    assert {"M", "v", "txt"}.issubset(names)

    var_m = live_kernel.fetch_variable("M")
    assert var_m["ok"] is True
    assert var_m["rows"] == [["8", "1", "6"], ["3", "5", "7"], ["4", "9", "2"]]

    pkgs = live_kernel.list_packages()
    assert isinstance(pkgs, list)


def test_matlab_compat_shims_and_offscreen_figure_capture(live_kernel: OctaveKernel):
    code = (
        "c = clip([-5, 0.5, 9], 0, 1);\n"
        "[lo, hi] = bounds([3, -2, 7]);\n"
        "rs = rescale([10, 20, 30], 0, 1);\n"
        "tf1 = contains('OctaLab MATLAB', 'matlab', 'IgnoreCase', true);\n"
        "tf2 = startsWith('mwe_dc_motor', 'mwe_');\n"
        "tf3 = endsWith('script.m', '.m');\n"
        "mustBeNumeric(c); mustBePositive(hi); mustBeNonempty(rs);\n"
        "fprintf('c=%.1f,%.1f,%.1f lo=%d hi=%d tf=%d%d%d\\n', c(1), c(2), c(3), lo, hi, tf1, tf2, tf3);\n"
        "x = linspace(0, 2*pi, 80);\n"
        "tiledlayout(2, 1); nexttile; plot(x, sin(x)); xline(pi, '--', 'pi'); yline(0); title('Top');\n"
        "nexttile; plot(x, cos(x)); title('Bottom'); sgtitle('Tiled Demo');\n"
    )
    r = live_kernel.execute(code)
    assert r.ok, r.error
    assert "c=0.0,0.5,1.0 lo=-2 hi=7 tf=111" in r.output
    assert len(r.figures) >= 1
    png = Path(r.figures[0]["png_path"])
    assert png.is_file() and png.stat().st_size > 2000


def test_simulink_cli_sim_get_and_set_param(live_kernel: OctaveKernel, tmp_path: Path):
    ol = find_octalink_dir()
    assert ol is not None
    src = ol / "examples" / "mwe_dc_motor.json"
    dst = tmp_path / "dc_copy.json"
    shutil.copyfile(src, dst)
    dst_oct = str(dst).replace("\\", "/")

    r = live_kernel.execute(
        f"st0 = get_param('{dst_oct}', 'StopTime');\n"
        f"set_param('{dst_oct}', 'StopTime', '1.5');\n"
        f"st1 = get_param('{dst_oct}', 'StopTime');\n"
        f"out = sim('{dst_oct}', 'Backend', 'python');\n"
        "fprintf('st0=%s st1=%s n=%d ch=%d final=%.4f\\n', st0, st1, numel(out.tout), columns(out.yout), out.yout(end, 1));\n"
    )
    assert r.ok, r.error
    assert "st1=1.5" in r.output
    # mwe_dc_motor.json has dt=0.005 -> 1.5 / 0.005 + 1 = 301 samples, 2 channels
    assert "n=301 ch=2" in r.output


def test_gui_editor_live_script_and_embedded_octalink(tmp_path: Path):
    from PyQt6.QtWidgets import QApplication
    from octalab.ui.editor import LiveScriptEditor, MatlabCodeEditor
    from octalab.ui.simulink_panel import SimulinkPanel

    app = QApplication.instance() or QApplication(["pytest-octalab"])

    # Code Editor section & breakpoint mechanics
    ed = MatlabCodeEditor()
    ed.setPlainText("%% Sec 1\na = 1;\n%% Sec 2\nb = 2;\nc = a + b;\n")
    ed.goto_line(4)
    assert "b = 2;" in ed.current_section_code()
    assert "a = 1;" not in ed.current_section_code()
    ed.toggle_breakpoint(4)
    assert 4 in ed.breakpoints
    ed.toggle_breakpoint(4)
    assert 4 not in ed.breakpoints

    # Live Script round-trip & exports
    live = LiveScriptEditor()
    out_omlx = tmp_path / "demo.omlx"
    live.save_file(out_omlx)
    assert out_omlx.is_file()
    live2 = LiveScriptEditor(file_path=out_omlx)
    assert len(live2.cells) == len(live.cells)
    assert "%%" in live2.export_to_m()
    assert "<!doctype html>" in live2.export_to_html().lower()

    # Embedded unmodified OctaLink panel + model open + workspace push
    panel = SimulinkPanel()
    assert panel.octalink_win is not None
    assert panel.open_model("mwe_dc_motor") is True
    pushed = panel.push_workspace_variables([
        {"name": "J_test", "class": "double", "value_preview": "0.025"},
    ])
    assert pushed == 1
    assert panel.octalink_win.root_scene.variables["J_test"] == "0.025"
    panel.close()
    app.processEvents()


def test_octc_discovery_translators_and_dialog(tmp_path: Path):
    from PyQt6.QtWidgets import QApplication
    from octalab.discovery import find_octc_dir
    from octalab.octc_bridge import discover_octc, translate_codegen_args, translate_mcc_args
    from octalab.ui.apps import OctcCompilerDialog

    assert find_octc_dir() is not None
    assert discover_octc(explicit="C:/nonexistent/octc.exe") is None
    inst = discover_octc()
    assert inst is not None and inst.exe.is_file()

    prog = tmp_path / "demo.m"
    prog.write_text("disp(42);\n", encoding="utf-8")

    mcc_args, mcc_out = translate_mcc_args(["-m", "demo.m", "-o", "myapp", "-d", "dist", "--target", "linux-x64"], tmp_path)
    assert mcc_args[0] == "build"
    assert "--target" in mcc_args and "linux-x64" in mcc_args
    assert mcc_out.endswith("myapp")

    cg_args, cg_out, want_rep = translate_codegen_args(["demo.m", "-o", "demo_gen.c", "-report"], tmp_path)
    assert cg_args[0] == "emit-c"
    assert cg_out.endswith("demo_gen.c")
    assert want_rep is True

    app = QApplication.instance() or QApplication(["pytest-octalab"])
    dlg = OctcCompilerDialog(initial_source=prog, initial_mode="build", working_dir=tmp_path)
    assert "octc" in dlg.status_lbl.text().lower()
    dlg.close()
    app.processEvents()


def test_octc_mcc_and_codegen_live_native_compilation(live_kernel: OctaveKernel, tmp_path: Path):
    import os
    import subprocess

    prog = tmp_path / "hello_octc.m"
    prog.write_text(
        "A = magic(3);\n"
        "fprintf('OCTC_NATIVE_TRACE=%d\\n', round(trace(A)));\n",
        encoding="utf-8",
    )
    prog_oct = str(prog).replace("\\", "/")
    out_c = tmp_path / "hello_octc.c"
    out_c_oct = str(out_c).replace("\\", "/")
    out_dir = tmp_path / "bin"
    out_dir_oct = str(out_dir).replace("\\", "/")

    # 1. MATLAB Coder (`codegen`) -> standalone C11 file
    r_cg = live_kernel.execute(f"codegen('{prog_oct}', '-o', '{out_c_oct}');")
    assert r_cg.ok, r_cg.error
    assert out_c.is_file() and out_c.stat().st_size > 1000

    # 2. MATLAB Compiler (`mcc -m`) -> real standalone native executable
    r_mcc = live_kernel.execute(f"mcc('-m', '{prog_oct}', '-o', 'hello_native', '-d', '{out_dir_oct}');")
    assert r_mcc.ok, r_mcc.error

    exe = out_dir / ("hello_native.exe" if os.name == "nt" else "hello_native")
    assert exe.is_file() and exe.stat().st_size > 10000

    # 3. Execute the compiled native standalone binary directly (no Octave process!)
    run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=30)
    assert run.returncode == 0, run.stderr
    assert "OCTC_NATIVE_TRACE=15" in run.stdout

    # 4. Direct `octc targets` from Octave Command Window
    r_tgt = live_kernel.execute("octc('targets');")
    assert r_tgt.ok, r_tgt.error
    assert "linux-x64" in r_tgt.output and "windows-x64" in r_tgt.output
