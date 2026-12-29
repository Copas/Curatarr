"""Does it all work? (works.py): Settings → System → Does it all work?"""

from flask import abort, flash, redirect, render_template, request, url_for

from . import works
from .integrations import IntegrationError
from .routes import NAV_SECTIONS, bp

NAV_SECTIONS["main.works_page"] = "settings"


@bp.get("/works")
def works_page():
    return render_template("works.html")


@bp.get("/works/found")
def works_found():
    """The results: the apps test their own connections, which takes a while."""
    return render_template("_works_found.html", **works.check())


@bp.post("/works/fix")
def works_fix():
    app = request.form.get("app", "")
    try:
        flash(works.fix(request.form.get("fix", ""), app), "success")
    except ValueError:
        abort(400)
    except IntegrationError:
        flash(f"{app.title()} didn't do it. Try again in a minute.", "danger")
    return redirect(url_for("main.works_page"))
