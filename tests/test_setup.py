from datetime import timedelta

from curatarr import db
from curatarr.demo import seed_demo
from curatarr.lifecycle import expire_notices
from curatarr.models import Integration, Library, LibraryPolicy, PurgeCandidate, utcnow
from curatarr.services import set_setting, setup_progress


def _done():
    return {step["key"]: step["done"] for step in setup_progress()}


def test_setup_steps_follow_stored_state(app, client):
    assert not any(_done().values())
    page = client.get("/")
    assert b"Continue setup" in page.data
    for kind in ("jellyfin", "sonarr", "radarr"):
        db.session.add(
            Integration(
                kind=kind,
                base_url=f"http://{kind}.local",
                secret_ref="encrypted",
                health_state="healthy" if kind != "radarr" else "unhealthy",
            )
        )
    set_setting("webhook_token", "token")
    library = Library(jellyfin_library_id="l", name="Movies", media_type="movies")
    db.session.add(library)
    db.session.commit()
    done = _done()
    assert done["jellyfin"] and done["sonarr"] and not done["radarr"]
    assert done["webhook"] and done["discover"] and not done["policy"]
    # Sonarr alone is enough to finish setup; a Radarr that stopped answering
    # is reported on its own.
    page = client.get("/").data
    assert b"Continue setup" not in page and b"Radarr isn" in page
    db.session.query(Integration).filter_by(
        kind="radarr"
    ).one().health_state = "healthy"
    db.session.commit()
    # Reviewing rules is optional, so setup is complete without it.
    assert b"Continue setup" not in client.get("/").data
    db.session.add(LibraryPolicy(library_id=library.id, policy_json={"dry_run": False}))
    db.session.commit()
    assert _done()["policy"]
    setup_page = client.get("/setup")
    assert setup_page.status_code == 200
    assert b"Curatarr may delete files in: Movies" in setup_page.data


def test_cleanup_is_listed_before_and_after_it_happens(app, client):
    app.config["DEMO_MODE"] = True
    seed_demo()
    page = client.get("/")
    assert b"Continue setup" not in page.data
    assert b"Demo Series 05" in page.data  # Leaving soon
    assert b"Demo Series 05" in client.get("/review").data
    assert b"No matching history." in client.get("/history?show=cleanup").data
    candidate = db.session.query(PurgeCandidate).filter_by(state="LEAVING_SOON").one()
    candidate.scheduled_delete_at = utcnow() - timedelta(seconds=1)
    db.session.commit()
    assert expire_notices() == 1
    page = client.get("/history?show=cleanup")
    # A series is never deleted: cleanup removes its later episodes.
    assert candidate.media.media_type == "series"
    assert b"Would have reset" in page.data
    assert b"Deleted" not in page.data
    assert b'id="leaving-heading"' not in client.get("/").data


def test_unmanaged_libraries_are_named_not_shown_as_empty(app, client):
    for name, media_type in (
        ("Shows", "tv"),
        ("Curated Adult", "other"),
        ("Collections", "other"),
    ):
        db.session.add(
            Library(jellyfin_library_id=name, name=name, media_type=media_type)
        )
    db.session.commit()
    page = client.get("/").text
    assert "Not managed: Collections, Curated Adult." in page
    assert ">Curated Adult</h3>" not in page
    assert ">Shows</h3>" in page
    rules = client.get("/rules/retention").text
    assert ">Shows</a>" in rules and ">Curated Adult</a>" not in rules
    assert 'title="Nothing is deleted in: Shows"' in page  # the header's dry-run pill
    status = client.get("/api/v1/status").get_json()
    assert status["dry_run_libraries"] == ["Shows"]


def test_sonarr_or_radarr_is_enough(app, client):
    db.session.add(
        Integration(
            kind="jellyfin", base_url="http://j", secret_ref="x", health_state="healthy"
        )
    )
    db.session.commit()
    steps = {step["key"]: step for step in setup_progress()}
    assert not steps["sonarr"]["optional"] and not steps["radarr"]["optional"]
    db.session.add(
        Integration(
            kind="radarr", base_url="http://r", secret_ref="x", health_state="healthy"
        )
    )
    set_setting("webhook_token", "token")
    db.session.add(Library(jellyfin_library_id="l", name="Films", media_type="movies"))
    db.session.commit()
    steps = {step["key"]: step for step in setup_progress()}
    assert steps["sonarr"]["optional"] and not steps["sonarr"]["done"]
    page = client.get("/").data
    assert b"Continue setup" not in page and b"Sonarr isn" not in page
