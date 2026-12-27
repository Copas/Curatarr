"""Swap posters in another language for ones in Jellyfin's metadata language.

The same goes for a title's wide tile (Jellyfin's Thumb, the landscape card
in home rows) and its logo, which carry the title as lettering too.

Jellyfin takes a title's poster when the title arrives, preferring one in the
metadata language. A new release often has only foreign posters on TMDB at
first (a Chinese one, a Persian one); Jellyfin takes one of those and keeps
it, even after an English one appears.

So Curatarr looks at every film and show's poster, and again whenever
Jellyfin changes it (a refresh or a new season can bring a foreign one to an
old show): it remembers the poster's tag, which changes with the picture. It
compares the poster with the ones TMDB offers to find which it is: when
that's one in another language and there is one in the metadata language
now, Jellyfin is told to use that instead. A poster that matches none of
them (one chosen by hand, or from another source) is left alone, as are
posters with a Leaving Soon badge. A title without a poster in the metadata
language yet is looked at again every few days (every month once it's over
a year old).

TMDB often has a wide tile only in the language of the country that made the
film (a Spanish one, a Brazilian one) and never gets one in ours. So a wide
tile in another language with none in ours offered is swapped for a picture
without lettering: one of the title's backgrounds, or failing that its poster
in our language on a blurred copy of itself. A logo in another language is
swapped for one without a language when there is one.
"""

import time
from datetime import timedelta
from io import BytesIO

import requests
from PIL import Image

from . import artwork, db, ignored
from .integrations import IntegrationError
from .models import MediaIdentity, PosterSnapshot, utcnow

KEY = "poster_languages"
# How posters are matched. Raised when that changes: every title is looked at
# again at once, since "kept" is only rechecked when its poster changes.
#   2: Jellyfin's copies in another shape are cut to fit (_fitted), and every
#      offer is compared (the first pass with tags ran before this and kept
#      foreign posters it couldn't recognise)
RULE = 2
WINDOW = timedelta(days=365)  # released within it: new posters come often
EVERY = timedelta(hours=24)
RECHECK = timedelta(days=3)
RECHECK_OLDER = timedelta(days=30)
RUN_SECONDS = 20
CANDIDATES = 15  # of the provider's posters, the first (most liked) this many
MORE = 200  # …and when it's none of those, the rest (a show can have 100+)
SAME = 2.5  # mean grey-level difference below which two posters are one
SIZE = (24, 36)
KINDS = ("Primary", "Thumb", "Logo")  # the pictures with lettering on
NAMES = {"Primary": "poster", "Thumb": "wide tile", "Logo": "logo"}
STEPS = 20  # positions tried when one poster is a crop of the other's shape


def enabled() -> bool:
    from .curation import options

    return bool(options().get("poster_language", True))


def _norm(item_id: str) -> str:
    return item_id.replace("-", "").lower()


def _picture(image_bytes: bytes) -> Image.Image:
    image = Image.open(BytesIO(image_bytes)).convert("L")
    image.thumbnail((240, 360))  # plenty to compare; keeps the shape
    return image


def _grid(image) -> list[int]:
    return list(image.resize(SIZE).tobytes())


def _distance(a, b) -> float:
    return sum(abs(x - y) for x, y in zip(a, b, strict=True)) / len(a)


def _fitted(mine: Image.Image, theirs: Image.Image) -> float:
    """How far apart two posters are, allowing for Jellyfin keeping a copy
    of another shape (1000x1426 of TMDB's 2:3, cropped where it chose):
    the taller is cut to the other's shape at several heights, the best
    kept. Same shape: compared as they are."""
    ratio_mine = mine.height / mine.width
    ratio_theirs = theirs.height / theirs.width
    if abs(ratio_mine - ratio_theirs) < 0.01:
        return _distance(_grid(mine), _grid(theirs))
    fixed, cut = (mine, theirs) if ratio_theirs > ratio_mine else (theirs, mine)
    target = _grid(fixed)
    height = round(cut.width * fixed.height / fixed.width)
    best = float("inf")
    for step in range(STEPS + 1):
        top = round((cut.height - height) * step / STEPS)
        part = cut.crop((0, top, cut.width, top + height))
        best = min(best, _distance(target, _grid(part)))
    return best


def _small(url: str) -> str:
    # TMDB serves every poster in several sizes; a small one is enough to compare.
    return url.replace("/t/p/original/", "/t/p/w185/")


def _fetch(url: str, small=True) -> bytes | None:
    if not url.startswith("https://"):
        return None
    try:
        response = requests.get(_small(url) if small else url, timeout=(5, 30))
        response.raise_for_status()
        return response.content
    except requests.RequestException:
        return None


def which(current: bytes, offered: list[dict], fetch=_fetch) -> dict | None:
    """The offered poster the current one is, or None when it's none of them."""
    mine = _picture(current)
    best, nearest = None, SAME
    for n, image in enumerate(offered[:MORE]):
        if n == CANDIDATES and best is not None:
            break  # found among the most liked; the rest needn't be fetched
        data = fetch(image.get("Url") or "")
        if not data:
            continue
        image["_distance"] = distance = _fitted(mine, _picture(data))
        if distance < nearest:
            best, nearest = image, distance
    return best


def check(jellyfin, item_id: str, language: str, fetch=_fetch, kind="Primary") -> str:
    """Look at one title's poster (or wide tile, or logo): "kept", "replaced"
    or "waiting" (it's in another language and there's none in ours yet)."""
    offered = jellyfin.remote_images(item_id, kind)
    if not offered:
        return "kept"
    match = which(jellyfin.image(item_id, kind), offered, fetch)
    if match is None or match.get("Language") in (language, "", None):
        return "kept"
    # The same artwork is sometimes offered under several languages.
    if any(
        image.get("Language") in (language, "", None)
        and image.get("_distance", SAME) - match["_distance"] < 0.5
        for image in offered
    ):
        return "kept"
    ours = [image for image in offered if image.get("Language") == language]
    if not ours and kind == "Logo":
        ours = [image for image in offered if image.get("Language") in ("", None)]
    if ours:
        jellyfin.download_remote_image(item_id, ours[0], kind)
        return "replaced"
    if kind == "Thumb" and _plain_thumb(jellyfin, item_id, language, fetch):
        return "replaced"
    return "waiting"


def _plain_thumb(jellyfin, item_id: str, language: str, fetch) -> bool:
    """A wide tile without lettering in another language: a background
    (pictures without lettering, which apps already show when there's no
    wide tile), or else the poster in our language on a blurred copy of
    itself. False when there's neither yet."""
    backdrops = [
        image
        for image in jellyfin.remote_images(item_id, "Backdrop")
        if image.get("Language") in ("", None, language)
    ]
    if backdrops:
        jellyfin.download_remote_image(item_id, backdrops[0], "Thumb")
        return True
    for poster in jellyfin.remote_images(item_id, "Primary"):
        if poster.get("Language") != language:
            continue
        data = fetch(poster.get("Url") or "", small=False)
        if data:
            jellyfin.put_image(item_id, artwork.widen(data), "Thumb")
            return True
    return False


def _language(jellyfin) -> str:
    try:
        configured = (jellyfin.configuration() or {}).get("PreferredMetadataLanguage")
    except IntegrationError:
        configured = None
    return (configured or "en").split("-")[0].lower()


def _titles(jellyfin) -> dict[str, dict]:
    """{item: {"name", "tags" ({kind: tag} of the pictures it has),
    "premiered"}}."""
    titles, start = {}, 0
    while True:
        page = jellyfin.titles_with_posters(start=start) or {}
        items = page.get("Items") or []
        for item in ignored.drop(items, jellyfin):
            titles[_norm(item["Id"])] = {
                "name": item.get("Name") or "",
                "tags": {
                    kind: tag
                    for kind, tag in (item.get("ImageTags") or {}).items()
                    if kind in KINDS and tag
                },
                "premiered": (item.get("PremiereDate") or "")[:10],
            }
        start += len(items)
        if not items or start >= (page.get("TotalRecordCount") or 0):
            return titles


def _due(waiting_since, premiered: str, now) -> bool:
    """A title waiting for a poster in our language: looked at again after a
    few days, or a month when it's over a year old (new posters are rarer)."""
    if waiting_since is None:
        return True
    recent = premiered >= (now - WINDOW).date().isoformat()
    return now - waiting_since >= (RECHECK if recent else RECHECK_OLDER)


def _key(item: str, kind: str) -> str:
    # A poster is remembered under the title alone, as before wide tiles
    # and logos were looked at.
    return item if kind == "Primary" else f"{item}:{kind}"


def _badged() -> set[str]:
    rows = db.session.query(PosterSnapshot.jellyfin_item_id).filter(
        PosterSnapshot.active.is_(True)
    )
    return {_norm(item) for (item,) in rows}


def sweep(now=None, fetch=_fetch) -> int:
    """The daily pass, a few titles each worker cycle; returns how many
    posters were replaced."""
    from .services import _as_datetime, audit, client, set_setting, setting

    if not enabled():
        return 0
    now = now or utcnow()
    state = dict(setting(KEY, {}) or {})
    if state.get("rule") != RULE:
        state = {"waiting": state.get("waiting") or {}, "rule": RULE}
    if state.get("kinds") != list(KINDS):
        # Pictures not looked at before: the next pass is due now.
        state.pop("finished_at", None)
        state["kinds"] = list(KINDS)
    finished = _as_datetime(state.get("finished_at"))
    if finished and now - finished < EVERY:
        return 0
    jellyfin = client("jellyfin")
    started = time.monotonic()
    try:
        language = _language(jellyfin)
        titles = _titles(jellyfin)
    except IntegrationError:
        return 0

    # kept: {item: the tag of the poster found fine}; a new poster (another
    # tag) is looked at again. (Before tags, it held a time: looked at again.)
    def known(key):
        return key.split(":")[0] in titles

    kept = {i: tag for i, tag in (state.get("kept") or {}).items() if known(i)}
    waiting = {i: at for i, at in (state.get("waiting") or {}).items() if known(i)}
    badged = _badged()
    replaced = 0
    todo = [
        (item, kind)
        for kind in KINDS
        for item, info in sorted(titles.items())
        if info["tags"].get(kind)
        and kept.get(_key(item, kind)) != info["tags"][kind]
        and item not in badged
        and _due(_as_datetime(waiting.get(_key(item, kind))), info["premiered"], now)
    ]
    for item, kind in todo:
        if time.monotonic() - started > RUN_SECONDS:
            break
        key = _key(item, kind)
        try:
            outcome = check(jellyfin, item, language, fetch, kind)
        except (IntegrationError, OSError, ValueError):
            continue  # unreachable, or an unreadable picture: next pass
        if outcome == "waiting":
            waiting[key] = now.isoformat()
            continue
        waiting.pop(key, None)
        # A replaced picture has a new tag: the next pass confirms it.
        kept[key] = titles[item]["tags"][kind] if outcome == "kept" else None
        if outcome == "replaced":
            replaced += 1
            media = (
                db.session.query(MediaIdentity.id)
                .filter(MediaIdentity.jellyfin_id.in_([item, _dashed(item)]))
                .scalar()
            )
            audit(
                "poster_language",
                media,
                f"The {NAMES[kind]} of {titles[item]['name']} was in another "
                "language; it now has one in the metadata language"
                + (" or without lettering." if kind != "Primary" else "."),
                f"poster-language:{key}:{now.date().isoformat()}",
            )
            db.session.commit()  # the next titles' pictures are fetched next
    else:
        state["finished_at"] = now.isoformat()
    state["kept"], state["waiting"] = kept, waiting
    # What Jellyfin listed, for checking the pass sees the whole library.
    state["titles"] = len(titles)
    state["with_poster"] = sum(
        1 for info in titles.values() if "Primary" in info["tags"]
    )
    set_setting(KEY, state)
    db.session.commit()
    return replaced


def _dashed(item: str) -> str:
    if len(item) != 32:
        return item
    return f"{item[:8]}-{item[8:12]}-{item[12:16]}-{item[16:20]}-{item[20:]}"
