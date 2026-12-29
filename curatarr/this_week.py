"""This Week: a Jellyfin collection of the shows that keep only their latest
episodes (latest.py), so news and talk shows are in one place on any app.

A show joins once it has an episode and leaves when the setting is turned
off; the four with the newest episodes are on its poster. Known by its id, so
renaming it in Jellyfin is fine. Settings → Household turns it off, which
empties it.
"""

from . import db
from .models import MediaIdentity, MediaPart, TitleOverride

NAME = "This Week"
KEY = "this_week_collection"
BLUE = "#1F5FA8"


def _newest() -> list[str]:
    """The shows, the one with the newest episode first."""
    from .curation import options
    from .leaving_collection import _norm
    from .services import resolved_policy

    if not options()["this_week"]:
        return []
    newest = db.func.max(MediaPart.air_date)
    rows = (
        db.session.query(MediaIdentity)
        .join(TitleOverride, TitleOverride.media_identity_id == MediaIdentity.id)
        .join(MediaPart, MediaPart.media_identity_id == MediaIdentity.id)
        .filter(
            MediaIdentity.media_type == "series",
            MediaIdentity.jellyfin_id.isnot(None),
            MediaIdentity.missing_since.is_(None),
            MediaPart.kind == "episode",
            MediaPart.has_file.is_(True),
        )
        .group_by(MediaIdentity.id)
        .order_by(newest.desc(), MediaIdentity.sort_title)
    )
    return [
        _norm(media.jellyfin_id)
        for media in rows
        if resolved_policy(media)[0]["keep_latest"]
    ]


def sync() -> dict | None:
    from .leaving_collection import hold

    return hold(KEY, NAME, _newest(), label="THIS WEEK", colour=BLUE)
