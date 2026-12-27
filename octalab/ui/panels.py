# SPDX-License-Identifier: GPL-3.0-or-later
"""Authentic MATLAB Desktop Panels:
- Inline `>> ` Command Window (with `fx` Function Browser, prefix Up/Down history, Tab popup, clickable errors)
- Workspace Browser with MATLAB variable-type icons
- Live Variable Editor spreadsheet
- Current Folder with Details preview pane
- Session-grouped Command History
- Auto-fit Docked Figure Viewer
"""

from __future__ import annotations

import datetime
import html
import json
import os
import re
from pathlib import Path
from typing import Any

from PyQt6.QtCore import QDir, Qt, pyqtSignal
from PyQt6.QtGui import (
    QAction,
    QColor,
    QFileSystemModel,
    QFont,
    QPixmap,
    QTextCharFormat,
    QTextCursor,
)
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QToolButton,
    QTreeView,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from octalab import modelica_bridge
from octalab.toolboxes import TOOLBOX_CATALOG
from octalab.ui.theme import variable_type_icon


class _FunctionBrowserPopup(QMenu):
    """Compact MATLAB `fx` Function Browser popup anchored next to the Command Window."""

    function_picked = pyqtSignal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumWidth(340)
        container = QWidget(self)
        lay = QVBoxLayout(container)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(4)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Browse MATLAB functions (plot, ode45, tf, sim, fft...)")
        self.search.textChanged.connect(self._filter)
        lay.addWidget(self.search)

        self.list_w = QListWidget()
        self.list_w.setFixedHeight(220)
        self.list_w.itemDoubleClicked.connect(self._pick)
        lay.addWidget(self.list_w)

        from PyQt6.QtWidgets import QWidgetAction

        wa = QWidgetAction(self)
        wa.setDefaultWidget(container)
        self.addAction(wa)

        self._catalog: list[tuple[str, str]] = [
            ("plot(x, y)", "2-D line plot"),
            ("tiledlayout(m, n); nexttile", "Tiled chart layout"),
            ("surf(X, Y, Z)", "3-D surface plot"),
            ("ode45(@odefun, tspan, y0)", "Runge-Kutta ODE solver"),
            ("fft(x)", "Fast Fourier transform"),
            ("magic(n)", "Magic square matrix"),
            ("eig(A)", "Eigenvalues and eigenvectors"),
            ("svd(A)", "Singular value decomposition"),
            ("sim('model', 'StopTime', '5')", "Simulate Simulink model"),
            ("open_system('model')", "Open Simulink block diagram"),
            ("get_param('model', 'StopTime')", "Query Simulink parameter"),
            ("simmodelica('Model.mo')", "Compile and simulate a Modelica model (JModelica)"),
            ("compilemodelica('Model.mo')", "Compile a Modelica model to an FMU (JModelica)"),
            ("mcc -m script.m", "Compile standalone native executable"),
            ("codegen script.m -report", "Generate standalone C11 code"),
            ("openvar('A')", "Open variable in Variable Editor"),
            ("readmatrix('data.csv')", "Import numeric matrix from CSV"),
            ("exportgraphics(gcf, 'fig.png')", "Export figure at 300 DPI"),
        ]
        for tb in TOOLBOX_CATALOG:
            for fn in tb.key_functions[:4]:
                self._catalog.append((f"{fn}(...)", tb.matlab_name))
        self._filter("")

    def _filter(self, text: str) -> None:
        needle = text.strip().lower()
        self.list_w.clear()
        for sig, desc in self._catalog:
            if needle and needle not in sig.lower() and needle not in desc.lower():
                continue
            it = QListWidgetItem(f"{sig}   —   {desc}")
            it.setData(Qt.ItemDataRole.UserRole, sig)
            self.list_w.addItem(it)

    def _pick(self, item: QListWidgetItem) -> None:
        sig = str(item.data(Qt.ItemDataRole.UserRole))
        self.close()
        self.function_picked.emit(sig)


class _InlineMatlabConsole(QTextEdit):
    """True inline `>> ` MATLAB Command Window surface (no separate bottom input box)."""

    command_submitted = pyqtSignal(str)
    completion_requested = pyqtSignal(str)
    interrupt_requested = pyqtSignal()
    error_link_clicked = pyqtSignal(str, int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("CommandConsole")
        self.setAcceptRichText(False)
        self.setUndoRedoEnabled(False)
        self._prompt_pos = 0
        self._busy = False
        self._history: list[str] = []
        self._hist_idx = 0
        self._hist_prefix = ""
        self._dark = False
        self._ac_popup: QListWidget | None = None

        self._insert_prompt()

    def set_dark(self, dark: bool) -> None:
        self._dark = dark
        # Recolor existing inline text so live Light <-> Dark switching stays high-contrast
        cur = self.textCursor()
        saved_pos = cur.position()
        cur.select(QTextCursor.SelectionType.Document)
        fmt = QTextCharFormat()
        fmt.setForeground(QColor("#E6EDF3" if dark else "#102A43"))
        cur.mergeCharFormat(fmt)
        cur.setPosition(min(saved_pos, self.document().characterCount() - 1))
        self.setTextCursor(cur)

    def set_busy(self, busy: bool) -> None:
        self._busy = busy

    def set_history(self, cmds: list[str]) -> None:
        self._history = list(cmds)
        self._hist_idx = len(self._history)

    def current_input(self) -> str:
        cur = self.textCursor()
        cur.setPosition(self._prompt_pos)
        cur.movePosition(QTextCursor.MoveOperation.End, QTextCursor.MoveMode.KeepAnchor)
        return cur.selectedText().replace("\u2029", "\n")

    def replace_current_input(self, text: str) -> None:
        cur = self.textCursor()
        cur.setPosition(self._prompt_pos)
        cur.movePosition(QTextCursor.MoveOperation.End, QTextCursor.MoveMode.KeepAnchor)
        cur.setCharFormat(self._normal_fmt())
        cur.insertText(text)
        self.setTextCursor(cur)
        self.ensureCursorVisible()

    def _normal_fmt(self) -> QTextCharFormat:
        fmt = QTextCharFormat()
        fmt.setForeground(QColor("#E6EDF3" if self._dark else "#102A43"))
        return fmt

    def _prompt_fmt(self) -> QTextCharFormat:
        fmt = QTextCharFormat()
        fmt.setForeground(QColor("#58B8F0" if self._dark else "#0076A8"))
        fmt.setFontWeight(QFont.Weight.Bold)
        return fmt

    def _insert_prompt(self) -> None:
        cur = self.textCursor()
        cur.movePosition(QTextCursor.MoveOperation.End)
        if cur.position() > 0:
            cur.movePosition(QTextCursor.MoveOperation.PreviousCharacter, QTextCursor.MoveMode.KeepAnchor)
            if cur.selectedText() != "\u2029":
                cur.movePosition(QTextCursor.MoveOperation.End)
                cur.insertText("\n")
            else:
                cur.movePosition(QTextCursor.MoveOperation.End)
        cur.setCharFormat(self._prompt_fmt())
        cur.insertText(">> ")
        cur.setCharFormat(self._normal_fmt())
        self._prompt_pos = cur.position()
        self.setTextCursor(cur)
        self.ensureCursorVisible()

    def _remove_trailing_prompt_if_empty(self) -> str:
        saved = self.current_input()
        cur = self.textCursor()
        start = max(0, self._prompt_pos - 3)
        cur.setPosition(start)
        cur.movePosition(QTextCursor.MoveOperation.End, QTextCursor.MoveMode.KeepAnchor)
        if cur.selectedText().startswith(">> "):
            cur.removeSelectedText()
        return saved

    def append_banner(self, text: str) -> None:
        saved = self._remove_trailing_prompt_if_empty()
        cur = self.textCursor()
        cur.movePosition(QTextCursor.MoveOperation.End)
        fmt = QTextCharFormat()
        fmt.setForeground(QColor("#7AA7C7" if self._dark else "#52606D"))
        cur.setCharFormat(fmt)
        cur.insertText(text)
        self._insert_prompt()
        if saved:
            self.replace_current_input(saved)

    def echo_external_command(self, cmd: str) -> None:
        """Echo a command triggered from Ribbon / Editor / History cleanly before its output."""
        saved = self._remove_trailing_prompt_if_empty()
        cur = self.textCursor()
        cur.movePosition(QTextCursor.MoveOperation.End)
        if cur.position() > 0:
            cur.movePosition(QTextCursor.MoveOperation.PreviousCharacter, QTextCursor.MoveMode.KeepAnchor)
            if cur.selectedText() != "\u2029":
                cur.movePosition(QTextCursor.MoveOperation.End)
                cur.insertText("\n")
            else:
                cur.movePosition(QTextCursor.MoveOperation.End)
        cur.setCharFormat(self._prompt_fmt())
        cur.insertText(">> ")
        cur.setCharFormat(self._normal_fmt())
        cur.insertText(cmd + "\n")
        self._prompt_pos = cur.position()
        self.setTextCursor(cur)
        self.ensureCursorVisible()
        if saved:
            # Saved partial typing will be restored after finish if needed
            pass

    def append_output(self, text: str, is_error: bool = False) -> None:
        cur = self.textCursor()
        cur.movePosition(QTextCursor.MoveOperation.End)
        fmt = QTextCharFormat()
        if is_error:
            fmt.setForeground(QColor("#F87171" if self._dark else "#C62828"))
        else:
            fmt.setForeground(QColor("#E6EDF3" if self._dark else "#102A43"))
        cur.setCharFormat(fmt)
        cur.insertText(text)
        self._prompt_pos = cur.position()
        self.setTextCursor(cur)
        self.ensureCursorVisible()

    def ensure_prompt_after_command(self) -> None:
        self._busy = False
        self._insert_prompt()

    def clear_console(self) -> None:
        self.clear()
        self._prompt_pos = 0
        self._insert_prompt()

    def apply_completions(self, prefix: str, matches: list[str]) -> None:
        if not matches:
            return
        if len(matches) == 1:
            txt = self.current_input()
            if txt.endswith(prefix):
                self.replace_current_input(txt[: -len(prefix)] + matches[0])
            return
        common = os.path.commonprefix(matches)
        txt = self.current_input()
        if len(common) > len(prefix) and txt.endswith(prefix):
            self.replace_current_input(txt[: -len(prefix)] + common)
            prefix = common

        # Show MATLAB-style inline popup list right at cursor
        if self._ac_popup is not None:
            self._ac_popup.close()
        popup = QListWidget(self)
        popup.setWindowFlags(Qt.WindowType.Popup)
        popup.setMaximumHeight(160)
        popup.setMinimumWidth(200)
        for m in matches[:25]:
            popup.addItem(m)
        popup.setCurrentRow(0)

        def accept(item: QListWidgetItem) -> None:
            choice = item.text()
            cur_txt = self.current_input()
            if cur_txt.endswith(prefix):
                self.replace_current_input(cur_txt[: -len(prefix)] + choice)
            popup.close()
            self.setFocus()

        popup.itemClicked.connect(accept)
        popup.itemActivated.connect(accept)
        rect = self.cursorRect()
        popup.move(self.viewport().mapToGlobal(rect.bottomLeft()))
        popup.show()
        self._ac_popup = popup

    def mouseReleaseEvent(self, event) -> None:
        super().mouseReleaseEvent(event)
        if not self.textCursor().hasSelection():
            cur = self.cursorForPosition(event.pos())
            line = cur.block().text()
            m = re.search(r"at\s+([^\s(]+)\s+\(line\s+(\d+)\)", line)
            if m:
                self.error_link_clicked.emit(m.group(1), int(m.group(2)))

    def keyPressEvent(self, event) -> None:
        key = event.key()
        mods = event.modifiers()

        # Ctrl+C: copy if selection exists, otherwise interrupt Octave
        if key == Qt.Key.Key_C and (mods & Qt.KeyboardModifier.ControlModifier):
            if self.textCursor().hasSelection():
                self.copy()
            else:
                self.interrupt_requested.emit()
            return

        # Keep editing confined to the live prompt region
        cur = self.textCursor()
        if cur.position() < self._prompt_pos or (cur.hasSelection() and cur.selectionStart() < self._prompt_pos):
            if key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down) and (mods & Qt.KeyboardModifier.ShiftModifier):
                super().keyPressEvent(event)
                return
            if mods & Qt.KeyboardModifier.ControlModifier and key in (Qt.Key.Key_A, Qt.Key.Key_C):
                super().keyPressEvent(event)
                return
            cur.movePosition(QTextCursor.MoveOperation.End)
            self.setTextCursor(cur)

        if key == Qt.Key.Key_Backspace and self.textCursor().position() <= self._prompt_pos and not self.textCursor().hasSelection():
            return
        if key == Qt.Key.Key_Left and self.textCursor().position() <= self._prompt_pos:
            return
        if key == Qt.Key.Key_Home:
            c = self.textCursor()
            c.setPosition(self._prompt_pos, QTextCursor.MoveMode.KeepAnchor if (mods & Qt.KeyboardModifier.ShiftModifier) else QTextCursor.MoveMode.MoveAnchor)
            self.setTextCursor(c)
            return

        # Prefix-filtered Up/Down command history (exact MATLAB behavior!)
        if key == Qt.Key.Key_Up and self._history:
            if self._hist_idx == len(self._history):
                self._hist_prefix = self.current_input().strip()
            for idx in range(self._hist_idx - 1, -1, -1):
                if not self._hist_prefix or self._history[idx].startswith(self._hist_prefix):
                    self._hist_idx = idx
                    self.replace_current_input(self._history[idx])
                    return
            return
        if key == Qt.Key.Key_Down and self._history:
            for idx in range(self._hist_idx + 1, len(self._history)):
                if not self._hist_prefix or self._history[idx].startswith(self._hist_prefix):
                    self._hist_idx = idx
                    self.replace_current_input(self._history[idx])
                    return
            self._hist_idx = len(self._history)
            self.replace_current_input(self._hist_prefix)
            return

        # Tab completion
        if key == Qt.Key.Key_Tab:
            txt = self.current_input()
            m = re.search(r"([A-Za-z_][A-Za-z0-9_]*)$", txt)
            if m:
                self.completion_requested.emit(m.group(1))
            return

        # Enter executes (Shift+Enter inserts multiline continuation)
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if mods & Qt.KeyboardModifier.ShiftModifier:
                super().keyPressEvent(event)
                return
            cmd = self.current_input().strip()
            c = self.textCursor()
            c.movePosition(QTextCursor.MoveOperation.End)
            c.insertText("\n")
            self._prompt_pos = c.position()
            self.setTextCursor(c)
            if not cmd:
                self._insert_prompt()
                return
            self._history.append(cmd)
            self._hist_idx = len(self._history)
            self._hist_prefix = ""
            self._busy = True
            self.command_submitted.emit(cmd)
            return

        super().keyPressEvent(event)


class CommandWindow(QWidget):
    """Authentic MATLAB Command Window with inline `>> ` prompt + `fx` Function Browser button."""

    command_submitted = pyqtSignal(str)
    completion_requested = pyqtSignal(str)
    interrupt_requested = pyqtSignal()
    error_link_clicked = pyqtSignal(str, int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # Left slim gutter hosting MATLAB's iconic `fx` Function Browser button
        left_strip = QVBoxLayout()
        left_strip.setContentsMargins(3, 4, 3, 4)
        self.fx_btn = QToolButton()
        self.fx_btn.setObjectName("FxButton")
        self.fx_btn.setText("fx")
        self.fx_btn.setToolTip("Browse MATLAB Functions (fx)")
        self.fx_btn.clicked.connect(self._open_fx_browser)
        left_strip.addStretch()
        left_strip.addWidget(self.fx_btn)
        lay.addLayout(left_strip)

        self.console = _InlineMatlabConsole()
        self.console.command_submitted.connect(self.command_submitted.emit)
        self.console.completion_requested.connect(self.completion_requested.emit)
        self.console.interrupt_requested.connect(self.interrupt_requested.emit)
        self.console.error_link_clicked.connect(self.error_link_clicked.emit)
        lay.addWidget(self.console, 1)

    def set_dark(self, dark: bool) -> None:
        self.console.set_dark(dark)

    def set_history(self, cmds: list[str]) -> None:
        self.console.set_history(cmds)

    def append_banner(self, text: str) -> None:
        self.console.append_banner(text)

    def append_command(self, cmd: str) -> None:
        self.console.echo_external_command(cmd)

    def append_output(self, text: str, is_error: bool = False) -> None:
        self.console.append_output(text, is_error=is_error)

    def finish_command(self) -> None:
        self.console.ensure_prompt_after_command()

    def clear_console(self) -> None:
        self.console.clear_console()

    def apply_completions(self, prefix: str, matches: list[str]) -> None:
        self.console.apply_completions(prefix, matches)

    def _open_fx_browser(self) -> None:
        popup = _FunctionBrowserPopup(self)
        popup.function_picked.connect(lambda sig: (self.console.replace_current_input(sig), self.console.setFocus()))
        popup.exec(self.fx_btn.mapToGlobal(self.fx_btn.rect().topRight()))


class WorkspacePanel(QWidget):
    """MATLAB Workspace Browser with authentic variable-type icons, preview, and actions."""

    variable_activated = pyqtSignal(str)
    selection_changed = pyqtSignal(list)
    command_requested = pyqtSignal(str)
    push_to_simulink_requested = pyqtSignal(list)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._vars: list[dict[str, Any]] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)

        self.filter_box = QLineEdit()
        self.filter_box.setPlaceholderText("Filter Workspace...")
        self.filter_box.textChanged.connect(self._render)
        lay.addWidget(self.filter_box)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Name", "Value", "Size", "Class", "Min", "Max"])
        self.tree.setAlternatingRowColors(True)
        self.tree.setRootIsDecorated(False)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._open_context_menu)
        self.tree.itemDoubleClicked.connect(lambda item, _col: self.variable_activated.emit(item.text(0)))
        self.tree.itemSelectionChanged.connect(self._emit_selection)
        hdr = self.tree.header()
        hdr.setStretchLastSection(True)
        hdr.resizeSection(0, 105)
        hdr.resizeSection(1, 115)
        hdr.resizeSection(2, 56)
        hdr.resizeSection(3, 62)
        lay.addWidget(self.tree, 1)

    def update_variables(self, variables: list[dict[str, Any]]) -> None:
        self._vars = list(variables)
        self._render()

    def selected_variables(self) -> list[dict[str, Any]]:
        names = {item.text(0) for item in self.tree.selectedItems()}
        return [v for v in self._vars if v.get("name") in names]

    def _emit_selection(self) -> None:
        self.selection_changed.emit(self.selected_variables())

    def _render(self) -> None:
        needle = self.filter_box.text().strip().lower()
        selected_names = {item.text(0) for item in self.tree.selectedItems()}
        self.tree.clear()
        for v in self._vars:
            name = str(v.get("name", ""))
            if needle and needle not in name.lower():
                continue
            sz = v.get("size", [])
            sz_s = "x".join(str(x) for x in sz) if isinstance(sz, list) else str(sz)
            cls = str(v.get("class", ""))
            item = QTreeWidgetItem([
                name,
                str(v.get("value_preview", "")),
                sz_s,
                cls,
                str(v.get("min_val", "")),
                str(v.get("max_val", "")),
            ])
            item.setIcon(0, variable_type_icon(cls))
            self.tree.addTopLevelItem(item)
            if name in selected_names:
                item.setSelected(True)
        self._emit_selection()

    def _open_context_menu(self, pos) -> None:
        sel = self.selected_variables()
        if not sel:
            return
        names = [v["name"] for v in sel]
        menu = QMenu(self)
        if len(names) == 1:
            a_open = QAction(f"Open '{names[0]}'", self)
            a_open.triggered.connect(lambda: self.variable_activated.emit(names[0]))
            menu.addAction(a_open)
            a_plot = QAction(f"plot({names[0]})", self)
            a_plot.triggered.connect(lambda: self.command_requested.emit(f"figure; plot({names[0]}); grid on; title('{names[0]}');"))
            menu.addAction(a_plot)
        elif len(names) == 2:
            a_xy = QAction(f"plot({names[0]}, {names[1]})", self)
            a_xy.triggered.connect(
                lambda: self.command_requested.emit(
                    f"figure; plot({names[0]}, {names[1]}); grid on; xlabel('{names[0]}'); ylabel('{names[1]}');"
                )
            )
            menu.addAction(a_xy)
        a_push = QAction("Sync to Simulink Model Workspace", self)
        a_push.triggered.connect(lambda: self.push_to_simulink_requested.emit(sel))
        menu.addAction(a_push)
        menu.addSeparator()
        a_del = QAction("Delete", self)
        a_del.triggered.connect(lambda: self.command_requested.emit("clear " + " ".join(names)))
        menu.addAction(a_del)
        menu.exec(self.tree.viewport().mapToGlobal(pos))


class VariableEditorWidget(QWidget):
    """MATLAB-style Variable Editor spreadsheet with live cell write-back."""

    cell_edited = pyqtSignal(str, int, int, str)
    refresh_requested = pyqtSignal(str)

    def __init__(self, varname: str, data: dict[str, Any], parent=None) -> None:
        super().__init__(parent)
        self.varname = varname
        self._loading = False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 6)
        lay.setSpacing(4)

        bar = QHBoxLayout()
        sz = "x".join(str(x) for x in data.get("size", []))
        self.info_lbl = QLabel(f"<b>{varname}</b>  ({sz} {data.get('class', '')})")
        bar.addWidget(self.info_lbl)
        bar.addStretch()
        btn_ref = QPushButton("Refresh")
        btn_ref.clicked.connect(lambda: self.refresh_requested.emit(self.varname))
        bar.addWidget(btn_ref)
        lay.addLayout(bar)

        self.table = QTableWidget()
        self.table.setAlternatingRowColors(True)
        self.table.cellChanged.connect(self._on_cell_changed)
        lay.addWidget(self.table, 1)
        self.populate(data)

    def populate(self, data: dict[str, Any]) -> None:
        self._loading = True
        try:
            cols = data.get("columns", [])
            rows = data.get("rows", [])
            editable = bool(data.get("editable", False))
            self.table.clear()
            self.table.setColumnCount(len(cols))
            self.table.setRowCount(len(rows))
            self.table.setHorizontalHeaderLabels([str(c) for c in cols])
            self.table.setVerticalHeaderLabels([str(i + 1) for i in range(len(rows))])
            for r, rvals in enumerate(rows):
                if not isinstance(rvals, list):
                    rvals = [rvals]
                for c, val in enumerate(rvals):
                    it = QTableWidgetItem(str(val))
                    if not editable:
                        it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    self.table.setItem(r, c, it)
            self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        finally:
            self._loading = False

    def _on_cell_changed(self, row: int, col: int) -> None:
        if self._loading:
            return
        it = self.table.item(row, col)
        if it is not None:
            self.cell_edited.emit(self.varname, row + 1, col + 1, it.text().strip())


class CurrentFolderPanel(QWidget):
    """MATLAB Current Folder browser with bottom Details preview pane."""

    file_activated = pyqtSignal(Path)
    folder_changed = pyqtSignal(Path)
    run_file_requested = pyqtSignal(Path)
    compile_file_requested = pyqtSignal(Path, str)
    modelica_requested = pyqtSignal(Path, str)
    libresolve_requested = pyqtSignal(Path, str)

    def __init__(self, initial_dir: Path, parent=None) -> None:
        super().__init__(parent)
        self._current_dir = initial_dir.resolve()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        splitter = QSplitter(Qt.Orientation.Vertical)

        self.model = QFileSystemModel()
        self.model.setFilter(QDir.Filter.AllDirs | QDir.Filter.Files | QDir.Filter.NoDotAndDotDot)
        self.model.setRootPath(str(self._current_dir))

        self.tree = QTreeView()
        self.tree.setModel(self.model)
        self.tree.setRootIndex(self.model.index(str(self._current_dir)))
        self.tree.setAlternatingRowColors(True)
        for col in (1, 2, 3):
            self.tree.setColumnHidden(col, True)
        self.tree.setHeaderHidden(True)
        self.tree.doubleClicked.connect(self._on_double_click)
        self.tree.clicked.connect(self._on_select)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._context_menu)
        splitter.addWidget(self.tree)

        # MATLAB-style Details preview pane at bottom of Current Folder
        details_wrap = QWidget()
        dlay = QVBoxLayout(details_wrap)
        dlay.setContentsMargins(6, 4, 6, 4)
        dlay.setSpacing(2)
        dhdr = QLabel("<b>Details</b>")
        dhdr.setStyleSheet("font-size: 11px; color: #52606D;")
        dlay.addWidget(dhdr)
        self.details_lbl = QLabel("Select a file to view summary.")
        self.details_lbl.setWordWrap(True)
        self.details_lbl.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.details_lbl.setStyleSheet("font-size: 11px; color: #616E7C;")
        dlay.addWidget(self.details_lbl, 1)
        splitter.addWidget(details_wrap)
        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([460, 110])

        lay.addWidget(splitter, 1)

    def set_directory(self, path: Path) -> None:
        resolved = path.resolve()
        if resolved.is_dir():
            self._current_dir = resolved
            self.model.setRootPath(str(resolved))
            self.tree.setRootIndex(self.model.index(str(resolved)))

    def _on_select(self, index) -> None:
        p = Path(self.model.filePath(index))
        if p.is_dir():
            self.details_lbl.setText(f"<b>{p.name}</b><br>Folder")
            return
        if not p.is_file():
            return
        sz_kb = p.stat().st_size / 1024.0
        ext = p.suffix.lower()
        info = f"<b>{p.name}</b> ({sz_kb:.1f} KB)"
        if ext == ".m":
            try:
                lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
                comment = next((ln.lstrip("%# ").strip() for ln in lines[:6] if ln.lstrip().startswith(("%", "#"))), "")
                funcs = [ln.strip() for ln in lines if re.match(r"^\s*function\b", ln)]
                if comment:
                    info += f"<br>{comment[:120]}"
                if funcs:
                    info += f"<br><i>{len(funcs)} function(s)</i>"
            except OSError:
                pass
        elif ext == ".json":
            info += "<br>Simulink Block Diagram Model"
        elif ext == ".omlx":
            info += "<br>Live Script"
        elif ext == ".mo":
            info += "<br>Modelica Model"
            try:
                classes = modelica_bridge.octalink_support().classes_in(p.read_text(encoding="utf-8-sig", errors="replace"))
                info += "<br><i>" + html.escape(", ".join(classes[:6]) + (", ..." if len(classes) > 6 else "")) + "</i>"
            except OSError:
                pass
        elif ext == ".fmu":
            info += "<br>Functional Mock-up Unit (FMI)"
        elif ext in (".lse", ".ees", ".eez"):
            info += "<br>LibreSolvE / EES Equation Model"
        self.details_lbl.setText(info)

    def _on_double_click(self, index) -> None:
        p = Path(self.model.filePath(index))
        if p.is_dir():
            self.set_directory(p)
            self.folder_changed.emit(p)
        elif p.is_file():
            self.file_activated.emit(p)

    def _context_menu(self, pos) -> None:
        idx = self.tree.indexAt(pos)
        if not idx.isValid():
            return
        p = Path(self.model.filePath(idx))
        menu = QMenu(self)
        if p.is_file():
            a_open = QAction("Open", self)
            a_open.triggered.connect(lambda: self.file_activated.emit(p))
            menu.addAction(a_open)
            if p.suffix.lower() == ".m":
                a_run = QAction("Run", self)
                a_run.triggered.connect(lambda: self.run_file_requested.emit(p))
                menu.addAction(a_run)
                menu.addSeparator()
                a_mcc = QAction("Compile Standalone Executable (mcc)", self)
                a_mcc.triggered.connect(lambda: self.compile_file_requested.emit(p, "build"))
                menu.addAction(a_mcc)
                a_cg = QAction("Generate C/C++ Code (codegen)", self)
                a_cg.triggered.connect(lambda: self.compile_file_requested.emit(p, "emit-c"))
                menu.addAction(a_cg)
            if p.suffix.lower() in (".mo", ".fmu"):
                for label, action in (("Simulate (simmodelica)", "simulate"),
                                      ("Compile to FMU (compilemodelica)", "compile"),
                                      ("Add to Simulink Model...", "insert")):
                    if action == "compile" and p.suffix.lower() == ".fmu":
                        label = "Show Inputs, Outputs and Parameters"
                    a_mo = QAction(label, self)
                    a_mo.triggered.connect(lambda _c=False, a=action: self.modelica_requested.emit(p, a))
                    menu.addAction(a_mo)
            if p.suffix.lower() in (".lse", ".ees", ".eez"):
                for label, action in (("Solve (solveees)", "solve"),
                                      ("Add to Simulink Model...", "insert")):
                    a_lse = QAction(label, self)
                    a_lse.triggered.connect(lambda _c=False, a=action: self.libresolve_requested.emit(p, a))
                    menu.addAction(a_lse)
        elif p.is_dir():
            a_cd = QAction("Open Folder", self)
            a_cd.triggered.connect(lambda: (self.set_directory(p), self.folder_changed.emit(p)))
            menu.addAction(a_cd)
        menu.exec(self.tree.viewport().mapToGlobal(pos))


class CommandHistoryPanel(QWidget):
    """MATLAB Command History panel grouped by session timestamp."""

    command_activated = pyqtSignal(str)
    create_script_requested = pyqtSignal(str)

    def __init__(self, history_file: Path, parent=None) -> None:
        super().__init__(parent)
        self.history_file = history_file
        self._entries: list[dict[str, str]] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)

        self.filter_box = QLineEdit()
        self.filter_box.setPlaceholderText("Search History...")
        self.filter_box.textChanged.connect(self._render)
        lay.addWidget(self.filter_box)

        self.list_widget = QListWidget()
        self.list_widget.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list_widget.itemDoubleClicked.connect(self._on_dbl)
        self.list_widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list_widget.customContextMenuRequested.connect(self._context_menu)
        lay.addWidget(self.list_widget, 1)

        self._load()

    def _on_dbl(self, item: QListWidgetItem) -> None:
        cmd = item.data(Qt.ItemDataRole.UserRole)
        if cmd:
            self.command_activated.emit(cmd)

    def _load(self) -> None:
        if self.history_file.is_file():
            try:
                data = json.loads(self.history_file.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    self._entries = data[-500:]
            except (OSError, ValueError):
                self._entries = []
        self._render()

    def commands(self) -> list[str]:
        return [e["cmd"] for e in self._entries if e.get("cmd")]

    def record(self, cmd: str) -> None:
        cmd = cmd.strip()
        if not cmd:
            return
        self._entries.append({
            "ts": datetime.datetime.now().strftime("%d-%b-%Y %H:%M"),
            "cmd": cmd,
        })
        self._entries = self._entries[-500:]
        try:
            self.history_file.write_text(json.dumps(self._entries, indent=1), encoding="utf-8")
        except OSError:
            pass
        self._render()

    def _render(self) -> None:
        needle = self.filter_box.text().strip().lower()
        self.list_widget.clear()
        last_ts = ""
        for e in self._entries:
            cmd = e.get("cmd", "")
            ts = e.get("ts", "")
            if needle and needle not in cmd.lower():
                continue
            if ts and ts != last_ts:
                hdr = QListWidgetItem(f"%-- {ts} --%")
                hdr.setFlags(Qt.ItemFlag.NoItemFlags)
                hdr.setForeground(QColor("#228B22"))
                self.list_widget.addItem(hdr)
                last_ts = ts
            item = QListWidgetItem("  " + cmd)
            item.setData(Qt.ItemDataRole.UserRole, cmd)
            self.list_widget.addItem(item)
        self.list_widget.scrollToBottom()

    def _context_menu(self, pos) -> None:
        items = [it for it in self.list_widget.selectedItems() if it.data(Qt.ItemDataRole.UserRole)]
        if not items:
            return
        cmds = [it.data(Qt.ItemDataRole.UserRole) for it in items]
        menu = QMenu(self)
        a_run = QAction("Evaluate Selection", self)
        a_run.triggered.connect(lambda: self.command_activated.emit("\n".join(cmds)))
        menu.addAction(a_run)
        a_script = QAction("Create Script", self)
        a_script.triggered.connect(lambda: self.create_script_requested.emit("\n".join(cmds) + "\n"))
        menu.addAction(a_script)
        menu.exec(self.list_widget.viewport().mapToGlobal(pos))


class FigureViewerWidget(QWidget):
    """Docked MATLAB-style Figure tab with interactive tools, Data Cursor, and export."""

    export_requested = pyqtSignal(int, str)
    command_requested = pyqtSignal(str)

    def __init__(
        self,
        handle: int,
        title: str,
        png_path: str,
        fig_meta: dict[str, Any] | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.handle = handle
        self._png_path = png_path
        self._meta: dict[str, Any] = fig_meta or {}
        self._zoom = 1.0
        self._fit_mode = True
        self._orig_pix = QPixmap(png_path) if png_path else QPixmap()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 2, 4, 4)
        lay.setSpacing(2)

        tb = QHBoxLayout()
        self.title_lbl = QLabel(f"<b>Figure {handle}</b>" + (f" — {title}" if title else ""))
        tb.addWidget(self.title_lbl)
        tb.addStretch()

        self.cursor_btn = QToolButton()
        self.cursor_btn.setText("Data Tips")
        self.cursor_btn.setCheckable(True)
        self.cursor_btn.setToolTip("Inspect exact (X, Y) coordinates along plotted curves")
        self.cursor_btn.toggled.connect(self._toggle_data_cursor)
        tb.addWidget(self.cursor_btn)

        for text, fn in (
            ("Grid", lambda: self.command_requested.emit(f"figure({self.handle}); grid;")),
            ("Legend", lambda: self.command_requested.emit(f"figure({self.handle}); legend('toggle');")),
            ("Labels...", self._edit_labels),
            ("Copy", self._copy_clipboard),
            ("Fit", self._set_fit),
            ("Zoom +", lambda: self._set_zoom(self._zoom * 1.25)),
            ("Zoom −", lambda: self._set_zoom(self._zoom / 1.25)),
            ("Export...", self._export),
        ):
            btn = QToolButton()
            btn.setText(text)
            btn.clicked.connect(fn)
            tb.addWidget(btn)
        lay.addLayout(tb)

        self.cursor_bar = QFrame()
        self.cursor_bar.setVisible(False)
        cbar_lay = QHBoxLayout(self.cursor_bar)
        cbar_lay.setContentsMargins(6, 2, 6, 2)
        cbar_lay.addWidget(QLabel("<b>Data Tip:</b>"))
        from PyQt6.QtWidgets import QSlider
        self.cursor_slider = QSlider(Qt.Orientation.Horizontal)
        self.cursor_slider.setRange(0, 100)
        self.cursor_slider.valueChanged.connect(self._update_cursor_readout)
        cbar_lay.addWidget(self.cursor_slider, 1)
        self.cursor_readout = QLabel("X: —   Y: —")
        self.cursor_readout.setStyleSheet(
            "background: #FFFDE7; color: #102A43; border: 1px solid #C6A700; "
            "border-radius: 3px; padding: 2px 8px; font-family: Consolas, monospace;"
        )
        cbar_lay.addWidget(self.cursor_readout)
        lay.addWidget(self.cursor_bar)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.img_lbl = QLabel()
        self.img_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.scroll.setWidget(self.img_lbl)
        lay.addWidget(self.scroll, 1)

        self._render_pixmap()
        self._update_cursor_readout(0)

    def update_figure(self, title: str, png_path: str, fig_meta: dict[str, Any] | None = None) -> None:
        self._png_path = png_path
        if fig_meta is not None:
            self._meta = fig_meta
        self._orig_pix = QPixmap(png_path) if png_path else QPixmap()
        self.title_lbl.setText(f"<b>Figure {self.handle}</b>" + (f" — {title}" if title else ""))
        self._render_pixmap()
        self._update_cursor_readout(self.cursor_slider.value())

    def _toggle_data_cursor(self, checked: bool) -> None:
        self.cursor_bar.setVisible(checked)
        if checked:
            self._update_cursor_readout(self.cursor_slider.value())

    def _update_cursor_readout(self, pos: int) -> None:
        traces = self._meta.get("traces") or []
        if not traces:
            self.cursor_readout.setText("No 2-D line trace data on this figure")
            return
        tr = traces[0]
        # A line with a single point arrives as a number instead of a list.
        xs, ys = (v if isinstance(v, list) else [] if v is None else [v] for v in (tr.get("x"), tr.get("y")))
        if not xs or not ys:
            self.cursor_readout.setText("X: —   Y: —")
            return
        idx = min(len(xs) - 1, max(0, int(round((pos / 100.0) * (len(xs) - 1)))))
        lbl = tr.get("label") or "Series 1"
        self.cursor_readout.setText(f"{lbl}   |   X: {float(xs[idx]):.5g}   Y: {float(ys[idx]):.5g}   (pt {idx + 1}/{len(xs)})")

    def _edit_labels(self) -> None:
        from PyQt6.QtWidgets import QInputDialog
        text, ok = QInputDialog.getText(
            self,
            f"Figure {self.handle} Title",
            "Title (or 'Title | XLabel | YLabel'):",
            text=str(self._meta.get("title", "")),
        )
        if not ok:
            return
        parts = [p.strip().replace("'", "''") for p in text.split("|")]
        cmds = [f"figure({self.handle});"]
        if parts and parts[0]:
            cmds.append(f"title('{parts[0]}');")
        if len(parts) >= 2 and parts[1]:
            cmds.append(f"xlabel('{parts[1]}');")
        if len(parts) >= 3 and parts[2]:
            cmds.append(f"ylabel('{parts[2]}');")
        self.command_requested.emit(" ".join(cmds))

    def _copy_clipboard(self) -> None:
        from PyQt6.QtWidgets import QApplication as _QApp
        if not self._orig_pix.isNull():
            _QApp.clipboard().setPixmap(self._orig_pix)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._fit_mode:
            from PyQt6.QtCore import QTimer
            QTimer.singleShot(0, self._render_pixmap)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._fit_mode:
            self._render_pixmap()

    def _set_fit(self) -> None:
        self._fit_mode = True
        self._zoom = 1.0
        self._render_pixmap()

    def _set_zoom(self, z: float) -> None:
        self._fit_mode = False
        self._zoom = max(0.3, min(4.0, z))
        self._render_pixmap()

    def _render_pixmap(self) -> None:
        if self._orig_pix.isNull():
            self.img_lbl.setText("Figure rendering unavailable.")
            return
        if self._fit_mode:
            vw = max(320, self.scroll.viewport().width() - 16)
            vh = max(220, self.scroll.viewport().height() - 12)
            scaled = self._orig_pix.scaled(
                vw, vh, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
            self.img_lbl.setPixmap(scaled)
        else:
            base_w = min(self._orig_pix.width(), 640)
            w = max(140, int(base_w * self._zoom))
            scaled = self._orig_pix.scaledToWidth(w, Qt.TransformationMode.SmoothTransformation)
            self.img_lbl.setPixmap(scaled)

    def _export(self) -> None:
        fname, _ = QFileDialog.getSaveFileName(
            self,
            f"Export Figure {self.handle}",
            f"figure_{self.handle}.png",
            "PNG Image (*.png);;SVG Vector (*.svg);;PDF Document (*.pdf);;EPS Vector (*.eps)",
        )
        if fname:
            self.export_requested.emit(self.handle, fname)
