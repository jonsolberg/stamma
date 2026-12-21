"""
Stämma – no console windows flashing up on Windows.

Some of the libraries Stämma uses start small command-line programs in the background (to look up
a version or a graphics card, or to compile for it). From a program without a console of its own,
as Stämma is, Windows shows each of them in a terminal window for a moment. Imported first: every
program started from here on is started without a window, and noted in the log with the library
that started it.

Copyright (C) 2026 Jon Solberg. GNU GPL v3 or later; see LICENSE.
"""
import os
import sys
import time
import traceback

started = []  # the programs started in the background, by name

if sys.platform == "win32":
    import _winapi
    import subprocess

    NO_WINDOW = 0x08000000      # CREATE_NO_WINDOW
    NEW_CONSOLE = 0x00000010    # CREATE_NEW_CONSOLE (would win over NO_WINDOW)
    DETACHED = 0x00000008       # DETACHED_PROCESS (can't be combined with NO_WINDOW)
    _LOG = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "Stamma", "stamma.log")
    _skip = ("subprocess.py", "quiet.py", "popen_spawn_win32.py", "context.py", "process.py")

    def _note(cmd):
        try:
            name = cmd if isinstance(cmd, str) else " ".join(str(x) for x in cmd)
            name = " ".join(name.split())[:160]
            who = [f"{os.path.basename(f.filename)}:{f.lineno}" for f in traceback.extract_stack()[:-2]
                   if os.path.basename(f.filename) not in _skip][-4:]
            started.append(name)
            with open(_LOG, "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + f"Started without a window: {name}  (from {' > '.join(who)})\n")
        except Exception:
            pass

    _CreateProcess = _winapi.CreateProcess

    def _quiet_create(app, cmd, pattrs, tattrs, inherit, flags, *rest):
        _note(cmd if cmd is not None else app)
        if not flags & DETACHED:
            flags = (flags & ~NEW_CONSOLE) | NO_WINDOW
        return _CreateProcess(app, cmd, pattrs, tattrs, inherit, flags, *rest)

    _winapi.CreateProcess = _quiet_create  # under subprocess and multiprocessing alike

    def _system(cmd):  # os.system would open cmd.exe in a window
        return subprocess.call(cmd, shell=True)

    os.system = _system
