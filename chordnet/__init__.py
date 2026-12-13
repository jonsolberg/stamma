"""
Chord recognition with the large-vocabulary ChordNet model (Jiang, Chen, Li & Xia,
ISMIR 2019), as packaged in lv-chordia 1.1.0 (MIT License, Copyright (c) 2023
Music X Lab, see LICENSE-lv-chordia). Only what is needed to recognise chords in
audio already in memory is kept here: the network, its CQT input and the HMM
that turns its frame-by-frame guesses into chords.

Stämma - Copyright (C) 2026 Jon Solberg. GPL v3 or later, see LICENSE.
"""

import os
import sys

import numpy as np

from .complex_chord import Chord, ChordTypeLimit, NUM_TO_ABS_SCALE, shift_complex_chord_array

SR = 22050
HOP = 512
SPEC_DIM = 252
SHIFT = 6 * 3          # the network reads CQT bins [SHIFT, SHIFT + SPEC_DIM)
FRAME = HOP / SR       # seconds per frame
CHORD_LIMIT = ChordTypeLimit(triad_limit=6, seventh_limit=3, ninth_limit=3,
                             eleventh_limit=2, thirteenth_limit=2)
HERE = os.path.dirname(os.path.abspath(__file__))


def weights_dir():
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return os.path.join(base, "model", "chords")
    return os.path.join(os.path.dirname(HERE), "model", "chords")


def available():
    d = weights_dir()
    return os.path.isdir(d) and any(f.endswith(".safetensors") for f in os.listdir(d))


def _net_class():
    import torch
    import torch.nn as nn
    import torch.nn.functional as F

    class CNNFeatureExtractor(nn.Module):
        def __init__(self):
            super().__init__()
            c1, c2, c3, c4 = 16, 32, 64, 80
            for name, cin, cout, pad in [("1a", 1, c1, 1), ("1b", c1, c1, 1), ("1c", c1, c1, 1),
                                         ("2a", c1, c2, 1), ("2b", c2, c2, 1), ("2c", c2, c2, 1),
                                         ("3a", c2, c3, 1), ("3b", c3, c3, 1),
                                         ("4a", c3, c4, 0), ("4b", c4, c4, 0)]:
                setattr(self, "conv" + name, nn.Conv2d(cin, cout, (3, 3), padding=(1, pad)))
                setattr(self, "norm" + name, nn.InstanceNorm2d(cout))
            self.output_size = 3 * c4

        def _c(self, x, name):
            return F.selu(getattr(self, "norm" + name)(getattr(self, "conv" + name)(x)))

        def forward(self, x):
            b, n = x.shape[0], x.shape[1]
            x = x.view((b, 1, n, SPEC_DIM))
            for k in ("1a", "1b", "1c"):
                x = self._c(x, k)
            x = F.max_pool2d(x, (1, 3))
            for k in ("2a", "2b", "2c"):
                x = self._c(x, k)
            x = F.max_pool2d(x, (1, 3))
            for k in ("3a", "3b"):
                x = self._c(x, k)
            x = F.max_pool2d(x, (1, 4))
            for k in ("4a", "4b"):
                x = self._c(x, k)
            return x.transpose(1, 2).contiguous().view((b, n, self.output_size))

    class ChordNet(nn.Module):
        def __init__(self):
            super().__init__()
            lim = CHORD_LIMIT
            self.audio_feature_block = CNNFeatureExtractor()
            self.condition_linear = nn.Linear(self.audio_feature_block.output_size + 12 + lim.triad_limit + 12, 128)
            self.hidden = 192
            self.lstm1 = nn.LSTM(input_size=self.audio_feature_block.output_size, hidden_size=self.hidden // 2,
                                 num_layers=1, bidirectional=True, batch_first=True)
            self.out1 = lim.triad_limit * 12 + 2 + 12
            self.out2 = (lim.seventh_limit + lim.ninth_limit + lim.eleventh_limit
                         + lim.thirteenth_limit + 4)
            self.final_fc1 = nn.Linear(self.hidden, self.out1 + self.out2)

        def forward(self, x):
            b, n = x.shape[0], x.shape[1]
            x = self.lstm1(self.audio_feature_block(x))[0]
            x = self.final_fc1(x).reshape((b * n, self.out1 + self.out2))
            lim = CHORD_LIMIT
            cuts = [lim.bass_slice_begin, lim.bass_slice_begin + 13]
            for k in (lim.seventh_limit, lim.ninth_limit, lim.eleventh_limit, lim.thirteenth_limit):
                cuts.append(cuts[-1] + k + 1)
            parts, a = [], 0
            for c in cuts:
                parts.append(F.softmax(x[:, a:c], dim=1).numpy())
                a = c
            return parts  # triad, bass, 7th, 9th, 11th, 13th

    return ChordNet


class ChordRecogniser:
    """Load once, then call recognise() for each song (any thread)."""

    def __init__(self):
        import torch
        from safetensors.torch import load_file
        torch.set_grad_enabled(False)
        Net = _net_class()
        d = weights_dir()
        self.nets = []
        for f in sorted(os.listdir(d)):
            if f.endswith(".safetensors"):
                net = Net()
                net.load_state_dict(load_file(os.path.join(d, f)))
                net.eval()
                self.nets.append(net)
        if not self.nets:
            raise FileNotFoundError("No chord model in " + d)
        self.decoder = HMMDecoder(os.path.join(HERE, "submission_chord_list.txt"))

    @staticmethod
    def cqt(mono, sr):
        """mono: float32 audio at `sr` -> CQT frames (n, 288) as the network expects."""
        import tempfile
        os.environ.setdefault("NUMBA_CACHE_DIR", os.path.join(tempfile.gettempdir(), "stamma-numba"))
        import librosa
        if sr != SR:
            mono = librosa.resample(np.asarray(mono, np.float32), orig_sr=sr, target_sr=SR)
        spec = librosa.hybrid_cqt(mono, sr=SR, bins_per_octave=36, fmin=librosa.note_to_hz("F#0"),
                                  n_bins=288, tuning=None, hop_length=HOP).T
        return np.abs(spec).astype(np.float32)

    def probabilities(self, mono, sr, progress=lambda f: None):
        import torch
        spec = self.cqt(mono, sr)
        x = torch.from_numpy(np.ascontiguousarray(spec[:, SHIFT:SHIFT + SPEC_DIM]))[None]
        out = None
        for k, net in enumerate(self.nets):
            with torch.inference_mode():
                p = net(x)
            out = p if out is None else [a + b for a, b in zip(out, p)]
            progress((k + 1) / len(self.nets))
        return [a / len(self.nets) for a in out]

    def recognise(self, mono, sr, progress=lambda f: None):
        """Chords in a mono signal: [(start s, end s, label)], labels like 'A:min7' or 'C:maj/3'."""
        if len(mono) < sr:
            return []
        probs = self.probabilities(mono, sr, progress)
        tags = self.decoder.decode(probs)
        out, a = [], 0
        for i in range(len(tags)):
            if i + 1 == len(tags) or tags[i + 1] != tags[i]:
                out.append((a * FRAME, (i + 1) * FRAME, tags[i]))
                a = i + 1
        return out


class HMMDecoder:
    """Viterbi decoding of the network's guesses into a chord sequence (from lv-chordia's
    XHMMDecoder, without beat information)."""

    def __init__(self, template_file, change_penalty=30.0):
        self.change_penalty = change_penalty
        pool = {}
        with open(template_file, encoding="utf-8") as f:
            for name in f:
                name = name.strip()
                if ":" not in name:
                    continue
                kind = name.split(":")[1]
                arr = Chord(name).to_numpy()
                if -2 in arr:
                    continue
                for shift in range(12):
                    a = tuple(shift_complex_chord_array(arr, shift))
                    pool.setdefault(a, "%s:%s" % (NUM_TO_ABS_SCALE[shift], kind))
        self.known = [((0, -1, -1, -1, -1, -1), "N")] + list(pool.items())

    def _obs(self, probs):
        names, arrays = [], []
        for arr, name in self.known:
            if all(probs[i] is None or arr[i] < probs[i].shape[-1] for i in range(6)):
                names.append(name)
                arrays.append(list(arr))
        arrays = np.array(arrays, dtype=int)
        arrays[:, 1] += 1  # bass
        eps = 1e-12
        lp = np.log(probs[0][:, arrays[:, 0]] + eps)
        has_bass = arrays[:, 1] >= 0
        lp[:, has_bass] += np.log(probs[1][:, arrays[has_bass, 1]] + eps)
        for i in range(4):
            sel = arrays[:, i + 2] >= 0
            lp[:, sel] += np.log(probs[i + 2][:, arrays[sel, i + 2]] + eps)
        return names, lp

    def decode(self, probs):
        names, lp = self._obs(probs)
        n, m = lp.shape
        dp = lp[0].copy()
        dp[1:] -= np.inf
        pre = np.zeros((n, m), dtype=np.int32)
        idx = np.arange(m)
        for t in range(1, n):
            best = int(np.argmax(dp))
            change = dp[best] - self.change_penalty
            stay = dp >= change
            pre[t] = np.where(stay, idx, best)
            dp = np.maximum(dp, change) + lp[t]
        ids = np.empty(n, dtype=np.int32)
        ids[-1] = int(np.argmax(dp))
        for t in range(n - 1, 0, -1):
            ids[t - 1] = pre[t, ids[t]]
        return [names[i] for i in ids]
