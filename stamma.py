"""
Stämma – hear each instrument in any song on your PC.

Copyright (C) 2026 Jon Solberg

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""

import json
import os
import sys
import tempfile
import threading
import time
import traceback

import numpy as np
from PySide6.QtCore import Qt, QEvent, QTimer, QPropertyAnimation, QEasingCurve, QAbstractAnimation, QObject, Signal, QUrl, QRectF, QPointF, QSize, QStandardPaths
from PySide6.QtGui import (QColor, QPainter, QLinearGradient, QIcon, QFont, QPixmap, QPalette,
                           QDesktopServices, QKeySequence, QShortcut, QPen, QPainterPath, QPolygonF)
from PySide6.QtWidgets import (QApplication, QWidget, QLabel, QPushButton, QDoubleSpinBox,
                               QComboBox, QHBoxLayout, QVBoxLayout, QGridLayout, QFrame,
                               QMessageBox, QSizePolicy, QGraphicsDropShadowEffect,
                               QDialog, QCheckBox, QLineEdit, QMenu, QFileDialog, QSlider,
                               QScrollArea, QSplitter, QTextBrowser, QTableWidget, QTableWidgetItem,
                               QHeaderView, QAbstractItemView, QStackedWidget, QSpinBox)

import engine as E
import export
import harmony
import helptext
import songexport
import voice as voicemod
import media
import songfile
import songform
import leadsheet
import beats as beatfind
from engine import (Engine, STEMS, GUITAR_SPLIT, VOCAL_SPLIT, TRACKS, LATENCY_PRESETS, QUALITY_PRESETS,
                    APP_NAME, APP_VERSION, EXTRA_DELAY)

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


# ---------------------------------------------------------------------------
# Widgets
# ---------------------------------------------------------------------------

class Meter(QWidget):
    """Segmented level meter in the stem's colour, with a peak hold."""
    SEGMENTS = 30

    def __init__(self, color):
        super().__init__()
        self.color = QColor(color)
        self.level = 0.0
        self.peak = 0.0
        self.active = True
        self.setFixedWidth(8)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)

    def set_level(self, rms):
        db = 20 * np.log10(max(float(rms), 1e-6))
        v = min(max((db + 54) / 54, 0.0), 1.0)  # -54..0 dBFS
        self.level = max(v, self.level * 0.84)
        self.peak = max(v, self.peak - 0.01)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0, 9, 0, -9)  # line up with the fader track
        n = self.SEGMENTS
        gap = 2.0
        seg_h = (r.height() - gap * (n - 1)) / n
        lit = int(round(self.level * n))
        peak = int(round(self.peak * n))
        off = QColor("#252930")
        for i in range(n):
            y = r.bottom() - (i + 1) * seg_h - i * gap
            rect = QRectF(r.left(), y, r.width(), seg_h)
            if i < lit:
                c = QColor(self.color)
                if i >= n * 0.85:
                    c = c.lighter(135)
                c.setAlpha(255 if self.active else 70)
            elif i == peak - 1 and peak > 1:
                c = QColor(self.color)
                c.setAlpha(170 if self.active else 60)
            else:
                c = off
            p.setPen(Qt.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(rect, 1.5, 1.5)


class Fader(QWidget):
    """A mixing-desk style fader: 0–150 %, unity (100 %) marked."""
    valueChanged = Signal(int)
    MAX = 150
    CAP_W, CAP_H = 34, 18

    def __init__(self, color):
        super().__init__()
        self.color = QColor(color)
        self._value = 100
        self.active = True
        self._drag = None
        self.setFixedWidth(46)
        self.setMinimumHeight(170)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self.setCursor(Qt.SizeVerCursor)
        self.setToolTip("Volume – drag, scroll, or double-click for 100 %")

    def value(self):
        return self._value

    def setValue(self, v):
        v = int(min(max(v, 0), self.MAX))
        if v != self._value:
            self._value = v
            self.update()
            self.valueChanged.emit(v)

    def set_active(self, on):
        self.active = on
        self.update()

    # geometry
    def _track(self):
        top = self.CAP_H / 2 + 1
        return top, self.height() - self.CAP_H / 2 - 1

    def _y(self, v):
        top, bottom = self._track()
        return bottom - (bottom - top) * v / self.MAX

    def _v(self, y):
        top, bottom = self._track()
        return round((bottom - y) / (bottom - top) * self.MAX)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        cx = self.width() / 2 - 4
        top, bottom = self._track()
        # scale ticks
        for v in range(0, self.MAX + 1, 25):
            y = self._y(v)
            unity = v == 100
            p.setPen(QPen(QColor(MUTED if unity else "#3A3F49"), 1.4 if unity else 1))
            p.drawLine(QPointF(cx + 9, y), QPointF(cx + (17 if unity else 13), y))
        # track
        track = QRectF(cx - 2.5, top, 5, bottom - top)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#0E1013"))
        p.drawRoundedRect(track, 2.5, 2.5)
        y = self._y(self._value)
        fill = QColor(self.color if self.active else QColor("#4A505B"))
        p.setBrush(fill)
        p.drawRoundedRect(QRectF(cx - 2.5, y, 5, bottom - y), 2.5, 2.5)
        # cap
        cap = QRectF(cx - self.CAP_W / 2, y - self.CAP_H / 2, self.CAP_W, self.CAP_H)
        p.setBrush(QColor(0, 0, 0, 90))
        p.drawRoundedRect(cap.translated(0, 2), 5, 5)
        g = QLinearGradient(cap.topLeft(), cap.bottomLeft())
        g.setColorAt(0, QColor("#F7F8FA"))
        g.setColorAt(1, QColor("#BFC4CC"))
        p.setBrush(g)
        p.setPen(QPen(QColor("#9DA3AD"), 0.8))
        p.drawRoundedRect(cap, 5, 5)
        p.setPen(QPen(fill if self.active else QColor("#5E6572"), 2))
        p.drawLine(QPointF(cap.left() + 7, cap.center().y()), QPointF(cap.right() - 7, cap.center().y()))

    # interaction
    def mousePressEvent(self, e):
        y = e.position().y()
        cap_y = self._y(self._value)
        if abs(y - cap_y) <= self.CAP_H / 2 + 2:
            self._drag = y - cap_y
        else:
            self._drag = 0.0
            self.setValue(self._v(y))

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            self.setValue(self._v(e.position().y() - self._drag))

    def mouseReleaseEvent(self, e):
        self._drag = None

    def mouseDoubleClickEvent(self, e):
        self.setValue(100)

    def wheelEvent(self, e):
        step = 5 if e.angleDelta().y() > 0 else -5
        self.setValue(self._value + step)


class Logo(QWidget):
    """Six coloured bars – one per instrument."""

    def __init__(self, size=38):
        super().__init__()
        self.setFixedSize(size, size)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        bg = QPainterPath()
        bg.addRoundedRect(QRectF(0, 0, w, h), w * 0.26, w * 0.26)
        p.fillPath(bg, QColor(CARD_HI))
        heights = [0.42, 0.66, 0.5, 0.78, 0.56, 0.36]
        pad = w * 0.2
        inner = w - 2 * pad
        bw = inner / 6 * 0.62
        gap = (inner - 6 * bw) / 5
        for i, (name, _, _) in enumerate(STEMS):
            bh = h * heights[i]
            path = QPainterPath()
            path.addRoundedRect(QRectF(pad + i * (bw + gap), (h - bh) / 2, bw, bh), bw / 2, bw / 2)
            p.fillPath(path, QColor(STEM_COLORS[name]))


class LoadBar(QWidget):
    """A tiny bar showing how hard the computer is working."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(64, 6)
        self.value = 0.0

    def set_value(self, v):
        self.value = v
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#2A2E36"))
        p.drawRoundedRect(r, 3, 3)
        v = min(max(self.value, 0.0), 1.0)
        if v > 0:
            c = QColor(GREEN if v < 0.7 else ACCENT if v < 0.9 else RED)
            p.setBrush(c)
            p.drawRoundedRect(QRectF(r.left(), r.top(), r.width() * v, r.height()), 3, 3)


class StemCard(QFrame):
    """A mixer channel: name, meter, fader, on/off and solo."""

    def __init__(self, name, label, key, on_change, on_solo):
        super().__init__()
        self.setObjectName("card")
        self.name = name
        self.color = STEM_COLORS[name]
        self.on_change = on_change

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(6)
        self.title = QLabel(label)
        self.label = label
        keyl = QLabel(key)
        keyl.setObjectName("keychip")
        self.keychip = keyl
        self.set_key(key)
        head.addWidget(self.title)
        head.addStretch()
        head.addWidget(keyl)
        lay.addLayout(head)

        self.bar = QFrame()
        self.bar.setFixedHeight(3)
        lay.addWidget(self.bar)

        self.pct = QLabel("100 %")
        self.pct.setObjectName("value")
        self.pct.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.pct)

        mid = QHBoxLayout()
        mid.setSpacing(4)
        mid.addStretch()
        self.meter = Meter(self.color)
        self.slider = Fader(self.color)
        self.slider.valueChanged.connect(self._slider_moved)
        mid.addWidget(self.meter)
        mid.addWidget(self.slider)
        mid.addStretch()
        lay.addLayout(mid, 1)

        self.toggle = QPushButton()
        self.toggle.setCheckable(True)
        self.toggle.setChecked(True)
        self.toggle.setCursor(Qt.PointingHandCursor)
        self.toggle.setToolTip(f"Turn {label} on or off")
        self.toggle.toggled.connect(self._toggled)
        self.solo_btn = QPushButton("Solo")
        self.solo_btn.setIcon(make_icon("headphones", MUTED, 14))
        self.solo_btn.setIconSize(QSize(14, 14))
        self.solo_btn.setCursor(Qt.PointingHandCursor)
        self.solo_btn.setToolTip(f"Hear only {label}. Press again to hear everything.")
        self.solo_btn.clicked.connect(lambda: on_solo(name))
        lay.addWidget(self.toggle)
        lay.addWidget(self.solo_btn)
        self._style_toggle()

    def set_key(self, key):
        """Show the number key that turns this channel on and off."""
        self.keychip.setText(key)
        self.keychip.setVisible(bool(key))
        self.keychip.setToolTip(f"Press {key} to turn {self.label} on or off"
                                + ("" if key == "C" else f", Shift+{key} to solo it"))

    def _style_toggle(self):
        on = self.toggle.isChecked()
        c = self.color
        self.toggle.setText("On" if on else "Off")
        self.toggle.setIcon(make_icon("speaker" if on else "mute", c if on else DIM, 15))
        self.toggle.setIconSize(QSize(15, 15))
        if on:
            self.toggle.setStyleSheet(
                f"QPushButton {{ background: {rgba(c, 0.16)}; border: 1px solid {rgba(c, 0.55)}; color: {c}; }}"
                f"QPushButton:hover {{ background: {rgba(c, 0.24)}; }}")
        else:
            self.toggle.setStyleSheet(f"QPushButton {{ color: {DIM}; }}")
        self.bar.setStyleSheet(f"background: {c if on else '#3A3F49'}; border-radius: 1px;")
        self.title.setStyleSheet(f"font-size: 14px; font-weight: 700; color: {TEXT if on else DIM};")
        self.meter.active = on
        self.slider.set_active(on)

    def _toggled(self, _):
        self._style_toggle()
        self.on_change()

    def _slider_moved(self, v):
        self.pct.setText(f"{v} %")
        self.on_change()

    def is_on(self):
        return self.toggle.isChecked()

    def set_on(self, on):
        self.toggle.blockSignals(True)
        self.toggle.setChecked(on)
        self.toggle.blockSignals(False)
        self._style_toggle()

    def gain(self):
        return self.slider.value() / 100.0 if self.is_on() else 0.0


class DeviceCombo(QComboBox):
    """A combo box that asks for a fresh device list each time it is opened."""

    def __init__(self, on_open):
        super().__init__()
        self.on_open = on_open

    def showPopup(self):
        self.on_open()
        super().showPopup()


class HelpDialog(QDialog):
    """Help and program information in a window of its own: getting started, the controls, the keys,
    troubleshooting and about (credits, support, license)."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Stämma – Help")
        self.setStyleSheet(f"QDialog {{ background: {BG}; }}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(14)
        side = QVBoxLayout()
        side.setSpacing(6)
        self.text = QTextBrowser()
        self.text.setOpenExternalLinks(True)
        self.text.setStyleSheet(f"QTextBrowser {{ background: {CARD}; border: 1px solid {LINE}; "
                                f"border-radius: 14px; padding: 14px 18px; font-size: 13px; }}")
        self.text.document().setDefaultStyleSheet(
            f"h2 {{ color: {ACCENT}; font-size: 20px; margin-bottom: 6px; }} "
            f"h3 {{ color: {TEXT}; font-size: 14px; margin-top: 14px; }} "
            f"a {{ color: {ACCENT}; }} td {{ border-bottom: 1px solid {LINE}; }} "
            f"li {{ margin-bottom: 4px; }}")
        self.btns = []
        for k, (name, _) in enumerate(helptext.PAGES):
            b = QPushButton(name)
            b.setObjectName("toggle")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet("text-align: left; padding: 9px 14px;")
            b.clicked.connect(lambda _=False, k=k: self.show_page(k))
            side.addWidget(b)
            self.btns.append(b)
        side.addStretch()
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        side.addWidget(close)
        holder = QWidget()
        holder.setLayout(side)
        holder.setFixedWidth(170)
        lay.addWidget(holder)
        lay.addWidget(self.text, 1)
        self.resize(820, 600)
        self.show_page(0)

    def show_page(self, k):
        for i, b in enumerate(self.btns):
            b.setChecked(i == k)
        name, fn = helptext.PAGES[k]
        self.text.setHtml(helptext.about(APP_VERSION) if fn is None else fn())
        self.text.verticalScrollBar().setValue(0)


class ExportDialog(QDialog):
    """Exporting a song's chords: the title and artist (for the lyrics), a check of the chords,
    and the formats."""
    FORMATS = [("pdf", "PDF lead sheet", "Chords over the lyrics, the chord shapes, and the song on staves"),
               ("musicxml", "MusicXML", "Opens in MuseScore, Guitar Pro, Sibelius, Finale and Dorico"),
               ("gp5", "Guitar Pro", "A guitar track strumming the chords, with the chord diagrams and the parts"),
               ("cho", "ChordPro", "Plain text for songbook apps (OnSong, SongbookPro …)")]

    def __init__(self, parent, lead, vocals_env, instrument, settings, song_dir=None):
        super().__init__(parent)
        self.setWindowTitle("Export the song – Stämma")
        self.song_dir = song_dir
        self.setStyleSheet(f"QDialog {{ background: {BG}; }}")
        self.lead, self.vocals_env, self.instrument = lead, vocals_env, instrument
        self.settings = settings if settings is not None else {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(10)
        head = QLabel("Export the song")
        head.setStyleSheet(f"font-size: 18px; font-weight: 700; color: {ACCENT};")
        lay.addWidget(head)
        row = QGridLayout()
        row.setHorizontalSpacing(10)
        self.title = QLineEdit(lead.title if lead.title != "Untitled" else "")
        self.title.setPlaceholderText("Title")
        self.artist = QLineEdit(lead.artist)
        self.artist.setPlaceholderText("Artist")
        self.album = QLineEdit(lead.album)
        self.album.setPlaceholderText("Album")
        row.addWidget(QLabel("Title"), 0, 0)
        row.addWidget(self.title, 0, 1)
        row.addWidget(QLabel("Artist"), 1, 0)
        row.addWidget(self.artist, 1, 1)
        row.addWidget(QLabel("Album"), 2, 0)
        row.addWidget(self.album, 2, 1)
        lay.addLayout(row)
        lrow = QHBoxLayout()
        self.lyrics_box = QCheckBox("Lyrics from LRCLIB")
        self.lyrics_box.setChecked(bool(self.settings.get("export_lyrics", True)))
        self.lyrics_box.setToolTip("Find the lyrics, with the time of each line, on lrclib.net (needs the internet)")
        self.find_btn = QPushButton("Find")
        self.find_btn.clicked.connect(self._find)
        self.lyrics_lbl = QLabel("")
        self.lyrics_lbl.setObjectName("status")
        lrow.addWidget(self.lyrics_box)
        lrow.addWidget(self.find_btn)
        lrow.addWidget(self.lyrics_lbl, 1)
        lay.addLayout(lrow)
        # two pages: the parts of the song (to correct), and the check of the chords
        tabs = QHBoxLayout()
        tabs.setSpacing(6)
        self.tab_parts = QPushButton("Parts of the song")
        self.tab_check = QPushButton("Check the chords")
        for k, b in enumerate((self.tab_parts, self.tab_check)):
            b.setObjectName("toggle")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=k: self._page(k))
            tabs.addWidget(b)
        tabs.addStretch()
        lay.addLayout(tabs)
        self.pages = QStackedWidget()
        lay.addWidget(self.pages, 1)
        pp = QWidget()
        pl = QVBoxLayout(pp)
        pl.setContentsMargins(0, 0, 0, 0)
        self.parts_lbl = QLabel("Found from where the chords and the lyrics repeat – a guess. Change a part's name or "
                                "the bar it starts on if it's wrong; numbers are given on export.")
        self.parts_lbl.setObjectName("status")
        self.parts_lbl.setWordWrap(True)
        pl.addWidget(self.parts_lbl)
        self.parts = QTableWidget(0, 4)
        self.parts.setHorizontalHeaderLabels(["Part", "From bar", "Bars", ""])
        self.parts.verticalHeader().hide()
        self.parts.setSelectionMode(QAbstractItemView.NoSelection)
        self.parts.setEditTriggers(QAbstractItemView.NoEditTriggers)
        ph = self.parts.horizontalHeader()
        ph.setSectionResizeMode(0, QHeaderView.Stretch)
        for c in (1, 2, 3):
            ph.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        pl.addWidget(self.parts, 1)
        add = QPushButton("+ Add a part")
        add.clicked.connect(self._add_part)
        arow = QHBoxLayout()
        arow.addWidget(add)
        arow.addStretch()
        pl.addLayout(arow)
        self.pages.addWidget(pp)
        cp = QWidget()
        cl_ = QVBoxLayout(cp)
        cl_.setContentsMargins(0, 0, 0, 0)
        self.check_lbl = QLabel()
        self.check_lbl.setObjectName("status")
        self.check_lbl.setWordWrap(True)
        self.check_lbl.setAlignment(Qt.AlignTop | Qt.AlignLeft)  # at the top when there's no list below
        cl_.addWidget(self.check_lbl)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Bar", "Chord", "Why", "Use"])
        self.table.verticalHeader().hide()
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.setStyleSheet(f"QTableWidget {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 10px;"
                                 f" gridline-color: {LINE}; }} QHeaderView::section {{ background: {CARD_HI};"
                                 f" color: {MUTED}; border: none; padding: 5px; font-weight: 600; }}")
        self.parts.setStyleSheet(self.table.styleSheet())
        cl_.addWidget(self.table, 1)
        self.pages.addWidget(cp)
        lay.addWidget(self._section("Formats"))
        self.fmt_boxes = {}
        saved = self.settings.get("export_formats", ["pdf"])
        for key, name, tip in self.FORMATS:
            b = QCheckBox(name)
            b.setToolTip(tip)
            b.setChecked(key in saved)
            lay.addWidget(b)
            self.fmt_boxes[key] = b
        lay.addWidget(self._section("Save in"))
        frow = QHBoxLayout()
        self.folder = QLineEdit(self._start_dir())
        self.folder.setToolTip("A saved song's files go in its own folder, with its audio; choose another if you like")
        pick = QPushButton("Choose…")
        pick.clicked.connect(self._pick)
        frow.addWidget(self.folder, 1)
        frow.addWidget(pick)
        lay.addLayout(frow)
        btns = QHBoxLayout()
        btns.addStretch()
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        go = QPushButton("Export")
        go.setObjectName("primary")
        go.clicked.connect(self._go)
        btns.addWidget(cancel)
        btns.addWidget(go)
        lay.addLayout(btns)
        self.table.setMinimumHeight(120)
        self.parts.setMinimumHeight(190)
        self.resize(720, 820)
        self.chord_sections = list(lead.sections)  # the parts as the chords tell them
        self.issues = songexport.check_chords(lead)
        self._fill()
        self._fill_parts()
        self._page(1 if self.issues else 0)
        if self.lyrics_box.isChecked() and self.title.text().strip():
            QTimer.singleShot(50, self._find)
        # opened while the AI is still finding the parts: they come into the list when it's done
        if (song_dir and getattr(lead, "parts_from", "") == "chords" and songform.available()
                and not songexport.firm_parts(song_dir)):
            self._ai_wait = QTimer(self)
            self._ai_wait.timeout.connect(self._ai_parts)
            self._ai_wait.start(2000)
            self.parts_lbl.setText("The AI is still finding the parts – they come here when it's done. "
                                   "Until then: a guess from where the chords repeat.")

    def _ai_parts(self):
        saved = songform.load(self.song_dir)
        if not saved:
            return
        self._ai_wait.stop()
        if getattr(self.lead, "parts_from", "") == "named":
            return  # the lyrics name the parts: those stay
        if [r[:2] for r in self._rows()] != getattr(self, "_filled", None):
            return  # corrected by hand meanwhile: those stay
        times = {}
        secs = songexport.sections_from_times(saved, [b[0] for b in self.lead.bars], len(self.lead.bars), times)
        if not secs:
            return
        self.lead.sections, self.lead.parts_from, self.lead.part_times = secs, "ai", times
        if self.lead.lyrics and self.lead.synced:  # the lyrics found already: to their first lines
            self.lead.sections = songexport.snap_to_lines(self.lead)
        self.issues = songexport.check_chords(self.lead)
        self._fill()
        self._fill_parts()
        self.lyrics_lbl.setText(self.lyrics_lbl.text().replace(" · verse and chorus from the lyrics", "")
                                + ("" if "found with AI" in self.lyrics_lbl.text() else " · the parts found with AI"))

    def _start_dir(self):
        if self.song_dir and os.path.isdir(self.song_dir):
            return self.song_dir
        return self.settings.get("export_dir") or QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)

    def _pick(self):
        f = choose_path(self, "Where to save the files", self.folder.text() or self._start_dir(), folder=True)
        if f:
            self.folder.setText(f)

    def _page(self, k):
        self.pages.setCurrentIndex(k)
        self.tab_parts.setChecked(k == 0)
        self.tab_check.setChecked(k == 1)

    KINDS = ["Intro", "Verse", "Pre-chorus", "Chorus", "Bridge", "Instrumental", "Outro"]

    def _fill_parts(self, secs=None):
        """The parts of the song in the list, to correct."""
        secs = self.lead.sections if secs is None else secs
        nb = len(self.lead.bars)
        self.parts.setRowCount(0)
        for sec in sorted(secs, key=lambda x: x[0]):
            self._part_row(sec[2], sec[0] + 1, nb)
        self._part_lengths()
        self._filled = [r[:2] for r in self._rows()]  # to tell later whether they were corrected by hand
        how = {"ai": "Found from the sound with AI.",
               "named": "As the lyrics name them.",
               "saved": "As you exported them last time."}.get(getattr(self.lead, "parts_from", ""),
                                                             "Found from where the chords and the lyrics repeat – a guess.")
        self.parts_lbl.setText(how + " Change a part's name or the bar it starts on if it's wrong; "
                               "numbers are given on export.")

    def _part_row(self, kind, first, nb):
        r = self.parts.rowCount()
        self.parts.insertRow(r)
        box = QComboBox()
        box.setObjectName("small")
        box.setEditable(True)
        box.addItems(self.KINDS)
        box.setCurrentText(kind)
        self.parts.setCellWidget(r, 0, box)
        spin = QSpinBox()
        spin.setRange(1, max(1, nb))
        spin.setValue(min(max(1, first), max(1, nb)))
        spin.valueChanged.connect(self._part_lengths)
        self.parts.setCellWidget(r, 1, spin)
        self.parts.setItem(r, 2, QTableWidgetItem(""))
        rm = QPushButton("✕")
        rm.setToolTip("Remove this part (the one before it runs on)")
        rm.setFixedWidth(34)
        rm.clicked.connect(lambda _=False, w=rm: self._remove_part(w))
        self.parts.setCellWidget(r, 3, rm)

    def _rows(self):
        out = []
        for r in range(self.parts.rowCount()):
            kind = self.parts.cellWidget(r, 0).currentText().strip() or "Part"
            out.append((self.parts.cellWidget(r, 1).value() - 1, kind, r))
        return sorted(out)

    def _part_lengths(self, *_):
        rows = self._rows()
        nb = len(self.lead.bars)
        for k, (first, kind, r) in enumerate(rows):
            end = rows[k + 1][0] if k + 1 < len(rows) else nb
            it = self.parts.item(r, 2)
            if it is not None:
                it.setText(str(max(0, end - first)))

    def _add_part(self):
        rows = self._rows()
        last = rows[-1][0] + 1 if rows else 0
        self._part_row("Verse", min(len(self.lead.bars), last + 4) or 1, len(self.lead.bars))
        self._part_lengths()

    def _remove_part(self, button):
        for r in range(self.parts.rowCount()):
            if self.parts.cellWidget(r, 3) is button:
                self.parts.removeRow(r)
                break
        self._part_lengths()

    def _parts_from_list(self):
        """The parts as they are in the list now: (first bar, bars, kind, number)."""
        rows = self._rows()
        nb = len(self.lead.bars)
        out, count = [], {}
        for k, (first, kind, _) in enumerate(rows):
            end = rows[k + 1][0] if k + 1 < len(rows) else nb
            if end <= first:
                continue
            num = 0
            if kind in ("Verse", "Chorus"):
                count[kind] = count.get(kind, 0) + 1
                num = count[kind]
            out.append((first, end - first, kind, num))
        return out

    def _section(self, text):
        l = QLabel(text.upper())
        l.setObjectName("value")
        l.setStyleSheet("margin-top: 6px;")
        return l

    def _fill(self):
        n = len(self.issues)
        self.check_lbl.setText(
            "The chords look right." if not n else
            f"{n} chord{'s' if n > 1 else ''} to look at – most likely mistakes in finding them. "
            "Choose what to use; the sheet in Stämma stays as it is.")
        self.table.setVisible(bool(n))
        self.table.setRowCount(n)
        self.uses = []
        for r, it in enumerate(self.issues):
            self.table.setItem(r, 0, QTableWidgetItem(str(it["bar"] + 1)))
            self.table.setItem(r, 1, QTableWidgetItem(self.lead.name(it["chord"])))
            self.table.setItem(r, 2, QTableWidgetItem(it["why"]))
            box = QComboBox()
            box.setObjectName("small")
            if it["fix"] is not None:
                box.addItem(self.lead.name(it["fix"]), it["fix"])
            else:
                box.addItem("Leave it out", "out")
            box.addItem(f"Keep {self.lead.name(it['chord'])}", "keep")
            self.table.setCellWidget(r, 3, box)
            self.uses.append(box)

    def _find(self):
        artist, title = self.artist.text().strip(), self.title.text().strip()
        if not title:
            self.lyrics_lbl.setText("Type the title first")
            return
        self.find_btn.setEnabled(False)
        self.lyrics_lbl.setText("Looking on lrclib.net …")
        album = self.album.text().strip()
        result = {}

        def run():  # on its own thread: a long answer doesn't freeze the window
            result["got"] = songexport.fetch_lyrics(artist, title, self.lead.length, album, log=E.log)

        t = threading.Thread(target=run, daemon=True)
        t.start()

        def check():
            if t.is_alive():
                QTimer.singleShot(150, check)
                return
            self._found(*result.get("got", (None, False)))
        QTimer.singleShot(150, check)

    def _found(self, lines, synced):
        self.find_btn.setEnabled(True)
        self.lead.lyrics, self.lead.synced = lines, synced
        if not lines:
            self.lyrics_lbl.setText("Not found – check the title and artist, or export without them")
            return
        shift = songexport.align_lyrics(self.lead, self.vocals_env)
        sung = sum(1 for _, w in lines if w and not songexport.marker(w))
        # the parts of the song from the lyrics: where they are named, or where the lines repeat
        # (parts found with AI are kept, unless the lyrics name the parts themselves)
        secs = songexport.lyric_sections(self.lead, named_only=getattr(self.lead, "parts_from", "") == "ai")
        if secs:
            self.lead.sections = secs
            named = sum(1 for _, w in lines if w and songexport.marker(w)) >= 2
            self.lead.parts_from = "named" if named else "lyrics"
        elif getattr(self.lead, "parts_from", "") != "hand":
            # the parts' starts moved to where their first lines are sung
            secs = songexport.snap_to_lines(self.lead)
            if secs == self.lead.sections:
                secs = None
            else:
                self.lead.sections = secs
        if secs:
            self.issues = songexport.check_chords(self.lead)
            self._fill()
            self._fill_parts()
        self.lyrics_lbl.setText(f"Found {sung} lines" + (", timed" if synced else ", not timed (they come after the chords)")
                                + (f" · moved {shift:+.1f} s to the singing" if abs(shift) >= 0.3 else "")
                                + (" · verse and chorus from the lyrics" if getattr(self.lead, "parts_from", "") in ("named", "lyrics") else
                                   " · the parts found with AI" if getattr(self.lead, "parts_from", "") == "ai" else ""))

    def _go(self):
        fmts = [k for k, b in self.fmt_boxes.items() if b.isChecked()]
        if not fmts:
            QMessageBox.information(self, APP_NAME, "Choose at least one format.")
            return
        lead = self.lead
        lead.title = self.title.text().strip() or "Untitled"
        lead.artist = self.artist.text().strip()
        lead.album = self.album.text().strip()
        if not self.lyrics_box.isChecked():
            lead.lyrics, lead.synced = None, False
        parts = self._parts_from_list()
        if parts:
            lead.sections = parts
        fixes = []
        for it, box in zip(self.issues, self.uses):
            use = box.currentData()
            if use == "keep":
                continue
            fixes.append((it["bar"], it["chord"], None if use == "out" else use))
        if fixes:
            songexport.apply_fixes(lead, fixes)
        folder = self.folder.text().strip()
        if not folder or not os.path.isdir(folder):
            folder = choose_path(self, "Where to save the files", self._start_dir(), folder=True)
            if not folder:
                return
        base = os.path.join(folder, lead.file_name())
        made, failed = leadsheet.write_files(lead, base, fmts, self.instrument, QApplication.font().family(), E.log)
        if folder != self.song_dir:
            self.settings["export_dir"] = folder
        self.settings["export_formats"] = fmts
        self.settings["export_lyrics"] = self.lyrics_box.isChecked()
        if made and self.song_dir and os.path.isdir(self.song_dir):
            try:  # the chord sheet shows the same parts from now on
                hand = [r[:2] for r in self._rows()] != getattr(self, "_filled", None)
                songexport.save_parts(self.song_dir, lead,
                                      "hand" if hand else getattr(lead, "parts_from", ""))
            except OSError:
                E.log(traceback.format_exc())
        msg = QMessageBox(self)
        msg.setWindowTitle(APP_NAME)
        msg.setText(("Saved " + ", ".join(made) + "." if made else "") +
                    ("\n\nCould not save:\n" + "\n".join(failed) if failed else ""))
        open_btn = msg.addButton("Open folder", QMessageBox.AcceptRole)
        msg.addButton("Close", QMessageBox.RejectRole)
        msg.exec()
        if msg.clickedButton() is open_btn:
            QDesktopServices.openUrl(QUrl.fromLocalFile(folder))
        if made:
            self.accept()


class SaveDialog(QDialog):
    """Shown when a recording stops: name it and choose what to keep."""

    def __init__(self, parent, name, seconds, nparts, settings, auto=False, album=""):
        super().__init__(parent)
        self.setObjectName("save")
        self.setWindowTitle("Save recording")
        self.setFixedWidth(480)
        v = QVBoxLayout(self)
        v.setSizeConstraint(QVBoxLayout.SetFixedSize)  # room for the wrapped hints
        v.setContentsMargins(22, 20, 22, 18)
        v.setSpacing(10)
        t = QLabel(f"Save the recording ({int(seconds) // 60}:{int(seconds) % 60:02d})")
        t.setObjectName("dlgTitle")
        v.addWidget(t)

        def field(text):
            lab = QLabel(text.upper())
            lab.setObjectName("field")
            v.addSpacing(4)
            v.addWidget(lab)

        field("Name")
        self.name = QLineEdit(name)
        self.name.selectAll()
        v.addWidget(self.name)
        tip = QLabel("The song and its tempo (BPM) are filled in automatically; the BPM is also "
                     "added to the name of every part."
                     + (f" Saved in its own folder, inside the album's folder “{album}”." if album
                        else " Saved in its own folder."))
        tip.setObjectName("hint")
        tip.setWordWrap(True)
        v.addWidget(tip)

        field("Save")
        self.mix = QCheckBox("The mix – exactly what you heard, in one file")
        self.parts = QCheckBox(f"Each part – {nparts} files at full volume, to mix yourself")
        self.zip = QCheckBox("Also as one .zip – to open on the phone in Stämma Player or Side B")
        self.zip.setChecked(settings.get("rec_zip", False))
        self.mix.setChecked(settings.get("rec_mix", True))
        self.parts.setChecked(settings.get("rec_parts", False) and nparts > 0)
        self.parts.setEnabled(nparts > 0)
        v.addWidget(self.mix)
        v.addWidget(self.parts)
        v.addWidget(self.zip)

        row = QHBoxLayout()
        row.setSpacing(10)
        col1, col2 = QVBoxLayout(), QVBoxLayout()
        for col, text in ((col1, "Format"), (col2, "Project for")):
            lab = QLabel(text.upper())
            lab.setObjectName("field")
            col.addWidget(lab)
        self.fmt = QComboBox()
        self.fmt.addItems(list(export.FORMATS))
        self.fmt.setCurrentText(settings.get("rec_format", "WAV"))
        self.fmt.setToolTip("WAV and FLAC are lossless, MP3 is smaller (320 kbit/s)")
        self.proj = QComboBox()
        for key, (text, _ext) in export.PROJECTS.items():
            self.proj.addItem(text, key)
        i = self.proj.findData(settings.get("rec_project", ""))
        self.proj.setCurrentIndex(max(i, 0))
        for c in (self.fmt, self.proj):
            c.setMinimumHeight(34)
        col1.addWidget(self.fmt)
        col2.addWidget(self.proj)
        row.addLayout(col1, 1)
        row.addLayout(col2, 3)
        v.addSpacing(4)
        v.addLayout(row)
        v.addSpacing(2)
        self.hint = QLabel()
        self.hint.setObjectName("hint")
        self.hint.setWordWrap(True)
        v.addWidget(self.hint)

        field("Lead sheet")  # written into the song's folder once its chords and parts are found
        srow = QHBoxLayout()
        srow.setSpacing(14)
        chosen = settings.get("rec_sheet", ["pdf"])
        self.sheet_boxes = {}
        for key, text in (("pdf", "PDF"), ("gp5", "Guitar Pro"), ("musicxml", "MusicXML"), ("cho", "ChordPro")):
            b = QCheckBox(text)
            b.setChecked(key in chosen)
            self.sheet_boxes[key] = b
            srow.addWidget(b)
        srow.addStretch(1)
        v.addLayout(srow)
        self.sheet_lyrics = QCheckBox("With the lyrics from lrclib.net")
        self.sheet_lyrics.setChecked(settings.get("rec_sheet_lyrics", True))
        v.addWidget(self.sheet_lyrics)
        sh = QLabel("The chords, the parts of the song and the lyrics, written next to the song when "
                    "they're found. To correct them: Export on the chord sheet.")
        sh.setObjectName("hint")
        sh.setWordWrap(True)
        v.addWidget(sh)

        if auto:  # Auto record goes on with the next song while this waits
            note = QLabel("Saving automatically, as shown here, when the next song ends – "
                          "a whole set can be recorded without you doing anything")
            note.setObjectName("autoNote")
            note.setWordWrap(True)
            v.addSpacing(2)
            v.addWidget(note)
        v.addSpacing(8)
        buttons = QHBoxLayout()
        self.discard = QPushButton("Discard")
        self.discard.setCursor(Qt.PointingHandCursor)
        self.save = QPushButton("Save")
        self.save.setObjectName("primary")
        self.save.setDefault(True)
        self.save.setCursor(Qt.PointingHandCursor)
        buttons.addWidget(self.discard)
        buttons.addStretch(1)
        buttons.addWidget(self.save)
        v.addLayout(buttons)
        self.discard.clicked.connect(self._discard)
        self.save.clicked.connect(self.accept)
        for w in (self.mix, self.parts):
            w.toggled.connect(self._update)
        self.proj.currentIndexChanged.connect(self._update)
        self._update()
        self.adjustSize()

    def _discard(self):
        self.reject()

    def reject(self):  # Discard, Esc and the window's close button all ask first
        if QMessageBox.question(self, "Save recording", "Throw this recording away?") == QMessageBox.Yes:
            super().reject()

    def _update(self):
        self.save.setEnabled(self.mix.isChecked() or self.parts.isChecked())
        if self.proj.currentData():
            self.hint.setText("One track per file, all starting at the same point. "
                              "Stämma keeps playing while this is open.")
        else:
            self.hint.setText(export.ALL_FILES_NOTE)

    def choices(self):
        return {"rec_mix": self.mix.isChecked(), "rec_parts": self.parts.isChecked(),
                "rec_format": self.fmt.currentText(), "rec_project": self.proj.currentData(),
                "rec_zip": self.zip.isChecked(),
                "rec_sheet": [k for k, b in self.sheet_boxes.items() if b.isChecked()],
                "rec_sheet_lyrics": self.sheet_lyrics.isChecked()}


class Notice(QFrame):
    """A message over the mixer while there is a gap in the sound, with a progress bar."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("notice")
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 16, 22, 16)
        lay.setSpacing(6)
        self.title = QLabel()
        self.title.setObjectName("noticeTitle")
        self.title.setAlignment(Qt.AlignCenter)
        self.text = QLabel()
        self.text.setObjectName("noticeText")
        self.text.setAlignment(Qt.AlignCenter)
        self.text.setWordWrap(True)
        self.bar = ProgressBar()
        lay.addWidget(self.title)
        lay.addWidget(self.text)
        lay.addSpacing(4)
        lay.addWidget(self.bar)
        self.setFixedWidth(420)
        self.hide()

    def show_message(self, title, text, progress=None):
        """progress: 0..1, or None for a moving 'busy' bar."""
        if self.title.text() != title:
            self.title.setText(title)
        if self.text.text() != text:
            self.text.setText(text)
            self.text.setVisible(bool(text))
        self.bar.set_value(progress)
        self.adjustSize()
        self.reposition()
        if not self.isVisible():
            self.show()
            self.raise_()

    def reposition(self):
        p = self.parentWidget()
        if p:
            self.move((p.width() - self.width()) // 2, int(p.height() * 0.30) - self.height() // 2)


class ProgressBar(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(6)
        self.value = None
        self.phase = 0.0

    def set_value(self, v):
        self.value = v
        self.phase = (self.phase + 0.025) % 1.0
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        track = QPainterPath()
        track.addRoundedRect(r, 3, 3)
        p.fillPath(track, QColor("#2A2E36"))
        if self.value is None:  # busy: a segment sliding across
            w = r.width() * 0.3
            x = r.left() + (r.width() + w) * self.phase - w
            seg = QRectF(max(x, r.left()), r.top(), min(x + w, r.right()) - max(x, r.left()), r.height())
        else:
            seg = QRectF(r.left(), r.top(), r.width() * min(max(self.value, 0.0), 1.0), r.height())
        if seg.width() > 0:
            bar = QPainterPath()
            bar.addRoundedRect(seg, 3, 3)
            p.fillPath(bar, QColor(ACCENT))


class BeatLight(QWidget):
    """A light that flashes on every beat of the click, in time with what you hear."""

    def __init__(self, color):
        super().__init__()
        self.color = QColor(color)
        self.glow = 0.0
        self.setFixedSize(18, 18)

    def set_glow(self, v):
        v = float(min(max(v, 0.0), 1.0))
        if abs(v - self.glow) > 0.01:
            self.glow = v
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#252930"))
        p.drawEllipse(QRectF(self.rect()).adjusted(1, 1, -1, -1))
        if self.glow > 0:
            c = QColor(self.color)
            c.setAlphaF(self.glow)
            p.setBrush(c)
            p.drawEllipse(QRectF(self.rect()).adjusted(1, 1, -1, -1))


class ClickCard(StemCard):
    """The click channel: like a part, plus tempo controls."""

    def __init__(self, on_change, on_solo, engine):
        super().__init__("click", "Click", "", on_change, on_solo)
        self.engine = engine
        self.solo_btn.hide()
        lay = self.layout()
        box = QVBoxLayout()
        box.setSpacing(4)
        self.bpm = QDoubleSpinBox()
        self.bpm.setObjectName("bpm")
        self.bpm.setRange(40, 240)
        self.bpm.setDecimals(1)
        self.bpm.setSingleStep(0.5)
        self.bpm.setButtonSymbols(QDoubleSpinBox.NoButtons)
        self.bpm.setAlignment(Qt.AlignCenter)
        self.bpm.setKeyboardTracking(False)
        self.bpm.setToolTip("Tempo – type a BPM to set it by hand")
        self.bpm.setValue(engine.manual_bpm)
        self.bpm.valueChanged.connect(self._typed)
        self.mode = QLabel("BPM · auto")
        self.mode.setObjectName("value")
        self.mode.setAlignment(Qt.AlignCenter)
        row = QHBoxLayout()
        row.setSpacing(4)
        self.half = QPushButton("½×")
        self.tap_btn = QPushButton("Tap")
        self.dbl = QPushButton("2×")
        for b, tip in ((self.half, "Half the tempo (Auto tempo keeps it for this song)"), (self.tap_btn, "Tap along with the beat you hear (T)"),
                       (self.dbl, "Double the tempo (Auto tempo keeps it for this song)")):
            b.setObjectName("mini")
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(tip)
            row.addWidget(b, 2 if b is self.tap_btn else 1)
        self.half.clicked.connect(lambda: self._scale(0.5))
        self.dbl.clicked.connect(lambda: self._scale(2.0))
        self.tap_btn.clicked.connect(self.tap)
        self.auto = QPushButton("Auto tempo")
        self.auto.setObjectName("toggle")
        self.auto.setCheckable(True)
        self.auto.setChecked(engine.click_mode == "auto")
        self.auto.setCursor(Qt.PointingHandCursor)
        self.auto.setToolTip("Find the tempo and the beat from the drums")
        self.auto.toggled.connect(self._auto)
        self.meter.hide()  # a level meter lags; the light shows the beat instead
        self.light = BeatLight(self.color)
        top = QHBoxLayout()
        top.setSpacing(6)
        top.addWidget(self.light, 0, Qt.AlignVCenter)
        top.addWidget(self.bpm, 1)
        box.addLayout(top)
        box.addWidget(self.mode)
        box.addLayout(row)
        box.addWidget(self.auto)
        lay.insertLayout(3, box)
        self.slider.setMinimumHeight(110)

    def _typed(self, v):
        if self.bpm.hasFocus():
            self.engine.manual_bpm = float(v)
            self.engine.tap_anchor = None  # line the beat up with the drums again
            self.engine.click_mode = "manual"
            self.auto.setChecked(False)

    def _scale(self, f):
        if not self.engine.scale_tempo(f):
            self.auto.blockSignals(True)
            self.auto.setChecked(False)
            self.auto.blockSignals(False)
        self._shown = None
        self.refresh()

    def tap(self):
        import time
        self.engine.tap(time.monotonic())
        if self.engine.click_mode == "manual":
            self.auto.setChecked(False)
        self.refresh()

    def _auto(self, on):
        self.engine.click_mode = "auto" if on else "manual"
        if on:
            self.engine.tap_anchor = None
        else:
            self.engine.manual_bpm = self.engine.current_bpm() or self.engine.manual_bpm
        self.refresh()

    def refresh(self):
        e = self.engine
        bpm, locked, meter, detected, beat = e.click_state()
        if bpm and e.click_mode == "auto":  # show a calm number, not every small correction
            shown = getattr(self, "_shown", None)
            self._shown = bpm if shown is None or abs(bpm / shown - 1) > 0.05 else shown + 0.02 * (bpm - shown)
            bpm = round(self._shown * 2) / 2
        else:
            self._shown = None
        if not self.bpm.hasFocus():
            self.bpm.blockSignals(True)
            self.bpm.setValue(bpm or e.manual_bpm)
            self.bpm.blockSignals(False)
        if e.click_mode == "auto":
            what = ("locked" if locked else "finding…") if bpm else "listening…"
        else:
            what = "tapped" if e.tap_anchor is not None else "manual"
        self.mode.setText(f"BPM · {what}")
        self.light.set_glow(self._glow() if self.is_on() else 0.0)

    def _glow(self):
        """1 right on a beat being heard now, fading out before the next."""
        e = self.engine
        g = getattr(e, "beat_grid", None)
        pp = e.play_pos
        now = time.monotonic()
        if g is None or pp is None or not e.click_ready() or not g.period or now - pp[0] > 1.0:
            return 0.0
        frac = g.phase(e._pos_at(now))
        return 0.0 if frac is None else float(np.exp(-frac * 7.0))


class ChordLane(QWidget):
    """The chords as blocks along time, with the bars of the click, the moment heard now
    a third of the way in. Clicking a chord in a saved song plays from there."""
    BEFORE, AFTER = 3.0, 9.0  # seconds shown before and after now

    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self.state = None
        self.setMinimumHeight(64)
        self.setCursor(Qt.PointingHandCursor)

    def _x(self, pos, now):
        w = self.width()
        return (pos - now) / (E.SR * (self.BEFORE + self.AFTER)) * w + w * self.BEFORE / (self.BEFORE + self.AFTER)

    def mousePressEvent(self, ev):
        st = self.state
        e = self.panel.engine
        if not st or not e.file_mode or st["now"] is None:
            return
        w = self.width()
        pos = st["now"] + (ev.position().x() / w * (self.BEFORE + self.AFTER) - self.BEFORE) * E.SR
        for a, b, c in st["timeline"]:  # a chord: from its start
            if a <= pos < b and c is not None:
                pos = a
                break
        e.seek(max(pos / E.SR - 0.05, 0))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor(LINE), 1))
        p.setBrush(QColor(BG2))
        p.drawRoundedRect(r, 10, 10)
        st = self.state
        if not st or st["now"] is None:
            return
        now, h = st["now"], self.height()
        p.setClipRect(r.adjusted(1, 1, -1, -1))
        lo, hi = now - self.BEFORE * E.SR, now + self.AFTER * E.SR
        # not analysed yet (live: what hasn't been separated)
        ahead = st.get("ahead")
        if ahead is not None and ahead < hi:
            x = max(self._x(ahead, now), 0)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 60))
            p.drawRect(QRectF(x, 0, self.width() - x, h))
        # the chords
        f = QFont(self.font())
        f.setPixelSize(15)
        f.setBold(True)
        p.setFont(f)
        small = QFont(f)
        small.setPixelSize(11)
        spell, key = self.panel.spelling(st)
        outside = []  # names drawn beside their block: (row, left, right)
        for a, b, c in st["timeline"]:
            if b < lo or a > hi or c is None:
                continue
            x0, x1 = self._x(a, now) + 1.5, self._x(b, now) - 1.5
            if x1 - x0 < 3:
                continue
            here = a <= now < b
            box = QRectF(x0, 12, x1 - x0, h - 28)
            fill = QColor(ACCENT if here else CARD_HI)
            if here:
                fill.setAlphaF(0.18)
            p.setPen(QPen(QColor(ACCENT if here else LINE_HI), 1))
            p.setBrush(fill)
            p.drawRoundedRect(box, min(7, box.width() / 2), 7)
            text = self.panel.label(c, spell, key)
            p.setPen(QColor(ACCENT if here else TEXT))
            # the name in the part of the block that is seen, smaller if need be; a quick
            # chord too short for its name gets it above the block (below, if a name above
            # is in the way)
            vl, vr = max(x0, 2.0), min(x1, self.width() - 2.0)
            box = QRectF(vl, box.top(), max(vr - vl, 0), box.height())
            p.setFont(f)
            if p.fontMetrics().horizontalAdvance(text) <= box.width() - 10:
                p.drawText(box.adjusted(7, 0, -4, 0), Qt.AlignVCenter | Qt.AlignLeft, text)
                continue
            p.setFont(small)
            tw = p.fontMetrics().horizontalAdvance(text)
            if tw <= box.width() - 4:
                p.drawText(box, Qt.AlignCenter, text)
                p.setFont(f)
                continue
            mid = box.center().x()
            left, right = mid - tw / 2 - 2, mid + tw / 2 + 2
            row = 0
            if any(r == 0 and left < rr and right > ll for r, ll, rr in outside):
                row = 1
            outside.append((row, left, right))
            band = QRectF(left, 0, right - left, 12) if row == 0 else QRectF(left, h - 16, right - left, 14)
            p.drawText(band, Qt.AlignCenter, text)
            p.setFont(f)
        # the bars and beats of the click
        e = self.panel.engine
        g = getattr(e, "beat_grid", None)
        if g is not None and g.period and e.click_ready():
            k = g.beat_number(lo)
            while True:
                b = g.beat_pos(k)
                if b > hi:
                    break
                bar = (k - g.downbeat_k) % g.meter == 0
                x = self._x(b, now)
                c = QColor(MUTED if bar else LINE_HI)
                c.setAlphaF(0.55 if bar else 1.0)
                p.setPen(QPen(c, 1.2 if bar else 1))
                p.drawLine(QPointF(x, 4 if bar else h - 12), QPointF(x, h - 4))
                k += 1
        # key changes
        for a, tonic, minor in st.get("keys") or []:
            if a > 0 and lo <= a <= hi:
                x = self._x(a, now)
                f2 = QFont(self.font()); f2.setPixelSize(10); f2.setBold(True)
                p.setFont(f2)
                p.setPen(QColor(MUTED))
                p.drawText(QPointF(x + 3, h - 3), "Key: " + harmony.key_name(tonic, minor))
        # now
        x = self._x(now, now)
        p.setPen(QPen(QColor(ACCENT), 2))
        p.drawLine(QPointF(x, 3), QPointF(x, h - 3))


class VoiceCard(StemCard):
    """The voice channel: says the next chord, counts down to it and names the parts of the song.
    Like a part, plus the voice, the language and how much it says."""

    def __init__(self, on_change, on_solo, engine, settings):
        super().__init__("voice", "Voice", "", on_change, on_solo)
        self.engine = engine
        self.solo_btn.hide()
        self.meter.hide()
        box = QVBoxLayout()
        box.setSpacing(4)
        self.who = QComboBox()
        self.lang = QComboBox()
        self.level = QComboBox()
        for b, items, key, default, tip in (
                (self.who, voicemod.GENDERS, "voice_gender", "female", "A female or a male voice"),
                (self.lang, voicemod.LANGS, "voice_lang", "en", "The language the voice speaks"),
                (self.level, {k: k for k in voicemod.LEVELS}, "voice_level", "Normal",
                 "How much the voice says:\n" + "\n".join(f"{k}: {v}" for k, v in voicemod.LEVEL_TIPS.items()))):
            b.setObjectName("small")
            b.setToolTip(tip)
            for k, text in items.items():
                b.addItem(text, k)
            i = b.findData(settings.get(key, default))
            b.setCurrentIndex(max(0, i))
            b.currentIndexChanged.connect(self._changed)
            box.addWidget(b)
        lay = self.layout()
        lay.insertLayout(3, box)
        self.slider.setMinimumHeight(110)
        self._changed()
        if not voicemod.available():
            self.setToolTip("The voice's words aren't installed in this version")

    def _changed(self, *_):
        self.engine.voice.configure(self.lang.currentData(), self.who.currentData(), self.level.currentData())

    def settings(self):
        return {"voice_gender": self.who.currentData(), "voice_lang": self.lang.currentData(),
                "voice_level": self.level.currentData()}


class ChordShape(QWidget):
    """A small guitar chord box: six strings, the frets to hold, x for strings not played,
    o for open strings, and the barre."""
    W, H = 106, 80

    def __init__(self):
        super().__init__()
        self.shape = None
        self.setFixedSize(self.W, self.H)

    def set_chord(self, chord):
        shape = harmony.guitar_shape(chord)
        if shape != self.shape:
            self.shape = shape
            self.setToolTip("" if shape is None else
                            "Guitar, low E to high E: " + " ".join("x" if f < 0 else str(f) for f in shape[0]))
            self.update()

    def paintEvent(self, ev):
        if not self.shape:
            return
        frets, barre = self.shape
        played = [f for f in frets if f > 0]
        base = barre if barre else (1 if not played or max(played) <= 4 else min(played))
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        x0, dx, y0, dy, rows = 8, 12, 17, 14.5, 4
        xs = [x0 + i * dx for i in range(6)]
        y1 = y0 + rows * dy
        p.setPen(QPen(QColor(LINE_HI), 1))
        for x in xs:
            p.drawLine(QPointF(x, y0), QPointF(x, y1))
        for r in range(rows + 1):
            p.drawLine(QPointF(xs[0], y0 + r * dy), QPointF(xs[-1], y0 + r * dy))
        if base == 1:  # the nut
            p.setPen(QPen(QColor(MUTED), 3))
            p.drawLine(QPointF(xs[0], y0 - 1.5), QPointF(xs[-1], y0 - 1.5))
        else:
            p.setPen(QColor(TEXT))
            f = p.font(); f.setPixelSize(13); f.setBold(True); p.setFont(f)
            p.drawText(QRectF(xs[-1] + 9, y0, self.W - xs[-1] - 9, dy), Qt.AlignLeft | Qt.AlignVCenter, f"{base}fr")
        f = p.font(); f.setPixelSize(12); f.setBold(True); p.setFont(f)
        for x, fr in zip(xs, frets):  # x and o above the nut
            if fr <= 0:
                p.setPen(QColor(DIM if fr < 0 else MUTED))
                p.drawText(QRectF(x - 7, 0, 14, 14), Qt.AlignCenter, "×" if fr < 0 else "o")
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(ACCENT))
        if barre:  # one finger across the strings from the root
            on = [i for i, fr in enumerate(frets) if fr == barre]
            if len(on) > 1:
                y = y0 + (barre - base + 0.5) * dy
                p.drawRoundedRect(QRectF(xs[on[0]] - 5, y - 5, xs[on[-1]] - xs[on[0]] + 10, 10), 5, 5)
        for x, fr in zip(xs, frets):
            if fr > 0 and not (barre and fr == barre):
                p.drawEllipse(QPointF(x, y0 + (fr - base + 0.5) * dy), 5, 5)
        p.end()


class PianoKeys(QWidget):
    """A small keyboard, C3 to E5, with a piano voicing of the chord: the left hand's bass note
    blue, the right hand's chord orange. Each chord's voicing moves as little as it can from the
    one before, as a pianist would play them one after another."""
    LOW, HIGH = 48, 76  # C3 … E5
    W, H = 180, 80

    def __init__(self):
        super().__init__()
        self.notes = None
        self.chord = None
        self.setFixedSize(self.W, self.H)

    def set_chord(self, chord, follow=True):
        if chord == self.chord:
            return
        self.chord = chord
        notes = harmony.piano_voicing(chord, self.notes if follow else None)
        if notes != self.notes:
            self.notes = notes
            names = "CDEFGAB"
            sp = harmony.MIXED
            self.setToolTip("" if not notes else
                            "Piano – blue: the bass note, for the left hand (" + sp[notes[0] % 12] +
                            str(notes[0] // 12 - 1) + ")\norange: the chord, for the right hand (" +
                            " ".join(sp[n % 12] + str(n // 12 - 1) for n in notes[1:]) + ")")
            self.update()

    @staticmethod
    def _white(n):
        return n % 12 in (0, 2, 4, 5, 7, 9, 11)

    def _layout(self):
        whites = [n for n in range(self.LOW, self.HIGH + 1) if self._white(n)]
        kw = (self.width() - 2) / len(whites)  # the size it was given, which a card may make smaller
        top, h = 2.0, self.height() - 4.0
        rects = {}
        for i, n in enumerate(whites):
            rects[n] = QRectF(1 + i * kw, top, kw, h)
        for n in range(self.LOW, self.HIGH + 1):
            if not self._white(n):
                left = rects[n - 1]
                rects[n] = QRectF(left.right() - kw * 0.32, top, kw * 0.64, h * 0.6)
        return rects, kw

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rects, kw = self._layout()
        on = set(self.notes[1:]) if self.notes else set()
        bass = self.notes[0] if self.notes else None
        for n, r in rects.items():
            if self._white(n):
                p.setPen(QPen(QColor("#9AA0AA"), 0.8))
                p.setBrush(QColor("#D9DCE2"))
                p.drawRoundedRect(r, 2, 2)
        for n, r in rects.items():
            if not self._white(n):
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#1A1D23"))
                p.drawRoundedRect(r, 1.5, 1.5)
        rad = kw * 0.4
        for n in list(on) + ([bass] if bass is not None else []):
            if n not in rects:
                continue
            r = rects[n]
            y = r.bottom() - rad - 3 if self._white(n) else r.bottom() - rad - 2
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#5AA9F0" if n == bass else ACCENT))
            p.drawEllipse(QPointF(r.center().x(), y), rad, rad)


class FifthsCircle(QWidget):
    """The circle of fifths: major chords outside, their relative minors inside. The chords
    of the key are lit (the key's own chord brightest), the chord heard now is ringed."""
    ORDER = [0, 7, 2, 9, 4, 11, 6, 1, 8, 3, 10, 5]  # C G D A E B F♯ D♭ A♭ E♭ B♭ F

    def __init__(self, panel, size=136):
        super().__init__()
        self.panel = panel
        self.key = None      # (tonic, minor)
        self.chord = None    # (root, suffix, bass)
        self.spell = harmony.MIXED
        self.big = None      # the large circle in its own window, when open
        self.hover = False
        if size:
            self.setFixedSize(size, size)
            self.setCursor(Qt.PointingHandCursor)
            self.setToolTip("Circle of fifths: major chords outside, minor inside (a = A minor). The chords of "
                            "the key are lit, the chord heard now is ringed. I – IV – V sit side by side.\n"
                            "Click to open it large in a window of its own.")
        else:
            self.setMinimumSize(240, 240)

    def mousePressEvent(self, ev):
        """Click: the circle large, in a window of its own that follows the music."""
        if self.big is not None or self.width() > 200:
            return
        dlg = QDialog(self.window())
        dlg.setWindowTitle("Circle of fifths")
        dlg.setStyleSheet(f"background: {CARD};")
        lay = QVBoxLayout(dlg)
        self.big = FifthsCircle(self.panel, size=0)
        self.big.set(self.key, self.chord, self.spell)
        lay.addWidget(self.big)
        dlg.resize(420, 420)
        dlg.finished.connect(lambda _: setattr(self, "big", None))
        dlg.setAttribute(Qt.WA_DeleteOnClose)
        dlg.show()

    def enterEvent(self, ev):
        self.hover = True
        self.update()

    def leaveEvent(self, ev):
        self.hover = False
        self.update()

    def set(self, key, chord, spell):
        if self.big is not None:
            self.big.set(key, chord, spell)
        if (key, chord, spell) != (self.key, self.chord, self.spell):
            self.key, self.chord, self.spell = key, chord, spell
            self.update()

    def paintEvent(self, _):
        import math
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        cx, cy = self.width() / 2, self.height() / 2
        R = min(cx, cy) - 1
        MID, IN = R * 0.64, R * 0.27
        fs = R / 5.6  # letter size follows the circle
        home = None  # where the key's I is on the circle (its relative major for a minor key)
        if self.key:
            t, minor = self.key
            home = self.ORDER.index((t + 3) % 12 if minor else t)
        cur_ring = None
        if self.chord:
            r, sfx, _ = self.chord
            fam = harmony.SUFFIX_FAMILY.get(sfx, "M")
            if fam == "m":
                cur_ring = ("in", self.ORDER.index((r + 3) % 12))
            elif fam in ("M", "s", "a"):
                cur_ring = ("out", self.ORDER.index(r % 12))
            elif fam == "d":  # a diminished chord: the minor ring, a semitone above its root's major
                cur_ring = ("in", self.ORDER.index((r + 3) % 12))
        numbers = self.panel.numbers.isChecked() and self.key is not None
        f = QFont(self.font())
        for ring, (r0, r1) in (("out", (MID, R)), ("in", (IN, MID))):
            f.setPixelSize(max(9, round(fs if ring == "out" else fs * 0.86)))
            f.setBold(True)
            p.setFont(f)
            for i in range(12):
                a0 = 90 - (i * 30) - 15  # Qt angles: degrees, counter-clockwise from 3 o'clock
                path = QPainterPath()
                path.arcMoveTo(QRectF(cx - r1, cy - r1, 2 * r1, 2 * r1), a0)
                path.arcTo(QRectF(cx - r1, cy - r1, 2 * r1, 2 * r1), a0, 30)
                path.arcTo(QRectF(cx - r0, cy - r0, 2 * r0, 2 * r0), a0 + 30, -30)
                path.closeSubpath()
                lit = home is not None and (min((i - home) % 12, (home - i) % 12) <= 1
                                            or (ring == "in" and i == (home + 2) % 12))  # vii°
                tonic = home is not None and i == home and ((ring == "in") == bool(self.key[1]))
                fill = QColor(ACCENT)
                fill.setAlphaF(0.42 if tonic else 0.16 if lit else 0.0)
                if not lit:
                    fill = QColor(CARD_HI)
                p.setPen(QPen(QColor(LINE), 1))
                p.setBrush(fill)
                p.drawPath(path)
                pc = self.ORDER[i] if ring == "out" else (self.ORDER[i] + 9) % 12
                dim = ring == "in" and home is not None and i == (home + 2) % 12
                chord = (pc, "" if ring == "out" else ("dim" if dim else "m"), None)
                if numbers and lit:
                    text = harmony.roman(chord, *self.key)
                elif ring == "in":  # minor chords as a small letter, as on most circles: a, e, f♯
                    text = self.spell[pc].lower() + ("°" if dim else "")
                else:
                    text = harmony.name(chord, self.spell)
                mid = math.radians(90 - i * 30)
                rr = (r0 + r1) / 2
                x, y = cx + rr * math.cos(mid), cy - rr * math.sin(mid)
                p.setPen(QColor(TEXT if lit else MUTED))
                p.drawText(QRectF(x - fs * 2, y - fs, fs * 4, fs * 2), Qt.AlignCenter, text)
        if cur_ring:
            ring, i = cur_ring
            r0, r1 = (MID, R) if ring == "out" else (IN, MID)
            a0 = 90 - (i * 30) - 15
            path = QPainterPath()
            path.arcMoveTo(QRectF(cx - r1, cy - r1, 2 * r1, 2 * r1), a0)
            path.arcTo(QRectF(cx - r1, cy - r1, 2 * r1, 2 * r1), a0, 30)
            path.arcTo(QRectF(cx - r0, cy - r0, 2 * r0, 2 * r0), a0 + 30, -30)
            path.closeSubpath()
            p.setPen(QPen(QColor(ACCENT), max(2.0, R / 30)))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
        if self.width() <= 200:
            self._draw_enlarge(p)

    def _draw_enlarge(self, p):
        """A small "open large" badge in the corner, so it's clear the circle can be clicked;
        on hover the circle gets an accent edge too."""
        w, h = self.width(), self.height()
        if self.hover:
            p.setPen(QPen(QColor(ACCENT), 1.5))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QRectF(1, 1, w - 2, h - 2))
        s = 22.0
        box = QRectF(w - s - 1, h - s - 1, s, s)
        p.setPen(QPen(QColor(ACCENT if self.hover else LINE), 1))
        p.setBrush(QColor(CARD_HI))
        p.drawRoundedRect(box, 6, 6)
        # two arrows pointing out to the corners: ⤢
        pen = QPen(QColor(ACCENT if self.hover else TEXT), 1.6)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        x0, y0, x1, y1 = box.left() + 6, box.top() + 6, box.right() - 6, box.bottom() - 6
        p.drawLine(QPointF(x0, y1), QPointF(x1, y0))
        a = 4.0
        p.drawLine(QPointF(x1, y0), QPointF(x1 - a, y0))
        p.drawLine(QPointF(x1, y0), QPointF(x1, y0 + a))
        p.drawLine(QPointF(x0, y1), QPointF(x0 + a, y1))
        p.drawLine(QPointF(x0, y1), QPointF(x0, y1 - a))


class ChordPanel(QFrame):
    """The chord heard now, the next one, the key, and the chords along time."""

    INSTRUMENTS = {"guitar": "Guitar", "piano": "Piano", "both": "Guitar + piano"}

    def __init__(self, engine, numbers=False, simple=False, pos_numbering="root", instrument="guitar"):
        super().__init__()
        self.setObjectName("panel")
        self.engine = engine
        self.message = ""
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(14)
        left = QVBoxLayout()
        left.setSpacing(0)
        self.now = QLabel("–")
        self.now.setObjectName("chordNow")
        self.now.setMinimumWidth(150)
        self.next = QLabel()
        self.next.setObjectName("status")
        self.key = QLabel()
        self.key.setObjectName("value")
        self.shape = ChordShape()
        self.piano = PianoKeys()
        left.addWidget(self.now)
        under = QHBoxLayout()  # the guitar shape, with what comes next and the key beside it
        under.setSpacing(12)
        under.addWidget(self.shape, 0, Qt.AlignTop)
        under.addWidget(self.piano, 0, Qt.AlignTop)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(self.next)
        texts.addWidget(self.key)
        self.solo = QLabel()
        self.solo.setObjectName("value")
        self.solo.setToolTip("A scale to solo with in the key. Open the chord sheet for more scales "
                             "and where the notes are on the guitar neck.")
        texts.addWidget(self.solo)
        texts.addStretch()
        under.addLayout(texts, 1)
        left.addLayout(under)
        left.addStretch()
        # a fixed width, so the chord lane beside it never moves or changes scale as the
        # names change length (that made it jump at every chord change)
        holder = self.holder = QWidget()
        holder.setLayout(left)
        holder.setFixedWidth(250)
        left.setContentsMargins(0, 0, 0, 0)
        for lbl in (self.now, self.next, self.key, self.solo):
            lbl.setMinimumWidth(0)
            lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        lay.addWidget(holder)
        self.lane = ChordLane(self)
        lay.addWidget(self.lane, 1)
        side = QVBoxLayout()
        side.setSpacing(6)
        self.numbers = QPushButton("I – IV – V")
        self.numbers.setObjectName("toggle")
        self.numbers.setCheckable(True)
        self.numbers.setChecked(numbers)
        self.numbers.setCursor(Qt.PointingHandCursor)
        self.numbers.setToolTip("Show the chords as numbers in the key (Roman numerals)")
        self.numbers.toggled.connect(lambda _: self.refresh())
        side.addWidget(self.numbers)
        self.sheet_btn = QPushButton("Sheet")
        self.sheet_btn.setObjectName("toggle")
        self.sheet_btn.setCursor(Qt.PointingHandCursor)
        self.sheet_btn.setToolTip("The song's chords bar by bar, and scales to solo with")
        self.sheet_btn.setCheckable(True)  # lit while the sheet is open
        self.sheet_btn.toggled.connect(lambda on: self.open_sheet() if on else self.close_sheet())
        side.addWidget(self.sheet_btn)
        self.simple = QPushButton("Simplify")
        self.simple.setObjectName("toggle")
        self.simple.setCheckable(True)
        self.simple.setChecked(simple)
        self.simple.setCursor(Qt.PointingHandCursor)
        self.simple.setToolTip("Simplify: plain chords on their root (Am7 → Am, Fmaj7 → F), without the quick "
                               "chords in between")
        self.simple.toggled.connect(self._simple_changed)
        side.addWidget(self.simple)
        self.instr_btn = QPushButton()
        self.instr_btn.setCursor(Qt.PointingHandCursor)
        self.instr_btn.setToolTip("The chord shapes for guitar, piano or both – click to change")
        self.instr_btn.clicked.connect(self._next_instrument)
        side.addWidget(self.instr_btn)
        side.addStretch()
        self._simple_cache = (None, None)
        self.pos_numbering = pos_numbering  # how the chord sheet names scale positions
        self.settings_ref = None
        self.sheet = None
        self._solo_sig = None
        self.circle = FifthsCircle(self)
        lay.addWidget(self.circle, 0, Qt.AlignVCenter)
        lay.addLayout(side)
        self.set_instrument(instrument if instrument in self.INSTRUMENTS else "guitar")

    def set_instrument(self, mode):
        """Guitar, piano or both: which chord shapes show, here and on the chord sheet."""
        self.instrument = mode
        self.instr_btn.setText(self.INSTRUMENTS[mode])
        self.shape.setVisible(mode != "piano")
        self.piano.setVisible(mode != "guitar")
        # both shapes side by side need more room; the width stays fixed per choice, so the
        # chord lane beside it doesn't jump at chord changes
        self.holder.setFixedWidth({"guitar": 250, "piano": 324, "both": 430}[mode])
        if self.sheet is not None:
            self.sheet.instrument_changed()

    def _next_instrument(self):
        order = list(self.INSTRUMENTS)
        self.set_instrument(order[(order.index(self.instrument) + 1) % len(order)])

    def spelling(self, st):
        key = st.get("key") if st else None
        return (harmony.key_spell(*key) if key else harmony.MIXED), key

    def label(self, chord, spell, key):
        if self.numbers.isChecked() and key:
            return harmony.roman(chord, *key)
        return harmony.name(chord, spell)

    def _simple_changed(self, on):
        if self.sheet is not None:
            self.sheet.simple_btn.blockSignals(True)
            self.sheet.simple_btn.setChecked(on)
            self.sheet.simple_btn.blockSignals(False)
        self.refresh()

    def view_state(self, st):
        """The chord state as shown: with Simplify on, plain chords without the quick ones between."""
        if st is None or not self.simple.isChecked() or not st["timeline"]:
            return st
        tl = st["timeline"]
        e = self.engine
        g = getattr(e, "beat_grid", None)
        # quick: up to about a beat (a chord of two beats or more stays)
        min_len = 1.1 * g.period if g is not None and g.period and e.click_ready() else 0.7 * E.SR
        key = (len(tl), tl[0][:2], tl[-1][:2], round(min_len))
        if self._simple_cache[0] != key:
            self._simple_cache = (key, harmony.simple_timeline(tl, min_len))
        return dict(st, timeline=self._simple_cache[1])

    def close_sheet(self):
        if self.sheet is not None:
            self.sheet.hide()

    def open_sheet(self):
        if not self.sheet_btn.isChecked():
            self.sheet_btn.setChecked(True)  # (opens it through the button)
            return
        if self.sheet is None:
            self.sheet = ChordSheet(self)
        self.sheet.show()
        self.sheet.raise_()
        self.sheet.activateWindow()
        self.refresh()

    def _update_solo(self, st, spell, key):
        tl = st["timeline"] if st else []
        sig = (len(tl), key, spell)
        if sig == self._solo_sig:
            return
        self._solo_sig = sig
        sc = harmony.solo_scales(tl, key)
        short = {"minor pentatonic": "min pent", "major pentatonic": "maj pent", "blues scale": "blues",
                 "major scale": "major", "natural minor": "minor", "mixolydian": "mixolydian", "dorian": "dorian"}
        nsp = harmony.note_spell(*key) if key else spell
        self.solo.setText(("SOLO  " + (nsp[sc[0][1]] + " " + short.get(sc[0][0], sc[0][0])).upper()) if sc else "")
        self.solo.setToolTip((f"Solo with the {nsp[sc[0][1]]} {sc[0][0]}: {sc[0][3]}. " if sc else "")
                             + "Open the chord sheet for more scales and where the notes are on the neck.")

    def refresh(self):
        e = self.engine
        st = self.view_state(e.chord_state())
        if self.sheet is not None and self.sheet.isVisible() and st is not None:  # stopped: the sheet stays
            sp, k = self.spelling(st)
            cur = harmony.chord_at(st["timeline"], st["now"])[0] if st and st["now"] is not None else None
            self.sheet.refresh(st, sp, k, cur)
        if not self.isVisible():
            return
        self.lane.state = st
        self.lane.update()
        if st is None:
            self.shape.set_chord(None)
            self.piano.set_chord(None)
            self.circle.set(None, None, harmony.MIXED)
            self.now.setText("–")
            self.next.setText("Press Start, or open a saved song")
            self.key.setText("")
            self.solo.setText("")
            self._solo_sig = None
            return
        spell, key = self.spelling(st)
        cur, nxt = harmony.chord_at(st["timeline"], st["now"]) if st["now"] is not None else (None, None)
        self.now.setText(self.label(cur[2], spell, key) if cur else "–")
        self.shape.set_chord(cur[2] if cur else None)
        if self.piano.isVisible():
            self.piano.set_chord(cur[2] if cur else None)
        self.circle.set(key, cur[2] if cur else None, spell)
        if self.message and e.file_mode:
            self.next.setText(self.message)
        elif nxt:
            text = "Next  " + self.label(nxt[2], spell, key)
            g = getattr(e, "beat_grid", None)
            if g is not None and g.period and e.click_ready():
                n = int(round((nxt[0] - st["now"]) / g.period))
                if n >= 1:
                    text += f"  ·  in {n} beat{'s' if n != 1 else ''}"
            self.next.setText(text)
        else:
            self.next.setText("Listening for chords…" if not e.file_mode else "")
        self.key.setText(("KEY  " + harmony.key_name(*key).upper()) if key else "")
        self._update_solo(st, spell, key)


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


class Fretboard(QWidget):
    """A guitar neck, frets 0–17, with the notes of a scale: the root orange, the notes of the
    chord heard now ringed in white (small white circles: chord notes outside the scale). The
    scale's positions (the five pentatonic boxes, or three notes per string) are numbered
    above the neck; with one chosen, it is outlined and the notes outside it fade."""
    FRETS = 17
    TOP = 36  # room for the position bars above the neck

    def __init__(self):
        super().__init__()
        self.scale = None   # (root, intervals)
        self.chord = set()
        self.spell = harmony.MIXED
        self.positions = []  # per position: {(string 0 = low E, fret)}
        self.selected = set()  # positions switched on; none: all of the neck
        self.touched = False   # positions picked by hand (else position 1 is on)
        self.numbering = "root"  # "root", "minor" or "caged": how the positions are named
        self.blue = None      # the blues scale's ♭5, shown in blue
        self.on_position = lambda k: None
        self.setMinimumHeight(260)
        self.setMinimumWidth(600)

    def set(self, scale, chord, spell):
        if scale != self.scale:
            # the area of the neck in use, so a new scale (or the next chord's) stays there
            centers = [sum(f for _, f in self.positions[k]) / len(self.positions[k]) for k in self.selected
                       if k < len(self.positions)]
            self.scale = scale
            self.positions = []
            if scale:
                root, ivs = scale
                ivs = tuple(sorted(set(ivs)))
                # the blues scales: a pentatonic box with the blue note added (♭5, or ♭3 in major blues)
                base, extra = {harmony.SCALES["blues scale"]: ((0, 3, 5, 7, 10), 6),
                               harmony.SCALES["major blues"]: ((0, 2, 4, 7, 9), 3)}.get(ivs, (ivs, None))
                for pos in harmony.scale_positions(root, base, self.FRETS):
                    cells = set(pos)
                    if extra is not None:
                        cells |= set(harmony.blues_extra(root, pos, extra))
                    self.positions.append(cells)
                self.blue = (root + extra) % 12 if extra is not None else None
            mid = lambda k: sum(f for _, f in self.positions[k]) / len(self.positions[k])
            if centers and self.positions:  # the positions nearest to those in use before
                self.selected = {min(range(len(self.positions)), key=lambda k: abs(mid(k) - c)) for c in centers}
            else:
                self.selected = set()
            if not self.selected and not self.touched and self.positions:  # at first: position 1
                self.selected = {min(range(len(self.positions)), key=self.rank)}
            self.update()
        if (chord, spell) != (self.chord, self.spell):
            self.chord, self.spell = chord, spell
            self.update()

    NUMBERINGS = {"root": "From the root", "minor": "From minor box 1", "caged": "CAGED"}
    CAGED = ["E", "D", "C", "A", "G"]  # the chord shape in each pentatonic position, from the root

    def _major(self):
        return bool(self.scale) and 4 in self.scale[1]

    def rank(self, k):
        """Where position k (k = 0 starts on the root) comes in the chosen numbering, from 0."""
        n = len(self.positions)
        if self.numbering == "caged" and n == 5:
            return "CAGED".index(self.CAGED[k])
        if self.numbering in ("minor", "caged") and self._major():
            return (k - (4 if n == 5 else 5)) % n  # the relative minor's root (6th note) is 1
        return k

    def label(self, k):
        if self.numbering == "caged" and len(self.positions) == 5:
            return self.CAGED[k]
        return str(self.rank(k) + 1)

    def _row(self, k):
        """Which of the two rows above the neck position k's bar goes in: neighbours up the neck alternate."""
        along = sorted(range(len(self.positions)), key=lambda j: min(f for _, f in self.positions[j]))
        return along.index(k) % 2

    def color(self, k):
        return QColor(POS_COLORS[self.rank(k) % len(POS_COLORS)])

    def set_numbering(self, numbering):
        self.numbering = numbering
        if not self.touched and self.positions:  # position 1 in the new numbering
            self.selected = {min(range(len(self.positions)), key=self.rank)}
        self.update()

    def toggle_position(self, k):
        """Switch a position on or off; None: all off (the whole neck)."""
        self.touched = True
        if k is None:
            self.selected = set()
        elif k == "all":
            self.selected = set(range(len(self.positions)))
        else:
            self.selected ^= {k}
        self.update()

    def _geometry(self):
        w, h = self.width(), self.height()
        left, right, bot = 34, 14, 32  # bot: room for the fret numbers under the neck
        fw = (w - left - right) / (self.FRETS + 0.6)
        dy = (h - self.TOP - bot) / 5.9  # six strings and a little neck above and below
        return left, self.TOP + 0.45 * dy, fw, dy

    def _span(self, cells):
        left, top, fw, dy = self._geometry()
        lo, hi = min(f for _, f in cells), max(f for _, f in cells)
        x0 = left + (0.0 if lo == 0 else lo - 0.4) * fw
        x1 = left + (hi + 0.6) * fw
        return x0, x1

    def mousePressEvent(self, ev):
        y, x = ev.position().y(), ev.position().x()
        if y > 31:
            return
        for k, cells in enumerate(self.positions):
            x0, x1 = self._span(cells)
            top = 2 if self._row(k) == 0 else 17
            if x0 <= x <= x1 and top - 2 <= y <= top + 14:
                self.on_position(k)
                return

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        h = self.height()
        left, top, fw, dy = self._geometry()
        sx = lambda f: left + (0.3 if f == 0 else f + 0.1) * fw  # where a note on fret f sits
        sy = lambda s: top + s * dy  # s = 0: high e at the top, as in tab
        nut = left + 0.6 * fw
        end = left + (self.FRETS + 0.6) * fw
        y_top, y_bot = sy(0) - dy * 0.45, sy(5) + dy * 0.45
        # the neck, a shade lighter than the panel, with its inlays
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#2C3139"))
        p.drawRoundedRect(QRectF(nut, y_top, end - nut, y_bot - y_top), 4, 4)
        p.setBrush(QColor("#343A44"))  # the inlay frets a shade lighter, to find your way along the neck
        for fr in (3, 5, 7, 9, 12, 15, 17):
            p.drawRect(QRectF(left + (fr - 0.4) * fw, y_top, fw, y_bot - y_top))
        p.setBrush(QColor("#646B79"))  # the inlays, as on a real neck
        mid = (sy(0) + sy(5)) / 2
        ri = min(dy * 0.22, 7)
        for fr in (3, 5, 7, 9, 15, 17):
            p.drawEllipse(QPointF(sx(fr), mid), ri, ri)
        p.drawEllipse(QPointF(sx(12), mid - dy), ri, ri)
        p.drawEllipse(QPointF(sx(12), mid + dy), ri, ri)
        # the chosen position
        sel = set().union(*(self.positions[k] for k in self.selected)) if self.selected else None
        p.setPen(QPen(QColor("#6E7686"), 1.5))
        for f in range(1, self.FRETS + 1):
            x = left + (f + 0.6) * fw
            p.drawLine(QPointF(x, y_top), QPointF(x, y_bot))
        p.setPen(QPen(QColor("#E3E6EB"), 4))
        p.drawLine(QPointF(nut, y_top), QPointF(nut, y_bot))
        for s in range(6):
            p.setPen(QPen(QColor("#A9B1BE"), 1 + s * 0.35))
            p.drawLine(QPointF(nut, sy(s)), QPointF(end, sy(s)))
        # the fret numbers under the neck: the inlay frets large and bright, with a dot like the inlay
        f = QFont(self.font()); f.setBold(True)
        for fr in range(1, self.FRETS + 1):
            big = fr in (3, 5, 7, 9, 12, 15, 17)
            c = QPointF(sx(fr), y_bot + 15)
            if big:  # the inlay frets: the number in a ring
                p.setPen(QPen(QColor("#C9CED6"), 1.5))
                p.setBrush(QColor("#343A44"))
                p.drawEllipse(c, 12, 12)
            f.setPixelSize(13 if big else 10); p.setFont(f)
            p.setPen(QColor(TEXT if big else DIM))
            p.drawText(QRectF(c.x() - 14, c.y() - 9, 28, 18), Qt.AlignCenter, str(fr))
        f.setPixelSize(11); p.setFont(f)
        tuning = list(reversed(harmony.GUITAR_TUNING))  # high e first
        p.setPen(QColor(TEXT))
        for s, open_pc in enumerate(tuning):
            p.drawText(QRectF(0, sy(s) - 8, left - 16, 16), Qt.AlignRight | Qt.AlignVCenter,
                       harmony.MIXED[open_pc])  # the strings: E A D G B E, whatever the scale
        if not self.scale:
            return
        # the positions: a coloured bar above the neck over the frets each one reaches,
        # in two rows so neighbours don't hide each other (click one to choose it)
        for k, cells in enumerate(self.positions):
            x0, x1 = self._span(cells)
            col = self.color(k)
            on = not self.selected or k in self.selected
            y = 2 if self._row(k) == 0 else 17
            bar = QColor(col)
            bar.setAlphaF(0.9 if on else 0.25)
            p.setPen(Qt.NoPen)
            p.setBrush(bar)
            p.drawRoundedRect(QRectF(x0 + 2, y, x1 - x0 - 4, 12), 6, 6)
            p.setPen(QColor(BG) if on else QColor(DIM))
            lo, hi = min(fr for _, fr in cells), max(fr for _, fr in cells)
            p.drawText(QRectF(x0, y - 1, x1 - x0, 14), Qt.AlignCenter,
                       self.label(k) + (" shape" if not self.label(k).isdigit() else ""))
        root, ivs = self.scale
        notes = {(root + i) % 12 for i in ivs}
        r = min(dy * 0.40, dy / 2 - 5, fw * 0.38, 14)  # room for the ring of a chord note between the strings
        f.setPixelSize(max(int(r * 0.95), 9)); p.setFont(f)
        for s, open_pc in enumerate(tuning):
            for fr in range(self.FRETS + 1):
                pc = (open_pc + fr) % 12
                in_scale, in_chord = pc in notes, pc in self.chord
                if not in_scale and not in_chord:
                    continue
                inside = sel is None or (5 - s, fr) in sel
                p.setOpacity(1.0 if inside else 0.22)
                c = QPointF(sx(fr), sy(s))
                if in_scale:
                    if in_chord:  # a note of the chord heard now: a bright ring, set off by a dark one
                        p.setBrush(Qt.NoBrush)
                        p.setPen(QPen(QColor(BG), 2))
                        p.drawEllipse(c, r + 1, r + 1)
                        p.setPen(QPen(QColor("#FFFFFF"), 2.5))
                        p.drawEllipse(c, r + 3, r + 3)
                    p.setPen(Qt.NoPen)
                    blue = self.blue is not None and pc == self.blue
                    own = [k for k in sorted(self.selected) if (5 - s, fr) in self.positions[k]]
                    box = QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r)
                    if own:  # the note in the colour of its position; a note in two: both, half each
                        span = 5760 // len(own)
                        for n, k in enumerate(own):
                            p.setBrush(self.color(k))
                            p.drawPie(box, 1440 - n * span, -span)
                        if pc == root:  # the root keeps a thick orange ring
                            p.setPen(QPen(QColor(ACCENT), 3.5))
                            p.setBrush(Qt.NoBrush)
                            p.drawEllipse(c, r - 1.75, r - 1.75)  # inside the note, clear of the white ring
                    else:
                        p.setBrush(QColor(ACCENT) if pc == root else QColor(BLUE_NOTE if blue else "#DDE1E7"))
                        p.drawEllipse(c, r, r)
                    p.setPen(QColor("#15171B"))
                    p.drawText(QRectF(c.x() - r - 2, c.y() - r, 2 * r + 4, 2 * r), Qt.AlignCenter,
                               self.spell[pc])
                else:  # a chord note outside the scale: small and hollow
                    p.setPen(QPen(QColor("#FFFFFF"), 2))
                    p.setBrush(QColor("#2C3139"))
                    p.drawEllipse(c, r * 0.5, r * 0.5)
        p.setOpacity(1.0)
        p.end()


class PositionBox(QWidget):
    """One position of a scale as a box diagram, as in guitar books: strings top to bottom
    low E to high e left to right, the frets downwards, the lowest fret's number beside it."""
    W, H = 96, 128

    def __init__(self, k, pick):
        super().__init__()
        self.k, self.pick = k, pick
        self.cells, self.root, self.blue, self.scale, self.on = set(), None, None, None, False
        self.setFixedSize(self.W, self.H)
        self.setCursor(Qt.PointingHandCursor)

    def set(self, k, cells, root, blue, scale, on, label, color):
        if (k, cells, root, blue, scale, on, label, color.name()) != \
                (self.k, self.cells, self.root, self.blue, self.scale, self.on, getattr(self, "label", None),
                 getattr(self, "col", QColor()).name()):
            self.k, self.cells, self.root, self.blue, self.scale, self.on = k, cells, root, blue, scale, on
            self.label, self.col = label, color
            lo, hi = min(f for _, f in cells), max(f for _, f in cells)
            what = f"Position {label}" if label.isdigit() else f"The {label} shape"
            self.setToolTip(f"{what}: frets {lo}–{hi}. Click to switch it on or off on the neck.")
            self.update()

    def mousePressEvent(self, ev):
        self.pick(self.k)

    def paintEvent(self, _):
        if not self.cells:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        col = QColor(self.col)
        bg = QColor(col)
        bg.setAlphaF(0.16 if self.on else 0.0)
        p.setBrush(bg if self.on else QColor(CARD_HI))
        p.setPen(QPen(col if self.on else QColor(LINE), 1.5 if self.on else 1))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
        f = QFont(self.font()); f.setPixelSize(11); f.setBold(True); p.setFont(f)
        # the heading: a coloured number, as on the bar above the neck
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        p.drawEllipse(QPointF(15, 14), 8, 8)
        p.setPen(QColor(BG))
        p.drawText(QRectF(7, 6, 16, 16), Qt.AlignCenter, self.label)
        lo, hi = min(fr for _, fr in self.cells), max(fr for _, fr in self.cells)
        p.setPen(QColor(MUTED))
        p.drawText(QRectF(26, 6, self.W - 30, 16), Qt.AlignVCenter | Qt.AlignLeft, f"frets {lo}–{hi}")
        # the grid
        first = max(lo, 1) if lo > 0 else 1
        rows = max(hi - first + 1, 4)
        x0, dx, y0 = 26, 11.5, 34
        dy = (self.H - y0 - 8) / rows
        xs = [x0 + i * dx for i in range(6)]
        p.setPen(QPen(QColor("#6E7686"), 1))
        for r in range(rows + 1):
            p.drawLine(QPointF(xs[0], y0 + r * dy), QPointF(xs[-1], y0 + r * dy))
        p.setPen(QPen(QColor("#A9B1BE"), 1))
        for x in xs:
            p.drawLine(QPointF(x, y0), QPointF(x, y0 + rows * dy))
        if lo == 0:
            p.setPen(QPen(QColor("#E3E6EB"), 3))
            p.drawLine(QPointF(xs[0], y0 - 1), QPointF(xs[-1], y0 - 1))
        f.setPixelSize(10); p.setFont(f)
        p.setPen(QColor(MUTED))
        p.drawText(QRectF(0, y0, x0 - 7, dy), Qt.AlignRight | Qt.AlignVCenter, f"{first}")
        root = self.root
        for s, fr in self.cells:
            pc = (harmony.OPEN_MIDI[s] + fr) % 12
            x = xs[s]
            y = y0 - 7 if fr == 0 else y0 + (fr - first + 0.5) * dy
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(ACCENT) if pc == root else QColor(BLUE_NOTE if pc == self.blue else "#DDE1E7"))
            p.drawEllipse(QPointF(x, y), 4.5, 4.5)
        p.end()


class SheetView(QWidget):
    """The chords bar by bar, four bars to a row, the bar heard now lit with a line where in
    it the music is. Without a steady beat: one box per chord. Clicking plays from there."""
    PER_ROW, ROW_H, GAP = 4, 62, 8

    def __init__(self, sheet):
        super().__init__()
        self.sheet = sheet
        self.items = []    # bars: (start, end, [(chord, first beat, beats)]); or chords: (start, end, chord)
        self.by_bar = True
        self.meter = 4
        self.now = None
        self.current = -1
        self.time0 = 0
        self.sections = {}  # first bar -> the name of the part of the song starting there
        self.setCursor(Qt.PointingHandCursor)

    def set_items(self, items, by_bar, meter, sections=None):
        self.items, self.by_bar, self.meter = items, by_bar, meter
        self.sections = sections or {}
        self.per_row = self.PER_ROW if by_bar else 8
        rows = (len(items) + self.per_row - 1) // self.per_row
        self.setMinimumHeight(max(rows, 1) * (self.ROW_H + self.GAP) + self.GAP)
        self.update()

    def set_now(self, now):
        self.now = now
        cur = -1
        if now is not None:
            for i, it in enumerate(self.items):
                if it[0] <= now < it[1]:
                    cur = i
                    break
        changed = cur != self.current
        old, self.current = self.current, cur
        # only the bar heard now (its progress line) and the one before are painted again,
        # not the whole sheet 30 times a second: that kept the main window from running smoothly
        for i in {old, cur}:
            if 0 <= i < len(self.items):
                self.update(self.cell(i).adjusted(-3, -3, 3, 3).toAlignedRect())
        return changed

    def cell(self, i):
        per = getattr(self, "per_row", self.PER_ROW)
        cw = (self.width() - self.GAP * (per + 1)) / per
        row, col = divmod(i, per)
        return QRectF(self.GAP + col * (cw + self.GAP), self.GAP + row * (self.ROW_H + self.GAP), cw, self.ROW_H)

    def mousePressEvent(self, ev):
        for i in range(len(self.items)):
            if self.cell(i).contains(ev.position()):
                self.sheet.seek(self.items[i][0])
                return

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        big = QFont(self.font()); big.setPixelSize(17); big.setBold(True)
        small = QFont(self.font()); small.setPixelSize(10); small.setBold(True)
        label = self.sheet.label
        dirty = QRectF(ev.rect()).adjusted(-4, -4, 4, 4)
        if not self.items:
            p.setFont(big)
            p.setPen(QColor(MUTED))
            p.drawText(self.rect(), Qt.AlignCenter, "No chords yet")
            return
        for i, it in enumerate(self.items):
            box = self.cell(i)
            if not box.intersects(dirty):
                continue
            here = i == self.current
            p.setPen(QPen(QColor(ACCENT if here else LINE), 1.5 if here else 1))
            fill = QColor(ACCENT if here else CARD)
            if here:
                fill.setAlphaF(0.14)
            p.setBrush(fill)
            p.drawRoundedRect(box, 8, 8)
            p.setFont(small)
            p.setPen(QColor(DIM))
            if self.by_bar:
                corner = str(i + 1)
            else:
                t = max(int((it[0] - self.time0) / E.SR), 0)
                corner = f"{t // 60}:{t % 60:02d}"
            p.drawText(box.adjusted(7, 4, -6, 0), Qt.AlignTop | Qt.AlignLeft, corner)
            sec = self.sections.get(i) if self.by_bar else None
            if sec:  # a new part of the song starts here: its name, and an orange edge on the left
                p.setPen(QColor(ACCENT))
                p.drawText(box.adjusted(7 + p.fontMetrics().horizontalAdvance(corner) + 8, 4, -6, 0),
                           Qt.AlignTop | Qt.AlignLeft, sec.upper())
                p.setPen(QPen(QColor(ACCENT), 3))
                p.drawLine(QPointF(box.left() + 1.5, box.top() + 8), QPointF(box.left() + 1.5, box.bottom() - 8))
            if self.by_bar:
                bw = box.width() / self.meter
                for k in range(1, self.meter):  # the beats
                    x = box.left() + k * bw
                    p.setPen(QPen(QColor(LINE), 1))
                    p.drawLine(QPointF(x, box.bottom() - 7), QPointF(x, box.bottom() - 3))
                prev = None
                for c, first, n in it[2]:
                    part = QRectF(box.left() + first * bw, box.top(), n * bw, box.height())
                    if first > 0:
                        p.setPen(QPen(QColor(LINE_HI), 1))
                        p.drawLine(QPointF(part.left(), box.top() + 16), QPointF(part.left(), box.bottom() - 10))
                    text = label(c) if c is not None else ("" if prev is not None else "–")
                    f = QFont(big)
                    if len(it[2]) > 2:
                        f.setPixelSize(13)
                    p.setFont(f)
                    fm = p.fontMetrics()
                    while fm.horizontalAdvance(text) > part.width() - 6 and f.pixelSize() > 9:
                        f.setPixelSize(f.pixelSize() - 1); p.setFont(f); fm = p.fontMetrics()
                    p.setPen(QColor(ACCENT if here else (TEXT if c is not None else DIM)))
                    p.drawText(part.adjusted(3, 6, -3, 0), Qt.AlignCenter, text)
                    prev = c
            else:
                p.setFont(big)
                p.setPen(QColor(ACCENT if here else TEXT))
                p.drawText(box.adjusted(4, 6, -4, 0), Qt.AlignCenter, label(it[2]))
                p.setFont(small)
                p.setPen(QColor(DIM))
                p.drawText(box.adjusted(6, 0, -7, -4), Qt.AlignBottom | Qt.AlignRight,
                           f"{(it[1] - it[0]) / E.SR:.1f} s")
            if here and self.now is not None and it[1] > it[0]:  # where in the bar
                x = box.left() + (self.now - it[0]) / (it[1] - it[0]) * box.width()
                p.setPen(QPen(QColor(ACCENT), 2))
                p.drawLine(QPointF(x, box.top() + 3), QPointF(x, box.bottom() - 3))
        p.end()


class ShapeGrid(QWidget):
    """The chord cards in columns: as many to a column as the height takes, then another column,
    but never more than half the sheet's width – the bars keep the room. Cards that don't fit
    then go further down, and the cards scroll (the grid sits in a scroll area)."""
    CW, CH, GAP = 132, 124, 6

    def __init__(self):
        super().__init__()
        self.cards = []
        self.min_cols = 1  # columns are added as needed, not taken away again during a song
        self.max_w = 10000  # set by the sheet: the most room the cards may take
        self.view_h = 400   # the height there is to show them in
        self.scroll = None

    def set_cards(self, cards):
        self.cards = cards
        for c in cards:
            c.setParent(self)
            c.show()
        self._place()

    def set_room(self, max_w, view_h):
        if (max_w, view_h) != (self.max_w, self.view_h):
            if view_h != self.view_h:
                self.min_cols = 1
            self.max_w, self.view_h = max_w, view_h
            self._place()

    def _place(self):
        n = len(self.cards)
        per = max(1, (self.view_h + self.GAP) // (self.CH + self.GAP))
        most = max(1, (self.max_w + self.GAP) // (self.CW + self.GAP))
        cols = min(max(1, -(-n // per), self.min_cols), most)
        self.min_cols = cols
        per = max(1, -(-n // cols)) if n else per  # spread evenly over the columns
        w = cols * self.CW + (cols - 1) * self.GAP
        h = per * self.CH + (per - 1) * self.GAP
        self.setFixedSize(w, max(h, 10))
        if self.scroll is not None:
            self.scroll.setFixedWidth(w + (12 if h > self.view_h else 0))
        for i, c in enumerate(self.cards):
            col, row = divmod(i, per)
            c.setGeometry(col * (self.CW + self.GAP), row * (self.CH + self.GAP), self.CW, self.CH)


class ChordSheet(QWidget):
    """A window with the song's chords bar by bar and a scale to solo with in its key."""

    def __init__(self, panel):
        super().__init__(None, Qt.Window)
        self.setObjectName("root")
        self.setWindowTitle("Chord sheet – Stämma")
        self.panel = panel
        self.sig = None
        self.scales = []
        self.choice = 0
        self.spell, self.key = harmony.MIXED, None
        self.parts_from = "chords"  # where the song's parts come from: chords, ai or saved
        self._cur = self._follow_last = self._eff_shown = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)
        top = QHBoxLayout()
        self.title = QLabel("Chord sheet")
        self.title.setObjectName("title")
        top.addWidget(self.title)
        top.addStretch()
        self.key_lbl = QLabel()
        self.key_lbl.setObjectName("value")
        top.addWidget(self.key_lbl)
        lay.addLayout(top)
        solo = QFrame()
        solo.setObjectName("panel")
        sl = QVBoxLayout(solo)
        sl.setContentsMargins(14, 10, 14, 10)
        sl.setSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(6)
        cap = QLabel("SOLO WITH")
        cap.setObjectName("field")
        row.addWidget(cap)
        self.scale_btns = []
        for i in range(7):
            b = QPushButton()
            b.setObjectName("toggle")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, i=i: self._pick(i))
            b.hide()
            row.addWidget(b)
            self.scale_btns.append(b)
        row.addStretch()
        sl.addLayout(row)
        # the scale chosen: its name and notes large, why it fits below
        self.scale_title = QLabel()
        self.scale_title.setTextFormat(Qt.RichText)
        self.scale_title.setStyleSheet("font-size: 20px; font-weight: 700;")
        sl.addSpacing(4)
        sl.addWidget(self.scale_title)
        self.why = QLabel()
        self.why.setWordWrap(True)
        self.why.setStyleSheet(f"font-size: 14px; color: {TEXT};")
        sl.addWidget(self.why)
        sl.addSpacing(4)
        # the positions one by one, as box diagrams (click one to show it on the neck)
        prow = QHBoxLayout()
        prow.setSpacing(8)
        pcap = QVBoxLayout()
        lbl = QLabel("POSITIONS")
        lbl.setObjectName("field")
        pcap.addWidget(lbl)
        self.every_btn = QPushButton("All")
        self.every_btn.setObjectName("toggle")
        self.every_btn.setCheckable(True)
        self.every_btn.setCursor(Qt.PointingHandCursor)
        self.every_btn.setToolTip("Colour the notes of every position")
        self.every_btn.clicked.connect(lambda: self._pick_position("all"))
        pcap.addWidget(self.every_btn)
        self.all_btn = QPushButton("None")
        self.all_btn.setObjectName("toggle")
        self.all_btn.setCheckable(True)
        self.all_btn.setChecked(True)
        self.all_btn.setCursor(Qt.PointingHandCursor)
        self.all_btn.setToolTip("No positions: the scale over the whole neck, uncoloured")
        self.all_btn.clicked.connect(lambda: self._pick_position(None))
        pcap.addWidget(self.all_btn)
        pcap.addStretch()
        prow.addLayout(pcap)
        self.pos_boxes = []
        for k in range(7):
            pb = PositionBox(k, self._pick_position)
            pb.hide()
            prow.addWidget(pb)
            self.pos_boxes.append(pb)
        prow.addStretch()
        ncol = QVBoxLayout()
        nlbl = QLabel("NUMBERING")
        nlbl.setObjectName("field")
        ncol.addWidget(nlbl)
        self.numbering = QComboBox()
        for key, text in Fretboard.NUMBERINGS.items():
            self.numbering.addItem(text, key)
        self.numbering.setToolTip(
            "How the positions are named:\n"
            "From the root – position 1 starts on the scale's own root on the low E string.\n"
            "From minor box 1 – the five shapes keep their minor pentatonic numbers (a major scale is "
            "numbered from its relative minor), as many guitar teachers do.\n"
            "CAGED – each pentatonic position named after the chord shape in it (C, A, G, E, D).")
        self.numbering.currentIndexChanged.connect(self._numbering_changed)
        ncol.addWidget(self.numbering)
        ncol.addStretch()
        prow.addLayout(ncol)
        sl.addLayout(prow)
        self.board = Fretboard()
        self.board.on_position = self._pick_position
        self.board.numbering = getattr(panel, "pos_numbering", "root")
        self.numbering.blockSignals(True)
        self.numbering.setCurrentIndex(max(self.numbering.findData(self.board.numbering), 0))
        self.numbering.blockSignals(False)
        sl.addWidget(self.board)
        sl.addSpacing(10)  # clear of the fret numbers
        legend = QLabel("Coloured bars above the neck: how far each position reaches; click a box or bar to colour that position's notes – a note in two positions gets both colours  ·  Orange (or an orange ring): the root  ·  Blue: the blue note  ·  White ring: "
                        "a note of the chord heard now  ·  Small white circle: a chord note outside the scale")
        legend.setWordWrap(True)
        legend.setStyleSheet(f"font-size: 11px; color: {DIM};")
        sl.addWidget(legend)
        self._look = self._content = self._grid = self._song = None
        self._count, self._built, self._user_scrolled = 0, 0.0, 0.0
        self._est = (None, None)
        # the chords: a section of their own below the scale; the line between them can be dragged
        chords = QFrame()
        chords.setObjectName("panel")
        cl = QVBoxLayout(chords)
        cl.setContentsMargins(14, 10, 8, 10)
        cl.setSpacing(6)
        crow = QHBoxLayout()
        cap = QLabel("CHORDS")
        cap.setObjectName("field")
        crow.addWidget(cap)
        crow.addStretch()
        self.simple_btn = QPushButton("Simplify")
        self.simple_btn.setObjectName("toggle")
        self.simple_btn.setCheckable(True)
        self.simple_btn.setChecked(panel.simple.isChecked())
        self.simple_btn.setCursor(Qt.PointingHandCursor)
        self.simple_btn.setToolTip(panel.simple.toolTip())
        self.simple_btn.toggled.connect(panel.simple.setChecked)  # one setting, shown in both places
        crow.addWidget(self.simple_btn)
        self.export_btn = QPushButton("Export…")
        self.export_btn.setCursor(Qt.PointingHandCursor)
        self.export_btn.setToolTip("The song as a PDF lead sheet with the lyrics, MusicXML, Guitar Pro or ChordPro")
        self.export_btn.clicked.connect(self._export)
        crow.addWidget(self.export_btn)
        cl.addLayout(crow)
        self._simple_shown = panel.simple.isChecked()
        self.caption = QLabel()
        self.caption.setObjectName("status")
        self.caption.setWordWrap(True)
        cl.addWidget(self.caption)
        self.view = SheetView(self)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        self.scroll.setWidget(self.view)
        self.scroll.verticalScrollBar().actionTriggered.connect(self._scrolled)
        self._anim = QPropertyAnimation(self.scroll.verticalScrollBar(), b"value", self)
        self._anim.setDuration(450)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self.scroll.viewport().installEventFilter(self)
        body = QHBoxLayout()
        body.setSpacing(10)
        body.addWidget(self.scroll, 1)
        # the song's chords as guitar shapes, top to bottom in the order they first come
        self.shapes = ShapeGrid()
        self.shapes_scroll = QScrollArea()
        self.shapes_scroll.setWidget(self.shapes)
        self.shapes_scroll.setWidgetResizable(False)
        self.shapes_scroll.setFrameShape(QFrame.NoFrame)
        self.shapes_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.shapes_scroll.setStyleSheet("QScrollArea { background: transparent; } "
                                         "QScrollArea > QWidget > QWidget { background: transparent; }")
        self.shapes.scroll = self.shapes_scroll
        self.shapes_scroll.installEventFilter(self)  # its height decides how many cards to a column
        body.addWidget(self.shapes_scroll)
        cl.addLayout(body, 1)
        self.cards = []      # (chord, frame, name label)
        self._cards_mode = None  # guitar, piano or both, as the cards were made
        self._shape_chords = []
        self._fresh_shapes = True
        self._marked = None
        self._pos_shown = None
        split = QSplitter(Qt.Vertical)
        split.setChildrenCollapsible(False)
        split.setHandleWidth(10)
        split.setStyleSheet("QSplitter::handle { background: transparent; }")
        split.addWidget(solo)
        split.addWidget(chords)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        lay.addWidget(split, 1)
        self.resize(980, 820)

    def label(self, chord):
        return self.panel.label(chord, self.spell, self.key)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._shape_room()

    def _shape_room(self):
        """The cards may take at most half the sheet's width; the bars keep the rest."""
        if hasattr(self, "shapes_scroll"):
            self.shapes.set_room(max(self.shapes.CW, int(self.width() * 0.5)), self.shapes_scroll.height())

    def instrument_changed(self):
        """Guitar, piano or both was chosen in the main window: the cards again."""
        self._fresh_shapes = True
        self.shapes.min_cols = 1
        self._set_shapes(self._shape_chords)

    def _set_shapes(self, chords):
        self._shape_chords = list(chords)
        """One card per guitar shape of the song: its name(s) and the shape. Chords played with
        the same shape (D and D/F♯ here) share a card."""
        # within a song the cards only grow: a chord found once keeps its card (re-reading the
        # chords as the song plays could otherwise take one away and put it back, and the
        # columns would keep changing)
        known = [c for cs, _, _ in self.cards for c in cs] if not self._fresh_shapes else []
        self._fresh_shapes = False
        chords = known + [c for c in chords if c not in known]
        mode = self.panel.instrument
        groups = {}  # shape -> chords, in the order they first come (on the piano, each chord its own)
        for c in chords:
            shape = harmony.guitar_shape(c) if mode == "guitar" else None
            key = ("shape", tuple(shape[0]), shape[1]) if shape else ("chord", c)
            groups.setdefault(key, []).append(c)
        sig = [(tuple(cs), "  ·  ".join(self.label(c) for c in cs)) for cs in groups.values()]
        if sig == [(tuple(cs), n.text()) for cs, _, n in self.cards] and mode == self._cards_mode:
            return
        self._cards_mode = mode
        self.shapes.CH = {"guitar": 124, "piano": 112, "both": 204}[mode]
        self.shapes.CW = 132 if mode == "guitar" else 180
        self.shapes.min_cols = 1
        for _, fr, _ in self.cards:
            fr.deleteLater()
        self.cards = []
        self._marked = None
        for cs, text in sig:
            fr = QFrame(self.shapes)
            v = QVBoxLayout(fr)
            v.setContentsMargins(10, 6, 10, 8)
            v.setSpacing(2)
            name = QLabel(text)
            name.setStyleSheet("font-size: 16px; font-weight: 700; background: transparent; border: none;")
            v.addWidget(name)
            if mode != "piano":
                shape = ChordShape()
                shape.set_chord(cs[0])
                shape.setStyleSheet("background: transparent; border: none;")
                if shape.shape is None:
                    shape.hide()
                    none = QLabel("no shape")
                    none.setObjectName("status")
                    none.setStyleSheet("background: transparent; border: none;")
                    v.addWidget(none)
                v.addWidget(shape, 0, Qt.AlignLeft)
            if mode != "guitar":
                keys = PianoKeys()
                keys.set_chord(cs[0], follow=False)
                keys.setFixedSize(160, 70)
                keys.setStyleSheet("background: transparent; border: none;")
                v.addWidget(keys, 0, Qt.AlignLeft)
            v.addStretch()
            self._card_style(fr, name, False)
            self.cards.append((cs, fr, name))
        self.shapes.set_cards([fr for _, fr, _ in self.cards])

    def _card_style(self, fr, name, on):
        fr.setObjectName("card")
        fr.setStyleSheet(f"QFrame#card {{ background: {rgba(ACCENT, 0.14) if on else CARD_HI}; "
                         f"border: 1px solid {ACCENT if on else LINE}; border-radius: 10px; }}")
        size = 16 if len(name.text()) <= 9 else 13  # two names on one card: a little smaller
        name.setStyleSheet(f"font-size: {size}px; font-weight: 700; background: transparent; border: none; "
                           f"color: {ACCENT if on else TEXT};")

    def _mark_shape(self, chord):
        """Light the card of the chord heard now (a passing chord not on the sheet leaves it be)."""
        if chord is None or chord == self._marked:
            return
        hit = [k for k, (cs, _, _) in enumerate(self.cards) if chord in cs]
        if not hit:
            return
        for k, (cs, fr, name) in enumerate(self.cards):
            if self._marked in cs or k == hit[0]:
                self._card_style(fr, name, k == hit[0])
        self._marked = chord

    def hideEvent(self, ev):  # closed or hidden: the Sheet button goes out
        super().hideEvent(ev)
        if self.panel.sheet_btn.isChecked() and not self.isVisible():
            self.panel.sheet_btn.setChecked(False)

    def _scrolled(self, *_):
        self._user_scrolled = time.monotonic()  # leave the scrolling to the user for a while

    def eventFilter(self, obj, ev):
        if obj is getattr(self, "shapes_scroll", None):
            if ev.type() == QEvent.Resize:  # its height decides how many cards to a column
                self._shape_room()
            return False
        if ev.type() == QEvent.Wheel:  # the user scrolls the sheet
            self._scrolled()
        return False

    def seek(self, pos):
        e = self.panel.engine
        if e.file_mode and e.running:
            e.seek(max(pos / E.SR - 0.05, 0))

    def _pick(self, i):
        self.choice = i
        for k, b in enumerate(self.scale_btns):
            b.setChecked(k == i)
        self._show_scale()
        self.panel.refresh()

    def _pick_position(self, k):
        self.board.toggle_position(k)
        self._position_buttons()

    def _numbering_changed(self, _=None):
        key = self.numbering.currentData()
        self.panel.pos_numbering = key
        self.board.set_numbering(key)
        self._position_buttons()

    def _position_buttons(self):
        b = self.board
        self.all_btn.setChecked(not b.selected)
        self.every_btn.setChecked(bool(b.positions) and len(b.selected) == len(b.positions))
        root = b.scale[0] if b.scale else None
        order = sorted(range(len(b.positions)), key=b.rank)
        for slot, pb in enumerate(self.pos_boxes):
            if slot < len(order):
                k = order[slot]
                pb.set(k, b.positions[k], root, b.blue, b.scale, k in b.selected, b.label(k), b.color(k))
                pb.show()
            else:
                pb.hide()

    def _effective(self):
        """The scale shown: the one chosen, or with Follow the chord the scale of the chord heard now."""
        if not self.scales:
            return None
        sc = self.scales[min(self.choice, len(self.scales) - 1)]
        if sc[0] != harmony.FOLLOW:
            return sc
        cs = harmony.chord_scale(self._cur, self.key) or self._follow_last
        self._follow_last = cs
        if cs is None:
            return None
        return cs[0], cs[1], cs[2], sc[3]

    def _show_scale(self):
        sc = self._effective()
        follow = bool(self.scales) and self.scales[min(self.choice, len(self.scales) - 1)][0] == harmony.FOLLOW
        if sc is None:
            self.scale_title.setText("Follow the chord" if follow else "")
            self.why.setText("The scale shows when the key is known." if not follow else
                             "The scale shows when the next chord comes.")
            return
        name, root, ivs, why = sc
        sp = harmony.scale_names(root, ivs, getattr(self, "notes", self.spell))  # each letter once, ♭5 in blues
        nm = lambda i: sp[(root + i) % 12]
        blue = {6: 6, 3: 3}.get(6 if ivs == harmony.SCALES["blues scale"] else
                                3 if ivs == harmony.SCALES["major blues"] else None)
        color = lambda i: ACCENT if i == 0 else (BLUE_NOTE if i == blue else TEXT)
        notes = "&nbsp;&nbsp;".join(f'<span style="color:{color(i)}">{nm(i)}</span>' for i in ivs)
        lead = f'<span style="color:{MUTED}">Follow the chord:</span>&nbsp;&nbsp;' if follow else ""
        self.scale_title.setText(f'{lead}{sp[root]} {name}&nbsp;&nbsp;&nbsp;'
                                 f'<span style="font-weight:600; color:{MUTED}">·</span>&nbsp;&nbsp;&nbsp;{notes}')
        self.why.setText(why[0].upper() + why[1:] + ".")

    def refresh(self, st, spell, key, cur):
        e = self.panel.engine
        tl = st["timeline"] if st else []
        # which song: a saved song by itself; live, a new song starts after a pause in the music
        lc = getattr(e, "live_chords", None)
        song = ("file", id(getattr(e, "song", None))) if e.file_mode else \
            ("live", getattr(lc, "song_start", 0) if lc is not None else 0)
        if not e.file_mode:
            start = song[1]
            # Spotify and the like going straight on to the next song, without a pause: the media
            # controls tell when the song changed; it is heard here the delay later
            np_ = getattr(self.panel, "now_playing", None)
            if np_ is not None and np_.available:
                lat = e.expected_latency()
                heard = [h[0] for h in np_.history if h[0] + lat <= time.monotonic()]
                if len(heard) > 1:  # (the first one is the song playing when Stämma started)
                    pos = e._pos_at(heard[-1] + lat)
                    if pos is not None and pos > start:
                        start = pos
                        song = ("live", song[1], heard[-1])
                coming = [h[0] for h in np_.history if h[0] + lat > time.monotonic()]
                end = e._pos_at(coming[0] + lat) if coming else None
                if end is not None:  # the next song's chords, found before it is heard: not yet
                    tl = [(a, min(b, end), c) for a, b, c in tl if a < end]
            tl = [(max(a, start), b, c) for a, b, c in tl if b > start]
        if not tl and self.view.items:  # between songs: the last song stays until the next one's chords come
            self.view.set_now(None)
            return
        new_song = song != self._song
        if new_song:
            self._song = song
            self._fresh_shapes = True
            self.shapes.min_cols = 1
            self._est = (None, None)
            self._look = self._content = self._grid = None
            self._count = 0
            self.view.current = -1
            self.scroll.verticalScrollBar().setValue(0)
        if key is None and tl:  # no key yet: guess it from the chords so far
            if self._est[0] != len(tl):
                segs = [(c[0], c[1], (b - a) / E.SR) for a, b, c in tl if c is not None and b > a]
                guess = harmony.key_from_chords(segs)[0][1:] if sum(x[2] for x in segs) >= 8 else None
                self._est = (len(tl), guess)
            key = self._est[1]
            if key:
                spell = harmony.key_spell(*key)
        self.spell, self.key = spell, key
        notes = harmony.note_spell(*key) if key else spell  # scale notes as the key writes them
        self.notes = notes
        self.key_lbl.setText(("KEY  " + harmony.key_name(*key).upper()) if key else "")
        # the scales (only when the key or the chords change)
        sig = (len(tl), tl[-1][2] if tl else None, key)
        if sig != getattr(self, "_scales_sig", None):
            self._scales_sig = sig
            self._scales_new = harmony.solo_scales(tl, key)
        scales = self._scales_new
        if [s[:3] for s in scales] != [s[:3] for s in self.scales]:
            self.scales = scales
            if self.choice >= len(scales):
                self.choice = 0
            for k, b in enumerate(self.scale_btns):
                if k < len(scales):
                    b.setText("Follow the chord" if scales[k][0] == harmony.FOLLOW else
                              f"{harmony.note_spell(scales[k][1], scales[k][0] in MINOR_SCALES)[scales[k][1]]} {scales[k][0]}")
                    b.setChecked(k == self.choice)
                    b.show()
                else:
                    b.hide()
            self._show_scale()
        self._cur = cur[2] if cur else None
        sc = self._effective()
        if (sc[:3] if sc else None) != self._eff_shown:  # Follow the chord: a new chord, a new scale
            self._eff_shown = sc[:3] if sc else None
            self._show_scale()
        names = harmony.scale_names(sc[1], sc[2], notes) if sc else notes  # E♯ in F♯ major, B♭ in E blues
        self.board.set((sc[1], sc[2]) if sc else None, harmony.chord_tones(cur[2] if cur else None), names)
        if self.board.scale != self._pos_shown:
            self._pos_shown = self.board.scale
            self._position_buttons()
        self._mark_shape(cur[2] if cur else None)
        # the sheet: rebuilt at once when what it shows changes (key, names, bars or chords),
        # else at most every few seconds while the music plays, so it doesn't keep jumping
        g = getattr(e, "beat_grid", None)
        grid = g if (g is not None and g.period and e.click_ready()) else None
        if grid is None and self.view.by_bar and self.view.items and not new_song:
            grid = self._grid  # the tempo was lost for a moment: keep the bars
        simple = self.panel.simple.isChecked()
        if simple != self._simple_shown:  # the chords change: the shapes start over
            self._simple_shown = simple
            self._fresh_shapes = True
            self.shapes.min_cols = 1
        look = (spell, key, self.panel.numbers.isChecked(), simple, grid is not None,
                (grid.meter, grid.downbeat_k % grid.meter) if grid else None)
        t = time.monotonic()
        now = st["now"] if st else None
        items = self.view.items
        behind = now is not None and (not items or now >= items[-1][1])  # the music is past the last box
        if new_song or look != self._look or (len(tl), tl[-1][1] if tl else None) != self._content \
                and (t - self._built >= 3.0 or behind and t - self._built >= 0.3):
            self._look, self._count = look, len(tl)
            self._content = (len(tl), tl[-1][1] if tl else None)
            self._built, self._grid = t, grid
            self._build(tl, grid, e.file_mode)
        self.view.set_now(st["now"] if st else None)
        self._follow(st["now"] if st else None, t)

    def _follow(self, now, t):
        """Keep the row heard now in sight with at least the next row below it. The sheet moves
        in the middle of a bar, not as a bar (and often a chord) starts, and glides there."""
        v = self.view
        cur = v.current
        if cur < 0 or now is None or t - self._user_scrolled < 5.0:
            return
        per = getattr(v, "per_row", v.PER_ROW)
        pitch = v.ROW_H + v.GAP
        row = cur // per
        sb = self.scroll.verticalScrollBar()
        anim = self._anim
        top = anim.endValue() if anim.state() == QAbstractAnimation.Running else sb.value()
        h = self.scroll.viewport().height()
        rows_seen = max(int((h - v.GAP) // pitch), 1)
        row_top = v.GAP + row * pitch
        ahead_bottom = row_top + min(2, rows_seen) * pitch  # this row and the next
        lost = row_top + v.ROW_H < top or row_top > top + h  # out of sight (after a seek)
        if not lost and row_top >= top and ahead_bottom <= top + h:
            return
        if not lost:
            a, b = v.items[cur][0], v.items[cur][1]
            frac = (now - a) / (b - a) if b > a else 0.5
            if not 0.4 <= frac <= 0.75:  # wait for the middle of the bar
                return
        want = row - 1 if rows_seen >= 3 else row  # one row of what has been, the rest to come
        target = int(min(max(want * pitch, 0), sb.maximum()))
        if target == top:
            return
        anim.stop()
        anim.setStartValue(sb.value())
        anim.setEndValue(target)
        anim.start()

    def _export(self):
        """The song's chords (and lyrics) to files: first a check of the chords."""
        e = self.panel.engine
        items = self.view.items
        if not self.view.by_bar or not items:
            QMessageBox.information(self, APP_NAME, "The export needs the song's bars: wait until the tempo is "
                                                    "found (the sheet shows one box per bar), then try again.")
            return
        g = getattr(e, "beat_grid", None)
        meter = self.view.meter
        offset = 0.0 if e.file_mode else items[0][0] / E.SR
        bars = [((a / E.SR) - offset, (b / E.SR) - offset, parts) for a, b, parts in items]
        bpm = 60.0 * E.SR / g.period if g is not None and g.period else None
        artist, title, album = "", "", ""
        if e.file_mode and getattr(e, "song", None) is not None:
            name = e.song.name
            artist, title = (name.split(" - ", 1) + [""])[:2] if " - " in name else ("", name)
            paths = getattr(e.song, "paths", [])
            if paths:
                artist, title, album = songexport.guess_from_folder(os.path.dirname(paths[0]), artist, title)
        else:
            np_ = getattr(self.panel, "now_playing", None)
            if np_ is not None and np_.history:
                h_ = np_.history[-1]
                artist, title = h_[2], h_[3]
                album = h_[4] if len(h_) > 4 else ""
        lead = songexport.Lead(title.strip(), artist.strip(), self.key, bpm, meter, bars,
                               list(getattr(self, "sections", [])), album=album.strip())
        lead.parts_from = self.parts_from
        lead.part_times = getattr(self, "part_times", None) if self.parts_from == "ai" else None
        venv = None  # how loud the singing is, to place the lyrics on (a saved song only)
        tracks = (getattr(getattr(e, "song", None), "tracks", None) or {}) if e.file_mode else {}
        for name in ("vocals_lead", "vocals"):
            if TRACKS.index(name) in tracks:
                venv = songexport.vocal_envelope(tracks[TRACKS.index(name)], E.SR)
                break
        if e.file_mode and getattr(e, "song", None) is not None:
            lead.length = e.song.length / E.SR
        song_dir = None
        if e.file_mode and getattr(e.song, "paths", None):
            song_dir = os.path.dirname(e.song.paths[0])  # a saved song: its own folder
        dlg = ExportDialog(self, lead, venv, self.panel.instrument, self.panel.settings_ref, song_dir)
        if dlg.exec():
            self._look = None  # the parts may have been saved with the song: build the sheet again

    def _saved_parts(self, song_bars):
        """The parts saved with the song by an export (found from the lyrics, or corrected), as
        sections of these bars – or None."""
        song = getattr(self.panel.engine, "song", None)
        paths = getattr(song, "paths", None)
        if not paths or not song_bars:
            return None
        folder = os.path.dirname(paths[0])
        saved, self.parts_from = None, "saved"
        if songexport.firm_parts(folder):  # corrected by hand in the export, or named in the lyrics
            saved = songexport.load_parts(folder)
        if not saved:
            saved = songform.load(folder)  # found from the sound with AI
            self.parts_from = "ai"
        if not saved:
            saved = songexport.load_parts(folder)  # as an earlier export found them
            self.parts_from = "saved"
        if not saved:
            return None
        self.part_times = {}
        secs = songexport.sections_from_times(saved, [a / E.SR for a, _, _ in song_bars], len(song_bars),
                                              self.part_times)
        if self.parts_from != "ai":
            self.part_times = None
        return secs

    def _vocals(self, song_bars):
        """How loud the vocals are in each bar of a saved song (0–1), to tell a guitar solo over
        the verse's chords from the verse itself."""
        song = getattr(self.panel.engine, "song", None)
        tracks = getattr(song, "tracks", None) or {}
        vi = TRACKS.index("vocals")
        if vi not in tracks:
            return None
        key = (id(song), len(song_bars))
        if getattr(self, "_vocal_cache", (None,))[0] == key:
            return self._vocal_cache[1]
        v = tracks[vi]
        lv = []
        for a, b, _ in song_bars:
            a, b = max(0, int(a)), min(len(v), int(b))
            seg = v[a:b:64].astype(np.float32) if b > a else None
            lv.append(float(np.sqrt(np.mean(seg * seg))) if seg is not None and len(seg) else 0.0)
        top = float(np.percentile(lv, 90)) if lv else 0.0
        out = [x / top if top > 0 else 0.0 for x in lv]
        self._vocal_cache = (key, out)
        return out

    def _build(self, tl, grid, file_mode):
        segs = [s for s in tl if s[2] is not None]
        if not segs:
            self.view.set_items([], True, 4)
            self.caption.setText("")
            self._set_shapes([])
            return
        start, end = segs[0][0], segs[-1][1]
        click = "  ·  Click to play from there" if file_mode else ""
        if grid is None:
            self.view.time0 = 0 if file_mode else start
            self.view.set_items(harmony.simplify(segs, 1.0 * E.SR), False, 4)
            self._set_shapes(list(dict.fromkeys(c for _, _, c in self.view.items)))
            self.caption.setText("One box per chord, in order (bars show once the tempo is found).  "
                                 "Top left: where the chord starts  ·  bottom right: how long it lasts" + click)
            return
        clean = harmony.simplify(tl, 0.6 * grid.period)
        k = grid.beat_number(start)
        if grid.beat_pos(k) > start:
            k -= 1
        k -= (k - grid.downbeat_k) % grid.meter
        beats = []
        while len(beats) < 20000:
            b = grid.beat_pos(k)
            beats.append(b)
            if b >= end and (k - grid.downbeat_k) % grid.meter == 0:
                break
            k += 1
        song_bars = harmony.bars(clean, beats, grid.meter)
        secs = self._saved_parts(song_bars) if file_mode else None
        if not secs:
            self.parts_from = "chords"
            secs = harmony.sections(song_bars, self._vocals(song_bars) if file_mode else None)
        self.sections = secs
        self.view.set_items(song_bars, True, grid.meter,
                            {b0: harmony.section_name(sec) for sec in secs for b0 in [sec[0]]})
        self._set_shapes(list(dict.fromkeys(c for it in self.view.items for c, _, _ in it[2] if c is not None)))
        self.caption.setText(f"One box per bar of {grid.meter} beats, {SheetView.PER_ROW} bars to a row, the parts of the song in orange ("
                             + {"ai": "found with AI", "saved": "as in the export"}.get(self.parts_from, "a guess from where the chords repeat")
                             + ").  "
                             "Top left: the bar number  ·  ticks at the bottom: the beats  ·  "
                             "a line in a box: the chord changes there" + click)


def form_tracks(song):
    """The tracks that make up the song, for the AI that finds its parts (not the voice or click,
    nor the original when the parts are there – it would count twice)."""
    t = {i: x for i, x in song.tracks.items() if TRACKS[i] not in ("voice", "click", "original")}
    return t or dict(song.tracks)


class Bridge(QObject):
    save_progress = Signal(str, float)  # (song name, 0..1, or -1 when done)
    song_ready = Signal(object)     # a songfile.Song to play
    split_ready = Signal(object)    # (Recorder with the parts, source path)
    saved_paths = Signal(object)    # paths of a saved split song, to play it
    chords_ready = Signal(object, object)  # (the song, its chords and keys in seconds)
    chords_progress = Signal(object, str)  # (the song, a message)
    form_ready = Signal(object)            # the song, whose parts the AI has found
    song_prepared = Signal(object)         # the song, its chords and parts found: it can play
    saved = Signal(str)
    status = Signal(str)
    started = Signal()
    failed = Signal(str)


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------

class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("root")
        self.setWindowTitle(APP_NAME)
        icon = E.resource_path("assets", "stamma.ico")
        if os.path.exists(icon):
            self.setWindowIcon(QIcon(icon))
        self.engine = Engine()
        self.now_playing = media.NowPlaying(E.log)  # song names from Windows' media controls
        self.bridge = Bridge()
        self.bridge.status.connect(self._set_status)
        self.bridge.started.connect(self._started)
        self.bridge.failed.connect(self._failed)
        self.bridge.saved.connect(self._saved)
        self.bridge.song_ready.connect(self._song_ready)
        self.bridge.save_progress.connect(self._save_progress)
        self.bridge.split_ready.connect(self._split_ready)
        self.bridge.chords_ready.connect(self._chords_ready)
        self.bridge.chords_progress.connect(self._chords_progress)
        self.bridge.form_ready.connect(self._form_ready)
        self.bridge.song_prepared.connect(self._song_prepared)
        self.bridge.saved_paths.connect(lambda paths: self._load_song_files(
            [p for p in paths if p.lower().endswith(songfile.AUDIO)]))
        self.settings = self._load_settings()
        self.loading = False
        self._auto_recording = False
        self._load_text = "Loading the AI model…"

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 14)
        root.setSpacing(14)

        # -- header -----------------------------------------------------------
        head = QHBoxLayout()
        head.setSpacing(12)
        head.addWidget(Logo())
        tbox = QVBoxLayout()
        tbox.setSpacing(1)
        t = QLabel(APP_NAME)
        t.setObjectName("title")
        st = QLabel("Hear each instrument in any song on your PC")
        st.setObjectName("subtitle")
        tbox.addWidget(t)
        tbox.addWidget(st)
        head.addLayout(tbox)
        # what is playing (live): title, artist and album from the media controls
        self.np_box = QFrame()
        nl = QHBoxLayout(self.np_box)
        nl.setContentsMargins(22, 0, 0, 0)
        nl.setSpacing(12)
        bar = QFrame()
        bar.setFixedSize(2, 36)
        bar.setStyleSheet(f"background: {LINE_HI}; border-radius: 1px;")
        nl.addWidget(bar)
        nbox = QVBoxLayout()
        nbox.setSpacing(1)
        self.np_title = QLabel()
        self.np_title.setStyleSheet(f"font-size: 16px; font-weight: 700; color: {TEXT};")
        self.np_sub = QLabel()
        self.np_sub.setObjectName("subtitle")
        nbox.addWidget(self.np_title)
        nbox.addWidget(self.np_sub)
        nl.addLayout(nbox)
        self.np_box.setMaximumWidth(480)
        self.np_box.hide()
        head.addWidget(self.np_box, 1)
        head.addStretch()
        self.pill = QLabel()
        self.pill.setObjectName("pill")
        head.addWidget(self.pill)
        head.addSpacing(6)
        self.start_btn = QPushButton("Start")
        self.start_btn.setObjectName("start")
        self.start_btn.setCursor(Qt.PointingHandCursor)
        self.start_btn.setMinimumWidth(120)
        self.start_btn.setIconSize(QSize(18, 18))
        self.start_btn.setToolTip("Start or stop listening (Space)")
        self.start_btn.clicked.connect(self.toggle)
        shadow = QGraphicsDropShadowEffect(self.start_btn)
        shadow.setBlurRadius(24)
        shadow.setOffset(0, 4)
        shadow.setColor(QColor(242, 169, 59, 70))
        self.start_btn.setGraphicsEffect(shadow)
        head.addWidget(self.start_btn)
        root.addLayout(head)

        # -- setup banner (only when no virtual cable is found) -----------------
        self.banner = QFrame()
        self.banner.setObjectName("banner")
        bl = QHBoxLayout(self.banner)
        bl.setContentsMargins(14, 10, 10, 10)
        btxt = QLabel("Stämma listens to your music through PipeWire or PulseAudio, but neither "
                      "answers. Install pipewire-pulse or pulseaudio-utils (pactl) and open Stämma "
                      "again." if ON_LINUX else
                      "Stämma listens to your music through the free VB-CABLE virtual audio "
                      "cable, which isn't installed yet. Install it, restart Windows and "
                      "open Stämma again.")
        btxt.setObjectName("bannerText")
        btxt.setWordWrap(True)
        bget = QPushButton("Get VB-CABLE")
        bget.setVisible(not ON_LINUX)
        bget.setCursor(Qt.PointingHandCursor)
        bget.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(VBCABLE_URL)))
        bl.addWidget(btxt, 1)
        bl.addWidget(bget)
        root.addWidget(self.banner)

        # -- mixer ---------------------------------------------------------------
        grid = QHBoxLayout()
        grid.setSpacing(10)
        self.cards = {}
        saved_on = self.settings.get("on", {})
        saved_vol = self.settings.get("volume", {})
        channels = []
        for name, label, key in STEMS:
            channels.append((name, label, key))
            if name == "guitar":  # the split guitar sits where the guitar is
                channels += [(n, l, "") for n, l in GUITAR_SPLIT]
            if name == "vocals":
                channels += [(n, l, "") for n, l in VOCAL_SPLIT]
        for name, label, key in channels:
            c = StemCard(name, label, key, self.update_gains, self.solo)
            c.set_on(bool(saved_on.get(name, True)))
            c.slider.blockSignals(True)
            c.slider.setValue(int(saved_vol.get(name, 100)))
            c.pct.setText(f"{c.slider.value()} %")
            c.slider.blockSignals(False)
            self.cards[name] = c
            grid.addWidget(c)
        self.click_card = ClickCard(self.update_gains, self.solo, self.engine)
        self.click_card.set_on(bool(saved_on.get("click", False)))
        self.click_card.slider.blockSignals(True)
        self.click_card.slider.setValue(int(saved_vol.get("click", 80)))
        self.click_card.pct.setText(f"{self.click_card.slider.value()} %")
        self.click_card.slider.blockSignals(False)
        self.cards["click"] = self.click_card
        self.voice_card = VoiceCard(self.update_gains, self.solo, self.engine, self.settings)
        self.voice_card.set_on(bool(saved_on.get("voice", False)))
        self.voice_card.slider.blockSignals(True)
        self.voice_card.slider.setValue(int(saved_vol.get("voice", 100)))
        self.voice_card.pct.setText(f"{self.voice_card.slider.value()} %")
        self.voice_card.slider.blockSignals(False)
        self.voice_card.setToolTip("A voice that says the next chord before it comes, counts down to it and "
                                   "names the parts of the song (verse, chorus …)")
        self.cards["voice"] = self.voice_card
        grid.addWidget(self.click_card)
        grid.addWidget(self.voice_card)
        QShortcut(QKeySequence("T"), self, activated=self.click_card.tap)

        QShortcut(QKeySequence("C"), self, activated=lambda: self._key_toggle("click"))
        for n, _ in GUITAR_SPLIT:
            self.cards[n].setToolTip({"guitar_l": "Guitar on the left of the mix",
                                      "guitar_c": "Guitar in the centre of the mix – often the lead",
                                      "guitar_r": "Guitar on the right of the mix"}[n])
        self.cards["vocals_lead"].setToolTip("The vocal in the centre of the mix – usually the lead singer")
        self.cards["vocals_back"].setToolTip("Vocals on the sides of the mix – usually backing vocals and harmonies")
        self.mixer_area = QWidget()
        self.mixer_area.setLayout(grid)
        grid.setContentsMargins(0, 0, 0, 0)
        self.notice = Notice(self.mixer_area)
        self.mixer_area.resizeEvent = lambda e: self.notice.reposition()
        root.addWidget(self.mixer_area, 1)

        # -- quick buttons -----------------------------------------------------------
        quick = QHBoxLayout()
        quick.setSpacing(0)
        self.seg_btns = []  # All and None, lit when every part is on or off
        for text, cmd, tip, obj, ico in (("All", self.all_on, "Hear every part (A)", "segL", "all"),
                                         ("None", self.all_off, "Turn every part off", "segR", "none")):
            b = QPushButton(text)
            b.setObjectName(obj)
            b.setIcon(make_icon(ico, MUTED, 14))
            b.setIconSize(QSize(14, 14))
            b.setToolTip(tip)
            b.setCursor(Qt.PointingHandCursor)
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, cmd=cmd: (cmd(), self._sync_all_none()))
            quick.addWidget(b)
            self.seg_btns.append(b)
        quick.addSpacing(10)
        self.split_btn = QPushButton("Split guitar")
        self.split_btn.setObjectName("toggle")
        self.split_btn.setIcon(make_icon("split", MUTED, 15))
        self.split_btn.setIconSize(QSize(15, 15))
        self.split_btn.setCheckable(True)
        self.split_btn.setCursor(Qt.PointingHandCursor)
        self.split_btn.setToolTip("Split the guitar by where it sits in the mix: left, centre and right.\n"
                                  "With two guitarists the rhythm guitar is often on the sides and the "
                                  "lead in the centre. (G)")
        self.split_btn.setChecked(bool(self.settings.get("split_guitar", False)))
        self.split_btn.toggled.connect(lambda on: self._split_changed("guitar", on))
        quick.addWidget(self.split_btn)
        quick.addSpacing(8)
        self.vsplit_btn = QPushButton("Split vocals")
        self.vsplit_btn.setObjectName("toggle")
        self.vsplit_btn.setIcon(make_icon("split", MUTED, 15))
        self.vsplit_btn.setIconSize(QSize(15, 15))
        self.vsplit_btn.setCheckable(True)
        self.vsplit_btn.setCursor(Qt.PointingHandCursor)
        self.vsplit_btn.setToolTip("Split the vocals by where they sit in the mix: the lead vocal is nearly\n"
                                   "always in the centre, backing vocals and harmonies on the sides. (V)")
        self.vsplit_btn.setChecked(bool(self.settings.get("split_vocals", False)))
        self.vsplit_btn.toggled.connect(lambda on: self._split_changed("vocals", on))
        quick.addWidget(self.vsplit_btn)
        quick.addSpacing(8)
        self.chords_btn = QPushButton("Chords")
        self.chords_btn.setObjectName("toggle")
        self.chords_btn.setIcon(make_icon("sparkle", MUTED, 15))
        self.chords_btn.setIconSize(QSize(15, 15))
        self.chords_btn.setCheckable(True)
        self.chords_btn.setCursor(Qt.PointingHandCursor)
        self.chords_btn.setToolTip("Find the chords and the key of the music, and show them (K). "
                                   "Off: no chords are found, which leaves more of the computer "
                                   "for the separation")
        quick.addWidget(self.chords_btn)
        quick.addStretch()
        self.rec_btn = QPushButton("Record")
        self.rec_btn.setObjectName("rec")
        self.rec_btn.setIcon(make_icon("rec", RED, 13))
        self.rec_btn.setIconSize(QSize(13, 13))
        self.rec_btn.setCheckable(True)
        self.rec_btn.setEnabled(False)
        self.rec_btn.setCursor(Qt.PointingHandCursor)
        self.rec_btn.setToolTip("Record to Music\\Stämma while Stämma is running (R)")
        self.rec_btn.toggled.connect(self._record)
        self.auto_btn = QPushButton("Auto")
        self.auto_btn.setObjectName("toggle")
        self.auto_btn.setCheckable(True)
        self.auto_btn.setCursor(Qt.PointingHandCursor)
        self.auto_btn.setToolTip("Record each song by itself, split at the pause between songs or when the\n"
                                 "player changes song. You can leave it recording a whole set: a song you\n"
                                 "don't answer is saved automatically when the next one ends, named\n"
                                 "after the song with its BPM.")
        self.auto_btn.toggled.connect(lambda on: self._auto_changed(on))
        self.auto_btn.setChecked(bool(self.settings.get("rec_auto", False)))
        self.rec_btn.setMinimumWidth(138)  # room for "Stop recording" without the row jumping
        self.recs_btn = QPushButton("Recordings")
        self.recs_btn.setIcon(make_icon("folder", MUTED, 14))
        self.recs_btn.setIconSize(QSize(14, 14))
        self.recs_btn.setCursor(Qt.PointingHandCursor)
        self.recs_btn.setToolTip("Open the recordings folder: " + self.rec_folder())
        self.recs_btn.clicked.connect(self._open_recordings)
        self.open_btn = QPushButton("Open…")
        self.open_btn.setIcon(make_icon("folder", MUTED, 14))
        self.open_btn.setIconSize(QSize(14, 14))
        self.open_btn.setCursor(Qt.PointingHandCursor)
        self.open_btn.setToolTip("Play a song saved by Stämma, or split a music file (WAV, FLAC, MP3)\n"
                                 "into parts without playing it")
        om = QMenu(self.open_btn)
        om.addAction("Play a saved song…", self._open_song)
        om.addAction("Split a music file into parts…", self._split_file)
        self.open_btn.setMenu(om)
        for w in (self.rec_btn, self.auto_btn, self.recs_btn, self.open_btn):
            quick.addWidget(w)
            quick.addSpacing(6)
        quick.addSpacing(4)
        self.orig_btn = QPushButton("Original")
        self.orig_btn.setObjectName("toggle")
        self.orig_btn.setIcon(make_icon("wave", MUTED, 15))
        self.orig_btn.setIconSize(QSize(15, 15))
        self.orig_btn.setCheckable(True)
        self.orig_btn.setCursor(Qt.PointingHandCursor)
        self.orig_btn.setToolTip("Hear the unprocessed music for comparison (O)")
        self.orig_btn.toggled.connect(lambda _: self.update_gains())
        quick.addWidget(self.orig_btn)
        root.addLayout(quick)
        self.chord_panel = ChordPanel(self.engine, bool(self.settings.get("chord_numbers", False)),
                                      bool(self.settings.get("chord_simple", False)),
                                      self.settings.get("pos_numbering", "root"),
                                      self.settings.get("chord_instrument", "guitar"))
        self.chord_panel.now_playing = self.now_playing  # the chord sheet starts over when the song changes
        self.chord_panel.settings_ref = self.settings  # the export remembers its folder and formats
        self.chord_panel.setVisible(bool(self.settings.get("show_chords", False)))
        self.chords_btn.setChecked(not self.chord_panel.isHidden())
        self.engine.chords_on = self.chords_btn.isChecked()
        self.chords_btn.toggled.connect(self._show_chords)
        root.addWidget(self.chord_panel)
        # 1–9 follow the channels from left to right, split channels included;
        # Shift + the number solos that channel
        for i in range(9):
            QShortcut(QKeySequence(str(i + 1)), self, activated=lambda i=i: self._key_channel(i))
            QShortcut(QKeySequence(f"Shift+{i + 1}"), self, activated=lambda i=i: self._key_channel(i, True))
        QShortcut(QKeySequence("A"), self, activated=self.all_on)
        QShortcut(QKeySequence("F1"), self, activated=self._show_help)
        QShortcut(QKeySequence("O"), self, activated=self.orig_btn.toggle)
        QShortcut(QKeySequence("R"), self,
                  activated=lambda: self.rec_btn.isEnabled() and self.rec_btn.toggle())
        QShortcut(QKeySequence("G"), self, activated=self.split_btn.toggle)
        QShortcut(QKeySequence("V"), self, activated=self.vsplit_btn.toggle)
        QShortcut(QKeySequence("K"), self, activated=self.chords_btn.toggle)
        QShortcut(QKeySequence("Space"), self, activated=self.toggle)

        # -- player (a saved song) -------------------------------------------------------
        self.player_bar = QFrame()
        self.player_bar.setObjectName("panel")
        pb = QHBoxLayout(self.player_bar)
        pb.setContentsMargins(14, 10, 14, 10)
        pb.setSpacing(8)
        self.song_title = QLabel()
        self.song_title.setObjectName("dlgTitle")
        self.song_title.setMaximumWidth(320)
        back = QPushButton("−5 s")
        fwd = QPushButton("+5 s")
        self.play_btn = QPushButton("Play")
        self.play_btn.setObjectName("primary")
        self.play_btn.setMinimumWidth(80)
        self.pos_slider = QSlider(Qt.Horizontal)
        self.pos_slider.setRange(0, 1000)
        self.pos_time = QLabel("0:00 / 0:00")
        self.pos_time.setObjectName("status")
        close_song = QPushButton("Close")
        close_song.setToolTip("Stop playing the song and go back to listening live")
        for b in (back, fwd, self.play_btn, close_song):
            b.setCursor(Qt.PointingHandCursor)
        back.clicked.connect(lambda: self.engine.seek(self.engine.song_pos - 5))
        fwd.clicked.connect(lambda: self.engine.seek(self.engine.song_pos + 5))
        self.play_btn.clicked.connect(self._play_pause)
        close_song.clicked.connect(self._close_song)
        self.pos_slider.sliderReleased.connect(
            lambda: self.engine.seek(self.pos_slider.value() / 1000 * self.engine.song.length / E.SR))
        pb.addWidget(self.song_title)
        pb.addWidget(back)
        pb.addWidget(self.play_btn)
        pb.addWidget(fwd)
        pb.addWidget(self.pos_slider, 1)
        pb.addWidget(self.pos_time)
        pb.addWidget(close_song)
        self.player_bar.hide()
        root.addWidget(self.player_bar)

        # -- settings panel ----------------------------------------------------------
        panel = QFrame()
        panel.setObjectName("panel")
        pl = QGridLayout(panel)
        pl.setContentsMargins(16, 12, 16, 14)
        pl.setHorizontalSpacing(12)
        pl.setVerticalSpacing(6)
        self.in_box = DeviceCombo(self._refresh_devices)
        self.out_box = DeviceCombo(self._refresh_devices)
        self.delay_box = QComboBox()
        self.quality_box = QComboBox()
        for col, (lbl, box, ico) in enumerate((("LISTEN TO", self.in_box, "cable"),
                                               ("PLAY ON", self.out_box, "headphones"),
                                               ("DELAY", self.delay_box, "clock"),
                                               ("QUALITY", self.quality_box, "sparkle"))):
            cap = QHBoxLayout()
            cap.setSpacing(5)
            ic = QLabel()
            ic.setPixmap(make_icon(ico, MUTED, 13).pixmap(13, 13))
            l = QLabel(lbl)
            l.setObjectName("field")
            cap.addWidget(ic)
            cap.addWidget(l)
            cap.addStretch()
            pl.addLayout(cap, 0, col)
            pl.addWidget(box, 1, col)
            box.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.delay_box.addItems(list(DELAY_LABELS))
        self.delay_box.setToolTip("Shorter delay needs a faster computer. A longer delay shows the "
                                  "chords longer before you hear them (Long: about 15 s)")
        self.quality_box.addItems(list(QUALITY_PRESETS))
        self.quality_box.setToolTip("High runs the AI twice on each block and averages the results:\n"
                                    "a little less bleed between the parts, but twice the work.\n"
                                    "Meant for computers with an NVIDIA graphics card.")
        self.quality_box.setCurrentText(self.settings.get("quality", "Standard")
                                        if self.settings.get("quality") in QUALITY_PRESETS else "Standard")
        mixer = QPushButton("Sound settings" if ON_LINUX else "Volume mixer")
        mixer.setIcon(make_icon("sliders", MUTED, 15))
        mixer.setIconSize(QSize(15, 15))
        mixer.setToolTip("Open the sound settings, to send an app's sound to Stämma yourself"
                         if ON_LINUX else
                         "Open the Windows volume mixer to send an app's sound to CABLE Input")
        mixer.setCursor(Qt.PointingHandCursor)
        mixer.clicked.connect(open_sound_settings)
        pl.addWidget(mixer, 1, 4)
        pl.setColumnStretch(0, 4)
        pl.setColumnStretch(1, 4)
        pl.setColumnStretch(2, 2)
        pl.setColumnStretch(3, 2)
        root.addWidget(panel)

        # -- status bar ------------------------------------------------------------------
        sb = QHBoxLayout()
        sb.setSpacing(10)
        self.chip = QLabel("Idle")
        self.chip.setObjectName("chip")
        self.chip.setToolTip("What separates the music: the processor or the graphics card")
        self.load_bar = LoadBar()
        self.load_bar.setToolTip("How hard the computer is working")
        self.status = QLabel()
        self.status.setObjectName("status")
        self.status.setWordWrap(True)
        about = QPushButton(f"Stämma {APP_VERSION}  ·  Help")
        about.setObjectName("link")
        about.setCursor(Qt.PointingHandCursor)
        about.setToolTip("Help, keyboard keys, troubleshooting and about Stämma")
        about.clicked.connect(self._show_help)
        sb.addWidget(self.chip)
        sb.addWidget(self.load_bar)
        sb.addSpacing(4)
        sb.addWidget(self.status, 1)
        sb.addWidget(about)
        root.addLayout(sb)
        self._set_pill("Ready", MUTED)
        self._set_running(False)

        self._fill_devices()
        saved_delay = self.settings.get("latency")
        for short, key in DELAY_LABELS.items():
            if key == saved_delay:
                self.delay_box.setCurrentText(short)
                break
        else:
            self.delay_box.setCurrentText("Normal · 5 s")

        self.update_gains()
        self.meter_timer = QTimer(self, interval=33, timeout=self._update_meters)
        self.meter_timer.start()
        self.status_timer = QTimer(self, interval=500, timeout=self._poll)
        self.status_timer.start()
        self.resize(1040, 720)
        self.setMinimumSize(960, 660)
        if not self.chord_panel.isHidden():
            scr = self.screen().availableGeometry().height() if self.screen() else 900
            self.resize(1040, min(720 + self.chord_panel.sizeHint().height() + 14, scr - 40))
        self._show_split()

    # -- devices --------------------------------------------------------------------
    def _watch_apps(self):
        """Linux, before Start: the apps that play sound come and go, so the Listen to list is
        kept up to date; while it says "Apps sent to Stämma" and one app plays, that app is chosen."""
        import time
        if time.monotonic() - getattr(self, "_apps_checked", 0) < 2 or self.in_box.view().isVisible():
            return
        self._apps_checked = time.monotonic()
        before = [n for _, n in self.inputs]
        if not self._refresh_devices():
            return
        apps = [n for _, n in self.inputs if n != LA_ANY]
        if self.in_box.currentText() == LA_ANY and len(apps) == 1 and apps != before[1:]:
            self.in_box.setCurrentText(apps[0])

    def _refresh_devices(self):
        """Look for devices again, keeping the current choices where they still exist."""
        if self.engine.running or self.loading:
            return True
        cur_in, cur_out = self.in_box.currentText(), self.out_box.currentText()
        try:
            self.inputs, self.outputs, _ = E.list_devices(refresh=True)
        except Exception:
            E.log(traceback.format_exc())
            return False
        if E.LINUX:  # an app that is quiet right now is still a fine choice: it's moved when it plays
            self._keep_app(cur_in)
        for box, items, cur in ((self.in_box, self.inputs, cur_in), (self.out_box, self.outputs, cur_out)):
            names = [n for _, n in items]
            box.blockSignals(True)
            box.clear()
            box.addItems(names)
            if cur in names:
                box.setCurrentText(cur)
            box.blockSignals(False)
        self.banner.setVisible(not self._can_listen())
        return True

    def _can_listen(self):
        return E.LINUX if ON_LINUX else any("CABLE Output" in n for _, n in self.inputs)

    def _keep_app(self, app):
        if app and self.inputs and app not in [n for _, n in self.inputs]:
            self.inputs.append((self.inputs[0][0], app))

    def _fill_devices(self):
        if ON_LINUX:  # left over from a Stämma that didn't close properly: give the sound back
            try:
                import linux_audio
                if linux_audio.available():
                    linux_audio.remove_sink()
            except Exception:
                E.log(traceback.format_exc())
        try:
            self.inputs, self.outputs, default_out = E.list_devices()
        except Exception as e:
            E.log(traceback.format_exc())
            self.inputs, self.outputs, default_out = [], [], None
            self._set_status(f"Could not list sound devices: {e}")
        s_in, s_out = self.settings.get("input"), self.settings.get("output")
        if E.LINUX:
            self._keep_app(s_in)
        in_names = [n for _, n in self.inputs]
        out_names = [n for _, n in self.outputs]
        self.in_box.addItems(in_names)
        self.out_box.addItems(out_names)
        cable = next((n for n in in_names if "CABLE Output" in n), None)
        if E.LINUX:  # the first app playing, else "Apps sent to Stämma"
            cable = in_names[1] if len(in_names) > 1 else (in_names[0] if in_names else None)
        if s_in in in_names:
            self.in_box.setCurrentText(s_in)
        elif cable:
            self.in_box.setCurrentText(cable)
        if s_out in out_names:
            self.out_box.setCurrentText(s_out)
        elif default_out in out_names:
            self.out_box.setCurrentText(default_out)
        self.banner.setVisible(not self._can_listen())
        if ON_LINUX:
            self._set_status("Choose the app to listen to, press Start and play some music."
                             if E.LINUX else "Stämma needs PipeWire or PulseAudio to listen.")
        elif cable:
            self._set_status("Send your music to “CABLE Input” in the Windows volume mixer, "
                             "then press Start.")
        else:
            self._set_status("Install VB-CABLE to get started.")

    # -- settings -----------------------------------------------------------------------
    def _load_settings(self):
        try:
            with open(E.SETTINGS_FILE, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def _save_settings(self):
        data = {
            "input": self.in_box.currentText(),
            "output": self.out_box.currentText(),
            "latency": DELAY_LABELS.get(self.delay_box.currentText()),
            "on": {n: c.is_on() for n, c in self.cards.items()},
            "volume": {n: c.slider.value() for n, c in self.cards.items()},
            "split_guitar": self.split_btn.isChecked(),
            "split_vocals": self.vsplit_btn.isChecked(),
            **{k: self.settings[k] for k in ("rec_mix", "rec_parts", "rec_format", "rec_project", "rec_zip",
                                                   "last_song_dir", "last_split_dir", "export_dir", "export_formats",
                                                   "export_lyrics")
               if k in self.settings},
            "rec_auto": self.auto_btn.isChecked(),
            "show_chords": self.chords_btn.isChecked(),
            "chord_numbers": self.chord_panel.numbers.isChecked(),
            "chord_simple": self.chord_panel.simple.isChecked(),
            "pos_numbering": self.chord_panel.pos_numbering,
            **self.voice_card.settings(),
            "chord_instrument": self.chord_panel.instrument,

            "quality": self.quality_box.currentText(),
        }
        try:
            os.makedirs(E.SETTINGS_DIR, exist_ok=True)
            with open(E.SETTINGS_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
        except OSError:
            pass

    # -- mixing ---------------------------------------------------------------------------
    def _groups(self):
        """Stem -> (its split button, the channels that replace it when split)."""
        return {"guitar": (self.split_btn, [n for n, _ in GUITAR_SPLIT]),
                "vocals": (self.vsplit_btn, [n for n, _ in VOCAL_SPLIT])}

    def visible(self):
        """The channels shown in the mixer right now."""
        hidden = []
        for stem, (btn, parts) in self._groups().items():
            hidden += [stem] if btn.isChecked() else parts
        return [n for n in self.cards if n not in hidden]

    def _show_split(self):
        vis = self.visible()
        for n, c in self.cards.items():
            c.setVisible(n in vis)
            parts = [m for m in vis if m not in AUX]
            c.set_key("C" if n == "click" else "" if n == "voice" else
                      str(parts.index(n) + 1) if n in parts and parts.index(n) < 9 else "")
        # more channels need a wider window
        need = 60 + len(vis) * 140
        self.setMinimumWidth(max(960, need - 80))
        if self.width() < need:
            self.resize(need, self.height())

    def _split_changed(self, stem, split):
        # carry the on/off over to the channels that take the stem's place
        parts = self._groups()[stem][1]
        if split:
            on = self.cards[stem].is_on()
            for n in parts:
                self.cards[n].set_on(on)
        else:
            self.cards[stem].set_on(any(self.cards[n].is_on() for n in parts))
        self._show_split()
        self.update_gains()

    def update_gains(self):
        g = np.zeros(len(TRACKS), np.float32)
        if self.orig_btn.isChecked():
            g[-1] = 1.0
        else:
            for name in self.visible():
                g[TRACKS.index(name)] = self.cards[name].gain()
        g[TRACKS.index("click")] = self.cards["click"].gain()  # the click plays with the original too
        g[TRACKS.index("voice")] = self.cards["voice"].gain()  # and the voice
        self.engine.set_gains(g)

    def _key_channel(self, index, solo=False):
        vis = self.parts()
        if index < len(vis):
            if solo:
                self.solo(vis[index])
            else:
                self._key_toggle(vis[index])

    def _key_toggle(self, name):
        btn, parts = self._groups().get(name, (None, None))
        names = parts if btn is not None and btn.isChecked() else [name]
        on = not any(self.cards[n].is_on() for n in names)
        for n in names:
            self.cards[n].set_on(on)
        self.update_gains()

    def parts(self):
        """Visible music channels (not the click)."""
        return [n for n in self.visible() if n not in AUX]

    def solo(self, name):
        vis = self.parts()
        only_this = all(self.cards[n].is_on() == (n == name) for n in vis)
        for n in vis:
            self.cards[n].set_on(True if only_this else n == name)
        self.orig_btn.setChecked(False)
        self.update_gains()

    def all_on(self):
        for n, c in self.cards.items():
            if n not in AUX:
                c.set_on(True)
        self.orig_btn.setChecked(False)
        self.update_gains()

    def _sync_all_none(self):
        """Light All when every part is on, None when every part is off."""
        ons = [self.cards[n].is_on() for n in self.visible() if n not in AUX]
        orig = self.orig_btn.isChecked()
        for b, lit in zip(self.seg_btns, (bool(ons) and all(ons) and not orig, bool(ons) and not any(ons) and not orig)):
            if b.isChecked() != lit:
                b.setChecked(lit)

    def all_off(self):
        for n, c in self.cards.items():
            if n not in AUX:
                c.set_on(False)
        self.orig_btn.setChecked(False)
        self.update_gains()

    def _save_progress(self, name, f):
        saving = getattr(self, "_saving", {})
        if f < 0:
            saving.pop(name, None)
        else:
            saving[name] = f
        self._saving = saving

    def _update_notice(self):
        import time
        e = self.engine
        saving = getattr(self, "_saving", {})
        if saving:  # converting to MP3/FLAC takes a while: keep Stämma open
            name, f = next(iter(saving.items()))
            if name in getattr(self, "_split_names", ()):  # a split song: the first step of getting it ready
                self.notice.show_message(f"Getting “{songexport.clean_title(name)}” ready…",
                                         f"Saving the parts: {int(f * 100)} %  ·  then its chords and its verse, chorus …\n"
                                         "It plays when they're found – please keep Stämma open.", f)
                return
            more = f" (+{len(saving) - 1} more)" if len(saving) > 1 else ""
            self.notice.show_message(f"Saving “{name}”{more}…",
                                     f"{int(f * 100)} % – please keep Stämma open until it's done.", f)
            return
        if self.loading:
            self.notice.show_message("Starting…", self._load_text, None)
            return
        prep = getattr(self, "_prep", None)
        if prep:  # a song's chords and parts being found before it plays
            name, st = prep
            if st.get("opening"):
                self.notice.show_message(f"Getting “{songexport.clean_title(name)}” ready…", "Opening the song…", None)
                return
            bits, fr = [], None
            if st["chords"] is not None:
                fr = float(st["chords"])
                bits.append("Chords: " + ("done" if fr >= 1 else f"{int(fr * 100)} %"))
            if st["parts"] is not None:
                bits.append("Verse, chorus …: " + {"done": "done", "download": "downloading the AI model (2.7 GB, once)"}
                            .get(st["parts"], "finding them"))
                if st["chords"] is None or fr >= 1:
                    fr = None if st["parts"] != "done" else 1.0  # only the parts left: a busy bar
            if st.get("sheet") not in (None, "waiting"):
                bits = ["Chords and parts: done", "Lead sheet: " + {"done": "done", "working": "starting"}
                        .get(st["sheet"], "writing the files" if st["sheet"].startswith("Writing")
                             else st["sheet"].rstrip(" …").replace("Looking for", "looking for"))]
                fr = None
            self.notice.show_message(f"Getting “{songexport.clean_title(name)}” ready…",
                                     "  ·  ".join(bits) + "\nIt plays when they're found – only the first time.", fr)
            return
        if not e.running or e.file_mode:
            self.notice.hide()
            return
        now = time.monotonic()
        lat = e.expected_latency()
        sound_in = e.last_input_sound and now - e.last_input_sound < E.SILENCE_GAP
        sound_out = e.last_output_sound and now - e.last_output_sound < E.SILENCE_GAP
        if sound_in and not sound_out:
            waited = now - e.input_onset
            left = max(lat - waited, 0)
            self.notice.show_message(
                "Music detected – separating…",
                f"You'll hear it in about {left:.0f} s." if left >= 0.5 else "Any moment now…",
                min(waited / lat, 1.0) if lat else None)
        elif sound_out and not sound_in:
            gone = now - e.last_input_sound
            left = max(lat - gone, 0)
            self.notice.show_message(
                "Music stopped",
                f"The last {left:.0f} s are still playing." if left >= 0.5 else "",
                max(1.0 - gone / lat, 0.0) if lat else None)
        elif not sound_in and not sound_out:
            self.notice.show_message(
                "Waiting for music…",
                ("Press play in " + (self.in_box.currentText() if self.in_box.currentText() != LA_ANY
                                     else "your music app") + "." if ON_LINUX else
                 "Press play in your music app.\nIts output must be set to “CABLE Input”."),
                None)
        else:
            self.notice.hide()

    def _update_meters(self):
        import time
        now = time.monotonic()
        rec = self.engine.recorder
        if rec is not None:  # the tempo of what is being recorded (the click runs ahead of it)
            e = self.engine
            pos = e._pos_at(now)
            if pos is not None and (e.click_mode == "auto" or self.cards["click"].is_on()):
                rec.bpms.append(e.bpm_at(pos))
        self._auto_record(now)
        self._update_player()
        self._update_now_playing(now)
        self._sync_all_none()
        self.click_card.refresh()
        sheet = self.chord_panel.sheet
        if self.chord_panel.isVisible() or (sheet is not None and sheet.isVisible()):
            self.chord_panel.refresh()  # (the chord sheet follows the music while open, panel or not)
        self._update_notice()
        lv = self.engine.levels
        for name, c in self.cards.items():
            i = TRACKS.index(name)
            c.meter.set_level(lv[i] if i < len(lv) else 0.0)

    # -- start / stop ------------------------------------------------------------------------
    def _set_pill(self, text, color):
        self.pill.setText(f'<span style="color:{color}">●</span>&nbsp; {text}')

    def _set_running(self, running):
        self.start_btn.setIcon(make_icon("stop" if running else "play", TEXT if running else "#1A1306", 18))
        if running:
            self._set_pill("Waiting to record" if self.auto_btn.isChecked() else "Listening",
                           ACCENT if self.auto_btn.isChecked() else GREEN)
        elif not self.loading:
            self._set_pill("Ready", MUTED)
            self.chip.setText("Idle")
            self.load_bar.set_value(0)
        self.start_btn.setText("Stop" if running else "Start")
        if not running and self.rec_btn.isChecked():
            self.rec_btn.setChecked(False)
        self.rec_btn.setEnabled(running)
        self.start_btn.setProperty("running", "true" if running else "false")
        self.start_btn.style().unpolish(self.start_btn)
        self.start_btn.style().polish(self.start_btn)
        for w in (self.in_box, self.out_box, self.delay_box, self.quality_box):
            w.setEnabled(not running)

    def toggle(self):
        if self.loading:
            return
        if self.engine.file_mode:  # playing a saved song: Start/Stop closes it, Space pauses
            if self.sender() is self.start_btn:
                self._close_song()
            else:
                self._play_pause()
            return
        if self.engine.running:
            self.rec_btn.setChecked(False)
            self.engine.stop()
            self._set_running(False)
            self._set_status("Stopped.")
            return
        want_in, want_out = self.in_box.currentText(), self.out_box.currentText()
        self._refresh_devices()
        if self.in_box.currentText() != want_in or self.out_box.currentText() != want_out:
            missing = want_in if self.in_box.currentText() != want_in else want_out
            QMessageBox.warning(self, APP_NAME, f"“{missing}” can't be found. Is it turned on "
                                "and connected? Choose a device and press Start again.")
            return
        in_idx = next((i for i, n in self.inputs if n == self.in_box.currentText()), None)
        out_idx = next((i for i, n in self.outputs if n == self.out_box.currentText()), None)
        if in_idx is None or out_idx is None:
            QMessageBox.warning(self, APP_NAME, "Choose where to listen and where to play.")
            return
        if "CABLE" in self.out_box.currentText():
            r = QMessageBox.question(self, APP_NAME,
                                     "“Play on” is the virtual cable, so you won't hear "
                                     "anything. Start anyway?")
            if r != QMessageBox.Yes:
                return
        self._save_settings()
        hop = LATENCY_PRESETS[DELAY_LABELS[self.delay_box.currentText()]]
        extra = EXTRA_DELAY.get(DELAY_LABELS[self.delay_box.currentText()], 0.0)
        shifts = QUALITY_PRESETS[self.quality_box.currentText()]
        self.loading = True
        self._load_text = ("Opening the sound devices…" if self.engine.model is not None
                           else "Loading the AI model…")
        self.start_btn.setEnabled(False)
        self.start_btn.setText("Starting…")
        self._set_pill("Starting", ACCENT)

        listen_app, play_on = self.in_box.currentText(), self.out_box.currentText()

        def run():
            try:
                self.engine.load_model(self.bridge.status.emit)
                self.engine.start(in_idx, out_idx, hop, shifts,
                                  listen_app=listen_app, play_on=play_on, extra_delay=extra)
                self.bridge.started.emit()
            except Exception as e:
                E.log(traceback.format_exc())
                self.bridge.failed.emit(f"{type(e).__name__}: {e}")

        threading.Thread(target=run, daemon=True).start()

    def _started(self):
        self.loading = False
        self.start_btn.setEnabled(True)
        self._set_running(True)
        self._set_status("Listening…")

    def _failed(self, msg):
        self.loading = False
        self.start_btn.setEnabled(True)
        self.open_btn.setEnabled(True)
        self._set_running(False)
        self._set_status("Could not start: " + msg)
        QMessageBox.critical(self, APP_NAME, "Something went wrong:\n\n" + msg)

    def _set_status(self, text):
        self.status.setText(text)
        if self.loading:
            self._load_text = text

    def _poll(self):
        e = self.engine
        if ON_LINUX and E.LINUX and not e.running and not self.loading:
            self._watch_apps()
        if e.error:
            err, e.error = e.error, None
            e.stop()
            self._set_running(False)
            self._set_status("Stopped because of an error: " + err)
        elif e.running and e.file_mode:
            pass  # playing a saved song: the player bar shows what's going on
        elif e.running and not self.loading:
            import time
            now = time.monotonic()
            if now < getattr(self, "_sticky_until", 0):
                return
            if now - e.last_output > 3:
                e.stop()
                self._set_running(False)
                msg = (f"“{self.out_box.currentText()}” stopped playing – it may have been turned "
                       "off or disconnected. Choose where to play and press Start again.")
                self._set_status(msg)
                QMessageBox.warning(self, APP_NAME, msg)
                return
            if not self.orig_btn.isChecked() and not any(self.cards[n].is_on() for n in self.parts()):
                self._set_status("All parts are off. Press All, or turn on the parts you want to hear.")
                return
            silent = now - max(e.last_input_sound, e.started_at)
            if silent > 3:
                if ON_LINUX and self.in_box.currentText() == LA_ANY:
                    self._set_status("No sound yet. In Sound settings, send your music app to "
                                     "“Stämma”, or choose the app under Listen to.")
                elif ON_LINUX:
                    self._set_status("No sound is coming from " + self.in_box.currentText() +
                                     ". Press play there.")
                else:
                    self._set_status("No sound is coming from “" + self.in_box.currentText() + "”. "
                                     "Play some music, and in the Volume mixer set your music app's "
                                     "output to “CABLE Input”.")
                return
            self._update_pill()
            dev = "graphics card" if e.device == "cuda" else "processor"
            load = int(e.load * 100)
            self.chip.setText("Graphics card" if e.device == "cuda" else "Processor")
            self.load_bar.set_value(e.load)
            msg = f"Separating on the {dev} · load {load} %"
            if e.shifts:
                msg += " · high quality"
            if load > 90 or e.skips:
                msg += " · Too slow for this delay. Stop, choose a longer delay and start again."
            self._set_status(msg)

    # -- playing a saved song / splitting a file -------------------------------------------
    def _labels(self):
        """{lower-case label: track name} for every channel, as part files are named."""
        out = {c.label.lower(): n for n, c in self.cards.items()}
        out["click"] = "click"
        out["voice"] = "voice"
        return out

    def _out_index(self):
        self._refresh_devices()
        return next((i for i, n in self.outputs if n == self.out_box.currentText()), None)

    def _last_dir(self, key, default):
        """Where an Open dialog starts: where it was last time, if that folder is still there."""
        d = self.settings.get(key)
        return d if d and os.path.isdir(d) else default

    def _remember_dir(self, key, folder):
        self.settings[key] = folder
        self._save_settings()

    def _open_song(self):
        start = self._last_dir("last_song_dir", self.rec_folder())
        folder = choose_path(self, "Play a saved song – choose its folder", start, folder=True)
        if not folder:
            return
        self._remember_dir("last_song_dir", os.path.dirname(os.path.normpath(folder)))  # next time: the album or the songs around it
        files = [os.path.join(folder, f) for f in songfile.find_parts(folder)]
        if not files:
            QMessageBox.information(self, APP_NAME, "There are no audio files in that folder. "
                                    "Choose the folder of one song.")
            return
        self._load_song_files(files)

    def _load_song_files(self, files):
        self._set_status("Loading the song…")
        name = os.path.basename(os.path.dirname(files[0])) if files else ""
        self._prep = (name, {"chords": None, "parts": None, "opening": True})
        labels = self._labels()

        def run():
            try:
                self.bridge.song_ready.emit(songfile.load_song(files, labels))
            except Exception as e:
                E.log(traceback.format_exc())
                self._prep = None
                self.bridge.failed.emit(f"{type(e).__name__}: {e}")

        threading.Thread(target=run, daemon=True).start()

    def _song_ready(self, song, prepared=False):
        e = self.engine
        self._auto_recording = False
        if e.running:
            self.rec_btn.setChecked(False)
            e.stop()
        if not prepared and self._prepare_song(song):
            return  # it plays when its chords and parts are found
        self._prep = None
        out_idx = self._out_index()
        if out_idx is None:
            QMessageBox.warning(self, APP_NAME, "Choose where to play.")
            return
        try:
            e.start_playback(out_idx, song, play_on=self.out_box.currentText())
        except Exception as ex:
            E.log(traceback.format_exc())
            QMessageBox.critical(self, APP_NAME, f"Could not play the song:\n\n{ex}")
            return
        names = {E.TRACKS[i] for i in song.tracks}
        self.split_btn.setChecked(bool(names & {"guitar_l", "guitar_c", "guitar_r"}))
        self.vsplit_btn.setChecked(bool(names & {"vocals_lead", "vocals_back"}))
        for n, c in self.cards.items():
            c.set_on(n in names and n not in AUX)
        self.orig_btn.setChecked(False)
        self.update_gains()
        self.song_title.setText(song.name + (f"  ·  {export.bpm_text(song.bpm)}" if song.bpm else ""))
        self.player_bar.show()
        self._set_running(True)
        self._set_pill("Song", ACCENT)
        self.chip.setText("Song")
        self._set_status(f"Playing “{song.name}” – turn parts on and off as you like.")
        e.play(True)
        if e.chords_on:
            self._find_song_chords(song)

    def _prepare_song(self, song):
        """A saved song's chords and parts, found with AI before it plays (once – then they're
        kept in its folder), with the progress shown. False if there's nothing to find."""
        e = self.engine
        folder = getattr(song, "folder", None)
        if not folder:
            return False
        sheet = self._take_sheet(folder)
        need_chords = (e.chords_on or sheet) and harmony.model_available() and not harmony.load(folder)
        need_parts = (songform.available() and not songform.load(folder)
                      and not songexport.firm_parts(folder))
        need_beats = bool(sheet) and beatfind.load(folder) is None
        if not (need_chords or need_parts or sheet):
            return False
        token = object()
        self._prep_token = token
        state = {"chords": 0.0 if need_chords else None, "parts": "working" if need_parts else None,
                 "sheet": "waiting" if sheet else None}
        self._prep = (song.name, state)
        self.start_btn.setEnabled(False)
        self.open_btn.setEnabled(False)
        self._set_status(f"Getting “{song.name}” ready – finding its chords and parts…")

        def chords():
            try:
                result = harmony.analyse({E.TRACKS[i]: x.astype(np.float32) / 32768 for i, x in song.tracks.items()},
                                         E.SR, progress=lambda f: state.__setitem__("chords", f))
                harmony.save(folder, result)
            except Exception:
                E.log(traceback.format_exc())
            state["chords"] = 1.0

        def parts():
            try:
                songform.find(folder, form_tracks(song), E.SR,
                              progress=lambda m: state.__setitem__("parts", "download" if "Download" in m else "working"),
                              log=E.log)
            except Exception:
                E.log(traceback.format_exc())
            state["parts"] = "done"

        def beats():
            try:
                e.find_song_beats(song)
            except Exception:
                E.log(traceback.format_exc())

        def run():
            jobs = [threading.Thread(target=f, daemon=True)
                    for f, need in ((chords, need_chords), (parts, need_parts), (beats, need_beats)) if need]
            for j in jobs:
                j.start()
            for j in jobs:
                j.join()
            if sheet and harmony.load(folder) and getattr(self, "_prep_token", None) is token:
                state["sheet"] = "working"
                try:
                    self._make_sheet(song, sheet, progress=lambda m: state.__setitem__("sheet", m))
                except Exception:
                    E.log(traceback.format_exc())
                state["sheet"] = "done"
            if getattr(self, "_prep_token", None) is token:
                self.bridge.song_prepared.emit(song)

        threading.Thread(target=run, daemon=True).start()
        return True

    def _song_prepared(self, song):
        self._prep = None
        self.start_btn.setEnabled(True)
        self.open_btn.setEnabled(True)
        self._song_ready(song, prepared=True)

    def _show_help(self):
        dlg = getattr(self, "_help", None)
        if dlg is None:
            dlg = self._help = HelpDialog(self)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    # -- chords ----------------------------------------------------------------------------
    def _show_chords(self, on):
        """The Chords button: finding the chords on or off, and the panel with them."""
        e = self.engine
        e.set_chords(on)
        self.chord_panel.setVisible(on)
        if on:
            if e.running and e.file_mode and e.song_chords is None and getattr(e, "song", None):
                self._find_song_chords(e.song)
            self.chord_panel.refresh()
            self._room_for_chords()

    MIXER_HEIGHT = 330  # the mixer's comfortable height

    def _room_for_chords(self):
        """Make the window taller so the chord panel doesn't squeeze the mixer (as far as the screen allows)."""
        if self.windowState() & (Qt.WindowMaximized | Qt.WindowFullScreen):
            return
        self.layout().activate()  # the panel laid out, so the mixer's height is what it will be
        want = self.height() + max(0, self.MIXER_HEIGHT - self.mixer_area.height())
        scr = self.screen().availableGeometry().height() if self.screen() else want
        want = min(want, scr - 40)
        if want > self.height():
            self.resize(self.width(), want)

    def _find_song_chords(self, song):
        """A saved song's chords: from its chords.json, or found now (first quickly, then with
        the AI model) and saved there for next time."""
        folder = getattr(song, "folder", None)
        self._find_song_form(song)  # the parts, found alongside the chords
        saved = harmony.load(folder) if folder else None
        if saved:
            self._chords_ready(song, saved)
            return
        self.chord_panel.message = "Finding the chords…"
        tracks = {E.TRACKS[i]: data for i, data in song.tracks.items()}

        def run():
            try:  # a quick first guess with Plektrum's way, so there is something to see
                quick = harmony.quick_song_chords(tracks, E.SR)
                self.bridge.chords_ready.emit(song, dict(quick, quick=True))
                if not harmony.model_available():
                    self.bridge.chords_progress.emit(song, "")
                    return
                result = harmony.analyse(
                    {n: x.astype(np.float32) / 32768 for n, x in tracks.items()}, E.SR,
                    progress=lambda f: self.bridge.chords_progress.emit(
                        song, f"Finding the chords with AI – {int(f * 100)} %"))
                if folder:
                    try:
                        harmony.save(folder, result)
                    except OSError:
                        E.log(traceback.format_exc())
                self.bridge.chords_ready.emit(song, result)
            except Exception:
                E.log(traceback.format_exc())
                self.bridge.chords_progress.emit(song, "Could not find the chords")

        threading.Thread(target=run, daemon=True).start()

    def _find_song_form(self, song):
        """The parts of a saved song (verse, chorus, bridge …) found from its sound with AI, in
        the build for graphics cards – once, then kept in its folder as form.json."""
        folder = getattr(song, "folder", None)
        if not folder or songform.load(folder) or songexport.firm_parts(folder) or not songform.available():
            return

        def run():
            try:
                parts = songform.find(folder, form_tracks(song), E.SR,
                                      progress=lambda m: self.bridge.chords_progress.emit(song, m), log=E.log)
                self.bridge.chords_progress.emit(song, "")
                if parts:
                    self.bridge.form_ready.emit(song)
            except Exception:
                E.log(traceback.format_exc())
                self.bridge.chords_progress.emit(song, "")

        threading.Thread(target=run, daemon=True).start()

    def _form_ready(self, song):
        if getattr(self.engine, "song", None) is song and self.chord_panel.sheet is not None:
            self.chord_panel.sheet._look = None  # the sheet is built again, with the parts

    # -- the lead sheet written when a song is saved ------------------------------------------
    def _request_sheet(self, paths, choices, artist, title, album):
        """Remember to write a lead sheet for a song just saved (split or recorded), when its
        chords and parts are found: the formats and lyrics chosen in the Save dialog."""
        files = [p for p in paths if p.lower().endswith(songfile.AUDIO)]
        fmts = list(choices.get("rec_sheet") or [])
        if not files or not fmts:
            return
        req = getattr(self, "_sheet_requests", None)
        if req is None:
            req = self._sheet_requests = {}
        req[os.path.normcase(os.path.normpath(os.path.dirname(files[0])))] = {
            "fmts": fmts, "lyrics": bool(choices.get("rec_sheet_lyrics", True)),
            "artist": artist or "", "title": title or "", "album": album or ""}

    def _take_sheet(self, folder):
        req = getattr(self, "_sheet_requests", None) or {}
        return req.pop(os.path.normcase(os.path.normpath(folder)), None) if folder else None

    def _make_sheet(self, song, sheet, progress=None):
        """Write the lead sheet asked for (in a worker thread); its result goes to the status line."""
        folder = song.folder
        vocal = None
        for name in ("vocals_lead", "vocals"):
            if TRACKS.index(name) in song.tracks:
                vocal = song.tracks[TRACKS.index(name)]
                break
        made, failed, note = leadsheet.make(
            folder, None, E.SR, sheet["title"], sheet["artist"], sheet["album"], song.length / E.SR,
            sheet["fmts"], sheet["lyrics"], instrument=self.chord_panel.instrument,
            font=QApplication.font().family(), simple=bool(self.settings.get("chord_simple", False)),
            vocal=vocal, log=E.log, progress=progress)
        name = songexport.clean_title(os.path.basename(os.path.normpath(folder)))
        if made:
            msg = f"Lead sheet for “{name}”: " + ", ".join(made) + (f" ({note})" if note else "")
        else:
            msg = f"Could not write the lead sheet for “{name}”: " + ("; ".join(failed) or note)
        self.bridge.saved.emit(msg)

    def _queue_chords(self, paths, labels):
        """A saved recording's chords are found in the background (not while listening live,
        where the separation needs the computer), so they are in its folder and zip for the phone."""
        files = [p for p in paths if p.lower().endswith(songfile.AUDIO)]
        if not files or not harmony.model_available():
            return
        if getattr(self, "_chord_queue", None) is None:
            import queue
            self._chord_queue = queue.Queue()
            threading.Thread(target=self._chord_worker, daemon=True).start()
        self._chord_queue.put((files, labels))

    def _chord_worker(self):
        while True:
            files, labels = self._chord_queue.get()
            folder = os.path.dirname(files[0])
            while self.engine.running and not self.engine.file_mode:
                time.sleep(5)
            sheet = self._take_sheet(folder)
            if harmony.load(folder) and not sheet:
                continue
            try:
                song = songfile.load_song(files, labels)
                if not harmony.load(folder):
                    tracks = {E.TRACKS[i]: x.astype(np.float32) / 32768 for i, x in song.tracks.items()}
                    harmony.save(folder, harmony.analyse(tracks, E.SR))
                if songform.available():
                    songform.find(folder, form_tracks(song), E.SR, log=E.log)
                if sheet:  # the lead sheet asked for when it was saved
                    self.engine.find_song_beats(song)
                    self._make_sheet(song, sheet)
            except Exception:
                E.log(traceback.format_exc())

    def _chords_ready(self, song, result):
        e = self.engine
        if not e.file_mode or getattr(e, "song", None) is not song:
            return  # another song by now
        sr = E.SR
        e.song_chords = {"chords": [(a * sr, b * sr, harmony.parse(lab) if isinstance(lab, str) else lab)
                                    for a, b, lab in result["chords"]],
                         "keys": [(a * sr, t, m) for a, t, m in result["keys"]]}
        if not result.get("quick"):
            self.chord_panel.message = ""

    def _chords_progress(self, song, msg):
        if getattr(self.engine, "song", None) is song:
            self.chord_panel.message = msg

    def _play_pause(self):
        e = self.engine
        if e.file_mode:
            e.play(e.paused)

    def _close_song(self):
        if self.engine.file_mode:
            self.rec_btn.setChecked(False)
            self.engine.stop()
        self.player_bar.hide()
        self._set_running(False)
        self._set_status("Closed the song.")

    def _update_now_playing(self, now):
        """Live: the title, artist and album of the song being heard (the delay later than the
        player shows it), beside the name of the app."""
        e = self.engine
        np_ = getattr(self, "now_playing", None)
        info = None
        if e.running and not e.file_mode and np_ is not None and np_.available:
            info = np_.at(now - e.expected_latency())
        if not info or not info[2]:
            self.np_box.hide()
            return
        _, artist, title, album, _ = info
        w = self.np_box.maximumWidth() - 40
        el = lambda lbl, text: lbl.fontMetrics().elidedText(text, Qt.ElideRight, w)
        self.np_title.setText(el(self.np_title, title))
        self.np_sub.setText(el(self.np_sub, "  ·  ".join(x for x in (artist, album) if x)))
        self.np_title.setToolTip(" – ".join(x for x in (title, artist, album) if x))
        self.np_box.show()

    def _update_player(self):
        e = self.engine
        if not e.file_mode:
            return
        pos, length = e.song_pos, e.song.length / E.SR
        if not self.pos_slider.isSliderDown():
            self.pos_slider.setValue(int(pos / length * 1000) if length else 0)
        fmt = lambda t: f"{int(t) // 60}:{int(t) % 60:02d}"
        self.pos_time.setText(f"{fmt(pos)} / {fmt(length)}")
        self.play_btn.setText("Play" if e.paused else "Pause")

    def _split_file(self):
        path = choose_path(self, "Split a music file into parts",
                           self._last_dir("last_split_dir", os.path.expanduser("~")),
                           "Music (*.wav *.flac *.mp3 *.ogg)")
        if not path:
            return
        self._remember_dir("last_split_dir", os.path.dirname(path))
        e = self.engine
        if e.running:
            self.rec_btn.setChecked(False)
            e.stop()
            self.player_bar.hide()
            self._set_running(False)
        names = [n for n in self.parts()]
        parts = [(TRACKS.index(n), self.cards[n].label, n) for n in names]
        shifts = QUALITY_PRESETS[self.quality_box.currentText()]
        self.loading = True
        self._load_text = "Splitting " + os.path.basename(path) + "…"
        self.start_btn.setEnabled(False)
        self.open_btn.setEnabled(False)
        self._set_pill("Splitting", ACCENT)
        folder = self.rec_folder()

        def run():
            try:
                e.load_model(self.bridge.status.emit)
                e.shifts = shifts
                rec = songfile.split_file(
                    e, path, parts, folder,
                    progress=lambda f: self.bridge.status.emit(
                        f"Splitting {os.path.basename(path)} – {int(f * 100)} %"))
                self.bridge.split_ready.emit((rec, path))
            except Exception as ex:
                E.log(traceback.format_exc())
                self.bridge.failed.emit(f"{type(ex).__name__}: {ex}")

        threading.Thread(target=run, daemon=True).start()

    def _split_ready(self, item):
        rec, path = item
        self.loading = False
        self.start_btn.setEnabled(True)
        self.open_btn.setEnabled(True)
        self._set_running(False)
        artist, title, album, album_artist = songfile.song_info(path)
        meta = (artist, title or songexport.clean_title(os.path.splitext(os.path.basename(path))[0]), album)
        rec.album = export.album_folder(album, album_artist) if album else ""
        name = export.default_name(rec.stamp, rec.bpm, "" if rec.album and artist == album_artist else artist,
                                   title)
        dlg = SaveDialog(self, name, rec.frames / E.SR, len(rec.parts), self.rec_choices(), album=rec.album)
        if dlg.exec() != QDialog.Accepted:
            rec.discard()
            self._set_status("The split song was thrown away.")
            return
        choices = dlg.choices()
        self.settings.update(choices)
        self._save_settings()
        folder = os.path.join(self.rec_folder(), rec.album) if rec.album else self.rec_folder()
        name = dlg.name.text().strip() or name
        self._set_status("Saving the parts…")
        shown = export.safe_name(name)
        self._split_names = getattr(self, "_split_names", set()) | {shown}
        self.bridge.save_progress.emit(shown, 0.0)

        def finish():
            paths, error = export.save(
                rec, folder, name, keep_mix=choices["rec_mix"], keep_parts=True,
                fmt=choices["rec_format"], project=choices["rec_project"], sample_rate=E.SR, bpm=rec.bpm,
                convert=E.convert_wav, ableton_template=E.resource_path("assets", "ableton-live11-template.als"),
                log=E.log, zip_copy=choices.get("rec_zip", False),
                progress=lambda f: self.bridge.save_progress.emit(shown, f))
            self.bridge.save_progress.emit(shown, -1.0)
            self.bridge.saved.emit(f"Saved “{export.safe_name(name)}” ({len(paths)} files) in {folder}"
                                   + (f" · {error}" if error else ""))
            self._request_sheet(paths, choices, *meta)
            if paths:
                self.bridge.saved_paths.emit(paths)

        threading.Thread(target=finish, daemon=True).start()

    # -- recording ------------------------------------------------------------------------
    def rec_folder(self):
        music = QStandardPaths.writableLocation(QStandardPaths.MusicLocation) or os.path.expanduser("~")
        return os.path.join(music, "Stämma")

    def _open_recordings(self):
        os.makedirs(self.rec_folder(), exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.rec_folder()))

    def _auto_changed(self, on):
        if not on and self._auto_recording and self.rec_btn.isChecked():
            self.rec_btn.setChecked(False)
        self._update_pill()

    def _update_pill(self):
        e = self.engine
        if not e.running:
            return
        if e.recorder is not None:
            secs = int(e.recorder.frames / E.SR)
            self._set_pill(f"Recording {secs // 60}:{secs % 60:02d}", RED)
        elif self.auto_btn.isChecked():
            self._set_pill("Waiting to record", ACCENT)
        else:
            self._set_pill("Listening", GREEN)

    def _auto_record(self, now):
        """Start and stop recordings by themselves when Auto is on."""
        e = self.engine
        if not (self.auto_btn.isChecked() and e.running) or self.loading or e.file_mode:
            return  # Auto record is for music coming in live, not for a song played from a file
        playing = e.last_output_loud and now - e.last_output_loud < 0.15
        rec = e.recorder
        if rec is None and playing and not self.rec_btn.isChecked():
            self._auto_recording = True
            self.rec_btn.setChecked(True)
        elif rec is not None and self._auto_recording:
            if now - e.last_output_loud > AUTO_STOP_SILENCE:  # a pause: the song has ended
                self.rec_btn.setChecked(False)
                return
            # the player says another song started (no pause between them): split there,
            # once that moment has come through Stämma
            lat = e.expected_latency()
            np_ = self.now_playing
            since = max(rec.started_at - lat + 2.0, getattr(self, "_split_change", 0.0))
            changes = np_.changes_between(since, now - lat) if np_.available else []
            if changes:
                self._split_change = max(changes)  # each change splits only once
                self.rec_btn.setChecked(False)
                self._auto_recording = True
                self.rec_btn.setChecked(True)

    def _record(self, on):
        e = self.engine
        if on:
            if not e.running:
                self.rec_btn.setChecked(False)
                return
            # everything is recorded; what to keep is chosen when it stops
            names = self.parts() + [n for n in AUX if self.cards[n].is_on()]
            parts = [(TRACKS.index(n), self.cards[n].label, n) for n in names]
            try:
                rec = e.start_recording(self.rec_folder(), parts=parts, preroll=self._auto_recording)
                rec.song = self.now_playing.at(rec.started_at - e.expected_latency() + 1.0)
            except Exception as ex:
                E.log(traceback.format_exc())
                self.rec_btn.blockSignals(True)
                self.rec_btn.setChecked(False)
                self.rec_btn.blockSignals(False)
                QMessageBox.warning(self, APP_NAME, f"Could not start recording:\n\n{ex}")
                return
            self.rec_btn.setText("Stop recording")
            self.rec_btn.setIcon(make_icon("stop", RED, 13))
            self._set_pill("Recording 0:00", RED)
        else:
            rec, e.recorder = e.recorder, None
            self._auto_recording = False
            self.rec_btn.setText("Record")
            self.rec_btn.setIcon(make_icon("rec", RED, 13))
            self._update_pill()
            if rec is None:
                return
            rec.stop()
            self._save_recording(rec)

    def rec_choices(self):
        """What to keep from a recording: the last choices in the save dialog."""
        st = self.settings
        if "rec_mix" not in st and "rec_what" in st:  # settings from before 1.9.2
            st["rec_mix"] = st["rec_what"] != "Each part"
            st["rec_parts"] = st["rec_what"] != "Mix"
            st["rec_project"] = "ableton" if st.get("rec_ableton") else ""
        return {"rec_mix": st.get("rec_mix", True), "rec_parts": st.get("rec_parts", False),
                "rec_format": st.get("rec_format", "WAV"), "rec_project": st.get("rec_project", ""),
                "rec_zip": st.get("rec_zip", False), "rec_sheet": st.get("rec_sheet", ["pdf"]),
                "rec_sheet_lyrics": st.get("rec_sheet_lyrics", True)}

    def _save_recording(self, rec, ask=True):
        """Show the save dialog for a stopped recording. It doesn't block: Stämma keeps
        playing (and Auto record keeps recording the next song) while it is open. If the
        next recording stops before it is answered, the open one is saved as it stands."""
        e = self.engine
        known = [b for b in getattr(rec, "bpms", []) if b]
        # the tempo while it was recorded, if the click knew it for at least a third of it
        bpm = float(np.median(known)) if known and len(known) >= len(rec.bpms) / 3 else None
        song = getattr(rec, "song", None)
        rec.album = export.album_folder(*song[3:5]) if song and len(song) >= 5 else ""
        artist, title = song[1:3] if song else ("", "")
        rec.meta = (artist, title, song[3] if song and len(song) >= 4 else "")  # for its lead sheet
        if rec.album and artist == song[4]:
            artist = ""  # the album folder already says who it is (kept on compilations)
        name = export.default_name(rec.stamp, bpm, artist, title)
        self._settle_pending()
        dlg = SaveDialog(self, name, rec.frames / E.SR, len(rec.parts), self.rec_choices(),
                         auto=self.auto_btn.isChecked(), album=rec.album)
        dlg.auto_saved = False
        dlg.setWindowModality(Qt.NonModal)
        self._pending = (dlg, rec, name, bpm)

        def done(result):
            if getattr(self, "_pending", None) and self._pending[0] is dlg:
                self._pending = None
            if result == QDialog.Accepted:
                self._write_recording(rec, dlg.name.text().strip() or name, dlg.choices(), bpm,
                                      auto=dlg.auto_saved)
            else:
                rec.discard()
                self._set_status("Recording thrown away")
            dlg.deleteLater()

        dlg.finished.connect(done)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _settle_pending(self):
        """Save a recording whose dialog is still open, with what the dialog shows now."""
        p = getattr(self, "_pending", None)
        if p:
            dlg = p[0]
            dlg.auto_saved = True
            dlg.accept()  # done() saves it

    def _write_recording(self, rec, name, choices, bpm, auto=False):
        self.settings.update(choices)
        self._save_settings()
        import time
        self._sticky_until = time.monotonic() + 60
        self._set_status("Saving the recording…")
        shown = export.safe_name(name)
        self.bridge.save_progress.emit(shown, 0.0)
        folder = self.rec_folder()
        if getattr(rec, "album", ""):  # songs from the same album together
            folder = os.path.join(folder, rec.album)
        labels = self._labels()

        def finish():
            paths, error = export.save(
                rec, folder, name, keep_mix=choices["rec_mix"], keep_parts=choices["rec_parts"],
                fmt=choices["rec_format"], project=choices["rec_project"], sample_rate=E.SR, bpm=bpm,
                convert=E.convert_wav, ableton_template=E.resource_path("assets", "ableton-live11-template.als"),
                log=E.log, zip_copy=choices.get("rec_zip", False),
                progress=lambda f: self.bridge.save_progress.emit(shown, f))
            self.bridge.save_progress.emit(shown, -1.0)
            secs = int(rec.frames / E.SR)
            msg = (f"{'Saved automatically' if auto else 'Saved'} “{export.safe_name(name)}” ({secs // 60}:{secs % 60:02d}, "
                   f"{len(paths)} file{'s' if len(paths) != 1 else ''}) in {folder}")
            err = error or rec.error
            if err:
                msg += " · " + err
            self.bridge.saved.emit(msg)
            self._request_sheet(paths, choices, *getattr(rec, "meta", ("", name, "")))
            self._queue_chords(paths, labels)

        threading.Thread(target=finish, daemon=True).start()

    def _saved(self, msg):
        import time
        self._sticky_until = time.monotonic() + 10  # keep the message visible for a while
        self._set_status(msg)

    def closeEvent(self, ev):
        if getattr(self, "_saving", {}):
            r = QMessageBox.question(self, APP_NAME, "A recording is still being saved. If you close "
                                     "Stämma now, it will be incomplete. Close anyway?")
            if r != QMessageBox.Yes:
                ev.ignore()
                return
        if self.chord_panel.sheet is not None:
            self.chord_panel.sheet.close()
        p = getattr(self, "_pending", None)
        if p:  # an unanswered save dialog: keep that recording as the dialog shows it
            dlg, prec, pname, pbpm = p
            self._pending = None
            c = dlg.choices()
            try:
                export.save(prec, os.path.join(self.rec_folder(), getattr(prec, "album", "")),
                            dlg.name.text().strip() or pname, c["rec_mix"],
                            c["rec_parts"], "WAV", c["rec_project"], E.SR, bpm=pbpm,
                            ableton_template=E.resource_path("assets", "ableton-live11-template.als"),
                            log=E.log)
            except Exception:
                E.log(traceback.format_exc())
            dlg.blockSignals(True)
            dlg.close()
        rec, self.engine.recorder = self.engine.recorder, None
        if rec is not None:  # closing while recording: keep it, with the last choices
            rec.stop()
            choices = self.rec_choices()
            try:
                export.save(rec, self.rec_folder(), export.default_name(rec.stamp), choices["rec_mix"],
                            choices["rec_parts"], "WAV", choices["rec_project"], E.SR,
                            ableton_template=E.resource_path("assets", "ableton-live11-template.als"),
                            log=E.log)
            except Exception:
                E.log(traceback.format_exc())
        self._save_settings()
        self.engine.stop()
        if E.LINUX:  # remove Stämma's own output again
            import linux_audio
            linux_audio.remove_sink()
        super().closeEvent(ev)


def selftest(out_file):
    """Used by the build: load the bundled model and separate a few seconds of noise."""
    import time
    try:
        t0 = time.time()
        eng = Engine()
        eng.load_model()
        x = (np.random.default_rng(1).standard_normal((E.SR * 7, 2)) * 0.1).astype(np.float32)
        y = eng.separate(x)
        eng.shifts = 2  # the High quality path, with a block that leaves room for the shifts
        y2 = eng.separate(x[: int((eng.segment - E.MAX_SHIFT) * E.SR) - 16])
        assert np.isfinite(y2).all()
        eng.shifts = 0
        import tempfile
        for fmt, proj in (("MP3", "reaper"), ("FLAC", "dawproject"), ("WAV", "ableton")):
            folder = tempfile.mkdtemp()  # the encoders and project writers are bundled
            rec = E.Recorder(folder, [(0, "Vocals", "vocals"), (1, "Bass", "bass")])
            rec.feed(x[:E.SR], np.zeros((E.SR, len(E.TRACKS), 2), np.float32))
            rec.stop()
            paths, err = export.save(rec, folder, "Test", True, True, fmt, proj, E.SR, bpm=120,
                                     convert=E.convert_wav,
                                     ableton_template=E.resource_path("assets", "ableton-live11-template.als"))
            assert not err and len(paths) == 4 and paths[0].endswith(fmt.lower()), (err, paths)
        # the voice: its words are bundled and say a chord in time
        assert sorted(voicemod.available()) == ["en_female", "en_male", "sv_female", "sv_male"], voicemod.available()
        v = voicemod.Voice(E.SR)
        v.configure("sv", "male", "Chatty")

        class _Grid:
            period, meter, downbeat_k = E.SR * 0.5, 4, 0
            beat_pos = staticmethod(lambda k: k * E.SR * 0.5)
            beat_number = staticmethod(lambda p_: int(round(p_ / (E.SR * 0.5))))
        tl_ = [(int(i * 2 * E.SR), int((i + 1) * 2 * E.SR), c)
               for i, c in enumerate([(0, "", None), (7, "", None), (9, "m", None), (5, "", None)] * 4)]
        said = v.render(0, 8 * E.SR, tl_, _Grid(), harmony.MIXED)
        assert np.abs(said).max() > 0.1, "the voice is silent"
        # the export: every format, the PDF with the music font (Qt draws it)
        if QApplication.instance() is None:
            if ON_LINUX and not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
                os.environ["QT_QPA_PLATFORM"] = "offscreen"
            _app = QApplication(sys.argv[:1])  # noqa: F841 (kept alive for the drawing)
        import songexport
        bars_ = [(i * 2.0, i * 2.0 + 2, [(c, 0, 4)]) for i, (_, _, c) in enumerate(tl_)]
        lead = songexport.Lead("Test", "Stämma", (0, False), 120, 4, bars_, harmony.sections(bars_),
                               [(0.5, "A line to sing"), (8.5, "Another one")], True)
        songexport.apply_fixes(lead, [(i["bar"], i["chord"], i["fix"]) for i in songexport.check_chords(lead)])
        folder = tempfile.mkdtemp()
        songexport.to_pdf(lead, os.path.join(folder, "t.pdf"), "both")
        songexport.to_gp5(lead, os.path.join(folder, "t.gp5"))
        assert "<harmony>" in songexport.to_musicxml(lead) and "[C]" in songexport.to_chordpro(lead)
        assert os.path.getsize(os.path.join(folder, "t.pdf")) > 5000
        import pdfsheet
        assert pdfsheet._music_font(), "the music font is missing"
        import soundfile  # splitting a music file, with its tags read (mutagen)
        src = os.path.join(tempfile.mkdtemp(), "01 - Test.flac")
        soundfile.write(src, x, E.SR)
        assert songfile.song_info(src)[1] == "Test"
        rec = songfile.split_file(eng, src, [(4, "Drums", "drums")], tempfile.mkdtemp())
        assert rec.frames == len(x), rec.frames
        rec.discard()
        # chords: the AI model and the live chord finder find C major, then A minor
        t = np.arange(E.SR * 4) / E.SR
        tone = lambda f: sum(np.sin(2 * np.pi * f * h * t) / h ** 1.3 for h in range(1, 6))
        chord = lambda notes: sum(tone(440 * 2 ** ((m - 69) / 12)) for m in notes)
        keys_part = np.concatenate([chord([60, 64, 67]), chord([57, 60, 64])]).astype(np.float32) * 0.05
        bass_part = np.concatenate([tone(65.41), tone(55.0)]).astype(np.float32) * 0.2
        song = {"piano": keys_part, "bass": bass_part}
        assert harmony.model_available(), "the chord model is missing"
        got = [lab for _, _, lab in harmony.analyse(song, E.SR)["chords"]]
        assert "C:maj" in got and "A:min" in got, got
        quick = [harmony.name(c) for _, _, c in harmony.quick_song_chords(song, E.SR)["chords"]]
        assert "C" in quick and "Am" in quick, quick
        # beats: the bundled beat model (both sizes, half-precision weights) hears a steady
        # 120 BPM drum and finds its beats half a second apart
        import beats
        assert beats.available(), "the beat model is missing"
        tt = np.arange(E.SR * 12) / E.SR
        kick = (np.sin(2 * np.pi * 60 * tt) * np.exp(-(tt % 0.5) * 30)).astype(np.float32)
        hat = (np.random.default_rng(2).standard_normal(len(tt)) * np.exp(-((tt + 0.25) % 0.5) * 60) * 0.3).astype(np.float32)
        for size in ("small0", "final0"):
            bt, _ = beats.BeatFinder("cpu", size).find(kick + hat, E.SR)
            gap = float(np.median(np.diff(bt))) / E.SR if len(bt) > 3 else 0
            assert 0.45 < gap < 0.55 or 0.9 < gap < 1.1, (size, "beats", bt[:8])
        if sys.platform == "win32":  # song names from Windows' media controls are bundled
            assert media.NowPlaying(log=lambda m: None).available, "winrt is missing"
        if ON_LINUX:
            import jeepney  # noqa: F401  song names over D-Bus are bundled
            import linux_audio
            app = os.environ.get("STAMMA_TEST_APP")
            if app:  # the build plays music from a test app: listen to it live
                assert linux_audio.available(), "no PipeWire/PulseAudio"
                ins, outs, default_out = E.list_devices()
                assert app in [n for _, n in ins], ("app not found", ins)
                eng.start(ins[0][0], outs[0][0], 3.0, listen_app=app, play_on=default_out)
                t1 = time.time()
                while time.time() - t1 < 90 and not eng.last_output_sound:
                    time.sleep(0.5)
                heard_in, heard_out = eng.last_input_sound > 0, eng.last_output_sound > 0
                moved = [s for n, _, s in linux_audio.playing_apps() if n == app]
                eng.stop()
                back = [s for n, _, s in linux_audio.playing_apps() if n == app]
                linux_audio.remove_sink()
                assert heard_in and heard_out, ("live listening", heard_in, heard_out)
                assert moved != back, ("app was not moved and back", moved, back)
                msg_live = f" live={time.time() - t1:.0f}s"
        voc = E.split_vocals(y[:, 0])
        assert np.allclose(voc.sum(axis=1), y[:, 0], atol=1e-4)
        parts = E.split_guitar(y[:, 3])
        assert parts.shape == (E.SR * 7, 3, 2) and np.allclose(parts.sum(axis=1), y[:, 3], atol=1e-4)
        msg = (f"ok device={eng.device} shape={y.shape} finite={bool(np.isfinite(y).all())} "
               f"seconds={time.time() - t0:.1f}")
        msg += locals().get("msg_live", "")
        # a lead sheet straight from a song folder (as after a split): its beats and chords
        import json as _json
        sheet_dir = tempfile.mkdtemp()
        with open(os.path.join(sheet_dir, "beats.json"), "w") as f:
            _json.dump({"version": 1, "model": "test", "beats": [i * 0.5 for i in range(129)],
                        "downbeats": [i * 2.0 for i in range(33)]}, f)
        harmony.save(sheet_dir, {"chords": [(i * 4.0, i * 4.0 + 4, ["C:maj", "A:min", "F:maj", "G:maj"][i % 4])
                                           for i in range(16)], "keys": [(0.0, 0, False)]})
        made, failed, _ = leadsheet.make(sheet_dir, None, E.SR, "Test", "Stämma", fmts=("pdf", "gp5", "musicxml", "cho"),
                                         lyrics=False, log=E.log)
        assert len(made) == 4 and not failed, (made, failed)
        # the song's parts: the naming, and in the graphics-card build what the AI model needs
        assert [k for _, k, _ in songform.to_parts([(0, 0, "intro"), (5, 0, "verse"), (20, 0, "verse"),
                                                    (40, 0, "chorus"), (60, 0, "silence")])] == ["Intro", "Verse", "Chorus"]
        import importlib.util
        if importlib.util.find_spec("muq") is not None:
            import transformers.models.wav2vec2_conformer.modeling_wav2vec2_conformer  # noqa: F401
            import x_transformers, omegaconf, einops, torchaudio, scipy.signal  # noqa: F401,E401
            songform._light_imports()
            songform._patch_attention()
            msg += f" songform={'ready' if songform.available() else 'no-cuda'}"
        code = 0 if y.shape == (E.SR * 7, len(STEMS), 2) and np.isfinite(y).all() else 1
    except Exception:
        msg, code = "fail\n" + traceback.format_exc(), 1
    with open(out_file, "w", encoding="utf-8") as f:
        f.write(msg + "\n")
    return code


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


def main():
    for name in ("stdout", "stderr"):  # the windowed app has no console: progress bars and
        if getattr(sys, name) is None:  # prints of the libraries go nowhere instead of failing
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
    if len(sys.argv) >= 3 and sys.argv[1] == "--selftest":
        return selftest(sys.argv[2])
    if sys.platform == "win32":
        try:  # own taskbar icon instead of Python's
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("JonSolberg.Stamma")
        except Exception:
            pass
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    apply_theme(app)
    if ON_LINUX:  # the desktop's own font; the .desktop file gives the window its icon
        app.setDesktopFileName("stamma")
        app.setWindowIcon(QIcon(E.resource_path("assets", "icon.png")))
    else:
        f = QFont("Segoe UI Variable Text")
        f.setPointSizeF(9.5)
        app.setFont(f)
    try:
        w = MainWindow()
    except Exception as e:
        E.log(traceback.format_exc())
        QMessageBox.critical(None, APP_NAME, f"{type(e).__name__}: {e}")
        return 1
    w.show()
    return app.exec()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        E.log(traceback.format_exc())
        raise
