"""Pick a copy: choose a release, and see it into place (pick_copy.py)."""

from datetime import timedelta

import pytest
from test_acquisition_reconcile import _show

from curatarr import db, failed_downloads, pick_copy
from curatarr.integrations import IntegrationError
from curatarr.models import LifecycleAction, MediaPart, utcnow
from curatarr.services import set_setting


def release(n, name="WEBDL-1080p", size=6, rejections=(), **more):
    return {
        "guid": f"g{n}",
        "indexerId": 3,
        "title": f"Example.S01E01.{n}",
        "size": size * 1024**3,
        "quality": {"quality": {"name": name, "source": "web", "resolution": 1080}},
        "languages": [{"name": "English"}],
        "rejections": list(rejections),
        "downloadAllowed": True,
    } | more


class Sonarr:
    def __init__(self):
        self.found, self.rows, self.calls = [], [], []
        self.file, self.monitored, self.upgrades = 5, True, True
        self.named = []

    def releases(self, _episode_id, wait=300):
        return self.found

    def grab(self, chosen):
        self.calls.append(("grab", chosen["guid"], chosen["indexerId"]))

    def episode(self, episode_id):
        return {
            "id": episode_id,
            "seriesId": 1,
            "episodeFileId": self.file,
            "monitored": self.monitored,
        }

    def episodes(self, _series_id):
        return [{"id": i, "title": f"Name {i}"} for i in self.named]

    def one_series(self, _series_id):
        return {"qualityProfileId": 4}

    def quality_profiles(self):
        return [{"id": 4, "upgradeAllowed": self.upgrades}]

    def queue_records(self, quick=False):
        return self.rows

    def manual_import(self, _download_id):
        return [{"path": "/d/a.mkv", "quality": {"id": 1}}, {"path": "/d/Sample.mkv"}]

    def command(self, name, **fields):
        self.calls.append((name, fields["files"][0]["path"], fields["importMode"]))

    def set_episodes_monitored(self, ids, monitored):
        self.calls.append(("monitor", ids, monitored))


@pytest.fixture
def picking(app, monkeypatch):
    sonarr = Sonarr()
    monkeypatch.setattr("curatarr.services.client", lambda _kind: sonarr)
    monkeypatch.setattr("curatarr.compat_audio._playing", lambda _part: False)
    set_setting("global_policy", {"dry_run": False})
    media, parts = _show("Example", [(1, 1, True), (1, 2, False)])
    part = parts[(1, 1)]
    part.arr_file_id = 5
    db.session.commit()
    return sonarr, media, part


def stuck(sonarr, part):
    return {
        "id": 9,
        "downloadId": "d1",
        "seriesId": 1,
        "episodeId": part.sonarr_episode_id,
        "title": "Example S01E01 1",
        "status": "completed",
        "trackedDownloadStatus": "warning",
    }


def test_the_list_is_plain_and_leaves_out_what_would_replace_more(picking):
    sonarr, media, part = picking
    sonarr.found = [
        release(2, "Bluray-1080p Remux", 30, ["Bluray is not wanted in profile"]),
        release(1, rejections=["Existing file on disk meets cutoff"]),
        release(1),  # the same upload on another indexer
        release(3, fullSeason=True),
        release(4, downloadAllowed=False),
        release(5, mappedEpisodeNumbers=[1, 2]),
    ]
    first, second = pick_copy.search(media, part)
    assert first["quality"] == "1080p, streaming"
    assert first["usual"] and first["refused"] == []
    assert second["refused"] == ["below or outside your quality setting"]
    assert not second["usual"]


def test_a_copy_can_be_picked_from_the_page_only_once(picking, client):
    sonarr, media, part = picking
    sonarr.found = [release(1)]
    page = client.get(f"/titles/{media.id}/copies").text
    assert "S01E01" in page and "Not here" in page  # a missing one can be picked
    where = f"/titles/{media.id}/copies"
    assert "Asking Sonarr" in client.get(f"{where}?part={part.id}").text
    found = client.get(f"{where}/found?part={part.id}").text
    token = found.split('name="copy" value="')[1].split('"')[0]
    client.post(where, data={"part": part.id, "copy": token + "x"})
    assert sonarr.calls == []  # not one a search came back with
    client.post(where, data={"part": part.id, "copy": token})
    client.post(where, data={"part": part.id, "copy": token})
    assert sonarr.calls == [("grab", "g1", 3)]
    assert "is on its way" in client.get(f"{where}?part={part.id}").text


def _pick(media, part):
    copy = {"guid": "g1", "indexer": 3, "title": "Example.S01E01.1"}
    pick_copy.choose(media, part, copy | {"size": 1024**3, "quality": "720p"}, "Sam")


def test_the_old_copy_stays_until_the_new_one_is_imported(picking, monkeypatch):
    sonarr, media, part = picking
    _pick(media, part)
    pick_copy.sweep()  # nothing in the queue yet
    sonarr.rows = [stuck(sonarr, part)]
    assert failed_downloads.review()[0] == []  # not one to blocklist
    monkeypatch.setattr("curatarr.compat_audio._playing", lambda _part: True)
    pick_copy.sweep()
    assert len(sonarr.calls) == 1  # someone's watching the old one
    monkeypatch.setattr("curatarr.compat_audio._playing", lambda _part: False)
    pick_copy.sweep()
    pick_copy.sweep()  # still importing: asked once
    assert sonarr.calls[1:] == [("ManualImport", "/d/a.mkv", "auto")]
    sonarr.file, sonarr.rows = 6, []
    pick_copy.sweep()
    # Its profile would upgrade it straight back.
    assert sonarr.calls[2:] == [("monitor", [part.sonarr_episode_id], False)]
    assert pick_copy.waiting(media, part) is None
    done = LifecycleAction.query.filter_by(action_type="copy_arrived").one()
    assert "no longer looks for upgrades" in done.reason_text


def test_one_that_never_arrives_says_so(picking, client):
    _sonarr, media, part = picking
    _pick(media, part)
    key = pick_copy._key(media, part)
    entry = pick_copy._all()[key]
    old = (utcnow() - timedelta(days=3)).isoformat()
    pick_copy._save(key, entry | {"at": old})
    db.session.commit()
    pick_copy.sweep()
    where = f"/titles/{media.id}/copies"
    page = client.get(f"{where}?part={part.id}").text
    assert "It never arrived." in page and "still here" in page
    client.post(where, data={"part": part.id, "action": "dismiss"})
    assert pick_copy.waiting(media, part) is None


def test_one_whose_title_was_removed_is_no_longer_waited_for(picking, monkeypatch):
    sonarr, media, part = picking
    _pick(media, part)

    def asked(status):
        def episode(_episode_id):
            raise IntegrationError("No", status)

        return episode

    monkeypatch.setattr(sonarr, "episode", asked(503))
    pick_copy.sweep()
    assert pick_copy.waiting(media, part)  # only out of reach for now
    monkeypatch.setattr(sonarr, "episode", asked(404))
    pick_copy.sweep()
    assert pick_copy.waiting(media, part) is None


def test_dry_run_replaces_nothing(picking):
    sonarr, media, part = picking
    set_setting("global_policy", {"dry_run": True})
    db.session.commit()
    with pytest.raises(ValueError, match="isn't allowed to delete files"):
        _pick(media, part)
    assert sonarr.calls == []


def test_episodes_are_named_and_the_newest_specials_come_first(picking, client):
    sonarr, media, _part = picking
    for number, days in ((1, 400), (2, 9), (3, 90)):
        db.session.add(
            MediaPart(
                media_identity_id=media.id,
                kind="episode",
                season_number=0,
                episode_number=number,
                sonarr_episode_id=9000 + number,
                air_date=utcnow() - timedelta(days=days),
            )
        )
    db.session.commit()
    sonarr.named = [9001, 9002, 9003]
    page = client.get(f"/titles/{media.id}/copies").text
    places = [page.index(f"S00E0{n} Name 900{n}") for n in (2, 3, 1)]
    assert places == sorted(places)

    def silent(_series_id):
        raise IntegrationError("no")

    sonarr.episodes = silent
    assert "S00E02" in client.get(f"/titles/{media.id}/copies").text
