"""Server-rendered UI and narrow operational API."""

import hashlib
import hmac
import secrets
from datetime import timedelta
from io import BytesIO

from flask import (
    Blueprint,
    Response,
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from markupsafe import Markup
from sqlalchemy import func, or_

from . import better_copy, db, flags, icons, jellyfin_links, recent, todo
from .auth import (
    SignInError,
    current_user,
    household_user_ids,
    needs_server_url,
    sign_in,
    sign_out,
)
from .integrations import CLIENTS, IntegrationError
from .lifecycle import evaluate_retention, review_candidate
from .models import (
    Library,
    LifecycleAction,
    MediaIdentity,
    MediaPart,
    PurgeCandidate,
    utcnow,
)
from .policy import effective_policy
from .services import (
    RoutineWebhookEvent,
    UnsupportedWebhookEvent,
    _as_datetime,
    account_names,
    action_context,
    api_key_valid,
    audit,
    configured,
    dry_run_by_library,
    freed_by,
    hidden_accounts,
    history_actions,
    history_filter_options,
    ingest_event,
    integrations_ready,
    left_out_user_ids,
    media_titles_for,
    metrics_summary,
    operational_status,
    overview_data,
    process_pending_events,
    reconciliation_state,
    record_webhook,
    request_reconciliation,
    request_title_now,
    review_rows,
    revoke_api_key,
    rotate_api_key,
    rotate_webhook_token,
    save_integration,
    save_policy_layer,
    save_reconcile_interval,
    save_title_override,
    set_setting,
    setting,
    settings_view,
    setup_progress,
    title_view,
)

bp = Blueprint("main", __name__)


@bp.before_app_request
def refuse_cross_site():
    """Another site's page can link to Curatarr, but not make the visitor's
    browser send it anything else: a form posted to it, a fetch, a picture
    or script pulled from it (the browser says where a request came from in
    Sec-Fetch-*; asked before sign-in, so the answer doesn't show whether
    anyone is signed in). Requests without those headers (Jellyfin and its
    plugin, scripts, older browsers) aren't affected, and other services on
    the same machine or home domain count as the same site."""
    if request.headers.get("Sec-Fetch-Site", "same-origin") in (
        "same-origin",
        "same-site",
        "none",  # typed in, a bookmark
    ):
        return
    if (
        request.method in ("GET", "HEAD")
        and request.headers.get("Sec-Fetch-Mode") == "navigate"
        and request.headers.get("Sec-Fetch-Dest") == "document"
    ):
        return  # a link from another site
    abort(403)


PERMISSIONS_POLICY = ", ".join(
    f"{feature}=()"
    for feature in (
        # (only features Chrome knows: an unknown one is logged as an error)
        "accelerometer", "autoplay", "camera",
        "display-capture", "geolocation",
        "gyroscope", "hid", "magnetometer", "microphone", "midi", "payment",
        "publickey-credentials-get", "serial", "usb", "xr-spatial-tracking",
    )
)  # fmt: skip


@bp.after_app_request
def security_headers(response):
    response.headers["Content-Security-Policy"] = (
        # Every stylesheet and script is Curatarr's own (static/): pages
        # work without the internet, and nothing is loaded from anywhere
        # else. data: images are the select arrow and close icon in ui.css.
        "default-src 'self'; "
        "img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; "
        # No <base> to redirect relative links, and forms post only here.
        "base-uri 'none'; form-action 'self'; "
        # HTML only becomes page content through static/swap.js's policy,
        # which refuses inline script.
        "require-trusted-types-for 'script'; trusted-types curatarr-html"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"  # frame-ancestors, for older browsers
    # A link to another site (Jellyfin, a release page) doesn't tell it which
    # Curatarr page it came from, or Curatarr's address.
    response.headers["Referrer-Policy"] = "same-origin"
    # Powerful features no page uses are off, here and in anything it embeds
    # (copying to the clipboard, which Settings uses, stays as it is).
    response.headers["Permissions-Policy"] = PERMISSIONS_POLICY
    # A window Curatarr opens (Jellyfin, a release page) can't reach back
    # into it, nor can a page that opened Curatarr.
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin-allow-popups"
    # Its pictures and files load only on its own pages and other services
    # on the same machine or home domain (a dashboard showing a poster).
    response.headers["Cross-Origin-Resource-Policy"] = "same-site"
    response.vary.update(("Sec-Fetch-Dest", "Sec-Fetch-Mode", "Sec-Fetch-Site"))
    if response.mimetype == "text/html":
        # Pages fetch the page a link leads to while it's being pointed at
        # (speculation_rules), so it opens at once when clicked.
        response.headers["Speculation-Rules"] = f'"{url_for("main.speculation_rules")}"'
    if request.method == "POST":
        # Something changed: pages fetched early would show it as it was.
        response.headers["Clear-Site-Data"] = '"prefetchCache"'
    return response


# The browser fetches a page while its link is pointed at (hovered, or
# pressed on a touch screen), only fetching: nothing on it runs until it's
# opened. Every page opened by a link only shows something (an action is
# always a form posted), and a post clears what was fetched early. Left out:
# files and pictures, the API, and links marked download, opening a new tab
# or .no-prefetch.
SPECULATION_RULES = {
    "prefetch": [
        {
            "source": "document",
            "where": {
                "and": [
                    {"href_matches": "/*"},
                    {"not": {"href_matches": "/static/*"}},
                    {"not": {"href_matches": "/api/*"}},
                    {"not": {"href_matches": "/library/posters/candidates/*"}},
                    {"not": {"href_matches": "/library/posters/images/*"}},
                    {"not": {"href_matches": "/library/posters/now/*"}},
                    {
                        "not": {
                            "selector_matches": "[download], [target=_blank], .no-prefetch"
                        }
                    },
                ]
            },
            "eagerness": "moderate",
        }
    ]
}


# The web app manifest: a phone or computer can add Curatarr to its home
# screen or app list, opening it in its own window (static/icons/, drawn by
# scripts/app_icons.py; the dark tile keeps the mark within a round mask).
WEB_APP = {
    "id": "/",
    "name": "Curatarr",
    "short_name": "Curatarr",
    "description": "Keeps a Jellyfin library tidy: what to keep, what can go, and better files.",
    "start_url": "/",
    "scope": "/",
    "display": "standalone",
    "background_color": "#101923",
    "theme_color": "#172431",
    "icons": [
        {
            "src": "/static/icons/icon-192.png",
            "sizes": "192x192",
            "type": "image/png",
            "purpose": "any",
        },
        {
            "src": "/static/icons/icon-512.png",
            "sizes": "512x512",
            "type": "image/png",
            "purpose": "any",
        },
        {
            "src": "/static/icons/icon-512.png",
            "sizes": "512x512",
            "type": "image/png",
            "purpose": "maskable",
        },
    ],
}


@bp.get("/manifest.webmanifest")
def web_app_manifest():
    response = jsonify(WEB_APP)
    response.mimetype = "application/manifest+json"
    response.cache_control.max_age = 86400
    return response


@bp.get("/favicon.ico")
def favicon():
    """For browsers and tools that ask for it by name (the pages name the SVG)."""
    return current_app.send_static_file("icons/favicon.ico")


@bp.get("/speculation-rules.json")
def speculation_rules():
    response = jsonify(SPECULATION_RULES)
    response.mimetype = "application/speculationrules+json"
    response.cache_control.max_age = 3600
    return response


# Calls from Jellyfin (the Webhook plugin, the Curatarr plugin) carry the
# webhook token instead of a sign-in.
JELLYFIN_PATHS = {"/api/v1/webhook/jellyfin", "/api/v1/jellyfin/delete"}
# And any path under these (flag_routes' JSON API).
TOKEN_PATH_PREFIXES: list[str] = []


# The artwork workers' API (artwork_routes): each request carries the
# worker's own token, checked by the endpoint, so no sign-in or form token.
WORKER_PATH_PREFIX = "/api/v1/artwork/worker/"
WORKER_UPLOAD_LIMIT = 48 * 1024 * 1024


@bp.before_app_request
def guard_request():
    if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
        return
    if request.path.startswith(WORKER_PATH_PREFIX):
        request.max_content_length = WORKER_UPLOAD_LIMIT
        return
    if request.path in JELLYFIN_PATHS or request.path.startswith(
        tuple(TOKEN_PATH_PREFIXES)
    ):
        token = setting("webhook_token")
        if not token or not hmac.compare_digest(
            request.headers.get("X-Curatarr-Token", ""), token
        ):
            record_webhook(
                "rejected",
                reason="No webhook token has been created yet"
                if not token
                else "The X-Curatarr-Token header was missing or wrong",
            )
            abort(403)
        return
    if request.content_type and request.content_type.startswith("application/json"):
        abort(415)
    if request.endpoint in UPLOAD_ENDPOINTS:
        request.max_content_length = UPLOAD_LIMIT  # pictures; 1 MB elsewhere
    if current_app.config["CSRF_ENABLED"]:
        supplied = request.form.get("csrf_token", "")
        expected = session.get("csrf_token", "")
        if not expected or not hmac.compare_digest(supplied, expected):
            abort(403)


UPLOAD_ENDPOINTS: set[str] = set()  # pages that take a file (poster_routes)
UPLOAD_LIMIT = 25 * 1024 * 1024

PUBLIC_ENDPOINTS = {
    "main.sign_in_page",
    "main.health",
    "main.api_status",
    "main.webhook",
    "main.jellyfin_delete",
    "main.speculation_rules",  # the same for everyone; the sign-in page uses it
    "main.web_app_manifest",  # fetched without the sign-in cookie
    "main.favicon",
    "static",
}


@bp.before_app_request
def require_sign_in():
    if current_app.config["ALLOW_UNAUTHENTICATED"]:
        return None
    if request.endpoint in PUBLIC_ENDPOINTS or current_user():
        return None
    # Other tools (a dashboard, Homepage) read status and history with the
    # API key from Settings. It only ever grants these read-only GETs.
    if (
        request.method == "GET"
        and request.path.startswith("/api/v1/")
        and api_key_valid(request.headers.get("X-Api-Key"))
    ):
        return None
    if request.path.startswith("/api/"):
        return jsonify({"error": "Sign-in required"}), 401
    target = request.full_path.rstrip("?") if request.method == "GET" else None
    return redirect(url_for("main.sign_in_page", next=target))


HOUSEHOLD_PAGES = {
    "main.overview",
    "main.search",
    "main.more",
    "main.review",
    "main.todo_list",
    "main.shows",
    "main.titles",
    "main.title",
    "main.title_late",
    "main.transcript_search",
    "main.poster",
    "main.review_action",
    "main.theme_preference",
    "main.sign_out_page",
    "main.sign_in_page",
}


@bp.before_app_request
def authorize_household():
    if current_app.config["ALLOW_UNAUTHENTICATED"]:
        return
    user = current_user()
    if not user or user.get("role") != "household":
        return
    if request.endpoint in PUBLIC_ENDPOINTS:
        return
    if request.endpoint not in HOUSEHOLD_PAGES:
        abort(403)
    if request.endpoint == "main.title" and request.method != "GET":
        abort(403)
    if request.endpoint == "main.review_action" and (
        request.view_args.get("choice")
        not in {"keep", "snooze_30", "snooze_90", "never_purge"}
    ):
        abort(403)


def _safe_next(value):
    if (
        value
        and value.startswith("/")
        and not value.startswith("//")
        and "\\" not in value
        # Browsers drop tabs and line breaks from an address, so "/<tab>/site"
        # would open another site.
        and value.isprintable()
    ):
        return value
    return url_for("main.overview")


@bp.route("/login", methods=["GET", "POST"])
def sign_in_page():
    if request.method == "POST":
        try:
            sign_in(
                request.form.get("username", "").strip(),
                request.form.get("password", ""),
                request.remote_addr or "unknown",
                request.form.get("server_url"),
            )
        except SignInError as exc:
            flash(str(exc), "danger")
            return redirect(
                url_for("main.sign_in_page", next=request.args.get("next")), 303
            )
        return redirect(_safe_next(request.args.get("next")), 303)
    if current_app.config["TOGETHER"] and not configured("jellyfin"):
        from . import together

        if together.asleep() or together.is_new():
            return redirect(url_for("main.welcome"))
    return render_template(
        "login.html",
        needs_server_url=needs_server_url(),
        demo_mode=current_app.config["DEMO_MODE"],
    )


@bp.post("/logout")
def sign_out_page():
    sign_out()
    return redirect(url_for("main.sign_in_page"), 303)


@bp.post("/preferences/theme")
def theme_preference():
    """The header's switch: the scheme opposite to what's on screen. Picking
    the one the device itself uses (the page says which, when its script
    runs) clears the choice, so the page follows the device again, rather
    than pinning it there for good."""
    theme = request.form.get("theme")
    if theme not in {"light", "dark"}:
        abort(400)
    response = redirect(_safe_next(request.form.get("back")), 303)
    if request.form.get("system") == theme:
        response.delete_cookie("curatarr_theme", samesite="Lax")
    else:
        response.set_cookie("curatarr_theme", theme, max_age=31536000, samesite="Lax")
    return response


CHOICE_LABELS = {
    "first_n_episodes": "First N episodes of Season 1",
    "season_1": "All of Season 1",
    "entire_series": "Entire series (never trimmed)",
    "recommend": "Recommend only",
    "require_review": "Require review",
    "automatic": "Automatic",
    "manual_forever": "Wait for a decision",
    "auto_delete_after_notice": "Delete after the notice period",
    "oldest_unwatched_first": "Oldest unwatched first",
    "oldest_watched_nonfavorite_first": "Oldest watched non-favorites first",
    "big_shows_first": "Big unwatched shows, then finished movies",
    "weighted": "Weighted score",
    "true": "Yes",
    "false": "No",
}


WHEN_FORMATS = {
    "date": "%Y-%m-%d",
    "time": "%H:%M",
    "seconds": "%H:%M:%S",
    "datetime": "%Y-%m-%d %H:%M",
    "ago": "%Y-%m-%d %H:%M",  # local-time.js: "14h ago"
}


@bp.app_template_filter("when")
def when(value, style="datetime"):
    """A stored UTC time, shown in the viewer's time zone by <local-time>
    (static/local-time.js).

    The UTC text inside the element is what shows if scripts do not run.
    """
    moment = _as_datetime(value)
    if moment is None:
        return ""
    text = moment.strftime(WHEN_FORMATS[style]) + ("" if style == "date" else " UTC")
    return Markup(
        f'<local-time><time datetime="{moment.isoformat()}" data-style="{style}">'
        f"{text}</time></local-time>"
    )


@bp.app_template_global("alternate_poster")
def alternate_poster(media_id):
    """The other posters a title has, for pages to show in turn with the one
    Jellyfin has (<poster-flip>), as addresses separated by spaces; None when
    it has none. Those are each account's own poster and, when a custom
    poster for everyone replaced it, the original. One query a page; not
    for household accounts, which can't open the pictures."""
    from .models import CustomPoster

    flips = request.environ.get("curatarr.poster_flips")
    if flips is None:
        flips = request.environ["curatarr.poster_flips"] = {}
        user = current_user() or {}
        if (
            current_app.config["ALLOW_UNAUTHENTICATED"]
            or user.get("role") != "household"
        ):
            rows = (
                db.session.query(CustomPoster)
                .filter(
                    CustomPoster.active.is_(True),
                    CustomPoster.image_type == "Primary",
                )
                .order_by(CustomPoster.created_at)
            )
            for poster in rows:
                flips.setdefault(poster.media_identity_id, []).append(poster)
    found, urls, shown = flips.get(media_id) or [], [], set()
    for poster in found:
        if poster.jellyfin_user_id is None:
            if poster.original_path:
                urls.append(
                    url_for(
                        "main.custom_poster_original",
                        media_id=media_id,
                        kind="Primary",
                        w=240,
                    )
                )
            continue
        # Accounts given the very same picture: shown once. (Only this
        # title's files are read, and each only once while unchanged.)
        same = _file_digest(poster.image_path)
        if same not in shown:
            shown.add(same)
            urls.append(url_for("main.custom_poster_image", poster_id=poster.id, w=240))
    return " ".join(urls) if urls else None


_digests: dict = {}


def _file_digest(path):
    """A picture file's content, as a short digest, kept while it's unchanged."""
    import os

    try:
        stat = os.stat(path)
    except OSError:
        return path
    key = (path, stat.st_mtime_ns, stat.st_size)
    if key not in _digests:
        with open(path, "rb") as handle:
            _digests[key] = hashlib.blake2b(handle.read(), digest_size=12).hexdigest()
    return _digests[key]


@bp.app_template_global("how_it_got_there")
def how_it_got_there_global(candidate):
    from .lifecycle import how_it_got_there

    return how_it_got_there(candidate)


@bp.app_template_global("sized")
def sized_picture(url, sizes, width=480):
    """src, srcset and sizes for one of Curatarr's own pictures shown small
    (sized.py): <img {{ sized(url, '(max-width: 575px) 50vw, 210px') }}>."""
    from . import sized

    return sized.attrs(url, sizes, width)


@bp.app_template_filter("labelled")
def labelled(media):
    """A title with its year, "Carrie (1976)" (MediaIdentity.label); anything
    else that stands in for a title (a cached copy) by its plain name."""
    label = getattr(media, "label", None)
    return label if isinstance(label, str) else getattr(media, "title", "")


@bp.app_template_filter("commas")
def commas(value):
    """An integer count with thousands separators (e.g. 2857 -> "2,857")."""
    if value is None:
        return value
    return f"{value:,}"


@bp.app_template_filter("size")
def size_label(value):
    """Bytes as MB, GB, or TB (binary, matching Sonarr/Radarr/Jellyfin)."""
    from .policy import SIZE_UNITS, best_size_unit

    if value is None:
        return "not set"
    unit = best_size_unit(value)
    amount = value / SIZE_UNITS[unit]
    return f"{amount:.{2 if unit == 'TB' else 1 if unit == 'GB' else 0}f} {unit}"


@bp.app_template_filter("size_amount")
def size_amount(value):
    """A byte count in its best unit, trimmed for an input box (e.g. 2.5)."""
    from .policy import SIZE_UNITS, best_size_unit

    if value is None:
        return ""
    return f"{value / SIZE_UNITS[best_size_unit(value)]:.3f}".rstrip("0").rstrip(".")


@bp.app_template_filter("size_unit")
def size_unit(value):
    from .policy import best_size_unit

    return best_size_unit(value)


@bp.app_template_filter("choice_label")
def choice_label(value):
    """Readable text for stored policy values (enums and booleans)."""
    if value is None:
        return "not set"
    key = str(value).lower()
    return CHOICE_LABELS.get(key, str(value).replace("_", " "))


NAV_SECTIONS = {
    "main.overview": "home",
    "main.review": "todo",
    "main.todo_list": "todo",
    "main.review_delete_confirm": "todo",
    "main.titles": "library",
    "main.title": "library",
    "main.title_reset": "library",
    "main.show_shrink": "library",
    "main.title_latest": "library",
    "main.title_remove": "library",
    "main.free_space": "library",
    "main.shows": "library",
    "main.reset_unwatched": "library",
    "main.search": "library",
    "main.history": "history",
    "main.history_detail": "history",
    "main.watched": "history",
    "main.settings": "settings",
    "main.settings_all": "settings",
    "main.setup": "settings",
    "main.library_policy": "settings",
    "main.cleanup_preview": "settings",
    "main.operations": "settings",
    "main.more": "more",
}

# Pages where the full dry-run explanation belongs; elsewhere the header pill says it.
DRY_RUN_BANNER_PAGES = {
    "main.todo_list",
    "main.overview",
    "main.review",
    "main.review_delete_confirm",
    "main.cleanup_preview",
    "main.library_policy",
}


def _work_paused():
    if request.endpoint in (None, "static") or request.path.startswith("/api/"):
        return None
    from . import pause

    return pause.state()


@bp.post("/pause")
def pause_work():
    """Pause all of Curatarr's work for a while, to free the machine."""
    from . import pause

    hours = request.form.get("hours", "")
    if hours not in {"1", "4", "0"}:
        abort(400)
    user = (session.get("user") or {}).get("name")
    pause.pause(int(hours) or None, by=user)
    flash(
        "Paused. Running jobs stop and go back in the queue within 15 seconds, "
        "and the language model is unloaded from the graphics card.",
        "success",
    )
    return redirect(_safe_next(request.form.get("next")))


@bp.post("/resume")
def resume_work():
    from . import pause

    pause.resume()
    flash("Resumed. Queued work starts again within 15 seconds.", "success")
    return redirect(_safe_next(request.form.get("next")))


@bp.post("/jellyfin-plugin/update")
def jellyfin_plugin_update():
    """The plugin update banner's buttons."""
    from . import jellyfin_plugin

    action = request.form.get("action")
    try:
        if action == "update":
            jellyfin_plugin.update()
            flash(
                "Jellyfin downloaded the plugin update. It loads when Jellyfin "
                "restarts.",
                "success",
            )
        elif action in {"restart", "restart_idle"}:
            jellyfin_plugin.restart(when_idle=action == "restart_idle")
            flash(
                f"Jellyfin restarts once nobody's watching (after "
                f"{jellyfin_plugin.IDLE_MINUTES} quiet minutes) and loads the update."
                if action == "restart_idle"
                else "Jellyfin is restarting to load the update; it's back in "
                "a minute or so.",
                "success",
            )
        elif action == "cancel_idle":
            jellyfin_plugin.cancel_idle_restart()
            flash("Jellyfin won't be restarted by Curatarr.", "success")
        else:
            abort(400)
    except IntegrationError as exc:
        flash(f"Jellyfin couldn't do that: {exc}", "danger")
    return redirect(_safe_next(request.form.get("next")))


def action_name(action):
    """What a history entry did, in words. Cleanup of a series never deletes
    the show: it removes the later episodes and keeps the first ones."""
    if action.action_type in {"delete_media", "would_delete"}:
        media = (
            db.session.get(MediaIdentity, action.media_identity_id)
            if action.media_identity_id
            else None
        )
        series = media is not None and media.media_type == "series"
        candidate = (
            db.session.get(PurgeCandidate, action.candidate_id)
            if series and action.candidate_id
            else None
        )
        if candidate is not None and candidate.target_part_ids:
            return (
                "Would have deleted episodes"
                if action.action_type == "would_delete"
                else "Episodes deleted"
            )
        if action.action_type == "would_delete":
            return "Would have reset" if series else "Would have deleted"
        return "Reset to first episodes" if series else "Deleted"
    return (
        ACTION_WORDS.get(action.action_type)
        or action.action_type.replace("_", " ").title()
    )


ACTION_WORDS = {
    "copy_picked": "Copy picked",
    "copy_arrived": "Picked copy in place",
    "download_discarded": "Leftover download deleted",
    "import_list_switched": "Import list turned on or off",
    "download_cancelled": "Download cancelled",
    "stopped_looking": "Stopped looking",
    "download_replaced": "Asked for a different copy",
    "show_added": "Show added",
    "film_added": "Film added",
    "keep_latest_changed": "Keep only the latest episodes",
    "candidate_created": "Suggested for cleanup",
    "leaving_soon_applied": "Leaving Soon poster put on",
    "leaving_soon_removed": "Leaving Soon poster taken off",
    "sonarr_season_search": "Episodes requested",
    "auto_fix_started": "Searched automatically",
    "auto_fix_gave_up": "Couldn't be fixed; stopped trying",
    "shrunk": "Shrunk to a smaller copy",
    "season_shrunk": "Shrunk to smaller copies",
    "shrink_asked": "Smaller copies asked for",
    "movie_folder_check": "Folder left behind",
    "seasonal_returned": "Brought back for its season",
    "compat_audio_added": "Added TV-friendly audio",
    "finished_at_credits": "Marked watched at the credits",
    "custom_poster_applied": "Custom poster put on",
    "custom_poster_restored": "Original poster restored",
    "custom_pictures_retired": "Custom pictures of a deleted title removed",
    "jellyfin_plugin_updated": "Jellyfin plugin updated",
    "flag_leave_after_watched_set": "Leave after watched",
    "flag_leave_after_watched_cleared": "Leave after watched ended",
    "flag_never_compress_set": "Never compress",
    "flag_never_compress_cleared": "Never compress cleared",
    "protected_file_changed": "A Never compress file changed",
    "cleanup_held_for_compression": "Cleanup held for compression",
}


STATE_WORDS = {
    "PENDING": "Queued",
    "RUNNING": "Under way",
    "SUCCEEDED": "Done",
    "DRY_RUN": "Deleting is off",
    "FAILED_RETRYABLE": "Trying again",
    "FAILED_FINAL": "Failed",
    "UNKNOWN_RECONCILE": "Checking",
    "CANCELLED": "Cancelled",
}


def state_name(state):
    """How a history entry ended, in words."""
    return STATE_WORDS.get(state) or (state or "").replace("_", " ").capitalize()


def _nav_section():
    """Which top-level navigation entry the current page belongs to."""
    if request.endpoint == "main.rules":
        return "settings"
    return NAV_SECTIONS.get(request.endpoint)


@bp.app_context_processor
def template_values():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)
    signed_in_user = session.get("user")
    is_admin = current_app.config["ALLOW_UNAUTHENTICATED"] or bool(
        signed_in_user and signed_in_user.get("role", "admin") == "admin"
    )
    return {
        "csrf_token": session["csrf_token"],
        "nav_section": _nav_section(),
        "dry_run_split": dry_run_by_library(),
        "signed_in_user": signed_in_user,
        "is_admin": is_admin,
        "icon": icons.icon,
        "jellyfin_link": jellyfin_links.link,
        "jellyfin_link_for": jellyfin_links.link_for,
        "action_name": action_name,
        "state_name": state_name,
        "better_copy_status": better_copy.status,
        "better_copy_checked": better_copy.checked_at,
        "jellyfin_part_link": jellyfin_links.part_link,
        "jellyfin_url": jellyfin_links.item_url,
        "work_paused": _work_paused() if is_admin else None,
        "plugin_notice": _plugin_notice() if is_admin else None,
        "dry_run_banner": request.endpoint in DRY_RUN_BANNER_PAGES
        or (
            request.endpoint == "main.rules"
            and (request.view_args or {}).get("section") == "retention"
        ),
        "nav_counts": _nav_counts(signed_in_user, is_admin),
        # light or dark when someone picked one; None follows the device
        "theme": request.cookies.get("curatarr_theme")
        if request.cookies.get("curatarr_theme") in {"light", "dark"}
        else None,
    }


def _compression_settings():
    from . import compression

    return {
        "options": compression.settings(),
        "signal": compression.signal(),
        "holding": compression.holding(),
    }


def _plugin_notice():
    if request.endpoint in (None, "static") or request.path.startswith("/api/"):
        return None
    from sqlalchemy.exc import OperationalError

    from . import jellyfin_plugin

    try:
        return jellyfin_plugin.notice()
    except OperationalError:
        return None


def _nav_counts(signed_in_user, is_admin) -> dict:
    """The menu's To do number ("todo") and its filters' (todo.counts)."""
    if not (signed_in_user or current_app.config["ALLOW_UNAUTHENTICATED"]):
        return {}
    if request.endpoint in (None, "static", "main.title_late") or (
        request.path.startswith("/api/")
    ):
        return {}  # no menu there
    counts = todo.counts() if is_admin else {"space": todo.decisions()}
    return {**counts, "todo": todo.total(counts)}


@bp.after_app_request
def recount_after_changes(response):
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        todo.forget()
    return response


def _dry_run_status():
    """True only when no library can delete (every library in dry run)."""
    return not dry_run_by_library()["deleting"]


def _status():
    return operational_status(demo_mode=current_app.config["DEMO_MODE"])


@bp.get("/health")
def health():
    try:
        db.session.execute(db.select(func.count()).select_from(Library)).scalar()
        database = "healthy"
    except Exception:
        current_app.logger.exception("Database health check failed")
        database = "unhealthy"
    if database != "healthy":
        return jsonify(
            {
                "application": "healthy",
                "database": database,
                "integrations": "unknown",
                "scheduler": "unknown",
            }
        ), 503
    from .services import _as_datetime

    last_heartbeat = _as_datetime(setting("worker_heartbeat_at"))
    worker = (
        "healthy"
        if last_heartbeat and (utcnow() - last_heartbeat).total_seconds() < 60
        else "offline"
    )
    if worker == "offline" and reconciliation_state()["state"] == "running":
        # The heartbeat is written between cycles; a long reconciliation is busy.
        worker = "busy"
    result = {
        "application": "healthy",
        "database": database,
        "integrations": _status()["integrations"],
        "scheduler": worker,
    }
    return jsonify(result), 200 if database == "healthy" else 503


@bp.get("/api/v1/transcripts/search")
def api_transcript_search():
    """Episodes by what's said in them (read-only): ?q=words&limit=10."""
    from .enrichment import search_transcripts

    query = (request.args.get("q") or "").strip()[:200]
    try:
        limit = max(1, min(int(request.args.get("limit", 10)), 50))
    except ValueError:
        limit = 10
    results = search_transcripts(query, limit) if query else []
    for row in results:
        row.pop("marked", None)  # the page's highlighting; plain lines suffice here
    return jsonify({"query": query, "results": results})


@bp.get("/api/v1/identity-flags")
def api_identity_flags():
    """Episodes whose transcript fits another episode (read-only)."""
    from .enrichment import identity_flags_api

    return jsonify({"flags": identity_flags_api()})


@bp.get("/api/v1/problems/misfiled")
def api_misfiled():
    """Episodes Sonarr seems to have filed under the wrong episode that need a
    person (read-only): the ones Curatarr fixes itself, or that were dismissed,
    aren't listed."""
    from . import misfiled

    return jsonify(
        {
            "url": url_for("main.chapter_problems", _external=True) + "#misfiled",
            "episodes": [
                {
                    "series": row["series_title"],
                    "filed_as": row["from_code"],
                    "looks_like": row.get("to_code"),
                    "evidence": row["evidence"],
                }
                for row in misfiled.needing_a_person()
            ],
        }
    )


@bp.get("/api/v1/status")
def api_status():
    return jsonify(_status())


@bp.get("/api/v1/metrics")
def api_metrics():
    return jsonify(metrics_summary())


@bp.get("/api/v1/libraries")
def api_libraries():
    return jsonify(
        [
            {
                "id": row.id,
                "name": row.name,
                "media_type": row.media_type,
                "size_bytes": row.last_size_bytes,
                "enabled": row.enabled,
            }
            for row in db.session.query(Library).all()
        ]
    )


@bp.get("/api/v1/review/summary")
def api_review_summary():
    return jsonify(
        {
            "review": _status()["review_count"],
            "leaving_soon": _status()["leaving_soon_count"],
        }
    )


@bp.get("/api/v1/history")
def api_history():
    """Newest first. ``type`` and ``exclude`` (repeatable) filter by action type."""
    limit = min(max(request.args.get("limit", 50, type=int), 1), 200)
    query = db.session.query(LifecycleAction)
    if request.args.getlist("type"):
        query = query.filter(
            LifecycleAction.action_type.in_(request.args.getlist("type"))
        )
    if request.args.getlist("exclude"):
        query = query.filter(
            LifecycleAction.action_type.notin_(request.args.getlist("exclude"))
        )
    rows = query.order_by(LifecycleAction.created_at.desc()).limit(limit).all()
    ids = {row.media_identity_id for row in rows if row.media_identity_id}
    media = {
        item.id: item
        for item in db.session.query(MediaIdentity).filter(MediaIdentity.id.in_(ids))
    }
    libraries = {row.id: row.name for row in db.session.query(Library)}

    def describe(row):
        item = media.get(row.media_identity_id)
        return {
            "id": row.id,
            "type": row.action_type,
            "label": row.action_type.replace("_", " ").capitalize(),
            "state": row.state,
            "reason": row.reason_text,
            "created_at": _as_datetime(row.created_at).isoformat(),
            "completed_at": (
                _as_datetime(row.completed_at).isoformat() if row.completed_at else None
            ),
            "title": item.title if item else None,
            "media_type": item.media_type if item else None,
            "library": libraries.get(item.library_id) if item else None,
            "jellyfin_item_id": item.jellyfin_id if item else None,
            # Paths on this Curatarr server; join them to its address.
            "path": url_for("main.history_detail", action_id=row.id),
            "title_path": url_for("main.title", media_id=item.id) if item else None,
        }

    return jsonify([describe(row) for row in rows])


@bp.get("/")
def overview():
    setup_incomplete = not current_app.config["DEMO_MODE"] and any(
        not step["done"] and not step.get("optional") for step in setup_progress()
    )
    status = _status()
    data = overview_data()
    admin = current_app.config["ALLOW_UNAUTHENTICATED"] or (
        (session.get("user") or {}).get("role", "admin") == "admin"
    )
    return render_template(
        "overview.html",
        status=status,
        metrics=metrics_summary(),
        reconciliation=reconciliation_state(),
        setup_incomplete=setup_incomplete,
        demo_mode=current_app.config["DEMO_MODE"],
        needs=_needs_you(status, setup_incomplete, admin),
        care=_library_care() if admin else None,
        handled=_handled_summary() if admin else None,
        leaving=_leaving_summary(),
        recently_watched=recent.watched(),
        recently_added=recent.added(),
        **data,
    )


LEAVING_SHOWN = 8  # posters under Home's Leaving soon


def _leaving_summary():
    """How many titles are Leaving Soon, how much they free, the first date,
    and the next few to go."""
    leaving = (
        db.session.query(PurgeCandidate)
        .filter(PurgeCandidate.state == "LEAVING_SOON")
        .order_by(PurgeCandidate.scheduled_delete_at.is_(None))
        .order_by(PurgeCandidate.scheduled_delete_at)
        .all()
    )
    if not leaving:
        return None
    dates = [c.scheduled_delete_at for c in leaving if c.scheduled_delete_at]
    return {
        "count": len(leaving),
        "bytes": sum(c.reclaimable_bytes or 0 for c in leaving),
        "first": min(dates) if dates else None,
        "next": leaving[:LEAVING_SHOWN],
    }


def _handled_summary():
    from . import autofix

    return autofix.summary()


NEEDS_SHOWN = 4  # of each kind of problem listed individually on Home


def _needs_you(status, setup_incomplete, admin) -> list[dict]:
    """Everything waiting on someone, newest decisions first, for Home."""
    # Leaving Soon titles are decided (they go unless someone watches): they
    # get a line of their own under the list (_leaving_summary), not a row here.
    needs = []
    if status["review_count"]:
        needs.append(
            {
                "icon": "review",
                "title": f"{status['review_count']} title"
                + ("s" if status["review_count"] != 1 else "")
                + " waiting for a decision",
                "detail": "Keep, snooze or approve cleanup",
                "href": url_for("main.todo_list", show="space"),
            }
        )
    if not admin:
        return needs
    if setup_incomplete:
        needs.insert(
            0,
            {
                "icon": "tools",
                "tone": "accent",
                "title": "Continue setup",
                "detail": "Connect Jellyfin, Sonarr and Radarr, then discover",
                # Someone just starting is taken through it a question at a time.
                "href": url_for(
                    "main.setup"
                    if configured("sonarr") or configured("radarr")
                    else "main.guided_start"
                ),
            },
        )
    # Not set up is the setup checklist's business (and Sonarr or Radarr may be
    # left out on purpose); this is for ones that stopped answering.
    unhealthy = [
        k
        for k, v in status["integrations"].items()
        if v not in ("healthy", "unconfigured")
    ]
    if unhealthy:
        needs.insert(
            0,
            {
                "icon": "settings",
                "tone": "danger",
                "title": ", ".join(k.title() for k in unhealthy)
                + (" isn't" if len(unhealthy) == 1 else " aren't")
                + " responding",
                "detail": " · ".join(
                    f"{k.title()}: {status['integrations'][k]}" for k in unhealthy
                )
                + ". Check the connection in Settings → Connections",
                "href": url_for("main.settings"),
            },
        )
    from . import artwork_jobs

    pictures = artwork_jobs.overview()["review"]
    if pictures:
        needs.append(
            {
                "icon": "review",
                "title": f"{pictures} new picture"
                + ("s" if pictures != 1 else "")
                + " to review",
                "detail": "Posters and backdrops Curatarr made: approve or turn down",
                "href": url_for("main.artwork_review"),
            }
        )
    from . import better_copy
    from .enrichment import file_label, maintenance_failed_count

    for state in todo.dubs()[:NEEDS_SHOWN]:
        needs.append(
            {
                "icon": "audio",
                "tone": "warning",
                "title": file_label(state),
                "detail": "No English audio: replace it with another release?",
                "dub": state.id,
                "jellyfin_media": state.media.id,
                "replace_status": better_copy.status(state, "dub"),
                "checked_at": better_copy.checked_at(state, "dub"),
                "href": url_for("main.todo_list", show="language"),
            }
        )
    from . import filecheck_jobs

    for state in todo.files()[:NEEDS_SHOWN]:
        needs.append(
            {
                "icon": "subtitles"
                if (state.file_check.get("subtitles") or {}).get("verdict") == "burned"
                else "tools",
                "tone": "warning",
                "title": file_label(state),
                "detail": filecheck_jobs.describe(state.file_check)[0] + ".",
                "problem": state.id,
                "jellyfin_media": state.media.id,
                "replace_status": better_copy.status(state, "file"),
                "checked_at": better_copy.checked_at(state, "file"),
                "href": url_for("main.todo_list", show="files"),
            }
        )
    for row in todo.wrong_versions()[:NEEDS_SHOWN]:
        needs.append(
            {
                "icon": "tools",
                "tone": "danger",
                "title": row["media"].label,
                "detail": "Looks like another show with the same name: "
                + "; ".join(row["evidence"])
                + ".",
                "wrong_version": row["media"].id,
                "replace_status": row["status"],
                "checked_at": row["checked_at"],
                "href": url_for("main.todo_list", show="episodes"),
            }
        )
    for row in todo.missing_episodes()[:NEEDS_SHOWN]:
        needs.append(
            {
                "icon": "tools",
                "tone": "warning",
                "title": row["media"].label,
                "detail": f"Missing {row['codes']}, which it always keeps.",
                "missing_show": row["media"].id,
                "search_state": row["state"],
                "searched": row["searched"],
                "href": url_for("main.todo_list", show="episodes"),
            }
        )
    from . import misfiled

    shows = {}
    for row in misfiled.needing_a_person():
        shows.setdefault(row["series_title"], []).append(row)
    for title, rows_ in list(shows.items())[:NEEDS_SHOWN]:
        codes = ", ".join(r["from_code"] for r in rows_)
        needs.append(
            {
                "icon": "tools",
                "tone": "warning",
                "title": title,
                "detail": f"{codes} {'has a file' if len(rows_) == 1 else 'have files'} "
                "named as another episode."
                if all(r.get("by") == "name" for r in rows_)
                else f"{codes} look{'s' if len(rows_) == 1 else ''} filed under "
                "the wrong episode in Sonarr.",
                "jellyfin_media": rows_[0]["media"].id if rows_[0]["media"] else None,
                "href": url_for("main.todo_list", show="episodes") + "#misfiled",
            }
        )
    from .enrichment import identity_issues

    for state in identity_issues()[:NEEDS_SHOWN]:
        issue = state.identity_issue
        needs.append(
            {
                "icon": "audio" if issue.get("kind") == "audio" else "tools",
                "tone": "warning",
                "title": file_label(state),
                "detail": f"Plays in {issue.get('language')} by default, not English."
                if issue.get("kind") == "audio"
                else f"Filed as E{issue.get('filed_as'):02}, but sounds like "
                f"E{issue.get('fits'):02}. Check it in Sonarr.",
                "identity": state.id,
                "fix_audio": issue.get("kind") == "audio"
                and bool(issue.get("english_track")),
                "jellyfin_media": state.media.id,
                "href": url_for(
                    "main.todo_list",
                    show="language" if issue.get("kind") == "audio" else "episodes",
                ),
            }
        )
    from . import failed_downloads, playback_trouble

    stuck = failed_downloads.count()
    if stuck:
        needs.append(
            {
                "icon": "files",
                "tone": "warning",
                "title": f"{stuck} download{'s' if stuck != 1 else ''} didn't import",
                "detail": "Finished, but stuck in Sonarr or Radarr",
                "href": url_for("main.todo_list", show="files") + "#failed-downloads",
            }
        )
    troubled = playback_trouble.count()
    if troubled:
        needs.append(
            {
                "icon": "tools",
                "tone": "warning",
                "title": f"{troubled} file{'s' if troubled != 1 else ''} "
                "someone had trouble playing",
                "detail": "Started, then stopped again and again",
                "href": url_for("main.todo_list", show="files"),
            }
        )
    from . import default_audio, seek_repair

    for rows_, column, text, kind in (
        (
            default_audio.found_rows(),
            "default_audio",
            "play a commentary or another language first",
            "language",
        ),
        (
            seek_repair.found_rows(),
            "seek_layout",
            "can't be skipped through on a Roku",
            "files",
        ),
    ):
        asked = [s for s in rows_ if not (getattr(s, column) or {}).get("approved")]
        if asked:
            needs.append(
                {
                    "icon": "audio" if kind == "language" else "skip",
                    "tone": "warning",
                    "title": f"{len(asked)} file{'s' if len(asked) != 1 else ''} "
                    + (text.replace("play ", "plays ", 1) if len(asked) == 1 else text),
                    "detail": "One button fixes them all",
                    "href": url_for("main.todo_list", show=kind)
                    + "#found-"
                    + f"{'audio' if kind == 'language' else 'seek'}",
                }
            )
    failed = maintenance_failed_count()
    if failed:
        needs.append(
            {
                "icon": "chapters",
                "tone": "danger",
                "title": f"{failed} chapter job"
                + ("s" if failed != 1 else "")
                + " failed",
                "detail": "See why on Care → Progress",
                "href": url_for("main.chapter_maintenance") + "#failed",
            }
        )
    return needs


def _library_care() -> dict | None:
    """Coverage and what's running, for Home's Library care card."""
    from .enrichment import job_activity, maintenance_summary

    summary = maintenance_summary()
    if not summary["scanned"]:
        return None
    from . import compat_audio, default_audio, seek_repair, subtitle_tracks
    from .enrichment import chapter_quality_progress

    return {
        "summary": summary,
        "activity": job_activity(),
        "quality": chapter_quality_progress(),
        "compat": compat_audio.progress(),
        "english": default_audio.progress(),
        "seek": seek_repair.progress(),
        "subtitle_tracks": subtitle_tracks.progress(),
    }


@bp.get("/overview/reconcile-status")
def reconcile_status_line():
    """Home's reconciliation line alone, for it to update in place."""
    return render_template("_reconcile_status.html", r=reconciliation_state())


@bp.get("/operations")
def operations():
    return render_template(
        "operations.html",
        metrics=metrics_summary(),
        reconciliation=reconciliation_state(),
        status=_status(),
        **overview_data(),
    )


@bp.get("/setup")
def setup():
    return render_template(
        "setup.html",
        steps=setup_progress(),
        destructive=dry_run_by_library()["deleting"],
        libraries=db.session.query(Library).order_by(Library.name).all(),
    )


@bp.post("/libraries/<library_id>/ignore")
def library_ignore(library_id):
    """Ignore a Jellyfin library entirely, or take it back (Setup)."""
    from . import ignored

    library = db.session.get(Library, library_id)
    if not library:
        abort(404)
    if (library.managed or library.media_type == "collections") and library.enabled:
        abort(400)  # a Sonarr or Radarr library's titles are Curatarr's to keep
    library.enabled = request.form.get("ignore") != "1"
    db.session.commit()
    ignored.forget()
    audit(
        "library_ignored" if not library.enabled else "library_included",
        None,
        f"{library.name}: "
        + ("ignored by Curatarr." if not library.enabled else "included again."),
        f"library-ignore:{library.id}:{utcnow().isoformat()}",
    )
    flash(
        f"{library.name} is "
        + ("ignored." if not library.enabled else "included again."),
        "success",
    )
    return redirect(url_for("main.setup") + "#libraries")


@bp.post("/demo/simulate")
def demo_simulate():
    if not current_app.config["DEMO_MODE"]:
        abort(404)
    from .demo import simulate

    choice = request.form.get("choice", "")
    try:
        simulate(choice)
    except ValueError:
        abort(400)
    flash(f"Simulated: {choice.replace('_', ' ')}", "success")
    return redirect(url_for("main.overview"))


@bp.get("/settings/all")
def settings_all():
    """Settings' front page: every setting, found by name."""
    from . import settings_index

    pages = settings_index.pages()
    query = request.args.get("q", "").strip()
    if query:
        pages = settings_index.find(pages, query)
    return render_template("settings_all.html", pages=pages, query=query)


@bp.route("/settings", methods=["GET", "POST"])
def settings():
    if request.method == "POST":
        kind = request.form.get("kind")
        try:
            if kind in CLIENTS:
                save_integration(
                    kind, request.form.get("base_url"), request.form.get("api_key")
                )
                flash(f"{kind.title()} connected", "success")
            elif kind == "webhook":
                from . import jellyfin_plugin

                own = (request.form.get("webhook_token") or "").strip()
                token = rotate_webhook_token(own or None)
                jellyfin_plugin.configure()  # the plugin sends the token too
                if own:
                    flash("Webhook token saved.", "success")
                else:
                    # Shown once on the next page; redirecting means a reload
                    # can never resubmit the form and create another token.
                    session["new_webhook_token"] = token
            elif kind == "plugin_setup":
                from . import jellyfin_plugin

                outcome = jellyfin_plugin.set_up(
                    _plugin_addresses(), restart=request.form.get("restart") == "1"
                )
                flash(PLUGIN_OUTCOMES[outcome], "success")
            elif kind == "plugin_address":
                from . import jellyfin_plugin

                jellyfin_plugin.set_address(request.form.get("curatarr_url"))
                flash("The plugin reaches Curatarr at that address now.", "success")
            elif kind == "api_key":
                session["new_api_key"] = rotate_api_key()
            elif kind == "api_key_revoke":
                revoke_api_key()
                flash("API key revoked; tools using it can no longer read.", "success")
            elif kind == "scheduler":
                try:
                    minutes = int(request.form.get("interval_minutes", ""))
                except ValueError:
                    minutes = None
                save_reconcile_interval(minutes)
                flash("Reconciliation interval saved", "success")
            elif kind == "never_compress":
                flags.save_settings(
                    request.form.get("favourites") == "on", request.form.get("file")
                )
                flash("Never compress saved.", "success")
            elif kind == "compression_first":
                from . import compression

                compression.save_settings(
                    request.form.get("enabled") == "on",
                    request.form.get("file"),
                    request.form.get("stale_hours"),
                )
                flash("Compression first saved.", "success")
            elif kind == "never_compress_dismiss":
                flags.dismiss_changed()
            elif kind == "plugin_auto_update":
                from . import jellyfin_plugin

                on = request.form.get("auto_update") == "on"
                jellyfin_plugin.set_auto_update(on)
                flash(
                    "Plugin updates install by themselves; Jellyfin restarts to "
                    "load them once nobody's watching."
                    if on
                    else "Plugin updates wait for you, in the banner.",
                    "success",
                )
            elif kind == "hidden_accounts":
                from .services import save_hidden_accounts

                save_hidden_accounts(request.form.get("hidden_accounts"))
                flash("Hidden accounts saved.", "success")
            elif kind == "household":
                from .services import client as integration_client

                users = integration_client("jellyfin").users()
                if not isinstance(users, list):
                    raise TypeError("Jellyfin did not return a user list.")
                eligible = {
                    str(user["Id"])
                    for user in users
                    if isinstance(user, dict)
                    and user.get("Id")
                    and isinstance(user.get("Policy"), dict)
                    and not user["Policy"].get("IsAdministrator")
                    and not user["Policy"].get("IsDisabled")
                }
                selected = set(request.form.getlist("user_id"))
                if not selected <= eligible:
                    raise ValueError("Select only enabled Jellyfin household users.")
                set_setting("household_user_ids", sorted(selected))
                flash("Household access saved", "success")
        except (ValueError, TypeError, IntegrationError) as exc:
            db.session.rollback()
            flash(str(exc), "danger")
        return redirect(url_for("main.settings"))
    new_token = session.pop("new_webhook_token", None)
    if new_token is None and setting("webhook_token") is None:
        new_token = rotate_webhook_token()
    from .services import client as integration_client

    try:
        users = integration_client("jellyfin").users()
        if not isinstance(users, list):
            raise TypeError("Jellyfin did not return a user list.")
        left_out = left_out_user_ids()
        household_users = [
            user
            for user in users
            if isinstance(user, dict)
            and str(user.get("Id")) not in left_out
            and isinstance(user.get("Policy"), dict)
            and not user["Policy"].get("IsAdministrator")
            and not user["Policy"].get("IsDisabled")
        ]
        household_error = None
    except (IntegrationError, TypeError) as exc:
        household_users, household_error = [], str(exc)
    return render_template(
        "settings.html",
        new_token=new_token,
        new_api_key=session.pop("new_api_key", None),
        api_key_present=bool(setting("api_key_sha256")),
        household_users=household_users,
        hidden_accounts=hidden_accounts(),
        never_compress=flags.settings(),
        never_compress_count=len(flags.protected_paths()),
        never_compress_changed=flags.changed_files(),
        compression=_compression_settings(),
        hidden_account_names=sorted(
            (setting("jellyfin_user_names", {}) or {}).get(i, "an account")
            for i in setting("jellyfin_hidden_user_ids", []) or []
        ),
        household_allowed=household_user_ids(),
        household_error=household_error,
        plugin=_plugin_view(),
        **settings_view(),
    )


PLUGIN_OUTCOMES = {
    "connected": "Done: deletes in Jellyfin go through Curatarr now.",
    "unconnected": "The plugin is installed, but Jellyfin couldn't reach Curatarr "
    "at any address tried. Enter the address below.",
    "restarting": "Jellyfin is installing the plugin and restarting. Curatarr "
    "sets it up as soon as Jellyfin is back, in a minute or so.",
    "installed": "Jellyfin installed the plugin. Restart Jellyfin when it suits "
    "you; Curatarr sets the plugin up as soon as it's back.",
}


def _plugin_addresses():
    """Where Jellyfin might reach Curatarr: as this browser does, and locally
    (each is tried through the plugin, from Jellyfin's side)."""
    import socket
    from urllib.parse import urlsplit

    here = request.host_url.rstrip("/")
    port = urlsplit(here).port or 8787
    return [
        here,
        f"http://127.0.0.1:{port}",
        f"http://{socket.gethostname()}:{port}",
    ]


def _plugin_view():
    from . import jellyfin_plugin

    view = jellyfin_plugin.status()
    view["suggested_url"] = view.get("curatarr_url") or request.host_url.rstrip("/")
    if view["state"] in {"not_installed", "restart"}:
        view["watching"] = jellyfin_plugin.watching()
    return view


def _queue_reconciliation():
    if not integrations_ready():
        flash(
            "Add the Jellyfin, Sonarr, and Radarr API keys in Settings first.",
            "warning",
        )
    else:
        request_reconciliation()
        flash(
            "Discovery and reconciliation queued. The background worker starts within "
            "15 seconds and a large library can take a few minutes; the status above "
            "updates automatically.",
            "success",
        )
    return redirect(url_for("main.overview"))


@bp.post("/discover")
def discover_route():
    if not current_app.config["DEMO_MODE"]:
        return _queue_reconciliation()
    from .demo import seed_demo

    count = 3 if seed_demo() else 0
    flash(f"Discovered {count} Jellyfin libraries", "success")
    return redirect(url_for("main.overview"))


@bp.post("/reconcile")
def reconcile_route():
    if not current_app.config["DEMO_MODE"]:
        return _queue_reconciliation()
    process_pending_events()
    from .artwork import reconcile_artwork
    from .lifecycle import expire_snoozes

    expire_snoozes()
    count = evaluate_retention()
    reconcile_artwork()
    flash(f"Reconciliation created {count} candidates", "success")
    return redirect(url_for("main.overview"))


@bp.route("/api/v1/webhook/jellyfin", methods=["POST"])
def webhook():
    # The Jellyfin Webhook plugin does not always label its body as JSON, so parse
    # it regardless; the shared token was already checked in guard_request.
    payload = request.get_json(force=True, silent=True)
    if not isinstance(payload, dict):
        record_webhook("rejected", reason="The body was not a JSON object")
        abort(400)
    try:
        event, created = ingest_event(payload)
    except RoutineWebhookEvent as exc:
        # Expected every few seconds during playback; not worth a warning.
        return jsonify({"accepted": False, "ignored": str(exc)}), 202
    except UnsupportedWebhookEvent as exc:
        # Acknowledge so the plugin does not report errors for extra types.
        record_webhook("ignored", reason=str(exc))
        return jsonify({"accepted": False, "ignored": str(exc)}), 202
    except (ValueError, TypeError) as exc:
        record_webhook("rejected", reason=str(exc))
        abort(400)
    record_webhook("accepted", event=event)
    return jsonify({"event_id": event.id, "accepted": created}), 202


@bp.route("/api/v1/jellyfin/delete", methods=["POST"])
def jellyfin_delete():
    """The Curatarr plugin for Jellyfin asks before Jellyfin deletes a title
    (token checked in guard_request)."""
    from . import jellyfin_delete as deletes

    payload = request.get_json(force=True, silent=True)
    if not isinstance(payload, dict):
        abort(400)
    if payload.get("check"):
        return jsonify({"ok": True})  # the plugin's Test button: address and token work
    status, body = deletes.handle(
        payload.get("itemId"), payload.get("userName"), payload.get("mode")
    )
    if body.get("result") in {"leaving_soon", "deleting"}:
        from .artwork import reconcile_artwork

        reconcile_artwork()  # badge the poster now, not on the next worker pass
    return jsonify(body), status


@bp.get("/todo")
def todo_list():
    """Everything that waits for a person, or one kind of it (?show=)."""
    show = request.args.get("show", "")
    if show not in ("", *todo.KINDS):
        abort(404)
    if not _admin_here():
        show = "space"  # all the household is asked about
    return render_todo((show,) if show else todo.KINDS, show)


@bp.get("/review")
def review():
    """To do's titles waiting for a decision, at their first address."""
    return render_todo(("space",), "space")


def _admin_here() -> bool:
    return current_app.config["ALLOW_UNAUTHENTICATED"] or (
        (session.get("user") or {}).get("role", "admin") == "admin"
    )


def render_todo(kinds, show):
    """To do with these kinds on it; `show` is the filter picked ("": all,
    None: a page's old address, which held several). Only what's shown is
    looked up."""
    from . import (
        autofix,
        default_audio,
        dub_jobs,
        failed_downloads,
        filecheck_jobs,
        misfiled,
        missing_keep,
        playback_trouble,
        seek_repair,
        wrong_version,
    )
    from .dubs import name as language
    from .enrichment import file_label, identity_check_enabled, identity_issues

    page = {"kinds": kinds, "show": show, "rows": [], "checks": []}
    if "space" in kinds:
        page["rows"] = review_rows()
    if "files" in kinds:
        downloads, errors = failed_downloads.review()
        page |= {
            "failed_downloads": downloads,
            "download_errors": errors,
            "found": filecheck_jobs.review(),
            "playback_trouble": playback_trouble.rows(),
            "playback_patterns": playback_trouble.patterns(),
            "seek_found": seek_repair.found_rows(),
        }
        page["checks"].append(
            ("files", filecheck_jobs.enabled(), "Check files for problems")
        )
    if "language" in kinds:
        page |= {"dubs": dub_jobs.review(), "audio_found": default_audio.found_rows()}
        page["checks"].append(
            ("language", dub_jobs.enabled(), "Check English dubs of foreign films")
        )
    if "language" in kinds or "episodes" in kinds:
        page["identity"] = identity_issues()
    if "episodes" in kinds:
        shifted = misfiled.rows()
        page |= {
            "misfiled": [row for row in shifted if row["plan"] != "wait"],
            "misfiled_waiting": [row for row in shifted if row["plan"] == "wait"],
            "misfiled_auto": autofix.automatic("misfiled"),
            "missing_shows": missing_keep.rows(),
            "wrong_shows": wrong_version.rows(),
        }
        page["checks"].append(
            (
                "episodes",
                identity_check_enabled(),
                "Check episodes against their summaries",
            )
        )
    counts = todo.counts() if _admin_here() else {"space": todo.decisions()}
    return render_template(
        "todo.html",
        waiting=todo.total(counts, kinds),
        describe=filecheck_jobs.describe,
        file_label=file_label,
        language=language,
        **page,
    )


@bp.get("/review/<candidate_id>/delete")
def review_delete_confirm(candidate_id):
    candidate = db.session.get(PurgeCandidate, candidate_id)
    if not candidate or candidate.state not in {
        "REVIEW",
        "LAST_CALL",
        "LEAVING_SOON",
        "SNOOZED",
    }:
        abort(404)
    return render_template("review_delete_confirm.html", candidate=candidate)


@bp.get("/shows")
def shows():
    """The old Shows by size page: Library's space view, largest first."""
    return redirect(
        url_for(
            "main.titles",
            view="space",
            type="series",
            sort="disk",
            library=request.args.get("library") or None,
        )
    )


@bp.get("/free-space")
def free_space():
    """The old Free up space page: Library's space view."""
    args = request.args
    if not any(name in args for name in ("type", "watched", "sort", "library")):
        return redirect(url_for("main.titles", view="space"))
    watched = args.get("watched") or "any"
    who = watched.removeprefix("user:") if watched.startswith("user:") else None
    kind = args.get("type")
    return redirect(
        url_for(
            "main.titles",
            view="space",
            type=kind if kind in {"movie", "series"} else "",
            show="played"
            if who or watched == "watched"
            else "unwatched"
            if watched == "unwatched"
            else None,
            who=who,
            sort={"added": "oldest"}.get(args.get("sort"), args.get("sort")) or None,
            library=args.get("library") or None,
        )
    )


def _held_note(found):
    if found["request"]:
        who = found["request"].get("user") or "Someone"
        return f"{who} requested it and hasn't watched it yet"
    return f"Held for {found['season']} season"


@bp.post("/titles/never-remove")
def titles_never_remove():
    """Library: keep every ticked title for good (Never Purge)."""
    from .services import save_title_override

    ids = request.form.getlist("media_id")
    media_rows = [m for m in (db.session.get(MediaIdentity, i) for i in ids) if m]
    for media in media_rows:
        save_title_override(media, {"never_purge": "true"})
    if media_rows:
        n = len(media_rows)
        flash(
            f"{n} title{'' if n == 1 else 's'} will never be removed. "
            f"To undo that, open {'its' if n == 1 else 'a title’s'} page.",
            "success",
        )
    else:
        flash("Tick the titles first.", "warning")
    back = request.form.get("back") or url_for("main.titles")
    return redirect(_safe_next(back))


@bp.post("/free-space/leaving-soon")
def free_space_mark():
    from .artwork import reconcile_artwork
    from .lifecycle import request_removals

    ids = request.form.getlist("media_id")
    media_rows = [m for m in (db.session.get(MediaIdentity, i) for i in ids) if m]
    back = request.form.get("back") or url_for("main.titles", view="space")
    if not media_rows:
        flash("Tick the titles to mark Leaving Soon first.", "warning")
        return redirect(_safe_next(back))
    marked, failed = request_removals(media_rows, where="Library")
    if marked:
        for candidate in marked:
            reconcile_artwork(candidate.media_identity_id)
        freed = sum(c.reclaimable_bytes or 0 for c in marked)
        first = min(c.scheduled_delete_at for c in marked)
        flash(
            f"Marked {len(marked)} title{'' if len(marked) == 1 else 's'} Leaving Soon "
            f"({size_label(freed)}). Their posters say so in Jellyfin; each goes on "
            f"{first:%B %-d} unless someone plays any of it or you choose Keep.",
            "info",
        )
    if failed:
        flash(
            "Not marked: " + "; ".join(why for _media, why in failed),
            "warning",
        )
    return redirect(_safe_next(back))


def _reset_plan_signature(plan, skip_days):
    """Fingerprint of the exact shows on the confirmation page, so a list that changed
    between viewing and confirming is refused instead of resetting something unseen."""
    ids = ",".join(sorted(str(r["media"].id) for r in plan))
    return hashlib.sha256(f"{skip_days}|{ids}".encode()).hexdigest()[:16]


@bp.route("/shows/reset-unwatched", methods=["GET", "POST"])
def reset_unwatched():
    from .lifecycle import reset_many
    from .services import unwatched_reset_plan

    try:
        skip_days = min(max(int(request.values.get("skip_days", 30)), 0), 3650)
    except ValueError:
        skip_days = 30
    library_id = request.values.get("library") or None
    plan, skipped = unwatched_reset_plan(skip_days, library_id)
    signature = _reset_plan_signature(plan, skip_days)
    phrase = f"reset {len(plan)} show{'' if len(plan) == 1 else 's'}"
    if request.method == "POST":
        back = url_for(
            "main.reset_unwatched", skip_days=skip_days, library=library_id or None
        )
        if request.form.get("signature") != signature:
            flash(
                "The list of shows changed since you opened this page. Review it again before confirming.",
                "danger",
            )
            return redirect(back)
        if request.form.get("confirm", "").strip().lower() != phrase:
            flash(f"Nothing was reset. To confirm, type “{phrase}” exactly.", "danger")
            return redirect(back)
        queued, failed = reset_many([r["media"] for r in plan])
        flash(
            f"Started {queued} reset{'' if queued == 1 else 's'}. Curatarr's worker does them one "
            "at a time in the background; History shows each outcome."
            + (
                f" {len(failed)} could not start: "
                + "; ".join(f"{m.title} ({why})" for m, why in failed)
                if failed
                else ""
            ),
            "info" if not failed else "warning",
        )
        return redirect(url_for("main.titles", view="space", type="series"))
    live = sorted({r["library"] for r in plan if not r["dry_run"]})
    return render_template(
        "reset_unwatched.html",
        plan=plan,
        skipped=skipped,
        skip_days=skip_days,
        library_id=library_id,
        signature=signature,
        phrase=phrase,
        total_frees=sum(r["frees"] for r in plan),
        total_files=sum(r["reset_files"] for r in plan),
        live_libraries=live,
    )


@bp.get("/posters/<media_id>")
def poster(media_id):
    media = db.session.get(MediaIdentity, media_id)
    if not media:
        abort(404)
    if not current_app.config["ALLOW_UNAUTHENTICATED"] and (
        (current_user() or {}).get("role") == "household" and not media.library.managed
    ):
        abort(404)
    if not media.jellyfin_id:
        data = _arr_poster_bytes(media)
        if data is None:  # no art anywhere: a plain tile, not a broken picture
            return send_file(
                BytesIO(NO_POSTER), mimetype="image/svg+xml", max_age=POSTER_FRESH_FOR
            )
        return send_file(BytesIO(data), mimetype="image/jpeg", max_age=POSTER_FRESH_FOR)
    data = _poster_bytes(media.jellyfin_id)
    if data is None:
        abort(404)
    return send_file(BytesIO(data), mimetype="image/jpeg", max_age=POSTER_FRESH_FOR)


POSTER_WIDTH = 400  # px: the largest a page shows one is 140 px, at up to 2.5x
POSTER_FRESH_FOR = 300  # s: Leaving Soon banners and custom posters change
POSTERS_KEPT = 400  # in memory, about 40 KB each
NO_POSTER = (
    b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 2 3">'
    b'<path fill="#808080" fill-opacity=".25" d="M0 0h2v3H0z"/></svg>'
)


def _arr_poster_bytes(media):
    """The poster Sonarr or Radarr has for a title Jellyfin doesn't have yet."""
    import time

    from . import adding, title_info

    posters = current_app.extensions.setdefault("curatarr_posters", {})
    now, key = time.monotonic(), f"arr:{media.id}"
    kept = posters.get(key)
    if kept and now - kept[0] < POSTER_FRESH_FOR:
        return kept[1]
    url = adding._poster(title_info.from_arr(media))
    db.session.commit()  # no transaction held while it's fetched
    data = adding.fetch_poster(url) if url else None
    posters[key] = (now, data)
    return data


def _poster_bytes(item_id):
    """A title's poster, small, as Jellyfin scales it. Pages show dozens at
    once (Home's reels), so they're kept a few minutes: fetching and
    re-encoding full-size posters on every request held up every page."""
    import time

    # Jellyfin id -> (fetched at, JPEG bytes or None)
    _posters = current_app.extensions.setdefault("curatarr_posters", {})
    now = time.monotonic()
    kept = _posters.get(item_id)
    if kept and now - kept[0] < POSTER_FRESH_FOR:
        return kept[1]
    try:
        from .artwork import _jpeg
        from .services import client as integration_client

        data = integration_client("jellyfin").image(item_id, max_width=POSTER_WIDTH)
        if not data.startswith(b"\xff\xd8"):  # not a JPEG: convert it
            data = _jpeg(data)
    except (IntegrationError, OSError, ValueError, AttributeError):
        data = None
    if len(_posters) >= POSTERS_KEPT:
        for old in sorted(_posters, key=lambda k: _posters[k][0])[: POSTERS_KEPT // 4]:
            _posters.pop(old, None)
    _posters[item_id] = (now, data)
    return data


@bp.post("/review/<candidate_id>/<choice>")
def review_action(candidate_id, choice):
    if choice == "delete" and request.form.get("confirm") != "delete":
        abort(400)
    try:
        candidate = review_candidate(candidate_id, choice)
        if choice == "delete":
            # Approved; the worker deletes it within a minute (resume_approved),
            # so a large show is not cut off by the web request timeout.
            flash(
                "Deletion approved. Curatarr's worker carries it out in the "
                "background, usually within a minute; History shows the outcome.",
                "info",
            )
        else:
            flash(
                {
                    "keep": "Undone: it stays, and its poster is back to normal."
                    if request.form.get("back") == "title#actions"
                    else "Kept. The rules may suggest it again later.",
                    "snooze_30": "Off the list for 30 days.",
                    "snooze_90": "Off the list for 90 days.",
                    "never_purge": "Kept for good. It won't be suggested again.",
                }.get(choice, "Saved"),
                "success",
            )
        from .artwork import reconcile_artwork

        reconcile_artwork(candidate.media_identity_id)
    except ValueError as exc:
        flash(str(exc), "danger")
    back = request.form.get("back") or ""
    if back in {"title", "title#actions"}:
        candidate = db.session.get(PurgeCandidate, candidate_id)
        if candidate:
            return redirect(
                url_for("main.title", media_id=candidate.media_identity_id)
                + back.removeprefix("title")
            )
    if request.form.get("back") == "overview":
        return redirect(url_for("main.overview"))
    if (request.form.get("back") or "").startswith(("/titles?", "/free-space")):
        return redirect(_safe_next(request.form["back"]))
    return redirect(url_for("main.review"))


@bp.post("/titles/<media_id>/shrink/<action>")
def title_shrink(media_id, action):
    """Shrink instead of delete (shrink.py): look, cancel, or OK a result."""
    from . import shrink

    media = db.session.get(MediaIdentity, media_id)
    if not media or action not in {"shrink", "cancel", "dismiss"}:
        abort(404)
    try:
        if action == "shrink":
            flash(shrink.request(media), "info")
        elif action == "cancel":
            shrink.cancel(media)
        else:
            shrink.dismiss(media)
    except ValueError as exc:
        flash(str(exc), "danger")
    back = request.form.get("back")
    if back == "review":
        return redirect(url_for("main.review"))
    if back:  # the map, where the title's card is redrawn in place
        return redirect(_safe_next(back))
    return redirect(url_for("main.title", media_id=media.id))


@bp.route("/titles/<media_id>/shrink", methods=["GET", "POST"])
def show_shrink(media_id):
    """Choose which of a show's seasons to shrink (shrink_show.py)."""
    from . import shrink_show

    media = db.session.get(MediaIdentity, media_id)
    if not media or media.media_type != "series":
        abort(404)
    if request.method == "POST":
        stopped = request.form.get("stop", "")
        if stopped.isdigit():
            shrink_show.stop(media, int(stopped))
        else:
            numbers = [int(n) for n in request.form.getlist("season") if n.isdigit()]
            who = (current_user() or {}).get("name")
            try:
                lower = request.form.get("lower") == "1"
                flash(shrink_show.request(media, numbers, who, lower=lower), "success")
            except ValueError as exc:
                flash(str(exc), "danger")
        return redirect(url_for("main.show_shrink", media_id=media.id))
    return render_template(
        "show_shrink.html", media=media, seasons=shrink_show.seasons(media)
    )


@bp.post("/titles/<media_id>/remove")
def title_remove(media_id):
    """Send a film to Leaving Soon (lifecycle.request_removal)."""
    from .artwork import reconcile_artwork
    from .lifecycle import request_removal

    media = db.session.get(MediaIdentity, media_id)
    if not media:
        abort(404)
    who = (current_user() or {}).get("name")
    try:
        candidate = request_removal(
            media, where=f"its title page by {who}" if who else "its title page"
        )
    except ValueError as exc:
        flash(str(exc), "danger")
    else:
        reconcile_artwork(media.id)
        flash(
            f"{media.title} is Leaving Soon: its poster says so in Jellyfin, and "
            f"it's deleted on {candidate.scheduled_delete_at:%B %-d} unless someone "
            "plays it or you choose Undo.",
            "info",
        )
    return redirect(url_for("main.title", media_id=media_id) + "#actions")


@bp.post("/titles/<media_id>/delete")
def title_delete(media_id):
    """Delete a film now, through Radarr (jellyfin_delete.delete_film_now)."""
    from .artwork import reconcile_artwork
    from .jellyfin_delete import delete_film_now

    media = db.session.get(MediaIdentity, media_id)
    if not media:
        abort(404)
    if request.form.get("confirm") != "delete":
        abort(400)
    who = (session.get("user") or {}).get("name") or "An administrator"
    try:
        message = delete_film_now(media, who, "on its Curatarr page")
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    else:
        reconcile_artwork(media.id)
        flash(message, "info")
    return redirect(url_for("main.title", media_id=media_id) + "#actions")


@bp.post("/titles/<media_id>/flags")
def title_flags(media_id):
    """Set or clear Leave after watched or Never compress on a title page."""
    media = db.session.get(MediaIdentity, media_id)
    if not media:
        abort(404)
    flag, action = request.form.get("flag"), request.form.get("action")
    season = request.form.get("season") or None
    part = request.form.get("part") or None
    mode = None
    scope = request.form.get("scope") or ""
    if scope in {"all", "each"}:
        mode = scope
    elif scope.startswith("s") and "-" in scope:
        season, mode = scope[1:].split("-", 1)
    try:
        season = int(season) if season is not None else None
        part = db.session.get(MediaPart, part) if part else None
        if action == "set":
            row = flags.set_flag(
                media,
                flag,
                season=season,
                part=part,
                user_id=request.form.get("user") or None,
                set_by=(current_user() or {}).get("name") or "admin",
                mode=mode,
            )
            flash(f"{media.title}: {flags.describe(row)}.", "success")
        elif action == "clear":
            flags.clear_flag(media, flag, season=season, part=part)
            flash("Flag cleared.", "success")
        else:
            abort(400)
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    return redirect(url_for("main.title", media_id=media_id) + "#flags")


@bp.route("/titles/<media_id>/reset", methods=["GET", "POST"])
def title_reset(media_id):
    from .lifecycle import reset_series

    media = db.session.get(MediaIdentity, media_id)
    if not media or media.media_type != "series":
        abort(404)
    if request.method == "GET":
        return render_template("reset_confirm.html", media=media, **title_view(media))
    try:
        candidate, result = reset_series(media, run=False)
    except ValueError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("main.title", media_id=media.id))
    if result == "queued":
        flash(
            f"Reset of {media.title} started. Curatarr's worker does it in the "
            "background, usually within a minute; a long show can take a few "
            "minutes. The outcome appears under Lifecycle decisions and Recent "
            "history on this page.",
            "info",
        )
    elif result == "succeeded":
        flash(
            f"{media.title} was reset to its always-keep episodes. Curatarr fetches "
            "more once someone watches it again.",
            "success",
        )
    elif result == "dry_run":
        flash(
            f"{media.title} would be reset to its always-keep episodes "
            f"(freeing {size_label(candidate.reclaimable_bytes)}). Nothing was deleted: "
            "Curatarr isn't allowed to delete files there.",
            "info",
        )
    elif result == "deferred":
        flash(
            "New playback is being processed first; the reset runs right after.", "info"
        )
    else:
        blocked = (
            db.session.query(LifecycleAction)
            .filter_by(candidate_id=candidate.id, action_type="delete_blocked")
            .order_by(LifecycleAction.created_at.desc())
            .first()
        )
        reason = blocked.reason_text if blocked else "see History"
        flash(f"The reset was not done: {reason}.", "danger")
    return redirect(url_for("main.title", media_id=media.id))


@bp.post("/titles/<media_id>/latest")
def title_latest(media_id):
    """Keep only a show's latest episodes, or stop. Asks first when that
    means deleting some."""
    from . import latest

    media = db.session.get(MediaIdentity, media_id)
    if not media or media.media_type != "series":
        abort(404)
    back = redirect(url_for("main.title", media_id=media.id) + "#actions")
    if request.form.get("off"):
        latest.save(media, None)
        flash(
            f"{media.title} goes back to the usual rules. Curatarr may fetch the "
            "episodes they always keep.",
            "success",
        )
        return back
    try:
        count = int(request.form.get("count", ""))
        if not 1 <= count <= 500:
            raise ValueError
    except ValueError:
        flash("Choose a number of episodes from 1 to 500.", "danger")
        return back
    values = title_view(media)["values"]
    older = latest.excess(media, count)
    if older and not values["never_purge"] and not request.form.get("confirm"):
        return render_template(
            "latest_confirm.html",
            media=media,
            count=count,
            older=older,
            files=len({p.arr_file_id for p in older}),
            bytes=sum(p.size_bytes for p in older),
            values=values,
        )
    try:
        latest.save(media, count)
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        return back
    flash(
        f"{media.title} now keeps only its latest {count} "
        f"episode{'' if count == 1 else 's'}. Curatarr checks at its next sync, "
        "and every hour after that.",
        "success",
    )
    return back


@bp.post("/titles/<media_id>/request")
def title_request_now(media_id):
    media = db.session.get(MediaIdentity, media_id)
    if not media:
        abort(404)
    from .lifecycle import execute_action

    actions, skipped = request_title_now(media)
    if skipped:
        flash(skipped, "warning")
    elif not actions:
        flash(
            "Nothing to request: the always-keep episodes and the seasons "
            "viewing calls for are already present or already requested.",
            "info",
        )
    for action in actions:
        result = execute_action(action.id)
        status = "Sent to Sonarr" if result == "succeeded" else f"Not sent ({result})"
        flash(
            f"{action.reason_text} {status}.",
            "success" if result == "succeeded" else "danger",
        )
    return redirect(url_for("main.title", media_id=media.id))


HISTORY_FILTERS = ("show", "type", "state", "q", "library", "user", "from", "to")


@bp.get("/history")
def history():
    filters = {key: request.args.get(key, "").strip() for key in HISTORY_FILTERS}
    try:
        rows = history_actions(filters)
    except ValueError:
        abort(400)
    return render_template(
        "history.html",
        actions=rows,
        freed=freed_by(rows),
        filters=filters,
        media_titles=media_titles_for(rows),
        **history_filter_options(),
    )


WATCHED_PAGE = 100


@bp.get("/history/watched")
def watched():
    """What everyone has watched, deleted titles included (watch_history.py)."""
    from . import watch_history

    show = request.args.get("show", "")
    if request.args.get("as") == "csv":
        liked = show == "favorites"
        name = "favorites" if liked else "watched"
        return Response(
            watch_history.favorites_csv() if liked else watch_history.as_csv(),
            mimetype="text/csv",
            headers={"Content-Disposition": f"attachment; filename={name}.csv"},
        )
    people = sorted(account_names().items(), key=lambda a: a[1].lower())
    chosen = {
        "q": request.args.get("q", "").strip()[:200],
        "person": request.args.get("person", ""),
        "type": request.args.get("type", ""),
        "show": show,
        "where": request.args.get("where", ""),
    }
    rows = watch_history.titles(
        person=chosen["person"],
        kind=chosen["type"],
        text=chosen["q"],
        show=chosen["show"],
        where=chosen["where"],
    )
    page = max(request.args.get("page", 1, type=int), 1)
    return render_template(
        "watched.html",
        rows=rows[(page - 1) * WATCHED_PAGE : page * WATCHED_PAGE],
        total=len(rows),
        page=page,
        more=len(rows) > page * WATCHED_PAGE,
        chosen=chosen,
        people=people,
        totals=watch_history.totals(chosen["person"]),
    )


@bp.get("/history/<action_id>")
def history_detail(action_id):
    context = action_context(action_id)
    if not context:
        abort(404)
    return render_template("history_detail.html", **context)


MODES = ["recommend", "require_review", "automatic"]
POLICY_FIELDS = {
    "minimum_mode": (
        "Always keep for each show",
        ["first_n_episodes", "season_1", "entire_series"],
    ),
    "minimum_episodes": ('How many episodes, for "First N episodes"', "number"),
    "acquisition_threshold": (
        "Episodes finished before the next are downloaded",
        "number",
    ),
    "keep_one_season_ahead": ("Keep one season ahead", ["true", "false"]),
    "fill_minimum_footprint": (
        "Download always-keep episodes that are missing",
        ["true", "false"],
    ),
    "manage_specials": ("Manage Specials / Season 0", ["true", "false"]),
    "grace_days": ("Days a new title is safe from cleanup", "number"),
    "inactivity_cleanup": (
        "Clean up unwatched titles even when space is fine",
        ["true", "false"],
    ),
    "tv_inactivity_days": ("TV counts as unwatched after (days)", "number"),
    "movie_inactivity_days": ("Movies count as unwatched after (days)", "number"),
    "finished_movie_days": ("Days a finished movie is safe from cleanup", "number"),
    "meaningful_threshold": (
        "Finished episodes for a show to count as watched",
        "number",
    ),
    "purge_strategy": (
        "What goes first (purge strategy)",
        [
            "oldest_unwatched_first",
            "big_shows_first",
            "oldest_watched_nonfavorite_first",
            "weighted",
        ],
    ),
    "review_mode": ("Review mode", MODES),
    "inactivity_review_mode": ("Inactivity cleanup review mode", MODES),
    "quota_review_mode": ("Quota cleanup review mode", MODES),
    "review_expiry": (
        "Review expiration",
        ["manual_forever", "auto_delete_after_notice"],
    ),
    "notice_days": ("Leaving Soon notice before removal (days)", "number"),
    "quota_enabled": ("Library-size limit", ["true", "false"]),
    "high_water_bytes": ("Size limit: start cleanup above", "size"),
    "low_water_bytes": ("Size limit: clean down to", "size"),
    "free_space_enabled": ("Free-space enforcement", ["true", "false"]),
    "disk_path": ("Disk path (leave blank to find it)", "text"),
    "low_free_percent": (
        "Low free-space threshold % (clean up back to this)",
        "number",
    ),
    "critical_free_percent": ("Critical free-space threshold %", "number"),
    "low_free_bytes": ("Low free-space threshold as a size (instead of %)", "size"),
    "critical_free_bytes": (
        "Critical free-space threshold as a size (instead of %)",
        "size",
    ),
    "low_pressure_review_mode": ("Below low free space", MODES),
    "critical_pressure_review_mode": ("Below critical free space (no notice)", MODES),
    # Stored the other way round: "Yes" here is dry_run false (rules.html).
    "dry_run": ("Allow Curatarr to delete files", ["false", "true"]),
}
RULE_SECTIONS = {
    "acquisition": (
        "Downloads",
        [
            "minimum_mode",
            "minimum_episodes",
            "acquisition_threshold",
            "keep_one_season_ahead",
            "fill_minimum_footprint",
            "manage_specials",
            "grace_days",
        ],
    ),
    "retention": (
        "Cleanup",
        [
            key
            for key in POLICY_FIELDS
            if key
            not in {
                "minimum_mode",
                "minimum_episodes",
                "acquisition_threshold",
                "keep_one_season_ahead",
                "fill_minimum_footprint",
                "manage_specials",
                "grace_days",
            }
        ],
    ),
}


def _policy_page(section, title, keys, library):
    typed = None
    if request.method == "POST":
        try:
            save_policy_layer(library, request.form, keys)
        except (ValueError, TypeError) as exc:
            db.session.rollback()
            flash(f"Not saved. {exc}", "danger")
            typed = request.form  # shown again, to be put right
        else:
            flash("Policy saved", "success")
            return redirect(request.full_path.rstrip("?"))
    global_values = setting("global_policy", {})
    stored = global_values
    media_type = "series"
    if library is not None:
        stored = library.policy.policy_json if library.policy else {}
        media_type = "series" if library.media_type == "tv" else "movie"
    effective, sources = effective_policy(
        media_type, global_values, stored if library is not None else {}
    )
    # What a blank field resolves to: built-in defaults for the global layer,
    # global-or-built-in for a library.
    fallback, fallback_sources = effective_policy(
        media_type, global_values if library is not None else {}, {}
    )
    return render_template(
        "rules.html",
        section=section,
        heading=title,
        library=library,
        libraries=[
            row
            for row in db.session.query(Library).order_by(Library.name)
            if row.managed
        ],
        fields=[(key, *POLICY_FIELDS[key]) for key in keys],
        stored=stored,
        effective=effective,
        sources=sources,
        fallback=fallback,
        fallback_sources=fallback_sources,
        typed=typed,
    )


@bp.get("/rules/retention/disks")
def rules_disks():
    """Which disk each library is on: asked for once the page is shown, since
    Sonarr and Radarr have to answer."""
    from .lifecycle import disks_found

    library = None
    if scope := request.args.get("scope"):
        library = db.session.get(Library, scope)
        if not library:
            abort(404)
    disks, unknown = disks_found(library)
    return render_template("_rules_disks.html", disks=disks, unknown=unknown)


@bp.get("/cleanup-preview")
def cleanup_preview():
    """Test cleanup: a pretend full disk, and settings tried without saving."""
    from . import cleanup_trial
    from .policy import effective_policy as resolve
    from .policy import free_target_label

    stored = setting("global_policy", {}) or {}
    saved, _ = resolve("series", stored, {})
    disk_path = request.args.get("path", saved["disk_path"] or "").strip()
    free, adding = (request.args.get(k, "").strip() for k in ("free", "adding"))
    find = request.args.get("find", "").strip()
    result, error, values, changed = None, None, stored, []
    try:
        values, changed = cleanup_trial.choices(request.args)
        if free or adding:
            pretend = _pretend_space(free, adding)
            result = cleanup_trial.run(
                **pretend,
                disk_path=disk_path or None,
                values=values if changed else None,
                find=find,
            )
    except ValueError as exc:
        error = str(exc)
        name = error.removeprefix("Invalid ")
        if name in POLICY_FIELDS:
            error = f"That isn't a number that works for “{POLICY_FIELDS[name][0]}”."
    # None where films and shows each have their own until one is chosen.
    tried = resolve("series", values, {})[0] if not error else saved
    tried = tried | {"purge_strategy": values.get("purge_strategy")}
    sized = stored.get("low_free_bytes") or stored.get("critical_free_bytes")
    return render_template(
        "cleanup_preview.html",
        free=free if free or adding else max(saved["low_free_percent"] - 1, 0),
        adding=adding,
        find=find,
        disk_path=disk_path,
        low=free_target_label(saved).removesuffix(" free"),
        critical=free_target_label(
            saved
            | {
                "low_free_percent": saved["critical_free_percent"],
                "low_free_bytes": saved["critical_free_bytes"],
            }
        ).removesuffix(" free"),
        enforced=saved["free_space_enabled"],
        fields=[
            (key, *POLICY_FIELDS[key])
            for key in cleanup_trial.TRY
            if not (sized and key.endswith("_percent"))
        ],
        kinds=cleanup_trial.KINDS,
        tried=tried,
        changed=[
            (key, POLICY_FIELDS[key][0], values.get(key, tried[key])) for key in changed
        ],
        own=cleanup_trial.own_settings(changed),
        result=result,
        error=error,
    )


def _pretend_space(free, adding) -> dict:
    """What the disk is to be pretended to have, from Test cleanup's two boxes:
    what's added counts when both are filled in."""
    from math import isfinite

    from .cleanup_trial import TB

    try:
        amount = float(adding or free)
    except ValueError:
        amount = -1
    if adding:
        if not isfinite(amount) or amount < 0:
            raise ValueError("Enter how much is added, in TB, such as 5.")
        return {"adding": round(amount * TB)}
    if not 0 <= amount <= 100:
        raise ValueError("Enter a free-space percentage between 0 and 100.")
    return {"free_percent": amount}


@bp.post("/cleanup-preview/use")
def cleanup_preview_use():
    """Save the settings Test cleanup was trying, for every library."""
    from .cleanup_trial import TRY

    try:
        save_policy_layer(None, request.form, [k for k in TRY if k in request.form])
    except (ValueError, TypeError) as exc:
        db.session.rollback()
        flash(f"Not saved. {exc}", "danger")
        return redirect(url_for("main.cleanup_preview"))
    flash("Saved. Cleanup uses these settings from now on.", "success")
    return redirect(url_for("main.rules", section="retention"))


@bp.route("/rules/<section>", methods=["GET", "POST"])
def rules(section):
    if section == "household":
        return _household_rules()
    if section == "automatic":
        return _automatic_rules()
    if section not in RULE_SECTIONS:
        abort(404)
    library = None
    scope = request.args.get("scope", "global")
    if scope != "global":
        library = db.session.get(Library, scope)
        if not library:
            abort(404)
    title, keys = RULE_SECTIONS[section]
    return _policy_page(section, title, keys, library)


def _automatic_rules():
    """Which fixes Curatarr starts by itself (autofix.py)."""
    from . import autofix

    if request.method == "POST":
        autofix.save(request.form)
        flash("Saved", "success")
        return redirect(url_for("main.rules", section="automatic"))
    return render_template(
        "automatic_rules.html", kinds=autofix.KINDS, enabled=autofix.enabled()
    )


def _household_rules():
    """Requests, rewatches, import lists and seasons (curation.py)."""
    from . import curation, last_call
    from .picks import hidden_accounts as picks_hidden
    from .picks import offered_accounts as picks_accounts
    from .picks import summary as picks_summary
    from .services import hidden_accounts as hidden_mode

    if request.method == "POST":
        try:
            curation.save_options(request.form)
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
        else:
            curation.forget()
            flash("Saved", "success")
        return redirect(url_for("main.rules", section="household"))
    return render_template(
        "household_rules.html",
        options=curation.options(),
        seasons=curation.SEASONS,
        seerr=configured("seerr"),
        requests=len(setting(curation.REQUESTS_KEY, {}) or {}),
        listed=len(setting(curation.LISTS_KEY, []) or []),
        returning=setting(curation.RETURNS_KEY, {}) or {},
        accounts=picks_accounts(include_hidden=True),
        hidden_accounts=picks_hidden(),
        hidden_mode=hidden_mode(),
        film_libraries=last_call.film_libraries(),
        last_call=last_call.now_in(),
        picks=picks_summary(),
    )


@bp.route("/libraries/<library_id>/policy", methods=["GET", "POST"])
def library_policy(library_id):
    library = db.session.get(Library, library_id)
    if not library:
        abort(404)
    return _policy_page(None, "All policy settings", list(POLICY_FIELDS), library)


@bp.route("/titles/<media_id>", methods=["GET", "POST"])
def title(media_id):
    from . import title_info

    media = db.session.get(MediaIdentity, media_id)
    if not media:
        abort(404)
    if not current_app.config["ALLOW_UNAUTHENTICATED"] and (
        (current_user() or {}).get("role") == "household" and not media.library.managed
    ):
        abort(404)
    if request.method == "POST":
        try:
            save_title_override(media, request.form)
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
        else:
            flash("Title override saved", "success")
        return redirect(url_for("main.title", media_id=media.id))
    from . import custom_posters, keep_rules, origin, outside_subtitles, picture_sets
    from .enrichment import file_label

    # Shown at once with what's known here; what Jellyfin, Radarr or Sonarr
    # has to be asked for follows (title_late). ?wait=1, for a browser without
    # script, waits for all of it.
    wait = request.args.get("wait") == "1"
    about = title_info.about(media, wait=wait)
    minutes = about["minutes"] or title_info.minutes(media)
    return render_template(
        "title.html",
        origin=origin.describe(media) if wait else origin.known(media),
        keep_why=[row for row in keep_rules.why(media.id) if row[0] != keep_rules.OWN],
        keep_own=keep_rules.own(media.id),
        keep_amounts=keep_rules.AMOUNTS,
        about=about,
        watching=title_info.watching(media, minutes),
        activity=title_info.activity(media, minutes),
        entries=outside_subtitles.entries,
        file_label=file_label,
        media=media,
        custom_poster=custom_posters.active(media.id),
        title_flags=flags.flags_for(media),
        describe_flag=flags.describe,
        flag_accounts=sorted(account_names().items(), key=lambda a: a[1]),
        pics=picture_sets.view(media),
        picture_kinds=custom_posters.KINDS,
        picture_names=custom_posters.KIND_NAMES,
        **title_view(media),
    )


@bp.get("/titles/<media_id>/late/<part>")
def title_late(media_id, part):
    """A part of a title's page that waits on another app (late-part.js)."""
    from . import origin, title_info

    media = db.session.get(MediaIdentity, media_id)
    if not media or part not in {"about", "origin"}:
        abort(404)
    if not current_app.config["ALLOW_UNAUTHENTICATED"] and (
        (current_user() or {}).get("role") == "household" and not media.library.managed
    ):
        abort(404)
    if part == "about":
        return render_template(
            "_title_about.html", media=media, a=title_info.about(media)
        )
    return render_template("_title_origin.html", media=media, o=origin.describe(media))


@bp.get("/more")
def more():
    """Everything the phone's bottom bar doesn't fit."""
    return render_template("more.html")


TITLE_SHOWS = {
    "": "Everything",
    "watched": "Watched lately",
    "played": "Ever watched",
    "unwatched": "Never watched",
    "stale": "Watched 3+ months ago",
    "stale180": "Watched 6+ months ago",
    "stale365": "Watched 1+ years ago",
    "favorites": "Favorites",
    "posters": "Custom posters",
}
TITLE_SORTS = {
    "title": "Title",
    "size": "Frees the most",
    "disk": "Biggest on disk",
    "idle": "Untouched longest",
    "recent": "Watched last",
    "added": "Newest first",
    "oldest": "Oldest first",
}
TITLE_AGES = {
    "": "Any time",
    "30": "A month or more",
    "90": "3 months or more",
    "180": "6 months or more",
    "365": "A year or more",
}
TITLES_PAGE = 48
RECENTLY_WATCHED = timedelta(days=90)
# Watched once, but by nobody for this long.
LAST_WATCHED = {
    "stale": RECENTLY_WATCHED,
    "stale180": timedelta(days=180),
    "stale365": timedelta(days=365),
}


def _here_for(days):
    """Titles added at least this long ago, or nobody knows when."""
    return or_(
        MediaIdentity.added_at.is_(None),
        MediaIdentity.added_at <= utcnow() - timedelta(days=int(days)),
    )


def _space_lists(view, media_type, library_id, show, age):
    """By space's and Map's ready-made lists, each with how many titles and how much disk.
    Biggest first, everyone's viewing counted, in the type and library chosen."""
    from .models import UserMediaState

    last = (
        db.session.query(
            UserMediaState.media_identity_id.label("media_id"),
            func.max(UserMediaState.last_played_at).label("at"),
        )
        .group_by(UserMediaState.media_identity_id)
        .subquery()
    )
    sizes = (
        db.session.query(
            MediaIdentity.id, func.sum(MediaPart.size_bytes).label("bytes")
        )
        .join(Library)
        .join(MediaPart, MediaPart.media_identity_id == MediaIdentity.id)
        .outerjoin(last, last.c.media_id == MediaIdentity.id)
        .filter(
            Library.media_type.in_(("tv", "movies")),
            MediaIdentity.missing_since.is_(None),
            MediaPart.has_file.is_(True),
            MediaPart.size_bytes > 0,
        )
        .group_by(MediaIdentity.id)
    )
    if media_type:
        sizes = sizes.filter(MediaIdentity.media_type == media_type)
    if library_id:
        sizes = sizes.filter(MediaIdentity.library_id == library_id)
    lists = (
        ("Everything", "", ()),
        (TITLE_SHOWS["unwatched"], "unwatched", (last.c.at.is_(None),)),
        *(
            (TITLE_SHOWS[key], key, (last.c.at < utcnow() - ago,))
            for key, ago in LAST_WATCHED.items()
        ),
    )
    found = []
    for label, its_show, narrow in lists:
        each = sizes.filter(*narrow).subquery()
        count, size = (
            db.session.query(func.count(), func.coalesce(func.sum(each.c.bytes), 0))
            .select_from(each)
            .one()
        )
        found.append(
            {
                "label": label,
                "count": count,
                "size": size,
                "active": show == its_show and not age,
                "href": url_for(
                    "main.titles",
                    view=view,
                    show=its_show,
                    type=media_type or None,
                    library=library_id or None,
                    sort="disk",
                ),
            }
        )
    return found


@bp.get("/titles")
def titles():
    """Library: every film and show, as posters, by the space each takes, or
    as a map of that space."""
    from . import curation, shrink, shrink_show, space_map
    from .models import CustomPoster, UserMediaState
    from .services import (
        SPACE_SORTS,
        favorited_by,
        left_out_user_ids,
        library_space_view,
        sort_space_rows,
        space_rows,
    )

    user = current_user() or {}
    is_admin = _admin_here()
    args = request.args
    view = args.get("view") if args.get("view") in {"space", "map"} else ""
    only = args.getlist("only")  # just these, to redraw them where they are
    chosen = (
        library_space_view(user.get("id"), args)
        if view == "space" and not only
        else args
    )
    query = args.get("q", "").strip()
    media_type = chosen.get("type") or ""
    show = chosen.get("show") or ""
    sort = chosen.get("sort") or ""
    if show == "added":  # the old name for this order
        show, sort = "", sort or "added"
    if media_type not in {"", "series", "movie"} or show not in TITLE_SHOWS:
        abort(400)
    age = chosen.get("age") or ""
    if age not in TITLE_AGES:
        abort(400)
    if sort not in TITLE_SORTS:
        sort = "size" if view else "recent" if show == "watched" else "title"
    names = setting("jellyfin_user_names", {}) or {}
    left_out = left_out_user_ids()
    people = sorted(
        ((uid, name) for uid, name in names.items() if uid not in left_out),
        key=lambda p: p[1].lower(),
    )
    who = chosen.get("who") or ""
    if who and who not in dict(people):
        who = ""
    libraries = (
        db.session.query(Library)
        .filter(Library.media_type.in_(("tv", "movies")))
        .order_by(Library.name)
        .all()
    )
    library_id = chosen.get("library") or ""
    if library_id not in {library.id for library in libraries}:
        library_id = ""
    page = max(args.get("page", 1, type=int), 1)
    rows_query = (
        db.session.query(MediaIdentity)
        .join(Library)
        .filter(Library.media_type.in_(("tv", "movies")))
        # Gone from Jellyfin (deleted): nothing to show or watch.
        .filter(MediaIdentity.missing_since.is_(None))
    )
    if only:
        rows_query = rows_query.filter(MediaIdentity.id.in_(only))
    if query:
        rows_query = rows_query.filter(MediaIdentity.title.ilike(f"%{query}%"))
    if media_type:
        rows_query = rows_query.filter(MediaIdentity.media_type == media_type)
    if library_id:
        rows_query = rows_query.filter(MediaIdentity.library_id == library_id)
    if age:
        rows_query = rows_query.filter(_here_for(age))
    # Whose plays and favourites count: one person's, or anyone's shown here.
    # By space, everyone's: what a hidden account watches isn't "never watched".
    everyone = db.session.query(UserMediaState.media_identity_id)
    states = everyone
    if who:
        states = states.filter(UserMediaState.jellyfin_user_id == who)
    elif left_out:
        states = states.filter(UserMediaState.jellyfin_user_id.notin_(left_out))
    plays = everyone if view and not who else states
    played = plays.filter(UserMediaState.last_played_at.isnot(None))
    if show == "watched":
        played = plays.filter(
            UserMediaState.last_played_at >= utcnow() - RECENTLY_WATCHED
        )
    if show in {"watched", "played"}:
        rows_query = rows_query.filter(MediaIdentity.id.in_(played.subquery().select()))
    elif show == "unwatched":
        rows_query = rows_query.filter(
            MediaIdentity.id.notin_(played.subquery().select())
        )
    elif show in LAST_WATCHED:
        lately = plays.filter(
            UserMediaState.last_played_at >= utcnow() - LAST_WATCHED[show]
        )
        rows_query = rows_query.filter(
            MediaIdentity.id.in_(played.subquery().select()),
            MediaIdentity.id.notin_(lately.subquery().select()),
        )
    elif show == "favorites":
        rows_query = rows_query.filter(
            MediaIdentity.id.in_(
                states.filter(UserMediaState.favorite.is_(True)).subquery().select()
            )
        )
    elif show == "posters":
        posters = db.session.query(CustomPoster.media_identity_id).filter(
            CustomPoster.active.is_(True)
        )
        if who:
            posters = posters.filter(
                or_(
                    CustomPoster.jellyfin_user_id == who,
                    CustomPoster.jellyfin_user_id.is_(None),
                )
            )
        rows_query = rows_query.filter(
            MediaIdentity.id.in_(posters.subquery().select())
        )
    if view == "map" and args.get("data"):  # what <space-map> draws
        if only:
            media = rows_query.first()
            return jsonify(space_map.seasons(media) if media else {"children": []})
        return jsonify(
            space_map.library(
                rows_query.all(), who=who or None, whose=dict(people).get(who)
            )
        )
    totals = None
    spaces = {}
    if view == "map" and not only:  # the map asks for the titles itself
        on_disk = db.session.query(MediaPart.media_identity_id).filter(
            MediaPart.has_file.is_(True), MediaPart.size_bytes > 0
        )
        total = rows_query.filter(
            MediaIdentity.id.in_(on_disk.subquery().select())
        ).count()
        ordered = []
    elif view or sort in SPACE_SORTS or sort == "recent":
        found = rows_query.all()
        spaces = {r["media"].id: r for r in space_rows(found, viewer=who or None)}
        ordered = [r["media"] for r in sort_space_rows(spaces.values(), sort)]
        if not view:  # by space, only what's on disk; as posters, everything
            ordered += [m for m in found if m.id not in spaces]
        total = len(ordered)
        if view:
            totals = {
                "on_disk": sum(r["on_disk"] for r in spaces.values()),
                "frees": sum(
                    r["frees"] for r in spaces.values() if not r["never_purge"]
                ),
            }
    else:
        order = {
            "added": [MediaIdentity.added_at.desc().nulls_last()],
            "oldest": [MediaIdentity.added_at.asc().nulls_last()],
        }.get(sort, [])
        total = rows_query.count()
        ordered = None
    if only:
        page = 1
    page = min(page, max((total + TITLES_PAGE - 1) // TITLES_PAGE, 1))
    start = (page - 1) * TITLES_PAGE
    size = len(only) or TITLES_PAGE
    if ordered is None:
        rows = (
            rows_query.order_by(*order, MediaIdentity.title)
            .offset(start)
            .limit(size)
            .all()
        )
    else:
        rows = ordered[start : start + size]
    if is_admin and not spaces:
        spaces = {r["media"].id: r for r in space_rows(rows)}
    if is_admin:
        for media in rows:
            row = spaces.get(media.id)
            if not row:
                continue
            candidate = row["candidate"]
            row["leaving"] = bool(
                candidate
                and candidate.state in {"LEAVING_SOON", "APPROVED", "EXECUTING"}
                and not (
                    candidate.target_part_ids and candidate.state == "LEAVING_SOON"
                )
            )
            held = curation.signals(media)
            row["held"] = (
                _held_note(held) if held["request"] or held["season"] else None
            )
            row["can_go"] = bool(
                row["matched"]
                and row["frees"]
                and not (row["leaving"] or row["never_purge"] or row["held"])
            )
    leaving = (
        db.session.query(PurgeCandidate)
        .filter(PurgeCandidate.state == "LEAVING_SOON")
        .all()
        if view == "space" and is_admin
        else []
    )
    chosen = {
        "view": view or None,
        "q": query or None,
        "type": media_type,
        "show": show or None,
        "who": who or None,
        "age": age or None,
        "library": library_id or None,
        "sort": sort,
    }
    return render_template(
        "titles.html",
        rows=rows,
        spaces=spaces,
        favorites=favorited_by(m.id for m in rows),
        view=view,
        chosen=chosen,
        query=query,
        media_type=media_type,
        show=show,
        shows=TITLE_SHOWS,
        sort=sort,
        sorts=TITLE_SORTS,
        age=age,
        ages=TITLE_AGES,
        lists=_space_lists(view, media_type, library_id, None if who else show, age)
        if view and not only
        else [],
        who=who,
        people=people,
        libraries=libraries,
        library_id=library_id,
        page=page,
        has_next=not only and page * TITLES_PAGE < total,
        total=total,
        totals=totals,
        only=bool(only),
        shrinkable=view == "map"
        and is_admin
        and {
            m.id: shrink.view(m) if m.media_type == "movie" else shrink_show.offered(m)
            for m in rows
        },
        leaving_count=len(leaving),
        leaving_bytes=sum(c.reclaimable_bytes or 0 for c in leaving),
    )
