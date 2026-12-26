"""Shared desktop identity. Storage keys and project formats are separate."""
from pathlib import Path
import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QVBoxLayout

from .. import __app_name__, __version__

TAGLINE = "Offline AI Cinematic Video Editor"
CREDIT = "Developed by Technical Accent"
ROOT = Path(__file__).resolve().parents[2]


def icon():
    path = ROOT / "assets/accent.ico"
    return QIcon(str(path if path.exists() else ROOT / "Studio.ico"))


def identify_process():
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("TechnicalAccent.CineSyncAI.Desktop")


def configure(app):
    app.setApplicationName(__app_name__)
    app.setApplicationDisplayName(f"{__app_name__} v{__version__}")
    app.setApplicationVersion(__version__)
    app.setOrganizationName("Technical Accent")
    app.setWindowIcon(icon())


def about(parent):
    dialog = QDialog(parent)
    dialog.setWindowTitle("About " + __app_name__)
    dialog.setObjectName("AboutAccent")
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(24, 22, 24, 20)
    layout.setSpacing(12)
    mark = QLabel()
    mark.setPixmap(icon().pixmap(64, 64))
    layout.addWidget(mark)
    heading = QLabel(__app_name__ + " v" + __version__)
    heading.setObjectName("AppTitle")
    layout.addWidget(heading)
    for text in (
        CREDIT,
        "Offline cinematic video editing and AI enhancement software.",
        "Powered by Python, PySide6, FFmpeg, OpenCV, Librosa, Real-ESRGAN, RIFE and optional GFPGAN.",
        "Original materials are licensed under MIT. Third-party software and models belong to their respective owners. "
        "Their separate terms apply. See THIRD_PARTY_NOTICES.md and MODEL_LICENSES.md before redistribution.",
    ):
        label = QLabel(text)
        label.setWordWrap(True)
        layout.addWidget(label)
    buttons = QDialogButtonBox(QDialogButtonBox.Close)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    dialog.resize(480, dialog.sizeHint().height())
    dialog.exec()
