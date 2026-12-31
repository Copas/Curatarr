"""Operational commands for a single-node worker."""

import time
from contextlib import suppress

import click
from flask import current_app
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from . import db
from .artwork import reconcile_artwork
from .enrichment import dispatch, queue_new_media, run_requested_scan
from .integrations import IntegrationError
from .lifecycle import (
    evaluate_retention,
    expire_notices,
    expire_snoozes,
    reconcile_unknown_actions,
    recover_stale_actions,
    resume_approved,
    run_actions,
)
from .models import utcnow
from .observability import log_operation
from .services import (
    _as_datetime,
    check_integration,
    discover,
    integrations_ready,
    process_pending_events,
    queue_watch_restoration,
    reconcile_acquisition,
    reconcile_user_state,
    set_setting,
    setting,
)


def _record_reconcile_duration(started):
    duration_ms = round((time.monotonic() - started) * 1000)
    set_setting("last_reconcile_duration_ms", duration_ms)
    log_operation("reconcile", "ok", duration_ms=duration_ms)


RECONCILE_RETRY_SECONDS = 300


def _reconcile_due(now):
    interval = setting("reconciliation_interval_seconds", 3600)
    last = _as_datetime(setting("last_reconcile_at"))
    attempt = _as_datetime(setting("last_reconcile_attempt_at"))
    requested = _as_datetime(setting("reconcile_requested_at"))
    if requested and (not attempt or requested > attempt):
        return True  # Discover/Reconcile was pressed; skip schedule and backoff.
    if attempt and (not last or attempt > last):
        # The previous attempt failed; back off instead of retrying every cycle.
        return (now - attempt).total_seconds() >= min(interval, RECONCILE_RETRY_SECONDS)
    return not last or (now - last).total_seconds() >= interval


def worker_cycle():
    """One worker pass. Returns idle, waiting_for_setup, or reconciled.

    The heartbeat is written first so health reports the worker as running even
    while reconciliation is waiting for setup or failing on an outage.
    """
    set_setting("worker_heartbeat_at", utcnow().isoformat())
    process_pending_events()
    _finish_adding()
    recover_stale_actions()
    reconcile_unknown_actions()
    expire_snoozes()
    run_actions()
    resume_approved()
    expire_notices()
    reconcile_artwork()
    _sync_leaving_collection()
    _finish_jellyfin_plugin()
    _rescan_segments()
    _playback_trouble()
    _leave_after_watched()
    _dispatch_chapters()
    now = utcnow()
    if not _reconcile_due(now):
        return "idle"
    demo = current_app.config["DEMO_MODE"]
    if not demo and not integrations_ready():
        return "waiting_for_setup"
    set_setting("last_reconcile_attempt_at", now.isoformat())
    started = time.monotonic()
    for kind in ("jellyfin", "sonarr", "radarr", "seerr"):
        check_integration(kind)
    if demo:
        from .demo import seed_demo

        seed_demo()
    else:
        discover()
        reconcile_user_state()
        queue_watch_restoration()
        reconcile_acquisition()
        _keep_latest()
        _curate()
        _sync_jellyfin_plugin()
        _write_protected_paths()
    evaluate_retention()
    _forecast()
    set_setting("last_reconcile_at", utcnow().isoformat())
    _record_reconcile_duration(started)
    if not demo:
        # Discovery just recorded new imports; queue their chapter jobs.
        queue_new_media()
        run_requested_scan()
        _dispatch_chapters()
    return "reconciled"


def _forecast():
    """Home's disk forecast; a failure leaves the last one."""
    from .lifecycle import update_forecast

    try:
        update_forecast()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Updating the disk forecast failed")


def _curate():
    """Seerr requests, seasonal films due back and Find Favorites; none stops a
    reconcile."""
    from . import curation, franchises, keep_rules

    for step in (
        curation.sync_requests,
        curation.return_seasonal,
        franchises.find_favourites,
        keep_rules.refresh,
    ):
        try:
            step()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Curation step %s failed", step.__name__)


def _finish_adding():
    """Shows added a moment ago: ask for their episodes once Sonarr lists them."""
    try:
        from . import adding

        adding.finish()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Asking for a new show's episodes failed")


def _keep_latest():
    """Shows that keep only their latest episodes: the older ones go."""
    try:
        from . import latest

        latest.sweep()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Trimming shows to their latest episodes failed")


def _leave_after_watched():
    """Titles flagged Leave after watched that have been watched since."""
    try:
        from . import flags

        flags.sweep()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Checking Leave after watched failed")


def _write_protected_paths():
    """Never compress's list, with favourites as they are now."""
    try:
        from . import flags

        flags.write_protected_file()
        flags.check_protected()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Writing the protected paths failed")


def _playback_trouble():
    """Note what's playing, and files a device keeps giving up on."""
    try:
        from . import playback_trouble
        from .enrichment import playback_sessions

        playback_trouble.sweep(playback_sessions())
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Looking for playback trouble failed")


def _rescan_segments():
    """Jellyfin's segment scan, soon after files were rewritten."""
    try:
        from . import segments

        segments.rescan_due()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Starting Jellyfin's segment scan failed")


def _finish_jellyfin_plugin():
    """Set the plugin up as soon as Jellyfin is back from its restart."""
    try:
        from . import jellyfin_plugin

        jellyfin_plugin.tick()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Setting up the Jellyfin plugin failed")


def _sync_jellyfin_plugin():
    try:
        from . import jellyfin_plugin, together
        from .integrations import IntegrationError

        try:
            together.add_plugin()
        except (IntegrationError, ValueError) as exc:
            # Its download didn't work. The next look tries again.
            db.session.rollback()
            current_app.logger.warning("Adding the Jellyfin plugin: %s", exc)
        jellyfin_plugin.sync()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Updating the Jellyfin plugin's settings failed")


def _sync_leaving_collection():
    try:
        from . import leaving_collection

        leaving_collection.sync()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Updating the Leaving Soon collection failed")
    try:
        from . import last_call

        last_call.sweep()
        last_call.sync_collection()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Updating Last call failed")
    try:
        from . import this_week

        this_week.sync()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Updating the This Week collection failed")


def _dispatch_chapters():
    """Start chapter jobs in background threads; never blocks the cycle."""
    from . import pause

    if pause.enforce():
        return  # all work paused on request
    try:
        from .enrichment import run_requested_skip_marker_check

        run_requested_skip_marker_check()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Queueing skip-marker checks failed")
    try:
        dispatch()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Chapter job dispatch failed")
    try:
        from .enrichment import check_movie_markers

        check_movie_markers()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Movie skip-marker check failed")
    try:
        from . import dub_jobs

        dub_jobs.start()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Starting the dub check failed")
    try:
        from . import compat_audio

        compat_audio.start()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Starting TV-friendly audio failed")
    try:
        from . import seek_repair

        seek_repair.start()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Starting the seek index repair failed")
    try:
        from . import subtitle_tracks

        subtitle_tracks.start()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Starting the subtitle track clean-up failed")
    try:
        from . import filecheck_jobs

        filecheck_jobs.start()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Starting the file check failed")
    try:
        from .enrichment import resolve_missing_failures

        resolve_missing_failures()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Checking missing files failed")
    try:
        from .enrichment import index_transcripts

        index_transcripts()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Adding transcripts to the search failed")
    try:
        from . import trivia

        trivia.sweep()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Counting transcripts failed")
    try:
        from . import catchphrases

        catchphrases.sweep()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Finding catchphrases failed")
    try:
        from . import wrong_version

        wrong_version.sweep()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Checking shows for the wrong version failed")
    try:
        from . import replacements

        replacements.sweep()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Following up replaced films failed")
    try:
        from . import default_audio

        default_audio.sweep()
        default_audio.start()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Checking default audio tracks failed")
    try:
        from . import up_next

        up_next.refresh()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Finding what people will watch next failed")
    try:
        from .enrichment import remake_subtitles

        remake_subtitles()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Remaking subtitles made the old way failed")
    try:
        from .enrichment import recheck_credits

        recheck_credits()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Queueing credits checks failed")
    try:
        from . import custom_posters

        custom_posters.sweep()
        custom_posters.retire_gone()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Importing custom posters failed")
    try:
        from . import artwork_jobs

        artwork_jobs.tick()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Looking after artwork generation failed")
    try:
        from . import finished

        finished.sweep()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Finishing films stopped in the credits failed")
    try:
        from . import misfiled

        misfiled.sweep()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Checking for misfiled episodes failed")
    try:
        from . import picture_subtitles

        picture_subtitles.sweep()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Checking for picture-only subtitles failed")
    try:
        from . import own_subtitles

        own_subtitles.sweep()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Putting back subtitles' names failed")
    try:
        from . import outside_subtitles

        outside_subtitles.sweep()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Checking subtitles' sync failed")
    try:
        from . import recap_recheck

        recap_recheck.sweep()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Checking unclear recaps again failed")
    try:
        from . import picks

        picks.sweep()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Updating picks playlists failed")
    try:
        from . import segments

        segments.import_sweep()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Reading Intro Skipper's segments failed")
    try:
        from . import origin

        origin.sweep()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Recording where titles came from failed")
    try:
        from . import sized

        sized.warm()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Making the Gallery's pictures ahead failed")
    try:
        from . import playlist_keep

        playlist_keep.sweep()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Reading which titles are in playlists failed")
    try:
        from . import poster_language

        poster_language.sweep()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Checking poster languages failed")
    try:
        from . import autofix

        autofix.sweep()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Starting automatic fixes failed")
    try:
        from . import english_only

        english_only.sweep()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Marking films with no English audio failed")
    try:
        from . import pick_copy

        pick_copy.sweep()  # first: a picked copy may look like one that's stuck
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Following up on picked copies failed")
    try:
        from . import shrink_show

        shrink_show.sweep()  # before failed downloads too, for the same reason
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Shrinking shows failed")
    try:
        from . import failed_downloads

        failed_downloads.sweep()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Checking downloads that didn't import failed")
    try:
        from . import still_looking

        still_looking.sweep()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Checking what's still looked for failed")
    try:
        from . import better_copy

        better_copy.sweep()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Looking for better copies failed")
    try:
        from . import shrink

        shrink.sweep()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Shrinking films failed")
    try:
        from .enrichment import link_transcripts

        link_transcripts()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Linking transcripts failed")


def register_commands(app):
    from .chapter_commands import chapters_group

    app.cli.add_command(chapters_group)

    @app.cli.command("encrypt-secrets")
    def encrypt_secrets_command():
        """Encrypt credentials saved by older Curatarr versions."""
        from .secrets import encrypt_legacy_secrets

        count = encrypt_legacy_secrets()
        click.echo(f"Encrypted {count} legacy database secrets")

    @app.cli.command("demo-seed")
    def demo_seed_command():
        """Populate deterministic synthetic libraries when demo mode is enabled."""
        if not current_app.config["DEMO_MODE"]:
            raise click.ClickException("Set CURATARR_DEMO_MODE=true first")
        from .demo import seed_demo

        click.echo("Demo data created" if seed_demo() else "Demo data already present")

    @app.cli.command("reconcile")
    def reconcile_command():
        """Refresh external state and evaluate policies once."""
        with current_app.app_context():
            started = time.monotonic()
            try:
                for kind in ("jellyfin", "sonarr", "radarr", "seerr"):
                    check_integration(kind)
                if current_app.config["DEMO_MODE"]:
                    from .demo import seed_demo

                    seed_demo()
                else:
                    discover()
                    reconcile_user_state()
                    queue_watch_restoration()
                    reconcile_acquisition()
                    _keep_latest()
                    _curate()
                process_pending_events()
                recover_stale_actions()
                reconcile_unknown_actions()
                expire_snoozes()
                created = evaluate_retention()
                _forecast()
                run_actions()
                resume_approved()
                expire_notices()
                reconcile_artwork()
                set_setting("last_reconcile_at", utcnow().isoformat())
                _record_reconcile_duration(started)
                click.echo(f"Reconciliation complete: {created} new candidates")
            except IntegrationError as exc:
                current_app.logger.error("Reconciliation stopped: %s", exc)
                raise click.ClickException(str(exc)) from exc

    @app.cli.command("worker")
    @click.option("--once", is_flag=True, help="Run one worker cycle and exit")
    def worker_command(once):
        """Process durable events/actions; reconcile hourly by default."""
        from .enrichment import release_abandoned_jobs

        with current_app.app_context():
            released = release_abandoned_jobs()
            if released:
                current_app.logger.info(
                    "Requeued %s chapter jobs left running by the previous worker",
                    released,
                )
        announced = None
        while True:
            with current_app.app_context():
                try:
                    result = worker_cycle()
                    if result == "waiting_for_setup" and announced != result:
                        current_app.logger.info(
                            "Reconciliation waits until Jellyfin, Sonarr, and Radarr "
                            "API keys are saved in Settings"
                        )
                    announced = result
                except IntegrationError as exc:
                    db.session.rollback()
                    set_setting(
                        "last_reconcile_error",
                        {"at": utcnow().isoformat(), "message": str(exc)},
                    )
                    current_app.logger.warning(
                        "Reconciliation incomplete; retrying in %s seconds: %s",
                        RECONCILE_RETRY_SECONDS,
                        exc,
                    )
                except Exception as exc:
                    # Restarting the worker would abandon running chapter jobs
                    # (hours of transcription, some of them), so try again
                    # shortly. What came after the failed step waits too: a
                    # deletion never runs on events that couldn't be read.
                    db.session.rollback()
                    if once:
                        raise
                    # SQLite has one writer; a long write can outlast the
                    # 30-second wait.
                    if isinstance(exc, OperationalError) and "locked" in str(exc):
                        current_app.logger.warning(
                            "Database busy; retrying the worker cycle in 15 seconds"
                        )
                    else:
                        current_app.logger.exception(
                            "The worker cycle failed; retrying in 15 seconds"
                        )
                        with suppress(SQLAlchemyError):  # shown with the sync's state
                            set_setting(
                                "last_reconcile_error",
                                {"at": utcnow().isoformat(), "message": str(exc)[:300]},
                            )
            if once:
                break
            time.sleep(15)
