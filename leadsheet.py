"""A saved song's lead sheet made straight from its folder, without the chord sheet: when a split
or a recording is saved, its PDF (Guitar Pro, MusicXML, ChordPro) is written next to it.

The bars come from the song's beats (beats.json) and chords (chords.json) the way the chord
sheet makes them; the parts from the AI (form.json), else from where the chords repeat; the
lyrics from LRCLIB, placed on the singing. The chord check's suggestions are left out: the
chords are written as found (the chord sheet's Export is there to correct them)."""
import os

import numpy as np

import beats as beatfind
import harmony
import songexport
import songform

FORMATS = {"pdf": ".pdf", "musicxml": ".musicxml", "gp5": ".gp5", "cho": ".cho"}


def write_files(lead, base, fmts, instrument="guitar", font=None, log=None):
    """The lead sheet in each format: base + extension. Returns (names made, [failures])."""
    made, failed = [], []
    for k in fmts:
        path = base + FORMATS[k]
        try:
            if k == "pdf":
                songexport.to_pdf(lead, path, instrument, font)
            elif k == "musicxml":
                with open(path, "w", encoding="utf-8") as f:
                    f.write(songexport.to_musicxml(lead))
            elif k == "gp5":
                songexport.to_gp5(lead, path)
            else:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(songexport.to_chordpro(lead))
            made.append(os.path.basename(path))
        except Exception as ex:
            if log:
                import traceback
                log(traceback.format_exc())
            failed.append(f"{os.path.basename(path)}: {ex}")
            try:  # not a half-written file left behind
                os.remove(path)
            except OSError:
                pass
    return made, failed


def song_bars(folder, sr, simple=False):
    """The song bar by bar as the chord sheet shows it: (bars [(start, end, [(chord, first beat,
    beats)])] in samples, the grid), or (None, None) without saved beats and chords."""
    saved_b, saved_c = beatfind.load(folder), harmony.load(folder)
    if saved_b is None or saved_c is None or len(saved_b[0]) < 4:
        return None, None
    grid = beatfind.SongGrid(sr, saved_b[0] * sr, saved_b[1] * sr)
    if not grid.period:
        return None, None
    tl = [(a * sr, b * sr, harmony.parse(lab) if isinstance(lab, str) else lab) for a, b, lab in saved_c["chords"]]
    if simple:  # as with Simplify on: plain chords, without the quick ones between
        tl = harmony.simple_timeline(tl, 1.1 * grid.period)
    segs = [s for s in tl if s[2] is not None]
    if not segs:
        return None, None
    start, end = segs[0][0], segs[-1][1]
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
    return harmony.bars(clean, beats, grid.meter), grid


def song_key(folder):
    """The song's key: the one it is in the longest, else guessed from its chords."""
    saved = harmony.load(folder)
    if not saved:
        return None
    keys = saved["keys"]
    end = saved["chords"][-1][1] if saved["chords"] else 0
    if keys:
        dur = {}
        for i, (a, t, m) in enumerate(keys):
            b = keys[i + 1][0] if i + 1 < len(keys) else end
            dur[(t, m)] = dur.get((t, m), 0.0) + max(0.0, b - a)
        return max(dur, key=dur.get)
    segs = []
    for a, b, lab in saved["chords"]:
        c = harmony.parse(lab)
        if c is not None and b > a:
            segs.append((c[0], c[1], b - a))
    return harmony.key_from_chords(segs)[0][1:] if segs else None


def bar_vocals(bars, vocal, sr):
    """How loud the vocals are in each bar (0–1), as the chord sheet tells a solo from a verse."""
    if vocal is None:
        return None
    lv = []
    for a, b, _ in bars:
        a, b = max(0, int(a)), min(len(vocal), int(b))
        seg = vocal[a:b:64].astype(np.float32) if b > a else None
        lv.append(float(np.sqrt(np.mean(seg * seg))) if seg is not None and len(seg) else 0.0)
    top = float(np.percentile(lv, 90)) if lv else 0.0
    return [x / top if top > 0 else 0.0 for x in lv]


def make(folder, tracks, sr, title, artist="", album="", length=None, fmts=("pdf",), lyrics=True,
         instrument="guitar", font=None, simple=False, vocal=None, log=None, progress=None, env=None,
         capo="auto"):
    """Write the lead sheet of the song in folder. vocal: the lead vocal, for placing the lyrics
    and telling a solo from a verse (or env: its loudness, as songexport.vocal_envelope gives
    it). tracks isn't used. Returns (made, failed, note)."""
    def say(m):
        if progress:
            progress(m)
    bars_s, grid = song_bars(folder, sr, simple)
    if not bars_s:
        return [], [], "no bars – the song's beats or chords are missing"
    nb = len(bars_s)
    bars = [(a / sr, b / sr, parts) for a, b, parts in bars_s]
    starts = [b[0] for b in bars]
    parts_from = "chords"
    secs, times = None, None
    if songexport.firm_parts(folder):  # corrected by hand, or named in the lyrics, before
        secs = songexport.sections_from_times(songexport.load_parts(folder), starts, nb)
        parts_from = songexport.parts_source(folder)
    if not secs:
        ai = songform.load(folder)
        if ai:
            times = {}
            secs = songexport.sections_from_times(ai, starts, nb, times)
            parts_from = "ai"
    if not secs:
        secs = harmony.sections(bars_s, bar_vocals(bars_s, vocal, sr))
        parts_from = "chords"
    bpm = 60.0 * sr / grid.period if grid.period else None
    lead = songexport.Lead(title or "Untitled", artist or "", song_key(folder), bpm, grid.meter, bars,
                           list(secs), album=album or "")
    lead.parts_from = parts_from
    lead.part_times = times if parts_from == "ai" else None
    lead.choose_capo(capo if instrument != "piano" else "off")  # "auto", "off" or a fret
    if length:
        lead.length = length
    note = ""
    if lyrics and title:
        say("Looking for the lyrics on lrclib.net …")
        lines, synced = songexport.fetch_lyrics(artist, title, length, album, log=log)
        if lines:
            lead.lyrics, lead.synced = lines, synced
            if env is None and vocal is not None:  # how loud the singing is (given, in the tests)
                env = songexport.vocal_envelope(vocal, sr)
            songexport.align_lyrics(lead, env)
            if parts_from not in ("hand", "named"):
                found = songexport.lyric_sections(lead, named_only=parts_from == "ai")
                if found:
                    named = sum(1 for _, w in lines if w and songexport.marker(w)) >= 2
                    lead.sections, lead.parts_from = found, ("named" if named else "lyrics")
                elif synced:
                    lead.sections = songexport.snap_to_lines(lead)
        else:
            note = "no lyrics found on lrclib.net"
    say("Writing the lead sheet …")
    base = os.path.join(folder, lead.file_name())
    made, failed = write_files(lead, base, fmts, instrument, font, log)
    if made:
        try:
            songexport.save_parts(folder, lead, lead.parts_from)
        except OSError:
            pass
    return made, failed, note
