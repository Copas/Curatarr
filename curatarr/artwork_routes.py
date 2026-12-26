"""Posters → Generate, Jobs, Review, Batches, Workers and Benchmarks
(artwork_jobs.py, artwork_bench.py), and the API artwork workers use.

The worker API's requests carry the worker's own token (``Authorization:
Bearer …``), checked here; routes.guard_request lets them past the form token
and sign-in. Everything else is for administrators only, as every page
outside routes.HOUSEHOLD_PAGES is.
"""

import json
from pathlib import Path

from flask import (
    Response,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from sqlalchemy import case
from sqlalchemy.exc import OperationalError

from . import artwork_jobs, artwork_prompts, custom_posters, db
from .integrations import IntegrationError
from .models import (
    ArtworkBatch,
    ArtworkCandidate,
    ArtworkImage,
    ArtworkJob,
    ArtworkWorker,
    MediaIdentity,
)
from .routes import NAV_SECTIONS, PUBLIC_ENDPOINTS, bp

WORKER_ENDPOINTS = {
    "main.artwork_worker_hello",
    "main.artwork_worker_claim",
    "main.artwork_worker_progress",
    "main.artwork_worker_reference",
    "main.artwork_worker_result",
    "main.artwork_worker_fail",
}
PUBLIC_ENDPOINTS.update(WORKER_ENDPOINTS)
for _endpoint in (
    "main.artwork_generate",
    "main.artwork_looks",
    "main.artwork_jobs",
    "main.artwork_job",
    "main.artwork_review",
    "main.artwork_batches",
    "main.artwork_workers",
    "main.artwork_benchmarks",
    "main.artwork_benchmark_compare",
    "main.artwork_compare",
):
    NAV_SECTIONS[_endpoint] = "pictures"
PER_PAGE = 20


# --- The worker API ---------------------------------------------------------


@bp.errorhandler(OperationalError)
def artwork_worker_busy(exc):
    """The database busy (SQLite has one writer): a worker's request is
    asked again shortly instead of failing with a server error."""
    if not request.path.startswith("/api/v1/artwork/worker/"):
        raise exc
    db.session.rollback()
    return jsonify({"error": "Curatarr is busy; try again shortly."}), 503


def _worker() -> ArtworkWorker:
    worker = artwork_jobs.authenticate(request.headers.get("Authorization"))
    if worker is None:
        abort(401)
    return worker


def _json() -> dict:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


@bp.post("/api/v1/artwork/worker/hello")
def artwork_worker_hello():
    """A worker's heartbeat: what it can do, and how it's doing."""
    return jsonify(artwork_jobs.heartbeat(_worker(), _json()))


@bp.post("/api/v1/artwork/worker/claim")
def artwork_worker_claim():
    data = _json()
    try:
        slots = int(data.get("slots") or 1)
    except (TypeError, ValueError):
        slots = 1
    ready = [e for e in data.get("ready") or [] if isinstance(e, str)]
    return jsonify({"tasks": artwork_jobs.claim(_worker(), slots, ready)})


@bp.post("/api/v1/artwork/worker/tasks/<image_id>/progress")
def artwork_worker_progress(image_id):
    return jsonify(artwork_jobs.report(_worker(), image_id, _json()))


@bp.get("/api/v1/artwork/worker/tasks/<image_id>/references/<int:number>")
def artwork_worker_reference(image_id, number):
    path = artwork_jobs.reference_path(_worker(), image_id, number)
    if path is None:
        abort(404)
    return send_file(path, max_age=0)


@bp.post("/api/v1/artwork/worker/tasks/<image_id>/result")
def artwork_worker_result(image_id):
    worker = _worker()
    upload = request.files.get("picture")
    if upload is None:
        abort(400)
    try:
        meta = json.loads(request.form.get("meta") or "{}")
    except ValueError:
        meta = {}
    if not isinstance(meta, dict):
        meta = {}
    data = upload.read(artwork_jobs.MAX_RESULT + 1)
    result = artwork_jobs.submit(worker, image_id, data, meta)
    return jsonify(result), (200 if result["ok"] else 409)


@bp.post("/api/v1/artwork/worker/tasks/<image_id>/fail")
def artwork_worker_fail(image_id):
    return jsonify(artwork_jobs.fail(_worker(), image_id, _json()))


# --- Pages ------------------------------------------------------------------


def _accounts():
    from .poster_routes import _accounts as accounts

    return accounts()


def _who() -> str | None:
    from .auth import current_user

    return (current_user() or {}).get("name")


FORM_KEY = "artwork_form"


def _remembered(form: str) -> dict:
    """What this person chose on ``form`` last time, to start from."""
    from .auth import current_user
    from .custom_posters import current_style
    from .services import setting

    who = (current_user() or {}).get("id") or "anyone"
    values = dict(setting(f"{FORM_KEY}:{form}:{who}") or {})
    if values.get("style"):
        values["style"] = current_style(values["style"])
    return values


def _remember(form: str, values: dict) -> None:
    from .auth import current_user
    from .services import set_setting

    who = (current_user() or {}).get("id") or "anyone"
    set_setting(f"{FORM_KEY}:{form}:{who}", values)
    db.session.commit()


def _page() -> int:
    try:
        return max(1, int(request.args.get("page") or 1))
    except ValueError:
        return 1


def _common() -> dict:
    return {
        "live_key": artwork_jobs.live_key,
        "default_audience": artwork_jobs.default_audience,
        "set_audience": artwork_jobs.set_audience,
        "job_key": artwork_jobs.job_key,
        "head_key": artwork_jobs.head_key,
        "overview": artwork_jobs.overview(),
        "usage_limit": artwork_jobs.usage_limit(),
        "resets_at": artwork_jobs.resets_at,
        "kinds": custom_posters.KINDS,
        "kind_names": custom_posters.KIND_NAMES,
        "approaches": artwork_prompts.APPROACHES,
        "state_names": artwork_jobs.STATE_NAMES,
        "job_state_names": artwork_jobs.JOB_STATE_NAMES,
        "engines": artwork_jobs.engines(),
        "default_look": _default_look(),
        "saved_looks": _saved_looks(),
        "look_values": _look_values(),
    }


def _look_values() -> dict:
    """{look key: its settings as the form shows them}, for the page's look
    picker and Restore the default."""
    values = {"default": _look_form(_default_look())}
    for look in _saved_looks():
        values[f"saved:{look['id']}"] = _look_form(look)
    return values


def _default_look():
    from . import looks

    return looks.default()


def _saved_looks():
    from . import looks

    return looks.looks()


def _engine_label(engine: str) -> str:
    if engine == "auto":
        return "Best available"
    info = artwork_jobs.engine_info(engine)
    return info["label"] if info else engine


@bp.get("/library/posters/generate")
def artwork_generate():
    options = custom_posters.prompt_options()
    chosen = [
        m
        for m in (
            db.session.get(MediaIdentity, media_id)
            for media_id in request.args.getlist("media")
        )
        if m is not None
    ]
    from . import looks

    # Choices about titles carry over; the settings start from the default
    # look (or the look Try it names) every time.
    remembered = _remembered("generate")
    key = request.args.get("look") or "default"
    saved = {
        k: remembered[k] for k in ("kinds", "accounts", "worker") if k in remembered
    }
    saved |= _look_form(looks.chosen(key)) | {"look": key}
    photos = request.args.get("photos", saved["photos"])
    engines = artwork_jobs.engines()
    local = [e for e in engines if not e["external"]]
    # Only an outside service (Codex) on offer: it's the one to choose.
    suggested = engines[0]["engine"] if engines and not local else "auto"
    if saved.get("engine") in {e["engine"] for e in engines} or local:
        suggested = saved.get("engine") or "auto"
    return render_template(
        "artwork_generate.html",
        suggested=suggested,
        saved=saved,
        options=options,
        chosen=chosen,
        photos=photos,
        people=artwork_prompts.people_in(photos),
        most_people=artwork_prompts.MAX_PEOPLE,
        accounts=_accounts(),
        workers=db.session.query(ArtworkWorker).order_by(ArtworkWorker.name).all(),
        engine_label=_engine_label,
        **_common(),
    )


@bp.get("/library/posters/generate/people")
def artwork_people():
    """Who's in a reference photos folder, for Generate's cast picker."""
    folder = (request.args.get("folder") or "").strip()
    people = artwork_prompts.people_in(folder)
    return jsonify(
        {
            "folder": folder,
            "found": bool(folder) and Path(folder).is_dir(),
            "most": artwork_prompts.MAX_PEOPLE,
            "people": [
                {
                    "name": name,
                    "photos": len(files),
                    "thumb": url_for(
                        "main.artwork_person_photo", folder=folder, name=name
                    ),
                }
                for name, files in people.items()
            ],
        }
    )


@bp.get("/library/posters/generate/people/photo")
def artwork_person_photo():
    """A small copy of someone's first reference photo. Only a photo the
    folder's listing names (people_in), so this can't read other files."""
    from io import BytesIO

    from PIL import Image, ImageOps, UnidentifiedImageError

    folder = (request.args.get("folder") or "").strip()
    files = artwork_prompts.people_in(folder).get(request.args.get("name") or "")
    if not files:
        abort(404)
    try:
        with Image.open(files[0]) as image:
            image = ImageOps.exif_transpose(image).convert("RGB")
            image.thumbnail((240, 240))
            out = BytesIO()
            image.save(out, format="JPEG", quality=85)
    except (OSError, UnidentifiedImageError):
        abort(404)
    out.seek(0)
    return send_file(out, mimetype="image/jpeg", max_age=3600)


@bp.get("/library/posters/generate/find")
def artwork_find_titles():
    """Titles matching what's typed, for the Generate page's title picker."""
    text = (request.args.get("q") or "").strip()
    if len(text) < 2:
        return jsonify({"titles": []})
    rows = (
        db.session.query(MediaIdentity)
        .filter(
            MediaIdentity.title.ilike(f"%{text}%"),
            MediaIdentity.jellyfin_id.isnot(None),
            MediaIdentity.missing_since.is_(None),
        )
        .order_by(MediaIdentity.title)
        .limit(15)
        .all()
    )
    return jsonify(
        {
            "titles": [
                {
                    "id": m.id,
                    "title": m.label,
                    "kind": "TV show" if m.media_type == "series" else "film",
                }
                for m in rows
            ]
        }
    )


OPTION_FIELDS = (
    "photos",
    "cast",
    "style",
    "originals",
    "external_ok",
    "engine",
    "approach",
)


def _look(form) -> tuple[dict, str]:
    """(job options, engine) for a run: what the form's fields say, or, from a
    link that sends none of them, the look it names (``look=saved:<id>``) or
    the default look, so a link can't blank the settings. ``extra`` (this
    run's own note) goes after the look and isn't kept."""
    from . import looks

    key = form.get("look") or "default"
    started = looks.chosen(key)
    if any(field in form for field in OPTION_FIELDS):
        options = _job_options(form)
        engine = form.get("engine") or "auto"
    else:
        options = _look_options(started)
        engine = started["engine"]
    extra = " ".join((form.get("extra") or "").split())[:300]
    if extra:
        options["style"] = f"{options['style']} {extra}".strip()
        options["extra"] = extra
    options["look"] = key if key.startswith("saved:") else "default"
    options["look_name"] = started.get("name") or "Default"
    return options, engine


def _look_options(look) -> dict:
    """A saved look's settings as job options."""
    return {
        "photos": look["photos"],
        "cast": list(look["cast"]),
        "style": look["style"],
        "originals": look["originals"],
        "external_ok": look["external_ok"],
        "approach": look["approach"],
    }


def _look_form(look) -> dict:
    """A look's settings as the Generate form shows them."""
    return _look_options(look) | {
        "cast": ", ".join(look["cast"]),
        "engine": look["engine"],
    }


def _job_options(form) -> dict:
    cast = [n.strip() for n in (form.get("cast") or "").split(",") if n.strip()]
    return {
        "photos": (form.get("photos") or "").strip(),
        "cast": cast[: artwork_prompts.MAX_PEOPLE],
        "style": " ".join((form.get("style") or "").split())[:600],
        "originals": form.get("originals") in {"on", "1"},
        "external_ok": form.get("external_ok") in {"on", "1"},
        "approach": "story" if form.get("approach") == "story" else "original",
    }


def _scope(form) -> list[str]:
    known = dict(_accounts())
    return [a for a in form.getlist("accounts") if a in known]


@bp.post("/library/posters/generate")
def artwork_generate_submit():
    titles = [
        m
        for m in (
            db.session.get(MediaIdentity, i) for i in request.form.getlist("media")
        )
        if m is not None
    ]
    if not titles:
        flash("Choose at least one title.", "warning")
        return redirect(url_for("main.artwork_generate"))
    kinds = request.form.getlist("kinds")
    options, engine = _look(request.form)
    remembered = {
        "kinds": kinds,
        "accounts": _scope(request.form),
        "worker": request.form.get("worker") or "",
    }
    _remember("generate", _remembered("generate") | remembered)
    if options["photos"] and not Path(options["photos"]).is_dir():
        flash(f"Curatarr can't find the folder {options['photos']}.", "danger")
        return redirect(url_for("main.artwork_generate", media=[m.id for m in titles]))
    worker = request.form.get("worker") or None
    if worker and db.session.get(ArtworkWorker, worker) is None:
        abort(400)
    made = 0
    try:
        for media in titles:
            artwork_jobs.create_job(
                media,
                kinds,
                accounts=_scope(request.form),
                engine=engine,
                worker_id=worker,
                options=options,
                created_by=_who(),
            )
            made += 1
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        return redirect(url_for("main.artwork_generate", media=[m.id for m in titles]))
    flash(
        f"Queued pictures for {made} title{'' if made == 1 else 's'}. They're "
        "listed below as they're made; nothing changes in Jellyfin until you "
        "approve them.",
        "success",
    )
    return redirect(url_for("main.artwork_jobs"))


def _jobs_query(state=None, purpose="library"):
    """Jobs, newest first."""
    query = db.session.query(ArtworkJob).filter(ArtworkJob.purpose == purpose)
    if state:
        query = query.filter(ArtworkJob.state == state)
    return query.order_by(ArtworkJob.created_at.desc())


def _queue_order(state=None, purpose="library"):
    """Jobs in the order they're worked: those being made, then those
    waiting as a worker picks them (moved up first, then oldest), then the
    rest, newest first."""
    query = db.session.query(ArtworkJob).filter(ArtworkJob.purpose == purpose)
    if state:
        query = query.filter(ArtworkJob.state == state)
    group = case(
        (ArtworkJob.state == "generating", 0),
        (ArtworkJob.state == "pending", 1),
        else_=2,
    )
    queued = ArtworkJob.state.in_(("generating", "pending"))
    return query.order_by(
        group,
        case((queued, ArtworkJob.priority), else_=0).desc(),
        case((queued, ArtworkJob.created_at), else_=None),
        ArtworkJob.created_at.desc(),
    )


@bp.get("/library/posters/jobs", endpoint="artwork_jobs")
def artwork_jobs_page():
    state = request.args.get("state") or None
    if state and state not in artwork_jobs.JOB_STATE_NAMES:
        state = None
    query = _queue_order(state)
    total = query.count()
    page = _page()
    jobs = query.offset((page - 1) * PER_PAGE).limit(PER_PAGE).all()
    context = {
        "jobs": jobs,
        "state": state,
        "page": page,
        "pages": max(1, -(-total // PER_PAGE)),
        "total": total,
        "engine_label": _engine_label,
        "live": any(j.state in ("pending", "generating") for j in jobs),
        "waiting": _jobs_query()
        .filter(ArtworkJob.state.in_(("pending", "generating")))
        .count(),
        "reasons": _reasons(jobs),
        "failed_groups": artwork_jobs.failed_summary()
        if state in (None, "failed")
        else [],
        **_common(),
    }
    if request.args.get("fragment"):
        return render_template("_artwork_jobs.html", **context)
    return render_template("artwork_jobs.html", **context)


def _reasons(jobs) -> dict:
    """{picture: why it's waiting} for the pictures of ``jobs`` that wait."""
    found = {}
    for job in jobs:
        for image in job.images:
            reason = artwork_jobs.waiting_reason(image)
            if reason:
                found[image.id] = reason
    return found


def _versions(images) -> dict:
    """{picture: every version of it someone sees now, and who}."""
    accounts = _accounts()
    return {
        i.id: artwork_jobs.in_use(i.job.media_identity_id, i.kind, accounts)
        for i in images
        if i.job.media_identity_id
    }


def _audience(form):
    """(everyone, accounts) ticked on an approve form, or (None, None) when
    it doesn't say (then it's whom the job was made for)."""
    if "everyone" not in form and "who" not in form and "audience" not in form:
        return None, None
    return form.get("everyone") in {"on", "1"}, _scope_list(form.getlist("who"))


def _scope_list(ids) -> list[str]:
    known = dict(_accounts())
    return [a for a in ids if a in known]


def _existing(job: ArtworkJob, kind: str):
    """What the title shows now for ``kind``, to compare with: its custom
    picture (the first account's, or everyone's)."""
    if job.media is None:
        return None
    for user_id in job.accounts or [None]:
        poster = custom_posters.active(job.media_identity_id, user_id, kind)
        if poster:
            return poster
    return None


@bp.get("/library/posters/jobs/<job_id>")
def artwork_job(job_id):
    job = db.session.get(ArtworkJob, job_id)
    if job is None:
        abort(404)
    context = {
        "job": job,
        "existing_by_kind": {i.kind: _existing(job, i.kind) for i in job.images},
        "versions": _versions(job.images),
        "account_list": _accounts(),
        "engine_label": _engine_label,
        "accounts": dict(_accounts()),
        "live": job.state in ("pending", "generating"),
        "reasons": _reasons([job]),
        **_common(),
    }
    if request.args.get("fragment"):
        return render_template("_artwork_job.html", **context)
    return render_template("artwork_job.html", **context)


@bp.get("/library/posters/review")
def artwork_review():
    query = (
        db.session.query(ArtworkImage)
        .join(ArtworkJob)
        .filter(ArtworkImage.state == "review", ArtworkJob.purpose == "library")
        .order_by(ArtworkImage.finished_at)
    )
    total = query.count()
    pages = max(1, -(-total // PER_PAGE))
    # Dealt-with pictures leave the list, so a later page can run out: show
    # the last one that has any.
    page = min(_page(), pages)
    images = query.offset((page - 1) * PER_PAGE).limit(PER_PAGE).all()
    return render_template(
        "_artwork_review_list.html"
        if request.args.get("fragment")
        else "artwork_review.html",
        images=images,
        existing_by_image={i.id: _existing(i.job, i.kind) for i in images},
        versions=_versions(images),
        account_list=_accounts(),
        page=page,
        pages=pages,
        total=total,
        engine_label=_engine_label,
        **_common(),
    )


@bp.post("/library/posters/review/approve-all")
def artwork_review_approve_all():
    """Approve every picture on a page of Review at once (``image`` ids),
    each for whom it's ticked for (``everyone-<id>``, ``who-<id>``, sent by
    the page), else whom it would be ticked for."""
    approved, problems = 0, []
    for image_id in request.form.getlist("image"):
        image = db.session.get(ArtworkImage, image_id)
        if image is None or image.state != "review":
            continue  # dealt with meanwhile
        waiting = [c for c in image.candidates if c.decision is None and c.path]
        if not waiting:
            continue
        if f"audience-{image.id}" in request.form:
            everyone = request.form.get(f"everyone-{image.id}") in {"on", "1"}
            accounts = _scope_list(request.form.getlist(f"who-{image.id}"))
        else:
            everyone, accounts = artwork_jobs.default_audience(image)
        title = image.job.media.title if image.job.media else "Untitled"
        try:
            artwork_jobs.approve(waiting[-1], _who(), everyone, accounts)
            approved += 1
        except (ValueError, IntegrationError, OSError) as exc:
            db.session.rollback()
            problems.append(f"{title}, its {custom_posters._noun(image.kind)}: {exc}")
    if approved:
        _say(
            f"Approved {approved} picture{'' if approved == 1 else 's'}; "
            f"{'it is' if approved == 1 else 'they are'} on in Jellyfin.",
            "success",
        )
    for problem in problems:
        _say(f"Not approved: {problem}", "warning")
    if not approved and not problems:
        _say("Nothing on the page was waiting for review.", "success")
    return _done(url_for("main.artwork_review"))


@bp.get("/library/posters/candidates/<candidate_id>.<ext>")
def artwork_candidate_image(candidate_id, ext):
    candidate = db.session.get(ArtworkCandidate, candidate_id)
    if candidate is None or not candidate.path or not Path(candidate.path).is_file():
        abort(404)
    from . import sized

    return sized.send(candidate.path, f"c-{candidate_id}")


@bp.get("/library/posters/images/<image_id>/references/<int:number>")
def artwork_image_reference(image_id, number):
    """A reference picture a task was given, to compare a likeness with."""
    image = db.session.get(ArtworkImage, image_id)
    references = ((image.task or {}).get("references") or []) if image else []
    if not 1 <= number <= len(references):
        abort(404)
    path = Path(references[number - 1]["path"])
    if not path.is_file():
        abort(404)
    return send_file(path, max_age=300)


def _async() -> bool:
    """Sent from the page in the background (artwork-actions.js)."""
    return request.headers.get("X-Curatarr-Async") == "1"


def _say(message: str, category: str = "success") -> None:
    """A message for the person: answered with, or flashed for the next page."""
    if _async():
        request.environ.setdefault("curatarr.said", []).append((category, message))
    else:
        flash(message, category)


def _done(default):
    """The answer to an action: its messages, from the page; else back to it."""
    if not _async():
        return _back(default)
    said = request.environ.get("curatarr.said", [])
    return jsonify(
        {
            "ok": not any(c in ("danger", "warning") for c, _m in said),
            "messages": [{"category": c, "text": m} for c, m in said],
            "review": artwork_jobs.overview()["review"],
        }
    )


def _back(default):
    target = request.form.get("back") or ""
    if target.startswith("/library/posters/") and "//" not in target:
        return redirect(target)
    return redirect(default)


@bp.post("/library/posters/candidates/<candidate_id>/<action>")
def artwork_candidate_action(candidate_id, action):
    candidate = db.session.get(ArtworkCandidate, candidate_id)
    if candidate is None:
        abort(404)
    job = candidate.image.job
    back = url_for("main.artwork_job", job_id=job.id)
    feedback = request.form.get("feedback")
    title = job.media.title if job.media else "It"
    what = f"{title}, its {custom_posters._noun(candidate.image.kind)}"
    try:
        if action == "approve":
            everyone, accounts = _audience(request.form)
            _say(artwork_jobs.approve(candidate, _who(), everyone, accounts), "success")
        elif action == "reject":
            artwork_jobs.reject(candidate, feedback, again=False)
            _say(f"{what}: turned down; nothing changed in Jellyfin.", "success")
        elif action == "again":
            artwork_jobs.reject(candidate, feedback, again=True)
            _say(f"{what}: being made again.", "success")
        else:
            abort(404)
    except (ValueError, IntegrationError, OSError) as exc:
        db.session.rollback()
        _say(f"Couldn't do that: {exc}", "danger")
    return _done(back)


@bp.post("/library/posters/images/<image_id>/again")
def artwork_image_again(image_id):
    image = db.session.get(ArtworkImage, image_id)
    if image is None:
        abort(404)
    try:
        artwork_jobs.regenerate(image, request.form.get("feedback"))
        title = image.job.media.title if image.job.media else "It"
        _say(f"{title}, its {custom_posters._noun(image.kind)}: being made again.")
    except ValueError as exc:
        _say(str(exc), "warning")
    return _done(url_for("main.artwork_job", job_id=image.job_id))


@bp.post("/library/posters/jobs/<job_id>/engine")
def artwork_job_engine(job_id):
    job = db.session.get(ArtworkJob, job_id)
    if job is None:
        abort(404)
    try:
        count = artwork_jobs.set_engine(
            job,
            request.form.get("engine") or "auto",
            request.form.get("external_ok") in {"on", "1"},
        )
    except ValueError as exc:
        _say(str(exc), "warning")
    else:
        _say(
            f"{_engine_label(job.engine)} makes its {count} waiting "
            f"picture{'' if count == 1 else 's'}.",
            "success",
        )
    return _done(url_for("main.artwork_job", job_id=job.id))


@bp.post("/library/posters/originals/logos")
def artwork_original_logos():
    """Everyone back on each film's own logo, and no generated logos to come:
    made from the film's own art, a logo only comes back as the original."""
    cancelled = artwork_jobs.cancel_kind("Logo")
    try:
        restored = custom_posters.restore_kind("Logo")
    except (IntegrationError, OSError) as exc:
        db.session.rollback()
        _say(f"Couldn't put every original logo back: {exc}", "danger")
        return _done(url_for("main.custom_posters_page"))
    said = f"Put back the original logo on {restored} picture{'' if restored == 1 else 's'}"
    if cancelled:
        said += f", and cancelled {cancelled} logo{'' if cancelled == 1 else 's'} not made yet"
    _say(
        said
        + ". The generated ones are kept and can be put on again from a title's page."
    )
    return _done(url_for("main.custom_posters_page"))


@bp.get("/library/posters/status")
def artwork_status():
    return render_template("_artwork_status.html", **_common())


@bp.post("/library/posters/jobs/cancel-waiting")
def artwork_jobs_cancel_waiting():
    jobs, pictures = artwork_jobs.cancel_waiting()
    if jobs:
        _say(
            f"Cancelled {pictures} picture{'' if pictures == 1 else 's'} in "
            f"{jobs} job{'' if jobs == 1 else 's'}. Any waiting for review stay.",
            "success",
        )
    else:
        _say("Nothing was waiting.", "success")
    return _done(url_for("main.artwork_jobs"))


@bp.post("/library/posters/jobs/failed/<action>")
def artwork_jobs_failed(action):
    kind = request.form.get("kind") or None
    if kind and kind not in {k for k, *_rest in artwork_jobs.FAILURE_KINDS}:
        abort(400)
    if action == "retry":
        count = artwork_jobs.retry_failed(kind)
        _say(
            f"{count} picture{'' if count == 1 else 's'} back in the queue.", "success"
        )
    elif action == "clear":
        count = artwork_jobs.clear_failed(kind)
        _say(
            f"Cleared {count} failed picture{'' if count == 1 else 's'}; the titles "
            "keep the pictures they have.",
            "success",
        )
    else:
        abort(404)
    return _done(url_for("main.artwork_jobs", state="failed"))


@bp.post("/library/posters/jobs/<job_id>/<action>")
def artwork_job_action(job_id, action):
    job = db.session.get(ArtworkJob, job_id)
    if job is None:
        abort(404)
    try:
        if action == "approve":
            everyone, accounts = _audience(request.form)
            done = artwork_jobs.approve_set(job, _who(), everyone, accounts)
            _say(" ".join(done) or "Nothing was waiting for review.", "success")
        elif action == "cancel":
            count = artwork_jobs.cancel_job(job)
            _say(f"Cancelled {count} picture{'' if count == 1 else 's'}.", "success")
        elif action == "retry":
            count = artwork_jobs.retry_job(job)
            _say(f"Trying {count} again.", "success")
        elif action == "first":
            artwork_jobs.prioritise(job)
            _say("It's next in the queue.", "success")
        else:
            abort(404)
    except (ValueError, IntegrationError, OSError) as exc:
        db.session.rollback()
        _say(f"Couldn't do that: {exc}", "danger")
    return _done(url_for("main.artwork_job", job_id=job.id))


@bp.get("/library/posters/batches")
def artwork_batches():
    options = custom_posters.prompt_options()
    preview = None
    spec = None
    if request.args.get("preview"):
        spec = _batch_spec(request.args)
        _remember("batch", spec)
        titles = artwork_jobs.batch_titles(spec)
        preview = {"count": len(titles), "titles": titles[:50]}
    else:
        # The titles chosen carry over; the settings start from the default.
        look = _default_look()
        spec = {
            "titles": options["titles"],
            "kinds": options["kinds"],
            "accounts": [],
            "skip_done": True,
            "alternatives": False,
            "worker": None,
        }
        spec |= _remembered("batch")
        spec |= {
            "options": _look_options(look),
            "engine": look["engine"],
            "look": "default",
            "extra": "",
        }
    batches = (
        db.session.query(ArtworkBatch)
        .filter_by(purpose="library")
        .order_by(ArtworkBatch.created_at.desc())
        .limit(30)
        .all()
    )
    return render_template(
        "artwork_batches.html",
        options=options,
        batches=batches,
        progress={b.id: artwork_jobs.batch_progress(b) for b in batches},
        preview=preview,
        spec=spec,
        accounts=_accounts(),
        workers=db.session.query(ArtworkWorker).order_by(ArtworkWorker.name).all(),
        engine_label=_engine_label,
        **_common(),
    )


@bp.get("/library/posters/house")
def artwork_house():
    return redirect(url_for("main.artwork_looks"))


@bp.get("/library/posters/looks")
def artwork_looks():
    """The default look, saved looks with what they were tried on, a form
    for a new (or changed) look, and earlier default looks."""
    from . import looks

    saved_looks = looks.looks()
    editing = looks.get(request.args.get("edit") or "")
    draft = dict(editing) if editing else looks.default() | {"name": ""}
    return render_template(
        "artwork_looks.html",
        built_in=looks.built_in(),
        trials=_trials([f"saved:{look['id']}" for look in saved_looks]),
        draft=draft,
        editing=editing,
        history=looks.history(),
        original_take=artwork_jobs.original_take_note(),
        engine_label=_engine_label,
        **_common(),
    )


@bp.post("/library/posters/looks/original-take")
def artwork_look_original_take():
    from . import looks

    looks.save_original_take(request.form.get("note"))
    _say("Saved the note for original takes.", "success")
    return _done(url_for("main.artwork_looks"))


def _trials(keys, per_look=8) -> dict[str, list]:
    """{look key: its latest jobs}, from the last few hundred jobs."""
    found: dict[str, list] = {key: [] for key in keys}
    for job in _jobs_query().limit(400):
        key = (job.options or {}).get("look")
        if key in found and len(found[key]) < per_look:
            found[key].append(job)
    return found


def _checked_look(form):
    """The settings from a Looks form, or None (and a message) when unusable."""
    from . import looks

    values = looks.clean(form)
    if not values["style"]:
        _say("A look needs its words written in.", "warning")
        return None
    if values["photos"] and not Path(values["photos"]).is_dir():
        _say(f"Curatarr can't find the folder {values['photos']}.", "danger")
        return None
    return values


@bp.post("/library/posters/looks/default")
def artwork_look_default_save():
    from . import looks

    values = _checked_look(request.form)
    if values is not None:
        looks.save_default(values, _who())
        _say("Saved the default look. The one before is kept below.", "success")
    return _done(url_for("main.artwork_looks"))


@bp.post("/library/posters/looks/default/built-in")
def artwork_look_default_built_in():
    from . import looks

    looks.restore_built_in(_who())
    _say("The default look has Curatarr's built-in words again.", "success")
    return _done(url_for("main.artwork_looks"))


@bp.post("/library/posters/looks/default/restore/<int:index>")
def artwork_look_default_restore(index):
    from . import looks

    try:
        looks.restore(index, _who())
    except ValueError as exc:
        _say(str(exc), "warning")
    else:
        _say("Put back: that earlier version is the default look again.", "success")
    return _done(url_for("main.artwork_looks"))


@bp.post("/library/posters/looks")
def artwork_look_save():
    from . import looks

    values = _checked_look(request.form)
    if values is None:
        return _done(url_for("main.artwork_looks"))
    try:
        look = looks.save_look(
            values,
            request.form.get("name"),
            _who(),
            look_id=request.form.get("id") or None,
        )
    except ValueError as exc:
        _say(str(exc), "warning")
    else:
        _say(f"Saved {look['name']}. Try it on a few titles from its card.", "success")
    return _done(url_for("main.artwork_looks"))


@bp.post("/library/posters/looks/<look_id>/<action>")
def artwork_look_action(look_id, action):
    from . import looks

    if action not in ("default", "delete"):
        abort(404)
    try:
        if action == "default":
            look = looks.make_default(look_id, _who())
            _say(f"{look['name']} is the default look now.", "success")
        else:
            look = looks.delete_look(look_id)
            _say(f"Deleted the look {look['name']}.", "success")
    except ValueError as exc:
        _say(str(exc), "warning")
    return _done(url_for("main.artwork_looks"))


def _batch_spec(form) -> dict:
    which = form.get("titles") or "favourites"
    if not (
        which in ("favourites", "movies", "shows", "remake")
        or which.startswith("favourites:")
    ):
        which = "favourites"
    worker = form.get("worker") or None
    if worker and db.session.get(ArtworkWorker, worker) is None:
        worker = None
    options, engine = _look(form)
    return {
        "titles": which,
        "kinds": [k for k in custom_posters.KINDS if k in form.getlist("kinds")]
        or ["Primary"],
        "accounts": _scope(form),
        "skip_done": form.get("skip_done") in {"on", "1"},
        "alternatives": form.get("alternatives") in {"on", "1"},
        "engine": engine,
        "worker": worker,
        "options": options,
        "look": options.get("look") or "default",
        "extra": options.get("extra", ""),
    }


@bp.post("/library/posters/batches")
def artwork_batch_create():
    spec = _batch_spec(request.form)
    _remember("batch", spec)
    if spec["options"]["photos"] and not Path(spec["options"]["photos"]).is_dir():
        flash(f"Curatarr can't find the folder {spec['options']['photos']}.", "danger")
        return redirect(url_for("main.artwork_batches"))
    engine = artwork_jobs.engine_info(spec["engine"]) if spec["engine"] else None
    if (
        engine
        and engine["external"]
        and spec["options"]["photos"]
        and not spec["options"]["external_ok"]
    ):
        flash(
            f"{engine['label']} sends the reference photos to an outside service. "
            "Tick the box that allows it, or choose a local engine.",
            "danger",
        )
        return redirect(url_for("main.artwork_batches"))
    try:
        batch = artwork_jobs.create_batch(
            spec, name=request.form.get("name"), created_by=_who()
        )
    except ValueError as exc:
        flash(str(exc), "warning")
        return redirect(url_for("main.artwork_batches"))
    flash(
        f"Started: {len(batch.media_ids)} title"
        f"{'' if len(batch.media_ids) == 1 else 's'}, a few at a time.",
        "success",
    )
    return redirect(url_for("main.artwork_batches"))


@bp.post("/library/posters/batches/<batch_id>/<action>")
def artwork_batch_action(batch_id, action):
    batch = db.session.get(ArtworkBatch, batch_id)
    if batch is None or action not in ("pause", "resume", "cancel", "retry"):
        abort(404)
    artwork_jobs.set_batch_state(batch, action)
    flash(
        {
            "pause": "Paused.",
            "resume": "Resumed.",
            "cancel": "Cancelled.",
            "retry": "Trying the failed ones again.",
        }[action],
        "success",
    )
    return redirect(url_for("main.artwork_batches"))


@bp.get("/library/posters/workers")
def artwork_workers():
    return render_template(
        "artwork_workers.html",
        workers=db.session.query(ArtworkWorker).order_by(ArtworkWorker.name).all(),
        settings=artwork_jobs.settings(),
        online=artwork_jobs.online,
        token=None,
        new_worker=None,
        server=request.host_url.rstrip("/"),
        engine_label=_engine_label,
        **_common(),
    )


@bp.post("/library/posters/workers")
def artwork_worker_create():
    name = (request.form.get("name") or "").strip()
    if not name:
        flash("Give the worker a name.", "warning")
        return redirect(url_for("main.artwork_workers"))
    try:
        jobs = int(request.form.get("max_jobs") or 1)
    except ValueError:
        jobs = 1
    worker, token = artwork_jobs.create_worker(name, jobs)
    return _show_token(worker, token)


def _setup_command(token: str) -> str:
    """The one command that sets a worker up on a computer and starts it:
    this installation's own program when it's run here, else the one on the
    PATH (where the worker's installed on another computer)."""
    import shlex
    import sys

    from .artwork_worker.cli import stable

    here = Path(sys.executable).parent / "curatarr-artwork-worker"
    program = str(stable(here)) if here.is_file() else "curatarr-artwork-worker"
    server = request.host_url.rstrip("/")
    return (
        f"{shlex.quote(program)} setup --server {shlex.quote(server)} "
        f"--token {shlex.quote(token)} --service"
    )


def _show_token(worker, token):
    return render_template(
        "artwork_workers.html",
        workers=db.session.query(ArtworkWorker).order_by(ArtworkWorker.name).all(),
        settings=artwork_jobs.settings(),
        online=artwork_jobs.online,
        token=token,
        new_worker=worker,
        command=_setup_command(token),
        server=request.host_url.rstrip("/"),
        engine_label=_engine_label,
        **_common(),
    )


@bp.post("/library/posters/workers/<worker_id>/<action>")
def artwork_worker_action(worker_id, action):
    worker = db.session.get(ArtworkWorker, worker_id)
    if worker is None:
        abort(404)
    if action == "token":
        return _show_token(worker, artwork_jobs.new_token(worker))
    if action == "enable":
        worker.enabled = True
    elif action == "disable":
        worker.enabled = False
    elif action == "jobs":
        try:
            worker.max_jobs = max(1, min(int(request.form.get("max_jobs") or 1), 8))
        except ValueError:
            pass
    else:
        abort(404)
    db.session.commit()
    flash("Saved.", "success")
    return redirect(url_for("main.artwork_workers"))


@bp.post("/library/posters/workers/settings")
def artwork_settings_save():
    artwork_jobs.save_settings(request.form)
    for kind in custom_posters.KINDS:
        if f"default-{kind}" in request.form:
            artwork_jobs.set_default_engine(
                kind, request.form.get(f"default-{kind}") or None
            )
    flash("Saved.", "success")
    return redirect(url_for("main.artwork_workers"))


# --- Benchmarks -------------------------------------------------------------


@bp.get("/library/posters/benchmarks")
def artwork_benchmarks():
    from . import artwork_bench

    runs = (
        db.session.query(ArtworkBatch)
        .filter_by(purpose="benchmark")
        .order_by(ArtworkBatch.created_at.desc())
        .limit(20)
        .all()
    )
    run = None
    if request.args.get("run"):
        run = db.session.get(ArtworkBatch, request.args["run"])
    elif runs:
        run = runs[0]
    return render_template(
        "artwork_benchmarks.html",
        runs=runs,
        run=run,
        results=artwork_bench.results(run) if run else None,
        scenarios=artwork_bench.SCENARIOS,
        smoke=artwork_bench.SMOKE,
        aspects=artwork_bench.ASPECTS,
        ratings_of=artwork_bench.ratings_of,
        options=custom_posters.prompt_options(),
        saved=_remembered("benchmark"),
        defaults=artwork_jobs.settings().get("defaults") or {},
        engine_label=_engine_label,
        **_common(),
    )


@bp.post("/library/posters/benchmarks")
def artwork_benchmark_start():
    from . import artwork_bench

    photos = (request.form.get("photos") or "").strip()
    if photos and not Path(photos).is_dir():
        flash(f"Curatarr can't find the folder {photos}.", "danger")
        return redirect(url_for("main.artwork_benchmarks"))
    cast = [n.strip() for n in (request.form.get("cast") or "").split(",") if n.strip()]
    _remember(
        "benchmark",
        {
            "engines": request.form.getlist("engines"),
            "scenarios": request.form.getlist("scenarios"),
            "photos": photos,
            "cast": ", ".join(cast),
            "external_ok": request.form.get("external_ok") in {"on", "1"},
        },
    )
    try:
        run = artwork_bench.start(
            request.form.getlist("engines"),
            request.form.getlist("scenarios"),
            photos=photos,
            cast=cast,
            external_ok=request.form.get("external_ok") in {"on", "1"},
            by=_who(),
        )
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "warning")
        return redirect(url_for("main.artwork_benchmarks"))
    flash(f"Started: {len(run.jobs)} jobs.", "success")
    return redirect(url_for("main.artwork_benchmarks", run=run.id))


@bp.post("/library/posters/benchmarks/<run_id>/cancel")
def artwork_benchmark_cancel(run_id):
    run = db.session.get(ArtworkBatch, run_id)
    if run is None or run.purpose != "benchmark":
        abort(404)
    for job in run.jobs:
        artwork_jobs.cancel_job(job)
    run.state = "cancelled"
    db.session.commit()
    flash("Cancelled what hadn't been made.", "success")
    return redirect(url_for("main.artwork_benchmarks", run=run.id))


@bp.post("/library/posters/benchmarks/rate/<candidate_id>")
def artwork_benchmark_rate(candidate_id):
    from . import artwork_bench

    candidate = db.session.get(ArtworkCandidate, candidate_id)
    if candidate is None:
        abort(404)
    artwork_bench.rate(
        candidate,
        {a: request.form.get(a) for a in artwork_bench.ASPECTS},
        request.form.get("notes"),
        _who(),
    )
    flash("Rated.", "success")
    return _back(url_for("main.artwork_benchmarks"))


@bp.get("/library/posters/benchmarks/compare")
def artwork_benchmark_compare():
    from . import artwork_bench

    run = (
        db.session.get(ArtworkBatch, request.args["run"])
        if request.args.get("run")
        else None
    )
    found = artwork_bench.pair(run)
    return render_template(
        "artwork_compare.html",
        pair=found,
        run=run,
        scenario=(
            artwork_bench.scenario((found[0].image.job.options or {}).get("scenario"))
            if found
            else None
        ),
        **_common(),
    )


@bp.post("/library/posters/benchmarks/compare")
def artwork_benchmark_choose():
    from . import artwork_bench

    try:
        comparison = artwork_bench.compare(
            request.form.get("left"),
            request.form.get("right"),
            request.form.get("winner"),
            request.form.get("notes"),
            _who(),
        )
    except ValueError as exc:
        flash(str(exc), "warning")
    else:
        left = db.session.get(ArtworkCandidate, comparison.left_id)
        right = db.session.get(ArtworkCandidate, comparison.right_id)
        flash(
            f"Saved. A was {_engine_label(left.engine)}; B was "
            f"{_engine_label(right.engine)}.",
            "success",
        )
    return redirect(
        url_for("main.artwork_benchmark_compare", run=request.form.get("run") or None)
    )


@bp.post("/library/posters/benchmarks/default")
def artwork_benchmark_default():
    kind = request.form.get("kind")
    if kind not in custom_posters.KINDS:
        abort(400)
    engine = request.form.get("engine") or None
    artwork_jobs.set_default_engine(kind, engine)
    flash(
        f"{_engine_label(engine) if engine else 'Automatic'} now makes "
        f"{custom_posters.KIND_NAMES[kind]}s when a job leaves it to Curatarr.",
        "success",
    )
    return _back(url_for("main.artwork_benchmarks"))


# --- Compare with the current pictures ---------------------------------------


@bp.get("/library/posters/compare")
def artwork_compare():
    from . import artwork_compare as compare

    return render_template(
        "artwork_compare_current.html",
        matchup=compare.next_matchup(),
        remaining=compare.remaining(),
        results=compare.results(),
        engine_label=_engine_label,
        **_common(),
    )


@bp.post("/library/posters/compare")
def artwork_compare_choose():
    from . import artwork_compare as compare

    try:
        choice = compare.record(
            request.form.get("candidate"),
            request.form.get("current"),
            request.form.get("winner"),
            request.form.get("notes"),
            _who(),
        )
    except ValueError as exc:
        flash(str(exc), "warning")
    else:
        new_side = "A" if request.form.get("new_left") == "1" else "B"
        old_side = "B" if new_side == "A" else "A"
        engine = _engine_label(choice.candidate.engine or "")
        flash(
            f"Saved. {new_side} was the new one ({engine}); {old_side} the one it "
            "has now.",
            "success",
        )
    return redirect(url_for("main.artwork_compare"))


@bp.get("/library/posters/compare/current/<poster_id>")
def artwork_compare_current_image(poster_id):
    from . import artwork_compare as compare
    from .models import CustomPoster

    poster = db.session.get(CustomPoster, poster_id)
    path = compare.current_file(poster) if poster else None
    if path is None:
        abort(404)
    return send_file(path, max_age=3600)


@bp.post("/library/posters/compare/undo")
def artwork_compare_undo():
    from . import artwork_compare as compare

    flash(
        "Took back your last choice."
        if compare.undo_last()
        else "Nothing to take back.",
        "success",
    )
    return redirect(url_for("main.artwork_compare"))


@bp.post("/library/posters/prompts/generate")
def artwork_generate_from_prompts():
    """The Posters page's prompt options, made by a worker as a batch
    instead of copied into an AI by hand."""
    options = custom_posters.prompt_options()
    spec = {
        "titles": options["titles"],
        "kinds": options["kinds"],
        "accounts": custom_posters.settings().get("accounts") or [],
        "skip_done": options["skip_done"],
        "alternatives": request.form.get("alternatives") in {"on", "1"},
        "engine": "auto",
        "worker": None,
        "options": {
            "photos": options["photos"],
            "cast": [],
            "style": options["style"],
            "originals": options["originals"],
            "external_ok": False,
            "approach": options.get("approach", "original"),
        },
    }
    if request.form.get("engine") == "codex/image":
        # The button says the photos go to OpenAI: that's the permission.
        spec["engine"] = "codex/image"
        spec["options"]["external_ok"] = True
    try:
        batch = artwork_jobs.create_batch(
            spec,
            name="Alternatives to compare"
            if spec["alternatives"]
            else "From the prompts",
            created_by=_who(),
        )
    except ValueError as exc:
        flash(str(exc), "warning")
        return redirect(url_for("main.custom_posters_page") + "#prompts")
    flash(
        f"Started: {len(batch.media_ids)} title"
        f"{'' if len(batch.media_ids) == 1 else 's'}, made by your workers a few at "
        "a time. Each waits for your review.",
        "success",
    )
    return redirect(url_for("main.artwork_batches"))


@bp.get("/library/posters/now/<media_id>/<kind>")
def artwork_jellyfin_picture(media_id, kind):
    """A title's own picture of ``kind`` as Jellyfin shows it now, to compare
    with a new one."""
    from io import BytesIO

    from .services import client

    media = db.session.get(MediaIdentity, media_id)
    if media is None or not media.jellyfin_id or kind not in custom_posters.KINDS:
        abort(404)
    try:
        data = custom_posters._current(client("jellyfin"), media.jellyfin_id, kind)
    except IntegrationError:
        data = None
    if not data:
        # Most titles have no banner or logo in Jellyfin: a picture saying so,
        # in that kind's shape, not a broken one where "Now" goes.
        return Response(
            _none_yet(kind),
            mimetype="image/svg+xml",
            headers={"Cache-Control": "max-age=300"},
        )
    return send_file(BytesIO(data), mimetype=custom_posters.mimetype(kind), max_age=300)


# Each kind's shape (width, height), for the "none yet" picture.
SHAPES = {
    "Primary": (400, 600),
    "Thumb": (640, 360),
    "Backdrop": (640, 360),
    "Banner": (760, 140),
    "Logo": (640, 250),
}


def _none_yet(kind) -> str:
    from markupsafe import escape

    width, height = SHAPES.get(kind, (640, 360))
    noun = escape(custom_posters.KIND_NAMES.get(kind, "picture"))
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" role="img" aria-label="No {noun} in Jellyfin">'
        f'<rect width="100%" height="100%" rx="12" fill="#1f2733"/>'
        f'<text x="50%" y="50%" fill="#d4dbe5" font-family="system-ui, sans-serif" '
        f'font-size="{max(18, min(height, width) // 6)}" text-anchor="middle" '
        f'dominant-baseline="middle">No {noun} in Jellyfin yet</text></svg>'
    )


# --- Live updates, without reloading the page --------------------------------


@bp.get("/library/posters/live")
def artwork_live():
    """Fingerprints of the pictures, job rows and job tops a page shows, and
    their pictures' progress: the page redraws only what changed."""
    images = [
        i
        for i in (
            db.session.get(ArtworkImage, x)
            for x in (request.args.get("images") or "").split(",")[:200]
            if x
        )
        if i is not None
    ]
    jobs = [
        j
        for j in (
            db.session.get(ArtworkJob, x)
            for x in (request.args.get("jobs") or "").split(",")[:100]
            if x
        )
        if j is not None
    ]
    every = images + [i for j in jobs for i in j.images]
    return jsonify(
        {
            "images": {i.id: artwork_jobs.live_key(i) for i in images},
            "rows": {j.id: artwork_jobs.job_key(j) for j in jobs},
            "heads": {j.id: artwork_jobs.head_key(j) for j in jobs},
            "progress": {i.id: i.progress for i in every},
            "active": any(i.state in artwork_jobs.ACTIVE for i in every),
        }
    )


@bp.get("/library/posters/images/<image_id>/panel")
def artwork_image_panel(image_id):
    """One picture's panel, redrawn when it changes."""
    image = db.session.get(ArtworkImage, image_id)
    if image is None:
        abort(404)
    back = request.args.get("back") or url_for("main.artwork_job", job_id=image.job_id)
    if not back.startswith("/library/posters/"):
        back = url_for("main.artwork_job", job_id=image.job_id)
    return render_template(
        "_artwork_image.html",
        image=image,
        back=back,
        versions=_versions([image]),
        account_list=_accounts(),
        reasons=_reasons([image.job]),
        engine_label=_engine_label,
        **_common(),
    )


@bp.get("/library/posters/jobs/<job_id>/row")
def artwork_job_row(job_id):
    job = db.session.get(ArtworkJob, job_id)
    if job is None:
        abort(404)
    return render_template(
        "_artwork_job_row.html",
        job=job,
        reasons=_reasons([job]),
        engine_label=_engine_label,
        **_common(),
    )


@bp.get("/library/posters/jobs/<job_id>/top")
def artwork_job_top(job_id):
    job = db.session.get(ArtworkJob, job_id)
    if job is None:
        abort(404)
    return render_template(
        "_artwork_job_top.html",
        job=job,
        back=url_for("main.artwork_job", job_id=job.id),
        accounts=dict(_accounts()),
        account_list=_accounts(),
        engine_label=_engine_label,
        **_common(),
    )
