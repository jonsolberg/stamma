"""
Stämma – hear the individual instruments in any music played on your PC.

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

import json
import os
import sys
import threading
import time
import traceback
import tkinter as tk
from tkinter import ttk, messagebox

import numpy as np

APP_NAME = "Stämma"
APP_VERSION = "1.0.0"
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

# label -> seconds of new audio processed per model run (the hop)
LATENCY_PRESETS = {
    "Low (about 3 s)": 1.5,
    "Normal (about 5 s)": 3.0,
    "Safe (about 8 s)": 6.0,
}

SETTINGS_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "Stamma")
SETTINGS_FILE = os.path.join(SETTINGS_DIR, "settings.json")
LOG_FILE = os.path.join(SETTINGS_DIR, "stamma.log")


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
        self.ntracks = len(STEMS) + 1  # stems + original
        self.gvec = np.ones(self.ntracks, np.float32)
        self.gvec[-1] = 0.0
        self.prev_gvec = self.gvec.copy()
        self.running = False
        self.in_stream = None
        self.out_stream = None
        self.worker = None
        self.error = None
        # stats
        self.load = 0.0
        self.underruns = 0
        self.skips = 0
        self.primed = False

    # -- model --------------------------------------------------------------
    def load_model(self, progress=lambda s: None):
        if self.model is not None:
            return
        progress("Loading AI model (the first time downloads it, under 100 MB)…")
        import torch
        from demucs.pretrained import get_model
        self.torch = torch
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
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
        with torch.no_grad():
            out = apply_model(self.model, x, shifts=0, split=False,
                              segment=self.segment, device=self.device,
                              progress=False)
        out = out[0].float().cpu().numpy() * std + mean  # (sources, 2, n)
        out = out[self.order]                             # (stems, 2, n)
        return np.ascontiguousarray(out.transpose(2, 0, 1), dtype=np.float32)

    # -- gains ----------------------------------------------------------------
    def set_gains(self, gvec):
        self.gvec = np.asarray(gvec, np.float32)

    # -- streaming -------------------------------------------------------------
    def start(self, in_dev, out_dev, hop_seconds):
        import sounddevice as sd
        self.hop = int(hop_seconds * SR)
        self.fade = int(FADE * SR)
        self.right = int(RIGHT_CTX * SR)
        window = int(self.segment * SR) - 16
        self.left = max(window - self.hop - self.fade - self.right, int(0.25 * SR))
        self.ring = InputRing(int(60 * SR))
        self.fifo = StemFifo(int(max(4 * hop_seconds, 12) * SR), self.ntracks)
        self.prefill = int(PREFILL * SR)
        self.primed = False
        self.underruns = 0
        self.skips = 0
        self.load = 0.0
        self.error = None
        self.prev_gvec = self.gvec.copy()

        in_ch = min(2, sd.query_devices(in_dev)["max_input_channels"])
        self.running = True
        self.worker = threading.Thread(target=self._work, daemon=True)
        self.worker.start()
        try:
            self.in_stream = sd.InputStream(device=in_dev, samplerate=SR, channels=in_ch,
                                            dtype="float32", blocksize=BLOCK,
                                            callback=self._in_cb)
            self.out_stream = sd.OutputStream(device=out_dev, samplerate=SR, channels=2,
                                              dtype="float32", blocksize=BLOCK,
                                              callback=self._out_cb)
            self.in_stream.start()
            self.out_stream.start()
        except Exception:
            self.stop()
            raise

    def stop(self):
        self.running = False
        for s in (self.in_stream, self.out_stream):
            if s is not None:
                try:
                    s.stop()
                    s.close()
                except Exception:
                    pass
        self.in_stream = self.out_stream = None
        if self.worker is not None:
            self.worker.join(timeout=10)
            self.worker = None

    def _in_cb(self, indata, frames, t, status):
        if indata.shape[1] == 1:
            self.ring.write(np.repeat(indata, 2, axis=1))
        else:
            self.ring.write(indata[:, :2])

    def _out_cb(self, outdata, frames, t, status):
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
            outdata.fill(0)
            return
        g = self.gvec
        mix = np.tensordot(blk, g, axes=([1], [0]))  # (frames, 2)
        if not np.array_equal(g, self.prev_gvec):    # smooth gain changes
            old = np.tensordot(blk, self.prev_gvec, axes=([1], [0]))
            w = np.linspace(0.0, 1.0, frames, dtype=np.float32)[:, None]
            mix = old * (1 - w) + mix * w
            self.prev_gvec = g
        np.clip(mix, -1.0, 1.0, out=mix)
        outdata[:] = mix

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
                seg[:, :-1] = stems[L:L + H + F]
                seg[:, -1] = win[L:L + H + F]
                if tail is not None:
                    seg[:F] = tail * (1 - fade_in) + seg[:F] * fade_in
                tail = seg[H:].copy()
                self.fifo.push(seg[:H])
                next_pos += H
        except Exception as e:
            log(traceback.format_exc())
            self.error = f"{type(e).__name__}: {e}"
            self.running = False


# ---------------------------------------------------------------------------
# Devices
# ---------------------------------------------------------------------------

def list_devices():
    """Return (inputs, outputs, default_out_name) as lists of (index, name)."""
    import sounddevice as sd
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


# ---------------------------------------------------------------------------
# User interface
# ---------------------------------------------------------------------------

BG = "#1e2126"
PANEL = "#272b31"
FG = "#e6e6e6"
MUTED = "#8a9099"
ACCENT = "#e0a43a"
OFF = "#3a3f47"


class App:
    def __init__(self, root):
        self.root = root
        self.engine = Engine()
        self.settings = self._load_settings()
        root.title(f"{APP_NAME}")
        root.configure(bg=BG)
        root.resizable(False, False)

        style = ttk.Style(root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TCombobox", fieldbackground=PANEL, background=PANEL,
                        foreground=FG, arrowcolor=FG)
        style.map("TCombobox", fieldbackground=[("readonly", PANEL)],
                  foreground=[("readonly", FG)])
        style.configure("Horizontal.TScale", background=BG, troughcolor=OFF)

        pad = dict(padx=10, pady=4)
        top = tk.Frame(root, bg=BG)
        top.pack(fill="x", padx=8, pady=(10, 4))

        self.inputs, self.outputs, default_out = list_devices()
        tk.Label(top, text="Listen to", bg=BG, fg=MUTED).grid(row=0, column=0, sticky="w", **pad)
        tk.Label(top, text="Play on", bg=BG, fg=MUTED).grid(row=1, column=0, sticky="w", **pad)
        tk.Label(top, text="Delay", bg=BG, fg=MUTED).grid(row=2, column=0, sticky="w", **pad)
        self.in_var = tk.StringVar()
        self.out_var = tk.StringVar()
        self.lat_var = tk.StringVar()
        self.in_box = ttk.Combobox(top, textvariable=self.in_var, state="readonly", width=42,
                                   values=[n for _, n in self.inputs])
        self.out_box = ttk.Combobox(top, textvariable=self.out_var, state="readonly", width=42,
                                    values=[n for _, n in self.outputs])
        self.lat_box = ttk.Combobox(top, textvariable=self.lat_var, state="readonly", width=42,
                                    values=list(LATENCY_PRESETS))
        self.in_box.grid(row=0, column=1, **pad)
        self.out_box.grid(row=1, column=1, **pad)
        self.lat_box.grid(row=2, column=1, **pad)

        in_names = [n for _, n in self.inputs]
        out_names = [n for _, n in self.outputs]
        s_in = self.settings.get("input")
        s_out = self.settings.get("output")
        self.in_var.set(s_in if s_in in in_names else
                        next((n for n in in_names if "CABLE Output" in n),
                             in_names[0] if in_names else ""))
        self.out_var.set(s_out if s_out in out_names else
                         (default_out if default_out in out_names else
                          (out_names[0] if out_names else "")))
        self.lat_var.set(self.settings.get("latency") if self.settings.get("latency") in LATENCY_PRESETS
                         else "Normal (about 5 s)")

        self.start_btn = tk.Button(top, text="Start", width=10, command=self.toggle,
                                   bg=ACCENT, fg="#111", activebackground="#f0b84e",
                                   relief="flat", font=("Segoe UI", 11, "bold"))
        self.start_btn.grid(row=0, column=2, rowspan=3, padx=10, sticky="ns", pady=4)

        # Stem rows
        mid = tk.Frame(root, bg=PANEL)
        mid.pack(fill="x", padx=14, pady=8)
        self.on_vars, self.vol_vars, self.toggles = {}, {}, {}
        saved_on = self.settings.get("on", {})
        saved_vol = self.settings.get("volume", {})
        for r, (name, label, key) in enumerate(STEMS):
            on = tk.BooleanVar(value=saved_on.get(name, True))
            vol = tk.DoubleVar(value=saved_vol.get(name, 100.0))
            self.on_vars[name], self.vol_vars[name] = on, vol
            b = tk.Checkbutton(mid, text=f"{label}", variable=on, indicatoron=False,
                               width=10, font=("Segoe UI", 11, "bold"), relief="flat",
                               bg=OFF, fg=FG, selectcolor=ACCENT, activebackground=OFF,
                               command=self.update_gains)
            b.grid(row=r, column=0, padx=(10, 8), pady=5)
            self.toggles[name] = b
            ttk.Scale(mid, from_=0, to=150, variable=vol, length=240,
                      command=lambda _v: self.update_gains()).grid(row=r, column=1, padx=6)
            tk.Button(mid, text="Solo", width=5, relief="flat", bg=OFF, fg=FG,
                      activebackground=ACCENT,
                      command=lambda n=name: self.solo(n)).grid(row=r, column=2, padx=(6, 10))
            tk.Label(mid, text=key, bg=PANEL, fg=MUTED).grid(row=r, column=3, padx=(0, 10))
        mid.grid_columnconfigure(1, weight=1)

        bottom = tk.Frame(root, bg=BG)
        bottom.pack(fill="x", padx=14)
        for text, cmd in (("All", self.all_on), ("None", self.all_off)):
            tk.Button(bottom, text=text, width=8, relief="flat", bg=OFF, fg=FG,
                      activebackground=ACCENT, command=cmd).pack(side="left", padx=(0, 8))
        self.orig_var = tk.BooleanVar(value=False)
        tk.Checkbutton(bottom, text="Original", variable=self.orig_var, indicatoron=False,
                       width=10, relief="flat", bg=OFF, fg=FG, selectcolor=ACCENT,
                       activebackground=OFF, command=self.update_gains).pack(side="right")

        self.status = tk.StringVar(value="Press Start. Play your music to “CABLE Input”.")
        tk.Label(root, textvariable=self.status, bg=BG, fg=MUTED, anchor="w",
                 justify="left", wraplength=520).pack(fill="x", padx=14, pady=(10, 12))

        for name, _, key in STEMS:
            root.bind(key, lambda e, n=name: self._key_toggle(n))
        root.bind("a", lambda e: self.all_on())
        root.bind("o", lambda e: (self.orig_var.set(not self.orig_var.get()), self.update_gains()))
        root.protocol("WM_DELETE_WINDOW", self.close)

        self.update_gains()
        self.root.after(500, self.poll)

    # -- settings ---------------------------------------------------------------
    def _load_settings(self):
        try:
            with open(SETTINGS_FILE, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def _save_settings(self):
        data = {
            "input": self.in_var.get(),
            "output": self.out_var.get(),
            "latency": self.lat_var.get(),
            "on": {n: v.get() for n, v in self.on_vars.items()},
            "volume": {n: round(v.get(), 1) for n, v in self.vol_vars.items()},
        }
        try:
            os.makedirs(SETTINGS_DIR, exist_ok=True)
            with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
        except OSError:
            pass

    # -- stem controls -----------------------------------------------------------
    def update_gains(self):
        g = np.zeros(len(STEMS) + 1, np.float32)
        if self.orig_var.get():
            g[-1] = 1.0
        else:
            for i, (name, _, _) in enumerate(STEMS):
                if self.on_vars[name].get():
                    g[i] = self.vol_vars[name].get() / 100.0
        self.engine.set_gains(g)

    def _key_toggle(self, name):
        self.on_vars[name].set(not self.on_vars[name].get())
        self.update_gains()

    def solo(self, name):
        only_this = all(v.get() == (n == name) for n, v in self.on_vars.items())
        for n, v in self.on_vars.items():
            v.set(True if only_this else n == name)
        self.orig_var.set(False)
        self.update_gains()

    def all_on(self):
        for v in self.on_vars.values():
            v.set(True)
        self.orig_var.set(False)
        self.update_gains()

    def all_off(self):
        for v in self.on_vars.values():
            v.set(False)
        self.orig_var.set(False)
        self.update_gains()

    # -- start / stop -------------------------------------------------------------
    def toggle(self):
        if self.engine.running:
            self.engine.stop()
            self.start_btn.config(text="Start")
            self.status.set("Stopped.")
            return
        in_idx = next((i for i, n in self.inputs if n == self.in_var.get()), None)
        out_idx = next((i for i, n in self.outputs if n == self.out_var.get()), None)
        if in_idx is None or out_idx is None:
            messagebox.showerror(APP_NAME, "Choose where to listen and where to play.")
            return
        if "CABLE" in self.out_var.get():
            if not messagebox.askyesno(APP_NAME, "“Play on” is the virtual cable, so you won't "
                                       "hear anything (and it may feed back). Start anyway?"):
                return
        self._save_settings()
        self.start_btn.config(state="disabled")
        hop = LATENCY_PRESETS[self.lat_var.get()]

        def run():
            try:
                self.engine.load_model(lambda s: self.root.after(0, self.status.set, s))
                self.engine.start(in_idx, out_idx, hop)
                self.root.after(0, self._started)
            except Exception as e:
                log(traceback.format_exc())
                self.root.after(0, self._failed, f"{type(e).__name__}: {e}")

        threading.Thread(target=run, daemon=True).start()

    def _started(self):
        self.start_btn.config(state="normal", text="Stop")
        self.status.set("Listening…")

    def _failed(self, msg):
        self.start_btn.config(state="normal", text="Start")
        self.status.set("Could not start: " + msg)
        messagebox.showerror(APP_NAME, "Could not start:\n\n" + msg)

    def poll(self):
        e = self.engine
        if e.error:
            err, e.error = e.error, None
            e.stop()
            self.start_btn.config(text="Start")
            self.status.set("Stopped because of an error: " + err)
        elif e.running and self.start_btn["text"] == "Stop":
            dev = "graphics card" if e.device == "cuda" else "processor"
            load = int(e.load * 100)
            msg = f"Separating on the {dev} · load {load}%"
            if not e.primed and e.fifo.available() < e.prefill:
                msg += " · waiting for audio…"
            if load > 90 or e.skips:
                msg += "\nToo slow for this delay – choose a longer Delay and press Start again."
            self.status.set(msg)
        self.root.after(500, self.poll)

    def close(self):
        self._save_settings()
        self.engine.stop()
        self.root.destroy()


def main():
    root = tk.Tk()
    try:
        App(root)
    except Exception as e:
        log(traceback.format_exc())
        messagebox.showerror(APP_NAME, f"{type(e).__name__}: {e}")
        root.destroy()
        return
    root.mainloop()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        log(traceback.format_exc())
        raise
