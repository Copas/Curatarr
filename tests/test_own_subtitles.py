"""Curatarr's subtitle files get their names back after Sonarr renames them."""

from datetime import timedelta

from curatarr import db, own_subtitles
from curatarr.models import (
    ChapterState,
    Library,
    MediaIdentity,
    MediaPart,
    utcnow,
)
from curatarr.subtitles import digest


def _episodes(folder, *numbers):
    library = Library(jellyfin_library_id="tv", name="TV", media_type="tvshows")
    db.session.add(library)
    db.session.flush()
    media = MediaIdentity(
        library_id=library.id, media_type="series", title="Show", sonarr_id=7
    )
    db.session.add(media)
    db.session.flush()
    states = []
    for number in numbers:
        video = folder / f"Show - S01E0{number}.mkv"
        video.write_bytes(b"x")
        part = MediaPart(
            media_identity_id=media.id,
            kind="episode",
            season_number=1,
            episode_number=number,
            has_file=True,
            file_path=str(video),
        )
        db.session.add(part)
        db.session.flush()
        state = ChapterState(
            media_part_id=part.id,
            media_identity_id=media.id,
            job_state="idle",
            subtitle_status="generated",
            subtitle_fingerprint=digest(f"words of {number}"),
            subtitle_path=str(folder / f"Show - S01E0{number}.en.Curatarr.srt"),
        )
        db.session.add(state)
        states.append(state)
    db.session.commit()
    return media, states


def test_renamed_subtitles_get_their_names_back(app, tmp_path):
    _episodes(tmp_path, 1, 2, 3)
    (tmp_path / "Show - S01E01.Curatarr.en.srt").write_text("words of 1")
    # Both landed on episode 1: what's in them says whose they are.
    (tmp_path / "Show - S01E01.Curatarr - 2.en.srt").write_text("words of 2")
    # Changed by someone since: not Curatarr's any more.
    (tmp_path / "Show - S01E03.Curatarr.en.srt").write_text("edited by hand")
    assert own_subtitles.sweep() == 2
    assert (tmp_path / "Show - S01E01.en.Curatarr.srt").read_text() == "words of 1"
    assert (tmp_path / "Show - S01E02.en.Curatarr.srt").read_text() == "words of 2"
    assert (tmp_path / "Show - S01E03.Curatarr.en.srt").exists()
    # Then it rests a few hours.
    (tmp_path / "Show - S01E01.en.Curatarr.srt").rename(
        tmp_path / "Show - S01E01.Curatarr.en.srt"
    )
    assert own_subtitles.sweep() == 0
    assert own_subtitles.sweep(now=utcnow() + timedelta(hours=7)) == 1


def test_subtitles_follow_a_video_moved_to_another_folder(app, tmp_path):
    media, (state,) = _episodes(tmp_path, 1)
    specials = tmp_path / "Specials"
    specials.mkdir()
    left = tmp_path / "Show - S01E01.en.Curatarr.srt"
    left.write_text("words of 1")
    (tmp_path / "Show - S01E01.mkv").rename(specials / "Show - S00E01.mkv")
    db.session.get(MediaPart, state.media_part_id).file_path = str(
        specials / "Show - S00E01.mkv"
    )
    db.session.commit()
    assert own_subtitles.put_back_all(media.id) == 1
    target = specials / "Show - S00E01.en.Curatarr.srt"
    assert target.read_text() == "words of 1" and not left.exists()
    assert state.subtitle_path == str(target)


def test_another_videos_identical_subtitles_are_not_taken(app, tmp_path):
    media, _states = _episodes(tmp_path, 1)
    (tmp_path / "Show - S01E09.mkv").write_bytes(b"x")
    (tmp_path / "Show - S01E09.en.Curatarr.srt").write_text("words of 1")
    assert own_subtitles.put_back_all(media.id) == 0


def test_a_long_library_is_done_in_slices(app, tmp_path, monkeypatch):
    _episodes(tmp_path, 1, 2, 3)
    for n in (1, 2, 3):
        (tmp_path / f"Show - S01E0{n}.Curatarr.en.srt").write_text(f"words of {n}")
    monkeypatch.setattr(own_subtitles, "BATCH", 2)
    assert own_subtitles.sweep() == 2
    assert own_subtitles.sweep() == 1
