# SPDX-License-Identifier: GPL-3.0-or-later
"""MATLAB APPS Tab Interactive Engineering Apps & Global Command Finder.

All engineering computations execute directly on GNU Octave's real Forge
toolboxes (`control`, `signal`, `optim`, `statistics`, `symbolic`) and can
generate clean, standalone `.m` scripts back into the Editor.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from octalab.octc_bridge import (
    OCTC_COMPILERS,
    OCTC_OPT_LEVELS,
    OCTC_TARGETS,
    OctcInstall,
    build_octc_args,
    discover_octc,
    install_octc_release,
    run_octc_raw,
)
from octalab.toolboxes import TOOLBOX_CATALOG, lookup_matlab_name


class ToolboxManagerDialog(QDialog):
    """MATLAB Add-On / Toolbox Explorer mapped to GNU Octave Forge packages."""

    command_requested = pyqtSignal(str)
    refresh_requested = pyqtSignal()

    def __init__(self, packages: list[dict[str, Any]], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add-On & Toolbox Manager (MATLAB ↔ GNU Octave Forge)")
        self.resize(820, 500)
        self._packages = packages

        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search MATLAB Toolbox name or Octave Forge package (e.g. Control, Signal, symbolic)...")
        self.search.textChanged.connect(self._render)
        top.addWidget(self.search, 1)

        btn_ref = QPushButton("Refresh")
        btn_ref.clicked.connect(self.refresh_requested.emit)
        top.addWidget(btn_ref)
        lay.addLayout(top)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["MATLAB Toolbox Equivalent", "Octave Forge Pkg", "Version", "Status", "Action"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setAlternatingRowColors(True)
        lay.addWidget(self.table, 1)

        self.summary = QLabel()
        lay.addWidget(self.summary)
        self._render()

    def update_packages(self, packages: list[dict[str, Any]]) -> None:
        self._packages = packages
        self._render()

    def _render(self) -> None:
        needle = self.search.text().strip().lower()
        rows: list[dict[str, Any]] = []
        for p in self._packages:
            pkg = str(p.get("name", ""))
            ml = lookup_matlab_name(pkg)
            if needle and needle not in pkg.lower() and needle not in ml.lower():
                continue
            rows.append({
                "matlab": ml,
                "pkg": pkg,
                "version": str(p.get("version", "")),
                "loaded": bool(p.get("loaded", False)),
            })

        # Sort mapped MATLAB toolboxes first
        rows.sort(key=lambda r: ("(Octave Forge)" in r["matlab"], r["matlab"].lower()))
        self.table.setRowCount(len(rows))
        loaded_count = sum(1 for r in rows if r["loaded"])
        for i, r in enumerate(rows):
            self.table.setItem(i, 0, QTableWidgetItem(r["matlab"]))
            self.table.setItem(i, 1, QTableWidgetItem(r["pkg"]))
            self.table.setItem(i, 2, QTableWidgetItem(r["version"]))
            status = QTableWidgetItem("Loaded" if r["loaded"] else "Installed")
            self.table.setItem(i, 3, status)
            btn = QPushButton("Unload" if r["loaded"] else "Load")
            pkg_name = r["pkg"]
            if r["loaded"]:
                btn.clicked.connect(lambda _c=False, pn=pkg_name: self._toggle(pn, False))
            else:
                btn.clicked.connect(lambda _c=False, pn=pkg_name: self._toggle(pn, True))
            self.table.setCellWidget(i, 4, btn)

        self.summary.setText(f"{len(rows)} matching packages ({loaded_count} loaded in current Octave session).")

    def _toggle(self, pkg_name: str, load: bool) -> None:
        verb = "load" if load else "unload"
        self.command_requested.emit(f"pkg {verb} {pkg_name};")
        self.refresh_requested.emit()


class ControlDesignerDialog(QDialog):
    """Control System Designer App (Bode, Step, Nyquist, PZMap, PID) backed by Octave `control`."""

    run_script = pyqtSignal(str)
    generate_script = pyqtSignal(str, str)  # (title, code)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Control System Designer (Octave control toolbox)")
        self.resize(520, 320)

        lay = QVBoxLayout(self)
        form = QFormLayout()

        self.num_edit = QLineEdit("[1]")
        self.den_edit = QLineEdit("[1 2 1]")
        self.kp_edit = QLineEdit("2.0")
        self.ki_edit = QLineEdit("0.8")
        self.kd_edit = QLineEdit("0.2")
        self.plot_type = QComboBox()
        self.plot_type.addItems([
            "Step + Bode Dashboard (2x2)",
            "Closed-Loop Step Response",
            "Open-Loop Bode + Margins",
            "Nyquist Plot",
            "Pole-Zero Map (pzmap)",
            "Root Locus (rlocus)",
        ])

        form.addRow("Plant Numerator (num):", self.num_edit)
        form.addRow("Plant Denominator (den):", self.den_edit)
        form.addRow("PID Kp:", self.kp_edit)
        form.addRow("PID Ki:", self.ki_edit)
        form.addRow("PID Kd:", self.kd_edit)
        form.addRow("Analysis View:", self.plot_type)
        lay.addLayout(form)

        btns = QHBoxLayout()
        b_run = QPushButton("Analyze & Plot")
        b_run.setObjectName("PrimaryBtn")
        b_gen = QPushButton("Generate .m Script")
        b_close = QPushButton("Close")
        b_run.clicked.connect(lambda: self.run_script.emit(self._build_code()))
        b_gen.clicked.connect(lambda: self.generate_script.emit("control_design.m", self._build_code()))
        b_close.clicked.connect(self.close)
        btns.addWidget(b_run)
        btns.addWidget(b_gen)
        btns.addStretch()
        btns.addWidget(b_close)
        lay.addLayout(btns)

    def _build_code(self) -> str:
        num = self.num_edit.text().strip() or "[1]"
        den = self.den_edit.text().strip() or "[1 2 1]"
        kp = self.kp_edit.text().strip() or "1"
        ki = self.ki_edit.text().strip() or "0"
        kd = self.kd_edit.text().strip() or "0"
        mode = self.plot_type.currentIndex()

        header = (
            "%% Control System Designer (Generated by OctaLab)\n"
            "pkg load control;\n"
            f"G = tf({num}, {den});\n"
            f"C = pid({kp}, {ki}, {kd});\n"
            "L = C * G;\n"
            "T = feedback(L, 1);\n"
            "[Gm, Pm, Wcg, Wcp] = margin(L);\n"
            "fprintf('Gain Margin = %.3g dB (at %.3g rad/s), Phase Margin = %.2f deg (at %.3g rad/s)\\n', "
            "20*log10(Gm), Wcg, Pm, Wcp);\n"
        )
        if mode == 0:
            body = (
                "figure('Name', 'Control System Designer');\n"
                "subplot(2,2,1); step(T); grid on; title('Closed-Loop Step');\n"
                "subplot(2,2,2); pzmap(T); grid on; title('Closed-Loop Poles/Zeros');\n"
                "subplot(2,2,3); [mag, pha, w] = bode(L); semilogx(w, 20*log10(squeeze(mag))); grid on; title('Open-Loop Mag (dB)');\n"
                "subplot(2,2,4); nyquist(L); grid on; title('Nyquist');\n"
            )
        elif mode == 1:
            body = "figure('Name', 'Closed-Loop Step'); step(T); grid on; title('Closed-Loop Step Response');\n"
        elif mode == 2:
            body = "figure('Name', 'Bode Margins'); margin(L); grid on;\n"
        elif mode == 3:
            body = "figure('Name', 'Nyquist'); nyquist(L); grid on;\n"
        elif mode == 4:
            body = "figure('Name', 'Pole-Zero Map'); pzmap(T); grid on;\n"
        else:
            body = "figure('Name', 'Root Locus'); rlocus(L); grid on;\n"
        return header + body


class SignalAnalyzerDialog(QDialog):
    """Signal Analyzer & Filter Designer App backed by Octave `signal`."""

    run_script = pyqtSignal(str)
    generate_script = pyqtSignal(str, str)

    def __init__(self, workspace_vars: list[str], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Signal Analyzer & Filter Designer (Octave signal toolbox)")
        self.resize(520, 310)

        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.sig_combo = QComboBox()
        self.sig_combo.setEditable(True)
        self.sig_combo.addItem("<Demo: 50 Hz + 180 Hz + noise>")
        for v in workspace_vars:
            self.sig_combo.addItem(v)

        self.fs_edit = QLineEdit("1000")
        self.fc_edit = QLineEdit("100")
        self.order_spin = QSpinBox()
        self.order_spin.setRange(1, 12)
        self.order_spin.setValue(4)
        self.ftype = QComboBox()
        self.ftype.addItems(["low", "high"])

        form.addRow("Signal Variable:", self.sig_combo)
        form.addRow("Sample Rate Fs (Hz):", self.fs_edit)
        form.addRow("Butterworth Cutoff Fc (Hz):", self.fc_edit)
        form.addRow("Filter Order:", self.order_spin)
        form.addRow("Filter Type:", self.ftype)
        lay.addLayout(form)

        btns = QHBoxLayout()
        b_run = QPushButton("Filter & Plot Spectrum")
        b_run.setObjectName("PrimaryBtn")
        b_gen = QPushButton("Generate .m Script")
        b_close = QPushButton("Close")
        b_run.clicked.connect(lambda: self.run_script.emit(self._build_code()))
        b_gen.clicked.connect(lambda: self.generate_script.emit("signal_analysis.m", self._build_code()))
        b_close.clicked.connect(self.close)
        btns.addWidget(b_run)
        btns.addWidget(b_gen)
        btns.addStretch()
        btns.addWidget(b_close)
        lay.addLayout(btns)

    def _build_code(self) -> str:
        sig = self.sig_combo.currentText().strip()
        fs = self.fs_edit.text().strip() or "1000"
        fc = self.fc_edit.text().strip() or "100"
        order = self.order_spin.value()
        ftype = self.ftype.currentText()

        if sig.startswith("<Demo"):
            sig_init = (
                f"Fs = {fs};\n"
                "t_sig = (0:1/Fs:1-1/Fs)';\n"
                "x_sig = sin(2*pi*50*t_sig) + 0.6*sin(2*pi*180*t_sig) + 0.35*randn(size(t_sig));\n"
            )
        else:
            sig_init = (
                f"Fs = {fs};\n"
                f"x_sig = double({sig}(:));\n"
                "t_sig = (0:numel(x_sig)-1)' / Fs;\n"
            )

        return (
            "%% Signal Analyzer & Butterworth Filter (Generated by OctaLab)\n"
            "pkg load signal;\n"
            + sig_init
            + f"[b_filt, a_filt] = butter({order}, {fc}/(Fs/2), '{ftype}');\n"
            "y_filt = filtfilt(b_filt, a_filt, x_sig);\n"
            "N = numel(x_sig); f_axis = (0:floor(N/2)) * (Fs/N);\n"
            "X_mag = abs(fft(x_sig))(1:numel(f_axis)) * (2/N);\n"
            "Y_mag = abs(fft(y_filt))(1:numel(f_axis)) * (2/N);\n"
            "figure('Name', 'Signal Analyzer');\n"
            "subplot(2,1,1); plot(t_sig, x_sig, 'Color', [0.65 0.65 0.65]); hold on; "
            "plot(t_sig, y_filt, 'b', 'LineWidth', 1.4); hold off; grid on; "
            "legend('Original', 'Filtered'); title('Time Domain'); xlabel('Time (s)');\n"
            "subplot(2,1,2); plot(f_axis, X_mag, 'Color', [0.65 0.65 0.65]); hold on; "
            "plot(f_axis, Y_mag, 'r', 'LineWidth', 1.4); hold off; grid on; "
            "legend('Original FFT', 'Filtered FFT'); title('Single-Sided Amplitude Spectrum'); xlabel('Frequency (Hz)');\n"
        )


class CurveFitterDialog(QDialog):
    """Curve Fitter App computing polynomial regression, R^2, RMSE, and residual plots."""

    run_script = pyqtSignal(str)
    generate_script = pyqtSignal(str, str)

    def __init__(self, workspace_vars: list[str], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Curve Fitter App")
        self.resize(480, 260)

        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.x_combo = QComboBox()
        self.x_combo.setEditable(True)
        self.y_combo = QComboBox()
        self.y_combo.setEditable(True)
        self.x_combo.addItem("<Demo x>")
        self.y_combo.addItem("<Demo y>")
        for v in workspace_vars:
            self.x_combo.addItem(v)
            self.y_combo.addItem(v)
        self.deg_spin = QSpinBox()
        self.deg_spin.setRange(1, 10)
        self.deg_spin.setValue(3)

        form.addRow("X Data:", self.x_combo)
        form.addRow("Y Data:", self.y_combo)
        form.addRow("Polynomial Degree:", self.deg_spin)
        lay.addLayout(form)

        btns = QHBoxLayout()
        b_run = QPushButton("Fit & Plot")
        b_run.setObjectName("PrimaryBtn")
        b_gen = QPushButton("Generate .m Script")
        b_close = QPushButton("Close")
        b_run.clicked.connect(lambda: self.run_script.emit(self._build_code()))
        b_gen.clicked.connect(lambda: self.generate_script.emit("curve_fit.m", self._build_code()))
        b_close.clicked.connect(self.close)
        btns.addWidget(b_run)
        btns.addWidget(b_gen)
        btns.addStretch()
        btns.addWidget(b_close)
        lay.addLayout(btns)

    def _build_code(self) -> str:
        x_s = self.x_combo.currentText().strip()
        y_s = self.y_combo.currentText().strip()
        deg = self.deg_spin.value()
        if x_s.startswith("<Demo") or y_s.startswith("<Demo"):
            data_init = (
                "x_fit = linspace(-3, 3, 60)';\n"
                "y_fit = 0.4*x_fit.^3 - 1.2*x_fit.^2 + 0.8*x_fit + 2 + 0.6*randn(size(x_fit));\n"
            )
        else:
            data_init = f"x_fit = double({x_s}(:));\ny_fit = double({y_s}(:));\n"
        return (
            "%% Curve Fitter (Generated by OctaLab)\n"
            + data_init
            + f"p_fit = polyfit(x_fit, y_fit, {deg});\n"
            "y_hat = polyval(p_fit, x_fit);\n"
            "resid = y_fit - y_hat;\n"
            "R2 = 1 - sum(resid.^2) / sum((y_fit - mean(y_fit)).^2);\n"
            "RMSE = sqrt(mean(resid.^2));\n"
            f"fprintf('Polynomial degree {deg}: R^2 = %.5f, RMSE = %.5g\\n', R2, RMSE);\n"
            "disp('Coefficients (highest power first):'); disp(p_fit);\n"
            "figure('Name', 'Curve Fitter');\n"
            "subplot(2,1,1); plot(x_fit, y_fit, 'o', x_fit, y_hat, 'r-', 'LineWidth', 1.6); grid on; "
            f"title(sprintf('Polynomial Fit (deg={deg}, R^2=%.4f, RMSE=%.4g)', R2, RMSE)); legend('Data', 'Fit');\n"
            "subplot(2,1,2); stem(x_fit, resid); grid on; title('Residuals');\n"
        )


class CommandFinderDialog(QDialog):
    """Global Command & Toolbox Finder (inspired by freecad-nxstyle Command Finder & MATLAB Search)."""

    def __init__(self, entries: list[tuple[str, str, Callable[[], None]]], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Search Commands, Toolboxes & Simulink Models")
        self.resize(560, 380)
        self._entries = entries

        lay = QVBoxLayout(self)
        self.query = QLineEdit()
        self.query.setPlaceholderText("Type a MATLAB command, Simulink model, App, or Toolbox...")
        self.query.textChanged.connect(self._filter)
        lay.addWidget(self.query)

        self.results = QListWidget()
        self.results.itemDoubleClicked.connect(self._activate)
        lay.addWidget(self.results, 1)

        self._filter("")
        self.query.setFocus()

    def _filter(self, text: str) -> None:
        needle = text.strip().lower()
        self.results.clear()
        for label, category, fn in self._entries:
            if needle and needle not in label.lower() and needle not in category.lower():
                continue
            item = QListWidgetItem(f"[{category}]  {label}")
            item.setData(Qt.ItemDataRole.UserRole, fn)
            self.results.addItem(item)
        if self.results.count():
            self.results.setCurrentRow(0)

    def _activate(self, item: QListWidgetItem) -> None:
        fn = item.data(Qt.ItemDataRole.UserRole)
        self.accept()
        if callable(fn):
            fn()

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            cur = self.results.currentItem()
            if cur:
                self._activate(cur)
                return
        super().keyPressEvent(event)


class _OctcWorker(QThread):
    finished_result = pyqtSignal(object)

    def __init__(self, fn: Callable[[], Any], parent=None) -> None:
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:
        try:
            self.finished_result.emit(("ok", self._fn()))
        except Exception as exc:
            self.finished_result.emit(("err", str(exc)))


class OctcCompilerDialog(QDialog):
    """MATLAB Application Compiler (`mcc`) & MATLAB Coder (`codegen`) App backed by `octc`."""

    open_file_requested = pyqtSignal(Path)
    octc_status_changed = pyqtSignal(object)

    def __init__(
        self,
        initial_source: Path | None = None,
        initial_mode: str = "build",
        working_dir: Path | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Application Compiler & MATLAB Coder (octc — AOT Native & C11)")
        self.resize(680, 540)
        self._cwd = (working_dir or Path.cwd()).resolve()
        self._worker: _OctcWorker | None = None
        self._last_output = ""

        lay = QVBoxLayout(self)

        # Status + Install bar
        status_row = QHBoxLayout()
        self.status_lbl = QLabel()
        status_row.addWidget(self.status_lbl, 1)
        self.btn_doctor = QPushButton("Doctor")
        self.btn_doctor.setToolTip("Run `octc doctor` to inspect available C toolchains")
        self.btn_doctor.clicked.connect(self._run_doctor)
        status_row.addWidget(self.btn_doctor)

        self.btn_install = QPushButton("Install / Update octc")
        self.btn_install.setToolTip("Download & SHA-256-verify the official Foadsf/octc binary into OctaLab's isolated tools dir")
        self.btn_install.clicked.connect(self._install_octc)
        status_row.addWidget(self.btn_install)
        lay.addLayout(status_row)

        form = QFormLayout()

        src_row = QHBoxLayout()
        self.src_edit = QLineEdit(str(initial_source) if initial_source else "")
        self.src_edit.setPlaceholderText("Path to .m script or function file...")
        btn_src = QPushButton("Browse...")
        btn_src.clicked.connect(self._browse_source)
        src_row.addWidget(self.src_edit, 1)
        src_row.addWidget(btn_src)
        form.addRow("Source (.m):", src_row)

        out_row = QHBoxLayout()
        self.out_edit = QLineEdit("")
        self.out_edit.setPlaceholderText("(Auto: next to source file)")
        btn_out = QPushButton("Browse...")
        btn_out.clicked.connect(self._browse_output)
        out_row.addWidget(self.out_edit, 1)
        out_row.addWidget(btn_out)
        form.addRow("Output Path:", out_row)

        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Standalone Native Executable (mcc -m / octc build)", "build")
        self.mode_combo.addItem("Generate Standalone C11 Code (codegen / octc emit-c)", "emit-c")
        self.mode_combo.addItem("Compile & Run Native (octc run)", "run")
        idx = self.mode_combo.findData(initial_mode)
        if idx >= 0:
            self.mode_combo.setCurrentIndex(idx)
        form.addRow("Build Mode:", self.mode_combo)

        self.target_combo = QComboBox()
        for t in OCTC_TARGETS:
            self.target_combo.addItem(t)
        form.addRow("Target Architecture:", self.target_combo)

        self.opt_combo = QComboBox()
        for o in OCTC_OPT_LEVELS:
            self.opt_combo.addItem(o)
        form.addRow("Optimization:", self.opt_combo)

        self.cc_combo = QComboBox()
        for c in OCTC_COMPILERS:
            self.cc_combo.addItem(c)
        form.addRow("C Backend (--cc):", self.cc_combo)

        opts_row = QHBoxLayout()
        self.chk_windowed = QCheckBox("Windowed GUI App (--windowed)")
        self.chk_gui = QCheckBox("Force GUI/Plots Runtime (--gui)")
        self.chk_debug = QCheckBox("Debug + #line (-g --line)")
        self.chk_keep = QCheckBox("Keep C (--keep)")
        for cb in (self.chk_windowed, self.chk_gui, self.chk_debug, self.chk_keep):
            opts_row.addWidget(cb)
        form.addRow("Options:", opts_row)
        lay.addLayout(form)

        # Action Buttons
        act_row = QHBoxLayout()
        self.btn_build = QPushButton("Compile / Generate")
        self.btn_build.setObjectName("PrimaryBtn")
        self.btn_build.clicked.connect(self._run_compile)
        act_row.addWidget(self.btn_build)

        self.btn_open_c = QPushButton("Open Output C in Editor")
        self.btn_open_c.setEnabled(False)
        self.btn_open_c.clicked.connect(self._open_generated_c)
        act_row.addWidget(self.btn_open_c)

        act_row.addStretch()
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.close)
        act_row.addWidget(btn_close)
        lay.addLayout(act_row)

        self.log_box = QPlainTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setPlaceholderText("octc compiler output will appear here...")
        lay.addWidget(self.log_box, 1)

        self._refresh_octc_status()

    def _refresh_octc_status(self) -> OctcInstall | None:
        inst = discover_octc()
        if inst:
            self.status_lbl.setText(f"<b>octc {inst.version}</b> ({inst.source}) — <code>{inst.exe}</code>")
            self.btn_build.setEnabled(True)
            self.btn_doctor.setEnabled(True)
        else:
            self.status_lbl.setText("<b>octc binary not installed.</b> Click 'Install / Update octc' to fetch verified release.")
            self.btn_build.setEnabled(False)
            self.btn_doctor.setEnabled(False)
        self.octc_status_changed.emit(inst)
        return inst

    def _browse_source(self) -> None:
        fname, _ = QFileDialog.getOpenFileName(self, "Select .m Source File", str(self._cwd), "MATLAB / Octave Files (*.m)")
        if fname:
            self.src_edit.setText(fname)

    def _browse_output(self) -> None:
        mode = self.mode_combo.currentData()
        flt = "C Source (*.c)" if mode == "emit-c" else "Executable (*)"
        fname, _ = QFileDialog.getSaveFileName(self, "Select Output File", str(self._cwd), flt)
        if fname:
            self.out_edit.setText(fname)

    def _start_worker(self, fn: Callable[[], Any], on_done: Callable[[str, Any], None]) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        self.btn_build.setEnabled(False)
        self.btn_install.setEnabled(False)
        self._worker = _OctcWorker(fn, self)
        self._worker.finished_result.connect(lambda pair: self._finish_worker(pair, on_done))
        self._worker.start()

    def _finish_worker(self, pair: tuple[str, Any], on_done: Callable[[str, Any], None]) -> None:
        self.btn_install.setEnabled(True)
        self._refresh_octc_status()
        on_done(pair[0], pair[1])

    def _install_octc(self) -> None:
        self.log_box.appendPlainText("Downloading latest Foadsf/octc monolithic release + verifying SHA-256...")

        def done(status: str, val: Any) -> None:
            if status == "ok":
                self.log_box.appendPlainText(f"Installed octc {val.version} -> {val.exe}\n")
            else:
                self.log_box.appendPlainText(f"Install failed: {val}\n")

        self._start_worker(install_octc_release, done)

    def _run_doctor(self) -> None:
        self.log_box.appendPlainText("$ octc doctor")

        def done(status: str, res: Any) -> None:
            if status == "ok":
                self.log_box.appendPlainText((res.stdout or "") + (res.stderr or ""))
            else:
                self.log_box.appendPlainText(f"Error: {res}")

        self._start_worker(lambda: run_octc_raw(["doctor"], cwd=self._cwd), done)

    def _run_compile(self) -> None:
        src_txt = self.src_edit.text().strip()
        if not src_txt or not Path(src_txt).is_file():
            self.log_box.appendPlainText("Please select a valid .m file to compile.")
            return
        src_path = Path(src_txt).resolve()
        mode = str(self.mode_combo.currentData())
        out_txt = self.out_edit.text().strip() or None
        args, predicted = build_octc_args(
            src_path,
            mode=mode,
            output=out_txt,
            target=self.target_combo.currentText(),
            opt=self.opt_combo.currentText(),
            cc=self.cc_combo.currentText(),
            include_dirs=[self._cwd, src_path.parent],
            gui=True if self.chk_gui.isChecked() else None,
            windowed=self.chk_windowed.isChecked(),
            debug_info=self.chk_debug.isChecked(),
            keep_c=self.chk_keep.isChecked(),
        )
        self._last_output = predicted
        self.log_box.appendPlainText("$ octc " + " ".join(args))

        def done(status: str, res: Any) -> None:
            if status != "ok":
                self.log_box.appendPlainText(f"Error: {res}\n")
                return
            if res.stdout:
                self.log_box.appendPlainText(res.stdout.rstrip())
            if res.stderr:
                self.log_box.appendPlainText(res.stderr.rstrip())
            if res.ok:
                self.log_box.appendPlainText(f"SUCCESS (exit 0). Output: {predicted}\n")
                self.btn_open_c.setEnabled(bool(predicted and predicted.lower().endswith(".c") and Path(predicted).is_file()))
            else:
                self.log_box.appendPlainText(f"FAILED (exit {res.returncode}).\n")

        self._start_worker(lambda: run_octc_raw(args, cwd=self._cwd), done)

    def _open_generated_c(self) -> None:
        if self._last_output and Path(self._last_output).is_file():
            self.open_file_requested.emit(Path(self._last_output))


class SetPathDialog(QDialog):
    """Authentic MATLAB Set Path (`pathtool`) dialog synced live with Octave's search path."""

    command_requested = pyqtSignal(str)

    def __init__(self, initial_dirs: list[str] | None = None, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Set Path")
        self.resize(620, 420)

        lay = QHBoxLayout(self)

        left = QVBoxLayout()
        for label, fn in (
            ("Add Folder...", self._add_folder),
            ("Add with Subfolders...", self._add_subfolders),
            ("Remove", self._remove_selected),
            ("Save Path", self._save_path),
        ):
            b = QPushButton(label)
            b.clicked.connect(fn)
            left.addWidget(b)
        left.addStretch()
        b_close = QPushButton("Close")
        b_close.clicked.connect(self.close)
        left.addWidget(b_close)
        lay.addLayout(left)

        right = QVBoxLayout()
        right.addWidget(QLabel("<b>Search Path:</b>"))
        self.list_w = QListWidget()
        for d in initial_dirs or []:
            self.list_w.addItem(d)
        right.addWidget(self.list_w, 1)
        lay.addLayout(right, 1)

    def _add_folder(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Add Folder to Search Path")
        if d:
            p = d.replace("\\", "/").replace("'", "''")
            self.list_w.insertItem(0, d)
            self.command_requested.emit(f"addpath('{p}');")

    def _add_subfolders(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Add Folder with Subfolders")
        if d:
            p = d.replace("\\", "/").replace("'", "''")
            self.list_w.insertItem(0, f"{d} (with subfolders)")
            self.command_requested.emit(f"addpath(genpath('{p}'));")

    def _remove_selected(self) -> None:
        it = self.list_w.currentItem()
        if not it:
            return
        p = it.text().split(" (with", 1)[0].replace("\\", "/").replace("'", "''")
        self.list_w.takeItem(self.list_w.row(it))
        self.command_requested.emit(f"rmpath('{p}');")

    def _save_path(self) -> None:
        self.command_requested.emit("savepath();")


class PreferencesDialog(QDialog):
    """Authentic MATLAB Preferences dialog (Theme, Font Size, Simulink Auto-Sync)."""

    settings_applied = pyqtSignal(dict)

    def __init__(self, current_settings: dict[str, Any], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Preferences")
        self.resize(440, 260)

        lay = QVBoxLayout(self)
        form = QFormLayout()

        self.theme_combo = QComboBox()
        self.theme_combo.addItem("Light (MATLAB R2024b)", False)
        self.theme_combo.addItem("Dark (MATLAB R2025a)", True)
        self.theme_combo.setCurrentIndex(1 if current_settings.get("dark_theme") else 0)
        form.addRow("Desktop Theme:", self.theme_combo)

        self.font_spin = QSpinBox()
        self.font_spin.setRange(8, 20)
        self.font_spin.setValue(int(current_settings.get("editor_font_size", 10)))
        form.addRow("Editor / Console Font Size:", self.font_spin)

        self.chk_autosync = QCheckBox("Automatically populate `out` in Base Workspace on Simulink Run")
        self.chk_autosync.setChecked(bool(current_settings.get("simulink_auto_sync", True)))
        form.addRow("Simulink:", self.chk_autosync)

        lay.addLayout(form)
        lay.addStretch()

        btns = QHBoxLayout()
        btns.addStretch()
        b_ok = QPushButton("OK")
        b_ok.setObjectName("PrimaryBtn")
        b_cancel = QPushButton("Cancel")
        b_ok.clicked.connect(self._apply)
        b_cancel.clicked.connect(self.reject)
        btns.addWidget(b_ok)
        btns.addWidget(b_cancel)
        lay.addLayout(btns)

    def _apply(self) -> None:
        self.settings_applied.emit({
            "dark_theme": bool(self.theme_combo.currentData()),
            "editor_font_size": int(self.font_spin.value()),
            "simulink_auto_sync": bool(self.chk_autosync.isChecked()),
        })
        self.accept()
