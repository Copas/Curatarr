"""Chapter enrichment: post-import jobs that add chapters to files without them.

This is maintenance, never acquisition. The worker queues files Sonarr/Radarr
finished importing (or files an admin selects), and runs each job in a
background thread so a long transcription never delays the lifecycle cycle.
Database leases cap concurrent jobs across processes.

Order of preference for a file with no chapters: Smart (transcript + Ollama),
then scene-aligned, then fixed intervals. Existing chapters are left alone
unless the library opts out of preserving them, and Curatarr only removes or
regenerates chapters it can show it wrote (see ChapterState).
"""

import json
import logging
import os
import re
import shutil
import threading
import time
import traceback
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

from flask import current_app
from sqlalchemy import and_, case, func, or_, update
from sqlalchemy.exc import IntegrityError, OperationalError, PendingRollbackError

from . import db, leases, subtitle_sync, throttle
from .chapters import (
    DEFAULTS,
    GENERATED_STATUSES,
    GENERATION_VERSION,
    GLOBAL_DEFAULTS,
    Chapter,
    ChapterConfigError,
    InvalidChapters,
    chapter_file_text,
    config_hash,
    effective_config,
    fingerprint,
    fixed_interval_plan,
    named_breaks_plan,
    numbered_only,
    poor_chapters,
    scene_aligned_plan,
    semantic_plan,
    timestamp,
    validate_chapters,
    validate_global_options,
    validate_layer,
)
from .integrations import IntegrationError
from .mediafile import (
    MediaInfo,
    MediaToolError,
    can_write,
    detect_scenes,
    export_chapters_xml,
    ffmetadata,
    mp4_title,
    probe,
    remove_chapters,
    remove_command,
    restore_chapters_xml,
    write_chapters,
    write_command,
)
from .models import ChapterState, Library, MediaIdentity, MediaPart, utcnow
from .semantic import LanguageModelUnavailable
from .services import _as_datetime, audit, client, set_setting, setting
from .subtitles import TIMING as SUBTITLE_TIMING
from .subtitles import TRANSCRIPTION as SUBTITLE_TRANSCRIPTION
from .subtitles import (
    cues_from,
    digest,
    embedded_english,
    generated_path,
    made_with,
    read_text,
    sidecar_english,
    srt_text,
)
from .subtitles import describe as describe_subtitles
from .subtitles import only_retimed as subtitles_retimed
from .subtitles import outdated as subtitles_outdated

log = logging.getLogger("curatarr.chapters")

WRITE_ACTIONS = {"auto", "generate", "regenerate", "remove"}
SUBTITLE_ACTIONS = {"subtitles", "remove_subtitles"}
ACTIONS = WRITE_ACTIONS | SUBTITLE_ACTIONS | {"preview", "scan", "recap"}
FINAL_STATUSES = {
    "existing",
    "generated_semantic",
    "generated_scene_aligned",
    "generated_fixed",
    "skipped_short",
    "unsupported_container",
    "dry_run",
    "removed",
}
MAX_ATTEMPTS = 3
RETRY_MINUTES = 30
DEFER_MINUTES = 15
LEASE_SECONDS = 600
# Skip-marker checks run back to back in a slot, a batch per slot. Small, so
# an episode someone starts watching is picked up within minutes, not after
# a long batch, and so the re-checks kept queued spread over several slots
# (with 10 a batch and 5 queued, one slot took them all: two episodes were
# checked at a time though eight were allowed, and a library-wide recheck
# took days).
RECAP_BATCH = 3
RECHECK_QUEUED = 12  # re-checks kept queued for the skip-marker slots
RECHECK_REST = timedelta(hours=6)  # before an episode is re-checked again
# …or one someone's about to watch: a new rule's recheck reaches it now, not
# hours later because an earlier rule's recheck asked for it this evening.
RECHECK_REST_SOON = timedelta(minutes=15)
SCAN_BATCH = 200
IMPORT_COMMANDS = {
    "DownloadedEpisodesScan",
    "DownloadedMoviesScan",
    "ProcessMonitoredDownloads",
    "ManualImport",
    "RenameFiles",
    "RenameSeries",
    "RenameMovie",
    "MoveSeries",
    "MoveMovie",
    "RescanSeries",
    "RescanMovie",
}


# --- Settings ---------------------------------------------------------------


def global_layer() -> dict:
    return setting("chapter_settings", {}) or {}


def library_layers() -> dict:
    return setting("chapter_library_settings", {}) or {}


def options() -> dict:
    return validate_global_options(setting("chapter_options", {}) or {})


def config_for(library_id: str) -> dict:
    return effective_config(global_layer(), library_layers().get(library_id))


def _record_enabled_since():
    """When each library's chapter generation was switched on.

    Automatic processing of new media starts from this moment, so enabling the
    feature never sweeps the existing library.
    """
    since = dict(setting("chapter_enabled_since", {}) or {})
    now = utcnow().isoformat()
    changed = False
    for library in db.session.query(Library).all():
        if not library.managed:
            continue
        enabled = config_for(library.id)["enabled"]
        if enabled and library.id not in since:
            since[library.id] = now
            changed = True
        elif not enabled and library.id in since:
            del since[library.id]
            changed = True
    if changed:
        set_setting("chapter_enabled_since", since)


FIELD_PATHS = {
    "minimum_duration_minutes": ("minimum_duration_minutes",),
    "target_spacing_minutes": ("target_spacing_minutes",),
    "minimum_spacing_minutes": ("minimum_spacing_minutes",),
    "maximum_spacing_minutes": ("maximum_spacing_minutes",),
    "preserve_existing": ("preserve_existing",),
    "replace_poor": ("replace_poor",),
    "scene_detection": ("fallback", "scene_detection"),
    "fixed_intervals": ("fallback", "fixed_intervals"),
    "semantic_enabled": ("semantic", "enabled"),
    "whisper_model": ("semantic", "model"),
    "llm_model": ("semantic", "llm_model"),
    "semantic_names": ("naming", "semantic_names"),
    "fallback_format": ("naming", "fallback_format"),
    "new_media": ("processing", "new_media"),
    "existing_library": ("processing", "existing_library"),
    "dry_run": ("processing", "dry_run"),
    "subtitles_enabled": ("subtitles", "enabled"),
    "subtitles_pictures": ("subtitles", "replace_pictures"),
    "subtitles_sync": ("subtitles", "check_sync"),
    "subtitles_reading": ("subtitles", "reading"),
}


def _template_value(path):
    value = DEFAULTS
    for key in path:
        value = value[key]
    return value


def _assign(layer, path, value):
    target = layer
    for key in path[:-1]:
        target = target.setdefault(key, {})
    target[path[-1]] = value


def parse_layer(form, *, library: bool) -> dict:
    """Form fields to a stored layer; blank/inherit leaves a library field unset."""
    layer: dict = {}
    mode = (form.get("chapter_mode") or "").strip()
    if mode == "disabled":
        layer["enabled"] = False
    elif mode in {"navigation", "smart"}:
        layer["enabled"] = True
        layer["mode"] = mode
    elif mode not in {"", "inherit"} or not library:
        raise ChapterConfigError("Choose a chapter mode")
    for field_name, path in FIELD_PATHS.items():
        expected = _template_value(path)
        raw = form.get(field_name)
        if isinstance(expected, bool):
            if library:
                raw = (raw or "").strip()
                if raw in {"", "inherit"}:
                    continue
                if raw not in {"true", "false"}:
                    raise ChapterConfigError(f"Invalid {field_name}")
                _assign(layer, path, raw == "true")
            else:
                # Global checkboxes: absent means off.
                _assign(layer, path, raw in {"true", "on", "1"})
            continue
        raw = (raw or "").strip()
        if field_name == "whisper_model" and raw == "default":
            continue  # follow the recommended model, even when it changes
        if raw in {"", "inherit"}:
            if library or field_name in {"llm_model", "subtitles_reading"}:
                continue
            raise ChapterConfigError(f"{field_name.replace('_', ' ')} is required")
        if isinstance(expected, int):
            try:
                _assign(layer, path, int(raw))
            except ValueError as exc:
                raise ChapterConfigError(f"Invalid {field_name}") from exc
        else:
            _assign(layer, path, raw)
    return validate_layer(layer)


def parse_options(form) -> dict:
    values = {}
    for key in ("concurrency", "settle_minutes", "skip_lead_seconds"):
        raw = (form.get(key) or "").strip()
        if raw:
            try:
                values[key] = int(raw)
            except ValueError as exc:
                raise ChapterConfigError(f"Invalid {key}") from exc
    raw = (form.get("scene_threshold") or "").strip()
    if raw:
        try:
            values["scene_threshold"] = float(raw)
        except ValueError as exc:
            raise ChapterConfigError("Invalid scene threshold") from exc
    for key in ("ollama_url", "whisper_device"):
        raw = (form.get(key) or "").strip()
        if raw:
            values[key] = raw
    # A checkbox sends nothing when unticked, so only a form that showed it
    # (marked by the hidden field) may turn it off. A page loaded before the
    # option existed would otherwise switch it off when saved.
    for key in (
        "pause_during_playback",
        "movie_credits_only",
        "episode_identity_check",
        "dub_check",
        "dub_replace_automatically",
        "dub_remove_other_languages",
        "file_check",
        "file_replace_automatically",
        "compat_audio",
        "browser_audio",
        "fix_default_audio",
        "english_default_audio",
        "english_only_audio",
        "finish_at_credits",
        "seek_repair",
        "subtitle_tracks",
        "pace_rebuilds",
    ):
        if f"{key}_shown" in form:
            values[key] = form.get(key) in {"true", "on", "1"}
        else:
            values[key] = options()[key]
    if "subtitle_languages" in form:
        values["subtitle_languages"] = [
            code.strip().lower()
            for code in re.split(r"[,\s]+", form.get("subtitle_languages") or "")
            if code.strip()
        ] or ["eng"]
    else:
        values["subtitle_languages"] = options()["subtitle_languages"]
    mappings = []
    for line in (form.get("path_mappings") or "").splitlines():
        if not line.strip():
            continue
        if "=>" not in line:
            raise ChapterConfigError('Write path mappings as "arr path => local path"')
        arr, local = (part.strip() for part in line.split("=>", 1))
        mappings.append({"arr": arr, "local": local})
    values["path_mappings"] = mappings
    return validate_global_options(values)


def save_settings(library, form):
    if library is None:
        layer = parse_layer(form, library=False)
        new_options = parse_options(form)
        # Validate every library against the new global layer before saving.
        for library_layer in library_layers().values():
            effective_config(layer, library_layer)
        set_setting("chapter_settings", layer)
        set_setting("chapter_options", new_options)
    else:
        layer = parse_layer(form, library=True)
        effective_config(global_layer(), layer)
        layers = dict(library_layers())
        if layer:
            layers[library.id] = layer
        else:
            layers.pop(library.id, None)
        set_setting("chapter_library_settings", layers)
    _record_enabled_since()


def flatten(config: dict) -> dict:
    """A (possibly partial) layer keyed by form field name."""
    values = {}
    for field_name, path in FIELD_PATHS.items():
        value = config
        for key in path:
            value = value.get(key) if isinstance(value, dict) else None
        values[field_name] = value
    return values


def form_values(library=None) -> dict:
    """Current values for the settings page, flattened to form field names."""
    layer = library_layers().get(library.id, {}) if library else global_layer()
    shown = layer if library else effective_config(layer)
    values = flatten(shown)
    if library:
        values["chapter_mode"] = (
            None
            if "enabled" not in layer and "mode" not in layer
            else ("disabled" if layer.get("enabled") is False else layer.get("mode"))
        )
    else:
        values["chapter_mode"] = shown["mode"] if shown["enabled"] else "disabled"
        values["whisper_model"] = (layer.get("semantic") or {}).get(
            "model"
        ) or "default"
    return values


# --- Paths and safety checks ------------------------------------------------


def local_path(arr_path: str | None, mappings=None) -> str | None:
    """Translate an arr-side path to this host's path (longest prefix wins)."""
    if not arr_path:
        return None
    mappings = options()["path_mappings"] if mappings is None else mappings
    best = None
    for mapping in mappings:
        prefix = mapping["arr"].rstrip("/\\")
        matches = arr_path == prefix or arr_path.startswith(
            (prefix + "/", prefix + "\\")
        )
        if matches and (best is None or len(prefix) > len(best["arr"].rstrip("/\\"))):
            best = mapping
    if not best:
        return arr_path
    rest = arr_path[len(best["arr"].rstrip("/\\")) :].replace("\\", "/")
    return best["local"].rstrip("/") + rest


def jellyfin_item_id(part: MediaPart, media: MediaIdentity) -> str | None:
    if part.jellyfin_id:
        return part.jellyfin_id
    return media.jellyfin_id if part.kind == "movie_file" else None


def _records(payload):
    if isinstance(payload, dict):
        return payload.get("records") or []
    return payload or []


def import_activity(part: MediaPart, media: MediaIdentity, info: MediaInfo, settle):
    """Why the file might still be changing, or None when it is safe to edit.

    Fails closed: if Sonarr/Radarr/Jellyfin cannot be asked, the file waits.
    """
    age = time.time() - info.mtime
    if age < settle * 60:
        return (
            f"The file changed {round(age / 60)} minutes ago; waiting for it to settle"
        )
    try:
        if media.media_type == "series":
            arr, key, ident = client("sonarr"), "seriesId", media.sonarr_id
        else:
            arr, key, ident = client("radarr"), "movieId", media.radarr_id
        for record in _records(arr.queue()):
            if record.get(key) != ident:
                continue
            episode = record.get("episodeId")
            if (
                media.media_type == "series"
                and episode
                and (episode != part.sonarr_episode_id)
            ):
                continue
            return "A download for this title is still in the Sonarr/Radarr queue"
        for command in arr.commands() or []:
            if command.get("status") not in {"started", "queued"}:
                continue
            if command.get("name") not in IMPORT_COMMANDS:
                continue
            body = command.get("body") or {}
            targets = (
                {body.get("seriesId"), body.get("movieId")}
                | set(body.get("seriesIds") or [])
                | set(body.get("movieIds") or [])
            )
            targets.discard(None)
            if not targets or ident in targets:
                return f"Sonarr/Radarr is running {command.get('name')}"
        item_id = jellyfin_item_id(part, media)
        if item_id:
            for session in client("jellyfin").sessions() or []:
                if (session.get("NowPlayingItem") or {}).get("Id") == item_id:
                    return "Someone is playing this file in Jellyfin"
    except IntegrationError as exc:
        return f"Could not confirm the import is finished ({exc})"
    return None


# --- Analysis ---------------------------------------------------------------


def cache_dir() -> Path:
    path = Path(current_app.instance_path) / "chapters"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _scene_cache_path(info: MediaInfo, threshold: float) -> Path:
    import hashlib

    key = hashlib.sha256(
        f"{info.path}|{info.size}|{int(info.mtime)}|{threshold}".encode()
    ).hexdigest()[:32]
    return cache_dir() / "scenes" / f"{key}.json"


def scene_changes(info: MediaInfo, threshold: float):
    path = _scene_cache_path(info, threshold)
    if path.exists():
        try:
            return [tuple(row) for row in json.loads(path.read_text())], True
        except (OSError, ValueError):
            pass
    scenes = detect_scenes(info.path, threshold)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(scenes))
    return scenes, False


def _language_model(config, opts):
    from .semantic import Ollama

    return Ollama(opts["ollama_url"], config["semantic"]["llm_model"])


def analyse(
    info: MediaInfo,
    config: dict,
    opts: dict,
    *,
    every_method=False,
    llm=None,
    context="",
    find_recap=None,
    keep_starts=None,
):
    """Plan chapters, falling back Smart → scene-aligned → fixed intervals.

    With ``keep_starts`` (a file's own, just-numbered chapter breaks) only
    those are named from the transcript; there is nothing to fall back to.

    ``find_recap(segments, scenes, model)`` returns a recaps.Recap or None; a
    recap becomes a "Previously On" first chapter in the Smart plan.

    With ``every_method`` all three are attempted for a preview. Returns a
    dict with the chosen plan, every attempt, and the scene/transcript data.
    """
    started = time.monotonic()
    result = {
        "duration": info.duration,
        "scenes": None,
        "scene_error": None,
        "transcript": None,
        "attempts": [],
        "plans": {},
        "chosen": None,
        "recap": None,
    }
    smart = config["mode"] == "smart" and config["semantic"]["enabled"]
    scenes = None
    if keep_starts is not None:
        pass  # the breaks are already there: no scenes to look for
    elif config["fallback"]["scene_detection"] or smart or every_method:
        try:
            raw, was_cached = scene_changes(info, opts["scene_threshold"])
            scenes = [time_ for time_, _score in raw]
            result["scenes"] = {
                "count": len(raw),
                "cached": was_cached,
                "threshold": opts["scene_threshold"],
                "changes": [[t, s] for t, s in raw],
            }
        except MediaToolError as exc:
            result["scene_error"] = str(exc)

    def attempt(method, build):
        try:
            plan = build()
            validate_chapters(plan.chapters, info.duration)
        except (InvalidChapters, MediaToolError, RuntimeError, ValueError) as exc:
            result["attempts"].append(
                {"method": method, "ok": False, "error": str(exc)}
            )
            if isinstance(exc, LanguageModelUnavailable):
                result["language_model_unavailable"] = True
            return None
        result["attempts"].append({"method": method, "ok": True})
        result["plans"][method] = plan.as_dict()
        if result["chosen"] is None:
            result["chosen"] = method
        return plan

    def transcript(model):
        from .transcribe import cache_key, transcribe

        segments, details = transcribe(
            info,
            config["semantic"]["model"],
            opts["whisper_device"],
            cache_dir() / "transcripts",
            make_room=getattr(model, "unload", None),
        )
        result["transcript"] = {
            **details,
            "key": cache_key(info, config["semantic"]["model"]),
            "segments": len(segments),
            "words": sum(len(s.text.split()) for s in segments),
            "sample": [[round(s.start, 1), s.text.strip()] for s in segments[:12]],
        }
        return segments

    if keep_starts is not None:

        def naming_plan():
            from .semantic import name_chapters

            model = llm or _language_model(config, opts)
            plan = named_breaks_plan(
                info.duration,
                keep_starts,
                transcript(model),
                config,
                lambda excerpts: name_chapters(model, excerpts, context),
            )
            plan.notes.append(f"{model.calls} Ollama requests to {model.model}")
            return plan

        attempt("semantic", naming_plan)
        result["elapsed_seconds"] = round(time.monotonic() - started, 1)
        return result

    if smart or (every_method and config["semantic"]["enabled"]):

        def smart_plan():
            from .semantic import choose_boundary, name_chapters

            model = llm or _language_model(config, opts)
            segments = transcript(model)
            recap = None
            if find_recap is not None:
                from . import recaps

                recap = find_recap(segments, scenes or [], model)
                result["recap"] = recap.as_dict() if recap else None
                result["recap_opener"] = recaps.opener(segments) is not None
            plan = semantic_plan(
                info.duration,
                scenes or [],
                segments,
                config,
                lambda window, candidates, excerpt: choose_boundary(
                    model, window, candidates, excerpt
                ),
                lambda excerpts: name_chapters(model, excerpts, context),
                recap=recap,
            )
            plan.notes.append(f"{model.calls} Ollama requests to {model.model}")
            return plan

        attempt("semantic", smart_plan)
    if config["fallback"]["scene_detection"] or every_method:
        if scenes is not None:
            attempt(
                "scene_aligned",
                lambda: scene_aligned_plan(info.duration, scenes, config),
            )
        else:
            result["attempts"].append(
                {
                    "method": "scene_aligned",
                    "ok": False,
                    "error": result["scene_error"] or "Scene detection did not run",
                }
            )
    if every_method or (
        config["fallback"]["fixed_intervals"] and result["chosen"] is None
    ):
        attempt("fixed", lambda: fixed_interval_plan(info.duration, config))
    result["elapsed_seconds"] = round(time.monotonic() - started, 1)
    return result


def file_exists(path) -> bool:
    return os.path.isfile(path)


def file_identity(path) -> tuple[int, float]:
    stat = os.stat(path)
    return stat.st_size, stat.st_mtime


def _plan_chapters(plan_dict) -> list[Chapter]:
    return [Chapter(c["start"], c["name"]) for c in plan_dict["chapters"]]


# --- Jobs -------------------------------------------------------------------


def state_for(part: MediaPart) -> ChapterState:
    state = db.session.query(ChapterState).filter_by(media_part_id=part.id).first()
    if not state:
        state = ChapterState(
            media_part_id=part.id,
            media_identity_id=part.media_identity_id,
            chapter_status="not_processed",
            job_state="idle",
            attempts=0,
        )
        # Two background jobs (seek repair, a subtitle sweep) can meet a new
        # file at once: the one that loses takes the row the other made.
        try:
            with db.session.begin_nested():
                db.session.add(state)
        except IntegrityError:
            state = (
                db.session.query(ChapterState).filter_by(media_part_id=part.id).one()
            )
    return state


def request(part: MediaPart, action: str) -> ChapterState:
    """Queue one action for one file (deduplicated: a queued job is replaced)."""
    if action not in ACTIONS:
        raise ValueError(f"Unknown chapter action: {action}")
    state = state_for(part)
    if state.job_state == "running":
        raise ValueError("A chapter job is already running for this file")
    state.job_state = "queued"
    state.requested_action = action
    state.requested_at = utcnow()
    state.next_attempt_at = None
    if action != "auto":
        state.attempts = 0
    if action == "recap":
        # Asked for from the episode's page: redo everything, ahead of any
        # library-wide backlog of checks.
        state.recap_checked_at = state.preview_checked_at = None
        state.markers_checked_at = state.credits_rule = None
        state.requested_at = utcnow() - timedelta(days=3650)
    db.session.commit()
    return state


def queue_new_media() -> int:
    """Queue files imported since chapters were enabled for their library.

    A file already handled is queued again only when Sonarr/Radarr report a
    newer import of it (an upgrade replaces the file and its date added).
    """
    since = setting("chapter_enabled_since", {}) or {}
    queued = 0
    now = utcnow()
    for library in db.session.query(Library).all():
        if not library.managed:
            continue
        try:
            config = config_for(library.id)
        except ChapterConfigError:
            continue
        if not config["enabled"]:
            continue
        if config["replace_poor"]:
            _judge_kept_chapters_again()
            queued += _queue_chapter_quality_checks(library.id, now)
        processing = config["processing"]
        if not (processing["new_media"] or processing["existing_library"]):
            continue
        start = _as_datetime(since.get(library.id))
        query = (
            db.session.query(MediaPart)
            .join(MediaIdentity, MediaPart.media_identity_id == MediaIdentity.id)
            .filter(
                MediaIdentity.library_id == library.id,
                MediaIdentity.missing_since.is_(None),
                MediaPart.has_file.is_(True),
                MediaPart.file_path.isnot(None),
            )
        )
        if not processing["existing_library"]:
            if not start:
                continue
            query = query.filter(MediaPart.acquired_at >= start)
        states = {
            row.media_part_id: row
            for row in db.session.query(ChapterState)
            .join(MediaPart, ChapterState.media_part_id == MediaPart.id)
            .join(MediaIdentity, MediaPart.media_identity_id == MediaIdentity.id)
            .filter(MediaIdentity.library_id == library.id)
        }
        for part in query:
            state = states.get(part.id)
            if state is None:
                state = state_for(part)
            elif not _due_automatically(state, part, now):
                if _queue_follow_up(state, part, config, now):
                    queued += 1
                continue
            if _replaced(state, part):
                _forget_old_file(state)
            state.job_state = "queued"
            state.requested_action = "auto"
            state.requested_at = now
            queued += 1
    db.session.commit()
    return queued


QUALITY_CHECKS_PER_PASS = 100  # each a quick look at the file's chapters
QUALITY_PACE_LOOKBACK = timedelta(days=14)


def chapter_quality_progress() -> dict | None:
    """Files kept with their own chapters that "replace chapters that are no
    use" has looked at, and still has to; None when no library has it on."""
    libraries = []
    for library in db.session.query(Library).all():
        try:
            config = config_for(library.id)
        except ChapterConfigError:
            continue
        if library.managed and config["enabled"] and config["replace_poor"]:
            libraries.append(library.id)
    if not libraries:
        return None
    count = lambda source: (
        db.session.query(ChapterState)
        .join(MediaPart, ChapterState.media_part_id == MediaPart.id)
        .join(MediaIdentity, MediaPart.media_identity_id == MediaIdentity.id)
        .filter(
            MediaIdentity.library_id.in_(libraries),
            MediaIdentity.missing_since.is_(None),
            MediaPart.has_file.is_(True),
            ChapterState.chapter_status == "existing",
            ChapterState.chapter_source == source,
        )
        .count()
    )
    kept, left = count("embedded_ok"), count("embedded")
    base = (
        db.session.query(func.count(ChapterState.id))
        .join(MediaIdentity, ChapterState.media_identity_id == MediaIdentity.id)
        .filter(MediaIdentity.library_id.in_(libraries))
    )
    waiting = base.filter(
        ChapterState.chapter_status == "existing",
        ChapterState.chapter_source == "embedded",
        ChapterState.job_state.in_(("queued", "running")),
    ).scalar()
    # The pace is how many were judged over the last day, kept or replaced;
    # most need new chapters, so it's far slower than the batches queued.
    judged = base.filter(
        ChapterState.chapter_processed_at >= utcnow() - FORECAST_WINDOW,
        or_(
            ChapterState.chapter_source == "embedded_ok",
            ChapterState.original_chapters_xml.isnot(None),
        ),
    ).scalar()
    hours = FORECAST_WINDOW.total_seconds() / 3600
    # They go after new chapter jobs, so a run of those squeezes them to a
    # trickle. Their best day lately is the pace once they have the worker
    # back: the time left is reckoned from it while others are ahead.
    day = func.date(ChapterState.chapter_processed_at)
    best = (
        base.filter(
            ChapterState.chapter_processed_at >= utcnow() - QUALITY_PACE_LOOKBACK,
            or_(
                ChapterState.chapter_source == "embedded_ok",
                ChapterState.original_chapters_xml.isnot(None),
            ),
        )
        .with_entities(func.count(ChapterState.id))
        .group_by(day)
        .order_by(func.count(ChapterState.id).desc())
        .limit(1)
        .scalar()
    ) or 0
    return {
        "checked": kept,
        "left": left,
        "waiting": waiting,  # queued as chapter jobs, counted there too
        "total": kept + left,
        "per_hour": judged / hours if judged >= FORECAST_MIN_SAMPLES else None,
        "best_per_hour": best / 24 if best >= FORECAST_MIN_SAMPLES else None,
    }


def _judge_kept_chapters_again() -> None:
    """Once per change to what counts as no use (chapters.POOR_RULE): files
    kept with their own chapters are looked at again, a few at a time."""
    from .chapters import POOR_RULE
    from .services import set_setting, setting

    if (setting("chapter_poor_rule", 1) or 1) >= POOR_RULE:
        return
    db.session.query(ChapterState).filter(
        ChapterState.chapter_status == "existing",
        ChapterState.chapter_source == "embedded_ok",
    ).update({ChapterState.chapter_source: "embedded"}, synchronize_session=False)
    set_setting("chapter_poor_rule", POOR_RULE)
    db.session.commit()


def _queue_chapter_quality_checks(library_id, now) -> int:
    """With "replace chapters that are no use" on, look again at files kept
    with their own chapters before it was (whenever they were added): a few
    at a time: topped up to QUALITY_CHECKS_PER_PASS waiting, never piled up
    faster than they're done. Each is looked at once; kept ones are marked
    embedded_ok. Files someone is watching or will watch next go straight
    away, whatever is waiting: their chapters are the ones about to be used."""
    from . import up_next

    unjudged = (
        db.session.query(ChapterState)
        .join(MediaPart, ChapterState.media_part_id == MediaPart.id)
        .join(MediaIdentity, MediaPart.media_identity_id == MediaIdentity.id)
        .filter(
            MediaIdentity.library_id == library_id,
            MediaIdentity.missing_since.is_(None),
            MediaPart.has_file.is_(True),
            ChapterState.chapter_status == "existing",
            ChapterState.chapter_source == "embedded",
            ChapterState.job_state == "idle",
        )
    )
    soon = up_next.part_ids()
    due = unjudged.filter(ChapterState.media_part_id.in_(soon)).all() if soon else []
    waiting = (
        db.session.query(func.count(ChapterState.id))
        .join(MediaIdentity, ChapterState.media_identity_id == MediaIdentity.id)
        .filter(
            MediaIdentity.library_id == library_id,
            ChapterState.chapter_status == "existing",
            ChapterState.chapter_source == "embedded",
            ChapterState.job_state.in_(("queued", "running")),
        )
        .scalar()
    )
    room = QUALITY_CHECKS_PER_PASS - waiting - len(due)
    rows = due
    if room > 0:
        rows += (
            unjudged.filter(ChapterState.id.notin_([s.id for s in due]))
            .limit(room)
            .all()
        )
    for state in rows:
        state.job_state = "queued"
        state.requested_action = "auto"
        state.requested_at = now
    return len(rows)


def _queue_follow_up(state, part, config, now) -> bool:
    """Subtitles and skip-marker checks are chained after a file's chapter
    job. A library scan settles files without one (chapters of their own,
    too short, not MKV), so they never got them; queue them here instead.
    Each follows the other as usual (a subtitle job chains the check)."""
    if state.job_state != "idle":
        return False
    subtitles = config["subtitles"]["enabled"]
    if subtitles and state.subtitle_status is None:
        action = "subtitles"
    elif (
        part.kind == "episode"
        and state.markers_checked_at is None
        and config["mode"] == "smart"
        and config["semantic"]["enabled"]
        and (state.subtitle_status is not None or not subtitles)
    ):
        action = "recap"
    else:
        return False
    state.job_state = "queued"
    state.requested_action = action
    state.requested_at = now
    return True


def _replaced(state, part) -> bool:
    """Re-imported (an upgrade, a better copy) since Curatarr handled it."""
    processed = _as_datetime(state.chapter_processed_at)
    acquired = _as_datetime(part.acquired_at)
    return bool(processed and acquired and acquired > processed)


def _forget_old_file(state) -> None:
    """A new copy of the file: what was found in the old one (its recap,
    "next time on" and Intro Skipper's markers, its transcript) is looked at
    again in this one, after its chapters, as for a new file. A different
    release has its scenes and credits at different times."""
    state.recap_checked_at = state.preview_checked_at = None
    state.markers_checked_at = state.identity_checked_at = None
    state.transcript_key = state.opening_key = None
    state.credits_rule = None  # its credits are looked for again too


def _due_automatically(state, part, now) -> bool:
    if state.job_state != "idle":
        return False
    if _replaced(state, part):
        return True
    if state.chapter_status == "failed":
        retry_at = _as_datetime(state.next_attempt_at)
        return state.attempts < MAX_ATTEMPTS and (not retry_at or retry_at <= now)
    # Never handled: new, or only inspected by a library scan.
    return (
        state.chapter_status == "not_processed" and state.chapter_processed_at is None
    )


def _finish(state, status, *, error=None, info=None, source=None, count=None):
    state.chapter_status = status
    state.chapter_error = error
    state.chapter_error_detail = None
    if source is not None:
        state.chapter_source = source
    if count is not None:
        state.chapter_count = count
    if info is not None:
        state.chapter_file_size = info.size
        state.chapter_file_mtime = info.mtime
        state.duration_seconds = info.duration
        state.container = info.format_name[:60]
    state.chapter_processed_at = utcnow()
    state.job_state = "idle"
    state.requested_action = None
    state.next_attempt_at = None


TRANSCRIBER_MISSING = (
    "Smart Chapters is installed without faster-whisper, so it can't transcribe. "
    "Reinstall Curatarr with EXTRAS=chapters-gpu (or EXTRAS=chapters on a "
    "machine without an NVIDIA graphics card)"
)


def smart_chapters_blocked() -> bool:
    """True when some library uses Smart Chapters but this install can't transcribe."""
    from .transcribe import available

    return bool(_smart_library_ids()) and not available()


def _transcriber_missing(info, config) -> bool:
    from .transcribe import available, cached

    if not (config["mode"] == "smart" and config["semantic"]["enabled"]) or available():
        return False
    return (
        cached(info, config["semantic"]["model"], cache_dir() / "transcripts") is None
    )


def _arr_file(part, media):
    """(has a file, its path) according to Radarr or Sonarr, or None if unknown."""
    try:
        if part.kind == "movie_file" and media.radarr_id:
            movie = client("radarr").movie(media.radarr_id) or {}
            return bool(movie.get("hasFile")), (movie.get("movieFile") or {}).get(
                "path"
            )
        if part.kind == "episode" and part.sonarr_episode_id:
            sonarr = client("sonarr")
            episode = (
                sonarr.request("GET", f"/api/v3/episode/{part.sonarr_episode_id}") or {}
            )
            if not episode.get("hasFile"):
                return False, None
            file = (
                sonarr.request("GET", f"/api/v3/episodefile/{episode['episodeFileId']}")
                or {}
            )
            return True, file.get("path")
    except IntegrationError as exc:
        if exc.status_code == 404:
            return False, None  # removed from Radarr or Sonarr: gone, not offline
        return None
    except KeyError:
        return None
    return None


MISSING_RETRY_MINUTES = 10
MISSING_PATIENCE = 144  # tries (a day at 10 minutes) before an unreachable file fails
UNREACHABLE = (
    "Waiting: the file can't be reached right now (is the network share connected?)"
)


def _resolve_missing(state, part, media) -> bool:
    """A job's file isn't there. Usually not a failure:

    - Radarr or Sonarr have no file either (replaced, deleted): the file is
      marked as having no copy and the job closes quietly; the next import is
      processed as new.
    - They know a new path that exists (renamed, upgraded): it's followed.
    - They still have it here, or can't be asked: the storage is probably
      offline (a network share that dropped). The job waits and tries again
      every ten minutes, and fails only after a day.

    Returns False when the job should fail.
    """
    known = _arr_file(part, media)
    if known is not None:
        has_file, arr_path = known
        if not has_file:
            part.has_file = False
            _finish(state, "not_processed")
            state.chapter_processed_at = None  # the next copy is new to Curatarr
            state.attempts = 0
            return True
        moved = local_path(arr_path) if arr_path else None
        if moved and moved != local_path(part.file_path) and file_exists(moved):
            part.file_path = arr_path
            state.job_state, state.next_attempt_at = "queued", None
            state.chapter_status, state.chapter_error = "not_processed", None
            state.requested_action = state.requested_action or "auto"
            return True
    if state.attempts >= MISSING_PATIENCE:
        return False
    state.attempts += 1
    # Waiting, not failed: the Progress badge and Try all again count failures.
    state.chapter_status = "not_processed"
    state.requested_action = state.requested_action or "auto"
    state.job_state = "queued"
    state.next_attempt_at = utcnow() + timedelta(minutes=MISSING_RETRY_MINUTES)
    state.chapter_error = UNREACHABLE
    return True


NOT_FOUND = "The media file was not found%"
MISSING_RECHECK = timedelta(minutes=30)


def resolve_missing_failures(limit=20) -> int:
    """Retry jobs that failed because their file couldn't be found, once it can
    be (a network share back after an outage), or explain why it can't."""
    now = utcnow()
    rows = (
        db.session.query(ChapterState)
        .join(MediaPart, ChapterState.media_part_id == MediaPart.id)
        .filter(
            MediaPart.has_file.is_(True),
            ChapterState.job_state == "idle",
            or_(
                and_(
                    ChapterState.chapter_status == "failed",
                    ChapterState.chapter_error.like(NOT_FOUND),
                ),
                and_(
                    ChapterState.subtitle_status == "failed",
                    ChapterState.subtitle_error.like(NOT_FOUND),
                ),
            ),
        )
        .limit(limit * 4)
        .populate_existing()  # job threads change these rows behind this session
        .all()
    )
    rows = [
        r
        for r in rows
        if now - _missing_tried.get(r.id, now - MISSING_RECHECK) >= MISSING_RECHECK
    ][:limit]
    resolved = 0
    targets = [(state.id, state.part, state.media) for state in rows]
    for state_id, part, media in targets:
        # One short transaction per file: asking Radarr or Sonarr while holding
        # SQLite's write lock for the whole batch stalled the web app and worker.
        _missing_tried[state_id] = now
        path = local_path(part.file_path)
        state = db.session.get(ChapterState, state_id)
        if path and file_exists(path):
            _retry_failed(state)
            resolved += 1
        elif state.chapter_status == "failed" and _resolve_missing(state, part, media):
            resolved += 1
        db.session.commit()
    if now - _last_recheck[0] >= MISSING_RECHECK:
        _last_recheck[0] = now
        _recheck_unreachable_checks()
    return resolved


_last_recheck = [utcnow() - timedelta(days=1)]


UNREACHABLE_ERRORS = (
    "wasn't found",
    "Host is down",
    "No such file",
    "Input/output error",
)


def _recheck_unreachable_checks() -> None:
    """Dub and file checks that ran while the file couldn't be read recorded an
    error instead of a result; check those files again."""
    from sqlalchemy import String, cast

    for column, stamp in (
        (ChapterState.dub_result, "dub_checked_at"),
        (ChapterState.file_check, "file_checked_at"),
    ):
        text = cast(column, String)
        rows = (
            db.session.query(ChapterState)
            .filter(
                column.isnot(None),
                or_(*(text.like(f"%{e}%") for e in UNREACHABLE_ERRORS)),
            )
            .limit(200)
            .all()
        )
        for state in rows:
            error = str((getattr(state, column.key) or {}).get("error") or "")
            if any(e in error for e in UNREACHABLE_ERRORS):
                setattr(state, stamp, None)
    db.session.commit()


_missing_tried: dict = {}


def _retry_failed(state) -> None:
    """Queue a failed file's work again from the start (Try again / Try all again)."""
    if state.subtitle_status == "failed":
        state.subtitle_status, state.subtitle_error = None, None
    if state.chapter_status == "failed":
        state.chapter_status, state.chapter_error = "not_processed", None
        state.job_state, state.requested_action = "queued", "auto"
    elif state.subtitle_status is None and state.job_state == "idle":
        state.job_state, state.requested_action = "queued", "subtitles"
    state.requested_at = utcnow()
    state.attempts, state.next_attempt_at = 0, None


def retry_all_failed() -> int:
    """Try every failed chapter and subtitle job again."""
    rows = (
        db.session.query(ChapterState)
        .join(MediaPart, ChapterState.media_part_id == MediaPart.id)
        .filter(
            MediaPart.has_file.is_(True),
            # Queued ones too: a failed file waiting for a marker or dub check
            # still counts as failed until its chapters are tried again.
            ChapterState.job_state != "running",
            or_(
                ChapterState.chapter_status == "failed",
                ChapterState.subtitle_status == "failed",
            ),
        )
        .all()
    )
    for start in range(0, len(rows), 50):  # short writes, so nothing waits long
        for state in rows[start : start + 50]:
            _retry_failed(state)
        db.session.commit()
    return len(rows)


def _defer(state, reason):
    state.job_state = "queued"
    state.next_attempt_at = utcnow() + timedelta(minutes=DEFER_MINUTES)
    state.chapter_error = f"Waiting: {reason}"


def _fail(state, message, *, info=None, retry=True):
    _finish(state, "failed", error=message, info=info)
    state.attempts += 1
    if retry and state.attempts < MAX_ATTEMPTS:
        state.next_attempt_at = utcnow() + timedelta(minutes=RETRY_MINUTES)


def _log(event, **fields):
    log.info(json.dumps({"event": event, **fields}, default=str, sort_keys=True))


def curatarr_wrote(state: ChapterState, info: MediaInfo) -> bool:
    """True only while the file still carries exactly the chapters Curatarr wrote."""
    return bool(
        state.written_fingerprint
        and info.chapters
        and fingerprint(info.chapters) == state.written_fingerprint
    )


def write_operation(info: MediaInfo, chapters: list[Chapter]) -> dict:
    """The exact edit a write would make, for previews and history."""
    if info.mp4:
        return {
            "tool": "ffmpeg",
            "command": [
                "ffmpeg", "-i", info.path, "-f", "ffmetadata", "-i",
                "<generated-chapters.txt>", "-map", "0", "-c", "copy",
                "-map_chapters", "1", "<copy, checked, then renamed over the file>",
            ],
            "chapter_file": ffmetadata(chapters, info.duration),
            "in_place": False,
            "reencode": False,
        }  # fmt: skip
    return {
        "tool": "mkvpropedit",
        "command": write_command(info.path, "<generated-chapters.txt>"),
        "chapter_file": chapter_file_text(chapters),
        "in_place": True,
        "reencode": False,
    }


def run_job(state_id: str, *, llm=None) -> str:
    """Run the queued action for one file; returns the resulting status."""
    state = db.session.get(ChapterState, state_id)
    if not state or state.job_state != "running":
        return "skipped"
    action = state.requested_action or "auto"
    part = db.session.get(MediaPart, state.media_part_id)
    media = db.session.get(MediaIdentity, state.media_identity_id)
    started = time.monotonic()
    path = local_path(part.file_path) if part else None
    fields = {"state_id": state.id, "action": action, "file": path}
    if not part or not media:
        _fail(state, "The media item no longer exists", retry=False)
        db.session.commit()
        return state.chapter_status
    try:
        config = config_for(media.library_id)
        opts = options()
    except ChapterConfigError as exc:
        _fail(state, f"Invalid chapter settings: {exc}", retry=False)
        db.session.commit()
        return state.chapter_status
    if (not path or not file_exists(path)) and _resolve_missing(state, part, media):
        db.session.commit()
        _log(
            "file_missing",
            resolution=state.chapter_error or state.chapter_status,
            **fields,
        )
        return state.chapter_status
    if action in SUBTITLE_ACTIONS:
        return run_subtitles(state, action, part, media, path, config, opts)
    if not path or not file_exists(path):
        _fail(state, "The media file was not found at its expected path", retry=False)
        db.session.commit()
        _log("chapters_failed", error=state.chapter_error, **fields)
        return state.chapter_status
    try:
        info = probe(path)
    except (MediaToolError, OSError) as exc:
        _fail(state, str(exc))
        db.session.commit()
        _log("chapters_failed", error=str(exc), **fields)
        return state.chapter_status
    state.duration_seconds = info.duration
    state.container = info.format_name[:60]
    # Saved now: left unsaved, the next query (the rest of the series, say)
    # writes them and holds SQLite's write lock through transcription and
    # every language-model call, minutes in which nothing else can write.
    db.session.commit()
    fields |= {"duration": info.duration, "existing_chapters": len(info.chapters)}

    if action == "scan":
        return _scan_result(state, info, config)
    if action == "recap":
        return run_recap(state, part, media, info, config, opts, fields, llm=llm)

    ours = curatarr_wrote(state, info)
    # Unchanged since Curatarr last handled it: nothing to do automatically,
    # unless its own chapters haven't been judged yet (and must be, once).
    unjudged = (
        config["replace_poor"]
        and state.chapter_status == "existing"
        and state.chapter_source == "embedded"
    )
    if (
        action == "auto"
        and state.chapter_status in FINAL_STATUSES
        and state.chapter_file_size == info.size
        and state.chapter_file_mtime == info.mtime
        and not unjudged
    ):
        state.job_state, state.requested_action = "idle", None
        db.session.commit()
        return state.chapter_status

    if action == "remove":
        return _remove(state, part, media, info, ours, fields, started)

    rename = False  # the file's own chapters, kept but named (below)
    if info.chapters and not ours:
        if action == "regenerate":
            _fail(
                state,
                "These chapters were not written by Curatarr, so they are left alone",
                info=info,
                retry=False,
            )
            db.session.commit()
            return state.chapter_status
        poor = (
            poor_chapters(info.chapters, info.duration)
            if config["replace_poor"]
            else None
        )
        # Just numbered, at breaks worth keeping: named from the transcript.
        rename = (
            not poor
            and config["replace_poor"]
            and config["preserve_existing"]
            and action != "preview"
            and config["mode"] == "smart"
            and config["semantic"]["enabled"]
            and config["naming"]["semantic_names"]
            and numbered_only(info.chapters)
        )
        if (
            config["preserve_existing"]
            and action != "preview"
            and not poor
            and not rename
        ):
            _finish(
                state,
                "existing",
                info=info,
                # Looked at with replace_poor on: not looked at again.
                source="embedded_ok" if config["replace_poor"] else "embedded",
                count=len(info.chapters),
            )
            db.session.commit()
            _log("chapters_preserved", **fields)
            return state.chapter_status
        if poor:
            # Made as if the file had none; the originals are kept (_write),
            # so removing Curatarr's chapters puts them back.
            _log("chapters_replacing_poor", reason=poor, **fields)
    if info.chapters and ours and action in {"auto", "generate"}:
        _finish(state, state.chapter_status, info=info)
        db.session.commit()
        return state.chapter_status

    if info.duration < config["minimum_duration_minutes"] * 60:
        if action == "preview":
            state.last_preview_json = _preview_record(info, None, config, ours)
            state.job_state, state.requested_action = "idle", None
        else:
            _finish(state, "skipped_short", info=info)
        db.session.commit()
        _log("chapters_skipped_short", **fields)
        return state.chapter_status

    writable, reason = can_write(info)
    if not writable and action in WRITE_ACTIONS:
        if "permission" in (reason or ""):
            _fail(state, reason, info=info, retry=False)
        else:
            _finish(state, "unsupported_container", error=reason, info=info)
        db.session.commit()
        _log("chapters_unsupported", error=reason, **fields)
        return state.chapter_status

    if action in WRITE_ACTIONS:
        busy = import_activity(part, media, info, opts["settle_minutes"])
        if not busy and info.mp4:
            from .seek_repair import _playing

            if _playing(part):
                # An MP4 is rewritten whole: not while someone's watching it.
                busy = "Playing right now; chapters go in once it has stopped"
        if busy:
            _defer(state, busy)
            db.session.commit()
            _log("chapters_deferred", reason=busy, **fields)
            return "deferred"

    if action in {"auto", "generate", "regenerate"} and _transcriber_missing(
        info, config
    ):
        # A setup problem, not a property of this file: waiting beats quietly
        # writing Navigation chapters across the whole library.
        _defer(state, TRANSCRIBER_MISSING)
        db.session.commit()
        _log("chapters_deferred", reason=state.chapter_error, **fields)
        return "deferred"

    analysis = analyse(
        info,
        config,
        opts,
        every_method=action == "preview",
        llm=llm,
        context=_context(part, media),
        find_recap=(
            _recap_finder(state, part, media, info.path)
            if part.kind == "episode" and not rename
            else None
        ),
        keep_starts=[float(c.get("start") or 0) for c in info.chapters]
        if rename
        else None,
    )
    if (analysis.get("transcript") or {}).get("key"):
        state.transcript_key = analysis["transcript"]["key"]
    fields |= {
        "attempts": analysis["attempts"],
        "fallback_used": analysis["chosen"],
    }
    if action == "preview" or (action == "auto" and config["processing"]["dry_run"]):
        state.last_preview_json = _preview_record(info, analysis, config, ours)
        if action == "auto":
            _finish(state, "dry_run", info=info)
        else:
            state.job_state, state.requested_action = "idle", None
            state.chapter_error = None
        db.session.commit()
        _log(
            "chapters_previewed",
            chapters=(analysis["plans"].get(analysis["chosen"]) or {}).get("chapters"),
            processing_seconds=round(time.monotonic() - started, 1),
            **fields,
        )
        return state.chapter_status
    if (
        analysis.get("language_model_unavailable")
        and action in {"auto", "generate", "regenerate"}
        and state.attempts + 1 < MAX_ATTEMPTS
    ):
        # Usually Ollama out of GPU memory or restarting. The transcript and
        # scene changes are cached, so trying again later costs little, and
        # Smart Chapters are worth the wait over Navigation chapters.
        state.attempts += 1
        _defer(state, "Ollama did not answer; Smart Chapters will try again")
        db.session.commit()
        _log("chapters_deferred", reason=state.chapter_error, **fields)
        return "deferred"
    if rename and not analysis["chosen"]:
        # Couldn't be named (no speech, say): the numbered ones stay as they are.
        _finish(
            state,
            "existing",
            info=info,
            source="embedded_ok",
            count=len(info.chapters),
        )
        db.session.commit()
        _log("chapters_preserved", **fields)
        return state.chapter_status
    if not analysis["chosen"]:
        errors = "; ".join(
            f"{a['method']}: {a['error']}" for a in analysis["attempts"] if not a["ok"]
        )
        _fail(state, f"No chapter method succeeded ({errors})", info=info)
        db.session.commit()
        _log("chapters_failed", error=state.chapter_error, **fields)
        return state.chapter_status
    plan = analysis["plans"][analysis["chosen"]]
    return _write(
        state, part, media, info, plan, analysis, config, ours, fields, started
    )


def _scan_result(state, info, config):
    if info.chapters and not curatarr_wrote(state, info):
        status, source = "existing", "embedded"
    elif info.chapters:
        status, source = state.chapter_status, state.chapter_source
    elif info.duration < config["minimum_duration_minutes"] * 60:
        status, source = "skipped_short", None
    elif not (info.matroska or info.mp4):  # the only two that take chapters
        status, source = "unsupported_container", None
    else:
        status, source = (
            state.chapter_status
            if state.chapter_status in {"failed", "dry_run", "removed"}
            else "not_processed",
            None,
        )
    error = state.chapter_error if status == "failed" else None
    if status == "unsupported_container":
        error = can_write(info)[1]
    state.chapter_status = status
    state.chapter_source = source
    state.chapter_count = len(info.chapters)
    state.chapter_error = error
    state.duration_seconds = info.duration
    state.container = info.format_name[:60]
    state.job_state, state.requested_action = "idle", None
    db.session.commit()
    return status


def _preview_record(info, analysis, config, ours):
    chosen = analysis and analysis["chosen"]
    plan = analysis["plans"].get(chosen) if analysis else None
    return {
        "generated_at": utcnow().isoformat(),
        "generation_version": GENERATION_VERSION,
        "file": info.as_dict(),
        "existing_chapters": info.chapters,
        "existing_written_by_curatarr": ours,
        "too_short": analysis is None,
        "minimum_duration_minutes": config["minimum_duration_minutes"],
        "mode": config["mode"] if config["enabled"] else "disabled",
        "analysis": analysis,
        "write": write_operation(info, _plan_chapters(plan)) if plan else None,
        "writable": can_write(info)[1] or "yes",
    }


def _refresh_jellyfin(part, media):
    item_id = jellyfin_item_id(part, media)
    if not item_id:
        return "No Jellyfin item is linked to this file"
    # What the caller changed is saved first: the lookup above wrote it, so
    # SQLite's write lock would otherwise be held for the whole call to
    # Jellyfin (up to its timeout), and every other job's write fails meanwhile.
    db.session.commit()
    try:
        client("jellyfin").refresh_item(item_id)
    except IntegrationError as exc:
        return f"Jellyfin refresh failed: {exc}"
    from . import segments

    segments.rescan_soon()  # the refresh drops the item's skip segments
    return None


def _write(state, part, media, info, plan, analysis, config, ours, fields, started):
    chapters = _plan_chapters(plan)
    if info.mp4:  # titles as they'll read back
        chapters = [replace(c, name=mp4_title(c.name)) for c in chapters]
    method = plan["method"]
    try:
        validate_chapters(chapters, info.duration)
        if file_identity(info.path) != (info.size, info.mtime):
            _defer(state, "The file changed while chapters were being planned")
            db.session.commit()
            return "deferred"
        if info.chapters and not ours and not state.original_chapters_xml:
            # preserve_existing is off: keep the originals so removal restores them.
            state.original_chapters_xml = export_chapters_xml(info.path)
            if not state.original_chapters_xml:
                raise MediaToolError("Could not back up the existing chapters")
            db.session.commit()
        write_chapters(info.path, chapters)
        after = probe(info.path)
    except (MediaToolError, InvalidChapters, OSError) as exc:
        _fail(state, f"Writing chapters failed: {exc}", info=info)
        db.session.commit()
        _log("chapters_failed", error=str(exc), **fields)
        return state.chapter_status
    problems = []
    if after.stream_signature != info.stream_signature:
        problems.append("the stream list changed")
    if abs(after.duration - info.duration) > 0.5:
        problems.append("the duration changed")
    expected = fingerprint([c.as_dict() for c in chapters])
    if fingerprint(after.chapters) != expected:
        problems.append("the chapters read back differently")
    if problems:
        _fail(
            state,
            "Verification after writing failed: " + ", ".join(problems),
            info=after,
            retry=False,
        )
        db.session.commit()
        _log("chapters_verify_failed", error=state.chapter_error, **fields)
        return state.chapter_status
    status = GENERATED_STATUSES[method]
    _finish(state, status, info=after, source=method, count=len(chapters))
    state.attempts = 0
    state.chapter_generation_version = GENERATION_VERSION
    state.chapter_config_hash = config_hash(config)
    state.written_fingerprint = fingerprint(after.chapters)
    state.written_chapters_json = after.chapters
    refresh_error = _refresh_jellyfin(part, media)
    if analysis.get("transcript") and part.kind == "episode":
        _record_recap(
            state,
            part,
            media,
            analysis.get("recap"),
            no_opener=analysis.get("recap_opener") is False,
        )
    state.last_preview_json = {
        **_preview_record(info, analysis, config, ours),
        "written_at": utcnow().isoformat(),
        "jellyfin_refresh": refresh_error or "requested",
    }
    audit(
        "chapters_generated",
        media.id,
        f"Added {len(chapters)} {method.replace('_', '-')} chapters to "
        f"{_part_label(part)}.",
        f"chapters:{state.id}:{state.written_fingerprint[:16]}:{int(after.mtime)}",
        payload={
            "file": info.path,
            "method": method,
            "attempts": analysis["attempts"],
            "chapters": [c.as_dict() for c in chapters],
            "jellyfin_refresh": refresh_error or "requested",
        },
    )
    db.session.commit()
    _log(
        "chapters_written",
        chapter_count=len(chapters),
        chapters=[f"{timestamp(c.start)} {c.name}" for c in chapters],
        processing_seconds=round(time.monotonic() - started, 1),
        write_result="verified",
        jellyfin_refresh=refresh_error or "requested",
        **fields,
    )
    return status


def _remove(state, part, media, info, ours, fields, started):
    if not ours:
        _fail(
            state,
            "These chapters were not written by Curatarr (or were changed since), "
            "so they are left alone",
            info=info,
            retry=False,
        )
        db.session.commit()
        return state.chapter_status
    writable, reason = can_write(info)
    if not writable:
        _fail(state, reason, info=info, retry=False)
        db.session.commit()
        return state.chapter_status
    settle = options()["settle_minutes"]
    busy = import_activity(part, media, info, settle)
    if busy:
        _defer(state, busy)
        db.session.commit()
        return "deferred"
    try:
        if state.original_chapters_xml:
            restore_chapters_xml(info.path, state.original_chapters_xml)
        else:
            remove_chapters(info.path)
        after = probe(info.path)
    except (MediaToolError, OSError) as exc:
        _fail(state, f"Removing chapters failed: {exc}", info=info, retry=False)
        db.session.commit()
        return state.chapter_status
    if after.stream_signature != info.stream_signature:
        _fail(state, "Verification failed: the stream list changed", info=after)
        db.session.commit()
        return state.chapter_status
    restored = bool(state.original_chapters_xml)
    _finish(
        state,
        "existing" if restored else "removed",
        info=after,
        source="embedded" if restored else None,
        count=len(after.chapters),
    )
    state.written_fingerprint = None
    state.written_chapters_json = None
    state.original_chapters_xml = None
    refresh_error = _refresh_jellyfin(part, media)
    audit(
        "chapters_removed",
        media.id,
        (
            "Restored the original chapters of "
            if restored
            else "Removed Curatarr's chapters from "
        )
        + f"{_part_label(part)}.",
        f"chapters-remove:{state.id}:{int(after.mtime)}",
        payload={"file": info.path, "command": remove_command(info.path)},
    )
    db.session.commit()
    _log(
        "chapters_removed",
        restored_original=restored,
        processing_seconds=round(time.monotonic() - started, 1),
        jellyfin_refresh=refresh_error or "requested",
        **fields,
    )
    return state.chapter_status


def _context(part, media):
    """Names the title for the language model (helps it name chapters)."""
    if part.kind == "episode":
        return f'"{media.title}" {_part_label(part)}'
    return f'the film "{media.title}"'


# --- Subtitles ---------------------------------------------------------------


REMADE_KEY = "subtitles_remade"  # how they were made when none were left to remake
RETIME_BATCH = 10  # files only timed for another reading speed, queued at once


def remake_subtitles(now=None) -> int:
    """Worker cycle: make again the subtitle files Curatarr made an older way
    (before word timing or the current transcription, or with another Whisper
    model than the one set now).

    Files someone is watching or will watch next go straight away. The rest
    go one at a time, only while nothing else is waiting: each needs its
    audio transcribed again. Files only timed for another reading speed go
    first, RETIME_BATCH at a time (no transcribing). Returns how many were
    queued.
    """
    from . import up_next

    now = now or utcnow()
    wanted: dict = {}

    def wants(library_id):
        """(model, reading speed) for a library's subtitles, or None."""
        if library_id not in wanted:
            try:
                config = config_for(library_id)
                wanted[library_id] = (
                    config["semantic"]["model"],
                    config["subtitles"].get("reading", "standard"),
                )
            except ChapterConfigError:
                wanted[library_id] = None
        return wanted[library_id]

    def stale(row):
        return wants(row.library_id) and subtitles_outdated(
            row.subtitle_made_with, *wants(row.library_id)
        )

    rows = (
        db.session.query(
            ChapterState.id, ChapterState.media_part_id, ChapterState.subtitle_made_with
        )
        .join(MediaIdentity, ChapterState.media_identity_id == MediaIdentity.id)
        .join(MediaPart, ChapterState.media_part_id == MediaPart.id)
        .add_columns(MediaIdentity.library_id)
        .filter(
            ChapterState.subtitle_status == "generated",
            ChapterState.subtitle_fingerprint.isnot(None),
            ChapterState.job_state == "idle",
            # An episode whose file is gone can't be remade: queued, it closed
            # as missing and was queued again every cycle, first in line, so
            # no other subtitles were remade behind it.
            MediaPart.has_file.is_(True),
        )
    )
    soon = set(up_next.part_ids())
    due = []
    if soon:
        due = [
            r.id for r in rows.filter(ChapterState.media_part_id.in_(soon)) if stale(r)
        ]
    done = {
        "timing": SUBTITLE_TIMING,
        "transcription": SUBTITLE_TRANSCRIPTION,
        "wanted": None,
    }
    if not due and not _work_waiting(now):
        done["wanted"] = sorted({str(wants(lib)) for (lib,) in _library_ids()})
        if setting(REMADE_KEY) != done:
            old = [r for r in rows if stale(r)]
            # Only timed for another reading speed: quick, from the saved
            # transcript, so a batch at once and before files to transcribe.
            quick = [
                r.id
                for r in old
                if subtitles_retimed(r.subtitle_made_with, *wants(r.library_id))
            ]
            due = quick[:RETIME_BATCH] or [r.id for r in old][:1]
            if not due:
                set_setting(REMADE_KEY, done)  # nothing left until something changes
    for state_id in due:
        state = db.session.get(ChapterState, state_id)
        state.job_state = "queued"
        state.requested_action = "subtitles"
        state.requested_at = now
    db.session.commit()
    return len(due)


def recheck_credits(now=None) -> int:
    """Worker cycle: check again the credits, intros, recaps and previews of
    episodes checked under older rules (CREDITS_RULE, INTRO_RULE, RECAP_RULE,
    PREVIEW_RULE).
    Episodes someone will watch next go straight away; the rest a few at a
    time, kept queued for the skip-marker checks' own job slot (chapter work
    waiting doesn't hold them back). Returns how many were queued."""
    from . import up_next

    now = now or utcnow()
    credits_old = or_(
        ChapterState.credits_rule.is_(None), ChapterState.credits_rule < CREDITS_RULE
    )
    intro_old = or_(
        ChapterState.intro_rule.is_(None), ChapterState.intro_rule < INTRO_RULE
    )
    recap_old = and_(
        or_(
            ChapterState.recap_source.in_(RECAP_FOUND),
            ChapterState.recap_source.like("unclear:%"),
            # None found: looked at again only from a saved transcript, so a
            # recheck never transcribes.
            and_(
                ChapterState.recap_source.in_(RECAP_NONE),
                ChapterState.transcript_key.isnot(None),
            ),
        ),
        or_(ChapterState.recap_rule.is_(None), ChapterState.recap_rule < RECAP_RULE),
    )
    # None found: again only from a saved transcript, so it never transcribes.
    preview_old = and_(
        ChapterState.preview_source.in_(PREVIEW_NONE),
        ChapterState.transcript_key.isnot(None),
        or_(
            ChapterState.preview_rule.is_(None),
            ChapterState.preview_rule < PREVIEW_RULE,
        ),
    )
    rows = (
        db.session.query(ChapterState)
        .join(MediaPart, ChapterState.media_part_id == MediaPart.id)
        .filter(
            MediaPart.kind == "episode",
            MediaPart.has_file.is_(True),
            ChapterState.markers_checked_at.isnot(None),
            ChapterState.job_state == "idle",
            or_(credits_old, intro_old, recap_old, preview_old),
        )
    )

    def rested(rest):
        # Not one checked again lately: one that can't move to the new rules
        # (a check that keeps failing) is left for a while instead of being
        # picked every cycle ahead of the rest of the library.
        return or_(
            ChapterState.requested_at.is_(None),
            ChapterState.requested_at < now - rest,
        )

    soon = up_next.part_ids()
    due = (
        rows.filter(
            ChapterState.media_part_id.in_(soon), rested(RECHECK_REST_SOON)
        ).all()
        if soon
        else []
    )
    rows = rows.filter(rested(RECHECK_REST))
    # The rest of the library too, every cycle (up next going first used to
    # stop it whenever anything was up next). Skip-marker checks have a job
    # slot of their own, so chapter work waiting doesn't hold these back:
    # keep a few queued for it.
    waiting = (
        db.session.query(func.count(ChapterState.id))
        .filter(
            ChapterState.job_state.in_(("queued", "running")),
            ChapterState.requested_action == "recap",
        )
        .scalar()
    )
    room = RECHECK_QUEUED - waiting - len(due)
    if room > 0:
        taken = {state.id for state in due}
        due += [
            state
            for state in rows.order_by(
                up_next.rank(ChapterState.media_part_id),
                ChapterState.markers_checked_at,
            )
            .limit(room + len(taken))
            .all()
            if state.id not in taken
        ][:room]
    for state in due:
        if (state.credits_rule or 0) < CREDITS_RULE or (
            state.intro_rule or 0
        ) < INTRO_RULE:
            state.markers_checked_at = None
        if (state.recap_rule or 1) < RECAP_RULE and (
            state.recap_source in RECAP_FOUND
            or (state.recap_source or "").startswith("unclear:")
            or (state.recap_source in RECAP_NONE and state.transcript_key)
        ):
            state.recap_checked_at = None
        if (
            (state.preview_rule or 1) < PREVIEW_RULE
            and state.preview_source in PREVIEW_NONE
            and state.transcript_key
        ):
            state.preview_checked_at = None
        state.job_state = "queued"
        state.requested_action = "recap"
        state.requested_at = now
    db.session.commit()
    return len(due)


def _library_ids():
    return db.session.query(MediaIdentity.library_id).distinct().all()


def _work_waiting(now) -> bool:
    """Any job queued and due, or running."""
    return (
        db.session.query(ChapterState.id)
        .filter(
            or_(
                ChapterState.job_state == "running",
                and_(
                    ChapterState.job_state == "queued",
                    or_(
                        ChapterState.next_attempt_at.is_(None),
                        ChapterState.next_attempt_at <= now,
                    ),
                ),
            )
        )
        .first()
        is not None
    )


def _chain_subtitles(state_id):
    """After a chapter job, add subtitles while the transcript is fresh."""
    db.session.expire_all()
    state = db.session.get(ChapterState, state_id)
    if not state or state.job_state != "idle" or state.subtitle_status is not None:
        return
    if state.part is None or not state.part.has_file:
        return  # the file has gone (replaced or deleted); the next copy starts afresh
    try:
        enabled = config_for(state.media.library_id)["subtitles"]["enabled"]
    except ChapterConfigError:
        return
    if enabled:
        state.job_state = "queued"
        state.requested_action = "subtitles"
        state.requested_at = utcnow()
        db.session.commit()


def _smart(state) -> bool:
    """Recaps are found from transcripts, which only Smart libraries make."""
    try:
        config = config_for(state.media.library_id)
    except ChapterConfigError:
        return False
    return config["mode"] == "smart" and config["semantic"]["enabled"]


def _chain_recap(state_id):
    """After an episode's other jobs, check it for a recap (once)."""
    db.session.expire_all()
    state = db.session.get(ChapterState, state_id)
    if (
        not state
        or state.job_state != "idle"
        or state.markers_checked_at is not None
        or state.part is None
        or not state.part.has_file
        or state.part.kind != "episode"
        or not _smart(state)
    ):
        return
    state.job_state, state.requested_action = "queued", "recap"
    state.requested_at = utcnow()
    db.session.commit()


def _subtitles_done(state, status, *, error=None, fields=None):
    state.subtitle_status = status
    state.subtitle_error = error
    state.subtitle_processed_at = utcnow()
    state.job_state = "idle"
    state.requested_action = None
    state.next_attempt_at = None
    db.session.commit()
    _log(f"subtitles_{status}", error=error, **(fields or {}))
    return status


def _ours(state, target) -> bool:
    if not state.subtitle_fingerprint or not target.exists():
        return False
    try:
        return digest(target.read_text(encoding="utf-8")) == state.subtitle_fingerprint
    except (OSError, UnicodeDecodeError):
        return False


def _sidecar_key(path: Path) -> dict:
    stat = path.stat()
    return {"size": stat.st_size, "mtime": int(stat.st_mtime)}


def _sync_segments(info, config, opts):
    """What's said in the stretches the sync check listens to, or an error."""
    from .transcribe import transcribe

    segments, other = [], []
    stretches = subtitle_sync.windows(info.duration)
    for window in stretches:
        try:
            found, details = transcribe(
                info,
                config["semantic"]["model"],
                opts["whisper_device"],
                cache_dir() / "transcripts",
                window=window,
            )
        except (MediaToolError, RuntimeError) as exc:
            return None, str(exc)
        language = details.get("language")
        if language and language != "en":
            # One stretch can be another language (a scene abroad), or an
            # accent misheard as one: only most of them decide.
            other.append(language)
        else:
            segments += found
    if len(other) * 2 > len(stretches):
        return None, f"The audio is not English (detected: {other[0]})"
    return segments, None


def _other_episode(part, segments) -> dict | None:
    """Which other episode of the season a file really is, from its speech:
    the one whose downloaded English subtitles hold most of what's said.
    {"fits": episode number, "found", "spoken"}, or None."""
    siblings = (
        db.session.query(MediaPart)
        .filter(
            MediaPart.media_identity_id == part.media_identity_id,
            MediaPart.season_number == part.season_number,
            MediaPart.episode_number != part.episode_number,
            MediaPart.has_file.is_(True),
            MediaPart.file_path.isnot(None),
        )
        .all()
    )
    others = {}
    for sibling in siblings:
        for name in sidecar_english(sibling.file_path, text_only=True):
            if not name.lower().endswith(".srt"):
                continue
            try:
                text, _encoding = read_text(Path(sibling.file_path).with_name(name))
            except OSError:
                continue
            others[sibling.episode_number] = subtitle_sync.parse_srt(text)
            break
    match = subtitle_sync.which_episode(segments, others)
    if match is None:
        return None
    number, found, spoken = match
    return {"fits": number, "found": found, "spoken": spoken}


def _check_sync(state, part, media, path, info, names, config, opts, fields):
    """Checks the English .srt files beside the video that Curatarr didn't
    write: in sync ones are kept, ones off by a steady amount are re-timed
    (the original kept as .unsynced), and ones that can't be fixed that way
    are set aside as .out-of-sync. Returns the status to finish with, or
    None when no English subtitles are left and Curatarr should make its own.
    """
    video = Path(path)
    record = dict(state.subtitle_sync or {})
    files = dict(record.get("files") or {})
    segments = error = None
    kept, resynced, changed = False, False, False
    for name in names:
        target = video.with_name(name)
        if target.suffix.lower() != ".srt":
            kept = True  # only SRT is re-timed; others are trusted as before
            continue
        try:
            key = _sidecar_key(target)
        except OSError:
            continue
        known = files.get(name) or {}
        if known.get("key") == key:
            outcome = known.get("outcome")
            kept = kept or outcome != "set_aside"
            resynced = resynced or outcome == "resynced"
            continue
        if segments is None and error is None:
            segments, error = _sync_segments(info, config, opts)
            record.pop("episode", None)  # decided afresh by this check
        entry = {"key": key, "checked_at": utcnow().isoformat()}
        files[name] = entry
        if error:
            entry |= {"outcome": "unchecked", "reason": error}
            kept = True
            continue
        try:
            text, encoding = read_text(target)
        except OSError as exc:
            entry |= {"outcome": "unchecked", "reason": str(exc)}
            kept = True
            continue
        result = subtitle_sync.judge(
            subtitle_sync.parse_srt(text), segments, info.duration
        )
        entry["result"] = result.as_dict()
        if result.verdict == "shifted":
            fixed = subtitle_sync.retime(text, result.delay, result.rate)
            after = subtitle_sync.judge(
                subtitle_sync.parse_srt(fixed), segments, info.duration
            )
            if after.verdict != "in_sync":
                result.verdict = "mismatch"
                result.reason = "Re-timing it didn't bring it into line"
                entry["result"] = result.as_dict()
            else:
                backup = target.with_name(name + ".unsynced")
                partial = target.with_name(name + ".partial")
                try:
                    partial.write_text(fixed, encoding=encoding)
                    # Contents only: copying the file's dates and permissions
                    # isn't allowed on some network shares.
                    shutil.copyfile(target, backup)
                    os.replace(partial, target)
                    entry["key"] = _sidecar_key(target)
                except OSError as exc:
                    _best_effort_unlink(partial)
                    entry |= {"outcome": "unchecked", "reason": str(exc)}
                    kept = True
                    continue
                entry |= {"outcome": "resynced", "backup": backup.name}
                kept = resynced = changed = True
                audit(
                    "subtitles_resynced",
                    media.id,
                    f"Re-timed the English subtitles of {_part_label(part)} to "
                    f"match the speech: they were {result.reason}.",
                    f"subtitles-resync:{state.id}:{name}:{key['mtime']}",
                    payload={"file": str(target), "backup": backup.name}
                    | result.as_dict(),
                )
                continue
        if result.verdict == "mismatch" and part.kind == "episode":
            other = _other_episode(part, segments)
            if other:
                record["episode"] = other | {
                    "file": video.name,
                    # A file moved into this slot later takes the name too.
                    "size": video.stat().st_size,
                    "subtitles": name,
                }
        if result.verdict == "mismatch":
            aside = target.with_name(name + ".out-of-sync")
            try:
                os.replace(target, aside)
            except OSError as exc:
                entry |= {"outcome": "unchecked", "reason": str(exc)}
                kept = True
                continue
            entry |= {"outcome": "set_aside", "aside": aside.name}
            changed = True
            audit(
                "subtitles_set_aside",
                media.id,
                f"Set aside the English subtitles of {_part_label(part)}: "
                f"{result.reason[:1].lower() + result.reason[1:]}.",
                f"subtitles-aside:{state.id}:{name}:{key['mtime']}",
                payload={"file": str(target), "aside": aside.name} | result.as_dict(),
            )
            continue
        if result.verdict == "in_sync" and known.get("outcome") == "resynced":
            # Checked again after Curatarr re-timed it: still say so.
            entry |= {
                "outcome": "resynced",
                "backup": known.get("backup"),
                "result": known.get("result"),
            }
            kept = resynced = True
            continue
        entry["outcome"] = result.verdict  # in_sync, or unknown: left alone
        kept = True
    state.subtitle_sync = record | {"files": files}
    db.session.commit()
    _log("subtitles_sync_checked", files=files, **fields)
    if changed and kept:
        _refresh_jellyfin(part, media)
    if not kept:
        return None
    return "resynced" if resynced else "existing"


def _restore_set_aside(state, path) -> bool:
    """Puts back subtitles set aside as out of sync (when Curatarr's own are
    removed), and forgets asking for Curatarr's own regardless. True if any
    were put back."""
    video = Path(path)
    record = dict(state.subtitle_sync or {})
    files = dict(record.get("files") or {})
    restored = False
    for name, entry in files.items():
        if entry.get("outcome") != "set_aside":
            continue
        aside, target = video.with_name(entry["aside"]), video.with_name(name)
        if aside.exists() and not target.exists():
            try:
                os.replace(aside, target)
            except OSError:
                continue
            files[name] = {}  # checked again if a subtitle job runs
            restored = True
    record.pop("own", None)  # removed: no longer wanted regardless
    state.subtitle_sync = record | {"files": files}
    return restored


def _foreign_audio(info) -> bool:
    """No English audio, and audio labelled as another language."""
    from .dubs import code

    languages = {
        code(s.get("language")) for s in info.streams if s.get("codec_type") == "audio"
    }
    return "en" not in languages and bool(languages - {None})


def run_subtitles(state, action, part, media, path, config, opts) -> str:
    """Write (or remove) the generated English subtitle file for one video."""
    fields = {"state_id": state.id, "action": action, "file": path}
    if not path or not file_exists(path):
        return _subtitles_done(
            state, "failed", error="The media file was not found", fields=fields
        )
    target = generated_path(path)
    ours = _ours(state, target)
    if action == "remove_subtitles":
        if not ours:
            return _subtitles_done(
                state,
                state.subtitle_status or "failed",
                error="That subtitle file was not written by Curatarr, or was "
                "changed since, so it is left alone",
                fields=fields,
            )
        try:
            target.unlink()
        except OSError as exc:
            return _subtitles_done(state, "failed", error=str(exc), fields=fields)
        state.subtitle_fingerprint = None
        state.subtitle_path = None
        state.subtitle_made_with = None
        restored = _restore_set_aside(state, path)
        _refresh_jellyfin(part, media)
        audit(
            "subtitles_removed",
            media.id,
            f"Removed Curatarr's generated subtitles from {_part_label(part)}.",
            f"subtitles-remove:{state.id}:{utcnow().isoformat()}",
            payload={"file": str(target)},
        )
        return _subtitles_done(
            state, "existing" if restored else "removed", fields=fields
        )
    try:
        info = probe(path)
    except (MediaToolError, OSError) as exc:
        return _subtitles_done(state, "failed", error=str(exc), fields=fields)
    if target.exists() and not ours:
        return _subtitles_done(
            state,
            "existing",
            error=f"{target.name} already exists and was not written by Curatarr",
            fields=fields,
        )
    own = bool((state.subtitle_sync or {}).get("own"))  # asked for regardless
    if not ours and not own:
        if embedded_english(info.streams, text_only=True):
            return _subtitles_done(state, "existing", fields=fields)
        outside = sidecar_english(path, text_only=True)
        if outside and not config["subtitles"].get("check_sync", True):
            return _subtitles_done(state, "existing", fields=fields)
        if outside and _foreign_audio(info):
            # A transcript of audio in another language is Whisper's English
            # translation, which never matches people's subtitles line for
            # line: good subtitles were set aside as out of sync.
            return _subtitles_done(state, "existing", fields=fields)
        if outside:
            status = _check_sync(
                state, part, media, path, info, outside, config, opts, fields
            )
            if status:
                return _subtitles_done(state, status, fields=fields)
        pictures = embedded_english(info.streams) or sidecar_english(path)
        if pictures and not config["subtitles"].get("replace_pictures", True):
            return _subtitles_done(state, "pictures", fields=fields)
    busy = import_activity(part, media, info, opts["settle_minutes"])
    if busy and "playing" not in busy:  # a file beside the video is fine to add
        state.job_state = "queued"
        state.next_attempt_at = utcnow() + timedelta(minutes=DEFER_MINUTES)
        state.subtitle_error = f"Waiting: {busy}"
        db.session.commit()
        return "deferred"
    started = time.monotonic()
    try:
        from .transcribe import transcribe

        segments, details = transcribe(
            info,
            config["semantic"]["model"],
            opts["whisper_device"],
            cache_dir() / "transcripts",
            words=True,
        )
    except (MediaToolError, RuntimeError) as exc:
        return _subtitles_done(state, "failed", error=str(exc), fields=fields)
    language = details.get("language")
    if language and language != "en":
        return _subtitles_done(
            state,
            "skipped_language",
            error=f"The audio is not English (detected: {language})",
            fields=fields,
        )
    reading = config["subtitles"].get("reading", "standard")
    cues = cues_from(segments, reading)
    if not cues:
        return _subtitles_done(state, "no_speech", fields=fields)
    text = srt_text(cues)
    partial = target.with_name(target.name + ".partial")
    try:
        partial.write_text(text, encoding="utf-8")
        os.replace(partial, target)
    except OSError as exc:
        _best_effort_unlink(partial)
        return _subtitles_done(state, "failed", error=str(exc), fields=fields)
    state.subtitle_fingerprint = digest(text)
    state.subtitle_path = str(target)
    state.subtitle_made_with = made_with(details, config["semantic"]["model"], reading)
    refresh_error = _refresh_jellyfin(part, media)
    audit(
        "subtitles_generated",
        media.id,
        f"Added generated English subtitles ({len(cues)} lines) to "
        f"{_part_label(part)}.",
        f"subtitles:{state.id}:{state.subtitle_fingerprint[:16]}",
        payload={
            "file": str(target),
            "cues": len(cues),
            "transcript_cached": details.get("cached"),
            "jellyfin_refresh": refresh_error or "requested",
        },
    )
    fields |= {
        "cues": len(cues),
        "transcript_cached": details.get("cached"),
        "processing_seconds": round(time.monotonic() - started, 1),
    }
    return _subtitles_done(state, "generated", fields=fields)


def _best_effort_unlink(path):
    try:
        path.unlink()
    except OSError:
        pass


def queue_subtitles(library_id=None) -> int:
    """Queue every file not yet checked for subtitles (or whose check failed)."""
    count = 0
    for part in _parts_query(library_id):
        state = state_for(part)
        if state.job_state != "idle" or state.subtitle_status not in {
            None,
            "failed",
        }:
            continue
        state.job_state = "queued"
        state.requested_action = "subtitles"
        state.requested_at = utcnow()
        count += 1
    db.session.commit()
    return count


def _part_label(part):
    if part.kind == "episode":
        return f"S{part.season_number or 0:02}E{part.episode_number or 0:02}"
    return "the movie file"


# --- Dispatch ---------------------------------------------------------------

_threads: dict[str, threading.Thread] = {}
_batches: dict[str, set] = {}  # the jobs each running thread was given
_threads_lock = threading.Lock()


def _alive():
    with _threads_lock:
        for key in [k for k, t in _threads.items() if not t.is_alive()]:
            del _threads[key]
            _batches.pop(key, None)
        return dict(_threads)


def release_abandoned_jobs() -> int:
    """At worker start: requeue jobs the previous worker left running.

    Only the worker runs chapter jobs, so a claim on a running job at startup
    belongs to a process that has stopped. Waiting for it to expire held up
    every slot for up to ten minutes after each restart.
    """
    from sqlalchemy import delete

    from .models import JobLease

    abandoned = db.session.query(ChapterState).filter_by(job_state="running").all()
    for state in abandoned:
        db.session.execute(
            delete(JobLease).where(JobLease.scope == f"chapters:{state.id}")
        )
        state.job_state = "queued"
    db.session.commit()
    return len(abandoned)


def recover_stale_jobs():
    """Requeue jobs left running by a worker that stopped mid-job."""
    from .models import JobLease

    live = {
        row.scope
        for row in db.session.query(JobLease).filter(
            JobLease.scope.like("chapters:%"), JobLease.expires_at > utcnow()
        )
    }
    for state in db.session.query(ChapterState).filter_by(job_state="running"):
        if f"chapters:{state.id}" not in live and state.id not in _alive():
            state.job_state = "queued"
    db.session.commit()


def _due_jobs(limit, *, scans, recaps=False):
    """The next jobs to start: scans, recap checks, or everything else."""
    now = utcnow()
    query = db.session.query(ChapterState).filter(ChapterState.job_state == "queued")
    if scans:
        query = query.filter(ChapterState.requested_action == "scan")
    elif recaps:
        query = query.filter(ChapterState.requested_action == "recap")
        if _chapter_backlog():
            # Checking an episode with no saved transcript means transcribing its
            # opening and ending, which takes the GPU from chapter jobs (it
            # doubled their time). Until the backlog is done, only episodes that
            # need none go ahead, plus checks asked for from an episode's page,
            # and episodes someone is watching or will watch next.
            from . import up_next

            soon = list(up_next.part_ids())
            query = query.filter(
                or_(
                    ChapterState.transcript_key.isnot(None),
                    ChapterState.requested_at < now - timedelta(days=365),
                    ChapterState.media_part_id.in_(soon),
                )
            )
    else:
        query = query.filter(
            or_(
                ChapterState.requested_action.is_(None),
                ChapterState.requested_action.notin_(("scan", "recap")),
            )
        )
    # Subtitles that reuse a saved transcript take seconds, and a redo reuses
    # its transcript too; neither should wait behind a backlog of thousands.
    # Subtitles that need transcribing first (a backfill, such as files whose
    # only English subtitles are pictures) go last: new imports come first.
    priority = case(
        (
            and_(
                ChapterState.requested_action == "subtitles",
                ChapterState.transcript_key.isnot(None),
            ),
            0,
        ),
        (ChapterState.requested_action == "regenerate", 1),
        (ChapterState.requested_action == "recap", 1),
        # Files kept with their own chapters, looked at again: after new ones.
        (
            and_(
                ChapterState.requested_action == "auto",
                ChapterState.chapter_status == "existing",
            ),
            3,
        ),
        (ChapterState.requested_action == "auto", 2),
        (ChapterState.requested_action == "subtitles", 4),
        else_=3,
    )
    from . import up_next

    # What's playing and what people will watch next go first, in watching
    # order, whatever kind of job it is.
    soon = up_next.rank(ChapterState.media_part_id)
    rows = (
        query.order_by(soon, priority, ChapterState.requested_at)
        .limit(limit * 4 + 100)
        .all()
    )
    from . import dub_jobs

    dubs_on = not scans and not recaps and dub_jobs.enabled()
    return [
        row
        for row in rows
        if (not row.next_attempt_at or _as_datetime(row.next_attempt_at) <= now)
        and not dub_jobs.holds_chapters(row, dubs_on)
    ][:limit]


def _chapter_backlog() -> bool:
    """Chapter jobs (not checks or subtitles) are running or ready to. One
    waiting to retry later (a file that can't be reached) doesn't count: it
    would hold every check back for as long as it waits."""
    now = utcnow()
    return (
        db.session.query(ChapterState.id)
        .filter(
            ChapterState.job_state.in_(("queued", "running")),
            or_(
                ChapterState.requested_action.is_(None),
                ChapterState.requested_action.in_(("auto", "generate", "regenerate")),
            ),
            or_(
                ChapterState.job_state == "running",
                ChapterState.next_attempt_at.is_(None),
                ChapterState.next_attempt_at <= now,
            ),
        )
        .first()
        is not None
    )


class DatabaseBusy(RuntimeError):
    pass


def _run_one(app, state_id, llm):
    scope = f"chapters:{state_id}"
    try:
        owner = leases.acquire(scope, LEASE_SECONDS)
    except OperationalError as exc:
        db.session.rollback()
        raise DatabaseBusy from exc
    if not owner:
        return
    try:
        state = db.session.get(ChapterState, state_id)
        if not state or state.job_state != "queued":
            return
        action = state.requested_action
        state.job_state = "running"
        db.session.commit()
        with leases.keep_alive(scope, owner, LEASE_SECONDS):
            run_job(state_id, llm=llm)
        if action in {"auto", "generate", "regenerate"}:
            _chain_subtitles(state_id)
        if action in {"auto", "generate", "regenerate", "subtitles"}:
            _chain_recap(state_id)
    except throttle.Interrupted:
        # All work was paused on request: start this job again on resume.
        db.session.rollback()
        _best_effort(lambda: _requeue(state_id))
    except (OperationalError, PendingRollbackError) as exc:
        # SQLite allows one writer; discovery holds a long write transaction.
        # Put the job back rather than failing it. (A lock hit during an
        # autoflush surfaces as PendingRollbackError on the next query.)
        db.session.rollback()
        _best_effort(lambda: _requeue(state_id))
        raise DatabaseBusy from exc
    except Exception as exc:
        db.session.rollback()
        app.logger.exception("Chapter job %s failed unexpectedly", state_id)
        failure, detail = exc, traceback.format_exc()
        _best_effort(lambda: _fail_unexpected(state_id, failure, detail))
    finally:
        # If this cannot be released now, it expires and the job is requeued.
        _best_effort(lambda: leases.release(scope, owner))


def _requeue(state_id):
    state = db.session.get(ChapterState, state_id)
    if state and state.job_state == "running":
        state.job_state = "queued"
        db.session.commit()


def _fail_unexpected(state_id, exc=None, detail=None):
    """Record what went wrong, in words, with where it happened (the last
    lines of the traceback) for the Details link: "see the worker log"
    pointed at something the web app can't show."""
    state = db.session.get(ChapterState, state_id)
    if state and state.job_state == "running":
        said = str(exc or "").strip().splitlines()
        what = f"{type(exc).__name__}: {said[0][:200]}" if said else type(exc).__name__
        _fail(state, f"Unexpected error: {what}" if exc else "Unexpected error")
        state.chapter_error_detail = (
            "\n".join((detail or "").strip().splitlines()[-25:]) or None
        )
        db.session.commit()


def _best_effort(write):
    try:
        write()
    except OperationalError:
        db.session.rollback()


def _run_leased(app, state_ids, llm=None):
    with app.app_context():
        for state_id in state_ids:
            try:
                _run_one(app, state_id, llm)
            except DatabaseBusy:
                app.logger.warning(
                    "Chapter jobs paused: the database is busy; resuming next cycle"
                )
                return


def playback_active() -> bool:
    """Whether anyone is playing something in Jellyfin right now."""
    try:
        sessions = client("jellyfin").sessions() or []
    except IntegrationError:
        return False  # cannot tell; do not hold work back indefinitely
    from .services import watching

    return any(watching(session) for session in sessions)


def _set_paused(pause: bool):
    if throttle.set_paused(pause):
        set_setting("chapters_paused_since", utcnow().isoformat() if pause else None)
        _log("chapters_paused" if pause else "chapters_resumed")
    elif not pause and setting("chapters_paused_since"):
        # Left by a worker that stopped while paused: a new one starts unpaused,
        # so Home kept saying "Paused" with nobody watching.
        set_setting("chapters_paused_since", None)


def playback_sessions() -> list[dict]:
    try:
        return client("jellyfin").sessions() or []
    except IntegrationError:
        return []  # cannot tell; don't hold work back indefinitely


def _share_reading(sessions, *, paused) -> tuple[float | None, float, bool]:
    from . import share_speed

    try:
        return share_speed.measure(sessions, paused)
    except OperationalError:
        db.session.rollback()  # a busy moment: measured next time
        return None, 0.0, False


def _note_slow_share(share, need):
    """History: work paused because the media share read too slowly."""
    from . import share_speed

    last = (setting(share_speed.KEY, {}) or {}).get("last") or {}
    now = utcnow()
    audit(
        "share_slow",
        None,
        f"Paused Curatarr's work: the media share read at {share:.1f} MB/s while "
        f"{last.get('title') or 'something'} was playing, and the streams need "
        f"{need:.1f} MB/s (it should read at least {share_speed.HEADROOM} times "
        "that).",
        f"share-slow:{now.isoformat(timespec='minutes')}",
        payload={"mbps": round(share, 1), "need": round(need, 2)},
    )


def _share_summary() -> dict | None:
    """The media share's latest reading (``now``, when taken in the last two
    minutes) and the week's slowest, for the activity card."""
    from . import share_speed

    state = setting(share_speed.KEY, {}) or {}
    if not state.get("last"):
        return None
    last = dict(state["last"])
    taken = _as_datetime(last.get("at"))
    slowest = dict(state.get("slowest") or last)
    slowest["at"] = _as_datetime(slowest.get("at"))
    return {
        "now": last if taken and utcnow() - taken < timedelta(minutes=2) else None,
        "slowest": slowest,
        "headroom": share_speed.HEADROOM,
    }


def _record_limit(limit: int, reason: str):
    """Keep the current job limit for the Activity card (written only on change)."""
    current = {"limit": limit, "reason": reason}
    if setting("chapter_job_limit") != current:
        set_setting("chapter_job_limit", current)


def dispatch(*, synchronous=False, llm=None) -> int:
    """Start queued chapter jobs up to the configured concurrency.

    Scans (ffprobe only) run in one batch thread of their own so a library scan
    does not wait behind, or crowd out, transcription jobs.
    """
    from . import adaptive

    recover_stale_jobs()
    try:
        opts = options()
    except ChapterConfigError:
        opts = GLOBAL_DEFAULTS
    has_work = (
        db.session.query(ChapterState.id)
        .filter(ChapterState.job_state.in_(("queued", "running")))
        .first()
        is not None
    )
    sessions = playback_sessions()
    # The media share is watched whenever someone plays something, work or
    # not, so Home can say how it's keeping up.
    share, need, share_slow = _share_reading(
        sessions, paused=adaptive.controller.paused_until is not None
    )
    if not has_work:
        _set_paused(False)
        return 0
    playing, transcoding = adaptive.viewers(sessions)
    from . import viewers

    try:
        viewers.note(sessions)
    except OperationalError:
        db.session.rollback()  # a busy moment: noted next time
    if not opts["pause_during_playback"]:
        playing = transcoding = 0  # "make room for people watching" is off
        share_slow = False
    reading = adaptive.Reading(
        adaptive.cpu_use(),
        adaptive.gpu_use(),
        playing,
        transcoding,
        adaptive.last_decoder,
        adaptive.last_own_gpu,
        share=share,
        need=need,
        share_slow=share_slow,
    )
    adaptive.leave_decoder = bool(transcoding)
    busy = (
        db.session.query(func.count(ChapterState.id))
        .filter(
            ChapterState.job_state == "running",
            ChapterState.requested_action != "scan",
        )
        .scalar()
    )
    decision = adaptive.controller.decide(
        reading, most=opts["concurrency"], running=busy, waiting=True
    )
    _record_limit(decision.limit, decision.reason)
    if decision.suspend and share_slow and not throttle.paused():
        _note_slow_share(share, need)
    _set_paused(decision.suspend)
    if decision.suspend:
        return 0
    app = current_app._get_current_object()
    started = 0
    running = _alive()
    if "scan" not in running:
        scans = [row.id for row in _due_jobs(SCAN_BATCH, scans=True)]
        if scans:
            started += len(scans)
            if synchronous:
                _run_leased(app, scans, llm)
            else:
                _start("scan", app, scans, llm)
    # Counted in the database, so the limit holds across worker processes.
    busy = max(busy, len([k for k in running if k != "scan"]))
    free = decision.limit - busy
    recap_slots = [key for key in running if key.startswith("recap")]
    taken = set().union(*(_batches.get(key, set()) for key in recap_slots))

    def start_recaps(slot_count) -> int:
        # Skip-marker checks run back to back in batches, one batch per slot;
        # each batch has episodes of its own so slots never wait on each other.
        nonlocal started
        opened = 0
        while opened < slot_count:
            ids = [
                row.id
                for row in _due_jobs(RECAP_BATCH + len(taken), scans=False, recaps=True)
                if row.id not in taken
            ][:RECAP_BATCH]
            if not ids:
                break
            key = next(
                f"recap-{n}" for n in range(1, 100) if f"recap-{n}" not in running
            )
            running[key] = None
            recap_slots.append(key)
            taken.update(ids)
            started += len(ids)
            opened += 1
            if synchronous:
                _run_leased(app, ids, llm)
            else:
                _start(key, app, ids, llm)
        return opened

    if not recap_slots:
        # Always one slot for skip-marker checks, so they never stall behind
        # a long run of chapter jobs: even when chapter jobs already fill the
        # limit (it drops while the machine is busy), this one starts, and
        # the next chapter job waits for the room.
        free -= start_recaps(1)
    if free <= 0:
        return started
    for row in _due_jobs(free, scans=False):
        if row.id in running:
            continue
        started += 1
        free -= 1
        if synchronous:
            _run_leased(app, [row.id], llm)
        else:
            _start(row.id, app, [row.id], llm)
    if free > 0:
        # Room left over (nobody watching, few chapter jobs): more batches.
        start_recaps(free)
    return started


def _start(key, app, state_ids, llm):
    _batches[key] = set(state_ids)
    thread = threading.Thread(
        target=_run_leased,
        args=(app, state_ids, llm),
        name=f"curatarr-chapters:{key}",
        daemon=True,
    )
    with _threads_lock:
        _threads[key] = thread
    thread.start()


# --- Maintenance ------------------------------------------------------------


def _parts_query(library_id=None):
    query = (
        db.session.query(MediaPart)
        .join(MediaIdentity, MediaPart.media_identity_id == MediaIdentity.id)
        .join(Library, MediaIdentity.library_id == Library.id)
        .filter(
            Library.media_type.in_(("tv", "movies")),
            MediaIdentity.missing_since.is_(None),
            MediaPart.has_file.is_(True),
            MediaPart.file_path.isnot(None),
        )
    )
    if library_id:
        query = query.filter(MediaIdentity.library_id == library_id)
    return query


def queue_scan(library_id=None, *, everything=False) -> int:
    """Queue a read-only scan of files not scanned yet, or of every file."""
    count = 0
    for part in _parts_query(library_id):
        state = state_for(part)
        if state.job_state != "idle":
            continue
        if not everything and state.duration_seconds is not None:
            continue  # scanned already
        state.job_state = "queued"
        state.requested_action = "scan"
        state.requested_at = utcnow()
        count += 1
    db.session.commit()
    return count


def file_locations_known() -> bool:
    return _parts_query().first() is not None


def request_scan_after_discovery(library_id=None):
    set_setting("chapter_scan_requested", {"library_id": library_id})


def run_requested_scan() -> int:
    """After discovery: start a scan that was asked for before paths existed."""
    requested = setting("chapter_scan_requested")
    if not requested:
        return 0
    set_setting("chapter_scan_requested", None)
    return queue_scan(requested.get("library_id"))


def needs_chapters_query(library_id=None):
    query = (
        db.session.query(ChapterState)
        .join(MediaPart, ChapterState.media_part_id == MediaPart.id)
        .join(MediaIdentity, MediaPart.media_identity_id == MediaIdentity.id)
        .filter(
            ChapterState.chapter_status.in_(("not_processed", "dry_run", "failed")),
            ChapterState.duration_seconds.isnot(None),
            MediaPart.has_file.is_(True),
        )
    )
    if library_id:
        query = query.filter(MediaIdentity.library_id == library_id)
    return query


def needs_subtitles_query(library_id=None, queued=False):
    """Files not yet checked for subtitles, or whose check failed (mirrors
    queue_subtitles); with ``queued``, those with a job waiting or running."""
    if queued:
        waiting = ChapterState.job_state.in_(("queued", "running"))
    else:
        waiting = or_(
            ChapterState.job_state.is_(None), ChapterState.job_state == "idle"
        )
    return (
        _parts_query(library_id)
        .outerjoin(ChapterState, ChapterState.media_part_id == MediaPart.id)
        .filter(
            or_(
                ChapterState.subtitle_status.is_(None),
                ChapterState.subtitle_status == "failed",
            ),
            waiting,
        )
    )


ACTION_LABELS = {
    "scan": "Scan",
    "auto": "Automatic",
    "generate": "Generate",
    "regenerate": "Regenerate",
    "remove": "Remove",
    "preview": "Preview",
    "subtitles": "Subtitles",
    "remove_subtitles": "Remove subtitles",
    "recap": "Check skip markers",
}


# Fast jobs that never set chapter_processed_at; they don't count towards the forecast.
FORECAST_EXCLUDED_ACTIONS = ("scan", "subtitles", "remove_subtitles", "recap")
# A day evens out evenings when jobs pause for viewers and long films transcribing.
FORECAST_WINDOW = timedelta(hours=24)
FORECAST_LONG_WINDOW = timedelta(hours=72)
FORECAST_MIN_SAMPLES = 3


def _overall():
    from .progress import overall

    return overall()


PACE_WINDOWS = (timedelta(hours=1), timedelta(hours=6), timedelta(hours=24))


def _recent_pace(finished_since, started, now) -> float | None:
    """Items an hour at the best of the last hour's, six hours' and day's pace.
    The best, not the latest: work pauses while people watch, and an hour
    spent mostly paused (3 done) had 1,486 subtitle jobs reading as 20 days,
    where the last six hours ran at 60 an hour."""
    best = None
    for window in PACE_WINDOWS:
        since = max(now - window, started)
        hours = (now - since).total_seconds() / 3600
        count = finished_since(since)
        if count >= FORECAST_MIN_SAMPLES and hours > 0:
            best = max(best or 0.0, count / hours)
    return best


def subtitle_forecast(now=None) -> dict | None:
    """Progress and estimated finish for queued subtitle jobs, from the last
    hour's pace (or the last day's when the last hour has too few)."""
    now = now or utcnow()
    pending = db.session.query(ChapterState).filter(
        ChapterState.job_state.in_(("queued", "running")),
        ChapterState.requested_action == "subtitles",
    )
    remaining = pending.count()
    if not remaining:
        return None
    started = (
        _as_datetime(
            pending.with_entities(func.min(ChapterState.requested_at)).scalar()
        )
        or now
    )

    def finished_since(moment):
        return (
            db.session.query(func.count(ChapterState.id))
            .filter(ChapterState.subtitle_processed_at >= moment)
            .scalar()
        )

    rate = _recent_pace(finished_since, started, now)
    return {
        "remaining": remaining,
        "done": finished_since(started),
        "finishes_at": now + timedelta(hours=remaining / rate) if rate else None,
    }


def marker_forecast(now=None) -> dict | None:
    """Progress and estimated finish for queued skip-marker checks. The pace
    is the last hour's (they now run in several slots, so older rates mislead),
    or the last day's when the last hour has too few to tell."""
    now = now or utcnow()
    pending = db.session.query(ChapterState).filter(
        ChapterState.job_state.in_(("queued", "running")),
        ChapterState.requested_action == "recap",
    )
    remaining = pending.count()
    if not remaining:
        return None
    started = (
        _as_datetime(
            pending.with_entities(func.min(ChapterState.requested_at)).scalar()
        )
        or now
    )

    def checked_since(moment):
        return (
            db.session.query(func.count(ChapterState.id))
            .filter(ChapterState.markers_checked_at >= moment)
            .scalar()
        )

    done = checked_since(started)
    rate = _recent_pace(checked_since, started, now)
    eta = now + timedelta(hours=remaining / rate) if rate else None
    return {
        "remaining": remaining,
        "done": done,
        "percent": round(100 * done / (done + remaining), 1),
        "per_hour": rate,
        "finishes_at": eta,
        "left": _duration_words(eta - now) if eta else None,
        "started": started,
    }


def job_forecast(now=None) -> dict | None:
    """Progress and estimated finish for the queued chapter jobs, from the recent pace.

    The batch is everything queued since the oldest job still waiting; the pace is
    jobs finished per hour over the last 24 hours (72 when that's too few to tell).
    """
    now = now or utcnow()
    pending = db.session.query(ChapterState).filter(
        ChapterState.job_state.in_(("queued", "running")),
        or_(
            ChapterState.requested_action.is_(None),
            ChapterState.requested_action.notin_(FORECAST_EXCLUDED_ACTIONS),
        ),
    )
    remaining = pending.count()
    if not remaining:
        return None
    started = (
        _as_datetime(
            pending.with_entities(func.min(ChapterState.requested_at)).scalar()
        )
        or now
    )

    def finished_since(moment):
        return (
            db.session.query(func.count(ChapterState.id))
            .filter(ChapterState.chapter_processed_at >= moment)
            .scalar()
        )

    def video_since(moment):
        return (
            db.session.query(func.sum(ChapterState.duration_seconds))
            .filter(ChapterState.chapter_processed_at >= moment)
            .scalar()
        ) or 0

    done = finished_since(started)
    rate = video_rate = None
    for window in (FORECAST_WINDOW, FORECAST_LONG_WINDOW):
        since = max(now - window, started)
        hours = (now - since).total_seconds() / 3600
        count = finished_since(since)
        if count >= FORECAST_MIN_SAMPLES and hours > 0:
            rate = count / hours
            video_rate = video_since(since) / hours or None
            break
    # Paced by hours of video rather than files, so a run of long films after a
    # run of short episodes doesn't read as a slowdown. Files of unknown length
    # count as the average of those known.
    known, video_left = pending.with_entities(
        func.count(ChapterState.duration_seconds),
        func.sum(ChapterState.duration_seconds),
    ).one()
    hours_left = None
    if video_rate and known:
        hours_left = video_left * remaining / known / video_rate
    elif rate:
        hours_left = remaining / rate
    eta = now + timedelta(hours=hours_left) if hours_left is not None else None
    return {
        "remaining": remaining,
        "done": done,
        "percent": round(100 * done / (done + remaining), 1),
        "per_hour": rate,
        "video_per_hour": video_rate / 3600 if video_rate else None,
        "finishes_at": eta,
        "left": _duration_words(eta - now) if eta else None,
        "started": started,
    }


def _duration_words(delta: timedelta) -> str:
    minutes = max(int(delta.total_seconds() // 60), 1)
    days, rest = divmod(minutes, 24 * 60)
    hours, minutes = divmod(rest, 60)
    if days:
        return f"{days} day{'s' if days != 1 else ''}" + (
            f" {hours} h" if hours else ""
        )
    if hours:
        return f"{hours} h" + (f" {minutes} min" if minutes and hours < 3 else "")
    return f"{minutes} min"


def job_activity(recent=10) -> dict:
    """What the chapter jobs are doing now, for the maintenance page."""
    running = (
        db.session.query(ChapterState)
        .filter(ChapterState.job_state == "running")
        .order_by(ChapterState.updated_at)
        .all()
    )
    queued = dict(
        db.session.query(ChapterState.requested_action, func.count(ChapterState.id))
        .filter(ChapterState.job_state == "queued")
        .group_by(ChapterState.requested_action)
        .all()
    )
    waiting = (
        db.session.query(ChapterState)
        .filter(
            ChapterState.job_state == "queued",
            ChapterState.next_attempt_at.isnot(None),
        )
        .order_by(ChapterState.next_attempt_at)
        .limit(5)
        .all()
    )
    finished = (
        db.session.query(ChapterState)
        .filter(
            ChapterState.job_state == "idle",
            ChapterState.chapter_processed_at.isnot(None),
        )
        .order_by(ChapterState.chapter_processed_at.desc())
        .limit(recent)
        .all()
    )
    # Subtitle existence checks finish in milliseconds, so "running" is almost
    # never caught mid-job; show the most recent ones directly instead of
    # saying nothing is happening.
    subtitles_finished = (
        db.session.query(ChapterState)
        .filter(
            ChapterState.subtitle_status.isnot(None),
            ChapterState.subtitle_processed_at.isnot(None),
        )
        .order_by(ChapterState.subtitle_processed_at.desc())
        .limit(recent)
        .all()
    )
    last_recap = (
        db.session.query(ChapterState)
        .filter(ChapterState.markers_checked_at.isnot(None))
        .order_by(ChapterState.markers_checked_at.desc())
        .first()
    )
    recent_cutoff = utcnow() - timedelta(seconds=20)

    def recent(value) -> bool:
        # A row read earlier in this request (say, while still running) keeps its
        # old values even when a later query returns it again, so a time can
        # still be missing here.
        moment = _as_datetime(value)
        return moment is not None and moment >= recent_cutoff

    recently_active = bool(subtitles_finished) and recent(
        subtitles_finished[0].subtitle_processed_at
    )
    return {
        "paused_since": _as_datetime(setting("chapters_paused_since")),
        "job_limit": setting("chapter_job_limit"),
        "share": _share_summary(),
        "running": running,
        "recently_active": recently_active,
        "recap_active": last_recap
        if last_recap and recent(last_recap.markers_checked_at)
        else None,
        "subtitles_finished": subtitles_finished,
        "queued": {ACTION_LABELS.get(k, k): v for k, v in queued.items()},
        "queued_total": sum(queued.values()),
        "waiting": waiting,
        "finished": finished,
        "forecast": job_forecast(),
        "marker_forecast": marker_forecast(),
        "overall": _overall(),
    }


def file_label(state: ChapterState) -> str:
    part, media = state.part, state.media
    if part.kind == "episode":
        return f"{media.title} · S{part.season_number or 0:02}E{part.episode_number or 0:02}"
    return media.title


# Why chapter jobs fail, in the order they're checked, so Progress can group
# them and say what to do about each kind.
FAILURE_KINDS = (
    (
        "missing",
        "Couldn't find the file",
        (
            "Usually the network share was offline or the file was replaced. These are "
            "retried by themselves once the file can be read again."
        ),
        ("not found", "no longer exists", "can't be reached") + UNREACHABLE_ERRORS,
    ),
    (
        "unreadable",
        "File unreadable or damaged",
        (
            "Curatarr couldn't read the file, or it changed while being written. "
            "Another copy usually fixes it."
        ),
        ("Verification", "Invalid data", "moov atom", "End of file", "corrupt"),
    ),
    (
        "write",
        "Couldn't write to the file",
        "Often the share is read-only or Curatarr's account can't change the file.",
        ("Writing chapters failed", "Removing chapters failed", "Permission denied"),
    ),
    (
        "nothing",
        "Nothing produced chapters",
        "No scene changes or speech to work from (very short, silent or blank files).",
        ("No chapter method succeeded",),
    ),
    (
        "settings",
        "Settings problem",
        "Fix the chapter settings in Settings → Care, then try again.",
        ("Invalid chapter settings",),
    ),
    (
        "crash",
        "Curatarr hit an error",
        (
            "Something unexpected; each file says what, with the details under "
            "it. Trying again often works."
        ),
        ("Unexpected error",),
    ),
)


def failure_kind(state) -> str:
    error = state.chapter_error or ""
    for kind, _title, _advice, patterns in FAILURE_KINDS:
        if any(p.lower() in error.lower() for p in patterns):
            return kind
    return "other"


def failed_groups(library_id=None, shown=10) -> list[dict]:
    """Failed chapter jobs grouped by why, the biggest group first."""
    groups = {}
    for state in failed_query(library_id).order_by(ChapterState.updated_at.desc()):
        groups.setdefault(failure_kind(state), []).append(state)
    known = {kind: (title, advice) for kind, title, advice, _ in FAILURE_KINDS}
    known["other"] = ("Other", "Each one says why below.")
    return sorted(
        (
            {
                "kind": kind,
                "title": known[kind][0],
                "advice": known[kind][1],
                "count": len(states),
                "states": states[:shown],
            }
            for kind, states in groups.items()
        ),
        key=lambda g: -g["count"],
    )


def retry_failed_kind(kind, library_id=None) -> int:
    """Try the failed jobs of one kind again."""
    states = [s for s in failed_query(library_id).all() if failure_kind(s) == kind]
    for start in range(0, len(states), 50):  # short writes, so nothing waits long
        for state in states[start : start + 50]:
            if state.job_state != "running":
                _retry_failed(state)
        db.session.commit()
    return len(states)


def failed_query(library_id=None):
    """Files whose chapter job failed, including ones that couldn't be read at
    all (no length): the tab badge, Overview and the Progress list all use it."""
    query = (
        db.session.query(ChapterState)
        .join(MediaPart, ChapterState.media_part_id == MediaPart.id)
        .join(MediaIdentity, MediaPart.media_identity_id == MediaIdentity.id)
        .filter(ChapterState.chapter_status == "failed", MediaPart.has_file.is_(True))
    )
    if library_id:
        query = query.filter(MediaIdentity.library_id == library_id)
    return query


def maintenance_failed_count() -> int:
    return failed_query().count()


def maintenance_summary(library_id=None) -> dict:
    parts = _parts_query(library_id).count()
    rows = (
        db.session.query(ChapterState.chapter_status, func.count(ChapterState.id))
        .join(MediaPart, ChapterState.media_part_id == MediaPart.id)
        .join(MediaIdentity, MediaPart.media_identity_id == MediaIdentity.id)
        .filter(ChapterState.duration_seconds.isnot(None), MediaPart.has_file.is_(True))
    )
    if library_id:
        rows = rows.filter(MediaIdentity.library_id == library_id)
    by_status = dict(rows.group_by(ChapterState.chapter_status).all())
    scanned = sum(by_status.values())
    needing = sum(by_status.get(s, 0) for s in ("not_processed", "dry_run", "failed"))
    generated = sum(by_status.get(s, 0) for s in GENERATED_STATUSES.values())
    smart_libraries = _smart_library_ids()
    needing_smart = (
        needs_chapters_query(library_id)
        .filter(MediaIdentity.library_id.in_(smart_libraries or {""}))
        .count()
    )
    queued = (
        db.session.query(func.count(ChapterState.id))
        .filter(
            ChapterState.job_state.in_(("queued", "running")),
            # Chapter jobs only: skip-marker checks have their own count.
            or_(
                ChapterState.requested_action.is_(None),
                ChapterState.requested_action.notin_(FORECAST_EXCLUDED_ACTIONS),
            ),
        )
        .scalar()
    )
    subtitle_rows = (
        db.session.query(ChapterState.subtitle_status, func.count(ChapterState.id))
        .join(MediaPart, ChapterState.media_part_id == MediaPart.id)
        .join(MediaIdentity, MediaPart.media_identity_id == MediaIdentity.id)
        .filter(ChapterState.subtitle_status.isnot(None), MediaPart.has_file.is_(True))
    )
    if library_id:
        subtitle_rows = subtitle_rows.filter(MediaIdentity.library_id == library_id)
    subtitles = dict(subtitle_rows.group_by(ChapterState.subtitle_status).all())
    needing_subtitles = needs_subtitles_query(library_id).count()
    # Queued files aren't done either: left out, the bar read 100% while
    # hundreds of subtitle jobs were still waiting.
    subtitles_queued = needs_subtitles_query(library_id, queued=True).count()
    to_check = recaps_to_check(library_id)
    checked = markers_checked(library_id)
    existing = by_status.get("existing", 0)
    # Picture subtitles count when they're wanted as they are.
    with_subtitles = sum(
        subtitles.get(status, 0)
        for status in ("existing", "resynced", "pictures", "generated")
    )
    from . import dub_jobs

    dub_counts = dub_jobs.counts() if not library_id else {}
    return {
        **dub_counts,
        # Coverage: how much of what can have each thing now has it.
        "chapters_have": existing + generated,
        "chapters_possible": existing + generated + needing,
        "subtitles_have": with_subtitles,
        "subtitles_possible": with_subtitles + needing_subtitles + subtitles_queued,
        "markers_checked": checked,
        "markers_possible": checked + to_check,
        "subtitles_generated": subtitles.get("generated", 0),
        "subtitles_resynced": subtitles.get("resynced", 0),
        "subtitles_existing": subtitles.get("existing", 0)
        + subtitles.get("resynced", 0)
        + subtitles.get("pictures", 0),
        "subtitles_checked": sum(subtitles.values()),
        "files": parts,
        "scanned": scanned,
        "not_scanned": max(parts - scanned, 0),
        "existing": existing,
        "generated": generated,
        "needing": needing,
        "needing_subtitles": needing_subtitles,
        "subtitles_queued": subtitles_queued,
        "short": by_status.get("skipped_short", 0),
        "unsupported": by_status.get("unsupported_container", 0),
        "failed": failed_query(library_id).count(),
        "removed": by_status.get("removed", 0),
        "transcription_estimate": needing_smart,
        "smart_upgradable": smart_upgrade_query(library_id).count(),
        "recaps_to_check": to_check,
        "recaps_unqueued": recaps_to_check(library_id, unqueued=True),
        "recaps_found": recaps_found(library_id),
        "previews_found": previews_found(library_id),
        "markers_hidden": markers_hidden(library_id),
        "identity_issues": len(identity_issues(library_id)),
        "queued": queued,
    }


def _smart_library_ids() -> set:
    smart = set()
    for library in db.session.query(Library):
        try:
            config = config_for(library.id)
        except ChapterConfigError:
            continue
        if config["mode"] == "smart" and config["semantic"]["enabled"]:
            smart.add(library.id)
    return smart


def smart_upgrade_query(library_id=None):
    """Files in Smart libraries that got Navigation chapters instead.

    That happens when Ollama or transcription was unavailable at the time.
    Only chapters still exactly as Curatarr wrote them are listed.
    """
    query = (
        db.session.query(ChapterState)
        .join(MediaPart, ChapterState.media_part_id == MediaPart.id)
        .join(MediaIdentity, MediaPart.media_identity_id == MediaIdentity.id)
        .filter(
            ChapterState.chapter_status.in_(
                (GENERATED_STATUSES["scene_aligned"], GENERATED_STATUSES["fixed"])
            ),
            ChapterState.written_fingerprint.isnot(None),
            # Waiting only for subtitles counts: the redo adds them afterwards.
            or_(
                ChapterState.job_state == "idle",
                and_(
                    ChapterState.job_state == "queued",
                    ChapterState.requested_action == "subtitles",
                ),
            ),
            MediaPart.has_file.is_(True),
            MediaIdentity.library_id.in_(_smart_library_ids() or {""}),
        )
    )
    if library_id:
        query = query.filter(MediaIdentity.library_id == library_id)
    return query


def queue_smart_upgrade(library_id=None) -> int:
    count = 0
    for state in smart_upgrade_query(library_id):
        state.job_state = "queued"
        state.requested_action = "regenerate"
        state.requested_at = utcnow()
        state.attempts = 0
        state.next_attempt_at = None
        count += 1
    db.session.commit()
    return count


def queue_selected(state_ids, action) -> int:
    if action not in {"preview", "generate", "regenerate"}:
        raise ValueError("Unsupported bulk action")
    count = 0
    for state in db.session.query(ChapterState).filter(ChapterState.id.in_(state_ids)):
        if state.job_state == "idle":
            state.job_state = "queued"
            state.requested_action = action
            state.requested_at = utcnow()
            state.attempts = 0
            state.next_attempt_at = None
            count += 1
    db.session.commit()
    return count


def queue_library(library_id, action="generate") -> int:
    ids = [state.id for state in needs_chapters_query(library_id)]
    return queue_selected(ids, action)


def describe(state: ChapterState | None) -> dict:
    """What the title page shows for one file."""
    if not state or (
        state.chapter_status == "not_processed" and not state.chapter_count
    ):
        label = (
            "None" if state and state.duration_seconds is not None else "Not checked"
        )
    elif state.chapter_status == "existing":
        label = "Existing"
    elif state.chapter_status in GENERATED_STATUSES.values():
        label = "Generated"
    else:
        label = state.chapter_status.replace("_", " ").capitalize()
    return {
        "label": label,
        "source": {
            "embedded": "Embedded",
            "embedded_ok": "Embedded",
            "semantic": "Semantic",
            "scene_aligned": "Scene-aligned",
            "fixed": "Fixed interval",
        }.get(state.chapter_source if state else None, "—"),
        "count": state.chapter_count if state else None,
        "processed_at": state.chapter_processed_at if state else None,
        "can_remove": bool(state and state.written_fingerprint),
        "subtitles": {
            None: "Not checked",
            "generated": "Generated",
            "existing": "Already has English subtitles",
            "resynced": "Had English subtitles out of sync; re-timed",
            "pictures": "English subtitles only as pictures",
            "skipped_language": "Not English audio",
            "no_speech": "No speech found",
            "removed": "Removed",
            "failed": "Failed",
        }.get(state.subtitle_status if state else None, "—"),
        "subtitles_ours": bool(state and state.subtitle_fingerprint),
        "subtitles_made_with": (
            describe_subtitles(state.subtitle_made_with)
            if state and state.subtitle_fingerprint
            else None
        ),
        "queued": bool(state and state.job_state in {"queued", "running"}),
        "state": state,
        # English subtitles beside the file that the sync check set aside.
        "set_aside": bool(
            state
            and any(
                (entry or {}).get("outcome") == "set_aside"
                for entry in ((state.subtitle_sync or {}).get("files") or {}).values()
            )
        ),
        "recap": (state.recap_start, state.recap_end)
        if state and state.recap_end is not None
        else None,
        "preview": (state.preview_start, state.preview_end)
        if state and state.preview_start is not None
        else None,
        "markers_fixed": len(state.markers_hidden or []) if state else 0,
        "dub": _dub_label(state.dub_result if state else None),
    }


def _dub_label(result) -> tuple[str, str] | None:
    """(text, tone) for a film's dub check, or None when there's nothing to say."""
    if not result or "verdict" not in result:
        return None
    if result.get("replaced"):
        return "Replaced: no English audio", "accent"
    if result["verdict"] == "no_english":
        return "No English audio", "danger"
    if result.get("removed"):
        return "Other languages removed", "on"
    if result.get("applied"):
        return "English audio fixed", "on"
    if result["verdict"] == "english":
        return "English audio", "on"
    return None


def environment_status() -> dict:
    """Which tools this host has, for the settings page."""
    from .mediafile import tool
    from .transcribe import available, cuda_libraries, nvidia_gpu, recommended_extras

    status = {
        "ffprobe": tool("ffprobe"),
        "ffmpeg": tool("ffmpeg"),
        "mkvpropedit": tool("mkvpropedit"),
        "mkvextract": tool("mkvextract"),
        "faster_whisper": available(),
        "gpu": nvidia_gpu(),
        "cuda": cuda_libraries(),
        "extras": recommended_extras(),
        "ollama": None,
        "ollama_models": [],
    }
    try:
        from .semantic import LanguageModelError, Ollama

        status["ollama_models"] = Ollama(options()["ollama_url"], "probe").models()
        status["ollama"] = True
    except (LanguageModelError, ChapterConfigError, ValueError):
        status["ollama"] = False
    return status


# --- Recaps ------------------------------------------------------------------

RECAP_SIBLINGS = 60  # other episodes read for the series' closing line
RECAP_EARLIER = 60  # earlier episodes whose clips a recap may quote (any season)
RECAP_FROM_SUBTITLES = 6  # earlier episodes without a transcript read from subtitles
# How recaps are found. Raised when that changes, so episodes checked before
# are checked again (recheck_credits).
#   2: stock phrases don't count as quotes; the end moves past wordless clips
#      to the intro or a fade to black (recaps.settled_end)
#   3: a montage of clips nobody announces is a recap (recaps.find_montage),
#      so episodes found to have none are looked at again, from their
#      saved transcripts
#   4: earlier episodes without a transcript are read from their subtitles,
#      and transcripts made in the wrong language (Whisper's guess, not the
#      track's tag) are made again
#   5: wordless studio logos before "Previously on" are skipped with it
#   6: the fade that ends a recap is looked for 35 s after its last quoted line
#      (25 s missed FROM's cliffhanger endings)
#   7: a recap whose end can't be placed, running into a teaser of the episode
#      before its titles, is skipped up to the titles (recaps.recap_to_titles)
RECAP_RULE = 7
# 2: a bare "Next time…" near the end counts (markers.bare_opener). Episodes
# where none was found are looked at again from their saved transcripts.
PREVIEW_RULE = 2
RECAP_SKIP_AFTER = 4  # a series whose first episodes never say "previously on"


def _episode_order(part):
    return (part.season_number or 0, part.episode_number or 0)


def _transcript(key):
    hit = _transcript_and_details(key)
    return hit[0] if hit else None


def _transcript_and_details(key):
    from .transcribe import load

    if not key:
        return None
    return load(cache_dir() / "transcripts" / f"{key}.json")


def _language_of(key) -> str | None:
    hit = _transcript_and_details(key)
    return (hit[1] or {}).get("language") if hit else None


def _sibling_transcripts(state, part):
    """(openings of other episodes, full transcripts of the nearest earlier ones).

    Only reads: the job's changes so far wait rather than being written by
    the first query and held through reading up to 60 transcripts."""
    with db.session.no_autoflush:
        return _read_siblings(state, part)


def _read_siblings(state, part):
    from . import recaps

    here = _episode_order(part)
    rows = (
        db.session.query(ChapterState, MediaPart)
        .join(MediaPart, ChapterState.media_part_id == MediaPart.id)
        .filter(
            ChapterState.media_identity_id == state.media_identity_id,
            ChapterState.id != state.id,
        )
        .all()
    )

    def distance(row):
        season, episode = _episode_order(row[1])
        return (abs(season - here[0]), abs(episode - here[1]))

    rows.sort(key=distance)
    # A sibling transcribed in another language than this episode (Whisper
    # guessed wrong) can't be quoted from: its subtitles stand in.
    language = _language_of(state.transcript_key) or _language_of(state.opening_key)
    openings, earlier, untranscribed = [], [], []
    for sibling, sibling_part in rows[:RECAP_SIBLINGS]:
        hit = _transcript_and_details(sibling.transcript_key)
        full = hit[0] if hit else None
        if hit and language and (hit[1] or {}).get("language") not in (None, language):
            full = None
        segments = full or _transcript(sibling.opening_key)
        if segments:
            openings.append(recaps.opening_lines(segments))
        if _episode_order(sibling_part) < here and len(earlier) < RECAP_EARLIER:
            if full:
                earlier.append(full)
            else:
                untranscribed.append(sibling_part)
    # An episode that came with good subtitles has only its opening
    # transcribed; its subtitles say the same words (subtitle_text). The
    # latest ones first: a recap is mostly of the episodes just before.
    untranscribed.sort(key=_episode_order, reverse=True)
    for sibling_part in untranscribed[:RECAP_FROM_SUBTITLES]:
        if len(earlier) >= RECAP_EARLIER:
            break
        words = _subtitle_transcript(sibling_part)
        if words:
            earlier.append(words)
    return openings, earlier


def _subtitle_transcript(part):
    from . import subtitle_text

    return subtitle_text.transcript(
        local_path(part.file_path), cache_dir() / "transcripts"
    )


def _intro_start(part, media) -> float | None:
    """Where Intro Skipper's intro starts, or None (best effort)."""
    from .segments import store as segments_store

    db.session.commit()  # never ask Jellyfin holding SQLite's write lock
    try:
        item_id = jellyfin_item_id(part, media)
        segments = (
            segments_store(client("jellyfin")).segments(item_id) if item_id else None
        )
    except IntegrationError:
        return None
    starts = [
        float(s.get("Start") or 0)
        for s in segments or ()
        if s.get("Type") == "Introduction" and not s.get("Suppressed")
    ]
    return min(starts, default=None)


def _recap_settle(part, media, path):
    """settle(end) for recaps.find_recap: the end moved past the clips after
    the recap's last line (recaps.settled_end), or None."""
    from . import credits, recaps

    def settle(end):
        intro = _intro_start(part, media)
        start = max(end - recaps.SETTLE_BEFORE, 0.0)
        try:
            blacks = credits.blacks_near(
                path,
                start,
                recaps.SETTLE_BEFORE + recaps.BLACK_AFTER + 1,
                recaps.BLACK,
            )
        except (MediaToolError, RuntimeError, ValueError):
            blacks = []
        return recaps.settled_end(end, intro, blacks)

    return settle


def _recap_finder(state, part, media=None, path=None):
    """A find_recap callable for analyse(), reading the rest of the series."""
    from . import recaps

    def find(segments, scenes, _model):
        # No model for recap ends: tested on The Last Man on Earth, it pushed
        # every montage recap ~30 s into the new episode (and confirmed it),
        # while the last quoted clip alone never ran long.
        openings, earlier = _sibling_transcripts(state, part)
        return recaps.find_recap(
            segments,
            series_openings=openings,
            earlier=recaps.earlier_grams(earlier),
            earlier_transcripts=earlier,
            scenes=scenes,
            settle=_recap_settle(part, media, path) if path else None,
        )

    return find


def _record_recap(state, part, media, recap: dict | None, *, no_opener=False):
    """Store what was found and mark it in Intro Skipper (best effort). With
    no "previously on" at all, the plugin's guessed recap goes too."""
    state.recap_checked_at = utcnow()
    if recap:
        state.recap_start, state.recap_end = recap["start"], recap["end"]
        state.recap_source = recap["source"]
    elif no_opener:
        state.recap_start = state.recap_end = None
        state.recap_source = "no opener"
    else:
        state.recap_start = state.recap_end = None
        state.recap_source = "none" if state.recap_source != "none" else "rechecked"
    try:
        _mark_segment(
            state, part, media, "Recap", clear_guesses=not recap and no_opener
        )
    except IntegrationError as exc:
        _log("recap_segment_failed", state_id=state.id, error=str(exc))


SEGMENT_FIELDS = {"Recap": "recap", "Preview": "preview"}
RECAP_FOUND = ("closing line", "earlier episodes", "model", "montage", "to the titles")
RECAP_NONE = ("no opener", "none", "rechecked")
PREVIEW_NONE = ("no opener",)  # "none": an opener was there before too


def _mark_segment(state, part, media, kind, *, clear_guesses=False):
    """Make Intro Skipper's recap or preview for this episode match Curatarr's.

    Ours replaces any the plugin guessed (its recaps are usually cold opens).
    With nothing found, a segment Curatarr added earlier is removed, and the
    plugin's guesses too when ``clear_guesses`` (the episode plainly has none).
    """
    from .segments import store as segments_store

    if part.kind != "episode":
        return  # films get no skip markers from Curatarr
    field = SEGMENT_FIELDS[kind]
    start = getattr(state, f"{field}_start")
    end = getattr(state, f"{field}_end")
    ours = getattr(state, f"{field}_segment_id")
    item_id = jellyfin_item_id(part, media)
    if not item_id:
        return
    plugin = segments_store(client("jellyfin"))
    _save_before_slow_work()
    segments = plugin.to_check(item_id)
    found = end is not None
    if found:
        start = skip_lead(start)  # the button shows a moment before it starts
    current = [s for s in segments if s.get("Type") == kind and not s.get("Suppressed")]
    keep = next(
        (
            s
            for s in current
            if found
            and s.get("Id") == ours
            and abs(s.get("Start", 0) - start) < 0.5
            and abs(s.get("End", 0) - end) < 0.5
        ),
        None,
    )
    for segment in current:
        if segment is not keep and (
            found or clear_guesses or segment.get("Id") == ours
        ):
            plugin.hide(item_id, segment["Id"])
            if segment.get("Id") != ours:  # the plugin's guess: listed for review
                state.markers_hidden = [
                    *(state.markers_hidden or []),
                    {
                        "id": segment["Id"],
                        "type": kind,
                        "start": round(segment.get("Start", 0), 1),
                        "end": round(segment.get("End", 0), 1),
                        "source": segment.get("Source"),
                        "reason": f"replaced by Curatarr's {kind.lower()}"
                        if found
                        else 'a guessed recap on an episode with no "previously on"',
                        "at": utcnow().isoformat(),
                    },
                ]
    if keep is not None:
        return
    setattr(state, f"{field}_segment_id", None)
    if found:
        setattr(state, f"{field}_segment_id", plugin.add(item_id, kind, start, end))
        _log(
            f"{field}_marked",
            state_id=state.id,
            start=start,
            end=end,
            source=getattr(state, f"{field}_source"),
        )


def _mark_recap_segment(state, part, media):
    _mark_segment(state, part, media, "Recap")


def _series_without(state, field) -> bool:
    """The series' first checked episodes never announced a recap/preview."""
    rows = (
        db.session.query(getattr(ChapterState, f"{field}_source"))
        .filter(
            ChapterState.media_identity_id == state.media_identity_id,
            getattr(ChapterState, f"{field}_checked_at").isnot(None),
        )
        .all()
    )
    return len(rows) >= RECAP_SKIP_AFTER and all(
        source in {"none", "rechecked", "no opener"} for (source,) in rows
    )


def _series_without_recaps(state) -> bool:
    return _series_without(state, "recap")


def _save_before_slow_work():
    """Save what's been changed before transcribing or asking another server.

    Left unsaved, the next query writes it and SQLite's write lock is held
    until the job ends: through minutes of transcription and language-model
    calls in which the web app and every other job can't save anything.
    """
    db.session.commit()


class _SavingModel:
    """A language model whose every question first saves pending changes."""

    def __init__(self, llm):
        self._llm = llm

    def __getattr__(self, name):
        return getattr(self._llm, name)

    def ask(self, *args, **kwargs):
        _save_before_slow_work()
        return self._llm.ask(*args, **kwargs)


class _Episode:
    """What the skip-marker checks need, each fetched once and only if needed."""

    def __init__(self, state, part, media, info, config, opts, llm):
        self.state, self.part, self.media, self.info = state, part, media, info
        self.config, self.opts = config, opts
        self._llm = _SavingModel(llm) if llm else llm
        self._scenes, self._full = None, False
        self.model_name = config["semantic"]["model"]

    def full(self):
        """The whole transcript when it's saved, else None (never transcribes)."""
        from .transcribe import cache_key

        if self._full is False:
            from .transcribe import wrong_language

            hit = _transcript_and_details(self.state.transcript_key)
            if hit is None:
                key = cache_key(self.info, self.model_name)
                hit = _transcript_and_details(key)
                if hit is not None:
                    self.state.transcript_key = key
            if hit is not None and wrong_language(hit[1], self.info):
                hit = None  # made in the wrong language: the opening is made again
            self._full = hit[0] if hit else None
        return self._full

    def span(self, start, end, *, transcribe_missing=True):
        """Transcript lines in [start, end): from the saved transcript, the saved
        opening, or by transcribing just that part."""
        from .transcribe import OPENING_SECONDS, cache_key, transcribe

        start, end = max(0.0, start), min(self.info.duration, end)
        full = self.full()
        if full is not None:
            return [s for s in full if start <= s.start < end]
        if end <= OPENING_SECONDS:
            from .transcribe import wrong_language

            hit = _transcript_and_details(self.state.opening_key)
            if hit is not None and not wrong_language(hit[1], self.info):
                return [s for s in hit[0] if start <= s.start < end]
            window, opening_only = None, True
        else:
            window, opening_only = (int(start), int(end) + 1), False
        if not transcribe_missing:
            return None
        _save_before_slow_work()
        segments, _details = transcribe(
            self.info,
            self.model_name,
            self.opts["whisper_device"],
            cache_dir() / "transcripts",
            opening=opening_only,
            window=window,
        )
        if opening_only:
            self.state.opening_key = cache_key(self.info, self.model_name, opening=True)
        return [s for s in segments if start <= s.start < end]

    def scenes(self):
        """Saved scene changes only: detecting them for a whole episode takes
        minutes, far more than snapping a recap's end to a cut is worth."""
        if self._scenes is None:
            path = _scene_cache_path(self.info, self.opts["scene_threshold"])
            try:
                self._scenes = [row[0] for row in json.loads(path.read_text())]
            except (OSError, ValueError, IndexError, TypeError):
                self._scenes = []
        return self._scenes

    def model(self):
        from .semantic import LanguageModelError

        if self._llm is None:
            try:
                self._llm = _language_model(self.config, self.opts)
            except LanguageModelError:
                self._llm = False  # the phrase and clip evidence don't need it
            else:
                self._llm = _SavingModel(self._llm)
        return self._llm or None

    def neighbours(self, *, later: bool, count: int):
        """Full transcripts of the nearest earlier (or later) episodes."""
        here = _episode_order(self.part)
        rows = (
            db.session.query(ChapterState, MediaPart)
            .join(MediaPart, ChapterState.media_part_id == MediaPart.id)
            .filter(
                ChapterState.media_identity_id == self.state.media_identity_id,
                ChapterState.id != self.state.id,
                ChapterState.transcript_key.isnot(None),
            )
            .all()
        )
        rows = [r for r in rows if (_episode_order(r[1]) > here) == later]
        rows.sort(key=lambda r: _episode_order(r[1]), reverse=not later)
        found = []
        for sibling, _part in rows:
            segments = _transcript(sibling.transcript_key)
            if segments:
                found.append(segments)
            if len(found) == count:
                break
        return found

    def intro_block(self, near=None):
        """The intro the season's shared footage shows (footage.intro_block),
        fingerprinting the nearest episodes of the season the first time."""
        from . import footage

        prints = self.season_prints()
        if prints is None:
            return None
        return footage.intro_block(*prints, self.info.duration, near)

    def own_intro(self):
        """Curatarr's own intro, from the sound alone (footage.own_intro)."""
        from . import footage

        prints = self.season_prints()
        if prints is None:
            return None
        return footage.own_intro(*prints, self.info.duration)

    def titles_evidence(self, block) -> str | None:
        """Why Curatarr's own intro ``block`` is a title sequence, or None
        when it looks like a music cue under the story (footage.titles_evidence)."""
        from . import credits as pictures
        from . import footage

        prints = self.season_prints()
        if prints is None:
            return None
        here, others = prints
        theirs = {}
        for state in db.session.query(ChapterState).filter(
            ChapterState.media_part_id.in_(self._season_parts)
        ):
            intros = [tuple(t) for t in (state.intro_found or {}).get("theirs") or []]
            intros += [
                (h["start"], h["end"])
                for h in state.markers_hidden or []
                if h.get("type") == "Introduction" and not h.get("added")
            ]
            theirs[state.media_part_id] = intros
        # The query wrote the job's changes so far; reading the pictures and
        # the sound takes minutes, and nothing else could save meanwhile.
        _save_before_slow_work()
        paired = [
            (other, theirs.get(part_id, []))
            for other, part_id in zip(others, self._season_parts, strict=True)
        ]

        def lettered():
            frames = pictures.frames(
                self.info.path, block[0], block[1] - block[0], 1,
                pictures.TEXT_W, pictures.TEXT_H,
            )  # fmt: skip
            return sum(pictures.credit_score(f) >= pictures.CARD_TEXT for f in frames)

        return footage.titles_evidence(
            footage.picture_share(here, others, block),
            footage.sound_in_intros(here, paired, block),
            lettered,
        )

    def run_on(self, end) -> int:
        """Seconds the season's titles carry on past ``end`` (footage.run_on)."""
        from . import footage

        prints = self.season_prints()
        if prints is None:
            return 0
        return footage.run_on(*prints, end)

    def shared_credits(self) -> tuple[float, float] | None:
        """The end credits the season's sound shows (footage.shared_credits),
        in seconds, or None. Fewer episodes than for intros: enough to tell."""
        from . import footage

        cache = cache_dir() / "fingerprints"
        others = []
        for path in self.season_files()[: footage.END_SIBLINGS]:
            try:
                others.append(
                    footage.end_fingerprint(path, probe(path).duration, cache)
                )
            except (MediaToolError, OSError, ValueError) as exc:
                _log("fingerprint_failed", file=path, error=str(exc))
        if len(others) < footage.MIN_SIBLINGS:
            return None
        duration = self.info.duration
        mine = footage.end_fingerprint(self.info.path, duration, cache)
        found = footage.shared_credits(mine, others)
        if found is None:
            return None
        offset = max(duration - footage.END_SECONDS, 0.0)
        return offset + found[0], min(offset + found[1], duration)

    def season_files(self) -> list[str]:
        """The files of the season's other episodes, nearest first."""
        rows = (
            db.session.query(MediaPart.file_path, MediaPart.episode_number)
            .filter(
                MediaPart.media_identity_id == self.part.media_identity_id,
                MediaPart.season_number == self.part.season_number,
                MediaPart.kind == "episode",
                MediaPart.has_file.is_(True),
                MediaPart.id != self.part.id,
            )
            .all()
        )
        db.session.commit()  # reading files takes a while: no lock held
        here = self.part.episode_number or 0
        rows.sort(key=lambda r: abs((r.episode_number or 0) - here))
        paths = [local_path(r.file_path, self.opts["path_mappings"]) for r in rows]
        return [p for p in paths if p and os.path.exists(p)]

    def season_prints(self):
        """(this episode's fingerprint, the nearest episodes'), made the first
        time, or None with too few of them."""
        from . import footage

        if hasattr(self, "_season_prints"):
            return self._season_prints
        self._season_prints = None
        cache = cache_dir() / "fingerprints"
        rows = (
            db.session.query(MediaPart)
            .filter(
                MediaPart.media_identity_id == self.part.media_identity_id,
                MediaPart.season_number == self.part.season_number,
                MediaPart.kind == "episode",
                MediaPart.has_file.is_(True),
                MediaPart.id != self.part.id,
            )
            .all()
        )
        here = self.part.episode_number or 0
        rows.sort(key=lambda p: abs((p.episode_number or 0) - here))
        db.session.commit()  # fingerprinting takes a while: no write lock held
        others, self._season_parts = [], []
        for sibling in rows[: footage.SIBLINGS]:
            path = local_path(sibling.file_path, self.opts["path_mappings"])
            if not path or not os.path.exists(path):
                continue
            try:
                others.append(footage.fingerprint(path, probe(path).duration, cache))
                self._season_parts.append(sibling.id)
            except (MediaToolError, OSError, ValueError) as exc:
                _log("fingerprint_failed", file=path, error=str(exc))
        if len(others) < footage.MIN_SIBLINGS:
            return None
        mine = footage.fingerprint(self.info.path, self.info.duration, cache)
        self._season_prints = (mine, others)
        return self._season_prints

    def others(self, limit=12):
        """Other episodes' saved transcripts (whole or openings), nearest first."""
        here = _episode_order(self.part)
        rows = (
            db.session.query(ChapterState, MediaPart)
            .join(MediaPart, ChapterState.media_part_id == MediaPart.id)
            .filter(
                ChapterState.media_identity_id == self.state.media_identity_id,
                ChapterState.id != self.state.id,
                or_(
                    ChapterState.transcript_key.isnot(None),
                    ChapterState.opening_key.isnot(None),
                ),
            )
            .all()
        )
        rows.sort(
            key=lambda r: (
                abs(_episode_order(r[1])[1] - here[1])
                + 100 * abs(_episode_order(r[1])[0] - here[0])
            )
        )
        found = []
        for sibling, _part in rows[:limit]:
            segments = _transcript(sibling.transcript_key) or _transcript(
                sibling.opening_key
            )
            if segments:
                found.append(segments)
        return found


def _check_recap(ep: _Episode, fields) -> str:
    from . import recaps

    state = ep.state
    no_recap = ep.full() is None and _series_without_recaps(state)
    found = None
    if not no_recap:
        segments = ep.span(0, recaps.OPENER_WITHIN + recaps.SEARCH_SECONDS)
        finder = _recap_finder(state, ep.part, ep.media, ep.info.path)
        if recaps.opener(segments) is None:
            # Nobody says "previously on": a montage of clips may still be
            # one (recaps.find_montage); else there's no recap.
            found = finder(segments, ep.scenes(), ep.model())
            no_recap = found is None
    if no_recap:
        # No "previously on": a recap Intro Skipper guessed is a cold open.
        state.recap_checked_at = utcnow()
        state.recap_start = state.recap_end = None
        state.recap_source = "no opener"
        state.recap_rule = RECAP_RULE
        try:
            _mark_segment(state, ep.part, ep.media, "Recap", clear_guesses=True)
        except IntegrationError:
            pass
        return "recap: none"
    if found is None:
        found = finder(segments, ep.scenes(), ep.model())
    if found is None:
        found = _recap_to_titles(ep)
    state.recap_rule = RECAP_RULE
    previously = state.recap_source
    _record_recap(state, ep.part, ep.media, found.as_dict() if found else None)
    if not found:
        # It opens with a recap but its end couldn't be placed, usually
        # because the earlier episodes aren't transcribed yet: look again
        # once more of them are (recap_recheck.py).
        from .recap_recheck import unclear_source

        state.recap_source = unclear_source(state, ep.part)
    if found and curatarr_wrote(state, ep.info):
        _save_before_slow_work()  # the file is rewritten next
        _add_recap_chapter(state, ep.part, ep.media, ep.info, found, fields)
    if found and found.source == "closing line" and previously is None:
        _recheck_siblings(state)
    return f"recap until {found.end:.0f}s" if found else "recap: unclear"


def _recap_to_titles(ep: _Episode):
    """recaps.recap_to_titles for an episode whose recap end couldn't be
    placed: needs its whole transcript saved and the intro's start."""
    from . import recaps

    full = ep.full()
    if full is None:
        return None
    intro = _intro_start(ep.part, ep.media)
    if intro is None:
        return None
    _openings, earlier = _sibling_transcripts(ep.state, ep.part)
    return recaps.recap_to_titles(full, intro, recaps.earlier_grams(earlier))


def _check_preview(ep: _Episode) -> str:
    from . import markers, recaps
    from .semantic import choose_preview_line, confirm_span

    state = ep.state
    state.preview_checked_at = utcnow()
    state.preview_rule = PREVIEW_RULE
    if ep.full() is None and _series_without(state, "preview"):
        state.preview_source = "no opener"
        return "preview: series has none"
    duration = ep.info.duration
    tail = ep.span(duration - markers.PREVIEW_SEARCH, duration)
    if markers.preview_opener(tail, duration) is None:
        state.preview_start = state.preview_end = None
        state.preview_source = "no opener"
        return "preview: none"
    model = ep.model()
    found = markers.find_preview(
        tail,
        duration,
        later=recaps.earlier_grams(ep.neighbours(later=True, count=1)),
        choose_last_line=(lambda lines: choose_preview_line(model, lines))
        if model
        else None,
        confirm=(lambda lines: confirm_span(model, lines, "preview"))
        if model
        else None,
        scenes=ep.scenes(),
    )
    if found:
        state.preview_start, state.preview_end = found.start, found.end
        state.preview_source = found.source
    else:
        state.preview_start = state.preview_end = None
        state.preview_source = "none"
    try:
        _mark_segment(state, ep.part, ep.media, "Preview")
    except IntegrationError as exc:
        _log("preview_segment_failed", state_id=state.id, error=str(exc))
    return f"preview from {found.start:.0f}s" if found else "preview: unclear"


def _check_markers(ep: _Episode) -> str:
    """Hide Intro Skipper's credits and intros that are plainly wrong."""
    from . import markers, recaps
    from .segments import store as segments_store

    state = ep.state
    item_id = jellyfin_item_id(ep.part, ep.media)
    if not item_id:
        # The second half of a two-episode file (S04E01-E02): Jellyfin lists
        # the file once, so this one has no markers of its own to check. As
        # checked, or it was picked again every cycle.
        state.intro_rule = INTRO_RULE
        return "markers: no Jellyfin item"
    plugin = segments_store(client("jellyfin"))
    try:
        segments = plugin.to_check(item_id)
    except IntegrationError as exc:
        return f"markers: {exc}"
    if state.intro_rule is None:
        # Never really checked, whatever was noted: episodes that came up while
        # Intro Skipper was being uninstalled were ticked off unlooked at.
        state.credits_rule = None
    if (state.credits_rule or 0) < CREDITS_RULE and _talk_hidden(state.markers_hidden):
        try:
            segments = _reset_credits(state, plugin, item_id)
        except IntegrationError as exc:
            return f"markers: {exc}"
    _save_before_slow_work()  # the credits' pictures are read next
    # Jellyfin can go on listing a segment Curatarr hid until the episode is
    # next refreshed; checked again, it was "replaced" a second time.
    gone = {h.get("id") for h in state.markers_hidden or [] if not h.get("added")}
    # Curatarr's own markers aren't checked as if they were Intro Skipper's.
    # It calls them "User"; once it's uninstalled nothing says whose they are.
    gone |= _own_markers(state.markers_hidden)
    live = [
        s
        for s in segments
        if not s.get("Suppressed")
        and s.get("Source") != "User"
        and s.get("Id") not in gone
    ]
    credits = [s for s in live if s.get("Type") == "Credits"]
    intros = [s for s in live if s.get("Type") == "Introduction"]
    intro_lost, credits_lost = _lost_markers(state.markers_hidden, segments)
    if intro_lost:
        state.intro_rule = None  # placed again, whatever the rules
    if credits_lost:
        state.credits_rule = None
    duration = ep.info.duration

    def speech_after(start, end):
        try:
            return ep.span(start, end)
        except (MediaToolError, RuntimeError):
            return None

    checked = [i for i in intros if i.get("Source") in markers.CHECKED_INTRO_SOURCES]
    others = ep.others() if checked or len(credits) > 1 else []
    other_grams = recaps.said_in(others) if others else None
    bad = markers.bad_outros(credits, duration, speech_after, other_grams)
    flagged = {id(segment) for segment, _reason in bad}
    preview = (
        [(state.preview_start, state.preview_end)]
        if state.preview_start is not None and state.preview_end is not None
        else []
    )
    trims = []
    for segment, new_start, reason in markers.talk_in_credits(
        [c for c in credits if id(c) not in flagged], speech_after, other_grams, preview
    ):
        # Lines heard while credits are on screen are a song over them: only
        # the talking outside the lettering counts, and talking after it is a
        # scene the credits stop before.
        sung = _lettered_spans(ep, segment)
        cut = None
        if sung:
            heard = speech_after(segment["Start"], segment["End"]) or []
            cut = markers.scene_after(heard, sung, segment["End"], other_grams)
            shown = segment | {"End": cut} if cut is not None else segment
            again = markers.talk_in_credits(
                [shown], speech_after, other_grams, preview + sung
            )
            if again:
                _shown, new_start, reason = again[0]
            elif cut is None:
                continue
            else:
                new_start, reason = segment["Start"], "a scene after the credits"
        if new_start is None:
            bad.append((segment, reason))
        else:
            trims.append((segment, new_start, reason, cut))
    if checked and other_grams:
        lines = []
        for intro in checked:
            try:
                lines += ep.span(intro["Start"], intro["End"])
            except (MediaToolError, RuntimeError):
                pass
        bad += markers.bad_intros(checked, lines, other_grams)
    hidden = list(state.markers_hidden or [])
    for segment, reason in bad:
        try:
            plugin.hide(item_id, segment["Id"])
        except IntegrationError as exc:
            _log("marker_hide_failed", state_id=state.id, error=str(exc))
            continue
        hidden.append(
            {
                "id": segment["Id"],
                "type": segment.get("Type"),
                "start": round(segment["Start"], 1),
                "end": round(segment["End"], 1),
                "source": segment.get("Source"),
                "reason": reason,
                "at": utcnow().isoformat(),
            }
        )
        _log(
            "marker_hidden",
            state_id=state.id,
            kind=segment.get("Type"),
            start=segment["Start"],
            end=segment["End"],
            reason=reason,
        )
    for segment, new_start, reason, cut in trims:
        end = cut if cut is not None else segment["End"]
        if new_start != segment["Start"]:
            reason += "; credits now start there"
        if cut is not None:
            reason += f"; they end at {markers._clock(cut)}, before a scene after them"
        try:
            ours = plugin.add(item_id, "Credits", new_start, end)
        except IntegrationError as exc:
            _log("marker_trim_failed", state_id=state.id, error=str(exc))
            continue
        try:
            plugin.hide(item_id, segment["Id"])
        except IntegrationError as exc:
            plugin.hide(item_id, ours)  # don't leave two credits markers
            _log("marker_hide_failed", state_id=state.id, error=str(exc))
            continue
        hidden.append(
            {
                "id": segment["Id"],
                "type": segment.get("Type"),
                "start": round(segment["Start"], 1),
                "end": round(segment["End"], 1),
                "source": segment.get("Source"),
                "reason": reason,
                "replaced_by": ours,
                "new_start": round(new_start, 1),
                "at": utcnow().isoformat(),
            }
            | ({"new_end": round(cut, 1)} if cut is not None else {})
        )
        _log("marker_trimmed", state_id=state.id, segment=segment["Id"])
    # Saved with what was done to them, before the pictures and the sound are
    # read: unsaved, every other job waited on the database, and a check that
    # stopped halfway forgot the markers it had added.
    state.markers_hidden = list(hidden) or None
    _save_before_slow_work()
    trimmed = {id(trim[0]) for trim in trims}
    left = [c for c in credits if id(c) not in flagged and id(c) not in trimmed]
    # Reading the credits' pictures takes half a minute an episode: skipped
    # when only the intro rules changed. A new copy of the file, or a check
    # asked for from the episode's page, clears credits_rule.
    moved = (
        _place_credits(ep, plugin, item_id, left, hidden)
        if state.credits_rule != CREDITS_RULE
        else None
    )
    if not getattr(ep, "redo_failed", False):
        state.credits_rule = CREDITS_RULE
    state.markers_hidden = list(hidden) or None
    _save_before_slow_work()  # the season's sound is read next
    bad_ids = {id(segment) for segment, _reason in bad}
    widened = _place_intro(
        ep, plugin, item_id, [i for i in intros if id(i) not in bad_ids], hidden
    )
    if not getattr(ep, "redo_failed", False):
        state.intro_rule = INTRO_RULE
    state.markers_hidden = hidden or None
    _save_before_slow_work()  # Jellyfin is asked next
    try:
        recap = _settle_recap_guesses(ep)
    except IntegrationError as exc:
        recap = None
        _log("recap_segment_failed", state_id=state.id, error=str(exc))
    changed = [f"{len(bad)} hidden"] if bad else []
    changed += [recap] if recap else []
    changed += [f"{len(trims)} trimmed"] if trims else []
    changed += [moved] if moved else []
    changed += [widened] if widened else []
    return f"markers: {', '.join(changed)}" if changed else "markers: ok"


# How credits starts are placed; raising it checks episodes again.
# 3: name cards on black count as credit lettering (credits.py), and recaps
#    Intro Skipper guessed again after Curatarr hid them are hidden again
# 4: credits in parts (a logo on black between them) start at the first part
# 5: lines heard while credits are on screen aren't talking, and credits end
#    before a scene after them; credits hidden or trimmed for talking are
#    put back and checked again
# 6: credits split by bright logos count from the first part, faint lettering
#    counts, a start under the last scene moves later, and credits only the
#    season's sound shows are added
CREDITS_RULE = 6
CREDITS_FROM = 0.6  # end credits start in the last 40% of the runtime
CREDITS_MOVE = 1.0  # a start this close to Intro Skipper's is left alone
CREDITS_MAX_MOVE = 180.0  # never moved earlier than this
TALK_REASONS = (
    "dialogue runs to the end",
    "dialogue continues to",
    "a scene after the credits",
)


def _lettered_spans(ep, segment) -> list[tuple[float, float]]:
    """The stretches of a credits marker with credit lettering on screen.
    The talking check hid or cut short hundreds of sung end credits (anime,
    Adventure Time): their lyrics only count as a theme when other episodes'
    transcripts have them, and those usually stop before the credits."""
    from . import credits as credit_pictures

    try:
        return credit_pictures.lettered_spans(
            ep.info.path, segment["Start"], segment["End"]
        )
    except (ImportError, MediaToolError) as exc:
        _log("credits_unread", state_id=ep.state.id, error=str(exc))
        return []


def _scene_after(ep, start, end, begin=None, other_grams=None) -> float | None:
    """Where a scene after (or between) the credits starts, so Skip Credits
    stops before it: talking heard from ``begin`` once the credit lettering
    has gone (markers.scene_after). Lines are heard from ``start``."""
    from . import markers

    try:
        lines = ep.span(start, end)
    except (MediaToolError, RuntimeError):
        return None
    begin = start if begin is None else begin
    lines = [s for s in lines or [] if s.start >= begin]
    if not lines:
        return None
    sung = _lettered_spans(ep, {"Start": begin, "End": end})
    cut = markers.scene_after(lines, sung, end, other_grams)
    if cut is not None and other_grams is None:
        # The end credits' song, heard in other episodes too, isn't a scene.
        from . import recaps

        others = ep.others()
        if others:
            cut = markers.scene_after(lines, sung, end, recaps.said_in(others))
    return cut


def _talk_hidden(hidden) -> bool:
    return any(
        h.get("type") == "Credits" and str(h.get("reason", "")).startswith(TALK_REASONS)
        for h in hidden or []
    )


def _reset_credits(state, plugin, item_id):
    """Put the episode's credits back as Intro Skipper had them, every change
    undone, so they're checked again from the start; returns the segments
    then. An original Intro Skipper no longer has is left out."""
    for h in reversed([h for h in state.markers_hidden or [] if _is_credits(h)]):
        if h.get("added"):
            plugin.hide(item_id, h["id"])
            continue
        if h.get("replaced_by"):
            plugin.hide(item_id, h["replaced_by"])
        try:
            plugin.restore(item_id, h["id"])
        except IntegrationError as exc:
            if exc.status_code is None:
                raise
    state.markers_hidden = [
        h for h in state.markers_hidden or [] if not _is_credits(h)
    ] or None
    return plugin.segments(item_id) or []


def _is_credits(h) -> bool:
    return h.get("type", "Credits") == "Credits"


def _settle_recap_guesses(ep) -> str | None:
    """Make Intro Skipper's recap match Curatarr's again. The plugin's own
    analysis, run again (after a file changes, or a plugin update), brings
    back recaps it guessed under new ids, though Curatarr hid them: usually a
    cold open, skipped as if it were a "previously on"."""
    from . import recaps

    state = ep.state
    if state.recap_end is not None:
        clear = False  # Curatarr's own recap replaces any guess
    elif state.recap_source == "no opener":
        clear = True
    elif state.recap_source in ("none", "rechecked"):
        # Recorded by a chapter job, which doesn't say why: no "previously
        # on" in the saved transcript means the episode has no recap.
        lines = ep.span(0, recaps.OPENER_WITHIN + 1, transcribe_missing=False)
        if lines is None or recaps.opener(lines) is not None:
            return None
        state.recap_source = "no opener"
        clear = True
    else:
        return None  # not checked yet, or a recap whose end wasn't found
    before = len(state.markers_hidden or [])
    _mark_segment(state, ep.part, ep.media, "Recap", clear_guesses=clear)
    hidden = len(state.markers_hidden or []) - before
    return f"{hidden} guessed recap hidden" if hidden else None


def _heard_credits(ep, found, duration):
    """(where the credits start, where they end or None for the file's end)
    with no marker to go by: ``found`` (the picture's), or the season's shared
    sound where the picture found nothing or only their last part (large
    titles over the show's pictures)."""
    from . import credits as credit_pictures

    if found is not None and found.on_black:
        return found, None
    try:
        heard = ep.shared_credits()
        if heard is None or (found and not heard[0] < found.start <= heard[1]):
            return found, None
        start, kind = credit_pictures.snapped(ep.info.path, heard[0])
    except (ImportError, MediaToolError, RuntimeError, OSError, ValueError) as exc:
        _log("credits_unheard", state_id=ep.state.id, error=str(exc))
        return found, None
    how = "the sound the season's credits share" + (f", from a {kind}" if kind else "")
    # Sound that stops well before the end: what follows may be a scene.
    stops = duration - heard[1] > credit_pictures.END_SLACK and found is None
    return credit_pictures.Found(start, how), heard[1] if stops else None


def _place_credits(ep, plugin, item_id, credits, hidden) -> str | None:
    """Start the end credits where the picture says (credits.py): replace
    Intro Skipper's credits marker with one starting there, or add one where
    it found none. Each change is listed with the hidden markers, so it can
    be undone from the episode's page."""
    from . import credits as credit_pictures
    from .markers import _clock

    credits = list(credits)
    placed = [h for h in hidden if _placed_credits(h)]
    if placed:
        if ep.state.credits_rule == CREDITS_RULE:
            return None  # placed by these rules already
        # Placed by older rules: put back what was there, then place again.
        try:
            for h in placed:
                if h.get("added"):
                    plugin.hide(item_id, h["id"])
                elif _restored(plugin, item_id, h):
                    credits.append(
                        {"Id": h["id"], "Start": h["start"], "End": h["end"]}
                        | {"Source": h.get("source")}
                    )
                hidden.remove(h)
        except IntegrationError as exc:
            _log("credits_redo_failed", state_id=ep.state.id, error=str(exc))
            ep.redo_failed = True  # not counted as checked: tried again
            return None
        _keep(plugin)
    elif any(h.get("type") == "Credits" and h.get("replaced_by") for h in hidden):
        # Trimmed by the talking check: Curatarr's own credits marker is
        # there, and the plugin's list leaves it out, so this would add another.
        return None
    duration = ep.info.duration
    end_credits = [c for c in credits if c["Start"] >= duration * CREDITS_FROM]
    if len(end_credits) > 1:
        return None  # two candidates: the checks above left it to Intro Skipper
    current = end_credits[0] if end_credits else None
    try:
        found = credit_pictures.credits_start(
            ep.info.path, duration, current["Start"] if current else None
        )
    except (ImportError, MediaToolError) as exc:
        _log("credits_unread", state_id=ep.state.id, error=str(exc))
        return None
    heard_end = None
    if current is None:
        found, heard_end = _heard_credits(ep, found, duration)
    start, how = None, ""
    if (
        found is not None
        and found.start >= duration * CREDITS_FROM
        and (
            current is None
            or (
                abs(found.start - current["Start"]) >= CREDITS_MOVE
                and current["Start"] - found.start <= CREDITS_MAX_MOVE
            )
        )
    ):
        start, how = found.start, found.how
    if current is None and start is None:
        return None
    begin = start if start is not None else current["Start"]
    end = current["End"] if current else heard_end or duration
    # Heard over the whole of Intro Skipper's marker, as the talking check did.
    cut = _scene_after(ep, current["Start"] if current else begin, end, begin)
    if start is None and cut is None:
        return None
    end = cut if cut is not None else end
    if end - begin < MIN_ADDED_CREDITS:
        return None
    try:
        ours = plugin.add(item_id, "Credits", begin, end)
    except IntegrationError as exc:
        _log("credits_add_failed", state_id=ep.state.id, error=str(exc))
        return None
    scene = (
        f"; they end at {_clock(cut)}, where a scene after them starts" if cut else ""
    )
    record = {
        "type": "Credits",
        "placed": True,
        "new_start": round(begin, 1),
        "at": utcnow().isoformat(),
    } | ({"new_end": round(cut, 1)} if cut is not None else {})
    if current is None:
        hidden.append(
            record
            | {
                "id": ours,
                "added": True,
                "start": round(begin, 1),
                "end": round(end, 1),
                "source": "Curatarr",
                "reason": f"Added credits from {_clock(begin)} ({how}){scene}",
            }
        )
        _log("credits_added", state_id=ep.state.id, start=begin, how=how, end=end)
        return "credits added"
    try:
        plugin.hide(item_id, current["Id"])
    except IntegrationError as exc:
        plugin.hide(item_id, ours)  # don't leave two credits markers
        _log("marker_hide_failed", state_id=ep.state.id, error=str(exc))
        return None
    moved = (
        f"Credits start at {_clock(begin)}, not {_clock(current['Start'])} ({how})"
        if start is not None
        else f"Credits end at {_clock(cut)}, where a scene after them starts"
    )
    hidden.append(
        record
        | {
            "id": current["Id"],
            "replaced_by": ours,
            "start": round(current["Start"], 1),
            "end": round(current["End"], 1),
            "source": current.get("Source"),
            "reason": moved + (scene if start is not None else ""),
        }
    )
    _log(
        "credits_moved",
        state_id=ep.state.id,
        start=current["Start"],
        new_start=begin,
        end=end,
        how=how,
    )
    return "credits moved" if start is not None else "credits cut short"


MIN_ADDED_CREDITS = 8.0


INTRO_RULE = 11  # how intros are widened (footage.py); raising it checks again
# 4: the marker starts skip_lead_seconds early, so the button shows in time
# 5: sound alike, not only identical, counts as shared; and Curatarr's own
#    intro (footage.own_intro) is recorded beside Intro Skipper's
# 6: Curatarr's own intro is added where Intro Skipper found none, and sets
#    the end of one it found in the same place
# 7: …only when it looks like a title sequence, not music under the story
#    (a migration moves episodes it can't change straight to 7)
# 8: an intro runs on while the season's titles show the same pictures after
#    the shared sound stops (footage.run_on); episodes with no intro skip it
# 9: …but not over a set seen all through the episodes (footage.RUN_ON_PLACES)
# 10: …a set found 16+ times an episode counts (it was 30+)
# 11: no change to the rules: an intro whose redo gave up (Intro Skipper
#     had replaced the original) is placed again (_restored)
INTRO_DIFFERS = 5.0  # seconds an edge may differ and still agree


def skip_lead(start: float) -> float:
    """Where a skip marker Curatarr writes starts: a few seconds before the
    part it skips (Settings → Care), so the Skip button is up in time to
    pick up the remote. Credits don't get it: the button would skip the end
    of the story."""
    try:
        lead = options()["skip_lead_seconds"]
    except (ChapterConfigError, RuntimeError):  # unreadable, or outside the app
        lead = 0
    return max(0.0, start - lead)


# 2: an edge moves only when it moves a second or more (footage.MIN_MOVE)
# 3: the shared stretch overlapping Intro Skipper's intro, not the longest


def _keep(plugin):
    """Commit the segment store's changes now, as Jellyfin already has them:
    what follows (reading the credits' pictures, the intro's sound) takes a
    minute or more, and every other job waited on the database meanwhile."""
    from .segments import SegmentStore

    if isinstance(plugin, SegmentStore):
        db.session.commit()


def _restored(plugin, item_id, h) -> bool:
    """Swap Curatarr's marker back for Intro Skipper's original before the
    intro is placed again. False when Intro Skipper no longer has the
    original: its own analysis replaced it, and the replacement (among the
    item's current intros) stands in. That gave up before, leaving the
    episode with Intro Skipper's own, uncorrected intro (86 episodes, FROM
    S4E5 among them). Raises only when Jellyfin can't be reached."""
    plugin.hide(item_id, h["replaced_by"])
    try:
        plugin.restore(item_id, h["id"])
    except IntegrationError as exc:
        if exc.status_code is None:
            raise  # Jellyfin unreachable: tried again next time
        return False  # it answered: the original is gone (or won't come back)
    return True


def _place_intro(ep, plugin, item_id, intros, hidden) -> str | None:
    """Place the intro marker from the sound the season shares (footage.py).

    - Intro Skipper found none: Curatarr's own intro (footage.own_intro) is
      added.
    - It found one where Curatarr's own is too: its marker is replaced by one
      starting at the earlier of the two starts (by at most footage.WIDEN
      seconds) and ending at Curatarr's end (by at most footage.OWN_WIDEN
      seconds later).
    - Otherwise its intro is widened to the footage the season shares, each
      edge moved out by at most footage.WIDEN seconds.

    Two intros are left to Intro Skipper. Each change is listed with the
    hidden markers, so it can be undone."""
    from . import footage
    from .markers import _clock

    intros = list(intros)
    placed = [h for h in hidden if h.get("type") == "Introduction" and h.get("placed")]
    had_own = any(h.get("added") for h in placed)
    if placed:
        if ep.state.intro_rule == INTRO_RULE:
            return None  # placed by these rules already
        try:
            for h in placed:
                if h.get("added"):
                    plugin.hide(item_id, h["id"])
                elif _restored(plugin, item_id, h):
                    intros.append(
                        {"Id": h["id"], "Start": h["start"], "End": h["end"]}
                        | {"Source": h.get("source")}
                    )
                hidden.remove(h)
        except IntegrationError as exc:
            _log("intro_redo_failed", state_id=ep.state.id, error=str(exc))
            ep.redo_failed = True  # not counted as checked: tried again
            return None
        _keep(plugin)
    own = _record_own_intro(ep, intros)
    if not intros:
        added = _add_intro(ep, plugin, item_id, own, hidden) if own else None
        return added or ("intro removed" if had_own else None)
    if len(intros) != 1:
        return None  # two: left to Intro Skipper
    current = intros[0]
    theirs = (current["Start"], current["End"])
    by_sound = own is not None and footage.overlap(own, theirs) > 0
    try:
        found = own if by_sound else ep.intro_block(theirs)
        edges = _snapped(ep, found) if found is not None else None
    except (ImportError, MediaToolError, RuntimeError, OSError) as exc:
        _log("intro_unread", state_id=ep.state.id, error=str(exc))
        return None
    later = footage.OWN_WIDEN if by_sound else footage.WIDEN
    wider = footage.widened(theirs, edges, later=later) if edges else None
    # Then on while the season's titles show the same pictures (rule 8),
    # whether or not the edges moved.
    target = wider or theirs
    end = _ran_on(ep, target[1])
    ran_on = end > target[1]
    if ran_on:
        wider = (target[0], end)
    if wider is None:
        return None
    try:
        ours = plugin.add(item_id, "Introduction", skip_lead(wider[0]), wider[1])
    except IntegrationError as exc:
        _log("intro_add_failed", state_id=ep.state.id, error=str(exc))
        return None
    try:
        plugin.hide(item_id, current["Id"])
    except IntegrationError as exc:
        plugin.hide(item_id, ours)  # don't leave two intro markers
        _log("marker_hide_failed", state_id=ep.state.id, error=str(exc))
        return None
    hidden.append(
        {
            "id": current["Id"],
            "type": "Introduction",
            "placed": True,
            "replaced_by": ours,
            "start": round(current["Start"], 1),
            "end": round(current["End"], 1),
            "new_start": round(wider[0], 1),
            "new_end": round(wider[1], 1),
            "source": current.get("Source"),
            "reason": f"Intro widened to {_clock(wider[0])}–{_clock(wider[1])}, "
            + (
                "where the season's titles stop showing the same pictures"
                if ran_on
                else "where the sound the season shares starts and ends"
                if by_sound
                else "where the footage the season shares starts and ends"
            ),
            "at": utcnow().isoformat(),
        }
    )
    _log("intro_widened", state_id=ep.state.id, start=wider[0], end=wider[1])
    return "intro widened"


def _snapped(ep, found) -> tuple[float, float]:
    """``found``'s (start, end), each moved to a cut or fade within
    footage.SNAP seconds."""
    from . import credits as pictures
    from . import footage

    edges = []
    for t in found:
        start = max(t - footage.SNAP, 0.0)
        pics = pictures.frames(
            ep.info.path,
            start,
            2 * footage.SNAP,
            pictures.BREAK_RATE,
            pictures.BREAK_W,
            pictures.BREAK_H,
        )
        edges.append(footage.snap(t, pictures.find_breaks(pics, start)))
    return edges[0], edges[1]


def _ran_on(ep, end: float) -> float:
    """``end``, or later where the season's titles carry on with the same
    pictures after the sound it shares stops (footage.run_on), moved to the
    cut there. An episode's own title card or couch gag after them stays."""
    from . import footage

    try:
        extra = ep.run_on(end)
        if extra < footage.MIN_MOVE:
            return end
        return _snapped(ep, (round(end) + extra,) * 2)[1]
    except (ImportError, MediaToolError, RuntimeError, OSError) as exc:
        _log("intro_unread", state_id=ep.state.id, error=str(exc))
        return end


def _add_intro(ep, plugin, item_id, own, hidden) -> str | None:
    """Add Curatarr's own intro where Intro Skipper found none, if it looks
    like a title sequence (footage.titles_evidence): music the score repeats
    under a different scene each week is shared too, and isn't one."""
    from .markers import _clock

    try:
        why = ep.titles_evidence(own)
    except (ImportError, MediaToolError, RuntimeError, OSError) as exc:
        _log("intro_unread", state_id=ep.state.id, error=str(exc))
        return None
    if why is None:
        # Kept beside Intro Skipper's for Care → Skip markers → Intro
        # comparison, which says why it wasn't added.
        ep.state.intro_found = {**(ep.state.intro_found or {}), "not_titles": True}
        _log("intro_not_titles", state_id=ep.state.id, start=own[0], end=own[1])
        return None
    try:
        start, end = _snapped(ep, own)
    except (ImportError, MediaToolError, RuntimeError, OSError) as exc:
        _log("intro_unread", state_id=ep.state.id, error=str(exc))
        return None
    end = _ran_on(ep, end)
    try:
        ours = plugin.add(item_id, "Introduction", skip_lead(start), end)
    except IntegrationError as exc:
        _log("intro_add_failed", state_id=ep.state.id, error=str(exc))
        return None
    hidden.append(
        {
            "id": ours,
            "type": "Introduction",
            "placed": True,
            "added": True,
            "start": round(start, 1),
            "end": round(end, 1),
            "source": "Curatarr",
            "reason": f"Added an intro {_clock(start)}–{_clock(end)}, where the "
            "sound the season shares starts and ends (Intro Skipper found none)",
            "at": utcnow().isoformat(),
        }
    )
    _log("intro_added", state_id=ep.state.id, start=start, end=end)
    return "intro added"


def _record_own_intro(ep, intros) -> tuple | None:
    """Note Curatarr's own intro (footage.own_intro) beside Intro Skipper's,
    for Care → Skip markers → Intro comparison, and return it (or None)."""
    from . import footage

    theirs = [[round(i["Start"], 1), round(i["End"], 1)] for i in intros]
    try:
        if ep.season_prints() is None:
            found = {"unknown": f"fewer than {footage.MIN_SIBLINGS} other episodes"}
        else:
            ours = ep.own_intro()
            found = {"ours": list(ours) if ours else None}
    except (ImportError, MediaToolError, RuntimeError, OSError, ValueError) as exc:
        found = {"unknown": str(exc)[:200]}
    found["theirs"] = theirs
    found["verdict"] = intro_verdict(found)
    ep.state.intro_found = found
    ours = found.get("ours")
    return tuple(ours) if ours else None


def intro_verdict(found: dict) -> str | None:
    """How Curatarr's own intro compares with Intro Skipper's: "agree",
    "missed" (Intro Skipper has none), "extra" (Curatarr finds none),
    "edges" (both, an edge INTRO_DIFFERS or more apart), "elsewhere", or
    None (neither has one, or Curatarr couldn't tell)."""
    if "unknown" in found:
        return None
    ours, theirs = found.get("ours"), found.get("theirs") or []
    if not ours:
        return "extra" if theirs else None
    if not theirs:
        return "missed"
    best = max(theirs, key=lambda t: min(t[1], ours[1]) - max(t[0], ours[0]))
    if min(best[1], ours[1]) <= max(best[0], ours[0]):
        return "elsewhere"
    if (
        abs(best[0] - ours[0]) < INTRO_DIFFERS
        and abs(best[1] - ours[1]) < INTRO_DIFFERS
    ):
        return "agree"
    return "edges"


def _own_markers(hidden) -> set:
    """The ids of the markers Curatarr itself placed."""
    return {
        h.get("id") if h.get("added") else h.get("replaced_by")
        for h in hidden or []
        if h.get("added") or h.get("replaced_by")
    }


def _lost_markers(hidden, segments) -> tuple[bool, bool]:
    """(intro lost, credits lost): a marker Curatarr placed that Jellyfin no
    longer shows. A redo that gave up (Intro Skipper had replaced the
    original it tried to put back) hid Curatarr's marker and left the
    episode without it; seen this way, it's placed again."""
    shown = {s.get("Id") for s in segments or [] if not s.get("Suppressed")}

    def lost(h):
        return bool(_own_markers([h]) - shown)

    hidden = hidden or []
    intro = any(
        lost(h) for h in hidden if h.get("type") == "Introduction" and h.get("placed")
    )
    return intro, any(lost(h) for h in hidden if _placed_credits(h))


def _placed_credits(h) -> bool:
    """A credits change _place_credits made (0.2.0rc98's carry no flag)."""
    return h.get("type", "Credits") == "Credits" and bool(
        h.get("placed")
        or h.get("added")
        or str(h.get("reason", "")).startswith("Credits start at ")
    )


_summaries_cache: dict = {}
SUMMARIES_TTL = 1800


def _season_summaries(media, season) -> dict | None:
    """{episode number: "title. overview"} for one season, from Sonarr."""
    if not media.sonarr_id:
        return None
    cached = _summaries_cache.get(media.sonarr_id)
    if cached is None or time.monotonic() - cached[0] > SUMMARIES_TTL:
        episodes = client("sonarr").episodes(media.sonarr_id) or []
        cached = (time.monotonic(), episodes)
        _summaries_cache[media.sonarr_id] = cached
    return {
        e["episodeNumber"]: f"{e.get('title') or ''}. {e.get('overview') or ''}"
        for e in cached[1]
        if e.get("seasonNumber") == season
    }


def _check_identity(ep) -> str:
    """Flag an episode whose transcript fits another episode's summary much
    better than its own, or whose default audio isn't English."""
    from . import identity
    from .transcribe import load

    state, part = ep.state, ep.part
    full = ep.full()
    if full is None:
        return "identity: no full transcript"
    state.identity_checked_at = utcnow()
    issue = None
    hit = load(cache_dir() / "transcripts" / f"{state.transcript_key}.json")
    language = (hit[1] if hit else {}).get("language")
    foreign = identity.foreign_audio(language, ep.info.streams)
    if foreign:
        spoken, english = foreign
        issue = {
            "kind": "audio",
            "language": spoken,
            "english_track": english,
            "sample": " ".join(s.text.strip() for s in full[10:14])[:200],
        }
    else:
        try:
            summaries = _season_summaries(ep.media, part.season_number)
        except IntegrationError as exc:
            state.identity_checked_at = None  # try again next time
            return f"identity: Sonarr unavailable ({exc})"
        if summaries:
            # Recaps and previews are clips of other episodes; leave them out.
            spans = [
                (start, end)
                for start, end in (
                    (state.recap_start, state.recap_end),
                    (state.preview_start, state.preview_end),
                )
                if end is not None
            ]
            text = " ".join(
                s.text for s in full if not any(a <= s.start < b for a, b in spans)
            )
            match = identity.better_match(part.episode_number, text, summaries)
            if match is None and identity.fits_own(
                part.episode_number, text, summaries
            ):
                issue = {"kind": "confirmed"}
            if match:
                other, margin, certain = match
                middle = len(full) // 2
                issue = {
                    "kind": "episode",
                    "file": part.file_path,
                    "season": part.season_number,
                    "filed_as": part.episode_number,
                    "fits": other,
                    "margin": margin,
                    "certain": certain,
                    "own_summary": summaries.get(part.episode_number, "")[:400],
                    "other_summary": summaries.get(other, "")[:400],
                    "sample": " ".join(
                        s.text.strip() for s in full[middle : middle + 6]
                    )[:300],
                }
    state.identity_issue = issue
    if issue and issue["kind"] != "confirmed":
        _log(
            "identity_flagged",
            state_id=state.id,
            kind=issue["kind"],
            detail=issue.get("language") or issue.get("fits"),
        )
    if issue and issue["kind"] == "confirmed":
        return "identity: confirmed"
    return f"identity: {issue['kind']} flagged" if issue else "identity: ok"


def identity_check_enabled() -> bool:
    """Whether episodes are checked against their summaries (off by default)."""
    try:
        return bool(options()["episode_identity_check"])
    except ChapterConfigError:
        return False


def _needs_marker_check():
    """Episodes a skip-marker check still has work for."""
    if not identity_check_enabled():
        return ChapterState.markers_checked_at.is_(None)
    return or_(
        ChapterState.markers_checked_at.is_(None),
        and_(
            ChapterState.identity_checked_at.is_(None),
            ChapterState.transcript_key.isnot(None),
        ),
    )


def identity_issues(library_id=None):
    if not identity_check_enabled():
        return []
    # Through the file's own part: a long-lived state's media_identity_id can
    # point at an identity discovery has since replaced.
    query = (
        db.session.query(ChapterState)
        .join(MediaPart, ChapterState.media_part_id == MediaPart.id)
        .join(MediaIdentity, MediaPart.media_identity_id == MediaIdentity.id)
        .filter(ChapterState.identity_issue.isnot(None))
        .order_by(ChapterState.identity_checked_at.desc())
    )
    if library_id:
        query = query.filter(MediaIdentity.library_id == library_id)
    return [
        s
        for s in query
        # A cleared flag can be stored as JSON null, which passes "IS NOT NULL".
        if s.identity_issue
        and not s.identity_issue.get("dismissed")
        and (s.identity_issue or {}).get("kind") != "confirmed"
        # A flag on a file that's since been renamed or replaced is stale. Names,
        # not paths: discovery and Sonarr write the same file's path differently.
        and _same_file((s.identity_issue or {}).get("file"), s.part.file_path)
    ]


def _same_file(flagged, current) -> bool:
    if not flagged or not current:
        return True
    return os.path.basename(str(flagged).replace("\\", "/")) == os.path.basename(
        str(current).replace("\\", "/")
    )


def identity_flags_api() -> list[dict]:
    """Wrong-episode flags for other tools (e.g. one that offers the fix in Sonarr).

    Says whether Curatarr has checked the episode the file fits: if that one's
    own file is confirmed, the flagged file is a duplicate; if it's flagged as
    fitting this one, the two were swapped.
    """
    flags = []
    for state in identity_issues():
        issue = state.identity_issue
        if issue.get("kind") != "episode":
            continue
        part = state.part
        media = part.media
        target = (
            db.session.query(ChapterState)
            .join(MediaPart, ChapterState.media_part_id == MediaPart.id)
            .filter(
                MediaPart.media_identity_id == media.id,
                MediaPart.season_number == issue["season"],
                MediaPart.episode_number == issue["fits"],
                MediaPart.has_file.is_(True),
            )
            .first()
        )
        target_issue = (target.identity_issue or {}) if target else {}
        flags.append(
            {
                "series_title": media.title,
                "sonarr_series_id": media.sonarr_id,
                "season": issue["season"],
                "filed_as": issue["filed_as"],
                "fits": issue["fits"],
                "margin": issue["margin"],
                # Flags from before this was recorded count as uncertain.
                "certain": bool(issue.get("certain")),
                "file": part.file_path,
                "sample": issue.get("sample"),
                "own_summary": issue.get("own_summary"),
                "other_summary": issue.get("other_summary"),
                # Only a positive match counts: "not flagged" isn't proof (Wonder
                # Woman S1 is shifted by one, and each file only nearly fits).
                "target_confirmed": target_issue.get("kind") == "confirmed",
                "swapped": target_issue.get("kind") == "episode"
                and target_issue.get("fits") == issue["filed_as"]
                and not target_issue.get("dismissed"),
            }
        )
    return flags


def dismiss_identity(state):
    state.identity_issue = {**(state.identity_issue or {}), "dismissed": True}
    audit(
        "identity_dismissed",
        state.media_identity_id,
        f"Dismissed a possible wrong-episode flag on {_part_label(state.part)}.",
        f"identity-dismiss:{state.id}:{utcnow().isoformat()}",
    )
    db.session.commit()


# Every kind Intro Skipper and Jellyfin give: a film has no intro, recap,
# preview or "outro" to skip.
MOVIE_HIDDEN_TYPES = (
    "Introduction",
    "Intro",
    "Recap",
    "Preview",
    "Credits",
    "Outro",
    "Commercial",
)


def _hide_movie_markers(item_id) -> list[dict] | None:
    """Hide a movie's skip segments (intro, recap, preview, credits); what was
    hidden, or None when the Intro Skipper plugin isn't installed. Ones a
    person added by hand stay."""
    from .segments import store as segments_store

    plugin = segments_store(client("jellyfin"))
    segments = plugin.segments(item_id)
    if segments is None:
        return None
    hidden = []
    for segment in segments:
        if (
            segment.get("Type") not in MOVIE_HIDDEN_TYPES
            or segment.get("Suppressed")
            or segment.get("Source") == "User"
        ):
            continue
        plugin.hide(item_id, segment["Id"])
        hidden.append(
            {
                "id": segment["Id"],
                "type": segment["Type"],
                "start": round(segment.get("Start", 0), 1),
                "end": round(segment.get("End", 0), 1),
                "source": segment.get("Source"),
                "reason": "movies have no skip markers",
                "at": utcnow().isoformat(),
            }
        )
    return hidden


def _check_movie(state, part, media) -> str:
    """Movies have no skip markers: Intro Skipper's movie "recaps" and "intros"
    come from black frames and chapter names like "Chapter 1", and a Skip
    Credits button on a film skips nothing worth skipping."""
    item_id = jellyfin_item_id(part, media)
    if not item_id:
        return "movie: no Jellyfin item"
    found = _hide_movie_markers(item_id)
    if found is None:
        return "movie: Intro Skipper not installed"
    if found:
        state.markers_hidden = [*(state.markers_hidden or []), *found]
    return f"movie: {len(found)} hidden" if found else "movie: ok"


def run_recap(state, part, media, info, config, opts, fields, *, llm=None):
    """Check an episode's skip markers: its recap, its "next time on" preview,
    and Intro Skipper's own intro and credits markers.

    Transcribes only what's needed when there's no saved transcript (the
    opening, the end, or a minute or two after a suspect credits marker).
    """
    results = []
    if part.kind != "episode":
        state.recap_checked_at = state.preview_checked_at = utcnow()
        state.preview_rule = PREVIEW_RULE
        state.recap_source = state.preview_source = "no opener"
        state.markers_checked_at = utcnow()
        if opts["movie_credits_only"]:
            try:
                results.append(_check_movie(state, part, media))
            except IntegrationError as exc:
                results.append(f"failed: {exc}")
        else:
            results.append("movie: left alone")
    elif not _smart(state):
        state.recap_checked_at = state.preview_checked_at = utcnow()
        state.preview_rule = PREVIEW_RULE
        state.markers_checked_at = utcnow()
        state.recap_source = state.preview_source = "no opener"
        results.append("not applicable")
    else:
        ep = _Episode(state, part, media, info, config, opts, llm)
        for check in (
            (lambda: _check_recap(ep, fields))
            if state.recap_checked_at is None
            else None,
            (lambda: _check_preview(ep)) if state.preview_checked_at is None else None,
            (lambda: _check_markers(ep)) if state.markers_checked_at is None else None,
            (lambda: _check_identity(ep))
            if state.identity_checked_at is None and identity_check_enabled()
            else None,
        ):
            if check is None:
                continue
            # Each check transcribes or asks Jellyfin: never with the last
            # one's results unsaved, which would hold SQLite's write lock.
            db.session.commit()
            try:
                results.append(check())
            except (MediaToolError, RuntimeError) as exc:
                results.append(f"failed: {exc}")
                state.chapter_error = f"Skip-marker check failed: {exc}"
        state.markers_checked_at = utcnow()
    state.credits_rule = CREDITS_RULE  # checked, or nothing to check: not again
    state.job_state, state.requested_action = "idle", None
    state.next_attempt_at = None
    db.session.commit()
    _log("recap_checked", result="; ".join(results), **fields)
    return state.chapter_status


def _recheck_siblings(state):
    """Once a series' closing line is known, recheck episodes that missed it."""
    for sibling in db.session.query(ChapterState).filter(
        ChapterState.media_identity_id == state.media_identity_id,
        or_(
            ChapterState.recap_source == "none",
            ChapterState.recap_source.like("unclear:%"),
        ),
        ChapterState.job_state == "idle",
    ):
        sibling.job_state, sibling.requested_action = "queued", "recap"
        sibling.requested_at = utcnow()
        sibling.recap_checked_at = None  # only the recap is looked at again


def _add_recap_chapter(state, part, media, info, recap, fields):
    """Put "Previously On" in front of Curatarr's chapters, or move its end."""
    from .chapters import RECAP_CHAPTER_NAME

    current = [Chapter(c["start"], c["name"]) for c in info.chapters]
    if not current:
        return
    if current[0].name == RECAP_CHAPTER_NAME:
        rest = current[1:]
    else:
        rest = [Chapter(recap.end, current[0].name), *current[1:]]
    rest = [rest[0], *(c for c in rest[1:] if c.start > recap.end + 30)]
    rest[0] = Chapter(recap.end, rest[0].name)
    chapters = [Chapter(0.0, RECAP_CHAPTER_NAME), *rest]
    if fingerprint([c.as_dict() for c in chapters]) == fingerprint(info.chapters):
        return
    try:
        validate_chapters(chapters, info.duration)
        write_chapters(info.path, chapters)
        after = probe(info.path)
    except (MediaToolError, InvalidChapters, OSError) as exc:
        state.chapter_error = f"Adding the recap chapter failed: {exc}"
        return
    if fingerprint(after.chapters) != fingerprint([c.as_dict() for c in chapters]):
        state.chapter_error = (
            "Adding the recap chapter failed: it read back differently"
        )
        return
    state.written_fingerprint = fingerprint(after.chapters)
    state.written_chapters_json = after.chapters
    state.chapter_count = len(chapters)
    state.chapter_file_size, state.chapter_file_mtime = after.size, after.mtime
    _refresh_jellyfin(part, media)
    _log("recap_chapter_written", end=recap.end, **fields)


def queue_recaps(library_id=None) -> int:
    """Check every episode not yet checked for a recap, in episode order."""
    query = (
        db.session.query(ChapterState)
        .join(MediaPart, ChapterState.media_part_id == MediaPart.id)
        .join(MediaIdentity, MediaPart.media_identity_id == MediaIdentity.id)
        .filter(
            MediaPart.kind == "episode",
            MediaPart.has_file.is_(True),
            _needs_marker_check(),
            ChapterState.job_state == "idle",
            MediaIdentity.library_id.in_(_smart_library_ids() or {""}),
        )
        .order_by(
            MediaIdentity.title, MediaPart.season_number, MediaPart.episode_number
        )
    )
    if library_id:
        query = query.filter(MediaIdentity.library_id == library_id)
    ids = [row.id for row in query.with_entities(ChapterState.id)]
    db.session.rollback()  # end the read before writing
    now = utcnow()
    queued = 0
    # In batches, each committed at once: one long write of thousands of rows
    # held SQLite's lock until other writers gave up ("database is locked").
    for offset in range(0, len(ids), QUEUE_BATCH):
        for position, state_id in enumerate(
            ids[offset : offset + QUEUE_BATCH], start=offset
        ):
            queued += db.session.execute(
                update(ChapterState)
                .where(ChapterState.id == state_id, ChapterState.job_state == "idle")
                .values(
                    job_state="queued",
                    requested_action="recap",
                    # Episode order: earlier episodes teach later ones the closing line.
                    requested_at=now + timedelta(milliseconds=position),
                )
            ).rowcount
        db.session.commit()
    return queued


QUEUE_BATCH = 500


def request_skip_marker_check(library_id=None):
    """Ask the worker to queue skip-marker checks (the page doesn't wait for it)."""
    set_setting("skip_markers_requested", {"library_id": library_id})


def run_requested_skip_marker_check() -> int:
    requested = setting("skip_markers_requested")
    if not requested:
        return 0
    set_setting("skip_markers_requested", None)
    count = queue_recaps(requested.get("library_id"))
    _log("skip_marker_checks_queued", count=count)
    return count


def recaps_to_check(library_id=None, *, unqueued=False) -> int:
    """Episodes not yet checked for a recap (``unqueued``: and not waiting to be)."""
    query = (
        db.session.query(func.count(ChapterState.id))
        .join(MediaPart, ChapterState.media_part_id == MediaPart.id)
        .join(MediaIdentity, MediaPart.media_identity_id == MediaIdentity.id)
        .filter(
            MediaPart.kind == "episode",
            MediaPart.has_file.is_(True),
            _needs_marker_check(),
            MediaIdentity.library_id.in_(_smart_library_ids() or {""}),
        )
    )
    if unqueued:
        query = query.filter(ChapterState.job_state == "idle")
    if library_id:
        query = query.filter(MediaIdentity.library_id == library_id)
    return query.scalar()


def markers_checked(library_id=None) -> int:
    """Episodes a skip-marker check has finished (the other half of recaps_to_check)."""
    query = (
        db.session.query(func.count(ChapterState.id))
        .join(MediaPart, ChapterState.media_part_id == MediaPart.id)
        .join(MediaIdentity, MediaPart.media_identity_id == MediaIdentity.id)
        .filter(
            MediaPart.kind == "episode",
            MediaPart.has_file.is_(True),
            ChapterState.markers_checked_at.isnot(None),
            MediaIdentity.library_id.in_(_smart_library_ids() or {""}),
        )
    )
    if library_id:
        query = query.filter(MediaIdentity.library_id == library_id)
    return query.scalar()


def previews_found(library_id=None) -> int:
    query = (
        db.session.query(func.count(ChapterState.id))
        .join(MediaIdentity, ChapterState.media_identity_id == MediaIdentity.id)
        .filter(ChapterState.preview_end.isnot(None))
    )
    if library_id:
        query = query.filter(MediaIdentity.library_id == library_id)
    return query.scalar()


def markers_hidden(library_id=None) -> int:
    query = (
        db.session.query(ChapterState.markers_hidden)
        .join(MediaIdentity, ChapterState.media_identity_id == MediaIdentity.id)
        .filter(ChapterState.markers_hidden.isnot(None))
    )
    if library_id:
        query = query.filter(MediaIdentity.library_id == library_id)
    return sum(len(hidden or []) for (hidden,) in query)


def recaps_found(library_id=None) -> int:
    query = (
        db.session.query(func.count(ChapterState.id))
        .join(MediaIdentity, ChapterState.media_identity_id == MediaIdentity.id)
        .filter(ChapterState.recap_end.isnot(None))
    )
    if library_id:
        query = query.filter(MediaIdentity.library_id == library_id)
    return query.scalar()


# --- Reviewing skip markers ----------------------------------------------------


def marker_review(kind=None, limit=200) -> list[dict]:
    """Recaps and previews Curatarr marked and markers it hid, newest first."""
    query = (
        db.session.query(ChapterState)
        .filter(
            or_(
                ChapterState.recap_end.isnot(None),
                ChapterState.preview_end.isnot(None),
                ChapterState.markers_hidden.isnot(None),
            )
        )
        .order_by(ChapterState.markers_checked_at.desc().nullslast())
    )
    rows = []
    for state in query.limit(limit * 3):
        when = state.markers_checked_at or state.recap_checked_at
        if state.recap_end is not None and kind in (None, "recap"):
            rows.append(
                {
                    "state": state,
                    "kind": "recap",
                    "when": when,
                    "start": state.recap_start,
                    "end": state.recap_end,
                    "why": f"from the {state.recap_source}",
                }
            )
        if state.preview_end is not None and kind in (None, "preview"):
            rows.append(
                {
                    "state": state,
                    "kind": "preview",
                    "when": when,
                    "start": state.preview_start,
                    "end": state.preview_end,
                    "why": state.preview_source,
                }
            )
        if kind in (None, "hidden"):
            for hidden in state.markers_hidden or []:
                rows.append(
                    {
                        "state": state,
                        "kind": "hidden",
                        "when": when,
                        "start": hidden["start"],
                        "end": hidden["end"],
                        "why": hidden["reason"],
                        "segment": hidden,
                    }
                )
    return rows[:limit]


INTRO_VERDICTS = {
    "missed": "Intro Skipper has none",
    "extra": "Only Intro Skipper's",
    "edges": "Edges differ",
    "elsewhere": "Somewhere else",
    "agree": "Agree",
}


def intro_comparison(verdict=None, limit=200) -> tuple[dict, list]:
    """({verdict: episodes}, the episodes with ``verdict``, or every
    disagreement, newest first): Curatarr's own intro beside Intro
    Skipper's, from the episodes checked so far."""
    counts = dict.fromkeys(INTRO_VERDICTS, 0)
    rows = []
    query = (
        db.session.query(ChapterState)
        .filter(ChapterState.intro_found.isnot(None))
        .order_by(ChapterState.markers_checked_at.desc().nullslast())
    )
    for state in query:
        found = state.intro_found or {}
        v = found.get("verdict")
        if v not in counts:
            continue
        counts[v] += 1
        if len(rows) < limit and (v == verdict or (verdict is None and v != "agree")):
            rows.append({"state": state, "verdict": v, **found})
    return counts, rows


def undo_marker(state: ChapterState, kind: str, segment_id: str | None = None) -> str:
    """Undo one skip-marker change: drop a recap or preview Curatarr marked (and
    its "Previously On" chapter), or restore an Intro Skipper marker it hid.

    An undone recap or preview isn't marked again unless the episode is checked
    again from its page.
    """
    from .segments import store as segments_store

    part, media = state.part, state.media
    item_id = jellyfin_item_id(part, media)
    plugin = segments_store(client("jellyfin"))
    if kind == "hidden":
        hidden = [h for h in state.markers_hidden or [] if h["id"] == segment_id]
        if not hidden:
            raise ValueError("That marker isn't one Curatarr hid")
        if item_id:
            if hidden[0].get("added"):
                plugin.hide(item_id, segment_id)  # one Curatarr added
            else:
                if hidden[0].get("replaced_by"):
                    plugin.hide(item_id, hidden[0]["replaced_by"])  # our copy
                plugin.restore(item_id, segment_id)
        state.markers_hidden = [
            h for h in state.markers_hidden if h["id"] != segment_id
        ] or None
        message = (
            f"Removed the {'intro' if hidden[0].get('type') == 'Introduction' else 'credits'} "
            "marker Curatarr added."
            if hidden[0].get("added")
            else f"Restored Intro Skipper's {hidden[0]['type'].lower()} marker."
        )
    elif kind in ("recap", "preview"):
        field = kind
        ours = getattr(state, f"{field}_segment_id")
        if item_id and ours:
            plugin.hide(item_id, ours)
        setattr(state, f"{field}_start", None)
        setattr(state, f"{field}_end", None)
        setattr(state, f"{field}_segment_id", None)
        setattr(state, f"{field}_source", "undone")
        message = f"Removed the {kind}."
        if kind == "recap":
            message += _remove_recap_chapter(state, part, media)
    else:
        raise ValueError(f"Unknown marker kind: {kind}")
    audit(
        "skip_marker_undone",
        media.id,
        f"{message} ({_part_label(part)})",
        f"skip-marker-undo:{state.id}:{kind}:{segment_id or ''}:{utcnow().isoformat()}",
        payload={"kind": kind, "segment": segment_id},
    )
    db.session.commit()
    return message


def _remove_recap_chapter(state, part, media) -> str:
    """Take "Previously On" back out of Curatarr's chapters, if it's there."""
    from .chapters import RECAP_CHAPTER_NAME

    path = local_path(part.file_path)
    if not path or not file_exists(path):
        return ""
    try:
        info = probe(path)
    except (MediaToolError, OSError):
        return " The chapters couldn't be read, so they're unchanged."
    chapters = [Chapter(c["start"], c["name"]) for c in info.chapters]
    if not chapters or chapters[0].name != RECAP_CHAPTER_NAME:
        return ""
    if not curatarr_wrote(state, info) or len(chapters) < 2:
        return " The file's chapters changed since Curatarr wrote them, so they're left alone."
    chapters = [Chapter(0.0, chapters[1].name), *chapters[2:]]
    try:
        write_chapters(info.path, chapters)
        after = probe(info.path)
    except (MediaToolError, OSError) as exc:
        return f" Removing the chapter failed: {exc}"
    state.written_fingerprint = fingerprint(after.chapters)
    state.written_chapters_json = after.chapters
    state.chapter_count = len(after.chapters)
    state.chapter_file_size, state.chapter_file_mtime = after.size, after.mtime
    _refresh_jellyfin(part, media)
    return ' The "Previously On" chapter is gone too.'


MOVIE_SWEEP = 25  # movies checked per worker cycle (a few API calls each)
# Intro Skipper analyses a movie again when its files or settings change, and
# adds a recap the earlier check never saw; so every movie is looked at again.
MOVIE_RECHECK = timedelta(days=1)
OTHER_MOVIES_KEY = "other_movie_markers_checked"


def check_movie_markers(limit=MOVIE_SWEEP) -> int:
    """Hide Intro Skipper's markers on movies not checked today.

    Runs from the worker cycle, outside the job queue: it needs no transcript
    and must not hold up a movie's chapter job.
    """
    try:
        if not options()["movie_credits_only"]:
            return 0
    except ChapterConfigError:
        return 0
    parts = (
        db.session.query(MediaPart)
        .join(MediaIdentity, MediaPart.media_identity_id == MediaIdentity.id)
        .join(Library, MediaIdentity.library_id == Library.id)
        .outerjoin(ChapterState, ChapterState.media_part_id == MediaPart.id)
        .filter(
            MediaPart.kind == "movie_file",
            MediaPart.has_file.is_(True),
            or_(
                ChapterState.markers_checked_at.is_(None),
                ChapterState.markers_checked_at < utcnow() - MOVIE_RECHECK,
            ),
        )
        .order_by(ChapterState.markers_checked_at.asc())
        .limit(limit * 2)
        .all()
    )
    checked = 0
    for part in parts:
        if not part.media.library or not part.media.library.managed:
            continue
        state = state_for(part)
        try:
            result = _check_movie(state, part, part.media)
        except IntegrationError as exc:
            _log("movie_markers_failed", state_id=state.id, error=str(exc))
            break  # Jellyfin is unreachable; try again next cycle
        state.markers_checked_at = utcnow()
        db.session.commit()
        if result.endswith("hidden"):
            _log("movie_markers_checked", state_id=state.id, result=result)
        checked += 1
        if checked == limit:
            break
    if checked < limit:
        checked += _check_other_movies(limit - checked)
    return checked


def _check_other_movies(limit) -> int:
    """The same for films in Jellyfin libraries Curatarr doesn't manage (home
    videos, a mixed library): they have no record here, so the day each one was
    last looked at is kept in a setting."""
    from .integrations import IntegrationError

    libraries = (
        db.session.query(Library)
        .filter(Library.enabled.is_(True), Library.media_type == "other")
        .all()
    )
    seen = dict(setting(OTHER_MOVIES_KEY, {}) or {})
    cutoff = (utcnow() - MOVIE_RECHECK).isoformat()
    jellyfin, due = client("jellyfin"), []
    try:
        for library in libraries:
            start = 0
            while len(due) < limit:
                page = jellyfin.items(library.jellyfin_library_id, start=start) or {}
                items = page.get("Items") or []
                due.extend(
                    i["Id"]
                    for i in items
                    if i.get("Type") in ("Movie", "Video")
                    and seen.get(i["Id"], "") < cutoff
                )
                start += len(items)
                if not items or start >= (page.get("TotalRecordCount") or 0):
                    break
        checked = 0
        for item_id in due[:limit]:
            found = _hide_movie_markers(item_id)
            if found is None:
                break  # Intro Skipper isn't installed
            if found:
                _log("movie_markers_checked", item=item_id, result="other library")
            seen[item_id] = utcnow().isoformat()
            checked += 1
    except IntegrationError as exc:
        _log("movie_markers_failed", error=str(exc))
        return 0
    if checked:
        set_setting(OTHER_MOVIES_KEY, seen)
        db.session.commit()
    return checked


def fix_default_audio(state) -> str:
    """Make the file's English audio track the default, in place.

    Chapters and subtitles Curatarr made came from the foreign track, so
    they're queued to be redone from the English one.
    """
    from .mediafile import english_audio, set_default_audio

    part, media = state.part, state.media
    path = local_path(part.file_path)
    if not path or not file_exists(path):
        raise ValueError("The file wasn't found")
    info = probe(path)
    writable, reason = can_write(info)
    if not writable:
        raise ValueError(reason)
    english = english_audio(info)
    if english is None:
        raise ValueError("This file has no English audio track")
    set_default_audio(path, info, english)
    after = probe(path)
    default = [
        s["index"]
        for s in after.streams
        if s.get("codec_type") == "audio" and s.get("default")
    ]
    if default != [english]:
        raise ValueError(
            "The change didn't read back as expected; the file may need checking"
        )
    ours = curatarr_wrote(state, after)
    state.chapter_file_size, state.chapter_file_mtime = after.size, after.mtime
    state.identity_issue = {
        **(state.identity_issue or {}),
        "fixed": True,
        "dismissed": True,
    }
    state.identity_checked_at = None  # checked again with the English transcript
    _refresh_jellyfin(part, media)
    audit(
        "default_audio_fixed",
        media.id,
        f"Made the English audio track the default on {_part_label(part)}.",
        f"default-audio:{state.id}:{utcnow().isoformat()}",
        payload={"file": path, "stream": english},
    )
    message = "English is now the default audio track."
    if ours and state.job_state == "idle":
        if state.subtitle_fingerprint:
            state.subtitle_status = None  # redone after the chapters
        db.session.commit()
        request(part, "regenerate")
        message += (
            " Curatarr's chapters (and subtitles) are queued to be redone from it."
        )
    db.session.commit()
    return message


# --- Searching what was said ----------------------------------------------------


INDEX_SECONDS = 20  # adding transcripts to the search, per worker cycle
INDEX_EVERY = 300  # seconds between looks for new ones, once all are in
SEARCH_ADDS = 25  # new transcripts a search adds itself, before looking
_indexed = {"at": None}


def _search_index():
    from .search import TranscriptIndex

    return TranscriptIndex(cache_dir() / "search.db")


def _spoken():
    """{transcript key: the file's ChapterState id}, for files still there."""
    rows = (
        db.session.query(ChapterState.transcript_key, ChapterState.id)
        .join(MediaPart, ChapterState.media_part_id == MediaPart.id)
        .filter(ChapterState.transcript_key.isnot(None), MediaPart.has_file.is_(True))
    )
    return {key: state_id for key, state_id in rows}


def _transcript_stamp(key) -> str:
    """Changes when a transcript is made again under the same name."""
    try:
        stat = (cache_dir() / "transcripts" / f"{key}.json").stat()
    except OSError:
        return "missing"
    return f"{stat.st_mtime_ns}:{stat.st_size}"


def index_transcripts(seconds=INDEX_SECONDS) -> int:
    """Add new transcripts to the search (worker cycle); returns how many are
    still to add."""
    now = time.monotonic()
    if _indexed["at"] is not None and now - _indexed["at"] < INDEX_EVERY:
        return 0
    keys = list(_spoken())
    db.session.rollback()  # read the transcripts outside any transaction
    left = _search_index().update(keys, _transcript, _transcript_stamp, seconds)
    _indexed["at"] = None if left else time.monotonic()
    return left


def transcripts_to_index() -> int:
    """Transcripts a search can't find anything in yet."""
    return len(_search_index().missing(_spoken()))


def search_transcripts(query: str, limit: int = 10) -> list[dict]:
    """Episodes and films whose transcript has the words, best match first."""
    spoken = _spoken()
    index = _search_index()
    waiting = index.missing(spoken)
    if 0 < len(waiting) <= SEARCH_ADDS:  # more than a few: left to the worker
        index.update(spoken, _transcript, _transcript_stamp)
    results = []
    from .search import highlight

    for hit in index.search(query, _transcript, limit, among=spoken):
        state = db.session.get(ChapterState, spoken[hit["key"]])
        if state is None or state.part is None:
            continue
        part, media = state.part, state.part.media
        results.append(
            {
                "title": media.title,
                "season": part.season_number if part.kind == "episode" else None,
                "episode": part.episode_number if part.kind == "episode" else None,
                "label": file_label(state),
                "at": round(hit["at"], 1),
                "timestamp": timestamp(hit["at"])[:8],
                "exact": hit["exact"],
                "lines": hit["lines"],
                "marked": [highlight(line, query) for line in hit["lines"]],
                "part_id": part.id,
                "media_id": media.id,
                "jellyfin_id": jellyfin_item_id(part, media),
            }
        )
    return results


def transcripts_searchable() -> int:
    return (
        db.session.query(func.count(ChapterState.id))
        .filter(ChapterState.transcript_key.isnot(None))
        .scalar()
    )


LINK_SWEEP = 20  # episodes looked at per worker cycle (one probe each)
_link_tried: set[str] = set()


def link_transcripts(limit=LINK_SWEEP) -> int:
    """Link transcripts made before Curatarr recorded which file they belong to.

    Search and the identity check find transcripts through transcript_key, which
    only newer jobs record. Smart Chapters files have a transcript on disk under
    a key worked out from the file itself, so probing the file finds it. Files
    without one are only tried once per worker run.
    """
    from .transcribe import cache_key

    rows = (
        db.session.query(ChapterState)
        .filter(
            ChapterState.transcript_key.is_(None),
            ChapterState.chapter_status == GENERATED_STATUSES["semantic"],
            ChapterState.id.notin_(list(_link_tried) or [""]),
        )
        .limit(limit)
        .all()
    )
    # Read everything first, then write once: holding SQLite's write lock while
    # probing files on a network share made a Jellyfin webhook time out.
    work = []
    for state in rows:
        _link_tried.add(state.id)
        part = state.part
        path = local_path(part.file_path) if part else None
        if path:
            work.append((state.id, path, part.media.library_id))
    db.session.rollback()  # end the read transaction before the slow part
    found = {}
    for state_id, path, library_id in work:
        if not file_exists(path):
            continue
        try:
            config = config_for(library_id)
            info = probe(path)
        except (ChapterConfigError, MediaToolError, OSError):
            continue
        key = cache_key(info, config["semantic"]["model"])
        if (cache_dir() / "transcripts" / f"{key}.json").exists():
            found[state_id] = key
    for state_id, key in found.items():
        state = db.session.get(ChapterState, state_id)
        if state is not None and state.transcript_key is None:
            state.transcript_key = key
    db.session.commit()
    linked = len(found)
    if linked:
        _log("transcripts_linked", count=linked)
    return linked
