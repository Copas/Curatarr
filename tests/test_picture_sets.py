"""A title's pictures as one set (picture_sets.py)."""

import pytest
from test_custom_posters import _fake, _movie, _picture

from curatarr import custom_posters, db, picture_sets
from curatarr.models import CustomPoster
from curatarr.services import set_setting


@pytest.fixture
def title(app, monkeypatch):
    _library, media, _part = _movie()
    set_setting("jellyfin_user_names", {"a": "Alex", "p": "Pat", "s": "Sam"})
    db.session.commit()
    jellyfin = _fake(monkeypatch, _picture("#223344"))
    jellyfin.put = []
    jellyfin.delete_image = lambda *_a: None
    jellyfin.put_image = lambda _i, _data, kind, **_more: jellyfin.put.append(kind)
    for user in ("a", "p"):
        for kind, colour in (("Primary", "#cc2222"), ("Logo", "#22cc22")):
            custom_posters.apply(
                media, _picture(colour), "film.jpg", user_id=user, kind=kind
            )
    return media, jellyfin


def seen(media):
    found = {}
    for p in custom_posters.for_title(media.id, None):
        found.setdefault(p.jellyfin_user_id, set()).add(p.image_type)
    return found


BOTH = {"Primary", "Logo"}


def post(client, media, **data):
    answer = client.post(f"/titles/{media.id}/pictures", data={"listed": "part"} | data)
    assert answer.status_code == 200, answer.text
    return answer.text


def ids(media):
    (group, *_rest) = picture_sets.view(media)["sets"]
    return [p.id for p in group["pictures"].values()]


def test_one_set_given_and_taken_whole(title, client):
    media, jellyfin = title
    page = client.get(f"/titles/{media.id}").text
    assert page.count('class="picture-set"') == 1
    assert page.count('aria-pressed="true"') == 2
    text = post(client, media, add="s", poster=ids(media))
    assert "Sam now sees these pictures" in text
    assert seen(media) == {"a": BOTH, "p": BOTH, "s": BOTH}
    post(client, media, remove="a")
    assert seen(media) == {"p": BOTH, "s": BOTH} and jellyfin.put == []
    # Given again, it's the copy they had, not another.
    before = db.session.query(CustomPoster).count()
    post(client, media, add="a", poster=ids(media))
    assert seen(media)["a"] == BOTH
    assert db.session.query(CustomPoster).count() == before


def test_reset_takes_everything_off_and_can_be_undone(title, client):
    media, _jellyfin = title
    text = post(client, media, reset="1")
    assert seen(media) == {} and "Put them back" in text
    assert 'aria-pressed="true"' not in text
    post(client, media, back="1")
    assert seen(media) == {"a": BOTH, "p": BOTH}


def test_after_a_reset_one_person_can_have_them(title, client):
    media, _jellyfin = title
    post(client, media, reset="1")
    post(client, media, add="s", poster=ids(media))
    assert seen(media) == {"s": BOTH}


def test_everyone_else_joins_the_set(title, client):
    media, jellyfin = title
    post(client, media, add="everyone", poster=ids(media))
    assert seen(media)[None] == BOTH and len(jellyfin.put) == 2
    assert len(picture_sets.view(media)["sets"]) == 1
    post(client, media, remove="everyone")
    assert seen(media) == {"a": BOTH, "p": BOTH}


def test_one_picture_off_for_everybody(title, client):
    media, _jellyfin = title
    logo = custom_posters.active(media.id, "a", "Logo")
    post(client, media, drop=logo.id)
    assert seen(media) == {"a": {"Primary"}, "p": {"Primary"}}


def test_different_sets_and_moving_between_them(title, client):
    media, _jellyfin = title
    custom_posters.apply(media, _picture("#1111cc"), "other.jpg", user_id="s")
    first, second = picture_sets.view(media)["sets"]
    assert list(first["people"]) == ["a", "p"] and list(second["people"]) == ["s"]
    other = [p.id for p in second["pictures"].values()]
    post(client, media, add="a", poster=other)
    assert seen(media) == {"a": {"Primary"}, "p": BOTH, "s": {"Primary"}}
    # Someone with only part of a set belongs to it, and can have the rest.
    custom_posters.restore(custom_posters.active(media.id, "a"))
    custom_posters.apply(media, _picture("#cc2222"), "film.jpg", user_id="a")
    who = {w["id"]: w for w in picture_sets.view(media)["sets"][0]["who"]}
    assert who["a"]["on"] and who["a"]["lacks"] == ["Logo"]


def test_an_upload_for_whoever_sees_the_set(title, client):
    from io import BytesIO

    media, _jellyfin = title
    client.post(
        f"/titles/{media.id}/poster",
        data={
            "poster": (BytesIO(_picture("#cccc22")), "x.jpg"),
            "for": "set",
            "kind": "Banner",
        },
        content_type="multipart/form-data",
    )
    assert seen(media) == {"a": BOTH | {"Banner"}, "p": BOTH | {"Banner"}}
    assert len(picture_sets.view(media)["sets"]) == 1


def test_what_isnt_this_titles_is_refused(title, client):
    media, _jellyfin = title
    url = f"/titles/{media.id}/pictures"
    for data in (
        {},
        {"add": "nobody", "poster": ids(media)},
        {"add": "s"},
        {"add": "s", "poster": "x"},
        {"drop": "x"},
    ):
        assert client.post(url, data=data).status_code == 400
    assert client.post(url, data={"reset": "1"}).status_code == 302


def test_a_picture_that_cant_be_put_on_says_so(title, client):
    from pathlib import Path

    media, _jellyfin = title
    chosen = ids(media)
    Path(db.session.get(CustomPoster, chosen[0]).image_path).unlink()
    text = post(client, media, add="s", poster=chosen)
    assert "Not all of it could be done" in text
