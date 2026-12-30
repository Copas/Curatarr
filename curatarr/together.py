"""The one install of everything (everything/compose.yaml): Jellyfin, Sonarr,
Radarr, SABnzbd and Curatarr side by side, introduced to each other.

``python -m curatarr.together`` runs before any of them starts. It gives each
helper a key only it and Curatarr know, and makes the folders they share. The
rest waits for the first page someone opens, where they choose the name and
password they'll use for both Jellyfin and Curatarr (/welcome).
"""

import json
import os
import re
import secrets
from pathlib import Path

import requests
from flask import current_app

from . import db
from .integrations import IntegrationError, JellyfinClient
from .observability import log_operation
from .services import client, configured, save_integration, set_setting, setting

ADDRESS = {
    "jellyfin": "http://jellyfin:8096",
    "sonarr": "http://sonarr:8989",
    "radarr": "http://radarr:7878",
    "sabnzbd": "http://sabnzbd:8080",
}
# What each answers once it has really started. (A starting Jellyfin already
# answers questions about itself, and refuses everything else.)
AWAKE = {
    "jellyfin": "/health",
    "sonarr": "/ping",
    "radarr": "/ping",
    "sabnzbd": "/api?mode=version",
}
FOLDER = {"sonarr": "/data/media/tv", "radarr": "/data/media/movies"}
LIBRARY = {
    "sonarr": ("Shows", "tvshows"),
    "radarr": ("Movies", "movies"),
}
DONE = "together_connected"
PLUGIN = "together_plugin"
# Curatarr as Jellyfin reaches it.
OURS = "http://web:8787"
# Ollama, for whoever installs it on the computer itself.
OLLAMA = "http://host.docker.internal:11434"


def on() -> bool:
    return bool(current_app.config.get("TOGETHER"))


# --- Before anything starts -------------------------------------------------


def prepare(configs=Path("/configs"), data=Path("/data"), uid=1000, gid=1000):
    """Keys and folders. Run every time: what's there already is kept."""
    ours = configs / "curatarr"
    ours.mkdir(parents=True, exist_ok=True)
    kept = ours / "together.json"
    keys = json.loads(kept.read_text()) if kept.exists() else {}
    for name in ("sonarr", "radarr", "sabnzbd", "secret"):
        keys.setdefault(name, secrets.token_hex(32 if name == "secret" else 16))
    _write(kept, json.dumps(keys))
    for app in ("sonarr", "radarr"):
        # Only on the first start: afterwards the file is the app's own.
        if not (configs / app / "config.xml").exists():
            _write(
                configs / app / "config.xml",
                f"<Config>\n  <ApiKey>{keys[app]}</ApiKey>\n</Config>\n",
            )
    if not (configs / "sabnzbd" / "sabnzbd.ini").exists():
        _write(
            configs / "sabnzbd" / "sabnzbd.ini",
            "[misc]\n"
            f"api_key = {keys['sabnzbd']}\n"
            # It turns away names it doesn't know.
            "host_whitelist = sabnzbd,\n"
            # Where Sonarr and Radarr see it too, on the same drive as the
            # library, so a finished download is moved and not copied.
            "download_dir = /data/usenet/incomplete\n"
            "complete_dir = /data/usenet/complete\n",
        )
    for folder in ("media/tv", "media/movies", "usenet/incomplete", "usenet/complete"):
        path = data
        for part in folder.split("/"):
            path = path / part
            if not path.exists():
                path.mkdir()
                _give(path, uid, gid)
    for folder in ("media/tv", "media/movies"):
        # Jellyfin skips a library with nothing in it, and then ignores being
        # told about the first film to arrive there.
        marker = data / folder / ".curatarr"
        if not marker.exists():
            marker.write_text("Keeps this folder from being empty. Leave it here.\n")
            _give(marker, uid, gid)
    for folder in configs.iterdir():
        for path in (folder, *folder.rglob("*")):
            _give(path, uid, gid)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_name(path.name + ".new")
    with os.fdopen(
        os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w"
    ) as f:
        f.write(text)
    fresh.replace(path)


def _give(path, uid, gid):
    """To the account everything runs as. A Windows drive or a network folder
    has no such owners, and refuses."""
    try:
        if (path.lstat().st_uid, path.lstat().st_gid) != (uid, gid):
            os.chown(path, uid, gid, follow_symlinks=False)
    except OSError:
        pass


def saved_keys() -> dict:
    path = Path(os.getenv("CURATARR_DATA_DIR") or "/config") / "together.json"
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


# --- The first page ----------------------------------------------------------


def asleep() -> list[str]:
    """The apps that haven't finished starting."""
    return [kind for kind in ADDRESS if not _awake(kind)]


def _awake(kind):
    try:
        return requests.get(ADDRESS[kind] + AWAKE[kind], timeout=3).status_code == 200
    except requests.RequestException:
        return False


def is_new() -> bool:
    """Whether nobody has set Jellyfin up. An unanswered question is a no, so
    a Jellyfin that's down shows the sign-in page as usual."""
    if configured("jellyfin"):
        return False
    try:
        about = JellyfinClient(ADDRESS["jellyfin"], "").request(
            "GET", "/System/Info/Public", attempts=1
        )
    except IntegrationError:
        return False
    return isinstance(about, dict) and about.get("StartupWizardCompleted") is False


def create_account(name, password, language=None, country=None):
    """Jellyfin's own first questions, answered for them. It asks only while
    it's new, so this can't change an account afterwards."""
    jellyfin = JellyfinClient(ADDRESS["jellyfin"], "")
    language = language if re.fullmatch(r"[a-z]{2}", language or "") else "en"
    country = country if re.fullmatch(r"[A-Z]{2}", country or "") else "US"
    jellyfin.request(
        "POST",
        "/Startup/Configuration",
        json={
            "UICulture": f"{language}-{country}",
            "MetadataCountryCode": country,
            "PreferredMetadataLanguage": language,
        },
    )
    # Asking who the first user is makes one, to be renamed.
    jellyfin.request("GET", "/Startup/User")
    jellyfin.request("POST", "/Startup/User", json={"Name": name, "Password": password})
    jellyfin.request(
        "POST",
        "/Startup/RemoteAccess",
        json={"EnableRemoteAccess": True, "EnableAutomaticPortMapping": False},
    )
    jellyfin.request("POST", "/Startup/Complete")


# --- Introducing them --------------------------------------------------------


def keep_key(jellyfin, token):
    """An administrator has just signed in: have Jellyfin make Curatarr's key."""
    if not on() or configured("jellyfin"):
        return
    asked = JellyfinClient(jellyfin.base_url, token)

    def ours():
        rows = (asked.request("GET", "/Auth/Keys") or {}).get("Items") or []
        return [r["AccessToken"] for r in rows if r.get("AppName") == "Curatarr"]

    try:
        if not ours():
            asked.request("POST", "/Auth/Keys", params={"app": "Curatarr"})
        save_integration("jellyfin", jellyfin.base_url, ours()[-1])
    except (IntegrationError, ValueError, IndexError):
        # Guided setup's first page asks for one by hand then.
        db.session.rollback()
        log_operation("together_jellyfin_key", "error")


def connect():
    """Introduce whatever isn't yet. Safe to run again, and it leaves alone
    anything changed since. ValueError says what's in the way."""
    if not on():
        return
    if not setting(DONE):
        _introduce()
    add_plugin()


def add_plugin():
    """Curatarr's plugin in Jellyfin, for its skip buttons and so that a
    delete there goes through Curatarr. Once: removed later, it stays away."""
    if not on() or not setting(DONE) or setting(PLUGIN):
        return
    from . import jellyfin_plugin
    from .services import rotate_webhook_token

    if not setting("webhook_token"):
        rotate_webhook_token()
    if jellyfin_plugin.set_up([OURS], restart=False) == "installed":
        # It loads when Jellyfin restarts, which can wait until nobody's
        # watching: right now Jellyfin is looking through its new libraries.
        jellyfin_plugin.restart(when_idle=True)
    set_setting(PLUGIN, True)
    db.session.commit()


def _introduce():
    from .guided import _save_sabnzbd, sabnzbd
    from .usenet import add_folder, connect_sabnzbd, save_provider

    keys = saved_keys()
    sab = sabnzbd() or _save_sabnzbd(ADDRESS["sabnzbd"], keys.get("sabnzbd", ""))
    jellyfin = client("jellyfin") if configured("jellyfin") else None
    libraries = (
        {row.get("Name") for row in jellyfin.libraries() or []} if jellyfin else ()
    )
    for kind, folder in FOLDER.items():
        if not configured(kind):
            save_integration(kind, ADDRESS[kind], keys.get(kind, ""))
        app = client(kind)
        if not app.providers("downloadclient"):
            connect_sabnzbd(kind, app, sab)
        if not app.root_folders():
            add_folder(app, folder)
        if not jellyfin:
            continue
        name, content = LIBRARY[kind]
        if name not in libraries:
            jellyfin.request(
                "POST",
                "/Library/VirtualFolders",
                params={
                    "name": name,
                    "collectionType": content,
                    "paths": folder,
                    # Until its first look inside, Jellyfin doesn't know the
                    # folder, and ignores being told about a file in it.
                    "refreshLibrary": "true",
                },
                json={"LibraryOptions": {"EnableRealtimeMonitor": True}},
            )
        if not app.providers("notification"):
            # Jellyfin can't notice a new file by itself on a Windows drive or
            # a network folder, so whoever put it there says so.
            save_provider(
                app,
                "notification",
                "MediaBrowser",
                "Jellyfin",
                {
                    "host": "jellyfin",
                    "port": 8096,
                    "apiKey": jellyfin.api_key,
                    "updateLibrary": True,
                },
            )
    if jellyfin:
        # The first film should show up here soon after it does in Jellyfin,
        # and a new library is quick to go through.
        if setting("reconciliation_interval_seconds") is None:
            set_setting("reconciliation_interval_seconds", 600)
        if setting("chapter_options") is None:
            set_setting("chapter_options", {"ollama_url": OLLAMA})
        set_setting(DONE, True)
        db.session.commit()


def connect_quietly():
    """Try; what's still missing shows as a step to do in Guided setup."""
    try:
        connect()
    except (IntegrationError, ValueError) as exc:
        db.session.rollback()
        current_app.logger.warning("Connecting the apps isn't finished: %s", exc)


if __name__ == "__main__":
    prepare(
        uid=int(os.getenv("PUID") or 1000),
        gid=int(os.getenv("PGID") or 1000),
    )
    print("Ready")
