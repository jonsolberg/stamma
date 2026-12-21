"""
Stämma – save a finished recording: the files you want, in the format you want,
with a project for your DAW.

A recording is always made of the mix and every part as WAV files in a hidden
folder. When it stops, `save` turns that into the real files and removes the rest.

Copyright (C) 2026 Jon Solberg – GPL v3 or later, see LICENSE.
"""

import os
import shutil
import traceback
import unicodedata
import zipfile
from xml.sax.saxutils import escape, quoteattr

FORMATS = ("WAV", "FLAC", "MP3")

# DAW projects: key -> (menu text, file extension)
PROJECTS = {
    "": ("No project, just the files", ""),
    "ableton": ("Ableton Live set", ".als"),
    "reaper": ("Reaper project", ".rpp"),
    "dawproject": ("DAWproject – Cubase 14, Studio One, Bitwig", ".dawproject"),
}
ALL_FILES_NOTE = ("Pro Tools, Logic, FL Studio and other DAWs: every file starts at the same "
                  "moment, so drag them all in at the same point and they line up.")

# track colours, close to the mixer's
HEX = {
    "vocals": "#e8618c", "vocals_lead": "#e8618c", "vocals_back": "#f09ab5", "bass": "#f2a541",
    "piano": "#5fb7e5", "guitar": "#7ccf6a", "guitar_l": "#9ad98b", "guitar_c": "#7ccf6a",
    "guitar_r": "#5fae4e", "drums": "#b48cf0", "other": "#8a95a8", "click": "#d9dde5",
    "original": "#c9ced8",
}


def safe_name(s):
    s = unicodedata.normalize("NFC", s)  # 'o' + '¨' -> 'ö': one letter, as Windows and DAWs expect
    s = "".join(c for c in s if c not in '<>:"/\\|?*\ufffd' and ord(c) >= 32).strip(" .")
    return s or "Stämma"


def _unique(path):
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    n = 2
    while os.path.exists(f"{base} ({n}){ext}"):
        n += 1
    return f"{base} ({n}){ext}"


def bpm_text(bpm):
    """'124 BPM', or '' when the tempo isn't known."""
    if not bpm:
        return ""
    b = round(bpm, 1)
    return f"{int(b) if b == int(b) else b} BPM"


def album_folder(album, album_artist=""):
    """'Album Artist – Album' for songs from an album, or '' when there is no album."""
    if not album:
        return ""
    return safe_name(f"{album_artist} – {album}" if album_artist else album)


def default_name(stamp, bpm=None, artist="", title=""):
    """'Artist – Title 124 BPM' when the song is known, else 'Stämma <date time> 124 BPM'."""
    if title:
        base = f"{artist} – {title}" if artist else title
    else:
        base = f"Stämma {stamp}"
    return safe_name(base + (f" {bpm_text(bpm)}" if bpm else ""))


AUX_PARTS = ("click", "voice")  # recorded with the parts, kept only when asked for


def save(rec, folder, name, keep_mix=True, keep_parts=True, fmt="WAV", project="",
         sample_rate=44100, bpm=None, convert=None, ableton_template=None, log=print, zip_copy=False,
         progress=lambda f: None, keep_aux=()):
    """rec: a stopped Recorder. Returns (list of saved paths, error text or None).
    The tempo (bpm), when known, is added to the name of every part. keep_parts: the instruments;
    keep_aux: which of the click and the voice to keep (whether they were on or not)."""
    error = None
    name = safe_name(name)
    files = []  # (key, label, wav path)
    if keep_mix and rec.mix_path:
        files.append(("original", "Mix", rec.mix_path))
    files += [(n, label, p) for (_, label, n), p in zip(rec.parts, rec.part_paths)
              if (n in keep_aux if n in AUX_PARTS else keep_parts)]
    if not files:
        rec.discard()
        return [], None

    # every recording in its own folder, with its files and project
    dest_dir = _unique(os.path.join(folder, name))
    os.makedirs(dest_dir, exist_ok=True)
    if len(files) == 1:
        targets = [os.path.join(dest_dir, f"{name}.wav")]
    else:
        tag = f" {bpm_text(bpm)}" if bpm else ""
        targets = [os.path.join(dest_dir, f"{i + 1:02d} {safe_name(label)}{tag}.wav")
                   for i, (_, label, _p) in enumerate(files)]

    out = []
    for k, ((key, label, src), dst) in enumerate(zip(files, targets)):
        shutil.move(src, dst)
        if fmt != "WAV" and convert is not None:
            try:
                new = convert(dst, fmt, lambda f, k=k: progress((k + f) / len(files)))
                os.remove(dst)
                dst = new
            except Exception as e:
                log(traceback.format_exc())
                error = f"Could not save as {fmt}, kept WAV files: {e}"
        out.append((key, label, dst))
    rec.discard()

    paths = [p for _, _, p in out]
    if project:
        try:
            proj = os.path.join(dest_dir, name + PROJECTS[project][1])
            frames = rec.frames
            if project == "ableton":
                import ableton
                ableton.write_set(ableton_template, proj, out, sample_rate, frames)
            elif project == "reaper":
                write_reaper(proj, out, frames / sample_rate, bpm)
            elif project == "dawproject":
                write_dawproject(proj, out, frames / sample_rate, sample_rate, bpm)
            paths.append(proj)
        except Exception as e:
            log(traceback.format_exc())
            error = f"Could not create the {PROJECTS[project][0]}: {e}"
    if zip_copy:  # one file to send to the phone (Side B and Repa open it)
        try:
            z = _unique(dest_dir + ".zip")
            with zipfile.ZipFile(z, "w", zipfile.ZIP_STORED) as zf:
                for p in paths:
                    zf.write(p, os.path.join(os.path.basename(dest_dir), os.path.basename(p)))
            paths.append(z)
        except Exception as e:
            log(traceback.format_exc())
            error = f"Could not make the zip: {e}"
    return paths, error


def add_parts(dest_dir, parts, sample_rate, fmt="WAV", convert=None, log=print):
    """More parts for a song already saved: [(label, mono float audio)] written as the next
    numbered files, named like the others ('10 Click 95 BPM.wav'). Returns the paths."""
    import re
    import wave
    import numpy as np
    names = [f for f in os.listdir(dest_dir) if re.match(r"^\d{2} .+\.(wav|flac|mp3)$", f, re.I)]
    nums = [int(f[:2]) for f in names]
    tag = ""
    for f in names:  # the tempo, as the other parts are named
        m = re.search(r"( [\d.]+ BPM)\.\w+$", f)
        if m:
            tag = m.group(1)
            break
    out = []
    for k, (label, audio) in enumerate(parts):
        dst = os.path.join(dest_dir, f"{max(nums or [0]) + 1 + k:02d} {safe_name(label)}{tag}.wav")
        pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2")
        with wave.open(dst, "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(sample_rate)
            w.writeframes(np.repeat(pcm[:, None], 2, axis=1).tobytes())
        if fmt != "WAV" and convert is not None:
            try:
                new = convert(dst, fmt, lambda f: None)
                os.remove(dst)
                dst = new
            except Exception:
                log(traceback.format_exc())
        out.append(dst)
    return out


def rewrite_projects(dest_dir, keys, sample_rate, frames, ableton_template=None, log=print):
    """The DAW projects in a saved song's folder written again with all its part files – after
    parts were added (the click, the voice). keys: {lower-case label: track key}, for colours.
    Returns the projects written."""
    import re
    files = sorted(f for f in os.listdir(dest_dir) if re.match(r"^\d{2} .+\.(wav|flac|mp3)$", f, re.I))
    tracks, bpm = [], None
    for f in files:
        m = re.match(r"^\d{2} (.+?)(?: ([\d.]+) BPM)?\.\w+$", f)
        label = m.group(1)
        if m.group(2):
            bpm = float(m.group(2))
        tracks.append((keys.get(label.lower(), "original" if label.lower() == "mix" else ""),
                       label, os.path.join(dest_dir, f)))
    done = []
    for proj in sorted(os.listdir(dest_dir)):
        kind = {".als": "ableton", ".rpp": "reaper", ".dawproject": "dawproject"}.get(
            os.path.splitext(proj)[1].lower())
        if not kind or not tracks:
            continue
        path = os.path.join(dest_dir, proj)
        try:
            if kind == "ableton":
                import ableton
                ableton.write_set(ableton_template, path, tracks, sample_rate, frames)
            elif kind == "reaper":
                write_reaper(path, tracks, frames / sample_rate, bpm)
            else:
                write_dawproject(path, tracks, frames / sample_rate, sample_rate, bpm)
            done.append(path)
        except Exception:
            log(traceback.format_exc())
    return done


def write_reaper(path, tracks, seconds, bpm=None):
    """A Reaper project: one track per file, all starting at 0. Paths are relative."""
    kinds = {".wav": "WAVE", ".flac": "FLAC", ".mp3": "MP3"}
    base = os.path.dirname(os.path.abspath(path))
    lines = ['<REAPER_PROJECT 0.1 "6.0/x64" 0',
             f"  TEMPO {bpm or 120:.3f} 4 4"]
    for key, label, f in tracks:
        rel = os.path.relpath(f, base)
        color = HEX.get(key, "#8a95a8")
        r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
        lines += ["  <TRACK",
                  f'    NAME "{label}"',
                  f"    PEAKCOL {(1 << 24) | (b << 16) | (g << 8) | r}",
                  "    <ITEM",
                  "      POSITION 0",
                  f"      LENGTH {seconds:.6f}",
                  f'      NAME "{label}"',
                  f"      <SOURCE {kinds.get(os.path.splitext(f)[1].lower(), 'WAVE')}",
                  f'        FILE "{rel}"',
                  "      >",
                  "    >",
                  "  >"]
    lines.append(">")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")


def write_dawproject(path, tracks, seconds, sample_rate, bpm=None):
    """A DAWproject (open format by Bitwig and PreSonus; Cubase 14, Studio One 6.5,
    Bitwig 5): a zip with project.xml, metadata.xml and the audio files."""
    ids = iter(range(1, 100000))
    nid = lambda: f"id{next(ids)}"
    master = nid()
    struct, lanes, inside = [], [], []
    for key, label, f in tracks:
        tid, cid = nid(), nid()
        struct.append(
            f'    <Track contentType="audio" loaded="true" id="{tid}" name={quoteattr(label)} '
            f'color="{HEX.get(key, "#8a95a8")}">\n'
            f'      <Channel audioChannels="2" destination="{master}" role="regular" solo="false" id="{cid}">\n'
            f'        <Mute value="false" id="{nid()}" name="Mute"/>\n'
            f'        <Pan max="1.0" min="0.0" unit="normalized" value="0.5" id="{nid()}" name="Pan"/>\n'
            f'        <Volume max="2.0" min="0.0" unit="linear" value="1.0" id="{nid()}" name="Volume"/>\n'
            f'      </Channel>\n'
            f'    </Track>')
        zpath = "audio/" + os.path.basename(f)
        inside.append((f, zpath))
        lanes.append(
            f'      <Lanes track="{tid}" id="{nid()}">\n'
            f'        <Clips id="{nid()}">\n'
            f'          <Clip time="0.0" duration="{seconds:.6f}" playStart="0.0" name={quoteattr(label)}>\n'
            f'            <Audio algorithm="raw" channels="2" duration="{seconds:.6f}" '
            f'sampleRate="{sample_rate}" id="{nid()}">\n'
            f'              <File path={quoteattr(zpath)}/>\n'
            f'            </Audio>\n'
            f'          </Clip>\n'
            f'        </Clips>\n'
            f'      </Lanes>')
    struct.append(
        f'    <Track contentType="audio notes" loaded="true" id="{nid()}" name="Master">\n'
        f'      <Channel audioChannels="2" role="master" solo="false" id="{master}">\n'
        f'        <Mute value="false" id="{nid()}" name="Mute"/>\n'
        f'        <Pan max="1.0" min="0.0" unit="normalized" value="0.5" id="{nid()}" name="Pan"/>\n'
        f'        <Volume max="2.0" min="0.0" unit="linear" value="1.0" id="{nid()}" name="Volume"/>\n'
        f'      </Channel>\n'
        f'    </Track>')
    project = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Project version="1.0">\n'
        '  <Application name="Stämma" version="1"/>\n'
        '  <Transport>\n'
        f'    <Tempo max="666.0" min="20.0" unit="bpm" value="{bpm or 120:.3f}" id="{nid()}" name="Tempo"/>\n'
        f'    <TimeSignature denominator="4" numerator="4" id="{nid()}"/>\n'
        '  </Transport>\n'
        '  <Structure>\n' + "\n".join(struct) + '\n  </Structure>\n'
        f'  <Arrangement id="{nid()}">\n'
        f'    <Lanes timeUnit="seconds" id="{nid()}">\n' + "\n".join(lanes) + '\n    </Lanes>\n'
        '  </Arrangement>\n'
        '  <Scenes/>\n'
        '</Project>\n')
    title = escape(os.path.splitext(os.path.basename(path))[0])
    metadata = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                f'<MetaData>\n  <Title>{title}</Title>\n  <Comment>Recorded with Stämma</Comment>\n</MetaData>\n')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("project.xml", project)
        z.writestr("metadata.xml", metadata)
        for f, zp in inside:
            z.write(f, zp, compress_type=zipfile.ZIP_STORED)
