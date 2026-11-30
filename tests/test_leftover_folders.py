"""The folder Radarr can leave behind after deleting a film."""

from datetime import timedelta

import pytest
from test_request_removal import _film

from curatarr import db, leftover_folders
from curatarr.integrations import IntegrationError
from curatarr.lifecycle import execute_action
from curatarr.models import LifecycleAction, utcnow

NAME = "Not Very Good (2020)"


class _Services:
    """Radarr and Jellyfin, each seeing the library under its own path."""

    def __init__(self, root):
        self.root, self.told, self.library, self.down = root, [], [], False

    def movie(self, _movie_id):
        return {"path": f"{self.root}/{NAME}", "rootFolderPath": f"{self.root}/"}

    def movies(self):
        if self.down:
            raise IntegrationError("Radarr is unreachable")
        return self.library

    def paths(self, ids):
        return {ids[0]: f"/media/movies/{NAME}/film.mkv"}

    def files_deleted(self, paths):
        self.told += paths


@pytest.fixture
def setup(app, monkeypatch, tmp_path):
    root = tmp_path / "movies"
    (root / NAME).mkdir(parents=True)
    services = _Services(str(root))
    monkeypatch.setattr("curatarr.leftover_folders.client", lambda _kind: services)
    with app.app_context():
        media = _film()
        media.jellyfin_id = "abc"
        deleted = LifecycleAction(
            idempotency_key="delete-1",
            action_type="delete_media",
            state="SUCCEEDED",
            media_identity_id=media.id,
            reason_text="Deleted",
            payload_json=leftover_folders.note(services, media),
        )
        db.session.add(deleted)
        db.session.flush()
        leftover_folders.schedule(deleted, media)
        leftover_folders.schedule(deleted, media)  # only one check per delete
        db.session.commit()
        yield root / NAME, services


def _check():
    return (
        db.session.query(LifecycleAction)
        .filter_by(action_type=leftover_folders.ACTION)
        .one_or_none()
    )


def _run(times=1):
    for _ in range(times):
        execute_action(_check().id)


def test_the_check_waits_for_radarr(setup):
    due = _check().next_retry_at.replace(tzinfo=None)
    assert due > utcnow().replace(tzinfo=None) + timedelta(minutes=1)


def test_an_empty_folder_is_removed_and_jellyfin_told(setup):
    folder, services = setup
    (folder / "film.trickplay" / "320").mkdir(parents=True)
    _run()
    assert not folder.exists() and folder.parent.is_dir()
    assert services.told == [f"/media/movies/{NAME}"]
    assert _check().state == "SUCCEEDED" and str(folder) in _check().reason_text


def test_a_folder_that_is_gone_leaves_no_history(setup):
    folder, services = setup
    folder.rmdir()
    _run()
    assert _check() is None and not services.told


def test_a_folder_with_files_is_kept_and_reported(setup):
    folder, services = setup
    (folder / "poster.jpg").write_bytes(b"x")
    _run()
    assert _check().state == "FAILED_RETRYABLE"
    _run(leftover_folders.TRIES - 1)
    assert _check().state == "FAILED_FINAL"
    assert "1 file in it" in _check().reason_text
    assert (folder / "poster.jpg").exists() and not services.told


def test_a_link_counts_as_something_in_the_folder(setup, tmp_path):
    folder, _services = setup
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (folder / "link").symlink_to(elsewhere)
    _run()
    assert folder.exists() and elsewhere.exists()


def test_a_film_added_again_keeps_its_folder(setup):
    folder, services = setup
    services.library = [{"path": str(folder)}]
    _run()
    assert folder.exists() and _check() is None


def test_nothing_is_removed_while_radarr_cant_be_asked(setup):
    folder, services = setup
    services.down = True
    _run()
    assert folder.exists() and _check().state == "FAILED_RETRYABLE"


def test_the_library_folder_itself_is_never_removed(setup):
    folder, _services = setup
    folder.rmdir()
    action = _check()
    action.payload_json = action.payload_json | {"folder": str(folder.parent)}
    db.session.commit()
    _run()
    assert folder.parent.is_dir()


def test_deleting_a_film_schedules_the_check(app, client, monkeypatch, tmp_path):
    from test_jellyfin_delete import ITEM, _post, _setup

    from curatarr.lifecycle import execute_approved
    from curatarr.models import LibraryPolicy, PurgeCandidate

    class _Radarr(_Services):
        deleted = False

        def list_movies(self):
            return []

        def delete_movie(self, _movie_id, *, exclude=False):
            self.deleted = True

        def item(self, _item_id):
            return {"ProviderIds": {"Tmdb": "321"}}

        def queue(self):
            return []

        def request(self, _method, _path):
            return {"tmdbId": 321}

    services = _Radarr(str(tmp_path))
    _setup(app, monkeypatch)
    monkeypatch.setattr("curatarr.lifecycle.client", lambda _kind: services)
    monkeypatch.setattr("curatarr.leftover_folders.client", lambda _kind: services)
    with app.app_context():
        db.session.query(LibraryPolicy).one().policy_json = {"dry_run": False}
        db.session.commit()
    _post(client, {"itemId": ITEM, "userName": "Sam", "mode": "now"})
    with app.app_context():
        candidate = db.session.query(PurgeCandidate).one()
        execute_approved(candidate.id)
        assert services.deleted
        assert _check().payload_json["folder"] == f"{tmp_path}/{NAME}"
        assert _check().state == "PENDING"
