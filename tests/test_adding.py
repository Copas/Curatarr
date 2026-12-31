"""Library → Add: films and shows added from Curatarr (adding.py)."""

from datetime import timedelta

import pytest

from curatarr import adding, db
from curatarr.integrations import IntegrationError
from curatarr.models import (
    Library,
    LifecycleAction,
    MediaIdentity,
    MediaPart,
    TitleOverride,
    utcnow,
)
from curatarr.services import setting

SHOW = {
    "tvdbId": 70,
    "title": "Evening Talk",
    "year": 1999,
    "network": "Channel 9",
    "overview": "Two people talk.",
    "genres": ["Talk Show"],
    "seriesType": "daily",
    "seasons": [{"seasonNumber": 0}, {"seasonNumber": 1}, {"seasonNumber": 2}],
    "remotePoster": "https://artworks.thetvdb.com/banners/p.jpg",
}
FILM = {
    "tmdbId": 900,
    "title": "The Talk",
    "year": 2020,
    "remotePoster": "https://evil.example/p.jpg",
}


class App:
    """Sonarr and Radarr, with a small library of their own."""

    def __init__(self, kind):
        self.kind, self.added, self.listed = kind, [], []
        self.fail = self.down = False

    def lookup(self, text):
        if self.down:
            raise IntegrationError("down")
        row = SHOW if self.kind == "sonarr" else FILM
        return [dict(row)]

    def lookup_tmdb(self, tmdb_id):
        return dict(FILM) if tmdb_id == 900 else None

    def quality_profiles(self):
        return [
            {"id": 1, "name": "Any"},
            {"id": 4, "name": "HD"},
            {"id": 8, "name": "A"},
        ]

    def root_folders(self):
        return [{"path": "/mnt/media/tv/"}, {"path": "/mnt/media/anime"}]

    def series(self):
        tv = {"qualityProfileId": 4, "rootFolderPath": "/mnt/media/tv/"}
        anime = {
            "qualityProfileId": 8,
            "rootFolderPath": "/mnt/media/anime",
            "seriesType": "anime",
        }
        return [tv | {"id": 1}, tv | {"id": 2}, anime | {"id": 3}]

    movies = series

    def add_series(self, series):
        # What to keep was saved before Sonarr was told of the show.
        rules = db.session.query(TitleOverride).one().override_json
        self.added.append((series, dict(rules)))
        if self.fail:
            raise IntegrationError("no")
        return series | {"id": 55}

    def add_movie(self, movie):
        self.added.append(movie)
        return movie | {"id": 66}

    def episodes(self, _series_id):
        return self.listed

    def episode_files(self, _series_id):
        return []

    def one_series(self, _series_id):
        return {"id": 55, "monitored": True, "seriesType": "daily", "year": 1999}


@pytest.fixture
def apps(app, monkeypatch):
    found = {"sonarr": App("sonarr"), "radarr": App("radarr")}
    monkeypatch.setattr("curatarr.services.client", found.__getitem__)
    monkeypatch.setattr("curatarr.services.configured", lambda _kind: True)
    db.session.add(Library(jellyfin_library_id="tv", name="TV", media_type="tv"))
    db.session.commit()
    return found


def test_search_finds_both_and_says_whats_here(apps, client):
    page = client.get("/add?q=the+talk").text
    assert "Evening Talk" in page and "The Talk" in page and "Channel 9" in page
    assert page.index("The Talk</a>") < page.index("Evening Talk</a>")  # exact first
    assert "evil.example" not in page and "/add/poster/" in page
    media = MediaIdentity(
        library_id=db.session.query(Library).one().id,
        media_type="series",
        title="Evening Talk",
        tvdb_id=70,
    )
    db.session.add(media)
    db.session.commit()
    page = client.get("/add?q=talk&type=series").text
    assert "In your library" in page and f"/titles/{media.id}" in page
    assert "The Talk" not in page


def test_one_app_down_doesnt_hide_the_other(apps, client):
    apps["sonarr"].down = True
    page = client.get("/add?q=talk").text
    assert "Sonarr didn't answer" in page and "The Talk" in page


def test_the_page_suggests_what_suits_the_show(apps, client):
    page = client.get("/add/series/70").text
    assert 'id="keep-latest" checked' in page  # a talk show
    assert '<option value="4" selected>' in page  # what the library uses
    assert '<option value="/mnt/media/tv" selected>' in page
    places = adding.places("series", {"genres": ["Anime"]})
    assert (places["profile"], places["folder"]) == (8, "/mnt/media/anime")


def form(**more):
    return {
        "profile": "4",
        "folder": "/mnt/media/tv",
        "first": "2",
        "latest": "2",
    } | more


def test_latest_is_suggested_only_for_news_and_talk():
    def newsy(*genres):
        return adding._newsy({"seriesType": "standard", "genres": list(genres)})

    assert newsy("Comedy", "Talk Show") and newsy("Documentary", "News")
    assert not newsy("Drama")
    assert not newsy("Comedy", "Documentary", "Talk Show", "Travel")


def test_only_the_latest_are_asked_for(apps, client):
    client.post("/add/series/70", data=form(keep="latest"))
    sent, rules = apps["sonarr"].added[0]
    assert rules == {"keep_latest": 2}
    assert sent["addOptions"]["monitor"] == "none" and sent["monitorNewItems"] == "none"
    assert sent["qualityProfileId"] == 4 and sent["seriesType"] == "daily"
    media = db.session.query(MediaIdentity).one()
    assert media.sonarr_id == 55 and adding.waiting(media)
    assert adding.finish() == 0  # Sonarr hasn't listed its episodes yet
    assert adding.waiting(media)
    apps["sonarr"].listed = [
        {
            "id": n,
            "seasonNumber": 1,
            "episodeNumber": n,
            "hasFile": False,
            "monitored": False,
            "airDateUtc": (utcnow() - timedelta(days=60 - 7 * n)).isoformat(),
        }
        for n in range(1, 10)
    ]
    assert adding.finish() == 1
    asked = [
        a.payload_json["episode_ids"]
        for a in db.session.query(LifecycleAction).filter_by(
            action_type="sonarr_season_search"
        )
    ]
    assert asked == [[7, 8], [9]]  # the latest two out, and the one to come
    assert db.session.query(MediaPart).count() == 9
    assert not adding.waiting(media) and adding.finish() == 0


def test_the_start_or_everything(apps, client):
    client.post("/add/series/70", data=form(keep="first"))
    sent, rules = apps["sonarr"].added[0]
    assert rules == {"minimum_mode": "first_n_episodes", "minimum_episodes": 2}
    assert sent["addOptions"]["searchForMissingEpisodes"] is False
    db.session.query(TitleOverride).delete()
    db.session.query(MediaIdentity).delete()
    db.session.commit()
    client.post("/add/series/70", data=form(keep="all"))
    sent, rules = apps["sonarr"].added[1]
    assert rules == {"minimum_mode": "entire_series"}
    assert sent["addOptions"]["monitor"] == "all" and sent["monitorNewItems"] == "all"


def test_nothing_is_left_behind_when_sonarr_refuses(apps, client):
    apps["sonarr"].fail = True
    page = client.post("/add/series/70", data=form(keep="latest")).text
    assert "nothing was added" in page
    assert db.session.query(MediaIdentity).count() == 0
    assert db.session.query(TitleOverride).count() == 0
    assert not setting(adding.WAITING_KEY)


@pytest.mark.parametrize(
    "wrong",
    [
        {"keep": ""},
        {"keep": "latest", "latest": "0"},
        {"keep": "first", "first": "x"},
        {"keep": "all", "profile": "99"},
        {"keep": "all", "folder": "/etc"},
    ],
)
def test_only_whats_offered_is_accepted(apps, client, wrong):
    assert client.post("/add/series/70", data=form(**wrong)).status_code == 200
    assert not apps["sonarr"].added
    assert db.session.query(MediaIdentity).count() == 0


def test_a_film_is_added_and_its_page_says_so(apps, client):
    from curatarr.origin import _curatarr_adds

    client.post("/add/movie/900", data=form())
    sent = apps["radarr"].added[0]
    assert sent["addOptions"]["searchForMovie"] and sent["monitored"]
    film = MediaIdentity(
        library_id=db.session.query(Library).one().id,
        media_type="movie",
        title="The Talk",
        tmdb_id=900,
    )
    db.session.add(film)
    db.session.commit()
    assert "added The Talk (2020)" in _curatarr_adds(film)[0].reason_text


def test_posters_come_only_from_where_they_should(app, client, monkeypatch):
    assert client.get("/add/poster/made-up").status_code == 404
    for url in (
        "http://image.tmdb.org/a.jpg",
        "https://image.tmdb.org.evil.example/a.jpg",
        "https://image.tmdb.org/a.jpg".replace("//", "//me@"),
        "https://image.tmdb.org:8080/a.jpg",
        "https://127.0.0.1/a.jpg",
    ):
        assert not adding.poster_allowed(url), url
        assert adding.fetch_poster(url) is None
    monkeypatch.setattr(adding, "fetch_poster", lambda _url: b"\xff\xd8picture")
    with app.test_request_context():
        from curatarr.add_routes import add_poster_url

        address = add_poster_url("https://image.tmdb.org/a.jpg")
    assert client.get(address).data == b"\xff\xd8picture"


def test_only_administrators_add(app):
    from curatarr.routes import HOUSEHOLD_PAGES

    assert not {"main.add", "main.add_title", "main.add_poster"} & HOUSEHOLD_PAGES


def test_a_show_that_left_and_comes_back_starts_afresh(apps, client):
    """Its old record has files that went with it, some of episodes Sonarr
    numbers differently now: none count as here, or as ones to delete."""
    from curatarr import latest

    media = MediaIdentity(
        library_id=db.session.query(Library).one().id,
        media_type="series",
        title="Evening Talk",
        tvdb_id=70,
        sonarr_id=12,
        missing_since=utcnow() - timedelta(days=80),
    )
    old = {"kind": "episode", "has_file": True, "size_bytes": 9}
    for n in range(1, 12):  # 10 and 11 aren't in Sonarr's list any more
        media.parts.append(
            MediaPart(
                season_number=1,
                episode_number=n,
                arr_file_id=n,
                air_date=utcnow() - timedelta(days=60 - n),
                acquired_at=utcnow() - timedelta(days=100),
                **old,
            )
        )
    db.session.add(media)
    db.session.commit()
    assert "Already in your library" not in client.get("/add?q=talk").text
    client.post("/add/series/70", data=form(keep="latest"))
    apps["sonarr"].listed = [
        {
            "id": n,
            "seasonNumber": 1,
            "episodeNumber": n,
            "hasFile": False,
            "monitored": False,
            "airDateUtc": (utcnow() - timedelta(days=60 - n)).isoformat(),
        }
        for n in range(1, 10)
    ]
    assert adding.finish() == 1
    assert media.missing_since is None and media.sonarr_id == 55
    assert [p for p in media.parts if p.has_file] == []
    assert latest.excess(media, 2) == []
    asked = [
        a.payload_json["episode_ids"]
        for a in db.session.query(LifecycleAction).filter_by(
            action_type="sonarr_season_search"
        )
    ]
    assert asked == [[8, 9]]


def test_a_result_can_be_downloaded_from_the_list(apps, client):
    page = client.get("/add?q=talk").text
    assert page.count('class="add-now"') == 2
    assert '<option value="latest" selected>' in page  # a talk show
    sent = form(keep="latest", listed="part", q="talk")
    wrong = client.post("/add/series/70", data=sent | {"latest": "0"})
    assert wrong.mimetype == "text/plain" and "number of episodes" in wrong.text
    done = client.post("/add/series/70", data=sent)
    assert "Added Evening Talk" in done.text and "<html" not in done.text
    assert apps["sonarr"].added[0][1] == {"keep_latest": 2}
    back = client.post("/add/movie/900", data=form(listed="page", q="talk", type=""))
    assert back.headers["Location"].startswith("/add?q=talk")  # without script


def test_the_list_says_how_much_is_here(apps, client):
    film = MediaIdentity(
        library_id=db.session.query(Library).one().id,
        media_type="movie",
        title="The Talk",
        year=2020,  # no TMDB number: known by its name and year
    )
    db.session.add(film)
    db.session.commit()
    page = client.get("/add?q=talk&type=movie").text
    assert "In your library" in page and "nothing is downloaded yet" in page
    size = 3 * 1024**3
    db.session.add(
        MediaPart(
            media_identity_id=film.id, kind="movie_file", has_file=True, size_bytes=size
        )
    )
    db.session.commit()
    page = client.get("/add?q=talk&type=movie").text
    assert "You have it: 3.0 GB" in page and "add-now" not in page
