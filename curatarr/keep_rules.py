"""What goes first: rules that keep some titles longer than others.

Cleanup takes the title nobody has watched for longest. Each rule here makes
the titles it covers count as watched (or, unplayed, added) that many days
later, or earlier, so "directed by X: 1 year longer" and "on this import
list: 6 months sooner" are both in the same plain unit, and add up. They only
change the order and, for longer, when a title is old enough to go: a
favourite is still last and Never Purge is still never.

Which titles a rule covers is worked out when it's saved and at every sync
(refresh), and kept: the worker's ranking never waits on Jellyfin or Radarr.
"""

import uuid

from . import db
from .integrations import IntegrationError
from .models import LifecycleAction, MediaIdentity

RULES_KEY = "keep_rules"  # [{"id", "kind", "value", "name", "days"}]
TITLES_KEY = "keep_rule_titles"  # {rule id: [media ids]}
MARKS_KEY = "keep_marks"  # {media id: days}, set on a title's own page

OWN = "Set on its own page"
KINDS = {
    "director": "Directed by",
    "list": "On the import list",
    "added": "Added by",
    "genre": "Genre",
}
ADDED = {
    "person": "Someone, by hand or by asking for it",
    "any-list": "Any import list",
}
AMOUNTS = {
    730: "Keep 2 years longer",
    365: "Keep 1 year longer",
    180: "Keep 6 months longer",
    90: "Keep 3 months longer",
    -90: "Go 3 months sooner",
    -180: "Go 6 months sooner",
    -365: "Go 1 year sooner",
}


def amount(days) -> str:
    """A rule's effect, or several added together, in words."""
    if days in AMOUNTS:
        return AMOUNTS[days]
    if not days:
        return "No change"
    years, rest = divmod(abs(days), 365)
    months = round(rest / 30)
    parts = [
        f"{n} {word}{'' if n == 1 else 's'}"
        for n, word in ((years, "year"), (months, "month"))
        if n
    ]
    length = " and ".join(parts) or f"{abs(days)} days"
    return f"Keep {length} longer" if days > 0 else f"Go {length} sooner"


def rules() -> list[dict]:
    from .services import setting

    return list(setting(RULES_KEY, []) or [])


def label(rule) -> str:
    if rule["kind"] == "added":
        return f"Added by {rule['name'][0].lower()}{rule['name'][1:]}"
    return f"{KINDS[rule['kind']]} {rule['name']}".replace("Genre ", "Genre: ")


def _here():
    return db.session.query(MediaIdentity).filter(MediaIdentity.missing_since.is_(None))


def genres() -> list[str]:
    return sorted({g for media in _here() for g in media.genres or [] if g})


def import_lists() -> list[tuple[str, str]]:
    """[("radarr:3", "Horror - TMDb Popular")], for choosing one."""
    from .services import client, configured

    found = []
    for app in ("radarr", "sonarr"):
        if not configured(app):
            continue
        try:
            entries = client(app).import_lists() or []
        except IntegrationError:
            continue
        found += [(f"{app}:{e['id']}", e.get("name") or "A list") for e in entries]
    return sorted(found, key=lambda row: row[1].lower())


def covered() -> dict[str, list[str]]:
    from .services import setting

    return setting(TITLES_KEY, {}) or {}


def marked() -> list[tuple]:
    """Titles with their own setting: [(title, days)]."""
    from .services import setting

    marks = setting(MARKS_KEY, {}) or {}
    rows = _here().filter(MediaIdentity.id.in_(marks)).order_by(MediaIdentity.title)
    return [(media, marks[media.id]) for media in rows]


def add(kind, value, days) -> dict:
    """Save a rule. ValueError says what's wrong, in words for the page."""
    from .services import client, set_setting

    value = (value or "").strip()
    if kind not in KINDS or days not in AMOUNTS:
        raise ValueError("Choose what the rule is about and how long.")
    if not value:
        raise ValueError("Say which one the rule is about.")
    if kind == "director":
        found = client("jellyfin").directors(value)
        name = next((n for n in found if n.casefold() == value.casefold()), None)
        if name is None and len(found) == 1:
            name = found[0]
        if name is None:
            raise ValueError(
                f"Which one: {', '.join(found[:6])}? Type the full name."
                if found
                else f"Jellyfin has no director called “{value}”. Check the spelling."
            )
        value = name
    elif kind == "list":
        name = dict(import_lists()).get(value)
    elif kind == "added":
        name = ADDED.get(value)
    else:
        name = next((g for g in genres() if g.casefold() == value.casefold()), None)
        value = name or value
    if not name:
        raise ValueError("That isn't there any more. Reload the page and choose again.")
    kept = rules()
    rule = next((r for r in kept if (r["kind"], r["value"]) == (kind, value)), None)
    if rule is None:
        rule = {"id": uuid.uuid4().hex[:12], "kind": kind, "value": value}
        kept.append(rule)
    rule |= {"name": name, "days": days}
    titles = _matches(rule)  # before saving: nothing half-saved if it fails
    set_setting(RULES_KEY, kept)
    _keep_titles({rule["id"]: titles})
    return rule


def remove(rule_id) -> None:
    from .services import set_setting

    set_setting(RULES_KEY, [r for r in rules() if r["id"] != rule_id])
    _keep_titles({})


def mark(media, days) -> None:
    """One title's own setting, from its page. 0 takes it off."""
    from .services import set_setting, setting

    if days and days not in AMOUNTS:
        raise ValueError("Choose one of the lengths.")
    marks = dict(setting(MARKS_KEY, {}) or {})
    marks.pop(media.id, None)
    if days:
        marks[media.id] = days
    set_setting(MARKS_KEY, marks)
    db.session.commit()
    _forget()


def _keep_titles(found) -> None:
    from .services import set_setting, setting

    wanted = {r["id"] for r in rules()}
    kept = dict(setting(TITLES_KEY, {}) or {}) | found
    set_setting(TITLES_KEY, {k: v for k, v in kept.items() if k in wanted})
    db.session.commit()
    _forget()


def _forget():
    from . import curation

    curation.forget()


def refresh() -> int:
    """After a sync: which titles each rule covers now. A rule whose app
    doesn't answer keeps the titles it had."""
    found = {}
    for rule in rules():
        try:
            found[rule["id"]] = _matches(rule)
        except IntegrationError:
            continue
    if found:
        _keep_titles(found)
    return len(found)


def _matches(rule) -> list[str]:
    from .leaving_collection import _norm
    from .services import client

    kind, value = rule["kind"], rule["value"]
    if kind == "director":
        ids = {_norm(i) for i in client("jellyfin").directed_by(value)}
        db.session.commit()
        return sorted(
            m.id for m in _here() if m.jellyfin_id and _norm(m.jellyfin_id) in ids
        )
    if kind == "genre":
        return sorted(m.id for m in _here() if value in (m.genres or []))
    if kind == "list":
        return _on_list(value, rule["name"])
    return _added_by(value)


def _listed_text(media) -> str:
    """The import lists recorded as having had it when it arrived, as
    ", one, another, " (a list's own name can have a comma in it)."""
    for reason in (media.origin or {}).get("reasons") or []:
        text = reason.get("text") or ""
        if "import list" in text and ": " in text:
            return f", {text.split(': ', 1)[1]}, "
    return ""


def acting() -> bool:
    """Whether anything takes titles in this order: cleanup for free space, a
    size limit or unwatched titles is on somewhere, or Last call is."""
    from .last_call import options
    from .models import Library
    from .policy import effective_policy
    from .services import setting

    overall = setting("global_policy", {}) or {}
    for library in db.session.query(Library):
        if not library.managed:
            continue
        own = library.policy.policy_json if library.policy else {}
        policy, _ = effective_policy(
            "series" if library.media_type == "tv" else "movie", overall, own
        )
        if any(
            policy[key]
            for key in ("free_space_enabled", "quota_enabled", "inactivity_cleanup")
        ):
            return True
    return bool(options()["last_call"])


def _on_list(value, name) -> list[str]:
    """On it now, or on it when it arrived (popular lists turn over)."""
    from .services import client

    app, _, list_id = value.partition(":")
    now = set()
    if app == "radarr":  # Sonarr doesn't say what's on its lists
        now = {
            m.get("tmdbId")
            for m in client("radarr").list_movies() or []
            if int(list_id) in (m.get("lists") or [])
        }
        db.session.commit()
    media_type = "movie" if app == "radarr" else "series"
    return sorted(
        m.id
        for m in _here().filter(MediaIdentity.media_type == media_type)
        if (m.tmdb_id and m.tmdb_id in now) or f", {name}, " in _listed_text(m)
    )


def _added_by(value) -> list[str]:
    from .curation import LISTS_KEY, REQUESTS_KEY
    from .origin import HAND
    from .services import setting

    if value == "any-list":
        listed = set(setting(LISTS_KEY, []) or [])
        return sorted(m.id for m in _here() if m.id in listed or _listed_text(m))
    people = set(setting(REQUESTS_KEY, {}) or {})
    films = set()
    for action in db.session.query(LifecycleAction).filter(
        LifecycleAction.action_type.in_(("show_added", "film_added")),
        LifecycleAction.state == "SUCCEEDED",
    ):
        payload = action.payload_json or {}
        if payload.get("by_person"):  # not Find Favorites
            people.add(action.media_identity_id)
            films.add(payload.get("tmdb_id"))
    return sorted(
        m.id
        for m in _here()
        if m.id in people
        or (m.media_type == "movie" and m.tmdb_id and m.tmdb_id in films)
        or (m.origin or {}).get("short") == HAND
    )


def load() -> dict:
    """{media id: [(why, days)]}, for curation's short-lived cache."""
    from .services import setting

    found, titles = {}, setting(TITLES_KEY, {}) or {}
    for rule in rules():
        for media_id in titles.get(rule["id"]) or []:
            found.setdefault(media_id, []).append((label(rule), rule["days"]))
    for media_id, days in (setting(MARKS_KEY, {}) or {}).items():
        found.setdefault(media_id, []).append((OWN, days))
    return found


def why(media_id) -> list[tuple[str, int]]:
    """The rules that cover a title: [(which, days)]."""
    from .curation import _context

    return _context()["keep"].get(media_id) or []


def days(media_id) -> int:
    return sum(n for _, n in why(media_id))


def own(media_id) -> int:
    from .services import setting

    return (setting(MARKS_KEY, {}) or {}).get(media_id) or 0
