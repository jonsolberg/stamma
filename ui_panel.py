"""
Stämma – the chord panel under the mixer: the chords as they come, and the chord sheet.

Copyright (C) 2026 Jon Solberg. GNU GPL v3 or later; see LICENSE.
"""

from PySide6.QtCore import Qt
from PySide6.QtGui import QActionGroup
from PySide6.QtWidgets import (QWidget, QLabel, QPushButton, QHBoxLayout, QVBoxLayout,
                               QFrame, QSizePolicy, QMenu)

import engine as E
import harmony
from ui_chords import ChordLane, ChordShape, FifthsCircle, PianoKeys
from ui_sheet import ChordSheet


class ChordPanel(QFrame):
    """The chord heard now, the next one, the key, and the chords along time."""

    INSTRUMENTS = {"guitar": "Guitar", "piano": "Piano", "both": "Guitar + piano"}

    def __init__(self, engine, numbers=False, simple=False, pos_numbering="root", instrument="guitar",
                 capo="auto"):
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
        # the capo: on "Easiest" the fret that turns the song's barre chords into open ones
        self.capo_mode = capo if capo in ("auto", "off") or capo in range(1, harmony.CAPO_MAX + 1) else "auto"
        self.capo = 0  # the capo fret used now (0: none)
        self._capo_sig = None
        self.capo_menu = QMenu(self)
        group = QActionGroup(self.capo_menu)
        choices = [("auto", "Easiest – open chords, with a capo where it helps"),
                   ("off", "No capo – barre chords")] + [(n, f"Capo {n}") for n in range(1, harmony.CAPO_MAX + 1)]
        for mode, text in choices:
            act = self.capo_menu.addAction(text)
            act.setCheckable(True)
            act.setChecked(mode == self.capo_mode)
            act.triggered.connect(lambda _=False, m=mode: self.set_capo_mode(m))
            group.addAction(act)
            if mode == "off":
                self.capo_menu.addSeparator()
        self.capo_buttons = []
        side.addWidget(self.capo_button())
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

    def capo_button(self):
        """A button for the capo choice (here, and the same one on the chord sheet)."""
        b = QPushButton()
        b.setCursor(Qt.PointingHandCursor)
        b.setMenu(self.capo_menu)
        self.capo_buttons.append(b)
        self._show_capo()
        return b

    def set_capo_mode(self, mode):
        self.capo_mode = mode
        self._capo_sig = None
        if mode != "auto":
            self.capo = 0 if mode == "off" else mode
        self._show_capo()
        self.refresh()

    def _update_capo(self, st):
        """On Easiest: the capo for the song's chords – so far, when the song is heard live."""
        if self.capo_mode != "auto":
            return
        e = self.engine
        lc = getattr(e, "live_chords", None)
        start = getattr(lc, "song_start", 0) if lc is not None and not e.file_mode else 0  # this song's
        tl = [x for x in st["timeline"] if x[1] > start] if st else []
        sig = (len(tl), start, tl[0][:2] if tl else None)
        if sig == self._capo_sig:
            return
        self._capo_sig = sig
        capo = harmony.best_capo([(c, b - a) for a, b, c in tl])
        if capo != self.capo:
            self.capo = capo
            self._show_capo()

    def _show_capo(self):
        auto = self.capo_mode == "auto"
        text = f"Capo {self.capo}" if self.capo else ("Capo: none" if auto else "No capo")
        tip = ((f"Capo on fret {self.capo}: the guitar shapes are the chords played above it"
                if self.capo else "No capo needed: the song's chords are open chords, or barre chords "
                "either way") + " – chosen for the song, to play it with as many open chords as it can. "
               "Click to choose the capo yourself, or no capo." if auto else
               f"Capo on fret {self.capo}: the guitar shapes are the chords played above it. Click to change."
               if self.capo else "No capo: barre chords where there's no open chord. Click to change.")
        for b in self.capo_buttons:
            b.setText(text)
            b.setToolTip(tip)
            if b.parentWidget() is not None:  # once placed: shown before that, it would be a window
                b.setVisible(self.instrument != "piano" if hasattr(self, "instrument") else True)

    def set_instrument(self, mode):
        """Guitar, piano or both: which chord shapes show, here and on the chord sheet."""
        self.instrument = mode
        self.instr_btn.setText(self.INSTRUMENTS[mode])
        self._show_capo()  # no capo on the piano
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
        self._update_capo(st)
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
        self.shape.set_chord(cur[2] if cur else None, self.capo)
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
