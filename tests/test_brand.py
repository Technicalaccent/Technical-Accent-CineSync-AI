"""Offscreen startup, header geometry and actual About action."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from tempfile import TemporaryDirectory
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QLabel, QPushButton
from src.ui import brand
from src.ui.main_window import MainWindow
from src.ui.styles import DARK_STYLESHEET


def run():
    brand.identify_process()
    app = QApplication([])
    from PySide6.QtGui import QFontDatabase
    for font in ("segoeui","segoeuib"):
        QFontDatabase.addApplicationFont(os.path.join(os.environ["SystemRoot"],"Fonts",font+".ttf"))
    brand.configure(app)
    app.setStyle("Fusion")
    app.setStyleSheet(DARK_STYLESHEET)
    name = "Technical Accent - CineSync AI"
    assert app.applicationName() == name and app.applicationVersion() == "2.0"
    with TemporaryDirectory() as root:
        window = MainWindow(root)
        window.show()
        assert app.applicationDisplayName() == window.windowTitle()
        assert window.windowTitle() == name + " v2.0"
        assert not window.windowIcon().pixmap(32,32).isNull()
        for width,height in [(780,460),(1080,620),(1440,900)]:
            window.resize(width,height)
            app.processEvents()
            title = window.findChild(QLabel,"AppTitle")
            assert title.text()==name
            subtitle = next(x for x in window.findChildren(QLabel) if x.text()==brand.TAGLINE)
            for label in (title,subtitle):
                print(width,window.width(),label.width(),label.sizeHint().width())
                assert label.width()>=label.sizeHint().width() and label.height()>=label.sizeHint().height()
            assert window.width()<=width
        result=[]
        def inspect():
            dialog=app.activeModalWidget()
            labels=dialog.findChildren(QLabel)
            result.extend(x.text() for x in labels)
            if os.environ.get("ACCENT_ABOUT_SCREENSHOT"):
                dialog.grab().save(os.environ["ACCENT_ABOUT_SCREENSHOT"])
            dialog.reject()
        QTimer.singleShot(120,inspect)
        next(b for b in window.findChildren(QPushButton) if b.text()=="About").click()
        assert brand.CREDIT in result and window.windowTitle() in result
        window.close()
        print("PASS startup, icon, heading, About")


if __name__=="__main__":
    run()
