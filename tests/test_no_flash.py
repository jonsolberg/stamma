"""Starts the main window and checks that nothing but the window itself is shown as a window.
A widget shown before it's put in its place becomes a window of its own for a moment – on
Windows a little box flashing up as Stämma starts. Run with chords off and on, and as on Windows.

    QT_QPA_PLATFORM=offscreen python tests/test_no_flash.py    (exit code 1 if something flashes)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtCore import QEvent, QObject  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

app = QApplication(sys.argv)
import stamma  # noqa: E402

shown = []


class Watch(QObject):
    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Show and isinstance(obj, QWidget) and obj.isWindow():
            shown.append(f"{type(obj).__name__} '{obj.objectName()}'")
        return False


watch = Watch()
app.installEventFilter(watch)
bad = 0
for chords, linux in ((False, True), (True, True), (False, False)):  # the last as on Windows
    stamma.ON_LINUX = linux
    stamma.MainWindow._load_settings = lambda self, c=chords: {"show_chords": c}
    stamma.MainWindow._save_settings = lambda self: None
    shown.clear()
    w = stamma.MainWindow()
    w.show()
    app.processEvents()
    extra = [s for s in shown if not s.startswith("MainWindow")]
    print(f"chords {'on ' if chords else 'off'}{'' if linux else ', Windows'}: " + ("ok" if not extra else "flashed: " + ", ".join(extra)))
    bad += bool(extra)
    w.close()
    w.deleteLater()
    app.processEvents()
sys.exit(1 if bad else 0)
