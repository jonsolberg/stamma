"""
Stämma – what is playing now, from Windows' media controls (the same information as the
volume overlay shows for Spotify, YouTube in a browser, and most music players), or on Linux
from MPRIS over D-Bus (what the media controls in the top bar show).

Used to name recordings after the song and to split Auto recordings when the song changes.
Everything here is optional: without winrt (Windows) or jeepney (Linux) it does nothing.

Copyright (C) 2026 Jon Solberg – GPL v3 or later, see LICENSE.
"""

import asyncio
import sys
import threading
import time


class NowPlaying:
    POLL = 0.5  # seconds

    def __init__(self, log=print):
        self.log = log
        self.available = False
        self.history = []  # (time.monotonic() when it started, key, artist, title)
        self._stop = False
        if sys.platform.startswith("linux"):
            try:
                import jeepney  # noqa: F401
                from jeepney.io.blocking import open_dbus_connection
                self._conn = open_dbus_connection(bus="SESSION")
            except Exception:
                return
            self.available = True
            threading.Thread(target=self._run_mpris, daemon=True).start()
            return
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

    def _note(self, key, artist, title, album, album_artist):
        if title and (not self.history or self.history[-1][1] != key):
            self.history = (self.history + [(time.monotonic(), key, artist, title,
                                             album, album_artist)])[-20:]

    def now_mpris(self):
        """(player, artist, title, album, album artist) of the MPRIS player that is playing."""
        from jeepney import DBusAddress, Properties, new_method_call
        bus = DBusAddress("/org/freedesktop/DBus", bus_name="org.freedesktop.DBus",
                          interface="org.freedesktop.DBus")
        names = self._conn.send_and_get_reply(new_method_call(bus, "ListNames"), timeout=2).body[0]
        for name in sorted(n for n in names if n.startswith("org.mpris.MediaPlayer2.")):
            addr = DBusAddress("/org/mpris/MediaPlayer2", bus_name=name,
                               interface="org.mpris.MediaPlayer2.Player")
            try:
                status = self._conn.send_and_get_reply(Properties(addr).get("PlaybackStatus"),
                                                       timeout=2).body[0][1]
                if status != "Playing":
                    continue
                meta = self._conn.send_and_get_reply(Properties(addr).get("Metadata"),
                                                     timeout=2).body[0][1]
            except Exception:
                continue
            val = lambda k, d="": meta.get(k, ("", d))[1]
            one = lambda v: (", ".join(v) if isinstance(v, (list, tuple)) else (v or "")).strip()
            artist = one(val("xesam:artist", []))
            return (name, artist, one(val("xesam:title")), one(val("xesam:album")),
                    one(val("xesam:albumArtist", [])) or artist)
        return None

    def _run_mpris(self):
        while not self._stop:
            try:
                now = self.now_mpris()
                if now:
                    name, artist, title, album, album_artist = now
                    self._note((name, artist, title), artist, title, album, album_artist)
            except Exception:
                pass
            time.sleep(self.POLL)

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
