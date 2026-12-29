"""Library → Downloads → Still looking: what Sonarr and Radarr want and
haven't found, and a way to stop.

Both keep searching for as long as something is monitored, so what can't be
found piles up and is searched for forever. Stopping only unmonitors it:
nothing is deleted, and it can be looked for again. It can also stop by
itself after a while, counted from when Curatarr first saw it being looked
for, so switching that on never stops everything at once.
"""

import re
from datetime import timedelta
from uuid import uuid4

from . import db
from .downloads import APPS, _ask, _episodes, _titles
from .models import MediaIdentity, MediaPart, utcnow

SINCE_KEY = "still_looking_since"  # {"sonarr:12": day first seen}
AFTER_KEY = "stop_looking_after"  # days, or None for never
STOPPED_KEY = "stopped_looking"  # newest first
CHECKED_KEY = "still_looking_checked_at"
CHOICES = {30: "1 month", 90: "3 months", 180: "6 months", 365: "1 year"}
JUST_OUT = timedelta(days=1)
NEW = timedelta(days=7)
SEARCH_AT_ONCE = 10  # episodes: each one asks every search site
STOPPED_KEPT = 200
EVERY = timedelta(hours=1)


def _wanted():
    """{service: what it's missing, less what's downloading}, and the ids of
    both together, and the apps that didn't answer."""
    answers, failed = _ask(lambda app: (app.missing(), app.queue_records(quick=True)))
    wanted, seen = {}, {}
    for service, (rows, queue) in answers.items():
        key = "episodeId" if service == "sonarr" else "movieId"
        coming = {row.get(key) for row in queue or []}
        seen[service] = {row["id"] for row in rows}
        wanted[service] = [row for row in rows if row["id"] not in coming]
    return wanted, seen, failed


def _film(row, titles, now) -> dict:
    from .services import _as_datetime

    added = _as_datetime(row.get("added"))
    return {
        "key": f"radarr:{row['id']}",
        "service": "radarr",
        "ids": [row["id"]],
        "title": row.get("title") or "Unknown film",
        "what": str(row.get("year") or ""),
        "added": added,
        "new": bool(added and now - added < NEW),
        "searched": _as_datetime(row.get("lastSearchTime")),
        "media": titles.get(("radarr", row["id"])),
        "out": bool(row.get("isAvailable")),
    }


def _show(series_id, rows, titles, now) -> dict:
    from .services import _as_datetime

    series = rows[0].get("series") or {}
    added = _as_datetime(series.get("added"))
    searched = [
        _as_datetime(r["lastSearchTime"]) for r in rows if r.get("lastSearchTime")
    ]
    return {
        "key": f"sonarr:{series_id}",
        "service": "sonarr",
        "ids": [r["id"] for r in rows],
        "title": series.get("title") or "Unknown show",
        "what": _episodes([{"episode": r} for r in rows]),
        "added": added,
        "new": bool(added and now - added < NEW),
        "searched": max(searched, default=None),
        "media": titles.get(("sonarr", series_id)),
        "out": True,
    }


def _rows(wanted, now) -> list[dict]:
    from .services import _as_datetime

    films, shows = wanted.get("radarr", []), {}
    for row in wanted.get("sonarr", []):
        aired = _as_datetime(row.get("airDateUtc"))
        if aired and aired <= now - JUST_OUT:  # sooner, it may not be out yet
            shows.setdefault(row["seriesId"], []).append(row)
    titles = _titles(
        [("radarr", {"movieId": row["id"]}) for row in films]
        + [("sonarr", {"seriesId": series_id}) for series_id in shows]
    )
    found = [_film(row, titles, now) for row in films]
    found += [_show(sid, rows, titles, now) for sid, rows in shows.items()]
    for row in found:
        row["searchable"] = row["out"] and len(row["ids"]) <= SEARCH_AT_ONCE
    return sorted(found, key=lambda r: (r["title"].lower(), r["what"]))


def listing(now=None) -> dict:
    """For the page: what's looked for, in the groups it's shown in."""
    from .services import setting

    now = now or utcnow()
    wanted, _seen, failed = _wanted()
    rows = _rows(wanted, now)
    out = [r for r in rows if r["out"]]
    groups = [
        ("new", "Added in the last week", [r for r in out if r["new"]]),
        (
            "films",
            "Films",
            [r for r in out if not r["new"] and r["service"] == "radarr"],
        ),
        (
            "shows",
            "Shows",
            [r for r in out if not r["new"] and r["service"] == "sonarr"],
        ),
        ("later", "Not out yet", [r for r in rows if not r["out"]]),
    ]
    return {
        "groups": [g for g in groups if g[2]],
        "failed": failed,
        "after": setting(AFTER_KEY),
        "choices": CHOICES,
        "stopped": (setting(STOPPED_KEY) or [])[:50],
    }


def _unmonitor(service, ids, monitored=False):
    from .services import client

    app = client(service)
    if service == "sonarr":
        app.set_episodes_monitored(ids, monitored)
    else:
        app.set_films_monitored(ids, monitored)


def _label(row) -> str:
    return f"{row['title']}{' (' + row['what'] + ')' if row['what'] else ''}"


def _stop(rows, why) -> None:
    """Unmonitor these rows and remember them, so they can be looked for again."""
    from . import missing_keep
    from .services import audit, set_setting, setting

    db.session.commit()  # nothing held while the apps are told
    for service in APPS:
        ids = sorted({i for r in rows if r["service"] == service for i in r["ids"]})
        if not ids:
            continue
        _unmonitor(service, ids)
        now = utcnow().isoformat()
        stopped = []
        for row in rows:
            if row["service"] != service:
                continue
            media = row["media"]
            stopped.append(
                {
                    "id": uuid4().hex,
                    "service": service,
                    "ids": row["ids"],
                    "label": _label(row),
                    "at": now,
                }
            )
            audit(
                "stopped_looking",
                media.id if media else None,
                f"{why(row)} Nothing was deleted.",
                f"stopped-looking:{stopped[-1]['id']}",
                payload={"service": service, "targets": row["ids"]},
            )
            if service == "sonarr" and media:
                # or To do would offer to look for them
                missing_keep.leave(media.id, row["ids"])
        set_setting(
            STOPPED_KEY, (stopped + (setting(STOPPED_KEY) or []))[:STOPPED_KEPT]
        )
        db.session.commit()


def stop(keys, who=None) -> str:
    """Stop looking for the rows with these keys, as they are now."""
    wanted, _seen, _failed = _wanted()
    rows = [r for r in _rows(wanted, utcnow()) if r["key"] in set(keys)]
    if not rows:
        raise ValueError("Nothing there is being looked for any more.")
    _stop(rows, lambda row: f"{who or 'Someone'} stopped looking for {_label(row)}.")
    what = _label(rows[0]) if len(rows) == 1 else f"{len(rows)} titles"
    return f"Stopped looking for {what}."


def search(key) -> str:
    """Search for a row's film or episodes now."""
    from .services import client

    wanted, _seen, _failed = _wanted()
    row = next((r for r in _rows(wanted, utcnow()) if r["key"] == key), None)
    if row is None:
        raise ValueError("That isn't being looked for any more.")
    if not row["searchable"]:
        raise ValueError("That's too many episodes to search for at once.")
    db.session.commit()
    app = client(row["service"])
    if row["service"] == "sonarr":
        app.episode_search(row["ids"])
    else:
        app.search_movie(row["ids"][0])
    return (
        f"{APPS[row['service']]} is searching for {_label(row)}. If it finds a copy "
        "it will take, it's under Now in a minute or two."
    )


def again(stopped_id) -> str:
    """Look for something again after all."""
    from .services import set_setting, setting

    entry = next((e for e in setting(STOPPED_KEY) or [] if e["id"] == stopped_id), None)
    if entry is None:
        raise ValueError("That isn't on the list any more.")
    db.session.commit()
    _unmonitor(entry["service"], entry["ids"], monitored=True)
    set_setting(
        STOPPED_KEY,
        [e for e in setting(STOPPED_KEY) or [] if e["id"] != stopped_id],
    )
    db.session.commit()
    return f"Looking for {entry['label']} again."


def save_after(days) -> str:
    from .services import set_setting

    if days is not None and days not in CHOICES:
        raise ValueError("Choose one of the times listed.")
    set_setting(AFTER_KEY, days)
    db.session.commit()
    if days is None:
        return "Curatarr won't stop looking by itself."
    return f"Curatarr stops looking for something after {CHOICES[days]}."


def sweep(now=None) -> int:
    """Hourly: note what's new to the list, and stop what's been on it too
    long. Returns how many titles it stopped looking for."""
    from .services import _as_datetime, set_setting, setting

    now = now or utcnow()
    checked = _as_datetime(setting(CHECKED_KEY))
    if checked and now - checked < EVERY:
        return 0
    set_setting(CHECKED_KEY, now.isoformat())
    wanted, seen, failed = _wanted()
    rows = _rows(wanted, now)
    today = now.date().isoformat()
    old = setting(SINCE_KEY) or {}
    out = {f"{r['service']}:{i}" for r in rows if r["out"] for i in r["ids"]}
    away = tuple(s for s, name in APPS.items() if name in failed)
    since = {
        key: day
        for key, day in old.items()
        if key.split(":")[0] in away
        or int(key.split(":")[1]) in seen.get(key.split(":")[0], ())
    }
    since |= {key: today for key in out if key not in since}
    if since != old:
        set_setting(SINCE_KEY, since)
    db.session.commit()
    days = setting(AFTER_KEY)
    if not days:
        return 0
    limit = (now - timedelta(days=days)).date().isoformat()
    due = []
    for row in rows:
        ids = [
            i for i in row["ids"] if since.get(f"{row['service']}:{i}", today) <= limit
        ]
        if row["out"] and ids:
            if len(ids) < len(row["ids"]):
                count = f"{len(ids)} episode{'' if len(ids) == 1 else 's'}"
                row = row | {"ids": ids, "what": count}
            due.append(row)
    if due:
        _stop(
            due,
            lambda row: (
                f"No copy of {_label(row)} turned up in {CHOICES.get(days, days)}, "
                "so Curatarr stopped looking."
            ),
        )
    return len(due)


# --- A film that's really a show's special -----------------------------------

FILLER = frozenset(
    [
        "a",
        "an",
        "and",
        "the",
        "of",
        "in",
        "on",
        "at",
        "for",
        "with",
        "edition",
        "episode",
        "movie",
        "film",
        "special",
        "specials",
        "christmas",
        "part",
        "one",
        "two",
    ]
)


def _words(text) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", str(text or "").lower().replace("'", "")))


def as_special(title) -> dict | None:
    """The special of a show in the library that a film's title names, or None.
    Some are listed both ways, but only ever shared as an episode."""
    from .integrations import IntegrationError
    from .services import client

    low = str(title or "").lower()
    shows = [
        m
        for m in db.session.query(MediaIdentity).filter(
            MediaIdentity.media_type == "series",
            MediaIdentity.sonarr_id.isnot(None),
            MediaIdentity.missing_since.is_(None),
        )
        if re.match(re.escape(m.title.lower()) + r"\s*[:\-–—]\s*\S", low)
    ]
    if not shows:
        return None
    media = max(shows, key=lambda m: len(m.title))
    named = _words(low[len(media.title) :]) - FILLER
    if not named:
        return None
    db.session.commit()
    try:
        episodes = client("sonarr").episodes(media.sonarr_id) or []
    except IntegrationError:
        return None
    best = max(
        (e for e in episodes if e.get("seasonNumber") == 0),
        key=lambda e: len(named & _words(e.get("title"))),
        default=None,
    )
    shared = named & _words(best.get("title")) if best else set()
    if len(shared) * 3 < len(named) * 2:  # two words in three
        return None
    part = (
        db.session.query(MediaPart)
        .filter_by(media_identity_id=media.id, sonarr_episode_id=best["id"])
        .first()
    )
    return {"media": media, "part": part, "name": best["title"]} if part else None
