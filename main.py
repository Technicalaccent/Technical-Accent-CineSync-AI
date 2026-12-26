"""Entry point for Technical Accent - CineSync AI."""

from __future__ import annotations

import os
import sys

# Ensure project root is importable when launched from any working directory
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

from src.ui.brand import configure, identify_process
from src.ui.main_window import MainWindow
from src.ui.styles import DARK_STYLESHEET


def main() -> int:
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    identify_process()
    app = QApplication(sys.argv)
    configure(app)
    app.setStyle("Fusion")
    app.setStyleSheet(DARK_STYLESHEET)

    window = MainWindow(project_root=PROJECT_ROOT)
    window.show()
    if sys.argv[1:] == ["--smoke-test"]:
        from PySide6.QtCore import QTimer
        def verify_startup():
            ok = window.isVisible() and not window.windowIcon().isNull() and window.windowTitle() == app.applicationDisplayName()
            window.close()
            app.exit(0 if ok else 1)
        QTimer.singleShot(1500, verify_startup)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
