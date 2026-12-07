"""
Stämma – write an Ableton Live set with one audio track per recorded part.

The set is built from a small Live 11 template (assets/ableton-live11-template.als)
with one audio track holding one clip. That track is copied once per part, with
new internal ids, the part's name and colour, and an unwarped clip of the file.

Copyright (C) 2026 Jon Solberg – GPL v3 or later, see LICENSE.
"""

import gzip
import os
import re

TEMPLATE = "ableton-live11-template.als"

# Ableton Live clip/track colour indices, close to the colours in Stämma's mixer
COLORS = {
    "vocals": 1, "vocals_lead": 1, "vocals_back": 3, "bass": 9, "piano": 11,
    "guitar": 14, "guitar_l": 15, "guitar_c": 14, "guitar_r": 26,
    "drums": 19, "other": 27, "original": 13,
}
ID_STEP = 100000  # each copied track gets its internal ids moved up by this much


def _attr(xml, tag, value):
    """Set <tag Value="..."/> (first occurrence) in xml."""
    return re.sub(rf'(<{tag} Value=")[^"]*(")', lambda m: m.group(1) + str(value) + m.group(2), xml, count=1)


def _esc(s):
    return (s.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;").replace(">", "&gt;"))


def write_set(template_path, out_path, parts, sample_rate, frames):
    """parts: list of (name, label, file path). All files start at bar 1 and are `frames` long."""
    with gzip.open(template_path, "rb") as f:
        xml = f.read().decode("utf-8")
    start = xml.index("<AudioTrack ")
    end = xml.index("</AudioTrack>", start) + len("</AudioTrack>")
    proto = xml[start:end]
    tempo = float(re.search(r"<Tempo>.*?<Manual Value=\"([\d.]+)\"", xml, re.S).group(1))
    seconds = frames / sample_rate
    beats = seconds * tempo / 60.0
    out_dir = os.path.dirname(os.path.abspath(out_path))

    max_id = max(int(v) for v in re.findall(r' Id="(\d+)"', xml))
    tracks = []
    for k, (name, label, path) in enumerate(parts):
        t = proto
        offset = (k + 1) * ID_STEP + max_id
        # new internal ids for everything that is referenced across the set (big numbers);
        # small ids are local list positions and stay as they are
        t = re.sub(r' Id="(\d+)"', lambda m: f' Id="{int(m.group(1)) + offset}"'
                   if int(m.group(1)) >= 1000 else m.group(0), t)
        t = re.sub(r'^<AudioTrack Id="\d+"', f'<AudioTrack Id="{1000 + k}"', t)
        color = COLORS.get(name, 13)
        lbl = _esc(label)
        t = _attr(t, "EffectiveName", lbl)
        t = _attr(t, "UserName", lbl)
        t = _attr(t, "MemorizedFirstClipName", lbl)
        t = _attr(t, "Color", color)  # track colour (first Color in the track)
        t = _attr(t, "IsContentSelectedInDocument", "true" if k == 0 else "false")
        # the clip
        c0 = t.index("<AudioClip ")
        c1 = t.index("</AudioClip>", c0)
        clip = t[c0:c1]
        clip = _attr(clip, "CurrentStart", 0)
        clip = _attr(clip, "CurrentEnd", beats)
        clip = _attr(clip, "LoopStart", 0)
        clip = _attr(clip, "LoopEnd", beats)
        clip = _attr(clip, "OutMarker", beats)
        clip = _attr(clip, "LoopOn", "false")
        clip = _attr(clip, "Name", lbl)
        clip = _attr(clip, "Color", color)
        clip = _attr(clip, "IsWarped", "false")
        rel = os.path.relpath(path, out_dir).replace("\\", "/")
        clip = _attr(clip, "RelativePathType", 1)
        clip = _attr(clip, "RelativePath", _esc(rel))
        clip = _attr(clip, "Path", _esc(os.path.abspath(path).replace("\\", "/")))
        clip = _attr(clip, "OriginalFileSize", os.path.getsize(path))
        clip = _attr(clip, "OriginalCrc", 0)
        clip = _attr(clip, "LastModDate", int(os.path.getmtime(path)))
        clip = _attr(clip, "DefaultDuration", frames)
        clip = _attr(clip, "DefaultSampleRate", sample_rate)
        clip = re.sub(r"<WarpMarkers>.*?</WarpMarkers>",
                      '<WarpMarkers>'
                      f'<WarpMarker Id="0" SecTime="0" BeatTime="0" />'
                      f'<WarpMarker Id="1" SecTime="{seconds}" BeatTime="{beats}" />'
                      '</WarpMarkers>', clip, flags=re.S)
        t = t[:c0] + clip + t[c1:]
        tracks.append(t)

    xml = xml[:start] + "\n\t\t\t".join(tracks) + xml[end:]
    top = max(int(v) for v in re.findall(r' Id="(\d+)"', xml))
    xml = _attr(xml, "NextPointeeId", top + 1)
    with gzip.open(out_path, "wb") as f:
        f.write(xml.encode("utf-8"))
    return out_path
