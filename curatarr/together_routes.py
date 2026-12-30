"""/welcome: the first page of the one install of everything (together.py)."""

from flask import (
    current_app,
    make_response,
    redirect,
    render_template,
    request,
    url_for,
)

from . import together
from .auth import SignInError, sign_in
from .integrations import IntegrationError
from .routes import PUBLIC_ENDPOINTS, bp

# Open only while nobody has an account to sign in with.
PUBLIC_ENDPOINTS |= {"main.welcome", "main.welcome_save"}


@bp.get("/welcome")
def welcome():
    if current_app.config["DEMO_MODE"]:  # to look at
        return render_template("welcome.html", starting=[])
    if not together.on():
        return redirect(url_for("main.sign_in_page"))
    starting = together.asleep()
    if not starting and not together.is_new():
        return redirect(url_for("main.sign_in_page"))
    response = make_response(render_template("welcome.html", starting=starting))
    if starting:
        response.headers["Refresh"] = "5"
    return response


@bp.post("/welcome")
def welcome_save():
    if not together.on() or together.asleep() or not together.is_new():
        return redirect(url_for("main.welcome"), 303)
    name = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    wrong = None
    if not name or len(name) > 50 or not name.isprintable():
        wrong = "Choose a name of up to 50 letters."
    elif len(password) < 8:
        wrong = "Choose a password of at least 8 characters."
    if not wrong:
        language, _, country = (request.accept_languages.best or "").partition("-")
        try:
            together.create_account(name, password, language.lower(), country.upper())
            sign_in(name, password, request.remote_addr or "unknown")
        except IntegrationError as exc:
            wrong = (
                "Jellyfin doesn't take that name. Try one with only letters."
                if exc.status_code == 400
                else "Jellyfin didn't answer. Try again in a minute."
            )
        except SignInError:
            return redirect(url_for("main.sign_in_page"), 303)
    if wrong:
        return render_template("welcome.html", starting=[], wrong=wrong, name=name), 422
    return redirect(url_for("main.guided_start"), 303)
