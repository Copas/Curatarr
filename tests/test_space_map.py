"""Library → Map (space_map.py): the tree it draws and a title's card."""

from datetime import timedelta

import pytest

from curatarr import db
from curatarr.models import (
    EpisodeUserState,
    Library,
    MediaIdentity,
    MediaPart,
    PurgeCandidate,
    UserMediaState,
    utcnow,
)
from curatarr.services import HIDDEN_ACCOUNTS_KEY, left_out_user_ids, set_setting

GB = 2**30
DAY = timedelta(days=1)


def _add(library, title, *sizes, days=400, watched=None, by="u1", **more):
    """A title whose files are (season, bytes), or just bytes for a film."""
    film = library.media_type == "movies"
    media = MediaIdentity(
        library_id=library.id,
        media_type="movie" if film else "series",
        title=title,
        added_at=utcnow() - days * DAY,
        radarr_id=len(title) if film else None,
        sonarr_id=None if film else len(title),
        **more,
    )
    db.session.add(media)
    db.session.flush()
    for number, size in enumerate(sizes, 1):
        season, size = (None, size) if film else size
        db.session.add(
            MediaPart(
                media_identity_id=media.id,
                kind="movie_file" if film else "episode",
                season_number=season,
                episode_number=None if film else number,
                has_file=size > 0,
                size_bytes=size,
                arr_file_id=None if film else number,
                sonarr_episode_id=None if film else number,
                acquired_at=utcnow() - days * DAY,
            )
        )
    if watched is not None:
        db.session.add(
            UserMediaState(
                media_identity_id=media.id,
                jellyfin_user_id=by,
                last_played_at=utcnow() - watched * DAY,
            )
        )
    db.session.commit()
    return media


@pytest.fixture
def library(app):
    films = Library(jellyfin_library_id="f", name="Films", media_type="movies")
    shows = Library(jellyfin_library_id="s", name="Shows", media_type="tv")
    db.session.add_all([films, shows])
    db.session.flush()
    set_setting("jellyfin_user_names", {"u1": "Alex", "u2": "Sam"})
    return {
        "lately": _add(films, "Lately", 5 * GB, watched=3),
        "ago": _add(films, "Ago", 6 * GB, watched=200),
        "long": _add(films, "Long Ago", 7 * GB, watched=500, by="u2"),
        "new": _add(films, "Brand New", 8 * GB, days=5),
        "never": _add(films, "Never Seen", 9 * GB),
        "gone": _add(films, "No File", 0),
        "show": _add(
            shows, "A Show", (1, 10 * GB), (1, 10 * GB), (2, 30 * GB), (0, GB)
        ),
    }


def _tree(client, **more):
    return client.get(
        "/titles", query_string={"view": "map", "data": 1, **more}
    ).get_json()


def test_the_tree_has_every_title_by_library_biggest_first(library, client):
    tree = _tree(client)
    assert [g["label"] for g in tree["children"]] == ["Shows", "Films"]
    assert tree["size"] == (51 + 35) * GB == sum(g["size"] for g in tree["children"])
    films = tree["children"][1]["children"]
    assert [(f["label"], f["tone"]) for f in films] == [
        ("Never Seen", "never"),
        ("Brand New", "never"),
        ("Long Ago", "old"),
        ("Ago", "year"),
        ("Lately", "recent"),
    ]
    tones = {t["key"]: (t["size"], t["count"]) for t in tree["tones"]}
    assert tones["never"] == (68 * GB, 3)


def test_filters_and_one_persons_viewing(library, client):
    films = library["new"].library_id
    tree = _tree(client, library=films)
    assert tree["label"] == "Films" and "children" not in tree["children"][0]
    assert [f["label"] for f in _tree(client, q="ago")["children"]] == [
        "Long Ago",
        "Ago",
    ]
    sam = _tree(client, library=films, who="u2")
    tones = {f["label"]: f["tone"] for f in sam["children"]}
    assert tones["Lately"] == "never" and tones["Long Ago"] == "old"
    assert "Not watched by Sam" in [t["label"] for t in sam["tones"]]


def test_a_hidden_accounts_film_isnt_never_watched(library, client):
    set_setting("jellyfin_hidden_user_ids", ["u2"])
    set_setting(HIDDEN_ACCOUNTS_KEY, "leave_out")
    db.session.commit()
    assert left_out_user_ids() == {"u2"}
    films = _tree(client, library=library["long"].library_id)["children"]
    assert {f["label"]: f["tone"] for f in films}["Long Ago"] == "old"


def test_two_titles_with_one_name_keep_their_years(library, client):
    row = library["new"].library
    _add(row, "Twin", GB, year=1980)
    _add(row, "Twin", 2 * GB, year=2020)
    labels = [f["label"] for f in _tree(client, library=row.id)["children"]]
    assert "Twin (1980)" in labels and "Twin (2020)" in labels


def test_a_show_opens_into_its_seasons(library, client):
    show = library["show"]
    part = db.session.query(MediaPart).filter_by(
        media_identity_id=show.id, season_number=2
    )
    db.session.add(
        EpisodeUserState(
            media_part_id=part.one().id,
            jellyfin_user_id="u1",
            last_played_at=utcnow() - 2 * DAY,
        )
    )
    db.session.commit()
    tree = _tree(client, only=show.id)
    assert [(s["label"], s["size"] // GB, s["tone"]) for s in tree["children"]] == [
        ("Season 2", 30, "recent"),
        ("Season 1", 20, "never"),
        ("Specials", 1, "never"),
    ]
    assert tree["children"][1]["note"] == "2 episodes, not watched"
    assert _tree(client, only="nope") == {"children": []}


def test_the_page_and_a_titles_card(library, client):
    page = client.get("/titles?view=map").text
    assert "<space-map data-url=" in page and "6 titles" in page
    assert 'name="sort"' not in page
    card = client.get(f"/titles?view=map&only={library['show'].id}").text
    assert "<space-map" not in card and 'class="map-picked"' in card
    assert "See its seasons" in card and "/shrink" in card and "Remove" in card
    film = client.get(f"/titles?view=map&only={library['lately'].id}").text
    assert "See its seasons" not in film and "by Alex" in film


def test_shrink_works_from_a_films_card(library, client):
    media = library["never"]
    here = f"/titles?view=map&only={media.id}"
    card = client.get(here).text
    assert f'action="/titles/{media.id}/shrink/shrink"' in card and "Shrink…" in card
    answer = client.post(f"/titles/{media.id}/shrink/shrink", data={"back": here})
    assert answer.location == here  # not off to its own page
    card = client.get(here).text
    assert "Looking for a smaller copy" in card and "Shrink…" not in card
    # A show's card leads to the page where its seasons are picked.
    show = client.get(f"/titles?view=map&only={library['show'].id}").text
    assert "Choose seasons to shrink" in show


def test_remove_marks_it_leaving_soon_like_by_space(library, client):
    media = library["never"]
    client.post(
        "/free-space/leaving-soon",
        data={"media_id": media.id, "back": f"/titles?view=map&only={media.id}"},
    )
    assert db.session.query(PurgeCandidate).one().state == "LEAVING_SOON"
    card = client.get(f"/titles?view=map&only={media.id}").text
    assert "Leaving " in card and "Remove…" not in card and "Keep" in card


def test_the_map_doesnt_change_what_by_space_remembers(library, client):
    client.get("/titles?view=space&show=unwatched&sort=disk")
    client.get("/titles?view=map&show=watched")
    page = client.get("/titles?view=space").text
    assert '<option value="unwatched" selected>' in page
