"""Finding the disk each library is on (lifecycle._find_disk), and the
Cleanup settings that show it."""

import pytest

from curatarr import db
from curatarr.integrations import IntegrationError
from curatarr.lifecycle import _pressure_groups, disks_found, evaluate_retention
from curatarr.models import Library, MediaIdentity, MediaPart, PurgeCandidate, utcnow
from curatarr.services import set_setting, setting

DISKS = [
    {"path": "/", "totalSpace": 500, "freeSpace": 1},
    {"path": "/media/one", "totalSpace": 1000, "freeSpace": 100},
    {"path": "/media/two", "totalSpace": 2000, "freeSpace": 1900},
]


class Arr:
    def __init__(self, *roots, disks=DISKS):
        self.roots = [r if isinstance(r, dict) else {"path": r} for r in roots]
        self.disks = disks

    def diskspace(self):
        return self.disks

    def root_folders(self):
        return self.roots

    def queue(self):
        return {"records": []}


@pytest.fixture
def arrs(app, monkeypatch):
    found = {}

    def client(kind):
        if kind not in found:
            raise IntegrationError("not connected")
        return found[kind]

    monkeypatch.setattr("curatarr.lifecycle.client", client)
    with app.app_context():
        yield found


def library(name, *files, media_type="movies"):
    row = Library(jellyfin_library_id=name, name=name, media_type=media_type)
    db.session.add(row)
    db.session.flush()
    for number, path in enumerate(files, 1):
        media = MediaIdentity(
            library_id=row.id,
            media_type="series" if media_type == "tv" else "movie",
            title=f"{name} {number}",
            jellyfin_id=f"{name}-{number}",
            radarr_id=number if media_type == "movies" else None,
            sonarr_id=number if media_type == "tv" else None,
            added_at=utcnow().replace(year=2020),
        )
        db.session.add(media)
        db.session.flush()
        db.session.add(
            MediaPart(
                media_identity_id=media.id,
                kind="movie_file",
                has_file=True,
                size_bytes=60,
                file_path=path,
            )
        )
    db.session.commit()
    return row


def test_each_library_is_measured_on_its_own_disk(arrs):
    arrs["radarr"] = Arr("/media/one/Films")
    arrs["sonarr"] = Arr("/media/two/Shows")
    library("Films", "/media/one/Films/A/a.mkv")
    library("Shows", "/media/two/Shows/B/b.mkv", media_type="tv")
    assert disks_found() == (
        [
            {"libraries": ["Films"], "total": 1000, "free": 100},
            {"libraries": ["Shows"], "total": 2000, "free": 1900},
        ],
        [],
    )


def test_cleanup_works_without_a_path_and_only_on_the_full_disk(arrs):
    arrs["radarr"] = Arr("/media/one/Films", "/media/two/Classics")
    library("Films", *[f"/media/one/Films/{n}/f.mkv" for n in range(4)])
    library("Classics", "/media/two/Classics/C/c.mkv")
    assert evaluate_retention() == 0  # not turned on
    set_setting("global_policy", {"free_space_enabled": True})
    db.session.commit()
    # 100 of 1000 free, 15% wanted: one 60-byte film, off the full disk only.
    assert evaluate_retention() == 1
    assert db.session.query(PurgeCandidate).one().media.library.name == "Films"


def test_libraries_on_one_disk_share_it(arrs):
    arrs["radarr"] = Arr("/media/one/Films", "/media/one/Classics")
    library("Films", "/media/one/Films/A/a.mkv")
    library("Classics", "/media/one/Classics/C/c.mkv")
    set_setting("global_policy", {"free_space_enabled": True})
    groups, _ = _pressure_groups(utcnow(), {"radarr": set(), "sonarr": set()})
    assert [g["libraries"] for g in groups.values()] == [["Classics", "Films"]]


@pytest.mark.parametrize(
    ("roots", "files", "why"),
    [
        (
            ["/media/one/Films", "/media/two/Films"],
            ["/media/one/Films/A/a.mkv", "/media/two/Films/B/b.mkv"],
            "more than one disk",
        ),
        (["/media/one/Films"], ["/elsewhere/A/a.mkv"], "aren't in any"),
        # A neighbour with a longer name isn't the folder.
        (["/media/one/Films"], ["/media/one/Films 2/A/a.mkv"], "aren't in any"),
        # Only "/" holds it: a share Radarr leaves out, not the system disk.
        (["/mnt/not-here/Films"], ["/mnt/not-here/Films/A/a.mkv"], "can measure"),
        (
            [{"path": "/media/one/Films", "accessible": False}],
            ["/media/one/Films/A/a.mkv"],
            "can measure",
        ),
        ([], ["/media/one/Films/A/a.mkv"], "no folder"),
        # Nothing known about the files, and the folders disagree.
        (["/media/one/Films", "/media/two/Films"], [None], "more than one disk"),
    ],
)
def test_an_uncertain_disk_is_never_cleaned(arrs, roots, files, why):
    arrs["radarr"] = Arr(*roots)
    library("Films", *files)
    set_setting("global_policy", {"free_space_enabled": True, "low_free_percent": 99})
    db.session.commit()
    disks, unknown = disks_found()
    assert disks == [] and unknown[0][0] == "Films" and why in unknown[0][1]
    assert evaluate_retention() == 0


@pytest.mark.parametrize("roots", [None, {"path": "/media/one"}, ["/media/one"]])
def test_a_wrong_answer_about_folders_is_no_disk(arrs, roots):
    arrs["radarr"] = Arr()
    arrs["radarr"].roots = roots
    library("Films", "/media/one/Films/A/a.mkv")
    assert "didn't say" in disks_found()[1][0][1]


def test_an_app_that_doesnt_answer_is_no_disk(arrs):
    library("Films", "/media/one/Films/A/a.mkv")
    assert disks_found() == ([], [("Films", "Radarr didn't say what its disks are.")])


def test_windows_folders_are_matched_whatever_the_slashes(arrs):
    arrs["radarr"] = Arr(
        r"D:\Media\Films", disks=[{"path": "d:/", "totalSpace": 9, "freeSpace": 3}]
    )
    library("Films", "D:/media/films/A/a.mkv")
    assert disks_found()[0] == [{"libraries": ["Films"], "total": 9, "free": 3}]


def test_a_typed_path_still_decides(arrs):
    arrs["radarr"] = Arr("/media/one/Films")
    library("Films", "/media/one/Films/A/a.mkv")
    set_setting("global_policy", {"disk_path": "/media/two"})
    assert disks_found()[0][0]["total"] == 2000


def test_the_settings_page_says_what_was_found(arrs, client):
    arrs["radarr"] = Arr("/media/one/Films")
    films = library("Films", "/media/one/Films/A/a.mkv")
    library("Shows", "/media/two/Shows/B/b.mkv", media_type="tv")
    page = client.get("/rules/retention").text
    assert 'data-url="/rules/retention/disks"' in page
    part = client.get("/rules/retention/disks").text
    assert "Films: " in part and " free of " in part
    assert "Shows: no disk found" in part and "say what its disks are" in part
    one = client.get(f"/rules/retention/disks?scope={films.id}").text
    assert "Films: " in one and "Shows" not in one
    assert client.get("/rules/retention/disks?scope=nope").status_code == 404


def test_it_can_be_turned_on_with_nothing_typed(app, client):
    client.post("/rules/retention", data={"free_space_enabled": "true"})
    assert setting("global_policy") == {"free_space_enabled": True}


def test_a_refused_save_keeps_what_was_typed(app, client):
    page = client.post(
        "/rules/retention",
        data={
            "free_space_enabled": "true",
            "low_free_percent": "5",
            "critical_free_percent": "9",
            "notice_days": "21",
            "high_water_bytes": "7.5",
            "high_water_bytes_unit": "GB",
            "review_mode": "automatic",
        },
    ).text
    assert "Not saved. Critical free-space threshold" in page
    for kept in (
        'name="low_free_percent" value="5"',
        'name="critical_free_percent" value="9"',
        'name="notice_days" value="21"',
        'name="high_water_bytes" value="7.5"',
        "<option selected>GB</option>",
    ):
        assert kept in page
    mode = page.split('name="review_mode"')[1].split("</select>")[0]
    assert '<option value="automatic" selected>' in mode
    assert setting("global_policy", {}) == {}
