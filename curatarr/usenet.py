"""What guided setup asks of SABnzbd, Sonarr and Radarr (guided.py).

Each thing is tested before it's saved, and what's wrong is said in words a
person can act on. The apps' own messages can hold a key, so they go through
``said`` first.
"""

import copy
import re
from urllib.parse import urlsplit

from .integrations import Client, IntegrationError

SECRET = re.compile(r"(?i)((?:api_?key|token|password|passwd|r)=)[^&\s\"'\]]+")
# A few to start with, for someone who knows none. Checked on their own pages:
# still running, and taking new members without an invite. No prices, as they
# change. docs/EVERYTHING.md has the same ones (a test compares them).
CHECKED = "30 December 2026"
PROVIDERS = (
    (
        "Usenet.Farm",
        "https://usenet.farm/",
        (
            "A free 10 GB trial that asks for no payment details, so it's an easy way "
            "to see whether this is for you."
        ),
    ),
    (
        "Newshosting",
        "https://www.newshosting.com/",
        (
            "Files go back about 18 years. Its cheapest plan has a limit, so look for "
            "the one that says unlimited."
        ),
    ),
    (
        "Eweka",
        "https://www.eweka.nl/en",
        "Dutch, and priced in euros. Files go back about 18 years, and downloads have no limit.",
    ),
)
SEARCH_SITES = (
    (
        "NZBFinder",
        "https://nzbfinder.ws/register",
        "Paid by the year. The basic plan is plenty for one home.",
    ),
    (
        "NZBPlanet",
        "https://nzbplanet.net/register",
        "Free to join and look around. Downloading takes a paid membership.",
    ),
)
CATEGORY = {"sonarr": "tv", "radarr": "movies"}
FILES_CHANGED = (
    "onDownload",
    "onUpgrade",
    "onRename",
    "onSeriesDelete",
    "onEpisodeFileDelete",
    "onMovieDelete",
    "onMovieFileDelete",
)
CATEGORY_FIELD = {"sonarr": "tvCategory", "radarr": "movieCategory"}


def said(failures):
    """What an app said was wrong, without any key it put in an address."""
    words = [f.get("errorMessage") or "" for f in failures or [] if isinstance(f, dict)]
    words = [w.strip().rstrip(".") + "." for w in words if w.strip()]
    return SECRET.sub(r"\1…", " ".join(dict.fromkeys(words)))


class SabnzbdClient(Client):
    """SABnzbd. Everything is posted, so no key or password is in an address
    (SABnzbd and anything in between write addresses to their logs)."""

    def headers(self):
        return {}

    def call(self, mode, read_timeout=None, **fields):
        answer = self.request(
            "POST",
            "/api",
            data={"mode": mode, "output": "json", "apikey": self.api_key, **fields},
            read_timeout=read_timeout,
        )
        if not isinstance(answer, dict):
            raise IntegrationError("SABnzbd's answer wasn't understood")
        if answer.get("status") is False:
            raise IntegrationError("SABnzbd refused", 403)
        return answer

    def health(self):
        self.call("get_cats")  # needs the key; asking the version doesn't
        return self.call("version")

    def misc(self):
        return self.call("get_config", section="misc")["config"]["misc"]

    def set_misc(self, keyword, value):
        return self.call("set_config", section="misc", keyword=keyword, value=value)

    def servers(self):
        return self.call("get_config", section="servers")["config"].get("servers") or []

    def test_server(self, server):
        """(whether it works, what SABnzbd said)."""
        answer = self.call(
            "config", name="test_server", read_timeout=60, **_server(server)
        ).get("value")
        if not isinstance(answer, dict):
            raise IntegrationError("SABnzbd's answer wasn't understood")
        return bool(answer.get("result")), str(answer.get("message") or "")

    def save_server(self, server):
        return self.call(
            "set_config",
            section="servers",
            name=server["host"],
            enable=1,
            **_server(server),
        )

    def let_in(self, name):
        """Let the other apps call it ``name``. It turns away names it doesn't
        know, and all Sonarr says about that is "Unable to connect"."""
        known = self.misc().get("host_whitelist") or []
        if isinstance(known, str):
            known = [part.strip() for part in known.split(",") if part.strip()]
        if name not in known:
            self.set_misc("host_whitelist", ",".join([*known, name]))


def _server(server):
    return {
        "host": server["host"],
        "port": server["port"],
        "ssl": 1 if server["ssl"] else 0,
        "username": server["username"],
        "password": server["password"],
        "connections": server["connections"],
    }


def _made(app, kind, implementation, name, values):
    """A new search site, download app or notice, filled in from the app's own form."""
    form = next(
        (
            row
            for row in app.request("GET", f"/api/v3/{kind}/schema") or []
            if row.get("implementation") == implementation
        ),
        None,
    )
    if form is None:
        raise IntegrationError(f"It has no {implementation}")
    made = copy.deepcopy(form)
    made.pop("presets", None)
    made["name"] = name
    if kind == "indexer":
        made.update(
            enableRss=True, enableAutomaticSearch=True, enableInteractiveSearch=True
        )
    elif kind == "notification":
        # It comes with every event off, and says nothing about anything then.
        for event in FILES_CHANGED:
            if made.get("supports" + event[0].upper() + event[1:]):
                made[event] = True
    else:
        made["enable"] = True
    for field in made.get("fields") or []:
        if field.get("name") in values:
            field["value"] = values[field["name"]]
    return made


def save_provider(app, kind, implementation, name, values):
    """Test it, then save it, in place of one with the same name. Raises
    ValueError with what the app said."""
    made = _made(app, kind, implementation, name, values)
    same = next((r for r in app.providers(kind) or [] if r.get("name") == name), None)
    if same:
        made["id"] = same["id"]
    try:
        # Saving tests it too, and refuses one that doesn't work.
        return app.request(
            "PUT" if same else "POST",
            f"/api/v3/{kind}" + (f"/{same['id']}" if same else ""),
            json=made,
            read_timeout=90,
        )
    except IntegrationError as exc:
        raise ValueError(refusal(exc)) from exc


def refusal(exc):
    """What the app said about something it wouldn't save."""
    response = getattr(exc.__cause__, "response", None)
    if exc.status_code == 400 and response is not None:
        try:
            failures = response.json()
        except ValueError:
            failures = None
        if isinstance(failures, list) and said(failures):
            return said(failures)
    return "It didn't answer."


def known_sites(app):
    """{name: address} of the search sites the app knows by name."""
    for row in app.request("GET", "/api/v3/indexer/schema") or []:
        if row.get("implementation") == "Newznab":
            return {
                preset["name"]: next(
                    (
                        f.get("value")
                        for f in preset.get("fields") or []
                        if f.get("name") == "baseUrl"
                    ),
                    None,
                )
                for preset in row.get("presets") or []
                if "AnimeTosho" not in preset["name"]
            }
    return {}


def connect_sabnzbd(kind, app, sabnzbd):
    """Have Sonarr or Radarr send its downloads to SABnzbd."""
    where = urlsplit(sabnzbd.base_url)
    sabnzbd.let_in(where.hostname)
    return save_provider(
        app,
        "downloadclient",
        "Sabnzbd",
        "SABnzbd",
        {
            "host": where.hostname,
            "port": where.port or (443 if where.scheme == "https" else 80),
            "useSsl": where.scheme == "https",
            "urlBase": where.path.strip("/") or None,
            "apiKey": sabnzbd.api_key,
            CATEGORY_FIELD[kind]: CATEGORY[kind],
        },
    )


def add_folder(app, path):
    """Have Sonarr or Radarr save titles in ``path``; ValueError says why not."""
    path = path.strip()
    if not re.match(r"^(/|\\\\|[A-Za-z]:[/\\])", path):
        raise ValueError("Give the whole address of the folder, from its start.")
    wanted = path.rstrip("/\\")
    if any(
        (r.get("path") or "").rstrip("/\\") == wanted for r in app.root_folders() or []
    ):
        return
    try:
        app.request("POST", "/api/v3/rootfolder", json={"path": path})
    except IntegrationError as exc:
        words = refusal(exc)
        if "does not exist" in words:
            raise ValueError(
                f"There's no folder {path} that it can see. Check the spelling, and "
                "that the drive or network folder is connected."
            ) from exc
        if "not writable" in words:
            raise ValueError(
                f"It can see {path} but isn't allowed to save there. Give it "
                "permission to write in that folder."
            ) from exc
        raise ValueError(words) from exc
