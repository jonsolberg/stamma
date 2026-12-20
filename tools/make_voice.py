"""Make the voice clips for Stämma's counting voice with Piper (run in GitHub Actions: voice.yml).

    pip install piper-tts soundfile librosa
    python tools/make_voice.py

Downloads four Piper voices (English and Swedish, female and male), says every phrase in
voice.phrases() and saves them as small Ogg Vorbis files in assets/voice/<lang>_<gender>/."""

import os
import sys
import urllib.request
import wave

import numpy as np
import soundfile as sf

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import voice  # noqa: E402

HF = "https://huggingface.co/rhasspy/piper-voices/resolve/main"
VOICES = {  # first one that exists wins
    "en_female": ["en/en_US/amy/medium/en_US-amy-medium", "en/en_US/lessac/medium/en_US-lessac-medium"],
    "en_male": ["en/en_US/ryan/medium/en_US-ryan-medium", "en/en_GB/alan/medium/en_GB-alan-medium"],
    "sv_female": ["sv/sv_SE/lisa/medium/sv_SE-lisa-medium", "sv/sv_SE/alma/medium/sv_SE-alma-medium"],
    "sv_male": ["sv/sv_SE/nst/medium/sv_SE-nst-medium"],
}
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "voice")
TMP = os.path.join(os.environ.get("RUNNER_TEMP", "/tmp"), "piper")


def fetch(path):
    os.makedirs(TMP, exist_ok=True)
    local = os.path.join(TMP, os.path.basename(path))
    for ext in (".onnx", ".onnx.json"):
        if not os.path.exists(local + ext):
            urllib.request.urlretrieve(f"{HF}/{path}{ext}?download=true", local + ext)
    return local + ".onnx"


def pitch(x, sr):
    import librosa
    f0, _, _ = librosa.pyin(x, fmin=70, fmax=400, sr=sr)
    f0 = f0[~np.isnan(f0)]
    return float(np.median(f0)) if len(f0) else 0.0


def trim(x, sr):
    """Silence off both ends, a short fade at the end."""
    a = np.abs(x)
    on = np.where(a > 0.02 * a.max())[0]
    if len(on):
        x = x[max(0, on[0] - int(0.01 * sr)):on[-1] + int(0.04 * sr)]
    f = min(len(x), int(0.02 * sr))
    if f:
        x[-f:] *= np.linspace(1, 0, f)
    return (x / max(1e-6, np.abs(x).max()) * 0.9).astype(np.float32)


def main():
    for name, choices in VOICES.items():
        lang, gender = name.split("_")
        model = None
        for c in choices:
            try:
                model = fetch(c)
                break
            except Exception as ex:
                print("no", c, ex)
        if model is None:
            raise SystemExit(f"no voice for {name}")
        folder = os.path.join(OUT, name)
        os.makedirs(folder, exist_ok=True)
        items = voice.phrases(lang)
        from piper import PiperVoice
        pv = PiperVoice.load(model)
        made = []
        for i, text in items.items():
            path = os.path.join(TMP, name + "_" + i + ".wav")
            with wave.open(path, "wb") as w:
                try:  # piper-tts 1.3 and later
                    from piper import SynthesisConfig
                    pv.synthesize_wav(text + ".", w, syn_config=SynthesisConfig(length_scale=0.85))
                except ImportError:  # older
                    pv.synthesize(text + ".", w, length_scale=0.85)
            made.append(path)
        ids = list(items)
        heights = []
        for i, path in zip(ids, made):
            x, sr = sf.read(path, dtype="float32")
            if x.ndim > 1:
                x = x.mean(axis=1)
            x = trim(x, sr)
            if i.startswith("n_"):
                heights.append(pitch(x, sr))
            sf.write(os.path.join(folder, i + ".ogg"), x, sr, format="OGG", subtype="VORBIS")
        print(name, os.path.basename(model), len(ids), "clips, median pitch", round(np.median(heights)), "Hz")


if __name__ == "__main__":
    main()
