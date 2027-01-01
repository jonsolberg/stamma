"""The capo Stämma suggests for a song: the one that lets it be played with open chords.

    python tests/test_capo.py    (exit code 1 if one is wrong)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import harmony  # noqa: E402

NOTE = {"C": 0, "C#": 1, "Db": 1, "D": 2, "Eb": 3, "E": 4, "F": 5, "F#": 6, "G": 7, "Ab": 8, "G#": 8, "A": 9, "Bb": 10, "B": 11}


def chord(n):
    minor = n.endswith("m")
    return NOTE[n[:-1] if minor else n], "m" if minor else "", None


SONGS = [  # chords -> capo, and the shapes played above it
    ("Bb Eb F Gm", 3, "G C D Em"),
    ("G C D Em", 0, "G C D Em"),       # open chords already
    ("Am F C G", 0, "Am F C G"),       # one barre chord is fine
    ("C F G Am", 0, "C F G Am"),
    ("B E F# G#m", 4, "G C D Em"),
    ("Ab Db Eb Fm", 1, "G C D Em"),
    ("F#m D A E", 2, "Em C G D"),
]
bad = 0
for names, want, played in SONGS:
    cs = [chord(n) for n in names.split()]
    got = harmony.best_capo([(c, 10.0) for c in cs])
    shown = " ".join(harmony.name(harmony.capo_chord(c, got)) for c in cs)
    ok = got == want and shown == played.replace("b", "♭").replace("#", "♯")
    bad += not ok
    print(f"{'ok ' if ok else 'BAD'} {names:14} capo {got}: {shown}" + ("" if ok else f"   (wanted capo {want}: {played})"))
# the shape with a capo: B♭ with capo 3 is a G, counted from the capo
assert harmony.guitar_shape((10, "", None), 3) == ([3, 2, 0, 0, 0, 3], None)
print(f"{len(SONGS) - bad} of {len(SONGS)} right")
sys.exit(1 if bad else 0)
