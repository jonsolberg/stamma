"""
Stämma – chords and key.

 - Chord names, spelling and key finding come from Plektrum's theory and Listen code.
 - LiveChords finds chords while listening, from the separated parts (Plektrum's
   chromagram, chord templates and ChordFinder, fed the clean bass and harmony parts).
 - analyse() runs the ChordNet AI model (chordnet/) over a whole saved song and finds
   its key and key changes. The result is kept next to the song as chords.json.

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

import numpy as np

CHORDS_FILE = "chords.json"
FORMAT = 1

# ---------------------------------------------------------------------------
# Names (Plektrum's theory.js)
# ---------------------------------------------------------------------------

SHARP = ["C", "C♯", "D", "D♯", "E", "F", "F♯", "G", "G♯", "A", "A♯", "B"]
FLAT = ["C", "D♭", "D", "E♭", "E", "F", "G♭", "G", "A♭", "A", "B♭", "B"]
MIXED = ["C", "C♯", "D", "E♭", "E", "F", "F♯", "G", "G♯", "A", "B♭", "B"]  # what Swedish chord sheets use
PC_NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]  # as ChordNet and chords.json write them
PC = {n: i for i, n in enumerate(PC_NAMES)}
PC.update({"Db": 1, "D#": 3, "Gb": 6, "G#": 8, "A#": 10, "Cb": 11, "Fb": 4, "E#": 5, "B#": 0})

# ChordNet's chord kinds -> the suffix shown, and which family it is in (for finding the key)
KINDS = {
    "maj": ("", "M"), "min": ("m", "m"), "7": ("7", "M"), "maj7": ("maj7", "M"), "min7": ("m7", "m"),
    "dim": ("dim", "d"), "aug": ("aug", "a"), "sus4": ("sus4", "s"), "sus2": ("sus2", "s"),
    "sus4(b7)": ("7sus4", "s"), "9": ("9", "M"), "maj9": ("maj9", "M"), "min9": ("m9", "m"),
    "11": ("11", "M"), "13": ("13", "M"), "dim7": ("dim7", "d"), "hdim7": ("m7♭5", "d"),
    "maj6": ("6", "M"), "min6": ("m6", "m"), "minmaj7": ("m(maj7)", "m"), "5": ("5", "s"),
}
BASS_IV = {"1": 0, "b2": 1, "2": 2, "b3": 3, "3": 4, "4": 5, "#4": 6, "b5": 6, "5": 7, "#5": 8,
           "b6": 8, "6": 9, "bb7": 9, "b7": 10, "7": 11}
SUFFIX_FAMILY = {sfx: fam for sfx, fam in KINDS.values()}


FLAT_MAJOR = {5, 10, 3, 8, 1}  # F B♭ E♭ A♭ D♭


def note_spell(tonic, minor):
    """Note names for the notes of a scale or a key, as the key writes them: sharps in sharp keys,
    flats in flat keys (F♯ major: F♯ G♯ A♯ B C♯ D♯ E♯ -> written with A♯ and D♯; its relative
    minor D♯ minor). Chord names keep the fixed names of key_spell."""
    maj = (tonic + 3) % 12 if minor else tonic
    return FLAT if maj in FLAT_MAJOR else (MIXED if maj == 0 else SHARP)


def key_spell(tonic, minor):
    """The note names to use. Always the same five for the black keys – C♯, E♭, F♯, G♯, B♭, as most
    chord sheets write them – so a chord keeps its name all through a song, key changes included."""
    return MIXED


def parse(label):
    """'A:min7' or 'C:maj/3' (ChordNet) -> (root, suffix, bass) with pitch classes, or None for no chord."""
    if not label or label in ("N", "X"):
        return None
    root, _, kind = label.partition(":")
    kind, _, bass = (kind or "maj").partition("/")
    r = PC.get(root)
    if r is None:
        return None
    sfx = KINDS.get(kind, (kind, "M"))[0]
    b = (r + BASS_IV[bass]) % 12 if bass in BASS_IV and BASS_IV[bass] else None
    return r, sfx, b


def name(chord, spell=MIXED):
    """(root, suffix, bass) -> 'F♯m7' or 'C/E'."""
    if chord is None:
        return ""
    r, sfx, b = chord
    out = spell[r % 12] + sfx
    if b is not None and b != r:
        out += "/" + spell[b % 12]
    return out


ROMAN = ["I", "♭II", "II", "♭III", "III", "IV", "♯IV", "V", "♭VI", "VI", "♭VII", "VII"]
ROMAN_MINOR = ["I", "♭II", "II", "III", "♯III", "IV", "♯IV", "V", "VI", "♯VI", "VII", "♯VII"]


def roman(chord, tonic, minor):
    """The chord as a Roman numeral in the key: 'vi', 'V7', '♭VII'."""
    if chord is None:
        return ""
    r, sfx, b = chord
    iv = (r - tonic) % 12
    num = (ROMAN_MINOR if minor else ROMAN)[iv]
    fam = SUFFIX_FAMILY.get(sfx, "M")
    rest = sfx
    if fam in ("m", "d"):
        num = num.lower()
        rest = rest[1:] if rest.startswith("m") and not rest.startswith("maj") else rest
        if rest == "dim":
            rest = "°"
        elif rest == "dim7":
            rest = "°7"
        elif rest == "7♭5":
            rest = "ø7"
    elif sfx == "aug":
        rest = "+"
    out = num + rest
    if b is not None and b != r:
        out += "/" + (ROMAN_MINOR if minor else ROMAN)[(b - tonic) % 12]
    return out


def key_name(tonic, minor):
    return note_spell(tonic, minor)[tonic] + (" minor" if minor else " major")


# ---------------------------------------------------------------------------
# Key (Plektrum's Hear.key and Hear.keyFromChords)
# ---------------------------------------------------------------------------

MAJ_PROFILE = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MIN_PROFILE = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
DIATONIC = {False: {(0, "M"), (2, "m"), (4, "m"), (5, "M"), (7, "M"), (9, "m"), (11, "d")},
            True: {(0, "m"), (2, "d"), (3, "M"), (5, "m"), (7, "m"), (7, "M"), (8, "M"), (10, "M")}}


def key_profile_scores(chroma):
    """Krumhansl–Kessler: {(tonic, minor): correlation} for a long-term chromagram."""
    out = {}
    c = np.asarray(chroma, float)
    if c.sum() <= 0:
        return out
    for t in range(12):
        for minor in (False, True):
            p = np.roll(MIN_PROFILE if minor else MAJ_PROFILE, t)
            out[(t, minor)] = float(np.corrcoef(c, p)[0, 1])
    return out


def key_from_chords(segs, chroma=None):
    """segs: [(root, suffix, length)] in order. Returns [(score, tonic, minor)] best first.
    Relative keys share their notes; the home chord (where the song starts, ends and returns)
    tells them apart."""
    total = sum(s[2] for s in segs)
    ks = key_profile_scores(chroma) if chroma is not None else {}
    fam = lambda sfx: SUFFIX_FAMILY.get(sfx, "M")
    out = []
    for t in range(12):
        for minor in (False, True):
            dia = DIATONIC[minor]
            home_fam = "m" if minor else "M"
            fit = home = tonic = 0.0
            for r, sfx, ln in segs:
                iv, f = (r - t) % 12, fam(sfx)
                if f == "s":  # power and sus chords have no third: they fit major and minor alike
                    f = home_fam if iv == 0 else ("M" if (iv, "M") in dia else "m")
                elif f == "a" and (iv, "M") in dia:
                    f = "M"
                fit += (1 if (iv, f) in dia else -0.6) * ln
                if iv == 0:
                    tonic += ln  # time on the tonic, major or minor: the riff keeps coming home
                    if f == home_fam:
                        home += ln
            score = (fit / total + 0.6 * home / total + 0.35 * tonic / total) if total else 0.0
            is_home = lambda s: (s[0] - t) % 12 == 0 and fam(s[1]) in (home_fam, "s")
            if segs and is_home(segs[0]):
                score += 0.15
            if segs and is_home(segs[-1]):
                score += 0.2
            score += 0.25 * ks.get((t, minor), 0.0)
            out.append((score, t, minor))
    return sorted(out, reverse=True)


def find_keys(chords, min_len=20.0, change_penalty=24.0):
    """The key and its changes over a song. chords: [(start s, end s, (root, suffix, bass) or None)].
    Returns [(start s, tonic, minor)]. A new key has to hold for a while (about 20 s) to count."""
    segs = [(a, b, c) for a, b, c in chords if c is not None and b > a]
    if not segs:
        return []
    fam = lambda sfx: SUFFIX_FAMILY.get(sfx, "M")
    # 1. which family of seven notes the chords fit, over time (relative keys share one)
    n = len(segs)
    emit = np.zeros((n, 12))
    for i, (a, b, (r, sfx, _)) in enumerate(segs):
        f = fam(sfx)
        for t in range(12):  # t = the major key's tonic
            iv, ivm = (r - t) % 12, (r - t - 9) % 12  # in the major key and its relative minor
            if f in ("s", "a"):
                f = "M"
            ok = (iv, f) in DIATONIC[False] or (ivm, f) in DIATONIC[True]
            emit[i, t] = (1.0 if ok else -0.6) * (b - a)
    dp = emit[0].copy()
    back = np.zeros((n, 12), int)
    for i in range(1, n):
        best = int(np.argmax(dp))
        stay = dp >= dp[best] - change_penalty
        back[i] = np.where(stay, np.arange(12), best)
        dp = np.maximum(dp, dp[best] - change_penalty) + emit[i]
    path = np.empty(n, int)
    path[-1] = int(np.argmax(dp))
    for i in range(n - 1, 0, -1):
        path[i - 1] = back[i, path[i]]
    # 2. regions; too short ones join their neighbour
    regions = []
    for i in range(n):
        if regions and regions[-1][2] == path[i]:
            regions[-1][1] = i
        else:
            regions.append([i, i, path[i]])
    changed = True
    while changed and len(regions) > 1:
        changed = False
        for j, (i0, i1, _) in enumerate(regions):
            if segs[i1][1] - segs[i0][0] < min_len:
                k = j - 1 if j > 0 else j + 1
                lo, hi = min(regions[j][0], regions[k][0]), max(regions[j][1], regions[k][1])
                regions[min(j, k)] = [lo, hi, regions[k][2]]
                del regions[max(j, k)]
                changed = True
                break
    # 3. major or its relative minor, per region
    out = []
    for i0, i1, _ in regions:
        part = [(r, sfx, b - a) for a, b, (r, sfx, _) in segs[i0:i1 + 1]]
        _, t, minor = key_from_chords(part)[0]
        if out and out[-1][1:] == (t, minor):
            continue
        out.append((0.0 if not out else segs[i0][0], t, minor))
    return out


def key_at(keys, t):
    k = None
    for a, tonic, minor in keys:
        if a <= t:
            k = (tonic, minor)
    return k


# ---------------------------------------------------------------------------
# Whole songs: the AI model
# ---------------------------------------------------------------------------

_recogniser = None


def model_available():
    try:
        import chordnet
        return chordnet.available()
    except Exception:
        return False


HARMONY_PARTS = ("piano", "guitar", "guitar_l", "guitar_c", "guitar_r", "other")


def _mono(x):
    x = np.asarray(x)
    x = x.astype(np.float32) / 32768 if x.dtype == np.int16 else x.astype(np.float32, copy=False)
    return x.mean(axis=1) if x.ndim == 2 else x


def _add(a, b):
    if a is None or b is None:
        return b if a is None else a
    n = max(len(a), len(b))
    out = np.zeros(n, np.float32)
    out[:len(a)] += a
    out[:len(b)] += b
    return out


def _parts(tracks):
    """(bass, chord instruments) as mono signals from a song's parts; the mix if that is all there is."""
    bass = _mono(tracks["bass"]) if "bass" in tracks else None
    harm = None
    for n in HARMONY_PARTS:
        if n in tracks:
            harm = _add(harm, _mono(tracks[n]))
    if bass is None and harm is None and "original" in tracks:
        harm = _mono(tracks["original"])
    return bass, harm


def quick_song_chords(song_tracks, sr):
    """A whole song with the live chord finder: a first chart in a second or two."""
    bass, harm = _parts(song_tracks)
    if harm is None:
        harm = bass
    if harm is None:
        return {"chords": [], "keys": []}
    if bass is None:
        bass = harm
    lc = LiveChords(sr)
    n = sr * 3
    for i in range(0, len(harm), n):
        lc.feed(harm[i:i + n], bass[i:i + n] if i < len(bass) else np.zeros(len(harm[i:i + n]), np.float32), i)
    chords = [(max(a, 0) / sr, b / sr, c) for a, b, c in lc.timeline()]
    return {"chords": chords, "keys": find_keys(chords)}


def analyse(song_tracks, sr, progress=lambda f: None):
    """Chords and key of a saved song. song_tracks: {name: (n, 2) or (n,) audio} with the
    separated parts. The bass and the chord instruments are heard; vocals and drums left out."""
    global _recogniser
    import chordnet
    if _recogniser is None:
        _recogniser = chordnet.ChordRecogniser()
    bass, harm = _parts(song_tracks)
    mono = _add(bass, harm)
    if mono is None:
        return {"chords": [], "keys": []}
    peak = float(np.abs(mono).max()) or 1.0
    labels = _recogniser.recognise(mono / peak * 0.9, sr, progress)
    chords = [(round(a, 3), round(b, 3), lab) for a, b, lab in labels]
    keys = find_keys([(a, b, parse(lab)) for a, b, lab in chords])
    return {"chords": chords, "keys": [(round(a, 3), t, m) for a, t, m in keys]}


def save(folder, result):
    data = {"format": FORMAT, "model": "ChordNet (ISMIR 2019) via lv-chordia 1.1.0",
            "chords": [[a, b, lab] for a, b, lab in result["chords"]],
            "keys": [[a, PC_NAMES[t], "minor" if m else "major"] for a, t, m in result["keys"]]}
    path = os.path.join(folder, CHORDS_FILE)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(path + ".tmp", path)
    _add_to_zip(folder, path)
    return path


def _add_to_zip(folder, path, name=CHORDS_FILE):
    """The zip saved for the phone next to the song folder gets the chords (and beats) too."""
    import zipfile
    z = os.path.normpath(folder) + ".zip"
    if not os.path.isfile(z):
        return
    arc = os.path.basename(os.path.normpath(folder)) + "/" + name
    try:
        with zipfile.ZipFile(z) as zf:
            names = zf.namelist()
        if arc not in names:
            with zipfile.ZipFile(z, "a", zipfile.ZIP_STORED) as zf:
                zf.write(path, arc)
            return
        tmp = z + ".tmp"  # replace the old chords: copy the zip without them
        with zipfile.ZipFile(z) as src, zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as dst:
            for info in src.infolist():
                if info.filename != arc:
                    with src.open(info) as f_in, dst.open(info, "w") as f_out:
                        while True:
                            b = f_in.read(1 << 20)
                            if not b:
                                break
                            f_out.write(b)
            dst.write(path, arc)
        os.replace(tmp, z)
    except (OSError, zipfile.BadZipFile):
        pass


def load(folder):
    """A song's saved chords, or None."""
    try:
        with open(os.path.join(folder, CHORDS_FILE), encoding="utf-8") as f:
            data = json.load(f)
        if data.get("format") != FORMAT:
            return None
        chords = [(float(a), float(b), str(lab)) for a, b, lab in data["chords"]]
        keys = [(float(a), PC[t], m == "minor") for a, t, m in data["keys"]]
        return {"chords": chords, "keys": keys}
    except (OSError, ValueError, KeyError, TypeError):
        return None


# ---------------------------------------------------------------------------
# Live: Plektrum's Listen, on the separated parts
# ---------------------------------------------------------------------------

SHAPES = [  # Plektrum's Hear.SHAPES: intervals with weights, and a bias
    ("", [(0, 1), (4, 0.9), (7, 0.8)], 0.02),
    ("m", [(0, 1), (3, 0.9), (7, 0.8)], 0.015),
    ("7", [(0, 1), (4, 0.85), (7, 0.7), (10, 0.75)], -0.03),
    ("maj7", [(0, 1), (4, 0.85), (7, 0.7), (11, 0.75)], -0.035),
    ("m7", [(0, 1), (3, 0.85), (7, 0.7), (10, 0.75)], -0.03),
    ("sus4", [(0, 1), (5, 0.9), (7, 0.8)], -0.04),
    ("sus2", [(0, 1), (2, 0.9), (7, 0.8)], -0.045),
    ("dim", [(0, 1), (3, 0.9), (6, 0.85)], -0.05),
    ("5", [(0, 1), (7, 0.95)], -0.06),
]


def _templates():
    rows, info = [], []
    for r in range(12):
        for sfx, iv, bias in SHAPES:
            v = np.zeros(12)
            for i, w in iv:
                v[(r + i) % 12] = w
            rows.append(v / np.linalg.norm(v))
            info.append((r, sfx, bias))
    return np.array(rows), info


TEMPLATES, TEMPLATE_INFO = _templates()
TEMPLATE_BIAS = np.array([b for _, _, b in TEMPLATE_INFO])


def peak_chroma(mag, sr, n_fft, lo=65.0, hi=2100.0):
    """Plektrum's Hear.chroma for many frames at once. mag: (frames, bins) magnitude spectra.
    Clear spectral peaks add to their pitch class; broadband noise counts for little."""
    frames, bins = mag.shape
    out = np.zeros((frames, 12))
    k0 = max(2, int(lo * n_fft / sr))
    k1 = min(bins - 2, int(np.ceil(hi * n_fft / sr)))
    k = np.arange(k0, k1 + 1)
    w = np.maximum(3, np.round(k * 0.06)).astype(int)
    cs = np.concatenate([np.zeros((frames, 1)), np.cumsum(mag, axis=1)], axis=1)
    a, b = np.maximum(k - w, 0), np.minimum(k + w, bins - 1)
    loc = (cs[:, b + 1] - cs[:, a]) / (b - a + 1)
    m, ml, mr = mag[:, k], mag[:, k - 1], mag[:, k + 1]
    is_peak = (m > ml) & (m >= mr) & (m >= loc * 1.6)
    den = ml - 2 * m + mr
    shift = np.where(den != 0, 0.5 * (ml - mr) / np.where(den != 0, den, 1), 0)
    f = (k + shift) * sr / n_fft
    e = np.where(is_peak, m - loc, 0)
    pmax = e.max(axis=1, keepdims=True)
    keep = is_peak & (e >= pmax * 0.04) & (e > 0)
    midi = 69 + 12 * np.log2(np.maximum(f, 1e-6) / 440)
    near = np.round(midi)
    dev = np.abs(midi - near)
    keep &= dev <= 0.35
    wgt = np.sqrt(np.maximum(e, 0)) * (1 - dev * 1.5) * np.where(f < 260, 1.3, 1.0)
    fi, ki = np.nonzero(keep)
    np.add.at(out, (fi, (near[fi, ki].astype(int) % 12)), wgt[fi, ki])
    return out


def lowest_note(mag, sr, n_fft, lo=36.0, hi=150.0, top=400.0):
    """Plektrum's Hear.bass: the pitch class of the lowest clear note per frame (-1 if none)."""
    frames = mag.shape[0]
    out = np.full(frames, -1)
    k0 = max(2, int(lo * n_fft / sr))
    k1 = int(np.ceil(hi * n_fft / sr))
    k2 = int(np.ceil(top * n_fft / sr))
    mx = mag[:, k0:k2 + 1].max(axis=1)
    k = np.arange(k0 + 1, k1 + 1)
    m, ml, mr = mag[:, k], mag[:, k - 1], mag[:, k + 1]
    ok = (m > ml) & (m >= mr) & (m >= 0.22 * mx[:, None]) & (mx[:, None] > 0)
    den = ml - 2 * m + mr
    f = (k + np.where(den != 0, 0.5 * (ml - mr) / np.where(den != 0, den, 1), 0)) * sr / n_fft
    midi = 69 + 12 * np.log2(np.maximum(f, 1e-6) / 440)
    ok &= np.abs(midi - np.round(midi)) <= 0.35
    for i in np.nonzero(ok.any(axis=1))[0]:
        j = int(np.argmax(ok[i]))
        out[i] = int(np.round(midi[i, j])) % 12
    return out


def rank(chroma, bass_pc):
    """Plektrum's Hear.rank: (best index, its score, bass for a slash chord or None, scores)."""
    s = chroma.sum()
    if s <= 1e-9:
        return None
    c = chroma / (np.linalg.norm(chroma) or 1)
    sc = TEMPLATES @ c + TEMPLATE_BIAS
    if bass_pc >= 0:
        roots = np.array([r for r, _, _ in TEMPLATE_INFO])
        has = TEMPLATES[:, bass_pc] > 0
        sc = sc + np.where(roots == bass_pc, 0.07, np.where(has, 0.015, -0.07))
    i = int(np.argmax(sc))
    r = TEMPLATE_INFO[i][0]
    slash = bass_pc if bass_pc >= 0 and bass_pc != r and TEMPLATES[i, bass_pc] > 0 else None
    return i, float(sc[i]), slash, sc


def steady_key(live, ranked, now, margin=0.08, hold=8.0):
    """The key shown while listening: a new key has to beat the one shown by a clear margin for
    `hold` seconds before it takes over, so it doesn't flip back and forth between close keys.
    Starts over with each new song."""
    if getattr(live, "_key_song", None) != live.song_start:
        live._key_song, live._key, live._key_cand = live.song_start, None, None
    score = {(t, m): sc for sc, t, m in ranked}
    best_sc, bt, bm = ranked[0]
    cur = live._key
    if cur is None:
        live._key = (bt, bm)
    elif (bt, bm) != cur and best_sc - score.get(cur, -9) > margin:
        cand = live._key_cand
        if cand is None or cand[0] != (bt, bm):
            live._key_cand = ((bt, bm), now)
        elif now - cand[1] >= hold * live.sr:
            live._key, live._key_cand = (bt, bm), None
    else:
        live._key_cand = None
    return live._key


class LiveChords:
    """Chords while listening, from the separated parts, ahead of what is heard.

    feed() gets each newly separated block (bass part and the chord instruments) with its
    position in the input. Plektrum's ChordFinder turns frame-by-frame guesses into steady
    chords: a new chord has to win clearly for a moment, very short ones are left out."""

    N_FFT, BASS_FFT, HOP = 8192, 32768, 2048
    HOLD, MIN_SEG, DECAY = 0.35, 0.6, 0.25
    LAG = 0.2  # seconds the smoothing makes a change late; chords are placed this much earlier

    def __init__(self, sr):
        self.sr = sr
        self.reset()

    def reset(self):
        self.harm_tail = np.zeros(0, np.float32)
        self.bass_tail = np.zeros(0, np.float32)
        self.tail_pos = None
        self.sm = np.zeros(12)
        self.long = np.zeros(12)
        self.bass_votes = np.zeros(12)
        self.cur = None    # [index, start pos, bass or None]
        self.cand = None   # (index, bass, since pos)
        self.silent = 0.0
        self.segs = []     # [start pos, end pos, (root, suffix, bass)]
        self.analysed_to = None
        self.song_start = 0  # after a pause in the music: the key is found from this song only

    def feed(self, harmony, bass, pos):
        """harmony, bass: mono blocks starting at input position `pos`."""
        sr, H = self.sr, self.HOP
        if self.tail_pos is None or self.tail_pos + len(self.harm_tail) != pos:
            self.harm_tail = np.zeros(self.BASS_FFT, np.float32)  # a gap: start from silence
            self.bass_tail = np.zeros(self.BASS_FFT, np.float32)
            self.tail_pos = pos - self.BASS_FFT
        harm = np.concatenate([self.harm_tail, harmony.astype(np.float32)])
        bas = np.concatenate([self.bass_tail, bass.astype(np.float32)])
        n = (len(harm) - self.BASS_FFT) // H
        if n <= 0:
            self.harm_tail, self.bass_tail = harm, bas
            return
        ends = self.BASS_FFT + H * np.arange(1, n + 1)  # each frame ends here (in harm)
        idx = ends[:, None] - self.N_FFT + np.arange(self.N_FFT)[None, :]
        mag = np.abs(np.fft.rfft(harm[idx] * np.hanning(self.N_FFT), axis=1))
        chroma = peak_chroma(mag, sr, self.N_FFT)
        bidx = ends[:, None] - self.BASS_FFT + np.arange(self.BASS_FFT)[None, :]
        bmag = np.abs(np.fft.rfft(bas[bidx] * np.hanning(self.BASS_FFT), axis=1))
        bass_pcs = lowest_note(bmag, sr, self.BASS_FFT)
        db = 20 * np.log10(np.sqrt(np.mean(harm[idx[:, -H:]] ** 2, axis=1)) + 1e-9)
        dt = H / sr
        a = 1 - np.exp(-dt / self.DECAY)
        base = self.tail_pos
        for i in range(n):
            # the frame is centred half a short window before its end
            t = base + ends[i] - self.N_FFT // 2
            self._push(chroma[i], bass_pcs[i], float(db[i]), t, dt, a)
        used = n * H
        self.harm_tail = harm[used:]
        self.bass_tail = bas[used:]
        self.tail_pos = base + used
        self.analysed_to = base + ends[-1] - self.N_FFT // 2

    def _push(self, chroma, bass_pc, db, t, dt, a):
        self.sm += a * (chroma - self.sm)
        self.long = self.long * 0.9995 + chroma * dt
        self.bass_votes *= np.exp(-dt / self.DECAY)
        if bass_pc >= 0:
            self.bass_votes[bass_pc] += 1
        if db < -55 or chroma.sum() <= 1e-9:
            self.silent += dt
            if self.silent > 0.8 and self.cur:
                self._close(t)
            if self.silent > 1.5:
                self.song_start = t
                self.long[:] = 0
            return
        self.silent = 0.0
        bsum = self.bass_votes.sum()
        bpc = int(np.argmax(self.bass_votes)) if bsum > 0 and self.bass_votes.max() >= bsum * 0.45 else -1
        r = rank(self.sm, bpc)
        if r is None:
            return
        i, score, slash, sc = r
        if self.cur and self.cur[0] == i:
            self.cand = None
            self.cur[2] = slash
            return
        cur_score = float(sc[self.cur[0]]) if self.cur else -1.0
        if score < 0.55 or score - cur_score < 0.02:
            self.cand = None
            return
        if not self.cand or self.cand[0] != i:
            self.cand = (i, slash, t)
        if (t - self.cand[2]) / self.sr >= self.HOLD:
            start = self.cand[2] - int(self.LAG * self.sr)
            if self.cur:
                start = max(start, self.cur[1] + 1)
            self._close(start)
            self.cur = [i, start, slash]
            self.cand = None

    def _close(self, t):
        if not self.cur:
            return
        i, start, slash = self.cur
        self.cur = None
        if (t - start) / self.sr < self.MIN_SEG:
            return
        r, sfx, _ = TEMPLATE_INFO[i]
        chord = (r, sfx, slash)
        if self.segs and self.segs[-1][2][:2] == chord[:2] and abs(self.segs[-1][1] - start) < self.sr:
            self.segs[-1][1] = t
        else:
            self.segs.append([start, t, chord])
        del self.segs[:-200]

    def timeline(self):
        """[(start pos, end pos, chord)], the chord sounding at the end of what was analysed included."""
        out = [tuple(s) for s in self.segs]
        if self.cur and self.analysed_to is not None:
            i, start, slash = self.cur
            r, sfx, _ = TEMPLATE_INFO[i]
            out.append((start, self.analysed_to, (r, sfx, slash)))
        return out

    def key(self, now, span=90.0):
        """The key from the last minute and a half of chords (and the notes heard)."""
        segs = [(c[0], c[1], (e - s) / self.sr) for s, e, c in self.timeline()
                if e > max(now - span * self.sr, self.song_start) and s <= now]
        if sum(s[2] for s in segs) < 8:
            return None
        return steady_key(self, key_from_chords(segs, self.long), now)


class LiveAIChords:
    """Chords while listening, with the AI model (ChordNet), from the music as it comes in –
    before it is separated and heard, so they are known as far ahead as the delay.

    Every second or so the network hears the last WINDOW seconds. What is more than SETTLE
    seconds old has been heard with plenty of music on both sides and is kept; the newest part
    is redone each time, as more music after it arrives."""

    WINDOW = 16.0   # seconds heard each time
    SETTLE = 5.0    # seconds behind the newest music that are final
    MIN_AUDIO = 2.0  # seconds needed before the first guess

    def __init__(self, sr, recogniser=None):
        self.sr = sr
        self.rec = recogniser
        self.segs = []        # final: [start pos, end pos, chord or None]
        self.tentative = []   # the newest part, redone each time
        self.final_to = None
        self.analysed_to = None
        self.song_start = 0
        self.quiet = 0.0
        self.last_cost = 0.0  # seconds the last update took

    def update(self, mono, start):
        """mono: float32 mono music from input position `start` up to the newest."""
        import time as _time
        sr = self.sr
        end = start + len(mono)
        if len(mono) < self.MIN_AUDIO * sr:
            return
        t0 = _time.monotonic()
        # silence between songs: the key is found again for the next song
        tail = mono[-int(sr):]
        if float(np.sqrt(np.mean(tail * tail))) < 1e-3:
            self.quiet += 1.0
            if self.quiet >= 1.5:
                self.song_start = end
        else:
            self.quiet = 0.0
        if self.rec is None:
            import chordnet
            self.rec = chordnet.ChordRecogniser()
        peak = float(np.abs(mono).max())
        if peak < 1e-4:
            labels = [(0.0, len(mono) / sr, "N")]
        else:
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                labels = self.rec.recognise(mono / peak * 0.9, sr)
        cut = end - int(self.SETTLE * sr)
        lo = start if self.final_to is None else self.final_to
        final, tent = [], []
        for a, b, lab in labels:
            pa, pb = start + int(a * sr), start + int(b * sr)
            ch = parse(lab)
            if pb > lo and pa < cut:
                final.append([max(pa, lo), min(pb, cut), ch])
            if pb > max(cut, lo):
                tent.append((max(pa, cut, lo), pb, ch))
        for seg in final:
            if self.segs and self.segs[-1][2] == seg[2] and seg[0] - self.segs[-1][1] < sr // 10:
                self.segs[-1][1] = seg[1]
            else:
                self.segs.append(seg)
        del self.segs[:-400]
        self.tentative = tent
        self.final_to = max(cut, lo)
        self.analysed_to = end
        self.last_cost = _time.monotonic() - t0

    def timeline(self):
        """[(start pos, end pos, chord)] – stretches with no chord left out."""
        out = [tuple(x) for x in self.segs if x[2] is not None]
        for a, b, c in self.tentative:
            if c is None:
                continue
            if out and out[-1][2] == c and a - out[-1][1] < self.sr // 10:
                out[-1] = (out[-1][0], b, c)
            else:
                out.append((a, b, c))
        return out

    def key(self, now, span=90.0):
        segs = [(c[0], c[1], (e - s) / self.sr) for s, e, c in self.timeline()
                if e > max(now - span * self.sr, self.song_start) and s <= now]
        if sum(s[2] for s in segs) < 8:
            return None
        return steady_key(self, key_from_chords(segs), now)


def chord_at(timeline, pos):
    """(chord sounding at pos, the next chord and where it starts) in a timeline of
    (start, end, chord) in the same units as pos."""
    cur, nxt = None, None
    for a, b, c in timeline:
        if a <= pos < b:
            cur = (a, b, c)
        elif a > pos and c is not None:
            if cur is None or c != cur[2]:
                nxt = (a, b, c)
                break
    return cur, nxt


# -- guitar chord shapes ------------------------------------------------------------------
# frets per string, low E to high e: -1 = not played, 0 = open. Simple shapes first.
GUITAR_TUNING = [4, 9, 2, 7, 11, 4]           # E A D G B E
_SHAPE_KIND = {"": "", "m": "m", "7": "7", "m7": "m7", "maj7": "maj7", "sus4": "sus4", "sus2": "sus2",
               "7sus4": "7sus4", "dim": "dim", "dim7": "dim7", "m7♭5": "m7♭5", "aug": "aug",
               "6": "6", "m6": "m6", "5": "5",
               # richer chords: the plain chord under them, which is what most players strum
               "9": "7", "11": "7", "13": "7", "maj9": "maj7", "m9": "m7", "m(maj7)": "m"}
_OPEN = {  # (root, kind) -> the open-position shape
    (0, ""): [-1, 3, 2, 0, 1, 0], (2, ""): [-1, -1, 0, 2, 3, 2], (4, ""): [0, 2, 2, 1, 0, 0],
    (7, ""): [3, 2, 0, 0, 0, 3], (9, ""): [-1, 0, 2, 2, 2, 0],
    (9, "m"): [-1, 0, 2, 2, 1, 0], (2, "m"): [-1, -1, 0, 2, 3, 1], (4, "m"): [0, 2, 2, 0, 0, 0],
    (0, "7"): [-1, 3, 2, 3, 1, 0], (2, "7"): [-1, -1, 0, 2, 1, 2], (4, "7"): [0, 2, 0, 1, 0, 0],
    (7, "7"): [3, 2, 0, 0, 0, 1], (9, "7"): [-1, 0, 2, 0, 2, 0], (11, "7"): [-1, 2, 1, 2, 0, 2],
    (9, "m7"): [-1, 0, 2, 0, 1, 0], (2, "m7"): [-1, -1, 0, 2, 1, 1], (4, "m7"): [0, 2, 0, 0, 0, 0],
    (0, "maj7"): [-1, 3, 2, 0, 0, 0], (2, "maj7"): [-1, -1, 0, 2, 2, 2], (4, "maj7"): [0, 2, 1, 1, 0, 0],
    (5, "maj7"): [-1, -1, 3, 2, 1, 0], (7, "maj7"): [3, 2, 0, 0, 0, 2], (9, "maj7"): [-1, 0, 2, 1, 2, 0],
    (9, "sus4"): [-1, 0, 2, 2, 3, 0], (2, "sus4"): [-1, -1, 0, 2, 3, 3], (4, "sus4"): [0, 2, 2, 2, 0, 0],
    (9, "sus2"): [-1, 0, 2, 2, 0, 0], (2, "sus2"): [-1, -1, 0, 2, 3, 0],
}
_MOVABLE = {  # kind -> (string the root is on, shape relative to the root's fret)
    "": [(0, [0, 2, 2, 1, 0, 0]), (1, [-1, 0, 2, 2, 2, 0])],
    "m": [(0, [0, 2, 2, 0, 0, 0]), (1, [-1, 0, 2, 2, 1, 0])],
    "7": [(0, [0, 2, 0, 1, 0, 0]), (1, [-1, 0, 2, 0, 2, 0])],
    "m7": [(0, [0, 2, 0, 0, 0, 0]), (1, [-1, 0, 2, 0, 1, 0])],
    "maj7": [(1, [-1, 0, 2, 1, 2, 0]), (0, [0, -1, 1, 1, 0, -1])],
    "sus4": [(0, [0, 2, 2, 2, 0, 0]), (1, [-1, 0, 2, 2, 3, 0])],
    "sus2": [(1, [-1, 0, 2, 2, 0, 0])],
    "7sus4": [(0, [0, 2, 0, 2, 0, 0]), (1, [-1, 0, 2, 0, 3, 0])],
    "dim": [(1, [-1, 0, 1, 2, 1, -1])],
    "dim7": [(1, [-1, 0, 1, 2, 1, 2])],
    "m7♭5": [(1, [-1, 0, 1, 0, 1, -1])],
    "aug": [(1, [-1, 0, 3, 2, 2, 1])],
    "6": [(1, [-1, 0, 2, 2, 2, 2])],
    "m6": [(1, [-1, 0, 2, 2, 1, 2])],
    "5": [(0, [0, 2, 2, -1, -1, -1]), (1, [-1, 0, 2, 2, -1, -1])],
}


def guitar_shape(chord, capo=0):
    """(root, suffix, bass) -> a simple guitar shape: (frets low E..high e, barre fret or None),
    or None. Open chords where there is one, else an E- or A-shape barre as low as it goes.
    A slash chord gets its bass note on the low E or A string where the hand can reach it
    (D/F♯: 2x0232, C/G: 332010, F/A: x03211); where it can't, the chord's own shape.
    With a capo, the shape played above it, frets counted from the capo (B♭ with capo 3: G)."""
    if chord is None:
        return None
    root, sfx, bass = capo_chord(chord, capo)
    shape = _chord_shape(root, sfx)
    if shape is None or bass is None or bass % 12 == root % 12:
        return shape
    return _with_bass(shape, bass % 12) or shape


CAPO_MAX = 7  # the highest capo suggested: above it, the guitar sounds thin


def capo_chord(chord, capo):
    """The chord as played with the capo on fret `capo`: B♭ with capo 3 is played as a G."""
    if chord is None or not capo:
        return chord
    root, sfx, bass = chord
    return (root - capo) % 12, sfx, None if bass is None else (bass - capo) % 12


def shape_effort(shape):
    """How hard a shape is to play: 0 an open chord, 2 a barre or high up the neck, 3 no shape."""
    if shape is None:
        return 3
    frets, barre = shape
    return 2 if barre or max(frets) > 4 else 0


def best_capo(chords):
    """[(chord, seconds)] -> the capo fret (0 = none) that lets the most of the song be played
    with open ("cowboy") chords instead of barre chords. A capo only when it clearly helps, and
    as low as it does; every chord counts, the long ones more."""
    weight = {}
    for c, secs in chords:
        if c is not None:
            weight[c] = weight.get(c, 0.0) + secs
    if not weight:
        return 0
    total = sum(weight.values())
    floor = 0.05 * total / len(weight)  # a short chord still has to be played
    cost = {}
    for capo in range(CAPO_MAX + 1):
        cost[capo] = sum((w + floor) * shape_effort(guitar_shape(c, capo)) for c, w in weight.items())
        cost[capo] += capo * 0.05 * total  # the lower, the better: higher up, the guitar sounds thinner
    best = min(cost, key=cost.get)
    return best if cost[0] - cost[best] > 0.3 * total else 0  # one barre chord in a song is fine


def _with_bass(shape, bass):
    frets, barre = shape
    held = [f for f in frets if f > 0]
    lo, hi = (min(held), max(held)) if held else (0, 0)
    first = next((i for i, f in enumerate(frets) if f >= 0), 6)  # the lowest string played now
    best = None
    for s in (0, 1, 2):  # the bass on the low E, A or D string; the strings below it not played
        f = (bass - GUITAR_TUNING[s]) % 12
        if f > 0 and held and max(hi, f) - min(lo, f) > 3:
            continue  # out of reach of the shape
        stretch = 0 if f == 0 or not held or lo <= f <= hi else min(abs(f - lo), abs(f - hi))
        if best is None or (stretch, s) < best[:2]:
            best = (stretch, s, f)
    if best is None:
        return None
    _, s, f = best
    out = list(frets)
    for i in range(s):
        out[i] = -1
    for i in range(s + 1, first):
        out[i] = -1
    out[s] = f
    if s == 0 and first > 1:
        out[1] = -1  # damped by the thumb or the bass finger
    b = barre if barre is not None and sum(1 for x in out if x == barre) > 1 else None
    return out, b


def _chord_shape(root, sfx):
    kind = _SHAPE_KIND.get(sfx)
    if kind is None:
        return None
    if (root % 12, kind) in _OPEN:
        return list(_OPEN[(root % 12, kind)]), None
    best = None
    for string, rel in _MOVABLE.get(kind, []):
        fret = (root - GUITAR_TUNING[string]) % 12
        if fret == 0 and min(f for f in rel if f >= 0) == 0 and any(f > 3 for f in rel):
            fret = 12
        frets = [f + fret if f >= 0 else -1 for f in rel]
        if fret == 0:
            fret = None
        if best is None or (fret or 0) < (best[1] or 0):
            best = (frets, fret)
    return best


# -- soloing scales -----------------------------------------------------------------------

SCALES = {  # name -> intervals from the root
    "minor pentatonic": (0, 3, 5, 7, 10),
    "blues scale": (0, 3, 5, 6, 7, 10),
    "major pentatonic": (0, 2, 4, 7, 9),
    "major scale": (0, 2, 4, 5, 7, 9, 11),
    "mixolydian": (0, 2, 4, 5, 7, 9, 10),
    "natural minor": (0, 2, 3, 5, 7, 8, 10),
    "dorian": (0, 2, 3, 5, 7, 9, 10),
    "major blues": (0, 2, 3, 4, 7, 9),
    "harmonic minor": (0, 2, 3, 5, 7, 8, 11),
    "phrygian": (0, 1, 3, 5, 7, 8, 10),
    "lydian": (0, 2, 4, 6, 7, 9, 11),
    "locrian": (0, 1, 3, 5, 6, 8, 10),
    "phrygian dominant": (0, 1, 4, 5, 7, 8, 10),
}
FOLLOW = "follow the chord"  # not one scale: each chord's own scale, as it is played
_MODES = ["major scale", "dorian", "phrygian", "lydian", "mixolydian", "natural minor", "locrian"]
DOMINANT = {"7", "9", "11", "13", "7sus4"}
_TONES = {"": (0, 4, 7), "m": (0, 3, 7), "7": (0, 4, 7, 10), "maj7": (0, 4, 7, 11), "m7": (0, 3, 7, 10),
          "dim": (0, 3, 6), "aug": (0, 4, 8), "sus4": (0, 5, 7), "sus2": (0, 2, 7), "7sus4": (0, 5, 7, 10),
          "9": (0, 4, 7, 10, 2), "maj9": (0, 4, 7, 11, 2), "m9": (0, 3, 7, 10, 2), "11": (0, 4, 7, 10, 5),
          "13": (0, 4, 7, 10, 9), "dim7": (0, 3, 6, 9), "m7♭5": (0, 3, 6, 10), "6": (0, 4, 7, 9),
          "m6": (0, 3, 7, 9), "m(maj7)": (0, 3, 7, 11), "5": (0, 7)}


def chord_tones(chord):
    """(root, suffix, bass) -> the pitch classes of the chord."""
    if chord is None:
        return set()
    r, sfx, b = chord
    fam = SUFFIX_FAMILY.get(sfx, "M")
    iv = _TONES.get(sfx, (0, 3, 7) if fam == "m" else (0, 3, 6) if fam == "d" else (0, 4, 7))
    out = {(r + i) % 12 for i in iv}
    if b is not None:
        out.add(b % 12)
    return out


def piano_voicing(chord, prev=None):
    """(root, suffix, bass) -> a simple piano voicing as MIDI notes, low to high: the bass (the root,
    or a slash chord's bass) in the left hand between C3 and B3, and the chord in the right hand in
    close position around middle C. With prev (the voicing before), the right hand takes the
    inversion that moves least from it, as a pianist would; else the one nearest F♯4.
    Ninths and up leave out the fifth, so the right hand keeps to four notes."""
    if chord is None:
        return None
    r, sfx, b = chord
    fam = SUFFIX_FAMILY.get(sfx, "M")
    iv = list(_TONES.get(sfx, (0, 3, 7) if fam == "m" else (0, 3, 6) if fam == "d" else (0, 4, 7)))
    if len(iv) > 4 and 7 in iv:
        iv.remove(7)
    pcs = []
    for i in iv:  # the root first, then the rest as written (the 9th, 11th or 13th up top)
        pc = (r + i) % 12
        if pc not in pcs:
            pcs.append(pc)
    bass = 48 + ((b if b is not None else r) % 12)
    best = None
    for k in range(len(pcs)):  # each inversion, its lowest note from G3 to E4
        order = pcs[k:] + pcs[:k]
        for low in range(55, 65):
            if low % 12 != order[0]:
                continue
            notes = [low]
            for pc in order[1:]:
                n = notes[-1] + 1
                while n % 12 != pc:
                    n += 1
                notes.append(n)
            if prev:
                rh = prev[1:] if len(prev) > 1 else prev
                cost = sum(min(abs(n - m) for m in rh) for n in notes) + abs(len(notes) - len(rh))
            else:
                cost = abs(sum(notes) / len(notes) - 66)
            cost += max(0, notes[-1] - 77) * 3  # not too high
            if best is None or cost < best[0]:
                best = (cost, notes)
    return [bass] + best[1]


def is_blues(timeline, tonic):
    """Dominant 7th chords on I, IV and V for much of the song: a blues (or blues rock)."""
    total = dom = home = 0.0
    for a, b, c in timeline:
        if c is None or b <= a:
            continue
        total += b - a
        if c[1] in DOMINANT and (c[0] - tonic) % 12 in (0, 5, 7):
            dom += b - a
            if (c[0] - tonic) % 12 == 0:
                home += b - a
    return total > 0 and dom / total >= 0.35 and home > 0


def solo_scales(timeline, key):
    """Scales to solo with in the key, best first: [(name, root, intervals, why)]. The last one,
    FOLLOW, has no root: the scale follows the chord (see chord_scale)."""
    if not key:
        return []
    tonic, minor = key
    s = lambda n, why, root=tonic: (n, root, SCALES[n], why)
    follow = (FOLLOW, None, None, "a scale for each chord as it comes: mixolydian over a 7th chord, "
                                  "the key's own mode over the others")
    has = lambda iv, fams: any(c is not None and (c[0] - tonic) % 12 == iv and
                               SUFFIX_FAMILY.get(c[1], "M") in fams for _, _, c in timeline)
    if minor:
        out = [s("minor pentatonic", "the safe choice: five notes that fit every chord in a minor key"),
               s("blues scale", "minor pentatonic with the ♭5 blue note for a bluesy edge"),
               s("natural minor", "all seven notes of the key, for melodic lines")]
        if has(7, ("M",)):  # a major V (E or E7 in A minor)
            out.append(s("harmonic minor", "the raised 7th fits the major V chord heard in the song"))
        if has(5, ("M",)):  # a major IV in a minor key
            out.append(s("dorian", "the major 6th fits the major IV chord heard in the song"))
        return out + [follow]
    if is_blues(timeline, tonic):
        return [s("minor pentatonic", "the classic blues and rock sound over all the chords"),
                s("blues scale", "add the ♭5 blue note, as a passing note"),
                s("major pentatonic", "sweeter, country or Allman Brothers style; mix it with the minor"),
                s("major blues", "major pentatonic with the ♭3 to slide into the 3rd: the country blues sound"),
                s("mixolydian", "the notes of the I7 chord's own scale"),
                follow]
    return [s("major pentatonic", "the safe choice: five notes that fit every chord in a major key"),
            s("major scale", "all seven notes of the key, for melodic lines"),
            s("minor pentatonic", "the relative minor's pentatonic: same notes, new starting point",
              (tonic + 9) % 12),
            follow]


def chord_scale(chord, key):
    """The scale to play over one chord: (name, root, intervals), or None. A 7th chord gets its
    mixolydian; a chord of the key gets the key's notes from its root (F in C major: F lydian);
    diminished and augmented chords their own notes; others their major scale or dorian."""
    if chord is None:
        return None
    r, sfx, _ = chord
    fam = SUFFIX_FAMILY.get(sfx, "M")
    if key and key[1] and (r - key[0]) % 12 == 7 and fam == "M":  # the major V in a minor key
        return "phrygian dominant", r, SCALES["phrygian dominant"]
    if sfx in DOMINANT:
        return "mixolydian", r, SCALES["mixolydian"]
    if fam in ("d", "a"):
        tones = sorted({(i - r) % 12 for i in chord_tones((r, sfx, None))})
        return "chord notes", r, tuple(tones)
    notes = set()
    if key:
        tonic, minor = key
        major_root = (tonic + 3) % 12 if minor else tonic  # the key as a major scale
        notes = {(major_root + i) % 12 for i in SCALES["major scale"]}
        if chord_tones((r, sfx, None)) <= notes:
            step = SCALES["major scale"].index((r - major_root) % 12) if (r - major_root) % 12 in \
                SCALES["major scale"] else None
            if step is not None:
                mode = _MODES[step]
                return mode, r, SCALES[mode]
    if fam == "m":
        return "dorian", r, SCALES["dorian"]
    if key and ((r + 6) % 12) in notes:  # a borrowed major chord (B♭ in C): its lydian keeps the key's notes
        return "lydian", r, SCALES["lydian"]
    return "major scale", r, SCALES["major scale"]


# -- the chord sheet ------------------------------------------------------------------------

def simplify(timeline, min_len):
    """The chords without the very short ones (often only the change from one chord to the
    next): a chord shorter than min_len joins its neighbours. Same units as the timeline."""
    segs = [[a, b, c] for a, b, c in timeline if b > a]
    while True:
        short = [(segs[i][1] - segs[i][0], i) for i in range(len(segs)) if segs[i][1] - segs[i][0] < min_len]
        if not short or len(segs) < 2:
            break
        _, i = min(short)
        prev = segs[i - 1] if i > 0 else None
        nxt = segs[i + 1] if i + 1 < len(segs) else None
        if prev and nxt and prev[2] == nxt[2]:
            prev[1] = nxt[1]
            del segs[i:i + 2]
        elif prev and (nxt is None or prev[1] - prev[0] >= nxt[1] - nxt[0]):
            prev[1] = segs[i][1]
            del segs[i]
        else:
            nxt[0] = segs[i][0]
            del segs[i]
    out = []
    for a, b, c in segs:  # the same chord twice in a row is one chord
        if out and out[-1][2] == c and abs(out[-1][1] - a) < 1e-6 * max(abs(a), 1):
            out[-1] = (out[-1][0], b, c)
        else:
            out.append((a, b, c))
    return out


def bars(timeline, beats, meter):
    """The chords bar by bar. beats: beat positions, beats[0] on beat 1 of a bar. Each beat
    gets the chord heard most during it. Returns [(start, end, [(chord, first beat, beats)])]."""
    out = []
    j = 0
    per_beat = []
    for i in range(len(beats) - 1):
        a, b = beats[i], beats[i + 1]
        while j < len(timeline) and timeline[j][1] <= a:
            j += 1
        best, most = None, 0.0
        k = j
        while k < len(timeline) and timeline[k][0] < b:
            ov = min(b, timeline[k][1]) - max(a, timeline[k][0])
            if ov > most and timeline[k][2] is not None:
                best, most = timeline[k][2], ov
            k += 1
        per_beat.append(best)
    for s in range(0, len(per_beat), meter):
        chunk = per_beat[s:s + meter]
        runs = []
        for n, c in enumerate(chunk):
            if runs and runs[-1][0] == c:
                runs[-1][2] += 1
            else:
                runs.append([c, n, 1])
        out.append((beats[s], beats[min(s + meter, len(beats) - 1)], [tuple(r) for r in runs]))
    return out


OPEN_MIDI = [40, 45, 50, 55, 59, 64]  # the open strings, low E to high e


def scale_positions(root, ivs, max_fret=17):
    """The fingering positions of a scale: five-note scales two notes per string (the five
    pentatonic boxes), seven-note scales three per string. Position 1 starts on the root on
    the low E string. Returns [[(string 0 = low E, fret)]] – one list per position."""
    ivs = sorted(set(ivs))
    n = len(ivs)
    if n not in (5, 7):
        return []
    per = 2 if n == 5 else 3
    out = []
    for k in range(n):
        pc = (root + ivs[k]) % 12
        f0 = (pc - OPEN_MIDI[0]) % 12
        notes = []
        deg, octave = k, 0
        midi = OPEN_MIDI[0] + f0
        for s in range(6):
            for _ in range(per):
                notes.append((s, midi - OPEN_MIDI[s]))
                deg += 1
                if deg == n:
                    deg, octave = 0, octave + 1
                midi = OPEN_MIDI[0] + f0 - ivs[k] + ivs[deg] + 12 * octave
        frets = [f for _, f in notes]
        if min(frets) < 0:
            notes = [(s, f + 12) for s, f in notes]
        elif max(frets) > max_fret and min(frets) >= 12:
            notes = [(s, f - 12) for s, f in notes]
        if out:  # up the neck from position 1, where there is room
            first = min(f for _, f in out[0])
            if min(f for _, f in notes) < first and max(f for _, f in notes) + 12 <= max_fret:
                notes = [(s, f + 12) for s, f in notes]
        out.append(notes)
    return out


def blues_extra(root, position, iv=6):
    """The blues scale's ♭5 notes (iv=6; the major blues' ♭3: iv=3) that lie inside a pentatonic
    position."""
    lo = min(f for _, f in position)
    hi = max(f for _, f in position)
    pc = (root + iv) % 12
    return [(s, f) for s in range(6) for f in range(lo, hi + 1)
            if (OPEN_MIDI[s] + f) % 12 == pc]


# -- simplified chords ----------------------------------------------------------------------

def basic(chord):
    """The chord as a plain triad on its root: Am7 -> Am, Fmaj7 -> F, E7 -> E, C/E -> C,
    Bm7♭5 -> Bdim. Suspended and power chords become major."""
    if chord is None:
        return None
    r, sfx, _ = chord
    fam = SUFFIX_FAMILY.get(sfx, "M")
    return r, {"m": "m", "d": "dim", "a": "aug"}.get(fam, ""), None


def simple_timeline(timeline, min_len):
    """The chords as plain triads, without the quick ones in between (shorter than min_len,
    in the timeline's units): what to play to keep up with the song."""
    plain = [(a, b, basic(c)) for a, b, c in timeline if b > a]
    merged = []
    for a, b, c in plain:
        if merged and merged[-1][2] == c:
            merged[-1] = (merged[-1][0], b, c)
        else:
            merged.append((a, b, c))
    return simplify(merged, min_len)


_LETTERS = "CDEFGAB"
_NATURAL = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_DEGREES = {  # pentatonic and blues: which step of the full scale each note is
    (0, 2, 4, 7, 9): (1, 2, 3, 5, 6),
    (0, 3, 5, 7, 10): (1, 3, 4, 5, 7),
    (0, 3, 5, 6, 7, 10): (1, 3, 4, 5, 5, 7),  # the blue note: a flat 5
    (0, 2, 3, 4, 7, 9): (1, 2, 3, 3, 5, 6),     # major blues: the ♭3 beside the 3
}


def scale_names(root, ivs, base):
    """Note names (12, by pitch class) with the scale's notes spelled as theory writes them:
    each letter once in a seven-note scale (F♯ major: ... D♯ E♯), the blue note as a flat 5.
    The other notes keep their names from base."""
    ivs = tuple(sorted(set(ivs)))
    degrees = _DEGREES.get(ivs, tuple(range(1, len(ivs) + 1)) if len(ivs) == 7 else None)
    out = list(base)
    if degrees is None:
        return out
    letter = base[root % 12][0]
    for iv, d in zip(ivs, degrees):
        if ivs == (0, 3, 5, 6, 7, 10) and iv == 7:
            continue  # the 5 itself; the flat 5 is the one that needs its name
        L = _LETTERS[(_LETTERS.index(letter) + d - 1) % 7]
        pc = (root + iv) % 12
        diff = (pc - _NATURAL[L]) % 12
        acc = {0: "", 1: "♯", 2: "𝄪", 11: "♭", 10: "𝄫"}.get(diff)
        if acc is not None:
            out[pc] = L + acc
    return out


# -- the parts of a song: intro, verse, chorus … -------------------------------------------------

SECTION_SV = {"Intro": "Intro", "Verse": "Vers", "Chorus": "Refräng", "Pre-chorus": "Brygga",
              "Bridge": "Stick", "Instrumental": "Instrumentalt", "Outro": "Outro", "Part": "Del"}


def _bar_token(bar):
    return tuple(basic(c) for c, _, _ in bar[2]) if bar[2] else ()


def _same_phrase(p, q):
    """Two runs of bars alike: three bars in four with the same chords (or as near as that)."""
    if len(p) != len(q) or not p:
        return False
    return sum(a == b for a, b in zip(p, q)) >= 0.75 * len(p)


def sections(song_bars, vocals=None, lyric_chorus=None, phrase=4):
    """The parts of a song from its bars (as bars() gives them): where the chords repeat.
    Four-bar phrases alike are grouped; phrases that always come together make one part; a part
    heard more than once is a verse or a chorus (the one heard first is the verse), a part heard
    once is the intro (at the start), the outro (at the end) or a bridge. vocals: optional
    loudness of the vocals per bar (0–1): a verse or chorus without singing is "Instrumental".
    lyric_chorus: optional set of bar indices where the lyrics repeat (the chorus, from the lyrics).
    Returns [(first bar, number of bars, kind, number)], kind one of Intro, Verse, Chorus,
    Pre-chorus, Bridge, Instrumental, Outro; number counts the verses and choruses (else 0).
    A guess from the chords (and the singing): good for most pop and rock songs, not for all."""
    toks = [_bar_token(b) for b in song_bars]
    n = len(toks)
    if n < phrase * 2:
        return [(0, n, "Verse", 1)] if n else []
    # bars without chords at the start: the intro
    lead = 0
    while lead < n and not toks[lead]:
        lead += 1
    # where the phrases start: the offset (0–3 bars after the first chord) that repeats most
    best = (-1, lead)
    for off in range(lead, min(lead + phrase, n)):
        ph = [tuple(toks[i:i + phrase]) for i in range(off, n - phrase + 1, phrase)]
        score = sum(ph[i] == ph[j] for i in range(len(ph)) for j in range(i + 1, len(ph)))  # exact: a fair count
        if score > best[0]:
            best = (score, off)
    start = best[1]
    starts = list(range(start, n, phrase))
    phrases = [tuple(toks[i:i + phrase]) for i in starts]
    # alike phrases: one letter each
    reps, ids = [], []
    for p in phrases:
        for k, r in enumerate(reps):
            if _same_phrase(p, r):
                ids.append(k)
                break
        else:
            reps.append(p)
            ids.append(len(reps) - 1)
    # parts: runs of the same phrase, then runs that always come together are one part
    runs = []  # [letters, first phrase, phrases]
    for i, k in enumerate(ids):
        if runs and runs[-1][0] == (k,) and len(phrases[i]) == phrase:
            runs[-1][2] += 1
        else:
            runs.append([(k,), i, 1])
    merged = True
    while merged and len(runs) > 2:
        merged = False
        sig = [r[0] for r in runs]
        for a in set(sig):
            pos = [i for i, s in enumerate(sig) if s == a]
            if len(pos) < 2 or pos[-1] == len(sig) - 1:
                continue
            # a phrase played twice or more in a row (as a chorus often is) stays a part of its
            # own, and a part is at most four phrases (16 bars)
            if any(runs[i][2] > len(runs[i][0]) or runs[i + 1][2] > len(runs[i + 1][0])
                   or len(runs[i][0]) + len(runs[i + 1][0]) > 4 for i in pos):
                continue
            nxt = {sig[i + 1] for i in pos}
            if len(nxt) != 1:
                continue
            b = nxt.pop()
            if b == a or [i for i, s in enumerate(sig) if s == b] != [i + 1 for i in pos]:
                continue
            for i in reversed(pos):  # a is always followed by b, and b always follows a: one part
                runs[i] = [runs[i][0] + runs[i + 1][0], runs[i][1], runs[i][2] + runs[i + 1][2]]
                del runs[i + 1]
            merged = True
            break
    parts = []
    for letters, first, count in runs:
        b0 = starts[first]
        b1 = starts[first + count] if first + count < len(starts) else n
        parts.append([b0, b1 - b0, letters])
    if start > 0:
        parts.insert(0, [0, start, None])
    # names
    seen = {}
    for p in parts:
        seen.setdefault(p[2], []).append(p)
    repeated = [s for s in dict.fromkeys(p[2] for p in parts) if s is not None and len(seen[s]) > 1]
    names = {}
    if not repeated:  # one pattern over and over (a loop, a blues): verses
        long = [p[2] for p in parts if p[2] is not None and p[1] >= 2 * phrase]
        if long:
            repeated = [max(long, key=lambda s_: sum(p[1] for p in seen[s_]))]
    if repeated:
        names[repeated[0]] = "Verse"
        if len(repeated) > 1:
            names[repeated[1]] = "Chorus"
        for s in repeated[2:]:
            # a part always between a verse and a chorus: the pre-chorus
            between = all(0 < parts.index(p) < len(parts) - 1
                          and names.get(parts[parts.index(p) - 1][2]) == "Verse"
                          and names.get(parts[parts.index(p) + 1][2]) == "Chorus" for p in seen[s])
            names[s] = "Pre-chorus" if between else "Part"
        # verse and chorus the other way round: the chorus is the part that ends the song,
        # or the one the lyrics repeat
        if len(repeated) > 1:
            v, c = repeated[0], repeated[1]
            def lyric_share(s):
                if not lyric_chorus:
                    return 0.0
                bars_ = [i for p in seen[s] for i in range(p[0], p[0] + p[1])]
                return sum(i in lyric_chorus for i in bars_) / max(1, len(bars_))
            if lyric_chorus and lyric_share(v) > lyric_share(c) + 0.2:
                names[v], names[c] = "Chorus", "Verse"
    out, count = [], {}
    for i, (b0, nb, s) in enumerate(parts):
        kind = names.get(s)
        if kind is None:
            kind = "Intro" if i == 0 else "Outro" if i == len(parts) - 1 else "Bridge"
        if vocals is not None and kind in ("Verse", "Chorus", "Pre-chorus", "Part", "Bridge"):
            v = vocals[b0:b0 + nb]
            if v and max(v) < 0.12:
                kind = "Instrumental"
        if out and out[-1][2] == kind and kind in ("Intro", "Outro", "Instrumental", "Bridge"):
            out[-1] = (out[-1][0], out[-1][1] + nb, kind, 0)
            continue
        num = 0
        if kind in ("Verse", "Chorus"):
            count[kind] = count.get(kind, 0) + 1
            num = count[kind]
        out.append((b0, nb, kind, num))
    return out


def section_name(sec, sv=False):
    kind, num = sec[2], sec[3]
    name = SECTION_SV.get(kind, kind) if sv else kind
    return f"{name} {num}" if num else name
