# SPDX-License-Identifier: GPL-3.0-or-later
"""Modelica in OctaLab: the verified JModelica installer, the commands, the editor and the sim() bridge.

The live tests compile real models with the installed JModelica and compare them with
exact solutions. Without JModelica they are skipped; with OCTALAB_REQUIRE_JMODELICA=1,
as in CI, its absence is a failure.
"""

from __future__ import annotations

import functools
import hashlib
import http.server
import math
import os
import shutil
import threading
import zipfile
from pathlib import Path

import pytest

import launch_octalab
from octalab import modelica_bridge as bridge
from octalab.discovery import discover_octaves
from octalab.kernel import OctaveKernel
from octalab.profile import ensure_profile

LAG = """model Lag "First-order lag"
  parameter Real k = 1 "Gain";
  parameter Real T(unit = "s") = 0.5;
  input Real u;
  output Real y;
protected
  Real x(start = 0, fixed = true);
equation
  T*der(x) = k*u - x;
  y = x;
end Lag;
"""


# ----------------------------------------------------------------------
# Installer
# ----------------------------------------------------------------------
@pytest.fixture
def private_tools(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty tools directory, and no other JModelica settings."""
    tools = tmp_path / "tools" / "jmodelica"
    monkeypatch.setattr(bridge, "tools_jmodelica_dir", lambda: tools)
    for variable in ("OCTALAB_JMODELICA", "JMODELICA_HOME"):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv("OCTALINK_JMODELICA", "")  # so that what activate() sets is undone
    return tools


def _fake_wheel(path: Path, version: str, extra: str = "") -> bridge.Asset:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("pymodelica/home/lib/Compiler.jar", "jar")
        archive.writestr("pymodelica/home/version.txt", version)
        java = zipfile.ZipInfo("pymodelica/home/runtime/bin/java")
        java.external_attr = 0o100755 << 16
        archive.writestr(java, "#!/bin/sh\n")
        if extra:
            archive.writestr(extra, "x")
    return bridge.Asset(path.name, hashlib.sha256(path.read_bytes()).hexdigest(), 1)


def test_every_release_asset_is_pinned():
    assert len(bridge.ASSETS) == 5
    assert len({a.sha256 for a in bridge.ASSETS.values()}) == 5
    for asset in bridge.ASSETS.values():
        assert len(asset.sha256) == 64 and int(asset.sha256, 16)
        assert asset.url.startswith("https://github.com/JModelica/JModelica/releases/download/2.15.0-rc1/jmodelica-")
    assert bridge.platform_asset() in bridge.ASSETS.values()


def test_download_verify_install_and_replace(private_tools: Path, tmp_path: Path, monkeypatch, capsys):
    served = tmp_path / "served"
    served.mkdir()
    asset = _fake_wheel(served / "one.whl", "1.0")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(served))
    monkeypatch.setattr(http.server.SimpleHTTPRequestHandler, "log_message", lambda *a: None)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(bridge, "_BASE_URL", f"http://127.0.0.1:{server.server_port}/")
    monkeypatch.setattr(bridge, "platform_asset", lambda: asset)
    try:
        assert not bridge.status()["installed"] or bridge.status()["source"] != "octalab-profile-tools"
        seen = []
        state = bridge.install_jmodelica_release(progress_cb=lambda done, total: seen.append((done, total)))
        assert state["installed"] and state["version"] == "1.0" and state["source"] == "octalab-profile-tools"
        assert seen[-1][0] == seen[-1][1] == (served / "one.whl").stat().st_size
        assert Path(os.environ["OCTALINK_JMODELICA"]) == private_tools
        if os.name != "nt":
            assert os.access(private_tools / "pymodelica/home/runtime/bin/java", os.X_OK)

        # A file with other content is refused, and the installation that is there stays.
        _fake_wheel(served / "one.whl", "tampered")
        with pytest.raises(RuntimeError, match="SHA-256 mismatch for one.whl.*Nothing was installed"):
            bridge.install_jmodelica_release()
        assert launch_octalab.main(["--install-jmodelica"]) == 1
        assert "SHA-256 mismatch" in capsys.readouterr().err
        assert bridge.status()["version"] == "1.0"

        # A local file goes through the same check and replaces the old version.
        asset = _fake_wheel(tmp_path / "two.whl", "2.0")
        assert launch_octalab.main(["--install-jmodelica", str(tmp_path / "two.whl")]) == 0
        assert "Installed JModelica 2.0" in capsys.readouterr().out
        assert launch_octalab.main(["--jmodelica", str(tmp_path / "nowhere"), "--list"]) in (0, 1)
        assert "OCTALAB_JMODELICA is set to" in capsys.readouterr().out
    finally:
        server.shutdown()
        server.server_close()
        os.environ.pop("OCTALAB_JMODELICA", None)
    assert [p.name for p in private_tools.parent.iterdir()] == ["jmodelica"]


def test_download_checks_certificates_where_python_was_moved(monkeypatch):
    """The Python of the release executables does not find the CA certificates it was built with."""
    import ssl

    monkeypatch.setenv("SSL_CERT_FILE", "/nowhere/cert.pem")
    monkeypatch.setenv("SSL_CERT_DIR", "/nowhere/certs")
    context = bridge._tls_context()
    assert context.cert_store_stats()["x509_ca"] > 0
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname


def test_unsafe_or_wrong_wheel_is_refused(private_tools: Path, tmp_path: Path, monkeypatch):
    for name in ("../../outside.txt", "/outside.txt"):
        asset = _fake_wheel(tmp_path / "bad.whl", "1.0", name)
        monkeypatch.setattr(bridge, "platform_asset", lambda asset=asset: asset)
        with pytest.raises(RuntimeError, match="unsafe path"):
            bridge.install_jmodelica_release(tmp_path / "bad.whl")
    assert not private_tools.exists() and not (tmp_path / "outside.txt").exists()
    with pytest.raises(FileNotFoundError):
        bridge.install_jmodelica_release(tmp_path / "absent.whl")


def test_explicit_choice_never_falls_back(private_tools: Path, tmp_path: Path, monkeypatch):
    monkeypatch.setattr(bridge, "platform_asset", lambda: _fake_wheel(tmp_path / "w.whl", "1.0"))
    bridge.install_jmodelica_release(tmp_path / "w.whl")
    monkeypatch.setenv("OCTALAB_JMODELICA", str(tmp_path / "nowhere"))
    assert bridge.discover_jmodelica() is None
    assert "OCTALAB_JMODELICA is set to" in bridge.status()["text"]


def test_model_names(tmp_path: Path):
    (tmp_path / "Lag.mo").write_text(LAG, encoding="utf-8")
    (tmp_path / "Two.mo").write_text("package Two\n model A end A;\n model B end B;\nend Two;\n", encoding="utf-8")
    file = str((tmp_path / "Lag.mo").resolve())
    assert bridge.resolve_model("Lag.mo", cwd=tmp_path) == bridge.resolve_model("Lag", cwd=tmp_path) == (file, "Lag")
    assert bridge.resolve_model("Two.mo", "Two.A", tmp_path)[1] == "Two.A"
    assert bridge.resolve_model("Modelica.Blocks.Continuous.PI", cwd=tmp_path) == ("", "Modelica.Blocks.Continuous.PI")
    with pytest.raises(ValueError, match="Two.mo defines Two.A, Two.B. Name the class"):
        bridge.resolve_model("Two.mo", cwd=tmp_path)
    for name in ("Absent.mo", "Absent", "Absent.fmu"):
        with pytest.raises(FileNotFoundError, match="not found in"):
            bridge.resolve_model(name, cwd=tmp_path)


# ----------------------------------------------------------------------
# Editor and Current Folder
# ----------------------------------------------------------------------
@pytest.fixture
def qapp(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", os.environ.get("QT_QPA_PLATFORM", "offscreen"))
    from PyQt6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_modelica_highlighting_and_comments(qapp):
    from octalab.ui.editor import ModelicaCodeEditor

    ed = ModelicaCodeEditor()
    ed.setPlainText('model M "text with // and model"\n  Real x = 1.5e-3; /* model\n  Real */ parameter Integer n;\n'
                    '  annotation(Documentation(info="first \\"\n  model end"));\n  Real \'model x\'; // model\nend M;')
    qapp.processEvents()

    def color(line: int, word: str, occurrence: int = 0) -> str | None:
        block = ed.document().findBlockByNumber(line)
        at = -1
        for _ in range(occurrence + 1):
            at = block.text().index(word, at + 1)
        return next((f.format.foreground().color().name() for f in block.layout().formats()
                     if f.start <= at < f.start + f.length), None)
    formats = ed.highlighter
    keyword, builtin, number, string, comment = (f.foreground().color().name() for f in (
        formats.fmt_keyword, formats.fmt_builtin, formats.fmt_number, formats.fmt_string, formats.fmt_comment))
    assert (color(0, "model"), color(0, "M"), color(0, "//"), color(0, "model", 1)) == (keyword, None, string, string)
    assert (color(1, "Real"), color(1, "1.5e-3"), color(1, "model")) == (builtin, number, comment)
    assert (color(2, "Real"), color(2, "parameter"), color(2, "Integer")) == (comment, keyword, builtin)
    assert (color(3, "annotation"), color(4, "model"), color(4, ")")) == (keyword, string, None)
    assert (color(5, "model x"), color(5, "// model"), color(6, "end")) == (None, comment, keyword)

    ed.setPlainText("Real x;")
    ed.comment_selection()
    assert ed.toPlainText() == "// Real x;"
    ed.comment_selection(uncomment=True)
    assert ed.toPlainText() == "Real x;"
    ed.toggle_breakpoint(1)
    assert ed.breakpoints == set() and ed._analyzer_btn.isHidden()


@pytest.fixture
def window(qapp, tmp_path: Path):
    from octalab.ui.main_window import OctaLabMainWindow

    installs = discover_octaves()
    if not installs:
        pytest.skip("GNU Octave is not installed")
    work = tmp_path / "work"
    work.mkdir()
    (work / "Lag.mo").write_text(LAG, encoding="utf-8")
    prof = ensure_profile(installs[0].profile_tag, custom_root=tmp_path / "profile", reset=True)
    win = OctaLabMainWindow(install=installs[0], profile=prof, initial_dir=work)
    yield win
    win.close()


def _wait(qapp, condition, seconds: float) -> bool:
    import time

    end = time.monotonic() + seconds
    while time.monotonic() < end:
        qapp.processEvents()
        if condition():
            return True
        time.sleep(0.02)
    return False


def test_modelica_file_in_the_desktop(window, qapp, monkeypatch):
    from octalab.ui.editor import ModelicaCodeEditor

    work = window._current_dir
    window.open_file(work / "Lag.mo")
    ed = window.center_tabs.currentWidget()
    assert isinstance(ed, ModelicaCodeEditor)

    commands = []
    monkeypatch.setattr(window, "run_command", lambda code, **_: commands.append(code))
    monkeypatch.setattr(bridge, "status", lambda: {"installed": True, "text": ""})
    ed.selectAll()
    ed.insertPlainText(LAG.replace("k = 1", "k = 3"))
    window.run_active_editor()
    assert "k = 3" in (work / "Lag.mo").read_text(encoding="utf-8")  # saved before it is compiled
    assert commands[-1].startswith("out = simmodelica('Lag.mo', 'Lag');")
    window.run_modelica(work / "Lag.mo", "compile")
    assert commands[-1] == "compilemodelica('Lag.mo', 'Lag')"

    opened = []
    monkeypatch.setattr(bridge, "status", lambda: {"installed": False, "text": ""})
    monkeypatch.setattr(window, "open_jmodelica_dialog", lambda: opened.append(True))
    window.run_active_editor()
    assert opened and len(commands) == 2  # without JModelica: offer to install it, run nothing

    panel = window.current_folder
    assert _wait(qapp, lambda: panel.model.index(str(work / "Lag.mo")).isValid(), 10)
    panel._on_select(panel.model.index(str(work / "Lag.mo")))
    assert "Modelica Model" in panel.details_lbl.text() and "Lag" in panel.details_lbl.text()


def test_jmodelica_dialog(qapp, private_tools: Path, tmp_path: Path, monkeypatch):
    from octalab.ui.apps import JModelicaDialog

    asset = _fake_wheel(tmp_path / "w.whl", "1.0")
    monkeypatch.setattr(bridge, "platform_asset", lambda: asset)
    dialog = JModelicaDialog()
    dialog.install(str(tmp_path / "w.whl"))
    assert _wait(qapp, lambda: dialog._worker is None, 30)
    assert "1.0 (octalab-profile-tools)" in dialog.status_lbl.text()
    (tmp_path / "w.whl").write_bytes(b"something else")
    dialog.install(str(tmp_path / "w.whl"))
    assert _wait(qapp, lambda: dialog._worker is None, 30)
    assert "SHA-256 mismatch" in dialog.status_lbl.text()
    dialog.close()


def test_figure_with_a_legend_and_a_single_point(window, qapp):
    from octalab.ui.panels import FigureViewerWidget

    viewer = FigureViewerWidget(1, "t", "", {"traces": [{"x": 0.0, "y": 2.0, "label": "p"}]})
    assert "X: 0   Y: 2" in viewer.cursor_readout.text()
    window.run_command("figure; plot([1 2 3], [4 5 6]); legend({'a'});", echo=False)
    assert _wait(qapp, lambda: window._figure_tabs, 120)
    trace = next(iter(window._figure_tabs.values()))._meta["traces"][0]
    assert (trace["label"], trace["x"], trace["y"]) == ("a", [1, 2, 3], [4, 5, 6])

    # A command that leaves the figure alone does not bring its tab to the front.
    figure = next(iter(window._figure_tabs.values()))
    before, picture = figure._png_path, figure._orig_pix.toImage()
    window.center_tabs.setCurrentIndex(0)
    window.run_command("figure_unchanged = 1;", echo=False)
    assert _wait(qapp, lambda: figure._png_path != before, 120)
    now = figure._orig_pix.toImage()
    changed = [(x, y) for x in range(now.width()) for y in range(now.height()) if now.pixel(x, y) != picture.pixel(x, y)]
    assert not changed, f"{len(changed)} pixels changed: {changed[:3]} ... {changed[-3:]}"
    assert window.center_tabs.currentWidget() is not figure
    before = figure._png_path
    window.run_command("title('changed');", echo=False)
    assert _wait(qapp, lambda: figure._png_path != before, 120)
    assert window.center_tabs.currentWidget() is figure


def test_a_captured_figure_shows_its_legend(tmp_path: Path):
    """The hidden figure may be drawn by gnuplot, which ignores a legend made for Qt."""
    installs = discover_octaves()
    if not installs:
        pytest.skip("GNU Octave is not installed")
    prof = ensure_profile(installs[0].profile_tag, custom_root=tmp_path / "profile", reset=True)
    kernel = OctaveKernel(install=installs[0], profile=prof, cwd=tmp_path, embed_figures=True)
    kernel.start()
    try:
        plain = kernel.execute("figure; plot([1 2; 2 1]);", capture_figures=True)
        shown = kernel.execute("h = legend('one', 'two');", capture_figures=True)
        assert plain.figures and shown.figures, shown.error
        assert Path(plain.figures[0]["png_path"]).read_bytes() != Path(shown.figures[0]["png_path"]).read_bytes()
        again = kernel.execute(
            "set(h, 'location', 'southwest'); disp(numel(findall(gcf, 'type', 'axes')));", capture_figures=True
        )
        assert again.ok and again.output.strip() == "2", again.error or again.output
    finally:
        kernel.stop()


# ----------------------------------------------------------------------
# Live: real models, real JModelica, real GNU Octave
# ----------------------------------------------------------------------
@pytest.fixture(scope="module")
def octave(tmp_path_factory: pytest.TempPathFactory):
    if not bridge.status()["installed"]:
        assert os.environ.get("OCTALAB_REQUIRE_JMODELICA") != "1", bridge.status()["text"]
        pytest.skip("JModelica is not installed")
    installs = discover_octaves()
    if not installs:
        pytest.skip("GNU Octave is not installed")
    root = tmp_path_factory.mktemp("octalab modelica")
    prof = ensure_profile(installs[0].profile_tag, custom_root=root / "profile", reset=True)
    work = root / "work"
    work.mkdir()
    (work / "Lag.mo").write_text(LAG, encoding="utf-8")
    kernel = OctaveKernel(install=installs[0], profile=prof, cwd=work, embed_figures=False)
    kernel.start()
    yield kernel, work
    kernel.stop()


def _ok(kernel: OctaveKernel, code: str) -> str:
    result = kernel.execute(code)
    assert result.ok, result.error or result.output
    return result.output


@pytest.mark.parametrize("backend", ["python", "octave"])
def test_simmodelica_against_exact_solutions(octave, backend: str):
    kernel, _ = octave
    out = _ok(kernel, (
        f"o = simmodelica('Lag.mo', 'StopTime', 2, 'Backend', '{backend}', 'Parameters', struct('k', 3), 'Inputs', struct('u', 1)); "
        "t = o.tout; printf('E1=%g\\n', norm(o.signals.y - 3*(1 - exp(-2*t)), Inf)); "
        # u(t) = t, given as a table and as an expression
        f"r = simmodelica('Lag', 'Backend', '{backend}', 'Inputs', {{'u', [0 0; 5 5]}}); t = r.tout; "
        "printf('E2=%g\\n', norm(r.signals.y - (t - 0.5 + 0.5*exp(-2*t)), Inf)); "
        f"r = simmodelica('Lag', 'Backend', '{backend}', 'Inputs', struct('u', 't')); "
        "printf('E3=%g\\n', norm(r.signals.y - (t - 0.5 + 0.5*exp(-2*t)), Inf)); "
        "printf('%s %d %d %g %s\\n', strjoin(o.names, ','), size(o.yout), o.StopTime, o.Backend);"))
    errors = [float(line[3:]) for line in out.splitlines() if line.startswith("E")]
    print(f"MEASUREMENT: simmodelica {backend}: {errors}")
    assert len(errors) == 3 and max(errors) < 1e-9, out
    assert f"y,x 501 2 2 {backend}" in out


def test_compile_to_fmu_and_simulate_it(octave):
    kernel, work = octave
    out = _ok(kernel, "compilemodelica('Lag.mo')")
    assert "Inputs: u" in out and "Outputs: y" in out and "T = 0.5 s" in out
    assert (work / "Lag.fmu").is_file()
    out = _ok(kernel, "i = compilemodelica('Lag.fmu'); o = simmodelica('Lag.fmu', 'Inputs', struct('u', 2)); "
                      "printf('%s %s %.9f\\n', i.inputs.name, i.parameters(1).name, o.signals.y(end));")
    assert f"u T {2 * (1 - math.exp(-2)):.9f}" in out


def test_errors_reach_the_command_window(octave, monkeypatch):
    kernel, work = octave
    (work / "Wrong.mo").write_text("model Wrong\n  Real x = missing;\nend Wrong;\n", encoding="utf-8")
    for code, message in (
        ("simmodelica('Wrong.mo')", "could not compile Wrong"),
        ("simmodelica('Lag.mo', 'Parameters', struct('q', 1))", "no parameter q"),
        ("simmodelica('Lag.mo', 'Inputs', struct('q', 1))", "no input q. It has: u"),
        ("simmodelica('Lag.mo', 'Variables', 'q')", "no variable 'q'"),
        ("simmodelica('Lag.mo', 'StepTime', 1)", "unknown option StepTime"),
        ("simmodelica('Lag.mo', 'Solver', 'magic')", "Solver must be one of"),
        ("simmodelica('Absent.mo')", "not found"),
        ("setenv('OCTALAB_JMODELICA', '/nowhere'); unwind_protect, simmodelica('Lag.mo'); "
         "unwind_protect_cleanup, unsetenv('OCTALAB_JMODELICA'); end_unwind_protect", "OCTALAB_JMODELICA is set to /nowhere"),
    ):
        result = kernel.execute(code)
        assert not result.ok and message in (result.error + result.output), (code, result.error, result.output)
    assert "2.15.0" in _ok(kernel, "jmodelica")


def test_simulink_commands_with_a_modelica_block(octave):
    kernel, work = octave
    out = _ok(kernel, (
        "out = sim('modelica_dc_motor'); printf('n=%d\\n', numel(out.tout)); "
        "new_system('loop'); add_block('simulink/Sources/Constant', 'loop/r', 'value', '1'); "
        "add_block('simulink/Math Operations/Sum', 'loop/e', 'signs', '+-'); "
        "add_block('Modelica Model', 'loop/P', 'ModelFile', 'Lag.mo', 'k', '1'); "
        "add_block('simulink/Sinks/Scope', 'loop/S'); "
        "add_line('loop', 'r/1', 'e/1'); add_line('loop', 'P/y', 'e/2'); add_line('loop', 'e/1', 'P/u'); add_line('loop', 'P/1', 'S/1'); "
        "o = sim('loop', 'StopTime', '1'); t = o.tout; printf('E1=%g\\n', norm(o.yout - 0.5*(1 - exp(-4*t)), Inf)); "
        "printf('[%s|%s|%s|%s]\\n', get_param('loop/P', 'T'), get_param('loop/P', 'k'), get_param('loop/P', 'ModelClass'), get_param('loop/P', 'Outputs')); "
        "set_param('loop/P', 'k', '3'); o = sim('loop', 'StopTime', '1', 'Backend', 'octave'); t = o.tout; "
        "printf('E2=%g\\n', norm(o.yout - 0.75*(1 - exp(-8*t)), Inf)); "
        "set_param('loop/P', 'k', ''); printf('[%s]\\n', get_param('loop/P', 'k'));"))
    errors = [float(line[3:]) for line in out.splitlines() if line.startswith("E")]
    print(f"MEASUREMENT: sim() with a Modelica block in a loop: {errors}")
    assert "n=1001" in out and "[0.5|1|Lag|y]" in out and out.rstrip().endswith("[1.0]"), out
    assert len(errors) == 2 and max(errors) < 1e-6
    # The file keeps a path relative to the diagram, and a new model keeps the wires by port name.
    assert '"model file": "Lag.mo"' in (work / "loop.json").read_text(encoding="utf-8")
    (work / "Lag2.mo").write_text(LAG.replace("Lag", "Lag2").replace("  output Real y;", "  output Real a = 2*x;\n  output Real y;"),
                                  encoding="utf-8")
    out = _ok(kernel, "set_param('loop/P', 'ModelFile', 'Lag2.mo'); o = sim('loop', 'StopTime', '1'); t = o.tout; "
                      "printf('E=%g %s\\n', norm(o.yout - 0.5*(1 - exp(-4*t)), Inf), get_param('loop/P', 'Outputs'));")
    assert "a, y" in out and float(out.split("E=")[1].split()[0]) < 1e-6
    for code, message in (("set_param('loop/P', 'nothing', '1')", "no parameter nothing"),
                          ("get_param('loop/P', 'nothing')", "not found on 'P'"),
                          ("add_line('loop', 'P/z', 'S/1')", "has no output 'z'"),
                          ("slbuild('loop')", "C export does not support Modelica blocks"),
                          ("linmod('loop')", "linear analysis does not support Modelica blocks")):
        result = kernel.execute(code)
        assert not result.ok and message in (result.error + result.output), (code, result.error, result.output)


def test_missing_c_compiler_is_explained(octave, tmp_path: Path, monkeypatch):
    if os.name == "nt":
        monkeypatch.setenv("MINGW_HOME", str(tmp_path))
        expected = "MINGW_HOME"
    elif shutil.which("xcode-select"):
        pytest.skip("the Xcode tools cannot be hidden from one process")
    else:
        monkeypatch.setenv("PATH", str(tmp_path))
        expected = "needs a C compiler"
    model = tmp_path / "Fresh.mo"
    model.write_text("model Fresh\n  output Real y = 4*time;\nend Fresh;\n", encoding="utf-8")
    assert expected in bridge.status()["problem"]
    with pytest.raises(ValueError, match=expected):
        bridge.simulate_model(str(model))


def test_run_a_modelica_model_from_the_editor(octave, window, qapp):
    window.open_file(window._current_dir / "Lag.mo")
    window.run_active_editor()  # F5
    assert _wait(qapp, lambda: any(v["name"] == "out" for v in window._workspace_vars) and window._figure_tabs, 240), \
        window.command_window.console.toPlainText()[-2000:]
