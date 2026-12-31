"""Library → Add (adding.py): find a film or show, choose what to keep, add it."""

from io import BytesIO

from flask import (
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from itsdangerous import BadSignature, URLSafeSerializer

from . import adding, db, still_looking
from .auth import current_user
from .integrations import IntegrationError
from .routes import NAV_SECTIONS, bp

NAV_SECTIONS["main.add"] = "library"
NAV_SECTIONS["main.add_title"] = "library"
KINDS = {"": "Films and shows", "series": "Shows", "movie": "Films"}


def _signer():
    """Poster addresses are signed, so this only ever fetches one that a
    search here came back with."""
    return URLSafeSerializer(current_app.config["SECRET_KEY"], salt="add-poster")


@bp.app_template_global()
def add_poster_url(url):
    return url_for("main.add_poster", token=_signer().dumps(url))


@bp.get("/add/poster/<token>")
def add_poster(token):
    try:
        url = _signer().loads(token)
    except BadSignature:
        abort(404)
    db.session.commit()  # no transaction held while it's fetched
    data = adding.fetch_poster(url) if isinstance(url, str) else None
    if data is None:
        abort(404)
    return send_file(BytesIO(data), mimetype="image/jpeg", max_age=86400)


@bp.get("/add")
def add():
    text = (request.args.get("q") or "").strip()[:200]
    kind = request.args.get("type", "")
    kind = kind if kind in KINDS else ""
    found, failed = adding.search(text, kind) if text else ([], [])
    return render_template(
        "add.html",
        query=text,
        kind=kind,
        kinds=KINDS,
        found=found,
        failed=failed,
        first=adding.usual_first(),
        latest=adding.LATEST,
    )


def _number(name):
    try:
        return int(request.form.get(name, ""))
    except ValueError:
        return None


def _results(query):
    kind = request.form.get("type", "")
    return url_for("main.add", q=query, type=kind if kind in KINDS else None)


@bp.route("/add/<kind>/<int:outside_id>", methods=["GET", "POST"])
def add_title(kind, outside_id):
    if kind not in ("series", "movie"):
        abort(404)
    app_name = "Sonarr" if kind == "series" else "Radarr"
    who = (current_user() or {}).get("name")
    # From a search's results: back there, or (with script) only that result:
    # HTML once it's added, plain words when it wasn't.
    listed, query = request.form.get("listed"), request.form.get("q", "")[:200]
    keep = request.form.get("keep", "")
    try:
        if request.method == "POST":
            place = (_number("profile"), request.form.get("folder", ""))
            if kind == "movie":
                name = adding.add_film(outside_id, *place, who=who)
                said = (
                    f"Added {name}. Radarr is searching for it, and downloads it "
                    "when there's a copy out."
                )
                if listed == "part":
                    return render_template("_add_done.html", said=said)
                flash(said, "success")
                return redirect(_results(query) if listed else url_for("main.add"))
            media = adding.add_show(
                outside_id,
                *place,
                keep,
                _number("latest" if keep == "latest" else "first"),
                who=who,
            )
            said = (
                f"Added {media.title}. The episodes are on their way: Curatarr asks "
                "Sonarr for them in the next minute or two."
            )
            if listed == "part":
                return render_template("_add_done.html", said=said, media=media)
            flash(said, "success")
            if listed:
                return redirect(_results(query))
            return redirect(url_for("main.title", media_id=media.id))
    except ValueError as exc:
        db.session.rollback()
        if listed == "part":
            return str(exc), 200, {"Content-Type": "text/plain; charset=utf-8"}
        flash(str(exc), "danger")
    except LookupError as exc:
        if listed == "part":
            return exc.args[0], 200, {"Content-Type": "text/plain; charset=utf-8"}
        flash(exc.args[0], "danger")
        return redirect(url_for("main.add"))
    except IntegrationError:
        db.session.rollback()
        said = f"{app_name} didn't answer, so nothing was added. Try again."
        if listed == "part":
            return said, 200, {"Content-Type": "text/plain; charset=utf-8"}
        flash(said, "danger")
    try:
        row = adding.look_up(kind, outside_id)
        places = adding.places(kind, row)
    except (LookupError, ValueError) as exc:
        flash(str(exc.args[0]), "danger")
        return redirect(url_for("main.add"))
    except IntegrationError:
        flash(f"{app_name} didn't answer. Try again in a moment.", "danger")
        return redirect(url_for("main.add"))
    return render_template(
        "add_title.html",
        item=adding.describe(kind, row),
        places=places,
        chosen=request.form,
        first=adding.usual_first(),
        latest=adding.LATEST,
        special=still_looking.as_special(row.get("title")) if kind == "movie" else None,
    )
