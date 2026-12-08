"""
Stämma – tempo and beat finding for the click track.

The drum part from the separation is turned into an onset envelope (how much new
sound starts in each ~12 ms frame). The tempo is the strongest repetition in that
envelope between 60 and 200 BPM, accumulated over several blocks so it settles.
The beat positions are where the envelope lines up best with that tempo.

Positions are absolute sample positions in the input stream, so they stay valid
from block to block and can be matched with what is played out.

Copyright (C) 2026 Jon Solberg – GPL v3 or later, see LICENSE.
"""

import numpy as np

HOP = 512
N_FFT = 1024
MIN_BPM, MAX_BPM = 60.0, 200.0


def onset_envelope(x):
    """x: mono signal. Returns the onset strength per frame (frame i ~ sample i*HOP + N_FFT/2)."""
    if len(x) < N_FFT * 2:
        return np.zeros(1, np.float32)
    n = 1 + (len(x) - N_FFT) // HOP
    idx = np.arange(N_FFT)[None, :] + HOP * np.arange(n)[:, None]
    frames = x[idx] * np.hanning(N_FFT)[None, :]
    mag = np.log1p(100 * np.abs(np.fft.rfft(frames, axis=1)))
    flux = np.maximum(np.diff(mag, axis=0, prepend=mag[:1]), 0).sum(axis=1)
    # remove the slowly varying part, keep the attacks
    k = 16
    local = np.convolve(flux, np.ones(k) / k, mode="same")
    env = np.maximum(flux - local, 0)
    env = np.convolve(env, np.array([0.25, 0.6, 1.0, 0.6, 0.25]), mode="same")  # tolerate timing jitter
    peak = env.max()
    return (env / peak).astype(np.float32) if peak > 0 else env.astype(np.float32)


# an attack starts about 1.25 frames after the envelope frame where it peaks (measured)
ONSET_FRAME = 1.25


class TempoTracker:
    def __init__(self, sr):
        self.sr = sr
        self.fps = sr / HOP
        self.acf = None
        self.bpm = None          # detected tempo
        self.confidence = 0.0
        self.env = None          # the latest envelope (all parts) and where it starts
        self.env_drums = None    # the same for the drums alone, None while they rest
        self.env_low = None      # kick drum and bass: tells the beat from the off-beat
        self.env_start = 0
        self.acf_kick = None     # how the kick and snare repeat
        self.acf_low = None      # how the kick alone repeats

    PART_WEIGHTS = (1.0, 0.6, 0.4)  # drums, bass, the other instruments

    def update(self, drums, start, bass=None, harmony=None):
        """drums: (n, 2) drum part, starting at absolute sample position `start`; bass and
        harmony: the bass and the other instruments (mono). The beat is heard in all of them,
        so a drum fill or a break in the drums doesn't throw it off."""
        env = None
        self.env_drums = None
        self.env_low = None
        low = [low_onset_envelope(p) for p in (drums.mean(axis=1), bass)
               if p is not None and float(np.sqrt(np.mean(p ** 2))) >= 0.003]
        low = [l / l.max() for l in low if l.max() > 0]
        if low:  # kick drum and bass notes: what's on the beat rather than between the beats
            m = min(len(l) for l in low)
            self.env_low = sum(l[:m] for l in low)
        for n, (part, w) in enumerate(zip((drums.mean(axis=1), bass, harmony), self.PART_WEIGHTS)):
            if part is None or float(np.sqrt(np.mean(part ** 2))) < 0.003:
                continue
            e = onset_envelope(part)
            if n == 0:
                self.env_drums = e  # where the beats are is measured on the drums (sharpest attacks)
            env = e * w if env is None else env + e[:len(env)] * w
        if env is None or env.max() <= 0:
            self.env = None
            return
        env = (env / env.max()).astype(np.float32)
        self.env, self.env_start = env, start
        lo = int(self.fps * 60 / MAX_BPM)
        hi = int(self.fps * 60 / MIN_BPM) + 1
        if len(env) < hi * 2:
            return
        e = env ** 1.5  # strong hits (kick, snare) count more than hi-hats
        e = e - e.mean()
        maxlag = min(4 * hi, len(e) - 1)
        acf = np.correlate(e, e, mode="full")[len(e) - 1:len(e) - 1 + maxlag + 1]
        if acf[0] <= 0:
            return
        acf = acf / acf[0]
        self.acf = acf if self.acf is None else 0.6 * self.acf + 0.4 * acf
        lags = np.arange(lo, hi)
        bpms = 60 * self.fps / lags
        # a real beat period also repeats at 2 and 4 times its length
        acc = self.acf
        def at(l):
            l = np.minimum(l, len(acc) - 1)
            return acc[l]
        support = at(lags) + 0.5 * at(2 * lags) * (2 * lags < len(acc)) + 0.25 * at(4 * lags) * (4 * lags < len(acc))
        prior = np.exp(-0.5 * (np.log2(bpms / 120.0) / 0.55) ** 2)  # prefer ordinary tempos
        score = support * prior
        i = int(np.argmax(score))
        # a beat of 1.5 real beats (e.g. 106 instead of 159 BPM) also repeats well; if the
        # faster tempo, 2/3 of the lag, repeats about as well, that is the real beat
        j = int(round(lags[i] * 2 / 3)) - lo
        if 0 <= j < len(score):
            j = max(range(max(j - 1, 0), min(j + 2, len(score))), key=lambda x: support[x])
            if support[j] >= 0.85 * support[i]:
                i = j
        # double or half? Kick and snare usually take turns on every beat, while the hi-hats
        # play twice as often. If the kick and snare (without hi-hats) repeat every two of the
        # chosen beats but hardly every one, the chosen beat is the hi-hats: the beat is twice as long.
        body = body_onset_envelope(drums.mean(axis=1)) if self.env_drums is not None else None
        if body is not None and len(body) > 4 * hi and body.max() > 0:
            k = body - body.mean()
            ka = np.correlate(k, k, mode="full")[len(k) - 1:len(k) - 1 + maxlag + 1]
            if ka[0] > 0:
                ka = ka / ka[0]
                self.acf_kick = ka if self.acf_kick is None else 0.6 * self.acf_kick + 0.4 * ka
        kick = low_onset_envelope(drums.mean(axis=1)) if self.env_drums is not None else None
        if kick is not None and len(kick) > 4 * hi and kick.max() > 0:
            k = kick - kick.mean()
            ka = np.correlate(k, k, mode="full")[len(k) - 1:len(k) - 1 + maxlag + 1]
            if ka[0] > 0:
                ka = ka / ka[0]
                self.acf_low = ka if self.acf_low is None else 0.6 * self.acf_low + 0.4 * ka
        # the kick alone: if it repeats every 4 chosen beats but not every 2, same conclusion
        halve = False
        if self.acf_low is not None:
            l = int(lags[i])
            def lat(x):
                x = int(round(x))
                return float(self.acf_low[max(x - 1, 0):x + 2].max()) if x + 2 < len(self.acf_low) else None
            two, four = lat(2 * l), lat(4 * l)
            halve = two is not None and four is not None and four > 0.25 and four > 2.0 * max(two, 0.0)
        if self.acf_kick is not None:
            l = int(lags[i])
            def kat(x):
                x = int(round(x))
                return float(self.acf_kick[max(x - 1, 0):x + 2].max()) if x + 2 < len(self.acf_kick) else None
            one, two = kat(l), kat(2 * l)
            j = 2 * l - lo
            halve = halve or (one is not None and two is not None and two > 0.2 and two > 1.5 * max(one, 0.0))
        if halve and 2 * int(lags[i]) - lo < len(score):
            i = 2 * int(lags[i]) - lo
        lag = float(lags[i])
        if 0 < i < len(score) - 1:  # parabolic refinement
            a, b, c = score[i - 1], score[i], score[i + 1]
            d = a - 2 * b + c
            if d != 0:
                lag += 0.5 * (a - c) / d
        self.confidence = float(support[i]) / 1.75
        if self.confidence > 0.05:
            self.bpm = 60 * self.fps / lag

    def beat_anchor(self, period):
        """The absolute sample position of a beat, for a beat period in samples, or None."""
        if self.env is None:
            return None
        p = period / HOP  # period in frames
        env = (self.env_drums if self.env_drums is not None else self.env) ** 2  # the strongest hits decide
        n = len(env)
        best, best_off = -1.0, 0.0
        steps = max(int(p * 2), 1)
        for s in range(steps):
            off = s * p / steps
            pos = np.arange(off, n - 1, p).astype(int)
            score = env[pos].sum() / max(len(pos), 1)
            if score > best:
                best, best_off = score, off
        if self.env_low is not None:  # the beat, not the off-beat: where the kick and bass are
            low = self.env_low
            def at(off):
                pos = np.arange(off, len(low) - 1, p).astype(int)
                return float(np.sum(low[np.clip(pos, 0, len(low) - 1)] ** 2))
            other = (best_off + p / 2) % p
            if at(other) > 1.3 * at(best_off):
                best_off = other
        return self.env_start + (best_off + ONSET_FRAME) * HOP


def render_clicks(start, length, anchor, period, sr, tick):
    """A click track for samples [start, start+length): a tick on every beat."""
    out = np.zeros(length, np.float32)
    if anchor is None or not period:
        return out
    k = np.ceil((start - len(tick) - anchor) / period)
    b = anchor + k * period
    while b < start + length:
        i = int(round(b - start))
        a0, a1 = max(i, 0), min(i + len(tick), length)
        if a1 > a0:
            out[a0:a1] += tick[a0 - i:a1 - i]
        b += period
    return out


def make_tick(sr):
    t = np.arange(int(0.03 * sr)) / sr
    return (0.6 * np.sin(2 * np.pi * 1600 * t) * np.exp(-t * 140)).astype(np.float32)


def body_onset_envelope(x, max_hz=2000):
    """Onset strength below about 2 kHz: kick and snare, without the hi-hats and cymbals."""
    if len(x) < N_FFT * 2:
        return np.zeros(1, np.float32)
    n = 1 + (len(x) - N_FFT) // HOP
    idx = np.arange(N_FFT)[None, :] + HOP * np.arange(n)[:, None]
    frames = x[idx] * np.hanning(N_FFT)[None, :]
    top = int(max_hz * N_FFT / 44100)
    mag = np.log1p(100 * np.abs(np.fft.rfft(frames, axis=1))[:, 1:top])
    flux = np.maximum(np.diff(mag, axis=0, prepend=mag[:1]), 0).sum(axis=1)
    local = np.convolve(flux, np.ones(16) / 16, mode="same")
    return np.maximum(flux - local, 0).astype(np.float32)


def low_onset_envelope(x):
    """Onset strength of the lowest frequencies (kick drum) per frame."""
    if len(x) < N_FFT * 2:
        return np.zeros(1, np.float32)
    n = 1 + (len(x) - N_FFT) // HOP
    idx = np.arange(N_FFT)[None, :] + HOP * np.arange(n)[:, None]
    frames = x[idx] * np.hanning(N_FFT)[None, :]
    low = (np.abs(np.fft.rfft(frames, axis=1))[:, 1:5] ** 2).sum(axis=1)  # energy at about 40–170 Hz
    flux = np.maximum(np.diff(low, prepend=low[:1]), 0)
    return np.sqrt(flux).astype(np.float32)


class BeatGrid:
    """A steady beat grid for the click: locks onto a tempo, keeps going through
    breaks, and keeps track of the bar (time signature and beat 1)."""

    LOCK_AFTER = 3          # agreeing estimates in a row before the tempo locks
    CHANGE_AFTER = 5        # agreeing estimates of another tempo in a row before a locked tempo changes

    def __init__(self, sr):
        self.sr = sr
        self.tracker = TempoTracker(sr)
        self.period = None      # samples per beat
        self.anchor, self.fit_pts = None, {}      # position of beat number anchor_k
        self.anchor_k = 0
        self.locked = False
        self._recent = []       # recent tempo estimates while not locked
        self._octave = []       # estimates at half or double the locked tempo
        self.ignore_before = 0  # leave out the music before this position (the last song)
        self.user_octave = False  # ½× or 2× was pressed: keep that tempo for this song
        self._other = []        # disagreeing estimates while locked
        self.silent_since = None
        self.meter_choice = "Auto"   # "Auto" or "3/4" etc.
        self.meter = 4
        self.detected_meter = None
        self.downbeat_k = 0
        self.downbeat_manual = False
        self.kick = {}          # beat number -> kick strength
        self.fit_pts = {}       # beat number -> where that beat is, while following the drums
        self.fit_period = None  # the period the fit started from
        self.unsure = 0
        self._off = []
        self._half = []         # (beat, off-beat) strength of the kick and bass per block
        self._shift = None
        self._misses = 0

    # -- positions ---------------------------------------------------------------
    def beat_number(self, pos):
        return self.anchor_k + int(np.round((pos - self.anchor) / self.period))

    def beat_pos(self, k):
        if k in self.fit_pts:
            return self.fit_pts[k]
        return self.anchor + (k - self.anchor_k) * self.period

    def phase(self, pos):
        """How far into the current beat `pos` is (0..1), or None."""
        if self.anchor is None or not self.period:
            return None
        k = self.beat_number(pos)
        if self.beat_pos(k) > pos:
            k -= 1
        a, b = self.beat_pos(k), self.beat_pos(k + 1)
        return float(min(max((pos - a) / (b - a), 0.0), 1.0)) if b > a else None

    def reset(self):
        """Forget the song: a new tempo is found from scratch."""
        self.period = None
        self.anchor = None
        self.anchor_k = 0
        self.unsure = 0
        self._off = []
        self._half = []
        self._shift = None
        self.tracker = TempoTracker(self.sr)
        self.locked = False
        self._recent, self._other = [], []
        self._octave = []
        self.ignore_before = 0
        self.user_octave = False
        self.kick = {}
        self.fit_pts = {}
        self.fit_period = None
        self.downbeat_manual = False
        self.detected_meter = None

    # -- updates -------------------------------------------------------------------
    def update(self, drums, start, mode, manual_bpm, tap_anchor, bass=None, harmony=None):
        """drums: (n, 2) drum part starting at absolute position `start`.
        bass, harmony: mono bass part and the other pitched parts, for finding the bars."""
        sr = self.sr
        cut = self.ignore_before - start
        if cut > 0:  # a new song started after a silence: leave out what came before
            if cut >= len(drums) - 2 * sr:
                return
            cut = int(cut)
            drums = drums.copy(); drums[:cut] = 0
            bass = None if bass is None else np.concatenate([np.zeros(cut, bass.dtype), bass[cut:]])
            harmony = None if harmony is None else np.concatenate([np.zeros(cut, harmony.dtype), harmony[cut:]])
        mono = drums.mean(axis=1)
        rms = lambda x: 0.0 if x is None else float(np.sqrt(np.mean(x ** 2)))
        if max(rms(mono), rms(bass), rms(harmony)) < 0.003:
            return  # nothing playing: the grid just carries on (silence in the music ends the song)
        self.tracker.update(drums, start, bass, harmony)
        bpm = self.tracker.bpm if self.tracker.confidence > 0.08 else None

        if mode == "manual":
            period = 60 * sr / manual_bpm
            if self.period is None or abs(self.period - period) > 0.5:
                self.period = period
                self.anchor, self.fit_pts = None, {}
            self.locked = True
            if tap_anchor is not None:
                self.fit_pts = {}
                self._set_anchor(tap_anchor, exact=True)
            else:
                self._track_locked(fixed_period=True)
        else:
            if not self.locked:
                if bpm:
                    self._recent = (self._recent + [bpm])[-self.LOCK_AFTER:]
                    if (len(self._recent) == self.LOCK_AFTER
                            and max(self._recent) / min(self._recent) < 1.02):
                        self.period = 60 * sr / float(np.mean(self._recent))
                        self.anchor, self.fit_pts = None, {}
                        self.locked = True
                    elif self.period is None or abs(60 * sr / bpm - self.period) / self.period > 0.02:
                        self.period = 60 * sr / bpm  # a first guess until it locks
                        self.anchor, self.fit_pts = None, {}
                if self.period:
                    self._follow_phase(strength=0.5)
            else:
                locked_bpm = 60 * sr / self.fit_period if self.fit_period else 60 * sr / self.period
                if bpm and min(abs(bpm / locked_bpm - r) for r in (0.5, 1, 2)) > 0.04:
                    self._other = (self._other + [bpm])[-self.CHANGE_AFTER:]
                    if (len(self._other) == self.CHANGE_AFTER
                            and max(self._other) / min(self._other) < 1.03):
                        self.period = 60 * sr / float(np.mean(self._other))  # the song changed tempo
                        self.anchor, self.fit_pts = None, {}
                        self._other = []
                elif bpm and min(abs(bpm / locked_bpm - r) for r in (0.5, 2)) <= 0.04 and self.user_octave:
                    self._other = []
                elif bpm and min(abs(bpm / locked_bpm - r) for r in (0.5, 2)) <= 0.04:
                    # the band keeps saying half or double: locked in the wrong octave (often
                    # because the song before was twice as fast); move once nearly all of the last half minute says so
                    self._other = []
                    self._octave = (self._octave + [bpm])[-8:]
                    octs = [b for b in self._octave if b]
                    if len(octs) >= 7 and max(octs) / min(octs) < 1.04:
                        self.period = 60 * sr / float(np.median(octs))
                        self.fit_period = self.period
                        self.anchor, self.fit_pts = None, {}
                        self._octave = []
                else:
                    self._other = []
                    self._octave = (self._octave + [None])[-8:]
                    if bpm and self.fit_period and abs(60 * sr / bpm / self.period - 1) < 0.03:
                        # the whole band's tempo (drums, bass and the rest) steers it gently
                        self.period = float(np.clip(0.9 * self.period + 0.1 * 60 * sr / bpm,
                                                    0.94 * self.fit_period, 1.06 * self.fit_period))
                self._track_locked()
        # (finding the bar and accenting beat 1 was tried, but was not reliable enough)

    def scale(self, f):
        """½× or 2× while Auto tempo is locked: the same beat at half or double the tempo,
        kept for the rest of the song."""
        if not self.locked or self.anchor is None or not self.period:
            return False
        last = max(self.fit_pts) if self.fit_pts else self.anchor_k
        pos = self.beat_pos(last)
        self.period /= f
        self.fit_period = self.period
        self.anchor, self.anchor_k = pos, 0
        self.fit_pts = {0: pos}
        self._octave, self._other, self._half, self._shift = [], [], [], None
        self.user_octave = True
        return True

    def _set_anchor(self, pos, exact=False):
        if self.anchor is None:
            self.anchor, self.anchor_k = pos, 0
            return
        k = self.beat_number(pos)
        predicted = self.beat_pos(k)
        err = pos - predicted
        self.anchor = pos if exact else predicted + err
        self.anchor_k = k

    def _follow_phase(self, strength=0.2):
        """Nudge the beats towards where the drums hit; ignore odd blocks (fills, breaks)."""
        est = self.tracker.beat_anchor(self.period)
        if est is None:
            return
        if self.anchor is None:  # a new grid: beat numbers start over
            self.anchor, self.anchor_k = est, 0
            self.kick = {}
            self.downbeat_manual = False
            return
        k = self.beat_number(est)
        err = est - self.beat_pos(k)
        if abs(err) > 0.15 * self.period:
            return
        self.anchor = self.beat_pos(k) + strength * err
        self.anchor_k = k

    PHASE_GAIN = 0.2    # how much of a beat's timing error the click follows
    TEMPO_GAIN = 0.02    # how much of it goes into the tempo
    SEARCH = 0.18        # look for the hit within this part of a beat from where it's expected

    def _track_locked(self, fixed_period=False):
        """Follow the drums beat by beat, like a musician: each beat is placed where it
        was expected plus a fifth of how far off the drums were, and the tempo follows
        slowly. A drummer who pushes or drags is followed; one odd hit hardly moves it."""
        tr = self.tracker
        if tr.env is None:
            return
        env, s0, n = tr.env_drums, tr.env_start, len(tr.env)
        if env is None:  # a break in the drums: keep the beat going, at the tempo the others play
            if (not fixed_period and tr.bpm and tr.confidence > 0.08 and self.fit_period
                    and abs(60 * self.sr / tr.bpm / self.period - 1) < 0.05):
                self.period = float(np.clip(0.7 * self.period + 0.3 * 60 * self.sr / tr.bpm,
                                            0.94 * self.fit_period, 1.06 * self.fit_period))
            if self.anchor is not None and self.fit_pts:
                last = max(self.fit_pts)
                while self.fit_pts[last] + self.period < s0 + (n - 3) * HOP:
                    self.fit_pts[last + 1] = self.fit_pts[last] + self.period
                    last += 1
                self.anchor, self.anchor_k = self.fit_pts[last], last
            return
        if self.anchor is None or not self.fit_pts:
            est = tr.beat_anchor(self.period)
            if est is None:
                return
            if self.anchor is None:
                self.anchor, self.anchor_k = est, 0
            k = self.beat_number(est)
            self.fit_pts = {k: est}
            self.fit_period, self._misses = self.period, 0
        last = max(self.fit_pts)
        period = self.period
        w = self.SEARCH * period / HOP
        hits = misses = 0
        errs, signed = [], []
        first = last + 1
        while True:
            expect = self.fit_pts[last] + period
            f = (expect - s0) / HOP - ONSET_FRAME
            lo, hi = int(np.floor(f - w)), int(np.ceil(f + w)) + 1
            if hi > n - 3:
                break  # not enough of the drums yet: the next block will place it
            pos = expect
            if lo >= 1:
                seg = env[lo:hi]
                i = int(np.argmax(seg))
                v = float(seg[i])
                if v >= 0.12 and 0 < i < len(seg) - 1:
                    a_, b_, c_ = seg[i - 1], seg[i], seg[i + 1]
                    d = a_ - 2 * b_ + c_
                    delta = 0.5 * (a_ - c_) / d if d != 0 else 0.0
                    err = s0 + (lo + i + delta + ONSET_FRAME) * HOP - expect
                    errs.append(abs(err) / period)
                    signed.append(err / period)
                    if abs(err) < 0.1 * period:  # further off is a fill or an off-beat note, not the beat
                        pos = expect + self.PHASE_GAIN * err
                        if not fixed_period:
                            period = float(np.clip(period + self.TEMPO_GAIN * err,
                                                   0.94 * self.fit_period, 1.06 * self.fit_period))
                    hits += 1
                else:
                    misses += 1
            last += 1
            self.fit_pts[last] = pos
        if len(signed) >= 4:
            # the drums are all early or all late by the same amount (after a break, or a tempo
            # change the click didn't follow): move the beat there
            med = float(np.median(signed))
            agree = np.mean(np.abs(np.array(signed) - med) < 0.05)
            shifted = abs(med) > 0.07 and agree >= 0.6
            if shifted and self._shift is not None and abs(self._shift - med) < 0.05:
                for k in range(first, last + 1):
                    self.fit_pts[k] += med * period
                shifted = False
            self._shift = med if shifted else None
        # the beat is where the strongest hits are (kick, snare); if the hits half a beat
        # later are clearly stronger, the click has slipped onto the off-beat (hi-hats)
        # the beat is where the kick drum and bass are; if they are clearly half a beat later
        # over the last half minute or so, the click has slipped onto the off-beat
        ks = range(first, last + 1)
        low = tr.env_low
        if len(ks) >= 4 and low is not None:
            def strength(shift):
                fr = [int(round((self.fit_pts[k] + shift - s0) / HOP - ONSET_FRAME)) for k in ks]
                return sum(float(low[max(f - 1, 0):f + 2].max() ** 2) for f in fr if 1 <= f < len(low) - 2)
            self._half = (self._half + [(strength(0), strength(period / 2))])[-8:]
            on, offb = sum(a for a, _ in self._half), sum(b for _, b in self._half)
            if len(self._half) >= 6 and offb > 2.0 * on + 1e-6:
                for k in ks:
                    self.fit_pts[k] += period / 2
                self._half = []
        for k in [k for k in self.fit_pts if k < last - 256]:
            del self.fit_pts[k]
        self.anchor, self.anchor_k, self.period = self.fit_pts[last], last, period
        if hits + misses >= 3:
            off = len(errs) >= 4 and float(np.median(errs)) > 0.1
            self._off = self._off + [off] if off else []
            if len(self._off) == 2:  # lost the beat: find it again in the drums, same tempo
                est = tr.beat_anchor(self.period)
                if est is not None:
                    k = self.beat_number(est)
                    self.fit_pts = {k: est}
                    self.anchor, self.anchor_k = est, k
            elif len(self._off) >= 4:  # still lost: another song, start over
                self.reset()

    # -- the bar -------------------------------------------------------------------
    def _learn_bar(self, mono, start, bass=None, harmony=None):
        """Measure, at each beat, the cues that mark beat 1: chord change, bass note, kick."""
        kick_env = low_onset_envelope(mono)
        bass_env = low_onset_envelope(bass) if bass is not None else None
        chroma, cframes = chroma_frames(harmony) if harmony is not None else (None, None)
        k0 = self.beat_number(start) + 1
        k1 = self.beat_number(start + len(mono)) - 2
        for k in range(k0, k1 + 1):
            b = self.beat_pos(k) - start
            f = int(b / HOP) + 1
            if not (1 <= f < len(kick_env) - 2):
                continue
            kick = float(kick_env[f - 1:f + 3].max())
            bass_hit = float(bass_env[f - 1:f + 3].max()) if bass_env is not None and f + 3 <= len(bass_env) else 0.0
            change = 0.0
            if chroma is not None:
                before = _chroma_mean(chroma, cframes, b - self.period, b)
                after = _chroma_mean(chroma, cframes, b, b + self.period)
                if before is not None and after is not None:
                    change = 1.0 - float(before @ after / (np.linalg.norm(before) * np.linalg.norm(after) + 1e-9))
            self.kick[k] = (kick, bass_hit, change)
        if len(self.kick) > 96:
            for k in sorted(self.kick)[:-96]:
                del self.kick[k]
        self._decide_meter()

    def _decide_meter(self):
        ks = np.array(sorted(self.kick))
        if len(ks) < 12:
            return
        feats = np.array([self.kick[k] for k in ks], dtype=float)  # kick, bass, chord change
        # each cue relative to its own average, then weighted: chord changes say most about bars
        norm = feats / (feats.mean(axis=0) + 1e-9)
        score = norm @ np.array([0.4, 0.7, 1.0])
        best = {}
        for m in (3, 4):
            means = np.array([score[ks % m == p].mean() if np.any(ks % m == p) else 0 for p in range(m)])
            contrast = (means.max() - means.mean()) / (means.mean() + 1e-9)
            best[m] = (contrast, int(np.argmax(means)), means)
        m = 3 if best[3][0] > best[4][0] * 1.3 else 4
        self.detected_meter = m
        if self.meter_choice == "Auto":
            self.meter = m
        if not self.downbeat_manual:
            mm = self.meter if self.meter in best else m
            if mm in best:
                means = best[mm][2]
                cur = self.downbeat_k % mm
                new = best[mm][1]
                # change the bar start only when another beat is clearly more "beat 1"
                if new != cur and means[new] > means[cur] * 1.15:
                    self.downbeat_k = new
            else:  # 2, 5, 6, 7 beats: use the strongest cue with that period
                means = np.array([score[ks % mm == p].mean() if np.any(ks % mm == p) else 0
                                  for p in range(mm)])
                self.downbeat_k = int(np.argmax(means))

    def set_meter(self, choice):
        self.meter_choice = choice
        if choice != "Auto":
            self.meter = int(choice.split("/")[0])
        elif self.detected_meter:
            self.meter = self.detected_meter

    def set_downbeat(self, pos):
        """The beat nearest to `pos` is beat 1."""
        if self.anchor is None:
            return
        self.downbeat_k = self.beat_number(pos)
        self.downbeat_manual = True

    # -- sound ---------------------------------------------------------------------
    def render(self, start, length, tick, accent):
        out = np.zeros(length, np.float32)
        if self.anchor is None or not self.period:
            return out
        k = self.beat_number(start - len(accent))
        while True:
            b = self.beat_pos(k)
            if b >= start + length:
                break
            t = tick
            i = int(round(b - start))
            a0, a1 = max(i, 0), min(i + len(t), length)
            if a1 > a0:
                out[a0:a1] += t[a0 - i:a1 - i]
            k += 1
        return out

    @property
    def bpm(self):
        return 60 * self.sr / self.period if self.period else None

    def beat_in_bar(self, pos):
        if self.anchor is None:
            return None
        return (self.beat_number(pos) - self.downbeat_k) % self.meter + 1


def chroma_frames(x, sr=44100):
    """Pitch-class profile (12 values) per frame of a mono signal, and the frames' centre positions."""
    n_fft, hop = 4096, 2048
    if x is None or len(x) < n_fft * 2:
        return None, None
    n = 1 + (len(x) - n_fft) // hop
    idx = np.arange(n_fft)[None, :] + hop * np.arange(n)[:, None]
    mag = np.abs(np.fft.rfft(x[idx] * np.hanning(n_fft)[None, :], axis=1))
    freqs = np.fft.rfftfreq(n_fft, 1 / sr)
    use = (freqs > 60) & (freqs < 2000)
    pc = (np.round(12 * np.log2(freqs[use] / 440.0)) % 12).astype(int)
    chroma = np.zeros((n, 12))
    for c in range(12):
        chroma[:, c] = mag[:, use][:, pc == c].sum(axis=1)
    centres = hop * np.arange(n) + n_fft / 2
    return chroma, centres


def _chroma_mean(chroma, centres, a, b):
    sel = (centres >= a) & (centres < b)
    if not np.any(sel):
        return None
    v = chroma[sel].mean(axis=0)
    return v if v.sum() > 0 else None


def make_accent(sr):
    t = np.arange(int(0.035 * sr)) / sr
    return (0.9 * np.sin(2 * np.pi * 2400 * t) * np.exp(-t * 110)).astype(np.float32)
