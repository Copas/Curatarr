"""How fast the media share reads while someone watches.

Direct play hardly uses the processor or graphics card, so the playback
pause (adaptive.py), which watched only those, never stepped in for it: jobs
went on reading whole files from the media share however many people were
streaming from it. What a direct-play stream competes for is the share, so
each worker cycle while someone watches, a few megabytes are read from the
file being played, at a random place (so neither this machine's cache nor the
NAS's answers instead of its disks), and timed. When the share reads at less
than a few times what everyone's streams need, Curatarr's jobs pause.
"""

import mmap
import os
import random
import time
from datetime import timedelta

from . import db
from .models import MediaIdentity, MediaPart, utcnow

PROBE_BYTES = 4 * 1024 * 1024
HEADROOM = 4  # the share must read this many times faster than the streams need
RESUME_HEADROOM = 8  # and this many times to resume, so a pause doesn't flap
FLOOR_MBPS = 8.0  # below this it's slow, whatever's playing
UNKNOWN_BITRATE = 20_000_000  # a stream whose bitrate Jellyfin didn't say
_ALIGN = 4096


def need_mbps(sessions: list[dict]) -> float:
    """MB/s everyone's streams read from the share: each title's bitrate
    (a transcode reads its source too)."""
    total = 0
    for session in sessions:
        item = session.get("NowPlayingItem") or {}
        streams = [
            s.get("BitRate") or 0
            for s in item.get("MediaStreams") or []
            if s.get("Type") in ("Video", "Audio")
        ]
        total += item.get("Bitrate") or sum(streams) or UNKNOWN_BITRATE
    return total / 8 / 1_000_000


def _norm(item_id: str | None) -> str:
    return (item_id or "").replace("-", "").lower()


def playing_file(sessions: list[dict]) -> tuple[str, str] | None:
    """(this machine's path, title) of a file someone is playing that
    Curatarr knows, or None."""
    from .enrichment import local_path

    for session in sessions:
        item = session.get("NowPlayingItem") or {}
        wanted = _norm(item.get("Id"))
        if not wanted:
            continue
        for part, media in (
            db.session.query(MediaPart, MediaIdentity)
            .join(MediaIdentity, MediaPart.media_identity_id == MediaIdentity.id)
            .filter(MediaPart.file_path.isnot(None))
            .filter(
                (MediaPart.jellyfin_id.in_([wanted, item.get("Id")]))
                | (
                    MediaIdentity.jellyfin_id.in_([wanted, item.get("Id")])
                    & (MediaPart.kind == "movie_file")
                )
            )
            .limit(1)
        ):
            path = local_path(part.file_path)
            if path and os.path.isfile(path):
                return path, item.get("Name") or media.title
    return None


def _read(path: str, offset: int, size: int) -> int:
    """Read ``size`` bytes at ``offset`` past this machine's cache (O_DIRECT,
    or else asking it to drop them first); returns the bytes read."""
    direct = getattr(os, "O_DIRECT", 0)
    try:
        fd = os.open(path, os.O_RDONLY | direct)
    except OSError:
        fd, direct = os.open(path, os.O_RDONLY), 0
    try:
        if not direct:
            os.posix_fadvise(fd, offset, size, os.POSIX_FADV_DONTNEED)
            return len(os.pread(fd, size, offset))
        buffer = mmap.mmap(-1, size)  # page-aligned, as O_DIRECT needs
        try:
            os.lseek(fd, offset, os.SEEK_SET)
            return os.readv(fd, [buffer])
        finally:
            buffer.close()
    finally:
        os.close(fd)


def probe(path: str, rng=random) -> float | None:
    """MB/s read from ``path`` at a random place, or None when it can't be read."""
    try:
        size = os.path.getsize(path)
        if size < PROBE_BYTES * 2:
            return None
        offset = rng.randrange(0, size - PROBE_BYTES) // _ALIGN * _ALIGN
        started = time.monotonic()
        read = _read(path, offset, PROBE_BYTES)
        elapsed = time.monotonic() - started
    except OSError:
        return None
    if read <= 0:
        return None
    return read / max(elapsed, 1e-6) / 1_000_000


def slow(speed: float | None, need: float, paused: bool = False) -> bool:
    """Whether the share is too slow to leave room for jobs: under HEADROOM
    times what the streams need (RESUME_HEADROOM while already paused)."""
    if speed is None:
        return False
    times = RESUME_HEADROOM if paused else HEADROOM
    return speed < max(FLOOR_MBPS, need * times)


KEY = "share_speed"
KEEP_SLOWEST = timedelta(days=7)


def measure(
    sessions: list[dict], paused: bool, now=None
) -> tuple[float | None, float, bool]:
    """While someone watches: (MB/s read, MB/s the streams need, too slow),
    noted for Overview (the latest reading and the week's slowest)."""
    from .services import _as_datetime, set_setting, setting, watching

    playing = [s for s in sessions if watching(s)]
    if not playing:
        return None, 0.0, False
    need = need_mbps(playing)
    found = playing_file(playing)
    if not found:
        return None, need, False
    path, title = found
    speed = probe(path)
    if speed is None:
        return None, need, False
    too_slow = slow(speed, need, paused)
    now = now or utcnow()
    reading = {
        "at": now.isoformat(),
        "mbps": round(speed, 1),
        "need": round(need, 2),
        "title": title,
        "slow": too_slow,
    }
    state = dict(setting(KEY, {}) or {})
    slowest = state.get("slowest")
    if (
        not slowest
        or speed <= slowest.get("mbps", 0)
        or now - (_as_datetime(slowest.get("at")) or now) > KEEP_SLOWEST
    ):
        state["slowest"] = reading
    state["last"] = reading
    set_setting(KEY, state)
    return speed, need, too_slow
