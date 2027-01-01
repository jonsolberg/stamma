"""
Stämma – chord pictures: the chord lane, guitar shapes, piano keys and the circle of fifths.

Copyright (C) 2026 Jon Solberg. GNU GPL v3 or later; see LICENSE.
"""

from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import (QColor, QPainter, QFont, QPen, QPainterPath)
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QDialog)

import engine as E
import harmony
from ui_theme import ACCENT, BG2, CARD, CARD_HI, DIM, LINE, LINE_HI, MUTED, TEXT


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


class ChordShape(QWidget):
    """A small guitar chord box: six strings, the frets to hold, x for strings not played,
    o for open strings, and the barre. With a capo: the shape played above it, the capo drawn
    as the nut and its fret written beside the box."""
    W, H = 106, 80

    def __init__(self):
        super().__init__()
        self.shape = None
        self.capo = 0
        self.setFixedSize(self.W, self.H)

    def set_chord(self, chord, capo=0):
        shape = harmony.guitar_shape(chord, capo)
        capo = capo if shape else 0
        if shape != self.shape or capo != self.capo:
            self.shape, self.capo = shape, capo
            frets = "" if shape is None else " ".join("x" if f < 0 else str(f) for f in shape[0])
            tip = "" if shape is None else f"Guitar, low E to high E: {frets}"
            if shape is not None and capo:
                tip = (f"With a capo on fret {capo}: play it as {harmony.name(harmony.capo_chord(chord, capo))} "
                       f"(frets counted from the capo, low E to high E: {frets})")
            self.setToolTip(tip)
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
        right = QRectF(xs[-1] + 9, y0, self.W - xs[-1] - 9, dy)  # beside the box
        if base == 1:  # the nut – or the capo, a thicker bar in the accent colour
            p.setPen(QPen(QColor(TEXT if self.capo else MUTED), 5 if self.capo else 3))  # not the barre's colour
            p.drawLine(QPointF(xs[0] - (3 if self.capo else 0), y0 - 1.5),
                       QPointF(xs[-1] + (3 if self.capo else 0), y0 - 1.5))
        else:
            p.setPen(QColor(TEXT))
            f = p.font(); f.setPixelSize(13); f.setBold(True); p.setFont(f)
            p.drawText(right.translated(0, dy if self.capo else 0), Qt.AlignLeft | Qt.AlignVCenter, f"{base}fr")
        if self.capo:
            p.setPen(QColor(ACCENT))
            f = p.font(); f.setPixelSize(11); f.setBold(True); p.setFont(f)
            p.drawText(right.adjusted(0, -dy * 0.35, 0, dy * 0.35), Qt.AlignLeft | Qt.AlignTop, f"Capo\n{self.capo}")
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
