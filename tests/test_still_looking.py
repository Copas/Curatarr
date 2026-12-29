"""Downloads → Still looking: what can't be found, and stopping (still_looking.py)."""

from datetime import timedelta

import pytest
from test_acquisition_reconcile import _show

from curatarr import db, missing_keep, still_looking
from curatarr.demo import seed_demo
from curatarr.integrations import IntegrationError
from curatarr.models import LifecycleAction, utcnow
from curatarr.services import set_setting, setting


class App:
    def __init__(self):
        self.wanted, self.queue, self.calls = [], [], []
        self.specials = []

    def missing(self):
        return self.wanted

    def queue_records(self, quick=False):
        return self.queue

    def calendar(self, _start, _end):
        return []

    def set_episodes_monitored(self, ids, monitored):
        self.calls.append((list(ids), monitored))

    set_films_monitored = set_episodes_monitored

    def episode_search(self, ids):
        self.calls.append(("search", list(ids)))

    def search_movie(self, movie_id):
        self.calls.append(("search", movie_id))

    def episodes(self, _series_id):
        return self.specials


def film(number, out=True, days=30, **more):
    return {
        "id": number,
        "title": f"Film {number}",
        "year": 2026,
        "isAvailable": out,
        "added": (utcnow() - timedelta(days=days)).isoformat(),
        "lastSearchTime": utcnow().isoformat(),
    } | more


def episode(number, series_id=1, days=30):
    return {
        "id": number,
        "seriesId": series_id,
        "seasonNumber": 1,
        "episodeNumber": number,
        "airDateUtc": (utcnow() - timedelta(days=days)).isoformat(),
        "series": {"title": "A Show", "added": "2026-01-01T00:00:00Z"},
    }


@pytest.fixture
def apps(app, monkeypatch):
    found = {"sonarr": App(), "radarr": App()}
    monkeypatch.setattr("curatarr.services.client", found.__getitem__)
    monkeypatch.setattr("curatarr.services.configured", lambda _kind: True)
    return found


def shown():
    return {g[0]: [r["title"] for r in g[2]] for g in still_looking.listing()["groups"]}


def test_only_whats_out_and_not_on_its_way(apps):
    apps["radarr"].wanted = [film(1), film(2, days=1), film(3, out=False), film(4)]
    apps["radarr"].queue = [{"id": 70, "movieId": 4}]
    apps["sonarr"].wanted = [episode(1), episode(2), episode(3, days=0)]
    assert shown() == {
        "new": ["Film 2"],
        "films": ["Film 1"],
        "shows": ["A Show"],
        "later": ["Film 3"],
    }
    (show,) = next(g[2] for g in still_looking.listing()["groups"] if g[0] == "shows")
    assert show["ids"] == [1, 2] and show["what"] == "Season 1, 2 episodes"


def test_stopping_and_looking_again(apps, client):
    apps["radarr"].wanted = [film(1), film(2)]
    apps["sonarr"].wanted = [episode(1), episode(2)]
    page = client.get("/downloads").text
    assert "Film 1" in page and "Stop looking for the ticked ones" in page
    done = client.post(
        "/downloads/looking/stop",
        data={"key": ["radarr:1", "sonarr:1", "radarr:99"]},
        follow_redirects=True,
    ).text
    assert "Stopped looking for 2 titles." in done
    assert apps["radarr"].calls == [([1], False)]
    assert apps["sonarr"].calls == [([1, 2], False)]
    assert db.session.query(LifecycleAction).count() == 2
    entry = next(e for e in setting("stopped_looking") if e["service"] == "radarr")
    client.post("/downloads/looking/again", data={"id": entry["id"]})
    assert apps["radarr"].calls[-1] == ([1], True)
    assert [e["service"] for e in setting("stopped_looking")] == ["sonarr"]
    nothing = client.post("/downloads/looking/stop", follow_redirects=True).text
    assert "Tick what to stop" in nothing


def test_todo_doesnt_ask_about_what_was_stopped(apps):
    media, parts = _show("A Show", [(1, 1, False), (1, 2, False)])
    ids = [p.sonarr_episode_id for p in parts.values()]
    for part in parts.values():
        part.air_date = utcnow() - timedelta(days=30)
    db.session.commit()
    assert [r["media"].id for r in missing_keep.rows()] == [media.id]
    apps["sonarr"].wanted = [
        episode(n, series_id=media.sonarr_id) | {"id": i} for n, i in enumerate(ids, 1)
    ]
    still_looking.stop([f"sonarr:{media.sonarr_id}"], "Sam")
    assert missing_keep.rows() == []


def test_searching_again_isnt_for_hundreds(apps):
    apps["radarr"].wanted = [film(1)]
    apps["sonarr"].wanted = [episode(n) for n in range(1, 13)]
    assert "Radarr is searching for Film 1" in still_looking.search("radarr:1")
    assert apps["radarr"].calls == [("search", 1)]
    with pytest.raises(ValueError, match="too many"):
        still_looking.search("sonarr:1")


def test_it_stops_by_itself_only_after_its_time(apps):
    apps["radarr"].wanted = [film(1, days=900), film(2, out=False)]
    still_looking.save_after(30)
    now = utcnow()
    assert still_looking.sweep(now) == 0  # years old, but first seen today
    apps["radarr"].wanted.append(film(3))
    assert still_looking.sweep(now + timedelta(days=20)) == 0
    # An app that's down for a check doesn't start its time over.
    apps["radarr"].missing = _down
    assert still_looking.sweep(now + timedelta(days=25)) == 0
    del apps["radarr"].missing
    assert still_looking.sweep(now + timedelta(days=31)) == 1
    assert apps["radarr"].calls == [([1], False)]
    (action,) = db.session.query(LifecycleAction).all()
    assert "turned up in 1 month" in action.reason_text


def _down():
    raise IntegrationError("no")


def test_it_never_stops_unless_asked(apps):
    apps["radarr"].wanted = [film(1)]
    now = utcnow()
    for days in (0, 400):
        assert still_looking.sweep(now + timedelta(days=days)) == 0
    assert apps["radarr"].calls == []
    with pytest.raises(ValueError):
        still_looking.save_after(7)


def test_one_that_was_stopped_starts_its_time_again(apps):
    apps["radarr"].wanted = [film(1)]
    now = utcnow()
    still_looking.sweep(now)
    apps["radarr"].wanted = []
    still_looking.sweep(now + timedelta(hours=2))
    assert setting("still_looking_since") == {}


@pytest.mark.parametrize(
    ("title", "name"),
    [
        ("A Show: GOSH Charity Special", "GOSH Charity Edition"),
        ("A Show - The Big Quiz", "The Big Quiz of the Year"),
        ("A Show: Something Else", None),
        ("A Shower: GOSH Charity", None),
        ("A Show", None),
    ],
)
def test_a_film_thats_really_a_special(apps, title, name):
    _media, parts = _show("A Show", [(0, 1, False), (0, 2, False)])
    ids = [p.sonarr_episode_id for p in parts.values()]
    apps["sonarr"].specials = [
        {"id": ids[0], "seasonNumber": 0, "title": "GOSH Charity Edition"},
        {"id": ids[1], "seasonNumber": 0, "title": "The Big Quiz of the Year"},
    ]
    found = still_looking.as_special(title)
    assert (found and found["name"]) == name


def test_the_demo_list_works(app, client):
    app.config["DEMO_MODE"] = True
    seed_demo()
    set_setting("still_looking_checked_at", None)
    page = client.get("/downloads").text
    assert "The Lost Reel" in page and "The Quiet Panel" in page
    client.post("/downloads/looking/stop", data={"key": "radarr:9002"})
    page = client.get("/downloads").text
    assert "look-radarr-9002" not in page and 'id="looking-stopped"' in page
    saved = client.post(
        "/downloads/looking/after", data={"days": "90"}, follow_redirects=True
    ).text
    assert "after 3 months" in saved and 'value="90" selected' in saved
