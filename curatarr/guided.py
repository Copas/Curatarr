"""Guided setup: one question a page, from nothing to a working chain.

Whether a step is done is read from the apps themselves, so an app that's set
up already is left exactly as it is, and stopping halfway loses nothing. Only
answers no app holds are saved here.
"""

from . import db
from .integrations import IntegrationError
from .models import Integration, utcnow
from .policy import effective_policy
from .services import client, configured, save_integration, set_setting, setting
from .usenet import (
    CHECKED,
    PROVIDERS,
    SEARCH_SITES,
    SabnzbdClient,
    add_folder,
    connect_sabnzbd,
    known_sites,
    save_provider,
)

ANSWERS = "guided_setup"  # {question: answer}
APPS = {"tv": ("sonarr",), "movies": ("radarr",), "both": ("sonarr", "radarr")}
WHAT = {"sonarr": "shows", "radarr": "films"}
STEPS = (
    ("jellyfin", "Jellyfin"),
    ("want", "What you want"),
    ("apps", "Your apps"),
    ("folders", "Where to keep it"),
    ("usenet", "About Usenet"),
    ("provider", "Your provider"),
    ("site", "Your search site"),
    ("quality", "Picture quality"),
    ("space", "When space runs low"),
    ("people", "Who's watching"),
    ("finish", "Does it all work?"),
)
KEYS = [key for key, _ in STEPS]
# Names Sonarr and Radarr give the profiles they come with, best first.
QUALITY = {
    "small": ("HD-720p", "HD - 720p/1080p"),
    "good": ("HD-1080p", "HD - 720p/1080p"),
    "best": ("Ultra-HD", "HD-1080p"),
}
SPACE = {
    "ask": {
        "free_space_enabled": True,
        "dry_run": False,
        "low_pressure_review_mode": "require_review",
        "critical_pressure_review_mode": "require_review",
    },
    "clean": {
        "free_space_enabled": True,
        "dry_run": False,
        "low_pressure_review_mode": "automatic",
        "critical_pressure_review_mode": "automatic",
    },
    "never": {"free_space_enabled": False, "dry_run": True},
}


def answers() -> dict:
    return setting(ANSWERS, {}) or {}


def answer(question, value):
    set_setting(ANSWERS, answers() | {question: value})
    db.session.commit()


def wanted() -> tuple:
    """The apps needed: what was asked for, or else what's connected."""
    chosen = APPS.get(answers().get("want"))
    return chosen or tuple(k for k in ("sonarr", "radarr") if configured(k))


def sabnzbd():
    """SABnzbd, or None. It's only spoken to here: Sonarr and Radarr are what
    use it from day to day."""
    from .secrets import decrypt_secret

    row = db.session.query(Integration).filter_by(kind="sabnzbd").first()
    if not row or not row.secret_ref:
        return None
    try:
        return SabnzbdClient(row.base_url, decrypt_secret(row.secret_ref))
    except ValueError as exc:
        raise IntegrationError("SABnzbd's key can't be read") from exc


def _each(ask):
    """Whether every app that's needed has it. One that doesn't answer hasn't."""
    kinds = wanted()
    try:
        return bool(kinds) and all(configured(k) and ask(client(k)) for k in kinds)
    except IntegrationError:
        return False


def _fetches(app):
    return any(c.get("enable") for c in app.providers("downloadclient") or [])


def _provider_ready():
    sab = None
    try:
        sab = sabnzbd()
        if sab:
            return any(int(s.get("enable") or 0) for s in sab.servers())
    except IntegrationError:
        return False
    # Set up without Curatarr knowing how: the download app is there already.
    return _each(_fetches)


def _apps_ready():
    return bool(wanted()) and all(map(configured, wanted())) and _each(_fetches)


def _has_titles():
    return _each(
        lambda app: bool(app.series() if hasattr(app, "series") else app.movies())
    )


def progress() -> list[dict]:
    """The steps, each with whether it's done."""
    said = answers()
    has = {
        "jellyfin": configured("jellyfin"),
        "want": bool(wanted()),
        "apps": _apps_ready(),
        "folders": _each(lambda app: app.root_folders()),
        "provider": _provider_ready(),
        "site": _each(lambda app: app.providers("indexer")),
        "space": "space" in said or bool(setting("global_policy")),
        "people": "people" in said or bool(setting("household_user_ids")),
        "finish": bool(said.get("finish")),
    }
    has["usenet"] = "usenet" in said or has["provider"]
    has["quality"] = "quality" in said or _has_titles()
    return [{"key": k, "label": label, "done": has[k]} for k, label in STEPS]


def next_step(steps, after=None) -> str:
    """The first step still to do, looking on from ``after`` first."""
    start = KEYS.index(after) + 1 if after in KEYS else 0
    for step in steps[start:] + steps[:start]:
        if not step["done"]:
            return step["key"]
    return "finish"


# What each page needs to show, and what its form does. A form raises
# ValueError with words for the person; nothing it says is saved then.


def _names(kinds):
    return " and ".join(k.title() for k in kinds)


def show_apps():
    row = db.session.query(Integration).filter_by(kind="sabnzbd").first()
    needed = [k for k in wanted() if not configured(k)]
    try:
        linked = all(_fetches(client(k)) for k in wanted() if k not in needed)
    except IntegrationError:
        linked = False
    return {
        "needed": needed,
        "connected": [k for k in wanted() if k not in needed],
        "ask_sabnzbd": bool(needed) or not linked,
        "sabnzbd_url": row.base_url if row else "",
    }


def save_apps(form):
    for kind in wanted():
        url = form.get(f"{kind}_url", "").strip()
        if url or not configured(kind):
            try:
                save_integration(kind, url, form.get(f"{kind}_key", "").strip())
            except ValueError as exc:
                raise ValueError(_connection_words(kind.title(), exc)) from exc
    to_link = [(k, client(k)) for k in wanted()]
    to_link = [(k, app) for k, app in to_link if not _fetches(app)]
    if not to_link:
        return
    sab = _save_sabnzbd(form.get("sabnzbd_url", ""), form.get("sabnzbd_key", ""))
    for kind, app in to_link:
        try:
            connect_sabnzbd(kind, app, sab)
        except ValueError as exc:
            raise ValueError(
                f"{kind.title()} can't reach SABnzbd at {sab.base_url}. {exc}"
            ) from exc


def _connection_words(name, exc):
    """Why an app couldn't be connected: a wrong key isn't a wrong address."""
    if getattr(exc.__cause__, "status_code", None) in {401, 403}:
        return f"{name} answered, but it didn't accept that key. Copy it again."
    if isinstance(exc.__cause__, IntegrationError):
        return f"{name} didn't answer at that address. Is it running?"
    return f"{name}: {exc}."


def _save_sabnzbd(url, key):
    from .secrets import encrypt_secret

    known = sabnzbd()
    if not url.strip() and known:
        return known
    if not key.strip() and known:
        key = known.api_key
    if not url.strip() or not key.strip():
        raise ValueError("SABnzbd needs its address and its API key.")
    try:
        sab = SabnzbdClient(url, key.strip())
    except ValueError as exc:
        raise ValueError("SABnzbd's address should start with http://") from exc
    try:
        version = sab.version()
    except IntegrationError as exc:
        raise ValueError(
            "SABnzbd turned that down. Copy the API key again from its Config → "
            "General page: there are two, and it's the one called API Key."
            if exc.status_code in {401, 403}
            else "SABnzbd didn't answer at that address."
        ) from exc
    row = db.session.query(Integration).filter_by(kind="sabnzbd").first()
    if not row:
        row = Integration(kind="sabnzbd")
        db.session.add(row)
    row.base_url, row.secret_ref = sab.base_url, encrypt_secret(sab.api_key)
    row.detected_version, row.health_state = version, "healthy"
    row.last_health_at = utcnow()
    db.session.commit()
    return sab


def show_folders():
    rows = []
    for kind in wanted():
        roots = client(kind).root_folders() or []
        rows.append({"kind": kind, "what": WHAT[kind], "roots": roots})
    return {"rows": rows}


def save_folders(form):
    for kind in wanted():
        path = form.get(kind, "").strip()
        if not path:
            if client(kind).root_folders():
                continue
            raise ValueError(f"Say where to keep {WHAT[kind]}.")
        try:
            add_folder(client(kind), path)
        except ValueError as exc:
            raise ValueError(f"{WHAT[kind].title()}: {exc}") from exc


def show_provider():
    sab = sabnzbd()
    return {"sabnzbd": sab, "servers": sab.servers() if sab else []}


def save_provider_login(form):
    sab = sabnzbd()
    if sab is None:
        raise ValueError("Connect SABnzbd first.")
    host = form.get("host", "").strip().removeprefix("https://").strip("/")
    try:
        port = int(form.get("port") or 563)
        connections = int(form.get("connections") or 8)
    except ValueError as exc:
        raise ValueError("The port and connections are numbers.") from exc
    if not host or "/" in host or " " in host:
        raise ValueError("The server's address looks like news.example.com.")
    if not 1 <= port <= 65535 or not 1 <= connections <= 500:
        raise ValueError("That port or number of connections isn't possible.")
    server = {
        "host": host,
        "port": port,
        "ssl": form.get("ssl") == "1",
        "username": form.get("username", "").strip(),
        "password": form.get("password", ""),
        "connections": connections,
    }
    works, words = sab.test_server(server)
    if not works:
        password = server["password"]
        if password:
            words = words.replace(password, "…")
        if words.startswith(("481", "482", "452")) or "authentic" in words.lower():
            raise ValueError(
                "The provider didn't accept that username and password. They're "
                "often different from the ones for its website."
            )
        raise ValueError(f"That didn't work. SABnzbd said: {words}")
    sab.save_server(server)


def show_usenet():
    return {
        "providers": PROVIDERS,
        "search_sites": SEARCH_SITES,
        "checked": CHECKED,
    }


def show_site():
    kinds = wanted()
    return {"sites": sorted(known_sites(client(kinds[0]))) if kinds else []}


def save_site(form):
    name, key = form.get("site", "").strip(), form.get("key", "").strip()
    own = form.get("address", "").strip()
    kinds = wanted()
    if not kinds:
        raise ValueError("Choose what you want first.")
    if not key:
        raise ValueError("Paste the site's API key.")
    if name == "other":
        from .integrations import normalized_url

        try:
            url = normalized_url(own)
        except ValueError as exc:
            raise ValueError("Give the site's address, with https://") from exc
        name = url.split("//", 1)[1].split("/")[0]
    else:
        url = known_sites(client(kinds[0])).get(name)
        if not url:
            raise ValueError("Choose a site.")
    for kind in kinds:
        try:
            save_provider(
                client(kind),
                "indexer",
                "Newznab",
                name,
                {"baseUrl": url, "apiKey": key},
            )
        except ValueError as exc:
            raise ValueError(f"{name}: {_site_words(str(exc))}") from exc


def _site_words(words):
    low = words.lower()
    if (
        "invalid credentials" in low
        or "api key" in low
        or "apikey" in low.split("?")[0]
    ):
        return "it didn't accept that key. Copy it again from your account there."
    if "resolve" in low or "refused" in low or "timed out" in low:
        return "it couldn't be reached. Is the address right, and is the site up?"
    return words


def save_quality(form):
    choice = form.get("quality")
    if choice not in QUALITY:
        raise ValueError("Choose one.")
    for kind in wanted():
        if profile_for(kind, client(kind).quality_profiles() or [], choice) is None:
            raise ValueError(f"{kind.title()} has no profile for that. Choose another.")
    answer("quality", choice)


def profile_for(kind, profiles, choice=None):
    """The id of the profile that fits the answer, or None."""
    names = {p["name"]: p["id"] for p in profiles}
    for name in QUALITY.get(choice or answers().get("quality"), ()):
        if name in names:
            return names[name]
    return None


def save_space(form):
    choice = form.get("space")
    if choice not in SPACE:
        raise ValueError("Choose one.")
    if setting("global_policy"):
        # Someone's own cleanup rules are never written over from here.
        raise ValueError(
            "Cleanup has been set up already. Change it in Settings → Cleanup."
        )
    values = dict(SPACE[choice])
    if values["free_space_enabled"]:
        roots = [r for k in wanted() for r in client(k).root_folders() or []]
        if not roots:
            raise ValueError("Choose where to keep things first.")
        values["disk_path"] = roots[0]["path"]
    for media_type in ("series", "movie"):
        effective_policy(media_type, values, {})
    set_setting("global_policy", values)
    answer("space", choice)


def household():
    """The people in Jellyfin who could be let in, and who is."""
    users = client("jellyfin").users()
    return [
        {"id": str(u["Id"]), "name": u.get("Name") or "Someone"}
        for u in users
        if isinstance(u, dict) and u.get("Id")
        if not (u.get("Policy") or {}).get("IsAdministrator")
        and not (u.get("Policy") or {}).get("IsDisabled")
    ]


def show_people():
    return {"people": household(), "let_in": set(setting("household_user_ids", []))}


def save_people(form):
    chosen = set(form.getlist("user_id"))
    if not chosen <= {p["id"] for p in household()}:
        raise ValueError("Choose from the people listed.")
    set_setting("household_user_ids", sorted(chosen))
    answer("people", True)


def save_want(form):
    choice = form.get("want")
    if choice not in APPS:
        raise ValueError("Choose one.")
    answer("want", choice)


def save_jellyfin(form):
    try:
        save_integration(
            "jellyfin", form.get("url", "").strip(), form.get("key", "").strip()
        )
    except ValueError as exc:
        raise ValueError(_connection_words("Jellyfin", exc)) from exc


SHOW = {
    "apps": show_apps,
    "folders": show_folders,
    "usenet": show_usenet,
    "provider": show_provider,
    "site": show_site,
    "people": show_people,
}
SAVE = {
    "jellyfin": save_jellyfin,
    "want": save_want,
    "apps": save_apps,
    "folders": save_folders,
    "usenet": lambda form: answer("usenet", True),
    "provider": save_provider_login,
    "site": save_site,
    "quality": save_quality,
    "space": save_space,
    "people": save_people,
    "finish": lambda form: answer("finish", True),
}
