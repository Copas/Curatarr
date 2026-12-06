"""The media share's read speed, measured while someone watches."""

import random

from curatarr import db, share_speed
from curatarr.adaptive import Controller, Reading
from curatarr.models import Library, MediaIdentity, MediaPart


def test_what_the_streams_need_comes_from_their_bitrates():
    sessions = [
        {"NowPlayingItem": {"Bitrate": 16_000_000}},
        {
            "NowPlayingItem": {
                "MediaStreams": [
                    {"Type": "Video", "BitRate": 9_360_000},
                    {"Type": "Audio", "BitRate": 640_000},
                    {"Type": "Subtitle", "BitRate": 99_000_000},
                ]
            }
        },
        {"NowPlayingItem": {}},  # unknown: counted generously
    ]
    assert share_speed.need_mbps(sessions) == (16 + 10 + 20) / 8


def test_slow_means_under_a_few_times_what_is_needed_with_a_floor():
    assert share_speed.slow(12, need=5)  # under 4 x 5
    assert not share_speed.slow(25, need=5)
    assert share_speed.slow(30, need=5, paused=True)  # resuming needs 8 x 5
    assert share_speed.slow(6, need=0.5)  # under the floor
    assert not share_speed.slow(None, need=5)  # couldn't measure: no say


def test_a_real_file_is_read_and_timed(tmp_path):
    path = tmp_path / "film.mkv"
    path.write_bytes(random.randbytes(share_speed.PROBE_BYTES * 3))
    assert share_speed.probe(str(path)) > 0
    small = tmp_path / "tiny.mkv"
    small.write_bytes(b"x" * 1000)
    assert share_speed.probe(str(small)) is None
    assert share_speed.probe(str(tmp_path / "gone.mkv")) is None


def test_the_file_being_played_is_found_from_jellyfins_item(app, tmp_path):
    path = tmp_path / "Film.mkv"
    path.write_bytes(b"x")
    with app.app_context():
        library = Library(jellyfin_library_id="lib", name="Movies", media_type="movies")
        db.session.add(library)
        db.session.flush()
        media = MediaIdentity(
            library_id=library.id,
            media_type="movie",
            title="Film",
            jellyfin_id="a" * 32,
        )
        db.session.add(media)
        db.session.flush()
        db.session.add(
            MediaPart(
                media_identity_id=media.id,
                kind="movie_file",
                has_file=True,
                file_path=str(path),
            )
        )
        db.session.commit()
        dashed = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
        sessions = [
            {"NowPlayingItem": {"Id": "unknown"}},
            {"NowPlayingItem": {"Id": dashed, "Name": "Film"}},
        ]
        assert share_speed.playing_file(sessions) == (str(path), "Film")
        assert share_speed.playing_file([{"NowPlayingItem": {"Id": "x"}}]) is None


def decide(controller, reading, *, now, running=2):
    return controller.decide(reading, most=4, running=running, waiting=True, now=now)


def test_a_slow_share_holds_then_pauses_and_resumes_when_it_recovers():
    c = Controller(limit=2)
    slow = Reading(
        cpu=0.1, gpu=0.0, viewers=1, transcodes=0, share=3, need=1.2, share_slow=True
    )
    held = decide(c, slow, now=100)
    assert not held.suspend and held.limit == 2  # nothing new; a spike isn't enough
    assert decide(c, slow, now=135).suspend  # it lasted
    fine = Reading(cpu=0.1, gpu=0.0, viewers=1, transcodes=0, share=150, need=1.2)
    assert decide(c, slow, now=300).suspend  # still slow, past the minimum
    assert not decide(c, fine, now=310).suspend
    # Nobody watching: a slow share doesn't hold anything back.
    idle = Reading(cpu=0.1, gpu=0.0, viewers=0, transcodes=0, share_slow=True)
    assert decide(Controller(limit=1), idle, now=100, running=1).limit == 2
