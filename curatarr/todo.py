"""How many things need a person, by kind: the menu's To do number, its filters'
numbers and Home's heading all come from here, so they agree.

What Curatarr is already seeing to by itself (a better copy being looked for,
an automatic fix about to run) isn't counted: it's listed on its page, but
there's nothing for anyone to do about it.
"""

import time

from flask import current_app

CACHE_SECONDS = 20  # the worker finds things meanwhile; an action clears it
CACHE_KEY = "curatarr_todo_counts"


def being_handled(status, automatic) -> bool:
    """A better copy is being looked for, or will be without anyone asking."""
    return status == "pending" or (status is None and automatic)


def decisions() -> int:
    from . import db
    from .models import PurgeCandidate
    from .services import DECIDE_STATES

    return (
        db.session.query(PurgeCandidate)
        .filter(PurgeCandidate.state.in_(DECIDE_STATES))
        .count()
    )


def dubs() -> list:
    """Files with no English audio that wait for someone's say."""
    from . import autofix, better_copy, dub_jobs

    auto = autofix.enabled()["dubs"]
    return [
        state
        for state in dub_jobs.review()["to_act"]
        if not being_handled(better_copy.status(state, "dub"), auto)
    ]


def files() -> list:
    """Files with burned-in subtitles or damage that wait for someone's say."""
    from . import autofix, better_copy, filecheck_jobs

    auto = autofix.enabled()["files"]
    return [
        state
        for state in filecheck_jobs.review()["to_act"]
        if not being_handled(better_copy.status(state, "file"), auto)
    ]


def wrong_versions() -> list[dict]:
    from . import autofix, wrong_version

    auto = autofix.enabled()["wrong_show"]
    return [
        row for row in wrong_version.rows() if not being_handled(row["status"], auto)
    ]


def missing_episodes() -> list[dict]:
    from . import autofix, missing_keep

    auto = autofix.enabled()["missing"]
    return [
        row
        for row in missing_keep.rows()
        if row["state"] != "waiting" and not (row["state"] == "new" and auto)
    ]


KINDS = ("space", "files", "language", "episodes", "pictures")  # To do's filters


def _unasked(rows, column) -> bool:
    """Whether any of these files still waits for Fix or Keep."""
    return any(not (getattr(row, column) or {}).get("approved") for row in rows)


def count_all() -> dict[str, int]:
    """{kind: how many}, and "failed": the failed jobs. Things done together
    with one button (failed jobs, each Fix all) count as one."""
    from . import (
        artwork_jobs,
        default_audio,
        failed_downloads,
        misfiled,
        playback_trouble,
        seek_repair,
    )
    from .enrichment import identity_issues, maintenance_failed_count

    failed = maintenance_failed_count()
    flagged = identity_issues()
    foreign = sum(1 for state in flagged if state.identity_issue.get("kind") == "audio")
    return {
        "space": decisions(),
        "files": len(files())
        + playback_trouble.count()
        + failed_downloads.count()
        + _unasked(seek_repair.found_rows(), "seek_layout")
        + bool(failed),
        "language": len(dubs())
        + foreign
        + _unasked(default_audio.found_rows(), "default_audio"),
        "episodes": len(missing_episodes())
        + len(wrong_versions())
        + len(misfiled.needing_a_person())
        + len(flagged)
        - foreign,
        "pictures": artwork_jobs.overview()["review"],
        "failed": failed,
    }


def total(counts: dict[str, int], kinds=KINDS) -> int:
    return sum(counts.get(kind, 0) for kind in kinds)


def counts() -> dict[str, int]:
    """count_all, kept a few seconds: every page's menu shows it."""
    if current_app.testing:
        return count_all()
    kept = current_app.extensions.get(CACHE_KEY)
    if kept and time.monotonic() - kept[0] < CACHE_SECONDS:
        return dict(kept[1])
    fresh = count_all()
    current_app.extensions[CACHE_KEY] = (time.monotonic(), fresh)
    return dict(fresh)


def forget() -> None:
    """Something was just decided or changed: count afresh next time."""
    current_app.extensions.pop(CACHE_KEY, None)
