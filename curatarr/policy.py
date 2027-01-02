"""Pure, deterministic lifecycle policy calculations."""

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from math import isfinite
from typing import Any

DEFAULTS: dict[str, Any] = {
    "acquisition_threshold": 1,
    "meaningful_threshold": 2,
    "tv_inactivity_days": 90,
    "movie_inactivity_days": 90,
    # How long a film someone has finished is left alone (can_make_room).
    "finished_movie_days": 30,
    "grace_days": 30,
    "minimum_mode": "first_n_episodes",
    "minimum_episodes": 3,
    # A show that keeps only its newest episodes (latest.py), or None.
    "keep_latest": None,
    "keep_one_season_ahead": True,
    "fill_minimum_footprint": True,
    "manage_specials": False,
    "review_mode": "require_review",
    "review_expiry": "manual_forever",
    "notice_days": 14,
    "inactivity_cleanup": False,
    "inactivity_review_mode": None,
    "quota_review_mode": None,
    "quota_enabled": False,
    "high_water_bytes": None,
    "low_water_bytes": None,
    "free_space_enabled": False,
    # Only to measure another disk than the one the library's folders are on.
    "disk_path": None,
    "low_free_percent": 15,
    "critical_free_percent": 8,
    # Absolute thresholds in bytes: where set, used instead of the percentage.
    "low_free_bytes": None,
    "critical_free_bytes": None,
    "low_pressure_review_mode": "automatic",
    "critical_pressure_review_mode": "automatic",
    "never_purge": False,
    "dry_run": True,
}

BOUNDS = {
    "acquisition_threshold": (1, 100),
    "meaningful_threshold": (1, 100),
    "tv_inactivity_days": (1, 3650),
    "movie_inactivity_days": (1, 3650),
    "finished_movie_days": (0, 3650),
    "grace_days": (0, 3650),
    "minimum_episodes": (1, 100),
    "keep_latest": (1, 500),
    "notice_days": (0, 365),
    "low_free_percent": (1, 99),
    "critical_free_percent": (1, 99),
}

ENUMS = {
    "minimum_mode": {"first_n_episodes", "season_1", "entire_series"},
    "review_mode": {"recommend", "require_review", "automatic"},
    "inactivity_review_mode": {"recommend", "require_review", "automatic"},
    "quota_review_mode": {"recommend", "require_review", "automatic"},
    "low_pressure_review_mode": {"recommend", "require_review", "automatic"},
    "critical_pressure_review_mode": {"recommend", "require_review", "automatic"},
    "review_expiry": {"manual_forever", "auto_delete_after_notice"},
    "purge_strategy": {
        "oldest_unwatched_first",
        "oldest_watched_nonfavorite_first",
        "big_shows_first",
        "weighted",
    },
}
BOOL_FIELDS = {
    "fill_minimum_footprint",
    "inactivity_cleanup",
    "keep_one_season_ahead",
    "manage_specials",
    "quota_enabled",
    "free_space_enabled",
    "never_purge",
    "dry_run",
}

SIZE_FIELDS = {
    "high_water_bytes",
    "low_water_bytes",
    "low_free_bytes",
    "critical_free_bytes",
}

WINDOWS_DRIVE_PATH = re.compile(r"^[A-Za-z]:[/\\]")


def validate_policy(values: dict[str, Any], *, complete: bool = True) -> dict[str, Any]:
    clean = {}
    for key, value in values.items():
        if key not in DEFAULTS and key != "purge_strategy":
            raise ValueError(f"Unknown policy field: {key}")
        if value is None:
            continue
        if key in BOUNDS:
            if type(value) is not int or not BOUNDS[key][0] <= value <= BOUNDS[key][1]:
                raise ValueError(f"Invalid {key}")
        elif key in ENUMS:
            if value not in ENUMS[key]:
                raise ValueError(f"Invalid {key}")
        elif key in BOOL_FIELDS:
            if type(value) is not bool:
                raise ValueError(f"Invalid {key}")
        elif key in SIZE_FIELDS and (type(value) is not int or value < 0):
            raise ValueError(f"Invalid {key}")
        elif key == "disk_path" and (
            not isinstance(value, str)
            or not (value.startswith(("/", "\\\\")) or WINDOWS_DRIVE_PATH.match(value))
        ):
            raise ValueError("Disk path must be an absolute arr-side path")
        clean[key] = value
    combined = DEFAULTS | clean
    if complete and combined["quota_enabled"]:
        high, low = combined["high_water_bytes"], combined["low_water_bytes"]
        if high is None or low is None or high <= low:
            raise ValueError("High-water bytes must exceed low-water bytes")
    if complete and combined["critical_free_percent"] >= combined["low_free_percent"]:
        raise ValueError("Critical free-space threshold must be below low threshold")
    low_bytes, critical_bytes = (
        combined["low_free_bytes"],
        combined["critical_free_bytes"],
    )
    if (
        complete
        and low_bytes is not None
        and critical_bytes is not None
        and critical_bytes >= low_bytes
    ):
        raise ValueError("Critical free-space threshold must be below low threshold")
    return clean


def effective_policy(
    media_type: str, global_values=None, library_values=None, title_values=None
):
    values = DEFAULTS | {
        "purge_strategy": (
            "oldest_unwatched_first"
            if media_type == "series"
            else "oldest_watched_nonfavorite_first"
        )
    }
    sources = dict.fromkeys(values, "default")
    for source, layer in (
        ("global", global_values or {}),
        ("library", library_values or {}),
        ("title", title_values or {}),
    ):
        for key, value in validate_policy(layer, complete=False).items():
            values[key] = value
            sources[key] = source
    validate_policy(values)
    return values, sources


def retained(part, policy: dict) -> bool:
    if part.season_number == 0 and not policy["manage_specials"]:
        return True
    if policy.get("keep_latest"):
        # Only latest.py takes these episodes, one by one as newer ones arrive:
        # to every other rule the whole show is kept.
        return True
    if policy["minimum_mode"] == "entire_series":
        return True
    if policy["minimum_mode"] == "season_1":
        return part.season_number == 1
    return (
        part.season_number == 1
        and part.episode_number is not None  # Jellyfin lists a few without one
        and part.episode_number <= policy["minimum_episodes"]
    )


def reclaimable_bytes(parts, policy: dict) -> int:
    return sum(
        part.size_bytes
        for part in parts
        if part.kind == "episode" and part.has_file and not retained(part, policy)
    )


def minimum_satisfied(parts, policy: dict) -> bool:
    if policy.get("keep_latest") or policy["minimum_mode"] == "entire_series":
        return True
    first_season = sorted(
        (part for part in parts if part.kind == "episode" and part.season_number == 1),
        key=lambda part: part.episode_number or 0,
    )
    if not first_season:
        return False
    if policy["minimum_mode"] == "season_1":
        return all(part.has_file for part in first_season)
    expected = first_season[: policy["minimum_episodes"]]
    return all(part.has_file for part in expected)


def acquisition_seasons(parts, current_season: int, policy: dict) -> list[int]:
    """The current season and the next known regular season, never N+2."""
    if current_season == 0 and not policy["manage_specials"]:
        return []
    regular = sorted(
        {
            p.season_number
            for p in parts
            if p.kind == "episode" and p.season_number and p.season_number > 0
        }
    )
    if current_season not in regular:
        return []
    result = [current_season]
    following = [season for season in regular if season > current_season]
    if following and policy["keep_one_season_ahead"]:
        result.append(following[0])
    return result


@dataclass(frozen=True)
class CandidateInput:
    media_id: str
    media_type: str
    added_at: datetime
    last_played_at: datetime | None
    size_bytes: int
    completed_episodes: int = 0
    favorite: bool = False
    never_purge: bool = False
    active_queue: bool = False
    snoozed_until: datetime | None = None
    mapped: bool = True
    # From the household's choices (curation.py): held for a request or a
    # season, rewatched (kept like a favourite), or added by an import list
    # and not played yet (shorter grace, first in line).
    held_until: datetime | None = None
    rewatched: bool = False
    from_list: bool = False
    list_grace_days: int | None = None
    # In someone's Jellyfin playlist (playlist_keep.py): never cleaned up
    # automatically. Removing it by hand doesn't go through eligible().
    in_playlist: bool = False
    # Days the rules (keep_rules.py) keep it longer than others, or less.
    keep_days: int = 0
    # Cleanup has already chosen it to make room, and it hasn't gone yet.
    marked: bool = False
    # A film: someone watched it to the end, not only started it.
    finished: bool = False
    year: int | None = None  # released


def _aware(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


def _left_alone(item: CandidateInput, policy: dict, now: datetime, healthy) -> str:
    """Why a title can't be cleaned up at all, as a word; "" if it can."""
    added = _aware(item.added_at)
    now = _aware(now)
    if item.never_purge:
        return "never_purge"
    if not healthy:
        return "unreachable"
    if not item.mapped:
        return "unmapped"
    if item.active_queue:
        return "downloading"
    if item.in_playlist:
        return "playlist"
    if item.snoozed_until and _aware(item.snoozed_until) > now:
        return "snoozed"
    if item.held_until and _aware(item.held_until) > now:
        return "held"
    grace = policy["grace_days"]
    if item.from_list and item.list_grace_days is not None:
        grace = min(grace, item.list_grace_days)
    if added + timedelta(days=grace) > now:
        return "new"
    if (
        item.media_type == "series"
        and item.last_played_at
        and _aware(item.last_played_at) + timedelta(days=policy["tv_inactivity_days"])
        > now
    ):
        return "watched"
    return "" if item.size_bytes > 0 else "nothing"


def eligible(
    item: CandidateInput, policy: dict, now: datetime, *, healthy=True
) -> bool:
    return not _left_alone(item, policy, now, healthy)


def why_kept(item: CandidateInput, policy: dict, now: datetime, *, healthy=True) -> str:
    """Why cleanup may not pick it to make room, as a word; "" if it may.

    A film somebody watched lately isn't picked, as a show isn't (eligible):
    one they finished for a shorter time than one they only started, since
    they may come back to that. Removals people ask for don't go through this:
    "leave after watched" is for films watched lately."""
    if reason := _left_alone(item, policy, now, healthy):
        return reason
    if item.media_type != "movie" or not item.last_played_at:
        return ""
    safe = "finished_movie_days" if item.finished else "movie_inactivity_days"
    if _aware(item.last_played_at) + timedelta(days=policy[safe]) > _aware(now):
        return "finished" if item.finished else "watched"
    return ""


def can_make_room(
    item: CandidateInput, policy: dict, now: datetime, *, healthy=True
) -> bool:
    """Whether cleanup may pick it to free space or to get a library under its
    size limit."""
    return not why_kept(item, policy, now, healthy=healthy)


def inactivity_due(item: CandidateInput, policy: dict, now: datetime) -> bool:
    days = (
        policy["tv_inactivity_days"]
        if item.media_type == "series"
        else policy["movie_inactivity_days"]
    ) + max(0, item.keep_days)  # "sooner" only changes the order
    reference = max(
        _aware(item.added_at), _aware(item.last_played_at) or _aware(item.added_at)
    )
    return reference + timedelta(days=days) <= _aware(now)


def _big_shows_first(item: CandidateInput, now, last, added) -> tuple:
    """Shows nobody has watched, which are only trimmed, then shows left for
    long; then films someone has finished, then the rest of the films.

    Shows go by size times how long they've sat there, so a few big ones are
    trimmed. Films are much of a size, so they go by whole months, and the
    oldest release first among those that have waited as long. Nothing goes
    first for being from a list. What a rule keeps past today waits behind the
    rest of its kind, and what's marked already stays ahead: the order shifts
    as days pass, which would mark more titles during the notice.
    """
    watched = item.last_played_at is not None
    idle = (_aware(now) - (last if watched else added)) / timedelta(days=1)
    if item.media_type == "series":
        kind, order = int(watched), (-idle * item.size_bytes,)
    else:
        kind = 2 if watched and item.finished else 3
        order = (-int(idle // 30), item.year or 9999, -item.size_bytes)
    if idle <= 0:
        order = (-idle,)
    return (
        kind,
        int(idle <= 0),
        int(not item.marked or item.keep_days > 0),
        *order,
    )


def rank(items: list[CandidateInput], strategy: str, now: datetime, meaningful=2):
    epoch = datetime(1970, 1, 1, tzinfo=UTC)

    def key(item):
        watched = item.last_played_at is not None
        shift = timedelta(days=item.keep_days)
        last = (_aware(item.last_played_at) or epoch) + shift
        added = _aware(item.added_at) + shift
        favorite = int(item.favorite or item.rewatched)
        # Unplayed list arrivals go first, unless a rule keeps them longer.
        listed = int(not item.from_list or item.keep_days > 0)
        if strategy == "oldest_unwatched_first":
            return (
                favorite,
                listed,
                int(item.completed_episodes >= meaningful),
                int(watched),
                last if watched else added,
                added,
                item.media_id,
            )
        if strategy == "oldest_watched_nonfavorite_first":
            return (
                favorite,
                listed,
                int(not watched),
                last if watched else added,
                added,
                item.media_id,
            )
        if strategy == "big_shows_first":
            return (favorite, *_big_shows_first(item, now, last, added), item.media_id)
        if strategy == "weighted":
            score, _ = weighted_score(item, now, meaningful)
            return (-score, item.media_id)
        raise ValueError(f"Unknown purge strategy: {strategy}")

    return sorted(items, key=key)


def weighted_score(item: CandidateInput, now: datetime, meaningful=2):
    age = max(0, (_aware(now) - _aware(item.added_at)).days)
    last_age = (
        max(0, (_aware(now) - _aware(item.last_played_at)).days)
        if item.last_played_at
        else 0
    )
    detail = {
        "last_play_days": last_age * 1.0,
        "acquired_days": age * 0.2,
        "size_gib": item.size_bytes / (1024**3) * 0.5,
        "below_meaningful_bonus": 20 if item.completed_episodes < meaningful else 0,
        "unwatched_bonus": 30 if item.last_played_at is None else 0,
        "favorite_penalty": -200 if item.favorite else 0,
        "rewatched_penalty": -150 if item.rewatched and not item.favorite else 0,
        "list_bonus": 40 if item.from_list and item.keep_days <= 0 else 0,
        "rules": -item.keep_days * 1.0,
    }
    return sum(detail.values()), detail


def select_to_low_water(items: list[CandidateInput], current: int, high: int, low: int):
    if high <= low:
        raise ValueError("High-water bytes must exceed low-water bytes")
    if current <= high:
        return [], 0
    required = current - low
    selected, reclaimed = [], 0
    for item in items:
        selected.append(item)
        reclaimed += item.size_bytes
        if reclaimed >= required:
            break
    return selected, max(0, required - reclaimed)


INTEGER_FIELDS = set(BOUNDS)
# Binary units, as Sonarr, Radarr, Jellyfin, and df label them (1 TB = 1024 GB).
SIZE_UNITS = {"MB": 1024**2, "GB": 1024**3, "TB": 1024**4}


def best_size_unit(value):
    """The largest unit in which a byte count is at least 1, defaulting to TB."""
    if not value:
        return "TB"
    for unit in ("TB", "GB", "MB"):
        if value >= SIZE_UNITS[unit]:
            return unit
    return "MB"


def merge_policy_form(existing: dict, form, keys) -> dict:
    """Apply submitted form strings for ``keys`` to one stored policy layer.

    Blank or ``inherit`` removes the explicit value. Keys outside ``keys`` keep
    their stored values, so a page showing some fields cannot erase others.
    """
    merged = dict(existing or {})
    for key in keys:
        raw = (form.get(key) or "").strip()
        merged.pop(key, None)
        if raw in {"", "inherit"}:
            continue
        if key in BOOL_FIELDS:
            if raw not in {"true", "false"}:
                raise ValueError(f"Invalid {key}")
            merged[key] = raw == "true"
        elif key in SIZE_FIELDS:
            unit = (form.get(f"{key}_unit") or "TB").strip().upper()
            try:
                amount = float(raw)
            except ValueError as exc:
                raise ValueError(f"Invalid {key}") from exc
            if unit not in SIZE_UNITS or not isfinite(amount) or amount < 0:
                raise ValueError(f"Invalid {key}")
            merged[key] = round(amount * SIZE_UNITS[unit])
        elif key in INTEGER_FIELDS:
            try:
                merged[key] = int(raw)
            except ValueError as exc:
                raise ValueError(f"Invalid {key}") from exc
        else:
            merged[key] = raw
    return validate_policy(merged, complete=False)


def free_targets(policy, total) -> tuple[float, float]:
    """The free space, in bytes, below which a disk is low and critical: a
    size where one is set, else the percentage of the disk."""
    low, critical = policy.get("low_free_bytes"), policy.get("critical_free_bytes")
    return (
        low if low is not None else total * policy["low_free_percent"] / 100,
        critical
        if critical is not None
        else total * policy["critical_free_percent"] / 100,
    )


def free_target_label(policy) -> str:
    """The low threshold in words: "200 GB free" or "15% free"."""
    low = policy.get("low_free_bytes")
    if low is None:
        return f"{policy['low_free_percent']}% free"
    unit = best_size_unit(low)
    amount = low / SIZE_UNITS[unit]
    return (
        f"{amount:g} {unit} free"
        if amount == round(amount, 1)
        else (f"{amount:.1f} {unit} free")
    )
