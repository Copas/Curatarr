"""What everyone has watched and made a favorite, kept for good (History →
Watched).

Jellyfin forgets who watched a title some months after it's deleted, and
starts again when it comes back. This only ever adds: a title being deleted,
marked unwatched or removed from Jellyfin takes nothing away. Each record
names the film or episode by its own numbers (TMDB, TVDB), so one that comes
back carries on where it was.

Kept up as people watch (``played``) and at each sync (``sync``), which also
catches what was marked watched by hand. The one thing that removes records is
choosing to ignore hidden accounts, which forgets everything about them.
"""

import csv
import io

from . import db
from .models import (
    EpisodeUserState,
    FavoriteRecord,
    LifecycleEvent,
    MediaIdentity,
    MediaPart,
    UserMediaState,
    WatchRecord,
    utcnow,
)

STARTED_KEY = "watch_history_started"  # what was known before is copied once
COLUMNS = (
    "person",
    "type",
    "title",
    "year",
    "season",
    "episode",
    "finished",
    "times",
    "first watched",
    "last watched",
    "in library",
    "tmdb",
    "tvdb",
    "imdb",
)
FAVORITE_COLUMNS = (
    "person",
    "type",
    "title",
    "year",
    "season",
    "episode",
    "favorite since",
    "taken back",
    "in library",
    "tmdb",
    "tvdb",
    "imdb",
)


def title_key(media) -> str:
    kinds = (
        (("tvdb", media.tvdb_id), ("tmdb", media.tmdb_id), ("imdb", media.imdb_id))
        if media.media_type == "series"
        else (("tmdb", media.tmdb_id), ("imdb", media.imdb_id), ("tvdb", media.tvdb_id))
    )
    name, number = next(((n, v) for n, v in kinds if v), ("id", media.id))
    return f"{media.media_type}:{name}:{number}"


class _Records:
    """Everyone's records, read once and added to."""

    def __init__(self, user_id=None, media=None):
        rows = db.session.query(WatchRecord)
        if user_id is not None:
            rows = rows.filter(WatchRecord.jellyfin_user_id == user_id)
        if media is not None:
            rows = rows.filter(
                (WatchRecord.title_key == title_key(media))
                | (WatchRecord.media_identity_id == media.id)
            )
        self.by_key, self.by_media = {}, {}
        for row in rows:
            self._add(row)

    def _add(self, row):
        self.by_key[(row.jellyfin_user_id, row.item_key)] = row
        place = (row.media_identity_id, row.season_number, row.episode_number)
        self.by_media[(row.jellyfin_user_id, *place)] = row

    def note(
        self, media, user_id, season, episode, *, at=None, finished=False, count=None
    ):
        """Someone watched this. ``count``: how often, as Jellyfin has it."""
        from .services import _as_datetime

        series = media.media_type == "series"
        if series and (season is None or episode is None):
            return  # which episode isn't known
        if not series:
            season = episode = None
        key = title_key(media)
        item = f"{key}:{season}:{episode}" if series else key
        row = self.by_key.get((user_id, item)) or self.by_media.get(
            (user_id, media.id, season, episode)  # its numbers were corrected
        )
        if row is None:
            row = WatchRecord(
                jellyfin_user_id=user_id,
                media_type=media.media_type,
                season_number=season,
                episode_number=episode,
                times=0,
                finished=False,
            )
            db.session.add(row)
        # Only what differs is written: this runs over everything, hourly.
        now = {
            "title_key": key,
            "item_key": item,
            "media_identity_id": media.id,
            "title": media.title,
            "year": media.year or row.year,
            "tmdb_id": media.tmdb_id or row.tmdb_id,
            "tvdb_id": media.tvdb_id or row.tvdb_id,
            "imdb_id": media.imdb_id or row.imdb_id,
            "finished": bool(row.finished or finished),
        }
        times = row.times or 0
        if count is not None:
            before = row.jellyfin_count
            if before is None:
                times = max(times, count)
            else:
                # Lower than before: it started again, so these are new.
                times += count - before if count >= before else count
            now["jellyfin_count"] = count
        now["times"] = max(times, 1)
        at = _as_datetime(at)
        if at is not None:
            first, last = (
                _as_datetime(row.first_watched_at),
                _as_datetime(row.last_watched_at),
            )
            if first is None or at < first:
                now["first_watched_at"] = at
            if last is None or at > last:
                now["last_watched_at"] = at
        for name, value in now.items():
            if getattr(row, name) != value:
                setattr(row, name, value)
        self._add(row)


def played(media, user_id, data, when) -> None:
    """A play Jellyfin has just told Curatarr of."""
    _Records(user_id, media).note(
        media,
        user_id,
        data.get("season_number"),
        data.get("episode_number"),
        at=when,
        finished=bool(data.get("played")),
    )


def sync(seen) -> None:
    """What Jellyfin has now: [(media id, user id, season, episode, played,
    last played, count)]."""
    if not seen:
        return
    titles = {m.id: m for m in db.session.query(MediaIdentity)}
    records = _Records()
    for media_id, user_id, season, episode, finished, at, count in seen:
        if media_id in titles:
            records.note(
                titles[media_id],
                user_id,
                season,
                episode,
                at=at,
                finished=finished,
                count=count,
            )
    db.session.commit()


def start() -> None:
    """Once: copy what Curatarr already knew, deleted titles included."""
    from .services import ignored_user_ids, set_setting, setting

    if setting(STARTED_KEY):
        return
    titles = {m.id: m for m in db.session.query(MediaIdentity)}
    records, ignored = _Records(), ignored_user_ids()
    done = set()
    for event in db.session.query(LifecycleEvent).filter(
        LifecycleEvent.event_type == "item_played",
        LifecycleEvent.media_identity_id.isnot(None),
    ):
        if (event.normalized_json or {}).get("played"):
            done.add((event.media_identity_id, event.jellyfin_user_id))
    for state in db.session.query(UserMediaState):
        media = titles.get(state.media_identity_id)
        if (
            media is None
            or media.media_type != "movie"
            or state.jellyfin_user_id in ignored
            or not (state.last_played_at or state.play_count)
        ):
            continue
        records.note(
            media,
            state.jellyfin_user_id,
            None,
            None,
            at=state.last_played_at,
            finished=(media.id, state.jellyfin_user_id) in done,
            count=state.play_count or None,
        )
    rows = db.session.query(EpisodeUserState, MediaPart).join(
        MediaPart, EpisodeUserState.media_part_id == MediaPart.id
    )
    for state, part in rows:
        media = titles.get(part.media_identity_id)
        if (
            media is None
            or part.kind != "episode"
            or state.jellyfin_user_id in ignored
            or not (state.played or state.last_played_at)
        ):
            continue
        records.note(
            media,
            state.jellyfin_user_id,
            part.season_number,
            part.episode_number,
            at=state.last_played_at,
            finished=state.played,
        )
    set_setting(STARTED_KEY, True)
    db.session.commit()


def favorites(media=None, episodes=()) -> None:
    """Keep what's a favorite now: everything (each sync, with the episodes
    Jellyfin listed: [(media id, season, episode)]), or one film or show.

    Someone taking a favorite back ends it. A title leaving doesn't, nor does
    its coming back without the history Jellyfin had for it.
    """
    from .services import ignored_user_ids

    of_titles = db.session.query(UserMediaState, MediaIdentity).join(
        MediaIdentity, UserMediaState.media_identity_id == MediaIdentity.id
    )
    of_episodes = (
        db.session.query(EpisodeUserState, MediaIdentity, MediaPart)
        .join(MediaPart, EpisodeUserState.media_part_id == MediaPart.id)
        .join(MediaIdentity, MediaPart.media_identity_id == MediaIdentity.id)
        .filter(MediaPart.kind == "episode", MediaPart.episode_number.isnot(None))
    )
    kept = db.session.query(FavoriteRecord)
    if media is not None:
        of_titles = of_titles.filter(MediaIdentity.id == media.id)
        kept = kept.filter(FavoriteRecord.title_key == title_key(media))
    records = {(r.jellyfin_user_id, r.item_key): r for r in kept}
    skip = ignored_user_ids() | {"unknown"}
    states = [(state, title, None) for state, title in of_titles]
    if media is None:
        states += [tuple(row) for row in of_episodes]
    # One that's here has the last word over the same title's earlier stay.
    states.sort(key=lambda row: row[1].missing_since is None)
    for state, title, part in states:
        user_id = state.jellyfin_user_id
        if user_id in skip:
            continue
        gone = title.missing_since is not None or (
            part is not None
            and (title.id, part.season_number, part.episode_number) not in episodes
        )
        key = item = title_key(title)
        if part is not None:
            item = f"{key}:{part.season_number}:{part.episode_number}"
        row = records.get((user_id, item))
        if state.favorite and row is None:
            row = records[(user_id, item)] = FavoriteRecord(
                jellyfin_user_id=user_id,
                title_key=key,
                item_key=item,
                media_identity_id=title.id,
                media_type=title.media_type,
                title=title.title,
                year=title.year,
                tmdb_id=title.tmdb_id,
                tvdb_id=title.tvdb_id,
                imdb_id=title.imdb_id,
                season_number=part.season_number if part else None,
                episode_number=part.episode_number if part else None,
                since=state.favorite_since,
                title_gone=gone,
            )
            db.session.add(row)
        elif row is None:
            continue
        elif gone:
            if not row.title_gone and row.media_identity_id == title.id:
                row.title_gone = True
        elif state.favorite:
            if row.ended_at is not None:
                row.ended_at, row.since = None, state.favorite_since
            if row.title_gone:
                row.title_gone = False
            if row.media_identity_id != title.id:
                row.media_identity_id = title.id
        elif row.ended_at is None and not row.title_gone:
            row.ended_at = utcnow()
    db.session.flush()


def _here(media_ids) -> set[str]:
    """Titles with something on disk now."""
    return {
        media_id
        for (media_id,) in db.session.query(MediaPart.media_identity_id)
        .join(MediaIdentity, MediaPart.media_identity_id == MediaIdentity.id)
        .filter(MediaPart.has_file.is_(True), MediaIdentity.missing_since.is_(None))
        .distinct()
        if media_id in media_ids
    }


def _rows(model, person="", kind="", text=""):
    from .services import account_names

    names = account_names()
    rows = db.session.query(model).filter(
        model.jellyfin_user_id.in_([person] if person in names else list(names))
    )
    if kind in ("movie", "series"):
        rows = rows.filter(model.media_type == kind)
    if text:
        rows = rows.filter(model.title.icontains(text, autoescape=True))
    return names, rows


def titles(*, person="", kind="", text="", show="", where="") -> list[dict]:
    """What's been watched, a row for each film or show, latest first.

    ``show``: "finished", or "favorites" (watched or not); ``where``: "here"
    or "gone".
    """
    from .services import _as_datetime

    names, watched = _rows(WatchRecord, person, kind, text)
    _names, liked = _rows(FavoriteRecord, person, kind, text)
    liked = liked.filter(FavoriteRecord.ended_at.is_(None))
    if show == "finished":
        watched = watched.filter(WatchRecord.finished.is_(True))
    found = {}

    def person_in(row):
        title = found.setdefault(
            row.title_key,
            {
                "title": row.title,
                "year": row.year,
                "kind": row.media_type,
                "media_id": row.media_identity_id,
                "last": None,
                "since": None,
                "people": {},
            },
        )
        return title, title["people"].setdefault(
            row.jellyfin_user_id,
            {
                "name": names[row.jellyfin_user_id],
                "watched": False,
                "episodes": 0,
                "times": 0,
                "finished": False,
                "favorite": False,
                "favorite_episodes": 0,
                "last": None,
                "since": None,
            },
        )

    def latest(name, at, *parts):
        at = _as_datetime(at)
        for part in parts:
            if at and (part[name] is None or at > part[name]):
                part[name] = at

    liked = liked.all()
    wanted = {(r.title_key, r.jellyfin_user_id) for r in liked}
    for row in watched:
        if show == "favorites" and (row.title_key, row.jellyfin_user_id) not in wanted:
            continue
        title, who = person_in(row)
        who["watched"] = True
        who["episodes"] += row.finished
        who["times"] += row.times
        who["finished"] = who["finished"] or row.finished
        latest("last", row.last_watched_at, title, who)
    for row in liked:
        if (
            show != "favorites"
            and row.jellyfin_user_id
            not in found.get(row.title_key, {"people": ()})["people"]
        ):
            continue  # not watched: only among the favorites
        title, who = person_in(row)
        if row.episode_number is None:
            who["favorite"] = True
        else:
            who["favorite_episodes"] += 1
        latest("since", row.since, title, who)
    here = _here({t["media_id"] for t in found.values()})
    by = _latest("since" if show == "favorites" else "last")
    listed = []
    for title in found.values():
        title["here"] = title["media_id"] in here
        if where in ("here", "gone") and title["here"] != (where == "here"):
            continue
        title["people"] = sorted(title["people"].values(), key=by, reverse=True)
        listed.append(title)
    listed.sort(key=lambda t: t["title"].lower())
    return sorted(listed, key=by, reverse=True)


def totals(person="") -> dict:
    """How much they've watched to the end, and how many favorites."""
    _names, watched = _rows(WatchRecord, person)
    _names, liked = _rows(FavoriteRecord, person)
    done = {
        (r.media_type, r.item_key)
        for r in watched.filter(WatchRecord.finished.is_(True))
    }
    films = sum(kind == "movie" for kind, _item in done)
    return {
        "films": films,
        "episodes": len(done) - films,
        "favorites": len(
            {r.item_key for r in liked.filter(FavoriteRecord.ended_at.is_(None))}
        ),
    }


def _latest(name):
    """Sort by a date, those without one last."""
    return lambda row: row[name].timestamp() if row[name] else float("-inf")


def _cell(value):
    """A title starting like a formula stays words in a spreadsheet."""
    if value is None:
        return ""
    text = str(value)
    return f"'{text}" if text[:1] in "=+-@\t\r" and text[:1] else text


def as_csv() -> str:
    """Every record, one line a film or episode for each person."""
    names, rows = _rows(WatchRecord)
    rows = rows.order_by(
        WatchRecord.title, WatchRecord.season_number, WatchRecord.episode_number
    ).all()
    here = _here({r.media_identity_id for r in rows})
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(COLUMNS)
    for r in rows:
        writer.writerow(
            _cell(v)
            for v in (
                names[r.jellyfin_user_id],
                "film" if r.media_type == "movie" else "episode",
                r.title,
                r.year,
                r.season_number,
                r.episode_number,
                "yes" if r.finished else "no",
                r.times,
                r.first_watched_at and r.first_watched_at.isoformat(" ", "seconds"),
                r.last_watched_at and r.last_watched_at.isoformat(" ", "seconds"),
                "yes" if r.media_identity_id in here else "no",
                r.tmdb_id,
                r.tvdb_id,
                r.imdb_id,
            )
        )
    return out.getvalue()


def favorites_csv() -> str:
    """Every favorite, those taken back included."""
    names, rows = _rows(FavoriteRecord)
    rows = rows.order_by(
        FavoriteRecord.title,
        FavoriteRecord.season_number,
        FavoriteRecord.episode_number,
    ).all()
    here = _here({r.media_identity_id for r in rows})
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(FAVORITE_COLUMNS)
    for r in rows:
        kind = "film" if r.media_type == "movie" else "show"
        writer.writerow(
            _cell(v)
            for v in (
                names[r.jellyfin_user_id],
                kind if r.episode_number is None else "episode",
                r.title,
                r.year,
                r.season_number,
                r.episode_number,
                r.since and r.since.isoformat(" ", "seconds"),
                r.ended_at and r.ended_at.isoformat(" ", "seconds"),
                "yes" if r.media_identity_id in here else "no",
                r.tmdb_id,
                r.tvdb_id,
                r.imdb_id,
            )
        )
    return out.getvalue()
