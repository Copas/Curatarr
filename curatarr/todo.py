"""How many things need a person, by kind: the menu's To do number, its tabs'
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


def count_all() -> dict[str, int]:
    from . import artwork_jobs, failed_downloads, misfiled, playback_trouble
    from .enrichment import identity_issues, maintenance_failed_count

    return {
        "review": decisions(),
        "problems": len(files())
        + playback_trouble.count()
        + failed_downloads.count()
        + len(missing_episodes())
        + len(wrong_versions())
        + len(misfiled.needing_a_person()),
        "dubs": len(dubs()),
        "identity": len(identity_issues()),
        "pictures": artwork_jobs.overview()["review"],
        "failed": maintenance_failed_count(),
    }


def total(counts: dict[str, int]) -> int:
    """Everything, with failed jobs as one thing: they're tried again together."""
    return sum(n for kind, n in counts.items() if kind != "failed") + bool(
        counts.get("failed")
    )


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
