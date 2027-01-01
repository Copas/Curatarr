"""A title's custom pictures as one set (its page → Pictures).

Each picture is a CustomPoster for one person (or everyone), but people think
of them together: the poster, wide tile, background, logo and banner made for
a title, and who sees them. Here a set is given to someone, or taken from
them, whole; the lot can be taken off, and put back as it was.
"""

from datetime import timedelta
from pathlib import Path

from . import db
from .custom_posters import (
    KINDS,
    _for_account,
    account_name,
    active,
    apply,
    for_title,
)
from .custom_posters import restore as restore_one
from .integrations import IntegrationError
from .models import CustomPoster, utcnow, uuid

EVERYONE = "everyone"  # as a form says it: a record has no account then
# Pictures taken off within this long of each other went together.
TOGETHER = timedelta(minutes=5)


def _key(poster):
    """The same for copies of one picture (each person has their own file)."""
    try:
        size = Path(poster.image_path).stat().st_size
    except OSError:
        size = None
    return poster.image_type, poster.source, size


def _grouped(posters) -> list[dict]:
    """[{"pictures": {kind: poster}, "people": {user id: kinds they lack}}].
    Someone with only some of a set's pictures belongs to it too."""
    theirs = {}
    for poster in posters:
        theirs.setdefault(poster.jellyfin_user_id, {})[poster.image_type] = poster
    found = []
    for user_id, pictures in sorted(
        theirs.items(), key=lambda row: (-len(row[1]), row[0] is not None, row[0] or "")
    ):
        keys = {_key(p) for p in pictures.values()}
        for group in found:
            if keys <= group["keys"]:
                group["people"][user_id] = [
                    k for k in group["pictures"] if k not in pictures
                ]
                break
        else:
            kinds = sorted(pictures, key=lambda k: (k not in KINDS, k))
            kinds.sort(key=lambda k: KINDS.index(k) if k in KINDS else len(KINDS))
            found.append(
                {
                    "keys": keys,
                    "pictures": {k: pictures[k] for k in kinds},
                    "people": {user_id: []},
                }
            )
    return found


def _last_off(media) -> list[CustomPoster]:
    """What the title had last, now that it has nothing of its own."""
    from .services import _as_datetime

    rows = (
        db.session.query(CustomPoster)
        .filter_by(media_identity_id=media.id, active=False)
        .filter(CustomPoster.restored_at.isnot(None))
        .order_by(CustomPoster.restored_at.desc(), CustomPoster.created_at.desc())
        .all()
    )
    found = {}
    for row in rows:
        if _as_datetime(rows[0].restored_at) - _as_datetime(row.restored_at) > TOGETHER:
            break
        if Path(row.image_path).exists():
            found.setdefault((row.jellyfin_user_id, row.image_type), row)
    return list(found.values())


def view(media) -> dict:
    """What the page shows: each set, and everyone who could see it."""
    from .services import account_names

    on = for_title(media.id, None)
    groups = _grouped(on or _last_off(media))
    names = account_names()
    for poster in on:  # an account Curatarr's pages leave out
        if poster.jellyfin_user_id:
            names.setdefault(
                poster.jellyfin_user_id, account_name(poster.jellyfin_user_id)
            )
    everybody = sorted(names.items(), key=lambda a: a[1].lower())
    for group in groups:
        has = group["people"] if on else {}
        group["who"] = [
            {
                "id": user_id or EVERYONE,
                "name": name,
                "on": user_id in has,
                "lacks": has.get(user_id) or [],
            }
            for user_id, name in [*everybody, (None, "Everyone else")]
        ]
    return {
        "sets": groups,
        "off": bool(groups) and not on,
        "main": next(
            (p for p in on if p.image_type == "Primary" and p.jellyfin_user_id is None),
            None,
        ),
        "own_posters": any(
            p.image_type == "Primary" and p.jellyfin_user_id for p in on
        ),
        "accounts": everybody,
    }


def _each(posters, do) -> list[str]:
    """Do something to each picture; returns what couldn't be done."""
    failed = []
    for poster in posters:
        try:
            do(poster)
        except (ValueError, OSError, IntegrationError) as exc:
            db.session.rollback()
            failed.append(str(exc))
    return failed


def take_off(posters) -> list[str]:
    """Take these off, as one step (``put_back`` finds them together)."""
    at = utcnow()

    def off(poster):
        restore_one(poster)
        poster.restored_at = at
        db.session.commit()

    return _each(posters, off)


def give(media, posters, user_id=None) -> list[str]:
    """Give someone (None: everyone else) this set in place of what they see."""
    from .services import audit

    wanted = {p.image_type: p for p in posters}
    mine = {
        p.image_type: p
        for p in for_title(media.id, None)
        if p.jellyfin_user_id == user_id
    }
    failed = take_off([p for kind, p in mine.items() if kind not in wanted])

    def put(poster):
        kind, key = poster.image_type, _key(poster)
        now = mine.get(kind)
        if now is not None and _key(now) == key:
            return
        if user_id is None:
            picture, source = Path(poster.image_path).read_bytes(), poster.source
            record = apply(media, picture, source, kind=kind) or active(
                media.id, kind=kind
            )
            # The very same file as the others', so it's known as one of the set.
            Path(record.image_path).write_bytes(picture)
            record.source = source
            db.session.commit()
            return
        kept = next(
            (
                p
                for p in db.session.query(CustomPoster).filter_by(
                    media_identity_id=media.id,
                    jellyfin_user_id=user_id,
                    image_type=kind,
                    active=False,
                )
                if key[2] is not None and _key(p) == key
            ),
            None,
        )
        if kept is None:
            picture = Path(poster.image_path).read_bytes()
            _for_account(media, picture, poster.source, user_id, kind)
            return
        if now is not None:
            now.active = False
        kept.active, kept.restored_at, kept.applied_at = True, None, utcnow()
        audit(
            "custom_poster_applied",
            media.id,
            f"{account_name(user_id)} sees {media.title}'s custom pictures again.",
            f"custom-poster-again:{uuid()}",
            payload={"source": poster.source, "user": user_id, "kind": kind},
        )
        db.session.commit()

    return failed + _each(wanted.values(), put)


def put_back(media) -> list[str]:
    """Undo the last reset: everyone has what they had."""
    if for_title(media.id, None):
        return []
    theirs, failed = {}, []
    for poster in _last_off(media):
        theirs.setdefault(poster.jellyfin_user_id, []).append(poster)
    for user_id, posters in theirs.items():
        failed += give(media, posters, user_id)
    return failed


def same(media, poster) -> list[CustomPoster]:
    """Everyone's copies of this picture that are on now."""
    key = _key(poster)
    return [p for p in for_title(media.id, None) if _key(p) == key]
