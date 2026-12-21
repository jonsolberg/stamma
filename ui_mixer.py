"""
Stämma – the mixer: a card with a fader and meter for each part, the click and the voice.

Copyright (C) 2026 Jon Solberg. GNU GPL v3 or later; see LICENSE.
"""
import time

import numpy as np
from PySide6.QtCore import Qt, Signal, QRectF, QPointF, QSize
from PySide6.QtGui import (QColor, QPainter, QLinearGradient, QPen, QPainterPath)
from PySide6.QtWidgets import (QWidget, QLabel, QPushButton, QDoubleSpinBox, QComboBox,
                               QHBoxLayout, QVBoxLayout, QFrame, QSizePolicy)

import voice as voicemod
from engine import STEMS
from ui_theme import ACCENT, CARD_HI, DIM, GREEN, MUTED, RED, STEM_COLORS, TEXT, make_icon, rgba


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
        keyl = QLabel(key, self)  # a parent from the start: shown without one, it would flash up as a window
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
        self.button = QPushButton(self)
        self.button.setCursor(Qt.PointingHandCursor)
        self.button.clicked.connect(lambda: self._on_button and self._on_button())
        self._on_button = None
        lay.addWidget(self.title)
        lay.addWidget(self.text)
        lay.addSpacing(4)
        lay.addWidget(self.bar)
        lay.addWidget(self.button, 0, Qt.AlignCenter)
        self.button.hide()
        self.setFixedWidth(420)
        self.hide()

    def show_message(self, title, text, progress=None, button=None):
        """progress: 0..1, or None for a moving 'busy' bar. button: (label, function) or None."""
        if self.title.text() != title:
            self.title.setText(title)
        if self.text.text() != text:
            self.text.setText(text)
            self.text.setVisible(bool(text))
        self.bar.set_value(progress)
        self._on_button = button[1] if button else None
        if button and self.button.text() != button[0]:
            self.button.setText(button[0])
        if self.button.isHidden() == bool(button):
            self.button.setVisible(bool(button))
            self.setAttribute(Qt.WA_TransparentForMouseEvents, not button)  # clicks go through it, except with a button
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
