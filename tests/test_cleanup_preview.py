import os
from datetime import timedelta

from curatarr import db, watch_history
from curatarr.cleanup_trial import run
from curatarr.lifecycle import first_to_go
from curatarr.models import (
    Library,
    LifecycleAction,
    MediaIdentity,
    MediaPart,
    PurgeCandidate,
    UserMediaState,
    utcnow,
)
from curatarr.services import set_setting, setting


class NasNotReported:
    def diskspace(self):
        return [{"path": "/", "totalSpace": 10_000, "freeSpace": 9_000}]

    def queue(self):
        return {"records": []}


def _setup(monkeypatch, tmp_path):
    class Stats:  # 1000-byte disk, 600 free (60%): no real pressure
        f_blocks, f_frsize, f_bavail = 1000, 1, 600

    real = os.statvfs
    monkeypatch.setattr(
        "os.statvfs", lambda p: Stats() if str(p).startswith(str(tmp_path)) else real(p)
    )
    monkeypatch.setattr("curatarr.lifecycle.client", lambda _k: NasNotReported())
    library = Library(jellyfin_library_id="m", name="Movies", media_type="movies")
    db.session.add(library)
    db.session.flush()
    for index in range(1, 5):
        media = MediaIdentity(
            library_id=library.id,
            media_type="movie",
            title=f"Film {index}",
            jellyfin_id=f"film-{index}",
            radarr_id=index,
            tmdb_id=index,
            added_at=utcnow() - timedelta(days=500 - index * 10),
        )
        db.session.add(media)
        db.session.flush()
        db.session.add(
            MediaPart(
                media_identity_id=media.id,
                kind="movie_file",
                has_file=True,
                size_bytes=40,
            )
        )
    db.session.commit()


def test_preview_shows_only_enough_and_changes_nothing(
    app, client, monkeypatch, tmp_path
):
    _setup(monkeypatch, tmp_path)
    # Pretend 10% free: 50 bytes are needed to get back to 15%, so two 40s.
    page = client.get(f"/cleanup-preview?free=10&path={tmp_path}").text
    assert "2 of the 4 titles that could go would be picked" in page
    assert "Leaving Soon, then goes after 14 days" in page
    assert page.index(">Film 1<") < page.index(">Film 2<")  # oldest first
    assert ">Film 3<" not in page
    assert db.session.query(PurgeCandidate).count() == 0
    assert db.session.query(LifecycleAction).count() == 0


def test_preview_reports_when_nothing_would_be_picked(
    app, client, monkeypatch, tmp_path
):
    _setup(monkeypatch, tmp_path)
    page = client.get(f"/cleanup-preview?free=40&path={tmp_path}").text
    assert "nothing would be picked" in page


def test_preview_flags_disks_it_cannot_measure(app, client, monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path)
    page = client.get("/cleanup-preview?free=10&path=/no/such/mount").text
    assert "Could not measure the disk for: Movies" in page


def test_preview_page_sits_under_cleanup(app, client):
    page = client.get("/cleanup-preview").text
    assert 'href="/rules/retention" aria-current="page">Cleanup<' in page
    assert "<h1>Test cleanup</h1>" in page
    assert "Test cleanup" in client.get("/rules/retention").text


def test_films_and_shows_on_one_disk_follow_the_chosen_order(
    app, monkeypatch, tmp_path
):
    """The order chosen was ignored with more than one library on a disk, and a
    film watched lately went before anything nobody had watched."""
    _setup(monkeypatch, tmp_path)
    now = utcnow()
    shows = Library(jellyfin_library_id="t", name="Shows", media_type="tv")
    db.session.add(shows)
    db.session.flush()
    show = MediaIdentity(
        library_id=shows.id,
        media_type="series",
        title="Big show",
        jellyfin_id="big-show",
        sonarr_id=1,
        tvdb_id=1,
        added_at=now - timedelta(days=100),
    )
    db.session.add(show)
    db.session.flush()
    for number in range(1, 7):  # the first three are always kept
        db.session.add(
            MediaPart(
                media_identity_id=show.id,
                kind="episode",
                season_number=1,
                episode_number=number,
                has_file=True,
                size_bytes=300,
            )
        )
    films = {m.title: m for m in db.session.query(MediaIdentity)}
    for title, days in (("Film 1", 2), ("Film 2", 200)):
        db.session.add(
            UserMediaState(
                media_identity_id=films[title].id,
                jellyfin_user_id="alex",
                last_played_at=now - timedelta(days=days),
            )
        )
    # Film 4 was finished; Film 1, two days ago, and Film 2 were only started.
    db.session.add(
        UserMediaState(
            media_identity_id=films["Film 4"].id,
            jellyfin_user_id="alex",
            last_played_at=now - timedelta(days=45),
        )
    )
    db.session.commit()
    watch_history.sync(
        [
            (films[title].id, "alex", None, None, finished, now, 1)
            for title, finished in (
                ("Film 1", False),
                ("Film 2", False),
                ("Film 4", True),
            )
        ]
    )

    def order(strategy):
        chosen = {"purge_strategy": strategy} if strategy else {}
        set_setting("global_policy", {"disk_path": str(tmp_path)} | chosen)
        db.session.commit()
        (disk,) = run(free_percent=0, disk_path=str(tmp_path))["disks"]
        (everything,) = first_to_go()
        assert disk["libraries"] == ["Movies", "Shows"]
        picks = [row["media"].title for row in disk["now"]["picks"]]
        full = [row["media"].title for row in everything["first"]]
        assert "Film 1" not in full and full[: len(picks)] == picks
        return picks, full

    # 150 bytes are needed: the show alone is enough, or films and then it.
    assert order("big_shows_first") == (
        ["Big show"],
        ["Big show", "Film 4", "Film 3", "Film 2"],
    )
    assert order("oldest_unwatched_first")[0] == ["Film 3", "Big show"]
    # None chosen: each kind of library has its own, so the films' is used.
    assert order(None)[0] == ["Film 2", "Film 4", "Film 3", "Big show"]


def _watched(title, days, finished):
    film = db.session.query(MediaIdentity).filter_by(title=title).one()
    at = utcnow() - timedelta(days=days)
    db.session.add(
        UserMediaState(
            media_identity_id=film.id, jellyfin_user_id="alex", last_played_at=at
        )
    )
    db.session.commit()
    watch_history.sync([(film.id, "alex", None, None, finished, at, 1)])


def test_settings_are_tried_without_saving_then_used(
    app, client, monkeypatch, tmp_path
):
    _setup(monkeypatch, tmp_path)
    _watched("Film 1", 40, finished=True)
    set_setting("global_policy", {"finished_movie_days": 60})
    db.session.commit()
    ask = f"/cleanup-preview?free=10&path={tmp_path}"
    # As things are it's safe for 60 days, and the page says so when asked.
    page = client.get(f"{ask}&find=film+1").text
    assert "Left alone: finished too lately to go" in page
    assert "Finished; last watched 40 days ago" in page
    assert "Use these settings" not in page
    # With 30 it goes, in place of one that goes now.
    tried = client.get(
        f"{ask}&find=film+1&finished_movie_days=30&purge_strategy=big_shows_first"
    ).text
    assert "Picked, number 1 in line" in tried and "Only with these settings" in tried
    assert "1 title would stay that go with your settings now" in tried
    assert "Use these settings" in tried
    assert setting("global_policy") == {"finished_movie_days": 60}  # only tried
    assert db.session.query(PurgeCandidate).count() == 0

    client.post(
        "/cleanup-preview/use",
        data={
            "finished_movie_days": "30",
            "purge_strategy": "big_shows_first",
            "dry_run": "false",  # not one of those that can be tried
        },
    )
    assert setting("global_policy") == {"purge_strategy": "big_shows_first"}


def test_what_happens_follows_the_review_mode(app, client, monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path)
    ask = f"/cleanup-preview?path={tmp_path}"
    asked = client.get(f"{ask}&free=10&low_pressure_review_mode=require_review").text
    assert "Waits on To do for your OK" in asked
    assert "Goes at once, with no notice" in client.get(f"{ask}&free=5").text


def test_space_can_be_used_up_instead(app, monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path)
    (disk,) = run(adding=500, disk_path=str(tmp_path))["disks"]
    assert disk["free"] == 100 and len(disk["now"]["picks"]) == 2
    (disk,) = run(adding=5000, disk_path=str(tmp_path))["disks"]
    assert disk["free"] == 0


def test_wrong_numbers_are_said_plainly(app, client, monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path)
    for query, said in (
        ("free=150", "between 0 and 100"),
        ("free=nan", "between 0 and 100"),
        ("adding=lots", "in TB, such as 5"),
        ("adding=inf", "in TB, such as 5"),
        ("free=10&finished_movie_days=-4", "Days a finished movie is safe"),
        ("free=10&low_free_percent=5", "Critical free-space threshold"),
    ):
        page = client.get(f"/cleanup-preview?{query}")
        assert page.status_code == 200 and said in page.text, query


def test_every_reason_has_words():
    import inspect
    import re

    from curatarr import cleanup_trial, policy

    source = inspect.getsource(policy._left_alone) + inspect.getsource(policy.why_kept)
    returned = " ".join(re.findall(r"return (.*)", source))
    assert set(re.findall(r'"(\w+)"', returned)) == set(cleanup_trial.KEPT)
