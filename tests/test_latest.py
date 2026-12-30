"""Shows that keep only their latest episodes (latest.py)."""

from datetime import timedelta

import pytest

from curatarr import db, latest, missing_keep
from curatarr.models import (
    Library,
    LibraryPolicy,
    LifecycleAction,
    MediaIdentity,
    MediaPart,
    PurgeCandidate,
    utcnow,
)
from curatarr.services import _plan_acquisition, reconcile_acquisition, resolved_policy


class Sonarr:
    """Answers from the show's episodes as they were synced."""

    def __init__(self, media):
        self.media, self.busy, self.calls = media, False, []
        self.monitored = {
            p.sonarr_episode_id: True for p in media.parts if p.sonarr_episode_id
        }

    def queue(self):
        return {"records": [{"seriesId": self.media.sonarr_id}] if self.busy else []}

    def request(self, _method, _path):
        return {"tvdbId": self.media.tvdb_id}

    def episodes(self, _series_id):
        return [
            {
                "id": p.sonarr_episode_id,
                "hasFile": p.has_file,
                "episodeFileId": p.arr_file_id if p.has_file else 0,
                "monitored": self.monitored[p.sonarr_episode_id],
            }
            for p in self.media.parts
        ]

    def episode_files(self, _series_id):
        return [
            {"id": i, "size": 100}
            for i in {p.arr_file_id for p in self.media.parts if p.has_file}
        ]

    def unmonitor_episode(self, episode_id):
        self.monitored[episode_id] = False
        return True

    def set_episodes_monitored(self, ids, monitored):
        self.monitored |= dict.fromkeys(ids, monitored)

    def delete_episode_file(self, file_id):
        self.calls.append(file_id)


class Jellyfin:
    def __init__(self, media):
        self.media, self.data, self.now_playing = media, {}, []

    def users(self):
        return [{"Id": "sam"}, {"Id": "pat"}]

    def sessions(self):
        return [
            {"NowPlayingItem": {"Id": i, "SeriesId": "news"}} for i in self.now_playing
        ]

    def user_items(self, user_id, parent_id, start, _limit):
        assert parent_id == "news"
        rows = [
            {"Id": item, "Type": "Episode", "UserData": data}
            for (user, item), data in self.data.items()
            if user == user_id
        ]
        return {"Items": rows[start:], "TotalRecordCount": len(rows)}

    def item(self, _item_id):
        return {"ProviderIds": {"Tvdb": str(self.media.tvdb_id)}}

    def paths(self, _ids):
        return {}


def add(media, season, number, days, has_file):
    """An episode that aired ``days`` ago (in the future when negative)."""
    code = season * 100 + number
    part = MediaPart(
        kind="episode",
        season_number=season,
        episode_number=number,
        sonarr_episode_id=code,
        arr_file_id=code * 10 if has_file else None,
        has_file=has_file,
        acquired_at=utcnow() if has_file else None,
        size_bytes=100 if has_file else 0,
        jellyfin_id=f"ep-{code}",
        air_date=utcnow() - timedelta(days=days) if days is not None else None,
    )
    media.parts.append(part)
    db.session.commit()
    return part


@pytest.fixture
def show(app, monkeypatch):
    """A weekly show: Season 1 long ago, six of Season 59 on disk, one to come."""
    library = Library(jellyfin_library_id="tv", name="TV", media_type="tv")
    db.session.add(library)
    db.session.flush()
    db.session.add(LibraryPolicy(library_id=library.id, policy_json={"dry_run": False}))
    media = MediaIdentity(
        library_id=library.id,
        media_type="series",
        title="Weekly News",
        jellyfin_id="news",
        sonarr_id=7,
        tvdb_id=70,
        arr_monitored=True,
        added_at=utcnow(),
    )
    db.session.add(media)
    db.session.commit()
    for number in (1, 2, 3):
        add(media, 1, number, 20000 - 7 * number, False)
    for number in range(1, 7):
        add(media, 59, number, 44 - 7 * number, True)
    add(media, 59, 7, -5, False)
    media.sonarr, media.jellyfin = Sonarr(media), Jellyfin(media)
    pick = lambda kind: media.sonarr if kind == "sonarr" else media.jellyfin
    monkeypatch.setattr("curatarr.services.client", pick)
    monkeypatch.setattr("curatarr.lifecycle.client", pick)
    return media


def on_disk(media):
    return sorted(
        (p.season_number, p.episode_number) for p in media.parts if p.has_file
    )


def requests():
    return [
        a.payload_json
        for a in db.session.query(LifecycleAction).filter_by(
            action_type="sonarr_season_search"
        )
    ]


def test_the_oldest_goes_once_a_newer_one_has_arrived(show):
    latest.save(show, 6)
    assert latest.sweep() == 0 and len(on_disk(show)) == 6
    new = add(show, 59, 8, 1, True)
    show.sonarr.monitored[new.sonarr_episode_id] = True
    show.sonarr.busy = True  # still importing: not now
    assert latest.sweep() == 0
    show.sonarr.busy = False
    assert latest.sweep() == 1
    assert show.sonarr.calls == [59010]
    assert on_disk(show)[0] == (59, 2) and len(on_disk(show)) == 6
    assert show.sonarr.monitored[5901] is False  # so it doesn't come back
    assert latest.sweep() == 0  # and that's all


def test_watched_or_not_but_never_a_favourite_or_one_under_way(show):
    lately = utcnow().isoformat()
    show.jellyfin.data = {
        ("sam", "ep-5901"): {"IsFavorite": True},
        ("pat", "ep-5902"): {"PlaybackPositionTicks": 5, "LastPlayedDate": lately},
        ("pat", "ep-5903"): {"Played": True, "LastPlayedDate": lately},
        # Given up long ago.
        ("sam", "ep-5904"): {
            "PlaybackPositionTicks": 5,
            "LastPlayedDate": (utcnow() - timedelta(days=60)).isoformat(),
        },
    }
    show.jellyfin.now_playing = ["ep-5905"]
    latest.save(show, 1)
    assert latest.sweep() == 1
    assert on_disk(show) == [(59, 1), (59, 2), (59, 5), (59, 6)]


def test_a_double_episode_stays_whole(show):
    first, second = (
        p for p in show.parts if p.season_number == 59 and p.episode_number in (3, 4)
    )
    second.arr_file_id = first.arr_file_id
    db.session.commit()
    latest.save(show, 3)
    assert latest.sweep() == 1
    assert on_disk(show) == [(59, 3), (59, 4), (59, 5), (59, 6)]


def test_specials_and_undated_episodes_are_left_alone(show):
    for season, number in ((0, 1), (58, 9)):
        part = add(show, season, number, None if season else 400, True)
        show.sonarr.monitored[part.sonarr_episode_id] = True
    latest.save(show, 6)
    assert latest.sweep() == 0 and len(on_disk(show)) == 8


def test_dry_run_records_it_once(show):
    show.library.policy.policy_json = {"dry_run": True}
    latest.save(show, 4)
    latest.sweep()
    latest.sweep()
    assert not show.sonarr.calls and len(on_disk(show)) == 6
    assert (
        db.session.query(LifecycleAction).filter_by(action_type="would_delete").count()
        == 1
    )


def test_a_refused_deletion_isnt_tried_every_hour(show):
    show.sonarr.request = lambda *_args: {"tvdbId": 1}  # another show
    latest.save(show, 4)
    latest.sweep()
    latest.sweep()
    assert [c.state for c in db.session.query(PurgeCandidate)] == ["BLOCKED"]
    assert not show.sonarr.calls


def test_turned_off_before_it_runs_deletes_nothing(show, monkeypatch):
    from curatarr.lifecycle import execute_approved

    monkeypatch.setattr("curatarr.lifecycle.execute_approved", lambda _id: "deferred")
    latest.save(show, 4)
    latest.sweep()
    candidate = db.session.query(PurgeCandidate).one()
    latest.save(show, None)
    assert execute_approved(candidate.id) == "blocked"
    assert not show.sonarr.calls


def test_never_purge_wins(show):
    show.library.policy.policy_json = {"dry_run": False, "never_purge": True}
    db.session.commit()
    with pytest.raises(ValueError, match="Never Purge"):
        latest.save(show, 4)


def test_nothing_older_is_fetched(show):
    """Its first episodes aren't kept, and watching one doesn't bring the
    rest of the season; Sonarr stops looking for old ones."""
    latest.save(show, 6)
    for number in (2, 3):
        show.sonarr.monitored[100 + number] = False
    _plan_acquisition(show, 59, None)
    reconcile_acquisition()
    assert requests() == []
    assert show.sonarr.monitored[101] is False
    assert show.sonarr.monitored[5907] is True
    assert missing_keep.rows() == []


@pytest.mark.parametrize("kind", ["standard", "daily"])
def test_the_newest_are_fetched_and_those_to_come_monitored(show, kind):
    """A show with nothing yet gets its latest few; a daily one too."""
    show.series_type = kind
    for part in show.parts:
        part.has_file, part.acquired_at = False, None
    db.session.commit()
    show.sonarr.monitored = dict.fromkeys(show.sonarr.monitored, False)
    latest.save(show, 2)
    reconcile_acquisition()
    asked = requests()
    assert [(r["episode_ids"], r["search_now"]) for r in asked] == [
        ([5905, 5906], True),
        ([5907], False),
    ]
    assert not any(r["whole_season"] for r in asked)
    reconcile_acquisition()
    assert len(requests()) == 2


def test_one_someone_deleted_isnt_fetched_again(show):
    gone = next(p for p in show.parts if p.sonarr_episode_id == 5906)
    gone.has_file = False
    db.session.commit()
    latest.save(show, 4)
    reconcile_acquisition()
    assert requests() == []


def test_the_page_asks_before_deleting(show, client):
    url = f"/titles/{show.id}"
    assert "Keep only the latest episodes" in client.get(url).text
    page = client.post(url + "/latest", data={"count": "4"}).text
    assert "2 episode files" in page and "S59E01" in page and "S59E03" not in page
    db.session.refresh(show)
    assert show.override is None
    client.post(url + "/latest", data={"count": "4", "confirm": "yes"})
    db.session.expire_all()
    assert resolved_policy(show)[0]["keep_latest"] == 4
    # The other per-title rules, saved from the same page, leave it alone.
    client.post(url, data={"grace_days": "3"})
    client.post("/titles/never-remove", data={"media_id": "none"})
    db.session.expire_all()
    assert resolved_policy(show)[0]["keep_latest"] == 4
    page = client.get(url).text
    assert "On: the latest 4." in page and "Reset to minimum" not in page
    for bad in ("0", "501", "", "x"):
        client.post(url + "/latest", data={"count": bad, "confirm": "yes"})
    db.session.expire_all()
    assert resolved_policy(show)[0]["keep_latest"] == 4
    client.post(url + "/latest", data={"off": "1"})
    db.session.expire_all()
    assert resolved_policy(show)[0]["keep_latest"] is None


def test_history_says_what_went(show, client):
    latest.save(show, 4)
    latest.sweep()
    page = client.get("/history").text
    assert "Episodes deleted" in page and "S59E01, S59E02 are older" in page


def test_it_can_be_turned_off_for_a_show_sonarr_no_longer_has(show, client):
    latest.save(show, 4)
    show.sonarr_id = None
    db.session.commit()
    answer = client.post(f"/titles/{show.id}/latest", data={"off": "1"})
    assert answer.status_code == 302
    db.session.expire_all()
    assert "keep_latest" not in show.override.override_json
