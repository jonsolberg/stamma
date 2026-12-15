"""
Stämma – beats and beat 1 found with AI, for the click track.

The Beat This! model (Foscarin, Schlüter, Widmer, ISMIR 2024; MIT License; vendored in
beatthis/) hears where the beats and the bar lines are in a stretch of music. A saved song
is heard once from start to end (kept next to it as beats.json); while listening live, the
last stretch of music is heard again every second or two – the music is played a few seconds
late anyway, so the model can listen a little ahead – and the click is steered smoothly onto
the beats it finds.

Copyright (C) 2026 Jon Solberg – GPL v3 or later, see LICENSE.
"""

import json
import os
import sys
import threading

import numpy as np

FPS = 50            # the model's frames per second
MODEL_SR = 22050    # the sample rate it listens at
CHUNK = 1500        # frames the model was trained on (30 s)
BORDER = 6          # frames at each side of a chunk the model is unsure of


def _model_dir():
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "model", "beats")


def available():
    d = _model_dir()
    return any(os.path.exists(os.path.join(d, n + ".safetensors")) for n in ("final0", "small0"))


# -- the spectrogram, as Beat This! makes it (without needing torchaudio) -------------------

def _hz_to_mel(f):
    f = np.asarray(f, dtype=np.float64)
    lin = f / (200.0 / 3)
    log = 15.0 + np.log(np.maximum(f, 1e-10) / 1000.0) / (np.log(6.4) / 27.0)
    return np.where(f >= 1000.0, log, lin)


def _mel_to_hz(m):
    m = np.asarray(m, dtype=np.float64)
    lin = m * (200.0 / 3)
    log = 1000.0 * np.exp((np.log(6.4) / 27.0) * (m - 15.0))
    return np.where(m >= 15.0, log, lin)


def _mel_filters(sr=MODEL_SR, n_fft=1024, f_min=30.0, f_max=11000.0, n_mels=128):
    """Triangular slaney-scale filters without area normalisation (as torchaudio's default)."""
    freqs = np.linspace(0, sr // 2, n_fft // 2 + 1)
    pts = _mel_to_hz(np.linspace(_hz_to_mel(f_min), _hz_to_mel(f_max), n_mels + 2))
    diff = np.diff(pts)
    slopes = pts[None, :] - freqs[:, None]
    down = -slopes[:, :-2] / diff[:-1]
    up = slopes[:, 2:] / diff[1:]
    return np.maximum(0, np.minimum(down, up)).astype(np.float32)  # (freqs, mels)


class BeatFinder:
    """The model, loaded once. `find` returns beat and beat-1 positions in a stretch of music."""

    def __init__(self, device="cpu", name=None):
        import torch
        from safetensors.torch import load_file
        from beatthis.model import BeatThis
        self.torch = torch
        d = _model_dir()
        have = lambda n: os.path.exists(os.path.join(d, n + ".safetensors"))
        if name is None:  # the big model on a graphics card, the small one on the processor
            name = "final0" if device != "cpu" else "small0"
        if not have(name):
            name = "small0" if name == "final0" else "final0"
        with open(os.path.join(d, name + ".json"), encoding="utf-8") as f:
            hp = json.load(f)
        self.model = BeatThis(**hp)
        self.model.load_state_dict(load_file(os.path.join(d, name + ".safetensors")))
        self.model.to(device).eval()
        self.device = device
        self.name = name
        self.window = torch.hann_window(1024, device=device)
        self.mel = torch.from_numpy(_mel_filters()).to(device)
        self.lock = threading.Lock()

    def spectrogram(self, x22):
        torch = self.torch
        x = torch.as_tensor(np.ascontiguousarray(x22, dtype=np.float32), device=self.device)
        spec = torch.stft(x, 1024, hop_length=441, window=self.window, center=True, pad_mode="reflect",
                          return_complex=True).abs()
        spec = spec / 1024 ** 0.5  # torchaudio's normalized="frame_length"
        return torch.log1p(1000 * (spec.T @ self.mel))  # (frames, 128)

    def activations(self, mono, sr):
        """mono: float array at `sr`. Returns (beat, downbeat) logits per model frame (50 per second)."""
        import soxr
        torch = self.torch
        x = soxr.resample(np.asarray(mono, np.float32), sr, MODEL_SR) if sr != MODEL_SR else mono
        with self.lock, torch.inference_mode():
            spect = self.spectrogram(x)
            n = len(spect)
            beat = torch.full((n,), -1000.0, device=self.device)
            down = torch.full((n,), -1000.0, device=self.device)
            if n <= CHUNK:
                out = self.model(spect[None])
                beat[:], down[:] = out["beat"][0], out["downbeat"][0]
            else:  # longer than the model's half minute: overlapping pieces, borders left out
                step = CHUNK - 2 * BORDER
                starts = list(range(-BORDER, n - BORDER, step))
                starts[-1] = n - (CHUNK - BORDER)
                for s in starts:
                    a, b = max(s, 0), min(s + CHUNK, n)
                    piece = torch.nn.functional.pad(spect[a:b], (0, 0, a - s, s + CHUNK - b))
                    out = self.model(piece[None])
                    lo, hi = s + BORDER, s + CHUNK - BORDER
                    keep = slice(max(lo, 0), min(hi, n))
                    beat[keep] = out["beat"][0][keep.start - s:keep.stop - s]
                    down[keep] = out["downbeat"][0][keep.start - s:keep.stop - s]
        return beat.float().cpu().numpy(), down.float().cpu().numpy()

    def find(self, mono, sr):
        """Beats and beat 1s in `mono` as positions in samples (at `sr`) from its start."""
        beat, down = self.activations(mono, sr)
        return peaks(beat, down, sr)


def _picks(logits):
    """Frames where the model says there is a beat: above zero and the highest within ±70 ms,
    neighbours of equal height merged; refined to a fraction of a frame from the peak's shape."""
    n = len(logits)
    if n < 3:
        return np.zeros(0)
    pad = np.pad(logits, 3, constant_values=-1e9)
    win = np.lib.stride_tricks.sliding_window_view(pad, 7)
    is_peak = (logits >= win.max(axis=1)) & (logits > 0)
    idx = np.flatnonzero(is_peak)
    keep = []
    for i in idx:  # neighbouring frames of the same peak: keep the middle one
        if keep and i - keep[-1][-1] <= 1:
            keep[-1].append(i)
        else:
            keep.append([i])
    out = []
    for g in keep:
        i = g[len(g) // 2]
        f = float(i)
        if len(g) == 1 and 0 < i < n - 1:
            a, b, c = logits[i - 1], logits[i], logits[i + 1]
            den = a - 2 * b + c
            if den < 0:
                f += float(np.clip(0.5 * (a - c) / den, -0.5, 0.5))
        out.append(f)
    return np.array(out)


def peaks(beat, down, sr):
    """Beat and beat-1 positions (samples at sr) from the model's logits. Each beat 1 is moved
    to the nearest beat, as the model's authors do."""
    b = _picks(beat) / FPS * sr
    d = _picks(down) / FPS * sr
    if len(b) and len(d):
        d = np.unique(b[np.argmin(np.abs(b[None, :] - d[:, None]), axis=1)])
    return b, d


def octave(beats, downs, sr):
    """Whether the model's beats are double (2: take every other) or half (0.5: add one between)
    the tempo a musician would count, or right (1). The beats in a bar tell first – 8 means
    eighth notes – then the tempo itself: over 160 BPM is most often a song counted at half that."""
    b = np.asarray(beats, float)
    if len(b) < 6:
        return 1.0
    bpm = 60 * sr / float(np.median(np.diff(b)))
    d = np.asarray(downs, float)
    if len(d) >= 3:
        per = np.diff(np.searchsorted(b, d))
        per = per[(per > 0) & (per <= 16)]
        if len(per) >= 2:
            n = float(np.median(per))
            if n >= 7 and bpm / 2 >= 55:
                return 2.0
            if n <= 2.5 and bpm * 2 <= 170:
                return 0.5
    if bpm > 160 and bpm / 2 >= 70:
        return 2.0
    if bpm < 55:
        return 0.5
    return 1.0


def halve(b, d):
    """Every other beat, the half with the most beat 1s on it."""
    idx = np.searchsorted(b, d)
    idx = idx[idx < len(b)]
    par = int(np.bincount(idx % 2, minlength=2).argmax()) if len(idx) else 0
    return b[par::2]


# -- a saved song: heard once, kept as beats.json ----------------------------------------------

BEATS_FILE = "beats.json"
VERSION = 1


def load(folder):
    try:
        with open(os.path.join(folder, BEATS_FILE), encoding="utf-8") as f:
            d = json.load(f)
        if d.get("version") == VERSION:
            return np.array(d["beats"]), np.array(d["downbeats"])
    except (OSError, ValueError, KeyError):
        pass
    return None


def save(folder, beats_s, downs_s, model):
    with open(os.path.join(folder, BEATS_FILE), "w", encoding="utf-8") as f:
        json.dump({"version": VERSION, "model": "Beat This! " + model,
                   "beats": [round(float(t), 4) for t in beats_s],
                   "downbeats": [round(float(t), 4) for t in downs_s]}, f)
    try:  # the phone's zip gets them too, for the bars on Stämma Player's chord sheet
        import harmony
        harmony._add_to_zip(folder, os.path.join(folder, BEATS_FILE), BEATS_FILE)
    except Exception:
        pass


# -- beat grids for the click -----------------------------------------------------------------

class _Tracker:
    bpm = None   # (the old grid's tempo tracker had the detected tempo here)


class BeatList:
    """A click grid made of a list of beat positions (samples), numbered from k0; before and after
    the list it carries on at its tempo. Beat 1s are beat numbers from the model, or set by hand.
    Has the same face as tempo.BeatGrid, so the click, the display and the chord sheet use either."""

    def __init__(self, sr):
        self.sr = sr
        self.lock = threading.RLock()
        self.b = np.zeros(0)        # beat positions
        self.k0 = 0                 # the number of b[0]
        self.period = None          # samples per beat now
        self.locked = False
        self.tracker = _Tracker()
        self.meter_choice = "Auto"
        self.meter = 4
        self.detected_meter = None
        self.downbeats = []         # beat numbers the model heard as beat 1 (sorted)
        self.downbeat_k = 0
        self.downbeat_manual = False
        self.ignore_before = 0
        self.user_octave = False

    # -- the face of tempo.BeatGrid ---------------------------------------------------------
    @property
    def anchor(self):
        return float(self.b[0]) if len(self.b) else None

    @property
    def anchor_k(self):
        return self.k0

    @property
    def fit_pts(self):
        return self.b

    @property
    def bpm(self):
        return 60 * self.sr / self.period if self.period else None

    def ready(self):
        return self.locked and len(self.b) > 1

    def _p0(self):
        return float(np.median(np.diff(self.b[:9]))) if len(self.b) > 2 else self.period

    def beat_pos(self, k):
        b = self.b
        i = k - self.k0
        if 0 <= i < len(b):
            return float(b[i])
        if i < 0:
            return float(b[0] + i * self._p0())
        return float(b[-1] + (i - len(b) + 1) * self.period)

    def beat_number(self, pos):
        b = self.b
        if pos <= b[0]:
            return self.k0 + int(np.round((pos - b[0]) / self._p0()))
        if pos >= b[-1]:
            return self.k0 + len(b) - 1 + int(np.round((pos - b[-1]) / self.period))
        i = int(np.searchsorted(b, pos))
        return self.k0 + (i if b[i] - pos < pos - b[i - 1] else i - 1)

    def phase(self, pos):
        if not len(self.b) or not self.period:
            return None
        with self.lock:
            k = self.beat_number(pos)
            if self.beat_pos(k) > pos:
                k -= 1
            a, c = self.beat_pos(k), self.beat_pos(k + 1)
        return float(min(max((pos - a) / (c - a), 0.0), 1.0)) if c > a else None

    def set_meter(self, choice):
        self.meter_choice = choice
        if choice != "Auto":
            self.meter = int(choice.split("/")[0])
        elif self.detected_meter:
            self.meter = self.detected_meter

    def set_downbeat(self, pos):
        if not len(self.b):
            return
        with self.lock:
            self.downbeat_k = self.beat_number(pos)
            self.downbeat_manual = True

    def beat_in_bar(self, pos):
        if not len(self.b) or pos is None:
            return None
        with self.lock:
            k = self.beat_number(pos)
            ref = self.downbeat_k
            if not self.downbeat_manual and self.downbeats:  # the latest beat 1 the model heard
                i = int(np.searchsorted(self.downbeats, k, side="right")) - 1
                if i >= 0 and k - self.downbeats[i] < 4 * self.meter:
                    ref = self.downbeats[i]
        return (k - ref) % self.meter + 1

    def render(self, start, length, tick, accent):
        out = np.zeros(length, np.float32)
        if not len(self.b) or not self.period:
            return out
        with self.lock:
            k = self.beat_number(start - len(tick))
            while True:
                p = self.beat_pos(k)
                if p >= start + length:
                    break
                i = int(round(p - start))
                a0, a1 = max(i, 0), min(i + len(tick), length)
                if a1 > a0:
                    out[a0:a1] += tick[a0 - i:a1 - i]
                k += 1
        return out

    def _bars(self, down_positions):
        """Beat 1s (positions) -> beat numbers, the time signature and its beat 1."""
        if not len(self.b):
            return
        ks = sorted({self.beat_number(d) for d in down_positions
                     if abs(d - self.beat_pos(self.beat_number(d))) < 0.3 * self.period})
        self.downbeats = ks
        gaps = np.diff(ks)
        gaps = gaps[(gaps >= 2) & (gaps <= 7)]
        if len(gaps) >= 3:
            vals, counts = np.unique(gaps, return_counts=True)
            self.detected_meter = int(vals[np.argmax(counts)])
            if self.meter_choice == "Auto":
                self.meter = self.detected_meter
        if ks and not self.downbeat_manual:
            res = np.bincount(np.array(ks) % self.meter, minlength=self.meter)
            self.downbeat_k = int(np.argmax(res))


class SongGrid(BeatList):
    """A saved song: every beat from start to end, heard once by the model. Follows the song's
    own tempo changes; ½× and 2× halve or double it for the song."""

    def __init__(self, sr, beats, downbeats):
        super().__init__(sr)
        b, d = np.asarray(beats, float), np.asarray(downbeats, float)
        o = octave(b, d, sr)  # count the song as a musician would
        if o == 2.0:
            b = halve(b, d)
        elif o == 0.5 and len(b) > 1:
            b = np.sort(np.concatenate([b, (b[:-1] + b[1:]) / 2]))
        self.orig = (b, d)
        self.factor = 1.0
        self._build()

    def _build(self):
        b, d = self.orig
        if self.factor >= 2 and len(b) > 1:  # double: a beat between every two
            mids = (b[:-1] + b[1:]) / 2
            b = np.sort(np.concatenate([b, mids]))
        elif self.factor <= 0.5 and len(b) > 1:  # half: every other beat, on the beat 1s' side
            b = halve(b, d)
        with self.lock:
            self.b = b
            self.k0 = 0
            self.period = float(np.median(np.diff(b))) if len(b) > 1 else None
            self.locked = len(b) > 1
            if self.locked:
                self._bars(d)

    def reset(self):
        pass  # the whole song is known: a jump in it changes nothing

    def scale(self, f):
        self.factor = min(max(self.factor * f, 0.5), 2.0)
        self.user_octave = self.factor != 1.0
        self._build()
        return True

    def render(self, start, length, tick, accent):
        if len(self.b) > 8:  # the tempo shown: the beats around here
            i = int(np.searchsorted(self.b, start))
            seg = np.diff(self.b[max(i - 4, 0):i + 5])
            if len(seg):
                self.period = float(np.median(seg))
        return super().render(start, length, tick, accent)


class LiveGrid(BeatList):
    """Live: the model hears the last stretch of music every second or two. The beats not yet
    played are laid out again each time from the last beat played, at the tempo heard, each one
    moved part of the way to where the model hears it – so the click follows the band without
    jumps. Half or double the tempo heard has to last a while before the click changes to it."""

    REBUILD_AHEAD = 6.0     # seconds of beats laid out past what has been heard
    OCTAVE_AFTER = 30.0     # seconds of the model hearing half or double before the click follows
    CHANGE_AFTER = 6.0      # seconds of a new tempo before the click changes to it
    PULL = 0.5              # how much of a beat's distance to the heard beat it moves
    MAX_STEP = 0.12         # ... but never more than this part of a beat

    def __init__(self, sr):
        super().__init__(sr)
        self.rendered_to = 0.0
        self.mode = ("auto", None, None)
        self._targets = np.zeros(0)
        self._downs = []
        self._octave_since = None
        self._change_since = None
        self._heard_to = 0.0
        self.factor = 1.0

    def reset(self):
        with self.lock:
            ib = self.ignore_before
            meter_choice = self.meter_choice
            self.__init__(self.sr)
            self._oct_votes = []
            self.ignore_before = ib if ib == float("inf") else 0
            self.set_meter(meter_choice)

    def ready(self):
        return len(self.b) > 1 and (self.locked or self.mode[0] == "manual")

    def scale(self, f):
        if not self.period:
            return False
        with self.lock:
            self.factor = min(max(self.factor * f, 0.5), 2.0)
            self.user_octave = self.factor != 1.0
            self.period /= f
            self._layout()
        return True

    def set_mode(self, mode, manual_bpm, tap_anchor):
        m = (mode, manual_bpm, tap_anchor)
        if m == self.mode:
            return
        with self.lock:
            self.mode = m
            if mode == "manual":
                self.period = 60 * self.sr / manual_bpm
            self._layout()

    def render(self, start, length, tick, accent):
        with self.lock:
            self.rendered_to = max(self.rendered_to, start + length)
        return super().render(start, length, tick, accent)

    def update(self, beats, downs, win_start, win_end):
        """beats, downs: positions the model heard in the music [win_start, win_end)."""
        sr = self.sr
        lo = max(win_start + 1.0 * sr, self.ignore_before)
        hi = win_end - 0.3 * sr  # the model needs to hear a little after a beat
        det = beats[(beats > lo) & (beats < hi)]
        if len(det) < 4:
            return
        # count it as a musician would: the window's own call, kept steady by the last few calls
        self._oct_votes = (getattr(self, "_oct_votes", []) + [octave(beats, downs, sr)])[-8:]
        o = max((2.0, 1.0, 0.5), key=self._oct_votes.count)
        if o == 2.0:
            det = halve(det, downs)
        elif o == 0.5:
            det = np.sort(np.concatenate([det, (det[:-1] + det[1:]) / 2]))
        if len(det) < 3:
            return
        p = float(np.median(np.diff(det)[-12:]))
        if not 0.25 * sr <= p <= 1.6 * sr:
            return
        now = win_end / sr
        with self.lock:
            manual = self.mode[0] == "manual"
            if manual:
                pass
            elif self.period is None:
                self.period = p
            else:
                ratio = p / self.period
                m = min((0.5, 1.0, 2.0), key=lambda r: abs(ratio / r - 1))
                close = abs(ratio / m - 1) < 0.06
                if close and m == 1.0:
                    self.period = 0.85 * self.period + 0.15 * p
                    self._octave_since = self._change_since = None
                    self.locked = True
                elif close and not self.user_octave:  # the model hears half or double
                    self._change_since = None
                    if self._octave_since is None:
                        self._octave_since = now
                    elif now - self._octave_since > self.OCTAVE_AFTER:
                        self.period = p
                        self._octave_since = None
                elif not close:  # another tempo
                    self._octave_since = None
                    if self._change_since is None or abs(self._change_p / p - 1) > 0.05:
                        self._change_since, self._change_p = now, p
                    elif now - self._change_since > self.CHANGE_AFTER:
                        self.period = p
                        self._change_since = None
            # the beats heard, at the click's tempo (every other one, or one between, if the
            # model hears double or half)
            r = self.period / p
            if r > 1.5:
                det = det[self._parity(det)::2]
            elif r < 0.67:
                det = np.sort(np.concatenate([det, (det[:-1] + det[1:]) / 2]))
            self._targets = det
            self._heard_to = hi
            if not self.locked and not manual and len(det) >= 6:
                self.locked = True
            self._layout()
            self._downs = [d for d in self._downs if d > hi - 60 * sr] + \
                [d for d in downs[(downs > lo) & (downs < hi)] if not self._downs or d > self._downs[-1] + 0.2 * sr]
            if len(self.b):
                self._bars(self._downs)

    def _parity(self, det):
        """Which every-other beat lies on the click's beats."""
        if len(self.b) < 2:
            return 0
        err = [np.mean([abs(d - self.beat_pos(self.beat_number(d))) for d in det[s::2]]) for s in (0, 1)]
        return int(np.argmin(err))

    def _layout(self):
        """Lay out the beats after those already played."""
        if not self.period:
            return
        sr, P = self.sr, self.period
        mode, _, tap = self.mode
        b = self.b
        frozen = b[b < self.rendered_to] if len(b) else b
        k0 = self.k0
        targets = self._targets
        if mode == "manual" and tap is not None and (not len(frozen) or tap > frozen[-1]):
            # a tap: the beat is there (beats already played stay)
            gap = tap - frozen[-1] if len(frozen) else 0
            k_tap = (k0 + len(frozen) - 1 + max(int(round(gap / P)), 1)) if len(frozen) else 0
            frozen = frozen[frozen < tap - 0.5 * P]
            if not len(frozen):
                k0 = k_tap
            last, k_last, new = tap, k_tap, [tap]
            pull = 0.0
        elif len(frozen):
            last, k_last, new = float(frozen[-1]), k0 + len(frozen) - 1, []
            if self.rendered_to - last > 2 * P:  # a gap (a break in the music): start again where heard
                nxt = targets[targets > self.rendered_to] if len(targets) else targets
                if len(nxt):
                    k_last = k_last + int(round((nxt[0] - last) / P)) - 1
                    last = float(nxt[0]) - P
            pull = 0.0 if tap is not None and mode == "manual" else self.PULL
        else:
            start = targets[targets >= self.rendered_to] if len(targets) else targets
            if not len(start):
                return
            last, k_last, new = float(start[0]), 0, [float(start[0])]
            k0 = 0
            pull = 1.0
        end = max(self._heard_to, self.rendered_to) + self.REBUILD_AHEAD * sr
        while last < end:
            pred = last + P
            if len(targets) and pull:
                j = int(np.searchsorted(targets, pred))
                near = [t for t in targets[max(j - 1, 0):j + 1] if abs(t - pred) < 0.3 * P]
                if near:
                    e = min(near, key=lambda t: abs(t - pred)) - pred
                    pred += float(np.clip(pull * e, -self.MAX_STEP * P, self.MAX_STEP * P))
            if pred < self.rendered_to:  # moved back into what has been played: play it now instead
                pred = self.rendered_to
            new.append(pred)
            last = pred
        nb = np.concatenate([frozen, np.array(new)]) if len(frozen) else np.array(new)
        if len(frozen) and len(new) and k_last != k0 + len(frozen) - 1:
            # numbered across a gap: fill it with beats at the tempo so numbering stays right
            gapn = k_last - (k0 + len(frozen) - 1)
            fill = frozen[-1] + P * np.arange(1, gapn + 1)
            fill = fill[fill < new[0] - 0.5 * P]
            nb = np.concatenate([frozen, fill, np.array(new)])
        if len(nb) > 3000:  # keep the last quarter of an hour or so
            cut = len(nb) - 3000
            nb, k0 = nb[cut:], k0 + cut
        self.b, self.k0 = nb, k0
