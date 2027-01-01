# Stämma – a song's chords (and lyrics) exported: a PDF lead sheet, MusicXML, Guitar Pro 5 and ChordPro.
# Copyright (C) 2026 Jon Solberg. GNU GPL v3 or later; see LICENSE.
#
# The chords are Stämma's own (found with ChordNet), checked first (check_chords). The lyrics,
# when wanted, come from LRCLIB (lrclib.net), an open database of song lyrics with timestamps.

import json
import os
import re
import urllib.parse
import urllib.request
from xml.sax.saxutils import escape

import harmony

LRCLIB = "https://lrclib.net/api"
USER_AGENT = "Stamma (https://github.com/jonsolberg/stamma)"

# key signatures: the major key's tonic -> sharps (+) or flats (−)
FIFTHS = {0: 0, 7: 1, 2: 2, 9: 3, 4: 4, 11: 5, 6: 6, 1: -5, 8: -4, 3: -3, 10: -2, 5: -1}


class Lead:
    """The song to export. bars: [(start s, end s, [(chord, first beat, beats)])], sections as
    harmony.sections() gives them, lyrics: [(time s, line)] or None."""

    def __init__(self, title, artist, key, bpm, meter, bars, sections, lyrics=None, synced=False, album=""):
        self.title, self.artist, self.album = title or "Untitled", artist or "", album or ""
        self.length = None  # the song's length in seconds, when known (to find its lyrics)
        self.key, self.bpm, self.meter = key, bpm, meter
        self.bars, self.sections = bars, sections
        self.lyrics, self.synced = lyrics, synced
        self.spell = harmony.key_spell(*key) if key else harmony.MIXED
        self.capo = 0  # the guitar shapes are played above a capo on this fret (0: no capo)

    def choose_capo(self, mode):
        """mode: "auto" (the capo that turns the most barre chords into open ones), "off", or a fret."""
        if mode == "auto":
            self.capo = harmony.best_capo([(c, k) for _, _, parts in self.bars for c, _, k in parts])
        else:
            self.capo = mode if isinstance(mode, int) else 0

    def name(self, chord):
        return harmony.name(chord, self.spell) if chord is not None else ""

    def chords(self):
        """Every chord in the song, in the order they first come."""
        return list(dict.fromkeys(c for _, _, parts in self.bars for c, _, _ in parts if c is not None))

    def section_at(self, bar):
        for sec in self.sections:
            if sec[0] <= bar < sec[0] + sec[1]:
                return sec
        return None

    def key_text(self):
        return harmony.key_name(*self.key) if self.key else ""

    def file_name(self):
        base = f"{self.artist} - {self.title}" if self.artist else self.title
        return re.sub(r"[^\w .\-]+", "", base, flags=re.UNICODE).strip() or "Song"


def lead_from(timeline, sr, beats, meter, key, title, artist, bpm=None, vocals=None, offset=0.0):
    """The Lead for a song from Stämma's chord timeline (samples at sr), its beats (samples, the
    first on beat 1 of a bar) and meter. offset: seconds where the song starts (live songs)."""
    bars = harmony.bars(timeline, beats, meter)
    secs = harmony.sections(bars, vocals)
    bars_s = [((a - offset * sr) / sr, (b - offset * sr) / sr, parts) for a, b, parts in bars]
    if bpm is None and len(beats) > 2:
        import numpy as np
        bpm = 60.0 * sr / float(np.median(np.diff(beats)))
    return Lead(title, artist, key, bpm, meter, bars_s, secs)


# -- the parts of a song, saved with it -------------------------------------------------------

PARTS_FILE = "parts.json"


def save_parts(folder, lead, source=""):
    """The parts the export used in the song's folder, so the chord sheet shows the same:
    [[start s, kind, number]], and where they came from: "hand" (corrected in the export),
    "named" (the lyrics name them), "lyrics", "ai" or "chords"."""
    data = {"version": 1, "from": source, "parts": [[round(lead.bars[s_[0]][0], 3), s_[2], s_[3]]
                                     for s_ in lead.sections if s_[0] < len(lead.bars)]}
    with open(os.path.join(folder, PARTS_FILE), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


def sections_from_times(saved, starts, nbars, times=None):
    """[(start s, kind, number)] as sections of bars [(first bar, bars, kind, number)]: each
    part starts at the bar nearest its time. Two parts on one bar: the earlier was shorter than
    a bar (a moment of intro before the verse), so the later starts there. Verses and choruses
    are numbered again (a part may have gone)."""
    if not saved or not starts:
        return []
    firsts = []
    for t, kind, _ in saved:
        i = min(range(len(starts)), key=lambda k: abs(starts[k] - t))
        if firsts and i <= firsts[-1][0]:
            firsts.pop()
        if not firsts or firsts[-1][1] != kind:
            firsts.append((i, kind))
    out, count = [], {}
    for k, (i, kind) in enumerate(firsts):
        end = firsts[k + 1][0] if k + 1 < len(firsts) else nbars
        num = 0
        if kind in ("Verse", "Chorus"):
            count[kind] = num = count.get(kind, 0) + 1
        if end > i:
            out.append((i, end - i, kind, num))
    if times is not None:  # each part's own start time (the AI's are finer than a bar)
        exact = {}
        for t, kind, _ in saved:
            i = min(range(len(starts)), key=lambda k: abs(starts[k] - t))
            exact[i] = t
        times.clear()
        times.update({sec[0]: exact[sec[0]] for sec in out if sec[0] in exact})
    return out


def parts_source(folder):
    """Where the parts saved with the song came from (see save_parts); "" if not said."""
    try:
        with open(os.path.join(folder, PARTS_FILE), encoding="utf-8") as f:
            return str(json.load(f).get("from", ""))
    except (OSError, ValueError, AttributeError):
        return ""


def firm_parts(folder):
    """Parts saved with the song that nothing found later should replace: corrected by hand,
    or named in the lyrics."""
    return parts_source(folder) in ("hand", "named")


def load_parts(folder):
    """[(start s, kind, number)] saved with the song, or None."""
    try:
        with open(os.path.join(folder, PARTS_FILE), encoding="utf-8") as f:
            d = json.load(f)
        if d.get("version") == 1:
            return [(float(t), str(k), int(n)) for t, k, n in d["parts"]]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


# -- lyrics ----------------------------------------------------------------------------------

def clean_title(title):
    """A title as LRCLIB knows it: without "- Remastered 2011", "(Live)", "[Official Video]", a BPM
    ("95 BPM", "95.1 BPM", even "95 (2).1 BPM"), or a copy number like "(2)"."""
    t = re.sub(r"\s*\d{2,3}(?:\s*\(\d+\))?(?:[.,]\d+)?\s*BPM\b.*$", "", title, flags=re.I)
    t = re.sub(r"\s*\(\d+\)\s*$", "", t)
    t = re.sub(r"\s*[\(\[][^\)\]]*(remaster|live|version|edit|mix|video|audio|mono|stereo|deluxe|bonus)[^\)\]]*[\)\]]",
               "", t, flags=re.I)
    t = re.sub(r"\s+-\s+.*(remaster|live|version|edit|mix|mono|stereo).*$", "", t, flags=re.I)
    return t.strip() or title


def guess_from_folder(folder, artist="", title=""):
    """(artist, title, album) of a song saved by Stämma, from its folders:
    Music/Stämma/<Artist – Album>/<Title 120 BPM>/ – the BPM, copy numbers like "(2)" and the like
    taken away. Folders of other shapes give what they can."""
    name = os.path.basename(os.path.normpath(folder))
    parent = os.path.basename(os.path.dirname(os.path.normpath(folder)))
    t = clean_title(name)
    album = ""
    for sep in (" – ", " — ", " - "):
        if sep in parent:
            artist, album = (x.strip() for x in parent.split(sep, 1))
            break
    else:
        if parent and parent.lower() not in ("stämma", "stamma", "music", "musik", "recordings"):
            artist = artist or parent
    for sep in (" – ", " - "):  # "Artist - Title" in the song's own folder name
        if sep in t and not artist:
            artist, t = (x.strip() for x in t.split(sep, 1))
    return artist, t or title, album


def fetch_lyrics(artist, title, duration=None, album=None, timeout=20, log=None):
    """The song's lyrics from LRCLIB: ([(time s or None, line)], synced) or (None, False).
    First the exact song (when its length is known), then a search by title and artist, then a
    free search. Well-known songs answer with long lists, so the wait is generous."""
    title2 = clean_title(title)
    urls = []
    if duration:
        q = {"artist_name": artist, "track_name": title2, "duration": str(int(round(duration)))}
        if album:
            q["album_name"] = album
        urls.append(f"{LRCLIB}/get?" + urllib.parse.urlencode(q))
    if artist:
        urls.append(f"{LRCLIB}/search?" + urllib.parse.urlencode({"track_name": title2, "artist_name": artist}))
    urls.append(f"{LRCLIB}/search?" + urllib.parse.urlencode({"q": f"{artist} {title2}".strip()}))
    data = None
    for url in urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                got = json.loads(r.read().decode("utf-8"))
        except Exception as ex:
            if log:
                log(f"LRCLIB {url}: {type(ex).__name__}: {ex}")
            continue
        if isinstance(got, list):  # a search: the best match, one with timestamps if there is one
            got = [x for x in got if x.get("syncedLyrics") or x.get("plainLyrics")]
            got = sorted(got, key=lambda x: (not x.get("syncedLyrics"),
                                             abs((x.get("duration") or 0) - (duration or 0)) if duration else 0))
            got = got[0] if got else None
        if got and (got.get("syncedLyrics") or got.get("plainLyrics")):
            data = got
            break
    if not data:
        return None, False
    if data.get("syncedLyrics"):
        return parse_lrc(data["syncedLyrics"]), True
    return [(None, line.strip()) for line in data["plainLyrics"].splitlines()], False


def parse_lrc(text):
    """[(time s, line)] from LRC. A part's name in brackets ("[Chorus]") is kept as a line of its own;
    a name with no time of its own takes the time of the line after it."""
    out = []
    pending = []
    for line in text.splitlines():
        stamps = re.findall(r"\[(\d+):(\d+(?:\.\d+)?)\]", line)
        words = re.sub(r"\[\d+:\d+(?:\.\d+)?\]", "", line).strip()
        if not stamps:
            if marker(words):
                pending.append(words)
            continue
        for m, s in stamps:
            t = int(m) * 60 + float(s)
            for p in pending:
                out.append((t - 0.01, p))
            pending = []
            out.append((t, words))
    out.sort(key=lambda x: x[0])
    return out


_MARK = re.compile(r"^[\[\(]?\s*(intro|verse|vers|chorus|refrain|refräng|hook|pre[- ]?chorus|bridge|stick|"
                   r"middle ?8|solo|instrumental|interlude|outro|post[- ]?chorus)\s*(\d+)?\s*[^\]\)]*[\]\):]?\s*$", re.I)
_KINDS = {"intro": "Intro", "verse": "Verse", "vers": "Verse", "chorus": "Chorus", "refrain": "Chorus",
          "refräng": "Chorus", "hook": "Chorus", "bridge": "Bridge", "stick": "Bridge", "middle 8": "Bridge",
          "middle8": "Bridge", "solo": "Instrumental", "instrumental": "Instrumental", "interlude": "Instrumental",
          "outro": "Outro"}


def marker(text):
    """A part's name written in the lyrics ("[Chorus]", "Verse 2:", "(Bridge)") -> kind, else None."""
    if not text or len(text) > 40:
        return None
    m = _MARK.match(text.strip())
    if not m:
        return None
    w = m.group(1).lower()
    if w.startswith("pre"):
        return "Pre-chorus"
    if w.startswith("post"):
        return "Chorus"
    return _KINDS.get(w, _KINDS.get(w.replace(" ", ""), None))


def vocal_envelope(x, sr, hop=0.05):
    """How loud the singing is every hop seconds (0–1), from the vocal track (int16 or float,
    mono or stereo) – to place the lyrics on it."""
    import numpy as np
    y = x.astype(np.float32)
    if x.dtype == np.int16:
        y /= 32768.0
    if y.ndim == 2:
        y = y.mean(axis=1)
    step = max(1, int(round(hop * sr)))
    n = len(y) // step
    if n < 10:
        return None
    env = np.sqrt((y[:n * step].reshape(n, step) ** 2).mean(axis=1))
    top = float(np.percentile(env, 95))
    return np.clip(env / top, 0.0, 1.0) if top > 0 else None


def _sung_mask(lines, n, hop, shift):
    """Which hops are sung, with the lyrics moved by shift seconds: each line from its time over
    three quarters of the way to the next line (the rest is often a breath), at most 5 s."""
    import numpy as np
    m = np.zeros(n, bool)
    for k, (t, w) in enumerate(lines):
        if not w:
            continue
        end = lines[k + 1][0] if k + 1 < len(lines) else t + 4
        a, b = int((t + shift) / hop), int((t + min(0.75 * (end - t), 5.0) + shift) / hop)
        a, b = max(0, a), min(n, b)
        if b > a:
            m[a:b] = True
    return m


def lyric_shift(lead, env, hop=0.05, most=12.0):
    """How far to move synced lyrics so their lines lie where the singing is (a recording may
    start a little before or after the one LRCLIB timed): every shift up to most seconds is tried
    on the whole song, and 0 is kept unless another fits clearly better."""
    import numpy as np
    lines = [(t, w) for t, w in (lead.lyrics or []) if t is not None and not marker(w)]
    if env is None or len(lines) < 4:
        return 0.0
    n = len(env)

    def score(shift):
        m = _sung_mask(lines, n, hop, shift)
        if m.all() or not m.any():
            return -1.0
        return float(env[m].mean() - env[~m].mean())

    shifts = np.arange(-most, most + hop / 2, hop)
    scores = np.array([score(s_) for s_ in shifts])
    top = float(scores.max())
    # with evenly spaced lines, moving them a whole line also fits the singing (now and then a
    # little better): of the places that fit nearly as well as the best (within 6 %), the
    # smallest move – a recording is seldom more than a second or two off LRCLIB's timing
    near = [i for i in range(len(shifts)) if scores[i] >= 0.94 * top
            and (i == 0 or scores[i] >= scores[i - 1]) and (i == len(shifts) - 1 or scores[i] >= scores[i + 1])]
    best = min(near, key=lambda i: abs(shifts[i])) if near else int(np.argmax(scores))
    if scores[best] - score(0.0) < 0.03:  # no better than where LRCLIB put them
        return 0.0
    return float(shifts[best])


def align_lyrics(lead, env=None, hop=0.05):
    """Synced lyrics moved to where the singing is (see lyric_shift). Returns the shift."""
    if not lead.lyrics or not lead.synced or env is None:
        return 0.0
    shift = lyric_shift(lead, env, hop)
    if shift:
        lead.lyrics = [(t + shift if t is not None else None, w) for t, w in lead.lyrics]
    return shift


def lyric_lines(lead):
    """[(time, end, text)] of the sung lines (empty lines dropped), each ending where the next begins."""
    if not lead.lyrics or not lead.synced:
        return []
    ls = [(t, w) for t, w in lead.lyrics if t is not None and not marker(w)]
    end = lead.bars[-1][1] if lead.bars else (ls[-1][0] + 4 if ls else 0)
    out = []
    for i, (t, w) in enumerate(ls):
        nxt = ls[i + 1][0] if i + 1 < len(ls) else end
        if w:
            out.append((t, min(nxt, t + 12), w))
    return out


def pickup(lead):
    """How long before a bar line a sung line may start and still belong to the part after it:
    a beat and a half (a line often starts on the last beat of the bar before)."""
    if not lead.bars:
        return 0.3
    return 1.5 * (lead.bars[0][1] - lead.bars[0][0]) / max(1, lead.meter)


def snap_to_lines(lead):
    """The parts' first bars moved to the singing, so each sung line is in the right part.
    With the parts' own start times (lead.part_times – the AI's, finer than a bar): a part's
    first line is the first one sung from just before its start (a pickup), and the part starts
    in that line's bar. Without them: a line starting within a bar of a part's first bar is taken
    as its first – except for an instrumental part, which starts where the singing stops.
    Lines are taken as they are timed now (after align_lyrics)."""
    if not lead.sections or not lead.bars or not lead.synced:
        return lead.sections
    lines = [t for t, w in (lead.lyrics or []) if t is not None and w and not marker(w)]
    if not lines:
        return lead.sections
    starts = [b[0] for b in lead.bars]
    bar = (lead.bars[0][1] - lead.bars[0][0])
    up = pickup(lead)
    times = getattr(lead, "part_times", None) or {}
    secs = sorted(lead.sections, key=lambda x: x[0])

    def bar_of(line):  # the bar a line belongs to: the last that starts no later than a pickup after it
        if line < starts[0] - up:
            return 0
        return max(k for k in range(len(starts)) if starts[k] - up <= line)

    firsts = [secs[0][0]]
    for sec in secs[1:]:
        b0 = sec[0]
        if b0 >= len(starts) or (sec[2] == "Instrumental" and b0 not in times):
            firsts.append(b0)
            continue
        if b0 in times:
            t0 = times[b0]
            after = [t for t in lines if t >= t0 - min(up, 0.8)]
            line = after[0] if after and after[0] - t0 < bar else None
        else:
            t0 = starts[b0]
            near = [t for t in lines if abs(t - t0) < bar]
            line = min(near, key=lambda t: abs(t - t0)) if near else None
        nb = bar_of(line) if line is not None else b0
        firsts.append(nb if firsts[-1] < nb < len(starts) else b0)
    out = []
    for k, sec in enumerate(secs):
        end = firsts[k + 1] if k + 1 < len(secs) else len(lead.bars)
        if end > firsts[k]:
            out.append((firsts[k], end - firsts[k], sec[2], sec[3]))
    return out


def chord_changes(lead):
    """[(time s, chord)] where the chords change."""
    out = []
    for a, b, parts in lead.bars:
        beat = (b - a) / max(1, sum(n for _, _, n in parts))
        for c, first, n in parts:
            t = a + first * beat
            if c is not None and (not out or out[-1][1] != c):
                out.append((t, c))
    return out


def place_chords(line, changes, t0, t1, current):
    """Chords over a lyric line: [(character index, chord)], each at the start of the word sung
    when it comes (the line's time spread evenly over its letters); the chord already playing first."""
    out = []
    inside = [(t, c) for t, c in changes if t0 + 0.15 <= t < t1]
    if current is not None and (not inside or inside[0][0] > t0 + 0.6):
        out.append((0, current))
    for t, c in inside:
        i = int(round((t - t0) / max(0.1, t1 - t0) * len(line)))
        i = min(max(i, 0), max(len(line) - 1, 0))
        while 0 < i < len(line) and line[i - 1] != " ":
            i -= 1
        if out and i < out[-1][0]:
            i = out[-1][0]
        out.append((i, c))
    return out


# -- checking the chords ---------------------------------------------------------------------

def _degree_ok(key, chord):
    """'diatonic', 'common' (borrowed, secondary dominant) or 'unusual'."""
    tonic, minor = key
    r, sfx, _ = chord
    fam = harmony.SUFFIX_FAMILY.get(sfx, "M")
    q = {"m": "m", "d": "d", "a": "a"}.get(fam, "M")
    d = (r - tonic) % 12
    if minor:
        dia = {0: "m", 2: "d", 3: "M", 5: "m", 7: "m", 8: "M", 10: "M"}
        common = {(7, "M"), (5, "M"), (2, "m"), (0, "M"), (11, "d"), (1, "M")}
    else:
        dia = {0: "M", 2: "m", 4: "m", 5: "M", 7: "M", 9: "m", 11: "d"}
        common = {(10, "M"), (8, "M"), (3, "M"), (5, "m"), (2, "M"), (4, "M"), (9, "M"), (0, "M"), (6, "d")}
    if dia.get(d) == q or (q == "M" and sfx in ("sus2", "sus4", "5") and d in dia):
        return "diatonic"
    if (d, q) in common or q == "M" and sfx == "7":
        return "common"
    return "unusual"


def check_chords(lead):
    """Chords that may be wrong, to look at before exporting: [{bar, chord, why, fix}] where fix
    is a chord to use instead, or None to leave it out (it joins the chord before it)."""
    issues = []
    count = {}
    beats_of = {}
    for i, (_, _, parts) in enumerate(lead.bars):
        for c, _, n in parts:
            if c is not None:
                count[c] = count.get(c, 0) + 1
                beats_of[c] = beats_of.get(c, 0) + n
    # 1. the same part of the song played again, but one bar has another chord than the rest
    by_kind = {}
    for sec in lead.sections:
        if sec[2] in ("Verse", "Chorus", "Pre-chorus"):
            by_kind.setdefault((sec[2], sec[1]), []).append(sec[0])
    for (kind, nb), firsts in by_kind.items():
        if len(firsts) < 3:
            continue
        for k in range(nb):
            toks = [tuple(c for c, _, _ in lead.bars[f + k][2]) for f in firsts if f + k < len(lead.bars)]
            most = max(set(toks), key=toks.count)
            if toks.count(most) < 2 or toks.count(most) < len(toks) - 1:
                continue
            for f, t in zip(firsts, toks):
                if t != most and len(t) == len(most):
                    for c, m in zip(t, most):
                        if c != m and c is not None and m is not None:
                            issues.append({"bar": f + k, "chord": c, "fix": m,
                                           "why": f"Played as {lead.name(m)} in the other {kind.lower()}es"
                                                  if kind == "Chorus" else
                                                  f"Played as {lead.name(m)} in the other {kind.lower()}s"})
    seen = {(x["bar"], x["chord"]) for x in issues}
    # 2. a chord heard once, for a beat or less: most likely the change between two chords
    for i, (_, _, parts) in enumerate(lead.bars):
        for c, _, n in parts:
            if c is not None and count[c] == 1 and beats_of[c] <= 1 and (i, c) not in seen:
                issues.append({"bar": i, "chord": c, "fix": None,
                               "why": "Heard only once, for a beat – probably the change between two chords"})
                seen.add((i, c))
    # 3. chords far from the key
    if lead.key:
        for c in lead.chords():
            if _degree_ok(lead.key, c) != "unusual":
                continue
            bars_ = [i for i, (_, _, parts) in enumerate(lead.bars) if any(x == c for x, _, _ in parts)]
            if beats_of[c] > 3 * lead.meter and len(bars_) > 2:
                continue  # heard a lot: the song means it
            fix = _nearest_in_key(lead.key, c)
            for i in bars_:
                if (i, c) not in seen:
                    issues.append({"bar": i, "chord": c, "fix": fix,
                                   "why": f"Unusual in {lead.key_text()}"
                                          + (f" – {lead.name(fix)} fits the key" if fix else "")})
                    seen.add((i, c))
    issues.sort(key=lambda x: x["bar"])
    return issues


def _nearest_in_key(key, chord):
    tones = harmony.chord_tones(chord)
    best = None
    tonic, minor = key
    degrees = [(0, "m"), (2, "dim"), (3, ""), (5, "m"), (7, "m"), (8, ""), (10, "")] if minor else \
              [(0, ""), (2, "m"), (4, "m"), (5, ""), (7, ""), (9, "m"), (11, "dim")]
    for d, sfx in degrees:
        c = ((tonic + d) % 12, sfx, None)
        shared = len(tones & harmony.chord_tones(c)) + (2 if c[0] == chord[0] else 0)
        if best is None or shared > best[0]:
            best = (shared, c)
    return best[1] if best and best[0] >= 2 else None


def apply_fixes(lead, fixes):
    """fixes: [(bar, chord, new chord or None)]. None: the chord joins the one before it."""
    bars = []
    for i, (a, b, parts) in enumerate(lead.bars):
        new = []
        for c, first, n in parts:
            for fb, fc, nc in fixes:
                if fb == i and fc == c:
                    c = nc if nc is not None else (new[-1][0] if new else
                                                    (bars[-1][2][-1][0] if bars and bars[-1][2] else c))
                    break
            if new and new[-1][0] == c:
                new[-1] = (c, new[-1][1], new[-1][2] + n)
            else:
                new.append((c, first, n))
        bars.append((a, b, new))
    lead.bars = bars


# -- ChordPro --------------------------------------------------------------------------------

def to_chordpro(lead):
    out = [f"{{title: {lead.title}}}"]
    if lead.artist:
        out.append(f"{{artist: {lead.artist}}}")
    if lead.album:
        out.append(f"{{album: {lead.album}}}")
    if lead.key:
        out.append(f"{{key: {lead.name((lead.key[0], 'm' if lead.key[1] else '', None))}}}")
    if lead.bpm:
        out.append(f"{{tempo: {round(lead.bpm)}}}")
    if lead.capo:
        out.append(f"{{capo: {lead.capo}}}")
    out.append(f"{{time: {lead.meter}/4}}")
    out.append("")
    lines = lyric_lines(lead)
    changes = chord_changes(lead)
    tag = {"Verse": "verse", "Chorus": "chorus", "Bridge": "bridge"}
    for sec in lead.sections:
        b0, nb = sec[0], sec[1]
        t0 = lead.bars[b0][0]
        t1 = lead.bars[min(b0 + nb, len(lead.bars)) - 1][1]
        label = harmony.section_name(sec)
        env = tag.get(sec[2])
        out.append(f"{{start_of_{env}: {label}}}" if env else f"{{comment: {label}}}")
        sung = [ln for ln in lines if t0 - pickup(lead) <= ln[0] < t1 - pickup(lead)]
        if sung:
            for t, e, w in sung:
                cur = None
                for tc, c in changes:
                    if tc <= t + 0.15:
                        cur = c
                pos = place_chords(w, changes, t, e, cur)
                at = {}
                for i, c in pos:  # chords on the same word stay in the order they come
                    names = at.setdefault(i, [])
                    if not names or names[-1] != lead.name(c):
                        names.append(lead.name(c))
                s = w
                for i in sorted(at, reverse=True):
                    s = s[:i] + "".join(f"[{n}]" for n in at[i]) + s[i:]
                out.append(s)
        else:
            row = []
            for i in range(b0, min(b0 + nb, len(lead.bars))):
                cells = " ".join(lead.name(c) if c is not None else "%" for c, _, _ in lead.bars[i][2]) or "%"
                row.append(cells)
                if len(row) == 4:
                    out.append("| " + " | ".join(row) + " |")
                    row = []
            if row:
                out.append("| " + " | ".join(row) + " |")
        if env:
            out.append(f"{{end_of_{env}}}")
        out.append("")
    return "\n".join(out)


# -- MusicXML --------------------------------------------------------------------------------

_STEP = ["C", "C", "D", "D", "E", "F", "F", "G", "G", "A", "A", "B"]
_KIND_XML = {"": "major", "m": "minor", "7": "dominant", "maj7": "major-seventh", "m7": "minor-seventh",
             "dim": "diminished", "dim7": "diminished-seventh", "m7♭5": "half-diminished", "aug": "augmented",
             "sus4": "suspended-fourth", "sus2": "suspended-second", "6": "major-sixth", "m6": "minor-sixth",
             "9": "dominant-ninth", "maj9": "major-ninth", "m9": "minor-ninth", "11": "dominant-11th",
             "13": "dominant-13th", "5": "power", "7sus4": "suspended-fourth", "m(maj7)": "major-minor"}


def _xml_pitch(pc, spell):
    n = spell[pc % 12]
    alter = 1 if "♯" in n else -1 if "♭" in n else 0
    return n[0], alter


def to_musicxml(lead):
    fifths = 0
    if lead.key:
        t = lead.key[0] if not lead.key[1] else (lead.key[0] + 3) % 12
        fifths = FIFTHS[t]
    m = lead.meter
    x = ['<?xml version="1.0" encoding="UTF-8"?>',
         '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
         '"http://www.musicxml.org/dtds/partwise.dtd">',
         '<score-partwise version="4.0">',
         f'<work><work-title>{escape(lead.title)}</work-title></work>',
         f'<identification><creator type="composer">{escape(lead.artist)}</creator>'
         '<encoding><software>Stämma</software></encoding>'
         + (f'<miscellaneous><miscellaneous-field name="album">{escape(lead.album)}</miscellaneous-field>'
            '</miscellaneous>' if lead.album else "") + '</identification>',
         '<part-list><score-part id="P1"><part-name>Chords</part-name></score-part></part-list>',
         '<part id="P1">']
    starts = {sec[0]: harmony.section_name(sec) for sec in lead.sections}
    for i, (a, b, parts) in enumerate(lead.bars):
        x.append(f'<measure number="{i + 1}">')
        if i == 0:
            x.append(f'<attributes><divisions>1</divisions><key><fifths>{fifths}</fifths>'
                     f'<mode>{"minor" if lead.key and lead.key[1] else "major"}</mode></key>'
                     f'<time><beats>{m}</beats><beat-type>4</beat-type></time>'
                     '<clef><sign>G</sign><line>2</line></clef>'
                     '<measure-style><slash type="start" use-stems="no"/></measure-style></attributes>')
            if lead.bpm:
                x.append(f'<direction placement="above"><direction-type><metronome><beat-unit>quarter</beat-unit>'
                         f'<per-minute>{round(lead.bpm)}</per-minute></metronome></direction-type>'
                         f'<sound tempo="{round(lead.bpm)}"/></direction>')
        if i in starts:
            x.append(f'<direction placement="above"><direction-type><rehearsal>{escape(starts[i])}'
                     '</rehearsal></direction-type></direction>')
        beat = 0
        for c, first, n in parts:
            if c is not None:
                step, alter = _xml_pitch(c[0], lead.spell)
                kind = _KIND_XML.get(c[1], "major")
                bass = ""
                if c[2] is not None:
                    bs, ba = _xml_pitch(c[2], lead.spell)
                    bass = f'<bass><bass-step>{bs}</bass-step>' + (f'<bass-alter>{ba}</bass-alter>' if ba else "") + '</bass>'
                x.append(f'<harmony><root><root-step>{step}</root-step>'
                         + (f'<root-alter>{alter}</root-alter>' if alter else "")
                         + f'</root><kind text="{escape(harmony.name((0, c[1], None), harmony.MIXED)[1:])}">{kind}</kind>{bass}</harmony>')
            for _ in range(n):
                x.append('<note><pitch><step>B</step><octave>4</octave></pitch><duration>1</duration>'
                         '<type>quarter</type><stem>none</stem><notehead>slash</notehead></note>')
                beat += 1
        for _ in range(beat, m):
            x.append('<note><rest/><duration>1</duration><type>quarter</type></note>')
        if i == len(lead.bars) - 1:
            x.append('<barline location="right"><bar-style>light-heavy</bar-style></barline>')
        x.append('</measure>')
    x.append('</part></score-partwise>')
    return "\n".join(x)


# -- Guitar Pro 5 ----------------------------------------------------------------------------

def gp_text(s):
    """Text as Guitar Pro 5 keeps it (Windows-1252): ♯ and ♭ as # and b, anything else it can't
    hold as a near letter (å, ä and ö it can)."""
    s = (s or "").replace("♯", "#").replace("♭", "b").replace("–", "-").replace("·", "-")
    import unicodedata
    out = []
    for ch in s:
        try:
            ch.encode("cp1252")
            out.append(ch)
        except UnicodeEncodeError:
            out.append(unicodedata.normalize("NFKD", ch).encode("ascii", "ignore").decode() or "?")
    return "".join(out)


def to_gp5(lead, path):
    """A Guitar Pro 5 file: a guitar track strumming each chord's shape on the beats, with the
    chord diagrams, the parts of the song as markers, and the tempo."""
    import guitarpro as gp
    song = gp.Song()
    song.title, song.artist, song.album = gp_text(lead.title), gp_text(lead.artist), gp_text(lead.album)
    song.tempo = int(round(lead.bpm or 120))
    track = song.tracks[0]
    track.name = "Chords"
    n = len(lead.bars)
    while len(song.measureHeaders) < n:
        h = gp.MeasureHeader()
        song.addMeasureHeader(h)
    for t in song.tracks:
        while len(t.measures) < n:
            t.measures.append(gp.Measure(t, song.measureHeaders[len(t.measures)]))
    starts = {sec[0]: harmony.section_name(sec) for sec in lead.sections}
    fifths = 0
    if lead.key:
        t = lead.key[0] if not lead.key[1] else (lead.key[0] + 3) % 12
        fifths = FIFTHS[t]
    for i, (a, b, parts) in enumerate(lead.bars):
        h = song.measureHeaders[i]
        h.timeSignature.numerator = lead.meter
        h.timeSignature.denominator.value = 4
        try:
            h.keySignature = gp.KeySignature((fifths, 1 if lead.key and lead.key[1] else 0))
        except Exception:
            pass
        if i in starts:
            h.marker = gp.Marker(title=gp_text(starts[i]))
        voice = track.measures[i].voices[0]
        voice.beats = []
        for c, first, k in parts:
            shape = harmony.guitar_shape(c, lead.capo) if c is not None else None
            if shape and lead.capo:  # frets on the neck: the shape above the capo
                shape = ([f + lead.capo if f >= 0 else -1 for f in shape[0]],
                         shape[1] + lead.capo if shape[1] else None)
            for j in range(k):
                beat = gp.Beat(voice)
                beat.duration = gp.Duration(value=4)
                if shape:
                    frets = shape[0]
                    beat.status = gp.BeatStatus.normal
                    for s, f in enumerate(frets):  # gp strings: 1 = high e … 6 = low E
                        if f >= 0:
                            note = gp.Note(beat, value=f, string=6 - s, type=gp.NoteType.normal)
                            beat.notes.append(note)
                    if j == 0:
                        ch = gp.Chord(6)
                        ch.name = gp_text(lead.name(c))
                        ch.strings = [frets[5 - s] for s in range(6)]
                        played = [f for f in frets if f > 0]
                        ch.firstFret = (shape[1] or min(played)) if played and max(played) > 4 else 1
                        ch.newFormat = True
                        ch.show = True
                        beat.effect.chord = ch
                else:
                    beat.status = gp.BeatStatus.rest
                voice.beats.append(beat)
        while sum(1 for _ in voice.beats) < lead.meter:
            beat = gp.Beat(voice, duration=gp.Duration(value=4), status=gp.BeatStatus.rest)
            voice.beats.append(beat)
    gp.write(song, path, version=(5, 1, 0))


# -- PDF -------------------------------------------------------------------------------------

def to_pdf(lead, path, instrument="guitar", font_family=None):
    """A lead sheet: the chord shapes, then the chords over the lyrics part by part (or the bars,
    where nothing is sung), then the song on staves with slashes and chord symbols."""
    import pdfsheet
    pdfsheet.write(lead, path, instrument, font_family)


# -- the parts of the song from its lyrics ---------------------------------------------------

def _norm(line):
    return re.sub(r"\s+", " ", re.sub(r"[^\w ]+", "", line.lower(), flags=re.UNICODE)).strip()


def _stanzas(lines, blanks, cuts=(), early=0.0):
    """Timed lines in stanzas: split where the lyrics have an empty line, a pause clearly longer
    than between the lines around it, or where the chords start a new part (cuts: times)."""
    if not lines:
        return []
    gaps = [lines[i + 1][0] - lines[i][0] for i in range(len(lines) - 1)]
    typical = sorted(gaps)[len(gaps) // 2] if gaps else 4.0
    out = [[lines[0]]]
    for i in range(1, len(lines)):
        t = lines[i][0]
        blank = any(lines[i - 1][0] < b < t for b in blanks)
        cut = any(lines[i - 1][0] + early < c <= t + early for c in cuts)
        if blank or cut or t - lines[i - 1][0] > 2.2 * typical:
            out.append([])
        out[-1].append(lines[i])
    return out


def _chorus_by_lines(lead, lines, bar_at):
    """[(time, kind)] from runs of lines that come back, or None. A run of two lines or more
    sung again in another place of the song is the chorus; a line at its start that is also sung
    outside the chorus belongs to the verse before it. A run repeated back to back in one place
    only is the outro (at the end) or a bridge. Lines sung once are verses – or the bridge, where
    their chords are heard nowhere else."""
    n = [_norm(w) for _, w in lines]
    m = len(n)
    if m < 6:
        return None
    count = {}
    for x in n:
        count[x] = count.get(x, 0) + 1
    mark = [False] * m
    for i in range(m):
        for j in range(i + 1, m):
            L = 0
            while j + L < m and n[i + L] == n[j + L] and n[i + L]:
                L += 1
            if L >= 2:
                for k in range(L):
                    mark[i + k] = mark[j + k] = True
    # blocks of marked lines, grouped when they share most of their lines
    pairs = {}
    for k in range(m - 1):
        pairs[(n[k], n[k + 1])] = pairs.get((n[k], n[k + 1]), 0) + 1
    blocks = []
    i = 0
    while i < m:
        if mark[i]:
            j = i + 1
            # a block ends where two lines follow each other only here (the chorus, then the outro)
            while j < m and mark[j] and pairs[(n[j - 1], n[j])] >= 2:
                j += 1
            blocks.append([i, j])
            i = j
        else:
            i += 1
    if not blocks:
        return None
    groups = []
    for bl in blocks:
        content = set(n[bl[0]:bl[1]])
        for g in groups:
            other = set(n[g[0][0]:g[0][1]])
            if len(content & other) >= 0.5 * min(len(content), len(other)):
                g.append(bl)
                break
        else:
            groups.append([bl])
    chorus = [g for g in groups if len(g) >= 2]
    if not chorus:
        return None
    best = max(chorus, key=lambda g: sum(b_[1] - b_[0] for b_ in g))
    inside = {}
    for bl in best:
        for k in range(bl[0], bl[1]):
            inside[n[k]] = inside.get(n[k], 0) + 1
    for bl in best:  # a first line that is also sung outside the chorus goes with the verse
        while bl[1] - bl[0] > 2 and count[n[bl[0]]] > inside.get(n[bl[0]], 0):
            bl[0] += 1
    nb = len(lead.bars)

    def bars_of(a_, b_):  # the bars from line a_ up to line b_
        b0 = bar_at(lines[a_][0])
        b1 = bar_at(lines[b_][0]) if b_ < m else min(nb, bar_at(lines[-1][0]) + 2)
        return range(b0, min(nb, max(b0 + 1, b1)))

    def chord_set(a_, b_):
        return set(harmony.basic(c) for i in bars_of(a_, b_) for c, _, _ in lead.bars[i][2] if c is not None)

    # parts start on a four-bar phrase: a chorus found to start a bar or two before one begins there
    origin = bar_at(lines[0][0])
    for bl in best:
        b = bar_at(lines[bl[0]][0])
        if (b - origin) % 4 in (2, 3):
            for k in range(bl[0] + 1, bl[1] - 1):
                bk = bar_at(lines[k][0])
                if bk - b > 2:
                    break
                if (bk - origin) % 4 == 0:
                    bl[0] = k
                    break
    kind = ["Verse"] * m
    for bl in best:
        for k in range(bl[0], bl[1]):
            kind[k] = "Chorus"
    # a pre-chorus: the first lines of every chorus, on other chords than the rest of it
    pre = []
    for bl in best:
        ref = chord_set(bl[0] + (bl[1] - bl[0]) // 2, bl[1])
        k = bl[0]
        while k < bl[0] + (bl[1] - bl[0]) // 2:
            mine = chord_set(k, k + 1)
            if not mine or len(mine & ref) > 0.5 * len(mine):
                break
            k += 1
        pre.append(k - bl[0])
    # (a chorus sung again straight after itself has no pre-chorus of its own)
    entry = [p_ for bl, p_ in zip(best, pre) if bl[0] == 0 or kind[bl[0] - 1] != "Chorus"]
    if entry and min(entry) > 0:
        for bl, p_ in zip(best, pre):
            if bl[0] == 0 or kind[bl[0] - 1] != "Chorus":
                for k in range(bl[0], bl[0] + p_):
                    kind[k] = "Pre-chorus"
    for g in groups:
        if g is best:
            continue
        # lines repeated in one place only (no chorus between them), with the lines among them:
        # one part – the outro when the song ends there, else the bridge
        a_, b_ = min(bl[0] for bl in g), max(bl[1] for bl in g)
        if len(g) >= 2 and any(kind[k] == "Chorus" for k in range(a_, b_)):
            continue
        while b_ < m and kind[b_] != "Chorus" and n[b_] and any(n[b_] == n[k] for k in range(a_, b_)):
            b_ += 1
        kind_here = "Outro" if all(kind[k] != "Chorus" for k in range(b_, m)) and m - b_ <= 2 else "Bridge"
        for k in range(a_, b_):
            if kind[k] != "Chorus":
                kind[k] = kind_here
    # verse lines over chords heard nowhere else: the bridge
    runs = []
    for k in range(m):
        if runs and runs[-1][2] == kind[k]:
            runs[-1][1] = k + 1
        else:
            runs.append([k, k + 1, kind[k]])

    def chord_seq(a_, b_):
        return [tuple(harmony.basic(c) for c, _, _ in lead.bars[i][2] if c is not None) for i in bars_of(a_, b_)]
    # two lines or fewer between a bridge and what follows: the end of the bridge
    for k in range(1, len(runs)):
        r = runs[k]
        if r[2] == "Verse" and r[1] - r[0] <= 2 and runs[k - 1][2] in ("Bridge", "Outro"):
            r[2] = runs[k - 1][2]
    # a verse after the first chorus on chords unlike every other verse's: the bridge
    import difflib
    verses = [r for r in runs if r[2] == "Verse"]
    first_chorus = next((k for k, r in enumerate(runs) if r[2] == "Chorus"), len(runs))
    for k, r in enumerate(runs):
        if r[2] != "Verse" or k <= first_chorus or len(verses) < 2:
            continue
        mine = chord_seq(r[0], r[1])
        alike = max(difflib.SequenceMatcher(None, mine, chord_seq(o[0], o[1])).ratio()
                    for o in verses if o is not r)
        if alike < 0.5:
            r[2] = "Bridge"
    return [(lines[r[0]][0], r[2]) for r in runs]


def _by_stanzas(lead, lines, blanks, bar_at, nb, beat):
    """[(time, kind)] from stanzas grouped by their chords and named by their words, or None."""
    blocks = []
    cuts = [lead.bars[x[0]][0] for x in lead.sections if 0 < x[0] < nb]
    st = _stanzas(lines, blanks, cuts, 1.5 * beat)
    if len(st) < 3:
        return None
    spans = []
    for k, s_ in enumerate(st):
        b0 = bar_at(s_[0][0])
        b1 = bar_at(st[k + 1][0][0]) if k + 1 < len(st) else min(nb, bar_at(s_[-1][0]) + 2)
        spans.append((b0, max(b0 + 1, b1)))
    def chords_of(b0, b1):
        return [h for i in range(b0, min(b1, nb)) for h in
                [tuple(harmony.basic(c) for c, _, _ in lead.bars[i][2] if c is not None)]]
    sig = [chords_of(*sp) for sp in spans]
    flat = [set(x for bar in sg for x in bar) for sg in sig]
    import difflib
    def alike(a_, b_):
        return difflib.SequenceMatcher(None, a_, b_).ratio() >= 0.6
    group = []
    reps = []
    for sg in sig:
        for gi, r in enumerate(reps):
            if alike(sg, r):
                group.append(gi)
                break
        else:
            reps.append(sg)
            group.append(len(reps) - 1)
    # how much of each stanza's words are sung again elsewhere
    norm = [[_norm(w) for _, w in s_] for s_ in st]
    def repeated(k):
        others = [x for j, n in enumerate(norm) if j != k for x in n]
        return sum(1 for x in norm[k] if x and x in others) / max(1, len(norm[k]))
    rep = [repeated(k) for k in range(len(st))]
    groups = sorted(set(group))
    size = {g: group.count(g) for g in groups}
    score = {g: sum(rep[k] for k in range(len(st)) if group[k] == g) / size[g] for g in groups}
    multi = [g for g in groups if size[g] > 1]
    chorus = None
    if multi:
        best = max(multi, key=lambda g: (score[g], -group.index(g)))
        if size[best] >= 0.6 * len(st) and len(multi) == 1:
            chorus = None  # verse and chorus on the same chords (as in Weak): the words alone tell
        elif score[best] >= 0.15:
            chorus = best
        elif len(multi) > 1:
            chorus = [g for g in multi if g != group[0]][0]  # the second kind of stanza heard
    if chorus is None:
        # no group of stanzas: a stanza whose words come back is the chorus
        if max(rep) < 0.3:
            return None
    kinds = []
    for k in range(len(st)):
        g = group[k]
        if chorus is not None and g == chorus or chorus is None and rep[k] >= 0.3:
            kinds.append("Chorus")
            continue
        others = set(x for j in range(len(st)) if j != k for x in flat[j])
        if size[g] == 1 and flat[k] and len(flat[k] & others) / len(flat[k]) < 0.5 and 0 < k < len(st) - 1:
            kinds.append("Bridge")  # chords heard nowhere else in the song
        else:
            kinds.append("Verse")
    # the last stanza singing one line over and over (a fade-out): the outro
    last = norm[-1]
    if len(st) > 2 and kinds[-1] != "Chorus" and len(last) >= 2 and len(set(last)) <= len(last) / 2:
        kinds[-1] = "Outro"
    prev = None
    for s_, kind in zip(st, kinds):
        if kind != prev:
            blocks.append((s_[0][0], kind))
            prev = kind
    return blocks or None


def _verses(lead, lines, blanks, bar_at, nb, beat):
    """No chorus to be found: every stanza a verse – but one on chords unlike every other
    stanza's (after the first) is the bridge, as in AABA songs."""
    import difflib
    cuts = [lead.bars[x[0]][0] for x in lead.sections if 0 < x[0] < nb]
    st = _stanzas(lines, blanks, cuts, 1.5 * beat)

    def seq(k):
        b0 = bar_at(st[k][0][0])
        b1 = bar_at(st[k + 1][0][0]) if k + 1 < len(st) else min(nb, bar_at(st[k][-1][0]) + 2)
        return [tuple(harmony.basic(c) for c, _, _ in lead.bars[i][2] if c is not None)
                for i in range(b0, min(nb, max(b0 + 1, b1)))]
    seqs = [seq(k) for k in range(len(st))]
    blocks = []
    for k, s_ in enumerate(st):
        kind = "Verse"
        if 0 < k and len(st) >= 3:
            alike = max(difflib.SequenceMatcher(None, seqs[k], seqs[j]).ratio() for j in range(len(st)) if j != k)
            if alike < 0.5:
                kind = "Bridge"
        if not blocks or blocks[-1][1] != kind:
            blocks.append((s_[0][0], kind))
    return blocks


def lyric_sections(lead, named_only=False):
    """The parts of the song from its timed lyrics and its chords, or None when they don't tell.
    Parts named in the lyrics ("[Chorus]", "Verse 2:") are used as they are. Otherwise the lyrics
    are cut into stanzas (at their empty lines, or longer pauses), and the stanzas played over the
    same chords are grouped: the group whose words come back the most is the chorus, the group
    the singing starts with the verse, and a stanza over chords heard nowhere else the bridge.
    Where nobody sings for two bars or more, the chords' own parts stay (intro, solo, outro)."""
    if not lead.lyrics or not lead.synced or not lead.bars:
        return None
    timed = [(t, w) for t, w in lead.lyrics if t is not None and w]
    blanks = [t for t, w in lead.lyrics if t is not None and not w]
    if len(timed) < 6:
        return None
    nb = len(lead.bars)
    starts = [b[0] for b in lead.bars]
    beat = (lead.bars[0][1] - lead.bars[0][0]) / max(1, lead.meter)

    def bar_at(t):  # the bar a part starting at t begins in (a pickup a beat early counts as the next bar)
        best = min(range(nb), key=lambda i: abs(starts[i] - t))
        if starts[best] - t > 1.5 * beat and best > 0:
            best -= 1
        return best

    marks = [(t, marker(w)) for t, w in timed if marker(w)]
    if named_only and len(marks) < 2:  # only parts the lyrics name themselves
        return None
    lines = [(t, w) for t, w in timed if not marker(w)]
    blocks = []  # (time, kind)
    by_lines = None if len(marks) >= 2 else _chorus_by_lines(lead, lines, bar_at)
    if len(marks) >= 2:  # 1. the parts named in the lyrics
        blocks = list(marks)
    elif by_lines:  # 2. runs of lines that come back: the chorus
        blocks = by_lines
    else:  # 3. stanzas, grouped by their chords, named by their words; else verses (and a bridge)
        blocks = (_by_stanzas(lead, lines, blanks, bar_at, nb, beat)
                  or _verses(lead, lines, blanks, bar_at, nb, beat))
    # which bars are sung: a line lasts until the next one, at most a bar and a half
    bar_len = 4 * beat
    sung = [False] * nb
    for k, (t, _) in enumerate(lines):
        t2 = lines[k + 1][0] if k + 1 < len(lines) else t + 1.5 * bar_len
        for i in range(bar_at(t), min(nb, bar_at(min(t2, t + 1.5 * bar_len) - 0.01) + 1)):
            sung[i] = True
    label = [None] * nb
    for k, (t, kind) in enumerate(blocks):
        b0 = bar_at(t)
        b1 = bar_at(blocks[k + 1][0]) if k + 1 < len(blocks) else nb
        for i in range(b0, min(b1, nb)):
            label[i] = kind
    # four bars or more without singing: an intro, a solo or the outro (the chords' part there)
    i = 0
    while i < nb:
        if sung[i]:
            i += 1
            continue
        j = i
        while j < nb and not sung[j]:
            j += 1
        if i == 0 or j - i >= 4:  # (a solo is a phrase or more; shorter gaps are fills)
            g0 = i
            if 0 < i and j < nb:  # a solo starts on a four-bar phrase
                origin = bar_at(lines[0][0])
                nxt = i + (-(i - origin)) % 4
                if nxt - i <= 2 and j - nxt >= 4:
                    g0 = nxt
            for x in range(g0, j):
                label[x] = None
        i = j
    first = next((i for i, x in enumerate(label) if x), nb)
    for i in range(nb):
        if label[i] is None:  # no singing here: an intro, a solo or the outro
            label[i] = ("Intro" if i < first else
                        "Outro" if all(x is None or x == "Outro" for x in label[i:]) else "Instrumental")
    out, count = [], {}
    for i, kind in enumerate(label):
        if out and out[-1][2] == kind:
            out[-1] = (out[-1][0], out[-1][1] + 1, kind, out[-1][3])
            continue
        num = 0
        if kind in ("Verse", "Chorus"):
            count[kind] = count.get(kind, 0) + 1
            num = count[kind]
        out.append((i, 1, kind, num))
    return out
