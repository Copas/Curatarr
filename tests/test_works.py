"""Does it all work? tests each step and says what's wrong (works.py)."""

from types import SimpleNamespace

import pytest

from curatarr import db, works
from curatarr.demo import seed_demo
from curatarr.integrations import IntegrationError, SonarrClient
from curatarr.models import Library, MediaIdentity, utcnow
from curatarr.services import set_setting


class App:
    """An app with everything in order; a test breaks one thing."""

    def __init__(self):
        self.sites = [{"id": 1, "name": "Example", "enableRss": True}]
        self.clients = [{"id": 1, "name": "SABnzbd", "enable": True}]
        self.failed, self.messages, self.saved = {}, [], None
        self.handling = {"id": 1, "enableCompletedDownloadHandling": True}
        self.roots = [{"path": "/data/tv", "accessible": True, "freeSpace": 10**13}]
        self.shows = [
            {"id": 7, "path": "/data/tv/A", "statistics": {"episodeFileCount": 3}}
        ]

    def health(self):
        return {"version": "4"}

    def providers(self, kind):
        return self.sites if kind == "indexer" else self.clients

    def test_all(self, kind):
        wrong = self.failed.get(kind)
        return [
            {
                "id": 1,
                "isValid": not wrong,
                "validationFailures": [{"errorMessage": wrong}] if wrong else [],
            }
        ]

    def download_handling(self):
        return self.handling

    def save_download_handling(self, config):
        self.saved = config

    def root_folders(self):
        return self.roots

    def series(self):
        return self.shows

    def warnings(self):
        return self.messages

    def scan_libraries(self):
        self.saved = "scan"


@pytest.fixture
def setup(app, monkeypatch):
    sonarr = App()
    apps = {"jellyfin": App(), "sonarr": sonarr}
    monkeypatch.setattr(works, "configured", apps.__contains__)
    monkeypatch.setattr(works, "client", apps.__getitem__)
    library = Library(name="Shows", jellyfin_library_id="lib", media_type="tv")
    db.session.add(library)
    db.session.flush()
    show = MediaIdentity(
        library_id=library.id,
        title="A",
        media_type="series",
        sonarr_id=7,
        jellyfin_id="jf7",
    )
    db.session.add(show)
    db.session.commit()
    set_setting("worker_heartbeat_at", utcnow().isoformat())
    set_setting("webhook_last_delivery", {"at": utcnow().isoformat()})
    db.session.commit()
    return SimpleNamespace(sonarr=sonarr, apps=apps, show=show)


def trouble():
    found = works.check()
    rows = [
        r for s in found["steps"] for r in s["lines"] if r["state"] in ("warn", "bad")
    ]
    assert found["trouble"] == len(rows)
    return rows


def test_all_in_order(setup):
    # Jellyfin calling the folder something else is no trouble: titles decide.
    assert trouble() == []


def test_a_failing_search_site_says_why_without_its_key(setup):
    setup.sonarr.failed["indexer"] = "Bad answer from http://x/api?apikey=abc123&t=caps"
    (row,) = trouble()
    assert row["text"] == "Sonarr can't search Example" and row["state"] == "bad"
    assert "abc123" not in row["help"] and "apikey=…" in row["help"]


@pytest.mark.parametrize(
    ("change", "says"),
    [
        (lambda s: s.sites.clear(), "Sonarr has nowhere to search"),
        (lambda s: s.sites[0].update(enableRss=False), "search sites are switched off"),
        (lambda s: s.clients.clear(), "Sonarr has no download app"),
        (lambda s: s.clients[0].update(enable=False), "download app is switched off"),
        (lambda s: s.failed.update(downloadclient="No"), "Sonarr can't use SABnzbd"),
        (lambda s: s.roots.clear(), "doesn't know where to put shows"),
        (lambda s: s.roots[0].update(accessible=False), "Sonarr can't open /data/tv"),
        (lambda s: s.roots[0].update(freeSpace=5 * 1024**3), "Only 5.0 GB left"),
    ],
)
def test_each_break_is_named(setup, change, says):
    change(setup.sonarr)
    (row,) = trouble()
    assert says in row["text"] and row["help"]


def test_a_folder_jellyfin_doesnt_have(setup):
    setup.sonarr.shows.append(
        {"id": 8, "path": "/data/tv2/B", "statistics": {"episodeFileCount": 1}}
    )
    setup.sonarr.roots.append({"path": "/data/tv2", "accessible": True})
    (row,) = trouble()
    assert row["text"] == "Jellyfin has none of the shows in /data/tv2"
    works.fix(row["fix"][0], row["app"])
    assert setup.apps["jellyfin"].saved == "scan"


def test_nothing_synced_yet_is_not_trouble(setup):
    setup.show.jellyfin_id = None
    db.session.commit()
    assert trouble() == []


def test_finished_downloads_left_behind_can_be_fixed(setup):
    setup.sonarr.handling["enableCompletedDownloadHandling"] = False
    (row,) = trouble()
    works.fix(row["fix"][0], row["app"])
    assert setup.sonarr.saved == {"id": 1, "enableCompletedDownloadHandling": True}
    with pytest.raises(ValueError):
        works.fix("handling", "jellyfin")


def test_its_own_warnings_are_passed_on_once(setup):
    setup.sonarr.messages = [
        {"source": "IndexerStatusCheck", "type": "warning", "message": "Example down"},
        {"source": "UpdateCheck", "type": "warning", "message": "New version"},
        {"source": "RemotePathMappingCheck", "type": "error", "message": "No /dl here"},
    ]
    setup.sonarr.failed["indexer"] = "Down"
    assert [r["help"] for r in trouble()][1:] == ["No /dl here"]


def test_apps_that_dont_answer(setup, monkeypatch):
    def refuse():
        raise IntegrationError("no", 401)

    def halfway(_kind):
        raise IntegrationError("no")

    monkeypatch.setattr(setup.apps["jellyfin"], "health", refuse)
    monkeypatch.setattr(setup.sonarr, "test_all", halfway)
    assert {r["text"] for r in trouble()} == {
        "Jellyfin refused Curatarr's key",
        "Sonarr didn't answer this one",
    }


def test_silent_worker(setup):
    set_setting("worker_heartbeat_at", None)
    db.session.commit()
    assert "background jobs aren't running" in trouble()[0]["text"]


def test_failed_tests_arrive_as_a_400(app):
    """Sonarr answers Test All with 400 when one fails, results included."""
    import requests

    class Session:
        body = b'[{"id": 1, "isValid": false, "validationFailures": []}]'

        def request(self, *_args, **_kwargs):
            response = requests.Response()
            response.status_code, response._content = 400, self.body
            return response

    sonarr = SonarrClient("http://sonarr.test", "k", session=Session())
    assert sonarr.test_all("indexer")[0]["isValid"] is False
    Session.body = b'{"message": "no"}'
    with pytest.raises(IntegrationError):
        sonarr.test_all("indexer")


def test_the_page_and_its_button(app, client):
    app.config["DEMO_MODE"] = True
    seed_demo()
    assert "/works/found" in client.get("/works").text
    found = client.get("/works/found").text
    assert "Radarr can&#39;t search Another Search" in found
    assert "Radarr leaves finished downloads" in found
    done = client.post(
        "/works/fix", data={"fix": "handling", "app": "radarr"}, follow_redirects=True
    )
    assert "Radarr now moves finished downloads" in done.text
    assert "leaves finished downloads" not in client.get("/works/found").text
    assert client.post("/works/fix", data={"fix": "x"}).status_code == 400


def test_every_button_and_badge_style_used_exists():
    """A Bootstrap class that isn't in our own styles silently does nothing."""
    import re
    from pathlib import Path

    here = Path(works.__file__).parent
    styles = "".join(p.read_text() for p in (here / "static").glob("*.css"))
    used = {
        name
        for page in (here / "templates").glob("*.html")
        for name in re.findall(r"\b(?:btn-|text-bg-)[a-z-]*[a-z]\b", page.read_text())
    }
    assert "btn-primary" in used
    assert not [n for n in used if not re.search(rf"\.{n}(?![\w-])", styles)]
