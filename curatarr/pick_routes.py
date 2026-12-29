"""Pick a copy (pick_copy.py): a title's page → Actions → Pick a copy."""

from flask import abort, current_app, flash, redirect, render_template, request, url_for
from itsdangerous import BadSignature, URLSafeTimedSerializer

from . import db, pick_copy
from .auth import current_user
from .integrations import IntegrationError
from .models import MediaIdentity, MediaPart, utcnow
from .routes import NAV_SECTIONS, bp

NAV_SECTIONS["main.pick_copy"] = "library"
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
    return [
        (number, sorted(parts, key=lambda p: p.episode_number or 0))
        for number, parts in sorted(seasons.items(), reverse=True)
    ]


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
