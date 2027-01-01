"""Guided setup tests each answer, says what's wrong, and leaves alone what's
set up already (guided.py, usenet.py)."""

import copy
from types import SimpleNamespace

import pytest

from curatarr import adding, db, guided, usenet
from curatarr.integrations import IntegrationError, SonarrClient
from curatarr.models import Integration
from curatarr.secrets import decrypt_secret
from curatarr.services import set_setting, setting

PROFILES = [{"id": 1, "name": "Any"}, {"id": 4, "name": "HD-1080p"}]
SCHEMA = {
    "downloadclient": [
        {
            "implementation": "Sabnzbd",
            "fields": [
                {"name": n, "value": None}
                for n in ("host", "port", "useSsl", "apiKey", "tvCategory")
            ],
        }
    ],
    "indexer": [
        {
            "implementation": "Newznab",
            "fields": [{"name": "baseUrl"}, {"name": "apiKey"}],
            "presets": [
                {
                    "name": "Example Site",
                    "fields": [{"name": "baseUrl", "value": "https://site.example"}],
                }
            ],
        }
    ],
}


def refused(*words):
    """The error the client raises when an app answers 400 with its reasons."""
    failures = [{"errorMessage": w} for w in words]
    exc = IntegrationError("refused", 400)
    exc.__cause__ = RuntimeError()
    exc.__cause__.response = SimpleNamespace(json=lambda: failures)
    return exc


class Sonarr:
    """An empty Sonarr that keeps what it's given."""

    def __init__(self):
        self.saved = {"indexer": [], "downloadclient": []}
        self.roots, self.shows, self.wrong = [], [], None

    def request(self, method, path, json=None, **_):
        kind = path.removeprefix("/api/v3/")
        if method == "GET":
            return copy.deepcopy(SCHEMA[kind.removesuffix("/schema")])
        if self.wrong:
            raise self.wrong
        if kind == "rootfolder":
            self.roots.append({"path": json["path"], "accessible": True})
        elif method == "PUT":
            self.saved[kind.split("/")[0]] = [json]
        else:
            self.saved[kind].append(json | {"id": 1})
        return json

    def providers(self, kind):
        return self.saved[kind]

    def root_folders(self):
        return self.roots

    def quality_profiles(self):
        return PROFILES

    def series(self):
        return self.shows


class Sab:
    def __init__(self):
        self.base_url, self.api_key = "http://sab.example:8080", "sab-key"
        self.names, self.kept, self.answer = [], [], (True, "")

    def let_in(self, name):
        self.names.append(name)

    def servers(self):
        return self.kept

    def test_server(self, server):
        return self.answer

    def save_server(self, server):
        self.kept.append(server | {"enable": 1})


def values(row):
    return {f["name"]: f.get("value") for f in row["fields"]}


@pytest.fixture
def sonarr(app, monkeypatch):
    app_ = Sonarr()
    monkeypatch.setattr(guided, "configured", {"sonarr"}.__contains__)
    monkeypatch.setattr(guided, "client", {"sonarr": app_}.__getitem__)
    return app_


@pytest.fixture
def sab(sonarr, monkeypatch):
    found = Sab()
    monkeypatch.setattr(guided, "sabnzbd", lambda: found)
    return found


def test_every_page_opens_before_anything_is_connected(client):
    for step in guided.KEYS:
        assert client.get(f"/start/{step}").status_code == 200, step
    assert client.get("/start").headers["Location"].endswith("/start/jellyfin")
    assert client.get("/start/nowhere").status_code == 404


def test_goes_on_to_the_next_thing_to_do(client, sonarr):
    answer = client.post("/start/want", data={"want": "tv"})
    assert answer.headers["Location"].endswith("/start/apps")
    assert guided.wanted() == ("sonarr",)


def test_what_is_set_up_already_is_done_and_left_alone(client, sonarr):
    sonarr.saved["downloadclient"] = [{"name": "Other app", "enable": True}]
    sonarr.saved["indexer"] = [{"name": "A site"}]
    sonarr.roots = [{"path": "/data/tv", "accessible": True}]
    sonarr.shows = [{"id": 1}]
    set_setting("global_policy", {"dry_run": False})
    db.session.commit()
    done = {s["key"] for s in guided.progress() if s["done"]}
    assert done >= {"want", "apps", "folders", "usenet", "provider", "site"}
    assert done >= {"quality", "space"}
    assert client.post("/start/apps").status_code == 303
    assert [c["name"] for c in sonarr.saved["downloadclient"]] == ["Other app"]
    refusal = client.post("/start/space", data={"space": "clean"})
    assert refusal.status_code == 422
    assert setting("global_policy") == {"dry_run": False}


def test_sabnzbd_is_introduced_to_sonarr(sonarr):
    sab = Sab()
    usenet.connect_sabnzbd("sonarr", sonarr, sab)
    usenet.connect_sabnzbd("sonarr", sonarr, sab)  # again: no second one
    (made,) = sonarr.saved["downloadclient"]
    assert made["enable"] and values(made) == {
        "host": "sab.example",
        "port": 8080,
        "useSsl": False,
        "apiKey": "sab-key",
        "tvCategory": "tv",
    }
    assert set(sab.names) == {"sab.example"}


def test_sabnzbds_key_is_encrypted_and_kept_out_of_addresses(app, monkeypatch):
    asked = []

    def request(self, method, path, data=None, **_):
        asked.append((method, path))
        return {"version": "5"}

    monkeypatch.setattr(usenet.SabnzbdClient, "request", request)
    guided._save_sabnzbd("http://sab.example:8080", "sab-key")
    row = db.session.query(Integration).filter_by(kind="sabnzbd").one()
    assert "sab-key" not in row.secret_ref
    assert decrypt_secret(row.secret_ref) == "sab-key"
    assert set(asked) == {("POST", "/api")}
    from curatarr.services import operational_status

    assert "sabnzbd" not in operational_status()["integrations"]


def test_letting_a_name_in_keeps_the_others(monkeypatch):
    sab, sent = usenet.SabnzbdClient("http://sab.example:8080", "k"), []
    monkeypatch.setattr(sab, "misc", lambda: {"host_whitelist": ["first"]})
    monkeypatch.setattr(sab, "set_misc", lambda *a: sent.append(a))
    sab.let_in("sab.example")
    sab.let_in("first")
    assert sent == [("host_whitelist", "first,sab.example")]


def test_a_folder_that_is_not_there_is_said_plainly(client, sonarr):
    sonarr.wrong = refused("Path '/nowhere' does not exist")
    page = client.post("/start/folders", data={"sonarr": "/nowhere"})
    assert page.status_code == 422
    assert "no folder /nowhere that it can see" in page.text.replace("&#39;", "'")
    assert 'value="/nowhere"' in page.text  # still there to correct
    sonarr.wrong = None
    client.post("/start/folders", data={"sonarr": "/data/tv"})
    assert [r["path"] for r in sonarr.roots] == ["/data/tv"]


@pytest.mark.parametrize("path", ["/data/tv", "D:\\Shows", "\\\\nas\\shows"])
def test_local_drives_and_network_folders_are_taken(sonarr, path):
    usenet.add_folder(sonarr, path)
    usenet.add_folder(sonarr, path)  # again: no second one
    assert [r["path"] for r in sonarr.roots] == [path]


def test_the_provider_is_tested_before_it_is_saved(client, sab):
    login = {
        "host": "news.example",
        "username": "alex",
        "password": "pretend",
        "ssl": "1",
    }
    sab.answer = (False, "481 Authentication failed")
    page = client.post("/start/provider", data=login)
    assert "accept that username and password" in page.text
    sab.answer = (False, "No luck with pretend")
    page = client.post("/start/provider", data=login)
    assert "pretend" not in page.text and sab.kept == []
    sab.answer = (True, "")
    assert client.post("/start/provider", data=login).status_code == 303
    assert (sab.kept[0]["port"], sab.kept[0]["ssl"]) == (563, True)


def test_a_search_site_is_added_by_name_or_address(client, sonarr):
    client.post("/start/site", data={"site": "Example Site", "key": "abc"})
    (made,) = sonarr.saved["indexer"]
    assert values(made) == {"baseUrl": "https://site.example", "apiKey": "abc"}
    assert made["enableAutomaticSearch"] and made["enableRss"]
    client.post(
        "/start/site",
        data={"site": "other", "address": "https://two.example", "key": "abc"},
    )
    assert [s["name"] for s in sonarr.saved["indexer"]][-1] == "two.example"


def test_a_key_in_an_apps_message_is_not_shown(client, sonarr):
    sonarr.wrong = refused("Failed at [http://site.example/api?t=caps&apikey=abc123]")
    page = client.post("/start/site", data={"site": "Example Site", "key": "abc123"})
    assert page.status_code == 422 and "abc123" not in page.text


def test_new_titles_start_with_the_quality_chosen(client, sonarr, monkeypatch):
    from curatarr import services

    monkeypatch.setattr(services, "client", lambda kind: sonarr)
    sonarr.roots = [{"path": "/data/tv"}]
    assert adding.places("series", {})["profile"] == 1
    client.post("/start/quality", data={"quality": "good"})
    assert adding.places("series", {})["profile"] == 4
    sonarr.shows = [{"qualityProfileId": 1, "rootFolderPath": "/data/tv"}]
    assert adding.places("series", {})["profile"] == 1  # what the rest uses


@pytest.mark.parametrize(
    "choice, dry_run, mode",
    [("ask", False, "require_review"), ("clean", False, "automatic")],
)
def test_space_answers_become_cleanup_rules(client, sonarr, choice, dry_run, mode):
    sonarr.roots = [{"path": "/data/tv"}]
    client.post("/start/space", data={"space": choice})
    policy = setting("global_policy")
    assert policy["free_space_enabled"] is True and policy["dry_run"] is dry_run
    assert "disk_path" not in policy  # found from each library's own folders
    assert policy["low_pressure_review_mode"] == mode
    assert policy["critical_pressure_review_mode"] == mode


def test_never_delete_deletes_nothing(client, sonarr):
    client.post("/start/space", data={"space": "never"})
    policy = setting("global_policy")
    assert policy["dry_run"] is True and policy["free_space_enabled"] is False


def test_an_app_that_stops_answering_is_not_an_error_page(client, sonarr):
    def down():
        raise IntegrationError("down")

    sonarr.root_folders = down
    page = client.get("/start/folders")
    assert page.status_code == 200 and "answer" in page.text


def test_household_accounts_cannot_open_it(app):
    from curatarr.routes import HOUSEHOLD_PAGES

    assert not {p for p in HOUSEHOLD_PAGES if "guided" in p}


def test_a_wrong_key_is_not_called_a_wrong_address(app, monkeypatch):
    def no(self):
        raise IntegrationError("no", 401)

    monkeypatch.setattr(SonarrClient, "version", no)
    guided.answer("want", "tv")
    with pytest.raises(ValueError, match="accept that key"):
        guided.save_apps({"sonarr_url": "http://sonarr.example", "sonarr_key": "x"})


def test_home_sends_someone_new_here_and_others_to_the_checklist(client, monkeypatch):
    from curatarr import routes

    monkeypatch.setattr(routes, "configured", lambda kind: False)
    assert 'href="/start"' in client.get("/").text
    monkeypatch.setattr(routes, "configured", lambda kind: kind == "sonarr")
    assert 'href="/setup"' in client.get("/").text


def test_newcomers_get_names_to_start_with_and_an_answer_about_vpns(client):
    from pathlib import Path

    page = client.get("/start/usenet").text
    guide = (Path(__file__).parent.parent / "docs/EVERYTHING.md").read_text()
    assert "Do I need a VPN?" in page and "## Do I need a VPN?" in guide
    assert usenet.CHECKED in page and usenet.CHECKED in guide
    for name, url, about in usenet.PROVIDERS + usenet.SEARCH_SITES:
        assert f'href="{url}"' in page and name in page
        assert f"- **[{name}]({url})**: {about}" in guide
