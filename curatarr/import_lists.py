"""Library → Lists: Sonarr's and Radarr's import lists, which add titles by
themselves: what's on each, and turning one off."""

from . import db
from .integrations import IntegrationError
from .models import MediaIdentity

APPS = {"radarr": "Radarr", "sonarr": "Sonarr"}
ADDS = {"radarr": "enableAuto", "sonarr": "enableAutomaticAdd"}


def _shown(app, entry, profiles) -> dict:
    return {
        "app": app,
        "app_name": APPS[app],
        "id": entry["id"],
        "name": entry.get("name") or "A list",
        "source": entry.get("implementationName") or "",
        "on": entry.get("enabled", True) is not False and bool(entry.get(ADDS[app])),
        "quality": profiles.get(entry.get("qualityProfileId")),
    }


def every() -> tuple[list[dict], list[str]]:
    """Every list with its counts, and the apps that didn't answer."""
    from . import keep_rules
    from .services import client, configured

    rules = {r["value"]: r for r in keep_rules.rules() if r["kind"] == "list"}
    found, failed = [], []
    for app, app_name in APPS.items():
        if not configured(app):
            continue
        arr = client(app)
        db.session.commit()  # nothing held while they answer
        try:
            entries = arr.import_lists() or []
            profiles = {p["id"]: p["name"] for p in arr.quality_profiles() or []}
            films = (arr.list_movies() or []) if app == "radarr" else None
        except IntegrationError:
            failed.append(app_name)
            continue
        for entry in entries:
            row = _shown(app, entry, profiles)
            row["rule"] = rules.get(f"{app}:{entry['id']}")
            if films is not None:
                on = [f for f in films if entry["id"] in (f.get("lists") or [])]
                row["total"] = len(on)
                row["here"] = sum(bool(f.get("isExisting")) for f in on)
            found.append(row)
    found.sort(key=lambda r: (r["app"], not r["on"], r["name"].lower()))
    return found, failed


def one(app, list_id) -> tuple[dict, list[dict]] | None:
    """A Radarr list and the films on it, newest first; None if it's gone."""
    from .services import client

    arr = client(app)
    db.session.commit()
    entry = next((e for e in arr.import_lists() or [] if e["id"] == list_id), None)
    if entry is None:
        return None
    films = [f for f in arr.list_movies() or [] if list_id in (f.get("lists") or [])]
    here = {
        m.tmdb_id: m
        for m in db.session.query(MediaIdentity).filter(
            MediaIdentity.media_type == "movie",
            MediaIdentity.missing_since.is_(None),
            MediaIdentity.tmdb_id.in_([f.get("tmdbId") for f in films]),
        )
    }
    rows = []
    for film in films:
        media = here.get(film.get("tmdbId"))
        rows.append(
            {
                "title": film.get("title") or "Unknown film",
                "year": film.get("year") or None,
                "media": media,
                "state": "In the library"
                if media
                else "In Radarr, not downloaded yet"
                if film.get("isExisting")
                else "Kept out: deleted before"
                if film.get("isExcluded")
                else "Not added",
            }
        )
    rows.sort(key=lambda r: (-(r["year"] or 9999), r["title"]))
    return _shown(app, entry, {}), rows


def switch(app, list_id, on, who=None) -> str:
    """Start or stop a list adding titles. Radarr and Sonarr still read it, so
    Curatarr can go on saying what's on it."""
    from .models import utcnow
    from .services import audit, client

    arr = client(app)
    entry = next((e for e in arr.import_lists() or [] if e["id"] == list_id), None)
    if entry is None:
        raise ValueError(f"{APPS[app]} doesn't have that list any more.")
    entry[ADDS[app]] = on
    if on:
        entry["enabled"] = True
    arr.save_import_list(entry)
    name = entry.get("name") or "A list"
    said = (
        f"“{name}” adds titles again."
        if on
        else f"“{name}” won't add any more titles. What it already added stays."
    )
    audit(
        "import_list_switched",
        None,
        f"{who or 'Someone'} turned {'on' if on else 'off'} an import list: {said}",
        f"import-list:{app}:{list_id}:{utcnow().isoformat()}",
        payload={"service": app, "list": list_id, "on": on},
    )
    db.session.commit()
    return said
