"""
Stämma – colours, the style sheet, icons and small helpers shared by the windows.

Copyright (C) 2026 Jon Solberg. GNU GPL v3 or later; see LICENSE.
"""
import os
import sys
import tempfile
import traceback

from PySide6.QtCore import Qt, QUrl, QRectF, QPointF
from PySide6.QtGui import (QColor, QPainter, QIcon, QPixmap, QPalette, QDesktopServices, QPen,
                           QPainterPath, QPolygonF)
from PySide6.QtWidgets import (QDialog, QFileDialog)

import engine as E


STEM_COLORS = {
    "vocals": "#F2A93B",
    "bass": "#4DA3F0",
    "piano": "#A47CF2",
    "guitar": "#F06A5D",
    "drums": "#4FC98A",
    "other": "#9AA3AF",
    "guitar_l": "#F5915F",
    "guitar_c": "#F06A5D",
    "guitar_r": "#E6577F",
    "vocals_lead": "#F2A93B",
    "vocals_back": "#E9CF6A",
    "click": "#D9DEE6",
    "voice": "#7FD6D0",
}
AUX = ("voice", "click")  # channels that aren't parts of the music
BG = "#121418"
BG2 = "#171A1F"
CARD = "#1C1F25"
CARD_HI = "#23272E"
LINE = "#2B3038"
LINE_HI = "#3A404B"
TEXT = "#ECEEF2"
MUTED = "#8C94A2"
DIM = "#5E6572"
ACCENT = "#F2A93B"
GREEN = "#4FC98A"
BLUE_NOTE = "#7DB4F5"  # the blue note (♭5) of the blues scale
MINOR_SCALES = {"minor pentatonic", "blues scale", "natural minor", "dorian", "harmonic minor"}  # (named after a minor root)
POS_COLORS = ["#5AA9F0", "#C792EA", "#4ECDC4", "#F07178", "#E5D35B", "#A3D977", "#B3B9FF"]  # scale positions (orange is the root)
RED = "#F06A5D"

DELAY_LABELS = {  # short label -> preset key in engine
    "Low · 3 s": "Low (about 3 s)",
    "Normal · 5 s": "Normal (about 5 s)",
    "Safe · 8 s": "Safe (about 8 s)",
    "Long · 15 s": "Long (about 15 s)",  # the chords are known long before they are heard
}

AUTO_STOP_SILENCE = 0.6  # seconds of (near) silence that end a song in an automatic recording
AUTO_MIN_SONG = 10      # seconds: an automatic recording shorter than this is not a song
AUTO_STOP_LONG = 3      # seconds of silence that end even a short one
AUTO_STOP_PLAYER = 5    # seconds of silence that end it when the player tells when songs change
VBCABLE_URL = "https://vb-audio.com/Cable/"
LA_ANY = "Apps sent to Stämma"  # = linux_audio.ANY_APP
MIXER_URI = "ms-settings:apps-volume"
ON_LINUX = sys.platform.startswith("linux")


def choose_path(parent, title, start, filter="", folder=False):
    """A file or folder to open. Windows: its own dialog. Linux: Qt's dialog in Stämma's dark
    colours (the desktop's follows its own light theme), with the usual places on the side."""
    if not ON_LINUX:
        if folder:
            return QFileDialog.getExistingDirectory(parent, title, start)
        return QFileDialog.getOpenFileName(parent, title, start, filter)[0]
    from PySide6.QtCore import QStandardPaths
    dlg = QFileDialog(parent, title, start, filter)
    dlg.setOption(QFileDialog.DontUseNativeDialog, True)
    if folder:
        dlg.setFileMode(QFileDialog.Directory)
        dlg.setOption(QFileDialog.ShowDirsOnly, True)
    else:
        dlg.setFileMode(QFileDialog.ExistingFile)
    places = [QStandardPaths.HomeLocation, QStandardPaths.MusicLocation, QStandardPaths.DownloadLocation,
              QStandardPaths.DesktopLocation, QStandardPaths.DocumentsLocation]
    urls = []
    for loc in places:
        path = QStandardPaths.writableLocation(loc)
        if path and os.path.isdir(path) and QUrl.fromLocalFile(path) not in urls:
            urls.append(QUrl.fromLocalFile(path))
    urls.append(QUrl.fromLocalFile("/"))
    dlg.setSidebarUrls(urls)
    dlg.resize(820, 520)
    if dlg.exec() != QDialog.Accepted or not dlg.selectedFiles():
        return ""
    return dlg.selectedFiles()[0]


def open_sound_settings():
    """The place where apps' sound is routed: Windows' volume mixer, or on Linux
    pavucontrol if it is installed, else the system's sound settings."""
    if not ON_LINUX:
        QDesktopServices.openUrl(QUrl(MIXER_URI))
        return
    import shutil
    import subprocess
    import linux_audio
    for cmd in (["pavucontrol", "--tab=1"], ["gnome-control-center", "sound"],
                ["systemsettings", "kcm_pulseaudio"], ["xdg-open", "settings://sound"]):
        if shutil.which(cmd[0]):
            try:
                subprocess.Popen(cmd, start_new_session=True, env=linux_audio.system_env(),
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return
            except OSError:
                E.log(traceback.format_exc())
FONTS = '"Segoe UI Variable Text", "Segoe UI", "Inter", sans-serif'


def rgba(color, alpha):
    c = QColor(color)
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {alpha})"


# ---------------------------------------------------------------------------
# Icons, drawn in code so they stay sharp at any scale
# ---------------------------------------------------------------------------

def _icon_path(kind):
    """Return (path, filled) for an icon on a 24 x 24 grid."""
    p = QPainterPath()
    if kind == "play":
        p.addPolygon(QPolygonF([QPointF(8, 5), QPointF(19, 12), QPointF(8, 19)]))
        p.closeSubpath()
        return p, True
    if kind == "stop":
        p.addRoundedRect(QRectF(6.5, 6.5, 11, 11), 2, 2)
        return p, True
    if kind in ("speaker", "mute"):
        p.moveTo(4, 9.5)
        p.lineTo(7.5, 9.5)
        p.lineTo(12, 5.5)
        p.lineTo(12, 18.5)
        p.lineTo(7.5, 14.5)
        p.lineTo(4, 14.5)
        p.closeSubpath()
        if kind == "speaker":
            p.moveTo(15.5, 9)
            p.quadTo(17.5, 12, 15.5, 15)
            p.moveTo(18, 6.5)
            p.quadTo(22, 12, 18, 17.5)
        else:
            p.moveTo(15.5, 9.5)
            p.lineTo(20.5, 14.5)
            p.moveTo(20.5, 9.5)
            p.lineTo(15.5, 14.5)
        return p, False
    if kind == "headphones":
        p.moveTo(4.5, 15)
        p.lineTo(4.5, 12)
        p.cubicTo(4.5, 3, 19.5, 3, 19.5, 12)
        p.lineTo(19.5, 15)
        p.addRoundedRect(QRectF(3.5, 13, 4.5, 7), 1.5, 1.5)
        p.addRoundedRect(QRectF(16, 13, 4.5, 7), 1.5, 1.5)
        return p, False
    if kind == "cable":
        p.moveTo(12, 21)
        p.lineTo(12, 15.5)
        p.addRoundedRect(QRectF(7, 9, 10, 6.5), 2, 2)
        p.moveTo(9.5, 9)
        p.lineTo(9.5, 4)
        p.moveTo(14.5, 9)
        p.lineTo(14.5, 4)
        return p, False
    if kind == "clock":
        p.addEllipse(QRectF(4, 4, 16, 16))
        p.moveTo(12, 7.5)
        p.lineTo(12, 12)
        p.lineTo(15, 14)
        return p, False
    if kind == "sparkle":
        p.moveTo(12, 3.5)
        p.quadTo(13, 11, 20.5, 12)
        p.quadTo(13, 13, 12, 20.5)
        p.quadTo(11, 13, 3.5, 12)
        p.quadTo(11, 11, 12, 3.5)
        return p, False
    if kind == "sliders":
        for x, y in ((6, 15), (12, 8), (18, 13)):
            p.moveTo(x, 4)
            p.lineTo(x, 20)
            p.addRoundedRect(QRectF(x - 2.2, y - 1.6, 4.4, 3.2), 1, 1)
        return p, False
    if kind == "split":
        p.moveTo(12, 20)
        p.lineTo(12, 11)
        p.moveTo(12, 11)
        p.lineTo(5, 4.5)
        p.moveTo(12, 11)
        p.lineTo(19, 4.5)
        p.moveTo(12, 11)
        p.lineTo(12, 4)
        return p, False
    if kind == "rec":
        p.addEllipse(QRectF(6, 6, 12, 12))
        return p, True
    if kind == "folder":
        p.moveTo(3.5, 7)
        p.lineTo(9.5, 7)
        p.lineTo(11.5, 9)
        p.lineTo(20.5, 9)
        p.lineTo(20.5, 18.5)
        p.lineTo(3.5, 18.5)
        p.closeSubpath()
        return p, False
    if kind == "wave":
        for x, h in ((5, 4), (8.5, 10), (12, 14), (15.5, 8), (19, 5)):
            p.moveTo(x, 12 - h / 2)
            p.lineTo(x, 12 + h / 2)
        return p, False
    if kind == "all":
        for x in (6, 10, 14, 18):
            p.moveTo(x, 6)
            p.lineTo(x, 18)
        return p, False
    if kind == "none":
        for x in (6, 10, 14, 18):
            p.moveTo(x, 11)
            p.lineTo(x, 13)
        return p, False
    return p, False


def make_icon(kind, color, size=18):
    """A crisp icon drawn at 2x for high-DPI screens."""
    scale = 2
    pm = QPixmap(size * scale, size * scale)
    pm.fill(Qt.transparent)
    pm.setDevicePixelRatio(scale)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / 24, size / 24)
    path, filled = _icon_path(kind)
    c = QColor(color)
    if filled:
        p.fillPath(path, c)
    else:
        pen = QPen(c, 2.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        p.drawPath(path)
    p.end()
    return QIcon(pm)


def _chevron_file():
    """A small down-chevron PNG for the combo boxes (QSS needs a file)."""
    path = os.path.join(tempfile.gettempdir(), "stamma-chevron-v1.png")
    if not os.path.exists(path):
        pm = QPixmap(24, 24)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(MUTED), 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline(QPolygonF([QPointF(7, 10), QPointF(12, 15), QPointF(17, 10)]))
        p.end()
        pm.save(path)
    return path.replace("\\", "/")


def build_qss():
    chevron = _chevron_file()
    return f"""
* {{ font-family: {FONTS}; color: {TEXT}; }}
QWidget#root {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {BG2}, stop:1 {BG}); }}
QToolTip {{ background: {CARD_HI}; color: {TEXT}; border: 1px solid {LINE_HI}; padding: 6px 8px; border-radius: 6px; }}
QLabel#title {{ font-size: 21px; font-weight: 700; letter-spacing: 0.2px; }}
QLabel#subtitle {{ color: {MUTED}; font-size: 12px; }}
QLabel#field {{ color: {MUTED}; font-size: 11px; font-weight: 600; letter-spacing: 0.4px; }}
QLabel#status {{ color: {MUTED}; font-size: 12px; }}
QLabel#value {{ color: {MUTED}; font-size: 11px; font-weight: 600; }}
QLabel#chordNow {{ font-size: 34px; font-weight: 700; color: {ACCENT}; }}
QLabel#keychip {{ color: {DIM}; font-size: 10px; font-weight: 700; border: 1px solid {LINE}; border-radius: 4px; padding: 0 4px; }}
QLabel#chip {{ color: {MUTED}; font-size: 11px; font-weight: 600; background: {CARD_HI}; border: 1px solid {LINE}; border-radius: 9px; padding: 2px 9px; }}
QLabel#pill {{ font-size: 12px; font-weight: 600; border-radius: 13px; padding: 4px 12px; background: {CARD_HI}; border: 1px solid {LINE}; }}
QFrame#card {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 16px; }}
QFrame#card:hover {{ border-color: {LINE_HI}; }}
QFrame#panel {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 16px; }}
QFrame#divider {{ background: {LINE}; }}
QFrame#banner {{ background: #2A2317; border: 1px solid #5A4520; border-radius: 12px; }}
QLabel#bannerText {{ color: #F5D9A8; font-size: 12px; }}
QFrame#notice {{ background: rgba(16, 18, 22, 240); border: 1px solid {LINE_HI}; border-radius: 16px; }}
QLabel#noticeTitle {{ font-size: 15px; font-weight: 700; background: transparent; }}
QLabel#noticeText {{ color: {MUTED}; font-size: 12px; background: transparent; }}
QPushButton {{
    background: {CARD_HI}; border: 1px solid {LINE}; border-radius: 9px;
    padding: 7px 14px; font-size: 12px; font-weight: 600; color: {TEXT};
}}
QPushButton:hover {{ background: #2A2F37; border-color: {LINE_HI}; }}
QPushButton:pressed {{ background: #313641; }}
QPushButton:disabled {{ color: {DIM}; }}
QPushButton#seg {{ border-radius: 0; padding: 7px 14px; }}
QPushButton#segL {{ border-top-right-radius: 0; border-bottom-right-radius: 0; border-right: none; }}
QPushButton#segR {{ border-top-left-radius: 0; border-bottom-left-radius: 0; }}
QPushButton#segL:checked, QPushButton#segR:checked {{ background: {rgba(ACCENT, 0.16)}; border-color: {rgba(ACCENT, 0.6)}; color: {ACCENT}; }}
QPushButton#segL:checked {{ border-right: 1px solid {rgba(ACCENT, 0.6)}; }}
QPushButton#segL:checked + QPushButton#segR {{ border-left: none; }}
QPushButton#rec:checked {{ background: {rgba(RED, 0.18)}; border-color: {rgba(RED, 0.7)}; color: {RED}; }}
QComboBox#small {{ min-width: 0; padding: 6px 8px; }}
QPushButton#mini {{ padding: 5px 4px; font-size: 11px; }}
QDoubleSpinBox#bpm {{
    background: {CARD_HI}; border: 1px solid {LINE}; border-radius: 9px; padding: 3px 4px;
    font-size: 20px; font-weight: 700;
}}
QDoubleSpinBox#bpm:focus {{ border-color: {ACCENT}; }}
QPushButton#toggle:checked {{ background: {rgba(ACCENT, 0.16)}; border-color: {rgba(ACCENT, 0.6)}; color: {ACCENT}; }}
QPushButton#start {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #F6B850, stop:1 #EE9F2C);
    color: #1A1306; border: none; border-radius: 22px;
    font-size: 14px; font-weight: 700; padding: 0 22px 0 16px; min-height: 44px;
}}
QPushButton#start:hover {{ background: #F7BD5C; }}
QPushButton#start[running="true"] {{ background: #2C313A; color: {TEXT}; border: 1px solid {LINE_HI}; }}
QPushButton#start[running="true"]:hover {{ background: #353B46; }}
QPushButton#link {{ background: transparent; border: none; color: {MUTED}; padding: 2px 4px; font-weight: 600; }}
QPushButton#link:hover {{ color: {ACCENT}; }}
QComboBox {{
    background: {CARD_HI}; border: 1px solid {LINE}; border-radius: 9px;
    padding: 7px 10px; font-size: 12px; min-width: 120px;
}}
QComboBox:hover {{ border-color: {LINE_HI}; }}
QComboBox:disabled {{ color: {DIM}; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: url({chevron}); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{
    background: {CARD_HI}; border: 1px solid {LINE_HI}; border-radius: 8px;
    selection-background-color: #343A45; outline: none; padding: 4px;
}}
QMessageBox {{ background: {CARD}; }}
QDialog#save {{ background: {CARD}; }}
QLabel#dlgTitle {{ font-size: 16px; font-weight: 700; }}
QLabel#hint {{ color: {MUTED}; font-size: 11px; }}
QLabel#autoNote {{ color: {ACCENT}; font-size: 11px; font-weight: 600; }}
QLineEdit {{
    background: {CARD_HI}; border: 1px solid {LINE}; border-radius: 9px;
    padding: 7px 10px; font-size: 13px; selection-background-color: {rgba(ACCENT, 0.4)};
}}
QLineEdit:focus {{ border-color: {ACCENT}; }}
QCheckBox {{ font-size: 12px; spacing: 8px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 5px; border: 1px solid {LINE_HI}; background: {CARD_HI}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QPushButton#primary {{ background: {ACCENT}; color: #1A1306; border: none; padding: 8px 20px; }}
QPushButton#primary:hover {{ background: #F7BD5C; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px 1px; border: none; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 1px 2px; border: none; }}
QScrollBar::handle:vertical {{ background: {LINE_HI}; border-radius: 4px; min-height: 32px; }}
QScrollBar::handle:horizontal {{ background: {LINE_HI}; border-radius: 4px; min-width: 32px; }}
QScrollBar::handle:hover {{ background: {MUTED}; }}
QScrollBar::handle:pressed {{ background: {ACCENT}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; border: none; background: none; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
"""


def rounded_outline(path, radius):
    """A path of straight edges (a union of rectangles) with its corners rounded."""
    out = QPainterPath()
    for poly in path.simplified().toFillPolygons():
        pts = [QPointF(q) for q in poly]
        if len(pts) > 1 and pts[0] == pts[-1]:
            pts.pop()
        clean = []  # leave out repeated points and points on a straight line
        for q in pts:
            if clean and (q - clean[-1]).manhattanLength() < 0.01:
                continue
            clean.append(q)
        changed = True
        while changed and len(clean) > 3:
            changed = False
            for i in range(len(clean)):
                a, b, c = clean[i - 1], clean[i], clean[(i + 1) % len(clean)]
                if abs((b.x() - a.x()) * (c.y() - b.y()) - (b.y() - a.y()) * (c.x() - b.x())) < 0.01:
                    del clean[i]
                    changed = True
                    break
        n = len(clean)
        if n < 3:
            continue

        def toward(a, b, d):
            v = b - a
            ln = (v.x() ** 2 + v.y() ** 2) ** 0.5
            return a + v * (min(d, ln / 2) / ln) if ln else a
        out.moveTo(toward(clean[0], clean[1], radius))
        for i in range(1, n + 1):
            prev, v, nxt = clean[i - 1], clean[i % n], clean[(i + 1) % n]
            out.lineTo(toward(v, prev, radius))
            out.quadTo(v, toward(v, nxt, radius))
        out.closeSubpath()
    return out


def media_icon(kind, color, size=18):
    """The usual media control symbols, drawn (a font's ▶ ⏸ differ between Windows and Ubuntu):
    play, pause, stop, back (⏪) and forward (⏩)."""
    pm = QPixmap(size * 2, size * 2)  # drawn at twice the size: sharp on a high-DPI screen
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    s = size * 2
    if kind == "play":
        p.drawPolygon(QPolygonF([QPointF(s * 0.28, s * 0.18), QPointF(s * 0.28, s * 0.82), QPointF(s * 0.84, s * 0.5)]))
    elif kind == "pause":
        p.drawRoundedRect(QRectF(s * 0.24, s * 0.18, s * 0.18, s * 0.64), s * 0.04, s * 0.04)
        p.drawRoundedRect(QRectF(s * 0.58, s * 0.18, s * 0.18, s * 0.64), s * 0.04, s * 0.04)
    elif kind == "stop":
        p.drawRoundedRect(QRectF(s * 0.22, s * 0.22, s * 0.56, s * 0.56), s * 0.06, s * 0.06)
    else:  # back / forward: two triangles
        for x in (0.08, 0.46):
            if kind == "forward":
                pts = [QPointF(s * x, s * 0.22), QPointF(s * x, s * 0.78), QPointF(s * (x + 0.44), s * 0.5)]
            else:
                pts = [QPointF(s * (x + 0.44), s * 0.22), QPointF(s * (x + 0.44), s * 0.78), QPointF(s * x, s * 0.5)]
            p.drawPolygon(QPolygonF(pts))
    p.end()
    pm.setDevicePixelRatio(2)
    return QIcon(pm)


def apply_theme(app):
    """The app's look: dark colours and the style sheet."""
    if ON_LINUX:
        # the same look as on Windows: Fusion with dark colours, so menus and the lists that
        # drop down from boxes aren't drawn in the desktop's light theme
        app.setStyle("Fusion")
        pal = QPalette()
        for role, col in ((QPalette.Window, CARD), (QPalette.Base, CARD_HI), (QPalette.AlternateBase, CARD),
                          (QPalette.Button, CARD_HI), (QPalette.Text, TEXT), (QPalette.WindowText, TEXT),
                          (QPalette.ButtonText, TEXT), (QPalette.ToolTipBase, CARD_HI),
                          (QPalette.ToolTipText, TEXT), (QPalette.Highlight, "#343A45"),
                          (QPalette.HighlightedText, TEXT), (QPalette.PlaceholderText, MUTED)):
            pal.setColor(role, QColor(col))
        app.setPalette(pal)
        app.setStyleSheet(build_qss() + f"""
QComboBoxPrivateContainer {{ background: {CARD_HI}; border: 1px solid {LINE_HI}; border-radius: 0; }}
QComboBox QAbstractItemView {{ border: none; border-radius: 0; }}
QMenu {{ background: {CARD_HI}; border: 1px solid {LINE_HI}; padding: 4px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 6px; }}
QMenu::item:selected {{ background: #343A45; }}
QToolTip {{ background: {CARD_HI}; color: {TEXT}; border: 1px solid {LINE_HI}; }}
""")
    else:
        app.setStyleSheet(build_qss())
