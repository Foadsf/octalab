# SPDX-License-Identifier: GPL-3.0-or-later
"""MATLAB Desktop Panels: Command Window, Workspace, Variable Editor, Current Folder, History, Figures."""

from __future__ import annotations

import datetime
import json
import os
import re
from pathlib import Path
from typing import Any

from PyQt6.QtCore import QDir, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QFileSystemModel, QFont, QPixmap, QTextCharFormat, QTextCursor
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
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QTreeView,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)


class CommandWindow(QWidget):
    """Authentic MATLAB `>> ` Command Window with history, Tab completion, and colored stderr."""

    command_submitted = pyqtSignal(str)
    completion_requested = pyqtSignal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._history: list[str] = []
        self._hist_idx = 0

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.output = QPlainTextEdit()
        self.output.setObjectName("CommandOutput")
        self.output.setReadOnly(True)
        self.output.setMaximumBlockCount(10000)
        lay.addWidget(self.output, 1)

        input_row = QFrame()
        row = QHBoxLayout(input_row)
        row.setContentsMargins(6, 2, 6, 2)
        row.setSpacing(4)

        self.prompt_lbl = QLabel(">>")
        self.prompt_lbl.setFont(QFont("Cascadia Code", 11, QFont.Weight.Bold))
        self.prompt_lbl.setStyleSheet("color: #0076A8;")
        row.addWidget(self.prompt_lbl)

        self.input = QLineEdit()
        self.input.setObjectName("CommandInput")
        self.input.setPlaceholderText("Enter MATLAB / GNU Octave command (e.g. A = magic(4), simulink, out = sim('mwe_dc_motor'))")
        self.input.returnPressed.connect(self._on_return)
        self.input.installEventFilter(self)
        row.addWidget(self.input, 1)

        lay.addWidget(input_row)

    def set_history(self, cmds: list[str]) -> None:
        self._history = list(cmds)
        self._hist_idx = len(self._history)

    def append_banner(self, text: str) -> None:
        self._append_colored(text, "#0076A8", bold=True)

    def append_command(self, cmd: str) -> None:
        self._append_colored(f">> {cmd}\n", "#005B82", bold=True)

    def append_output(self, text: str, is_error: bool = False) -> None:
        if is_error:
            self._append_colored(text, "#C62828", bold=False)
        else:
            cur = self.output.textCursor()
            cur.movePosition(QTextCursor.MoveOperation.End)
            cur.setCharFormat(QTextCharFormat())
            cur.insertText(text)
            self.output.setTextCursor(cur)
            self.output.ensureCursorVisible()

    def _append_colored(self, text: str, color: str, bold: bool = False) -> None:
        cur = self.output.textCursor()
        cur.movePosition(QTextCursor.MoveOperation.End)
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(color))
        if bold:
            fmt.setFontWeight(QFont.Weight.Bold)
        cur.setCharFormat(fmt)
        cur.insertText(text)
        self.output.setTextCursor(cur)
        self.output.ensureCursorVisible()

    def clear_console(self) -> None:
        self.output.clear()

    def _on_return(self) -> None:
        cmd = self.input.text().strip()
        self.input.clear()
        if not cmd:
            self.append_command("")
            return
        self._history.append(cmd)
        self._hist_idx = len(self._history)
        self.append_command(cmd)
        self.command_submitted.emit(cmd)

    def apply_completions(self, prefix: str, matches: list[str]) -> None:
        if not matches:
            return
        if len(matches) == 1:
            txt = self.input.text()
            if txt.endswith(prefix):
                self.input.setText(txt[: -len(prefix)] + matches[0])
        else:
            common = os.path.commonprefix(matches)
            txt = self.input.text()
            if len(common) > len(prefix) and txt.endswith(prefix):
                self.input.setText(txt[: -len(prefix)] + common)
            self.append_output("  ".join(matches[:20]) + "\n", False)

    def eventFilter(self, obj, event) -> bool:
        if obj is self.input and event.type() == event.Type.KeyPress:
            key = event.key()
            if key == Qt.Key.Key_Up and self._history:
                self._hist_idx = max(0, self._hist_idx - 1)
                self.input.setText(self._history[self._hist_idx])
                return True
            if key == Qt.Key.Key_Down and self._history:
                self._hist_idx = min(len(self._history), self._hist_idx + 1)
                self.input.setText(self._history[self._hist_idx] if self._hist_idx < len(self._history) else "")
                return True
            if key == Qt.Key.Key_Tab:
                txt = self.input.text()
                m = re.search(r"([A-Za-z_][A-Za-z0-9_]*)$", txt)
                if m:
                    self.completion_requested.emit(m.group(1))
                return True
        return super().eventFilter(obj, event)


class WorkspacePanel(QWidget):
    """MATLAB Workspace Browser with live variable types, preview, selection, and actions."""

    variable_activated = pyqtSignal(str)
    selection_changed = pyqtSignal(list)  # list of selected variable dicts
    command_requested = pyqtSignal(str)
    push_to_simulink_requested = pyqtSignal(list)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._vars: list[dict[str, Any]] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)

        self.filter_box = QLineEdit()
        self.filter_box.setPlaceholderText("Filter workspace variables...")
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
        hdr.resizeSection(0, 95)
        hdr.resizeSection(1, 115)
        hdr.resizeSection(2, 58)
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
            item = QTreeWidgetItem([
                name,
                str(v.get("value_preview", "")),
                sz_s,
                str(v.get("class", "")),
                str(v.get("min_val", "")),
                str(v.get("max_val", "")),
            ])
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
            a_open = QAction(f"Open '{names[0]}' in Variable Editor", self)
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
        a_push = QAction("Push to Simulink (OctaLink) Model Workspace", self)
        a_push.triggered.connect(lambda: self.push_to_simulink_requested.emit(sel))
        menu.addAction(a_push)
        menu.addSeparator()
        a_del = QAction("Delete (clear)", self)
        a_del.triggered.connect(lambda: self.command_requested.emit("clear " + " ".join(names)))
        menu.addAction(a_del)
        menu.exec(self.tree.viewport().mapToGlobal(pos))


class VariableEditorWidget(QWidget):
    """MATLAB-style spreadsheet Variable Editor with live write-back to Octave."""

    cell_edited = pyqtSignal(str, int, int, str)  # (varname, row1, col1, new_expr)
    refresh_requested = pyqtSignal(str)

    def __init__(self, varname: str, data: dict[str, Any], parent=None) -> None:
        super().__init__(parent)
        self.varname = varname
        self._loading = False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(4)

        bar = QHBoxLayout()
        sz = "x".join(str(x) for x in data.get("size", []))
        self.info_lbl = QLabel(f"<b>{varname}</b> — {sz} {data.get('class', '')}")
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
    """MATLAB Current Folder browser with path sync and file-type actions."""

    file_activated = pyqtSignal(Path)
    folder_changed = pyqtSignal(Path)
    run_file_requested = pyqtSignal(Path)
    compile_file_requested = pyqtSignal(Path, str)  # (path, mode: 'build' | 'emit-c')

    def __init__(self, initial_dir: Path, parent=None) -> None:
        super().__init__(parent)
        self._current_dir = initial_dir.resolve()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)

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
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._context_menu)
        lay.addWidget(self.tree, 1)

    def set_directory(self, path: Path) -> None:
        resolved = path.resolve()
        if resolved.is_dir():
            self._current_dir = resolved
            self.model.setRootPath(str(resolved))
            self.tree.setRootIndex(self.model.index(str(resolved)))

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
                a_run = QAction("Run Script", self)
                a_run.triggered.connect(lambda: self.run_file_requested.emit(p))
                menu.addAction(a_run)
                menu.addSeparator()
                a_mcc = QAction("Compile to Native Executable (octc / mcc)", self)
                a_mcc.triggered.connect(lambda: self.compile_file_requested.emit(p, "build"))
                menu.addAction(a_mcc)
                a_cg = QAction("Generate Standalone C11 (octc / codegen)", self)
                a_cg.triggered.connect(lambda: self.compile_file_requested.emit(p, "emit-c"))
                menu.addAction(a_cg)
        elif p.is_dir():
            a_cd = QAction("Set as Current Folder", self)
            a_cd.triggered.connect(lambda: (self.set_directory(p), self.folder_changed.emit(p)))
            menu.addAction(a_cd)
        menu.exec(self.tree.viewport().mapToGlobal(pos))


class CommandHistoryPanel(QWidget):
    """MATLAB Command History panel with timestamps, search, re-run, and Create Script."""

    command_activated = pyqtSignal(str)
    create_script_requested = pyqtSignal(str)

    def __init__(self, history_file: Path, parent=None) -> None:
        super().__init__(parent)
        self.history_file = history_file
        self._entries: list[dict[str, str]] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)

        self.filter_box = QLineEdit()
        self.filter_box.setPlaceholderText("Search command history...")
        self.filter_box.textChanged.connect(self._render)
        lay.addWidget(self.filter_box)

        self.list_widget = QListWidget()
        self.list_widget.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list_widget.itemDoubleClicked.connect(lambda it: self.command_activated.emit(it.data(Qt.ItemDataRole.UserRole)))
        self.list_widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list_widget.customContextMenuRequested.connect(self._context_menu)
        lay.addWidget(self.list_widget, 1)

        self._load()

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
            "ts": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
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
        for e in self._entries:
            cmd = e.get("cmd", "")
            if needle and needle not in cmd.lower():
                continue
            item = QListWidgetItem(cmd)
            item.setData(Qt.ItemDataRole.UserRole, cmd)
            item.setToolTip(e.get("ts", ""))
            self.list_widget.addItem(item)
        self.list_widget.scrollToBottom()

    def _context_menu(self, pos) -> None:
        items = self.list_widget.selectedItems()
        if not items:
            return
        cmds = [it.data(Qt.ItemDataRole.UserRole) for it in items]
        menu = QMenu(self)
        a_run = QAction("Evaluate Selection", self)
        a_run.triggered.connect(lambda: self.command_activated.emit("\n".join(cmds)))
        menu.addAction(a_run)
        a_script = QAction("Create Script (.m)", self)
        a_script.triggered.connect(lambda: self.create_script_requested.emit("\n".join(cmds) + "\n"))
        menu.addAction(a_script)
        menu.exec(self.list_widget.viewport().mapToGlobal(pos))


class FigureViewerWidget(QWidget):
    """Docked MATLAB-style Figure tab with zoom, fit, and PNG/SVG/PDF export."""

    export_requested = pyqtSignal(int, str)  # (handle, filename)

    def __init__(self, handle: int, title: str, png_path: str, parent=None) -> None:
        super().__init__(parent)
        self.handle = handle
        self._png_path = png_path
        self._zoom = 1.0
        self._orig_pix = QPixmap(png_path) if png_path else QPixmap()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)

        tb = QHBoxLayout()
        self.title_lbl = QLabel(f"<b>Figure {handle}</b>" + (f" — {title}" if title else ""))
        tb.addWidget(self.title_lbl)
        tb.addStretch()
        for text, fn in (
            ("Zoom +", lambda: self._set_zoom(self._zoom * 1.25)),
            ("Zoom −", lambda: self._set_zoom(self._zoom / 1.25)),
            ("100%", lambda: self._set_zoom(1.0)),
            ("Export...", self._export),
        ):
            btn = QToolButton()
            btn.setText(text)
            btn.clicked.connect(fn)
            tb.addWidget(btn)
        lay.addLayout(tb)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.img_lbl = QLabel()
        self.img_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.scroll.setWidget(self.img_lbl)
        lay.addWidget(self.scroll, 1)

        self._render_pixmap()

    def update_figure(self, title: str, png_path: str) -> None:
        self._png_path = png_path
        self._orig_pix = QPixmap(png_path) if png_path else QPixmap()
        self.title_lbl.setText(f"<b>Figure {self.handle}</b>" + (f" — {title}" if title else ""))
        self._render_pixmap()

    def _set_zoom(self, z: float) -> None:
        self._zoom = max(0.25, min(4.0, z))
        self._render_pixmap()

    def _render_pixmap(self) -> None:
        if self._orig_pix.isNull():
            self.img_lbl.setText("Figure rendering unavailable.")
            return
        base_w = min(self._orig_pix.width(), 580)
        w = max(120, int(base_w * self._zoom))
        scaled = self._orig_pix.scaledToWidth(w, Qt.TransformationMode.SmoothTransformation)
        self.img_lbl.setPixmap(scaled)

    def _export(self) -> None:
        fname, _ = QFileDialog.getSaveFileName(
            self,
            f"Export Figure {self.handle}",
            f"figure_{self.handle}.png",
            "PNG Image (*.png);;SVG Vector (*.svg);;PDF Document (*.pdf)",
        )
        if fname:
            self.export_requested.emit(self.handle, fname)
