"""Shows that keep only their newest episodes: the news, a nightly talk show.

Set for one show on its page (the title policy ``keep_latest``, a number of
episodes). Every other rule then treats the whole show as kept
(policy.retained), so this module alone decides what's fetched and what goes:

- Sonarr monitors every episode still to come, and those among the newest
  few that never arrived are searched for once. Older ones Sonarr was still
  looking for are unmonitored.
- Once more than that many are on disk, the oldest go through Sonarr, watched
  or not, by the usual checked deletion. Nothing goes before a newer one has
  arrived, so a failed download never leaves fewer.

Favourite episodes stay, on top of the number, and so does one someone is
playing or stopped partway through in the last month. Specials, and episodes
without an air date, are never touched.
"""

import logging
from datetime import timedelta

from . import db
from .integrations import IntegrationError
from .models import MediaIdentity, PurgeCandidate, TitleOverride, utcnow

REASON = "latest_only"  # PurgeCandidate.reason_code
JUST_AIRED = timedelta(days=1)  # Sonarr gets it by itself: no search yet
PART_WAY = timedelta(days=30)  # stopped partway longer ago than this: given up
RETRY = timedelta(days=1)  # before trying again what was refused


def _aware(value):
    from .services import _as_datetime

    return _as_datetime(value)


def _dated(media):
    """The show's episodes with an air date, specials aside, oldest first."""
    rows = [
        p
        for p in media.parts
        if p.kind == "episode" and p.season_number and p.air_date is not None
    ]
    return sorted(
        rows, key=lambda p: (_aware(p.air_date), p.season_number, p.episode_number or 0)
    )


def excess(media, keep) -> list:
    """The episodes on disk beyond the newest ``keep``, oldest first. A file
    that also holds an episode staying (a double episode) stays."""
    on_disk = [p for p in _dated(media) if p.has_file]
    older = {p.id for p in on_disk[:-keep]}
    staying = {
        p.arr_file_id
        for p in media.parts
        if p.kind == "episode" and p.has_file and p.id not in older
    }
    return [p for p in on_disk if p.id in older and p.arr_file_id not in staying]


def _held(jellyfin, media, parts) -> set[str]:
    """Which of these episodes someone has as a favourite, is playing, or
    stopped partway through lately (MediaPart ids), asked of Jellyfin now."""
    by_id = {p.jellyfin_id: p.id for p in parts if p.jellyfin_id}
    by_number = {(p.season_number, p.episode_number): p.id for p in parts}

    def ours(item):
        return by_id.get(str(item.get("Id"))) or by_number.get(
            (item.get("ParentIndexNumber"), item.get("IndexNumber"))
        )

    held = set()
    for session in jellyfin.sessions() or []:
        item = session.get("NowPlayingItem") or {}
        if str(item.get("SeriesId")) == str(media.jellyfin_id):
            held.add(ours(item))
    since = utcnow() - PART_WAY
    for user in jellyfin.users() or []:
        start = 0
        while True:
            page = jellyfin.user_items(str(user["Id"]), media.jellyfin_id, start, 100)
            rows = page.get("Items") or []
            for item in rows:
                data = item.get("UserData") or {}
                last = _aware(data.get("LastPlayedDate"))
                part_way = (data.get("PlaybackPositionTicks") or 0) > 0 and (
                    last is None or last >= since
                )
                if item.get("Type") == "Episode" and (
                    data.get("IsFavorite") or part_way
                ):
                    held.add(ours(item))
            start += len(rows)
            if not rows or start >= (page.get("TotalRecordCount") or 0):
                break
    held.discard(None)
    # A double episode's file stays whole when either half is held.
    files = {p.arr_file_id for p in parts if p.id in held}
    return {p.id for p in parts if p.id in held or p.arr_file_id in files}


def plan_downloads(media, policy, request, now) -> None:
    """Ask Sonarr for the show's newest episodes and those to come, and stop
    it looking for older ones. ``request`` is services' per-run requester."""
    from .services import client

    keep = policy["keep_latest"]
    db.session.commit()  # Sonarr is asked next: no lock held meanwhile
    sonarr = client("sonarr")
    monitored = {
        row.get("id"): bool(row.get("monitored"))
        for row in sonarr.episodes(media.sonarr_id)
    }
    dated = [p for p in _dated(media) if p.sonarr_episode_id in monitored]
    aired = [p for p in dated if _aware(p.air_date) <= now]
    newest, older = aired[-keep:], aired[:-keep]
    # One that was here before and went (someone deleted it) isn't fetched again.
    never_came = {
        p.id
        for p in newest
        if not p.has_file
        and p.acquired_at is None
        and _aware(p.air_date) <= now - JUST_AIRED
    }
    after = max(((p.season_number, p.episode_number or 0) for p in aired), default=None)
    coming = {
        p.id
        for p in media.parts
        if p.kind == "episode"
        and p.season_number
        and not p.has_file
        and monitored.get(p.sonarr_episode_id) is False
        and (
            _aware(p.air_date) > now - JUST_AIRED
            if p.air_date
            else after is None or (p.season_number, p.episode_number or 0) > after
        )
    }
    wanted = f"{media.title} keeps its latest {keep} episode{'' if keep == 1 else 's'}"
    for ids, attempt in (
        (never_came, None),  # searched for once
        (coming, now.date().isoformat()),
    ):
        for season in sorted({p.season_number for p in media.parts if p.id in ids}):
            request(
                media,
                season,
                wanted,
                episode_filter=lambda part, ids=ids: part.id in ids,
                attempt=attempt,
            )
    unwanted = [
        p.sonarr_episode_id
        for p in older
        if not p.has_file and monitored[p.sonarr_episode_id]
    ]
    if unwanted and not policy["dry_run"]:
        db.session.commit()
        sonarr.set_episodes_monitored(unwanted, False)


def _refused_lately(media, targets, dry_run) -> bool:
    """Whether the same episodes were just refused (a check failed: tried
    again a day later) or, in dry run, already recorded."""
    last = (
        db.session.query(PurgeCandidate)
        .filter_by(media_identity_id=media.id, reason_code=REASON)
        .order_by(PurgeCandidate.created_at.desc())
        .first()
    )
    if last is None or set(last.target_part_ids or []) != targets:
        return False
    if last.state == "COMPLETED":
        return dry_run
    return last.state == "BLOCKED" and _aware(last.created_at) > utcnow() - RETRY


def trim(media, policy) -> str | None:
    """Delete the show's episodes beyond its newest few. Returns what came of
    it, or None when there's nothing to do (or it isn't the moment)."""
    from .lifecycle import _queue_records, execute_approved
    from .services import _active_candidate, audit, client, episode_label

    keep = policy["keep_latest"]
    if policy["never_purge"] or not media.jellyfin_id or _active_candidate(media.id):
        return None
    parts = excess(media, keep)
    if not parts:
        return None
    db.session.commit()  # Sonarr and Jellyfin are asked next
    queue = _queue_records(client("sonarr").queue())
    if any(row.get("seriesId") == media.sonarr_id for row in queue):
        return None  # an episode is arriving: the next check, once it's in
    held = _held(client("jellyfin"), media, parts)
    parts = [p for p in parts if p.id not in held]
    targets = {p.id for p in parts}
    if not parts or _refused_lately(media, targets, policy["dry_run"]):
        return None
    names = ", ".join(
        episode_label(p.season_number, p.episode_number) for p in parts[:6]
    ) + (f" and {len(parts) - 6} more" if len(parts) > 6 else "")
    now = utcnow()
    candidate = PurgeCandidate(
        media_identity_id=media.id,
        state="APPROVED",
        reason_code=REASON,
        reason_text=(
            f"{media.title} keeps only its latest {keep} "
            f"episode{'' if keep == 1 else 's'}: {names} "
            f"{'is' if len(parts) == 1 else 'are'} older."
        ),
        reclaimable_bytes=sum(p.size_bytes for p in parts),
        target_part_ids=[p.id for p in parts],
        last_activity_snapshot=now,
        approved_at=now,
    )
    db.session.add(candidate)
    db.session.flush()
    audit(
        "candidate_created",
        media.id,
        candidate.reason_text,
        f"candidate:{candidate.id}",
        candidate_id=candidate.id,
        payload={"reclaimable_bytes": candidate.reclaimable_bytes},
    )
    db.session.commit()
    return execute_approved(candidate.id)


def still_due(candidate, media, policy) -> bool:
    """Checked again right before deleting: the setting is still on, and
    these episodes are still beyond it."""
    keep = policy["keep_latest"]
    return bool(keep) and set(candidate.target_part_ids or []) <= {
        p.id for p in excess(media, keep)
    }


def sweep() -> int:
    """The hourly check, after Sonarr and Jellyfin have been read. Returns how
    many shows had episodes deleted."""
    from .services import resolved_policy

    trimmed = 0
    shows = (
        db.session.query(MediaIdentity)
        .join(TitleOverride, TitleOverride.media_identity_id == MediaIdentity.id)
        .filter(
            MediaIdentity.media_type == "series",
            MediaIdentity.sonarr_id.isnot(None),
            MediaIdentity.missing_since.is_(None),
        )
        .all()
    )
    for media in shows:
        policy, _ = resolved_policy(media)
        if not policy["keep_latest"]:
            continue
        try:
            trimmed += trim(media, policy) == "succeeded"
        except IntegrationError as exc:  # the next check tries again
            db.session.rollback()
            logging.getLogger(__name__).info(
                "Couldn't check %s's older episodes: %s", media.title, exc
            )
    return trimmed


def save(media, count) -> None:
    """Turn it on for a show (``count`` episodes), or off (None)."""
    from .policy import validate_policy
    from .services import audit, resolved_policy

    if media.media_type != "series" or (count is not None and media.sonarr_id is None):
        raise ValueError(f"{media.title} isn't a show matched to Sonarr.")
    if count is not None and resolved_policy(media)[0]["never_purge"]:
        raise ValueError(
            f"Never Purge is on for {media.title}, so no episode could go. "
            "Turn that off first."
        )
    override = media.override or TitleOverride(media_identity_id=media.id)
    values = dict(override.override_json or {})
    values.pop("keep_latest", None)
    if count is not None:
        values["keep_latest"] = count
    override.override_json = validate_policy(values, complete=False)
    db.session.add(override)
    audit(
        "keep_latest_changed",
        media.id,
        f"{media.title} keeps only its latest {count} "
        f"episode{'' if count == 1 else 's'} from now on."
        if count
        else f"{media.title} no longer keeps only its latest episodes.",
        f"keep-latest:{media.id}:{utcnow().isoformat()}",
    )
    db.session.commit()
