"""Does it all work? Every step from finding a copy to watching it, tested.

Sonarr and Radarr can test their own search sites and download app, so they're
asked to, and what's wrong is said in plain words with what to do about it.
Whether Jellyfin has what they save is told by the titles themselves: each app
can call the same folder by a different path, so paths say nothing.
"""

import os
import re

from . import db
from .enrichment import local_path
from .integrations import IntegrationError
from .models import MediaIdentity, MediaPart, utcnow
from .services import (
    _as_datetime,
    client,
    configured,
    reconciliation_state,
    setting,
)

LOW_SPACE = 20 * 1024**3
APPS = {"sonarr": "shows", "radarr": "films"}
OK, INFO, WARN, BAD = "ok", "info", "warn", "bad"
SECRET = re.compile(r"(?i)((?:api_?key|token|password|passwd|r)=)[^&\s\"']+")


def line(state, text, help=None, fix=None, app=None):
    return {"state": state, "text": text, "help": help, "fix": fix, "app": app}


def _said(failures):
    """What an app said was wrong, without any key it put in an address."""
    words = [f.get("errorMessage") or "" for f in failures or []]
    words = [w.strip().rstrip(".") + "." for w in words if w.strip()]
    return SECRET.sub(r"\1…", " ".join(words))


def _tested(app, kind):
    """{id: what's wrong} for the search sites or download apps that failed."""
    failed = {}
    for row in app.test_all(kind) or []:
        problems = [
            f
            for f in row.get("validationFailures") or []
            if not f.get("isWarning") and f.get("severity") != "warning"
        ]
        if not row.get("isValid", True) and problems:
            failed[row.get("id")] = _said(problems) or "It didn't say why."
    return failed


def finding(kind, app):
    name = kind.title()
    sites = app.providers("indexer") or []
    if not sites:
        return [
            line(
                BAD,
                f"{name} has nowhere to search",
                f"Add a search site in {name}: Settings → Indexers.",
            )
        ]
    on = [s for s in sites if s.get("enableAutomaticSearch") or s.get("enableRss")]
    if not on:
        return [
            line(
                BAD,
                f"All of {name}'s search sites are switched off",
                f"Turn one on in {name}: Settings → Indexers.",
            )
        ]
    failed = _tested(app, "indexer")
    rows = [
        line(
            BAD if len(failed) >= len(on) else WARN,
            f"{name} can't search {site['name']}",
            f"It said: {failed[site['id']]} If it's the key or an account that "
            f"ran out, correct it in {name}: Settings → Indexers.",
        )
        for site in on
        if site["id"] in failed
    ]
    good = [s["name"] for s in on if s["id"] not in failed]
    if good:
        rows.append(line(OK, f"{name} can search {_list(good)}"))
        if not any(s.get("enableRss") for s in on):
            rows.append(
                line(
                    WARN,
                    f"{name} won't notice new releases by itself",
                    f"Turn on RSS for a search site in {name}: Settings → Indexers.",
                )
            )
    return rows


def downloading(kind, app):
    name = kind.title()
    clients = app.providers("downloadclient") or []
    on = [c for c in clients if c.get("enable")]
    if not on:
        return [
            line(
                BAD,
                f"{name}'s download app is switched off"
                if clients
                else f"{name} has no download app",
                f"{'Turn it on' if clients else 'Add one, such as SABnzbd,'} in "
                f"{name}: Settings → Download Clients.",
            )
        ]
    failed = _tested(app, "downloadclient")
    rows = [
        line(
            BAD if len(failed) >= len(on) else WARN,
            f"{name} can't use {c['name']}",
            f"It said: {failed[c['id']]} Check that {c['name']} is running, then "
            f"its address and key in {name}: Settings → Download Clients.",
        )
        for c in on
        if c["id"] in failed
    ]
    good = [c["name"] for c in on if c["id"] not in failed]
    if good:
        rows.append(line(OK, f"{name} can download with {_list(good)}"))
    if (app.download_handling() or {}).get("enableCompletedDownloadHandling") is False:
        rows.append(
            line(
                BAD,
                f"{name} leaves finished downloads where they are",
                "They never reach the library.",
                fix=("handling", "Fix it"),
                app=kind,
            )
        )
    return rows


def _titles(kind, app):
    """(folder of the title, its id) for each title that has a file."""
    if kind == "radarr":
        return [
            (m.get("path"), m["id"]) for m in app.movies() or [] if m.get("hasFile")
        ]
    return [
        (s.get("path"), s["id"])
        for s in app.series() or []
        if (s.get("statistics") or {}).get("episodeFileCount")
    ]


def _within(path, folder):
    folder = folder.rstrip("/\\")
    return (path or "").startswith((folder + "/", folder + "\\"))


def folders(kind, app, jellyfin_ok):
    from .routes import size_label

    name, what = kind.title(), APPS[kind]
    roots = app.root_folders() or []
    if not roots:
        return [
            line(
                BAD,
                f"{name} doesn't know where to put {what}",
                f"Add a folder in {name}: Settings → Media Management → Root Folders.",
            )
        ]
    column = MediaIdentity.sonarr_id if kind == "sonarr" else MediaIdentity.radarr_id
    seen = {
        arr_id
        for (arr_id,) in db.session.query(column).filter(
            column.isnot(None),
            MediaIdentity.jellyfin_id.isnot(None),
            MediaIdentity.missing_since.is_(None),
        )
    }
    titles = _titles(kind, app)
    rows = []
    for root in roots:
        path = root["path"]
        if root.get("accessible") is False:
            rows.append(
                line(
                    BAD,
                    f"{name} can't open {path}",
                    "Is the drive plugged in, or the network folder connected? "
                    f"{name} also needs permission to write there.",
                )
            )
            continue
        free = root.get("freeSpace")
        if free is not None and free < LOW_SPACE:
            rows.append(
                line(
                    WARN,
                    f"Only {size_label(free)} left in {path}",
                    f"{name} stops saving {what} when it's full.",
                )
            )
        here = [arr_id for where, arr_id in titles if _within(where, path)]
        if not here:
            rows.append(line(OK, f"{name} can open {path}", "Nothing is in it yet."))
        elif not jellyfin_ok:
            rows.append(line(OK, f"{name} can open {path}"))
        elif not seen:
            rows.append(
                line(
                    INFO,
                    f"{name} can open {path}",
                    "Press Sync now on Home, then check again to see whether "
                    "Jellyfin has what's in it.",
                )
            )
        elif any(arr_id in seen for arr_id in here):
            rows.append(line(OK, f"{name} saves to {path}, and Jellyfin has it"))
        else:
            rows.append(
                line(
                    BAD,
                    f"Jellyfin has none of the {what} in {path}",
                    "Add that folder to a library in Jellyfin: Dashboard → "
                    "Libraries. If it's there already, ask Jellyfin to look again.",
                    fix=("scan", "Ask Jellyfin to look again"),
                    app="jellyfin",
                )
            )
    return rows


def own_words(kind, app, covered):
    """What the app warns about by itself, unless a step above says it."""
    rows = []
    for message in app.warnings() or []:
        source = message.get("source") or ""
        if message.get("type") not in ("warning", "error") or source == "UpdateCheck":
            continue
        if any(source.startswith(part) for part in covered):
            continue
        rows.append(
            line(
                BAD if message["type"] == "error" else WARN,
                f"{kind.title()} has a warning",
                SECRET.sub(r"\1…", message.get("message") or ""),
            )
        )
    return rows


def reading_files(kinds):
    """Whether Curatarr itself can open the files, which only Care needs."""
    rows = []
    for kind, part_kind in (("sonarr", "episode"), ("radarr", "movie_file")):
        if kind not in kinds:
            continue
        newest = [
            path
            for (path,) in db.session.query(MediaPart.file_path)
            .filter(
                MediaPart.kind == part_kind,
                MediaPart.has_file.is_(True),
                MediaPart.file_path.isnot(None),
            )
            .order_by(MediaPart.updated_at.desc())
            .limit(3)
        ]
        if not newest:
            continue
        if any(os.access(local_path(path), os.R_OK) for path in newest):
            rows.append(line(OK, f"Curatarr can open your {APPS[kind]}"))
        else:
            rows.append(
                line(
                    INFO,
                    f"Curatarr can't open your {APPS[kind]} itself",
                    "Only needed for chapters, subtitles, skip buttons and file "
                    "checks. If the folder has another path here, add it in "
                    "Settings → Care → Paths & tools.",
                )
            )
    return rows


def _list(names):
    return " and ".join([", ".join(names[:-1]), names[-1]] if names[1:] else names)


def _tried(step, kind):
    """One step's lines; an app that stops answering halfway is a line too."""
    try:
        return step()
    except IntegrationError:
        db.session.rollback()
        return [
            line(
                WARN,
                f"{kind.title()} didn't answer this one",
                "Check again in a minute.",
            )
        ]


def _apps():
    """The lines about the apps themselves, and those that answer."""
    rows, up = [], {}
    for kind in ("jellyfin", *APPS):
        name = kind.title()
        if not configured(kind):
            if kind == "jellyfin":
                rows.append(
                    line(
                        BAD,
                        "Jellyfin isn't connected",
                        "Add it in Settings → Connections.",
                    )
                )
            continue
        try:
            app = client(kind)
            app.health()
        except IntegrationError as exc:
            refused = exc.status_code in (401, 403)
            rows.append(
                line(
                    BAD,
                    f"{name} refused Curatarr's key"
                    if refused
                    else f"{name} isn't answering",
                    "Copy its API key again into Settings → Connections."
                    if refused
                    else "Is it running? If it moved, correct its address in "
                    "Settings → Connections.",
                )
            )
            continue
        up[kind] = app
        rows.append(line(OK, f"{name} answers"))
    if not any(configured(kind) for kind in APPS):
        rows.append(
            line(
                BAD,
                "Neither Sonarr nor Radarr is connected",
                "Sonarr gets shows and Radarr gets films. Add one or both in "
                "Settings → Connections.",
            )
        )
    beat = _as_datetime(setting("worker_heartbeat_at"))
    # A long job keeps it from checking in, so only a real silence counts.
    if (beat and (utcnow() - beat).total_seconds() < 10 * 60) or (
        reconciliation_state()["state"] == "running"
    ):
        rows.append(line(OK, "Curatarr's background jobs are running"))
    else:
        rows.append(
            line(
                BAD,
                "Curatarr's background jobs aren't running",
                "Nothing happens by itself until they are. Restart Curatarr's "
                "worker (curatarr-worker).",
            )
        )
    return rows, up


def _playback():
    heard = setting("webhook_last_delivery")
    if heard:
        return line(OK, "Jellyfin tells Curatarr what's being watched")
    return line(
        INFO,
        "Curatarr hasn't heard from Jellyfin about anything played",
        "It looks every hour anyway. For news straight away, set up the webhook "
        "in Settings → Connections.",
    )


def check():
    """The steps in the order a title goes through them, each with its lines."""
    apps, up = _apps()
    arrs = [(kind, up[kind]) for kind in APPS if kind in up]
    find, get, put, words = [], [], [], []
    for kind, app in arrs:
        found = _tried(lambda k=kind, a=app: finding(k, a), kind)
        got = _tried(lambda k=kind, a=app: downloading(k, a), kind)
        kept = _tried(lambda k=kind, a=app: folders(k, a, "jellyfin" in up), kind)
        covered = [
            source
            for rows, source in (
                (found, "Indexer"),
                (got, "DownloadClient"),
                (kept, "RootFolder"),
            )
            if any(row["state"] in (WARN, BAD) for row in rows)
        ]
        words += _tried(lambda k=kind, a=app, c=covered: own_words(k, a, c), kind)
        find, get, put = find + found, get + got, put + kept
    watch = ([_playback()] if "jellyfin" in up else []) + reading_files(up)
    steps = [
        ("The apps", apps),
        ("Finding copies", find),
        ("Downloading", get),
        ("Into the library", put),
        ("Watching", watch),
        ("Anything else they say", words),
    ]
    steps = [{"name": name, "lines": rows} for name, rows in steps if rows]
    return {
        "steps": steps,
        "trouble": sum(
            row["state"] in (WARN, BAD) for step in steps for row in step["lines"]
        ),
    }


def fix(what, kind):
    """Do what a line's button says. Returns what to tell the person."""
    if what == "handling" and kind in APPS:
        app = client(kind)
        app.save_download_handling(
            app.download_handling() | {"enableCompletedDownloadHandling": True}
        )
        return f"{kind.title()} now moves finished downloads into the library."
    if what == "scan" and kind == "jellyfin":
        client("jellyfin").scan_libraries()
        return (
            "Jellyfin is looking through its libraries. Check again in a few minutes."
        )
    raise ValueError("Unknown fix")
