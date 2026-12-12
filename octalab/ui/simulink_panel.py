# SPDX-License-Identifier: GPL-3.0-or-later
"""Embedded OctaLink (Simulink-style) workbench with bidirectional Octave Workspace sync.

Embeds the unmodified `vendor/octalink` OctaLinkMainWindow directly inside OctaLab's
Qt workspace without forking or patching OctaLink.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from octalab.discovery import find_octalink_dir


class SimulinkPanel(QWidget):
    """Hosts unmodified OctaLink inside OctaLab + MATLAB/Simulink Workspace sync bar."""

    octave_command_requested = pyqtSignal(str)
    status_message = pyqtSignal(str)

    def __init__(self, octave_executable: str | None = None, parent=None) -> None:
        super().__init__(parent)
        self.octave_executable = octave_executable
        self.octalink_dir = find_octalink_dir()
        self.octalink_win: Any = None
        self._undocked = False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # MATLAB/Simulink Integration Bridge Bar
        bar_frame = QFrame()
        bar_frame.setStyleSheet(
            "QFrame { background: #EBF4FA; border-bottom: 1px solid #B8D4E8; padding: 3px 6px; }"
        )
        bar = QHBoxLayout(bar_frame)
        bar.setContentsMargins(6, 3, 6, 3)
        bar.setSpacing(6)

        lbl = QLabel("<b>Simulink (OctaLink)</b>")
        lbl.setStyleSheet("color: #005B82;")
        bar.addWidget(lbl)

        self.examples_combo = QComboBox()
        self.examples_combo.setMinimumWidth(230)
        self.examples_combo.addItem("Quick Open Example Model...", "")
        self._populate_examples()
        self.examples_combo.currentIndexChanged.connect(self._on_example_picked)
        bar.addWidget(self.examples_combo)

        self.btn_pull = QPushButton("Pull Signals → Octave (out)")
        self.btn_pull.setToolTip("Copy the latest OctaLink Scope simulation results into the live GNU Octave workspace as `out`.")
        self.btn_pull.clicked.connect(self.pull_results_to_octave)
        bar.addWidget(self.btn_pull)

        self.btn_sim_cmd = QPushButton("Run via sim() in Command Window")
        self.btn_sim_cmd.setToolTip("Execute `out = sim('<model>')` directly in the MATLAB/Octave Command Window.")
        self.btn_sim_cmd.clicked.connect(self.run_via_octave_sim_cmd)
        bar.addWidget(self.btn_sim_cmd)

        bar.addStretch()

        self.btn_undock = QPushButton("Undock Window")
        self.btn_undock.clicked.connect(self.toggle_undock)
        bar.addWidget(self.btn_undock)

        lay.addWidget(bar_frame)

        self._host_layout = QVBoxLayout()
        self._host_layout.setContentsMargins(0, 0, 0, 0)
        lay.addLayout(self._host_layout, 1)

        self._mount_octalink()

    def _populate_examples(self) -> None:
        if not self.octalink_dir:
            return
        ex_dir = self.octalink_dir / "examples"
        if not ex_dir.is_dir():
            return
        for p in sorted(ex_dir.glob("*.json")):
            label = p.stem.replace("mwe_", "MWE: ").replace("robotics_", "Robotics: ").replace("_", " ").title()
            self.examples_combo.addItem(label, str(p))

    def _mount_octalink(self) -> None:
        if not self.octalink_dir:
            err = QLabel(
                "OctaLink submodule not found at vendor/octalink.\n"
                "Run: git submodule update --init"
            )
            err.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._host_layout.addWidget(err)
            return

        sdir = str(self.octalink_dir)
        if sdir not in sys.path:
            sys.path.insert(0, sdir)

        try:
            import octalink_gui

            win = octalink_gui.OctaLinkMainWindow()
            win.setWindowFlags(Qt.WindowType.Widget)
            if self.octave_executable:
                win.octave_executable = self.octave_executable
            self.octalink_win = win
            self._host_layout.addWidget(win, 1)
        except Exception as exc:
            err = QLabel(f"Could not embed OctaLink: {exc}")
            err.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._host_layout.addWidget(err)

    def open_model(self, model_spec: str | Path) -> bool:
        if not self.octalink_win:
            return False
        raw = Path(str(model_spec))
        target: Path | None = None
        if raw.is_file():
            target = raw.resolve()
        elif self.octalink_dir:
            for cand in (
                self.octalink_dir / "examples" / str(model_spec),
                self.octalink_dir / "examples" / f"{model_spec}.json",
            ):
                if cand.is_file():
                    target = cand.resolve()
                    break
        if not target:
            self.status_message.emit(f"Simulink model not found: {model_spec}")
            return False
        try:
            self.octalink_win.load_model_from_file(str(target))
            self.octalink_win.fit_diagram()
            # Re-fit once Qt completes layout pass on the embedded tab viewport
            QTimer.singleShot(150, self.octalink_win.fit_diagram)
            self.status_message.emit(f"Opened Simulink model: {target.name}")
            return True
        except Exception as exc:
            self.status_message.emit(f"Failed to open model: {exc}")
            return False

    def _on_example_picked(self, index: int) -> None:
        path = self.examples_combo.itemData(index)
        if path:
            self.open_model(path)

    def push_workspace_variables(self, variables: list[dict[str, Any]]) -> int:
        """Push scalar/vector Octave Workspace variables into OctaLink's Model Workspace."""
        if not self.octalink_win or not hasattr(self.octalink_win, "root_scene"):
            return 0
        scene = self.octalink_win.root_scene
        ws = getattr(scene, "variables", None)
        if ws is None:
            ws = {}
            scene.variables = ws
        pushed = 0
        for v in variables:
            name = str(v.get("name", ""))
            preview = str(v.get("value_preview", "")).strip()
            cls = str(v.get("class", ""))
            if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name):
                continue
            if cls in ("double", "single", "int32", "int64") and preview and not preview.startswith("<"):
                ws[name] = preview
                pushed += 1
        if pushed and hasattr(self.octalink_win, "log"):
            self.octalink_win.log(f"Synced {pushed} variable(s) from OctaLab MATLAB Workspace.")
        self.status_message.emit(f"Pushed {pushed} variable(s) into Simulink Model Workspace.")
        return pushed

    def pull_results_to_octave(self) -> None:
        """Export OctaLink's latest simulated Scope signals directly into Octave's `out` struct."""
        if not self.octalink_win:
            return
        last = getattr(self.octalink_win, "_last_csv", None)
        if not last:
            QMessageBox.information(
                self,
                "No Simulation Results",
                "Run a simulation in Simulink (OctaLink) first, then click Pull Signals → Octave.",
            )
            return
        import numpy as np

        blocks, _ = self.octalink_win.sim_engine.flatten_hierarchy(self.octalink_win.root_scene)
        by_id = {b.block_id: b.name for b in blocks}

        tout: list[float] = []
        signals: dict[str, list[float]] = {}
        cols: list[list[float]] = []

        for bid, (time_arr, values_arr, labels) in sorted(last.items()):
            if not tout and time_arr is not None:
                tout = [float(x) for x in time_arr]
            bname = by_id.get(bid, f"Scope_{bid}")
            arr = np.asarray(values_arr, dtype=float)
            if arr.ndim == 1:
                key = re.sub(r"[^A-Za-z0-9_]", "_", bname).strip("_") or f"sig_{bid}"
                vals = arr.tolist()
                signals[key] = vals
                cols.append(vals)
            elif arr.ndim == 2:
                mat = arr if arr.shape[0] == len(time_arr) else arr.T
                for ci in range(mat.shape[1]):
                    lbl = labels[ci] if labels and ci < len(labels) else f"ch{ci+1}"
                    key = re.sub(r"[^A-Za-z0-9_]", "_", f"{bname}_{lbl}").strip("_") or f"sig_{bid}_{ci+1}"
                    vals = mat[:, ci].tolist()
                    signals[key] = vals
                    cols.append(vals)

        if not tout or not cols:
            return

        n = min(len(tout), *(len(c) for c in cols))
        payload = {
            "tout": tout[:n],
            "yout": [[c[i] for c in cols] for i in range(n)],
            "signals": {k: v[:n] for k, v in signals.items()},
        }
        # Write via temp JSON and decode cleanly inside Octave
        tmp = Path.home() / ".octalab_pull_tmp.json"
        if self.octalink_win.file_path:
            model_name = Path(self.octalink_win.file_path).stem
        else:
            model_name = "untitled"
        payload["ModelName"] = model_name
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        p_oct = str(tmp).replace("\\", "/").replace("'", "''")
        code = (
            f"__tmp__ = jsondecode(fileread('{p_oct}')); "
            "out = struct('tout', __tmp__.tout(:), 'yout', __tmp__.yout, "
            "'signals', __tmp__.signals, 'ModelName', __tmp__.ModelName); "
            f"clear __tmp__; delete('{p_oct}'); "
            "fprintf('Pulled Simulink results into workspace variable `out` (%d samples, %d channel(s)).\\n', "
            "numel(out.tout), columns(out.yout));"
        )
        self.octave_command_requested.emit(code)

    def run_via_octave_sim_cmd(self) -> None:
        if not self.octalink_win:
            return
        fp = getattr(self.octalink_win, "file_path", None)
        if not fp:
            self.octave_command_requested.emit(
                "out = sim('mwe_dc_motor'); figure('Name', 'Simulink Output'); plot(out.tout, out.yout); grid on; title(out.ModelName);"
            )
            return
        p_oct = str(Path(fp).resolve()).replace("\\", "/").replace("'", "''")
        self.octave_command_requested.emit(
            f"out = sim('{p_oct}'); figure('Name', out.ModelName); plot(out.tout, out.yout); grid on; "
            "xlabel('Time (s)'); ylabel('Output'); title(strrep(out.ModelName, '_', ' '));"
        )

    def run_active_model(self) -> None:
        if self.octalink_win and hasattr(self.octalink_win, "on_run_clicked"):
            self.octalink_win.on_run_clicked()

    def toggle_undock(self) -> None:
        if not self.octalink_win:
            return
        if not self._undocked:
            self._host_layout.removeWidget(self.octalink_win)
            self.octalink_win.setParent(None)
            self.octalink_win.setWindowFlags(Qt.WindowType.Window)
            self.octalink_win.setWindowTitle("Simulink (OctaLink) — OctaLab")
            self.octalink_win.resize(1240, 780)
            self.octalink_win.show()
            self._undocked = True
            self.btn_undock.setText("Dock Back into OctaLab")
        else:
            self.octalink_win.hide()
            self.octalink_win.setWindowFlags(Qt.WindowType.Widget)
            self._host_layout.addWidget(self.octalink_win, 1)
            self.octalink_win.show()
            self._undocked = False
            self.btn_undock.setText("Undock Window")
