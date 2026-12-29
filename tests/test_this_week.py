"""The This Week collection: shows that keep only their latest episodes."""

from datetime import timedelta

from test_acquisition_reconcile import _show
from test_leaving_collection import N, _setup

from curatarr import db, this_week
from curatarr.curation import SETTINGS_KEY
from curatarr.models import TitleOverride, utcnow
from curatarr.services import set_setting


def _topical(title, days_ago, has_file=True):
    media, parts = _show(title, [(1, 1, has_file)])
    media.jellyfin_id = f"jf-{title}"
    parts[(1, 1)].air_date = utcnow() - timedelta(days=days_ago)
    rule = TitleOverride(media_identity_id=media.id, override_json={"keep_latest": 5})
    db.session.add(rule)
    db.session.commit()
    return rule


def test_shows_join_with_an_episode_and_leave_with_the_setting(app, monkeypatch):
    jellyfin = _setup(monkeypatch)
    drama, _ = _show("Drama", [(1, 1, True)])
    drama.jellyfin_id = "jf-Drama"
    db.session.commit()
    assert this_week.sync() is None  # no such show: no collection
    old = _topical("Weekly News", 6)
    _topical("Late Talk", 1)
    _topical("Nothing Yet", 0, has_file=False)
    stored = this_week.sync()
    made = jellyfin.collections["c1"]
    assert made["name"] == "This Week"
    assert made["items"] == {N("jf-Weekly News"), N("jf-Late Talk")}
    assert stored["poster"] == [N("jf-Late Talk"), N("jf-Weekly News")]
    calls = jellyfin.calls
    this_week.sync()
    assert jellyfin.calls == calls  # unchanged: Jellyfin isn't asked
    old.override_json = {}
    db.session.commit()
    this_week.sync()
    assert made["items"] == {N("jf-Late Talk")}
    set_setting(SETTINGS_KEY, {"this_week": False})
    db.session.commit()
    this_week.sync()
    assert made["items"] == set()
