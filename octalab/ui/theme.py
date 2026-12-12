# SPDX-License-Identifier: GPL-3.0-or-later
"""Authentic MATLAB R2024b (Light) & R2025a (Dark) themes and vector SVG icon engine."""

from __future__ import annotations

from PyQt6.QtCore import QByteArray, QSize, Qt
from PyQt6.QtGui import QIcon, QPainter, QPixmap

try:
    from PyQt6.QtSvg import QSvgRenderer
    _HAS_SVG = True
except Exception:
    _HAS_SVG = False


MATLAB_LIGHT_QSS = """
QMainWindow, QDialog {
    background: #F0F0F0;
    color: #212121;
    font-family: 'Segoe UI', 'Helvetica Neue', Arial, sans-serif;
    font-size: 12px;
}
QWidget {
    font-family: 'Segoe UI', 'Helvetica Neue', Arial, sans-serif;
    font-size: 12px;
}
/* Quick Access / Top Strip */
QWidget#QatBar {
    background: #0076A8;
    color: #FFFFFF;
}
QWidget#QatBar QLabel {
    color: #FFFFFF;
    font-weight: 600;
}
QWidget#QatBar QToolButton {
    color: #FFFFFF;
    background: transparent;
    border: 1px solid transparent;
    border-radius: 3px;
    padding: 3px 6px;
}
QWidget#QatBar QToolButton:hover {
    background: rgba(255, 255, 255, 0.18);
    border-color: rgba(255, 255, 255, 0.3);
}
QWidget#QatBar QLineEdit {
    background: rgba(255, 255, 255, 0.94);
    color: #1F2933;
    border: 1px solid #005B82;
    border-radius: 3px;
    padding: 3px 8px;
}
/* MATLAB Toolstrip (Ribbon) */
QTabWidget#Toolstrip::pane {
    border: 0;
    border-bottom: 1px solid #C8C8C8;
    background: #F5F6F7;
}
QTabWidget#Toolstrip > QTabBar {
    background: #0076A8;
}
QTabWidget#Toolstrip > QTabBar::tab {
    background: transparent;
    color: #E3F2FA;
    font-weight: 600;
    font-size: 11px;
    letter-spacing: 0.4px;
    padding: 6px 16px;
    margin-right: 2px;
    border-top-left-radius: 3px;
    border-top-right-radius: 3px;
}
QTabWidget#Toolstrip > QTabBar::tab:hover {
    background: rgba(255, 255, 255, 0.15);
    color: #FFFFFF;
}
QTabWidget#Toolstrip > QTabBar::tab:selected {
    background: #F5F6F7;
    color: #005B82;
}
QFrame.RibbonSection {
    border: 0;
    border-right: 1px solid #D4D7DC;
    background: transparent;
    padding: 2px 6px;
}
QLabel.RibbonSectionTitle {
    color: #616E7C;
    font-size: 10px;
    font-weight: 600;
    letter-spacing: 0.4px;
}
QToolButton.RibbonLarge {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 3px;
    padding: 4px 8px;
    color: #1F2933;
    font-size: 11px;
}
QToolButton.RibbonLarge:hover {
    background: #DCEEFF;
    border-color: #80BCE6;
}
QToolButton.RibbonLarge:pressed {
    background: #C4E2FC;
}
QToolButton.RibbonLarge:disabled {
    color: #9AA5B1;
}
QToolButton.RibbonSmall {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 3px;
    padding: 3px 7px;
    color: #1F2933;
    font-size: 11px;
    text-align: left;
}
QToolButton.RibbonSmall:hover {
    background: #DCEEFF;
    border-color: #80BCE6;
}
QToolButton.RibbonSmall:disabled {
    color: #9AA5B1;
}
/* Current Folder Address Bar */
QFrame#AddressBar {
    background: #FAFAFA;
    border-bottom: 1px solid #D0D4D9;
    padding: 3px 6px;
}
QLineEdit {
    background: #FFFFFF;
    color: #212121;
    border: 1px solid #BDBDBD;
    border-radius: 2px;
    padding: 4px 6px;
}
QLineEdit:focus {
    border-color: #0076A8;
}
/* Dock Panels */
QDockWidget {
    titlebar-close-icon: none;
    font-weight: 600;
    color: #1F2933;
}
QDockWidget::title {
    background: #E4E7EB;
    color: #1F2933;
    padding: 5px 8px;
    border-bottom: 1px solid #CBD2D9;
    text-align: left;
}
/* Document & Figure Tabs */
QTabWidget#CenterTabs::pane {
    border: 1px solid #CBD2D9;
    background: #FFFFFF;
}
QTabWidget#CenterTabs > QTabBar::tab {
    background: #E8ECEF;
    color: #3E4C59;
    padding: 6px 12px;
    border: 1px solid #CBD2D9;
    border-bottom: 0;
    margin-right: 2px;
}
QTabWidget#CenterTabs > QTabBar::tab:selected {
    background: #FFFFFF;
    color: #005B82;
    font-weight: 600;
    border-top: 2px solid #0076A8;
}
/* Trees, Tables, Lists */
QTreeWidget, QTreeView, QTableWidget, QListWidget {
    background: #FFFFFF;
    alternate-background-color: #F7F9FB;
    color: #1F2933;
    border: 1px solid #D4D7DC;
    gridline-color: #E4E7EB;
    selection-background-color: #CCE4F7;
    selection-color: #102A43;
}
QHeaderView::section {
    background: #EDF0F3;
    color: #334E68;
    border: 0;
    border-right: 1px solid #D4D7DC;
    border-bottom: 1px solid #CBD2D9;
    padding: 4px 6px;
    font-weight: 600;
    font-size: 11px;
}
/* Command Window & Editor */
QPlainTextEdit#CommandOutput {
    background: #FFFFFF;
    color: #102A43;
    border: 0;
    font-family: 'Cascadia Code', 'Consolas', 'Courier New', monospace;
    font-size: 12px;
}
QLineEdit#CommandInput {
    background: #FFFFFF;
    color: #102A43;
    border: 0;
    border-top: 1px solid #E4E7EB;
    font-family: 'Cascadia Code', 'Consolas', 'Courier New', monospace;
    font-size: 12px;
    padding: 5px 6px;
}
QPushButton {
    background: #F5F6F7;
    color: #1F2933;
    border: 1px solid #BCCCDC;
    border-radius: 3px;
    padding: 5px 12px;
}
QPushButton:hover {
    background: #DCEEFF;
    border-color: #62B0E8;
}
QPushButton#PrimaryBtn {
    background: #0076A8;
    color: #FFFFFF;
    border-color: #005B82;
    font-weight: 600;
}
QPushButton#PrimaryBtn:hover {
    background: #005B82;
}
QStatusBar {
    background: #E8ECEF;
    color: #334E68;
    border-top: 1px solid #CBD2D9;
    font-size: 11px;
}
QSplitter::handle {
    background: #D4D7DC;
}
"""

MATLAB_DARK_QSS = """
QMainWindow, QDialog {
    background: #1B1E23;
    color: #E6EDF3;
    font-family: 'Segoe UI', 'Helvetica Neue', Arial, sans-serif;
    font-size: 12px;
}
QWidget {
    font-family: 'Segoe UI', 'Helvetica Neue', Arial, sans-serif;
    font-size: 12px;
    color: #E6EDF3;
}
QWidget#QatBar {
    background: #0D3B56;
    color: #FFFFFF;
}
QWidget#QatBar QLabel {
    color: #FFFFFF;
    font-weight: 600;
}
QWidget#QatBar QToolButton {
    color: #E6EDF3;
    background: transparent;
    border: 1px solid transparent;
    border-radius: 3px;
    padding: 3px 6px;
}
QWidget#QatBar QToolButton:hover {
    background: rgba(255, 255, 255, 0.14);
}
QWidget#QatBar QLineEdit {
    background: #141920;
    color: #E6EDF3;
    border: 1px solid #2D5A7B;
    border-radius: 3px;
    padding: 3px 8px;
}
QTabWidget#Toolstrip::pane {
    border: 0;
    border-bottom: 1px solid #2F3540;
    background: #23272F;
}
QTabWidget#Toolstrip > QTabBar {
    background: #0D3B56;
}
QTabWidget#Toolstrip > QTabBar::tab {
    background: transparent;
    color: #B9D9EB;
    font-weight: 600;
    font-size: 11px;
    letter-spacing: 0.4px;
    padding: 6px 16px;
    margin-right: 2px;
    border-top-left-radius: 3px;
    border-top-right-radius: 3px;
}
QTabWidget#Toolstrip > QTabBar::tab:selected {
    background: #23272F;
    color: #58B8F0;
}
QFrame.RibbonSection {
    border: 0;
    border-right: 1px solid #353B45;
    background: transparent;
    padding: 2px 6px;
}
QLabel.RibbonSectionTitle {
    color: #8B949E;
    font-size: 10px;
    font-weight: 600;
}
QToolButton.RibbonLarge, QToolButton.RibbonSmall {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 3px;
    padding: 4px 8px;
    color: #E6EDF3;
    font-size: 11px;
}
QToolButton.RibbonLarge:hover, QToolButton.RibbonSmall:hover {
    background: #2D3846;
    border-color: #4682B4;
}
QToolButton.RibbonLarge:disabled, QToolButton.RibbonSmall:disabled {
    color: #626C78;
}
QFrame#AddressBar {
    background: #20242B;
    border-bottom: 1px solid #323842;
    padding: 3px 6px;
}
QLineEdit {
    background: #16191E;
    color: #E6EDF3;
    border: 1px solid #3B424D;
    border-radius: 2px;
    padding: 4px 6px;
}
QLineEdit:focus {
    border-color: #4CA6E0;
}
QDockWidget::title {
    background: #272C34;
    color: #E6EDF3;
    padding: 5px 8px;
    border-bottom: 1px solid #353B45;
}
QTabWidget#CenterTabs::pane {
    border: 1px solid #323842;
    background: #181B20;
}
QTabWidget#CenterTabs > QTabBar::tab {
    background: #23272F;
    color: #9DA7B3;
    padding: 6px 12px;
    border: 1px solid #323842;
    border-bottom: 0;
    margin-right: 2px;
}
QTabWidget#CenterTabs > QTabBar::tab:selected {
    background: #181B20;
    color: #58B8F0;
    font-weight: 600;
    border-top: 2px solid #4CA6E0;
}
QTreeWidget, QTreeView, QTableWidget, QListWidget {
    background: #181B20;
    alternate-background-color: #1E2229;
    color: #E6EDF3;
    border: 1px solid #30363D;
    gridline-color: #2A3038;
    selection-background-color: #1F4D73;
    selection-color: #FFFFFF;
}
QHeaderView::section {
    background: #252A32;
    color: #C9D1D9;
    border: 0;
    border-right: 1px solid #353B45;
    border-bottom: 1px solid #353B45;
    padding: 4px 6px;
    font-weight: 600;
    font-size: 11px;
}
QPlainTextEdit#CommandOutput, QLineEdit#CommandInput {
    background: #14171C;
    color: #E6EDF3;
    border: 0;
    font-family: 'Cascadia Code', 'Consolas', 'Courier New', monospace;
    font-size: 12px;
}
QLineEdit#CommandInput {
    border-top: 1px solid #2D333B;
    padding: 5px 6px;
}
QPushButton {
    background: #2B313B;
    color: #E6EDF3;
    border: 1px solid #3F4754;
    border-radius: 3px;
    padding: 5px 12px;
}
QPushButton:hover {
    background: #364152;
    border-color: #4CA6E0;
}
QPushButton#PrimaryBtn {
    background: #0076A8;
    color: #FFFFFF;
    border-color: #0095D5;
    font-weight: 600;
}
QStatusBar {
    background: #20242B;
    color: #9DA7B3;
    border-top: 1px solid #30363D;
    font-size: 11px;
}
QSplitter::handle {
    background: #2D333B;
}
"""


_SVG_ICONS: dict[str, str] = {
    "app": """<svg viewBox="0 0 32 32">
      <defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
        <stop offset="0%" stop-color="#E65100"/><stop offset="55%" stop-color="#0076A8"/><stop offset="100%" stop-color="#00A8E8"/>
      </linearGradient></defs>
      <rect x="2" y="2" width="28" height="28" rx="6" fill="url(#g)"/>
      <path d="M6 22 L12 14 L16 18 L22 9 L26 22 Z" fill="#FFFFFF" opacity="0.92"/>
    </svg>""",
    "new_script": """<svg viewBox="0 0 24 24" fill="none" stroke="#0076A8" stroke-width="1.8">
      <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" fill="#EBF6FC"/>
      <polyline points="14 2 14 8 20 8"/><path d="M12 11v6M9 14h6" stroke="#2E7D32" stroke-width="2"/>
    </svg>""",
    "live_script": """<svg viewBox="0 0 24 24" fill="none" stroke="#0076A8" stroke-width="1.8">
      <rect x="3" y="3" width="18" height="18" rx="2" fill="#FFF8E1" stroke="#E65100"/>
      <path d="M7 8h10M7 12h6M7 16h8" stroke="#E65100"/><circle cx="17" cy="14" r="2.2" fill="#0076A8" stroke="none"/>
    </svg>""",
    "open": """<svg viewBox="0 0 24 24" fill="none" stroke="#C87A00" stroke-width="1.8">
      <path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" fill="#FFE8A3"/>
    </svg>""",
    "save": """<svg viewBox="0 0 24 24" fill="none" stroke="#0076A8" stroke-width="1.8">
      <path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z" fill="#E3F2FD"/>
      <rect x="7" y="13" width="10" height="8" fill="#FFFFFF"/><rect x="7" y="3" width="8" height="5" fill="#0076A8"/>
    </svg>""",
    "simulink": """<svg viewBox="0 0 24 24" fill="none" stroke="#005B82" stroke-width="1.6">
      <rect x="2" y="4" width="8" height="6" rx="1.2" fill="#D95319" stroke="#9A3408"/>
      <rect x="14" y="4" width="8" height="6" rx="1.2" fill="#0072BD" stroke="#004C7E"/>
      <rect x="8" y="14" width="8" height="6" rx="1.2" fill="#77AC30" stroke="#4F741D"/>
      <path d="M10 7h4M18 10v7h-2M6 10v7h2" stroke="#1F2933" stroke-width="1.7"/>
    </svg>""",
    "run": """<svg viewBox="0 0 24 24"><polygon points="6,4 20,12 6,20" fill="#2E9E44" stroke="#1E6F2E" stroke-width="1.3"/></svg>""",
    "run_section": """<svg viewBox="0 0 24 24" fill="none">
      <rect x="3" y="4" width="18" height="16" rx="2" fill="#FFF9C4" stroke="#D4A017" stroke-width="1.4"/>
      <polygon points="9,7.5 17.5,12 9,16.5" fill="#2E9E44"/>
    </svg>""",
    "stop": """<svg viewBox="0 0 24 24"><rect x="5" y="5" width="14" height="14" rx="2" fill="#D32F2F" stroke="#8E0000" stroke-width="1.3"/></svg>""",
    "clear": """<svg viewBox="0 0 24 24" fill="none" stroke="#B71C1C" stroke-width="1.8">
      <polyline points="3 6 5 6 21 6"/><path d="M8 6V4h8v2M19 6l-1 14H6L5 6" fill="#FFEBEE"/>
    </svg>""",
    "import": """<svg viewBox="0 0 24 24" fill="none" stroke="#0076A8" stroke-width="1.8">
      <path d="M12 3v12m0 0l-4-4m4 4l4-4" stroke-linecap="round"/><path d="M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/>
    </svg>""",
    "plot": """<svg viewBox="0 0 24 24" fill="none" stroke="#0072BD" stroke-width="1.9">
      <path d="M3 3v18h18" stroke="#52606D"/><path d="M4 16 Q9 6 13 13 T21 7" stroke="#0072BD"/>
    </svg>""",
    "bar": """<svg viewBox="0 0 24 24" fill="none">
      <path d="M3 3v18h18" stroke="#52606D" stroke-width="1.6"/>
      <rect x="6" y="11" width="3" height="8" fill="#0072BD"/><rect x="11" y="6" width="3" height="13" fill="#D95319"/><rect x="16" y="9" width="3" height="10" fill="#EDB120"/>
    </svg>""",
    "surf": """<svg viewBox="0 0 24 24" fill="none" stroke="#0072BD" stroke-width="1.5">
      <path d="M3 16 Q12 4 21 14 L18 20 Q10 12 4 20 Z" fill="#81D4FA" opacity="0.8"/>
      <path d="M6 13 Q12 7 18 12" stroke="#D95319"/>
    </svg>""",
    "bode": """<svg viewBox="0 0 24 24" fill="none" stroke-width="1.8">
      <path d="M3 3v18h18" stroke="#52606D"/>
      <path d="M4 8h7l4 4 5 6" stroke="#0072BD"/><path d="M4 16c5 0 7-6 16-6" stroke="#D95319" stroke-dasharray="2.5,2"/>
    </svg>""",
    "signal": """<svg viewBox="0 0 24 24" fill="none" stroke-width="1.8">
      <path d="M2 12h3l2-7 3 14 3-10 2 5 2-2h5" stroke="#0076A8" stroke-linejoin="round"/>
    </svg>""",
    "curve": """<svg viewBox="0 0 24 24" fill="none" stroke-width="1.8">
      <path d="M3 19C7 17 11 9 21 5" stroke="#D95319"/>
      <circle cx="6" cy="17" r="1.7" fill="#0072BD"/><circle cx="11" cy="13" r="1.7" fill="#0072BD"/><circle cx="16" cy="8" r="1.7" fill="#0072BD"/><circle cx="20" cy="6" r="1.7" fill="#0072BD"/>
    </svg>""",
    "toolbox": """<svg viewBox="0 0 24 24" fill="none" stroke="#005B82" stroke-width="1.7">
      <rect x="3" y="7" width="18" height="13" rx="2" fill="#E1F5FE"/>
      <path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M3 12h18"/>
    </svg>""",
    "layout": """<svg viewBox="0 0 24 24" fill="none" stroke="#0076A8" stroke-width="1.6">
      <rect x="3" y="4" width="18" height="16" rx="1.5" fill="#FFFFFF"/>
      <path d="M8 4v16M16 4v16M8 13h8"/>
    </svg>""",
    "search": """<svg viewBox="0 0 24 24" fill="none" stroke="#0076A8" stroke-width="2">
      <circle cx="11" cy="11" r="7"/><line x1="21" y1="21" x2="16.65" y2="16.65"/>
    </svg>""",
    "theme": """<svg viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="1.8">
      <circle cx="12" cy="12" r="5"/><path d="M12 1v3M12 20v3M4.2 4.2l2.1 2.1M17.7 17.7l2.1 2.1M1 12h3M20 12h3"/>
    </svg>""",
    "sync": """<svg viewBox="0 0 24 24" fill="none" stroke="#0076A8" stroke-width="1.9">
      <path d="M4 12a8 8 0 0 1 13.7-5.6L20 8.5M20 12a8 8 0 0 1-13.7 5.6L4 15.5" stroke-linecap="round"/>
      <polyline points="20 3.5 20 8.5 15 8.5"/><polyline points="4 20.5 4 15.5 9 15.5"/>
    </svg>""",
    "help": """<svg viewBox="0 0 24 24" fill="none" stroke="#0076A8" stroke-width="1.8">
      <circle cx="12" cy="12" r="9" fill="#E3F2FD"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.8 2.1c-.9.5-1.3 1-1.3 2"/><circle cx="12" cy="17" r="1" fill="#0076A8"/>
    </svg>""",
    "compiler": """<svg viewBox="0 0 24 24" fill="none" stroke="#005B82" stroke-width="1.7">
      <rect x="4" y="4" width="16" height="16" rx="2.5" fill="#E1F5FE"/>
      <path d="M9 1v3M15 1v3M9 20v3M15 20v3M1 9h3M1 15h3M20 9h3M20 15h3" stroke="#0076A8"/>
      <path d="M14.5 9a3.5 3.5 0 1 0 0 6" stroke="#D95319" stroke-width="2.1" stroke-linecap="round"/>
    </svg>""",
}


def make_icon(name: str, size: int = 24) -> QIcon:
    svg = _SVG_ICONS.get(name, _SVG_ICONS["app"])
    if not _HAS_SVG:
        return QIcon()
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pix = QPixmap(QSize(size, size))
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    renderer.render(painter)
    painter.end()
    return QIcon(pix)
