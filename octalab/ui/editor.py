# SPDX-License-Identifier: GPL-3.0-or-later
"""MATLAB-style Code Editor (.m) and Live Script Editor (.omlx).

Features:
- Full MATLAB/Octave syntax highlighting + %% section bands
- Line numbers + interactive clickable Breakpoint gutter
- Run File (F5), Run Section (Ctrl+Enter), Comment/Uncomment (Ctrl+R / Ctrl+T)
- Live Editor (.omlx) alternating Markdown text blocks and executable Octave
  code cells with inline text outputs and inline rendered figures, plus export
  to plain .m script or standalone HTML report.
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any

from PyQt6.QtCore import QRect, QSize, Qt, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QFont,
    QPainter,
    QPixmap,
    QSyntaxHighlighter,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextFormat,
)
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)


MATLAB_KEYWORDS = {
    "break", "case", "catch", "classdef", "continue", "else", "elseif", "end",
    "endfor", "endfunction", "endif", "endswitch", "endwhile", "end_try_catch",
    "end_unwind_protect", "for", "function", "global", "if", "otherwise",
    "parfor", "persistent", "return", "spmd", "switch", "try", "unwind_protect",
    "unwind_protect_cleanup", "while", "methods", "properties", "events", "arguments",
}

MATLAB_BUILTINS = {
    "abs", "all", "any", "bode", "bounds", "ceil", "cell", "clc", "clear", "clip",
    "close", "cos", "diag", "disp", "eig", "eye", "fft", "figure", "find", "floor",
    "fprintf", "get_param", "grid", "hold", "ifft", "imag", "impulse", "inv",
    "legend", "length", "linspace", "load", "log", "log10", "logspace", "lqr",
    "magic", "max", "mean", "median", "meshgrid", "min", "nexttile", "norm",
    "normalize", "numel", "nyquist", "ode45", "ones", "open_system", "openvar",
    "pkg", "plot", "plot3", "polyval", "polyfit", "rand", "randn", "readmatrix",
    "real", "rescale", "reshape", "save", "scatter", "set_param", "sgtitle",
    "sim", "simulink", "sin", "size", "solve", "sort", "sprintf", "sqrt", "ss",
    "std", "step", "struct", "subplot", "sum", "surf", "svd", "syms", "tan",
    "tf", "tiledlayout", "title", "whos", "writematrix", "xlabel", "xline",
    "ylabel", "yline", "zeros", "zlabel",
}


class MatlabHighlighter(QSyntaxHighlighter):
    """Authentic MATLAB syntax highlighting including %% section headers."""

    def __init__(self, document, dark: bool = False) -> None:
        super().__init__(document)
        self._dark = dark
        self._build_rules()

    def set_dark(self, dark: bool) -> None:
        self._dark = dark
        self._build_rules()
        self.rehighlight()

    def _fmt(self, color: str, bold: bool = False, italic: bool = False) -> QTextCharFormat:
        f = QTextCharFormat()
        f.setForeground(QColor(color))
        if bold:
            f.setFontWeight(QFont.Weight.Bold)
        if italic:
            f.setFontItalic(True)
        return f

    def _build_rules(self) -> None:
        if self._dark:
            kw_c, bi_c, num_c, str_c, cmt_c, sec_c = (
                "#569CD6", "#4EC9B0", "#B5CEA8", "#CE9178", "#6A9955", "#DCDCAA"
            )
        else:
            kw_c, bi_c, num_c, str_c, cmt_c, sec_c = (
                "#0000FF", "#007070", "#990073", "#A020F0", "#228B22", "#005B82"
            )

        self.fmt_keyword = self._fmt(kw_c, bold=True)
        self.fmt_builtin = self._fmt(bi_c)
        self.fmt_number = self._fmt(num_c)
        self.fmt_string = self._fmt(str_c)
        self.fmt_comment = self._fmt(cmt_c, italic=True)
        self.fmt_section = self._fmt(sec_c, bold=True)

        kw_pat = r"\b(?:" + "|".join(sorted(MATLAB_KEYWORDS)) + r")\b"
        bi_pat = r"\b(?:" + "|".join(sorted(MATLAB_BUILTINS)) + r")\b"

        self.rules: list[tuple[re.Pattern[str], QTextCharFormat]] = [
            (re.compile(kw_pat), self.fmt_keyword),
            (re.compile(bi_pat), self.fmt_builtin),
            (re.compile(r"\b\d+(?:\.\d+)?(?:[eEdD][+-]?\d+)?[ij]?\b"), self.fmt_number),
            (re.compile(r'"[^"\n]*"'), self.fmt_string),
            (re.compile(r"(?<![\w\)\]\.])'(?:''|[^'\n])*'"), self.fmt_string),
        ]
        self.section_re = re.compile(r"^\s*%%.*$")
        self.comment_re = re.compile(r"(%[^\n]*|#[^\n]*)")

    def highlightBlock(self, text: str) -> None:
        if self.section_re.match(text):
            self.setFormat(0, len(text), self.fmt_section)
            return
        for rx, fmt in self.rules:
            for m in rx.finditer(text):
                self.setFormat(m.start(), m.end() - m.start(), fmt)
        # Comment outside string
        in_sq = False
        in_dq = False
        for i, ch in enumerate(text):
            if ch == "'" and not in_dq:
                # Ignore transpose immediately after identifier/bracket
                if not in_sq and i > 0 and (text[i - 1].isalnum() or text[i - 1] in ")]}"):
                    continue
                in_sq = not in_sq
            elif ch == '"' and not in_sq:
                in_dq = not in_dq
            elif ch == "%" and not in_sq and not in_dq:
                self.setFormat(i, len(text) - i, self.fmt_comment)
                break


MODELICA_KEYWORDS = {
    "algorithm", "and", "annotation", "assert", "block", "break", "class", "connect", "connector", "constant",
    "constrainedby", "der", "discrete", "each", "else", "elseif", "elsewhen", "encapsulated", "end", "enumeration",
    "equation", "expandable", "extends", "external", "false", "final", "flow", "for", "function", "if", "import",
    "impure", "in", "initial", "inner", "input", "loop", "model", "not", "operator", "or", "outer", "output",
    "package", "parameter", "partial", "protected", "public", "pure", "record", "redeclare", "replaceable",
    "return", "stream", "then", "true", "type", "when", "while", "within",
}

MODELICA_BUILTINS = {
    "Real", "Integer", "Boolean", "String", "time", "abs", "sign", "sqrt", "sin", "cos", "tan", "asin", "acos", "atan",
    "atan2", "sinh", "cosh", "tanh", "exp", "log", "log10", "div", "mod", "rem", "ceil", "floor", "integer", "pre",
    "edge", "change", "sample", "reinit", "delay", "noEvent", "smooth", "homotopy", "semiLinear", "terminate",
    "terminal", "size", "zeros", "ones", "fill", "sum", "product", "min", "max", "transpose", "cardinality",
}


class ModelicaHighlighter(MatlabHighlighter):
    """Modelica: // and /* */ comments, strings and 'quoted names', keywords, types and built-in operators."""

    _token = re.compile(
        r"""//.*|/\*|"(?:\\.|[^"\\])*("?)|'(?:\\.|[^'\\])*'|\b\d+(?:\.\d*)?(?:[eE][+-]?\d+)?|[A-Za-z_]\w*"""
    )
    _IN_COMMENT, _IN_STRING = 1, 2

    def highlightBlock(self, text: str) -> None:
        self.setCurrentBlockState(0)
        pos = 0
        if self.previousBlockState() == self._IN_COMMENT:
            pos = self._comment(text, 0, 0)
        elif self.previousBlockState() == self._IN_STRING:
            pos = self._string(text, 0, re.match(r'(?:\\.|[^"\\])*("?)', text))
        while pos < len(text):
            m = self._token.search(text, pos)
            if m is None:
                return
            word, start, pos = m.group(), m.start(), m.end()
            if word == "/*":
                pos = self._comment(text, start, pos)
            elif word.startswith("//"):
                self.setFormat(start, pos - start, self.fmt_comment)
            elif word.startswith('"'):
                pos = self._string(text, start, m)
            elif word[0].isdigit():
                self.setFormat(start, pos - start, self.fmt_number)
            elif word in MODELICA_KEYWORDS:
                self.setFormat(start, pos - start, self.fmt_keyword)
            elif word in MODELICA_BUILTINS:
                self.setFormat(start, pos - start, self.fmt_builtin)

    def _comment(self, text: str, start: int, search_from: int) -> int:
        end = text.find("*/", search_from)
        if end < 0:
            self.setCurrentBlockState(self._IN_COMMENT)
            end = len(text)
        else:
            end += 2
        self.setFormat(start, end - start, self.fmt_comment)
        return end

    def _string(self, text: str, start: int, match: re.Match[str]) -> int:
        if not match.group(1):  # no closing quote: Modelica strings may span lines
            self.setCurrentBlockState(self._IN_STRING)
        self.setFormat(start, match.end() - start, self.fmt_string)
        return match.end()


EES_KEYWORDS = {
    "DUPLICATE", "END", "FUNCTION", "PROCEDURE", "SUBPROGRAM", "MODULE",
    "CALL", "IF", "THEN", "ELSE", "ENDIF", "REPEAT", "UNTIL", "GOTO", "SUM", "PRODUCT",
}
EES_BUILTINS = {
    "Enthalpy", "Entropy", "Temperature", "Pressure", "Volume", "Density", "Quality",
    "IntEnergy", "Cp", "Cv", "Viscosity", "Conductivity", "Prandtl", "Exergy", "Phase$",
    "P_sat", "T_sat", "HumRat", "RelHum", "WetBulb", "DewPoint", "CONVERT", "CONVERTTEMP",
    "Integral", "PD", "LAP", "DIV", "DIV_GRAD", "Moody_f", "LMTD",
}


class EesHighlighter(MatlabHighlighter):
    """EES / LibreSolvE: { ... } and \" ... \" comments, $directives, [units], keywords & thermo calls."""

    _token = re.compile(
        r"""\{[^}]*\}|"[^"]*"|\$[A-Za-z_]\w*|\[[^\]]+\]|'[^']*'|\b\d+(?:\.\d*)?(?:[eE][+-]?\d+)?|[A-Za-z_]\w*\$?"""
    )

    def highlightBlock(self, text: str) -> None:
        self.setCurrentBlockState(0)
        for m in self._token.finditer(text):
            word, start, length = m.group(), m.start(), m.end() - m.start()
            if word.startswith("{") or word.startswith('"'):
                self.setFormat(start, length, self.fmt_comment)
            elif word.startswith("$"):
                self.setFormat(start, length, self.fmt_keyword)
            elif word.startswith("'"):
                self.setFormat(start, length, self.fmt_string)
            elif word.startswith("["):
                self.setFormat(start, length, self.fmt_builtin)
            elif word[0].isdigit():
                self.setFormat(start, length, self.fmt_number)
            elif word.upper() in EES_KEYWORDS:
                self.setFormat(start, length, self.fmt_keyword)
            elif word in EES_BUILTINS:
                self.setFormat(start, length, self.fmt_builtin)


class _LineNumberGutter(QWidget):
    def __init__(self, editor: "MatlabCodeEditor") -> None:
        super().__init__(editor)
        self._editor = editor

    def sizeHint(self) -> QSize:
        return QSize(self._editor.gutter_width(), 0)

    def paintEvent(self, event) -> None:
        self._editor.paint_gutter(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            line = self._editor.line_at_y(int(event.position().y()))
            if line >= 1:
                self._editor.toggle_breakpoint(line)


class MatlabCodeEditor(QPlainTextEdit):
    """MATLAB-style .m script editor with breakpoints, %% section runner, and shortcuts."""

    run_requested = pyqtSignal(str)
    run_section_requested = pyqtSignal(str)
    breakpoints_changed = pyqtSignal(object, set)
    modified_changed = pyqtSignal(bool)
    comment_mark = "%"

    def __init__(self, file_path: Path | None = None, dark: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.file_path: Path | None = file_path
        self._dark = dark
        self.breakpoints: set[int] = set()

        font = QFont("Cascadia Code", 10)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.setFont(font)
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)

        self.highlighter = self._make_highlighter(dark)
        self._gutter = _LineNumberGutter(self)

        self.blockCountChanged.connect(self._update_gutter_width)
        self.updateRequest.connect(self._update_gutter)
        self.cursorPositionChanged.connect(self._highlight_current_section)
        self.document().modificationChanged.connect(self.modified_changed.emit)

        self._update_gutter_width(0)
        self._build_code_analyzer_badge()
        self.textChanged.connect(self._run_code_analyzer)
        self.apply_theme(dark)
        self._run_code_analyzer()

    def _make_highlighter(self, dark: bool) -> MatlabHighlighter:
        return MatlabHighlighter(self.document(), dark=dark)

    def _build_code_analyzer_badge(self) -> None:
        self._analyzer_btn = QPushButton("✓", self)
        self._analyzer_btn.setFixedSize(22, 22)
        self._analyzer_btn.setToolTip("Code Analyzer: No warnings or errors found.")
        self._analyzer_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._analyzer_btn.setStyleSheet(
            "QPushButton { background: #2E9E44; color: #FFFFFF; border: 0; border-radius: 3px; font-weight: 700; font-size: 11px; }"
        )
        self._analyzer_warnings: list[tuple[int, str]] = []
        self._analyzer_btn.clicked.connect(self._jump_next_warning)

    def analyze_code(self) -> list[tuple[int, str]]:
        """Lightweight MATLAB m-lint style static analyzer."""
        warnings: list[tuple[int, str]] = []
        lines = self.toPlainText().splitlines()
        depth = 0
        open_kw = re.compile(r"^\s*(?:if|for|while|switch|try|function|parfor|spmd|classdef)\b")
        close_kw = re.compile(r"^\s*(?:end|endif|endfor|endwhile|endswitch|endfunction|end_try_catch)\b")
        for idx, raw in enumerate(lines, 1):
            code = raw.split("%", 1)[0].split("#", 1)[0].strip()
            if not code:
                continue
            if open_kw.match(code):
                depth += 1
            if close_kw.match(code) or re.search(r";\s*(?:end|endif|endfor|endwhile)\b", code):
                depth -= 1
            if re.match(r"^\s*(?:if|elseif|while)\b.*(?<![<>~=])=(?!=)", code):
                warnings.append((idx, "Possible assignment '=' inside conditional; did you mean '=='?"))
            if re.match(r"^[A-Za-z_]\w*\s*=\s*[^=]", code) and not code.endswith((";", "...", ",")) and not open_kw.match(code):
                warnings.append((idx, "Terminate statement with semicolon ';' to suppress output."))
        if depth > 0:
            warnings.append((max(1, len(lines)), f"Missing {depth} closing 'end' statement(s)."))
        elif depth < 0:
            warnings.append((max(1, len(lines)), f"Extra {-depth} unexpected 'end' statement(s)."))
        return warnings

    def _run_code_analyzer(self) -> None:
        self._analyzer_warnings = self.analyze_code()
        if not self._analyzer_warnings:
            self._analyzer_btn.setText("✓")
            self._analyzer_btn.setStyleSheet(
                "QPushButton { background: #2E9E44; color: #FFFFFF; border: 0; border-radius: 3px; font-weight: 700; font-size: 11px; }"
            )
            self._analyzer_btn.setToolTip("Code Analyzer: No warnings or errors found.")
        else:
            has_err = any("Missing" in m or "Extra" in m for _, m in self._analyzer_warnings)
            color = "#D32F2F" if has_err else "#E67E22"
            self._analyzer_btn.setText(str(len(self._analyzer_warnings)))
            self._analyzer_btn.setStyleSheet(
                f"QPushButton {{ background: {color}; color: #FFFFFF; border: 0; border-radius: 3px; font-weight: 700; font-size: 10px; }}"
            )
            tip = "\n".join(f"Line {ln}: {msg}" for ln, msg in self._analyzer_warnings[:12])
            self._analyzer_btn.setToolTip(f"Code Analyzer ({len(self._analyzer_warnings)} message(s)):\n{tip}")

    def _jump_next_warning(self) -> None:
        if not self._analyzer_warnings:
            return
        cur_line = self.textCursor().blockNumber() + 1
        for ln, _ in self._analyzer_warnings:
            if ln > cur_line:
                self.goto_line(ln)
                return
        self.goto_line(self._analyzer_warnings[0][0])

    def apply_theme(self, dark: bool) -> None:
        self._dark = dark
        self.highlighter.set_dark(dark)
        if dark:
            self.setStyleSheet("QPlainTextEdit { background: #14171C; color: #E6EDF3; border: 0; }")
        else:
            self.setStyleSheet("QPlainTextEdit { background: #FFFFFF; color: #102A43; border: 0; }")
        self._highlight_current_section()
        self._gutter.update()

    def gutter_width(self) -> int:
        digits = max(3, len(str(max(1, self.blockCount()))))
        return 26 + self.fontMetrics().horizontalAdvance("9") * digits

    def _update_gutter_width(self, _count: int) -> None:
        self.setViewportMargins(self.gutter_width(), 0, 0, 0)

    def _update_gutter(self, rect: QRect, dy: int) -> None:
        if dy:
            self._gutter.scroll(0, dy)
        else:
            self._gutter.update(0, rect.y(), self._gutter.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self._update_gutter_width(0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        cr = self.contentsRect()
        self._gutter.setGeometry(QRect(cr.left(), cr.top(), self.gutter_width(), cr.height()))
        if hasattr(self, "_analyzer_btn"):
            sb_w = self.verticalScrollBar().width() if self.verticalScrollBar().isVisible() else 0
            self._analyzer_btn.move(cr.right() - sb_w - 28, cr.top() + 6)

    def line_at_y(self, y: int) -> int:
        block = self.firstVisibleBlock()
        top = int(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        while block.isValid():
            bottom = top + int(self.blockBoundingRect(block).height())
            if top <= y <= bottom:
                return block.blockNumber() + 1
            block = block.next()
            top = bottom
        return -1

    def toggle_breakpoint(self, line: int) -> None:
        if line in self.breakpoints:
            self.breakpoints.remove(line)
        else:
            self.breakpoints.add(line)
        self._gutter.update()
        self.breakpoints_changed.emit(self.file_path, set(self.breakpoints))

    def clear_breakpoints(self) -> None:
        self.breakpoints.clear()
        self._gutter.update()
        self.breakpoints_changed.emit(self.file_path, set())

    def paint_gutter(self, event) -> None:
        painter = QPainter(self._gutter)
        bg = QColor("#1D2128") if self._dark else QColor("#F3F5F7")
        fg = QColor("#6E7681") if self._dark else QColor("#7B8794")
        painter.fillRect(event.rect(), bg)

        block = self.firstVisibleBlock()
        block_num = block.blockNumber()
        top = int(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + int(self.blockBoundingRect(block).height())

        sec_s, sec_e = self.current_section_range()
        has_sections = any(ln.lstrip().startswith("%%") for ln in self.toPlainText().splitlines())
        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                line_no = block_num + 1
                if has_sections and sec_s <= block_num <= sec_e:
                    painter.fillRect(0, top, 3, self.fontMetrics().height(), QColor("#0076A8"))
                if line_no in self.breakpoints:
                    painter.setBrush(QColor("#D32F2F"))
                    painter.setPen(Qt.PenStyle.NoPen)
                    r = 5
                    cy = top + self.fontMetrics().height() // 2
                    painter.drawEllipse(6, cy - r, 2 * r, 2 * r)
                painter.setPen(fg)
                painter.drawText(
                    0,
                    top,
                    self._gutter.width() - 6,
                    self.fontMetrics().height(),
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    str(line_no),
                )
            block = block.next()
            top = bottom
            bottom = top + int(self.blockBoundingRect(block).height())
            block_num += 1

    def current_section_range(self) -> tuple[int, int]:
        """Return 0-based (start_line, end_line) inclusive for the %% section containing the cursor."""
        lines = self.toPlainText().splitlines()
        if not lines:
            return (0, 0)
        cur = self.textCursor().blockNumber()
        start = 0
        for i in range(cur, -1, -1):
            if lines[i].lstrip().startswith("%%"):
                start = i
                break
        end = len(lines) - 1
        for i in range(cur + 1, len(lines)):
            if lines[i].lstrip().startswith("%%"):
                end = i - 1
                break
        return (start, end)

    def current_section_code(self) -> str:
        lines = self.toPlainText().splitlines()
        if not lines:
            return ""
        s, e = self.current_section_range()
        return "\n".join(lines[s : e + 1])

    def _highlight_current_section(self) -> None:
        selections: list[QTextEdit.ExtraSelection] = []
        s, e = self.current_section_range()
        has_sections = any(ln.lstrip().startswith("%%") for ln in self.toPlainText().splitlines())
        if has_sections:
            sec_bg = QColor("#1F2630") if self._dark else QColor("#FFFDF0")
            for ln in range(s, e + 1):
                blk = self.document().findBlockByNumber(ln)
                if blk.isValid():
                    sel = QTextEdit.ExtraSelection()
                    sel.format.setBackground(sec_bg)
                    sel.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
                    cur = QTextCursor(blk)
                    sel.cursor = cur
                    selections.append(sel)

        cur_sel = QTextEdit.ExtraSelection()
        cur_bg = QColor("#252C38") if self._dark else QColor("#EBF4FC")
        cur_sel.format.setBackground(cur_bg)
        cur_sel.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
        cur_sel.cursor = self.textCursor()
        cur_sel.cursor.clearSelection()
        selections.append(cur_sel)
        self.setExtraSelections(selections)

    def comment_selection(self, uncomment: bool = False) -> None:
        cur = self.textCursor()
        start = cur.selectionStart()
        end = cur.selectionEnd()
        cur.setPosition(start)
        first_blk = cur.blockNumber()
        cur.setPosition(end)
        last_blk = cur.blockNumber()

        cur.beginEditBlock()
        for bno in range(first_blk, last_blk + 1):
            blk = self.document().findBlockByNumber(bno)
            c = QTextCursor(blk)
            txt = blk.text()
            if uncomment:
                m = re.match(rf"^(\s*){self.comment_mark}\s?", txt)
                if m:
                    c.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.MoveAnchor, len(m.group(1)))
                    c.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor, len(m.group(0)) - len(m.group(1)))
                    c.removeSelectedText()
            else:
                c.insertText(f"{self.comment_mark} ")
        cur.endEditBlock()

    def goto_line(self, line_no: int) -> None:
        blk = self.document().findBlockByNumber(max(0, line_no - 1))
        if blk.isValid():
            cur = QTextCursor(blk)
            self.setTextCursor(cur)
            self.centerCursor()

    def keyPressEvent(self, event) -> None:
        mods = event.modifiers()
        key = event.key()
        if key == Qt.Key.Key_F5:
            self.run_requested.emit(self.toPlainText())
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and (mods & Qt.KeyboardModifier.ControlModifier):
            self.run_section_requested.emit(self.current_section_code())
            return
        if key == Qt.Key.Key_R and (mods & Qt.KeyboardModifier.ControlModifier):
            self.comment_selection(uncomment=False)
            return
        if key == Qt.Key.Key_T and (mods & Qt.KeyboardModifier.ControlModifier):
            self.comment_selection(uncomment=True)
            return
        if key == Qt.Key.Key_Tab:
            self.insertPlainText("    ")
            return
        super().keyPressEvent(event)


class ModelicaCodeEditor(MatlabCodeEditor):
    """Editor tab for a Modelica model (.mo). F5 compiles and simulates it; there are no breakpoints or sections."""

    comment_mark = "//"

    def _make_highlighter(self, dark: bool) -> MatlabHighlighter:
        return ModelicaHighlighter(self.document(), dark=dark)

    def _build_code_analyzer_badge(self) -> None:
        super()._build_code_analyzer_badge()
        self._analyzer_btn.hide()  # it knows MATLAB code only; the Modelica compiler reports the errors

    def analyze_code(self) -> list[tuple[int, str]]:
        return []

    def toggle_breakpoint(self, line: int) -> None:
        pass

    def current_section_range(self) -> tuple[int, int]:
        return (0, max(0, self.blockCount() - 1))

    def current_section_code(self) -> str:
        return self.toPlainText()


class EesCodeEditor(ModelicaCodeEditor):
    """Editor tab for a LibreSolvE / EES equation file (.lse / .ees). F5 solves it via solveees()."""

    comment_mark = "{}"

    def _make_highlighter(self, dark: bool) -> MatlabHighlighter:
        return EesHighlighter(self.document(), dark=dark)


class _LiveCellWidget(QFrame):
    """Single Markdown or executable Octave code cell inside a Live Script (.omlx)."""

    run_cell = pyqtSignal(object)
    delete_cell = pyqtSignal(object)

    def __init__(self, cell_type: str, source: str = "", dark: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.cell_type = cell_type  # "code" or "markdown"
        self.last_output_text = ""
        self.last_figure_paths: list[str] = []

        self.setFrameShape(QFrame.Shape.StyledPanel)
        self._apply_frame_style(dark)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(4)

        hdr = QHBoxLayout()
        badge = QLabel("CODE CELL" if cell_type == "code" else "TEXT / MARKDOWN")
        badge.setStyleSheet(
            "font-size: 10px; font-weight: 700; color: #0076A8;"
            if cell_type == "code"
            else "font-size: 10px; font-weight: 700; color: #B45309;"
        )
        hdr.addWidget(badge)
        hdr.addStretch()

        if cell_type == "code":
            run_btn = QPushButton("▶ Run Cell")
            run_btn.setFixedHeight(22)
            run_btn.clicked.connect(lambda: self.run_cell.emit(self))
            hdr.addWidget(run_btn)
        else:
            self._preview_btn = QPushButton("Preview")
            self._preview_btn.setCheckable(True)
            self._preview_btn.setFixedHeight(22)
            self._preview_btn.toggled.connect(self._toggle_md_preview)
            hdr.addWidget(self._preview_btn)

        del_btn = QPushButton("✕")
        del_btn.setFixedSize(22, 22)
        del_btn.setToolTip("Delete cell")
        del_btn.clicked.connect(lambda: self.delete_cell.emit(self))
        hdr.addWidget(del_btn)
        lay.addLayout(hdr)

        self.editor = QPlainTextEdit()
        font = QFont("Cascadia Code" if cell_type == "code" else "Segoe UI", 10)
        self.editor.setFont(font)
        self.editor.setPlainText(source)
        self.editor.setMinimumHeight(64 if cell_type == "code" else 48)
        self.editor.setMaximumHeight(240)
        if cell_type == "code":
            self.highlighter = MatlabHighlighter(self.editor.document(), dark=dark)
        lay.addWidget(self.editor)

        self.md_view = QTextBrowser()
        self.md_view.setOpenExternalLinks(True)
        self.md_view.setMaximumHeight(180)
        self.md_view.hide()
        lay.addWidget(self.md_view)

        self.output_box = QPlainTextEdit()
        self.output_box.setReadOnly(True)
        self.output_box.setFont(QFont("Cascadia Code", 9))
        self.output_box.setMaximumHeight(160)
        self.output_box.setStyleSheet("background: #F7FAFC; color: #102A43; border: 1px solid #D9E2EC;")
        self.output_box.hide()
        lay.addWidget(self.output_box)

        self.figure_strip = QVBoxLayout()
        lay.addLayout(self.figure_strip)

    def _apply_frame_style(self, dark: bool) -> None:
        if dark:
            border = "#2D5A7B" if self.cell_type == "code" else "#6B4F1D"
            bg = "#1D2128" if self.cell_type == "code" else "#23201B"
        else:
            border = "#B8D4E8" if self.cell_type == "code" else "#E6D5A8"
            bg = "#FFFFFF" if self.cell_type == "code" else "#FFFDF5"
        self.setStyleSheet(f"_LiveCellWidget {{ background: {bg}; border: 1px solid {border}; border-radius: 4px; }}")

    def _toggle_md_preview(self, checked: bool) -> None:
        if checked:
            self.md_view.setMarkdown(self.editor.toPlainText())
            self.editor.hide()
            self.md_view.show()
            self._preview_btn.setText("Edit")
        else:
            self.md_view.hide()
            self.editor.show()
            self._preview_btn.setText("Preview")

    def set_result(self, text: str, is_error: bool, figures: list[dict[str, Any]]) -> None:
        self.last_output_text = text
        self.last_figure_paths = [f["png_path"] for f in figures if f.get("png_path")]
        if text.strip():
            self.output_box.setPlainText(text.rstrip())
            if is_error:
                self.output_box.setStyleSheet("background: #FFF5F5; color: #C53030; border: 1px solid #FEB2B2;")
            else:
                self.output_box.setStyleSheet("background: #F7FAFC; color: #102A43; border: 1px solid #D9E2EC;")
            self.output_box.show()
        else:
            self.output_box.hide()

        while self.figure_strip.count():
            item = self.figure_strip.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        for fig in figures:
            p = fig.get("png_path")
            if p and Path(p).is_file():
                lbl = QLabel()
                pix = QPixmap(p)
                if not pix.isNull():
                    if pix.width() > 640:
                        pix = pix.scaledToWidth(640, Qt.TransformationMode.SmoothTransformation)
                    lbl.setPixmap(pix)
                    lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                    self.figure_strip.addWidget(lbl)

    def clear_output(self) -> None:
        self.last_output_text = ""
        self.last_figure_paths = []
        self.output_box.clear()
        self.output_box.hide()
        while self.figure_strip.count():
            item = self.figure_strip.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def to_dict(self) -> dict[str, Any]:
        return {"type": self.cell_type, "source": self.editor.toPlainText()}


class LiveScriptEditor(QWidget):
    """MATLAB Live Script (.omlx) editor with inline text/plot outputs and .m/HTML export."""

    run_code_requested = pyqtSignal(str, object)  # (code, cell_widget)

    def __init__(self, file_path: Path | None = None, dark: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.file_path = file_path
        self._dark = dark
        self.cells: list[_LiveCellWidget] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        bar = QHBoxLayout()
        bar.setContentsMargins(8, 5, 8, 5)
        b_code = QPushButton("+ Code Cell")
        b_text = QPushButton("+ Text Cell")
        b_run_all = QPushButton("▶ Run All")
        b_run_all.setObjectName("PrimaryBtn")
        b_clear = QPushButton("Clear Outputs")
        b_code.clicked.connect(lambda: self.add_cell("code", ""))
        b_text.clicked.connect(lambda: self.add_cell("markdown", "## Section Title\n"))
        b_run_all.clicked.connect(self.run_all_cells)
        b_clear.clicked.connect(self.clear_all_outputs)
        for b in (b_code, b_text, b_run_all, b_clear):
            bar.addWidget(b)
        bar.addStretch()
        root.addLayout(bar)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self._container = QWidget()
        self._cells_layout = QVBoxLayout(self._container)
        self._cells_layout.setContentsMargins(12, 8, 12, 12)
        self._cells_layout.setSpacing(10)
        self._cells_layout.addStretch()
        scroll.setWidget(self._container)
        root.addWidget(scroll)

        if file_path and file_path.is_file():
            self.load_file(file_path)
        else:
            self.add_cell("markdown", "# OctaLab Live Script\nInteractive documentation, GNU Octave math, and inline figures.")
            self.add_cell(
                "code",
                "t = linspace(0, 2*pi, 200);\ny = exp(-0.25*t) .* sin(3*t);\nplot(t, y, 'LineWidth', 2); grid on;\ntitle('Damped Oscillation'); xlabel('Time (s)'); ylabel('Amplitude');",
            )

    def add_cell(self, cell_type: str, source: str = "") -> _LiveCellWidget:
        cell = _LiveCellWidget(cell_type, source, dark=self._dark)
        cell.run_cell.connect(lambda c: self.run_code_requested.emit(c.editor.toPlainText(), c))
        cell.delete_cell.connect(self._remove_cell)
        self.cells.append(cell)
        self._cells_layout.insertWidget(self._cells_layout.count() - 1, cell)
        return cell

    def _remove_cell(self, cell: _LiveCellWidget) -> None:
        if len(self.cells) <= 1:
            return
        self.cells.remove(cell)
        self._cells_layout.removeWidget(cell)
        cell.deleteLater()

    def run_all_cells(self) -> None:
        for cell in self.cells:
            if cell.cell_type == "code":
                self.run_code_requested.emit(cell.editor.toPlainText(), cell)

    def clear_all_outputs(self) -> None:
        for cell in self.cells:
            cell.clear_output()

    def save_file(self, path: Path) -> None:
        payload = {
            "format": "octalab-live-script",
            "version": 1,
            "cells": [c.to_dict() for c in self.cells],
        }
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        self.file_path = path

    def load_file(self, path: Path) -> None:
        data = json.loads(path.read_text(encoding="utf-8"))
        for c in list(self.cells):
            self._cells_layout.removeWidget(c)
            c.deleteLater()
        self.cells.clear()
        for entry in data.get("cells", []):
            self.add_cell(entry.get("type", "code"), entry.get("source", ""))
        self.file_path = path

    def export_to_m(self) -> str:
        blocks: list[str] = []
        for c in self.cells:
            src = c.editor.toPlainText().strip()
            if c.cell_type == "markdown":
                lines = [f"% {ln}" if i > 0 else f"%% {ln.lstrip('# ')}" for i, ln in enumerate(src.splitlines())]
                blocks.append("\n".join(lines))
            else:
                blocks.append(src)
        return "\n\n".join(blocks) + "\n"

    def export_to_html(self) -> str:
        parts = [
            "<!doctype html><html><head><meta charset='utf-8'><title>OctaLab Live Script</title>"
            "<style>body{font-family:Segoe UI,sans-serif;max-width:860px;margin:2rem auto;color:#1f2933;}"
            "pre{background:#f5f7fa;border:1px solid #d9e2ec;padding:10px;border-radius:4px;overflow:auto;}"
            ".out{background:#fff;border-left:3px solid #0076a8;padding:6px 10px;margin:6px 0;white-space:pre-wrap;font-family:monospace;}"
            "</style></head><body>"
        ]
        for c in self.cells:
            src = c.editor.toPlainText()
            if c.cell_type == "markdown":
                parts.append(f"<div><p>{html.escape(src).replace(chr(10), '<br>')}</p></div>")
            else:
                parts.append(f"<pre><code>{html.escape(src)}</code></pre>")
                if c.last_output_text.strip():
                    parts.append(f"<div class='out'>{html.escape(c.last_output_text)}</div>")
        parts.append("</body></html>")
        return "\n".join(parts)
