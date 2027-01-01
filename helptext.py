# Stämma – the texts of the Help window.
# Copyright (C) 2026 Jon Solberg. GNU GPL v3 or later; see LICENSE.

import sys

REPO = "https://github.com/jonsolberg/stamma"
KOFI = "https://ko-fi.com/jonsolberg"


def _table(rows):
    out = ['<table width="100%" cellspacing="0" cellpadding="6">']
    for k, v in rows:
        out.append(f'<tr><td width="34%" valign="top"><b>{k}</b></td><td valign="top">{v}</td></tr>')
    out.append("</table>")
    return "".join(out)


def start(linux=None):
    linux = sys.platform.startswith("linux") if linux is None else linux
    if linux:
        steps = """<ol>
<li>Play music in any app.</li>
<li>Pick that app under <b>Listen to</b> and your headphones under <b>Play on</b>.</li>
<li>Press <b>Start</b>. No cable is needed: Stämma moves the app's sound to itself, and back when you stop.</li>
</ol>"""
    else:
        steps = """<ol>
<li>Install <a href="https://vb-audio.com/Cable/">VB-CABLE</a> (free): unzip, right-click
<i>VBCABLE_Setup_x64.exe</i> → <i>Run as administrator</i> → <i>Install Driver</i>, and restart Windows.</li>
<li>Play music, click <b>Volume mixer</b> and set the music app's output to
<b>CABLE Input (VB-Audio Virtual Cable)</b>.</li>
<li>Set <b>Listen to</b> to <i>CABLE Output</i> and <b>Play on</b> to your headphones, then press <b>Start</b>.</li>
</ol>
<p>To listen normally again, set the app's output back to <i>Default</i>. With Bluetooth headphones, set
Windows' input device to something else, or they switch to call mode.</p>"""
    return f"""<h2>Getting started</h2>
<p>Stämma splits any music playing on the computer into vocals, bass, keys, guitar, drums and other,
a few seconds behind, and you choose what you hear.</p>
{steps}
<p>To split a music file without playing it, or play a song you saved, use <b>Open…</b>.</p>
<h3>On the phone</h3>
<p>Save a song with <i>Also as one .zip</i> and open it in
<a href="{REPO}/releases/latest/download/StammaPlayer.apk">Stämma Player</a> for Android: mute, solo,
loop and slow down the parts, with the chords and the chord sheet.</p>"""


def controls():
    return "<h2>Controls</h2>" + _table([
        ("On / Off, Solo, fader", "Turn a part on or off, hear only it, set its volume (double-click: 100 %)."),
        ("Split guitar / vocals", "Guitar left, centre and right, or lead and backing vocals. Works best when "
                                  "the lead is in the centre."),
        ("Click", "<i>Auto tempo</i> finds the beat; or type a BPM, <b>Tap</b>, or use <b>½×</b> / <b>2×</b>."),
        ("Voice", "Counts down to the next chord and says its name, and the part of the song (verse, "
                  "chorus…). Choose the voice, the language and how much it says."),
        ("Chords", "The chord now and next, its guitar or piano shape (the button under Simplify chooses guitar, piano or both; on the piano, blue is the bass note for the left hand and orange the chord for the right), the key and the circle of fifths. "
                   "Click a chord in a saved song to play from there. <b>I – IV – V</b> shows numbers in the "
                   "key; <b>Simplify</b> leaves out the quick chords in between. <b>Capo</b>: on "
                   "<i>Easiest</i>, a capo where it lets you play the song with open chords instead of barre "
                   "chords (B♭ with capo 3 is played as G); the names stay as they sound. Or choose no capo, or "
                   "a fret yourself. Click the circle of fifths to see it large."),
        ("Sheet", "The song bar by bar, with its parts, the chord shapes and scales to solo with on the "
                  "guitar neck. In the graphics card version, AI finds the parts (verse, chorus, bridge…) "
                  "from the sound; the first time, it downloads its model (2.7 GB)."),
        ("Export", "The song as a PDF lead sheet with the lyrics, or as MusicXML, Guitar Pro or ChordPro – to "
                   "correct the parts and chords. A split or recorded song gets its lead sheet by itself: choose "
                   "it under <i>Lead sheet</i> when you save. A recording's is written when you pause the music, "
                   "with a Stop button if you'd rather skip it. The chords are checked first."),
        ("Original", "The music as it was, not split."),
        ("Record", "Name it and choose what to keep when you stop. Saved in <i>Music/Stämma</i>. "
                   "<b>Auto</b> records a whole set, one song at a time."),
        ("Delay", "3, 5, 8 or 15 s. Shorter needs a faster computer; longer shows the chords earlier."),
        ("Quality", "High: a little less bleed between the parts, for a graphics card."),
    ])


def keys():
    return "<h2>Keyboard</h2>" + _table([
        ("1 – 9", "Turn a channel on or off, left to right"),
        ("Shift + 1 – 9", "Solo a channel"),
        ("A", "All channels on"),
        ("G / V", "Split guitar / vocals"),
        ("C", "Click"),
        ("K", "Chords"),
        ("T", "Tap the tempo"),
        ("O", "Original"),
        ("R", "Record"),
        ("Space", "Start / stop"),
        ("F1", "This help"),
    ])


def trouble(linux=None):
    linux = sys.platform.startswith("linux") if linux is None else linux
    log = "~/.config/stamma/stamma.log" if linux else "%APPDATA%\\Stamma\\stamma.log"
    rows = []
    if not linux:
        rows.append(("You hear the music while Stämma is stopped",
                     "The music app isn't sending to <b>CABLE Input</b> (step 2 of Getting started)."))
    else:
        rows.append(("The app isn't under Listen to", "Start playing in it first; the list follows what is playing."))
    rows += [
        ("Silent after Start", "Press <b>All</b> (every part may be off), check <i>Play on</i>, and check that "
                               "music is playing."),
        ("The sound stutters", "Choose a longer <i>Delay</i>, or a lower <i>Quality</i>."),
        ("No lyrics in the export", "The song wasn't found on LRCLIB, or there is no internet connection. "
                                    "The export works without them."),
        ("Something else", f"See the log in <i>{log}</i>, and tell me on <a href=\"{REPO}/issues\">GitHub</a>."),
    ]
    return "<h2>Troubleshooting</h2>" + _table(rows)


def about(version):
    return f"""<h2>Stämma {version}</h2>
<p><i>Stämma</i> is Swedish for one part in a piece of music, as in <i>basstämma</i> (the bass part).</p>
<p>By Jon Solberg · <a href="{REPO}">Source code</a> ·
<a href="{REPO}/releases/latest">Latest version</a></p>
<h3>Support</h3>
<p>Stämma is free, open source and has no ads. If you find it useful, you can
<a href="{KOFI}">support me on Ko-fi</a> ❤️</p>
<h3>Credits</h3>
<ul>
<li><a href="https://github.com/adefossez/demucs">Demucs</a> by Alexandre Défossez and Meta AI (MIT): separating the parts</li>
<li><a href="https://github.com/music-x-lab/ISMIR2019-Large-Vocabulary-Chord-Recognition">ChordNet</a> by Junyan Jiang,
Ke Chen, Wei Li and Gus Xia, as lv-chordia (MIT): the chords; librosa (ISC)</li>
<li><a href="https://github.com/CPJKU/beat_this">Beat This!</a> by Francesco Foscarin, Jan Schlüter and Gerhard Widmer
(MIT): the beat for the click</li>
<li><a href="https://github.com/rhasspy/piper">Piper</a> voices (MIT; each voice has its own licence): the counting voice</li>
<li><a href="https://lrclib.net">LRCLIB</a>: lyrics for the export</li>
<li>Graphics card version: <a href="https://github.com/ASLP-lab/SongFormer">SongFormer</a> by ASLP-lab (CC BY 4.0),
with <a href="https://github.com/tencent-ailab/MuQ">MuQ</a> by Tencent AI Lab (CC BY-NC 4.0) and
<a href="https://github.com/minzwon/musicfm">MusicFM</a>: the parts of the song</li>
<li><a href="https://vb-audio.com/Cable/">VB-CABLE</a> by VB-Audio: the virtual audio cable</li>
<li><a href="https://github.com/steinbergmedia/bravura">Bravura</a> by Steinberg (SIL OFL 1.1): music symbols in the PDF; PyGuitarPro (LGPL v3): Guitar Pro files</li>
<li>Qt for Python (LGPL v3), PyTorch, python-sounddevice, NumPy, PyInstaller and Inno Setup</li>
</ul>
<h3>License</h3>
<p>Copyright © 2026 Jon Solberg. This program is free software: you can redistribute it and/or modify it under
the terms of the <a href="https://www.gnu.org/licenses/gpl-3.0.html">GNU General Public License</a> version 3
or later. It comes with no warranty.</p>"""


PAGES = [("Getting started", start), ("Controls", controls), ("Keyboard", keys),
         ("Troubleshooting", trouble), ("About", None)]
