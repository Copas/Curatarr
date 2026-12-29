"""Settings → Cleanup → What goes first (keep_rules.py), and Library → Lists
(import_lists.py)."""

from flask import abort, flash, redirect, render_template, request, url_for

from . import db, import_lists, keep_rules
from .auth import current_user
from .integrations import IntegrationError
from .models import MediaIdentity
from .routes import NAV_SECTIONS, bp

NAV_SECTIONS["main.first_to_go"] = "settings"
NAV_SECTIONS["main.import_lists"] = "library"
NAV_SECTIONS["main.import_list"] = "library"


bp.add_app_template_filter(keep_rules.amount, "keep_amount")


def _days(text) -> int:
    try:
        return int(text or 0)
    except ValueError:
        return 0


@bp.get("/settings/what-goes-first")
def first_to_go():
    about = request.args.get("about", "director")
    counts = {k: len(v) for k, v in keep_rules.covered().items()}
    lists = keep_rules.import_lists() if about == "list" else []
    return render_template(
        "first_to_go.html",
        about=about if about in keep_rules.KINDS else "director",
        kinds=keep_rules.KINDS,
        added=keep_rules.ADDED,
        amounts=keep_rules.AMOUNTS,
        lists=lists,
        genres=keep_rules.genres() if about == "genre" else [],
        picked=request.args.get("value", ""),
        rules=[
            r | {"label": keep_rules.label(r), "count": counts.get(r["id"], 0)}
            for r in keep_rules.rules()
        ],
        marked=keep_rules.marked(),
        acting=keep_rules.acting(),
    )


@bp.get("/settings/what-goes-first/order")
def first_to_go_order():
    """The order as it is now: asked for once the page is shown, since every
    title in the library is weighed."""
    from . import lifecycle

    return render_template("_first_to_go_order.html", groups=lifecycle.first_to_go())


@bp.post("/settings/what-goes-first")
def keep_rule_save():
    kind = request.form.get("kind", "")
    try:
        rule = keep_rules.add(
            kind, request.form.get("value"), _days(request.form.get("days"))
        )
        flash(
            f"Saved. {keep_rules.label(rule)}: {keep_rules.amount(rule['days'])}.",
            "success",
        )
    except (ValueError, IntegrationError) as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    return redirect(url_for("main.first_to_go", about=kind or None))


@bp.post("/settings/what-goes-first/<rule_id>/remove")
def keep_rule_remove(rule_id):
    keep_rules.remove(rule_id)
    flash("Rule removed", "success")
    return redirect(url_for("main.first_to_go"))


@bp.post("/titles/<media_id>/keep-longer")
def title_keep_longer(media_id):
    media = db.session.get(MediaIdentity, media_id) or abort(404)
    days = _days(request.form.get("days"))
    try:
        keep_rules.mark(media, days)
    except ValueError as exc:
        flash(str(exc), "danger")
    else:
        flash(f"{media.title}: {keep_rules.amount(days)}.", "success")
    return redirect(url_for("main.title", media_id=media.id) + "#actions")


@bp.get("/lists", endpoint="import_lists")
def import_lists_page():
    found, failed = import_lists.every()
    return render_template(
        "import_lists.html", found=found, failed=failed, amount=keep_rules.amount
    )


@bp.get("/lists/radarr/<int:list_id>")
def import_list(list_id):
    try:
        found = import_lists.one("radarr", list_id)
    except IntegrationError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("main.import_lists"))
    if found is None:
        abort(404)
    return render_template("import_list.html", entry=found[0], films=found[1])


@bp.post("/lists/<app>/<int:list_id>/<any(on, off):state>")
def import_list_switch(app, list_id, state):
    if app not in import_lists.APPS:
        abort(404)
    who = (current_user() or {}).get("name")
    try:
        flash(import_lists.switch(app, list_id, state == "on", who=who), "success")
    except (ValueError, IntegrationError) as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    return redirect(url_for("main.import_lists"))
