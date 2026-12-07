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
import threading
import traceback

import numpy as np
from PySide6.QtCore import Qt, QTimer, QObject, Signal, QUrl, QRectF
from PySide6.QtGui import (QColor, QPainter, QLinearGradient, QIcon, QFont,
                           QDesktopServices, QKeySequence, QShortcut, QPen, QPainterPath)
from PySide6.QtWidgets import (QApplication, QWidget, QLabel, QPushButton, QSlider,
                               QComboBox, QHBoxLayout, QVBoxLayout, QGridLayout, QFrame,
                               QMessageBox, QSizePolicy)

import engine as E
from engine import (Engine, STEMS, GUITAR_SPLIT, TRACKS, LATENCY_PRESETS, QUALITY_PRESETS,
                    APP_NAME, APP_VERSION)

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
}
BG = "#14161A"
CARD = "#1D2026"
CARD_HI = "#252932"
LINE = "#2E333C"
TEXT = "#ECEEF2"
MUTED = "#8B93A1"
ACCENT = "#F2A93B"

DELAY_LABELS = {  # short label -> preset key in engine
    "Low · about 3 s": "Low (about 3 s)",
    "Normal · about 5 s": "Normal (about 5 s)",
    "Safe · about 8 s": "Safe (about 8 s)",
}

VBCABLE_URL = "https://vb-audio.com/Cable/"
MIXER_URI = "ms-settings:apps-volume"

QSS = f"""
* {{ font-family: "Segoe UI", "Inter", sans-serif; color: {TEXT}; }}
QWidget#root {{ background: {BG}; }}
QLabel#title {{ font-size: 22px; font-weight: 600; }}
QLabel#subtitle, QLabel#hint, QLabel#field {{ color: {MUTED}; font-size: 12px; }}
QLabel#status {{ color: {MUTED}; font-size: 12px; }}
QFrame#card {{ background: {CARD}; border-radius: 14px; }}
QFrame#panel {{ background: {CARD}; border-radius: 14px; }}
QFrame#banner {{ background: #2B2418; border: 1px solid #5A4520; border-radius: 12px; }}
QLabel#bannerText {{ color: #F5D9A8; font-size: 12px; }}
QFrame#notice {{ background: rgba(14, 16, 20, 235); border: 1px solid #3A404C; border-radius: 14px; }}
QLabel#noticeTitle {{ font-size: 15px; font-weight: 600; background: transparent; }}
QLabel#noticeText {{ color: {MUTED}; font-size: 12px; background: transparent; }}
QPushButton {{
    background: {CARD_HI}; border: 1px solid {LINE}; border-radius: 9px;
    padding: 7px 14px; font-size: 12px; font-weight: 600;
}}
QPushButton:hover {{ background: #2E333D; }}
QPushButton:pressed {{ background: #353B47; }}
QPushButton:disabled {{ color: #5d6470; }}
QPushButton#start {{
    background: {ACCENT}; color: #1A1306; border: none; border-radius: 22px;
    font-size: 15px; font-weight: 700; padding: 0 28px; min-height: 44px;
}}
QPushButton#start:hover {{ background: #F7B957; }}
QPushButton#start[running="true"] {{ background: #3A3F4A; color: {TEXT}; }}
QPushButton#start[running="true"]:hover {{ background: #454B57; }}
QPushButton#link {{ background: transparent; border: none; color: {ACCENT}; padding: 2px 4px; }}
QPushButton#link:hover {{ text-decoration: underline; }}
QPushButton#original:checked {{ background: {TEXT}; color: {BG}; border-color: {TEXT}; }}
QComboBox {{
    background: {CARD_HI}; border: 1px solid {LINE}; border-radius: 9px;
    padding: 6px 10px; font-size: 12px; min-width: 150px;
}}
QComboBox:hover {{ border-color: #474E5B; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{
    background: {CARD_HI}; border: 1px solid {LINE}; selection-background-color: #3A404C;
    outline: none; padding: 4px;
}}
QSlider::groove:vertical {{ background: #2A2E36; width: 6px; border-radius: 3px; }}
QSlider::handle:vertical {{
    background: {TEXT}; height: 18px; width: 18px; margin: 0 -6px; border-radius: 9px;
}}
QSlider::handle:vertical:hover {{ background: #ffffff; }}
QMessageBox {{ background: {CARD}; }}
"""


# ---------------------------------------------------------------------------
# Widgets
# ---------------------------------------------------------------------------

class Meter(QWidget):
    """Vertical level meter in the stem's colour."""

    def __init__(self, color):
        super().__init__()
        self.color = QColor(color)
        self.level = 0.0
        self.peak = 0.0
        self.active = True
        self.setFixedWidth(10)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)

    def set_level(self, rms):
        # map RMS to a 0..1 scale over roughly -54..0 dBFS
        db = 20 * np.log10(max(float(rms), 1e-6))
        v = min(max((db + 54) / 54, 0.0), 1.0)
        self.level = max(v, self.level * 0.82)
        self.peak = max(v, self.peak - 0.012)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        path = QPainterPath()
        path.addRoundedRect(r, 5, 5)
        p.fillPath(path, QColor("#2A2E36"))
        h = r.height() * self.level
        if h > 1:
            c = QColor(self.color)
            if not self.active:
                c.setAlpha(70)
            g = QLinearGradient(0, r.bottom(), 0, r.top())
            c2 = QColor(c)
            c2.setAlpha(int(c.alpha() * 0.55))
            g.setColorAt(0, c2)
            g.setColorAt(1, c)
            bar = QPainterPath()
            bar.addRoundedRect(QRectF(r.left(), r.bottom() - h, r.width(), h), 5, 5)
            p.fillPath(bar, g)
        if self.peak > 0.02:
            y = r.bottom() - r.height() * self.peak
            c = QColor(self.color)
            c.setAlpha(200 if self.active else 70)
            p.fillRect(QRectF(r.left(), y, r.width(), 2), c)


class Logo(QWidget):
    """Six coloured bars – one per instrument."""

    def __init__(self, size=34):
        super().__init__()
        self.setFixedSize(size, size)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        heights = [0.55, 0.85, 0.65, 1.0, 0.7, 0.45]
        bw = w / 6 * 0.68
        gap = (w - 6 * bw) / 5
        for i, (name, _, _) in enumerate(STEMS):
            bh = h * heights[i]
            path = QPainterPath()
            path.addRoundedRect(QRectF(i * (bw + gap), (h - bh) / 2, bw, bh), bw / 2, bw / 2)
            p.fillPath(path, QColor(STEM_COLORS[name]))


class StemCard(QFrame):
    """A mixer channel: name, meter, volume, on/off and solo."""

    def __init__(self, name, label, key, on_change, on_solo):
        super().__init__()
        self.setObjectName("card")
        self.name = name
        self.color = STEM_COLORS[name]
        self.on_change = on_change

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 14, 12, 12)
        lay.setSpacing(10)

        head = QHBoxLayout()
        dot = QLabel()
        dot.setFixedSize(10, 10)
        dot.setStyleSheet(f"background:{self.color}; border-radius:5px;")
        self.title = QLabel(label)
        self.title.setStyleSheet("font-size:14px; font-weight:600;")
        keyl = QLabel(key)
        keyl.setObjectName("hint")
        keyl.setToolTip(f"Press {key} to turn {label} on or off")
        head.addWidget(dot)
        head.addSpacing(4)
        head.addWidget(self.title)
        head.addStretch()
        head.addWidget(keyl)
        lay.addLayout(head)

        mid = QHBoxLayout()
        mid.setSpacing(12)
        mid.addStretch()
        self.meter = Meter(self.color)
        self.slider = QSlider(Qt.Vertical)
        self.slider.setRange(0, 150)
        self.slider.setValue(100)
        self.slider.setMinimumHeight(170)
        self.slider.setToolTip("Volume (double-click to reset to 100 %)")
        self.slider.valueChanged.connect(self._slider_moved)
        self.slider.mouseDoubleClickEvent = lambda e: self.slider.setValue(100)
        mid.addWidget(self.meter)
        mid.addWidget(self.slider)
        mid.addStretch()
        lay.addLayout(mid, 1)

        self.pct = QLabel("100 %")
        self.pct.setAlignment(Qt.AlignCenter)
        self.pct.setObjectName("hint")
        lay.addWidget(self.pct)

        self.toggle = QPushButton("On")
        self.toggle.setCheckable(True)
        self.toggle.setChecked(True)
        self.toggle.setCursor(Qt.PointingHandCursor)
        self.toggle.toggled.connect(self._toggled)
        self.solo_btn = QPushButton("Solo")
        self.solo_btn.setCursor(Qt.PointingHandCursor)
        self.solo_btn.clicked.connect(lambda: on_solo(name))
        lay.addWidget(self.toggle)
        lay.addWidget(self.solo_btn)
        self._style_toggle()

    def _style_toggle(self):
        on = self.toggle.isChecked()
        self.toggle.setText("On" if on else "Off")
        if on:
            self.toggle.setStyleSheet(
                f"QPushButton {{ background:{self.color}; color:#14161A; border:none; }}"
                f"QPushButton:hover {{ background:{QColor(self.color).lighter(112).name()}; }}")
        else:
            self.toggle.setStyleSheet("")
        self.meter.active = on
        fill = self.color if on else "#4A505B"
        self.slider.setStyleSheet(
            f"QSlider::sub-page:vertical {{ background:#2A2E36; border-radius:3px; }}"
            f"QSlider::add-page:vertical {{ background:{fill}; border-radius:3px; }}")
        self.title.setStyleSheet("font-size:14px; font-weight:600;" +
                                 ("" if on else f"color:{MUTED};"))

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


class Bridge(QObject):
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
        self.bridge = Bridge()
        self.bridge.status.connect(self._set_status)
        self.bridge.started.connect(self._started)
        self.bridge.failed.connect(self._failed)
        self.settings = self._load_settings()
        self.loading = False
        self._load_text = "Loading the AI model…"

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 16)
        root.setSpacing(14)

        # -- header -----------------------------------------------------------
        head = QHBoxLayout()
        head.setSpacing(12)
        head.addWidget(Logo())
        tbox = QVBoxLayout()
        tbox.setSpacing(0)
        t = QLabel(APP_NAME)
        t.setObjectName("title")
        st = QLabel("Hear each instrument in any song on your PC")
        st.setObjectName("subtitle")
        tbox.addWidget(t)
        tbox.addWidget(st)
        head.addLayout(tbox)
        head.addStretch()
        self.start_btn = QPushButton("Start")
        self.start_btn.setObjectName("start")
        self.start_btn.setCursor(Qt.PointingHandCursor)
        self.start_btn.setMinimumWidth(130)
        self.start_btn.clicked.connect(self.toggle)
        head.addWidget(self.start_btn)
        root.addLayout(head)

        # -- setup banner (only when no virtual cable is found) -----------------
        self.banner = QFrame()
        self.banner.setObjectName("banner")
        bl = QHBoxLayout(self.banner)
        bl.setContentsMargins(14, 10, 10, 10)
        btxt = QLabel("Stämma listens to your music through the free VB-CABLE virtual audio "
                      "cable, which isn't installed yet. Install it, restart Windows and "
                      "open Stämma again.")
        btxt.setObjectName("bannerText")
        btxt.setWordWrap(True)
        bget = QPushButton("Get VB-CABLE")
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
        for name, label, key in channels:
            c = StemCard(name, label, key, self.update_gains, self.solo)
            c.set_on(bool(saved_on.get(name, True)))
            c.slider.blockSignals(True)
            c.slider.setValue(int(saved_vol.get(name, 100)))
            c.pct.setText(f"{c.slider.value()} %")
            c.slider.blockSignals(False)
            self.cards[name] = c
            grid.addWidget(c)
            if key:
                QShortcut(QKeySequence(key), self, activated=lambda n=name: self._key_toggle(n))
        for n, _ in GUITAR_SPLIT:
            self.cards[n].setToolTip({"guitar_l": "Guitar on the left of the mix",
                                      "guitar_c": "Guitar in the centre of the mix – often the lead",
                                      "guitar_r": "Guitar on the right of the mix"}[n])
        self.mixer_area = QWidget()
        self.mixer_area.setLayout(grid)
        grid.setContentsMargins(0, 0, 0, 0)
        self.notice = Notice(self.mixer_area)
        self.mixer_area.resizeEvent = lambda e: self.notice.reposition()
        root.addWidget(self.mixer_area, 1)

        # -- quick buttons -----------------------------------------------------------
        quick = QHBoxLayout()
        quick.setSpacing(8)
        for text, cmd, tip in (("All", self.all_on, "Hear every part (A)"),
                               ("None", self.all_off, "Turn every part off")):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(cmd)
            quick.addWidget(b)
        self.split_btn = QPushButton("Split guitar L / C / R")
        self.split_btn.setObjectName("original")
        self.split_btn.setCheckable(True)
        self.split_btn.setCursor(Qt.PointingHandCursor)
        self.split_btn.setToolTip("Split the guitar by where it sits in the mix: left, centre and right.\n"
                                  "With two guitarists the rhythm guitar is often on the sides and the "
                                  "lead in the centre. (G)")
        self.split_btn.setChecked(bool(self.settings.get("split_guitar", False)))
        self.split_btn.toggled.connect(self._split_changed)
        quick.addSpacing(8)
        quick.addWidget(self.split_btn)
        quick.addStretch()
        self.orig_btn = QPushButton("Original")
        self.orig_btn.setObjectName("original")
        self.orig_btn.setCheckable(True)
        self.orig_btn.setCursor(Qt.PointingHandCursor)
        self.orig_btn.setToolTip("Hear the unprocessed music for comparison (O)")
        self.orig_btn.toggled.connect(lambda _: self.update_gains())
        quick.addWidget(self.orig_btn)
        root.addLayout(quick)
        QShortcut(QKeySequence("A"), self, activated=self.all_on)
        QShortcut(QKeySequence("O"), self, activated=self.orig_btn.toggle)
        QShortcut(QKeySequence("G"), self, activated=self.split_btn.toggle)
        QShortcut(QKeySequence("Space"), self, activated=self.toggle)

        # -- settings panel ----------------------------------------------------------
        panel = QFrame()
        panel.setObjectName("panel")
        pl = QGridLayout(panel)
        pl.setContentsMargins(16, 12, 16, 12)
        pl.setHorizontalSpacing(14)
        pl.setVerticalSpacing(4)
        self.in_box = DeviceCombo(self._refresh_devices)
        self.out_box = DeviceCombo(self._refresh_devices)
        self.delay_box = QComboBox()
        self.quality_box = QComboBox()
        for col, (lbl, box) in enumerate((("Listen to", self.in_box),
                                          ("Play on", self.out_box),
                                          ("Delay", self.delay_box),
                                          ("Quality", self.quality_box))):
            l = QLabel(lbl)
            l.setObjectName("field")
            pl.addWidget(l, 0, col)
            pl.addWidget(box, 1, col)
            box.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.delay_box.addItems(list(DELAY_LABELS))
        self.delay_box.setToolTip("Shorter delay needs a faster computer")
        self.quality_box.addItems(list(QUALITY_PRESETS))
        self.quality_box.setToolTip("High runs the AI twice on each block and averages the results:\n"
                                    "a little less bleed between the parts, but twice the work.\n"
                                    "Meant for computers with an NVIDIA graphics card.")
        self.quality_box.setCurrentText(self.settings.get("quality", "Standard")
                                        if self.settings.get("quality") in QUALITY_PRESETS else "Standard")
        mixer = QPushButton("Volume mixer")
        mixer.setToolTip("Open the Windows volume mixer to send an app's sound to CABLE Input")
        mixer.setCursor(Qt.PointingHandCursor)
        mixer.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(MIXER_URI)))
        pl.addWidget(mixer, 1, 4)
        pl.setColumnStretch(0, 3)
        pl.setColumnStretch(1, 3)
        pl.setColumnStretch(2, 2)
        pl.setColumnStretch(3, 1)
        root.addWidget(panel)

        # -- status --------------------------------------------------------------------
        sb = QHBoxLayout()
        self.status = QLabel()
        self.status.setObjectName("status")
        self.status.setWordWrap(True)
        about = QPushButton(f"v{APP_VERSION} · Help")
        about.setObjectName("link")
        about.setCursor(Qt.PointingHandCursor)
        about.clicked.connect(lambda: QDesktopServices.openUrl(
            QUrl("https://github.com/jonsolberg/stamma#usage")))
        sb.addWidget(self.status, 1)
        sb.addWidget(about)
        root.addLayout(sb)

        self._fill_devices()
        saved_delay = self.settings.get("latency")
        for short, key in DELAY_LABELS.items():
            if key == saved_delay:
                self.delay_box.setCurrentText(short)
                break
        else:
            self.delay_box.setCurrentText("Normal · about 5 s")

        self.update_gains()
        self.meter_timer = QTimer(self, interval=33, timeout=self._update_meters)
        self.meter_timer.start()
        self.status_timer = QTimer(self, interval=500, timeout=self._poll)
        self.status_timer.start()
        self.resize(920, 700)
        self.setMinimumSize(800, 640)
        self._show_split()

    # -- devices --------------------------------------------------------------------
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
        for box, items, cur in ((self.in_box, self.inputs, cur_in), (self.out_box, self.outputs, cur_out)):
            names = [n for _, n in items]
            box.blockSignals(True)
            box.clear()
            box.addItems(names)
            if cur in names:
                box.setCurrentText(cur)
            box.blockSignals(False)
        self.banner.setVisible(not any("CABLE Output" in n for _, n in self.inputs))
        return True

    def _fill_devices(self):
        try:
            self.inputs, self.outputs, default_out = E.list_devices()
        except Exception as e:
            E.log(traceback.format_exc())
            self.inputs, self.outputs, default_out = [], [], None
            self._set_status(f"Could not list sound devices: {e}")
        in_names = [n for _, n in self.inputs]
        out_names = [n for _, n in self.outputs]
        self.in_box.addItems(in_names)
        self.out_box.addItems(out_names)
        cable = next((n for n in in_names if "CABLE Output" in n), None)
        s_in, s_out = self.settings.get("input"), self.settings.get("output")
        if s_in in in_names:
            self.in_box.setCurrentText(s_in)
        elif cable:
            self.in_box.setCurrentText(cable)
        if s_out in out_names:
            self.out_box.setCurrentText(s_out)
        elif default_out in out_names:
            self.out_box.setCurrentText(default_out)
        self.banner.setVisible(cable is None)
        if cable:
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
            "quality": self.quality_box.currentText(),
        }
        try:
            os.makedirs(E.SETTINGS_DIR, exist_ok=True)
            with open(E.SETTINGS_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
        except OSError:
            pass

    # -- mixing ---------------------------------------------------------------------------
    def _split_names(self):
        return [n for n, _ in GUITAR_SPLIT]

    def visible(self):
        """The channels shown in the mixer right now."""
        split = self.split_btn.isChecked()
        hidden = ["guitar"] if split else self._split_names()
        return [n for n in self.cards if n not in hidden]

    def _show_split(self):
        split = self.split_btn.isChecked()
        self.cards["guitar"].setVisible(not split)
        for n in self._split_names():
            self.cards[n].setVisible(split)
        # eight channels need a wider window than six
        self.setMinimumWidth(1080 if split else 800)
        if split and self.width() < 1140:
            self.resize(1140, self.height())

    def _split_changed(self, split):
        # carry the guitar's on/off over to the channels that take its place
        if split:
            on = self.cards["guitar"].is_on()
            for n in self._split_names():
                self.cards[n].set_on(on)
        else:
            self.cards["guitar"].set_on(any(self.cards[n].is_on() for n in self._split_names()))
        self._show_split()
        self.update_gains()

    def update_gains(self):
        g = np.zeros(len(TRACKS), np.float32)
        if self.orig_btn.isChecked():
            g[-1] = 1.0
        else:
            for name in self.visible():
                g[TRACKS.index(name)] = self.cards[name].gain()
        self.engine.set_gains(g)

    def _key_toggle(self, name):
        names = self._split_names() if name == "guitar" and self.split_btn.isChecked() else [name]
        on = not any(self.cards[n].is_on() for n in names)
        for n in names:
            self.cards[n].set_on(on)
        self.update_gains()

    def solo(self, name):
        vis = self.visible()
        only_this = all(self.cards[n].is_on() == (n == name) for n in vis)
        for n in vis:
            self.cards[n].set_on(True if only_this else n == name)
        self.orig_btn.setChecked(False)
        self.update_gains()

    def all_on(self):
        for c in self.cards.values():
            c.set_on(True)
        self.orig_btn.setChecked(False)
        self.update_gains()

    def all_off(self):
        for c in self.cards.values():
            c.set_on(False)
        self.orig_btn.setChecked(False)
        self.update_gains()

    def _update_notice(self):
        import time
        e = self.engine
        if self.loading:
            self.notice.show_message("Starting…", self._load_text, None)
            return
        if not e.running:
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
                "Press play in your music app.\nIts output must be set to “CABLE Input”.",
                None)
        else:
            self.notice.hide()

    def _update_meters(self):
        self._update_notice()
        lv = self.engine.levels
        for name, c in self.cards.items():
            i = TRACKS.index(name)
            c.meter.set_level(lv[i] if i < len(lv) else 0.0)

    # -- start / stop ------------------------------------------------------------------------
    def _set_running(self, running):
        self.start_btn.setText("Stop" if running else "Start")
        self.start_btn.setProperty("running", "true" if running else "false")
        self.start_btn.style().unpolish(self.start_btn)
        self.start_btn.style().polish(self.start_btn)
        for w in (self.in_box, self.out_box, self.delay_box, self.quality_box):
            w.setEnabled(not running)

    def toggle(self):
        if self.loading:
            return
        if self.engine.running:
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
        shifts = QUALITY_PRESETS[self.quality_box.currentText()]
        self.loading = True
        self._load_text = ("Opening the sound devices…" if self.engine.model is not None
                           else "Loading the AI model…")
        self.start_btn.setEnabled(False)
        self.start_btn.setText("Starting…")

        def run():
            try:
                self.engine.load_model(self.bridge.status.emit)
                self.engine.start(in_idx, out_idx, hop, shifts)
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
        self._set_running(False)
        self._set_status("Could not start: " + msg)
        QMessageBox.critical(self, APP_NAME, "Could not start:\n\n" + msg)

    def _set_status(self, text):
        self.status.setText(text)
        if self.loading:
            self._load_text = text

    def _poll(self):
        e = self.engine
        if e.error:
            err, e.error = e.error, None
            e.stop()
            self._set_running(False)
            self._set_status("Stopped because of an error: " + err)
        elif e.running and not self.loading:
            import time
            now = time.monotonic()
            if now - e.last_output > 3:
                e.stop()
                self._set_running(False)
                msg = (f"“{self.out_box.currentText()}” stopped playing – it may have been turned "
                       "off or disconnected. Choose where to play and press Start again.")
                self._set_status(msg)
                QMessageBox.warning(self, APP_NAME, msg)
                return
            if not self.orig_btn.isChecked() and not any(self.cards[n].is_on() for n in self.visible()):
                self._set_status("All parts are off. Press All, or turn on the parts you want to hear.")
                return
            silent = now - max(e.last_input_sound, e.started_at)
            if silent > 3:
                self._set_status("No sound is coming from “" + self.in_box.currentText() + "”. "
                                 "Play some music, and in the Volume mixer set your music app's "
                                 "output to “CABLE Input”.")
                return
            dev = "graphics card" if e.device == "cuda" else "processor"
            load = int(e.load * 100)
            msg = f"Separating on the {dev} · load {load} %"
            if e.shifts:
                msg += " · high quality"
            if load > 90 or e.skips:
                msg += " · Too slow for this delay. Stop, choose a longer delay and start again."
            self._set_status(msg)

    def closeEvent(self, ev):
        self._save_settings()
        self.engine.stop()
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
        parts = E.split_guitar(y[:, 3])
        assert parts.shape == (E.SR * 7, 3, 2) and np.allclose(parts.sum(axis=1), y[:, 3], atol=1e-4)
        msg = (f"ok device={eng.device} shape={y.shape} finite={bool(np.isfinite(y).all())} "
               f"seconds={time.time() - t0:.1f}")
        code = 0 if y.shape == (E.SR * 7, len(STEMS), 2) and np.isfinite(y).all() else 1
    except Exception:
        msg, code = "fail\n" + traceback.format_exc(), 1
    with open(out_file, "w", encoding="utf-8") as f:
        f.write(msg + "\n")
    return code


def main():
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
    app.setStyleSheet(QSS)
    app.setFont(QFont("Segoe UI", 10))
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
