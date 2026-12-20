"""
Stämma – songs as files: split a music file into parts (offline, the whole song at once),
and load a saved song back to play it through the mixer.

Copyright (C) 2026 Jon Solberg – GPL v3 or later, see LICENSE.
"""

import os
import re

import numpy as np

import engine as E

AUDIO = (".wav", ".flac", ".mp3", ".ogg")
BPM = re.compile(r"(\d{2,3}(?:\.\d)?) BPM")


def read_audio(path):
    """Any WAV, FLAC, MP3 or OGG file as float32 (n, 2) at Stämma's sample rate."""
    import soundfile as sf
    x, sr = sf.read(path, dtype="float32", always_2d=True)
    if x.shape[1] == 1:
        x = np.repeat(x, 2, axis=1)
    x = x[:, :2]
    if sr != E.SR:
        n = int(round(len(x) * E.SR / sr))
        t = np.arange(n) * (sr / E.SR)
        x = np.stack([np.interp(t, np.arange(len(x)), x[:, c]) for c in range(2)], 1).astype(np.float32)
    return np.ascontiguousarray(x)


def _fix_text(s):
    """Tags written in the wrong character set: 'GrÃ¶n' (UTF-8 read as Latin-1) -> 'Grön'."""
    if any(c in s for c in "ÃÂâ"):
        try:
            return s.encode("cp1252").decode("utf-8")
        except UnicodeError:
            pass
    return s


def _flac_comments(path):
    """The Vorbis comments of a FLAC file, read as UTF-8 or else as Windows-1252 (some programs
    write å, ä and ö that way, which mutagen turns into '\ufffd')."""
    import struct
    out = {}
    with open(path, "rb") as fh:
        if fh.read(4) != b"fLaC":
            return out
        while True:
            head = fh.read(4)
            if len(head) < 4:
                return out
            kind, size = head[0] & 0x7F, int.from_bytes(head[1:], "big")
            if kind != 4:
                if head[0] & 0x80:
                    return out
                fh.seek(size, 1)
                continue
            data = fh.read(size)
            n = struct.unpack_from("<I", data, 0)[0]
            p = 4 + n
            count = struct.unpack_from("<I", data, p)[0]
            p += 4
            for _ in range(count):
                k = struct.unpack_from("<I", data, p)[0]
                raw = data[p + 4:p + 4 + k]
                p += 4 + k
                try:
                    text = raw.decode("utf-8")
                except UnicodeDecodeError:
                    text = raw.decode("cp1252", "replace")
                if "=" in text:
                    key, val = text.split("=", 1)
                    out.setdefault(key.lower(), val)
            return out


def song_info(path):
    """(artist, title, album, album artist) for a music file: from its tags (ID3, Vorbis
    comments, MP4, WAV INFO), else from the file and folder names ('01 - Title.mp3' in
    'Artist - Album' or 'Artist/Album')."""
    artist = title = album = album_artist = ""
    try:
        import mutagen
        f = mutagen.File(path, easy=True)
        if f is not None and f.tags:
            get = lambda k: (f.tags.get(k) or [""])[0].strip()
            artist, title, album = get("artist"), get("title"), get("album")
            album_artist = get("albumartist")
            if "\ufffd" in artist + title + album + album_artist and path.lower().endswith(".flac"):
                raw = _flac_comments(path)
                artist, title, album = (raw.get(k, "").strip() for k in ("artist", "title", "album"))
                album_artist = raw.get("albumartist", raw.get("album artist", "")).strip()
    except Exception:
        pass
    artist, title, album, album_artist = (_fix_text(x) for x in (artist, title, album, album_artist))
    # a letter that still can't be read: better the file and folder names than a broken name
    artist, title, album, album_artist = ("" if "\ufffd" in x else x for x in (artist, title, album, album_artist))
    stem = os.path.splitext(os.path.basename(path))[0]
    folder = os.path.basename(os.path.dirname(os.path.abspath(path)))
    parent = os.path.basename(os.path.dirname(os.path.dirname(os.path.abspath(path))))
    if not title:
        t = re.sub(r"^\s*\d{1,3}\s*[-._)]?\s*", "", stem).strip()   # '01 - Title' -> 'Title'
        if not artist and " - " in t:
            artist, t = (x.strip() for x in t.split(" - ", 1))         # 'Artist - Title'
        title = t or stem
    if not album and folder and re.match(r"^\s*\d{1,3}", stem):     # numbered files: the folder is the album
        if " - " in folder:
            fa, album = (x.strip() for x in folder.split(" - ", 1))
            album_artist = album_artist or fa
        else:
            album = folder
            album_artist = album_artist or (parent if parent and parent.lower() not in ("music", "musik", "downloads", "hämtade filer") else "")
    album_artist = album_artist or artist
    artist = artist or album_artist
    return artist, title, album, album_artist


def part_label(file_name):
    """'02 Vocals 124 BPM.wav' -> 'Vocals'"""
    s = os.path.splitext(file_name)[0]
    s = BPM.sub("", s).strip()
    s = re.sub(r"^\d{1,2}\s+", "", s).strip()
    return s


def bpm_of(text):
    m = BPM.search(text)
    return float(m.group(1)) if m else None


def split_file(engine, path, parts, folder, progress=lambda f: None, cancelled=lambda: False):
    """Split the music file `path` into `parts` [(track index, label, name)].
    Returns a stopped Recorder holding the mix and the parts, with .bpm set when found."""
    x = read_audio(path)
    n = len(x)
    shifts = engine.shifts
    W = int(engine.segment * E.SR) - 16 - (int(E.MAX_SHIFT * E.SR) if shifts else 0)
    OV = E.SR  # one second of overlap, crossfaded
    STEP = W - OV
    gi = E.TRACKS.index("guitar_l")
    vi = E.TRACKS.index("vocals_lead")
    rec = E.Recorder(folder, parts)
    grid = E.BeatGrid(E.SR)
    bpms = []
    fade = np.linspace(0.0, 1.0, OV, dtype=np.float32)[:, None, None]
    tail = None
    start = 0
    try:
        while start < n:
            if cancelled():
                raise InterruptedError("cancelled")
            win = x[start:start + W]
            if len(win) < W:
                win = np.concatenate([win, np.zeros((W - len(win), 2), np.float32)])
            stems = engine.separate(win)                     # (W, 6, 2)
            full = np.zeros((W, len(E.TRACKS), 2), np.float32)
            full[:, :len(E.STEMS)] = stems
            full[:, gi:gi + 3] = E.split_guitar(stems[:, 3])
            full[:, vi:vi + 2] = E.split_vocals(stems[:, 0])
            full[:, -1] = win
            # the tempo, from the drums, bass and the rest (as the click finds it)
            harmony = stems[:, [0, 2, 3, 5]].sum(axis=1).mean(axis=1)
            grid.update(stems[:, 4], start, "auto", 120, None, bass=stems[:, 1].mean(axis=1), harmony=harmony)
            if grid.locked and grid.bpm:
                bpms.append(grid.bpm)
            if tail is not None:
                full[:OV] = tail * (1 - fade) + full[:OV] * fade
            last = start + STEP >= n
            keep = min(n - start, W) if last else STEP
            out = full[:keep]
            rec.feed(out[:, -1], out)
            tail = full[STEP:STEP + OV].copy()
            start += STEP
            progress(min(start / n, 1.0))
    except BaseException:
        rec.discard()
        raise
    rec.stop()
    rec.bpm = float(np.median(bpms)) if bpms else None
    return rec


class Song:
    """A saved song loaded for playing: 16-bit audio per engine track."""

    def __init__(self, name, tracks, length, bpm=None):
        self.name = name
        self.tracks = tracks      # {track index: int16 array (n, 2)}
        self.length = length
        self.bpm = bpm
        self.paths = []


def find_parts(folder):
    """The audio files of a saved song folder, sorted."""
    return sorted(f for f in os.listdir(folder)
                  if f.lower().endswith(AUDIO) and not f.startswith("."))


def load_song(paths, labels, progress=lambda f: None):
    """paths: the part files of one song. labels: {lower-case label: track name}.
    Parts that don't match a channel are left out; 'Mix' becomes the original."""
    tracks = {}
    length = 0
    for k, p in enumerate(paths):
        lab = part_label(os.path.basename(p)).lower()
        name = "original" if lab == "mix" else labels.get(lab)
        if name is None or name not in E.TRACKS:
            continue
        x = read_audio(p)
        tracks[E.TRACKS.index(name)] = (np.clip(x, -1, 1) * 32767).astype(np.int16)
        length = max(length, len(x))
        progress((k + 1) / len(paths))
    if not tracks:
        raise ValueError("None of the files is a part saved by Stämma")
    folder = os.path.dirname(paths[0])
    name = os.path.basename(folder)
    bpm = bpm_of(name) or next((bpm_of(os.path.basename(p)) for p in paths if bpm_of(os.path.basename(p))), None)
    song = Song(BPM.sub("", name).strip() or name, tracks, length, bpm)
    song.paths = list(paths)  # (their tags: the artist, title and album for an export)
    song.folder = folder
    return song
