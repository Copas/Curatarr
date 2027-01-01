"""What goes first (keep_rules.py) and Library → Lists (import_lists.py)."""

from datetime import UTC, datetime, timedelta

import pytest

from curatarr import curation, db, import_lists, keep_rules, lifecycle
from curatarr.integrations import IntegrationError
from curatarr.models import Library, LifecycleAction, MediaIdentity, MediaPart, utcnow
from curatarr.policy import (
    CandidateInput,
    effective_policy,
    inactivity_due,
    rank,
    weighted_score,
)
from curatarr.services import set_setting

NOW = datetime(2026, 12, 1, tzinfo=UTC)


def item(name, played=None, added=1000, **more):
    return CandidateInput(
        name,
        "movie",
        NOW - timedelta(days=added),
        NOW - timedelta(days=played) if played else None,
        10,
        **more,
    )


def order(*items, strategy="oldest_watched_nonfavorite_first"):
    return [i.media_id for i in rank(list(items), strategy, NOW)]


def test_longer_counts_as_watched_later():
    assert order(item("old", 500), item("new", 300)) == ["old", "new"]
    assert order(item("old", 500, keep_days=365), item("new", 300)) == ["new", "old"]
    assert order(item("old", 500), item("new", 300, keep_days=-365)) == ["new", "old"]


def test_favourites_stay_last_whatever_the_rules_say():
    assert order(
        item("loved", 900, favorite=True, keep_days=-365),
        item("kept", 10, keep_days=730),
    ) == ["kept", "loved"]


def test_a_kept_film_isnt_first_for_being_from_a_list():
    listed = item("listed", from_list=True)
    assert order(item("seen", 50), listed) == ["listed", "seen"]
    kept = item("listed", from_list=True, keep_days=180)
    assert order(item("seen", 50), kept) == ["seen", "listed"]


def test_the_weighted_order_and_unwatched_cleanup_follow_the_rules():
    assert (
        weighted_score(item("a", 100), NOW)[0]
        - weighted_score(item("a", 100, keep_days=90), NOW)[0]
        == 90
    )
    policy, _ = effective_policy("movie", {"movie_inactivity_days": 90})
    assert inactivity_due(item("a", 100), policy, NOW)
    assert not inactivity_due(item("a", 100, keep_days=90), policy, NOW)
    # sooner changes the order, not how long someone has to watch it
    assert not inactivity_due(item("a", 60, keep_days=-90), policy, NOW)


def test_amounts_are_said_in_words():
    assert keep_rules.amount(365) == "Keep 1 year longer"
    assert keep_rules.amount(545) == "Keep 1 year and 6 months longer"
    assert keep_rules.amount(-270) == "Go 9 months sooner"
    assert keep_rules.amount(0) == "No change"


class Apps:
    """Jellyfin and Radarr as one stand-in."""

    def __init__(self):
        self.down, self.saved = False, []
        self.lists = [
            {"id": 3, "name": "Popular, spooky", "enabled": True, "enableAuto": True}
        ]
        self.films = [
            {"tmdbId": 1, "title": "A", "year": 2020, "lists": [3], "isExisting": True},
            {"tmdbId": 9, "title": "Gone", "year": 2021, "lists": [3],
             "isExcluded": True},
        ]  # fmt: skip

    def _up(self):
        if self.down:
            raise IntegrationError("down")

    def diskspace(self):
        self._up()
        return []

    def root_folders(self):
        self._up()
        return []

    def directors(self, text):
        self._up()
        names = ["Pat Director", "Patricia Director"]
        return [n for n in names if text.casefold() in n.casefold()]

    def directed_by(self, name):
        self._up()
        return ["AA-1"] if name == "Pat Director" else []

    def import_lists(self):
        self._up()
        return self.lists

    def list_movies(self):
        self._up()
        return self.films

    def quality_profiles(self):
        return [{"id": 1, "name": "HD"}]

    def save_import_list(self, entry):
        self.saved.append(dict(entry))

    def queue(self):
        return {"records": []}


@pytest.fixture
def films(app, monkeypatch):
    apps = Apps()
    monkeypatch.setattr("curatarr.services.client", lambda _kind: apps)
    monkeypatch.setattr("curatarr.lifecycle.client", lambda _kind: apps)
    monkeypatch.setattr("curatarr.services.configured", lambda kind: kind != "sonarr")
    library = Library(
        jellyfin_library_id="m", name="Films", media_type="movies", enabled=True
    )
    db.session.add(library)
    db.session.flush()
    found = {}
    for n, name in enumerate("abc", 1):
        media = MediaIdentity(
            library_id=library.id,
            media_type="movie",
            title=name.upper(),
            jellyfin_id=f"aa{n}",
            tmdb_id=n,
            radarr_id=n,
            added_at=utcnow() - timedelta(days=1000 - n),
            genres=["Horror"] if name == "b" else ["Drama"],
        )
        media.parts.append(MediaPart(kind="movie", has_file=True, size_bytes=100))
        db.session.add(media)
        found[name] = media
    db.session.commit()
    curation.forget()
    found["apps"] = apps
    return found


def test_a_director_is_matched_through_jellyfin(films):
    with pytest.raises(ValueError, match="Which one"):
        keep_rules.add("director", "pat", 365)
    with pytest.raises(ValueError, match="no director"):
        keep_rules.add("director", "nobody", 365)
    rule = keep_rules.add("director", "pat director", 365)
    assert rule["name"] == "Pat Director"
    assert keep_rules.why(films["a"].id) == [("Directed by Pat Director", 365)]
    assert keep_rules.days(films["b"].id) == 0


def test_a_list_covers_whats_on_it_and_what_it_added(films):
    films["c"].origin = {
        "short": "Popular, spooky",
        "reasons": [{"text": "On Radarr's import list: Popular, spooky"}],
    }
    db.session.commit()
    keep_rules.add("list", "radarr:3", -180)
    assert [keep_rules.days(films[n].id) for n in "abc"] == [-180, 0, -180]


def test_added_by_a_person_or_a_list(films):
    films["a"].origin = {"short": "Added by hand", "reasons": []}
    set_setting(curation.REQUESTS_KEY, {films["b"].id: [{"user": "Sam"}]})
    db.session.add(
        LifecycleAction(
            action_type="film_added",
            state="SUCCEEDED",
            idempotency_key="x",
            reason_text="Added",
            payload_json={"tmdb_id": 3, "by_person": True},
        )
    )
    db.session.commit()
    keep_rules.add("added", "person", 180)
    assert all(keep_rules.days(films[n].id) == 180 for n in "abc")


def test_rules_add_up_and_can_be_changed_and_removed(films):
    keep_rules.add("genre", "horror", -90)
    rule = keep_rules.add("genre", "Horror", 90)
    assert len(keep_rules.rules()) == 1
    keep_rules.mark(films["b"], 365)
    assert keep_rules.days(films["b"].id) == 455
    keep_rules.remove(rule["id"])
    assert keep_rules.days(films["b"].id) == 365
    keep_rules.mark(films["b"], 0)
    assert keep_rules.why(films["b"].id) == []


def test_a_sync_keeps_the_titles_when_jellyfin_is_down(films):
    keep_rules.add("director", "Pat Director", 365)
    films["apps"].down = True
    keep_rules.refresh()
    assert keep_rules.days(films["a"].id) == 365


def test_the_page_shows_the_order_and_whats_kept_back(films, client):
    group = lifecycle.first_to_go(limit=2)[0]
    assert [r["media"].title for r in group["first"]] == ["A", "B"]
    client.post(
        "/settings/what-goes-first",
        data={"kind": "director", "value": "Pat Director", "days": "365"},
    )
    group = lifecycle.first_to_go(limit=2)[0]
    assert [r["media"].title for r in group["first"]] == ["B", "C"]
    assert [r["media"].title for r in group["spared"]] == ["A"]
    page = client.get("/settings/what-goes-first").text
    assert "Automatic cleanup is off" in page
    set_setting("global_policy", {"inactivity_cleanup": True})
    db.session.commit()
    page = client.get("/settings/what-goes-first").text
    assert "Automatic cleanup is off" not in page
    assert "Directed by Pat Director" in page and "1 title here" in page
    assert "keep 1 year longer" in client.get("/settings/what-goes-first/order").text
    for about in ("list", "added", "genre"):
        page = client.get(f"/settings/what-goes-first?about={about}")
        assert page.status_code == 200
    title = f"/titles/{films['c'].id}"
    client.post(f"{title}/keep-longer", data={"days": "180"})
    assert 'value="180" selected' in client.get(title).text


def test_lists_are_shown_and_switched(films, client):
    page = client.get("/lists").text
    assert "Popular, spooky" in page and "2 on it now, 1 here" in page
    page = client.get("/lists/radarr/3").text
    assert "In the library" in page and "Kept out: deleted before" in page
    assert client.get("/lists/radarr/4").status_code == 404
    client.post("/lists/radarr/3/off")
    assert films["apps"].saved[-1]["enableAuto"] is False
    assert films["apps"].saved[-1]["enabled"] is True  # still read
    client.post("/lists/radarr/3/on")
    assert films["apps"].saved[-1]["enableAuto"] is True
    assert client.post("/lists/seerr/3/on").status_code == 404
    films["apps"].down = True
    assert "Radarr isn't answering" in client.get("/lists").text


def test_only_administrators_change_them(app):
    from curatarr.routes import HOUSEHOLD_PAGES

    assert (
        not {
            "main.first_to_go",
            "main.first_to_go_order",
            "main.keep_rule_save",
            "main.keep_rule_remove",
            "main.title_keep_longer",
            "main.import_lists",
            "main.import_list",
            "main.import_list_switch",
        }
        & HOUSEHOLD_PAGES
    )
    assert import_lists.APPS
