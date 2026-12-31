"""Pick a copy (pick_copy.py): a title's page → Actions → Pick a copy."""

from flask import abort, current_app, flash, redirect, render_template, request, url_for
from itsdangerous import BadSignature, URLSafeTimedSerializer

from . import db, pick_copy
from .auth import current_user
from .integrations import IntegrationError
from .models import MediaIdentity, MediaPart, utcnow
from .routes import NAV_SECTIONS, bp

NAV_SECTIONS["main.pick_copy_page"] = "library"
GOOD_FOR = 25 * 60  # s: Radarr and Sonarr forget a search after half an hour


def _signer():
    """Only a copy a search here came back with can be downloaded."""
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="pick-copy")


def _find(media_id, part_id):
    media = db.session.get(MediaIdentity, media_id) or abort(404)
    if media.media_type == "movie":
        part = next((p for p in media.parts if p.kind == "movie_file"), None)
        return media, part
    part = db.session.get(MediaPart, part_id) if part_id else None
    if part_id and (part is None or part.media_identity_id != media.id):
        abort(404)
    return media, part


def _seasons(media):
    """Every episode that's out, newest season first."""
    from .services import _as_datetime

    seasons = {}
    for part in media.parts:
        if part.kind != "episode" or not part.sonarr_episode_id:
            continue
        if not part.has_file and not (
            part.air_date and _as_datetime(part.air_date) <= utcnow()
        ):
            continue
        seasons.setdefault(part.season_number or 0, []).append(part)
    if 0 in seasons:  # specials have no order of their own: newest first
        seasons[0].sort(
            key=lambda p: (
                p.air_date is not None,
                p.air_date and _as_datetime(p.air_date),
                p.episode_number or 0,
            ),
            reverse=True,
        )
    return [
        (
            n,
            seasons[n]
            if n == 0
            else sorted(seasons[n], key=lambda p: p.episode_number or 0),
        )
        for n in sorted(seasons, reverse=True)
    ]


def _names(media, part) -> dict:
    """Episode names by Sonarr's id. Curatarr doesn't keep them, so Sonarr is
    asked; when it doesn't answer, the page shows the numbers alone."""
    if media.media_type == "movie":
        return {}
    from .services import client

    try:
        sonarr = client("sonarr")
        rows = (
            [sonarr.episode(part.sonarr_episode_id)]
            if part is not None
            else sonarr.episodes(media.sonarr_id)
        )
    except IntegrationError:
        db.session.rollback()
        return {}
    return {row["id"]: row.get("title") for row in rows or []}


@bp.get("/titles/<media_id>/copies")
def pick_copy_page(media_id):
    media, part = _find(media_id, request.args.get("part"))
    asking = pick_copy.possible(media, part)
    if media.media_type == "movie" and not asking:
        abort(404)
    return render_template(
        "pick_copy.html",
        media=media,
        part=part,
        asking=asking,
        waiting=pick_copy.waiting(media, part),
        seasons=None if asking else _seasons(media),
        names=_names(media, part),
        app=pick_copy.app_of(media).title(),
    )


@bp.get("/titles/<media_id>/copies/found")
def pick_copy_found(media_id):
    """The list itself: asking every indexer can take a minute."""
    media, part = _find(media_id, request.args.get("part"))
    if not pick_copy.possible(media, part):
        abort(404)
    copies, problem = [], None
    try:
        copies = pick_copy.search(media, part)
    except IntegrationError:
        db.session.rollback()
        problem = f"{pick_copy.app_of(media).title()} didn't answer."
    signer = _signer()
    for copy in copies:
        copy["token"] = signer.dumps(
            [media.id, part.id if part else None]
            + [copy[k] for k in ("guid", "indexer", "title", "size", "quality")]
        )
    return render_template(
        "_pick_copy_found.html",
        media=media,
        part=part,
        copies=copies,
        problem=problem,
        app=pick_copy.app_of(media).title(),
    )


@bp.post("/titles/<media_id>/copies")
def pick_copy_choose(media_id):
    media, part = _find(media_id, request.form.get("part"))
    if request.form.get("action") == "dismiss":
        pick_copy.dismiss(media, part)
    else:
        try:
            chosen = _signer().loads(request.form.get("copy", ""), max_age=GOOD_FOR)
            if chosen[:2] != [media.id, part.id if part else None]:
                abort(404)
            copy = dict(
                zip(
                    ("guid", "indexer", "title", "size", "quality"),
                    chosen[2:],
                    strict=True,
                )
            )
            who = (current_user() or {}).get("name")
            flash(pick_copy.choose(media, part, copy, who=who), "success")
        except BadSignature:
            flash("That list is too old now. Here's a fresh one.", "warning")
        except IntegrationError:
            db.session.rollback()
            app = pick_copy.app_of(media).title()
            flash(f"{app} couldn't download that copy. Try another.", "danger")
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
    return redirect(
        url_for(
            "main.pick_copy_page",
            media_id=media.id,
            part=request.form.get("part") or None,
        )
    )
