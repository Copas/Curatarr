"""Library → Downloads: what Sonarr and Radarr are fetching, and what's due.

Read from their queues each time the page asks; nothing is kept here. A
download that finished but couldn't be imported is failed_downloads' business,
which this hands over to.
"""

import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from functools import partial

from flask import current_app

from . import db
from .integrations import IntegrationError
from .models import MediaIdentity, utcnow

APPS = {"sonarr": "Sonarr", "radarr": "Radarr"}
AHEAD = timedelta(days=7)
SETTLE = 5  # tries, a second apart, for a removed download to leave the queue

STATES = {
    "importing": "Being added to the library",
    "importPending": "Downloaded, waiting to be added",
    "importBlocked": "Downloaded, but couldn't be added",
    "failedPending": "Failed",
    "failed": "Failed",
}
STATUSES = {
    "queued": "Waiting its turn",
    "paused": "Paused",
    "delay": "Waiting in case a better copy comes out",
    "downloadClientUnavailable": "The download app isn't answering",
    "failed": "Failed",
    "completed": "Downloaded, waiting to be added",
    "warning": "Having trouble",
}


def minutes_left(text) -> int | None:
    """Sonarr's "1.02:03:04" or "00:12:34" in minutes, rounded up."""
    found = re.fullmatch(r"(?:(\d+)\.)?(\d+):(\d\d):(\d\d)(?:\.\d+)?", str(text or ""))
    if not found:
        return None
    days, hours, minutes, seconds = (int(n or 0) for n in found.groups())
    return days * 1440 + hours * 60 + minutes + (1 if seconds else 0)


def _groups(rows) -> list[list[dict]]:
    """The queue's rows by download: a season pack has one for each episode."""
    groups = {}
    for row in rows:
        groups.setdefault(row.get("downloadId") or f"row-{row.get('id')}", []).append(
            row
        )
    return list(groups.values())


def _episodes(group) -> str:
    codes = sorted(
        (e.get("seasonNumber") or 0, e.get("episodeNumber") or 0)
        for e in (row.get("episode") or {} for row in group)
        if e
    )
    if not codes:
        return ""
    label = "S{:02d}E{:02d}".format
    if len(codes) == 1:
        return label(*codes[0])
    if len({season for season, _ in codes}) == 1:
        return f"Season {codes[0][0]}, {len(codes)} episodes"
    return f"{len(codes)} episodes"


def _said(row) -> str:
    state = row.get("trackedDownloadState")
    if state in STATES:
        return STATES[state]
    if row.get("status") == "downloading":
        return "Downloading"
    return STATUSES.get(row.get("status"), "In the queue")


def _shown(service, group, titles) -> dict:
    from .failed_downloads import _stuck

    row = group[0]
    of = row.get("series" if service == "sonarr" else "movie") or {}
    arr_id = row.get("seriesId" if service == "sonarr" else "movieId")
    size = sum(r.get("size") or 0 for r in group)
    left = sum(r.get("sizeleft") or 0 for r in group)
    trouble = {
        text
        for r in group
        for status in r.get("statusMessages") or []
        for text in status.get("messages") or []
    } | {r["errorMessage"] for r in group if r.get("errorMessage")}
    state = _said(row)
    return {
        "service": service,
        "app": APPS[service],
        "id": row["id"],
        "title": of.get("title") or row.get("title") or "Unknown download",
        "what": _episodes(group) if service == "sonarr" else str(of.get("year") or ""),
        "release": row.get("title"),
        "state": state,
        "done": round(100 * (size - left) / size) if size else 0,
        "minutes": minutes_left(row.get("timeleft"))
        if state == "Downloading"
        else None,
        "trouble": sorted(trouble),
        "stuck": _stuck(row),
        "bad": state == "Failed"
        or row.get("trackedDownloadStatus") in ("warning", "error"),
        "media": titles.get((service, arr_id)),
        "unmatched": arr_id is None,
    }


def _titles(rows) -> dict:
    """{(service, its id): the title here} for these queue or calendar rows."""
    found = {}
    for service, field, key in (
        ("sonarr", MediaIdentity.sonarr_id, "seriesId"),
        ("radarr", MediaIdentity.radarr_id, "movieId"),
    ):
        ids = {row.get(key) for kind, row in rows if kind == service} - {None}
        for media in db.session.query(MediaIdentity).filter(field.in_(ids)):
            found[service, getattr(media, f"{service}_id")] = media
    return found


def _ask(question) -> tuple[dict, list[str]]:
    """Each connected app's answer, side by side, and those that didn't."""
    from .services import client, configured

    apps = {service: client(service) for service in APPS if configured(service)}
    db.session.commit()  # nothing held while they answer
    answers, failed = {}, []
    if current_app.config["DEMO_MODE"]:  # the stand-ins read the database
        jobs = {s: partial(question, app) for s, app in apps.items()}
    else:
        with ThreadPoolExecutor(2) as pool:
            jobs = {s: pool.submit(question, app).result for s, app in apps.items()}
    for service, answer in jobs.items():
        try:
            answers[service] = answer() or []
        except IntegrationError:
            failed.append(APPS[service])
    return answers, failed


def current() -> tuple[list[dict], list[str]]:
    """What's downloading: trouble first, then what will be done soonest."""
    answers, failed = _ask(lambda app: app.queue_records(quick=True))
    titles = _titles([(s, row) for s, rows in answers.items() for row in rows])
    found = [
        _shown(service, group, titles)
        for service, rows in answers.items()
        for group in _groups(rows)
    ]
    found.sort(
        key=lambda r: (
            not r["bad"],
            r["state"] != "Downloading",
            r["minutes"] if r["minutes"] is not None else 10**6,
            r["title"],
        )
    )
    return found, failed


def coming(now=None) -> list[dict]:
    """Episodes and films due in the next week that will be downloaded."""
    from .services import _as_datetime

    now = now or utcnow()
    answers, _failed = _ask(lambda app: app.calendar(now, now + AHEAD))
    titles = _titles(
        [("sonarr", row) for row in answers.get("sonarr", [])]
        + [("radarr", {"movieId": row.get("id")}) for row in answers.get("radarr", [])]
    )
    due = []
    for row in answers.get("sonarr", []):
        if row.get("hasFile") or not row.get("monitored"):
            continue
        show = row.get("series") or {}
        if show.get("monitored") is False:
            continue
        due.append(
            {
                "at": _as_datetime(row.get("airDateUtc")),
                "title": show.get("title") or "Unknown show",
                "what": _episodes([{"episode": row}]),
                "name": row.get("title"),
                "media": titles.get(("sonarr", row.get("seriesId"))),
            }
        )
    for row in answers.get("radarr", []):
        dates = [
            _as_datetime(row[key])
            for key in ("digitalRelease", "physicalRelease")
            if row.get(key)
        ]
        dates = [d for d in dates if now <= d <= now + AHEAD]
        if row.get("hasFile") or not row.get("monitored") or not dates:
            continue
        due.append(
            {
                "at": min(dates),
                "title": row.get("title") or "Unknown film",
                "what": str(row.get("year") or ""),
                "name": None,
                "media": titles.get(("radarr", row.get("id"))),
            }
        )
    return sorted((d for d in due if d["at"]), key=lambda d: (d["at"], d["title"]))


def _key(service):
    return "seriesId" if service == "sonarr" else "movieId"


def _row(service, queue_id):
    from .services import client

    rows = client(service).queue_records() if service in APPS else []
    return next((r for r in rows if r.get("id") == queue_id), None)


def _find(service, queue_id):
    """The download as it is now: (app, its rows, the episodes or films)."""
    from .failed_downloads import _dry_run_for
    from .services import client

    if service not in APPS:
        raise ValueError("Unknown download app")
    arr = client(service)
    rows = arr.queue_records()
    group = next(
        (g for g in _groups(rows) if any(r.get("id") == queue_id for r in g)), None
    )
    if group is None:
        raise ValueError("That download has finished or gone already.")
    if _dry_run_for(service, group):
        raise ValueError(
            "Curatarr isn't allowed to delete files in this library, "
            "so it won't remove downloads."
        )
    key = "episodeId" if service == "sonarr" else "movieId"
    targets = sorted({r.get(key) for r in group} - {None})
    return arr, group, targets


def cancel(service, queue_id, who=None) -> str:
    """Stop a download and delete what's arrived of it. Its episodes or film
    are unmonitored first, so the app doesn't fetch another copy."""
    from . import failed_downloads
    from .failed_downloads import _media_id
    from .services import audit

    row = _row(service, queue_id)
    if row and failed_downloads._stuck(row) and row.get(_key(service)) is None:
        return failed_downloads.discard(service, queue_id)
    arr, group, targets = _find(service, queue_id)
    db.session.commit()
    if targets:
        if service == "sonarr":
            arr.set_episodes_monitored(targets, False)
        else:
            for movie_id in targets:
                arr.set_monitored(movie_id, False)
    arr.cancel_download(queue_id)
    name = group[0].get("title") or "a download"
    audit(
        "download_cancelled",
        _media_id(service, group),
        f"{who or 'Someone'} cancelled “{name}”. {APPS[service]} won't look for "
        "another copy.",
        f"download-cancelled:{service}:{queue_id}:{utcnow().isoformat()}",
        payload={"service": service, "targets": targets},
    )
    db.session.commit()
    return f"Cancelled “{name}”. {APPS[service]} won't look for another copy."


def another(service, queue_id, who=None) -> str:
    """Refuse this copy for good and look for a different one."""
    from . import failed_downloads
    from .services import audit

    arr, group, targets = _find(service, queue_id)
    if failed_downloads._stuck(group[0]):
        return failed_downloads.retry(service, queue_id)
    if not targets:
        raise ValueError("The download has no clear episode or film to search for.")
    db.session.commit()
    arr.remove_failed_download(queue_id)
    name = group[0].get("title") or "a download"
    audit(
        "download_replaced",
        failed_downloads._media_id(service, group),
        f"{who or 'Someone'} asked for a different copy than “{name}”.",
        f"download-replaced:{service}:{queue_id}:{utcnow().isoformat()}",
        payload={"service": service, "targets": targets},
    )
    db.session.commit()
    ids = {r.get("id") for r in group}
    for _ in range(SETTLE):  # a search is refused while it's still queued
        if not any(r.get("id") in ids for r in arr.queue_records()):
            break
        time.sleep(1)
    if service == "sonarr":
        arr.episode_search(targets)
    else:
        for movie_id in targets:
            arr.search_movie(movie_id)
    return f"{APPS[service]} is looking for a different copy than “{name}”."
