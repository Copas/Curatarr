"""Add films and shows from Curatarr (Library → Add).

Search asks Sonarr and Radarr, which look titles up on TheTVDB and TMDB. What
to keep of a show is chosen first and saved here before Sonarr has it, so no
other rule can start fetching episodes nobody wanted. Sonarr and Radarr still
do the downloading.

A show is added with nothing monitored. Sonarr then takes a few seconds to
list its episodes; ``finish`` (every worker cycle) waits for those and asks
for the right ones, instead of leaving it to the next hourly check. The one
exception is "everything", which Sonarr does by itself.
"""

import logging
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from urllib.parse import urlsplit

import requests

from . import db
from .integrations import IntegrationError
from .models import Library, MediaIdentity, TitleOverride, utcnow

WAITING_KEY = "shows_just_added"  # {media id: iso time added}
WAIT = timedelta(hours=2)  # then the hourly check is left to it
SHOWN = 12  # results of each kind
LATEST = 5  # suggested for news and talk shows
TALK = {"talk show", "talk"}
# Shows also filed under these are watched like any other: a motoring or
# travel show with a studio audience is no talk show.
NOT_TALK = {"documentary", "travel", "reality"}
KEEPS = ("first", "latest", "all")
# Where Sonarr and Radarr get their pictures. Pages may only show pictures
# from Curatarr itself, so it fetches these; nothing else is ever fetched.
POSTER_HOSTS = {"artworks.thetvdb.com", "image.tmdb.org"}
POSTER_BYTES = 8 * 1024 * 1024


def _poster(row) -> str | None:
    url = row.get("remotePoster") or next(
        (
            i.get("remoteUrl")
            for i in row.get("images") or []
            if i.get("coverType") == "poster"
        ),
        None,
    )
    return url if url and poster_allowed(url) else None


def poster_allowed(url) -> bool:
    parts = urlsplit(url)
    return (
        parts.scheme == "https"
        and parts.hostname in POSTER_HOSTS
        and parts.port in (None, 443)
        and not parts.username
    )


def fetch_poster(url) -> bytes | None:
    """A search result's poster, small, or None."""
    from .artwork import _jpeg

    if not poster_allowed(url):
        return None
    # TMDB serves smaller copies of the same picture.
    url = url.replace("image.tmdb.org/t/p/original/", "image.tmdb.org/t/p/w342/")
    try:
        with requests.get(
            url, timeout=(5, 15), stream=True, allow_redirects=False
        ) as answer:
            if answer.status_code != 200:
                return None
            data = answer.raw.read(POSTER_BYTES + 1, decode_content=True)
        if len(data) > POSTER_BYTES:
            return None
        return data if data.startswith(b"\xff\xd8") else _jpeg(data)
    except (requests.RequestException, OSError, ValueError):
        return None


def _known(kind, row):
    """The title in Curatarr, when it's already in the library."""
    field = MediaIdentity.tvdb_id if kind == "series" else MediaIdentity.tmdb_id
    outside = row.get("tvdbId" if kind == "series" else "tmdbId")
    here = db.session.query(MediaIdentity).filter(
        MediaIdentity.media_type == kind, MediaIdentity.missing_since.is_(None)
    )
    if outside and (found := here.filter(field == outside).first()):
        return found
    # A few titles have no number of their own: the same name and year will do.
    if not (row.get("title") and row.get("year")):
        return None
    return here.filter(
        field.is_(None),
        MediaIdentity.title == row["title"],
        MediaIdentity.year == row["year"],
    ).first()


def _newsy(row) -> bool:
    """Whether only a show's latest episodes are likely to be wanted."""
    genres = {str(g).lower() for g in row.get("genres") or []}
    return (
        row.get("seriesType") == "daily"
        or "news" in genres
        or bool(genres & TALK and not genres & NOT_TALK)
    )


def describe(kind, row) -> dict:
    media = _known(kind, row)
    genres = [str(g) for g in row.get("genres") or []]
    return {
        "kind": kind,
        "id": row["tvdbId" if kind == "series" else "tmdbId"],
        "title": row.get("title") or "Untitled",
        "year": row.get("year") or None,
        "about": (row.get("overview") or "").strip(),
        "from": row.get("network") if kind == "series" else row.get("studio"),
        "ended": row.get("status") == "ended",
        "seasons": sum(
            1 for s in row.get("seasons") or [] if (s.get("seasonNumber") or 0) > 0
        ),
        "genres": genres,
        "daily": row.get("seriesType") == "daily",
        "newsy": _newsy(row),
        "poster": _poster(row),
        # In Sonarr or Radarr already, whether or not Curatarr has caught up.
        "here": bool(row.get("id")) or media is not None,
        "media": media,
        "size": sum(p.size_bytes for p in media.parts if p.has_file) if media else 0,
    }


def search(text, kind="") -> tuple[list[dict], list[str]]:
    """Films and shows matching ``text``: (results, apps that didn't answer).
    Shows and films take turns, each in the order its app found them. Those not
    here yet come with ``places``, so they can be added from the list."""
    from . import still_looking
    from .services import client, configured

    asks = {}
    for media_type, app in (("series", "sonarr"), ("movie", "radarr")):
        if kind in ("", media_type) and configured(app):
            asks[media_type] = client(app)
    db.session.commit()  # nothing held while they look it up
    found, failed, offered = {}, [], {}
    with ThreadPoolExecutor(2) as pool:
        jobs = {k: pool.submit(c.lookup, text) for k, c in asks.items()}
        for media_type in asks:  # meanwhile
            try:
                offered[media_type] = _offers(media_type)
            except (IntegrationError, ValueError):
                db.session.rollback()  # its own page says what's wrong
    for media_type, job in jobs.items():
        try:
            rows = job.result() or []
        except IntegrationError:
            failed.append("Sonarr" if media_type == "series" else "Radarr")
            continue
        key = "tvdbId" if media_type == "series" else "tmdbId"
        found[media_type] = []
        for row in [r for r in rows if isinstance(r, dict) and r.get(key)][:SHOWN]:
            item = describe(media_type, row)
            if not item["here"] and media_type in offered:
                item["places"] = _suggest(media_type, row, offered[media_type])
                if media_type == "movie":
                    item["special"] = still_looking.as_special(item["title"])
            found[media_type].append(item)
    shows, films = found.get("series", []), found.get("movie", [])
    mixed = []
    for i in range(max(len(shows), len(films))):
        mixed += shows[i : i + 1] + films[i : i + 1]
    wanted = text.casefold().strip()
    mixed.sort(key=lambda r: r["title"].casefold() != wanted)  # exact names first
    return mixed, failed


def look_up(kind, outside_id) -> dict:
    """What Sonarr or Radarr knows of one title. LookupError when nothing."""
    from .services import client

    if kind == "movie":
        row = client("radarr").lookup_tmdb(int(outside_id))
        rows = [row] if isinstance(row, dict) else []
        key = "tmdbId"
    else:
        rows = client("sonarr").lookup(f"tvdb:{int(outside_id)}") or []
        key = "tvdbId"
    for row in rows:
        if row.get(key) == int(outside_id):
            return row
    raise LookupError("That title wasn't found.")


def usual_first() -> int:
    """How many first episodes the household's own rule keeps."""
    from .policy import effective_policy
    from .services import setting

    policy, _ = effective_policy("series", setting("global_policy", {}) or {}, {})
    return policy["minimum_episodes"]


def _anime(row) -> bool:
    return row.get("seriesType") == "anime" or "anime" in {
        str(g).lower() for g in row.get("genres") or []
    }


def places(kind, row) -> dict:
    """The quality profiles and folders to choose from, with the ones most
    of the library (for anime, of the anime) uses suggested."""
    return _suggest(kind, row, _offers(kind))


def _offers(kind) -> tuple[list, list, list]:
    """What there is to choose from: (quality profiles, folders, the library)."""
    from .services import client

    app = client("sonarr" if kind == "series" else "radarr")
    profiles = [(p["id"], p["name"]) for p in app.quality_profiles() or []]
    folders = [f["path"].rstrip("/") for f in app.root_folders() or []]
    if not profiles or not folders:
        raise ValueError(
            f"{'Sonarr' if kind == 'series' else 'Radarr'} has no quality "
            "profile or folder set up yet."
        )
    return profiles, folders, (app.series() if kind == "series" else app.movies()) or []


def _suggest(kind, row, offers) -> dict:
    profiles, folders, library = offers
    if kind == "series":
        same = [s for s in library if _anime(s) == _anime(row)]
        library = same or library

    def usual(values, allowed):
        counts = Counter(v for v in values if v in allowed)
        return counts.most_common(1)[0][0] if counts else None

    from .guided import profile_for

    app_kind = "sonarr" if kind == "series" else "radarr"

    return {
        "profiles": profiles,
        "folders": folders,
        "profile": usual(
            (m.get("qualityProfileId") for m in library), [i for i, _ in profiles]
        )
        # Nothing here yet: what guided setup was told, not "Any".
        or profile_for(app_kind, [{"id": i, "name": n} for i, n in profiles])
        or profiles[0][0],
        "folder": usual(
            ((m.get("rootFolderPath") or "").rstrip("/") for m in library), folders
        )
        or folders[0],
    }


def _tv_library(sonarr, folder):
    """The library for a show in ``folder``: the one holding other shows from
    there, or the only one."""
    from .services import _series_folder

    libraries = (
        db.session.query(Library)
        .filter(Library.media_type == "tv", Library.enabled.is_(True))
        .all()
    )
    if len(libraries) == 1:
        return libraries[0]
    there = {s.get("id") for s in sonarr.series() or [] if _series_folder(s) == folder}
    counts = Counter(
        library_id
        for (library_id, sonarr_id) in db.session.query(
            MediaIdentity.library_id, MediaIdentity.sonarr_id
        ).filter(
            MediaIdentity.media_type == "series",
            MediaIdentity.sonarr_id.isnot(None),
            MediaIdentity.jellyfin_id.isnot(None),
        )
        if sonarr_id in there
    )
    for library_id, _count in counts.most_common():
        for library in libraries:
            if library.id == library_id:
                return library
    raise ValueError(
        "Curatarr can't tell which library that folder belongs to: no show in "
        "it is in Jellyfin yet. Choose another folder."
    )


def _check(kind, row, profile, folder) -> dict:
    offered = places(kind, row)
    if profile not in [i for i, _ in offered["profiles"]]:
        raise ValueError("Choose one of the quality profiles.")
    if folder not in offered["folders"]:
        raise ValueError("Choose one of the folders.")
    if row.get("id"):
        raise ValueError(f"{row.get('title')} is already in your library.")
    return offered


def _label(row) -> str:
    return f"{row.get('title')} ({row['year']})" if row.get("year") else row["title"]


def add_film(tmdb_id, profile, folder, who=None) -> str:
    """Add a film to Radarr and search for it. Returns its name."""
    from .franchises import forget
    from .services import audit, client

    row = look_up("movie", tmdb_id)
    _check("movie", row, profile, folder)
    db.session.commit()  # Radarr is asked next
    client("radarr").add_movie(
        row
        | {
            "qualityProfileId": profile,
            "rootFolderPath": folder,
            "monitored": True,
            "minimumAvailability": "released",
            "addOptions": {"searchForMovie": True},
        }
    )
    audit(
        "film_added",
        None,
        f"{who or 'Someone'} added {_label(row)}; Radarr is searching for it.",
        f"film-added:{tmdb_id}:{utcnow().isoformat()}",
        payload={"tmdb_id": int(tmdb_id), "by_person": True},
    )
    db.session.commit()
    forget()
    return _label(row)


def _rules(keep, count) -> dict:
    """The title's own rules for what was chosen."""
    if keep not in KEEPS:
        raise ValueError("Choose what to keep.")
    if keep == "all":
        return {"minimum_mode": "entire_series"}
    limit = 500 if keep == "latest" else 100
    if count is None or not 1 <= count <= limit:
        raise ValueError(f"Choose a number of episodes from 1 to {limit}.")
    if keep == "latest":
        return {"keep_latest": count}
    return {"minimum_mode": "first_n_episodes", "minimum_episodes": count}


def add_show(tvdb_id, profile, folder, keep, count=None, who=None) -> MediaIdentity:
    """Add a show to Sonarr, with what to keep of it saved first."""
    from .services import audit, client, set_setting, setting

    rules = _rules(keep, count)
    row = look_up("series", tvdb_id)
    _check("series", row, profile, folder)
    sonarr = client("sonarr")
    media = (
        db.session.query(MediaIdentity)
        .filter_by(media_type="series", tvdb_id=int(tvdb_id))
        .first()
    )
    if media is not None and media.missing_since is None and media.sonarr_id:
        raise ValueError(f"{row['title']} is already in your library.")
    created = media is None
    if created:
        media = MediaIdentity(
            library_id=_tv_library(sonarr, folder).id,
            media_type="series",
            title=row.get("title") or "Untitled",
            tvdb_id=int(tvdb_id),
            tmdb_id=row.get("tmdbId") or None,
            year=row.get("year") or None,
            added_at=utcnow(),
        )
        db.session.add(media)
        db.session.flush()
    override = media.override or TitleOverride(media_identity_id=media.id)
    before = dict(override.override_json or {})
    kept = {
        k: v
        for k, v in before.items()
        if k not in {"keep_latest", "minimum_mode", "minimum_episodes"}
    }
    override.override_json = kept | rules
    db.session.add(override)
    db.session.commit()  # saved before Sonarr has it, and nothing held while asking
    everything = keep == "all"
    try:
        added = sonarr.add_series(
            row
            | {
                "qualityProfileId": profile,
                "rootFolderPath": folder,
                "seriesType": "anime"
                if _anime(row)
                else row.get("seriesType") or "standard",
                "seasonFolder": True,
                "monitored": True,
                # Seasons announced later: Curatarr asks for them when they're
                # wanted, unless everything is.
                "monitorNewItems": "all" if everything else "none",
                "addOptions": {
                    "monitor": "all" if everything else "none",
                    "searchForMissingEpisodes": everything,
                    "searchForCutoffUnmetEpisodes": False,
                },
            }
        )
    except IntegrationError:
        db.session.rollback()
        if created:
            db.session.delete(override)
            db.session.flush()
            db.session.delete(media)
        else:
            override.override_json = before
        db.session.commit()
        raise
    for part in media.parts:
        # Here before: its files went with it, and Sonarr numbers it anew.
        # What Sonarr lists is filled in again once it does (finish).
        part.has_file, part.size_bytes = False, 0
        part.arr_file_id = part.sonarr_episode_id = part.acquired_at = None
    media.sonarr_id = added["id"]
    media.arr_monitored = True
    media.missing_since = None
    media.series_type = added.get("seriesType") or row.get("seriesType")
    what = {
        "first": f"keeping the first {count} episode{'' if count == 1 else 's'} "
        "and fetching more as it's watched",
        "latest": f"keeping only the latest {count}",
        "all": "every episode",
    }[keep]
    audit(
        "show_added",
        media.id,
        f"{who or 'Someone'} added {_label(row)}: {what}.",
        f"show-added:{media.id}:{utcnow().isoformat()}",
        payload={"tvdb_id": int(tvdb_id), "by_person": True},
    )
    set_setting(
        WAITING_KEY,
        (setting(WAITING_KEY) or {}) | {media.id: utcnow().isoformat()},
    )
    db.session.commit()
    return media


def finish() -> int:
    """Worker cycle: once Sonarr lists a new show's episodes, ask for the ones
    to keep. Returns how many shows were done."""
    from . import curation
    from .services import (
        _as_datetime,
        _sync_series,
        client,
        request_title_now,
        set_setting,
        setting,
    )

    waiting = dict(setting(WAITING_KEY) or {})
    if not waiting:
        return 0
    sonarr, done = client("sonarr"), 0
    for media_id, since in waiting.items():
        media = db.session.get(MediaIdentity, media_id)
        late = utcnow() - _as_datetime(since) > WAIT
        if media is not None and media.sonarr_id and not late:
            db.session.commit()
            try:
                if not sonarr.episodes(media.sonarr_id):
                    continue  # not listed yet
                series = sonarr.one_series(media.sonarr_id)
                _sync_series(
                    media, series, sonarr, curation, curation.ListArrivals(None, None)
                )
                db.session.commit()
                request_title_now(media)
            except IntegrationError as exc:
                db.session.rollback()
                logging.getLogger(__name__).info(
                    "Waiting for Sonarr to list %s: %s", media_id, exc
                )
                continue
            done += 1
        left = dict(setting(WAITING_KEY) or {})  # as it is now: one may be new
        left.pop(media_id, None)
        set_setting(WAITING_KEY, left)
        db.session.commit()
    return done


def waiting(media) -> bool:
    """Whether a show was just added and its episodes aren't asked for yet."""
    from .services import setting

    return media.id in (setting(WAITING_KEY) or {})
