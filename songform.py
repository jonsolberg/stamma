"""The parts of a song (intro, verse, chorus, bridge …) found from its sound with SongFormer
(ASLP-lab, CC BY 4.0), which listens through the MuQ (Tencent, CC BY-NC 4.0) and MusicFM models.

Only in the build for NVIDIA graphics cards: the model is about 2.7 GB, is downloaded from
Hugging Face the first time it is needed (to the settings folder, not into the app) and takes a
few seconds per song on a graphics card. The result is kept next to the song as form.json and is
used for the chord sheet and the export, unless the lyrics name the parts or the parts were
corrected by hand in the export."""
import importlib.util
import json
import os
import threading

FORM_FILE = "form.json"
REPO = "ASLP-lab/SongFormer"
SR = 24000  # what the model listens at
KIND = {"intro": "Intro", "verse": "Verse", "pre-chorus": "Pre-chorus", "prechorus": "Pre-chorus",
        "chorus": "Chorus", "bridge": "Bridge", "inst": "Instrumental", "solo": "Instrumental",
        "outro": "Outro"}
NUMBERED = ("Verse", "Chorus")  # as the rest of Stämma numbers them
_lock = threading.Lock()  # one song at a time: the model takes most of the graphics card


def model_dir():
    base = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "Stamma")
    return os.path.join(base, "songformer")


def available():
    """True in the graphics-card build, with an NVIDIA card to run it on."""
    if any(importlib.util.find_spec(m) is None for m in ("transformers", "muq", "huggingface_hub")):
        return False
    try:
        import torch
        return torch.cuda.is_available()
    except Exception:
        return False


def downloaded():
    return os.path.isfile(os.path.join(model_dir(), "model.safetensors"))


# -- saved with the song ------------------------------------------------------------------------

def load(folder):
    """[(start s, kind, number)] found for the song before, or None. Made again from the model's
    pieces with the song's chords (chords.json) when they're there – see to_parts."""
    try:
        with open(os.path.join(folder, FORM_FILE), encoding="utf-8") as f:
            d = json.load(f)
        if d.get("version") != 1:
            return None
        segs = [(float(a), float(b), str(lab)) for a, b, lab in d.get("segments", [])]
        if segs:
            try:
                import harmony
                saved = harmony.load(folder)
            except Exception:
                saved = None
            parts = to_parts(segs, saved["chords"] if saved else None)
            if parts:
                return parts
        return [(float(t), str(k), int(n)) for t, k, n in d["parts"]]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def _chord_share(chords, a, b):
    """How long each chord is heard from a to b, as a share (the chord as found, without its
    bass note: F#7 and F# are different chords, C#/3 and C# the same)."""
    dur = {}
    for s, e, lab in chords:
        lo, hi = max(a, s), min(b, e)
        if hi - lo < 0.2 or not lab or lab in ("N", "X"):
            continue
        name = str(lab).split("/")[0]
        dur[name] = dur.get(name, 0.0) + hi - lo
    total = sum(dur.values())
    return {k: v / total for k, v in dur.items()} if total else {}


def same_chords(chords, a1, b1, a2, b2):
    """Whether two stretches of the song are played over (much the same of) the same chords."""
    d1, d2 = _chord_share(chords, a1, b1), _chord_share(chords, a2, b2)
    if not d1 or not d2:
        return True  # nothing to tell them apart by
    return sum(min(d1.get(k, 0), d2.get(k, 0)) for k in set(d1) | set(d2)) >= 0.3


def save(folder, parts, raw):
    path = os.path.join(folder, FORM_FILE)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump({"version": 1, "model": "SongFormer (ASLP-lab)",
                   "parts": [[round(t, 3), k, n] for t, k, n in parts],
                   "segments": [[round(a, 3), round(b, 3), lab] for a, b, lab in raw]}, f, ensure_ascii=False)
    os.replace(path + ".tmp", path)


def to_parts(segments, chords=None):
    """The model's segments as the song's parts: [(start s, kind, number)]. Silence goes, and two
    pieces of the same kind in a row are one part (a long verse, a double chorus) – unless the
    song's chords tell otherwise: a piece over other chords than the one before is a part of its
    own, a bridge (the model may call a bridge after a chorus "chorus" too). Verses and choruses
    are numbered."""
    pieces, run = [], None  # (start, kind as used); run: the first piece of a run of one kind
    for a, b, lab in segments:
        kind = KIND.get(str(lab).lower())
        if kind is None:  # silence (or a label we don't know): the part before goes on
            continue
        if run is None or run[2] != kind:
            run = (a, b, kind)
            pieces.append((float(a), kind))
        elif chords and kind not in ("Intro", "Outro") and not same_chords(chords, run[0], run[1], a, b):
            pieces.append((float(a), "Bridge"))  # in a run of one kind, but over other chords
        else:
            pieces.append((float(a), kind))
    out, count = [], {}
    for t, kind in pieces:
        if out and out[-1][1] == kind:
            continue
        num = 0
        if kind in NUMBERED:
            count[kind] = num = count.get(kind, 0) + 1
        out.append((t, kind, num))
    if out and out[0][0] < 1.0:
        out[0] = (0.0,) + out[0][1:]
    return out


# -- finding them -----------------------------------------------------------------------------

def _patch_attention():
    """The encoders' attention, done the memory-saving way (the same sums): a whole song in one
    go would otherwise need gigabytes for the attention table alone."""
    import torch.nn.functional as F
    from transformers.models.wav2vec2_conformer import modeling_wav2vec2_conformer as W
    if getattr(W.Wav2Vec2ConformerSelfAttention, "_stamma", False):
        return
    orig = W.Wav2Vec2ConformerSelfAttention.forward

    def forward(self, hidden_states, attention_mask=None, relative_position_embeddings=None, output_attentions=False):
        if self.position_embeddings_type == "relative" or output_attentions:
            return orig(self, hidden_states, attention_mask, relative_position_embeddings, output_attentions)
        b = hidden_states.shape[0]
        qk = hidden_states
        if self.position_embeddings_type == "rotary":
            qk = self._apply_rotary_embedding(qk, relative_position_embeddings)
        q = self.linear_q(qk).view(b, -1, self.num_heads, self.head_size).transpose(1, 2)
        k = self.linear_k(qk).view(b, -1, self.num_heads, self.head_size).transpose(1, 2)
        v = self.linear_v(hidden_states).view(b, -1, self.num_heads, self.head_size).transpose(1, 2)
        h = F.scaled_dot_product_attention(q, k, v, attn_mask=attention_mask)
        h = h.transpose(1, 2).reshape(b, -1, self.num_heads * self.head_size)
        return self.linear_out(h), None

    W.Wav2Vec2ConformerSelfAttention.forward = forward
    W.Wav2Vec2ConformerSelfAttention._stamma = True


def _light_imports():
    """The model code imports more than it needs to find a song's parts: all of muq (whose text
    model pulls in torchvision) and msaf (for scoring during training). Only MuQ's audio model is
    loaded, and msaf gets a stand-in, so neither has to be in the app."""
    import sys
    import types
    if "muq" not in sys.modules:
        spec = importlib.util.find_spec("muq")
        pkg = types.ModuleType("muq")
        pkg.__spec__, pkg.__file__ = spec, spec.origin
        pkg.__path__ = list(spec.submodule_search_locations)
        sys.modules["muq"] = pkg
        from muq.muq import MuQ, MuQConfig
        pkg.MuQ, pkg.MuQConfig = MuQ, MuQConfig
    if "msaf" not in sys.modules and importlib.util.find_spec("msaf") is None:
        msaf, ev = types.ModuleType("msaf"), types.ModuleType("msaf.eval")

        def compute_results(*_a, **_k):
            raise RuntimeError("msaf is only used to score training runs")
        ev.compute_results, msaf.eval = compute_results, ev
        sys.modules["msaf"], sys.modules["msaf.eval"] = msaf, ev


def download(progress=None):
    if downloaded():
        return model_dir()
    if progress:
        progress("Downloading the model for the song's parts (2.7 GB, only once) …")
    os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")  # no console to draw them in
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")  # a plain download: the Xet helper isn't in the app
    from huggingface_hub import snapshot_download
    return snapshot_download(REPO, local_dir=model_dir(),
                             ignore_patterns=["SongFormer.pt", "SongFormer.safetensors", "*.png", "*.md"])


def _load(device):
    import sys
    import torch
    from transformers import AutoModel
    d = download()
    os.environ["SONGFORMER_LOCAL_DIR"] = d
    if d not in sys.path:
        sys.path.append(d)
    _light_imports()
    _patch_attention()
    m = AutoModel.from_pretrained(d, trust_remote_code=True, low_cpu_mem_usage=True)
    return m.to(device).eval()


def mix(tracks, sr):
    """The song as one mono track at the model's rate, from its saved parts (int16 or float)."""
    import numpy as np
    from scipy.signal import resample_poly
    total = None
    for x in tracks.values():
        y = x.astype(np.float32)
        if x.dtype == np.int16:
            y /= 32768.0
        y = y.mean(axis=1) if y.ndim == 2 else y
        total = y if total is None else total[:len(y)] + y[:len(total)]
    if total is None:
        return None
    g = np.gcd(int(sr), SR)
    return resample_poly(total, SR // g, int(sr) // g).astype(np.float32)


def analyse(tracks, sr, progress=None, log=None):
    """[(start s, end s, label)] for the song, on the graphics card (or, if it hasn't the room,
    the processor – much slower)."""
    import torch
    audio = mix(tracks, sr)
    if audio is None or len(audio) < SR * 10:
        return []
    with _lock:
        download(progress)
        if progress:
            progress("Finding the song's parts with AI …")
        for device in ("cuda", "cpu"):
            model = None
            try:
                model = _load(device)
                with torch.no_grad():
                    segs = model(audio)
                return [(float(s["start"]), float(s["end"]), str(s["label"])) for s in segs]
            except torch.cuda.OutOfMemoryError:
                if log:
                    log("SongFormer: not enough graphics memory, trying the processor")
            finally:
                del model
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
    return []


def find(folder, tracks, sr, progress=None, log=None):
    """The song's parts, found now and saved in its folder (or those found before)."""
    have = load(folder) if folder else None
    if have:
        return have
    raw = analyse(tracks, sr, progress, log)
    parts = to_parts(raw)
    if folder and parts:
        save(folder, parts, raw)
    return parts
