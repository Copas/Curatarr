"""Library → Downloads (downloads.py)."""

from flask import abort, flash, redirect, render_template, request, url_for

from . import db, downloads, still_looking
from .auth import current_user
from .integrations import IntegrationError
from .routes import NAV_SECTIONS, bp

NAV_SECTIONS["main.downloads"] = "library"


@bp.get("/downloads", endpoint="downloads")
def downloads_page():
    found, failed = downloads.current()
    return render_template(
        "downloads.html",
        found=found,
        failed=failed,
        coming=downloads.coming(),
        looking=still_looking.listing(),
    )


@bp.get("/downloads/now")
def downloads_now():
    """The list alone, fetched every few seconds while the page is open."""
    found, failed = downloads.current()
    return render_template("_downloads.html", found=found, failed=failed)


@bp.post("/downloads/<service>/<int:queue_id>/<any(cancel, another):what>")
def download_action(service, queue_id, what):
    if service not in downloads.APPS:
        abort(404)
    who = (current_user() or {}).get("name")
    try:
        act = downloads.cancel if what == "cancel" else downloads.another
        flash(act(service, queue_id, who=who), "success")
    except (ValueError, IntegrationError) as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    return redirect(url_for("main.downloads"))


def _looking(act):
    """Do what a Still looking button says, and go back to the list."""
    try:
        flash(act(), "success")
    except (ValueError, IntegrationError) as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    return redirect(url_for("main.downloads") + "#looking")


@bp.post("/downloads/looking/stop")
def looking_stop():
    keys = request.form.getlist("key")
    who = (current_user() or {}).get("name")
    if not keys:
        flash("Tick what to stop looking for first.", "warning")
        return redirect(url_for("main.downloads") + "#looking")
    return _looking(lambda: still_looking.stop(keys, who=who))


@bp.post("/downloads/looking/search")
def looking_search():
    return _looking(lambda: still_looking.search(request.form.get("key", "")))


@bp.post("/downloads/looking/again")
def looking_again():
    return _looking(lambda: still_looking.again(request.form.get("id", "")))


@bp.post("/downloads/looking/after")
def looking_after():
    days = request.form.get("days", "")
    if days and not days.isdecimal():
        abort(400)
    return _looking(lambda: still_looking.save_after(int(days) if days else None))
