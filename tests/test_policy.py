from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from curatarr.policy import (
    CandidateInput,
    acquisition_seasons,
    can_make_room,
    effective_policy,
    eligible,
    minimum_satisfied,
    rank,
    reclaimable_bytes,
    select_to_low_water,
    validate_policy,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def item(name, days, *, watched=None, favorite=False, size=100):
    return CandidateInput(
        name,
        "movie",
        NOW - timedelta(days=days),
        NOW - timedelta(days=watched) if watched else None,
        size,
        favorite=favorite,
    )


def test_inheritance_and_invalid_quota():
    values, sources = effective_policy(
        "movie",
        {"grace_days": 10},
        {"grace_days": 20},
        {"grace_days": 3, "never_purge": True},
    )
    assert values["grace_days"] == 3 and sources["grace_days"] == "title"
    assert values["never_purge"] is True
    with pytest.raises(ValueError):
        validate_policy(
            {"quota_enabled": True, "high_water_bytes": 100, "low_water_bytes": 100}
        )


@pytest.mark.parametrize("path", [r"C:\Media\Movies", "D:/TV", r"\\nas\Media\Movies"])
def test_windows_arr_disk_paths_are_valid(path):
    assert validate_policy({"disk_path": path})["disk_path"] == path


@pytest.mark.parametrize("path", ["C:Media", r"\Media", "Media/Movies"])
def test_relative_arr_disk_paths_are_invalid(path):
    with pytest.raises(ValueError, match="Disk path must be an absolute"):
        validate_policy({"disk_path": path})


def test_acquisition_never_skips_two_seasons():
    parts = [SimpleNamespace(kind="episode", season_number=s) for s in (0, 1, 2, 4)]
    policy, _ = effective_policy("series")
    assert acquisition_seasons(parts, 1, policy) == [1, 2]
    assert acquisition_seasons(parts, 2, policy) == [2, 4]
    assert acquisition_seasons(parts, 0, policy) == []


def test_footprint_and_grace():
    policy, _ = effective_policy("series")
    parts = [
        SimpleNamespace(
            kind="episode",
            season_number=1,
            episode_number=n,
            has_file=True,
            size_bytes=100,
        )
        for n in range(1, 6)
    ]
    assert reclaimable_bytes(parts, policy) == 200
    assert minimum_satisfied(parts, policy)
    parts[1].has_file = False
    assert not minimum_satisfied(parts, policy)
    parts[1].has_file = True
    assert not eligible(item("new", 2), policy, NOW)
    assert eligible(item("old", 40), policy, NOW)
    assert not eligible(
        item("protected", 40).__class__(
            "protected", "movie", NOW - timedelta(days=40), None, 100, never_purge=True
        ),
        policy,
        NOW,
    )
    active_show = CandidateInput(
        "active-show",
        "series",
        NOW - timedelta(days=200),
        NOW - timedelta(days=3),
        100,
    )
    assert not eligible(active_show, policy, NOW)


def test_rankings_and_watermarks():
    movies = [
        item("fav", 200, watched=150, favorite=True),
        item("old_watched", 200, watched=100),
        item("new_watched", 200, watched=10),
        item("unwatched", 200),
    ]
    assert [
        x.media_id for x in rank(movies, "oldest_watched_nonfavorite_first", NOW)
    ] == ["old_watched", "new_watched", "unwatched", "fav"]
    assert rank(movies, "oldest_unwatched_first", NOW)[0].media_id == "unwatched"
    selected, deficit = select_to_low_water(movies, 300, 200, 100)
    assert len(selected) == 2 and deficit == 0
    assert select_to_low_water(movies, 200, 200, 100) == ([], 0)


def unwatched(media_id, days, size=1, *, show=False, **more):
    kind = "series" if show else "movie"
    return CandidateInput(
        media_id, kind, NOW - timedelta(days=days), None, size, **more
    )


def big_shows_first(*items, now=NOW):
    return [i.media_id for i in rank(list(items), "big_shows_first", now)]


def test_big_shows_go_first_then_finished_films():
    old_small = unwatched("old-small-show", 300, 1, show=True)
    new_big = unwatched("new-big-show", 60, 100, show=True)
    left = replace(
        unwatched("left-show", 900, 500, show=True),
        last_played_at=NOW - timedelta(days=400),
    )
    finished = replace(item("finished", 200, watched=40), finished=True)
    started = item("started", 200, watched=190)
    never = unwatched("never", 500, 1000, from_list=True)
    favorite = replace(finished, media_id="favorite", favorite=True)
    assert big_shows_first(
        favorite, never, started, finished, left, old_small, new_big
    ) == [
        "new-big-show",
        "old-small-show",
        "left-show",
        "finished",
        "never",
        "started",
        "favorite",
    ]
    # A rule that keeps one past today puts it behind the others of its kind.
    kept = unwatched("kept", 60, 1000, show=True, keep_days=365)
    assert big_shows_first(kept, old_small, finished) == [
        "old-small-show",
        "kept",
        "finished",
    ]


def test_of_films_here_as_long_the_oldest_release_goes_first():
    new = unwatched("new", 85, 900, year=2024)
    old = unwatched("old", 65, 1, year=1971)
    undated = unwatched("undated", 80, 900)
    longest = unwatched("longest", 95, 1, year=2025)
    assert big_shows_first(new, undated, old, longest) == [
        "longest",
        "old",
        "new",
        "undated",
    ]
    seen = [
        replace(item(name, 300, watched=days), finished=True, year=year)
        for name, days, year in (("seen-new", 58, 2020), ("seen-old", 31, 1950))
    ]
    assert big_shows_first(*seen) == ["seen-old", "seen-new"]


def test_what_is_marked_stays_ahead_as_days_pass():
    slow = unwatched("slow", 100, 100, show=True)
    fast = unwatched("fast", 40, 200, show=True)
    assert big_shows_first(slow, fast) == ["slow", "fast"]
    later = NOW + timedelta(days=30)
    assert big_shows_first(slow, fast, now=later) == ["fast", "slow"]
    assert big_shows_first(replace(slow, marked=True), fast, now=later)[0] == "slow"
    # Unless someone has since asked to keep it longer.
    asked = replace(slow, marked=True, keep_days=90)
    assert big_shows_first(asked, fast, now=later)[0] == "fast"


def test_a_film_watched_lately_makes_no_room_but_can_be_removed():
    policy, _ = effective_policy("movie", {"movie_inactivity_days": 180})

    def after(days, **more):
        return replace(item("film", 300, watched=days), **more)

    # Only started: they may come back to it. Finished: 30 days.
    assert not can_make_room(after(179), policy, NOW)
    assert can_make_room(after(181), policy, NOW)
    assert not can_make_room(after(29, finished=True), policy, NOW)
    assert can_make_room(after(31, finished=True), policy, NOW)
    assert can_make_room(item("never", 300), policy, NOW)
    assert not can_make_room(after(181), policy, NOW, healthy=False)
    # "Leave after watched" and other removals people ask for still work.
    assert eligible(after(1, finished=True), policy, NOW)
