"""
Stämma – the chord sheet: the song bar by bar with its parts, the chord shapes and the
scales to solo with on the guitar neck.

Copyright (C) 2026 Jon Solberg. GNU GPL v3 or later; see LICENSE.
"""
import os
import time

import numpy as np
from PySide6.QtCore import Qt, QEvent, QPropertyAnimation, QEasingCurve, QAbstractAnimation, QRectF, QPointF
from PySide6.QtGui import (QColor, QPainter, QFont, QPen)
from PySide6.QtWidgets import (QWidget, QLabel, QPushButton, QComboBox, QHBoxLayout,
                               QVBoxLayout, QFrame, QMessageBox, QScrollArea, QSplitter)

import engine as E
import harmony
import songexport
import songform
from engine import (TRACKS, APP_NAME)
from ui_theme import (ACCENT, BG, BLUE_NOTE, CARD, CARD_HI, DIM, LINE, LINE_HI, MINOR_SCALES, MUTED,
                     POS_COLORS, TEXT, rgba)
from ui_dialogs import ExportDialog
from ui_chords import ChordShape, PianoKeys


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
        crow.addWidget(panel.capo_button())  # the capo: one setting, shown in both places
        self.export_btn = QPushButton("Export…")
        self.export_btn.setCursor(Qt.PointingHandCursor)
        self.export_btn.setToolTip("The song as a PDF lead sheet with the lyrics, MusicXML, Guitar Pro or ChordPro")
        self.export_btn.clicked.connect(self._export)
        crow.addWidget(self.export_btn)
        cl.addLayout(crow)
        panel._show_capo()  # the capo button shown or not, now that it's placed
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
        capo = self.panel.capo if mode != "piano" else 0
        groups = {}  # shape -> chords, in the order they first come (on the piano, each chord its own)
        for c in chords:
            shape = harmony.guitar_shape(c, capo) if mode == "guitar" else None
            key = ("shape", tuple(shape[0]), shape[1]) if shape else ("chord", c)
            groups.setdefault(key, []).append(c)
        sig = [(tuple(cs), "  ·  ".join(self.label(c) for c in cs)) for cs in groups.values()]
        if sig == [(tuple(cs), n.text()) for cs, _, n in self.cards] and (mode, capo) == self._cards_mode:
            return
        self._cards_mode = (mode, capo)
        self.shapes.CH = {"guitar": 124, "piano": 112, "both": 204}[mode] + (18 if capo else 0)  # + "play as"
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
                shape.set_chord(cs[0], capo)
                if capo and shape.shape is not None:  # the chord played above the capo
                    played = QLabel("play as " + harmony.name(harmony.capo_chord(cs[0], capo), self.spell))
                    played.setObjectName("status")
                    played.setStyleSheet("background: transparent; border: none;")
                    v.addWidget(played)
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
        look = (spell, key, self.panel.numbers.isChecked(), simple, self.panel.capo, grid is not None,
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
        lead.capo = self.panel.capo if self.panel.instrument != "piano" else 0  # as the sheet shows it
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
