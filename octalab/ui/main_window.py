# SPDX-License-Identifier: GPL-3.0-or-later
"""OctaLab Main Window — Authentic MATLAB R2024b/R2025a + Simulink Desktop Shell."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QAction, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QDockWidget,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QSplitter,
    QStatusBar,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from octalab import __version__
from octalab.discovery import OctaveInstall, find_octalink_dir
from octalab.kernel import ExecutionResult, OctaveKernel
from octalab.octc_bridge import discover_octc
from octalab.profile import ProfilePaths
from octalab.toolboxes import TOOLBOX_CATALOG
from octalab.ui.apps import (
    CommandFinderDialog,
    ControlDesignerDialog,
    CurveFitterDialog,
    OctcCompilerDialog,
    SignalAnalyzerDialog,
    ToolboxManagerDialog,
)
from octalab.ui.editor import LiveScriptEditor, MatlabCodeEditor
from octalab.ui.panels import (
    CommandHistoryPanel,
    CommandWindow,
    CurrentFolderPanel,
    FigureViewerWidget,
    VariableEditorWidget,
    WorkspacePanel,
)
from octalab.ui.qt_bridge import QtOctaveBridge
from octalab.ui.simulink_panel import SimulinkPanel
from octalab.ui.theme import MATLAB_DARK_QSS, MATLAB_LIGHT_QSS, make_icon


class OctaLabMainWindow(QMainWindow):
    """Unified MATLAB + Simulink-style IDE on top of unmodified GNU Octave + OctaLink."""

    def __init__(
        self,
        install: OctaveInstall,
        profile: ProfilePaths,
        initial_dir: Path | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.install = install
        self.profile = profile
        self.settings = profile.load_settings()
        self._dark = bool(self.settings.get("dark_theme", False))
        self._current_dir = (initial_dir or Path.cwd()).resolve()
        self._workspace_vars: list[dict[str, Any]] = []
        self._selected_vars: list[dict[str, Any]] = []
        self._packages_cache: list[dict[str, Any]] = []
        self._figure_tabs: dict[int, FigureViewerWidget] = {}
        self._var_tabs: dict[str, VariableEditorWidget] = {}
        self._simulink_panel: SimulinkPanel | None = None
        self._toolbox_dialog: ToolboxManagerDialog | None = None
        self._plot_buttons: list[tuple[QToolButton, int, str]] = []

        self.setWindowTitle(f"OctaLab {__version__} — MATLAB & Simulink-Style IDE (GNU Octave {install.version_str})")
        self.setWindowIcon(make_icon("app", 32))
        self.resize(1440, 880)

        # Kernel + non-blocking Qt bridge
        self.kernel = OctaveKernel(install=install, profile=profile, cwd=self._current_dir, embed_figures=True)
        self.bridge = QtOctaveBridge(self.kernel, self)

        self._build_ui()
        self._wire_signals()
        self._register_shortcuts()
        self._apply_theme(self._dark)

        # Start Octave engine asynchronously
        self.bridge.start()

    # ------------------------------------------------------------------
    # UI Construction (MATLAB Toolstrip + 4-Panel Desktop)
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QWidget()
        root_lay = QVBoxLayout(root)
        root_lay.setContentsMargins(0, 0, 0, 0)
        root_lay.setSpacing(0)

        # 1. Quick Access Bar + Global Search (MATLAB Top Bar / NXStyle Command Finder)
        root_lay.addWidget(self._build_qat_bar())

        # 2. Authentic MATLAB Toolstrip (HOME | PLOTS | APPS | EDITOR | SIMULINK)
        self.toolstrip = QTabWidget()
        self.toolstrip.setObjectName("Toolstrip")
        self.toolstrip.setFixedHeight(134)
        self.toolstrip.addTab(self._build_home_tab(), "HOME")
        self.toolstrip.addTab(self._build_plots_tab(), "PLOTS")
        self.toolstrip.addTab(self._build_apps_tab(), "APPS")
        self.toolstrip.addTab(self._build_editor_tab(), "EDITOR")
        self.toolstrip.addTab(self._build_simulink_tab(), "SIMULINK")
        root_lay.addWidget(self.toolstrip)

        # 3. Current Folder Address Bar (Breadcrumb path)
        root_lay.addWidget(self._build_address_bar())

        # 4. Center Vertical Splitter: Multi-Tab Workbench (Editor / Live / Var / Figures / Simulink) + Command Window
        self.center_splitter = QSplitter(Qt.Orientation.Vertical)

        self.center_tabs = QTabWidget()
        self.center_tabs.setObjectName("CenterTabs")
        self.center_tabs.setTabsClosable(True)
        self.center_tabs.setMovable(True)
        self.center_tabs.tabCloseRequested.connect(self._close_center_tab)
        self.center_tabs.currentChanged.connect(self._on_center_tab_changed)

        self.command_window = CommandWindow()
        self.center_splitter.addWidget(self.center_tabs)
        self.center_splitter.addWidget(self.command_window)
        self.center_splitter.setStretchFactor(0, 3)
        self.center_splitter.setStretchFactor(1, 2)
        self.center_splitter.setSizes([460, 240])
        root_lay.addWidget(self.center_splitter, 1)

        self.setCentralWidget(root)

        # 5. Dock Panels: Current Folder (Left), Workspace & Command History (Right)
        self.current_folder = CurrentFolderPanel(self._current_dir)
        self.dock_folder = QDockWidget("Current Folder", self)
        self.dock_folder.setWidget(self.current_folder)
        self.dock_folder.setMinimumWidth(210)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.dock_folder)

        self.workspace_panel = WorkspacePanel()
        self.dock_workspace = QDockWidget("Workspace", self)
        self.dock_workspace.setWidget(self.workspace_panel)
        self.dock_workspace.setMinimumWidth(250)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock_workspace)

        self.history_panel = CommandHistoryPanel(self.profile.history_file)
        self.command_window.set_history(self.history_panel.commands())
        self.dock_history = QDockWidget("Command History", self)
        self.dock_history.setWidget(self.history_panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock_history)
        self.splitDockWidget(self.dock_workspace, self.dock_history, Qt.Orientation.Vertical)

        # 6. Status Bar
        sb = QStatusBar()
        self.status_state = QLabel("Starting GNU Octave...")
        self.status_octave = QLabel(f"GNU Octave {self.install.version_str} (Isolated Profile)")
        self.status_sim = QLabel("Simulink: OctaLink Ready" if find_octalink_dir() else "Simulink: Submodule Missing")
        octc_inst = discover_octc()
        self.status_octc = QLabel(
            f"Compiler: octc {octc_inst.version}" if octc_inst else "Compiler: octc (Click Apps → Compiler to install)"
        )
        sb.addWidget(self.status_state, 1)
        sb.addPermanentWidget(self.status_octc)
        sb.addPermanentWidget(QLabel("  |  "))
        sb.addPermanentWidget(self.status_sim)
        sb.addPermanentWidget(QLabel("  |  "))
        sb.addPermanentWidget(self.status_octave)
        self.setStatusBar(sb)

        # Open a welcome starter script tab so the desktop feels immediately alive like MATLAB
        self.new_script(
            title="untitled.m",
            content=(
                "%% Welcome to OctaLab (MATLAB + Simulink-style IDE on GNU Octave + OctaLink)\n"
                "% Press F5 to run the script, or Ctrl+Enter to run the current %% section.\n\n"
                "t = linspace(0, 4*pi, 300);\n"
                "y = exp(-0.18*t) .* sin(2*t);\n"
                "figure('Name', 'Damped Sine');\n"
                "plot(t, y, 'LineWidth', 1.8); grid on;\n"
                "yline(0, '--');\n"
                "title('Damped Harmonic Response'); xlabel('Time (s)'); ylabel('Amplitude');\n\n"
                "%% Simulink (OctaLink) CLI Integration Demo\n"
                "% Uncomment or run this section to simulate the CTMS DC Motor model from Octave:\n"
                "% out = sim('mwe_dc_motor', 'StopTime', '3');\n"
                "% figure('Name', 'DC Motor Response'); plot(out.tout, out.yout); grid on;\n"
            ),
        )

    def _build_qat_bar(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("QatBar")
        bar.setFixedHeight(34)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(10, 2, 10, 2)
        lay.setSpacing(6)

        brand = QLabel("OctaLab")
        brand.setStyleSheet("font-size: 13px; font-weight: 700; letter-spacing: 0.4px;")
        lay.addWidget(brand)

        sub = QLabel(f"R2025a-Style  •  GNU Octave {self.install.version_str} + OctaLink + octc")
        sub.setStyleSheet("color: #CBE7F5; font-size: 11px; font-weight: 400;")
        lay.addWidget(sub)

        lay.addSpacing(12)
        for tip, icon_name, fn in (
            ("Save (Ctrl+S)", "save", self.save_current_tab),
            ("Run Active Script (F5)", "run", self.run_active_editor),
            ("Open Simulink (OctaLink)", "simulink", self.open_simulink_tab),
            ("Switch Light / Dark Theme", "theme", self.toggle_theme),
        ):
            btn = QToolButton()
            btn.setIcon(make_icon(icon_name, 16))
            btn.setToolTip(tip)
            btn.clicked.connect(fn)
            lay.addWidget(btn)

        lay.addStretch()

        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("Search Commands, Toolboxes, Simulink Models (Ctrl+Shift+P)...")
        self.search_box.setFixedWidth(340)
        self.search_box.returnPressed.connect(self.open_command_finder)
        lay.addWidget(self.search_box)

        btn_find = QToolButton()
        btn_find.setText("Find")
        btn_find.clicked.connect(self.open_command_finder)
        lay.addWidget(btn_find)
        return bar

    def _ribbon_section(self, title: str, content_widget: QWidget) -> QFrame:
        sec = QFrame()
        sec.setProperty("class", "RibbonSection")
        lay = QVBoxLayout(sec)
        lay.setContentsMargins(6, 2, 6, 2)
        lay.setSpacing(2)
        lay.addWidget(content_widget, 1)
        lbl = QLabel(title)
        lbl.setProperty("class", "RibbonSectionTitle")
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(lbl)
        return sec

    def _large_btn(self, text: str, icon: str, slot, tooltip: str = "") -> QToolButton:
        b = QToolButton()
        b.setProperty("class", "RibbonLarge")
        b.setText(text)
        b.setIcon(make_icon(icon, 22))
        b.setIconSize(QSize(22, 22))
        b.setMinimumHeight(62)
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        b.setToolTip(tooltip or text)
        b.clicked.connect(slot)
        return b

    def _small_btn(self, text: str, icon: str, slot, tooltip: str = "") -> QToolButton:
        b = QToolButton()
        b.setProperty("class", "RibbonSmall")
        b.setText(text)
        b.setIcon(make_icon(icon, 16))
        b.setIconSize(QSize(16, 16))
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        b.setToolTip(tooltip or text)
        b.clicked.connect(slot)
        return b

    def _hbox(self, widgets: list[QWidget]) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(3)
        for item in widgets:
            lay.addWidget(item)
        return w

    def _vbox(self, widgets: list[QWidget]) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(1)
        for item in widgets:
            lay.addWidget(item)
        return w

    def _build_home_tab(self) -> QWidget:
        tab = QWidget()
        lay = QHBoxLayout(tab)
        lay.setContentsMargins(4, 2, 4, 2)
        lay.setSpacing(2)

        # FILE
        file_w = self._hbox([
            self._large_btn("New\nScript", "new_script", lambda: self.new_script(), "Create a new .m script (Ctrl+N)"),
            self._large_btn("New Live\nScript", "live_script", lambda: self.new_live_script(), "Create an interactive .omlx Live Script"),
            self._large_btn("Open", "open", self.open_file_dialog, "Open .m, .omlx, .mat, or OctaLink .json model (Ctrl+O)"),
            self._vbox([
                self._small_btn("Save", "save", self.save_current_tab),
                self._small_btn("Save As...", "save", self.save_current_tab_as),
            ]),
        ])
        lay.addWidget(self._ribbon_section("FILE", file_w))

        # VARIABLE
        var_w = self._hbox([
            self._large_btn("Import\nData", "import", self.import_data_dialog, "Load .mat or .csv data into Workspace"),
            self._large_btn("Save\nWorkspace", "save", self.save_workspace_dialog, "Save Workspace to .mat file"),
            self._vbox([
                self._small_btn("New Variable", "new_script", self.create_new_variable),
                self._small_btn("Clear Workspace", "clear", lambda: self.run_command("clear;")),
                self._small_btn("Clear Command", "clear", lambda: self.command_window.clear_console()),
            ]),
        ])
        lay.addWidget(self._ribbon_section("VARIABLE", var_w))

        # SIMULINK
        sim_w = self._hbox([
            self._large_btn("Simulink\n(OctaLink)", "simulink", self.open_simulink_tab, "Open embedded OctaLink visual block editor"),
            self._vbox([
                self._small_btn("DC Motor MWE", "simulink", lambda: self.open_simulink_model("mwe_dc_motor")),
                self._small_btn("Cruise PI MWE", "simulink", lambda: self.open_simulink_model("mwe_cruise_pi")),
                self._small_btn("Aircraft LQR MWE", "simulink", lambda: self.open_simulink_model("mwe_aircraft_pitch_lqr")),
            ]),
        ])
        lay.addWidget(self._ribbon_section("SIMULINK", sim_w))

        # ENVIRONMENT
        layout_btn = self._large_btn("Layout", "layout", self._show_layout_menu, "Switch MATLAB desktop layouts")
        env_w = self._hbox([
            layout_btn,
            self._large_btn("Toolboxes\n(Add-Ons)", "toolbox", self.open_toolbox_manager, "Manage MATLAB Toolboxes / GNU Octave Forge packages"),
            self._vbox([
                self._small_btn("Light / Dark Theme", "theme", self.toggle_theme),
                self._small_btn("Restart Engine", "sync", self._restart_kernel),
                self._small_btn("OctaLab Version", "help", lambda: self.run_command("octalab_ver;")),
            ]),
        ])
        lay.addWidget(self._ribbon_section("ENVIRONMENT", env_w))

        # RESOURCES
        res_w = self._hbox([
            self._large_btn("Command\nFinder", "search", self.open_command_finder, "Fuzzy-search commands, toolboxes & models (Ctrl+Shift+P)"),
            self._large_btn("Help", "help", lambda: self.run_command("doc;"), "Show Octave / OctaLab help"),
        ])
        lay.addWidget(self._ribbon_section("RESOURCES", res_w))
        lay.addStretch()
        return tab

    def _build_plots_tab(self) -> QWidget:
        tab = QWidget()
        lay = QHBoxLayout(tab)
        lay.setContentsMargins(4, 2, 4, 2)
        lay.setSpacing(4)

        info = QLabel("Select 1 or 2 variables\nin Workspace to plot")
        info.setStyleSheet("color: #52606D; font-size: 11px; padding: 0 8px;")
        lay.addWidget(self._ribbon_section("SELECTION", info))

        gallery_specs = [
            ("plot", "plot", 1, "figure; plot({args}); grid on; title('{title}');"),
            ("area", "plot", 1, "figure; area({args}); grid on; title('{title}');"),
            ("bar", "bar", 1, "figure; bar({args}); grid on; title('{title}');"),
            ("stairs", "plot", 1, "figure; stairs({args}); grid on; title('{title}');"),
            ("stem", "bar", 1, "figure; stem({args}); grid on; title('{title}');"),
            ("histogram", "bar", 1, "figure; hist({args}, 25); grid on; title('Histogram: {title}');"),
            ("scatter", "curve", 2, "figure; scatter({args}); grid on; title('{title}');"),
            ("semilogy", "plot", 1, "figure; semilogy({args}); grid on; title('{title}');"),
            ("imagesc", "surf", 1, "figure; imagesc({args}); colorbar; title('{title}');"),
            ("surf", "surf", 1, "figure; surf({args}); shading interp; colorbar; title('{title}');"),
            ("contour", "surf", 1, "figure; contourf({args}); colorbar; title('{title}');"),
            ("FFT", "signal", 1, "figure; __y__=abs(fft({v0}(:))); plot(__y__(1:ceil(end/2))); grid on; title('FFT: {v0}'); clear __y__;"),
        ]
        btns: list[QWidget] = []
        for label, icon, min_vars, tmpl in gallery_specs:
            b = self._large_btn(label, icon, lambda _c=False, t=tmpl, mv=min_vars: self._run_plot_template(t, mv))
            b.setEnabled(False)
            self._plot_buttons.append((b, min_vars, tmpl))
            btns.append(b)
        lay.addWidget(self._ribbon_section("PLOTS GALLERY (CONTEXT-AWARE)", self._hbox(btns)))
        lay.addStretch()
        return tab

    def _build_apps_tab(self) -> QWidget:
        tab = QWidget()
        lay = QHBoxLayout(tab)
        lay.setContentsMargins(4, 2, 4, 2)
        lay.setSpacing(4)

        sim_apps = self._hbox([
            self._large_btn("Simulink\n(OctaLink)", "simulink", self.open_simulink_tab, "Visual block diagram modeling & C99/Octave codegen"),
            self._large_btn("Control\nDesigner", "bode", self.open_control_designer, "Bode, Nyquist, Step, Pole-Zero, PID analysis"),
        ])
        lay.addWidget(self._ribbon_section("CONTROL & SIMULATION", sim_apps))

        sig_apps = self._hbox([
            self._large_btn("Signal\nAnalyzer", "signal", self.open_signal_analyzer, "FFT spectrum & Butterworth digital filter designer"),
            self._large_btn("Curve\nFitter", "curve", self.open_curve_fitter, "Polynomial regression with R^2, RMSE & residual diagnostics"),
        ])
        lay.addWidget(self._ribbon_section("SIGNAL & MATH APPS", sig_apps))

        mgmt_apps = self._hbox([
            self._large_btn("App Compiler\n(mcc / octc)", "compiler", lambda: self.open_octc_compiler(mode="build"), "Compile .m to standalone native executable via octc"),
            self._large_btn("MATLAB Coder\n(C11 / octc)", "compiler", lambda: self.open_octc_compiler(mode="emit-c"), "Generate standalone portable C11 code via octc"),
            self._large_btn("Toolbox\nManager", "toolbox", self.open_toolbox_manager, "Load/unload GNU Octave Forge packages by MATLAB Toolbox name"),
            self._large_btn("Symbolic\nDemo", "live_script", self._run_symbolic_demo, "Run Symbolic Math Toolbox quick demo via Octave symbolic"),
        ])
        lay.addWidget(self._ribbon_section("CODE GENERATION, COMPILER & TOOLBOXES", mgmt_apps))
        lay.addStretch()
        return tab

    def _build_editor_tab(self) -> QWidget:
        tab = QWidget()
        lay = QHBoxLayout(tab)
        lay.setContentsMargins(4, 2, 4, 2)
        lay.setSpacing(2)

        lay.addWidget(self._ribbon_section("FILE", self._hbox([
            self._large_btn("New", "new_script", lambda: self.new_script()),
            self._large_btn("Open", "open", self.open_file_dialog),
            self._large_btn("Save", "save", self.save_current_tab),
        ])))

        lay.addWidget(self._ribbon_section("EDIT", self._hbox([
            self._vbox([
                self._small_btn("Comment (Ctrl+R)", "new_script", lambda: self._editor_comment(False)),
                self._small_btn("Uncomment (Ctrl+T)", "new_script", lambda: self._editor_comment(True)),
            ]),
            self._vbox([
                self._small_btn("Export Live → .m", "save", self.export_live_to_m),
                self._small_btn("Export Live → HTML", "save", self.export_live_to_html),
            ]),
        ])))

        lay.addWidget(self._ribbon_section("RUN", self._hbox([
            self._large_btn("Run\n(F5)", "run", self.run_active_editor, "Run active script or Live Script"),
            self._large_btn("Run\nSection", "run_section", self.run_active_section, "Run %% section at cursor (Ctrl+Enter)"),
            self._large_btn("Stop", "stop", self.interrupt_octave, "Interrupt running Octave script"),
        ])))

        lay.addWidget(self._ribbon_section("DEBUG", self._hbox([
            self._vbox([
                self._small_btn("Toggle Breakpoint", "stop", self._toggle_editor_breakpoint),
                self._small_btn("Clear Breakpoints", "clear", self._clear_editor_breakpoints),
            ]),
        ])))

        lay.addWidget(self._ribbon_section("DEPLOY & CODER (OCTC)", self._hbox([
            self._large_btn("Compile\nNative (mcc)", "compiler", lambda: self.open_octc_compiler(mode="build"), "Compile active .m script to standalone native executable via octc"),
            self._large_btn("Generate\nC11 (codegen)", "compiler", lambda: self.open_octc_compiler(mode="emit-c"), "Generate standalone C11 code from active .m script via octc"),
        ])))
        lay.addStretch()
        return tab

    def _build_simulink_tab(self) -> QWidget:
        tab = QWidget()
        lay = QHBoxLayout(tab)
        lay.setContentsMargins(4, 2, 4, 2)
        lay.setSpacing(4)

        lay.addWidget(self._ribbon_section("MODEL", self._hbox([
            self._large_btn("Open\nSimulink", "simulink", self.open_simulink_tab),
            self._large_btn("Run\nModel", "run", self._run_simulink_model),
            self._large_btn("Undock /\nDock", "layout", self._toggle_simulink_undock),
        ])))

        lay.addWidget(self._ribbon_section("WORKSPACE BRIDGE", self._hbox([
            self._large_btn("Push WS →\nSimulink", "sync", self._push_all_ws_to_simulink, "Push MATLAB Workspace variables into OctaLink Model Workspace"),
            self._large_btn("Pull Scope →\nOctave (out)", "import", self._pull_simulink_to_octave, "Pull latest OctaLink Scope results into Octave variable `out`"),
        ])))

        lay.addWidget(self._ribbon_section("PUBLIC SIMULINK MWEs", self._hbox([
            self._vbox([
                self._small_btn("DC Motor (CTMS)", "simulink", lambda: self.open_simulink_model("mwe_dc_motor")),
                self._small_btn("Cruise PI Control", "simulink", lambda: self.open_simulink_model("mwe_cruise_pi")),
                self._small_btn("Van der Pol Oscillator", "simulink", lambda: self.open_simulink_model("mwe_van_der_pol")),
            ]),
            self._vbox([
                self._small_btn("Inverted Pendulum", "simulink", lambda: self.open_simulink_model("mwe_inverted_pendulum")),
                self._small_btn("Aircraft Pitch LQR", "simulink", lambda: self.open_simulink_model("mwe_aircraft_pitch_lqr")),
                self._small_btn("House Heating Thermal", "simulink", lambda: self.open_simulink_model("mwe_house_heating")),
            ]),
            self._vbox([
                self._small_btn("Motor Lag-Lead", "simulink", lambda: self.open_simulink_model("mwe_motor_speed_lag_lead")),
                self._small_btn("Digital Motor (Stiff)", "simulink", lambda: self.open_simulink_model("mwe_motor_position_digital")),
                self._small_btn("Pendulum Algebraic Loop", "simulink", lambda: self.open_simulink_model("mwe_inverted_pendulum_loop")),
            ]),
        ])))
        lay.addStretch()
        return tab

    def _build_address_bar(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("AddressBar")
        lay = QHBoxLayout(frame)
        lay.setContentsMargins(6, 2, 6, 2)
        lay.setSpacing(4)

        b_up = QToolButton()
        b_up.setText("↑ Up")
        b_up.setToolTip("Go to parent folder")
        b_up.clicked.connect(self._cd_up)
        lay.addWidget(b_up)

        b_browse = QToolButton()
        b_browse.setText("Browse...")
        b_browse.clicked.connect(self._browse_folder)
        lay.addWidget(b_browse)

        self.path_edit = QLineEdit(str(self._current_dir))
        self.path_edit.returnPressed.connect(lambda: self.change_directory(Path(self.path_edit.text().strip())))
        lay.addWidget(self.path_edit, 1)
        return frame

    # ------------------------------------------------------------------
    # Signal Wiring & Shortcuts
    # ------------------------------------------------------------------
    def _wire_signals(self) -> None:
        self.bridge.ready.connect(self._on_kernel_ready)
        self.bridge.startup_failed.connect(self._on_kernel_failed)
        self.bridge.busy_changed.connect(self._on_busy_changed)
        self.bridge.output_received.connect(self.command_window.append_output)
        self.bridge.workspace_updated.connect(self._on_workspace_updated)
        self.bridge.cwd_changed.connect(self._on_cwd_synced)
        self.bridge.figures_updated.connect(self._on_figures_updated)
        self.bridge.ui_event.connect(self._on_ui_event)
        self.bridge.variable_ready.connect(self._on_variable_ready)
        self.bridge.packages_ready.connect(self._on_packages_ready)
        self.bridge.completions_ready.connect(self.command_window.apply_completions)

        self.command_window.command_submitted.connect(self.run_command)
        self.command_window.completion_requested.connect(self.bridge.complete_async)

        self.workspace_panel.variable_activated.connect(self.open_variable_editor)
        self.workspace_panel.selection_changed.connect(self._on_workspace_selection_changed)
        self.workspace_panel.command_requested.connect(self.run_command)
        self.workspace_panel.push_to_simulink_requested.connect(self._push_selected_to_simulink)

        self.current_folder.file_activated.connect(self.open_file)
        self.current_folder.folder_changed.connect(self.change_directory)
        self.current_folder.run_file_requested.connect(self._run_script_path)
        self.current_folder.compile_file_requested.connect(
            lambda p, m: self.open_octc_compiler(source_file=p, mode=m)
        )

        self.history_panel.command_activated.connect(self.run_command)
        self.history_panel.create_script_requested.connect(lambda code: self.new_script("from_history.m", code))

    def _register_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+N"), self, activated=lambda: self.new_script())
        QShortcut(QKeySequence("Ctrl+O"), self, activated=self.open_file_dialog)
        QShortcut(QKeySequence("Ctrl+S"), self, activated=self.save_current_tab)
        QShortcut(QKeySequence("Ctrl+Shift+P"), self, activated=self.open_command_finder)
        QShortcut(QKeySequence("F5"), self, activated=self.run_active_editor)

    # ------------------------------------------------------------------
    # Kernel Callbacks & Execution
    # ------------------------------------------------------------------
    def _on_kernel_ready(self, ver: str) -> None:
        self.status_state.setText("Ready")
        self.command_window.append_banner(
            f"OctaLab {__version__} — MATLAB & Simulink-Style Desktop on GNU Octave {ver}\n"
            "Isolated profile active (vanilla Octave config untouched). Type `simulink` or `octalab_ver`.\n\n"
        )
        self.bridge.list_packages_async()

    def _on_kernel_failed(self, msg: str) -> None:
        self.status_state.setText("Engine Error")
        self.command_window.append_output(f"Failed to start GNU Octave: {msg}\n", True)

    def _on_busy_changed(self, busy: bool) -> None:
        self.status_state.setText("Busy — Computing in GNU Octave..." if busy else "Ready")

    def run_command(self, code: str, *, record_history: bool = True) -> None:
        code = code.strip()
        if not code:
            return
        if record_history and "\n" not in code:
            self.history_panel.record(code)
        self.bridge.execute_async(code)

    def interrupt_octave(self) -> None:
        self.bridge.interrupt()
        self.command_window.append_output("^C  Execution interrupted.\n", True)

    def _restart_kernel(self) -> None:
        self.command_window.append_banner("Restarting isolated GNU Octave engine...\n")
        self.bridge.restart_async()

    def _on_workspace_updated(self, variables: list[dict[str, Any]]) -> None:
        self._workspace_vars = variables
        self.workspace_panel.update_variables(variables)

    def _on_workspace_selection_changed(self, selected: list[dict[str, Any]]) -> None:
        self._selected_vars = selected
        n = len(selected)
        for btn, min_vars, _tmpl in self._plot_buttons:
            btn.setEnabled(n >= min_vars)

    def _on_cwd_synced(self, path_str: str) -> None:
        p = Path(path_str)
        if p.is_dir() and p.resolve() != self._current_dir:
            self._current_dir = p.resolve()
            self.path_edit.setText(str(self._current_dir))
            self.current_folder.set_directory(self._current_dir)

    def change_directory(self, path: Path) -> None:
        if path.is_dir():
            self._current_dir = path.resolve()
            self.path_edit.setText(str(self._current_dir))
            self.current_folder.set_directory(self._current_dir)
            p_oct = str(self._current_dir).replace("\\", "/").replace("'", "''")
            self.bridge.execute_async(f"cd('{p_oct}');")

    def _cd_up(self) -> None:
        self.change_directory(self._current_dir.parent)

    def _browse_folder(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Select Working Folder", str(self._current_dir))
        if d:
            self.change_directory(Path(d))

    def _on_figures_updated(self, figs: list[dict[str, Any]]) -> None:
        for fig in figs:
            h = int(fig.get("handle", 1))
            title = str(fig.get("title") or fig.get("name") or f"Figure {h}")
            png = str(fig.get("png_path", ""))
            if not png or not Path(png).is_file():
                continue
            existing = self._figure_tabs.get(h)
            if existing is not None and self.center_tabs.indexOf(existing) >= 0:
                existing.update_figure(title, png)
                self.center_tabs.setCurrentWidget(existing)
            else:
                viewer = FigureViewerWidget(h, title, png)
                viewer.export_requested.connect(self._export_figure)
                self._figure_tabs[h] = viewer
                idx = self.center_tabs.addTab(viewer, f"Figure {h}")
                self.center_tabs.setCurrentIndex(idx)

    def _export_figure(self, handle: int, filename: str) -> None:
        f_oct = filename.replace("\\", "/").replace("'", "''")
        self.run_command(f"exportgraphics({handle}, '{f_oct}'); fprintf('Exported Figure {handle} to {f_oct}\\n');", record_history=False)

    def _on_ui_event(self, kind: str, payload: dict[str, Any]) -> None:
        if kind == "clc":
            self.command_window.clear_console()
        elif kind == "simulink":
            model = payload.get("model")
            if model:
                self.open_simulink_model(str(model))
            else:
                self.open_simulink_tab()
        elif kind == "open_system":
            model = payload.get("model")
            if model:
                self.open_simulink_model(str(model))
            else:
                self.open_simulink_tab()
        elif kind == "openvar":
            name = payload.get("name")
            if name:
                self.open_variable_editor(str(name))
        elif kind == "compiler":
            mode = str(payload.get("mode", "build"))
            self.open_octc_compiler(mode=mode)
        elif kind == "edit":
            f = str(payload.get("file", "")).strip()
            if not f:
                self.new_script()
            else:
                cand = Path(f) if Path(f).is_absolute() else self._current_dir / f
                if not cand.suffix:
                    cand = cand.with_suffix(".m")
                if cand.is_file():
                    self.open_file(cand)
                else:
                    self.new_script(cand.name, f"%% {cand.stem}\n", file_path=cand)

    # ------------------------------------------------------------------
    # Editor, Live Script & Variable Editor Tabs
    # ------------------------------------------------------------------
    def new_script(self, title: str = "untitled.m", content: str = "", file_path: Path | None = None) -> MatlabCodeEditor:
        ed = MatlabCodeEditor(file_path=file_path, dark=self._dark)
        ed.setPlainText(content)
        ed.document().setModified(False)
        ed.run_requested.connect(self._run_code_from_editor)
        ed.run_section_requested.connect(self._run_code_from_editor)
        ed.breakpoints_changed.connect(self._sync_breakpoints)
        idx = self.center_tabs.addTab(ed, title)
        self.center_tabs.setCurrentIndex(idx)
        return ed

    def new_live_script(self, title: str = "untitled.omlx", file_path: Path | None = None) -> LiveScriptEditor:
        live = LiveScriptEditor(file_path=file_path, dark=self._dark)
        live.run_code_requested.connect(self._run_live_cell)
        idx = self.center_tabs.addTab(live, title)
        self.center_tabs.setCurrentIndex(idx)
        return live

    def _run_live_cell(self, code: str, cell_widget) -> None:
        if not code.strip():
            return

        def done(res: ExecutionResult) -> None:
            txt = (res.output or "") + (("\n" + res.error) if res.error else "")
            cell_widget.set_result(txt, not res.ok, res.figures)

        self.bridge.execute_async(code, callback=done)

    def _run_code_from_editor(self, code: str) -> None:
        if code.strip():
            self.command_window.append_command("[Running Editor Selection / Script]")
            self.bridge.execute_async(code)

    def _sync_breakpoints(self, file_path: Path | None, lines: set[int]) -> None:
        if not file_path:
            return
        stem = file_path.stem
        cmds = [f"try; dbclear('{stem}'); catch; end_try_catch;"]
        for ln in sorted(lines):
            cmds.append(f"try; dbstop('{stem}', {ln}); catch; end_try_catch;")
        self.bridge.execute_async(" ".join(cmds))

    def _current_editor(self) -> MatlabCodeEditor | None:
        w = self.center_tabs.currentWidget()
        return w if isinstance(w, MatlabCodeEditor) else None

    def run_active_editor(self) -> None:
        w = self.center_tabs.currentWidget()
        if isinstance(w, MatlabCodeEditor):
            self._run_code_from_editor(w.toPlainText())
        elif isinstance(w, LiveScriptEditor):
            w.run_all_cells()
        elif isinstance(w, SimulinkPanel):
            w.run_active_model()

    def run_active_section(self) -> None:
        ed = self._current_editor()
        if ed:
            self._run_code_from_editor(ed.current_section_code())

    def _editor_comment(self, uncomment: bool) -> None:
        ed = self._current_editor()
        if ed:
            ed.comment_selection(uncomment=uncomment)

    def _toggle_editor_breakpoint(self) -> None:
        ed = self._current_editor()
        if ed:
            ed.toggle_breakpoint(ed.textCursor().blockNumber() + 1)

    def _clear_editor_breakpoints(self) -> None:
        ed = self._current_editor()
        if ed:
            ed.clear_breakpoints()

    def open_file_dialog(self) -> None:
        fname, _ = QFileDialog.getOpenFileName(
            self,
            "Open File",
            str(self._current_dir),
            "All Supported (*.m *.omlx *.json *.mat *.csv);;MATLAB / Octave Scripts (*.m);;OctaLab Live Scripts (*.omlx);;Simulink / OctaLink Models (*.json);;MAT Data (*.mat)",
        )
        if fname:
            self.open_file(Path(fname))

    def open_file(self, path: Path) -> None:
        path = path.resolve()
        ext = path.suffix.lower()
        if ext == ".json":
            self.open_simulink_model(str(path))
            return
        if ext == ".mat":
            p_oct = str(path).replace("\\", "/").replace("'", "''")
            self.run_command(f"load('{p_oct}');")
            return
        if ext == ".omlx":
            self.new_live_script(path.name, file_path=path)
            return
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            QMessageBox.warning(self, "Open Error", str(exc))
            return
        self.new_script(path.name, text, file_path=path)

    def _run_script_path(self, path: Path) -> None:
        p_oct = str(path.resolve()).replace("\\", "/").replace("'", "''")
        self.command_window.append_command(f"run('{path.name}')")
        self.bridge.execute_async(f"run('{p_oct}');")

    def save_current_tab(self) -> None:
        w = self.center_tabs.currentWidget()
        if isinstance(w, MatlabCodeEditor):
            if w.file_path is None:
                self.save_current_tab_as()
                return
            w.file_path.write_text(w.toPlainText(), encoding="utf-8")
            w.document().setModified(False)
            self.center_tabs.setTabText(self.center_tabs.currentIndex(), w.file_path.name)
            self.status_state.setText(f"Saved {w.file_path.name}")
        elif isinstance(w, LiveScriptEditor):
            if w.file_path is None:
                self.save_current_tab_as()
                return
            w.save_file(w.file_path)
            self.center_tabs.setTabText(self.center_tabs.currentIndex(), w.file_path.name)
            self.status_state.setText(f"Saved {w.file_path.name}")
        elif isinstance(w, SimulinkPanel) and w.octalink_win:
            w.octalink_win.save_model()

    def save_current_tab_as(self) -> None:
        w = self.center_tabs.currentWidget()
        if isinstance(w, MatlabCodeEditor):
            fname, _ = QFileDialog.getSaveFileName(self, "Save Script As", str(self._current_dir / "untitled.m"), "MATLAB / Octave Script (*.m)")
            if fname:
                w.file_path = Path(fname)
                self.save_current_tab()
        elif isinstance(w, LiveScriptEditor):
            fname, _ = QFileDialog.getSaveFileName(self, "Save Live Script As", str(self._current_dir / "untitled.omlx"), "OctaLab Live Script (*.omlx)")
            if fname:
                w.file_path = Path(fname)
                self.save_current_tab()

    def export_live_to_m(self) -> None:
        w = self.center_tabs.currentWidget()
        if not isinstance(w, LiveScriptEditor):
            QMessageBox.information(self, "Live Script Export", "Open or select a Live Script (.omlx) tab first.")
            return
        self.new_script("exported_live.m", w.export_to_m())

    def export_live_to_html(self) -> None:
        w = self.center_tabs.currentWidget()
        if not isinstance(w, LiveScriptEditor):
            QMessageBox.information(self, "Live Script Export", "Open or select a Live Script (.omlx) tab first.")
            return
        fname, _ = QFileDialog.getSaveFileName(self, "Export Live Script to HTML", str(self._current_dir / "live_report.html"), "HTML Document (*.html)")
        if fname:
            Path(fname).write_text(w.export_to_html(), encoding="utf-8")
            self.status_state.setText(f"Exported Live Script HTML to {Path(fname).name}")

    def open_variable_editor(self, varname: str) -> None:
        self.bridge.fetch_variable_async(varname)

    def _on_variable_ready(self, name: str, data: dict[str, Any]) -> None:
        if not data.get("ok"):
            self.command_window.append_output(f"Variable Editor: {data.get('error', 'cannot inspect')}\n", True)
            return
        existing = self._var_tabs.get(name)
        if existing is not None and self.center_tabs.indexOf(existing) >= 0:
            existing.populate(data)
            self.center_tabs.setCurrentWidget(existing)
        else:
            ve = VariableEditorWidget(name, data)
            ve.cell_edited.connect(self._on_variable_cell_edited)
            ve.refresh_requested.connect(self.open_variable_editor)
            self._var_tabs[name] = ve
            idx = self.center_tabs.addTab(ve, f"Var: {name}")
            self.center_tabs.setCurrentIndex(idx)

    def _on_variable_cell_edited(self, varname: str, row1: int, col1: int, expr: str) -> None:
        self.run_command(f"{varname}({row1}, {col1}) = {expr};", record_history=False)

    def _close_center_tab(self, index: int) -> None:
        w = self.center_tabs.widget(index)
        if w is self._simulink_panel:
            self.center_tabs.removeTab(index)
            self._simulink_panel.hide()
            return
        self.center_tabs.removeTab(index)
        if w:
            w.deleteLater()

    def _on_center_tab_changed(self, index: int) -> None:
        w = self.center_tabs.widget(index)
        if isinstance(w, SimulinkPanel):
            self.toolstrip.setCurrentIndex(4)
        elif isinstance(w, (MatlabCodeEditor, LiveScriptEditor)):
            if self.toolstrip.currentIndex() == 4:
                self.toolstrip.setCurrentIndex(3)

    # ------------------------------------------------------------------
    # Simulink (OctaLink) Embedded Workbench & Workspace Sync
    # ------------------------------------------------------------------
    def _ensure_simulink_panel(self) -> SimulinkPanel:
        if self._simulink_panel is None:
            self._simulink_panel = SimulinkPanel(octave_executable=str(self.install.cli_exe))
            self._simulink_panel.octave_command_requested.connect(self.run_command)
            self._simulink_panel.status_message.connect(self.status_state.setText)
        if self.center_tabs.indexOf(self._simulink_panel) < 0:
            self.center_tabs.addTab(self._simulink_panel, "Simulink (OctaLink)")
        return self._simulink_panel

    def open_simulink_tab(self) -> None:
        panel = self._ensure_simulink_panel()
        self.center_tabs.setCurrentWidget(panel)
        self.toolstrip.setCurrentIndex(4)

    def open_simulink_model(self, model_spec: str) -> None:
        panel = self._ensure_simulink_panel()
        self.center_tabs.setCurrentWidget(panel)
        self.toolstrip.setCurrentIndex(4)
        panel.open_model(model_spec)

    def _run_simulink_model(self) -> None:
        self.open_simulink_tab()
        assert self._simulink_panel is not None
        self._simulink_panel.run_active_model()

    def _toggle_simulink_undock(self) -> None:
        panel = self._ensure_simulink_panel()
        panel.toggle_undock()

    def _push_all_ws_to_simulink(self) -> None:
        panel = self._ensure_simulink_panel()
        panel.push_workspace_variables(self._workspace_vars)

    def _push_selected_to_simulink(self, selected: list[dict[str, Any]]) -> None:
        panel = self._ensure_simulink_panel()
        panel.push_workspace_variables(selected)

    def _pull_simulink_to_octave(self) -> None:
        panel = self._ensure_simulink_panel()
        panel.pull_results_to_octave()

    # ------------------------------------------------------------------
    # Plots Gallery, Apps, Toolboxes & Command Finder
    # ------------------------------------------------------------------
    def _run_plot_template(self, template: str, min_vars: int) -> None:
        sel = self._selected_vars
        if len(sel) < min_vars:
            return
        names = [v["name"] for v in sel[:2]]
        args = ", ".join(names)
        cmd = template.format(args=args, title=args, v0=names[0])
        self.command_window.append_command(cmd)
        self.run_command(cmd)

    def import_data_dialog(self) -> None:
        fname, _ = QFileDialog.getOpenFileName(self, "Import Data", str(self._current_dir), "Data Files (*.mat *.csv *.txt);;All Files (*)")
        if not fname:
            return
        p = Path(fname)
        p_oct = str(p.resolve()).replace("\\", "/").replace("'", "''")
        if p.suffix.lower() == ".mat":
            self.run_command(f"load('{p_oct}');")
        else:
            vname = p.stem.replace("-", "_").replace(" ", "_")
            self.run_command(f"{vname} = readmatrix('{p_oct}');")

    def save_workspace_dialog(self) -> None:
        fname, _ = QFileDialog.getSaveFileName(self, "Save Workspace", str(self._current_dir / "workspace.mat"), "MAT-file (*.mat)")
        if fname:
            p_oct = fname.replace("\\", "/").replace("'", "''")
            self.run_command(f"save('-mat', '{p_oct}'); fprintf('Workspace saved to {p_oct}\\n');")

    def create_new_variable(self) -> None:
        name, ok = QInputDialog.getText(self, "New Workspace Variable", "Variable name:", text="x")
        if ok and name.strip():
            self.run_command(f"{name.strip()} = 0;")
            self.open_variable_editor(name.strip())

    def open_toolbox_manager(self) -> None:
        if self._toolbox_dialog is None:
            self._toolbox_dialog = ToolboxManagerDialog(self._packages_cache, self)
            self._toolbox_dialog.command_requested.connect(self.run_command)
            self._toolbox_dialog.refresh_requested.connect(self.bridge.list_packages_async)
        self._toolbox_dialog.update_packages(self._packages_cache)
        self._toolbox_dialog.show()
        self._toolbox_dialog.raise_()
        self.bridge.list_packages_async()

    def _on_packages_ready(self, pkgs: list[dict[str, Any]]) -> None:
        self._packages_cache = pkgs
        if self._toolbox_dialog is not None:
            self._toolbox_dialog.update_packages(pkgs)

    def open_control_designer(self) -> None:
        dlg = ControlDesignerDialog(self)
        dlg.run_script.connect(self._run_code_from_editor)
        dlg.generate_script.connect(lambda title, code: self.new_script(title, code))
        dlg.show()

    def open_signal_analyzer(self) -> None:
        vnames = [v["name"] for v in self._workspace_vars]
        dlg = SignalAnalyzerDialog(vnames, self)
        dlg.run_script.connect(self._run_code_from_editor)
        dlg.generate_script.connect(lambda title, code: self.new_script(title, code))
        dlg.show()

    def open_curve_fitter(self) -> None:
        vnames = [v["name"] for v in self._workspace_vars]
        dlg = CurveFitterDialog(vnames, self)
        dlg.run_script.connect(self._run_code_from_editor)
        dlg.generate_script.connect(lambda title, code: self.new_script(title, code))
        dlg.show()

    def open_octc_compiler(self, source_file: Path | None = None, mode: str = "build") -> None:
        src = source_file
        if src is None:
            ed = self._current_editor()
            if ed is not None and ed.file_path is not None:
                src = ed.file_path
        dlg = OctcCompilerDialog(initial_source=src, initial_mode=mode, working_dir=self._current_dir, parent=self)
        dlg.open_file_requested.connect(self.open_file)
        dlg.octc_status_changed.connect(self._update_octc_status_badge)
        dlg.show()

    def _update_octc_status_badge(self, inst) -> None:
        if inst:
            self.status_octc.setText(f"Compiler: octc {inst.version}")
        else:
            self.status_octc.setText("Compiler: octc (Click Apps → Compiler to install)")

    def _run_symbolic_demo(self) -> None:
        code = (
            "%% Symbolic Math Toolbox Demo\n"
            "pkg load symbolic;\n"
            "syms s t w;\n"
            "f = exp(-2*t) * sin(w*t);\n"
            "F = laplace(f, t, s);\n"
            "disp('f(t) ='); disp(f);\n"
            "disp('Laplace{f(t)} ='); disp(simplify(F));\n"
        )
        self.new_script("symbolic_demo.m", code)
        self._run_code_from_editor(code)

    def open_command_finder(self) -> None:
        entries: list[tuple[str, str, Any]] = [
            ("New Script (.m)", "File", lambda: self.new_script()),
            ("New Live Script (.omlx)", "File", lambda: self.new_live_script()),
            ("Open File...", "File", self.open_file_dialog),
            ("Open Simulink (OctaLink) Block Editor", "Simulink", self.open_simulink_tab),
            ("Simulink MWE: DC Motor (CTMS)", "Simulink", lambda: self.open_simulink_model("mwe_dc_motor")),
            ("Simulink MWE: Cruise PI Controller", "Simulink", lambda: self.open_simulink_model("mwe_cruise_pi")),
            ("Simulink MWE: Van der Pol Oscillator", "Simulink", lambda: self.open_simulink_model("mwe_van_der_pol")),
            ("Simulink MWE: Inverted Pendulum", "Simulink", lambda: self.open_simulink_model("mwe_inverted_pendulum")),
            ("Simulink MWE: Aircraft Pitch LQR", "Simulink", lambda: self.open_simulink_model("mwe_aircraft_pitch_lqr")),
            ("Simulink MWE: House Heating Thermal", "Simulink", lambda: self.open_simulink_model("mwe_house_heating")),
            ("Simulink MWE: Digital Motor (Stiff SDIRK4)", "Simulink", lambda: self.open_simulink_model("mwe_motor_position_digital")),
            ("Control System Designer App", "App", self.open_control_designer),
            ("Signal Analyzer & Filter Designer App", "App", self.open_signal_analyzer),
            ("Curve Fitter App", "App", self.open_curve_fitter),
            ("Application Compiler (mcc / octc Native Binary)", "Compiler", lambda: self.open_octc_compiler(mode="build")),
            ("MATLAB Coder (codegen / octc Standalone C11)", "Compiler", lambda: self.open_octc_compiler(mode="emit-c")),
            ("Add-On / Toolbox Manager", "Environment", self.open_toolbox_manager),
            ("Toggle MATLAB Light / Dark Theme", "Environment", self.toggle_theme),
            ("Clear Workspace (clear)", "Workspace", lambda: self.run_command("clear;")),
            ("Clear Command Window (clc)", "Command", self.command_window.clear_console),
        ]
        for tb in TOOLBOX_CATALOG:
            pkg = tb.octave_pkg
            entries.append((
                f"Load {tb.matlab_name} (pkg load {pkg})",
                "Toolbox",
                lambda p=pkg: self.run_command(f"pkg load {p}; fprintf('Loaded {p}.\\n');"),
            ))
        dlg = CommandFinderDialog(entries, self)
        initial = self.search_box.text().strip()
        if initial:
            dlg.query.setText(initial)
            self.search_box.clear()
        dlg.exec()

    # ------------------------------------------------------------------
    # Layouts & Theme Switching
    # ------------------------------------------------------------------
    def _show_layout_menu(self) -> None:
        menu = QMenu(self)
        for name, mode in (
            ("Default (MATLAB 4-Panel)", "default"),
            ("Command Window Only", "command_only"),
            ("Simulink Focus (Hide Side Docks)", "simulink_focus"),
            ("Show All Docks", "default"),
        ):
            act = QAction(name, self)
            act.triggered.connect(lambda _c=False, m=mode: self.apply_layout(m))
            menu.addAction(act)
        menu.exec(self.cursor().pos())

    def apply_layout(self, mode: str) -> None:
        if mode == "default":
            self.dock_folder.show()
            self.dock_workspace.show()
            self.dock_history.show()
            self.center_tabs.show()
            self.command_window.show()
            self.center_splitter.setSizes([460, 240])
        elif mode == "command_only":
            self.dock_folder.hide()
            self.dock_workspace.hide()
            self.dock_history.hide()
            self.center_tabs.hide()
            self.command_window.show()
        elif mode == "simulink_focus":
            self.dock_folder.hide()
            self.dock_history.hide()
            self.dock_workspace.show()
            self.center_tabs.show()
            self.open_simulink_tab()
            self.center_splitter.setSizes([600, 140])

    def toggle_theme(self) -> None:
        self._apply_theme(not self._dark)

    def _apply_theme(self, dark: bool) -> None:
        self._dark = dark
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(MATLAB_DARK_QSS if dark else MATLAB_LIGHT_QSS)
        for i in range(self.center_tabs.count()):
            w = self.center_tabs.widget(i)
            if isinstance(w, MatlabCodeEditor):
                w.apply_theme(dark)
        self.settings["dark_theme"] = dark
        self.profile.save_settings(self.settings)

    def closeEvent(self, event) -> None:
        self.bridge.shutdown()
        super().closeEvent(event)
