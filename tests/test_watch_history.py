"""What everyone has watched, kept for good (watch_history.py)."""

import pytest

from curatarr import db, watch_history
from curatarr.models import (
    EpisodeUserState,
    FavoriteRecord,
    Library,
    MediaIdentity,
    MediaPart,
    UserMediaState,
    WatchRecord,
    utcnow,
)
from curatarr.services import (
    ingest_event,
    process_pending_events,
    reconcile_user_state,
    save_hidden_accounts,
    set_setting,
)

DAY = "2026-11-03T20:00:00Z"


class Jellyfin:
    def __init__(self):
        self.items = []

    def users(self):
        return [{"Id": "sam", "Name": "Sam"}]

    def user_items(self, _user, _library, start, _limit):
        rows = [] if start else self.items
        return {"Items": rows, "TotalRecordCount": len(self.items)}

    def film(self, *, count=1, played=True, item_id="film", favorite=False):
        data = {"Played": played, "PlayCount": count, "IsFavorite": favorite}
        if count:
            data["LastPlayedDate"] = DAY
        self.items = [{"Id": item_id, "Type": "Movie", "UserData": data}]


@pytest.fixture
def jellyfin(app, monkeypatch):
    server = Jellyfin()
    monkeypatch.setattr("curatarr.services.client", lambda _kind: server)
    library = Library(
        jellyfin_library_id="films", name="Films", media_type="movies", enabled=True
    )
    db.session.add(library)
    db.session.commit()
    return server


def film(title="A Film", jellyfin_id="film", tmdb=9, **more):
    media = MediaIdentity(
        library_id=db.session.query(Library).first().id,
        media_type="movie",
        title=title,
        year=2001,
        jellyfin_id=jellyfin_id,
        tmdb_id=tmdb,
        **more,
    )
    db.session.add(media)
    db.session.commit()
    return media


def one():
    db.session.expire_all()
    return db.session.query(WatchRecord).one()


def test_nothing_in_jellyfin_takes_it_away(jellyfin, client):
    media = film()
    jellyfin.film(count=2)
    reconcile_user_state()
    reconcile_user_state()
    assert (one().times, one().finished) == (2, True)
    jellyfin.film(count=0, played=False)  # marked unwatched
    reconcile_user_state()
    assert (one().times, one().finished) == (2, True)
    jellyfin.items = []  # deleted
    media.missing_since = utcnow()
    db.session.commit()
    reconcile_user_state()
    page = client.get("/history/watched?where=gone").text
    assert "A Film" in page and "2 times" in page and "No longer" in page
    # Back as a new title, its count starting again: this carries on.
    film("A Film", "new", 9)
    jellyfin.film(count=1, item_id="new")
    reconcile_user_state()
    reconcile_user_state()
    assert one().times == 3


def test_a_play_counts_at_once(jellyfin):
    show = film("A Show", "show", None, tvdb_id=5)
    show.media_type = "series"
    db.session.commit()
    ingest_event(
        {
            "event_type": "item_played",
            "item_external_id": "episode",
            "series_external_id": "show",
            "season_number": 1,
            "episode_number": 2,
            "user_external_id": "sam",
            "played": True,
            "occurred_at": DAY,
        }
    )
    process_pending_events()
    assert one().item_key == "series:tvdb:5:1:2"
    assert one().finished and one().times == 1


def test_what_was_known_before_is_copied_once(jellyfin, client):
    gone = film("Old Film", "old", 1, missing_since=utcnow())
    show = film("A Show", "show", None, tvdb_id=5)
    show.media_type = "series"
    part = MediaPart(
        media_identity_id=show.id, kind="episode", season_number=1, episode_number=1
    )
    db.session.add(part)
    db.session.flush()
    db.session.add_all(
        [
            UserMediaState(
                media_identity_id=gone.id,
                jellyfin_user_id="sam",
                last_played_at=utcnow(),
                play_count=3,
            ),
            EpisodeUserState(
                media_part_id=part.id,
                jellyfin_user_id="sam",
                played=True,
                last_played_at=utcnow(),
            ),
        ]
    )
    db.session.commit()
    reconcile_user_state()
    reconcile_user_state()
    assert db.session.query(WatchRecord).count() == 2
    rows = watch_history.titles()
    assert {r["title"]: r["people"][0]["times"] for r in rows} == {
        "Old Film": 3,
        "A Show": 1,
    }
    assert client.get("/history/watched?type=series").text.count("Old Film") == 0
    assert "Nothing matches" in client.get("/history/watched?q=zzz").text


def test_the_spreadsheet(jellyfin, client):
    film("=A Film")
    jellyfin.film()
    reconcile_user_state()
    answer = client.get("/history/watched?as=csv")
    assert answer.mimetype == "text/csv"
    head, line = answer.text.strip().splitlines()
    assert head.startswith("person,type,title")
    assert line.startswith("Sam,film,'=A Film,2001,,,yes,1,2026-11-03 20:00:00")


def favorite():
    db.session.expire_all()
    return db.session.query(FavoriteRecord).one()


def sync():
    reconcile_user_state()
    process_pending_events()


def test_a_favorite_outlives_the_title(jellyfin, client):
    media = film()
    jellyfin.film(count=0, played=False, favorite=True)
    sync()
    assert favorite().ended_at is None
    jellyfin.items = []  # deleted
    media.missing_since = utcnow()
    db.session.commit()
    sync()
    page = client.get("/history/watched?show=favorites&person=sam&where=gone").text
    assert "A Film" in page and "hasn't watched it" in page.replace("&#39;", "'")
    assert "1 favorite" in page
    assert "A Film" not in client.get("/history/watched").text  # not watched
    # Back, without the history Jellyfin had for it.
    media.missing_since = None
    db.session.commit()
    jellyfin.film(count=0, played=False)
    sync()
    assert favorite().ended_at is None


def test_taking_a_favorite_back_ends_it(jellyfin, client):
    film()
    jellyfin.film(favorite=True)
    sync()
    jellyfin.film()
    sync()
    assert favorite().ended_at is not None
    assert "A Film" not in client.get("/history/watched?show=favorites").text
    answer = client.get("/history/watched?as=csv&show=favorites")
    assert "favorites.csv" in answer.headers["Content-Disposition"]
    assert answer.text.splitlines()[1].startswith("Sam,film,A Film,2001")
    jellyfin.film(favorite=True)
    sync()
    assert favorite().ended_at is None


def test_an_episode_deleted_stays_a_favorite(jellyfin):
    show = film("A Show", "show", None, tvdb_id=5)
    show.media_type = "series"
    part = MediaPart(
        media_identity_id=show.id, kind="episode", season_number=1, episode_number=2
    )
    db.session.add(part)
    db.session.commit()
    episode = {
        "Id": "e",
        "Type": "Episode",
        "SeriesId": "show",
        "ParentIndexNumber": 1,
        "IndexNumber": 2,
        "UserData": {"IsFavorite": True},
    }
    jellyfin.items = [episode]
    sync()
    jellyfin.items = []  # the episode was deleted
    sync()
    assert favorite().ended_at is None and favorite().episode_number == 2
    (row,) = watch_history.titles(show="favorites")
    assert row["people"][0]["favorite_episodes"] == 1


def test_only_what_was_watched_to_the_end(jellyfin, client):
    film()
    jellyfin.film(played=False)  # started
    sync()
    assert "started it" in client.get("/history/watched").text
    assert "Nothing matches" in client.get("/history/watched?show=finished").text
    jellyfin.film()
    sync()
    page = client.get("/history/watched?show=finished&person=sam").text
    assert "1 film and 0 episodes watched to the end" in page


def test_ignoring_an_account_forgets_it(jellyfin, client):
    film()
    jellyfin.film(favorite=True)
    sync()
    set_setting("jellyfin_hidden_user_ids", ["sam"])
    save_hidden_accounts("leave_out")
    assert "A Film" not in client.get("/history/watched").text
    save_hidden_accounts("ignore")
    assert db.session.query(WatchRecord).count() == 0
    assert db.session.query(FavoriteRecord).count() == 0
