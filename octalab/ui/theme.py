# SPDX-License-Identifier: GPL-3.0-or-later
"""Authentic MATLAB R2024b (Light) & R2025a (Dark) themes and crisp vector SVG icon set."""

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
/* Unified MATLAB Top Header Strip (Tabs + Quick Access + Search Documentation) */
QWidget#TopHeaderStrip {
    background: #0076A8;
    color: #FFFFFF;
}
QWidget#TopHeaderStrip QLabel {
    color: #FFFFFF;
}
QWidget#TopHeaderStrip QToolButton {
    color: #FFFFFF;
    background: transparent;
    border: 1px solid transparent;
    border-radius: 3px;
    padding: 3px 6px;
}
QWidget#TopHeaderStrip QToolButton:hover {
    background: rgba(255, 255, 255, 0.18);
    border-color: rgba(255, 255, 255, 0.28);
}
QWidget#TopHeaderStrip QLineEdit#DocSearch {
    background: #FFFFFF;
    color: #212121;
    border: 1px solid #005B82;
    border-radius: 12px;
    padding: 3px 12px;
    font-size: 11px;
}
/* MATLAB Toolstrip Ribbon */
QTabWidget#Toolstrip {
    background: #0076A8;
}
QTabWidget#Toolstrip::pane {
    border: 0;
    border-bottom: 1px solid #C8CDD2;
    background: #F5F6F7;
}
QTabWidget#Toolstrip QScrollArea,
QTabWidget#Toolstrip QScrollArea > QWidget > QWidget {
    background: transparent;
    border: 0;
}
QTabWidget#Toolstrip > QTabBar {
    background: #0076A8;
    qproperty-drawBase: 0;
}
QTabWidget#Toolstrip > QTabBar::tab {
    background: transparent;
    color: #E3F2FA;
    font-weight: 600;
    font-size: 11px;
    letter-spacing: 0.5px;
    padding: 6px 16px;
    margin-right: 2px;
    border-top-left-radius: 3px;
    border-top-right-radius: 3px;
}
QTabWidget#Toolstrip > QTabBar::tab:hover {
    background: rgba(255, 255, 255, 0.16);
    color: #FFFFFF;
}
QTabWidget#Toolstrip > QTabBar::tab:selected {
    background: #F5F6F7;
    color: #005B82;
}
QFrame.RibbonSection {
    border: 0;
    border-right: 1px solid #D5D9DE;
    background: transparent;
    padding: 1px 6px;
}
QLabel.RibbonSectionTitle {
    color: #616E7C;
    font-size: 10px;
    font-weight: 600;
    letter-spacing: 0.5px;
}
QToolButton.RibbonLarge {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 3px;
    padding: 3px 7px;
    color: #1F2933;
    font-size: 11px;
}
QToolButton.RibbonLarge:hover {
    background: #DCEEFF;
    border-color: #7BB9E8;
}
QToolButton.RibbonLarge:pressed {
    background: #C4E2FC;
}
QToolButton.RibbonLarge:disabled {
    color: #A0AAB5;
}
QToolButton.RibbonSmall {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 3px;
    padding: 2px 7px;
    color: #1F2933;
    font-size: 11px;
    text-align: left;
}
QToolButton.RibbonSmall:hover {
    background: #DCEEFF;
    border-color: #7BB9E8;
}
QToolButton.RibbonSmall:disabled {
    color: #A0AAB5;
}
/* MATLAB Address / Breadcrumb Bar */
QFrame#AddressBar {
    background: #FAFAFA;
    border-bottom: 1px solid #D0D4D9;
    padding: 2px 6px;
}
QToolButton.BreadcrumbChip {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 2px;
    padding: 2px 5px;
    color: #1F2933;
    font-size: 11px;
}
QToolButton.BreadcrumbChip:hover {
    background: #DCEEFF;
    border-color: #9BC8EA;
}
QLineEdit {
    background: #FFFFFF;
    color: #212121;
    border: 1px solid #C2C7CE;
    border-radius: 2px;
    padding: 3px 6px;
}
QLineEdit:focus {
    border-color: #0076A8;
}
/* Dock Panels (MATLAB Chrome) */
QDockWidget {
    font-weight: 600;
    color: #1F2933;
}
QDockWidget::title {
    background: #E7EAEE;
    color: #243B53;
    padding: 4px 8px;
    border-bottom: 1px solid #CFD5DC;
    font-size: 11px;
    text-align: left;
}
/* Document & Figure Tabs */
QTabWidget#CenterTabs::pane {
    border: 1px solid #CFD5DC;
    background: #FFFFFF;
}
QTabWidget#CenterTabs > QTabBar::tab {
    background: #E9EDF1;
    color: #3E4C59;
    padding: 5px 12px;
    border: 1px solid #CFD5DC;
    border-bottom: 0;
    margin-right: 1px;
    font-size: 11px;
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
    alternate-background-color: #F8FAFC;
    color: #1F2933;
    border: 0;
    gridline-color: #E8ECEF;
    selection-background-color: #CCE4F7;
    selection-color: #102A43;
}
QHeaderView::section {
    background: #F0F2F5;
    color: #334E68;
    border: 0;
    border-right: 1px solid #D8DDE3;
    border-bottom: 1px solid #CFD5DC;
    padding: 3px 6px;
    font-weight: 600;
    font-size: 11px;
}
/* Inline Command Window */
QTextEdit#CommandConsole {
    background: #FFFFFF;
    color: #102A43;
    border: 0;
    font-family: 'Cascadia Code', 'Consolas', 'Courier New', monospace;
    font-size: 12px;
}
QToolButton#FxButton {
    background: #F0F4F8;
    color: #0076A8;
    border: 1px solid #CBD2D9;
    border-radius: 3px;
    font-family: 'Georgia', serif;
    font-style: italic;
    font-weight: 700;
    font-size: 11px;
    padding: 1px 5px;
}
QToolButton#FxButton:hover {
    background: #DCEEFF;
    border-color: #0076A8;
}
QPushButton {
    background: #F5F6F7;
    color: #1F2933;
    border: 1px solid #BCCCDC;
    border-radius: 3px;
    padding: 4px 11px;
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
    background: #ECEFF2;
    color: #334E68;
    border-top: 1px solid #CFD5DC;
    font-size: 11px;
}
QSplitter::handle {
    background: #D4D8DD;
}
"""

MATLAB_DARK_QSS = """
QMainWindow, QDialog {
    background: #181B20;
    color: #E6EDF3;
    font-family: 'Segoe UI', 'Helvetica Neue', Arial, sans-serif;
    font-size: 12px;
}
QWidget {
    font-family: 'Segoe UI', 'Helvetica Neue', Arial, sans-serif;
    font-size: 12px;
    color: #E6EDF3;
}
QWidget#TopHeaderStrip {
    background: #0B354E;
    color: #FFFFFF;
}
QWidget#TopHeaderStrip QLabel {
    color: #FFFFFF;
}
QWidget#TopHeaderStrip QToolButton {
    color: #E6EDF3;
    background: transparent;
    border: 1px solid transparent;
    border-radius: 3px;
    padding: 3px 6px;
}
QWidget#TopHeaderStrip QToolButton:hover {
    background: rgba(255, 255, 255, 0.14);
}
QWidget#TopHeaderStrip QLineEdit#DocSearch {
    background: #12171D;
    color: #E6EDF3;
    border: 1px solid #2A5B7A;
    border-radius: 12px;
    padding: 3px 12px;
    font-size: 11px;
}
QTabWidget#Toolstrip {
    background: #0B354E;
}
QTabWidget#Toolstrip::pane {
    border: 0;
    border-bottom: 1px solid #2D333B;
    background: #22272E;
}
QTabWidget#Toolstrip QScrollArea,
QTabWidget#Toolstrip QScrollArea > QWidget > QWidget {
    background: transparent;
    border: 0;
}
QTabWidget#Toolstrip > QTabBar {
    background: #0B354E;
    qproperty-drawBase: 0;
}
QTabWidget#Toolstrip > QTabBar::tab {
    background: transparent;
    color: #B9D9EB;
    font-weight: 600;
    font-size: 11px;
    letter-spacing: 0.5px;
    padding: 6px 16px;
    margin-right: 2px;
    border-top-left-radius: 3px;
    border-top-right-radius: 3px;
}
QTabWidget#Toolstrip > QTabBar::tab:selected {
    background: #22272E;
    color: #58B8F0;
}
QFrame.RibbonSection {
    border: 0;
    border-right: 1px solid #353C46;
    background: transparent;
    padding: 1px 6px;
}
QLabel.RibbonSectionTitle {
    color: #8B949E;
    font-size: 10px;
    font-weight: 600;
    letter-spacing: 0.5px;
}
QToolButton.RibbonLarge, QToolButton.RibbonSmall {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 3px;
    padding: 3px 7px;
    color: #E6EDF3;
    font-size: 11px;
}
QToolButton.RibbonLarge:hover, QToolButton.RibbonSmall:hover {
    background: #2C3643;
    border-color: #4682B4;
}
QToolButton.RibbonLarge:disabled, QToolButton.RibbonSmall:disabled {
    color: #626C78;
}
QFrame#AddressBar {
    background: #1D2128;
    border-bottom: 1px solid #30363D;
    padding: 2px 6px;
}
QFrame#AddressBar QPushButton,
QFrame#AddressBar QToolButton {
    background: #252B34;
    color: #D0D7DE;
    border: 1px solid #38414C;
    border-radius: 3px;
    padding: 2px 7px;
}
QFrame#AddressBar QPushButton:hover,
QFrame#AddressBar QToolButton:hover {
    background: #2F3845;
    border-color: #58B8F0;
}
QToolButton.BreadcrumbChip {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 2px;
    padding: 2px 5px;
    color: #D0D7DE;
    font-size: 11px;
}
QToolButton.BreadcrumbChip:hover {
    background: #2B3645;
    border-color: #4682B4;
}
QLineEdit {
    background: #14171C;
    color: #E6EDF3;
    border: 1px solid #3B424D;
    border-radius: 2px;
    padding: 3px 6px;
}
QLineEdit:focus {
    border-color: #4CA6E0;
}
QDockWidget::title {
    background: #252A32;
    color: #D0D7DE;
    padding: 4px 8px;
    border-bottom: 1px solid #333A44;
    font-size: 11px;
}
QTabWidget#CenterTabs::pane {
    border: 1px solid #30363D;
    background: #14171C;
}
QTabWidget#CenterTabs > QTabBar::tab {
    background: #22272E;
    color: #9DA7B3;
    padding: 5px 12px;
    border: 1px solid #30363D;
    border-bottom: 0;
    margin-right: 1px;
    font-size: 11px;
}
QTabWidget#CenterTabs > QTabBar::tab:selected {
    background: #14171C;
    color: #58B8F0;
    font-weight: 600;
    border-top: 2px solid #4CA6E0;
}
QTreeWidget, QTreeView, QTableWidget, QListWidget {
    background: #14171C;
    alternate-background-color: #1A1F26;
    color: #E6EDF3;
    border: 0;
    gridline-color: #262C34;
    selection-background-color: #1F4D73;
    selection-color: #FFFFFF;
}
QHeaderView::section {
    background: #22272E;
    color: #C9D1D9;
    border: 0;
    border-right: 1px solid #333A44;
    border-bottom: 1px solid #333A44;
    padding: 3px 6px;
    font-weight: 600;
    font-size: 11px;
}
QTextEdit#CommandConsole {
    background: #12151A;
    color: #E6EDF3;
    border: 0;
    font-family: 'Cascadia Code', 'Consolas', 'Courier New', monospace;
    font-size: 12px;
}
QToolButton#FxButton {
    background: #22272E;
    color: #58B8F0;
    border: 1px solid #3B424D;
    border-radius: 3px;
    font-family: 'Georgia', serif;
    font-style: italic;
    font-weight: 700;
    font-size: 11px;
    padding: 1px 5px;
}
QPushButton, QToolButton {
    background: #2A303A;
    color: #E6EDF3;
    border: 1px solid #3F4754;
    border-radius: 3px;
    padding: 4px 11px;
}
QToolButton {
    padding: 3px 8px;
}
QPushButton:hover, QToolButton:hover {
    background: #364152;
    border-color: #4CA6E0;
}
QToolButton:checked {
    background: #005B82;
    color: #FFFFFF;
    border-color: #58B8F0;
}
QPushButton#PrimaryBtn {
    background: #0076A8;
    color: #FFFFFF;
    border-color: #0095D5;
    font-weight: 600;
}
QStatusBar {
    background: #1E2229;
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
      <path d="M6 22 L12 14 L16 18 L22 9 L26 22 Z" fill="#FFFFFF" opacity="0.94"/>
    </svg>""",
    "new_script": """<svg viewBox="0 0 24 24" fill="none" stroke="#0076A8" stroke-width="1.7">
      <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" fill="#EBF6FC"/>
      <polyline points="14 2 14 8 20 8"/><path d="M12 11v6M9 14h6" stroke="#2E9E44" stroke-width="2"/>
    </svg>""",
    "live_script": """<svg viewBox="0 0 24 24" fill="none" stroke-width="1.7">
      <rect x="3" y="3" width="18" height="18" rx="2" fill="#FFF8E1" stroke="#D95319"/>
      <path d="M7 8h10M7 12h6M7 16h8" stroke="#D95319"/><circle cx="17" cy="14" r="2.3" fill="#0076A8"/>
    </svg>""",
    "open": """<svg viewBox="0 0 24 24" fill="none" stroke="#B7791F" stroke-width="1.7">
      <path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" fill="#FDE68A"/>
    </svg>""",
    "save": """<svg viewBox="0 0 24 24" fill="none" stroke="#0076A8" stroke-width="1.7">
      <path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z" fill="#E3F2FD"/>
      <rect x="7" y="13" width="10" height="8" fill="#FFFFFF"/><rect x="7" y="3" width="8" height="5" fill="#0076A8"/>
    </svg>""",
    "simulink": """<svg viewBox="0 0 24 24" fill="none" stroke-width="1.5">
      <rect x="2" y="3.5" width="8" height="6" rx="1.2" fill="#D95319" stroke="#9A3408"/>
      <rect x="14" y="3.5" width="8" height="6" rx="1.2" fill="#0072BD" stroke="#004C7E"/>
      <rect x="8" y="14.5" width="8" height="6" rx="1.2" fill="#77AC30" stroke="#4F741D"/>
      <path d="M10 6.5h4M18 9.5v8h-2M6 9.5v8h2" stroke="#1F2933" stroke-width="1.6"/>
    </svg>""",
    "modelica": """<svg viewBox="0 0 24 24" fill="none" stroke-width="1.6">
      <rect x="4.5" y="4" width="15" height="16" rx="2" fill="#F3E5F5" stroke="#6A1B9A"/>
      <path d="M8 16V8.5l4 4.5 4-4.5V16" stroke="#6A1B9A" stroke-linejoin="round" stroke-linecap="round"/>
      <path d="M1.5 12h3M19.5 12h3" stroke="#1F2933"/>
    </svg>""",
    "libresolve": """<svg viewBox="0 0 24 24" fill="none" stroke-width="1.6">
      <rect x="4" y="4" width="16" height="16" rx="2.5" fill="#E6F4F1" stroke="#0C7A6B"/>
      <path d="M15.5 8H9l4 4-4 4h6.5" stroke="#123A63" stroke-linejoin="round" stroke-linecap="round"/>
    </svg>""",
    "run": """<svg viewBox="0 0 24 24"><polygon points="6,4 20,12 6,20" fill="#2E9E44" stroke="#1E6F2E" stroke-width="1.2"/></svg>""",
    "run_section": """<svg viewBox="0 0 24 24" fill="none">
      <rect x="3" y="4" width="18" height="16" rx="2" fill="#FFF9C4" stroke="#D4A017" stroke-width="1.4"/>
      <rect x="3" y="4" width="3" height="16" rx="1" fill="#0076A8"/>
      <polygon points="10,7.5 18,12 10,16.5" fill="#2E9E44"/>
    </svg>""",
    "stop": """<svg viewBox="0 0 24 24"><rect x="5" y="5" width="14" height="14" rx="2" fill="#D32F2F" stroke="#8E0000" stroke-width="1.2"/></svg>""",
    "clear": """<svg viewBox="0 0 24 24" fill="none" stroke="#B71C1C" stroke-width="1.7">
      <polyline points="3 6 5 6 21 6"/><path d="M8 6V4h8v2M19 6l-1 14H6L5 6" fill="#FFEBEE"/>
    </svg>""",
    "import": """<svg viewBox="0 0 24 24" fill="none" stroke="#0076A8" stroke-width="1.8">
      <path d="M12 3v12m0 0l-4-4m4 4l4-4" stroke-linecap="round"/><path d="M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/>
    </svg>""",
    "plot": """<svg viewBox="0 0 24 24" fill="none" stroke-width="1.8">
      <path d="M3 3v18h18" stroke="#52606D"/><path d="M4 16 Q9 6 13 13 T21 7" stroke="#0072BD"/>
    </svg>""",
    "bar": """<svg viewBox="0 0 24 24" fill="none">
      <path d="M3 3v18h18" stroke="#52606D" stroke-width="1.6"/>
      <rect x="6" y="11" width="3" height="8" fill="#0072BD"/><rect x="11" y="6" width="3" height="13" fill="#D95319"/><rect x="16" y="9" width="3" height="10" fill="#EDB120"/>
    </svg>""",
    "surf": """<svg viewBox="0 0 24 24" fill="none" stroke="#0072BD" stroke-width="1.5">
      <path d="M3 16 Q12 4 21 14 L18 20 Q10 12 4 20 Z" fill="#81D4FA" opacity="0.85"/>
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
    "path": """<svg viewBox="0 0 24 24" fill="none" stroke="#0076A8" stroke-width="1.7">
      <path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v2H3V7z" fill="#E1F5FE"/>
      <path d="M3 11h18v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-7z" fill="#FFFFFF"/>
      <path d="M8 15h8M13 12.5l3 2.5-3 2.5" stroke="#2E9E44" stroke-width="1.8"/>
    </svg>""",
    "prefs": """<svg viewBox="0 0 24 24" fill="none" stroke="#486581" stroke-width="1.8">
      <circle cx="12" cy="12" r="3.5" fill="#E1F5FE"/>
      <path d="M12 2v3M12 19v3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M2 12h3M19 12h3M4.9 19.1L7 17M17 7l2.1-2.1"/>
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
    # Authentic MATLAB Workspace Variable Type Mini-Icons
    "var_double": """<svg viewBox="0 0 16 16"><rect x="1" y="1" width="14" height="14" rx="2" fill="#2B7BBA"/><path d="M1 6h14M1 10h14M6 1v14M10 1v14" stroke="#FFFFFF" stroke-width="1"/></svg>""",
    "var_struct": """<svg viewBox="0 0 16 16"><rect x="1" y="1" width="14" height="14" rx="2" fill="#7E57C2"/><rect x="3" y="3" width="4" height="3" fill="#FFF"/><rect x="9" y="3" width="4" height="3" fill="#FFF"/><rect x="3" y="9" width="10" height="4" fill="#E1BEE7"/></svg>""",
    "var_cell": """<svg viewBox="0 0 16 16"><rect x="1" y="1" width="14" height="14" rx="2" fill="#E67E22"/><text x="8" y="12" text-anchor="middle" fill="#FFF" font-size="11" font-weight="bold">{}</text></svg>""",
    "var_char": """<svg viewBox="0 0 16 16"><rect x="1" y="1" width="14" height="14" rx="2" fill="#2E9E44"/><text x="8" y="11.5" text-anchor="middle" fill="#FFF" font-size="9" font-weight="bold">ab</text></svg>""",
    "var_logical": """<svg viewBox="0 0 16 16"><rect x="1" y="1" width="14" height="14" rx="2" fill="#00897B"/><polyline points="4,8.5 7,11.5 12,4.5" fill="none" stroke="#FFF" stroke-width="2"/></svg>""",
    "var_func": """<svg viewBox="0 0 16 16"><rect x="1" y="1" width="14" height="14" rx="2" fill="#546E7A"/><text x="8" y="11.5" text-anchor="middle" fill="#FFF" font-size="10" font-weight="bold">@</text></svg>""",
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


def variable_type_icon(var_class: str) -> QIcon:
    cls = (var_class or "").lower()
    if cls in ("double", "single", "int8", "int16", "int32", "int64", "uint8", "uint16", "uint32", "uint64"):
        return make_icon("var_double", 14)
    if cls == "struct":
        return make_icon("var_struct", 14)
    if cls == "cell":
        return make_icon("var_cell", 14)
    if cls in ("char", "string"):
        return make_icon("var_char", 14)
    if cls == "logical":
        return make_icon("var_logical", 14)
    if cls == "function_handle":
        return make_icon("var_func", 14)
    return make_icon("var_struct", 14)
