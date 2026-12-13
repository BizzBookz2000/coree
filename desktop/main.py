"""CORE E EDITOR - entry point.

Copyright (c) 2026 Corey T. Lawson for ILLAHTAINMENT. All rights reserved.
"""
import sys
import traceback

from PySide6.QtCore import Qt, QEvent
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QMessageBox

from editor import APP_NAME
from editor.mainwindow import MainWindow


def dark_theme(app):
    app.setStyle("Fusion")
    p = QPalette()
    base, alt, text = QColor(37, 37, 40), QColor(50, 50, 54), QColor(225, 225, 225)
    p.setColor(QPalette.Window, alt)
    p.setColor(QPalette.WindowText, text)
    p.setColor(QPalette.Base, base)
    p.setColor(QPalette.AlternateBase, alt)
    p.setColor(QPalette.ToolTipBase, QColor(60, 60, 64))
    p.setColor(QPalette.ToolTipText, text)
    p.setColor(QPalette.Text, text)
    p.setColor(QPalette.Button, QColor(60, 60, 65))
    p.setColor(QPalette.ButtonText, text)
    p.setColor(QPalette.Highlight, QColor(30, 136, 229))
    p.setColor(QPalette.HighlightedText, Qt.white)
    p.setColor(QPalette.Disabled, QPalette.Text, QColor(120, 120, 120))
    p.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(120, 120, 120))
    app.setPalette(p)
    app.setStyleSheet("""
        QToolBar { spacing: 4px; padding: 3px; border: none; }
        QToolBar QToolButton { padding: 6px 8px; border-radius: 4px; }
        QToolBar QToolButton:checked { background: #1e88e5; color: white; }
        QToolBar QToolButton:hover { background: #4a4a50; }
        QDockWidget::title { padding: 5px; background: #2b2b2f; }
        QListWidget::item { padding: 3px; }
        QListWidget::item:selected { background: #1e5f99; }
    """)


def excepthook(etype, value, tb):
    msg = "".join(traceback.format_exception(etype, value, tb))
    sys.stderr.write(msg)
    try:
        QMessageBox.critical(None, APP_NAME + " error", "Something went wrong:\n\n" + str(value) +
                             "\n\nYour work is still open - try Ctrl+Z, or save a copy.")
    except Exception:
        pass


class App(QApplication):
    """Adds Mac Finder support: double-clicked / dropped-on-Dock files arrive as FileOpen events, not argv."""
    def __init__(self, argv):
        super().__init__(argv)
        self.window = None
        self.pending = []

    def event(self, ev):
        if ev.type() == QEvent.FileOpen:
            path = ev.file()
            if self.window is not None:
                self.window.open_file(path)
            else:
                self.pending.append(path)
            return True
        return super().event(ev)


def main():
    sys.excepthook = excepthook
    app = App(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setOrganizationName("ILLAHTAINMENT")
    dark_theme(app)
    w = MainWindow()
    app.window = w
    w.show()
    files = [a for a in sys.argv[1:] if not a.startswith("-psn_")] + app.pending  # -psn_ = old macOS launch arg
    if files:
        w.open_file(files[0])
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
