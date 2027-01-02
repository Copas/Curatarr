"""Shrink a show: swap a season's big files for much smaller copies.

The seasons chosen are looked up one at a time. A season search brings back
whole seasons and single episodes alike: a whole season half the size or
smaller is used when there is one, otherwise the best small copy of each
episode. The same picture is asked for (1080p for anything bigger), in no
language the file here hasn't, and nothing Sonarr would refuse for any reason
but the file already here.

Unlike a film's (shrink.py), the big files stay until the small ones have
finished downloading. Sonarr doesn't import a copy that ranks no better than
the one it has, so Curatarr asks it to (Manual Import, as for a picked copy),
and only that replaces a file. Episodes that never get a small copy keep the
one they have.
"""

import logging
from datetime import timedelta

from . import db
from .better_copy import GONE_WITH_THE_FILE, SPLIT
from .integrations import IntegrationError
from .models import MediaIdentity, utcnow
from .pick_copy import _plain
from .shrink import MAX_RATIO, _height

KEY = "shrink_seasons"  # {"<media id>:<season>": {...}}
MIN_BYTES = 2 * 1024**3  # a smaller season isn't worth it
TOO_SMALL = 0.08  # of the file here: a sample, or a phone copy
AT_ONCE = 30  # downloads under way before another season is looked up
GONE_FOR = timedelta(hours=2)  # not in the queue, and not here either
IMPORT_WITHIN = timedelta(hours=3)  # a whole season to a network share
LAST_DAYS = timedelta(days=30)  # how long a result is shown


def _all() -> dict:
    from .services import setting

    return dict(setting(KEY, {}) or {})


def _save(key, entry) -> None:
    from .services import set_setting

    stored = _all()  # as it is now: a page may have changed another season
    if entry is None:
        stored.pop(key, None)
    else:
        stored[key] = {k: v for k, v in entry.items() if v is not None}
    set_setting(KEY, stored)


def _key(media, season) -> str:
    return f"{media.id}:{season}"


def _busy(entry) -> bool:
    return bool(entry and (entry.get("requested") or entry.get("copies")))


def names() -> set[str]:
    """Downloads on their way: failed_downloads.py leaves them alone."""
    return {
        _plain(copy["title"])
        for entry in _all().values()
        for copy in entry.get("copies") or []
        if not copy.get("over")
    }


def _files(media) -> dict[int, list]:
    """Episodes with a file, by season."""
    seasons = {}
    for part in media.parts:
        if (
            part.kind == "episode"
            and part.has_file
            and part.arr_file_id
            and part.sonarr_episode_id
        ):
            seasons.setdefault(part.season_number or 0, []).append(part)
    return seasons


def _size(parts) -> int:
    """Two episodes can share a file: it's counted once."""
    return sum({p.arr_file_id: p.size_bytes or 0 for p in parts}.values())


def _wanted(media, season) -> list:
    """The season's episodes to shrink: not those marked Never compress, nor
    ones a copy was picked for."""
    from . import pick_copy
    from .flags import protected_parts

    kept = {p.id for p in protected_parts() if p.media_identity_id == media.id}
    return [
        p
        for p in _files(media).get(season, [])
        if p.id not in kept and not pick_copy.waiting(media, p)
    ]


def seasons(media) -> list[dict]:
    """Every season with files, newest first, for the page."""
    stored, rows = _all(), []
    for number, parts in sorted(_files(media).items(), reverse=True):
        entry = stored.get(_key(media, number))
        size = _size(parts)
        rows.append(
            {
                "number": number,
                "episodes": len(parts),
                "size": size,
                "each": size // len(parts),
                "entry": entry,
                "busy": _busy(entry),
                "can": size >= MIN_BYTES and not _busy(entry),
            }
        )
    return rows


def offered(media) -> bool:
    return (
        media.media_type == "series"
        and media.sonarr_id is not None
        and any(_size(parts) >= MIN_BYTES for parts in _files(media).values())
    )


def under_way(media) -> int:
    """How many of the show's seasons are being shrunk."""
    return sum(
        1
        for key, entry in _all().items()
        if key.startswith(f"{media.id}:") and _busy(entry)
    )


def request(media, numbers, who=None, *, lower=False) -> str:
    """``lower``: a 720p copy will do for an episode with no other small one."""
    from .services import audit, resolved_policy

    if media.media_type != "series" or not media.sonarr_id:
        raise ValueError("Sonarr doesn't have this show")
    if resolved_policy(media)[0]["dry_run"]:
        raise ValueError(
            "Curatarr isn't allowed to delete files here, so it won't replace any"
        )
    allowed = [r["number"] for r in seasons(media) if r["can"]]
    chosen = [n for n in allowed if n in set(numbers)]
    if not chosen:
        raise ValueError("Tick at least one season that isn't being shrunk already")
    now = utcnow().isoformat()
    for number in sorted(chosen):
        _save(_key(media, number), {"requested": now, "lower": lower or None})
    what = _names(sorted(chosen))
    audit(
        "shrink_asked",
        media.id,
        f"{who or 'Someone'} asked for smaller copies of {what}.",
        f"shrink-asked:{media.id}:{now}",
        payload={"seasons": sorted(chosen), "by_person": True},
    )
    db.session.commit()
    return (
        f"Looking for smaller copies of {what}. What you have stays until each "
        "new copy is here."
    )


def _names(numbers) -> str:
    words = ["the specials"] if 0 in numbers else []
    rest = [str(n) for n in numbers if n]
    if rest:
        listed = " and ".join(filter(None, [", ".join(rest[:-1]), rest[-1]]))
        words.append(f"season{'' if len(rest) == 1 else 's'} {listed}")
    return " and ".join(words)


def stop(media, season) -> None:
    """Stop a season that's waiting its turn, or clear how it went. Once the
    downloads have started they're cancelled in Downloads."""
    entry = _all().get(_key(media, season))
    if entry and not entry.get("copies"):
        _save(_key(media, season), None)
        db.session.commit()


def _acceptable(release, size, height, languages, most) -> bool:
    """Whether a release is a small enough copy of files of ``size``."""
    if not size * TOO_SMALL <= (release.get("size") or 0) <= size * MAX_RATIO:
        return False
    if SPLIT.search(release.get("title") or ""):
        return False
    if _height(release) < min(height or most, most):
        return False
    if release.get("downloadAllowed") is False:
        return False
    spoken = {
        x.get("name")
        for x in release.get("languages") or []
        if x.get("name") not in {None, "Unknown"}
    }
    if spoken and languages and not spoken <= languages:
        return False  # a dubbed copy, whose dub may play first
    return all(
        any(gone in str(reason).lower() for gone in GONE_WITH_THE_FILE)
        for reason in release.get("rejections") or []
    )


def pick(releases, files, most=1080) -> list[tuple[dict, list]]:
    """What to download for ``files`` ([{"episodes": {number: Sonarr's id},
    "file", "size", "height", "languages"}]): [(release, files it replaces)].
    ``most``: the sharpest picture insisted on, for files that are sharper."""

    def best(found):
        # Highest picture, then the largest that still saves enough.
        return max(found, key=lambda r: (_height(r), r.get("size") or 0), default=None)

    if not files:
        return []
    every = {n for f in files for n in f["episodes"]}
    known = [f["height"] for f in files if f["height"]]
    shared = set.intersection(*(f["languages"] for f in files))
    whole = best(
        r
        for r in releases or []
        if len(every) > 1
        and set(r.get("mappedEpisodeNumbers") or []) == every
        and _acceptable(
            r, sum(f["size"] for f in files), max(known, default=0), shared, most
        )
    )
    if whole:
        return [(whole, files)]
    found = []
    for file in files:
        one = best(
            r
            for r in releases or []
            if not r.get("fullSeason")
            and set(r.get("mappedEpisodeNumbers") or []) == set(file["episodes"])
            and _acceptable(r, file["size"], file["height"], file["languages"], most)
        )
        if one:
            found.append((one, [file]))
    return found


def _described(sonarr, media, parts) -> list[dict]:
    """The files behind these episodes, as Sonarr has them now."""
    rows = {f["id"]: f for f in sonarr.episode_files(media.sonarr_id) or []}
    files, partly = {}, set()
    chosen = {p.sonarr_episode_id for p in parts}
    for episode in sonarr.episodes(media.sonarr_id) or []:
        file_id = episode.get("episodeFileId")
        if file_id not in rows:
            continue
        if episode["id"] not in chosen:
            partly.add(file_id)  # shared with an episode that must be kept
            continue
        row = rows[file_id]
        quality = ((row.get("quality") or {}).get("quality")) or {}
        file = files.setdefault(
            file_id,
            {
                "file": file_id,
                "episodes": {},
                "size": row.get("size") or 0,
                "height": quality.get("resolution") or 0,
                "languages": {
                    x.get("name")
                    for x in row.get("languages") or []
                    if x.get("name") not in {None, "Unknown"}
                },
            },
        )
        file["episodes"][episode["episodeNumber"]] = episode["id"]
    return [f for file_id, f in files.items() if file_id not in partly]


def _start(media, season) -> None:
    """Look a season up, and download what's small enough."""
    from .services import client, resolved_policy

    key, sonarr = _key(media, season), client("sonarr")
    if resolved_policy(media)[0]["dry_run"]:
        return  # switched on since: it waits
    parts = _wanted(media, season)
    db.session.commit()  # nothing held while the indexers are asked
    files = _described(sonarr, media, parts)
    releases = [
        r
        for r in (sonarr.season_releases(media.sonarr_id, season) if files else [])
        or []
        if r.get("mappedSeasonNumber", season) == season
    ]
    chosen = pick(releases, files)
    asked = _all().get(key) or {}
    if asked.get("lower"):
        found = {f["file"] for _release, replaced in chosen for f in replaced}
        chosen += pick(releases, [f for f in files if f["file"] not in found], 720)
    if not asked.get("requested"):
        return  # stopped meanwhile
    now = utcnow().isoformat()
    if not chosen:
        _save(key, {"no_smaller": now, "checked": len(releases)})
        db.session.commit()
        return
    copies = []
    # Saved before each is asked for: a crash halfway must not leave downloads
    # nobody follows up, nor ask for the same ones twice.
    for release, replaced in chosen:
        copies.append(
            {
                "title": release.get("title") or "",
                "size": release.get("size") or 0,
                # Sonarr's id of each episode, and of the file it has now
                "old": {
                    str(i): f["file"] for f in replaced for i in f["episodes"].values()
                },
                "was": sum(f["size"] for f in replaced),
            }
        )
        entry = {"at": now, "files": len(files), "copies": copies}
        _save(key, entry)
        db.session.commit()
        try:
            sonarr.grab(release)
        except IntegrationError as exc:
            db.session.rollback()
            logging.getLogger(__name__).info("Sonarr didn't take a copy: %s", exc)
            copies[-1]["over"] = "refused"
            _save(key, entry)
            db.session.commit()


# What Sonarr may say of a file that's imported anyway: that it's no better
# than the one here (it's smaller: that's the point), or that it knew the show
# only from having asked for the download, as Curatarr did.
EXPECTED = (*GONE_WITH_THE_FILE, "upgrade for existing", "matched to series by id")


def _expected(file) -> bool:
    reasons = [
        str(r.get("reason") if isinstance(r, dict) else r).lower()
        for r in file.get("rejections") or []
    ]
    return all(any(e in reason for e in EXPECTED) for reason in reasons)


def _import(sonarr, copy, row) -> bool:
    """Have Sonarr import the finished download. False when nothing in it can
    stand in for the files here.

    A special can be named like a whole season ("Show.S03.Christmas.Special"),
    and Sonarr then takes its one video for every episode. So a video only
    replaces several episodes when they share one file now.
    """
    wanted, files = {int(i) for i in copy["old"]}, []
    found = [
        f
        for f in sonarr.manual_import(row["downloadId"]) or []
        if "sample" not in str(f.get("path") or "").lower()
    ]
    for file in found:
        ids = {e["id"] for e in file.get("episodes") or []}
        if not ids and len(found) == 1:
            ids = wanted if len(wanted) == 1 else set()
        if not ids or not ids <= wanted or not _expected(file):
            continue
        if len({copy["old"][str(i)] for i in ids}) > 1:
            continue
        files.append(
            {
                "path": file["path"],
                "folderName": file.get("folderName"),
                "quality": file.get("quality"),
                "languages": file.get("languages") or [],
                "releaseGroup": file.get("releaseGroup"),
                "indexerFlags": file.get("indexerFlags") or 0,
                "downloadId": row["downloadId"],
                "seriesId": row.get("seriesId"),
                "episodeIds": sorted(ids),
                "releaseType": "seasonPack" if len(wanted) > 1 else "singleEpisode",
            }
        )
    if files:
        sonarr.command("ManualImport", importMode="auto", files=files)
    return bool(files)


def _follow_copy(sonarr, media, copy, now_files, queue) -> None:
    """See one download into place, noting how it went in ``copy``."""
    from .compat_audio import _playing
    from .services import _as_datetime

    left = [i for i, old in copy["old"].items() if now_files.get(int(i)) in (None, old)]
    if not left:
        copy["over"] = "here"
        return
    rows = [
        r
        for r in queue
        if r.get("seriesId") == media.sonarr_id
        and _plain(r.get("title")) == _plain(copy["title"])
    ]
    if copy.get("importing"):
        # The file is swapped a moment before Sonarr says so everywhere.
        if _as_datetime(copy["importing"]) + IMPORT_WITHIN < utcnow():
            copy["over"] = "not imported"
        elif not rows:
            _missing(copy)
        return
    if not rows:
        _missing(copy)
        return
    copy.pop("lost", None)
    if any(r.get("status") == "failed" for r in rows):
        copy["over"] = "failed"
        return
    ready = next(
        (
            r
            for r in rows
            if r.get("status") == "completed"
            and r.get("downloadId")
            and r.get("trackedDownloadStatus") == "warning"
        ),
        None,
    )
    if ready is None:
        return  # on its way, or being imported as usual
    ids = {int(i) for i in copy["old"]}
    if any(_playing(p) for p in media.parts if p.sonarr_episode_id in ids):
        return  # someone's watching one of them: once they've finished
    if _import(sonarr, copy, ready):
        copy["importing"] = utcnow().isoformat()
    else:
        copy["over"] = "not imported"


def _missing(copy) -> None:
    from .services import _as_datetime

    copy.setdefault("lost", utcnow().isoformat())
    if _as_datetime(copy["lost"]) + GONE_FOR < utcnow():
        copy["over"] = "never arrived"


def _follow(sonarr, media, season, entry, queue) -> None:
    from .services import _as_datetime, audit

    key = _key(media, season)
    if not any(not c.get("over") for c in entry["copies"]):
        pass  # the last was refused as it was asked for
    else:
        episodes = {e["id"]: e for e in sonarr.episodes(media.sonarr_id) or []}
        now_files = {i: e.get("episodeFileId") for i, e in episodes.items()}
        for copy in entry["copies"]:
            if copy.get("over"):
                continue
            _follow_copy(sonarr, media, copy, now_files, queue)
            if copy.get("over"):
                _keep(sonarr, media, copy, episodes)
        _save(key, entry)
        db.session.commit()
    if any(not c.get("over") for c in entry["copies"]):
        return
    # Every download is accounted for: say how it went.
    sizes = {f["id"]: f.get("size") or 0 for f in sonarr.episode_files(media.sonarr_id)}
    current = {
        e["id"]: e.get("episodeFileId") for e in sonarr.episodes(media.sonarr_id) or []
    }
    was = {}
    for copy in entry["copies"]:
        swapped = {
            old: current.get(int(i))
            for i, old in copy["old"].items()
            if current.get(int(i)) not in (None, old)
        }
        if swapped:
            share = copy["was"] / len(set(copy["old"].values()))
            for old, new in swapped.items():
                was[old] = (share, new)
    before = int(sum(size for size, _new in was.values()))
    after = sum(sizes.get(new, 0) for new in {n for _s, n in was.values()})
    now = utcnow().isoformat()
    result = {
        "done": now,
        "from": before,
        "to": after,
        "swapped": len(was),
        "files": entry["files"],
    }
    _save(key, result)
    if was:
        audit(
            "season_shrunk",
            media.id,
            f"Shrunk {_names([season])} from {before / 1024**3:.1f} GB to "
            f"{after / 1024**3:.1f} GB: {len(was)} of {entry['files']} files swapped "
            "for smaller copies.",
            f"season-shrunk:{key}:{entry['at']}",
            payload=result | {"began": _as_datetime(entry["at"]).isoformat()},
        )
    db.session.commit()


def _keep(sonarr, media, copy, episodes) -> None:
    """Stop Sonarr upgrading straight back to big copies."""
    arrived = [
        int(i)
        for i, old in copy["old"].items()
        if (episodes.get(int(i)) or {}).get("episodeFileId") not in (None, old)
        and episodes[int(i)].get("monitored")
    ]
    if not arrived:
        return
    profile_id = (sonarr.one_series(media.sonarr_id) or {}).get("qualityProfileId")
    profiles = {p["id"]: p for p in sonarr.quality_profiles() or []}
    if (profiles.get(profile_id) or {}).get("upgradeAllowed"):
        sonarr.set_episodes_monitored(arrived, False)


def sweep() -> int:
    """Worker cycle: follow what's downloading, then look one season up."""
    from .services import _as_datetime, client

    stored = _all()
    if not stored:
        return 0
    sonarr, queue, coming = client("sonarr"), None, 0
    waiting = []
    for key, entry in stored.items():
        media_id, season = key.rsplit(":", 1)
        media = db.session.get(MediaIdentity, media_id)
        ended = entry.get("done") or entry.get("no_smaller")
        if (
            media is None
            or not media.sonarr_id
            or (ended and _as_datetime(ended) + LAST_DAYS < utcnow())
        ):
            _save(key, None)
            db.session.commit()
            continue
        if entry.get("requested"):
            waiting.append((entry["requested"], int(season), media))
        elif entry.get("copies"):
            try:
                queue = sonarr.queue_records() if queue is None else queue
                _follow(sonarr, media, int(season), entry, queue)
            except IntegrationError as exc:
                db.session.rollback()  # looked at again next time
                logging.getLogger(__name__).info("Shrinking %s waits: %s", key, exc)
                if exc.status_code == 404:  # removed from Sonarr since
                    _save(key, None)
                    db.session.commit()
            coming += sum(
                1
                for c in (_all().get(key) or {}).get("copies") or []
                if not c.get("over")
            )
    if waiting and coming < AT_ONCE:
        _asked, season, media = min(waiting, key=lambda w: w[:2])
        try:
            _start(media, season)
        except IntegrationError as exc:
            db.session.rollback()  # tried again next time
            logging.getLogger(__name__).info("Shrinking waits: %s", exc)
    return len(stored)
