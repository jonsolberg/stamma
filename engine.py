"""
Stämma – audio engine: capture, AI separation and playback.

Audio played to a virtual audio cable (e.g. Spotify or YouTube routed to
"CABLE Input") is captured, split in near real time into vocals, bass,
keys, guitar, drums and other with the Demucs htdemucs_6s model, and the
parts you choose are played on your speakers or headphones.

Copyright (C) 2026 Jon Solberg

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""

import collections
import os
import shutil
import queue
import wave
import sys
import threading
import time
import traceback

import numpy as np

import harmony
import voice as voicemod

APP_NAME = "Stämma"
APP_VERSION = "1.21.0"
SR = 44100                 # Demucs sample rate
MODEL_NAME = "htdemucs_6s"  # 6 stems: drums, bass, other, vocals, guitar, piano
RIGHT_CTX = 1.0            # seconds of look-ahead given to the model
FADE = 0.05                # seconds of crossfade between blocks
PREFILL = 0.25             # seconds buffered before playback starts
BLOCK = 1024               # audio callback block size

# (model source name, label shown in the app, keyboard key)
STEMS = [
    ("vocals", "Vocals", "1"),
    ("bass", "Bass", "2"),
    ("piano", "Keys", "3"),
    ("guitar", "Guitar", "4"),
    ("drums", "Drums", "5"),
    ("other", "Other", "6"),
]

# The guitar can also be split by where it sits in the stereo mix. Bands with two
# guitarists often have the rhythm guitar double-tracked and panned hard left/right
# and the lead in the centre.
GUITAR_SPLIT = [("guitar_l", "Guitar L"), ("guitar_c", "Guitar C"), ("guitar_r", "Guitar R")]
# The vocals the same way: the lead vocal is nearly always in the centre, backing vocals on the sides.
VOCAL_SPLIT = [("vocals_lead", "Lead vocal"), ("vocals_back", "Backing vocals")]
# Track order in the engine: the stems, the guitar split, the vocal split, then the original mix
TRACKS = ([name for name, _, _ in STEMS] + [name for name, _ in GUITAR_SPLIT]
          + [name for name, _ in VOCAL_SPLIT] + ["voice", "click", "original"])
E_ORIGINAL = len(TRACKS) - 1
E_VOICE = TRACKS.index("voice")  # the voice saying the chords (voice.py)
SPLIT_N_FFT, SPLIT_HOP, SPLIT_SHARPNESS = 4096, 1024, 3.0


def split_vocals(v):
    """Split a stereo vocal stem (n, 2) into lead (centre) and backing (sides) parts (n, 2, 2)."""
    lcr = split_guitar(v)
    out = np.empty((len(v), 2, 2), np.float32)
    out[:, 0] = lcr[:, 1]
    out[:, 1] = lcr[:, 0] + lcr[:, 2]
    return out


def split_guitar(g):
    """Split a stereo stem (n, 2) into left, centre and right parts (n, 3, 2).

    Centre = what is equal and in phase in both channels (a guitar panned to the middle).
    Left/right = the rest, kept in its own channel (hard-panned or double-tracked guitars).
    The three parts add up exactly to the input."""
    import torch
    n = len(g)
    x = torch.from_numpy(np.ascontiguousarray(g.T, dtype=np.float32))
    win = torch.hann_window(SPLIT_N_FFT)
    X = torch.stft(x, SPLIT_N_FFT, SPLIT_HOP, window=win, return_complex=True)
    Lc, Rc = X[0], X[1]
    aL, aR = Lc.abs(), Rc.abs()
    similar = 2 * aL * aR / (aL * aL + aR * aR + 1e-12)               # 1 = same level
    in_phase = torch.clamp((Lc * Rc.conj()).real / (aL * aR + 1e-12), min=0)  # 1 = same phase
    centre = (similar * in_phase) ** SPLIT_SHARPNESS
    side = 1 - centre

    def back(Y):
        return torch.istft(Y, SPLIT_N_FFT, SPLIT_HOP, window=win, length=n).numpy()

    out = np.zeros((n, 3, 2), np.float32)
    out[:, 0, 0] = back(Lc * side)
    out[:, 1] = back(X * centre).T
    out[:, 2, 1] = back(Rc * side)
    return out


SOUND_THRESHOLD = 1e-4  # below this a block counts as silence
SILENCE_GAP = 0.5        # seconds of silence that separate two stretches of music
LOUD_THRESHOLD = 1e-3    # about -60 dB: quieter than this between songs

# Quality: how many times the model runs on slightly shifted copies of each block.
# The results are averaged, which reduces bleed between the parts a little.
QUALITY_PRESETS = {"Standard": 0, "High": 2}
MAX_SHIFT = 0.5  # seconds; Demucs shifts each copy by up to this much

# label -> seconds of new audio processed per model run (the hop)
LATENCY_PRESETS = {
    "Low (about 3 s)": 1.5,
    "Normal (about 5 s)": 3.0,
    "Safe (about 8 s)": 6.0,
    "Long (about 15 s)": 6.0,
}
# extra seconds of waiting on top of the separation, so the chords are known longer ahead
EXTRA_DELAY = {"Long (about 15 s)": 7.0}

if sys.platform == "win32":
    SETTINGS_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "Stamma")
else:  # Linux: ~/.config/stamma
    SETTINGS_DIR = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "stamma")
SETTINGS_FILE = os.path.join(SETTINGS_DIR, "settings.json")
LOG_FILE = os.path.join(SETTINGS_DIR, "stamma.log")


def resource_path(*parts):
    """Path to a bundled file, both when frozen (PyInstaller) and from source."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *parts)


MODEL_DIR = resource_path("model")


def load_bundled_model(folder):
    """Load htdemucs_6s from local files (yaml + safetensors), no network."""
    import yaml
    from demucs.apply import BagOfModels
    from demucs.hf import load_safetensors_model
    with open(os.path.join(folder, MODEL_NAME + ".yaml"), encoding="utf-8") as f:
        bag = yaml.safe_load(f)
    models = [load_safetensors_model(os.path.join(folder, sig + ".safetensors"))
              for sig in bag["models"]]
    return BagOfModels(models, bag.get("weights"), bag.get("segment"))


def log(msg):
    try:
        os.makedirs(SETTINGS_DIR, exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Buffers
# ---------------------------------------------------------------------------

class InputRing:
    """Ring buffer of stereo input addressed by absolute sample position."""

    def __init__(self, capacity):
        self.cap = capacity
        self.buf = np.zeros((capacity, 2), np.float32)
        self.written = 0
        self.lock = threading.Lock()

    def write(self, data):
        n = len(data)
        if n > self.cap:
            data = data[-self.cap:]
            self.written += n - self.cap
            n = self.cap
        with self.lock:
            start = self.written % self.cap
            k = min(n, self.cap - start)
            self.buf[start:start + k] = data[:k]
            if k < n:
                self.buf[:n - k] = data[k:]
            self.written += n

    def read(self, pos, n):
        """Read n frames starting at absolute position pos (zeros before 0)."""
        out = np.zeros((n, 2), np.float32)
        with self.lock:
            lo = max(pos, 0, self.written - self.cap)
            hi = min(pos + n, self.written)
            if hi > lo:
                m = hi - lo
                start = lo % self.cap
                k = min(m, self.cap - start)
                o = lo - pos
                out[o:o + k] = self.buf[start:start + k]
                if k < m:
                    out[o + k:o + m] = self.buf[:m - k]
        return out


class StemFifo:
    """FIFO of separated audio, shape (frames, tracks, 2)."""

    def __init__(self, capacity, tracks):
        self.cap = capacity
        self.buf = np.zeros((capacity, tracks, 2), np.float32)
        self.w = 0
        self.r = 0
        self.lock = threading.Lock()

    def available(self):
        with self.lock:
            return self.w - self.r

    def clear(self):
        with self.lock:
            self.r = self.w

    def push(self, block):
        n = len(block)
        with self.lock:
            if self.w + n - self.r > self.cap:  # drop oldest if overfull
                self.r = self.w + n - self.cap
            start = self.w % self.cap
            k = min(n, self.cap - start)
            self.buf[start:start + k] = block[:k]
            if k < n:
                self.buf[:n - k] = block[k:]
            self.w += n

    def pop(self, n):
        with self.lock:
            if self.w - self.r < n:
                return None
            start = self.r % self.cap
            k = min(n, self.cap - start)
            if k == n:
                out = self.buf[start:start + n].copy()
            else:
                out = np.concatenate([self.buf[start:], self.buf[:n - k]])
            self.r += n
            return out


from tempo import BeatGrid, make_tick, make_accent  # noqa: E402
import beats as beatfind  # noqa: E402

# ---------------------------------------------------------------------------
# Recording
# ---------------------------------------------------------------------------

def _safe(name):
    return "".join(c for c in name if c.isalnum() or c in " ._-").strip() or "part"


class Recorder:
    """Writes what is played to WAV files in a hidden folder, away from the audio thread:
    the mix (exactly what you hear) and every part at full volume, whether it is on or not.
    When it stops, export.save turns them into the files you choose."""

    FORMATS = ("WAV", "FLAC", "MP3")

    def __init__(self, folder, parts=()):
        self.stamp = time.strftime("%Y-%m-%d %H.%M.%S")
        self.tmp = os.path.join(folder, f".recording {self.stamp}")
        os.makedirs(self.tmp, exist_ok=True)
        if sys.platform == "win32":
            try:
                import ctypes
                ctypes.windll.kernel32.SetFileAttributesW(self.tmp, 0x02)  # hidden
            except Exception:
                pass
        self.mix_path = os.path.join(self.tmp, "mix.wav")
        self.mix_file = self._open(self.mix_path)
        self.parts = list(parts)  # (track index, label, track name)
        self.part_paths = [os.path.join(self.tmp, f"{i + 1:02d}.wav") for i in range(len(self.parts))]
        self.part_files = [self._open(p) for p in self.part_paths]
        self.frames = 0
        self.q = queue.Queue()
        self.error = None
        self.stopped = False
        self.thread = threading.Thread(target=self._write, daemon=True)
        self.thread.start()

    @staticmethod
    def _open(path):
        w = wave.open(path, "wb")
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        return w

    @staticmethod
    def _pcm(x):
        return (np.clip(x, -1.0, 1.0) * 32767).astype("<i2").tobytes()

    def feed_many(self, blocks):
        for mix, blk in blocks:
            self.feed(mix, blk)

    def feed(self, mix, blk):
        """Called from the audio callback: only queues copies."""
        if self.stopped:
            return
        parts = blk[:, [i for i, _, _ in self.parts]].copy() if self.parts else None
        self.q.put((mix.copy(), parts))
        self.frames += len(mix)

    def _write(self):
        while True:
            item = self.q.get()
            if item is None:
                break
            mix, parts = item
            try:
                self.mix_file.writeframes(self._pcm(mix))
                for k, f in enumerate(self.part_files):
                    f.writeframes(self._pcm(parts[:, k]))
            except Exception as e:
                self.error = f"{type(e).__name__}: {e}"
                log(traceback.format_exc())
                break

    def stop(self):
        """Finish the WAV files (still in the hidden folder)."""
        if self.stopped:
            return
        self.stopped = True
        self.q.put(None)
        self.thread.join(timeout=10)
        for f in [self.mix_file] + self.part_files:
            try:
                f.close()
            except Exception:
                pass

    def discard(self):
        """Remove the hidden folder and whatever is left in it."""
        self.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)


def convert_wav(path, fmt, progress=lambda f: None):
    """Convert a 16-bit stereo WAV file to FLAC or MP3 next to it, a piece at a time
    (progress gets 0..1). Returns the new path."""
    new = os.path.splitext(path)[0] + "." + fmt.lower()
    chunk = SR * 10
    with wave.open(path, "rb") as w:
        total = max(w.getnframes(), 1)
        done = 0
        if fmt == "FLAC":
            import soundfile
            with soundfile.SoundFile(new, "w", SR, 2, "PCM_16", format="FLAC") as out:
                while True:
                    pcm = w.readframes(chunk)
                    if not pcm:
                        break
                    data = np.frombuffer(pcm, "<i2").reshape(-1, 2)
                    out.write(data)
                    done += len(data)
                    progress(done / total)
        elif fmt == "MP3":
            import lameenc
            enc = lameenc.Encoder()
            enc.set_bit_rate(320)
            enc.set_in_sample_rate(SR)
            enc.set_channels(2)
            enc.set_quality(2)
            with open(new, "wb") as f:
                while True:
                    pcm = w.readframes(chunk)
                    if not pcm:
                        break
                    f.write(enc.encode(pcm))
                    done += len(pcm) // 4
                    progress(done / total)
                f.write(enc.flush())
        else:
            raise ValueError(fmt)
    return new


# ---------------------------------------------------------------------------
# Separation engine
# ---------------------------------------------------------------------------

class Engine:
    def __init__(self):
        self.model = None
        self.torch = None
        self.device = "cpu"
        self.segment = 7.8
        self.order = None            # model source index for each entry in STEMS
        self.ntracks = len(TRACKS)  # stems + guitar split + original
        self.gvec = np.ones(self.ntracks, np.float32)
        self.gvec[-1] = 0.0
        self.prev_gvec = self.gvec.copy()
        self.running = False
        self.in_stream = None
        self.file_mode = False        # playing a saved song instead of listening
        self.paused = True
        self.out_stream = None
        self.worker = None
        self.error = None
        # stats
        self.load = 0.0
        self.underruns = 0
        self.skips = 0
        self.primed = False
        self.levels = np.zeros(self.ntracks, np.float32)
        self.last_input_sound = 0.0  # time.monotonic() when the input last had sound
        self.input_onset = 0.0       # when the input last went from silence to sound
        self.last_output_sound = 0.0  # when music was last played out
        self.last_output_loud = 0.0   # ... above LOUD_THRESHOLD (not just a song's quiet tail)
        self.measured_latency = None  # seconds from input onset to output onset, once seen
        self.shifts = 0
        self.recorder = None
        # click track: tempo from the drums ("auto") or set by hand ("manual")
        self.click_mode = "auto"
        self.voice = voicemod.Voice(SR)  # says the next chord and counts down to it
        self.manual_bpm = 120.0
        self.tap_anchor = None    # absolute input position of a tapped beat
        self.detected_bpm = None
        self.seg_map = collections.deque(maxlen=64)  # (fifo write index, input position)
        self.play_pos = None      # (time.monotonic(), input position) of the latest output block
        self.preroll = collections.deque(maxlen=int(0.5 * SR / BLOCK) + 1)
        self.bpm_log = collections.deque(maxlen=200)  # (input position, tempo) per block
        self.started_at = 0.0
        self.last_output = 0.0  # time.monotonic() of the last playback callback
        self.live_chords = None   # chords found while listening (harmony.LiveAIChords or LiveChords)
        self.chords_on = True     # find chords at all (the Chords button)
        self._live_recogniser = None
        self.song_chords = None   # a saved song's chords: {"chords": [(start, end, chord)] in samples, "keys": ...}

    # -- model --------------------------------------------------------------
    def load_model(self, progress=lambda s: None):
        if self.model is not None:
            return
        progress("Loading the AI model…")
        import torch
        self.torch = torch
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        if os.path.exists(os.path.join(MODEL_DIR, MODEL_NAME + ".yaml")):
            model = load_bundled_model(MODEL_DIR)
        else:  # running from source: download once from the HuggingFace hub
            from demucs.pretrained import get_model
            model = get_model(MODEL_NAME)
        model.eval()
        sub = model.models[0] if hasattr(model, "models") else model
        self.segment = float(getattr(sub, "segment", 7.8))
        sources = list(model.sources)
        self.order = [sources.index(name) for name, _, _ in STEMS]
        self.model = model
        progress("Warming up…")
        noise = np.random.default_rng(0).standard_normal((int(SR * 2), 2)).astype(np.float32) * 0.1
        self.separate(noise)

    def separate(self, win):
        """win: (n, 2) float32 -> (n, len(STEMS), 2) in STEMS order."""
        from demucs.apply import apply_model
        torch = self.torch
        n = len(win)
        mono = win.mean(axis=1)
        mean, std = float(mono.mean()), float(mono.std())
        if std < 1e-5:  # silence
            return np.zeros((n, len(STEMS), 2), np.float32)
        x = torch.from_numpy(((win - mean) / std).T.copy())[None]  # (1, 2, n)
        with torch.inference_mode():
            out = apply_model(self.model, x, shifts=self.shifts, split=False,
                              segment=self.segment, device=self.device,
                              progress=False)
        out = out[0].float().cpu().numpy() * std + mean  # (sources, 2, n)
        out = out[self.order]                             # (stems, 2, n)
        return np.ascontiguousarray(out.transpose(2, 0, 1), dtype=np.float32)

    # -- gains ----------------------------------------------------------------
    def set_gains(self, gvec):
        self.gvec = np.asarray(gvec, np.float32)

    # -- streaming -------------------------------------------------------------
    def start(self, in_dev, out_dev, hop_seconds, shifts=0, listen_app=None, play_on=None,
              extra_delay=0.0):
        """listen_app / play_on: on Linux, the app to listen to and the output to play on
        (names as list_devices gives them); in_dev and out_dev are then PortAudio's "pulse"."""
        import sounddevice as sd
        if LINUX:
            import linux_audio as la
            self.router = la.Router(listen_app, log=log)
            self.router.start()
            la.use_devices(source=la.MONITOR, sink=linux_sink(play_on))
        self.hop = int(hop_seconds * SR)
        self.fade = int(FADE * SR)
        self.right = int(RIGHT_CTX * SR)
        self.shifts = shifts
        # shifted copies are up to MAX_SHIFT longer, and must still fit in the model's segment
        window = int(self.segment * SR) - 16 - (int(MAX_SHIFT * SR) if shifts else 0)
        self.left = max(window - self.hop - self.fade - self.right, int(0.25 * SR))
        self.ring = InputRing(int(60 * SR))
        self.extra_delay = float(extra_delay)
        self.fifo = StemFifo(int(max(4 * hop_seconds, 12) * SR + self.extra_delay * SR), self.ntracks)
        self.prefill = int((PREFILL + self.extra_delay) * SR)
        self.primed = False
        self.underruns = 0
        self.skips = 0
        self.load = 0.0
        self.error = None
        self.prev_gvec = self.gvec.copy()
        self.started_at = time.monotonic()
        self.last_input_sound = 0.0
        self.input_onset = 0.0
        self.last_output_sound = 0.0
        self.measured_latency = None
        self.last_output = time.monotonic()
        self.out_latency = 0.0
        # the click: beats found with AI when the model is there, else from the parts' rhythm
        self.beat_grid = beatfind.LiveGrid(SR) if beatfind.available() else BeatGrid(SR)
        self.beat_grid.set_meter(getattr(self, "meter_choice", "Auto"))
        self.tick = make_tick(SR)
        self.accent = make_accent(SR)
        self.tap_anchor = None
        self.detected_bpm = None
        self.seg_map.clear()
        self.play_pos = None
        self.live_chords = self._new_live_chords()
        self.song_chords = None

        in_ch = min(2, sd.query_devices(in_dev)["max_input_channels"])
        self.running = True
        self.worker = threading.Thread(target=self._work, daemon=True)
        self.worker.start()
        threading.Thread(target=self._ai_chords, daemon=True).start()
        threading.Thread(target=self._beat_worker, daemon=True).start()
        try:
            self.in_stream = sd.InputStream(device=in_dev, samplerate=SR, channels=in_ch,
                                            dtype="float32", blocksize=BLOCK,
                                            callback=self._in_cb)
            self.out_stream = sd.OutputStream(device=out_dev, samplerate=SR, channels=2,
                                              dtype="float32", blocksize=BLOCK,
                                              callback=self._out_cb)
            self.in_stream.start()
            self.out_stream.start()
            self.out_latency = float(self.out_stream.latency or 0)
        except Exception:
            self.stop()
            raise

    # -- playing a saved song ----------------------------------------------------------
    def start_playback(self, out_dev, song, play_on=None):
        """Play a saved song (songfile.Song) through the mixer instead of listening live."""
        if LINUX:
            import linux_audio as la
            la.use_devices(sink=linux_sink(play_on))
        import sounddevice as sd
        self.song = song
        self.play_index = 0
        self.paused = True
        self.file_mode = True
        self.live_chords = None
        self.song_chords = None
        self.beat_grid = BeatGrid(SR)  # the click: tempo found from the song's own parts
        self.beat_grid.set_meter(getattr(self, "meter_choice", "Auto"))
        self.tick = make_tick(SR)
        self.accent = make_accent(SR)
        self.tap_anchor = None
        self.detected_bpm = None
        self._silent_len = 0
        self.fifo = StemFifo(int(3 * SR), self.ntracks)
        self.prefill = int(0.1 * SR)
        self.primed = False
        self.underruns = 0
        self.skips = 0
        self.load = 0.0
        self.error = None
        self.prev_gvec = self.gvec.copy()
        self.started_at = time.monotonic()
        self.last_output = time.monotonic()
        self.last_output_sound = 0.0
        self.measured_latency = None
        self.seg_map.clear()
        self.play_pos = None
        self.play_lock = threading.Lock()
        self.running = True
        if beatfind.available():
            threading.Thread(target=self._song_beats, args=(song,), daemon=True).start()
        self.worker = threading.Thread(target=self._feed, daemon=True)
        self.worker.start()
        try:
            self.out_stream = sd.OutputStream(device=out_dev, samplerate=SR, channels=2,
                                              dtype="float32", blocksize=BLOCK,
                                              callback=self._out_cb)
            self.out_stream.start()
            self.out_latency = float(self.out_stream.latency or 0)
        except Exception:
            self.stop()
            raise

    def _song_stems(self, a, b):
        """The separated parts of the song being played, positions [a, b), as (n, parts, 2)."""
        song, ns = self.song, len(STEMS)
        out = np.zeros((b - a, ns, 2), np.float32)
        for t, data in song.tracks.items():
            if t < ns:
                o = max(a, 0)
                seg = data[o:b]
                out[o - a:o - a + len(seg), t] = seg * (1.0 / 32768)
        return out

    FILE_CLICK_LOOKBACK = 6 * SR  # the tempo is heard over the last few seconds, as when listening

    def _feed(self):
        n = SR // 2
        while self.running:
            if self.paused or self.fifo.available() > int(0.3 * SR):
                time.sleep(0.005)
                continue
            with self.play_lock:
                song, i = self.song, self.play_index
                k = min(n, song.length - i)
                if k <= 0:
                    self.paused = True
                    self.play_index = 0
                    continue
                blk = np.zeros((k, self.ntracks, 2), np.float32)
                for t, data in song.tracks.items():
                    seg = data[i:i + k]
                    blk[:len(seg), t] = seg * (1.0 / 32768)
                if E_ORIGINAL not in song.tracks:  # no mix saved: the parts together
                    blk[:, -1] = blk[:, :len(STEMS)].sum(axis=1)
                try:  # the click, found from the parts just as when listening live
                    # always the same window (silence before the start and after the end),
                    # as the tempo tracker expects
                    L = self.FILE_CLICK_LOOKBACK
                    stems = self._song_stems(i - L, i + n)
                    music = np.zeros((n, 2), np.float32); music[:k] = blk[:, -1]
                    blk[:, -2] = self._click(stems, i, L, n, music=music)[:k, None]
                    blk[:, E_VOICE] = self._voice_block(i, k)[:, None]
                except Exception:
                    log(traceback.format_exc())
                self.seg_map.append((self.fifo.w, i))
                self.fifo.push(blk)
                self.play_index = i + k

    @property
    def song_pos(self):
        """Seconds into the song being heard (file mode)."""
        if not self.file_mode:
            return 0.0
        pp = self.play_pos
        if self.paused or pp is None:
            return self.play_index / SR
        return min(max(pp[1] + (time.monotonic() - pp[0]) * SR, 0), self.song.length) / SR

    def _restart_grid(self):
        """A jump in the song: Auto tempo listens again from here (a tempo set by hand stays)."""
        g = getattr(self, "beat_grid", None)
        if g is not None and self.click_mode == "auto":
            g.reset()

    def play(self, on=True):
        if not self.file_mode:
            return
        with self.play_lock:
            if on and self.play_index >= self.song.length:
                self.play_index = 0
            self.paused = not on
            if not on:
                pos = self.song_pos
                self.fifo.clear()
                self.play_index = int(pos * SR)
                self.play_pos = (time.monotonic(), self.play_index)

    def seek(self, seconds):
        if not self.file_mode:
            return
        with self.play_lock:
            self.fifo.clear()
            self.play_index = int(min(max(seconds, 0), self.song.length / SR) * SR)
            self._restart_grid()
            self.voice.reset()
            self.play_pos = (time.monotonic(), self.play_index)
            self.primed = False

    def expected_latency(self):
        """Seconds from music reaching Stämma until it is heard."""
        if self.measured_latency:
            return self.measured_latency
        hop = getattr(self, "hop", 3 * SR)
        wait = (hop + getattr(self, "fade", 0) + getattr(self, "right", SR)) / SR
        return wait + PREFILL + getattr(self, "extra_delay", 0.0) + max(self.load, 0.3) * hop / SR + 0.3

    def start_recording(self, folder, parts=(), preroll=False):
        rec = Recorder(folder, parts)
        rec.started_at = time.monotonic()
        rec.bpms = []
        if preroll:
            rec.feed_many(list(self.preroll))
        self.preroll.clear()
        self.recorder = rec
        return self.recorder

    def stop_recording(self):
        rec, self.recorder = self.recorder, None
        if rec:
            rec.stop()
        return rec

    def stop(self):
        self.stop_recording()
        self.running = False
        self.file_mode = False
        router, self.router = getattr(self, "router", None), None
        if router is not None:  # Linux: the app goes back to where it played before
            try:
                router.stop()
            except Exception:
                log(traceback.format_exc())
        for s in (self.in_stream, self.out_stream):
            if s is not None:
                try:
                    s.stop()
                    s.close()
                except Exception:
                    pass
        self.in_stream = self.out_stream = None
        self.levels = np.zeros(self.ntracks, np.float32)
        if self.worker is not None:
            self.worker.join(timeout=10)
            self.worker = None

    def _in_cb(self, indata, frames, t, status):
        if float(np.abs(indata).max()) > SOUND_THRESHOLD:
            now = time.monotonic()
            if now - self.last_input_sound > SILENCE_GAP:
                self.input_onset = now
            self.last_input_sound = now
        if indata.shape[1] == 1:
            self.ring.write(np.repeat(indata, 2, axis=1))
        else:
            self.ring.write(indata[:, :2])

    def _out_cb(self, outdata, frames, t, status):
        self.last_output = time.monotonic()
        r0 = self.fifo.r
        if not self.primed:
            if self.fifo.available() >= self.prefill + frames:
                self.primed = True
            else:
                outdata.fill(0)
                return
        blk = self.fifo.pop(frames)
        if blk is None:
            self.underruns += 1
            self.primed = False
            self.levels = np.zeros(self.ntracks, np.float32)
            outdata.fill(0)
            return
        self.levels = np.sqrt(np.mean(blk * blk, axis=(0, 2)))
        for w0, p0 in reversed(self.seg_map):  # which input position is being played now
            if w0 <= r0:
                self.play_pos = (time.monotonic() + self.out_latency, p0 + (r0 - w0))
                break
        if float(np.abs(blk[:, -1]).max()) > SOUND_THRESHOLD:  # the original mix is playing out
            now = time.monotonic()
            if now - self.last_output_sound > SILENCE_GAP and self.input_onset:
                lat = now - self.input_onset
                if 0.5 < lat < 30:
                    self.measured_latency = lat
            self.last_output_sound = now
            if float(np.abs(blk[:, -1]).max()) > LOUD_THRESHOLD:
                self.last_output_loud = now
        g = self.gvec
        mix = np.tensordot(blk, g, axes=([1], [0]))  # (frames, 2)
        if not np.array_equal(g, self.prev_gvec):    # smooth gain changes
            old = np.tensordot(blk, self.prev_gvec, axes=([1], [0]))
            w = np.linspace(0.0, 1.0, frames, dtype=np.float32)[:, None]
            mix = old * (1 - w) + mix * w
            self.prev_gvec = g
        np.clip(mix, -1.0, 1.0, out=mix)
        outdata[:] = mix
        rec = self.recorder
        if rec is not None:
            rec.feed(mix, blk)
        else:  # the last half second, so an automatic recording can include the very start
            self.preroll.append((mix.copy(), blk.copy()))

    def render_aux(self, song, which=("click", "voice")):
        """The click and the voice for a whole saved song, from its beats and chords (beats.json,
        chords.json), as they sound when it plays – for a song saved with them, whether they're on
        or not. {"click" / "voice": mono float32 audio}."""
        folder = getattr(song, "folder", None)
        saved_b = beatfind.load(folder) if folder else None
        if saved_b is None:
            return {}
        g = beatfind.SongGrid(SR, saved_b[0] * SR, saved_b[1] * SR)
        n, step = song.length, SR // 2
        out = {}
        if "click" in which:
            if E_ORIGINAL in song.tracks:
                music = song.tracks[E_ORIGINAL].mean(axis=1).astype(np.float32) / 32768
            else:
                music = np.zeros(n, np.float32)
                for t, data in song.tracks.items():
                    if t < len(STEMS):
                        music[:len(data)] += data.mean(axis=1) / 32768
            click = np.zeros(n, np.float32)
            for i in range(0, n, step):
                k = min(step, n - i)
                click[i:i + k] = g.render(i, k, self.tick, self.accent)[:k]
            for i in range(0, n, 1024):  # no click where the music has stopped
                if float(np.sqrt(np.mean(music[i:i + 1024] ** 2))) < self.SILENT:
                    click[i:i + 1024] = 0
            out["click"] = click
        saved_c = harmony.load(folder)
        if "voice" in which and saved_c:
            v = voicemod.Voice(SR)
            v.configure(self.voice.lang, self.voice.gender, self.voice.level)
            tl = [(a * SR, b * SR, harmony.parse(lab)) for a, b, lab in saved_c["chords"]]
            keys = [(a * SR, t, m) for a, t, m in saved_c["keys"]]
            said = np.zeros(n, np.float32)
            for i in range(0, n, step):
                k = min(step, n - i)
                key = harmony.key_at(keys, i)
                spell = harmony.key_spell(*key) if key else harmony.MIXED
                said[i:i + k] = v.render(i, k, tl, g, spell)[:k]
            out["voice"] = said
        return out

    # -- the voice -------------------------------------------------------------------
    def _voice_block(self, pos, n):
        """The voice for positions [pos, pos + n): the next chords said ahead of time, in time with
        the click's beat (mono). Silent when the voice channel is off, or there are no chords."""
        if self.gvec[E_VOICE] <= 0 and self.recorder is None:
            return np.zeros(n, np.float32)
        try:
            if self.file_mode:
                sc = getattr(self, "song_chords", None)
                tl = sc["chords"] if sc else []
                key = harmony.key_at(sc["keys"], pos) if sc else None
            else:
                lc = getattr(self, "live_chords", None)
                tl = lc.timeline() if lc is not None else []
                key = lc.key(pos) if lc is not None else None
            g = getattr(self, "beat_grid", None) if self.click_ready() else None
            spell = harmony.key_spell(*key) if key else harmony.MIXED
            return self.voice.render(int(pos), n, tl, g, spell)
        except Exception:
            log(traceback.format_exc())
            return np.zeros(n, np.float32)

    # -- click track ---------------------------------------------------------------
    def _pos_at(self, when):
        """The input position being heard at time.monotonic() `when`."""
        pp = self.play_pos
        return None if pp is None else pp[1] + (when - pp[0]) * SR

    def scale_tempo(self, f):
        """½× (f=0.5) or 2× (f=2). With Auto tempo locked it stays on Auto for this song;
        otherwise it sets the tempo by hand."""
        g = getattr(self, "beat_grid", None)
        if self.click_mode == "auto" and g is not None and g.scale(f):
            return True
        bpm = self.current_bpm() or self.manual_bpm
        self.manual_bpm = min(max(bpm * f, 40), 240)
        self.tap_anchor = None
        self.click_mode = "manual"
        return False

    def tap(self, when):
        """A tap at time.monotonic() `when`: sets the tempo and the beat by hand."""
        pos = self._pos_at(when)
        if pos is None:
            return
        taps = [t for t in getattr(self, "_taps", []) if pos - t < 2.5 * SR] + [pos]
        self._taps = taps[-8:]
        if len(self._taps) >= 2:
            period = float(np.mean(np.diff(self._taps)))
            if 0.25 * SR <= period <= 1.5 * SR:
                self.manual_bpm = 60 * SR / period
                self.click_mode = "manual"
        self.tap_anchor = pos

    def set_downbeat(self, when):
        """The beat heard at time.monotonic() `when` is beat 1."""
        pos = self._pos_at(when)
        if pos is not None and getattr(self, "beat_grid", None):
            self.beat_grid.set_downbeat(pos)

    def set_meter(self, choice):
        if getattr(self, "beat_grid", None):
            self.beat_grid.set_meter(choice)
        self.meter_choice = choice

    def bpm_at(self, pos):
        """The tempo the click had at input position `pos` (None if it hadn't found one)."""
        found = None
        for p, bpm in list(self.bpm_log):
            if p <= pos:
                found = bpm
            else:
                break
        return found

    def current_bpm(self):
        if self.click_mode == "manual":
            return self.manual_bpm
        g = getattr(self, "beat_grid", None)
        return g.bpm if g else None

    def click_state(self):
        """(bpm, locked, meter, detected meter, beat in bar now) for the display."""
        g = getattr(self, "beat_grid", None)
        if g is None:
            return None, False, 4, None, None
        pp = self.play_pos
        beat = g.beat_in_bar(self._pos_at(time.monotonic())) if pp else None
        return self.current_bpm(), g.locked, g.meter, g.detected_meter, beat

    SILENT = 3e-4  # input level (RMS) treated as no music
    def _click(self, stems, next_pos, L, length, music=None):
        """Click audio for input positions [next_pos, next_pos + length)."""
        di = [n for n, _, _ in STEMS].index("drums")
        g = self.beat_grid
        if isinstance(g, beatfind.BeatList):  # beats from the AI model (found in their own thread)
            if isinstance(g, beatfind.LiveGrid):
                g.set_mode(self.click_mode, self.manual_bpm, self.tap_anchor)
            self.detected_bpm = g.bpm
        else:
            names = [n for n, _, _ in STEMS]
            bass = stems[:, names.index("bass")].mean(axis=1)
            harmony = stems[:, [names.index(n) for n in ("piano", "guitar", "other")]].sum(axis=1).mean(axis=1)
            g.update(stems[:, di], next_pos - L, self.click_mode, self.manual_bpm, self.tap_anchor,
                     bass=bass, harmony=harmony)
            self.detected_bpm = g.tracker.bpm
        if not self.click_ready():
            return np.zeros(length, np.float32)  # stay quiet until the tempo has settled
        out = g.render(next_pos, length, self.tick, self.accent)
        if music is not None:  # no click where the music has stopped
            n = 1024
            m = music[:length].mean(axis=1)
            for i in range(0, length, n):
                if float(np.sqrt(np.mean(m[i:i + n] ** 2))) < self.SILENT:
                    out[i:i + n] = 0
        return out

    def _track_silence(self, music, start):
        """A second of no music at all ends the song: Auto tempo starts over for the next one,
        and hears only that song (nothing from before the silence)."""
        m = music.mean(axis=1)
        n = 1024
        g = getattr(self, "beat_grid", None)
        for i in range(0, len(m), n):
            if float(np.sqrt(np.mean(m[i:i + n] ** 2))) < self.SILENT:
                self._silent_len = getattr(self, "_silent_len", 0) + len(m[i:i + n])
                if self._silent_len > SR and self.click_mode == "auto" and g is not None \
                        and g.ignore_before != float("inf"):
                    g.reset()
                    g.ignore_before = float("inf")  # until the music starts again
            else:
                if getattr(self, "_silent_len", 0) > SR and g is not None and g.ignore_before == float("inf"):
                    g.ignore_before = start + i  # the new song starts here
                self._silent_len = 0

    HARMONY = [n for n, _, _ in STEMS if n in ("piano", "guitar", "other")]

    def _new_live_chords(self):
        """The AI model on the incoming music when it is there, else Plektrum's way on the parts."""
        if not self.chords_on:
            return None
        if harmony.model_available():
            return harmony.LiveAIChords(SR, self._live_recogniser)
        return harmony.LiveChords(SR)

    def set_chords(self, on):
        """The Chords button: find chords (and keep finding them) or not."""
        self.chords_on = bool(on)
        if self.running and not self.file_mode:
            self.live_chords = self._new_live_chords()

    def _ai_chords(self):
        """Live with the AI model: the chords of the music as it arrives, about every second
        (less often if the computer is slow), well before the music is heard."""
        last = -1
        while self.running:
            lc = self.live_chords
            if self.file_mode or not isinstance(lc, harmony.LiveAIChords):
                time.sleep(0.5)
                continue
            end = self.ring.written
            step = max(SR, int(lc.last_cost * 2.5 * SR))
            if self.load > 0.8:  # the separation barely keeps up: chords less often, music first
                step = max(step, 6 * SR)
            if end - last < step:
                time.sleep(0.1)
                continue
            last = end
            try:
                n = int(min(lc.WINDOW * SR, end))
                mono = self.ring.read(end - n, n).mean(axis=1)
                lc.update(mono, end - n)
                if self._live_recogniser is None:
                    self._live_recogniser = lc.rec
            except Exception:
                log(traceback.format_exc())
                time.sleep(2)

    def beat_finder(self, big=False):
        """The beat model (loaded once): the big one for saved songs and on a graphics card."""
        name = "final0" if big or self.device != "cpu" else None
        cache = self.__dict__.setdefault("_beat_finders", {})
        if name not in cache:
            cache[name] = beatfind.BeatFinder(self.device, name)
        return cache[name]

    BEAT_WINDOW = 12  # seconds of music the beat model hears each time, live

    def _beat_worker(self):
        """Live: the beat model hears the latest music every second or two (less often if the
        computer is busy separating), and the click is steered onto what it hears."""
        last, cost = -1, 0.3
        while self.running and not self.file_mode:
            g = self.beat_grid
            if not isinstance(g, beatfind.LiveGrid):
                time.sleep(0.5)
                continue
            end = self.ring.written
            step = max(1.5 * SR, cost * 3 * SR)
            if self.load > 0.9:
                step = max(step, 4 * SR)
            if end - last < step or end < 4 * SR:
                time.sleep(0.05)
                continue
            last = end
            try:
                finder = self.beat_finder()
                n = int(min(self.BEAT_WINDOW * SR, end))
                mono = self.ring.read(end - n, n).mean(axis=1)
                t0 = time.perf_counter()
                b, d = finder.find(mono, SR)
                cost = time.perf_counter() - t0
                if self.beat_grid is g:
                    g.update(b + (end - n), d + (end - n), end - n, end)
            except Exception:
                log(traceback.format_exc())
                time.sleep(3)

    def find_song_beats(self, song):
        """A saved song's beats and beat 1s in seconds: from beats.json, or heard once now by the
        beat model (and kept there)."""
        folder = getattr(song, "folder", None)
        saved = beatfind.load(folder) if folder else None
        if saved is None:
            if E_ORIGINAL in song.tracks:
                mono = song.tracks[E_ORIGINAL].mean(axis=1).astype(np.float32) / 32768
            else:
                mono = np.zeros(song.length, np.float32)
                for t, data in song.tracks.items():
                    if t < len(STEMS):
                        mono[:len(data)] += data.mean(axis=1) / 32768
            finder = self.beat_finder(big=True)
            b, d = finder.find(mono, SR)
            saved = (b / SR, d / SR)
            if folder:
                try:
                    beatfind.save(folder, saved[0], saved[1], finder.name)
                except OSError:
                    log(traceback.format_exc())
        return saved

    def _song_beats(self, song):
        """A saved song: its beats from beats.json, or heard once now by the beat model (and
        kept there). Until then the click finds the beat the old way."""
        try:
            saved = self.find_song_beats(song)
            if self.running and self.file_mode and self.song is song and len(saved[0]) > 1:
                g = beatfind.SongGrid(SR, saved[0] * SR, saved[1] * SR)
                g.set_meter(getattr(self, "meter_choice", "Auto"))
                self.beat_grid = g
        except Exception:
            log(traceback.format_exc())

    def _find_chords(self, stems, pos):
        """Live: chords in a newly separated block, found before it is heard."""
        lc = self.live_chords
        if not isinstance(lc, harmony.LiveChords):
            return
        try:
            names = [n for n, _, _ in STEMS]
            harm = stems[:, [names.index(n) for n in self.HARMONY]].sum(axis=1).mean(axis=1)
            lc.feed(harm, stems[:, names.index("bass")].mean(axis=1), pos)
        except Exception:
            log(traceback.format_exc())

    def chord_state(self):
        """What the chord display shows: {"now": position heard now, "timeline": [(start, end, chord)],
        "keys": [(start, tonic, minor)] or None, "key": (tonic, minor) or None, "ahead": analysed up to}
        with positions in samples of the input (live) or the song. None when nothing plays."""
        if not self.running:
            return None
        now = self._pos_at(time.monotonic())
        if self.file_mode:
            if self.paused or now is None:
                now = self.song_pos * SR
            sc = self.song_chords
            if sc is None:
                return {"now": now, "timeline": [], "keys": [], "key": None, "ahead": None}
            return {"now": now, "timeline": sc["chords"], "keys": sc["keys"],
                    "key": harmony.key_at(sc["keys"], now), "ahead": None}
        lc = self.live_chords
        if lc is None or now is None:
            return {"now": now, "timeline": [], "keys": [], "key": None, "ahead": None}
        return {"now": now, "timeline": lc.timeline(), "keys": [], "key": lc.key(now),
                "ahead": lc.analysed_to}

    def click_ready(self):
        """True when the click plays: always when set by hand, with Auto tempo once it has locked."""
        g = getattr(self, "beat_grid", None)
        if g is None or g.anchor is None:
            return False
        if isinstance(g, beatfind.BeatList):
            return g.ready()
        return self.click_mode != "auto" or (g.locked and bool(g.fit_pts))

    def _work(self):
        H, F, L, R = self.hop, self.fade, self.left, self.right
        need = H + F + R
        next_pos = 0
        tail = None
        fade_in = np.linspace(0, 1, F, dtype=np.float32)[:, None, None]
        try:
            while self.running:
                written = self.ring.written
                if written < next_pos + need:
                    time.sleep(0.01)
                    continue
                if written - (next_pos + need) > H + SR:  # fell behind: jump ahead
                    next_pos = written - need
                    tail = None
                    self.skips += 1
                win = self.ring.read(next_pos - L, L + H + F + R)
                t0 = time.perf_counter()
                stems = self.separate(win)
                self.load = (time.perf_counter() - t0) / (H / SR)
                seg = np.empty((H + F, self.ntracks, 2), np.float32)
                ns = len(STEMS)
                seg[:, :ns] = stems[L:L + H + F]
                gi = [n for n, _, _ in STEMS].index("guitar")
                seg[:, ns:ns + 3] = split_guitar(stems[:, gi])[L:L + H + F]
                vi = [n for n, _, _ in STEMS].index("vocals")
                seg[:, ns + 3:ns + 5] = split_vocals(stems[:, vi])[L:L + H + F]
                self._track_silence(win[L:L + H], next_pos)
                self._find_chords(stems[L:L + H], next_pos)
                seg[:, -2] = self._click(stems, next_pos, L, H + F, music=win[L:L + H + F])[:, None]
                seg[:, E_VOICE] = self._voice_block(next_pos, H + F)[:, None]
                self.bpm_log.append((next_pos, self.current_bpm() if self.click_ready() else None))
                seg[:, -1] = win[L:L + H + F]
                if tail is not None:
                    click = seg[:F, -2].copy()
                    said = seg[:F, E_VOICE].copy()
                    seg[:F] = tail * (1 - fade_in) + seg[:F] * fade_in
                    seg[:F, -2] = click  # never crossfade the click: two grids would give double clicks
                    seg[:F, E_VOICE] = said  # nor the voice (the same words, twice)
                tail = seg[H:].copy()
                self.seg_map.append((self.fifo.w, next_pos))
                self.fifo.push(seg[:H])
                next_pos += H
        except Exception as e:
            log(traceback.format_exc())
            self.error = f"{type(e).__name__}: {e}"
            self.running = False


# ---------------------------------------------------------------------------
# Devices
# ---------------------------------------------------------------------------

# Linux: PipeWire/PulseAudio through PortAudio's "pulse" device; what to listen to is an app
LINUX = False
_LINUX_SINKS = {}  # output name shown -> PulseAudio sink name


def linux_sink(label):
    return _LINUX_SINKS.get(label)


def _linux_devices(sd):
    """Inputs are the apps playing sound right now (plus 'Apps sent to Stämma'),
    outputs are the real speakers and headphones."""
    import linux_audio as la
    devs = sd.query_devices()
    pulse = next((i for i, d in enumerate(devs) if d["name"] == "pulse"), None)
    if pulse is None:
        pulse = next((i for i, d in enumerate(devs) if d["name"] == "default"), None)
    if pulse is None:
        return [], [], None
    ins = [(pulse, la.ANY_APP)] + [(pulse, name) for name, _, _ in la.playing_apps()]
    _LINUX_SINKS.clear()
    outs = []
    for name, desc in la.sinks():
        label = desc if desc not in _LINUX_SINKS else f"{desc} ({name})"
        _LINUX_SINKS[label] = name
        outs.append((pulse, label))
    d = la.default_sink()
    default_out = next((l for l, n in _LINUX_SINKS.items() if n == d), None)
    return ins, outs, default_out


def list_devices(refresh=False):
    """Return (inputs, outputs, default_out_name) as lists of (index, name).

    refresh=True makes PortAudio look for devices again, so headphones that were
    turned on or off since the app started are seen (device numbers can change).
    Only call it while no stream is open."""
    import sounddevice as sd
    if refresh:
        try:
            sd._terminate()
            sd._initialize()
        except Exception:
            log(traceback.format_exc())
    global LINUX
    if sys.platform.startswith("linux"):
        import linux_audio as la
        LINUX = la.available()
        if LINUX:
            return _linux_devices(sd)
    devices = sd.query_devices()
    apis = sd.query_hostapis()
    # On Windows the MME API resamples for us, so 44.1 kHz always works.
    api = next((i for i, a in enumerate(apis) if a["name"] == "MME"), None)
    ins, outs = [], []
    for i, d in enumerate(devices):
        if api is not None and d["hostapi"] != api:
            continue
        if d["max_input_channels"] > 0:
            ins.append((i, d["name"]))
        if d["max_output_channels"] > 0:
            outs.append((i, d["name"]))
    default_out = None
    try:
        idx = apis[api]["default_output_device"] if api is not None else sd.default.device[1]
        default_out = devices[idx]["name"]
    except Exception:
        pass
    return ins, outs, default_out


