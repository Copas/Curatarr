"""Title page "Mark as Leaving Soon": Leaving Soon on request, then the usual path."""

from datetime import timedelta

import pytest

from curatarr import db
from curatarr.lifecycle import (
    execute_approved,
    reconcile_candidates,
    request_removal,
    review_candidate,
)
from curatarr.models import (
    Library,
    LibraryPolicy,
    MediaIdentity,
    MediaPart,
    PurgeCandidate,
    UserMediaState,
    utcnow,
)
from curatarr.policy import _aware
from curatarr.services import set_setting


def _film(*, added_days_ago=3, watched_hours_ago=2):
    library = Library(jellyfin_library_id="films", name="Movies", media_type="movies")
    db.session.add(library)
    db.session.flush()
    db.session.add(LibraryPolicy(library_id=library.id, policy_json={"dry_run": False}))
    media = MediaIdentity(
        library_id=library.id,
        media_type="movie",
        title="Not Very Good",
        jellyfin_id="film-1",
        radarr_id=42,
        tmdb_id=321,
        added_at=utcnow() - timedelta(days=added_days_ago),
    )
    db.session.add(media)
    db.session.flush()
    db.session.add(
        MediaPart(
            media_identity_id=media.id,
            kind="movie_file",
            has_file=True,
            size_bytes=100,
            arr_file_id=7,
        )
    )
    db.session.add(
        UserMediaState(
            media_identity_id=media.id,
            jellyfin_user_id="viewer",
            last_played_at=utcnow() - timedelta(hours=watched_hours_ago),
            play_count=1,
        )
    )
    db.session.commit()
    return media


class FakeRadarr:
    def __init__(self):
        self.deleted = []

    def queue(self):
        return {"records": []}

    def request(self, _method, _path):
        return {"tmdbId": 321}

    listed = ()

    def list_movies(self):
        return [{"tmdbId": tmdb} for tmdb in self.listed]

    def delete_movie(self, movie_id, *, exclude=False):
        self.deleted.append(movie_id)
        self.excluded = exclude


class FakeJellyfin:
    def item(self, _item_id):
        return {"ProviderIds": {"Tmdb": "321"}}


@pytest.fixture
def radarr(monkeypatch):
    fake = FakeRadarr()
    monkeypatch.setattr(
        "curatarr.lifecycle.client",
        lambda kind: FakeJellyfin() if kind == "jellyfin" else fake,
    )
    return fake


def test_a_just_watched_new_film_goes_leaving_soon_and_can_be_deleted(app, radarr):
    with app.app_context():
        media = _film()
        candidate = request_removal(media)
        assert candidate.state == "LEAVING_SOON"
        assert _aware(candidate.scheduled_delete_at) > utcnow() + timedelta(days=13)
        assert reconcile_candidates() == 0  # not a rule's choice: nothing undoes it
        review_candidate(candidate.id, "delete")
        assert execute_approved(candidate.id) == "succeeded"
        assert radarr.deleted == [42] and radarr.excluded is False
        assert candidate.state == "COMPLETED"


def test_playing_it_again_cancels_the_removal(app, radarr):
    with app.app_context():
        media = _film()
        candidate = request_removal(media)
        db.session.query(UserMediaState).one().last_played_at = utcnow()
        db.session.commit()
        assert reconcile_candidates() == 1
        assert candidate.state == "RESCUED"


def test_only_once(app, radarr):
    with app.app_context():
        media = _film()
        request_removal(media)
        with pytest.raises(ValueError, match="already"):
            request_removal(media)
        media.media_type = "other"
        with pytest.raises(ValueError, match="isn't a film or a TV show"):
            request_removal(media)


def test_the_title_page_offers_it(app, client, radarr, monkeypatch):
    monkeypatch.setattr("curatarr.artwork.reconcile_artwork", lambda *_: None)
    with app.app_context():
        media = _film()
        media_id = media.id
    page = client.get(f"/titles/{media_id}").text
    button = f'action="/titles/{media_id}/remove"'
    assert button in page and ">Mark as Leaving Soon</button>" in page
    assert ">Undo</button>" not in page
    response = client.post(f"/titles/{media_id}/remove", follow_redirects=True)
    assert "is Leaving Soon" in response.text
    # What was pressed is now what's so, with a way back.
    assert button not in response.text and ">Undo</button>" in response.text
    with app.app_context():
        assert db.session.query(PurgeCandidate).one().state == "LEAVING_SOON"
    # Its page says how it got there.
    page = client.get(f"/titles/{media_id}").text
    assert (
        'id="leaving-why"' in page and "Marked Leaving Soon from its title page" in page
    )
    from curatarr.lifecycle import how_it_got_there

    rule = PurgeCandidate(
        state="LEAVING_SOON",
        reason_code="inactivity",
        reason_text="No playback within 365 days.",
    )
    with app.app_context():
        how = how_it_got_there(rule)
    assert how["lead"] == "A cleanup rule: nobody has played it lately."
    assert how["detail"] == "No playback within 365 days." and how["straight"]


def _old_unwatched_film(title="Never Watched", days=900, size=500):
    library = db.session.query(Library).filter_by(name="Movies").one()
    media = MediaIdentity(
        library_id=library.id,
        media_type="movie",
        title=title,
        jellyfin_id=f"jf-{title}",
        radarr_id=hash(title) % 10000,
        added_at=utcnow() - timedelta(days=days),
    )
    db.session.add(media)
    db.session.flush()
    db.session.add(
        MediaPart(
            media_identity_id=media.id,
            kind="movie_file",
            has_file=True,
            size_bytes=size,
        )
    )
    db.session.commit()
    return media


def test_library_by_space_filters_and_sorts(app, client):
    with app.app_context():
        watched, unwatched = _film().title, _old_unwatched_film().title

    def titles(query):
        page = client.get(f"/titles?view=space&{query}").text
        found = [t for t in (watched, unwatched) if f">{t}</a>" in page]
        return sorted(found, key=lambda t: page.index(f">{t}</a>"))

    assert titles("sort=size") == [unwatched, watched]
    assert titles("show=played") == [watched]
    assert titles("show=unwatched") == [unwatched]
    assert titles("sort=recent") == [watched, unwatched]
    assert titles("sort=oldest") == [unwatched, watched]
    assert titles("sort=added") == [watched, unwatched]
    assert titles("type=series") == []


def test_a_show_marked_leaving_soon_is_trimmed_when_its_notice_ends(app, monkeypatch):
    from test_reset import FakeJellyfin as ShowJellyfin
    from test_reset import FakeSonarr, _show

    from curatarr.lifecycle import expire_notices

    sonarr = FakeSonarr()
    monkeypatch.setattr(
        "curatarr.lifecycle.client",
        lambda kind: ShowJellyfin() if kind == "jellyfin" else sonarr,
    )
    with app.app_context():
        media, _parts = _show()
        candidate = request_removal(media, where="the Free up space page")
        assert candidate.state == "LEAVING_SOON"
        assert candidate.reclaimable_bytes == 300  # S1E4 and Season 2
        assert expire_notices() == 0  # still in its notice period
        candidate.scheduled_delete_at = utcnow() - timedelta(minutes=1)
        db.session.commit()
        assert expire_notices() == 1
        assert sorted(c[1] for c in sonarr.calls if c[0] == "delete") == [
            1004,
            2001,
            2002,
        ]
        assert ("unmonitor_seasons", 77) in sonarr.calls
        assert candidate.state == "COMPLETED"


def test_the_page_marks_ticked_titles_and_keep_comes_back(
    app, client, radarr, monkeypatch
):
    monkeypatch.setattr("curatarr.artwork.reconcile_artwork", lambda *_: None)
    with app.app_context():
        first, second = _film().id, _old_unwatched_film().id
    page = client.get("/free-space?watched=unwatched", follow_redirects=True).text
    assert "Never Watched" in page and "Not Very Good" not in page
    response = client.post(
        "/free-space/leaving-soon",
        data={"media_id": [first, second], "back": "/free-space?sort=added"},
        follow_redirects=True,
    )
    assert "Marked 2 titles Leaving Soon" in response.text
    assert response.text.count("Leaving ") >= 2
    with app.app_context():
        candidate = (
            db.session.query(PurgeCandidate).filter_by(media_identity_id=first).one()
        )
        candidate_id = candidate.id
    response = client.post(
        f"/review/{candidate_id}/keep",
        data={"back": "/free-space?sort=added"},
    )
    assert response.headers["Location"].endswith("/free-space?sort=added")
    with app.app_context():
        assert db.session.get(PurgeCandidate, candidate_id).state == "RESCUED"


def test_the_page_remembers_the_last_choices(app, client):
    with app.app_context():
        _film()
        _old_unwatched_film()
    page = client.get(
        "/free-space?watched=unwatched&sort=added&type=movie", follow_redirects=True
    ).text
    assert "Never Watched" in page and "Not Very Good" not in page
    page = client.get(
        "/free-space", follow_redirects=True
    ).text  # opened again, no choices given
    assert "Never Watched" in page and "Not Very Good" not in page
    assert '<option value="oldest" selected>' in page
    page = client.get(
        "/free-space?watched=any&sort=size&type=all", follow_redirects=True
    ).text
    assert "Not Very Good" in page


def test_filtering_to_what_one_person_watched(app, client):
    from curatarr.services import set_setting

    with app.app_context():
        film = _film()
        other = _old_unwatched_film("Kids Pick", days=30)
        db.session.add(
            UserMediaState(
                media_identity_id=other.id,
                jellyfin_user_id="kid",
                last_played_at=utcnow() - timedelta(days=1),
                play_count=1,
            )
        )
        set_setting("jellyfin_user_names", {"viewer": "Us", "kid": "Kid"})
        db.session.commit()
        assert film.title
    page = client.get(
        "/free-space?watched=user:kid&sort=recent", follow_redirects=True
    ).text
    assert ">Kid</option>" in page and ">Us</option>" in page
    assert "Kids Pick" in page and "Not Very Good" not in page
    page = client.get(
        "/free-space?watched=user:viewer&sort=recent", follow_redirects=True
    ).text
    assert "Not Very Good" in page and "Kids Pick" not in page


def test_a_film_on_an_import_list_is_excluded_so_it_doesnt_come_back(app, radarr):
    radarr.listed = (321,)
    with app.app_context():
        candidate = request_removal(_film())
        review_candidate(candidate.id, "delete")
        assert execute_approved(candidate.id) == "succeeded"
        assert radarr.deleted == [42] and radarr.excluded is True


def test_only_viewing_after_it_was_marked_cancels(app, radarr):
    """The hourly check reports plays it finds in Jellyfin, often ones from
    before the title was marked: those mustn't undo the decision."""
    from curatarr.services import ingest_event, process_pending_events

    with app.app_context():
        media = _film()
        candidate = request_removal(media)

        def played(event_id, when):
            ingest_event(
                {
                    "event_id": event_id,
                    "event_type": "item_played",
                    "item_external_id": media.jellyfin_id,
                    "user_external_id": "viewer",
                    "played": True,
                    "occurred_at": when.isoformat(),
                }
            )
            process_pending_events()
            db.session.refresh(candidate)

        played("earlier", utcnow() - timedelta(hours=1))
        assert candidate.state == "LEAVING_SOON"
        played("later", utcnow() + timedelta(seconds=1))
        assert candidate.state == "RESCUED"


def test_delete_now_on_the_title_page_deletes_through_radarr(
    app, client, radarr, monkeypatch
):
    monkeypatch.setattr("curatarr.artwork.reconcile_artwork", lambda *_: None)
    with app.app_context():
        media_id = _film().id
    page = client.get(f"/titles/{media_id}").text
    assert "Delete now" in page and "/delete" in page
    # The confirmation is required: a bare post deletes nothing.
    assert client.post(f"/titles/{media_id}/delete").status_code == 400
    response = client.post(
        f"/titles/{media_id}/delete", data={"confirm": "delete"}, follow_redirects=True
    )
    assert "is being deleted" in response.text
    with app.app_context():
        candidate = db.session.query(PurgeCandidate).one()
        assert candidate.state == "APPROVED"  # carried out beside the request
        assert execute_approved(candidate.id) == "succeeded"
        assert radarr.deleted == [42]
        assert candidate.state == "COMPLETED"
    # Requests in tests share the test's database session (in use each gets
    # its own): drop what the first page load read, as a new request would.
    db.session.expire_all()
    page = client.get(f"/titles/{media_id}").text
    assert f"/titles/{media_id}/delete" not in page  # nothing left to delete


def test_delete_now_takes_a_film_already_leaving_soon(app, client, radarr, monkeypatch):
    monkeypatch.setattr("curatarr.artwork.reconcile_artwork", lambda *_: None)
    with app.app_context():
        media = _film()
        media_id = media.id
        request_removal(media)
    assert (
        "Deletes it today instead of waiting" in client.get(f"/titles/{media_id}").text
    )
    client.post(f"/titles/{media_id}/delete", data={"confirm": "delete"})
    with app.app_context():
        assert db.session.query(PurgeCandidate).one().state == "APPROVED"


def test_delete_now_respects_never_purge(app, client, radarr, monkeypatch):
    from curatarr.models import TitleOverride

    monkeypatch.setattr("curatarr.artwork.reconcile_artwork", lambda *_: None)
    with app.app_context():
        media = _film()
        media_id = media.id
        db.session.add(
            TitleOverride(
                media_identity_id=media.id, override_json={"never_purge": True}
            )
        )
        db.session.commit()
    assert "Delete now" not in client.get(f"/titles/{media_id}").text
    response = client.post(
        f"/titles/{media_id}/delete", data={"confirm": "delete"}, follow_redirects=True
    )
    assert "Never Purge is on" in response.text
    with app.app_context():
        assert db.session.query(PurgeCandidate).count() == 0


def test_ticked_titles_can_be_kept_for_good_and_redrawn_alone(app, client, monkeypatch):
    monkeypatch.setattr("curatarr.artwork.reconcile_artwork", lambda *_: None)
    with app.app_context():
        first, second = _film(), _old_unwatched_film()
        kept, other = first.id, second.title
    back = f"/titles?view=space&only={kept}"
    page = client.post(
        "/titles/never-remove",
        data={"media_id": [kept], "back": back},
        follow_redirects=True,
    ).text
    assert "1 title will never be removed" in page
    assert "Never removed" in page and f'value="{kept}"' not in page  # no tick now
    assert other not in page  # only the titles asked for
    page = client.post(
        "/titles/never-remove", data={"back": "//elsewhere"}, follow_redirects=True
    )
    assert "Tick the titles first" in page.text and page.request.path == "/"


def test_undo_on_the_title_page_puts_the_button_back(app, client, radarr, monkeypatch):
    """Marked by mistake: the button had gone and only Delete was left."""
    decided = []
    monkeypatch.setattr("curatarr.artwork.reconcile_artwork", decided.append)
    with app.app_context():
        media_id = _film().id
    client.post(f"/titles/{media_id}/remove")
    with app.app_context():
        candidate_id = db.session.query(PurgeCandidate).one().id
    response = client.post(
        f"/review/{candidate_id}/keep", data={"back": "title#actions"}
    )
    assert response.headers["Location"].endswith(f"/titles/{media_id}#actions")
    # Only this title's poster is seen to, not every title's.
    assert decided == [media_id, media_id]
    page = client.get(f"/titles/{media_id}").text
    assert "Undone: it stays" in page
    assert ">Mark as Leaving Soon</button>" in page and ">Undo</button>" not in page


def test_a_film_being_deleted_says_so(app, client, radarr):
    with app.app_context():
        media = _film()
        media_id = media.id
        request_removal(media).state = "APPROVED"
        db.session.commit()
    page = client.get(f"/titles/{media_id}").text
    assert "Being deleted" in page and "Under way" in page
    assert f"/titles/{media_id}/delete" not in page
    assert ">Mark as Leaving Soon</button>" not in page


def test_a_shows_reset_is_offered_only_when_it_would_do_something(app, client):
    with app.app_context():
        library = Library(jellyfin_library_id="shows", name="Shows", media_type="tv")
        db.session.add(library)
        db.session.flush()
        show = MediaIdentity(
            library_id=library.id,
            media_type="series",
            title="Copper Creek",
            jellyfin_id="copper-creek",
            sonarr_id=990,
        )
        db.session.add(show)
        db.session.flush()
        show_id, parts = show.id, []
        for number in range(1, 7):
            parts.append(
                MediaPart(
                    media_identity_id=show.id,
                    kind="episode",
                    season_number=1,
                    episode_number=number,
                    has_file=True,
                    size_bytes=1_000_000_000,
                )
            )
        db.session.add_all(parts)
        db.session.commit()
    url = f"/titles/{show_id}"
    assert f'href="{url}/reset"' in client.get(url).text
    with app.app_context():
        candidate_id = request_removal(db.session.get(MediaIdentity, show_id)).id
    db.session.expire_all()  # as a new request would (see above)
    page = client.get(url).text  # marked in Library: undone here too
    assert ">Undo</button>" in page and f'href="{url}/reset"' in page
    with app.app_context():
        db.session.get(PurgeCandidate, candidate_id).state = "APPROVED"
        db.session.commit()
    db.session.expire_all()
    page = client.get(url).text
    assert "Being reset to minimum" in page and f'href="{url}/reset"' not in page
    with app.app_context():
        db.session.get(PurgeCandidate, candidate_id).state = "COMPLETED"
        for part in db.session.query(MediaPart).filter_by(media_identity_id=show_id):
            part.has_file = part.episode_number <= 3
        db.session.commit()
    db.session.expire_all()
    page = client.get(url).text
    assert "Nothing to trim" in page and f'href="{url}/reset"' not in page


def test_library_by_space_has_ready_made_lists(app, client):
    import html
    import re

    with app.app_context():
        _film()  # 100 bytes, watched 2 hours ago
        _old_unwatched_film("Ignored", days=120, size=300)
        _old_unwatched_film("Just In", days=2, size=700)
        for name, size, ago in (
            ("Dropped", 200, 100),
            ("Long Dropped", 150, 250),
            ("Ancient", 120, 500),
        ):
            film = _old_unwatched_film(name, days=600, size=size)
            db.session.add(
                UserMediaState(
                    media_identity_id=film.id,
                    jellyfin_user_id="viewer",
                    last_played_at=utcnow() - timedelta(days=ago),
                )
            )
        db.session.commit()

    page = client.get("/titles?view=space").text
    nav = re.search(r'aria-label="Ready-made lists">(.*?)</nav>', page, re.DOTALL)[1]
    lists = {
        html.unescape(label).strip(): (html.unescape(href), int(count))
        for href, label, count in re.findall(
            r'href="([^"]+)"[^>]*>([^<]+)<span class="chip-note">(\d+)', nav
        )
    }
    watched = ["Dropped", "Long Dropped", "Ancient"]
    names = ("Ignored", "Just In", *watched, "Not Very Good")

    def shown(href):
        text = client.get(href).text
        found = [n for n in names if f">{n}</a>" in text]
        return sorted(found, key=lambda n: text.index(f">{n}</a>"))

    expected = {
        "Everything": ["Just In", "Ignored", *watched, "Not Very Good"],
        "Never watched": ["Just In", "Ignored"],
        "Watched 3+ months ago": watched,
        "Watched 6+ months ago": watched[1:],
        "Watched 1+ years ago": watched[2:],
    }
    assert {k: shown(v[0]) for k, v in lists.items()} == expected
    assert {k: v[1] for k, v in lists.items()} == {
        k: len(v) for k, v in expected.items()
    }
    assert client.get("/titles?view=space&age=7").status_code == 400
    # A choice of one person's viewing is none of these lists.
    with app.app_context():
        set_setting("jellyfin_user_names", {"viewer": "Pat"})
        db.session.commit()
    page = client.get("/titles?view=space&show=unwatched&who=viewer").text
    assert 'class="chip-link active" href="/titles?view=space&amp;show' not in page


def test_by_space_headings_sort_and_turn_round(app, client):
    with app.app_context():
        _film()
    page = client.get("/titles?view=space&show=&sort=oldest").text
    assert page.count("aria-sort=") == 1 and 'aria-sort="ascending"' in page
    assert "sort=added" in page and "sort=disk" in page
    page = client.get("/titles?view=space&show=&sort=added").text
    assert 'aria-sort="descending"' in page and "sort=oldest" in page
