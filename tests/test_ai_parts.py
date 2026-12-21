"""Real songs, as the graphics card version finds their parts: each sung line must end up in the
right part of the lead sheet.

tests/songs/<song>/ holds what Stämma saved for the song – its beats, chords and the AI's pieces
(form.json) – plus how loud the lead vocal is every 0.05 s (vocal.npz) and when LRCLIB has each
line start (lines.txt; a minus marks an empty line). No lyrics or sound: the lines are named by
their times. The checks are lines whose part is known from the song, mostly ones that have gone
wrong before.

Run: python tests/test_ai_parts.py   (exit code 1 on any failure)"""
import json
import os
import re
import shutil
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import engine as E  # noqa: E402
import leadsheet  # noqa: E402
import songexport  # noqa: E402
import songform  # noqa: E402

SONGS = os.path.join(HERE, "songs")
results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(("ok     " if ok else "WRONG  ") + name + (f"   ({detail})" if detail and not ok else ""))


def lines_of(song):
    with open(os.path.join(SONGS, song, "lines.txt")) as f:
        return [(abs(float(t)), "" if t.startswith("-") else f"line at {abs(float(t)):.2f}") for t in f.read().split()]


def envelope(song):
    d = np.load(os.path.join(SONGS, song, "vocal.npz"))
    return d["env"].astype(np.float32) / 255.0, float(d["length"])


def segments(song):
    with open(os.path.join(SONGS, song, "form.json")) as f:
        return [(a, b, lab) for a, b, lab in json.load(f)["segments"]]


def chords(song):
    path = os.path.join(SONGS, song, "chords.json")
    if not os.path.exists(path):
        return None
    with open(path) as f:
        return json.load(f)["chords"]


def sheet_parts(song, title, artist, album):
    """The lead sheet as written after a split: {line time: part}."""
    folder = tempfile.mkdtemp()
    try:
        for f in ("beats.json", "chords.json"):
            shutil.copy(os.path.join(SONGS, song, f), folder)
        songform.save(folder, songform.to_parts(segments(song)), segments(song))
        lines = lines_of(song)
        songexport.fetch_lyrics = lambda *a, **k: (lines, True)
        env, length = envelope(song)
        made, failed, _ = leadsheet.make(folder, None, E.SR, title, artist, album, length, ("cho",), True, env=env)
        assert made and not failed, failed
        out, part = {}, None
        with open(os.path.join(folder, made[0]), encoding="utf-8") as f:
            for row in f.read().splitlines():
                m = re.match(r"\{(?:start_of_\w+|comment): ?(.*)\}", row)
                if m:
                    part = re.sub(r" \d+$", "", m.group(1))
                    continue
                m = re.search(r"line at ([\d.]+)", re.sub(r"\[[^\]]*\]", "", row))
                if m:
                    out[round(float(m.group(1)), 2)] = part
        return out
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def expect(song, parts, wanted):
    for t, part in wanted:
        got = parts.get(t)
        check(f"{song}: line at {t:.2f} s in {part}", got == part, f"in {got}")


# -- the parts the AI found, with the song's chords ------------------------------------------
kinds = lambda song: [k for _, k, _ in songform.to_parts(segments(song), chords(song))]  # noqa: E731
check("lady: the parts", kinds("lady") == ["Intro", "Verse", "Chorus", "Verse", "Chorus", "Bridge",
                                           "Verse", "Chorus", "Bridge", "Outro"], kinds("lady"))
check("summer69: the parts", kinds("summer69") == ["Intro", "Verse", "Chorus", "Verse", "Chorus", "Bridge",
                                                   "Instrumental", "Verse", "Chorus", "Outro"], kinds("summer69"))
check("weak: the parts", kinds("weak") == ["Intro", "Verse", "Chorus", "Verse", "Chorus", "Bridge", "Chorus",
                                           "Outro"], kinds("weak"))
check("ironic: the parts (no chords kept: pieces of one kind joined)",
      kinds("ironic") == ["Intro", "Verse", "Chorus", "Verse", "Chorus", "Bridge", "Verse", "Chorus", "Outro"],
      kinds("ironic"))

# -- the lyrics placed on the singing ----------------------------------------------------------
for song, right in (("summer69", 1.85), ("ironic", 0.85), ("lady", None), ("weak", None)):
    env, _ = envelope(song)
    lead = songexport.Lead("t", "a", (0, False), 100, 4, [], [])
    lead.synced = True
    for off in (0.0, -3.0, 2.0):
        lead.lyrics = [(t + off, w) for t, w in lines_of(song)]
        shift = songexport.lyric_shift(lead, env)
        if right is not None:
            check(f"{song}: lyrics {off:+.0f} s off moved {right - off:+.2f} s", abs(shift - (right - off)) <= 0.35,
                  f"moved {shift:+.2f}")
        else:
            base = songexport.lyric_shift(type("L", (), {"lyrics": lines_of(song)})(), env)
            check(f"{song}: lyrics {off:+.0f} s off found", abs((shift + off) - base) <= 0.35, f"moved {shift:+.2f}")

# -- every checked line in its part ------------------------------------------------------------
expect("summer69", sheet_parts("summer69", "Summer Of '69", "Bryan Adams", "So Far So Good"), [
    (5.02, "Verse"), (27.77, "Verse"), (31.57, "Chorus"), (45.34, "Chorus"), (66.11, "Verse"), (69.29, "Chorus"),
    (100.59, "Bridge"), (112.48, "Bridge"), (128.25, "Verse")])
expect("lady", sheet_parts("lady", "Lady of the Flowers", "Placebo", "Placebo"), [
    (38.19, "Verse"), (47.19, "Chorus"), (67.43, "Chorus"), (72.88, "Verse"), (122.45, "Chorus"), (128.22, "Bridge"),
    (149.39, "Bridge"), (154.38, "Verse"), (203.26, "Chorus"), (209.98, "Bridge")])
expect("weak", sheet_parts("weak", "Weak", "Skunk Anansie", "Paranoid & Sunburnt"), [
    (46.40, "Verse"), (50.79, "Chorus"), (87.03, "Verse"), (91.32, "Chorus"), (106.49, "Chorus"), (114.32, "Bridge"),
    (139.45, "Bridge"), (144.34, "Chorus")])

# -- Ironic: a line sung just before the bar its part was rounded to -------------------------------
# (its beats were heard from 0:34 only, and its chords aren't kept: the bars are built here)
with open(os.path.join(SONGS, "ironic", "beats.json")) as f:
    db = json.load(f)["downbeats"]
bl = float(np.median(np.diff(db)))
starts = [90.278 - 32 * bl + k * bl for k in range(83)]  # the bars as on the computer it went wrong on
bars = [(a, a + bl, [(None, 4, 4)]) for a in starts]
for use_times in (False, True):
    ai = songform.to_parts(segments("ironic"))
    times = {}
    secs = songexport.sections_from_times(ai, starts, len(bars), times)
    lead = songexport.Lead("Ironic", "Alanis Morissette", (11, False), 86, 4, bars, secs)
    lead.synced, lead.lyrics = True, lines_of("ironic")
    lead.part_times = times if use_times else None
    new = songexport.snap_to_lines(lead)
    up = songexport.pickup(lead)

    def part_of(t):
        k = max(i for i in range(len(new)) if bars[new[i][0]][0] - up <= t)
        return new[k][2]
    how = "the AI's times" if use_times else "bars only"
    check(f"ironic ({how}): 83.88 s in Verse", part_of(83.88) == "Verse", part_of(83.88))
    check(f"ironic ({how}): 88.90 s in Chorus", part_of(88.90) == "Chorus", part_of(88.90))

print(f"\n{sum(results)} of {len(results)} right")
sys.exit(0 if all(results) else 1)
