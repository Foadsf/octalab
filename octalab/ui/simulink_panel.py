# SPDX-License-Identifier: GPL-3.0-or-later
"""Authentic Simulink Start Page & Seamless Embedded Simulink Editor (backed by unmodified OctaLink).

Design:
- Page 0: Simulink Start Page card gallery (Blank Model + categorized control/thermal/nonlinear templates)
- Page 1: Unmodified OctaLinkMainWindow stripped of redundant menuBar/quick-toolbar chrome when docked,
          giving a crisp single-ribbon Simulink canvas with automatic `out` Workspace sync on Run.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

from PyQt6.QtCore import QPointF, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QDockWidget,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from octalab.discovery import find_octalink_dir
from octalab.ui.theme import make_icon


_START_TEMPLATES: tuple[tuple[str, str, str, str], ...] = (
    ("Blank Model", "", "Create a new empty block diagram", "simulink"),
    ("DC Motor Control", "mwe_dc_motor", "Armature-controlled DC motor with coupled electrical/mechanical dynamics", "bode"),
    ("Cruise Control (PI)", "mwe_cruise_pi", "Closed-loop vehicle speed regulation with Vehicle subsystem", "plot"),
    ("Inverted Pendulum", "mwe_inverted_pendulum", "Nonlinear cart-pendulum dynamics with impulse response", "curve"),
    ("Aircraft Pitch LQR", "mwe_aircraft_pitch_lqr", "Full-state State-Space plant with Matrix LQR feedback", "bode"),
    ("House Heating Thermal", "mwe_house_heating", "Relay thermostat + heater/house subsystems over 48 hours", "signal"),
    ("Van der Pol Oscillator", "mwe_van_der_pol", "Nonlinear limit-cycle oscillator with editable damping", "plot"),
    ("Digital Motor (Stiff)", "mwe_motor_position_digital", "Discrete Zero-Pole controller + ZOH on implicit SDIRK4", "signal"),
    ("Modelica DC Motor (PI)", "modelica_dc_motor", "DC motor written in Modelica, compiled by JModelica, under PI control", "modelica"),
    ("LibreSolvE Steam Turbine", "libresolve_steam_turbine", "IAPWS-IF97 steam turbine stage coupled via LibreSolvE (EES) CLI", "libresolve"),
    ("Adaptive Cruise (ACC)", "robotics_acc_adaptive_cruise", "Multi-loop spacing & velocity control for autonomous driving", "simulink"),
)


class _TemplateCard(QFrame):
    clicked = pyqtSignal(str)

    def __init__(self, title: str, model_key: str, subtitle: str, icon_name: str, parent=None) -> None:
        super().__init__(parent)
        self._model_key = model_key
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(240, 118)
        self.setStyleSheet(
            """
            _TemplateCard {
                background: #FFFFFF;
                border: 1px solid #D0D7DE;
                border-radius: 6px;
            }
            _TemplateCard:hover {
                border: 2px solid #0076A8;
                background: #F4FAFF;
            }
            """
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(4)

        top = QHBoxLayout()
        ico = QLabel()
        ico.setPixmap(make_icon(icon_name, 26).pixmap(26, 26))
        top.addWidget(ico)
        ttl = QLabel(f"<b>{title}</b>")
        ttl.setStyleSheet("color: #102A43; font-size: 12px;")
        top.addWidget(ttl, 1)
        lay.addLayout(top)

        desc = QLabel(subtitle)
        desc.setWordWrap(True)
        desc.setStyleSheet("color: #52606D; font-size: 11px;")
        lay.addWidget(desc, 1)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self._model_key)
        super().mousePressEvent(event)


class SimulinkPanel(QWidget):
    """Unified Simulink Start Page + Embedded Block Diagram Editor with auto MATLAB Workspace sync."""

    octave_command_requested = pyqtSignal(str)
    status_message = pyqtSignal(str)

    def __init__(self, octave_executable: str | None = None, parent=None) -> None:
        super().__init__(parent)
        self.octave_executable = octave_executable
        self.octalink_dir = find_octalink_dir()
        self.octalink_win: Any = None
        self._undocked = False
        self._auto_sync_out = True
        self._hidden_toolbars: list[QToolBar] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_start_page())

        self._editor_host = QWidget()
        self._host_layout = QVBoxLayout(self._editor_host)
        self._host_layout.setContentsMargins(0, 0, 0, 0)
        self._host_layout.setSpacing(0)
        self.stack.addWidget(self._editor_host)

        lay.addWidget(self.stack, 1)
        self._mount_octalink()

    def _build_start_page(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: #F6F8FA; }")

        page = QWidget()
        page.setStyleSheet("background: #F6F8FA;")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(28, 22, 28, 24)
        lay.setSpacing(14)

        hdr = QHBoxLayout()
        ico = QLabel()
        ico.setPixmap(make_icon("simulink", 36).pixmap(36, 36))
        hdr.addWidget(ico)
        title_col = QVBoxLayout()
        t = QLabel("<span style='font-size:20px; font-weight:700; color:#102A43;'>Simulink Start Page</span>")
        sub = QLabel("Create a new block diagram or open a ready-to-simulate control, thermal, or nonlinear model.")
        sub.setStyleSheet("color: #52606D; font-size: 12px;")
        title_col.addWidget(t)
        title_col.addWidget(sub)
        hdr.addLayout(title_col, 1)

        btn_resume = QPushButton("Open Current Diagram →")
        btn_resume.setStyleSheet(
            "QPushButton { background: #0076A8; color: #FFFFFF; border: 1px solid #005B82; "
            "border-radius: 4px; padding: 6px 14px; font-weight: 600; } "
            "QPushButton:hover { background: #005B82; }"
        )
        btn_resume.clicked.connect(lambda: self.stack.setCurrentIndex(1))
        hdr.addWidget(btn_resume)
        lay.addLayout(hdr)

        grid = QGridLayout()
        grid.setSpacing(14)
        for idx, (title, key, desc, icon_name) in enumerate(_START_TEMPLATES):
            card = _TemplateCard(title, key, desc, icon_name)
            card.clicked.connect(self._on_template_clicked)
            grid.addWidget(card, idx // 3, idx % 3)
        lay.addLayout(grid)
        lay.addStretch()

        scroll.setWidget(page)
        return scroll

    def show_start_page(self) -> None:
        self.stack.setCurrentIndex(0)

    def show_editor(self) -> None:
        self.stack.setCurrentIndex(1)
        if self.octalink_win:
            QTimer.singleShot(120, self.octalink_win.fit_diagram)

    def _on_template_clicked(self, model_key: str) -> None:
        if not model_key:
            self.new_blank_model()
        else:
            self.open_model(model_key)

    def new_blank_model(self) -> None:
        self.stack.setCurrentIndex(1)
        if self.octalink_win and hasattr(self.octalink_win, "new_model"):
            try:
                self.octalink_win.new_model()
            except Exception:
                pass
            QTimer.singleShot(120, self.octalink_win.fit_diagram)

    def _mount_octalink(self) -> None:
        if not self.octalink_dir:
            err = QLabel(
                "Simulink engine submodule not found at vendor/octalink.\n"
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
            win.setMinimumSize(0, 0)
            win.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
            for dock in win.findChildren(QDockWidget):
                dock.setMinimumSize(0, 0)
            if win.centralWidget() is not None:
                win.centralWidget().setMinimumSize(0, 0)
            if self.octave_executable:
                win.octave_executable = self.octave_executable

            # Hide redundant internal MenuBar & Quick ToolBar when docked inside OctaLab
            # so the user sees ONE clean Simulink Toolstrip + full block canvas.
            self._apply_docked_chrome(win, docked=True)

            # Hook simulation_result so every Run automatically updates MATLAB Workspace `out`
            orig_sim_result = win.simulation_result

            def _wrapped_sim_result(results, _orig=orig_sim_result):
                _orig(results)
                if self._auto_sync_out:
                    self.pull_results_to_octave(silent=True)

            win.simulation_result = _wrapped_sim_result

            self.octalink_win = win
            self._host_layout.addWidget(win, 1)
        except Exception as exc:
            err = QLabel(f"Could not load Simulink engine: {exc}")
            err.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._host_layout.addWidget(err)

    def _apply_docked_chrome(self, win: Any, docked: bool) -> None:
        try:
            mb = win.menuBar()
            if mb:
                mb.setVisible(not docked)
        except Exception:
            pass
        if docked:
            self._hidden_toolbars.clear()
            for tb in win.findChildren(QToolBar):
                # Keep the toolbar hosting OctaLink's Simulation/Modeling ribbon; hide the redundant quick bar
                if getattr(win, "ribbon", None) is not None and tb.isAncestorOf(win.ribbon):
                    continue
                tb.setVisible(False)
                self._hidden_toolbars.append(tb)
            # Hide secondary bottom/duplicate docks when embedded inside OctaLab so the
            # Simulink block diagram canvas gets generous vertical space (not squeezed to 7%).
            for dock in win.findChildren(QDockWidget):
                title = (dock.windowTitle() or "").lower()
                if "diagnostic" in title or "model browser" in title:
                    dock.setVisible(False)
        else:
            for tb in self._hidden_toolbars:
                tb.setVisible(True)
            for dock in win.findChildren(QDockWidget):
                dock.setVisible(True)

    def open_model(self, model_spec: str | Path) -> bool:
        if not self.octalink_win:
            return False
        raw = Path(str(model_spec))
        target: Path | None = None
        if raw.is_file():
            target = raw.resolve()
        else:
            for base in (Path.cwd(), self.octalink_dir / "examples" if self.octalink_dir else Path.cwd()):
                for cand in (
                    base / str(model_spec),
                    base / f"{model_spec}.json",
                    base / f"{model_spec}.slx",
                ):
                    if cand.is_file():
                        target = cand.resolve()
                        break
                if target:
                    break
        if not target:
            self.status_message.emit(f"Model not found: {model_spec}")
            return False
        try:
            self.stack.setCurrentIndex(1)
            self.octalink_win.load_model_from_file(str(target))
            self.octalink_win.fit_diagram()
            QTimer.singleShot(150, self.octalink_win.fit_diagram)
            self.status_message.emit(f"Opened {target.stem}")
            return True
        except Exception as exc:
            self.status_message.emit(f"Could not open model: {exc}")
            return False

    def add_modelica_block(self, path: Path, model_class: str = "") -> bool:
        """Put a Modelica model or FMU into the open diagram and show its block dialog."""
        win = self.octalink_win
        if not win:
            return False
        self.stack.setCurrentIndex(1)
        point = None
        blocks = [b.sceneBoundingRect() for b in win.current_scene.blocks]
        if blocks:  # below the diagram, not on top of it
            point = QPointF(min(r.left() for r in blocks), max(r.bottom() for r in blocks) + 60)
        block = win.insert_block("Modelica Model", point)
        if block is None:
            return False
        win.view.ensureVisible(block)
        block.params["model file"] = str(path)
        block.params["model class"] = model_class
        win.edit_modelica_block(block)
        return True

    def add_libresolve_block(self, path: Path) -> bool:
        """Put a LibreSolvE (.lse/.ees) model into the open diagram and show its block dialog."""
        win = self.octalink_win
        if not win:
            return False
        self.stack.setCurrentIndex(1)
        point = None
        blocks = [b.sceneBoundingRect() for b in win.current_scene.blocks]
        if blocks:
            point = QPointF(min(r.left() for r in blocks), max(r.bottom() for r in blocks) + 60)
        block = win.insert_block("LibreSolvE Model", point)
        if block is None:
            return False
        win.view.ensureVisible(block)
        block.params["model file"] = str(path)
        block.params["equations"] = ""
        win.edit_libresolve_block(block)
        return True

    def push_workspace_variables(self, variables: list[dict[str, Any]]) -> int:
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
            self.octalink_win.log(f"Synced {pushed} variable(s) from Base Workspace.")
        self.status_message.emit(f"Synced {pushed} variable(s) to Model Workspace.")
        return pushed

    def pull_results_to_octave(self, silent: bool = False) -> None:
        if not self.octalink_win:
            return
        last = getattr(self.octalink_win, "_last_csv", None)
        if not last:
            if not silent:
                QMessageBox.information(
                    self,
                    "No Simulation Output",
                    "Run the Simulink model first to populate simulation output `out`.",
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
        model_name = Path(self.octalink_win.file_path).stem if self.octalink_win.file_path else "untitled"
        payload = {
            "tout": tout[:n],
            "yout": [[c[i] for c in cols] for i in range(n)],
            "signals": {k: v[:n] for k, v in signals.items()},
            "ModelName": model_name,
        }
        tmp = Path.home() / ".octalab_pull_tmp.json"
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        p_oct = str(tmp).replace("\\", "/").replace("'", "''")
        code = (
            f"__octalab_tmp__ = jsondecode(fileread('{p_oct}')); "
            "out = struct('tout', __octalab_tmp__.tout(:), 'yout', __octalab_tmp__.yout, "
            "'signals', __octalab_tmp__.signals, 'ModelName', __octalab_tmp__.ModelName); "
            f"clear __octalab_tmp__; delete('{p_oct}');"
        )
        self.octave_command_requested.emit(code)

    def set_dark_theme(self, dark: bool) -> None:
        if self.octalink_win and hasattr(self.octalink_win, "set_dark_theme"):
            self.octalink_win.set_dark_theme(bool(dark))

    def run_active_model(self) -> None:
        self.stack.setCurrentIndex(1)
        if self.octalink_win and hasattr(self.octalink_win, "on_run_clicked"):
            self.octalink_win.on_run_clicked()

    def toggle_undock(self) -> None:
        if not self.octalink_win:
            return
        if not self._undocked:
            self._host_layout.removeWidget(self.octalink_win)
            self.octalink_win.setParent(None)
            self._apply_docked_chrome(self.octalink_win, docked=False)
            self.octalink_win.setWindowFlags(Qt.WindowType.Window)
            self.octalink_win.setWindowTitle("Simulink")
            self.octalink_win.resize(1280, 800)
            self.octalink_win.show()
            self._undocked = True
        else:
            self.octalink_win.hide()
            self._apply_docked_chrome(self.octalink_win, docked=True)
            self.octalink_win.setWindowFlags(Qt.WindowType.Widget)
            self._host_layout.addWidget(self.octalink_win, 1)
            self.octalink_win.show()
            self.stack.setCurrentIndex(1)
            self._undocked = False
