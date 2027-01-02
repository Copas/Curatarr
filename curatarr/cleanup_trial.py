"""Settings -> Cleanup -> Test cleanup: what cleanup would do if the disk were
nearly full, with the settings as they are or with others.

It goes through the worker's own steps (lifecycle._pressure_groups, _in_order,
_select_from_group and _review_mode), so the two can't disagree, and writes
nothing: no title is marked, no poster changes, no setting is saved.
"""

from . import compression, db
from .lifecycle import (
    _in_order,
    _pressure_groups,
    _queue_ids,
    _review_mode,
    _select_from_group,
)
from .models import Library, MediaIdentity, utcnow
from .policy import _aware, effective_policy, merge_policy_form
from .services import resolved_policy, setting

# The settings that can be tried, as Settings -> Cleanup names them.
TRY = (
    "purge_strategy",
    "finished_movie_days",
    "movie_inactivity_days",
    "tv_inactivity_days",
    "low_free_percent",
    "critical_free_percent",
    "low_pressure_review_mode",
    "critical_pressure_review_mode",
)
TB = 1024**4
FOUND = 10  # titles shown for one search

# Why a title is left alone (policy.why_kept), in words.
KEPT = {
    "watched": "Watched too lately to go",
    "finished": "Finished too lately to go",
    "new": "Added too lately to go",
    "nothing": "Already down to the episodes you always keep",
    "playlist": "In someone's playlist",
    "never_purge": "Never Purge is on",
    "held": "Asked for lately, or in season",
    "snoozed": "You chose to keep it for now",
    "downloading": "Downloading now",
    "unmapped": "Not matched to Sonarr or Radarr, or missing episodes you always keep",
    "unreachable": "Sonarr or Radarr didn't answer",
}


def choices(form) -> tuple[dict, list[str]]:
    """(the global settings with what's being tried, which of them differ from
    now). ValueError says what's wrong with one."""
    now = setting("global_policy", {}) or {}
    values = merge_policy_form(now, form, [key for key in TRY if key in form])
    changed = set()
    for media_type in ("series", "movie"):
        before, _ = effective_policy(media_type, now)
        after, _ = effective_policy(media_type, values)
        changed |= {key for key in TRY if before[key] != after[key]}
    return values, [key for key in TRY if key in changed]


def own_settings(keys) -> list[str]:
    """Libraries with their own value for one of these, which the global one
    being tried doesn't change."""
    return [
        library.name
        for library in db.session.query(Library).order_by(Library.name)
        if library.policy and set(keys) & set(library.policy.policy_json or {})
    ]


def run(
    *, free_percent=None, adding=None, disk_path=None, values=None, find=""
) -> dict:
    """What cleanup would do with free space at free_percent, or with adding
    bytes more on the disk; with values (see choices), beside what it would do
    as things are.

    {"disks": [{"libraries", "total", "actual_free", "free", "now", "trial"}],
    "unmeasured": [library names], "compressing", "found": [...] or None}. "now" and "trial"
    are each what _outcome returns, or None when nothing would happen."""
    at, queue, inputs = utcnow(), _queue_ids(), {}

    def pretend(total, free):
        if adding is not None:
            return max(0, free - adding)
        return total * free_percent / 100

    titles = {
        media.id: media
        for media in db.session.query(MediaIdentity).filter_by(missing_since=None)
    }
    disks, unmeasured, pools = {}, [], {}
    for name, tried in (("now", None), ("trial", values)):
        if name == "trial" and values is None:
            continue
        groups, unmeasured = _pressure_groups(
            at, queue, pretend=pretend, disk_path=disk_path, values=tried, inputs=inputs
        )
        pools[name] = groups
        for key, group in groups.items():
            disk = disks.setdefault(
                key,
                {
                    "libraries": group["libraries"],
                    "total": group["total"],
                    "actual_free": group["actual_free"],
                    "free": group["free"],
                    "now": None,
                    "trial": None,
                },
            )
            disk[name] = _outcome(group, titles, at, tried)
    for disk in disks.values():
        _compare(disk)
    return {
        "disks": list(disks.values()),
        "unmeasured": unmeasured,
        # Low on space, cleanup first waits for these to be made smaller.
        "compressing": compression.holding(),
        "found": _find(find, pools.get("trial", pools["now"]), titles, at, values),
    }


def _outcome(group, titles, at, values) -> dict:
    picks, deficit = _select_from_group(group, at)
    rows, running = [], 0
    for item in picks:
        running += item.size_bytes
        media = titles[item.media_id]
        policy, sources = resolved_policy(media, values)
        rows.append(
            {
                "media": media,
                "library": media.library.name,
                "size": item.size_bytes,
                "running": running,
                "kind": _kind(item),
                "why": _standing(item, at),
                "then": _then(policy, sources, group["level"]),
            }
        )
    kinds, kept = {}, {}
    for row in rows:
        count, size = kinds.get(row["kind"], (0, 0))
        kinds[row["kind"]] = (count + 1, size + row["size"])
    for reason, item in group["left"].values():
        count, size = kept.get(reason, (0, 0))
        kept[reason] = (count + 1, size + item.size_bytes)
    return {
        "level": group["level"],
        "needed": group["needed"],
        "picks": rows,
        "freed": running,
        "deficit": deficit,
        "could": len(group["items"]),
        "kinds": kinds,
        "kept": sorted(
            ((KEPT[reason], *totals) for reason, totals in kept.items()),
            key=lambda row: -row[1],
        ),
    }


KINDS = (
    "Shows nobody has watched",
    "Shows left unwatched",
    "Finished movies",
    "Movies started, not finished",
    "Movies nobody has watched",
)


def _kind(item) -> str:
    if item.media_type == "series":
        return KINDS[1] if item.last_played_at else KINDS[0]
    if not item.last_played_at:
        return KINDS[4]
    return KINDS[2] if item.finished else KINDS[3]


def _days(since, at) -> str:
    days = max(0, (_aware(at) - _aware(since)).days)
    return "today" if not days else f"{days} day{'' if days == 1 else 's'} ago"


def _standing(item, at) -> str:
    """What's known of a title, for why it's picked or not."""
    if not item.last_played_at:
        text = f"Nobody has watched it; added {_days(item.added_at, at)}"
    elif item.media_type == "movie" and item.finished:
        text = f"Finished; last watched {_days(item.last_played_at, at)}"
    elif item.media_type == "movie":
        text = f"Started, not finished; last watched {_days(item.last_played_at, at)}"
    else:
        text = f"Last watched {_days(item.last_played_at, at)}"
    if item.favorite:
        text += "; a favorite, so among the last to go"
    elif item.rewatched:
        text += "; watched more than once, so among the last to go"
    return text


def _then(policy, sources, level) -> str:
    """What happens to a title picked at this level."""
    mode = _review_mode(policy, sources, f"{level}_pressure")
    if mode == "recommend":
        return "Only suggested"
    if mode == "require_review":
        return "Waits on To do for your OK"
    if level == "critical":
        return "Goes at once, with no notice"
    days = policy["notice_days"]
    return f"Leaving Soon, then goes after {days} day{'' if days == 1 else 's'}"


def _compare(disk) -> None:
    """Which picks are only in one of the two runs."""
    if disk["now"] is None or disk["trial"] is None:
        return
    before = {row["media"].id for row in disk["now"]["picks"]}
    after = {row["media"].id for row in disk["trial"]["picks"]}
    for row in disk["trial"]["picks"]:
        row["new"] = row["media"].id not in before
    disk["spared"] = [r for r in disk["now"]["picks"] if r["media"].id not in after]


def _find(text, groups, titles, at, values) -> list | None:
    """Where titles with this in their name stand, or None when not asked."""
    text = (text or "").strip().casefold()
    if not text:
        return None
    wanted = {id_ for id_, media in titles.items() if text in media.title.casefold()}
    found = []
    for group in groups.values():
        picked = {item.media_id for item in _select_from_group(group, at)[0]}
        for place, item in enumerate(_in_order(group, at), 1):
            if item.media_id in wanted:
                found.append(
                    {
                        "media": titles[item.media_id],
                        "picked": item.media_id in picked,
                        "says": f"Picked, number {place} in line"
                        if item.media_id in picked
                        else f"Not picked: number {place} in line, and enough is "
                        "freed before it",
                        "why": _standing(item, at),
                    }
                )
        for media_id, (reason, item) in group["left"].items():
            if media_id in wanted:
                found.append(
                    {
                        "media": titles[media_id],
                        "picked": False,
                        "says": f"Left alone: {KEPT[reason][0].lower()}{KEPT[reason][1:]}"
                        if reason != "never_purge"
                        else f"Left alone: {KEPT[reason]}",
                        "why": _standing(item, at),
                    }
                )
    # Those in line come first, in order; then the ones left alone.
    return found[:FOUND]
