# Stämma – a voice that says the next chord, counts down to it and names the parts of the song.
# Copyright (C) 2026 Jon Solberg. GNU GPL v3 or later; see LICENSE.
#
# The words are short clips made beforehand with Piper voices (tools/make_voice.py), one folder
# per voice in assets/voice: en_female, en_male, sv_female, sv_male. Here they are only played,
# so no speech engine is needed in the app and it works offline.

import os
import sys

import numpy as np

import harmony

LANGS = {"en": "English", "sv": "Svenska"}
GENDERS = {"female": "Female", "male": "Male"}
LEVELS = ["Quiet", "Normal", "Chatty"]
LEVEL_TIPS = {
    "Quiet": "Only the chord's name, a beat before it comes – and only chords that last a bar or more",
    "Normal": "The chord's name two beats before it comes, and the parts of the song (verse, chorus …)",
    "Chatty": "The parts of the song, and a count-down to each chord: “G – three, two, one”",
}

# the chord names said: root spelled as shown (C♯ or D♭), and the kind of chord, kept simple
ROOTS = ["C", "C#", "Db", "D", "D#", "Eb", "E", "F", "F#", "Gb", "G", "G#", "Ab", "A", "A#", "Bb", "B"]
KINDS = ["", "m", "7", "maj7", "m7", "dim", "aug", "sus", "6", "m6", "5"]
SECTIONS = ["Intro", "Verse", "Chorus", "Pre-chorus", "Bridge", "Instrumental", "Outro"]
NUMBERS = ["one", "two", "three", "four"]

_EN_ROOT = {"C": "C", "D": "D", "E": "E", "F": "F", "G": "G", "A": "A", "B": "B"}
_EN_KIND = {"": "", "m": "minor", "7": "seven", "maj7": "major seven", "m7": "minor seven",
            "dim": "diminished", "aug": "augmented", "sus": "suss", "6": "six", "m6": "minor six", "5": "five"}
_SV_ROOT = {"C": "C", "C#": "Ciss", "Db": "Dess", "D": "D", "D#": "Diss", "Eb": "Ess", "E": "E", "F": "F",
            "F#": "Fiss", "Gb": "Gess", "G": "G", "G#": "Giss", "Ab": "Ass", "A": "A", "A#": "Aiss",
            "Bb": "Bess", "B": "B"}
_SV_KIND = {"": "", "m": "moll", "7": "sju", "maj7": "maj sju", "m7": "moll sju", "dim": "dim",
            "aug": "plus", "sus": "sus", "6": "sex", "m6": "moll sex", "5": "kvint"}
_SV_SECTION = {"Intro": "Intro", "Verse": "Vers", "Chorus": "Refräng", "Pre-chorus": "Brygga",
               "Bridge": "Stick", "Instrumental": "Solo", "Outro": "Outro"}
_SV_NUMBER = {"one": "ett", "two": "två", "three": "tre", "four": "fyra"}


def phrases(lang):
    """{clip id: text to say} for one language."""
    out = {}
    for r in ROOTS:
        for k in KINDS:
            if lang == "sv":
                text = _SV_ROOT[r] + (" " + _SV_KIND[k] if k else "")
            else:
                name = r[0] + (" sharp" if r.endswith("#") else " flat" if r.endswith("b") else "")
                text = name + (" " + _EN_KIND[k] if k else "")
            out[chord_id(r, k)] = text
    for s in SECTIONS:
        out["sec_" + s.lower()] = _SV_SECTION[s] if lang == "sv" else s
    for n in NUMBERS:
        out["n_" + n] = _SV_NUMBER[n] if lang == "sv" else n
    return out


def chord_id(root, kind):
    return "c_" + root.replace("#", "s").replace("b", "f") + "_" + (kind or "maj")


def kind_of(sfx):
    """A chord suffix as the voice says it: extensions dropped (C9 → C seven)."""
    fam = harmony.SUFFIX_FAMILY.get(sfx, "M")
    if sfx in ("7", "9", "11", "13", "7♭9", "7♯9", "7sus4"):
        return "7" if sfx != "7sus4" else "sus"
    if sfx in ("maj7", "maj9"):
        return "maj7"
    if sfx in ("m7", "m9", "m11"):
        return "m7"
    if sfx in ("dim", "dim7", "m7♭5"):
        return "dim"
    if sfx in ("6", "m6", "5", "aug"):
        return sfx
    if sfx in ("sus2", "sus4"):
        return "sus"
    return {"m": "m", "d": "dim", "a": "aug", "s": "sus"}.get(fam, "")


def clip_for(chord, spell):
    """(root, suffix, bass) and a spelling (12 names, ♯/♭) -> the clip id saying it."""
    if chord is None:
        return None
    name = spell[chord[0] % 12].replace("♯", "#").replace("♭", "b")
    if name not in ROOTS:
        name = harmony.MIXED[chord[0] % 12].replace("♯", "#").replace("♭", "b")
    return chord_id(name, kind_of(chord[1]))


def voice_folder():
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "assets", "voice")


def available():
    """The voices there are clips for: ["en_female", …]."""
    f = voice_folder()
    try:
        return sorted(d for d in os.listdir(f) if os.path.isdir(os.path.join(f, d)))
    except OSError:
        return []


class Voice:
    """Says the chords ahead of time, in time with the beat. render() gives the voice for a stretch
    of the song; what it says follows from the chords and the beat alone, so the same place in a
    song always sounds the same, block after block."""

    def __init__(self, sr):
        self.sr = sr
        self.lang, self.gender, self.level = "en", "female", "Normal"
        self.clips = {}
        self._loaded = None
        self.said = {}       # start position -> clip id, for words already begun (kept as they are)
        self._plan_key = None
        self._plan = []
        self._sections = (None, [])

    def configure(self, lang=None, gender=None, level=None):
        if lang:
            self.lang = lang
        if gender:
            self.gender = gender
        if level:
            self.level = level
        self._plan_key = None
        self.said = {}

    def _load(self):
        name = f"{self.lang}_{self.gender}"
        if self._loaded == name:
            return bool(self.clips)
        self._loaded = name
        self.clips = {}
        self._fast = {}
        folder = os.path.join(voice_folder(), name)
        if not os.path.isdir(folder):
            return False
        try:
            import soundfile as sf
        except Exception:
            return False
        for fn in os.listdir(folder):
            if not fn.endswith((".ogg", ".wav", ".flac")):
                continue
            try:
                x, sr = sf.read(os.path.join(folder, fn), dtype="float32", always_2d=True)
            except Exception:
                continue
            x = x.mean(axis=1)
            if sr != self.sr:
                n = int(round(len(x) * self.sr / sr))
                x = np.interp(np.arange(n) * (sr / self.sr), np.arange(len(x)), x).astype(np.float32)
            self.clips[os.path.splitext(fn)[0]] = x
        return bool(self.clips)

    def _faster(self, c, f):
        """A clip said f times faster (a little higher, like a tape run fast)."""
        f = round(f / 0.05) * 0.05
        key = (c, f)
        cache = self.__dict__.setdefault("_fast", {})
        if key not in cache:
            x = self.clips[c]
            n = max(1, int(len(x) / f))
            cache[key] = np.interp(np.arange(n) * f, np.arange(len(x)), x).astype(np.float32)
        return cache[key]

    def reset(self):
        """A jump in the song, or a new one."""
        self.said = {}
        self._plan_key = None

    # -- what to say, and when -----------------------------------------------------------------
    def _song_sections(self, tl, grid):
        """The first sample of each part of the song: {position: kind}."""
        if grid is None or not tl:
            return {}
        key = (len(tl), tl[-1][1], grid.meter, round(grid.period or 0))
        if self._sections[0] == key:
            return self._sections[1]
        out = {}
        try:
            start, end = tl[0][0], tl[-1][1]
            k = grid.beat_number(start)
            k -= (k - grid.downbeat_k) % grid.meter
            beats = []
            while len(beats) < 20000:
                b = grid.beat_pos(k)
                beats.append(b)
                if b >= end and (k - grid.downbeat_k) % grid.meter == 0:
                    break
                k += 1
            bars = harmony.bars(tl, beats, grid.meter)
            for sec in harmony.sections(bars):
                if sec[2] != "Intro" and sec[0] < len(bars):
                    out[bars[sec[0]][0]] = sec[2]
        except Exception:
            out = {}
        self._sections = (key, out)
        return out

    def plan(self, tl, grid, spell, a, b):
        """[(position, clip id)] for words that start from a − 2 s to b."""
        level = self.level
        period = grid.period if grid is not None and grid.period else None
        beat = period or 0.5 * self.sr
        # the quick changes are left out: under a bar (Quiet), two beats (Normal) or one beat (Chatty)
        meter = grid.meter if grid is not None else 4
        min_beats = {"Quiet": meter, "Normal": 1.5, "Chatty": 0.9}[level]
        shortest = min_beats * beat
        if level != "Quiet":  # a chord of a second or more is always said, whatever the beat
            shortest = min(shortest, 1.0 * self.sr)
        clean = harmony.simplify([s for s in tl if s[2] is not None], shortest)
        secs = self._song_sections(tl, grid) if level != "Quiet" else {}
        lo = a - 2 * self.sr
        events = []
        prev = None
        for i, (s, e, c) in enumerate(clean):
            if prev is not None and c == prev[2]:
                prev = (prev[0], e, c)
                continue
            last = prev
            prev = (s, e, c)
            if s < lo - 8 * beat or s > b + 8 * beat:
                continue
            clip = clip_for(c, spell)
            if clip is None:
                continue
            sec = None
            for p, kind in secs.items():
                if abs(p - s) < 0.6 * beat:
                    sec = kind
                    break
            if grid is None:  # no beat yet: the name a second before
                if sec and level != "Quiet":
                    events.append((s - 2.2 * self.sr, "sec_" + sec.lower()))
                events.append((s - 1.0 * self.sr, clip))
                continue
            k = grid.beat_number(s)
            room = (s - last[0]) / beat if last is not None else 8  # beats since the change before
            at = lambda n: grid.beat_pos(k - n)
            if level == "Quiet":
                events.append((at(1), clip))
            elif level == "Normal" or room < 2.9 or period < 0.3 * self.sr:
                if sec and room >= 3.9:
                    events.append((at(4), "sec_" + sec.lower()))
                events.append((at(2 if room >= 2.5 else 1), clip))
            else:  # Chatty: "G – three, two, one" (or "G – two, one"), the part's name first where one starts
                if sec and room >= 3.9:
                    events.append((at(4), "sec_" + sec.lower()))
                    events.append((at(2), clip))
                    events.append((at(1), "n_one"))
                elif room >= 3.9:
                    events.append((at(4), clip))
                    events.append((at(3), "n_three"))
                    events.append((at(2), "n_two"))
                    events.append((at(1), "n_one"))
                else:
                    events.append((at(3), clip))
                    events.append((at(2), "n_two"))
                    events.append((at(1), "n_one"))
        return [(int(p), c) for p, c in events if lo <= p < b]

    def render(self, a, n, tl, grid, spell):
        """The voice for positions [a, a + n), mono float32."""
        out = np.zeros(n, np.float32)
        if not tl or not self._load():
            return out
        b = a + n
        # only the chords near here (a long evening listening live gathers thousands); the parts
        # of the song are found from the last six minutes
        tl = [x for x in tl if x[1] > a - 360 * self.sr and x[0] < b + 30 * self.sr]
        if not tl:
            return out
        events = dict(self.plan(tl, grid, spell, a, b))
        # words already begun stay as they were, even if the chords were heard again since
        for p, c in list(self.said.items()):
            if p + len(self.clips.get(c, ())) < a - 2 * self.sr:
                del self.said[p]
            else:
                events = {q: d for q, d in events.items() if abs(q - p) > 0.25 * self.sr}
                events[p] = c
        # words that would talk over each other: a chord's name always gets said – it cuts off a
        # word still going, and is said faster when there is little time; a count that doesn't fit
        # is left out, and so is the part's name before a chord's
        prio = lambda c: 0 if c.startswith("n_") else 1 if c.startswith("sec_") else 2
        kept = []
        for p, c in sorted(events.items()):
            if c not in self.clips:
                continue
            if kept:
                q, d = kept[-1]
                if p < q + len(self.clips[d]) * 0.72 - 0.03 * self.sr:  # (said up to 40 % faster)
                    if prio(c) < prio(d):
                        continue
                    if prio(d) < prio(c) and q not in self.said:
                        kept.pop()
            kept.append((p, c))
        for k, (p, c) in enumerate(kept):
            x = self.clips[c]
            gap = kept[k + 1][0] - p if k + 1 < len(kept) else None
            if gap is not None and len(x) > gap:
                x = self._faster(c, min(1.4, len(x) / max(1, gap) * 1.03))
                if len(x) > gap:  # still too long: cut short, with a quick fade
                    x = x[:max(1, gap)].copy()
                    f = min(len(x), int(0.015 * self.sr))
                    x[-f:] *= np.linspace(1, 0, f, dtype=np.float32)
            if p < a and p + len(x) <= a:
                continue
            if p < b:
                self.said[p] = c
            i0, j0 = max(p, a), min(p + len(x), b)
            if j0 > i0:
                out[i0 - a:j0 - a] += x[i0 - p:j0 - p]
        return out
