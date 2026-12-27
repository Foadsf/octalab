# SPDX-License-Identifier: GPL-3.0-or-later
"""OctaLab Main Window — Authentic MathWorks MATLAB R2025a + Simulink Desktop Shell."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QAction, QFont, QGuiApplication, QKeySequence, QShortcut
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
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStatusBar,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from octalab import __version__, libresolve_bridge, modelica_bridge
from octalab.discovery import OctaveInstall, find_octalink_dir
from octalab.kernel import ExecutionResult, OctaveKernel
from octalab.octc_bridge import discover_octc
from octalab.profile import ProfilePaths
from octalab.toolboxes import TOOLBOX_CATALOG
from octalab.ui.apps import (
    CommandFinderDialog,
    ControlDesignerDialog,
    CurveFitterDialog,
    DocBrowserDialog,
    ImportDataDialog,
    JModelicaDialog,
    LibreSolvEDialog,
    OctcCompilerDialog,
    PreferencesDialog,
    ProfilerDialog,
    SetPathDialog,
    SignalAnalyzerDialog,
    ToolboxManagerDialog,
)
from octalab.ui.editor import EesCodeEditor, LiveScriptEditor, MatlabCodeEditor, ModelicaCodeEditor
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
    """Unified MATLAB R2025a + Simulink-style IDE on top of unmodified GNU Octave, OctaLink & octc."""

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
        self._folder_history: list[Path] = [self._current_dir]
        self._folder_hist_idx = 0
        self._workspace_vars: list[dict[str, Any]] = []
        self._selected_vars: list[dict[str, Any]] = []
        self._packages_cache: list[dict[str, Any]] = []
        self._figure_tabs: dict[int, FigureViewerWidget] = {}
        self._var_tabs: dict[str, VariableEditorWidget] = {}
        self._simulink_panel: SimulinkPanel | None = None
        self._toolbox_dialog: ToolboxManagerDialog | None = None
        self._plot_buttons: list[tuple[QToolButton, int, str]] = []

        self.setWindowTitle(f"OctaLab R2025a")
        self.setWindowIcon(make_icon("app", 32))
        self._ribbon_scope = "Main"
        self._btn_id_counts: dict[str, int] = {}

        self.kernel = OctaveKernel(install=install, profile=profile, cwd=self._current_dir, embed_figures=True)
        self.bridge = QtOctaveBridge(self.kernel, self)

        self._build_ui()
        self._fit_to_screen()
        self._wire_signals()
        self._register_shortcuts()
        self._apply_theme(self._dark)

        modelica_bridge.activate()  # for Modelica blocks in the embedded OctaLink
        libresolve_bridge.activate()  # for LibreSolvE blocks in the embedded OctaLink
        self.bridge.start()

    def _fit_to_screen(self) -> None:
        """Fit initial desktop geometry inside the primary monitor's available area (HiDPI-safe)."""
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            target_w = min(1440, max(960, avail.width() - 24))
            target_h = min(860, max(620, avail.height() - 40))
            self.resize(target_w, target_h)
            x = avail.x() + max(0, (avail.width() - target_w) // 2)
            y = avail.y() + max(0, (avail.height() - target_h) // 2)
            self.move(x, y)
        else:
            self.resize(1360, 820)

    def _wrap_ribbon_page(self, scope: str, builder) -> QScrollArea:
        self._ribbon_scope = scope
        page = builder()
        scroll = QScrollArea()
        scroll.setObjectName(f"RibbonScroll_{scope}")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        scroll.setMinimumWidth(0)
        scroll.setWidget(page)
        return scroll

    def _assign_btn_id(self, btn: QToolButton, text: str) -> None:
        slug = re.sub(r"[^A-Za-z0-9]+", "", text.title()) or "Button"
        base = f"Ribbon{self._ribbon_scope}_{slug}"
        count = self._btn_id_counts.get(base, 0) + 1
        self._btn_id_counts[base] = count
        btn.setObjectName(base if count == 1 else f"{base}_{count}")

    # ------------------------------------------------------------------
    # UI Construction (Unified MATLAB R2025a Toolstrip + 4-Panel Desktop)
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QWidget()
        root_lay = QVBoxLayout(root)
        root_lay.setContentsMargins(0, 0, 0, 0)
        root_lay.setSpacing(0)

        # 1. Unified MATLAB Toolstrip with Corner Quick Access Toolbar + Search Documentation Pill
        self.toolstrip = QTabWidget()
        self.toolstrip.setObjectName("Toolstrip")
        self.toolstrip.setFixedHeight(144)
        self.toolstrip.setMinimumWidth(0)
        self.toolstrip.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.toolstrip.setCornerWidget(self._build_top_right_strip(), Qt.Corner.TopRightCorner)
        self.toolstrip.addTab(self._wrap_ribbon_page("Home", self._build_home_tab), "HOME")
        self.toolstrip.addTab(self._wrap_ribbon_page("Plots", self._build_plots_tab), "PLOTS")
        self.toolstrip.addTab(self._wrap_ribbon_page("Apps", self._build_apps_tab), "APPS")
        self.toolstrip.addTab(self._wrap_ribbon_page("Editor", self._build_editor_tab), "EDITOR")
        self.toolstrip.addTab(self._wrap_ribbon_page("Simulink", self._build_simulink_tab), "SIMULINK")
        root_lay.addWidget(self.toolstrip)

        # 2. MATLAB Clickable Breadcrumb Address Bar
        root_lay.addWidget(self._build_address_bar())

        # 3. Center Vertical Splitter: Multi-Tab Workbench + Inline `>> ` Command Window
        self.center_splitter = QSplitter(Qt.Orientation.Vertical)

        self.center_tabs = QTabWidget()
        self.center_tabs.setObjectName("CenterTabs")
        self.center_tabs.setTabsClosable(True)
        self.center_tabs.setMovable(True)
        self.center_tabs.tabCloseRequested.connect(self._close_center_tab)
        self.center_tabs.currentChanged.connect(self._on_center_tab_changed)

        self.command_window = CommandWindow()
        self.command_window.setObjectName("CommandWindowPanel")
        self.command_window.setMinimumHeight(80)
        self.center_tabs.setMinimumSize(0, 120)
        self.center_splitter.addWidget(self.center_tabs)
        self.center_splitter.addWidget(self.command_window)
        self.center_splitter.setStretchFactor(0, 3)
        self.center_splitter.setStretchFactor(1, 2)
        self.center_splitter.setSizes([420, 210])
        root_lay.addWidget(self.center_splitter, 1)

        self.setCentralWidget(root)

        # 4. Dock Panels: Current Folder (Left), Workspace & Command History (Right)
        self.current_folder = CurrentFolderPanel(self._current_dir)
        self.dock_folder = QDockWidget("Current Folder", self)
        self.dock_folder.setObjectName("DockCurrentFolder")
        self.dock_folder.setWidget(self.current_folder)
        self.dock_folder.setMinimumWidth(160)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.dock_folder)

        self.workspace_panel = WorkspacePanel()
        self.dock_workspace = QDockWidget("Workspace", self)
        self.dock_workspace.setObjectName("DockWorkspace")
        self.dock_workspace.setWidget(self.workspace_panel)
        self.dock_workspace.setMinimumWidth(180)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock_workspace)

        self.history_panel = CommandHistoryPanel(self.profile.history_file)
        self.command_window.set_history(self.history_panel.commands())
        self.dock_history = QDockWidget("Command History", self)
        self.dock_history.setObjectName("DockCommandHistory")
        self.dock_history.setWidget(self.history_panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock_history)
        self.splitDockWidget(self.dock_workspace, self.dock_history, Qt.Orientation.Vertical)

        # 5. Clean MATLAB Status Bar (detailed engine info in tooltips, not noisy chrome)
        sb = QStatusBar()
        self.status_state = QLabel("Ready")
        self.status_octave = QLabel(f"R2025a")
        self.status_octave.setToolTip(f"GNU Octave {self.install.version_str} (Isolated Profile: {self.profile.root})")
        self.status_sim = QLabel("Simulink" if find_octalink_dir() else "Simulink (Unavailable)")
        self.status_sim.setToolTip("Simulink Engine powered by unmodified OctaLink")
        octc_inst = discover_octc()
        self.status_octc = QLabel("Coder" if octc_inst else "Coder (Install)")
        self.status_octc.setToolTip(
            f"Native AOT Compiler & C11 Coder powered by octc {octc_inst.version}"
            if octc_inst
            else "Click Apps → Application Compiler to install octc"
        )
        sb.addWidget(self.status_state, 1)
        sb.addPermanentWidget(self.status_octc)
        sb.addPermanentWidget(QLabel(" · "))
        sb.addPermanentWidget(self.status_sim)
        sb.addPermanentWidget(QLabel(" · "))
        sb.addPermanentWidget(self.status_octave)
        self.setStatusBar(sb)

        # Starter editor tab
        self.new_script(
            title="untitled.m",
            content=(
                "%% Damped Harmonic Response\n"
                "% Press F5 to Run, or Ctrl+Enter to Run Section.\n\n"
                "t = linspace(0, 4*pi, 300);\n"
                "y = exp(-0.18*t) .* sin(2*t);\n"
                "figure('Name', 'Damped Sine');\n"
                "plot(t, y, 'LineWidth', 1.8); grid on;\n"
                "yline(0, '--');\n"
                "title('Damped Harmonic Response'); xlabel('Time (s)'); ylabel('Amplitude');\n\n"
                "%% Simulink Command-Line Simulation\n"
                "% out = sim('mwe_dc_motor', 'StopTime', '3');\n"
                "% figure('Name', 'DC Motor'); plot(out.tout, out.yout); grid on;\n"
            ),
        )

    def _build_top_right_strip(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("TopHeaderStrip")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(6, 2, 8, 2)
        lay.setSpacing(4)

        for oid, aname, tip, icon_name, fn in (
            ("QuickAccess_Save", "Quick Save", "Save (Ctrl+S)", "save", self.save_current_tab),
            ("QuickAccess_Run", "Quick Run", "Run (F5)", "run", self.run_active_editor),
            ("QuickAccess_Simulink", "Quick Simulink", "Open Simulink Start Page", "simulink", self.open_simulink_start_page),
            ("QuickAccess_Theme", "Toggle Theme", "Switch Light / Dark Theme", "theme", self.toggle_theme),
        ):
            btn = QToolButton()
            btn.setObjectName(oid)
            btn.setAccessibleName(aname)
            btn.setIcon(make_icon(icon_name, 15))
            btn.setToolTip(tip)
            btn.clicked.connect(fn)
            lay.addWidget(btn)

        self.search_box = QLineEdit()
        self.search_box.setObjectName("DocSearch")
        self.search_box.setPlaceholderText("Search Documentation, Commands & Models  (Ctrl+Shift+P)")
        self.search_box.setMinimumWidth(140)
        self.search_box.setMaximumWidth(250)
        self.search_box.returnPressed.connect(self.open_command_finder)
        lay.addWidget(self.search_box)
        return bar

    def _ribbon_section(self, title: str, content_widget: QWidget) -> QFrame:
        sec = QFrame()
        sec.setProperty("class", "RibbonSection")
        lay = QVBoxLayout(sec)
        lay.setContentsMargins(6, 2, 6, 2)
        lay.setSpacing(1)
        lay.addWidget(content_widget, 1)
        lbl = QLabel(title)
        lbl.setProperty("class", "RibbonSectionTitle")
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(lbl)
        return sec

    def _large_btn(self, text: str, icon: str, slot, tooltip: str = "") -> QToolButton:
        b = QToolButton()
        self._assign_btn_id(b, text)
        b.setProperty("class", "RibbonLarge")
        b.setText(text)
        b.setIcon(make_icon(icon, 24))
        b.setIconSize(QSize(24, 24))
        b.setMinimumHeight(62)
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        b.setToolTip(tooltip or text.replace("\n", " "))
        b.clicked.connect(slot)
        return b

    def _small_btn(self, text: str, icon: str, slot, tooltip: str = "") -> QToolButton:
        b = QToolButton()
        self._assign_btn_id(b, text)
        b.setProperty("class", "RibbonSmall")
        b.setText(text)
        b.setIcon(make_icon(icon, 15))
        b.setIconSize(QSize(15, 15))
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        b.setToolTip(tooltip or text)
        b.clicked.connect(slot)
        return b

    def _hbox(self, widgets: list[QWidget]) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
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

        lay.addWidget(self._ribbon_section("FILE", self._hbox([
            self._large_btn("New\nScript", "new_script", lambda: self.new_script(), "New Script (Ctrl+N)"),
            self._large_btn("New Live\nScript", "live_script", lambda: self.new_live_script(), "New Live Script (.omlx)"),
            self._large_btn("Open", "open", self.open_file_dialog, "Open File (Ctrl+O)"),
            self._vbox([
                self._small_btn("Save", "save", self.save_current_tab),
                self._small_btn("Save As...", "save", self.save_current_tab_as),
                self._small_btn("Find Files", "search", self.open_command_finder),
            ]),
        ])))

        lay.addWidget(self._ribbon_section("VARIABLE", self._hbox([
            self._large_btn("Import\nData", "import", self.import_data_dialog, "Import .mat or .csv data"),
            self._large_btn("Save\nWorkspace", "save", self.save_workspace_dialog, "Save Workspace to .mat"),
            self._vbox([
                self._small_btn("New Variable", "new_script", self.create_new_variable),
                self._small_btn("Clear Workspace", "clear", lambda: self.run_command("clear;")),
                self._small_btn("Clear Commands", "clear", lambda: self.command_window.clear_console()),
            ]),
        ])))

        lay.addWidget(self._ribbon_section("SIMULINK", self._hbox([
            self._large_btn("Simulink", "simulink", self.open_simulink_start_page, "Open Simulink Start Page (powered by OctaLink)"),
            self._vbox([
                self._small_btn("Blank Model", "simulink", self.new_simulink_model),
                self._small_btn("DC Motor Example", "simulink", lambda: self.open_simulink_model("mwe_dc_motor")),
                self._small_btn("Aircraft LQR Example", "simulink", lambda: self.open_simulink_model("mwe_aircraft_pitch_lqr")),
            ]),
        ])))

        lay.addWidget(self._ribbon_section("ENVIRONMENT", self._hbox([
            self._large_btn("Layout", "layout", self._show_layout_menu, "Switch desktop layout"),
            self._large_btn("Preferences", "prefs", self.open_preferences, "Desktop theme, font & Simulink preferences"),
            self._vbox([
                self._small_btn("Set Path", "path", self.open_set_path),
                self._small_btn("Add-Ons", "toolbox", self.open_toolbox_manager, "Manage Toolboxes (GNU Octave Forge)"),
                self._small_btn("Restart Engine", "sync", self._restart_kernel),
            ]),
        ])))

        lay.addWidget(self._ribbon_section("RESOURCES", self._hbox([
            self._large_btn("Help", "help", lambda: self.open_doc_browser(""), "Open Documentation Browser (doc)"),
        ])))
        lay.addStretch()
        return tab

    def _build_plots_tab(self) -> QWidget:
        tab = QWidget()
        lay = QHBoxLayout(tab)
        lay.setContentsMargins(4, 2, 4, 2)
        lay.setSpacing(4)

        info = QLabel("Select variables\nin Workspace")
        info.setStyleSheet("color: #616E7C; font-size: 11px; padding: 0 8px;")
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
            ("FFT", "signal", 1, "figure; __octalab_y__=abs(fft({v0}(:))); plot(__octalab_y__(1:ceil(end/2))); grid on; title('FFT: {v0}'); clear __octalab_y__;"),
        ]
        btns: list[QWidget] = []
        for label, icon, min_vars, tmpl in gallery_specs:
            b = self._large_btn(label, icon, lambda _c=False, t=tmpl, mv=min_vars: self._run_plot_template(t, mv))
            b.setEnabled(False)
            self._plot_buttons.append((b, min_vars, tmpl))
            btns.append(b)
        lay.addWidget(self._ribbon_section("PLOTS", self._hbox(btns)))
        lay.addStretch()
        return tab

    def _build_apps_tab(self) -> QWidget:
        tab = QWidget()
        lay = QHBoxLayout(tab)
        lay.setContentsMargins(4, 2, 4, 2)
        lay.setSpacing(4)

        lay.addWidget(self._ribbon_section("MODEL-BASED DESIGN", self._hbox([
            self._large_btn("Simulink", "simulink", self.open_simulink_start_page, "Simulink block diagram environment (OctaLink)"),
            self._large_btn("JModelica", "modelica", self.open_jmodelica_dialog, "Modelica compiler: version and installation"),
            self._large_btn("LibreSolvE", "libresolve", self.open_libresolve_dialog, "LibreSolvE (EES) equation & thermodynamics CLI: version and installation"),
            self._large_btn("Control System\nDesigner", "bode", self.open_control_designer, "Bode, Nyquist, Step, Pole-Zero & PID"),
        ])))

        lay.addWidget(self._ribbon_section("SIGNAL & CURVE FITTING", self._hbox([
            self._large_btn("Signal\nAnalyzer", "signal", self.open_signal_analyzer, "Spectrum & Digital Filter Designer"),
            self._large_btn("Curve\nFitter", "curve", self.open_curve_fitter, "Polynomial Regression & Residuals"),
        ])))

        lay.addWidget(self._ribbon_section("APPLICATION DEPLOYMENT & CODE GENERATION", self._hbox([
            self._large_btn("Application\nCompiler", "compiler", lambda: self.open_octc_compiler(mode="build"), "Compile standalone native executable (mcc / octc)"),
            self._large_btn("MATLAB\nCoder", "compiler", lambda: self.open_octc_compiler(mode="emit-c"), "Generate standalone C11 code (codegen / octc)"),
        ])))

        lay.addWidget(self._ribbon_section("ADD-ONS & ANALYSIS", self._hbox([
            self._large_btn("MATLAB\nProfiler", "run", self.run_and_time_active_editor, "Run and Time active script with live Profiler"),
            self._large_btn("Add-On\nExplorer", "toolbox", self.open_toolbox_manager, "Manage Toolboxes (Octave Forge packages)"),
            self._large_btn("Symbolic\nMath", "live_script", self._run_symbolic_demo, "Symbolic Calculus & Laplace Transforms"),
        ])))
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
                self._small_btn("Comment", "new_script", lambda: self._editor_comment(False), "Comment selection (Ctrl+R)"),
                self._small_btn("Uncomment", "new_script", lambda: self._editor_comment(True), "Uncomment selection (Ctrl+T)"),
                self._small_btn("Find...", "search", self._editor_find, "Find in active script (Ctrl+F)"),
            ]),
            self._vbox([
                self._small_btn("Export Live → .m", "save", self.export_live_to_m),
                self._small_btn("Export Live → HTML", "save", self.export_live_to_html),
            ]),
        ])))

        lay.addWidget(self._ribbon_section("RUN", self._hbox([
            self._large_btn("Run", "run", self.run_active_editor, "Run active script (F5)"),
            self._large_btn("Run\nSection", "run_section", self.run_active_section, "Run current %% section (Ctrl+Enter)"),
            self._large_btn("Run and\nTime", "bode", self.run_and_time_active_editor, "Profile active script in MATLAB Profiler"),
            self._large_btn("Stop", "stop", self.interrupt_octave, "Interrupt execution (Ctrl+C)"),
        ])))

        lay.addWidget(self._ribbon_section("BREAKPOINTS", self._hbox([
            self._vbox([
                self._small_btn("Set / Clear", "stop", self._toggle_editor_breakpoint),
                self._small_btn("Clear All", "clear", self._clear_editor_breakpoints),
            ]),
        ])))

        lay.addWidget(self._ribbon_section("MODELICA", self._hbox([
            self._large_btn("New\nModel", "modelica", self.new_modelica_model, "New Modelica model (.mo)"),
            self._vbox([
                self._small_btn("Simulate Model", "run", lambda: self.run_modelica(action="simulate"), "Compile and simulate the open Modelica model (F5)"),
                self._small_btn("Compile to FMU", "compiler", lambda: self.run_modelica(action="compile"), "Compile the open Modelica model to an FMU"),
                self._small_btn("Add to Simulink", "simulink", lambda: self.run_modelica(action="insert"), "Use the open Modelica model as a block"),
            ]),
        ])))

        lay.addWidget(self._ribbon_section("DEPLOY", self._hbox([
            self._large_btn("Compile\nApp", "compiler", lambda: self.open_octc_compiler(mode="build"), "Compile active script to native executable (mcc / octc)"),
            self._large_btn("Generate\nC Code", "compiler", lambda: self.open_octc_compiler(mode="emit-c"), "Generate standalone C11 (codegen / octc)"),
        ])))
        lay.addStretch()
        return tab

    def _build_simulink_tab(self) -> QWidget:
        tab = QWidget()
        lay = QHBoxLayout(tab)
        lay.setContentsMargins(4, 2, 4, 2)
        lay.setSpacing(4)

        lay.addWidget(self._ribbon_section("MODEL", self._hbox([
            self._large_btn("Start\nPage", "simulink", self.open_simulink_start_page, "Simulink Start Page & templates"),
            self._large_btn("Blank\nModel", "new_script", self.new_simulink_model, "Create new blank Simulink model"),
            self._large_btn("Run", "run", self._run_simulink_model, "Simulate active Simulink model"),
            self._large_btn("Undock /\nDock", "layout", self._toggle_simulink_undock, "Float Simulink in its own window"),
        ])))

        lay.addWidget(self._ribbon_section("WORKSPACE", self._hbox([
            self._large_btn("Sync to\nModel WS", "sync", self._push_all_ws_to_simulink, "Push Base Workspace variables into Model Workspace"),
            self._large_btn("Pull Output\n(out)", "import", self._pull_simulink_to_octave, "Copy Scope output to Base Workspace variable `out`"),
        ])))

        lay.addWidget(self._ribbon_section("TEMPLATES", self._hbox([
            self._vbox([
                self._small_btn("DC Motor Control", "simulink", lambda: self.open_simulink_model("mwe_dc_motor")),
                self._small_btn("Cruise Control PI", "simulink", lambda: self.open_simulink_model("mwe_cruise_pi")),
                self._small_btn("Van der Pol", "simulink", lambda: self.open_simulink_model("mwe_van_der_pol")),
            ]),
            self._vbox([
                self._small_btn("Modelica DC Motor", "modelica", lambda: self.open_simulink_model("modelica_dc_motor")),
                self._small_btn("Modelica Ball", "modelica", lambda: self.open_simulink_model("modelica_bouncing_ball")),
                self._small_btn("LibreSolvE Turbine", "libresolve", lambda: self.open_simulink_model("libresolve_steam_turbine")),
            ]),
            self._vbox([
                self._small_btn("Inverted Pendulum", "simulink", lambda: self.open_simulink_model("mwe_inverted_pendulum")),
                self._small_btn("Aircraft Pitch LQR", "simulink", lambda: self.open_simulink_model("mwe_aircraft_pitch_lqr")),
                self._small_btn("House Heating", "simulink", lambda: self.open_simulink_model("mwe_house_heating")),
            ]),
        ])))
        lay.addStretch()
        return tab

    def _build_address_bar(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("AddressBar")
        lay = QHBoxLayout(frame)
        lay.setContentsMargins(6, 2, 6, 2)
        lay.setSpacing(3)

        for txt, tip, fn in (
            ("←", "Back", self._cd_back),
            ("→", "Forward", self._cd_forward),
            ("↑", "Up One Level", self._cd_up),
            ("Browse...", "Browse for Folder", self._browse_folder),
        ):
            b = QToolButton()
            b.setText(txt)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            lay.addWidget(b)

        # Clickable MATLAB Breadcrumb container + toggleable text input
        self._breadcrumb_host = QWidget()
        self._breadcrumb_lay = QHBoxLayout(self._breadcrumb_host)
        self._breadcrumb_lay.setContentsMargins(4, 0, 4, 0)
        self._breadcrumb_lay.setSpacing(1)
        lay.addWidget(self._breadcrumb_host, 1)

        self.path_edit = QLineEdit(str(self._current_dir))
        self.path_edit.hide()
        self.path_edit.returnPressed.connect(self._commit_path_edit)
        lay.addWidget(self.path_edit, 1)

        b_edit = QToolButton()
        b_edit.setText("✎")
        b_edit.setToolTip("Edit folder path text")
        b_edit.clicked.connect(self._toggle_path_edit)
        lay.addWidget(b_edit)

        self._rebuild_breadcrumbs()
        return frame

    def _rebuild_breadcrumbs(self) -> None:
        while self._breadcrumb_lay.count():
            it = self._breadcrumb_lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        parts = self._current_dir.parts
        acc = Path(parts[0]) if parts else self._current_dir
        for i, part in enumerate(parts):
            if i > 0:
                acc = acc / part
                sep = QLabel("▸")
                sep.setStyleSheet("color: #7B8794; font-size: 10px; padding: 0 1px;")
                self._breadcrumb_lay.addWidget(sep)
            target = acc
            chip = QToolButton()
            chip.setProperty("class", "BreadcrumbChip")
            chip.setText(part.rstrip("\\/"))
            chip.clicked.connect(lambda _c=False, p=target: self.change_directory(p))
            self._breadcrumb_lay.addWidget(chip)
        self._breadcrumb_lay.addStretch()

    def _toggle_path_edit(self) -> None:
        if self.path_edit.isVisible():
            self.path_edit.hide()
            self._breadcrumb_host.show()
        else:
            self.path_edit.setText(str(self._current_dir))
            self._breadcrumb_host.hide()
            self.path_edit.show()
            self.path_edit.setFocus()
            self.path_edit.selectAll()

    def _commit_path_edit(self) -> None:
        p = Path(self.path_edit.text().strip())
        self.path_edit.hide()
        self._breadcrumb_host.show()
        if p.is_dir():
            self.change_directory(p)

    # ------------------------------------------------------------------
    # Signal Wiring & Shortcuts
    # ------------------------------------------------------------------
    def _wire_signals(self) -> None:
        self.bridge.ready.connect(self._on_kernel_ready)
        self.bridge.startup_failed.connect(self._on_kernel_failed)
        self.bridge.busy_changed.connect(self._on_busy_changed)
        self.bridge.output_received.connect(self.command_window.append_output)
        self.bridge.command_finished.connect(lambda _res: self.command_window.finish_command())
        self.bridge.workspace_updated.connect(self._on_workspace_updated)
        self.bridge.cwd_changed.connect(self._on_cwd_synced)
        self.bridge.figures_updated.connect(self._on_figures_updated)
        self.bridge.ui_event.connect(self._on_ui_event)
        self.bridge.variable_ready.connect(self._on_variable_ready)
        self.bridge.packages_ready.connect(self._on_packages_ready)
        self.bridge.completions_ready.connect(self.command_window.apply_completions)

        self.command_window.command_submitted.connect(lambda c: self.run_command(c, echo=False))
        self.command_window.completion_requested.connect(self.bridge.complete_async)
        self.command_window.interrupt_requested.connect(self.interrupt_octave)
        self.command_window.error_link_clicked.connect(self._jump_to_error)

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
        self.current_folder.modelica_requested.connect(lambda p, action: self.run_modelica(p, action))
        self.current_folder.libresolve_requested.connect(lambda p, action: self.run_libresolve(p, action))

        self.history_panel.command_activated.connect(self.run_command)
        self.history_panel.create_script_requested.connect(lambda code: self.new_script("from_history.m", code))

    def _register_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+N"), self, activated=lambda: self.new_script())
        QShortcut(QKeySequence("Ctrl+O"), self, activated=self.open_file_dialog)
        QShortcut(QKeySequence("Ctrl+S"), self, activated=self.save_current_tab)
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self._editor_find)
        QShortcut(QKeySequence("Ctrl+Shift+P"), self, activated=self.open_command_finder)
        QShortcut(QKeySequence("F5"), self, activated=self.run_active_editor)

    # ------------------------------------------------------------------
    # Kernel Callbacks & Execution
    # ------------------------------------------------------------------
    def _on_kernel_ready(self, _ver: str) -> None:
        self.status_state.setText("Ready")
        self.bridge.list_packages_async()

    def _on_kernel_failed(self, msg: str) -> None:
        self.status_state.setText("Engine Error")
        self.command_window.append_output(f"Engine startup error: {msg}\n", True)
        self.command_window.finish_command()

    def _on_busy_changed(self, busy: bool) -> None:
        self.status_state.setText("Busy" if busy else "Ready")

    def run_command(self, code: str, *, record_history: bool = True, echo: bool = True) -> None:
        code = code.strip()
        if not code:
            return
        if record_history and "\n" not in code:
            self.history_panel.record(code)
        if echo:
            self.command_window.append_command(code)
        # Without a place in the history it is a command of OctaLab itself, such as pulling
        # the results of a diagram into the workspace.
        self.bridge.execute_async(code, background=not record_history)

    def interrupt_octave(self) -> None:
        self.bridge.interrupt()
        self.command_window.append_output("^C  Operation terminated by user.\n", True)
        self.command_window.finish_command()

    def _restart_kernel(self) -> None:
        self.command_window.append_banner("Restarting engine...\n")
        self.bridge.restart_async()

    def _jump_to_error(self, name: str, line: int) -> None:
        cand = Path(name)
        if not cand.is_file():
            cand = self._current_dir / (name if name.endswith(".m") else f"{name}.m")
        if cand.is_file():
            self.open_file(cand)
            ed = self._current_editor()
            if ed:
                ed.goto_line(line)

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
            self._rebuild_breadcrumbs()
            self.current_folder.set_directory(self._current_dir)

    def change_directory(self, path: Path, *, record_nav: bool = True) -> None:
        if path.is_dir():
            resolved = path.resolve()
            if record_nav and (not self._folder_history or self._folder_history[self._folder_hist_idx] != resolved):
                self._folder_history = self._folder_history[: self._folder_hist_idx + 1]
                self._folder_history.append(resolved)
                self._folder_hist_idx = len(self._folder_history) - 1
            self._current_dir = resolved
            self.path_edit.setText(str(resolved))
            self._rebuild_breadcrumbs()
            self.current_folder.set_directory(resolved)
            p_oct = str(resolved).replace("\\", "/").replace("'", "''")
            self.bridge.execute_async(f"cd('{p_oct}');")

    def _cd_back(self) -> None:
        if self._folder_hist_idx > 0:
            self._folder_hist_idx -= 1
            self.change_directory(self._folder_history[self._folder_hist_idx], record_nav=False)

    def _cd_forward(self) -> None:
        if self._folder_hist_idx + 1 < len(self._folder_history):
            self._folder_hist_idx += 1
            self.change_directory(self._folder_history[self._folder_hist_idx], record_nav=False)

    def _cd_up(self) -> None:
        self.change_directory(self._current_dir.parent)

    def _browse_folder(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Select Current Folder", str(self._current_dir))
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
                # Every command captures all open figures. One comes to the front when the user's
                # own command changed it, not when OctaLab itself ran something.
                before = existing._orig_pix.toImage()
                existing.update_figure(title, png, fig_meta=fig)
                if not fig.get("background") and existing._orig_pix.toImage() != before:
                    self.center_tabs.setCurrentWidget(existing)
            else:
                viewer = FigureViewerWidget(h, title, png, fig_meta=fig)
                viewer.export_requested.connect(self._export_figure)
                viewer.command_requested.connect(lambda c: self.run_command(c, record_history=False, echo=False))
                self._figure_tabs[h] = viewer
                idx = self.center_tabs.addTab(viewer, f"Figure {h}")
                self.center_tabs.setCurrentIndex(idx)

    def _export_figure(self, handle: int, filename: str) -> None:
        f_oct = filename.replace("\\", "/").replace("'", "''")
        self.run_command(f"exportgraphics({handle}, '{f_oct}');", record_history=False, echo=False)

    def _on_ui_event(self, kind: str, payload: dict[str, Any]) -> None:
        if kind == "clc":
            self.command_window.clear_console()
        elif kind == "simulink":
            model = payload.get("model")
            if model:
                self.open_simulink_model(str(model))
            else:
                self.open_simulink_start_page()
        elif kind == "open_system":
            model = payload.get("model")
            if model:
                self.open_simulink_model(str(model))
            else:
                self.open_simulink_start_page()
        elif kind == "openvar":
            name = payload.get("name")
            if name:
                self.open_variable_editor(str(name))
        elif kind == "compiler":
            self.open_octc_compiler(mode=str(payload.get("mode", "build")))
        elif kind == "open_doc":
            self.open_doc_browser(str(payload.get("topic", "")))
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
        ext = Path(file_path or title).suffix.lower()
        editor_cls = ModelicaCodeEditor if ext == ".mo" else (EesCodeEditor if ext in (".lse", ".ees", ".eez") else MatlabCodeEditor)
        ed = editor_cls(file_path=file_path, dark=self._dark)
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

    # ---- Modelica
    def new_modelica_model(self) -> ModelicaCodeEditor:
        """A model with one state, one input and one output to start from."""
        modelica_bridge.octalink_support()  # puts OctaLink on the path
        from modelica_dialog import TEMPLATE

        return self.new_script("Model.mo", TEMPLATE.format(name="Model"))

    def open_jmodelica_dialog(self) -> None:
        dlg = JModelicaDialog(self)
        dlg.installed.connect(lambda: self.status_state.setText("JModelica installed"))
        dlg.show()

    # ---- LibreSolvE (EES)
    def new_ees_model(self) -> EesCodeEditor:
        template = (
            "{ LibreSolvE / EES Model }\n"
            "$UnitSystem SI C kPa kJ mass\n\n"
            "T_1 = 500 [C]\n"
            "P_1 = 8000 [kPa]\n"
            "h_1 = Enthalpy(Water, T=T_1, P=P_1)\n"
            "s_1 = Entropy(Water, T=T_1, P=P_1)\n"
        )
        return self.new_script("model.lse", template)  # type: ignore[return-value]

    def open_libresolve_dialog(self) -> None:
        dlg = LibreSolvEDialog(self)
        dlg.installed.connect(lambda: self.status_state.setText("LibreSolvE installed"))
        dlg.show()

    def run_libresolve(self, path: Path | None = None, action: str = "solve") -> None:
        """Solve a LibreSolvE / EES file via solveees(), or add it as an OctaLink block."""
        if path is None:
            ed = self._current_editor()
            if not isinstance(ed, EesCodeEditor):
                QMessageBox.information(self, "LibreSolvE", "Open an EES / LibreSolvE file (.lse, .ees, or .eez) first.")
                return
        else:
            ed = next((w for w in map(self.center_tabs.widget, range(self.center_tabs.count()))
                       if isinstance(w, EesCodeEditor) and w.file_path == path.resolve()), None)
        if ed is not None:
            if ed.file_path is None or ed.document().isModified():
                self.center_tabs.setCurrentWidget(ed)
                self.save_current_tab()
            if ed.file_path is None or ed.document().isModified():
                return
            path = ed.file_path
        path = path.resolve()
        if not libresolve_bridge.status()["installed"]:
            self.open_libresolve_dialog()
            return
        if action == "insert":
            panel = self._ensure_simulink_panel()
            self.center_tabs.setCurrentWidget(panel)
            self.toolstrip.setCurrentIndex(4)
            panel.add_libresolve_block(path)
            return
        arg = "'" + (path.name if path.parent == self._current_dir else path.as_posix()).replace("'", "''") + "'"
        self.run_command(f"ees_out = solveees({arg}); disp(ees_out.values);")

    def run_modelica(self, path: Path | None = None, action: str = "simulate") -> None:
        """Simulate or compile a Modelica file or FMU, or put it in the diagram. Default: the open editor tab."""
        if path is None:
            ed = self._current_editor()
            if not isinstance(ed, ModelicaCodeEditor):
                QMessageBox.information(self, "Modelica", "Open a Modelica file (.mo) first, or create one with New Model.")
                return
        else:
            ed = next((w for w in map(self.center_tabs.widget, range(self.center_tabs.count()))
                       if isinstance(w, ModelicaCodeEditor) and w.file_path == path.resolve()), None)
        if ed is not None:
            # The compiler reads the file, so what the editor shows is saved first.
            if ed.file_path is None or ed.document().isModified():
                self.center_tabs.setCurrentWidget(ed)
                self.save_current_tab()
            if ed.file_path is None or ed.document().isModified():
                return
            path = ed.file_path
        path = path.resolve()
        model_class = ""
        if path.suffix.lower() == ".mo":
            classes = modelica_bridge.octalink_support().classes_in(path.read_text(encoding="utf-8-sig", errors="replace"))
            if not classes:
                QMessageBox.information(self, "Modelica", f"{path.name} defines no model.")
                return
            model_class = classes[-1]
            if len(classes) > 1:
                model_class, ok = QInputDialog.getItem(self, "Modelica Class", "Class to use:", classes, len(classes) - 1, False)
                if not ok:
                    return
            if not modelica_bridge.status()["installed"]:
                self.open_jmodelica_dialog()
                return
        if action == "insert":
            panel = self._ensure_simulink_panel()
            self.center_tabs.setCurrentWidget(panel)
            self.toolstrip.setCurrentIndex(4)
            panel.add_modelica_block(path, model_class)
            return

        def quoted(text: str) -> str:
            return "'" + text.replace("'", "''") + "'"

        args = quoted(path.name if path.parent == self._current_dir else path.as_posix())
        if model_class:
            args += ", " + quoted(model_class)
        if action == "compile":
            self.run_command(f"compilemodelica({args})")
            return
        name = quoted(model_class or path.stem)
        self.run_command(f"out = simmodelica({args}); figure('Name', {name}); plot(out.tout, out.yout); grid on; "
                         f"legend(out.names, 'interpreter', 'none'); xlabel('Time (s)'); title({name}, 'interpreter', 'none');")

    def _run_live_cell(self, code: str, cell_widget) -> None:
        if not code.strip():
            return

        def done(res: ExecutionResult) -> None:
            txt = (res.output or "") + (("\n" + res.error) if res.error else "")
            cell_widget.set_result(txt, not res.ok, res.figures)

        self.bridge.execute_async(code, callback=done)

    def _run_code_from_editor(self, code: str) -> None:
        cur = self.center_tabs.currentWidget()
        if isinstance(cur, EesCodeEditor):
            self.run_libresolve()
            return
        if isinstance(cur, ModelicaCodeEditor):
            self.run_modelica()
            return
        if code.strip():
            w = self.center_tabs.currentWidget()
            label = w.file_path.stem if isinstance(w, MatlabCodeEditor) and w.file_path else "untitled"
            self.command_window.append_command(label)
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

    def _editor_find(self) -> None:
        ed = self._current_editor()
        if not ed:
            return
        needle, ok = QInputDialog.getText(self, "Find in Script", "Find:")
        if ok and needle:
            if not ed.find(needle):
                ed.moveCursor(ed.textCursor().MoveOperation.Start)
                ed.find(needle)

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
            "Open",
            str(self._current_dir),
            "All Supported (*.m *.omlx *.mo *.fmu *.lse *.ees *.eez *.json *.slx *.mat *.csv);;Scripts (*.m);;Live Scripts (*.omlx);;LibreSolvE / EES (*.lse *.ees *.eez);;Modelica (*.mo *.fmu);;Simulink Models (*.json *.slx);;MAT-Files (*.mat)",
        )
        if fname:
            self.open_file(Path(fname))

    def open_file(self, path: Path) -> None:
        path = path.resolve()
        ext = path.suffix.lower()
        if ext in (".json", ".slx"):
            self.open_simulink_model(str(path))
            return
        if ext == ".csv":
            dlg = ImportDataDialog(path, self)
            dlg.run_code_requested.connect(self.run_command)
            dlg.exec()
            return
        if ext == ".mat":
            p_oct = str(path).replace("\\", "/").replace("'", "''")
            self.run_command(f"load('{p_oct}');")
            return
        if ext == ".omlx":
            self.new_live_script(path.name, file_path=path)
            return
        if ext == ".fmu":
            self.run_modelica(path, "compile")  # shows its inputs, outputs and parameters
            return
        try:
            if ext in (".ees", ".eez") and libresolve_bridge.is_binary_ees_file(path):
                text = libresolve_bridge.extract_ees_text(path)
            else:
                text = path.read_text(encoding="utf-8", errors="replace")
        except (OSError, RuntimeError) as exc:
            QMessageBox.warning(self, "Open Error", str(exc))
            return
        self.new_script(path.name, text, file_path=path)

    def _run_script_path(self, path: Path) -> None:
        p_oct = str(path.resolve()).replace("\\", "/").replace("'", "''")
        self.run_command(f"run('{p_oct}');")

    def save_current_tab(self) -> None:
        w = self.center_tabs.currentWidget()
        if isinstance(w, MatlabCodeEditor):
            if w.file_path is None:
                self.save_current_tab_as()
                return
            ext = w.file_path.suffix.lower()
            if isinstance(w, EesCodeEditor) and (ext == ".eez" or (ext == ".ees" and libresolve_bridge.is_binary_ees_file(w.file_path))):
                libresolve_bridge.patch_ees_file(w.file_path, w.toPlainText())
            else:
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
            if isinstance(w, EesCodeEditor):
                fname, _ = QFileDialog.getSaveFileName(
                    self, "Save As", str(self._current_dir / "model.lse"), "LibreSolvE / EES (*.lse *.ees *.eez)")
            elif isinstance(w, ModelicaCodeEditor):
                name = re.search(r"\b(?:model|block|package|class)\s+([A-Za-z_]\w*)", w.toPlainText())
                fname, _ = QFileDialog.getSaveFileName(
                    self, "Save As", str(self._current_dir / f"{name.group(1) if name else 'Model'}.mo"), "Modelica (*.mo)")
            else:
                fname, _ = QFileDialog.getSaveFileName(self, "Save As", str(self._current_dir / "untitled.m"), "Script (*.m)")
            if fname:
                w.file_path = Path(fname)
                self.save_current_tab()
        elif isinstance(w, LiveScriptEditor):
            fname, _ = QFileDialog.getSaveFileName(self, "Save Live Script As", str(self._current_dir / "untitled.omlx"), "Live Script (*.omlx)")
            if fname:
                w.file_path = Path(fname)
                self.save_current_tab()

    def export_live_to_m(self) -> None:
        w = self.center_tabs.currentWidget()
        if not isinstance(w, LiveScriptEditor):
            QMessageBox.information(self, "Live Script Export", "Select a Live Script (.omlx) tab first.")
            return
        self.new_script("exported_live.m", w.export_to_m())

    def export_live_to_html(self) -> None:
        w = self.center_tabs.currentWidget()
        if not isinstance(w, LiveScriptEditor):
            QMessageBox.information(self, "Live Script Export", "Select a Live Script (.omlx) tab first.")
            return
        fname, _ = QFileDialog.getSaveFileName(self, "Export HTML", str(self._current_dir / "report.html"), "HTML (*.html)")
        if fname:
            Path(fname).write_text(w.export_to_html(), encoding="utf-8")

    def open_variable_editor(self, varname: str) -> None:
        self.bridge.fetch_variable_async(varname)

    def _on_variable_ready(self, name: str, data: dict[str, Any]) -> None:
        if not data.get("ok"):
            self.command_window.append_output(f"Variable Editor: {data.get('error', 'cannot inspect')}\n", True)
            self.command_window.finish_command()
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
            idx = self.center_tabs.addTab(ve, name)
            self.center_tabs.setCurrentIndex(idx)

    def _on_variable_cell_edited(self, varname: str, row1: int, col1: int, expr: str) -> None:
        self.run_command(f"{varname}({row1}, {col1}) = {expr};", record_history=False, echo=False)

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
    # Simulink Start Page & Seamless Embedded Editor
    # ------------------------------------------------------------------
    def _ensure_simulink_panel(self) -> SimulinkPanel:
        if self._simulink_panel is None:
            self._simulink_panel = SimulinkPanel(octave_executable=str(self.install.cli_exe))
            self._simulink_panel._auto_sync_out = bool(self.settings.get("simulink_auto_sync", True))
            self._simulink_panel.octave_command_requested.connect(lambda c: self.run_command(c, record_history=False, echo=False))
            self._simulink_panel.status_message.connect(self.status_state.setText)
            self._simulink_panel.set_dark_theme(self._dark)
        if self.center_tabs.indexOf(self._simulink_panel) < 0:
            self.center_tabs.addTab(self._simulink_panel, "Simulink")
        return self._simulink_panel

    def open_simulink_start_page(self) -> None:
        panel = self._ensure_simulink_panel()
        panel.show_start_page()
        self.center_tabs.setCurrentWidget(panel)
        self.toolstrip.setCurrentIndex(4)

    def open_simulink_tab(self) -> None:
        panel = self._ensure_simulink_panel()
        panel.show_editor()
        self.center_tabs.setCurrentWidget(panel)
        self.toolstrip.setCurrentIndex(4)

    def new_simulink_model(self) -> None:
        panel = self._ensure_simulink_panel()
        panel.new_blank_model()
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
        panel.pull_results_to_octave(silent=False)

    # ------------------------------------------------------------------
    # Plots, Apps, Set Path, Preferences & Command Finder
    # ------------------------------------------------------------------
    def _run_plot_template(self, template: str, min_vars: int) -> None:
        sel = self._selected_vars
        if len(sel) < min_vars:
            return
        names = [v["name"] for v in sel[:2]]
        args = ", ".join(names)
        cmd = template.format(args=args, title=args, v0=names[0])
        self.run_command(cmd)

    def import_data_dialog(self) -> None:
        fname, _ = QFileDialog.getOpenFileName(
            self, "Import Data", str(self._current_dir), "Data Files (*.csv *.tsv *.txt *.mat);;All Files (*)"
        )
        if not fname:
            return
        p = Path(fname)
        if p.suffix.lower() == ".mat":
            p_oct = str(p.resolve()).replace("\\", "/").replace("'", "''")
            self.run_command(f"load('{p_oct}');")
            return
        dlg = ImportDataDialog(p, self)
        dlg.run_code_requested.connect(self.run_command)
        dlg.exec()

    def open_doc_browser(self, topic: str = "") -> None:
        def _fetch_help(name: str) -> str:
            res = self.kernel.execute(f"help {name};", silent=True)
            return (res.output or res.error or "").strip()

        dlg = DocBrowserDialog(initial_topic=topic, help_fetcher=_fetch_help, parent=self)
        dlg.run_code_requested.connect(self.run_command)
        dlg.show()

    def run_and_time_active_editor(self) -> None:
        import json as _json
        import tempfile as _tf

        ed = self._current_editor()
        code = ed.toPlainText() if ed is not None else "A = rand(120); B = svd(A);"
        label = ed.file_path.name if (ed is not None and ed.file_path) else "untitled.m"
        tmp_path = self.profile.tmp_dir / "__octalab_profile_target.m"
        tmp_path.write_text(code, encoding="utf-8")
        out_file = self.profile.tmp_dir / "__octalab_profile_out.json"
        esc_src = tmp_path.as_posix().replace("'", "''")
        esc_out = out_file.as_posix().replace("'", "''")
        cmd = (
            f"__prof_json = octalab_profile_run('{esc_src}'); "
            f"__pfid = fopen('{esc_out}', 'w'); fwrite(__pfid, __prof_json); fclose(__pfid); "
            f"clear __prof_json __pfid;"
        )

        def _done(_res: ExecutionResult) -> None:
            try:
                data = _json.loads(out_file.read_text(encoding="utf-8"))
            except Exception as exc:
                data = {"ok": False, "error": str(exc), "elapsed": 0.0, "functions": []}
            dlg = ProfilerDialog(data, script_label=label, parent=self)
            dlg.show()

        self.bridge.execute_async(cmd, callback=_done)

    def save_workspace_dialog(self) -> None:
        fname, _ = QFileDialog.getSaveFileName(self, "Save Workspace", str(self._current_dir / "workspace.mat"), "MAT-File (*.mat)")
        if fname:
            p_oct = fname.replace("\\", "/").replace("'", "''")
            self.run_command(f"save('-mat', '{p_oct}');")

    def create_new_variable(self) -> None:
        name, ok = QInputDialog.getText(self, "New Variable", "Variable name:", text="x")
        if ok and name.strip():
            self.run_command(f"{name.strip()} = 0;")
            self.open_variable_editor(name.strip())

    def open_set_path(self) -> None:
        dlg = SetPathDialog([str(self._current_dir)], self)
        dlg.command_requested.connect(lambda c: self.run_command(c, record_history=False))
        dlg.show()

    def open_preferences(self) -> None:
        dlg = PreferencesDialog(self.settings, self)
        dlg.settings_applied.connect(self._on_preferences_applied)
        dlg.exec()

    def _on_preferences_applied(self, new_cfg: dict[str, Any]) -> None:
        self.settings.update(new_cfg)
        self.profile.save_settings(self.settings)
        self._apply_theme(bool(new_cfg.get("dark_theme", False)))
        fsize = int(new_cfg.get("editor_font_size", 10))
        font = QFont("Cascadia Code", fsize)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.command_window.console.setFont(font)
        for i in range(self.center_tabs.count()):
            w = self.center_tabs.widget(i)
            if isinstance(w, MatlabCodeEditor):
                w.setFont(font)
        if self._simulink_panel is not None:
            self._simulink_panel._auto_sync_out = bool(new_cfg.get("simulink_auto_sync", True))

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
        self.status_octc.setText("Coder" if inst else "Coder (Install)")
        if inst:
            self.status_octc.setToolTip(f"Native AOT Compiler & C11 Coder powered by octc {inst.version}")

    def _run_symbolic_demo(self) -> None:
        code = (
            "%% Symbolic Math\n"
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
            ("New Script", "File", lambda: self.new_script()),
            ("New Live Script", "File", lambda: self.new_live_script()),
            ("New Modelica Model", "File", self.new_modelica_model),
            ("New LibreSolvE / EES Model (.lse)", "File", self.new_ees_model),
            ("Open...", "File", self.open_file_dialog),
            ("Simulink Start Page", "Simulink", self.open_simulink_start_page),
            ("Blank Simulink Model", "Simulink", self.new_simulink_model),
            ("DC Motor Control Model", "Simulink", lambda: self.open_simulink_model("mwe_dc_motor")),
            ("Cruise Control PI Model", "Simulink", lambda: self.open_simulink_model("mwe_cruise_pi")),
            ("Inverted Pendulum Model", "Simulink", lambda: self.open_simulink_model("mwe_inverted_pendulum")),
            ("Aircraft Pitch LQR Model", "Simulink", lambda: self.open_simulink_model("mwe_aircraft_pitch_lqr")),
            ("House Heating Thermal Model", "Simulink", lambda: self.open_simulink_model("mwe_house_heating")),
            ("Modelica DC Motor Model", "Simulink", lambda: self.open_simulink_model("modelica_dc_motor")),
            ("Simulate Modelica Model (simmodelica)", "Modelica", lambda: self.run_modelica(action="simulate")),
            ("Compile Modelica Model to FMU (compilemodelica)", "Modelica", lambda: self.run_modelica(action="compile")),
            ("JModelica (install, version)", "Apps", self.open_jmodelica_dialog),
            ("LibreSolvE (install, version)", "Apps", self.open_libresolve_dialog),
            ("LibreSolvE Steam Turbine Model", "Simulink", lambda: self.open_simulink_model("libresolve_steam_turbine")),
            ("Solve LibreSolvE / EES Model (solveees)", "LibreSolvE", lambda: self.run_libresolve(action="solve")),
            ("Control System Designer", "Apps", self.open_control_designer),
            ("Signal Analyzer", "Apps", self.open_signal_analyzer),
            ("Curve Fitter", "Apps", self.open_curve_fitter),
            ("MATLAB Profiler (Run and Time)", "Apps", self.run_and_time_active_editor),
            ("Documentation Browser (doc)", "Resources", lambda: self.open_doc_browser("")),
            ("Application Compiler (mcc)", "Apps", lambda: self.open_octc_compiler(mode="build")),
            ("MATLAB Coder (codegen)", "Apps", lambda: self.open_octc_compiler(mode="emit-c")),
            ("Add-On Explorer", "Environment", self.open_toolbox_manager),
            ("Set Path (pathtool)", "Environment", self.open_set_path),
            ("Preferences", "Environment", self.open_preferences),
            ("Toggle Light / Dark Theme", "Environment", self.toggle_theme),
            ("Clear Workspace", "Workspace", lambda: self.run_command("clear;")),
            ("Clear Command Window (clc)", "Command", self.command_window.clear_console),
        ]
        for tb in TOOLBOX_CATALOG:
            pkg = tb.octave_pkg
            entries.append((
                f"Load {tb.matlab_name}",
                "Toolboxes",
                lambda p=pkg: self.run_command(f"pkg load {p};"),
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
            ("Default", "default"),
            ("Two Column", "two_col"),
            ("Command Window Only", "command_only"),
            ("Simulink Focus", "simulink_focus"),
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
            self.center_splitter.setSizes([470, 230])
        elif mode == "two_col":
            self.dock_folder.show()
            self.dock_workspace.show()
            self.dock_history.hide()
            self.center_tabs.show()
            self.command_window.show()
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
            self.center_splitter.setSizes([640, 120])

    def toggle_theme(self) -> None:
        self._apply_theme(not self._dark)

    def _apply_theme(self, dark: bool) -> None:
        self._dark = dark
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(MATLAB_DARK_QSS if dark else MATLAB_LIGHT_QSS)
        self.command_window.set_dark(dark)
        for i in range(self.center_tabs.count()):
            w = self.center_tabs.widget(i)
            if isinstance(w, MatlabCodeEditor):
                w.apply_theme(dark)
        if self._simulink_panel is not None:
            self._simulink_panel.set_dark_theme(dark)
        self.settings["dark_theme"] = dark
        self.profile.save_settings(self.settings)

    def closeEvent(self, event) -> None:
        self.bridge.shutdown()
        super().closeEvent(event)
