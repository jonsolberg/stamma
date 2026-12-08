"""
Stämma – what is playing now, from Windows' media controls (the same information as the
volume overlay shows for Spotify, YouTube in a browser, and most music players).

Used to name recordings after the song and to split Auto recordings when the song changes.
Everything here is optional: without the winrt packages, or on other systems, it does nothing.

Copyright (C) 2026 Jon Solberg – GPL v3 or later, see LICENSE.
"""

import asyncio
import threading
import time


class NowPlaying:
    POLL = 0.5  # seconds

    def __init__(self, log=print):
        self.log = log
        self.available = False
        self.history = []  # (time.monotonic() when it started, key, artist, title)
        self._stop = False
        try:
            from winrt.windows.media.control import (  # noqa: F401
                GlobalSystemMediaTransportControlsSessionManager as _M)
        except Exception:
            return
        self.available = True
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        self._stop = True

    def _run(self):
        try:
            asyncio.run(self._loop())
        except Exception as e:
            self.log(f"Now playing stopped: {type(e).__name__}: {e}")

    async def _loop(self):
        from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as M
        mgr = await M.request_async()
        while not self._stop:
            try:
                s = mgr.get_current_session()
                if s is not None:
                    p = await s.try_get_media_properties_async()
                    artist, title = (p.artist or "").strip(), (p.title or "").strip()
                    album = (p.album_title or "").strip()
                    album_artist = (p.album_artist or "").strip() or artist
                    key = (s.source_app_user_model_id or "", artist, title)
                    if title and (not self.history or self.history[-1][1] != key):
                        self.history = (self.history + [(time.monotonic(), key, artist, title,
                                                         album, album_artist)])[-20:]
            except Exception:
                pass
            await asyncio.sleep(self.POLL)

    def at(self, when):
        """(key, artist, title, album, album artist) of what was playing at
        time.monotonic() `when`, or None."""
        found = None
        for t, *info in self.history:
            if t <= when:
                found = tuple(info)
        return found

    def changes_between(self, t0, t1):
        """Times when the song changed between t0 and t1."""
        return [h[0] for h in self.history if t0 < h[0] <= t1]
