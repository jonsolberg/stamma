# Stämma – the PDF lead sheet: chord shapes, chords over the lyrics, and the song on staves.
# Copyright (C) 2026 Jon Solberg. GNU GPL v3 or later; see LICENSE.
#
# Drawn with Qt (QPdfWriter); the music symbols with Bravura (SIL Open Font License), in assets/fonts.

import os
import sys

from PySide6.QtCore import QMarginsF, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetricsF, QPageLayout, QPageSize, QPainter, QPdfWriter, QPen

import harmony
import songexport as SE

INK = QColor("#1B1D22")
GREY = QColor("#6B717C")
LIGHT = QColor("#C9CDD4")
ACCENT = QColor("#C0730F")  # Stämma's orange, darker for paper

W, H = 595.0, 842.0   # A4 in points
M = 48.0              # margins
_bravura = None


def _music_font():
    global _bravura
    if _bravura is None:
        base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
        fid = QFontDatabase.addApplicationFont(os.path.join(base, "assets", "fonts", "Bravura.otf"))
        fams = QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
        _bravura = fams[0] if fams else ""
    return _bravura


def text_font(wanted=None):
    """A plain font for the text that has å, ä, ö and the rest in a PDF. Windows' variable
    fonts (Segoe UI Variable, the app's own) lose those letters when Qt puts them in a PDF, so a
    classic font is used: Segoe UI, Arial, or on Ubuntu its own font or DejaVu Sans."""
    have = set(QFontDatabase.families())
    for f in ("Segoe UI", "Arial", "Ubuntu", "DejaVu Sans", "Noto Sans", "Liberation Sans", "Helvetica"):
        if f in have:
            return f
    return wanted if wanted and "Variable" not in wanted else "Helvetica"


class Sheet:
    def __init__(self, lead, path, instrument, family):
        self.lead = lead
        self.instrument = instrument
        self.family = text_font(family)
        self.pdf = QPdfWriter(path)
        self.pdf.setResolution(72)
        self.pdf.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Portrait, QMarginsF(0, 0, 0, 0)))
        self.pdf.setTitle(lead.title)
        self.pdf.setCreator("Stämma")
        self.p = QPainter(self.pdf)
        self.p.setRenderHint(QPainter.Antialiasing)
        self.p.setRenderHint(QPainter.TextAntialiasing)
        self.y = M
        self.page = 1

    def font(self, size, bold=False, italic=False):
        f = QFont(self.family)
        f.setPointSizeF(size)
        f.setBold(bold)
        f.setItalic(italic)
        return f

    def text(self, x, y, s, size, color=INK, bold=False, italic=False, align=Qt.AlignLeft, width=None):
        f = self.font(size, bold, italic)
        self.p.setFont(f)
        self.p.setPen(color)
        fm = QFontMetricsF(f)
        w = width if width is not None else fm.horizontalAdvance(s) + 2
        rx = x if align == Qt.AlignLeft else x - w if align == Qt.AlignRight else x - w / 2
        self.p.drawText(QRectF(rx, y, w, fm.height()), align | Qt.AlignTop, s)
        return fm.height()

    def need(self, h):
        if self.y + h > H - M:
            self.new_page()

    def new_page(self):
        self.footer()
        self.pdf.newPage()
        self.page += 1
        self.y = M

    def footer(self):
        l = self.lead
        self.text(M, H - M + 14, f"{l.title}" + (f" – {l.artist}" if l.artist else "")
                  + (f" – {l.album}" if l.album else ""), 7.5, GREY)
        self.text(W - M, H - M + 14, f"{self.page}", 7.5, GREY, align=Qt.AlignRight)

    # -- the header and the shapes --------------------------------------------------------
    def header(self):
        l = self.lead
        self.y += self.text(M, self.y, l.title, 24, INK, bold=True)
        who = "  ·  ".join(x for x in (l.artist, l.album) if x)
        if who:
            self.y += self.text(M, self.y, who, 13, GREY)
        info = [f"Key {l.key_text()}" if l.key else "", f"{round(l.bpm)} BPM" if l.bpm else "", f"{l.meter}/4",
                f"Capo {l.capo} – the guitar shapes are played above it"
                if getattr(l, "capo", 0) and self.instrument != "piano" else ""]
        self.y += 4 + self.text(M, self.y + 4, "  ·  ".join(i for i in info if i), 9.5, GREY)
        self.p.setPen(QPen(LIGHT, 0.8))
        self.p.drawLine(QPointF(M, self.y + 8), QPointF(W - M, self.y + 8))
        self.y += 18

    def shapes(self):
        chords = self.lead.chords()
        if not chords:
            return
        guitar = self.instrument != "piano"
        piano = self.instrument != "guitar"
        cw = 62.0 if not piano else 74.0
        ch = 14 + (62 if guitar else 0) + (34 if piano else 0)
        per = int((W - 2 * M + 8) // (cw + 8))
        rows = (len(chords) + per - 1) // per
        self.need(rows * (ch + 8))
        for k, c in enumerate(chords):
            r, col = divmod(k, per)
            x = M + col * (cw + 8)
            y = self.y + r * (ch + 8)
            self.text(x + cw / 2, y, self.lead.name(c), 10, INK, bold=True, align=Qt.AlignHCenter, width=cw)
            yy = y + 15
            if guitar:
                capo = getattr(self.lead, "capo", 0)
                shape = harmony.guitar_shape(c, capo)
                self.guitar_box(x + (cw - 46) / 2, yy, shape, capo)
                if capo and shape:  # the chord played above the capo
                    self.text(x + cw / 2, yy + 50, "as " + self.lead.name(harmony.capo_chord(c, capo)), 7, GREY,
                              align=Qt.AlignHCenter, width=cw)
                yy += 62
            if piano:
                self.piano(x + (cw - 66) / 2, yy, 66, 28, harmony.piano_voicing(c))
        self.y += rows * (ch + 8) + 6

    def guitar_box(self, x, y, shape, capo=0):
        p = self.p
        if not shape:
            self.text(x, y + 20, "no shape", 7, GREY)
            return
        frets, barre = shape
        played = [f for f in frets if f > 0]
        base = barre if barre else (1 if not played or max(played) <= 4 else min(played))
        dx, dy, rows, top = 8.0, 10.0, 4, y + 8
        xs = [x + 3 + i * dx for i in range(6)]
        p.setPen(QPen(GREY, 0.6))
        for xx in xs:
            p.drawLine(QPointF(xx, top), QPointF(xx, top + rows * dy))
        for r in range(rows + 1):
            p.drawLine(QPointF(xs[0], top + r * dy), QPointF(xs[-1], top + r * dy))
        if base == 1:  # the nut – or the capo, a thicker bar
            p.setPen(QPen(INK, 3.6 if capo else 2.2))
            p.drawLine(QPointF(xs[0] - (1.5 if capo else 0), top - 0.8), QPointF(xs[-1] + (1.5 if capo else 0), top - 0.8))
        else:
            self.text(xs[-1] + 3, top, f"{base}fr", 6.5, INK)
        f = self.font(6.5)
        p.setFont(f)
        for s, fr in enumerate(frets):
            if fr < 0:
                p.setPen(GREY)
                p.drawText(QRectF(xs[s] - 4, top - 9, 8, 8), Qt.AlignCenter, "×")
            elif fr == 0:
                p.setPen(QPen(INK, 0.7))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(QPointF(xs[s], top - 4.5), 2.2, 2.2)
        p.setPen(Qt.NoPen)
        p.setBrush(INK)
        if barre:
            strings = [s for s, fr in enumerate(frets) if fr == barre]
            if len(strings) > 1:
                yb = top + (barre - base + 0.5) * dy
                p.drawRoundedRect(QRectF(xs[min(strings)] - 3, yb - 3, xs[max(strings)] - xs[min(strings)] + 6, 6), 3, 3)
        for s, fr in enumerate(frets):
            if fr > 0:
                p.drawEllipse(QPointF(xs[s], top + (fr - base + 0.5) * dy), 3.0, 3.0)
        p.setBrush(Qt.NoBrush)

    def piano(self, x, y, w, h, notes):
        p = self.p
        lo, hi = 48, 76
        white = lambda n: n % 12 in (0, 2, 4, 5, 7, 9, 11)
        whites = [n for n in range(lo, hi + 1) if white(n)]
        kw = w / len(whites)
        rects = {n: QRectF(x + i * kw, y, kw, h) for i, n in enumerate(whites)}
        for n in range(lo, hi + 1):
            if not white(n):
                l = rects[n - 1]
                rects[n] = QRectF(l.right() - kw * 0.32, y, kw * 0.64, h * 0.6)
        p.setPen(QPen(GREY, 0.5))
        p.setBrush(QColor("#FFFFFF"))
        for n in whites:
            p.drawRect(rects[n])
        p.setBrush(INK)
        for n, r in rects.items():
            if not white(n):
                p.drawRect(r)
        if notes:
            p.setPen(Qt.NoPen)
            for n in notes:
                if n in rects:
                    r = rects[n]
                    p.setBrush(QColor("#2F7FCC") if n == notes[0] else ACCENT)
                    p.drawEllipse(QPointF(r.center().x(), r.bottom() - kw * 0.6), kw * 0.4, kw * 0.4)
        p.setBrush(Qt.NoBrush)

    # -- chords over the lyrics -----------------------------------------------------------------
    def song(self):
        l = self.lead
        lines = SE.lyric_lines(l)
        changes = SE.chord_changes(l)
        plain = l.lyrics if l.lyrics and not l.synced else None
        if plain:  # lyrics without timestamps: the chords part by part, then the lyrics as they are
            self.bar_parts()
            self.need(40)
            self.y += 6 + self.text(M, self.y + 6, "Lyrics", 12, ACCENT, bold=True)
            for _, w in plain:
                self.need(15)
                self.y += self.text(M, self.y, w, 10.5) if w else 8
            return
        for sec in l.sections:
            b0, nb = sec[0], sec[1]
            if b0 >= len(l.bars):
                continue
            t0 = l.bars[b0][0]
            t1 = l.bars[min(b0 + nb, len(l.bars)) - 1][1]
            sung = [ln for ln in lines if t0 - SE.pickup(l) <= ln[0] < t1 - SE.pickup(l)]
            self.need(48)
            self.y += 4 + self.text(M, self.y + 4, harmony.section_name(sec), 11.5, ACCENT, bold=True)
            if sung:
                for t, e, w in sung:
                    cur = None
                    for tc, c in changes:
                        if tc <= t + 0.15:
                            cur = c
                    self.lyric_line(w, SE.place_chords(w, changes, t, e, cur))
            else:
                self.bar_grid(b0, nb)
            self.y += 8

    def lyric_line(self, words, chords):
        self.need(30)
        f = self.font(11)
        fc = self.font(10, bold=True)
        fm, fmc = QFontMetricsF(f), QFontMetricsF(fc)
        last_end = -1e9
        if chords:
            for i, c in chords:
                x = M + fm.horizontalAdvance(words[:i])
                x = max(x, last_end + 6)
                name = self.lead.name(c)
                self.text(x, self.y, name, 10, ACCENT, bold=True)
                last_end = x + fmc.horizontalAdvance(name)
            self.y += fmc.height() - 1
        self.y += self.text(M, self.y, words, 11, INK) + 3

    def bar_grid(self, b0, nb):
        l = self.lead
        per = 4
        bw = (W - 2 * M) / per
        bh = 22.0
        idx = list(range(b0, min(b0 + nb, len(l.bars))))
        for r in range(0, len(idx), per):
            self.need(bh + 4)
            for k, i in enumerate(idx[r:r + per]):
                x = M + k * bw
                self.p.setPen(QPen(LIGHT, 0.8))
                self.p.drawLine(QPointF(x, self.y), QPointF(x, self.y + bh))
                parts = l.bars[i][2]
                total = max(1, sum(n for _, _, n in parts))
                for c, first, n in parts:
                    name = l.name(c) if c is not None else "–"
                    self.text(x + 6 + first / total * (bw - 8), self.y + 4, name, 10, INK, bold=True)
            self.p.setPen(QPen(LIGHT, 0.8))
            end = M + len(idx[r:r + per]) * bw
            self.p.drawLine(QPointF(end, self.y), QPointF(end, self.y + bh))
            self.y += bh + 4

    def bar_parts(self):
        for sec in self.lead.sections:
            self.need(40)
            self.y += 4 + self.text(M, self.y + 4, harmony.section_name(sec), 11.5, ACCENT, bold=True)
            self.bar_grid(sec[0], sec[1])
            self.y += 6

    # -- the staves -----------------------------------------------------------------------
    def staves(self):
        l = self.lead
        music = _music_font()
        if not l.bars or not music:
            return
        self.new_page()
        self.y += self.text(M, self.y, l.title, 16, INK, bold=True)
        self.y += 4 + self.text(M, self.y + 4, "Lead sheet", 10, GREY)
        self.y += 10
        sp = 6.5                      # staff space
        per = 4
        fifths = 0
        if l.key:
            t = l.key[0] if not l.key[1] else (l.key[0] + 3) % 12
            fifths = SE.FIFTHS[t]
        starts = {sec[0]: harmony.section_name(sec) for sec in l.sections}
        mf = QFont(music)
        mf.setPixelSize(int(4 * sp))
        mf.setPointSizeF(4 * sp)
        first = True
        for r in range(0, len(l.bars), per):
            sys_h = 4 * sp + 46
            self.need(sys_h)
            top = self.y + 30         # the top line of the staff
            p = self.p
            p.setFont(mf)
            x = M + 4
            p.drawText(QPointF(x, top + 3 * sp), "\uE050")  # the G clef, on the second line
            x += 3.2 * sp
            # the key signature
            sharp_pos = [0, 3, -1, 2, 5, 1, 4]
            flat_pos = [4, 1, 5, 2, 6, 3, 7]
            for k in range(abs(fifths)):
                pos = sharp_pos[k] if fifths > 0 else flat_pos[k]
                p.drawText(QPointF(x, top + pos * sp / 2), "\uE262" if fifths > 0 else "\uE260")
                x += 1.1 * sp
            if first:
                digit = lambda d: "".join(chr(0xE080 + int(c)) for c in str(d))
                x += 0.4 * sp
                p.drawText(QPointF(x, top + 1 * sp), digit(l.meter))
                p.drawText(QPointF(x, top + 3 * sp), digit(4))
                x += 2.2 * sp
                first = False
            x += sp
            bars = list(range(r, min(r + per, len(l.bars))))
            bw = (W - M - x) / per
            p.setPen(QPen(INK, 0.6))
            for k in range(5):  # the staff, as far as the bars go
                p.drawLine(QPointF(M, top + k * sp), QPointF(x + len(bars) * bw, top + k * sp))
            p.setFont(mf)
            for k, i in enumerate(bars):
                bx = x + k * bw
                parts = l.bars[i][2]
                total = max(1, sum(n for _, _, n in parts))
                p.setFont(mf)
                p.setPen(INK)
                for b in range(total):  # a slash on each beat
                    nx = bx + (b + 0.35) / total * bw
                    p.drawText(QPointF(nx, top + 2 * sp), "\uE101")
                for j, (c, fb, n) in enumerate(parts):
                    if c is None:
                        continue
                    # the same chord as the bar before isn't written again (but at the start of a line
                    # or a part of the song it is)
                    if j == 0 and k > 0 and i not in starts and l.bars[i - 1][2] and l.bars[i - 1][2][-1][0] == c:
                        continue
                    cx = bx + (fb + 0.3) / total * bw
                    self.text(cx, top - 16, l.name(c), 10.5, INK, bold=True)
                if i in starts:
                    f = self.font(8, bold=True)
                    fm = QFontMetricsF(f)
                    w = fm.horizontalAdvance(starts[i]) + 8
                    p.setPen(QPen(ACCENT, 0.9))
                    p.setBrush(Qt.NoBrush)
                    p.drawRect(QRectF(bx + 2, top - 30, w, 12))
                    self.text(bx + 6, top - 29.5, starts[i], 8, ACCENT, bold=True)
                p.setPen(QPen(INK, 0.8))
                end = bx + bw
                p.drawLine(QPointF(end, top), QPointF(end, top + 4 * sp))
                self.text(bx + 2, top + 4 * sp + 2, str(i + 1), 6.5, GREY)
            if bars[-1] == len(l.bars) - 1:  # the end: a final barline
                end = x + len(bars) * bw
                p.setPen(QPen(INK, 2.4))
                p.drawLine(QPointF(end - 1.5, top), QPointF(end - 1.5, top + 4 * sp))
                p.setPen(QPen(INK, 0.8))
                p.drawLine(QPointF(end - 5, top), QPointF(end - 5, top + 4 * sp))
            self.y += sys_h

    def finish(self):
        self.footer()
        self.p.end()


def write(lead, path, instrument="guitar", family=None):
    s = Sheet(lead, path, instrument, family)
    s.header()
    s.shapes()
    s.song()
    s.staves()
    s.finish()
