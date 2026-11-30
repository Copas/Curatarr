"""Remove the empty folder Radarr can leave behind after deleting a film.

Radarr answers a delete before it has finished removing files. If that later
step fails, the film's folder stays, and Jellyfin lists it as a bare folder.
A little after each delete Curatarr looks: a folder with no files in it is
removed; one that still has files is left alone and reported in History.
"""

import logging
import os
from datetime import timedelta
from pathlib import PurePosixPath

from . import db
from .integrations import IntegrationError
from .models import LifecycleAction, utcnow
from .services import client

ACTION = "movie_folder_check"
FIRST_LOOK = timedelta(minutes=2)  # Radarr is normally done within a minute
TRIES = 3


def note(arr, media) -> dict:
    """Before the delete, while Radarr and Jellyfin still know the film:
    where its folder is. Best effort; without it there's no check."""
    try:
        movie = arr.movie(media.radarr_id) or {}
        folder, root = movie.get("path"), movie.get("rootFolderPath")
    except (IntegrationError, AttributeError):
        return {}
    if not folder or not root:
        return {}
    noted = {"folder": folder.rstrip("/\\"), "root": root.rstrip("/\\")}
    try:
        found = client("jellyfin").paths([media.jellyfin_id])
        for path in found.values():
            parent = PurePosixPath(path).parent
            # Only the film's own folder, never a library folder it sits in.
            if parent.name == PurePosixPath(noted["folder"]).name:
                noted["jellyfin_folder"] = str(parent)
    except (IntegrationError, AttributeError, TypeError):
        pass
    return {"film_folder": noted}


def schedule(delete_action, media) -> None:
    """After a film's delete succeeded: look at its folder shortly."""
    noted = (delete_action.payload_json or {}).get("film_folder")
    key = f"folder-check:{delete_action.id}"
    if (
        not noted
        or db.session.query(LifecycleAction).filter_by(idempotency_key=key).count()
    ):
        return
    db.session.add(
        LifecycleAction(
            idempotency_key=key,
            action_type=ACTION,
            media_identity_id=media.id,
            reason_text=f"Checking that the folder of {media.title} is gone.",
            payload_json=noted,
            next_retry_at=utcnow() + FIRST_LOOK,
        )
    )


def _inside(folder: str, root: str) -> bool:
    """Whether ``folder`` is strictly below ``root``."""
    path = PurePosixPath(os.path.normpath(folder))
    base = PurePosixPath(os.path.normpath(root))
    return path != base and path.is_relative_to(base)


def _look(folder: str) -> tuple[list[str], int]:
    """The folder and everything below it, deepest first, and how many things
    in there aren't folders."""

    def fail(error):
        raise error

    folders, files = [], 0
    for here, below, names in os.walk(folder, topdown=False, onerror=fail):
        folders.append(here)
        links = sum(os.path.islink(os.path.join(here, name)) for name in below)
        files += len(names) + links
    return folders, files


def _nothing_to_do(action) -> str:
    # The usual case: not worth a line in History.
    db.session.delete(action)
    db.session.commit()
    return "succeeded"


def _later(action, problem: str) -> str:
    """Try again, or after a few tries say what's wrong in History."""
    action.attempts += 1
    action.last_error = problem
    if action.attempts < TRIES:
        action.state = "FAILED_RETRYABLE"
        action.next_retry_at = utcnow() + timedelta(minutes=5 * action.attempts)
    else:
        action.state = "FAILED_FINAL"
        action.reason_text = problem
        action.completed_at = utcnow()
    db.session.commit()
    return "failed"


def check(action, media) -> str:
    from .enrichment import local_path

    noted = action.payload_json
    folder, root = local_path(noted["folder"]), local_path(noted["root"])
    title = media.title if media else "a deleted film"
    # A library Curatarr can't see from here can't be checked.
    if not os.path.isdir(root) or not os.path.isdir(folder):
        return _nothing_to_do(action)
    if os.path.islink(folder) or not _inside(folder, root):
        return _nothing_to_do(action)
    try:
        movies = client("radarr").movies() or []
    except IntegrationError:
        return _later(
            action,
            f"The folder of {title} is still there, and Radarr couldn't be "
            f"asked whether it's in use: {folder}",
        )
    if any((m.get("path") or "").rstrip("/\\") == noted["folder"] for m in movies):
        return _nothing_to_do(action)  # added again since: it's in use
    try:
        folders, files = _look(folder)
        if files:
            return _later(
                action,
                f"The folder of {title} was left behind with {files} "
                f"file{'s' if files != 1 else ''} in it, so it was kept: {folder}",
            )
        for empty in folders:
            os.rmdir(empty)  # refuses anything that isn't empty
    except OSError as exc:
        return _later(
            action,
            f"The folder of {title} was left behind and couldn't be removed "
            f"({exc.strerror or exc}): {folder}",
        )
    action.state = "SUCCEEDED"
    action.completed_at = utcnow()
    action.attempts += 1
    action.last_error = None
    action.reason_text = f"Removed the empty folder left behind by {title}: {folder}"
    db.session.commit()
    if noted.get("jellyfin_folder"):
        try:
            client("jellyfin").files_deleted([noted["jellyfin_folder"]])
        except (IntegrationError, AttributeError) as exc:
            logging.getLogger(__name__).info(
                "Couldn't tell Jellyfin the folder of %s is gone: %s", title, exc
            )
    return "succeeded"
