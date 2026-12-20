"""Song forms for testing how Stämma finds the parts of a song (songexport.lyric_sections and
harmony.sections). Every song is made up – chords, bars and placeholder lyrics in the shape of
common song forms – so that improving the guess for one song can't quietly break another.

    python tests/test_sections.py        (exit code 1 if a form comes out wrong)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import harmony  # noqa: E402
import songexport as SE  # noqa: E402

C, D, E, F, G, A, B = ((pc, "", None) for pc in (0, 2, 4, 5, 7, 9, 11))
Am, Dm, Em, Bm, Fsm = ((pc, "m", None) for pc in (9, 2, 4, 11, 6))
Bb, E7, A7, D7 = (10, "", None), (4, "7", None), (9, "7", None), (2, "7", None)


def song(parts, bpm=100, key=(0, False), breaks=True, words=None):
    """parts: [(kind expected, chords (one per bar, repeated), bars, lines or None)].
    Returns (Lead, expected [(first bar, kind)])."""
    bar = 4 * 60.0 / bpm
    bars, lyrics, expected, i = [], [], [], 0
    for kind, chords, n, lines in parts:
        b0 = i
        for k in range(n):
            bars.append((i * bar, (i + 1) * bar, [(chords[k % len(chords)], 0, 4)]))
            i += 1
        if lines:
            if breaks:
                lyrics.append((b0 * bar - 0.6, ""))
            mark = [w for w in lines if w.startswith("[")]
            lines = [w for w in lines if not w.startswith("[")]
            for w in mark:  # a part's name: just before its first line
                lyrics.append((b0 * bar - 0.4, w))
            step = n / len(lines)
            for k, w in enumerate(lines):
                # sung a little before the bar line now and then, as singers do
                lyrics.append((b0 * bar + k * step * bar - (0.35 if k == 0 else 0.0), w))
        if not expected or expected[-1][1] != kind:
            expected.append((b0, kind))
    lead = SE.Lead("Test", "Test", key, bpm, 4, bars, harmony.sections(bars),
                   lyrics if any(p[3] for p in parts) else None, True)
    return lead, expected


def lines(tag, n=4):
    return [f"{tag} line {k + 1} with some words" for k in range(n)]


CH = ["hold on to the night", "hold on to the light", "never let it go", "hold on to the night"]
CH2 = ["we were young and free"] + ["hold on to the night"]
PRE = ["and the morning comes", "and the morning goes"]
REF = "and that is how it goes"

FORMS = {
    # verse – chorus, chorus words repeat, stanza breaks in the lyrics
    "verse-chorus": [("Intro", [C, G], 4, None), ("Verse", [C, G, Am, F], 8, lines("v1")),
                     ("Chorus", [F, G, C, Am], 8, CH), ("Verse", [C, G, Am, F], 8, lines("v2")),
                     ("Chorus", [F, G, C, Am], 8, CH), ("Bridge", [Dm, Em, F, G], 8, lines("br")),
                     ("Chorus", [F, G, C, Am], 16, CH + CH), ("Outro", [C, G], 4, None)],
    # verse and chorus on the same chords (the words tell them apart)
    "same-chords": [("Intro", [Em], 4, None), ("Verse", [C, Em, D, C], 16, lines("v1", 8)),
                    ("Chorus", [C, Em, D, C], 8, CH), ("Verse", [C, Em, D, C], 8, lines("v2")),
                    ("Chorus", [C, Em, D, C], 8, CH), ("Bridge", [G, A, C, D], 8, ["b one", "b two", "b one", "b two"]),
                    ("Chorus", [C, Em, D, C], 8, CH)],
    # the chorus's words change each time; only its last line comes back
    "changing-chorus": [("Intro", [D, A], 4, None), ("Verse", [D, A], 16, lines("v1", 8)),
                        ("Chorus", [Bm, A, D, G], 8, ["c1 a", "c1 b", "c1 c", "best days of my life"]),
                        ("Instrumental", [D, A], 4, None), ("Verse", [D, A], 8, lines("v2")),
                        ("Chorus", [Bm, A, D, G], 8, ["c2 a", "c2 b", "c2 c", "best days of my life"]),
                        ("Bridge", [F, Bb, C, C], 8, lines("br")), ("Verse", [D, A], 8, lines("v3")),
                        ("Chorus", [Bm, A, D, G], 8, ["c3 a", "c3 b", "c3 c", "best days of my life"]),
                        ("Outro", [D, A], 8, ["summer of the year", "summer of the year", "summer of the year"])],
    # a pre-chorus between verse and chorus, with words of its own each time
    "pre-chorus": [("Verse", [C, G, Am, F], 8, lines("v1")), ("Pre-chorus", [Dm, G], 4, PRE),
                   ("Chorus", [F, G, C, Am], 8, CH), ("Verse", [C, G, Am, F], 8, lines("v2")),
                   ("Pre-chorus", [Dm, G], 4, PRE), ("Chorus", [F, G, C, Am], 16, CH + CH)],
    # the song starts with its chorus
    "chorus-first": [("Chorus", [G, D, Em, C], 8, CH), ("Verse", [Em, C, G, D], 8, lines("v1")),
                     ("Chorus", [G, D, Em, C], 8, CH), ("Verse", [Em, C, G, D], 8, lines("v2")),
                     ("Chorus", [G, D, Em, C], 8, CH), ("Outro", [G], 4, None)],
    # verses that end on the same line, and a chorus of its own
    "verse-refrain": [("Verse", [Am, F, C, G], 8, ["v1 a", "v1 b", "v1 c", REF]),
                      ("Chorus", [F, G, C, C], 8, CH), ("Verse", [Am, F, C, G], 8, ["v2 a", "v2 b", "v2 c", REF]),
                      ("Chorus", [F, G, C, C], 8, CH), ("Verse", [Am, F, C, G], 8, ["v3 a", "v3 b", "v3 c", REF]),
                      ("Chorus", [F, G, C, C], 8, CH)],
    # AABA: verses with the title line, a bridge on other chords
    "aaba": [("Verse", [C, Am, Dm, G], 8, ["a1 a", "a1 b", "a1 c", "blue moon tonight"]),
             ("Verse", [C, Am, Dm, G], 8, ["a2 a", "a2 b", "a2 c", "blue moon tonight"]),
             ("Bridge", [F, Bb, E7, Am], 8, lines("br")),
             ("Verse", [C, Am, Dm, G], 8, ["a3 a", "a3 b", "a3 c", "blue moon tonight"])],
    # a 12-bar blues: new words every time, a solo in between
    "blues": [("Verse", [A7, A7, A7, A7, D7, D7, A7, A7, E7, D7, A7, E7], 12, lines("v1", 3)),
              ("Verse", [A7, A7, A7, A7, D7, D7, A7, A7, E7, D7, A7, E7], 12, lines("v2", 3)),
              ("Instrumental", [A7, A7, A7, A7, D7, D7, A7, A7, E7, D7, A7, E7], 12, None),
              ("Verse", [A7, A7, A7, A7, D7, D7, A7, A7, E7, D7, A7, E7], 12, lines("v3", 3))],
    # a guitar solo over the verse's chords, and a chorus repeated to the end
    "solo-and-fade": [("Intro", [Em, C], 4, None), ("Verse", [Em, C, G, D], 8, lines("v1")),
                      ("Chorus", [C, D, G, G], 8, CH), ("Instrumental", [Em, C, G, D], 8, None),
                      ("Verse", [Em, C, G, D], 8, lines("v2")), ("Chorus", [C, D, G, G], 24, CH + CH + CH)],
    # a one-line chorus, sung four times
    "hook": [("Verse", [Am, G, F, G], 8, lines("v1")), ("Chorus", [C, G], 8, ["na na hey hey"] * 4),
             ("Verse", [Am, G, F, G], 8, lines("v2")), ("Chorus", [C, G], 8, ["na na hey hey"] * 4)],
    # the bridge sings a few lines over and over, with small changes
    "repeating-bridge": [("Verse", [C, Em, D, C], 8, lines("v1")), ("Chorus", [C, E, D, C], 8, CH),
                         ("Verse", [C, Em, D, C], 8, lines("v2")), ("Chorus", [C, E, D, C], 8, CH),
                         ("Bridge", [G, A, C, D], 16, ["in this soul", "in this heart", "too much for you",
                                                       "in this soul", "in this heart", "too much for you oh oh",
                                                       "in this soul", "in this heart"]),
                         ("Chorus", [C, E, D, C], 8, CH)],
    # verses ending on a line the chorus also starts with, and an outro of a few lines sung over and over
    "refrain-and-outro": [("Intro", [Em], 4, None),
                          ("Verse", [C, Em, D, C], 16, ["v1 a", "v1 b", "v1 c", "cos i wanted you",
                                                        "v2 a", "v2 b", "v2 c", "cos i wanted you"]),
                          ("Chorus", [C, E, D, C], 8, ["weak as i am no tears", "weak as i am no tears",
                                                       "deep as i am no fool", "weak as i am"]),
                          ("Verse", [C, Em, D, C], 8, ["v3 a", "v3 b", "v3 c", "cos i wanted you"]),
                          ("Chorus", [C, E, D, C], 8, ["weak as i am no tears", "weak as i am no tears",
                                                       "deep as i am no fool", "weak as i am"]),
                          ("Outro", [G, A, C, D], 16, ["in this soul", "in this heart", "too much",
                                                       "in this soul", "in this heart", "too much",
                                                       "in this soul", "in this heart"])],
}
# the parts named in the lyrics
MARKED = [("Verse", [C, G], 8, ["[Verse 1]"] + lines("v1", 3)), ("Chorus", [C, G], 8, ["[Chorus]"] + lines("c", 3)),
          ("Verse", [C, G], 8, ["[Verse 2]"] + lines("v2", 3)), ("Chorus", [C, G], 8, ["[Chorus]"] + lines("c2", 3))]


def check(name, parts, breaks=True):
    lead, expected = song(parts, breaks=breaks)
    got = SE.lyric_sections(lead) or lead.sections
    got = [(s[0], s[2]) for s in got]
    ok = len(got) == len(expected) and all(g[1] == e[1] and abs(g[0] - e[0]) <= 1 for g, e in zip(got, expected))
    return ok, expected, got


def main():
    bad = 0
    cases = [(n, p, True) for n, p in FORMS.items()] + [(n + " (no stanza breaks)", p, False) for n, p in FORMS.items()]
    cases.append(("marked", MARKED, True))
    for name, parts, breaks in cases:
        ok, expected, got = check(name, parts, breaks)
        print(("ok    " if ok else "WRONG ") + name)
        if not ok:
            bad += 1
            print("      expected", " · ".join(f"{k}@{b + 1}" for b, k in expected))
            print("      got     ", " · ".join(f"{k}@{b + 1}" for b, k in got))
    print(f"{len(cases) - bad} of {len(cases)} right")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
