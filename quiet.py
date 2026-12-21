"""
Stämma – no console windows flashing up on Windows.

Some of the libraries Stämma uses start small command-line programs in the background while they
load (to look up a version or a graphics card). From a program without a console of its own, as
Stämma is, Windows shows each of them in a terminal window for a moment. Imported first: every
program started from here on is started without a window, and its name is kept, for the log.

Copyright (C) 2026 Jon Solberg. GNU GPL v3 or later; see LICENSE.
"""
import subprocess
import sys

started = []  # the programs started in the background, by name (for the log)

if sys.platform == "win32":
    _Popen = subprocess.Popen

    class _QuietPopen(_Popen):
        def __init__(self, args, *a, **k):
            k["creationflags"] = k.get("creationflags", 0) | subprocess.CREATE_NO_WINDOW
            try:
                name = args if isinstance(args, str) else " ".join(str(x) for x in list(args)[:2])
                started.append(name[:80])
            except Exception:
                pass
            super().__init__(args, *a, **k)

    subprocess.Popen = _QuietPopen
