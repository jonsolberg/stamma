"""
Stämma – the help, the export of a lead sheet and the save dialog for a split or recording.

Copyright (C) 2026 Jon Solberg. GNU GPL v3 or later; see LICENSE.
"""
import os
import threading
import traceback

from PySide6.QtCore import Qt, QTimer, QUrl, QStandardPaths
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QApplication, QWidget, QLabel, QPushButton, QComboBox,
                               QHBoxLayout, QVBoxLayout, QGridLayout, QMessageBox, QDialog,
                               QCheckBox, QLineEdit, QTextBrowser,
                               QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView, QStackedWidget, QSpinBox)

import engine as E
import export
import helptext
import songexport
import leadsheet
from engine import (APP_NAME, APP_VERSION)
from ui_theme import ACCENT, BG, CARD, CARD_HI, LINE, MUTED, TEXT, choose_path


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
        aux = QHBoxLayout()  # whether they were on or not
        aux.setSpacing(14)
        self.click = QCheckBox("The click track")
        self.voice = QCheckBox("The voice saying the chords")
        self.click.setChecked(settings.get("rec_click", False))
        self.voice.setChecked(settings.get("rec_voice", False))
        for b in (self.click, self.voice):
            b.setToolTip("Saved as a file of its own, whether it was on or not")
            aux.addWidget(b)
        aux.addStretch(1)
        v.addLayout(aux)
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
                    "they're found – for a recording, when you pause the music (until then the "
                    "music needs the computer). To correct them: Export on the chord sheet.")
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
        for w in (self.mix, self.parts, self.click, self.voice):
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
        self.save.setEnabled(self.mix.isChecked() or self.parts.isChecked() or self.click.isChecked()
                             or self.voice.isChecked())
        if self.proj.currentData():
            self.hint.setText("One track per file, all starting at the same point. "
                              "Stämma keeps playing while this is open.")
        else:
            self.hint.setText(export.ALL_FILES_NOTE)

    def choices(self):
        return {"rec_mix": self.mix.isChecked(), "rec_parts": self.parts.isChecked(),
                "rec_format": self.fmt.currentText(), "rec_project": self.proj.currentData(),
                "rec_zip": self.zip.isChecked(),
                "rec_click": self.click.isChecked(), "rec_voice": self.voice.isChecked(),
                "rec_sheet": [k for k, b in self.sheet_boxes.items() if b.isChecked()],
                "rec_sheet_lyrics": self.sheet_lyrics.isChecked()}
