"""Episodes Sonarr filed under the wrong episode: the download's name and
what's said in the file must agree before anything is moved."""

from datetime import timedelta

from curatarr import autofix, db, misfiled
from curatarr.models import Library, MediaIdentity, utcnow
from curatarr.services import set_setting, setting

TOPICS = {
    1: "Pilot. Rangers rescue a lighthouse keeper during a hurricane storm",
    2: "Bakery. A pastry chef bakes croissants for a royal wedding banquet",
    3: "Volcano. Geologists climb an erupting volcano sampling molten lava",
    4: "Chess. Grandmasters compete in a chess tournament endgame blunder",
    5: "Submarine. Sailors repair a leaking submarine torpedo hatch underwater",
}


def _episode(number, file_id=None):
    title, overview = TOPICS[number].split(". ", 1)
    return {
        "id": 100 + number,
        "seasonNumber": 1,
        "episodeNumber": number,
        "title": title,
        "overview": overview,
        "hasFile": bool(file_id),
        "episodeFileId": file_id or 0,
        "monitored": True,
    }


class FakeSonarr:
    def __init__(self, episodes, imports, files):
        self._episodes = {e["id"]: e for e in episodes}
        self._imports = imports
        self._files = files
        self.calls = []

    def series(self):
        return [
            {"id": 7, "title": "Show", "path": "/tv/Show", "useSceneNumbering": False}
        ]

    def imports_since(self, _since):
        return self._imports

    def episodes(self, _series_id):
        return list(self._episodes.values())

    def episode(self, episode_id):
        return self._episodes[episode_id]

    def episode_files(self, _series_id):
        return list(self._files.values())

    def episode_file(self, file_id):
        return self._files[file_id]

    def delete_episode_file(self, file_id):
        self.calls.append(("delete", file_id))

    def command(self, name, wait_seconds=0, **fields):
        self.calls.append((name, fields))
        if name == "ManualImport":
            path = fields["files"][0]["path"]
            file_id = next(i for i, f in self._files.items() if f["path"] == path)
            for episode in self._episodes.values():
                if episode["episodeFileId"] == file_id:
                    episode.update(hasFile=False, episodeFileId=0)
            target = self._episodes[fields["files"][0]["episodeIds"][0]]
            target.update(hasFile=True, episodeFileId=file_id)
        return {"id": 1, "status": "completed"}

    def rename_candidates(self, _series_id):
        return []

    def episode_search(self, ids):
        self.calls.append(("search", list(ids)))

    def episode_grabs(self, episode_id):
        return [{"id": 900, "sourceTitle": "Show.S01E02.Volcano.1080p.WEB"}]

    def mark_failed(self, history_id):
        self.calls.append(("blocklist", history_id))

    def queue_records(self, quick=False):
        return []

    def set_episodes_monitored(self, ids, monitored):
        self.calls.append(("monitor", list(ids), monitored))


def _imported(episode_id, file_id, name):
    return {
        "seriesId": 7,
        "episode": {"id": episode_id, "title": TOPICS[episode_id - 100].split(".")[0]},
        "data": {
            "droppedPath": f"/downloads/{name}/{name}.mkv",
            "fileId": str(file_id),
        },
    }


def _show():
    library = Library(jellyfin_library_id="tv", name="TV", media_type="tvshows")
    db.session.add(library)
    db.session.flush()
    media = MediaIdentity(
        library_id=library.id, media_type="series", title="Show", sonarr_id=7
    )
    db.session.add(media)
    db.session.commit()
    return media


def _said(topics):
    return lambda episode_id: topics.get(episode_id)


def test_release_names():
    name = "Show.S01E02.Volcano.1080p.WEB-DL.DDP5.1.H.264-GRP.mkv"
    assert misfiled.release_title(name) == "Volcano"
    assert misfiled.release_number(name) == "S01E02"
    assert misfiled.titles_agree("Blood in the Water", "Blood In The Water")


def test_a_file_both_clues_place_elsewhere_is_moved(app, monkeypatch):
    _show()
    # Filed as E2 "Bakery", downloaded as "Volcano" (E3), and it talks volcanoes.
    sonarr = FakeSonarr(
        [
            _episode(1, 11),
            _episode(2, 12),
            _episode(3),
            _episode(4, 14),
            _episode(5, 15),
        ],
        [_imported(102, 12, "Show.S01E02.Volcano.1080p.WEB")],
        {12: {"id": 12, "path": "/tv/Show/S01E02.mkv", "quality": {}}},
    )
    monkeypatch.setattr("curatarr.services.client", lambda _kind: sonarr)
    talk = "lava volcano erupting molten geologists sampling climb " * 5
    monkeypatch.setattr(misfiled, "_transcript", _said({102: talk}))
    monkeypatch.setattr(autofix, "ON_BY_DEFAULT", True)
    assert misfiled.sweep() == 1
    imported = next(c for c in sonarr.calls if c[0] == "ManualImport")
    assert imported[1]["files"][0]["episodeIds"] == [103]
    assert ("search", [102]) in sonarr.calls  # the real E2 is looked for
    # The release itself said S01E02: blocklisted first, or the search brings
    # the same file straight back.
    assert sonarr.calls.index(("blocklist", 900)) < sonarr.calls.index(
        ("search", [102])
    )
    assert misfiled.rows() == []
    # Looked at again straight away: the move may free another episode's slot.
    assert "checked_at" not in setting(misfiled.KEY)


def test_when_what_is_said_fits_where_it_is_filed_nothing_is_listed(app, monkeypatch):
    _show()
    sonarr = FakeSonarr(
        [
            _episode(1, 11),
            _episode(2, 12),
            _episode(3),
            _episode(4, 14),
            _episode(5, 15),
        ],
        [_imported(102, 12, "Show.S01E02.Volcano.1080p.WEB")],
        {12: {"id": 12, "path": "/tv/Show/S01E02.mkv", "quality": {}}},
    )
    monkeypatch.setattr("curatarr.services.client", lambda _kind: sonarr)
    talk = "croissants pastry chef bakes royal wedding banquet " * 5
    monkeypatch.setattr(misfiled, "_transcript", _said({102: talk}))
    monkeypatch.setattr(autofix, "ON_BY_DEFAULT", True)
    assert misfiled.sweep() == 0
    assert misfiled.rows() == [] and sonarr.calls == []


def test_without_a_transcript_a_person_decides(app, client, monkeypatch):
    media = _show()
    sonarr = FakeSonarr(
        [
            _episode(1, 11),
            _episode(2, 12),
            _episode(3),
            _episode(4, 14),
            _episode(5, 15),
        ],
        [_imported(102, 12, "Show.S01E02.Volcano.1080p.WEB")],
        {12: {"id": 12, "path": "/tv/Show/S01E02.mkv", "quality": {}}},
    )
    monkeypatch.setattr("curatarr.services.client", lambda _kind: sonarr)
    monkeypatch.setattr(misfiled, "_transcript", _said({}))
    monkeypatch.setattr(autofix, "ON_BY_DEFAULT", True)
    assert misfiled.sweep() == 0
    (row,) = misfiled.rows()
    assert row["plan"] is None and row["media"].id == media.id
    page = client.get("/chapters/problems").text
    assert "S01E02 “Bakery” is really S01E03 “Volcano”" in page
    assert "been transcribed" in page
    # Other tools (the media dashboard) read the same list.
    answer = client.get("/api/v1/problems/misfiled").get_json()
    assert answer["url"].endswith("#misfiled")
    assert [
        (e["series"], e["filed_as"], e["looks_like"]) for e in answer["episodes"]
    ] == [(media.title, "S01E02", "S01E03")]
    client.post("/chapters/problems/misfiled/12/fix", data={"mode": "move"})
    assert any(c[0] == "ManualImport" for c in sonarr.calls)


def test_a_chain_moves_one_slot_at_a_time(app):
    # E2's file is E1; E1's file is the same episode as E1 (a duplicate).
    findings = {
        12: {"verdict": "other", "target_file_id": 11, "to_id": 101},
        11: {"verdict": "own", "target_file_id": 0, "to_id": 200},
        13: {"verdict": "other", "target_file_id": 12, "to_id": 102},
    }
    assert misfiled._plan(findings[13], findings) == "wait"  # E2's file moves first
    findings[12]["target_is_target"] = True
    findings[12]["better_than_target"] = False
    assert misfiled._plan(findings[12], findings) == "discard"


def test_checked_every_half_hour(app, monkeypatch):
    calls = []
    monkeypatch.setattr(misfiled, "_findings", lambda *_a: calls.append(1) or {})
    sonarr = FakeSonarr([], [], {})
    monkeypatch.setattr("curatarr.services.client", lambda _kind: sonarr)
    misfiled.sweep()
    misfiled.sweep()
    assert len(calls) == 1
    set_setting(
        misfiled.KEY, {"checked_at": (utcnow() - timedelta(hours=1)).isoformat()}
    )
    misfiled.sweep()
    assert len(calls) == 2 and setting(misfiled.KEY)["findings"] == {}


def test_a_file_its_subtitles_show_is_another_episode_is_fixed(app, monkeypatch):
    from curatarr.models import ChapterState, MediaPart

    media = _show()
    states = {}
    for number in (2, 3):
        part = MediaPart(
            media_identity_id=media.id,
            kind="episode",
            season_number=1,
            episode_number=number,
            has_file=True,
            file_path=f"/tv/Show/S01E0{number}.mkv",
        )
        db.session.add(part)
        db.session.flush()
        states[number] = ChapterState(media_part_id=part.id, media_identity_id=media.id)
        db.session.add(states[number])
    # E2's file is really E3 (its speech is in E3's subtitles), and E3's own
    # file matches its own subtitles: E2's is a second copy of E3. Its
    # download was named for E2, so the name gave nothing away.
    states[2].subtitle_sync = {
        "files": {"S01E02.en.srt": {"outcome": "set_aside"}},
        "episode": {"fits": 3, "found": 140, "spoken": 150, "file": "S01E02.mkv"},
    }
    states[3].subtitle_sync = {"files": {"S01E03.en.srt": {"outcome": "in_sync"}}}
    db.session.commit()
    sonarr = FakeSonarr(
        [_episode(1, 11), _episode(2, 12), _episode(3, 13), _episode(4, 14)],
        [],
        {
            12: {"id": 12, "path": "/tv/Show/S01E02.mkv", "quality": {}},
            13: {"id": 13, "path": "/tv/Show/S01E03.mkv", "quality": {}},
        },
    )
    monkeypatch.setattr("curatarr.services.client", lambda _kind: sonarr)
    monkeypatch.setattr(misfiled, "_transcript", _said({}))
    monkeypatch.setattr(autofix, "ON_BY_DEFAULT", True)
    from curatarr import filecheck_jobs

    monkeypatch.setattr(filecheck_jobs, "_dry_run", lambda media: False)
    assert misfiled.sweep() == 1
    assert ("delete", 12) in sonarr.calls  # the second copy
    assert ("blocklist", 900) in sonarr.calls  # the download that held it
    assert sonarr.calls.index(("blocklist", 900)) < sonarr.calls.index(
        ("search", [102])
    )
    lines = misfiled.evidence(
        next(iter((setting(misfiled.KEY) or {})["findings"].values()))
    )
    assert "its own subtitles don't match" in lines[0]
    assert "140 of 150 lines heard" in lines[1] and "second copy" in lines[2]


def test_subtitle_evidence_about_a_replaced_file_is_ignored(app, monkeypatch):
    from curatarr.models import ChapterState, MediaPart

    media = _show()
    part = MediaPart(
        media_identity_id=media.id,
        kind="episode",
        season_number=1,
        episode_number=2,
        has_file=True,
        file_path="/tv/Show/S01E02.new.mkv",
    )
    db.session.add(part)
    db.session.flush()
    db.session.add(
        ChapterState(
            media_part_id=part.id,
            media_identity_id=media.id,
            subtitle_sync={
                "episode": {
                    "fits": 3,
                    "found": 140,
                    "spoken": 150,
                    "file": "S01E02.mkv",
                }
            },
        )
    )
    db.session.commit()
    sonarr = FakeSonarr([_episode(2, 12), _episode(3, 13)], [], {})
    monkeypatch.setattr("curatarr.services.client", lambda _kind: sonarr)
    assert misfiled._findings(sonarr, utcnow()) == {}


def _run_finding(number, verdict="unsure", leans="other", to=None, target_file=0):
    to_season, to_number = to or (1, number - 1)
    return {
        "series_id": 7,
        "from_season": 1,
        "from_number": number,
        "to_id": 300 + number,
        "to_season": to_season,
        "to_number": to_number,
        "target_file_id": target_file,
        "verdict": verdict,
        "leans": leans,
    }


def test_a_run_of_files_one_slot_off_is_confirmed_together(app):
    # A release counting the pilot into the season: each file is one slot
    # late. Summaries alone settle only E05 clearly, but every file leans
    # towards the episode before it, and the pilot heads the run.
    found = {
        11: _run_finding(1, leans=None, to=(0, 1)),
        12: _run_finding(2),
        13: _run_finding(3),
        14: _run_finding(4),
        15: _run_finding(5, verdict="other", leans=None),
    }
    misfiled._confirm_runs(found)
    assert all(f["verdict"] == "other" for f in found.values())
    assert found[12]["by"] == "run" and found[12]["run"] == 4
    assert "by" not in found[15]  # already confirmed by itself
    assert "4 files in a row" in " ".join(
        misfiled.evidence(
            found[12]
            | {"from_code": "S01E02", "from_title": "Two", "download": "x"}
            | {"to_code": "S01E01", "to_title": "One"}
        )
    )


def test_a_short_or_contradicted_run_stays_for_a_person():
    short = {12: _run_finding(2), 13: _run_finding(3)}
    misfiled._confirm_runs(short)
    assert {f["verdict"] for f in short.values()} == {"unsure"}
    # One file in the run leans to where it's filed: not a clean run.
    mixed = {12: _run_finding(2), 13: _run_finding(3, leans="own"), 14: _run_finding(4)}
    misfiled._confirm_runs(mixed)
    assert {f["verdict"] for f in mixed.values()} == {"unsure"}
    # Different offsets aren't one run.
    jumbled = {
        12: _run_finding(2),
        13: _run_finding(3, to=(1, 5)),
        14: _run_finding(4),
    }
    misfiled._confirm_runs(jumbled)
    assert {f["verdict"] for f in jumbled.values()} == {"unsure"}


def test_subtitles_that_followed_a_mislabelled_file_are_not_taken(monkeypatch):
    # The file in E3's slot is really E2 (its release was numbered one late),
    # and its downloaded subtitles, found for that release, say E4.
    episodes = [_episode(n) for n in range(1, 6)]
    current, target = episodes[2], episodes[3]
    monkeypatch.setattr(
        misfiled, "_transcript", _said({103: TOPICS[2] + " " + TOPICS[2]})
    )
    assert misfiled._summaries_disagree(current, target, episodes)
    # When what's said fits the subtitles' episode, or nothing clearly, they stand.
    monkeypatch.setattr(misfiled, "_transcript", _said({103: TOPICS[4]}))
    assert not misfiled._summaries_disagree(current, target, episodes)
    monkeypatch.setattr(misfiled, "_transcript", _said({}))
    assert not misfiled._summaries_disagree(current, target, episodes)
    # What's said now clearly fits where it's filed: the right file was moved
    # in under the old name, and the evidence is about the one before.
    monkeypatch.setattr(misfiled, "_transcript", _said({103: TOPICS[3] * 2}))
    assert misfiled._summaries_disagree(current, target, episodes)


def _two_volcanoes():
    fourth = _episode(4, 14) | {"title": "Volcano 2"}
    return FakeSonarr(
        [_episode(1, 11), _episode(2, 12), _episode(3), fourth, _episode(5, 15)],
        [_imported(102, 12, "Show.S01E02.Volcano.1080p.WEB")],
        {12: {"id": 12, "path": "/tv/Show/S01E02.mkv", "quality": {}}},
    )


def test_not_this_episode_and_no_one_place_for_it_is_downloaded_again(app, monkeypatch):
    """A name close to several episodes gives nowhere to move the file, but
    with what's said in it fitting another episode, it isn't this one."""
    from curatarr import filecheck_jobs

    monkeypatch.setattr(filecheck_jobs, "_dry_run", lambda media: False)
    _show()
    sonarr = _two_volcanoes()
    monkeypatch.setattr("curatarr.services.client", lambda _kind: sonarr)
    talk = "lava volcano erupting molten geologists sampling climb " * 5
    monkeypatch.setattr(misfiled, "_transcript", _said({102: talk}))
    monkeypatch.setattr(autofix, "ON_BY_DEFAULT", True)
    assert misfiled.sweep() == 1
    assert sonarr.calls == [("blocklist", 900), ("delete", 12), ("search", [102])]
    assert misfiled.rows() == []


def test_every_card_offers_a_fix_not_only_its_right(app, client, monkeypatch):
    from curatarr import filecheck_jobs

    monkeypatch.setattr(filecheck_jobs, "_dry_run", lambda media: False)
    _show()
    sonarr = _two_volcanoes()
    monkeypatch.setattr("curatarr.services.client", lambda _kind: sonarr)
    # Another show with the same name: fits none of this season's episodes.
    talk = "spaceship alien planet orbit galaxy " * 5
    monkeypatch.setattr(misfiled, "_transcript", _said({102: talk}))
    monkeypatch.setattr(autofix, "ON_BY_DEFAULT", True)
    assert misfiled.sweep() == 0  # not sure enough to do it unasked
    (row,) = misfiled.rows()
    assert row["plan"] is None
    page = client.get("/chapters/problems").text
    assert "Download it again" in page and "another show with the same name" in page
    client.post("/chapters/problems/misfiled/12/fix", data={"mode": "redownload"})
    assert ("delete", 12) in sonarr.calls and ("search", [102]) in sonarr.calls


def test_a_copy_that_comes_back_wrong_is_left_to_a_person(app, client, monkeypatch):
    """Sonarr searches by itself after a blocklist, and a release group that
    numbers a season its own way sends the same mix-up straight back."""
    from curatarr import filecheck_jobs

    monkeypatch.setattr(filecheck_jobs, "_dry_run", lambda media: False)
    _show()
    sonarr = _two_volcanoes()
    monkeypatch.setattr("curatarr.services.client", lambda _kind: sonarr)
    talk = "lava volcano erupting molten geologists sampling climb " * 5
    monkeypatch.setattr(misfiled, "_transcript", _said({102: talk}))
    monkeypatch.setattr(autofix, "ON_BY_DEFAULT", True)
    assert misfiled.sweep() == 1
    # The same release comes back as a new file.
    sonarr._episodes[102].update(episodeFileId=16, hasFile=True)
    sonarr._files[16] = {"id": 16, "path": "/tv/Show/S01E02b.mkv", "quality": {}}
    sonarr._imports = [_imported(102, 16, "Show.S01E02.Volcano.1080p.WEB")]
    stored = setting(misfiled.KEY)
    stored.pop("checked_at")
    set_setting(misfiled.KEY, stored)
    db.session.commit()
    sonarr.calls.clear()
    assert misfiled.sweep() == 0 and sonarr.calls == []
    (row,) = misfiled.rows()
    assert row["plan"] is None
    assert any("same mix-up came back" in line for line in row["evidence"])
    page = client.get("/chapters/problems").text
    assert "Remove it" in page
    client.post("/chapters/problems/misfiled/16/fix", data={"mode": "remove"})
    assert ("delete", 16) in sonarr.calls
    assert ("monitor", [102], False) in sonarr.calls
    assert not any(c[0] == "search" for c in sonarr.calls)


def test_a_move_that_brings_the_same_mix_up_back_stops_searching(
    app, client, monkeypatch
):
    """Moved to E3 and E2 searched for: the release that comes back for E2 is
    numbered the same wrong way, so moving it again would go round in circles."""
    from curatarr import filecheck_jobs

    monkeypatch.setattr(filecheck_jobs, "_dry_run", lambda media: False)
    _show()
    sonarr = FakeSonarr(
        [
            _episode(1, 11),
            _episode(2, 12),
            _episode(3),
            _episode(4, 14),
            _episode(5, 15),
        ],
        [_imported(102, 12, "Show.S01E02.Volcano.1080p.WEB")],
        {12: {"id": 12, "path": "/tv/Show/S01E02.mkv", "quality": {}}},
    )
    monkeypatch.setattr("curatarr.services.client", lambda _kind: sonarr)
    talk = "lava volcano erupting molten geologists sampling climb " * 5
    monkeypatch.setattr(misfiled, "_transcript", _said({102: talk}))
    monkeypatch.setattr(autofix, "ON_BY_DEFAULT", True)
    assert misfiled.sweep() == 1 and ("search", [102]) in sonarr.calls
    # Another copy of the same release lands on E2.
    sonarr._episodes[102].update(episodeFileId=16, hasFile=True)
    sonarr._files[16] = {"id": 16, "path": "/tv/Show/S01E02b.mkv", "quality": {}}
    sonarr._imports = [_imported(102, 16, "Show.S01E02.Volcano.1080p.WEB")]
    sonarr.calls.clear()
    misfiled.look_again()
    assert misfiled.sweep() == 0 and sonarr.calls == []
    (row,) = misfiled.rows()
    assert row["plan"] is None and row["repeat"]
    assert any("same mix-up came back" in line for line in row["evidence"])
    page = client.get("/chapters/problems").text
    assert "Remove it" in page
    page = client.post(
        "/chapters/problems/misfiled/16/fix",
        data={"mode": "discard"},
        follow_redirects=True,
    ).text
    assert "unmonitored S01E02" in page, page[page.find("alert") :][:300]
    assert ("monitor", [102], False) in sonarr.calls
    assert not any(c[0] == "search" for c in sonarr.calls)


def test_a_finding_sonarr_changed_under_is_looked_at_again(app, client, monkeypatch):
    _show()
    sonarr = FakeSonarr(
        [
            _episode(1, 11),
            _episode(2, 12),
            _episode(3),
            _episode(4, 14),
            _episode(5, 15),
        ],
        [_imported(102, 12, "Show.S01E02.Volcano.1080p.WEB")],
        {12: {"id": 12, "path": "/tv/Show/S01E02.mkv", "quality": {}}},
    )
    monkeypatch.setattr("curatarr.services.client", lambda _kind: sonarr)
    monkeypatch.setattr(misfiled, "_transcript", _said({}))
    misfiled.sweep()
    assert misfiled.rows()
    # Fixed elsewhere meanwhile: E2's file is gone.
    sonarr._episodes[102].update(episodeFileId=0, hasFile=False)
    sonarr._imports = []
    answer = client.post(
        "/chapters/problems/misfiled/12/fix",
        data={"mode": "move"},
        follow_redirects=True,
    ).text
    assert "Looked again" in answer
    assert misfiled.rows() == []


class RenamingSonarr(FakeSonarr):
    """Offers a new name for file 12 until it's renamed, as Sonarr does."""

    works = True

    def rename_candidates(self, _series_id):
        if ("renamed", 12) in self.calls:
            return []
        return [{"episodeFileId": 12, "newPath": "Season 1/Show - S01E02 - Bakery.mkv"}]

    def command(self, name, wait_seconds=0, **fields):
        if name == "RenameFiles" and self.works:
            assert fields["files"] == [12]
            self.calls.append(("renamed", 12))
            self._files[12]["path"] = "/tv/Show/Season 1/Show - S01E02 - Bakery.mkv"
            return {"id": 1, "status": "completed"}
        return super().command(name, wait_seconds, **fields)


def _named_as_the_volcano(volcano_file=None):
    files = {12: {"id": 12, "path": "/tv/Show/Season 1/Show - S01E03 - Volcano.mkv"}}
    if volcano_file:
        files[volcano_file] = {"id": volcano_file, "path": "/tv/Show/S01E03.mkv"}
    return RenamingSonarr(
        [_episode(1), _episode(2, 12), _episode(3, volcano_file), _episode(4)],
        [],
        files,
    )


VOLCANO_TALK = "volcano geologists climb erupting lava molten sampling " * 5


def test_every_number_in_a_name():
    assert misfiled.name_codes("Show - S01E01-E02 - Two.mkv") == {"S01E01", "S01E02"}
    assert misfiled.name_codes("Show.S02E13-14.mkv") == {"S02E13", "S02E14"}
    assert misfiled.name_codes("[Group] Show - 03 [1080p].mkv") == set()


def test_a_file_named_as_an_episode_that_has_its_own_is_renamed(app, monkeypatch):
    """A recap refiled as a special retells the finale, so what's said in it
    fits the finale: the finale's own file is what settles it."""
    _show()
    sonarr = _named_as_the_volcano(volcano_file=13)
    monkeypatch.setattr("curatarr.services.client", lambda _kind: sonarr)
    monkeypatch.setattr(misfiled, "_transcript", _said({102: VOLCANO_TALK}))
    monkeypatch.setattr(autofix, "ON_BY_DEFAULT", True)
    assert misfiled.sweep() == 1
    assert sonarr.calls == [("renamed", 12)]
    assert misfiled.rows() == []
    misfiled.sweep(force=True)
    assert setting(misfiled.KEY)["findings"] == {}


def test_when_the_name_may_be_right_a_person_chooses(app, client, monkeypatch):
    _show()
    sonarr = _named_as_the_volcano()
    monkeypatch.setattr("curatarr.services.client", lambda _kind: sonarr)
    monkeypatch.setattr(misfiled, "_transcript", _said({102: VOLCANO_TALK}))
    monkeypatch.setattr(autofix, "ON_BY_DEFAULT", True)
    assert misfiled.sweep() == 0 and sonarr.calls == []
    page = client.get("/chapters/problems").text
    assert "Rename it to S01E02" in page and "Move it to S01E03" in page
    assert "named as another episode" in client.get("/").text
    client.post("/chapters/problems/misfiled/12/fix", data={"mode": "rename"})
    assert sonarr.calls == [("renamed", 12)]


def test_with_the_automatic_fix_off_it_is_listed_and_a_failure_shows(
    app, client, monkeypatch
):
    _show()
    sonarr = _named_as_the_volcano()
    sonarr.works = False
    monkeypatch.setattr("curatarr.services.client", lambda _kind: sonarr)
    monkeypatch.setattr(misfiled, "_transcript", _said({}))
    monkeypatch.setattr(autofix, "ON_BY_DEFAULT", False)
    assert misfiled.sweep() == 0
    client.post("/chapters/problems/misfiled/12/fix")
    assert (
        "Sonarr couldn&#39;t rename the file" in client.get("/chapters/problems").text
    )


def test_names_are_left_alone_when_sonarr_would_not_fix_them(app, monkeypatch):
    _show()
    sonarr = _named_as_the_volcano(volcano_file=13)
    sonarr.rename_candidates = lambda _series_id: []  # renaming is off in Sonarr
    assert misfiled._misnamed(sonarr, {}, {}) == ({}, 7)


def test_names_are_checked_a_few_shows_at_a_time(app, monkeypatch):
    looked = []
    sonarr = FakeSonarr([], [], {})
    sonarr.series = lambda: [{"id": n} for n in (1, 2, 3, 4)]
    monkeypatch.setattr(
        misfiled, "_misnamed_in", lambda _s, show, _f: looked.append(show["id"]) or {}
    )
    # The show with a finding first, then on from where the last look stopped.
    assert misfiled._misnamed(sonarr, {"after": 2, "shows": [4]}, {}) == ({}, 2)
    assert looked == [4, 3, 1, 2]
    monkeypatch.setattr(misfiled, "NAME_SECONDS", -1)
    looked.clear()
    assert misfiled._misnamed(sonarr, {"after": 2, "shows": [4]}, {}) == ({}, 2)
    assert looked == [4]
