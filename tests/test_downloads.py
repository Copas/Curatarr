"""Library → Downloads (downloads.py)."""

from datetime import timedelta

import pytest

from curatarr import db, downloads
from curatarr.integrations import IntegrationError
from curatarr.models import LifecycleAction, utcnow
from curatarr.services import set_setting


def row(number, download="a", **more):
    return {
        "id": number,
        "downloadId": download,
        "title": f"Some.Show.{download}",
        "status": "downloading",
        "trackedDownloadState": "downloading",
        "trackedDownloadStatus": "ok",
        "size": 1000,
        "sizeleft": 250,
        "timeleft": "01:02:03",
        "seriesId": 5,
        "episodeId": 100 + number,
        "series": {"title": "Some Show"},
        "episode": {"seasonNumber": 2, "episodeNumber": number},
    } | more


class App:
    def missing(self):
        return []

    def __init__(self, rows=(), due=()):
        self.rows, self.due, self.calls, self.down = list(rows), list(due), [], False

    def queue_records(self, quick=False):
        if self.down:
            raise IntegrationError("down")
        return self.rows

    def calendar(self, _start, _end):
        return self.due

    def set_episodes_monitored(self, ids, monitored):
        self.calls.append(("monitored", ids, monitored))

    def set_monitored(self, movie_id, monitored):
        self.calls.append(("monitored", movie_id, monitored))

    def cancel_download(self, queue_id):
        self.calls.append(("cancel", queue_id))

    def remove_failed_download(self, queue_id):
        self.calls.append(("refuse", queue_id))
        self.rows = [r for r in self.rows if r["id"] != queue_id]

    def episode_search(self, ids):
        self.calls.append(("search", ids))

    def search_movie(self, movie_id):
        self.calls.append(("search", movie_id))


@pytest.fixture
def apps(app, monkeypatch):
    found = {"sonarr": App(), "radarr": App()}
    monkeypatch.setattr("curatarr.services.client", found.__getitem__)
    monkeypatch.setattr("curatarr.failed_downloads.client", found.__getitem__)
    monkeypatch.setattr("curatarr.services.configured", lambda _kind: True)
    set_setting("global_policy", {"dry_run": False})
    db.session.commit()
    return found


def test_time_left_is_read(app):
    assert downloads.minutes_left("00:12:01") == 13
    assert downloads.minutes_left("1.02:00:00") == 26 * 60
    assert downloads.minutes_left(None) is None


def test_a_season_pack_is_one_download_and_trouble_comes_first(apps, client):
    apps["sonarr"].rows = [
        row(1),
        row(2),
        row(
            3,
            "b",
            status="completed",
            trackedDownloadState="importBlocked",
            trackedDownloadStatus="warning",
            statusMessages=[{"messages": ["Not an upgrade"]}],
        ),
    ]
    apps["radarr"].rows = [
        {"id": 9, "title": "A.Film", "status": "queued", "movieId": 4,
         "movie": {"title": "A Film", "year": 2020}, "size": 10, "sizeleft": 10},
    ]  # fmt: skip
    found, failed = downloads.current()
    assert not failed
    assert [d["what"] for d in found] == ["S02E03", "Season 2, 2 episodes", "2020"]
    assert found[0]["trouble"] == ["Not an upgrade"] and found[0]["bad"]
    assert found[1]["done"] == 75 and found[1]["minutes"] == 63
    page = client.get("/downloads").text
    assert "about 1 h 3 min left" in page and "Waiting its turn" in page
    assert "Not an upgrade" in client.get("/downloads/now").text


def test_one_app_down_is_said(apps, client):
    apps["sonarr"].down = True
    assert "Sonarr isn't answering" in client.get("/downloads").text


def test_whats_due_leaves_out_what_wont_come(apps):
    soon = (utcnow() + timedelta(days=2)).isoformat()
    episode = {"seriesId": 5, "seasonNumber": 1, "airDateUtc": soon, "monitored": True}
    show = {"title": "Some Show", "monitored": True}
    apps["sonarr"].due = [
        episode | {"episodeNumber": 1, "series": show},
        episode | {"episodeNumber": 2, "series": show, "hasFile": True},
        episode | {"episodeNumber": 3, "series": show, "monitored": False},
        episode | {"episodeNumber": 4, "series": show | {"monitored": False}},
    ]
    apps["radarr"].due = [
        {"id": 1, "title": "Out", "monitored": True, "digitalRelease": soon},
        {"id": 2, "title": "Only in cinemas", "monitored": True, "inCinemas": soon},
    ]
    assert {(d["title"], d["what"]) for d in downloads.coming()} == {
        ("Some Show", "S01E01"),
        ("Out", ""),
    }


def test_cancel_stops_it_coming_back(apps, client):
    apps["sonarr"].rows = [row(1), row(2), row(3, "b")]
    client.post("/downloads/sonarr/1/cancel")
    assert apps["sonarr"].calls == [("monitored", [101, 102], False), ("cancel", 1)]
    assert db.session.query(LifecycleAction).one().action_type == "download_cancelled"


def test_a_different_copy_refuses_this_one_and_searches(apps, client):
    apps["sonarr"].rows = [row(1)]
    client.post("/downloads/sonarr/1/another")
    assert apps["sonarr"].calls == [("refuse", 1), ("search", [101])]


def test_nothing_happens_to_one_thats_gone_or_in_dry_run(apps, client):
    client.post("/downloads/sonarr/1/cancel")
    apps["sonarr"].rows = [row(1)]
    set_setting("global_policy", {"dry_run": True})
    db.session.commit()
    client.post("/downloads/sonarr/1/cancel")
    client.post("/downloads/sonarr/1/another")
    assert apps["sonarr"].calls == []
    assert client.post("/downloads/sabnzbd/1/cancel").status_code == 404


def test_only_administrators_see_it(app):
    from curatarr.routes import HOUSEHOLD_PAGES

    assert (
        not {
            "main.downloads",
            "main.downloads_now",
            "main.download_action",
        }
        & HOUSEHOLD_PAGES
    )
