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

import quiet  # noqa: F401 -- first: programs the libraries start in the background get no window (Windows)
import json
import os
import sys
import threading
import time
import traceback

import numpy as np
from PySide6.QtCore import Qt, QTimer, QObject, Signal, QUrl, QSize, QStandardPaths
from PySide6.QtGui import (QColor, QIcon, QFont, QDesktopServices, QKeySequence, QShortcut)
from PySide6.QtWidgets import (QApplication, QWidget, QLabel, QPushButton, QComboBox,
                               QHBoxLayout, QVBoxLayout, QGridLayout, QFrame, QMessageBox,
                               QSizePolicy, QGraphicsDropShadowEffect, QDialog,
                               QMenu, QSlider)

import engine as E
import export
import harmony
import songexport
import voice as voicemod
import media
import songfile
import songform
import leadsheet
import beats as beatfind
from engine import (Engine, STEMS, GUITAR_SPLIT, VOCAL_SPLIT, TRACKS, LATENCY_PRESETS, QUALITY_PRESETS,
                    APP_NAME, APP_VERSION, EXTRA_DELAY)
from ui_theme import (ACCENT, AUTO_MIN_SONG, AUTO_STOP_LONG, AUTO_STOP_PLAYER, AUTO_STOP_SILENCE, AUX,
                      DELAY_LABELS, GREEN, LA_ANY, LINE_HI, MUTED, ON_LINUX, RED, TEXT, VBCABLE_URL,
                      apply_theme, choose_path, make_icon, media_icon, open_sound_settings)
from ui_mixer import ClickCard, DeviceCombo, LoadBar, Logo, Notice, StemCard, VoiceCard
from ui_dialogs import HelpDialog, SaveDialog
from ui_panel import ChordPanel


def form_tracks(song):
    """The tracks that make up the song, for the AI that finds its parts (not the voice or click,
    nor the original when the parts are there – it would count twice)."""
    t = {i: x for i, x in song.tracks.items() if TRACKS[i] not in ("voice", "click", "original")}
    return t or dict(song.tracks)


SHEET_REQUEST = ".leadsheet.json"  # in a saved song's folder: the lead sheet still to be written
SHEET_PAUSE = 4  # seconds of silence (music paused) before saved songs' lead sheets are made


class _Stopped(BaseException):
    """The Stop button: making the lead sheets ends here."""

class Bridge(QObject):
    save_progress = Signal(str, float)  # (song name, 0..1, or -1 when done)
    song_ready = Signal(object)     # a songfile.Song to play
    split_ready = Signal(object)    # (Recorder with the parts, source path)
    saved_paths = Signal(object)    # paths of a saved split song, to play it
    chords_ready = Signal(object, object)  # (the song, its chords and keys in seconds)
    chords_progress = Signal(object, str)  # (the song, a message)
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
        bget.setCursor(Qt.PointingHandCursor)
        bget.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(VBCABLE_URL)))
        bl.addWidget(btxt, 1)
        bl.addWidget(bget)
        bget.setVisible(not ON_LINUX)  # after it's in the banner, or it flashes up as a window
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
                                      self.settings.get("chord_instrument", "guitar"),
                                      self.settings.get("guitar_capo", "auto"))
        self.chord_panel.now_playing = self.now_playing  # the chord sheet starts over when the song changes
        self.chord_panel.settings_ref = self.settings  # the export remembers its folder and formats
        root.addWidget(self.chord_panel)  # in the window before it's shown, or it flashes up as a window of its own
        self.chord_panel.setVisible(bool(self.settings.get("show_chords", False)))
        self.chords_btn.setChecked(not self.chord_panel.isHidden())
        self.engine.chords_on = self.chords_btn.isChecked()
        self.chords_btn.toggled.connect(self._show_chords)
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
        back, fwd, stop = QPushButton(), QPushButton(), QPushButton()
        back.setIcon(media_icon("back", TEXT))
        back.setToolTip("Back 5 s")
        fwd.setIcon(media_icon("forward", TEXT))
        fwd.setToolTip("Forward 5 s")
        stop.setIcon(media_icon("stop", TEXT))
        stop.setToolTip("Stop – back to the start")
        self.play_btn = QPushButton()
        self.play_btn.setObjectName("primary")
        self._play_icons = {k: media_icon(k, "#1A1306", 20) for k in ("play", "pause")}
        self.play_btn.setIcon(self._play_icons["play"])
        self.play_btn.setIconSize(QSize(20, 20))
        self.play_btn.setToolTip("Play / pause (space)")
        self._play_shown = "play"
        for b in (back, fwd, stop):
            b.setIconSize(QSize(18, 18))
            b.setFixedSize(40, 34)
        self.play_btn.setFixedSize(52, 34)
        self.play_btn.setStyleSheet("padding: 0;")
        self.pos_slider = QSlider(Qt.Horizontal)
        self.pos_slider.setRange(0, 1000)
        self.pos_time = QLabel("0:00 / 0:00")
        self.pos_time.setObjectName("status")
        close_song = QPushButton("Close")
        close_song.setToolTip("Stop playing the song and go back to listening live")
        for b in (back, fwd, stop, self.play_btn, close_song):
            b.setCursor(Qt.PointingHandCursor)
        stop.clicked.connect(self._stop_song)
        back.clicked.connect(lambda: self.engine.seek(self.engine.song_pos - 5))
        fwd.clicked.connect(lambda: self.engine.seek(self.engine.song_pos + 5))
        self.play_btn.clicked.connect(self._play_pause)
        close_song.clicked.connect(self._close_song)
        self.pos_slider.sliderReleased.connect(
            lambda: self.engine.seek(self.pos_slider.value() / 1000 * self.engine.song.length / E.SR))
        pb.addWidget(self.song_title)
        pb.addWidget(back)
        pb.addWidget(self.play_btn)
        pb.addWidget(stop)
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
        QTimer.singleShot(5000, self._resume_sheets)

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
                                                   "rec_click", "rec_voice", "rec_sheet", "rec_sheet_lyrics",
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
            "guitar_capo": self.chord_panel.capo_mode,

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
            if str(st.get("sheet")).startswith(("Writing the click", "Writing the voice")):
                bits = ["Chords and parts: done", st["sheet"].rstrip(" …").replace("Writing", "writing")]
                fr = None
            elif st.get("sheet") not in (None, "waiting"):
                bits = ["Chords and parts: done", "Lead sheet: " + {"done": "done", "working": "starting"}
                        .get(st["sheet"], "writing the files" if st["sheet"].startswith("Writing")
                             else st["sheet"].rstrip(" …").replace("Looking for", "looking for"))]
                fr = None
            self.notice.show_message(f"Getting “{songexport.clean_title(name)}” ready…",
                                     "  ·  ".join(bits) + "\nIt plays when they're found – only the first time.", fr)
            return
        bg = getattr(self, "_bg_state", None)
        if bg:  # saved songs' chords and lead sheets, made while the music is paused
            more = f" ({bg['i']} of {bg['n']})" if bg["n"] > 1 else ""
            what = "the lead sheet" if bg["sheet"] else "the chords"
            if getattr(self, "_bg_cancel", False):
                text = "Stopping…"
            else:
                frac = bg["frac"]
                text = bg["step"] + (f": {int(frac * 100)} %" if frac is not None else " …")
                text += "\nMade while the music is paused. Stop if you'd rather skip them."
            self.notice.show_message(f"Writing {what} for “{bg['name']}”{more}", text, bg["frac"],
                                     button=("Stop", self._stop_sheets))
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
        aux = self._take_aux(folder)
        need_chords = (e.chords_on or sheet or aux) and harmony.model_available() and not harmony.load(folder)
        need_parts = (songform.available() and not songform.load(folder)
                      and not songexport.firm_parts(folder))
        need_beats = bool(sheet or aux) and beatfind.load(folder) is None
        if not (need_chords or need_parts or sheet or aux):
            return False
        token = object()
        self._prep_token = token
        state = {"chords": 0.0 if need_chords else None, "parts": "working" if need_parts else None,
                 "sheet": "waiting" if (sheet or aux) else None}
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
            if aux and getattr(self, "_prep_token", None) is token:
                state["sheet"] = "Writing the click and the voice …" if len(aux[0]) == 2 else \
                    f"Writing the {aux[0][0]} …"
                try:
                    made = self._make_aux(song, *aux)
                    if made:
                        self.bridge.saved.emit("Saved " + ", ".join(os.path.basename(p) for p in made))
                except Exception:
                    E.log(traceback.format_exc())
                state["sheet"] = "waiting" if sheet else "done"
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
        folder = os.path.dirname(files[0])
        sheet = {"fmts": fmts, "lyrics": bool(choices.get("rec_sheet_lyrics", True)),
                 "artist": artist or "", "title": title or "", "album": album or ""}
        req[os.path.normcase(os.path.normpath(folder))] = sheet
        try:  # also in the folder: made later even if Stämma is closed before that
            with open(os.path.join(folder, SHEET_REQUEST), "w", encoding="utf-8") as f:
                json.dump(sheet, f)
        except OSError:
            E.log(traceback.format_exc())

    def _request_aux(self, paths, choices):
        """A split song to be saved with its click and/or voice: they're made from its beats and
        chords when it gets ready (whether they're on or not)."""
        files = [p for p in paths if p.lower().endswith(songfile.AUDIO)]
        which = self._keep_aux(choices)
        if files and which:
            req = getattr(self, "_aux_requests", None)
            if req is None:
                req = self._aux_requests = {}
            req[os.path.normcase(os.path.normpath(os.path.dirname(files[0])))] = (which, choices.get("rec_format", "WAV"))

    def _take_aux(self, folder):
        req = getattr(self, "_aux_requests", None) or {}
        return req.pop(os.path.normcase(os.path.normpath(folder)), None) if folder else None

    def _make_aux(self, song, which, fmt):
        """Write the click and/or voice of a saved song next to its parts."""
        made = self.engine.render_aux(song, which)
        labels = {"click": self.cards["click"].label, "voice": self.cards["voice"].label}
        parts = [(labels[n], made[n]) for n in which if n in made]
        if not parts:
            return []
        paths = export.add_parts(song.folder, parts, E.SR, fmt, E.convert_wav, E.log)
        # the DAW project gets them too (it was written with the other parts)
        paths += export.rewrite_projects(song.folder, self._labels(), E.SR, song.length,
                                         E.resource_path("assets", "ableton-live11-template.als"), E.log)
        for p in paths:  # also in the .zip for the phone, if there is one
            try:
                harmony._add_to_zip(song.folder, p, os.path.basename(p))
            except Exception:
                E.log(traceback.format_exc())
        return paths

    def _take_sheet(self, folder):
        if not folder:
            return None
        req = getattr(self, "_sheet_requests", None) or {}
        sheet = req.pop(os.path.normcase(os.path.normpath(folder)), None)
        if sheet is None:  # asked for before Stämma was last closed
            try:
                with open(os.path.join(folder, SHEET_REQUEST), encoding="utf-8") as f:
                    sheet = json.load(f)
            except (OSError, ValueError):
                return None
        return sheet

    def _resume_sheets(self):
        """Lead sheets asked for when songs were saved but not written yet (Stämma closed
        before): found again in the recordings folder and made when the computer is free."""
        root = self.rec_folder()
        for folder, dirs, names in os.walk(root):
            dirs[:] = [] if folder[len(root):].count(os.sep) >= 2 else [d for d in dirs if not d.startswith(".")]
            if SHEET_REQUEST in names:
                files = sorted(os.path.join(folder, n) for n in names if n.lower().endswith(songfile.AUDIO))
                self._queue_chords(files, self._labels())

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
            vocal=vocal, log=E.log, progress=progress, capo=self.chord_panel.capo_mode)
        try:
            os.remove(os.path.join(folder, SHEET_REQUEST))
        except OSError:
            pass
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
            self._bg_cancel = False
            threading.Thread(target=self._chord_worker, daemon=True).start()
        self._chord_queue.put((files, labels))

    def _computer_free(self):
        """True when saved songs' chords and lead sheets can be made: not listening, playing a
        song from a file, or the music paused for a moment (and nothing being recorded)."""
        e = self.engine
        if not e.running or e.file_mode:
            return True
        if e.recorder is not None or getattr(self, "_pending", None):
            return False  # a song still to be saved (Auto record): it comes with the others
        now = time.monotonic()
        return now - e.last_input_sound > SHEET_PAUSE and now - e.last_output_sound > SHEET_PAUSE

    def _stop_sheets(self):
        """Stop button on the notice: no more chords and lead sheets for the songs waiting."""
        self._bg_cancel = True

    def _drop_sheet(self, folder):
        self._take_sheet(folder)
        try:
            os.remove(os.path.join(folder, SHEET_REQUEST))
        except OSError:
            pass

    def _chord_worker(self):
        import queue
        done = 0
        while True:
            files, labels = self._chord_queue.get()
            folder = os.path.dirname(files[0])
            while not self._computer_free() and not self._bg_cancel:
                time.sleep(1)
            sheet = None if self._bg_cancel else self._take_sheet(folder)
            if not self._bg_cancel and (sheet or not harmony.load(folder)):
                done += 1
                name = songexport.clean_title(os.path.basename(os.path.normpath(folder)))
                st = self._bg_state = {"name": name, "i": done, "n": done + self._chord_queue.qsize(),
                                       "sheet": bool(sheet), "step": "Finding the chords", "frac": 0.0}

                def step(text=None, frac=None):  # progress, and where Stop takes effect
                    if self._bg_cancel:
                        raise _Stopped()
                    if text is not None:
                        st["step"] = text
                    st["frac"] = frac
                try:
                    song = songfile.load_song(files, labels)
                    if not harmony.load(folder):
                        tracks = {E.TRACKS[i]: x.astype(np.float32) / 32768 for i, x in song.tracks.items()}
                        harmony.save(folder, harmony.analyse(tracks, E.SR,
                                                             progress=lambda f: step("Finding the chords", f)))
                    if songform.available():
                        step("Finding the verse, chorus …")
                        songform.find(folder, form_tracks(song), E.SR, log=E.log,
                                      progress=lambda m: step("Downloading the AI model for verse, chorus … "
                                                              "(2.7 GB, once)" if "Download" in m else None))
                    if sheet:  # the lead sheet asked for when it was saved
                        step("Finding the beat")
                        self.engine.find_song_beats(song)
                        step("Writing the lead sheet")
                        self._make_sheet(song, sheet, progress=lambda m: step(m.rstrip(" …")))
                except _Stopped:
                    pass
                except Exception:
                    E.log(traceback.format_exc())
            if self._bg_cancel:  # Stop: the rest are skipped, and not made after a restart either
                if sheet:
                    self._drop_sheet(folder)
                while True:
                    try:
                        f, _ = self._chord_queue.get_nowait()
                    except queue.Empty:
                        break
                    self._drop_sheet(os.path.dirname(f[0]))
                self.bridge.saved.emit("Stopped – no more lead sheets for the songs saved so far.")
            if self._chord_queue.empty():
                self._bg_state = None
                self._bg_cancel = False
                done = 0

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

    def _stop_song(self):
        e = self.engine
        if e.file_mode:
            e.play(False)
            e.seek(0)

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
        shown = "play" if e.paused else "pause"
        if shown != self._play_shown:
            self._play_shown = shown
            self.play_btn.setIcon(self._play_icons[shown])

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
            self._request_aux(paths, choices)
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
            secs = rec.frames / E.SR
            hush = now - e.last_output_loud
            # a pause: the song has ended – not a short break early on, as in a quiet intro. When
            # the player tells which song plays, it tells when the song changes, so a quiet part
            # of a song isn't taken for its end: only a longer pause ends the recording
            told = self.now_playing.available and getattr(rec, "song", None) is not None
            if told and hush > AUTO_STOP_PLAYER or not told and hush > AUTO_STOP_SILENCE and (
                    secs >= AUTO_MIN_SONG or hush > AUTO_STOP_LONG):
                E.log(f"Auto record: stopped after {secs:.1f} s, quiet for {hush:.1f} s")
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
                if secs < AUTO_MIN_SONG:
                    return  # the song just changed as this recording began: it's this song
                E.log(f"Auto record: the player changed song after {secs:.1f} s")
                self.rec_btn.setChecked(False)
                self._auto_recording = True
                self.rec_btn.setChecked(True)

    def _record(self, on):
        e = self.engine
        if on:
            if not e.running:
                self.rec_btn.setChecked(False)
                return
            # everything is recorded – the click and the voice too, on or not; what to keep is
            # chosen when it stops
            names = self.parts() + list(AUX)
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
            auto = self._auto_recording
            self._auto_recording = False
            self.rec_btn.setText("Record")
            self.rec_btn.setIcon(make_icon("rec", RED, 13))
            self._update_pill()
            if rec is None:
                return
            rec.stop()
            if auto and rec.frames / E.SR < AUTO_MIN_SONG:  # a sound between songs, not a song
                rec.discard()
                return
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
                "rec_sheet_lyrics": st.get("rec_sheet_lyrics", True),
                "rec_click": st.get("rec_click", False), "rec_voice": st.get("rec_voice", False)}

    @staticmethod
    def _keep_aux(choices):
        """Which of the click and the voice to save (whether they were on or not)."""
        return [n for n in export.AUX_PARTS if choices.get("rec_" + n)]

    def _save_recording(self, rec, ask=True):
        """Show the save dialog for a stopped recording. It doesn't block: Stämma keeps
        playing (and Auto record keeps recording the next song) while it is open. If the
        next recording stops before it is answered, the open one is saved as it stands."""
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
        dlg = SaveDialog(self, name, rec.frames / E.SR, sum(1 for p in rec.parts if p[2] not in export.AUX_PARTS),
                         self.rec_choices(), auto=self.auto_btn.isChecked(), album=rec.album)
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
                keep_aux=self._keep_aux(choices),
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
                            log=E.log, keep_aux=self._keep_aux(c))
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
                            log=E.log, keep_aux=self._keep_aux(choices))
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
    import multiprocessing
    multiprocessing.freeze_support()  # a library's helper process doesn't start the app again
    try:
        sys.exit(main())
    except Exception:
        E.log(traceback.format_exc())
        raise
