"""Modern dark-mode Qt stylesheet for Technical Accent - CineSync AI."""

DARK_STYLESHEET = """
QDialog#AboutAccent, QMainWindow, QWidget#RootWidget, QSplitter, QSplitter::handle {
    background-color: #0d0f14;
    color: #e8ecf4;
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 13px;
}

QWidget {
    color: #e8ecf4;
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 12px;
}

QLabel, QCheckBox {
    background-color: transparent;
}

QFrame#HeaderBar {
    background-color: #12151e;
    border-bottom: 1px solid #1f2433;
}

QFrame#TopToolbar {
    background-color: #151924;
    border-bottom: 1px solid #262c3e;
}

QFrame#TopToolbar QPushButton {
    padding: 5px 6px;
    font-size: 12px;
}

QFrame#PanelCard {
    background-color: #151821;
    border: 1px solid #232838;
    border-radius: 9px;
}

QFrame#StatusBar {
    background-color: #12151e;
    border-top: 1px solid #232838;
}

QScrollArea#SidebarScroll {
    background-color: transparent;
    border: none;
}

QScrollArea#SidebarScroll > QWidget > QWidget {
    background-color: transparent;
}

QLabel#AppTitle {
    font-size: 15px;
    font-weight: 700;
    color: #f3f5fa;
    letter-spacing: 0.2px;
}

QLabel#SectionTitle {
    font-size: 11px;
    font-weight: 700;
    color: #8b95a7;
    letter-spacing: 0.9px;
    text-transform: uppercase;
}

QLabel#MutedLabel {
    color: #8b95a7;
    font-size: 12px;
}

QLabel#BadgeGpu {
    background-color: rgba(16, 185, 129, 0.14);
    color: #34d399;
    border: 1px solid rgba(16, 185, 129, 0.35);
    border-radius: 10px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: 600;
}

QLabel#BadgeCpu {
    background-color: rgba(245, 158, 11, 0.14);
    color: #fbbf24;
    border: 1px solid rgba(245, 158, 11, 0.35);
    border-radius: 10px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: 600;
}

QLabel#BadgeOffline {
    background-color: rgba(34, 211, 238, 0.12);
    color: #67e8f9;
    border: 1px solid rgba(34, 211, 238, 0.30);
    border-radius: 10px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: 600;
}

QLabel#BadgeAccent {
    background-color: rgba(124, 92, 255, 0.18);
    color: #c4b5fd;
    border: 1px solid rgba(124, 92, 255, 0.38);
    border-radius: 8px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 600;
}

QPushButton {
    background-color: #1e2330;
    color: #e8ecf4;
    border: 1px solid #2e3548;
    border-radius: 6px;
    padding: 5px 10px;
    font-size: 12px;
    font-weight: 600;
}

QPushButton:hover {
    background-color: #272e40;
    border-color: #3f4863;
}

QPushButton:pressed {
    background-color: #181c27;
}

QPushButton:disabled {
    background-color: #141720;
    color: #555e70;
    border-color: #202534;
}

QPushButton#PrimaryButton {
    background-color: #7c5cff;
    color: #ffffff;
    border: 1px solid #8d71ff;
}

QPushButton#PrimaryButton:hover {
    background-color: #8f73ff;
    border-color: #a48dff;
}

QPushButton#PrimaryButton:disabled {
    background-color: #352c5c;
    color: #8d84b3;
    border-color: #3d3369;
}

QPushButton#ExportButton {
    background-color: #0ea5e9;
    color: #ffffff;
    border: 1px solid #38bdf8;
}

QPushButton#ExportButton:hover {
    background-color: #22b2f5;
}

QPushButton#ExportButton:disabled {
    background-color: #18384a;
    color: #6b8899;
    border-color: #1f455a;
}

QPushButton#DangerButton {
    background-color: rgba(239, 68, 68, 0.14);
    color: #fca5a5;
    border: 1px solid rgba(239, 68, 68, 0.42);
}

QPushButton#DangerButton:hover {
    background-color: rgba(239, 68, 68, 0.25);
}

QPushButton#DangerButton:disabled {
    background-color: #141720;
    color: #555e70;
    border-color: #202534;
}

QPushButton#SmallIconButton {
    padding: 4px 10px;
    font-size: 12px;
}

QListWidget {
    background-color: #10131a;
    border: 1px solid #232838;
    border-radius: 7px;
    padding: 4px;
    outline: none;
}

QListWidget::item {
    border-radius: 6px;
    padding: 6px;
    margin-bottom: 3px;
}

QListWidget::item:selected {
    background-color: rgba(124, 92, 255, 0.22);
    border: 1px solid rgba(124, 92, 255, 0.45);
}

QListWidget::item:hover:!selected {
    background-color: #191d28;
}

QDoubleSpinBox, QComboBox {
    background-color: #10131a;
    color: #e8ecf4;
    border: 1px solid #2a3042;
    border-radius: 6px;
    padding: 5px 10px;
    min-height: 20px;
}

QDoubleSpinBox:hover, QComboBox:hover {
    border-color: #7c5cff;
}

QComboBox::drop-down {
    border: none;
    width: 22px;
}

QComboBox QAbstractItemView {
    background-color: #171b25;
    color: #e8ecf4;
    border: 1px solid #2f364b;
    selection-background-color: #7c5cff;
    outline: none;
}

QCheckBox {
    spacing: 8px;
    color: #d6dceb;
}

QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #394158;
    background-color: #10131a;
}

QCheckBox::indicator:checked {
    background-color: #7c5cff;
    border-color: #9378ff;
}

QProgressBar {
    background-color: #10131a;
    border: 1px solid #232838;
    border-radius: 5px;
    height: 10px;
    text-align: center;
    font-size: 10px;
    color: transparent;
}

QProgressBar::chunk {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #7c5cff, stop:1 #22d3ee);
    border-radius: 4px;
}

QSlider::groove:horizontal {
    height: 5px;
    background: #252b3b;
    border-radius: 3px;
}

QSlider::sub-page:horizontal {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #7c5cff, stop:1 #22d3ee);
    border-radius: 3px;
}

QSlider::handle:horizontal {
    background: #f3f5fa;
    border: 2px solid #7c5cff;
    width: 12px;
    height: 12px;
    margin: -4px 0;
    border-radius: 7px;
}

QPlainTextEdit#LogBox {
    background-color: #0e1118;
    border: 1px solid #232838;
    border-radius: 6px;
    color: #9aa5b8;
    font-family: "Consolas", "Cascadia Mono", monospace;
    font-size: 11px;
    padding: 4px;
}

QScrollBar:vertical {
    background: #10131a;
    width: 8px;
    margin: 0;
    border-radius: 4px;
}

QScrollBar::handle:vertical {
    background: #2d3447;
    min-height: 24px;
    border-radius: 4px;
}

QScrollBar::handle:vertical:hover {
    background: #424c66;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}

QToolTip {
    background-color: #1c202c;
    color: #f3f5fa;
    border: 1px solid #3c445c;
    border-radius: 5px;
    padding: 5px 8px;
}
"""

DARK_STYLESHEET += """
QDialog, QMessageBox { background-color: #171b25; }
QDialog QPlainTextEdit { background-color: #10131a; color: #e8ecf4; }
QDialog QLabel { color: #e8ecf4; }
QDoubleSpinBox:disabled, QComboBox:disabled { color: #8890a3; }
"""

DARK_STYLESHEET += """
QTabWidget::pane { border: 0; background: #101622; }
QTabBar::tab { background: #1a2231; color: #b7c2d8; padding: 6px 16px; margin-right: 3px; }
QTabBar::tab:selected { background: #344366; color: white; border-bottom: 2px solid #8c83ff; }
QScrollArea, QScrollArea > QWidget > QWidget, QDialog { background: #10131b; border: none; }
QLineEdit,QSpinBox { background: #101622; border: 1px solid #374762; padding: 4px; color: white; }
QScrollBar:horizontal { height: 13px; background: #10131b; }
QScrollBar::handle:horizontal { background: #465679; min-width: 32px; }
"""
DARK_STYLESHEET += """
QDockWidget { color:#c5cee8; font-weight:600; }
QDockWidget::title { background:#171c29; padding:5px 10px; border-bottom:1px solid #30374d; }
QMainWindow::separator { background:#10141d; width:6px; height:6px; }
QMainWindow::separator:hover { background:#7966ec; }
QToolButton { background:#232c40; border:1px solid #343f58; border-radius:4px; padding:2px 4px; color:#dae3ff; }
QToolButton:hover { background:#374469; }
QToolButton:checked { background:#6651c9; color:white; }
QToolButton::menu-indicator { image:none; }
QLabel#Timecode { font: 12px "Consolas"; color:#abc7ff; }
QListWidget::item { padding:4px; border-radius:4px; }
QListWidget::item:selected { background:#413a78; color:white; }
QTabBar::tab { padding:6px 10px; }
QFrame#TopToolbar QPushButton { padding:4px 5px; }
"""
