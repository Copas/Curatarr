"""Curatarr's own subtitle files, given back the names Curatarr gave them.

Curatarr's subtitles are named ``<video>.en.Curatarr.srt``. When Sonarr or
Radarr renames one file, it also renames every subtitle file it knows of for
that show or film, putting the language last: ``<video>.Curatarr.en.srt``.
Curatarr then no longer knows its own file, takes it for one from elsewhere,
and can't improve or remove it. When two copies of an episode were around, one
copy's subtitles even end up on the other's ("<video>.Curatarr - 2.en.srt").

What Curatarr wrote is remembered by its contents (subtitle_fingerprint), so
a renamed file is known by those, never by its name alone. Files are looked at
a few seconds' worth at a time, and the whole library every few hours.
"""

import os
import time
from datetime import timedelta
from pathlib import Path

from . import db
from .models import ChapterState, MediaPart, utcnow

KEY = "own_subtitles_sweep"
RUN_SECONDS = 3
BATCH = 500
REST = timedelta(hours=6)


def _rows():
    return (
        db.session.query(ChapterState, MediaPart)
        .join(MediaPart, ChapterState.media_part_id == MediaPart.id)
        .filter(
            ChapterState.subtitle_fingerprint.isnot(None),
            ChapterState.job_state == "idle",
            MediaPart.has_file.is_(True),
            MediaPart.file_path.isnot(None),
        )
    )


def _belongs_elsewhere(candidate, video) -> bool:
    """Whether it's named, properly, after another video that's there."""
    from .subtitles import GENERATED_SUFFIX

    if not candidate.name.endswith(GENERATED_SUFFIX):
        return False
    stem = candidate.name.removesuffix(GENERATED_SUFFIX)
    return stem != video.stem and any(
        p.stem == stem and p.suffix != ".srt" and p.is_file()
        for p in candidate.parent.iterdir()
    )


def put_back(state, part) -> bool:
    """Rename one video's generated subtitles back, if they were renamed."""
    from .enrichment import _ours, _refresh_jellyfin, local_path
    from .subtitles import generated_path

    path = local_path(part.file_path)
    if not path or not os.path.isfile(path):
        return False
    video, target = Path(path), generated_path(path)
    if target.exists():
        return False
    folders = [video.parent]
    if state.subtitle_path and Path(state.subtitle_path).parent != video.parent:
        folders.append(Path(state.subtitle_path).parent)  # moved with the video
    for folder in folders:
        if not folder.is_dir():
            continue
        for candidate in sorted(folder.glob("*.Curatarr*.srt")):
            if not _ours(state, candidate) or _belongs_elsewhere(candidate, video):
                continue
            os.rename(candidate, target)
            state.subtitle_path = str(target)
            db.session.commit()
            _refresh_jellyfin(part, part.media)
            return True
    return False


def put_back_all(media_id) -> int:
    """One show's or film's, right after Curatarr had one of its files renamed."""
    count = 0
    for state, part in _rows().filter(ChapterState.media_identity_id == media_id):
        try:
            count += put_back(state, part)
        except OSError:
            continue
    return count


def sweep(now=None) -> int:
    """Returns how many were given their name back."""
    from .services import _as_datetime, set_setting, setting

    now = now or utcnow()
    progress = dict(setting(KEY, {}) or {})
    finished = _as_datetime(progress.get("finished_at"))
    if finished and now - finished < REST:
        return 0
    query = _rows()
    if progress.get("after"):
        query = query.filter(ChapterState.id > progress["after"])
    rows = query.order_by(ChapterState.id).limit(BATCH).all()
    count, started, done = 0, time.monotonic(), len(rows) < BATCH
    after = progress.get("after")
    for state, part in rows:
        if time.monotonic() - started > RUN_SECONDS:
            done = False
            break
        after = state.id
        try:
            count += put_back(state, part)
        except OSError:
            continue
    set_setting(KEY, {"finished_at": now.isoformat()} if done else {"after": after})
    db.session.commit()
    return count
