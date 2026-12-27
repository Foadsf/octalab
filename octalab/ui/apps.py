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
    QAbstractItemView,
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
    QProgressBar,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from octalab import libresolve_bridge, modelica_bridge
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


class JModelicaDialog(QDialog):
    """Shows the JModelica compiler OctaLab uses, and installs the pinned release."""

    installed = pyqtSignal()
    _progress = pyqtSignal(int, int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("JModelica")
        self.resize(560, 260)
        self._worker: _OctcWorker | None = None
        lay = QVBoxLayout(self)
        asset = modelica_bridge.platform_asset()
        intro = QLabel(
            "JModelica compiles Modelica models (.mo) for the editor, <code>simmodelica</code> and the Modelica Model "
            f"block. OctaLab installs release {modelica_bridge.JMODELICA_RELEASE} into its own tools folder: a download of "
            f"{asset.megabytes} MB, checked against a fixed SHA-256. JModelica is free software under the GNU GPL."
        )
        intro.setWordWrap(True)
        lay.addWidget(intro)
        self.status_lbl = QLabel()
        self.status_lbl.setWordWrap(True)
        self.status_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.status_lbl, 1)
        self.bar = QProgressBar()
        self.bar.hide()
        lay.addWidget(self.bar)
        row = QHBoxLayout()
        self.btn_install = QPushButton()
        self.btn_install.clicked.connect(lambda: self.install())
        self.btn_file = QPushButton("Install from File...")
        self.btn_file.setToolTip("Install the same release from a wheel file downloaded before")
        self.btn_file.clicked.connect(self._install_from_file)
        self.btn_close = QPushButton("Close")
        self.btn_close.clicked.connect(self.reject)
        for button in (self.btn_install, self.btn_file):
            row.addWidget(button)
        row.addStretch()
        row.addWidget(self.btn_close)
        lay.addLayout(row)
        self._progress.connect(self._show_progress)
        self.refresh()

    def refresh(self) -> None:
        state = modelica_bridge.status()
        self.status_lbl.setText(("JModelica " if state["installed"] else "") + state["text"])
        self.btn_install.setText("Install Again" if state["installed"] else "Download and Install")

    def _install_from_file(self) -> None:
        name = modelica_bridge.platform_asset().name
        path, _ = QFileDialog.getOpenFileName(self, f"Select {name}", name, "Python wheel (*.whl)")
        if path:
            self.install(path)

    def install(self, wheel: str | None = None) -> None:
        if self._worker is not None:
            return
        for button in (self.btn_install, self.btn_file, self.btn_close):
            button.setEnabled(False)
        self.bar.setRange(0, 0)
        self.bar.show()
        self.status_lbl.setText("Installing..." if wheel else "Downloading...")
        self._worker = _OctcWorker(
            lambda: modelica_bridge.install_jmodelica_release(wheel, self._progress.emit), self)
        self._worker.finished_result.connect(self._finished)
        self._worker.start()

    def _show_progress(self, done: int, total: int) -> None:
        if done < total:
            self.bar.setRange(0, 100)
            self.bar.setValue(int(100 * done / total))
        else:
            self.bar.setRange(0, 0)
            self.status_lbl.setText("Checking and unpacking...")

    def _finished(self, pair: tuple[str, Any]) -> None:
        self._worker.wait()
        self._worker = None
        self.bar.hide()
        for button in (self.btn_install, self.btn_file, self.btn_close):
            button.setEnabled(True)
        self.refresh()
        if pair[0] == "ok":
            self.installed.emit()
        else:
            self.status_lbl.setText(f"JModelica was not installed: {pair[1]}")

    def reject(self) -> None:
        if self._worker is None:  # an installation is not left half done
            super().reject()


class LibreSolvEDialog(QDialog):
    """Shows the LibreSolvE CLI (`lse`) OctaLab uses, and installs the pinned release."""

    installed = pyqtSignal()
    _progress = pyqtSignal(int, int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("LibreSolvE")
        self.resize(560, 260)
        self._worker: _OctcWorker | None = None
        lay = QVBoxLayout(self)
        asset = libresolve_bridge.platform_asset()
        intro = QLabel(
            "LibreSolvE solves EES / LibreSolvE equation models (.lse, .ees), 70+ thermodynamic fluids, "
            "nonlinear PDEs, and Buckingham Pi analysis for the editor, <code>solveees</code>, <code>eesprop</code>, "
            "<code>buckinghampi</code>, and the LibreSolvE Model block. OctaLab installs monolithic release "
            f"{libresolve_bridge.LIBRESOLVE_RELEASE} into its own tools folder ({asset.megabytes} MB, SHA-256 verified). "
            "LibreSolvE is free software under the GNU LGPL v3."
        )
        intro.setWordWrap(True)
        lay.addWidget(intro)
        self.status_lbl = QLabel()
        self.status_lbl.setWordWrap(True)
        self.status_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.status_lbl, 1)
        self.bar = QProgressBar()
        self.bar.hide()
        lay.addWidget(self.bar)
        row = QHBoxLayout()
        self.btn_install = QPushButton()
        self.btn_install.clicked.connect(lambda: self.install())
        self.btn_file = QPushButton("Install from File...")
        self.btn_file.setToolTip("Install the same pinned release from a local lse binary")
        self.btn_file.clicked.connect(self._install_from_file)
        self.btn_close = QPushButton("Close")
        self.btn_close.clicked.connect(self.reject)
        for button in (self.btn_install, self.btn_file):
            row.addWidget(button)
        row.addStretch()
        row.addWidget(self.btn_close)
        lay.addLayout(row)
        self._progress.connect(self._show_progress)
        self.refresh()

    def refresh(self) -> None:
        state = libresolve_bridge.status()
        self.status_lbl.setText(("LibreSolvE " if state["installed"] else "") + state["text"])
        self.btn_install.setText("Install Again" if state["installed"] else "Download and Install")

    def _install_from_file(self) -> None:
        name = libresolve_bridge.platform_asset().name
        path, _ = QFileDialog.getOpenFileName(self, f"Select {name}", name, "Executables (*.exe *);;All Files (*)")
        if path:
            self.install(path)

    def install(self, binary: str | None = None) -> None:
        if self._worker is not None:
            return
        for button in (self.btn_install, self.btn_file, self.btn_close):
            button.setEnabled(False)
        self.bar.setRange(0, 0)
        self.bar.show()
        self.status_lbl.setText("Installing..." if binary else "Downloading...")
        self._worker = _OctcWorker(
            lambda: libresolve_bridge.install_libresolve_release(binary, self._progress.emit), self)
        self._worker.finished_result.connect(self._finished)
        self._worker.start()

    def _show_progress(self, done: int, total: int) -> None:
        if done < total:
            self.bar.setRange(0, 100)
            self.bar.setValue(int(100 * done / total))
        else:
            self.bar.setRange(0, 0)
            self.status_lbl.setText("Verifying SHA-256...")

    def _finished(self, pair: tuple[str, Any]) -> None:
        self._worker.wait()
        self._worker = None
        self.bar.hide()
        for button in (self.btn_install, self.btn_file, self.btn_close):
            button.setEnabled(True)
        self.refresh()
        if pair[0] == "ok":
            self.installed.emit()
        else:
            self.status_lbl.setText(f"LibreSolvE was not installed: {pair[1]}")

    def reject(self) -> None:
        if self._worker is None:
            super().reject()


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


class ProfilerDialog(QDialog):
    """MATLAB Profiler ('Run and Time') showing Calls, Total Time, Self Time & hotspot bars."""

    def __init__(self, profile_data: dict[str, Any], script_label: str = "", parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Profiler — {script_label or 'Summary'}")
        self.resize(860, 520)

        lay = QVBoxLayout(self)
        elapsed = float(profile_data.get("elapsed", 0.0))
        funcs = list(profile_data.get("functions") or [])
        funcs.sort(key=lambda r: float(r.get("total_time", 0.0)), reverse=True)

        hdr = QLabel(
            f"<b>Profile Summary</b> &nbsp;|&nbsp; Script: <code>{script_label or 'Selection'}</code> "
            f"&nbsp;|&nbsp; Total Wall Time: <b>{elapsed:.4f} s</b> &nbsp;|&nbsp; "
            f"Functions Profiled: <b>{len(funcs)}</b>"
        )
        hdr.setStyleSheet("padding: 6px; border-bottom: 1px solid #CFD5DC;")
        lay.addWidget(hdr)

        if not profile_data.get("ok", True) and profile_data.get("error"):
            err = QLabel(f"Runtime Error during profiling: {profile_data['error']}")
            err.setStyleSheet("color: #C62828; font-weight: 600;")
            lay.addWidget(err)

        self.table = QTableWidget(len(funcs), 5)
        self.table.setHorizontalHeaderLabels(
            ["Function Name", "Calls", "Total Time (s)", "Self Time (s)", "Total Time Plot"]
        )
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)

        max_t = max((float(r.get("total_time", 0.0)) for r in funcs), default=1e-9) or 1e-9
        for row_i, rec in enumerate(funcs):
            tot = float(rec.get("total_time", 0.0))
            slf = float(rec.get("self_time", 0.0))
            calls = int(rec.get("calls", 0))
            self.table.setItem(row_i, 0, QTableWidgetItem(str(rec.get("name", ""))))
            self.table.setItem(row_i, 1, QTableWidgetItem(str(calls)))
            self.table.setItem(row_i, 2, QTableWidgetItem(f"{tot:.4f}"))
            self.table.setItem(row_i, 3, QTableWidgetItem(f"{slf:.4f}"))

            bar = QProgressBar()
            bar.setRange(0, 1000)
            bar.setValue(int(round(1000.0 * tot / max_t)))
            bar.setFormat(f"{100.0 * tot / max_t:.1f}%  (self {100.0 * slf / max_t:.1f}%)")
            bar.setStyleSheet(
                "QProgressBar { border: 1px solid #CBD5E1; border-radius: 2px; text-align: center; font-size: 10px; }"
                "QProgressBar::chunk { background: #0076A8; }"
            )
            self.table.setCellWidget(row_i, 4, bar)
        lay.addWidget(self.table, 1)

        btns = QHBoxLayout()
        btns.addStretch()
        b_close = QPushButton("Close")
        b_close.clicked.connect(self.accept)
        btns.addWidget(b_close)
        lay.addLayout(btns)


_DOC_ENTRIES: list[dict[str, str]] = [
    {
        "category": "Simulink & Modeling",
        "name": "sim",
        "syntax": "out = sim(modelName, 'StopTime', '10', 'Solver', 'ode45')",
        "summary": "Simulate an OctaLink/Simulink block diagram (.json or .slx) and return SimulationOutput struct `out` with `out.tout`, `out.yout`, and logged signal fields.",
        "example": "out = sim('mwe_dc_motor', 'StopTime', '3', 'Solver', 'ode45');\nfigure('Name', 'DC Motor'); plot(out.tout, out.yout); grid on;",
    },
    {
        "category": "Simulink & Modeling",
        "name": "new_system / add_block / add_line",
        "syntax": "new_system('m'); add_block('simulink/Sources/Step', 'm/S1'); add_line('m', 'S1/1', 'Out/1')",
        "summary": "Programmatically build, wire, inspect (`find_system`), save (`save_system`), and close (`close_system`) Simulink models directly from MATLAB/Octave scripts.",
        "example": "new_system('demo_api');\nadd_block('simulink/Sources/Step', 'demo_api/U', 'step_time', '0');\nadd_block('simulink/Math Operations/Gain', 'demo_api/K', 'gain', '2.5');\nadd_block('simulink/Sinks/Scope', 'demo_api/Y');\nadd_line('demo_api', 'U/1', 'K/1'); add_line('demo_api', 'K/1', 'Y/1');\nout = sim('demo_api', 'StopTime', '1'); disp(out.yout(end));",
    },
    {
        "category": "Simulink & Modeling",
        "name": "linmod",
        "syntax": "[A, B, C, D] = linmod(modelName)",
        "summary": "Extract linearized continuous-time state-space matrices (A, B, C, D) from an OctaLink/Simulink diagram using Padé delay approximations.",
        "example": "[A, B, C, D] = linmod('mwe_dc_motor');\ndisp('Poles:'); disp(eig(A));",
    },
    {
        "category": "Simulink & Modeling",
        "name": "slbuild",
        "syntax": "info = slbuild(modelName)",
        "summary": "Embedded Coder C99 code generation: exports standalone portable ANSI C99 `.h` and `.c` runtime files from an OctaLink/Simulink model.",
        "example": "slbuild('mwe_dc_motor');",
    },
    {
        "category": "Simulink & Modeling",
        "name": "simmodelica",
        "syntax": "out = simmodelica('Model.mo', 'Library.Class', 'StopTime', 5, 'Parameters', struct('k', 2), 'Inputs', struct('u', 1))",
        "summary": "Compile a Modelica model with JModelica and simulate it. Returns a struct like that of `sim` with `out.tout`, `out.yout`, `out.signals` and the Modelica names in `out.names`. `jmodelica install` installs the compiler.",
        "example": "out = simmodelica('BouncingBall', 'StopTime', 2);\nfigure('Name', 'Bouncing Ball'); plot(out.tout, out.signals.h); grid on; ylabel('Height (m)');",
    },
    {
        "category": "Simulink & Modeling",
        "name": "compilemodelica",
        "syntax": "compilemodelica('Model.mo', 'Library.Class', 'Output', 'model.fmu')",
        "summary": "Compile a Modelica model to an FMI 2.0 model-exchange FMU and show its inputs, outputs and parameters.",
        "example": "compilemodelica('DCMotor');",
    },
    {
        "category": "Simulink & Modeling",
        "name": "solveees",
        "syntax": "out = solveees('SteamTurbineStage.lse', 'Parameters', struct('P_in', 9000))",
        "summary": "Solve an EES / LibreSolvE equation file (.lse/.ees) or inline equation string via the `lse` CLI. Returns `out.values`, `out.units`, `out.unit_system`, and `out.pi_groups`. `libresolve install` installs the monolithic CLI.",
        "example": "out = solveees('x + y = 10; x - y = 4'); disp(out.values);",
    },
    {
        "category": "Simulink & Modeling",
        "name": "eesprop",
        "syntax": "p = eesprop('Water', 'T', 500, 'P', 8000)",
        "summary": "Evaluate thermophysical properties (H, S, Density, Cp, Viscosity, Conductivity, Prandtl, Phase) for any of LibreSolvE's 70+ pure-managed fluids.",
        "example": "p = eesprop('Water', 'T', 500, 'P', 8000); fprintf('h = %.2f kJ/kg, s = %.4f kJ/kg-K\\n', p.H, p.S);",
    },
    {
        "category": "Simulink & Modeling",
        "name": "buckinghampi",
        "syntax": "r = buckinghampi('F_D[N], rho[kg/m^3], V[m/s], D[m], mu[Pa-s]', 'rho, V, D')",
        "summary": "Perform exact Buckingham Pi dimensional analysis over Q via LibreSolvE and return recognized dimensionless groups (Re, Fr, We, Pr, Nu, etc.).",
        "example": "r = buckinghampi('t[s], L[m], m[kg], g[m/s^2]'); disp(r.functionalRelation);",
    },
    {
        "category": "Compiler & Coder",
        "name": "mcc / codegen",
        "syntax": "mcc -m myscript.m -o myapp  |  codegen myfun.m -o myfun.c",
        "summary": "Compile MATLAB/Octave `.m` files into native standalone executables (`mcc`) or portable C source (`codegen`) via Foadsf/octc.",
        "example": "octc --version",
    },
    {
        "category": "Data & Tables",
        "name": "array2table / readtable / writetable",
        "syntax": "T = array2table(A, 'VariableNames', {'Time','Temp'})",
        "summary": "Create, read, write, and query MATLAB-compatible column-named tables (`height`, `width`, `table2array`).",
        "example": "T = array2table([(0:4)', (0:4)'.^2], 'VariableNames', {'t', 'y'});\ndisp(T.Properties.VariableNames); disp(height(T));",
    },
    {
        "category": "Data & Tables",
        "name": "movmean / smoothdata / fillmissing / rmoutliers",
        "syntax": "y = smoothdata(fillmissing(x, 'linear'), 'movmean', 5)",
        "summary": "Modern MATLAB rolling statistics (`movmean`, `movstd`, `movmedian`, `movsum`) and data cleaning (`ismissing`, `rmmissing`, `fillmissing`, `isoutlier`, `rmoutliers`).",
        "example": "x = [1, 2, NaN, 4, 50, 6, 7];\ny = smoothdata(rmoutliers(fillmissing(x, 'linear')), 'movmean', 3); disp(y);",
    },
    {
        "category": "Graphics",
        "name": "tiledlayout / nexttile / xline / yline",
        "syntax": "tiledlayout(2, 1); nexttile; plot(t, y); yline(0, '--');",
        "summary": "Modern MATLAB R2019b+ multi-panel figure layout, reference lines, `sgtitle`, `clim`, `heatmap`, and `exportgraphics`.",
        "example": "t = linspace(0, 2*pi, 200); figure('Name', 'Tiled Demo');\ntiledlayout(2, 1); nexttile; plot(t, sin(t)); yline(0, '--'); title('sin(t)');\nnexttile; plot(t, cos(t)); xline(pi, ':'); title('cos(t)');",
    },
    {
        "category": "Mathematics",
        "name": "vecnorm / pagemtimes / clip / rescale",
        "syntax": "n = vecnorm(A, 2, 1); y = rescale(clip(x, -1, 1), 0, 10);",
        "summary": "Vector-wise p-norms, 3-D page matrix multiplication, range clipping, and min-max scaling.",
        "example": "A = [3 0; 4 5]; disp(vecnorm(A)); disp(clip([-5 0 9], -1, 5));",
    },
]


class DocBrowserDialog(QDialog):
    """Interactive MATLAB Help & Documentation Browser (`doc <topic>`)."""

    run_code_requested = pyqtSignal(str)

    def __init__(
        self,
        initial_topic: str = "",
        help_fetcher: Callable[[str], str] | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Documentation — OctaLab (MATLAB + Simulink Reference)")
        self.resize(920, 580)
        self._help_fetcher = help_fetcher
        self._current_example = ""

        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.search_edit = QLineEdit(initial_topic)
        self.search_edit.setPlaceholderText("Search functions, Simulink commands, or type any Octave/MATLAB name and press Enter...")
        self.search_edit.textChanged.connect(self._filter_tree)
        self.search_edit.returnPressed.connect(self._lookup_typed_topic)
        btn_lookup = QPushButton("Lookup Live Help")
        btn_lookup.setObjectName("PrimaryBtn")
        btn_lookup.clicked.connect(self._lookup_typed_topic)
        top.addWidget(self.search_edit, 1)
        top.addWidget(btn_lookup)
        lay.addLayout(top)

        split = QSplitter(Qt.Orientation.Horizontal)
        self.list_widget = QListWidget()
        self.list_widget.currentItemChanged.connect(self._on_selected)
        split.addWidget(self.list_widget)

        right = QWidget()
        rlay = QVBoxLayout(right)
        rlay.setContentsMargins(6, 0, 0, 0)
        self.doc_view = QPlainTextEdit()
        self.doc_view.setReadOnly(True)
        self.doc_view.setStyleSheet("font-family: Consolas, monospace; font-size: 10pt;")
        rlay.addWidget(self.doc_view, 1)

        rbtns = QHBoxLayout()
        self.run_ex_btn = QPushButton("▶  Run Example in Command Window")
        self.run_ex_btn.setObjectName("PrimaryBtn")
        self.run_ex_btn.clicked.connect(self._run_example)
        rbtns.addWidget(self.run_ex_btn)
        rbtns.addStretch()
        b_close = QPushButton("Close")
        b_close.clicked.connect(self.accept)
        rbtns.addWidget(b_close)
        rlay.addLayout(rbtns)

        split.addWidget(right)
        split.setSizes([270, 630])
        lay.addWidget(split, 1)

        self._filter_tree("")
        if initial_topic:
            self._lookup_typed_topic()
        elif self.list_widget.count() > 0:
            self.list_widget.setCurrentRow(0)

    def _filter_tree(self, text: str) -> None:
        q = text.strip().lower()
        self.list_widget.clear()
        for entry in _DOC_ENTRIES:
            hay = f"{entry['category']} {entry['name']} {entry['summary']}".lower()
            if not q or q in hay:
                it = QListWidgetItem(f"[{entry['category']}]  {entry['name']}")
                it.setData(Qt.ItemDataRole.UserRole, entry)
                self.list_widget.addItem(it)

    def _on_selected(self, item: QListWidgetItem | None) -> None:
        if item is None:
            return
        entry = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(entry, dict):
            return
        self._current_example = entry.get("example", "")
        self.run_ex_btn.setEnabled(bool(self._current_example))
        self.doc_view.setPlainText(
            f"{entry['name']}\n{'=' * len(entry['name'])}\n"
            f"Category: {entry['category']}\n\n"
            f"Syntax:\n  {entry['syntax']}\n\n"
            f"Description:\n  {entry['summary']}\n\n"
            f"Example:\n{entry['example']}\n"
        )

    def _lookup_typed_topic(self) -> None:
        topic = self.search_edit.text().strip()
        if not topic:
            return
        for entry in _DOC_ENTRIES:
            if topic.lower() in entry["name"].lower().split(" / "):
                self._current_example = entry.get("example", "")
                self.run_ex_btn.setEnabled(bool(self._current_example))
                self.doc_view.setPlainText(
                    f"{entry['name']}\n{'=' * len(entry['name'])}\n"
                    f"Syntax:\n  {entry['syntax']}\n\n"
                    f"Description:\n  {entry['summary']}\n\n"
                    f"Example:\n{entry['example']}\n"
                )
                return
        self._current_example = f"help {topic}"
        self.run_ex_btn.setEnabled(True)
        if self._help_fetcher:
            txt = self._help_fetcher(topic)
            self.doc_view.setPlainText(txt or f"No documentation found for '{topic}'.")
        else:
            self.doc_view.setPlainText(f"Run `help {topic}` in the Command Window for full GNU Octave help.")

    def _run_example(self) -> None:
        if self._current_example:
            self.run_code_requested.emit(self._current_example)


class ImportDataDialog(QDialog):
    """MATLAB-style Import Data Wizard with live table preview and code generation."""

    run_code_requested = pyqtSignal(str)

    def __init__(self, file_path: Path, parent=None) -> None:
        super().__init__(parent)
        self.file_path = Path(file_path)
        self.setWindowTitle(f"Import Data — {self.file_path.name}")
        self.resize(820, 520)

        lay = QVBoxLayout(self)
        top = QFormLayout()
        self.var_edit = QLineEdit(self._safe_var_name(self.file_path.stem))
        self.type_combo = QComboBox()
        self.type_combo.addItem("Numeric Matrix (readmatrix)", "matrix")
        self.type_combo.addItem("Table with Column Names (readtable)", "table")
        self.delim_combo = QComboBox()
        self.delim_combo.addItem("Comma (,)", ",")
        self.delim_combo.addItem("Tab (\\t)", "\t")
        self.delim_combo.addItem("Semicolon (;)", ";")
        self.delim_combo.currentIndexChanged.connect(self._load_preview)
        top.addRow("Workspace Variable:", self.var_edit)
        top.addRow("Output Type:", self.type_combo)
        top.addRow("Delimiter:", self.delim_combo)
        lay.addLayout(top)

        self.preview = QTableWidget(0, 0)
        self.preview.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.preview.setAlternatingRowColors(True)
        lay.addWidget(self.preview, 1)

        btns = QHBoxLayout()
        b_import = QPushButton("Import Selection")
        b_import.setObjectName("PrimaryBtn")
        b_import.clicked.connect(self._import_now)
        b_cancel = QPushButton("Cancel")
        b_cancel.clicked.connect(self.reject)
        btns.addStretch()
        btns.addWidget(b_import)
        btns.addWidget(b_cancel)
        lay.addLayout(btns)

        self._detect_delimiter()
        self._load_preview()

    @staticmethod
    def _safe_var_name(stem: str) -> str:
        import re as _re
        clean = _re.sub(r"[^A-Za-z0-9_]", "_", stem).strip("_")
        return f"data_{clean}" if (not clean or clean[0].isdigit()) else clean

    def _detect_delimiter(self) -> None:
        try:
            head = self.file_path.read_text(encoding="utf-8", errors="replace").splitlines()[:3]
            sample = "\n".join(head)
            if "\t" in sample and "," not in sample:
                self.delim_combo.setCurrentIndex(1)
            elif ";" in sample and "," not in sample:
                self.delim_combo.setCurrentIndex(2)
        except OSError:
            pass

    def _load_preview(self) -> None:
        import csv as _csv
        delim = self.delim_combo.currentData() or ","
        rows: list[list[str]] = []
        try:
            with open(self.file_path, "r", encoding="utf-8", errors="replace") as f:
                reader = _csv.reader(f, delimiter=delim)
                for i, row in enumerate(reader):
                    if i >= 20:
                        break
                    rows.append(row)
        except OSError:
            rows = []
        if not rows:
            self.preview.setRowCount(0)
            self.preview.setColumnCount(0)
            return
        ncols = max(len(r) for r in rows)
        self.preview.setColumnCount(ncols)
        self.preview.setRowCount(len(rows))
        for r_i, row in enumerate(rows):
            for c_i, val in enumerate(row):
                self.preview.setItem(r_i, c_i, QTableWidgetItem(val.strip()))

    def build_import_code(self) -> str:
        vname = self._safe_var_name(self.var_edit.text().strip() or "imported_data")
        esc = self.file_path.as_posix().replace("'", "''")
        if self.file_path.suffix.lower() == ".mat":
            return f"load('{esc}');"
        if self.type_combo.currentData() == "table":
            return f"{vname} = readtable('{esc}'); disp({vname}.Properties.VariableNames);"
        return f"{vname} = readmatrix('{esc}');"

    def _import_now(self) -> None:
        self.run_code_requested.emit(self.build_import_code())
        self.accept()
