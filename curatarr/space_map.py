"""Library → Map: what fills the disk, as a tree of sizes for <space-map>
(static/space-map.js), which draws it.

A node has a label and a size, and either children or a tone (the key of one
of the tree's "tones", which is its colour) with a note in words. Nothing in
it is about films, so the same map can draw any tree of sizes."""

from collections import Counter
from datetime import timedelta

from . import db
from .models import EpisodeUserState, MediaPart, utcnow
from .policy import _aware

RECENT = timedelta(days=90)
YEAR = timedelta(days=365)
TONES = {
    "recent": "Watched in the last 3 months",
    "year": "3 to 12 months ago",
    "old": "Over a year ago",
    "never": "Not watched",
}


def _tone(last, now):
    """How long ago it was watched."""
    if last is None:
        return "never"
    ago = now - _aware(last)
    return "recent" if ago < RECENT else "year" if ago < YEAR else "old"


def _note(last):
    return f"last watched {last:%b %Y}" if last is not None else "not watched"


def _tree(label, children, sized, *, whose=None):
    """The whole tree, with what each tone adds up to for its legend."""
    sums = {key: [0, 0] for key in TONES}
    for node in sized:
        sums[node["tone"]][0] += node["size"]
        sums[node["tone"]][1] += 1
    labels = dict(TONES)
    if whose:
        labels["never"] = f"Not watched by {whose}"
    return {
        "label": label,
        "size": sum(node["size"] for node in children),
        "children": sorted(children, key=lambda node: -node["size"]),
        "tones": [
            {"key": key, "label": labels[key], "size": size, "count": count}
            for key, (size, count) in sums.items()
            if count
        ],
    }


def library(media_rows, *, who=None, whose=None):
    """Titles by library, coloured by when anyone here last watched them
    (hidden accounts too), or when ``who`` (a Jellyfin user id) did."""
    from .services import space_rows

    now = utcnow()
    libraries, titles = {}, []
    rows = space_rows(media_rows, viewer=who)
    for row in rows:
        last = row["last_played"] if who else row["last_any"]
        node = {
            "id": row["media"].id,
            "label": row["media"].title,
            "size": row["on_disk"],
            "tone": _tone(last, now),
            "note": _note(last),
        }
        titles.append(node)
        libraries.setdefault(row["library"], []).append(node)
    # A remake shares its name: those two keep their years.
    names = Counter(node["label"] for node in titles)
    for node, row in zip(titles, rows, strict=True):
        if names[node["label"]] > 1:
            node["label"] = row["media"].label
    groups = [
        {
            "label": name,
            "size": sum(node["size"] for node in nodes),
            "children": sorted(nodes, key=lambda node: -node["size"]),
        }
        for name, nodes in libraries.items()
    ]
    if len(groups) == 1:
        return _tree(groups[0]["label"], titles, titles, whose=whose)
    return _tree("All libraries", groups, titles, whose=whose)


def seasons(media):
    """One show's seasons, coloured the same way."""
    now = utcnow()
    found = {}
    for season, size in db.session.query(
        MediaPart.season_number, MediaPart.size_bytes
    ).filter(
        MediaPart.media_identity_id == media.id,
        MediaPart.has_file.is_(True),
        MediaPart.size_bytes > 0,
    ):
        entry = found.setdefault(season, {"size": 0, "count": 0})
        entry["size"] += size
        entry["count"] += 1
    last = {}
    for season, at in (
        db.session.query(MediaPart.season_number, EpisodeUserState.last_played_at)
        .join(EpisodeUserState, EpisodeUserState.media_part_id == MediaPart.id)
        .filter(
            MediaPart.media_identity_id == media.id,
            EpisodeUserState.last_played_at.isnot(None),
        )
    ):
        last[season] = max(at, last.get(season, at))
    nodes = [
        {
            "label": "Specials"
            if season == 0
            else f"Season {season}"
            if season is not None
            else "Other files",
            "size": entry["size"],
            "tone": _tone(last.get(season), now),
            "note": f"{entry['count']} episode{'' if entry['count'] == 1 else 's'}, "
            + _note(last.get(season)),
        }
        for season, entry in found.items()
    ]
    return _tree(media.label, nodes, nodes)
