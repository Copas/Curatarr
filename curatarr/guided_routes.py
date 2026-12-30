"""Guided setup (guided.py): Settings → System → Guided setup."""

from flask import abort, flash, redirect, render_template, request, url_for

from . import db, guided, together
from .auth import jellyfin_url
from .integrations import IntegrationError
from .routes import NAV_SECTIONS, bp

NAV_SECTIONS["main.guided_page"] = "settings"


@bp.get("/start")
def guided_start():
    """Where it was left off."""
    together.connect_quietly()
    return redirect(
        url_for("main.guided_page", step=guided.next_step(guided.progress()))
    )


@bp.get("/start/<step>")
def guided_page(step):
    return _page(step)


def _page(step, wrong=None):
    if step not in guided.KEYS:
        abort(404)
    steps = guided.progress()
    done = {s["key"]: s["done"] for s in steps}
    down, more = False, {}
    if step in guided.SHOW:
        try:
            more = guided.SHOW[step]()
        except IntegrationError:
            down = True
    at = guided.KEYS.index(step)
    return render_template(
        "guided.html",
        step=step,
        steps=steps,
        number=at + 1,
        done=done,
        before=guided.KEYS[at - 1] if at else None,
        after=guided.KEYS[at + 1] if at + 1 < len(guided.KEYS) else None,
        said=guided.answers(),
        names=guided.wanted(),
        typed=request.form if wrong else {},
        jellyfin_url=jellyfin_url() or "",
        wrong=wrong,
        down=down,
        **more,
    ), (422 if wrong else 200)


@bp.post("/start/<step>")
def guided_save(step):
    if step not in guided.SAVE:
        abort(404)
    try:
        guided.SAVE[step](request.form)
    except ValueError as exc:
        db.session.rollback()
        return _page(step, str(exc))
    except IntegrationError:
        db.session.rollback()
        return _page(step, "One of the apps didn't answer. Try again in a minute.")
    if step == "finish":
        flash("You're set up. Add the first thing you'd like to watch.", "success")
        return redirect(url_for("main.add"), 303)
    return redirect(
        url_for("main.guided_page", step=guided.next_step(guided.progress(), step)),
        303,
    )
