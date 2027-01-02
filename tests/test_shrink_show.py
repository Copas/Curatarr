"""Shrink a show (shrink_show.py): smaller copies of the seasons chosen."""

from datetime import timedelta

import pytest
from test_acquisition_reconcile import _show

from curatarr import db, failed_downloads, shrink_show
from curatarr.integrations import IntegrationError
from curatarr.models import LifecycleAction, utcnow
from curatarr.services import set_setting

GB = 1024**3
REFUSED = "Existing file meets cutoff: SDTV"


def release(title, episodes, gb, height=1080, rejections=(REFUSED,), **more):
    return {
        "guid": title,
        "indexerId": 1,
        "title": title,
        "size": int(gb * GB),
        "quality": {"quality": {"resolution": height}},
        "mappedEpisodeNumbers": list(episodes),
        "fullSeason": len(episodes) > 1,
        "rejections": list(rejections),
        "languages": [{"name": "English"}],
        "downloadAllowed": True,
    } | more


class Sonarr:
    """A show with 2 GB episodes, whose files are swapped by an import."""

    def __init__(self, media, parts):
        self.media, self.calls, self.found, self.rows = media, [], [], []
        self.upgrades, self.refuse = True, False
        self.parts = {p.sonarr_episode_id: p for p in parts}
        self.files = {p.arr_file_id: 2 * GB for p in parts}
        self.now = {p.sonarr_episode_id: p.arr_file_id for p in parts}
        self.download = []

    def episodes(self, _series_id):
        return [
            {
                "id": i,
                "episodeNumber": self.parts[i].episode_number,
                "episodeFileId": file_id,
                "monitored": True,
            }
            for i, file_id in self.now.items()
        ]

    def episode_files(self, _series_id):
        return [
            {
                "id": i,
                "size": size,
                "quality": {"quality": {"resolution": 1080}},
                "languages": [{"name": "English"}],
            }
            for i, size in self.files.items()
        ]

    def season_releases(self, _series_id, season):
        self.calls.append(("search", season))
        return self.found

    def grab(self, chosen):
        if self.refuse:
            raise IntegrationError("no")
        self.calls.append(("grab", chosen["title"]))

    def queue_records(self, quick=False):
        return self.rows

    def stuck(self, title, ids):
        self.rows = [
            {
                "id": 9,
                "downloadId": "d1",
                "seriesId": self.media.sonarr_id,
                "episodeId": i,
                "title": title,
                "status": "completed",
                "trackedDownloadStatus": "warning",
            }
            for i in ids
        ]
        self.download = [
            {"path": f"/d/{i}.mkv", "episodes": [{"id": i}]} for i in ids
        ] + [{"path": "/d/Sample.mkv", "episodes": [{"id": ids[0]}]}]

    def manual_import(self, _download_id):
        return self.download

    def command(self, _name, importMode, files):
        self.calls.append(("import", [f["episodeIds"] for f in files]))
        for file in files:
            for i in file["episodeIds"]:
                self.files.pop(self.now[i], None)
                self.now[i] = 1000 + i
                self.files[1000 + i] = GB // 2
        self.rows = []

    def one_series(self, _series_id):
        return {"qualityProfileId": 4}

    def quality_profiles(self):
        return [{"id": 4, "upgradeAllowed": self.upgrades}]

    def set_episodes_monitored(self, ids, monitored):
        self.calls.append(("monitor", ids, monitored))


@pytest.fixture
def show(app, monkeypatch):
    media, parts = _show("Example", [(1, 1, True), (1, 2, True), (2, 1, True)])
    for n, part in enumerate(parts.values(), 1):
        part.arr_file_id, part.size_bytes = n, 2 * GB
    set_setting("global_policy", {"dry_run": False})
    db.session.commit()
    sonarr = Sonarr(media, list(parts.values()))
    monkeypatch.setattr("curatarr.services.client", lambda _kind: sonarr)
    monkeypatch.setattr("curatarr.compat_audio._playing", lambda _part: False)
    return sonarr, media, parts


def entry(media, season=1):
    return shrink_show._all().get(f"{media.id}:{season}")


def file(number, size=2, height=1080, languages=("English",)):
    return {
        "file": number,
        "episodes": {number: 100 + number},
        "size": size * GB,
        "height": height,
        "languages": set(languages),
    }


def test_a_whole_season_is_used_when_theres_a_small_one():
    files = [file(1), file(2)]
    whole = release("S01", [1, 2], 1.5)
    found = [
        release("Big.S01", [1, 2], 3),
        release("Soft.S01", [1, 2], 1, height=720),
        release("Other.S01", [1, 2, 3], 1.5),  # brings one that isn't here
        release("S01E01", [1], 0.9),
        whole,
    ]
    assert shrink_show.pick(found, files) == [(whole, files)]


@pytest.mark.parametrize(
    "wrong",
    [
        {"gb": 1.2},
        {"gb": 0.1},  # a sample
        {"height": 720},
        {"rejections": [REFUSED, "Unknown is not wanted in profile"]},
        {"languages": [{"name": "French"}]},
        {"languages": [{"name": "German"}, {"name": "English"}]},  # a dub too
        {"downloadAllowed": False},
    ],
)
def test_otherwise_the_best_small_copy_of_each_episode(wrong):
    files = [file(1), file(2)]
    good = release("Good.S01E01", [1], 0.9)
    bad = release("Bad.S01E02", [2], **({"gb": 0.9} | wrong))
    found = [release("Smaller.S01E01", [1], 0.5), good, bad]
    assert shrink_show.pick(found, files) == [(good, files[:1])]


def test_the_big_files_stay_until_the_small_ones_are_here(show, client, monkeypatch):
    sonarr, media, _parts = show
    sonarr.found = [release("Example.S01", [1, 2], 1.5)]
    page = client.get(f"/titles/{media.id}/shrink").text
    assert "Season 1" in page and 'name="season" value="1"' in page
    client.post(f"/titles/{media.id}/shrink", data={"season": ["1", "7", "x"]})
    assert entry(media)["requested"] and entry(media, 7) is None
    assert "Waiting its turn" in client.get(f"/titles/{media.id}/shrink").text
    shrink_show.sweep()
    assert sonarr.calls == [("search", 1), ("grab", "Example.S01")]
    assert "Downloading a 1.5 GB copy" in client.get(f"/titles/{media.id}/shrink").text
    assert "1 season under way" in client.get(f"/titles/{media.id}").text
    sonarr.stuck("Example.S01", [1001, 1002])
    assert failed_downloads.review()[0] == []  # not one to blocklist
    monkeypatch.setattr("curatarr.compat_audio._playing", lambda _part: True)
    shrink_show.sweep()
    assert len(sonarr.calls) == 2  # someone's watching one of them
    monkeypatch.setattr("curatarr.compat_audio._playing", lambda _part: False)
    shrink_show.sweep()
    assert sonarr.calls[2:] == [("import", [[1001], [1002]])]
    shrink_show.sweep()
    # Its profile would upgrade them straight back.
    assert sonarr.calls[3:] == [("monitor", [1001, 1002], False)]
    done = entry(media)
    assert (done["from"], done["to"], done["swapped"]) == (4 * GB, GB, 2)
    said = db.session.query(LifecycleAction).filter_by(action_type="season_shrunk")
    assert "season 1 from 4.0 GB to 1.0 GB: 2 of 2 files" in said.one().reason_text
    assert (
        "Shrunk from 4.0 GB to 1.0 GB" in client.get(f"/titles/{media.id}/shrink").text
    )


def test_what_never_arrives_changes_nothing(show, client):
    sonarr, media, _parts = show
    sonarr.found = [release("A.S01E01", [1], 0.9), release("A.S01E02", [2], 0.9)]
    shrink_show.request(media, [1])
    shrink_show.sweep()
    sonarr.stuck("A.S01E01", [1001])
    shrink_show.sweep()
    shrink_show.sweep()
    state = entry(media)
    assert [c.get("over") for c in state["copies"]] == ["here", None]
    state["copies"][1]["lost"] = (utcnow() - timedelta(hours=3)).isoformat()
    shrink_show._save(f"{media.id}:1", state)
    db.session.commit()
    shrink_show.sweep()
    assert entry(media)["swapped"] == 1 and sonarr.now[1002] == 2
    page = client.get(f"/titles/{media.id}/shrink").text
    assert "Shrunk from 2.0 GB to 512" in page and "1 kept the file it has" in page


@pytest.mark.parametrize(
    "download",
    [
        # A special named like the season: one video, taken for every episode.
        [{"path": "/d/special.mkv", "episodes": [{"id": 1001}, {"id": 1002}]}],
        [
            {
                "path": f"/d/{i}.mkv",
                "episodes": [{"id": i}],
                "rejections": [{"reason": "Single episode file contains all episodes"}],
            }
            for i in (1001, 1002)
        ],
    ],
)
def test_a_special_never_replaces_a_season(show, client, download):
    sonarr, media, _parts = show
    sonarr.found = [release("Example.S01.Christmas.Special", [1, 2], 1.5)]
    shrink_show.request(media, [1])
    shrink_show.sweep()
    sonarr.stuck("Example.S01.Christmas.Special", [1001, 1002])
    sonarr.download = download
    shrink_show.sweep()
    shrink_show.sweep()
    assert not [c for c in sonarr.calls if c[0] == "import"]
    assert sonarr.now == {1001: 1, 1002: 2} | {
        i: f for i, f in sonarr.now.items() if i not in (1001, 1002)
    }
    assert entry(media)["swapped"] == 0


def test_being_no_upgrade_is_expected():
    said = "Not an upgrade for existing episode file(s). Existing quality: WEBDL-1080p."
    assert shrink_show._expected({"rejections": [{"reason": said}]})
    assert not shrink_show._expected({"rejections": [{"reason": "Sample"}]})


def test_sonarr_refusing_leaves_everything(show, client):
    sonarr, media, _parts = show
    sonarr.found, sonarr.refuse = [release("A.S01", [1, 2], 1.5)], True
    shrink_show.request(media, [1])
    shrink_show.sweep()
    shrink_show.sweep()
    assert entry(media)["swapped"] == 0
    assert "nothing was changed" in client.get(f"/titles/{media.id}/shrink").text


def test_nothing_small_enough_says_so(show, client):
    _sonarr, media, _parts = show
    shrink_show.request(media, [1, 2])
    shrink_show.sweep()
    assert entry(media)["no_smaller"] and entry(media, 2)["requested"]  # one a time
    assert "No copy half the size" in client.get(f"/titles/{media.id}/shrink").text
    client.post(f"/titles/{media.id}/shrink", data={"stop": "2"})
    assert entry(media, 2) is None


@pytest.mark.parametrize("lower", [False, True])
def test_720p_only_when_asked_and_nothing_sharper(show, client, lower):
    sonarr, media, _parts = show
    sonarr.found = [
        release("Sharp.S01E01", [1], 0.8),
        release("Soft.S01E01", [1], 0.9, height=720),
        release("Soft.S01E02", [2], 0.9, height=720),
    ]
    data = {"season": "1"} | ({"lower": "1"} if lower else {})
    client.post(f"/titles/{media.id}/shrink", data=data)
    shrink_show.sweep()
    taken = [("grab", "Sharp.S01E01")] + [("grab", "Soft.S01E02")] * lower
    assert sonarr.calls[1:] == taken


def test_never_compress_episodes_are_left_alone(show):
    from curatarr.flags import NEVER_COMPRESS, set_flag

    sonarr, media, parts = show
    set_flag(media, NEVER_COMPRESS, part=parts[(1, 1)])
    db.session.commit()
    sonarr.found = [release("A.S01", [1, 2], 1.5), release("A.S01E02", [2], 0.9)]
    shrink_show.request(media, [1])
    shrink_show.sweep()
    assert sonarr.calls[1:] == [("grab", "A.S01E02")]


def test_dry_run_and_empty_choices_ask_for_nothing(show):
    _sonarr, media, _parts = show
    with pytest.raises(ValueError, match="Tick at least one"):
        shrink_show.request(media, [])
    set_setting("global_policy", {"dry_run": True})
    db.session.commit()
    with pytest.raises(ValueError, match="isn't allowed to delete files"):
        shrink_show.request(media, [1])
