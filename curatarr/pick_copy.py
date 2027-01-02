"""Pick a copy: choose which release of a film or episode to download.

Radarr and Sonarr pick by their own rules. This lists what they can find,
best first as they rank it, in plain words, and downloads the one a person
chooses, one they'd refuse included.

The copy already here stays until the new one has finished downloading. When
the chosen one ranks below it, Radarr and Sonarr won't import it by
themselves, so Curatarr asks them to (their Manual Import), and only that
replaces the old file. A chosen film or episode is unmonitored when its
quality profile would otherwise upgrade it straight back.
"""

import re
from datetime import timedelta

from . import db
from .better_copy import GONE_WITH_THE_FILE, SPLIT
from .integrations import IntegrationError
from .models import MediaIdentity, MediaPart, utcnow

KEY = "picked_copies"  # {"<app>:<film or episode id>": {...}}
GIVE_UP_AFTER = timedelta(days=2)  # not even in the queue by then
IMPORT_WITHIN = timedelta(hours=1)  # copying a large film to a network share
SEARCH_SECONDS = 100
SOURCES = {
    "bluray": "Blu-ray",
    "blurayraw": "Blu-ray",
    "web": "streaming",
    "webdl": "streaming",
    "webrip": "streaming, re-recorded",
    "television": "TV recording",
    "televisionraw": "TV recording",
    "tv": "TV recording",
    "dvd": "DVD",
    "cam": "filmed in a cinema",
    "telesync": "filmed in a cinema",
    "telecine": "copied from film",
    "workprint": "unfinished version",
}
# What a refusal means, for the usual ones; others are shown as they come.
REASONS = (
    ("not wanted in profile", "below or outside your quality setting"),
    ("larger than maximum", "bigger than your size limit"),
    ("smaller than minimum", "suspiciously small"),
    ("blocklist", "tried before, and it didn't work"),
    ("language", "not in the language you ask for"),
    ("custom format", "doesn't fit your preferences"),
    ("sample", "only a sample"),
    ("must not contain", "has a word you've ruled out"),
    ("retention", "too old to still be available"),
)


def app_of(media) -> str:
    return "radarr" if media.media_type == "movie" else "sonarr"


def _target(media, part):
    return media.radarr_id if media.media_type == "movie" else part.sonarr_episode_id


def _key(media, part) -> str:
    return f"{app_of(media)}:{_target(media, part)}"


def possible(media, part=None) -> bool:
    if media.media_type == "movie":
        return media.radarr_id is not None
    return bool(part and part.kind == "episode" and part.sonarr_episode_id)


def _has(part) -> bool:
    return bool(part is not None and part.has_file)


def _quality(release) -> str:
    quality = (release.get("quality") or {}).get("quality") or {}
    height = quality.get("resolution") or 0
    picture = "4K" if height >= 2160 else f"{height}p" if height else "Unknown picture"
    if "remux" in str(quality.get("name") or "").lower():
        return f"{picture}, untouched Blu-ray"
    source = SOURCES.get(str(quality.get("source") or "").lower())
    return f"{picture}, {source}" if source else picture


def _reason(text) -> str:
    low = str(text).lower()
    return next((words for sign, words in REASONS if sign in low), str(text))


def _plain(title) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(title or "").lower()).strip()


def search(media, part=None) -> list[dict]:
    """What the indexers have, as the app ranks it, those it would refuse last."""
    from .services import client

    target, here = _target(media, part), _has(part)
    arr = client(app_of(media))
    found, seen, usual = [], set(), False
    for release in arr.releases(target, wait=SEARCH_SECONDS) or []:
        title = release.get("title") or ""
        size = release.get("size") or 0
        if (
            release.get("downloadAllowed") is False
            or release.get("fullSeason")
            or len(release.get("mappedEpisodeNumbers") or []) > 1
        ):
            continue  # another title, or it would replace other episodes too
        # The same upload on two indexers: the better-ranked one.
        same = (_plain(title), round(size / 1024**3, 1))
        if same in seen:
            continue
        seen.add(same)
        refused = [
            _reason(r)
            for r in release.get("rejections") or []
            if not (here and any(g in r.lower() for g in GONE_WITH_THE_FILE))
        ]
        if SPLIT.search(title):
            refused.append("only one part of it")
        first = not refused and not usual
        usual = usual or first
        found.append(
            {
                "guid": release["guid"],
                "indexer": release["indexerId"],
                "title": title,
                "size": size,
                "quality": _quality(release),
                "languages": [
                    language.get("name")
                    for language in release.get("languages") or []
                    if language.get("name") not in {None, "Unknown"}
                ],
                "refused": list(dict.fromkeys(refused)),
                "usual": first,
            }
        )
    return sorted(found, key=lambda copy: bool(copy["refused"]))


def _all() -> dict:
    from .services import setting

    return dict(setting(KEY, {}) or {})


def _save(key, entry) -> None:
    from .services import set_setting

    stored = _all()
    if entry is None:
        stored.pop(key, None)
    else:
        stored[key] = entry
    set_setting(KEY, stored)


def waiting(media, part=None) -> dict | None:
    """The copy chosen for this film or episode, until it's in place."""
    return _all().get(_key(media, part)) if possible(media, part) else None


def names() -> set[str]:
    """Downloads a person chose: failed_downloads.py leaves them alone."""
    return {_plain(e["title"]) for e in _all().values() if not e.get("trouble")}


def choose(media, part, copy, who=None) -> str:
    """Download ``copy`` (from search). Nothing here is touched yet."""
    from .services import audit, client, resolved_policy

    if not possible(media, part):
        raise ValueError("There's nothing to choose a copy for")
    if waiting(media, part) and not waiting(media, part).get("trouble"):
        raise ValueError("A copy you picked is already on its way")
    if _has(part) and resolved_policy(media)[0]["dry_run"]:
        raise ValueError(
            "Curatarr isn't allowed to delete files here, so it won't replace this one"
        )
    service = app_of(media)
    label = _label(media, part)
    client(service).grab({"guid": copy["guid"], "indexerId": copy["indexer"]})
    _save(
        _key(media, part),
        {
            "media": media.id,
            "part": part.id if part is not None else None,
            "title": copy["title"],
            "size": copy["size"],
            "quality": copy["quality"],
            "old_file": part.arr_file_id if _has(part) else None,
            "at": utcnow().isoformat(),
        },
    )
    audit(
        "copy_picked",
        media.id,
        f"{who or 'Someone'} picked a copy of {label}: {copy['quality']}, "
        f"{copy['size'] / 1024**3:.1f} GB ({copy['title']}).",
        f"copy-picked:{_key(media, part)}:{utcnow().isoformat()}",
    )
    db.session.commit()
    return f"Downloading that copy of {label}." + (
        " The one you have stays until it's here." if _has(part) else ""
    )


def dismiss(media, part=None) -> None:
    entry = waiting(media, part)
    if entry and entry.get("trouble"):
        _save(_key(media, part), None)
        db.session.commit()


def _label(media, part) -> str:
    if media.media_type == "movie" or part is None:
        return media.title
    return f"{media.title} S{part.season_number:02d}E{part.episode_number:02d}"


def _file_id(service, item) -> int | None:
    if service == "radarr":
        return (item.get("movieFile") or {}).get("id") or item.get("movieFileId")
    return item.get("episodeFileId") or None


def _import(arr, service, target, row) -> None:
    """Have the app import a finished download it would refuse by itself."""
    files = []
    for found in arr.manual_import(row["downloadId"]) or []:
        if "sample" in str(found.get("path") or "").lower():
            continue
        files.append(
            {
                "path": found["path"],
                "folderName": found.get("folderName"),
                "quality": found.get("quality"),
                "languages": found.get("languages") or [],
                "releaseGroup": found.get("releaseGroup"),
                "indexerFlags": found.get("indexerFlags") or 0,
                "downloadId": row["downloadId"],
            }
            | (
                {"movieId": target}
                if service == "radarr"
                else {
                    "seriesId": row.get("seriesId"),
                    "episodeIds": [target],
                    "releaseType": "singleEpisode",
                }
            )
        )
    if len(files) != 1:
        raise ValueError(
            "the download has no video in it"
            if not files
            else "the download has more than one video in it"
        )
    arr.command("ManualImport", importMode="auto", files=files)


def _keep_it(arr, service, target, item) -> bool:
    """Stop the app upgrading away from the chosen copy. True if it would have."""
    owner = item if service == "radarr" else arr.one_series(item["seriesId"])
    profiles = {p["id"]: p for p in arr.quality_profiles() or []}
    profile = profiles.get(owner.get("qualityProfileId")) or {}
    if not profile.get("upgradeAllowed") or not item.get("monitored"):
        return False
    if service == "radarr":
        arr.set_monitored(target, False)
    else:
        arr.set_episodes_monitored([target], False)
    return True


def _follow(key, entry) -> None:
    from .compat_audio import _playing
    from .services import _as_datetime, audit, client

    service, target = key.split(":")
    target = int(target)
    media = db.session.get(MediaIdentity, entry["media"])
    part = db.session.get(MediaPart, entry["part"]) if entry.get("part") else None
    if media is None:
        _save(key, None)
        return
    arr = client(service)
    field = "movieId" if service == "radarr" else "episodeId"

    def current():
        return arr.movie(target) if service == "radarr" else arr.episode(target)

    def arrived(item):
        file_id = _file_id(service, item)
        return bool(file_id and file_id != entry.get("old_file"))

    item = current() or {}
    if not arrived(item):
        row = next(
            (
                r
                for r in arr.queue_records()
                if r.get(field) == target
                and _plain(r.get("title")) == _plain(entry["title"])
            ),
            None,
        )
        if row is None:
            if _as_datetime(entry["at"]) + GIVE_UP_AFTER < utcnow():
                _save(key, entry | {"trouble": "It never arrived."})
            return
        finished = row.get("status") == "completed" and row.get("downloadId")
        if row.get("status") == "failed":
            _save(key, entry | {"trouble": "The download failed."})
            return
        if not finished or row.get("trackedDownloadStatus") != "warning":
            return  # on its way, or being imported as usual
        if entry.get("importing"):
            if _as_datetime(entry["importing"]) + IMPORT_WITHIN < utcnow():
                why = f"It downloaded, but {service.title()} couldn't import it."
                _save(key, entry | {"trouble": why})
            return
        if part is not None and part.has_file and _playing(part):
            return  # someone's watching the old one: once they've finished
        try:
            _import(arr, service, target, row)
        except ValueError as exc:
            _save(key, entry | {"trouble": f"It downloaded, but {exc}."})
            return
        _save(key, entry | {"importing": utcnow().isoformat()})
        return  # it takes a while: looked at again next time
    kept = _keep_it(arr, service, target, item)
    audit(
        "copy_arrived",
        media.id,
        f"The copy picked for {_label(media, part)} is in place: "
        f"{entry['quality']}, {entry['size'] / 1024**3:.1f} GB."
        + (
            f" {service.title()} no longer looks for upgrades, so it stays."
            if kept
            else ""
        ),
        f"copy-arrived:{key}:{entry['at']}",
    )
    _save(key, None)


def sweep() -> int:
    """Worker cycle: see each chosen copy into place."""
    stored = _all()
    for key, entry in stored.items():
        if entry.get("trouble"):
            continue
        try:
            _follow(key, entry)
            db.session.commit()
        except IntegrationError as exc:
            db.session.rollback()  # looked at again next time
            if exc.status_code == 404:  # removed from Radarr or Sonarr since
                _save(key, None)
                db.session.commit()
    return len(stored)
