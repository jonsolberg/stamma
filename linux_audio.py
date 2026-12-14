"""Stämma – listening to an app on Linux (PipeWire or PulseAudio).

On Windows the music goes to VB-CABLE. On Linux no extra driver is needed: Stämma makes a
silent sound card of its own (a "null sink" called Stämma), moves the app you pick into it,
listens to it and plays the parts on your real speakers or headphones. When Stämma stops,
the app goes back to where it was playing before.

Everything goes through `pactl`, which Ubuntu has with both PipeWire and PulseAudio.
Copyright (C) 2026 Jon Solberg – GPL v3.
"""
import os
import re
import shutil
import subprocess
import sys
import threading

SINK = "stamma"
MONITOR = SINK + ".monitor"
ANY_APP = "Apps sent to Stämma"   # the listen-to choice when you route apps yourself


def system_env(**extra):
    """The environment for the system's own programs (pactl, sound settings). The packaged app
    points LD_LIBRARY_PATH at its own libraries, which the system's programs must not load."""
    env = dict(os.environ)
    if getattr(sys, "frozen", False):
        orig = env.pop("LD_LIBRARY_PATH_ORIG", None)
        if orig:
            env["LD_LIBRARY_PATH"] = orig
        else:
            env.pop("LD_LIBRARY_PATH", None)
        for k in ("QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH", "QML2_IMPORT_PATH", "PYTHONPATH", "PYTHONHOME"):
            env.pop(k, None)
    env.update(extra)
    return env


def _pactl(*args, check=False):
    r = subprocess.run(["pactl", *args], capture_output=True, env=system_env(LC_ALL="C"), timeout=10)
    r.stdout = r.stdout.decode("utf-8", "replace")
    r.stderr = r.stderr.decode("utf-8", "replace")
    if check and r.returncode != 0:
        raise RuntimeError(f"pactl {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout


def available():
    """True on Linux with a running PipeWire or PulseAudio server."""
    if not shutil.which("pactl"):
        return False
    try:
        return "Server Name" in _pactl("info")
    except Exception:
        return False


def _blocks(text, head):
    """Split `pactl list ...` output into (number, {key: value}, {property: value})."""
    out = []
    for part in re.split(rf"^{head} #", text, flags=re.M)[1:]:
        lines = part.splitlines()
        num = int(lines[0].strip())
        keys, props, in_props = {}, {}, False
        for line in lines[1:]:
            s = line.strip()
            if s == "Properties:":
                in_props = True
                continue
            if in_props and line.startswith("\t\t") and " = " in s:
                k, v = s.split(" = ", 1)
                props[k] = v.strip().strip('"')
                continue
            if line.startswith("\t") and not line.startswith("\t\t") and ":" in s:
                in_props = False
                k, v = s.split(":", 1)
                keys[k.strip()] = v.strip()
        out.append((num, keys, props))
    return out


def sinks():
    """The real outputs: [(name, description)], without Stämma's own."""
    out = []
    for _, keys, _ in _blocks(_pactl("list", "sinks"), "Sink"):
        name = keys.get("Name", "")
        if name and name != SINK:
            out.append((name, keys.get("Description", name)))
    return out


def default_sink():
    try:
        name = _pactl("get-default-sink").strip()
        if name and not name.startswith("@"):
            return name
    except Exception:
        pass
    m = re.search(r"^Default Sink:\s*(\S+)", _pactl("info"), re.M)
    return m.group(1) if m and not m.group(1).startswith("@") else None


def _sink_index(name):
    for line in _pactl("list", "short", "sinks").splitlines():
        f = line.split("\t")
        if len(f) > 1 and f[1] == name:
            return f[0]
    return None


def _app_name(props):
    return (props.get("application.name") or props.get("application.process.binary")
            or props.get("media.name") or "?")


def playing_apps():
    """Apps with sound right now: [(app name, [sink-input numbers], sink index)] – never Stämma itself."""
    me = str(os.getpid())
    apps = {}
    for num, keys, props in _blocks(_pactl("list", "sink-inputs"), "Sink Input"):
        if props.get("application.process.id") == me:
            continue
        name = _app_name(props)
        if name.lower().startswith(("stämma", "stamma")):
            continue
        apps.setdefault(name, []).append((num, keys.get("Sink", "")))
    return [(n, [i for i, _ in v], v[0][1]) for n, v in sorted(apps.items(), key=lambda x: x[0].lower())]


def ensure_sink():
    """Make Stämma's own silent output if it is not there yet."""
    if _sink_index(SINK) is None:
        _pactl("load-module", "module-null-sink", f"sink_name={SINK}",
               "sink_properties=device.description=Stämma", check=True)
    return MONITOR


def remove_sink():
    """Send everything in Stämma's output back to the normal output and remove it."""
    try:
        idx = _sink_index(SINK)
        if idx is None:
            return
        back = default_sink()
        if back == SINK:
            back = next((n for n, _ in sinks()), None)
        for num, keys, _ in _blocks(_pactl("list", "sink-inputs"), "Sink Input"):
            if keys.get("Sink") == idx and back:
                _pactl("move-sink-input", str(num), back)
        for line in _pactl("list", "short", "modules").splitlines():
            if "module-null-sink" in line and f"sink_name={SINK}" in line:
                _pactl("unload-module", line.split("\t")[0])
    except Exception:
        pass


class Router:
    """While Stämma listens: keeps the chosen app in Stämma's output (also new tabs or
    streams it opens), and moves it back where it was when stopped."""

    def __init__(self, app, log=print):
        self.app, self.log = app, log
        self.home = {}            # sink-input number -> the sink it came from
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        ensure_sink()
        if self.app and self.app != ANY_APP:
            self._move_in()
            self._thread = threading.Thread(target=self._watch, daemon=True)
            self._thread.start()

    def _move_in(self):
        idx = _sink_index(SINK)
        names = {i: n for i, n in ((l.split("\t")[0], l.split("\t")[1])
                                   for l in _pactl("list", "short", "sinks").splitlines() if "\t" in l)}
        for name, nums, _ in playing_apps():
            if name != self.app:
                continue
            for num, keys, _ in _blocks(_pactl("list", "sink-inputs"), "Sink Input"):
                if num in nums and keys.get("Sink") != idx:
                    self.home.setdefault(num, names.get(keys.get("Sink")))
                    _pactl("move-sink-input", str(num), SINK)

    def _watch(self):
        while not self._stop.wait(1.5):
            try:
                self._move_in()
            except Exception as e:
                self.log(f"linux audio: {e}")

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)
        fallback = default_sink()
        live = {n for n, _, _ in _blocks(_pactl("list", "sink-inputs"), "Sink Input")}
        for num, home in self.home.items():
            if num in live:
                _pactl("move-sink-input", str(num), home or fallback)
        self.home.clear()


def use_devices(source=None, sink=None):
    """Which source/sink the next stream on PortAudio's "pulse" device opens."""
    for key, val in (("PULSE_SOURCE", source), ("PULSE_SINK", sink)):
        if val:
            os.environ[key] = val
        else:
            os.environ.pop(key, None)
