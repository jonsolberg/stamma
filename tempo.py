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


class TempoTracker:
    def __init__(self, sr):
        self.sr = sr
        self.fps = sr / HOP
        self.acf = None
        self.bpm = None          # detected tempo
        self.confidence = 0.0
        self.env = None          # the latest envelope and where it starts
        self.env_start = 0

    def update(self, drums, start):
        """drums: (n, 2) drum part, starting at absolute sample position `start`."""
        mono = drums.mean(axis=1)
        if float(np.abs(mono).max()) < 1e-3:
            self.env = None
            return
        env = onset_envelope(mono)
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
        env = self.env ** 2  # the strongest hits (kick, snare) decide where the beat is
        n = len(env)
        best, best_off = -1.0, 0.0
        steps = max(int(p * 2), 1)
        for s in range(steps):
            off = s * p / steps
            pos = np.arange(off, n - 1, p).astype(int)
            score = env[pos].sum() / max(len(pos), 1)
            if score > best:
                best, best_off = score, off
        return self.env_start + (best_off - 1) * HOP  # an attack peaks about one frame after it starts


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
