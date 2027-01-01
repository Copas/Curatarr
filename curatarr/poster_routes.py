"""Pictures, a title's custom poster (custom_posters.py), and the
list the Curatarr plugin for Jellyfin reads to show an account its own."""

import hmac
from io import BytesIO
from pathlib import Path

from flask import (
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)

from . import custom_posters, db, picture_sets
from .integrations import IntegrationError
from .models import CustomPoster, MediaIdentity
from .routes import NAV_SECTIONS, PUBLIC_ENDPOINTS, UPLOAD_ENDPOINTS, bp

for _endpoint in (
    "main.custom_posters_page",
    "main.custom_posters_gallery",
    "main.custom_posters_gallery_title",
):
    NAV_SECTIONS[_endpoint] = "pictures"
UPLOAD_ENDPOINTS.update({"main.title_poster_upload", "main.custom_posters_avatar"})
# The plugin signs these with the webhook token instead of a sign-in.
PUBLIC_ENDPOINTS.update(
    {"main.jellyfin_posters", "main.jellyfin_poster_image", "main.jellyfin_segments"}
)


def _sort():
    """The page's order: from the address when chosen, else remembered."""
    from .auth import current_user

    return custom_posters.gallery_sort(
        (current_user() or {}).get("id"), request.args.get("sort")
    )


def _accounts():
    from .services import account_names

    return sorted(account_names().items(), key=lambda account: account[1])


@bp.get("/library/posters/gallery")
def custom_posters_gallery():
    """Every title's custom pictures, laid out to show people: each title's
    set, every picture of one type on its own, or each beside the original."""
    sort = _sort()
    groups = custom_posters.gallery_groups(sort)
    accounts = _accounts()
    seen_by = request.args.get("as", "")
    if seen_by not in dict(accounts):
        seen_by = ""
    if seen_by:
        groups = custom_posters.seen_by(groups, seen_by)
    cards = custom_posters.showcase(sort, groups)
    have = {kind for card in cards for kind in card["pictures"]}
    view = request.args.get("view")
    if view not in GALLERY_VIEWS:  # the first type there is any of
        view = next(
            (v for v, (_l, k, _n) in GALLERY_VIEWS.items() if k in have), "sets"
        )
    kind = GALLERY_VIEWS[view][1]
    compare = view == "compare"
    if compare:
        # Before & after, one type at a time: each title's own art beside
        # every picture made for it.
        kind = request.args.get("kind", "Primary")
        if kind not in PIECE_NAMES:
            kind = "Primary"
    if kind:
        cards = [c for c in cards if kind in c["pictures"]]
    return render_template(
        "poster_gallery.html",
        cards=cards,
        versions=custom_posters.versions(groups),
        view=view,
        views={
            key: found
            for key, found in GALLERY_VIEWS.items()
            if found[1] is None or found[1] in have or key == view
        },
        accounts=accounts,
        seen_by=seen_by,
        kind=kind,
        compare=compare,
        pieces=PIECE_NAMES,
        sort=sort,
        sorts=custom_posters.gallery_sorts(sort),
    )


@bp.get("/library/posters/original/<media_id>/<kind>")
def custom_poster_original(media_id, kind):
    """A title's own picture of ``kind``, from before any made for it."""
    from .artwork_jobs import original_art

    media = db.session.get(MediaIdentity, media_id)
    if media is None or kind not in custom_posters.KINDS:
        abort(404)
    try:
        found = original_art(media, kind)
    except (IntegrationError, OSError):
        found = None
    if found is None or not found.is_file():
        abort(404)
    from . import sized

    return sized.send(str(found), f"o-{media_id}-{kind}", custom_posters.mimetype(kind))


@bp.get("/library/posters/gallery/<media_id>")
def custom_posters_gallery_title(media_id):
    """One title's pictures of one type side by side: the original, then
    each version made for it (who sees which), with its other types and the
    titles before and after it in the Gallery."""
    sort = _sort()
    groups = custom_posters.gallery_groups(sort)
    cards = custom_posters.showcase(sort, groups)
    at = next((i for i, c in enumerate(cards) if c["media"].id == media_id), None)
    if at is None:
        abort(404)
    pictures = cards[at]["pictures"]
    kinds = [k for k in GALLERY_KINDS if k in pictures]
    kind = request.args.get("kind")
    if kind not in kinds:
        kind = kinds[0]
    here = custom_posters.versions(groups).get(media_id, {})

    def step(card):
        if card is None:
            return None
        # Stay on the same type of picture when the next title has one.
        keep = kind if kind in card["pictures"] else None
        return url_for(
            "main.custom_posters_gallery_title", media_id=card["media"].id, kind=keep
        )

    before = cards[at - 1] if at > 0 else None
    after = cards[at + 1] if at + 1 < len(cards) else None
    return render_template(
        "poster_gallery_title.html",
        card=cards[at],
        kind=kind,
        kinds=kinds,
        noun=custom_posters.KIND_NAMES[kind],
        names=TYPE_NAMES,
        made=here.get(kind, []),
        before=before,
        after=after,
        before_url=step(before),
        after_url=step(after),
        place=at + 1,
        count=len(cards),
    )


PIECE_NAMES = {
    "Primary": "Poster",
    "Thumb": "Wide tile",
    "Banner": "Banner",
    "Backdrop": "Background",
}
# A title's page: its types of picture, in this order (its logo too).
GALLERY_KINDS = ("Primary", "Backdrop", "Thumb", "Logo", "Banner")
TYPE_NAMES = PIECE_NAMES | {"Logo": "Logo"}
# view -> (tab, the picture type shown alone (None: each title's set), its noun)
GALLERY_VIEWS = {
    "posters": ("Posters", "Primary", "poster"),
    "backgrounds": ("Backgrounds", "Backdrop", "background"),
    "tiles": ("Wide tiles", "Thumb", "wide tile"),
    "logos": ("Logos", "Logo", "logo"),
    "banners": ("Banners", "Banner", "banner"),
    "sets": ("Sets", None, "picture"),
    "compare": ("Before & after", None, "picture"),  # the type is chosen
}


@bp.get("/library/posters")
def custom_posters_page():
    state = custom_posters.import_state()
    folder = custom_posters.settings().get("folder")
    options = custom_posters.prompt_options()
    written, count = [], None
    if request.args.get("prompts"):
        titles = custom_posters.prompt_titles(
            options["titles"], options["skip_done"], options["kinds"]
        )
        count = len(titles)
        written = custom_posters.prompts(
            custom_posters.describe(
                titles, options["kinds"], options["skip_done"], options["originals"]
            ),
            batch=options["batch"],
            photos=options["photos"],
            people=options["people"],
            style=options["style"],
            output=folder or "the folder Curatarr imports posters from",
        )
    sort = _sort()
    accounts = _accounts()
    ribbon = custom_posters.ribbon_settings()
    viewers_of = {
        who: [v for v, seen in (ribbon["sees"] or {}).items() if who in seen]
        for who, _name in accounts
    }
    from .artwork_prompts import APPROACHES

    return render_template(
        "custom_posters.html",
        approaches=APPROACHES,
        groups=custom_posters.gallery_groups(sort),
        sort=sort,
        sorts=custom_posters.gallery_sorts(sort),
        folder=folder,
        import_accounts=custom_posters.settings().get("accounts") or [],
        unmatched=sorted(state["unmatched"].items()),
        checked=state.get("at"),
        options=options,
        accounts=accounts,
        ribbon=ribbon,
        ribbon_viewers_of=viewers_of,
        avatar_uploaded={
            who: custom_posters.has_uploaded_avatar(who) for who, _name in accounts
        },
        ribbon_mixed=any(
            0 < len(viewers_of[who]) < len(accounts) - 1 for who, _name in accounts
        ),
        written=written,
        count=count,
        fallbacks=custom_posters.fallbacks(),
        kinds=custom_posters.KINDS,
        kind_names=custom_posters.KIND_NAMES,
    )


@bp.post("/library/posters/ribbons")
def custom_posters_ribbons():
    options = custom_posters.save_ribbon_settings(request.form, _accounts())
    flash(
        "Favourite ribbons saved; Jellyfin apps show them within a couple of minutes."
        if options["enabled"]
        else "Favourite ribbons are off.",
        "success",
    )
    return redirect(url_for("main.custom_posters_page") + "#ribbons")


@bp.post("/library/posters/avatar")
def custom_posters_avatar():
    """An account's picture on ribbons: uploaded, or removed (back to its
    Jellyfin profile picture, or its initials)."""
    who = request.form.get("account") or ""
    if who not in dict(_accounts()):
        abort(400)
    upload = request.files.get("picture")
    try:
        if request.form.get("remove"):
            custom_posters.save_avatar(who, None)
            flash("Picture removed.", "success")
        elif upload and upload.filename:
            custom_posters.save_avatar(who, upload.read())
            flash(
                "Picture saved; ribbons show it within a couple of minutes.", "success"
            )
        else:
            flash("Choose a picture first.", "warning")
    except ValueError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("main.custom_posters_page") + "#ribbons")


@bp.get("/library/posters/avatar/<account>.jpg")
def custom_posters_avatar_image(account):
    from .artwork import _avatar

    if account not in dict(_accounts()):
        abort(404)
    picture = custom_posters.avatar_picture(account)
    disc = _avatar(picture, custom_posters.account_name(account), 96)
    output = BytesIO()
    disc.save(output, format="PNG")
    return send_file(BytesIO(output.getvalue()), mimetype="image/png", max_age=0)


@bp.get("/library/posters/ribbon-preview.jpg")
def custom_posters_ribbon_preview():
    """The ribbon as it would look, on a real poster from the library (a
    plain stand-in when Jellyfin can't be reached)."""
    from PIL import Image

    options = custom_posters.ribbon_settings()
    poster, leaving = custom_posters.preview_poster()
    if poster is None:
        blank = BytesIO()
        Image.new("RGB", (500, 750), "#2b3a4a").save(blank, format="JPEG")
        poster = blank.getvalue()
    people = _accounts()[:2] or [("sam", "Sam")]
    household = request.args.get("household") == "1"
    picture = custom_posters.draw_ribbon(
        poster,
        [i for i, _name in people],
        [name for _id, name in people],
        options,
        new=bool(options["new_days"]) and not household,
        household=household,
        large=request.args.get("size") == "large",
        leaving=leaving,
    )
    return send_file(BytesIO(picture), mimetype="image/jpeg", max_age=0)


@bp.post("/library/posters/prompts")
def custom_posters_prompts():
    try:
        custom_posters.save_prompt_options(request.form)
    except ValueError as exc:
        flash(str(exc), "warning")
    return redirect(url_for("main.custom_posters_page", prompts=1) + "#prompts")


@bp.post("/library/posters/settings")
def custom_posters_settings():
    try:
        known = dict(_accounts())
        custom_posters.save_settings(
            request.form.get("folder"),
            [a for a in request.form.getlist("accounts") if a in known],
        )
    except ValueError as exc:
        flash(str(exc), "danger")
    else:
        flash(
            "Import folder saved; new pictures there are put on within minutes.",
            "success",
        )
    return redirect(url_for("main.custom_posters_page"))


@bp.get("/library/posters/<poster_id>.jpg")
def custom_poster_image(poster_id):
    poster = db.session.get(CustomPoster, poster_id)
    if not poster or not Path(poster.image_path).exists():
        abort(404)
    from . import sized

    return sized.send(
        poster.image_path, poster_id, custom_posters.mimetype(poster.image_type)
    )


@bp.post("/library/posters/fallbacks")
def custom_posters_fallbacks():
    custom_posters.save_fallbacks(request.form)
    flash("Saved; Jellyfin apps show the change within a couple of minutes.", "success")
    return redirect(url_for("main.custom_posters_page") + "#fallbacks")


def _back(media):
    if request.form.get("back") == "gallery":
        return redirect(url_for("main.custom_posters_page"))
    return redirect(url_for("main.title", media_id=media.id) + "#poster")


@bp.post("/titles/<media_id>/poster")
def title_poster_upload(media_id):
    media = db.session.get(MediaIdentity, media_id)
    if not media:
        abort(404)
    upload = request.files.get("poster")
    if not upload or not upload.filename:
        flash("Choose a picture to upload first.", "warning")
        return _back(media)
    user_id = request.form.get("for") or None
    whole = user_id == "set"  # whoever sees the title's set of pictures
    if user_id and not whole and user_id not in dict(_accounts()):
        abort(400)
    people = [user_id]
    if whole:
        sets = picture_sets.view(media)
        if len(sets["sets"]) != 1 or sets["off"]:
            abort(400)
        people = list(sets["sets"][0]["people"])
        user_id = next((p for p in people if p), None)
    kind = request.form.get("kind") or "Primary"
    if kind not in custom_posters.KINDS:
        abort(400)
    noun = custom_posters.KIND_NAMES[kind]
    try:
        data = upload.read()
        for person in people:
            custom_posters.apply(media, data, "Uploaded", user_id=person, kind=kind)
    except (ValueError, IntegrationError) as exc:
        db.session.rollback()
        flash(f"Couldn't put that {noun} on: {exc}", "danger")
    else:
        who = ", ".join(
            custom_posters.account_name(p) if p else "everyone" for p in people
        )
        flash(
            f"{media.title} has its new {noun} for {who}. Jellyfin apps may show "
            "their cached copy for a little while"
            + (
                "; other accounts keep the usual one (needs the Curatarr plugin)."
                if None not in people
                else "."
            ),
            "success",
        )
    return _back(media)


@bp.post("/titles/<media_id>/pictures")
def title_pictures(media_id):
    """A title's pictures as one set (picture_sets.py): give them to someone,
    take them away, take one off for everybody, reset, or undo a reset."""
    media = db.session.get(MediaIdentity, media_id)
    if not media or not media.jellyfin_id:
        abort(404)
    form, names = request.form, dict(_accounts())
    now = custom_posters.for_title(media.id, None)

    def chosen(ids):
        rows = [db.session.get(CustomPoster, i) for i in ids]
        if not rows or any(r is None or r.media_identity_id != media.id for r in rows):
            abort(400)
        return rows

    def person(value):
        if value == picture_sets.EVERYONE:
            return None
        if value not in names and value not in {p.jellyfin_user_id for p in now}:
            abort(400)
        return value

    def called(user_id):
        return custom_posters.account_name(user_id) if user_id else "Everyone else"

    if form.get("add"):
        who = person(form["add"])
        failed = picture_sets.give(media, chosen(form.getlist("poster")), who)
        said = f"{called(who)} now sees these pictures."
    elif form.get("remove"):
        who = person(form["remove"])
        failed = picture_sets.take_off([p for p in now if p.jellyfin_user_id == who])
        said = f"{called(who)} sees the usual pictures again."
    elif form.get("drop"):
        (poster,) = chosen([form["drop"]])
        noun = custom_posters.KIND_NAMES.get(poster.image_type, "picture")
        failed = picture_sets.take_off(picture_sets.same(media, poster))
        said = f"The custom {noun} is off for everyone."
    elif form.get("reset"):
        failed = picture_sets.take_off(now)
        said = f"{media.title} has its original pictures again."
    elif form.get("back"):
        failed = picture_sets.put_back(media)
        said = "The custom pictures are back."
    else:
        abort(400)
    if failed:
        said = ""
        failed = ["Not all of it could be done:", *dict.fromkeys(failed)]
    if form.get("listed") == "part":
        return render_template(
            "_title_pictures.html",
            media=media,
            pics=picture_sets.view(media),
            picture_kinds=custom_posters.KINDS,
            picture_names=custom_posters.KIND_NAMES,
            said=said,
            failed=failed,
        )
    flash(" ".join(failed) or said, "danger" if failed else "success")
    if form.get("page") == "gallery":
        return redirect(url_for("main.custom_posters_page") + "#pictures")
    return redirect(url_for("main.title", media_id=media.id) + "#poster")


@bp.post("/titles/<media_id>/poster/restore")
def title_poster_restore(media_id):
    media = db.session.get(MediaIdentity, media_id)
    chosen = request.form.getlist("poster")
    posters = (
        [db.session.get(CustomPoster, p) for p in chosen]
        if chosen
        else [custom_posters.active(media_id)]
    )
    if (
        not media
        or not posters
        or any(
            p is None or p.media_identity_id != media.id or not p.active
            for p in posters
        )
    ):
        abort(404)
    said = []
    for poster in posters:
        try:
            said.append(custom_posters.restore(poster))
        except (ValueError, IntegrationError) as exc:
            db.session.rollback()
            flash(f"Couldn't restore the poster: {exc}", "danger")
    if said:
        flash(" ".join(said), "success")
    return _back(media)


def _plugin_allowed() -> bool:
    from .services import setting

    token = setting("webhook_token")
    supplied = request.headers.get("X-Curatarr-Token", "")
    return bool(token) and hmac.compare_digest(supplied, token)


def _bare(item_id) -> str:
    return str(item_id or "").replace("-", "").lower()


@bp.get("/api/v1/jellyfin/posters")
def jellyfin_posters():
    """Each account's own posters: which item, whose, and the tag to use."""
    if not _plugin_allowed():
        abort(403)
    try:
        version = int(request.args.get("v") or 1)
    except ValueError:
        version = 1
    posters = custom_posters.plugin_list(version)
    return jsonify({"posters": posters, "version": min(version, 2)})


@bp.get("/api/v1/jellyfin/segments")
def jellyfin_segments():
    """Skip segments changed since ``after`` (segments.changed_since), for
    Curatarr's Jellyfin plugin to give Jellyfin."""
    from . import segments

    if not _plugin_allowed():
        abort(403)
    try:
        after = max(0, int(request.args.get("after") or 0))
    except ValueError:
        after = 0
    return jsonify(segments.changed_since(after))


@bp.get("/api/v1/jellyfin/posters/<path:poster_id>.jpg")
def jellyfin_poster_image(poster_id):
    if not _plugin_allowed():
        abort(403)
    try:
        size = request.args.get("size")
        picture = custom_posters.plugin_picture(
            poster_id,
            large=size == "large",
            wide=size == "wide",
            plain=request.args.get("plain") == "1",
        )
    except (IntegrationError, ValueError, OSError):
        abort(503)  # Jellyfin's poster couldn't be read: the plugin tries again
    if picture is None:
        abort(404)
    kind = "Logo" if poster_id.startswith("logo.") else "Primary"
    return send_file(
        BytesIO(picture), mimetype=custom_posters.mimetype(kind), max_age=300
    )
