from datetime import timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from curatarr import credits
from curatarr.enrichment import CREDITS_RULE, _place_credits, undo_marker


def test_lettering_is_thin_bright_strokes_in_lines():
    pic = np.zeros((credits.TEXT_H, credits.TEXT_W), np.uint8)
    for row in range(100, 110):  # a line of lettering: one-pixel strokes
        pic[row, 40:440:4] = 230
    assert credits.text_score(pic) > credits.TEXT
    assert credits.text_score(np.full_like(pic, 230)) == 0  # a bright picture
    blob = np.zeros_like(pic)
    blob[50:200, 50:300] = 230  # a big bright shape: edges, no strokes
    assert credits.text_score(blob) < credits.TEXT


def test_the_credits_are_the_last_stretch_of_lettering_to_the_end():
    scores = [0] * 100 + [900] * 20 + [0] * 100 + [900] * 30 + [0] * 3 + [900] * 20
    start = 1000.0
    duration = start + len(scores)
    assert credits.last_run(scores, start, duration) == start + 220
    # a caption or two before isn't credits; a stretch that stops long before
    # the end isn't either
    assert credits.last_run([900] * 5 + [0] * 100, start, start + 105) is None
    assert credits.last_run([900] * 30 + [0] * 100, start, start + 130) is None


def test_credits_in_parts_join_across_a_short_dark_spell():
    # the original credits, a logo on black for 8 s, then the dubbing credits
    scores = [0] * 60 + [900] * 80 + [0] * 8 + [900] * 90
    start = 1000.0
    duration = start + len(scores)
    assert credits.last_run(scores, start, duration) == start + 148  # no brightness
    dark = [120.0] * 60 + [3.0] * 80 + [1, 1, 50, 2, 0, 1, 1, 2] + [3.0] * 90
    assert credits.last_run(scores, start, duration, dark) == start + 60
    # …but not across a scene from the show, nor a long spell of black
    scene = dark[:140] + [90.0] * 8 + dark[148:]
    assert credits.last_run(scores, start, duration, scene) == start + 148
    scores = [0] * 60 + [900] * 80 + [0] * 20 + [900] * 90
    dark = [3.0] * len(scores)
    assert credits.last_run(scores, start, start + len(scores), dark) == start + 160


def test_a_start_moves_back_to_the_fade_before_it():
    found = [(96.0, "cut"), (97.4, "black"), (99.5, "cut")]
    assert credits.snap(100.0, found) == (97.4, "black")
    assert credits.snap(100.0, [(99.5, "cut"), (95.0, "cut")]) == (99.5, "cut")
    assert credits.snap(100.0, [(80.0, "black")]) == (100.0, "")


def test_breaks_are_found_in_the_picture():
    pics = np.full((30, credits.BREAK_H, credits.BREAK_W), 120, np.uint8)
    pics[10:15] = 0  # a fade to black at 1 s
    pics[20:] = 20  # a hard cut to a darker shot at 2 s
    assert credits.find_breaks(pics, 50.0) == [
        (51.0, "black"),
        (51.5, "cut"),
        (52.0, "cut"),
    ]


def test_runs_of_black_are_measured():
    pics = np.full((40, credits.BREAK_H, credits.BREAK_W), 90, np.uint8)
    pics[5:8] = 4  # a short flash of black
    pics[20:35] = 15  # a dim fade: black at a looser level only
    assert credits.blacks(pics, 10.0) == [(10.5, 0.3)]
    assert credits.blacks(pics, 10.0, level=20) == [(10.5, 0.3), (12.0, 1.5)]


def test_the_earlier_start_wins(monkeypatch):
    monkeypatch.setattr(credits, "snapped", lambda _path, t: (t - 2, "black"))
    monkeypatch.setattr(credits, "lettering_start", lambda _path, _d: 2400.0)
    monkeypatch.setattr(credits, "starts_later", lambda *_a: False)
    found = credits.credits_start("file", 2500.0, guess=2410.0)
    assert found.start == 2398.0 and "lettering" in found.how
    found = credits.credits_start("file", 2500.0, guess=2390.0)
    assert found.start == 2388.0 and "the marker there" in found.how


class FakePlugin:
    def __init__(self):
        self.added, self.hidden, self.restored = [], [], []

    def add(self, item_id, kind, start, end):
        self.added.append((kind, start, end))
        return f"ours-{len(self.added)}"

    def hide(self, item_id, segment_id):
        self.hidden.append(segment_id)

    def restore(self, item_id, segment_id):
        self.restored.append(segment_id)


def _ep(duration=2600.0, rule=None, speech=(), heard=None):
    return SimpleNamespace(
        info=SimpleNamespace(duration=duration, path="file"),
        state=SimpleNamespace(id="state", credits_rule=rule),
        span=lambda a, b: [s for s in speech if a <= s.start < b],
        others=list,
        shared_credits=lambda: heard,
    )


def test_intro_skippers_late_credits_are_replaced(monkeypatch):
    monkeypatch.setattr(
        credits,
        "credits_start",
        lambda _p, _d, guess: credits.Found(
            guess - 3, "Intro Skipper's, moved to a black"
        ),
    )
    plugin, hidden = FakePlugin(), []
    segment = {"Id": "theirs", "Start": 2553.0, "End": 2600.0, "Source": "Chromaprint"}
    assert _place_credits(_ep(), plugin, "item", [segment], hidden) == "credits moved"
    assert plugin.added == [("Credits", 2550.0, 2600.0)]
    assert plugin.hidden == ["theirs"]
    assert hidden[0]["replaced_by"] == "ours-1" and hidden[0]["new_start"] == 2550.0
    # checked again by the same rules: Curatarr's marker is already there
    current = _ep(rule=CREDITS_RULE)
    assert _place_credits(current, FakePlugin(), "item", [], hidden) is None
    # by older rules: what was there is put back and placed again
    again = FakePlugin()
    assert _place_credits(_ep(rule=1), again, "item", [], hidden) == "credits moved"
    assert again.hidden == ["ours-1", "theirs"] and again.restored == ["theirs"]
    assert again.added == [("Credits", 2550.0, 2600.0)]
    assert len(hidden) == 1 and hidden[0]["placed"]


def test_credits_intro_skipper_missed_are_added_and_can_be_removed(app, monkeypatch):
    monkeypatch.setattr(
        credits,
        "credits_start",
        lambda _p, _d, guess: credits.Found(2560.0, "credit lettering"),
    )
    plugin, hidden = FakePlugin(), []
    assert _place_credits(_ep(), plugin, "item", [], hidden) == "credits added"
    assert plugin.added == [("Credits", 2560.0, 2600.0)]
    assert hidden[0]["added"] and hidden[0]["id"] == "ours-1"

    monkeypatch.setattr("curatarr.enrichment.client", lambda _kind: None)
    monkeypatch.setattr("curatarr.integrations.IntroSkipper", lambda _j: plugin)
    monkeypatch.setattr("curatarr.enrichment.jellyfin_item_id", lambda *_a: "item")
    monkeypatch.setattr("curatarr.enrichment.audit", lambda *_a, **_k: None)
    monkeypatch.setattr("curatarr.enrichment._part_label", lambda _p: "S01E01")
    state = SimpleNamespace(
        id="state",
        part=None,
        media=SimpleNamespace(id="m"),
        markers_hidden=list(hidden),
    )
    assert "Removed" in undo_marker(state, "hidden", "ours-1")
    assert plugin.hidden == ["ours-1"] and plugin.restored == []
    assert state.markers_hidden is None


def test_credits_are_left_alone_when_unsure(monkeypatch):
    plugin = FakePlugin()
    segment = {"Id": "theirs", "Start": 2553.0, "End": 2600.0}
    for found in (
        None,
        credits.Found(2552.5, "same place"),  # under a second away
        credits.Found(2300.0, "far earlier"),  # more than 3 minutes earlier
        credits.Found(1000.0, "mid-episode"),
    ):
        monkeypatch.setattr(credits, "credits_start", lambda _p, _d, _g, f=found: f)
        assert _place_credits(_ep(), plugin, "item", [segment], []) is None
    # two credits markers near the end: the other checks' business
    late = {"Id": "other", "Start": 2580.0, "End": 2600.0}
    assert _place_credits(_ep(), plugin, "item", [segment, late], []) is None
    assert plugin.added == []


def test_episodes_checked_under_older_rules_are_checked_again(app, monkeypatch):
    from datetime import timedelta

    from curatarr import db, enrichment, up_next
    from curatarr.models import ChapterState, Library, MediaIdentity, MediaPart, utcnow

    monkeypatch.setattr(up_next, "part_ids", lambda users=None: [])
    library = Library(jellyfin_library_id="tv", name="TV", media_type="tv")
    db.session.add(library)
    db.session.flush()
    show = MediaIdentity(library_id=library.id, media_type="series", title="Show")
    db.session.add(show)
    db.session.flush()
    states = []
    for number in (1, 2):
        part = MediaPart(
            media_identity_id=show.id,
            kind="episode",
            season_number=1,
            episode_number=number,
            has_file=True,
            file_path=f"/tv/Show/S01E0{number}.mkv",
        )
        db.session.add(part)
        db.session.flush()
        state = ChapterState(media_part_id=part.id, media_identity_id=show.id)
        state.job_state = "idle"
        state.markers_checked_at = utcnow() - timedelta(days=number)
        db.session.add(state)
        states.append(state)
    db.session.commit()
    monkeypatch.setattr(enrichment, "RECHECK_QUEUED", 1)
    busy = ChapterState(media_part_id="busy", media_identity_id=show.id)
    busy.job_state, busy.requested_action = "queued", "auto"
    db.session.add(busy)
    db.session.commit()
    # chapter work waiting doesn't hold them back: a few kept queued…
    assert enrichment.recheck_credits() == 1
    assert states[1].requested_action == "recap"  # …longest-checked first
    assert states[1].markers_checked_at is None
    assert enrichment.recheck_credits() == 0  # …and no more while that waits
    monkeypatch.setattr(
        up_next, "part_ids", lambda users=None: [states[0].media_part_id]
    )
    assert enrichment.recheck_credits() == 1  # about to be watched: straight away
    db.session.delete(busy)
    for state in states:
        state.job_state, state.credits_rule = "idle", enrichment.CREDITS_RULE
        state.intro_rule = enrichment.INTRO_RULE
        state.markers_checked_at = state.recap_checked_at = utcnow()
        state.requested_at = None  # some hours later
    db.session.commit()
    assert enrichment.recheck_credits() == 0  # checked the current way
    # a recap found by older rules: only the recap is checked again
    states[0].recap_source, states[0].recap_rule = "earlier episodes", 1
    states[1].recap_source = "no opener"  # no transcript to look in: left alone
    db.session.commit()
    assert enrichment.recheck_credits() == 1
    assert states[0].recap_checked_at is None
    assert states[0].markers_checked_at is not None
    states[0].job_state, states[0].recap_rule = "idle", enrichment.RECAP_RULE
    db.session.commit()
    assert enrichment.recheck_credits() == 0
    # None found by older rules, with a saved transcript: a montage nobody
    # announces may be there (recaps.find_montage), so it's looked at again.
    states[1].transcript_key = "saved"
    db.session.commit()
    assert enrichment.recheck_credits() == 1
    assert states[1].recap_checked_at is None
    assert states[1].markers_checked_at is not None
    # No preview found by older rules: a bare "Next time…" may be there
    # (markers.bare_opener). Only with a saved transcript, and only the preview.
    for state in states:
        state.job_state, state.recap_rule = "idle", enrichment.RECAP_RULE
        state.recap_checked_at = state.preview_checked_at = utcnow()
        state.preview_source, state.requested_at = "no opener", None
    db.session.commit()
    assert enrichment.recheck_credits() == 1
    assert states[1].preview_checked_at is None
    assert states[1].recap_checked_at is not None
    assert states[0].preview_checked_at is not None  # nothing saved to look in
    states[1].job_state, states[1].requested_at = "idle", None
    states[1].preview_rule = enrichment.PREVIEW_RULE
    db.session.commit()
    assert enrichment.recheck_credits() == 0


def test_a_marker_already_gone_counts_as_hidden():
    from curatarr.integrations import IntegrationError, IntroSkipper

    class Jellyfin:
        def request(self, method, path, **_kwargs):
            raise IntegrationError("not found", status_code=404)

    IntroSkipper(Jellyfin()).hide("item", "segment")  # no error: nothing to undo

    class Down:
        def request(self, method, path, **_kwargs):
            raise IntegrationError("unavailable", status_code=503)

    with pytest.raises(IntegrationError):
        IntroSkipper(Down()).hide("item", "segment")


def test_an_episode_that_cant_be_rechecked_doesnt_hold_up_the_rest(app, monkeypatch):
    """The second half of a two-episode file has no Jellyfin item: it used to
    stay on the old rules and be picked every cycle, and while anything was
    up next the rest of the library wasn't rechecked at all."""
    from curatarr import db, enrichment, up_next
    from curatarr.models import ChapterState, Library, MediaIdentity, MediaPart, utcnow

    library = Library(jellyfin_library_id="tv", name="TV", media_type="tv")
    db.session.add(library)
    db.session.flush()
    show = MediaIdentity(library_id=library.id, media_type="series", title="Show")
    db.session.add(show)
    db.session.flush()
    states = []
    for number in (1, 2, 3):
        part = MediaPart(
            media_identity_id=show.id,
            kind="episode",
            season_number=1,
            episode_number=number,
            has_file=True,
        )
        db.session.add(part)
        db.session.flush()
        state = ChapterState(media_part_id=part.id, media_identity_id=show.id)
        state.job_state = "idle"
        state.markers_checked_at = utcnow() - timedelta(days=number)
        db.session.add(state)
        states.append(state)
    db.session.commit()
    monkeypatch.setattr(enrichment, "RECHECK_QUEUED", 2)
    monkeypatch.setattr(
        up_next, "part_ids", lambda users=None: [states[0].media_part_id]
    )
    # up next, and the oldest of the rest beside it
    assert enrichment.recheck_credits() == 2
    assert {s.requested_action for s in states[::2]} == {"recap"}
    # the up-next one comes back unchanged (no Jellyfin item): not again soon
    states[0].job_state, states[0].requested_action = "idle", None
    states[2].job_state, states[2].requested_action = "idle", None
    db.session.commit()
    assert enrichment.recheck_credits() == 1  # …so the remaining one gets a turn
    assert states[1].requested_action == "recap"
    assert states[0].requested_action is None


def test_no_jellyfin_item_counts_as_checked(app):
    from types import SimpleNamespace

    from curatarr import enrichment

    state = SimpleNamespace(intro_rule=None)
    ep = SimpleNamespace(
        state=state,
        part=SimpleNamespace(jellyfin_id=None, kind="episode"),
        media=SimpleNamespace(jellyfin_id="show"),
    )
    assert enrichment._check_markers(ep) == "markers: no Jellyfin item"
    assert state.intro_rule == enrichment.INTRO_RULE


def test_a_name_card_on_black_counts_as_credits():
    pic = np.zeros((credits.TEXT_H, credits.TEXT_W), np.uint8)
    for row in range(130, 136):  # one small name, centred
        pic[row, 190:290:4] = 230
    assert credits.text_score(pic) < credits.TEXT  # too few letters alone…
    assert credits.credit_score(pic) == credits.TEXT  # …but black all round
    scene = pic.copy()
    scene[:, :] = np.maximum(scene, 40)  # the same strokes in a dim scene
    scene[130:136, 190:290:4] = 230
    assert credits.credit_score(scene) < credits.TEXT
    assert credits.credit_score(np.zeros_like(pic)) == 0  # plain black


def test_recaps_intro_skipper_guessed_again_are_hidden_again(monkeypatch):
    from curatarr import enrichment
    from curatarr.chapters import Segment

    marked = []

    def mark(state, part, media, kind, *, clear_guesses=False):
        marked.append((kind, clear_guesses))
        if clear_guesses:
            state.markers_hidden = [*(state.markers_hidden or []), {"id": "new"}]

    monkeypatch.setattr(enrichment, "_mark_segment", mark)

    def episode(source, said=None, end=None):
        state = SimpleNamespace(recap_source=source, recap_end=end, markers_hidden=None)
        return SimpleNamespace(
            state=state,
            part=None,
            media=None,
            span=lambda *_a, **_k: said,
        )

    cold_open = [Segment(0, 5, "Who took the last donut?")]
    previously = [Segment(0, 3, "Previously on Show...")]
    # no "previously on": the plugin's new guess goes
    ep = episode("no opener")
    assert enrichment._settle_recap_guesses(ep) == "1 guessed recap hidden"
    assert marked[-1] == ("Recap", True)
    # recorded by a chapter job as none: the saved transcript decides
    ep = episode("none", said=cold_open)
    assert enrichment._settle_recap_guesses(ep)
    assert ep.state.recap_source == "no opener"
    marked.clear()
    assert enrichment._settle_recap_guesses(episode("none", said=previously)) is None
    assert enrichment._settle_recap_guesses(episode("none", said=None)) is None
    assert enrichment._settle_recap_guesses(episode("unclear:3")) is None
    assert marked == []
    # Curatarr's own recap: put back in place of any guess
    assert enrichment._settle_recap_guesses(episode("closing line", end=80.0)) is None
    assert marked == [("Recap", False)]


def test_credits_pictures_are_not_read_again_for_an_intro_recheck(app, monkeypatch):
    from types import SimpleNamespace

    from curatarr import enrichment, integrations

    class Plugin:
        def __init__(self, _client):
            pass

        def segments(self, _item_id):
            return []

    read = []
    monkeypatch.setattr(enrichment, "jellyfin_item_id", lambda _p, _m: "item")
    monkeypatch.setattr(enrichment, "client", lambda _name: None)
    monkeypatch.setattr(integrations, "IntroSkipper", Plugin)
    monkeypatch.setattr(
        enrichment, "_place_credits", lambda *_a: read.append(1) or "credits added"
    )
    monkeypatch.setattr(enrichment, "_place_intro", lambda *_a: None)
    monkeypatch.setattr(enrichment, "_settle_recap_guesses", lambda _ep: None)

    def episode(credits_rule):
        state = SimpleNamespace(
            id="state",
            markers_hidden=None,
            preview_start=None,
            preview_end=None,
            credits_rule=credits_rule,
            intro_rule=1,
        )
        return SimpleNamespace(
            state=state,
            part=None,
            media=None,
            info=SimpleNamespace(duration=2600.0),
            span=lambda a, b: [],
        )

    # only the intro rules changed: the credits' half minute of pictures is
    # skipped…
    assert enrichment._check_markers(episode(enrichment.CREDITS_RULE)) == "markers: ok"
    assert read == []
    # …but read when the credits rules changed, or it was never checked
    ep = episode(None)
    assert enrichment._check_markers(ep) == "markers: credits added"
    assert read == [1] and ep.state.credits_rule == enrichment.CREDITS_RULE
    # a new copy of the file has its credits looked for again
    enrichment._forget_old_file(ep.state)
    assert ep.state.credits_rule is None


def test_a_marker_curatarr_placed_that_jellyfin_no_longer_shows_is_placed_again():
    """A redo that gave up hid Curatarr's marker and couldn't put Intro
    Skipper's back: the episode shows neither, so it's placed again."""
    from curatarr.enrichment import _lost_markers

    hidden = [
        {"id": "is-intro", "type": "Introduction", "placed": True, "replaced_by": "ours-1"},
        {"id": "ours-2", "type": "Credits", "placed": True, "added": True},
    ]  # fmt: skip
    showing = [
        {"Id": "ours-1", "Type": "Introduction", "Source": "User"},
        {"Id": "ours-2", "Type": "Credits", "Source": "User"},
    ]
    assert _lost_markers(hidden, showing) == (False, False)
    assert _lost_markers(hidden, showing[1:]) == (True, False)
    suppressed = [{**showing[0]}, {**showing[1], "Suppressed": True}]
    assert _lost_markers(hidden, suppressed) == (False, True)
    assert _lost_markers(None, []) == (False, False)


def test_an_episode_about_to_be_watched_isnt_left_resting(app, monkeypatch):
    """FROM S4E8 and E9 were checked again for one rule in the evening; under
    the next rule they sat out the six-hour rest while being watched. Up
    next, the rest is a quarter of an hour."""
    from datetime import timedelta

    from curatarr import db, enrichment, up_next
    from curatarr.models import ChapterState, Library, MediaIdentity, MediaPart, utcnow

    library = Library(jellyfin_library_id="tv", name="TV", media_type="tv")
    db.session.add(library)
    db.session.flush()
    show = MediaIdentity(library_id=library.id, media_type="series", title="Show")
    db.session.add(show)
    db.session.flush()
    states = []
    for number in (8, 9):
        part = MediaPart(
            media_identity_id=show.id, kind="episode", season_number=4,
            episode_number=number, has_file=True, file_path=f"/tv/Show/S04E0{number}.mkv",
        )  # fmt: skip
        db.session.add(part)
        db.session.flush()
        state = ChapterState(media_part_id=part.id, media_identity_id=show.id)
        state.job_state = "idle"
        state.markers_checked_at = utcnow()
        state.credits_rule, state.intro_rule = (
            enrichment.CREDITS_RULE,
            enrichment.INTRO_RULE,
        )
        state.recap_source, state.recap_rule = (
            "earlier episodes",
            enrichment.RECAP_RULE - 1,
        )
        state.requested_at = utcnow() - timedelta(hours=2)  # an earlier rule's recheck
        db.session.add(state)
        states.append(state)
    db.session.commit()
    monkeypatch.setattr(enrichment, "RECHECK_QUEUED", 0)  # the library waits
    monkeypatch.setattr(up_next, "part_ids", lambda users=None: [])
    assert enrichment.recheck_credits() == 0  # resting
    monkeypatch.setattr(
        up_next, "part_ids", lambda users=None: [states[1].media_part_id]
    )
    assert enrichment.recheck_credits() == 1  # up next: not left resting
    assert states[1].requested_action == "recap" and states[0].requested_action is None


def test_redoing_credits_frees_the_database_before_reading_the_pictures(
    app, monkeypatch
):
    """Hiding the old marker started a write that was held while the credits'
    pictures were read (a minute or more): every other job waited on it."""
    from conftest import database_free

    from curatarr import db
    from curatarr.models import MediaSegment
    from curatarr.segments import SegmentStore

    for sid, start, hidden_now in (("ours-1", 2550.0, False), ("theirs", 2553.0, True)):
        db.session.add(
            MediaSegment(
                id=sid,
                item_id="item",
                kind="Credits",
                start=start,
                end=2600.0,
                hidden=hidden_now,
            )
        )
    db.session.commit()
    free = []

    def reading(_p, _d, guess):
        free.append(database_free(app))
        return credits.Found(guess - 3, "moved to a black")

    monkeypatch.setattr(credits, "credits_start", reading)
    hidden = [
        {"id": "theirs", "type": "Credits", "start": 2553.0, "end": 2600.0}
        | {"replaced_by": "ours-1", "placed": True}
    ]
    store = SegmentStore(forward=False)
    assert _place_credits(_ep(rule=1), store, "item", [], hidden) == "credits moved"
    assert free == [True]
    db.session.commit()
    assert db.session.get(MediaSegment, "ours-1").hidden


def test_stretches_of_credits_on_screen_are_found():
    # credits beside the show's pictures: lettering, 8 s without, lettering;
    # then a scene of 30 s and a last card
    scores = [900] * 10 + [0] * 8 + [900] * 10 + [0] * 30 + [900] * 5
    assert credits.spans(scores, 100.0) == [(98.0, 130.0), (156.0, 165.0)]


def test_talking_heard_while_credits_are_on_screen_is_a_song():
    from curatarr import markers

    def line(t, text="a line long enough to count as talking here"):
        return SimpleNamespace(start=t, end=t + 5.0, text=text)

    segment = {"Id": "theirs", "Start": 1418.0, "End": 1595.0}
    lyrics = [line(1420.0 + 6 * i) for i in range(29)]  # sung to the end
    speech = lambda a, b: [s for s in lyrics if a <= s.start < b]
    hide = markers.talk_in_credits([segment], speech)
    assert hide and hide[0][1] is None  # heard as talking to the end
    on_screen = [(1416.0, 1597.0)]
    assert markers.talk_in_credits([segment], speech, None, on_screen) == []
    # a scene before the credits text still moves the start past it
    scene = [line(1420.0 + 6 * i) for i in range(6)] + lyrics[8:]
    speech = lambda a, b: [s for s in scene if a <= s.start < b]
    found = markers.talk_in_credits([segment], speech, None, [(1466.0, 1597.0)])
    assert found and found[0][1] == 1456.0  # the last line spoken, and a second


def test_credits_hidden_for_talking_are_put_back_to_check_again():
    from curatarr.enrichment import _reset_credits, _talk_hidden

    talk = {
        "id": "theirs",
        "type": "Credits",
        "start": 1418.5,
        "end": 1594.8,
        "reason": "dialogue runs to the end, so there are no credits",
    }
    intro = {"id": "intro", "type": "Introduction", "placed": True}
    added = {"id": "ours-1", "type": "Credits", "added": True, "placed": True}
    state = SimpleNamespace(markers_hidden=[talk, intro, added])
    assert _talk_hidden(state.markers_hidden)
    assert not _talk_hidden([intro, added])

    class Plugin(FakePlugin):
        def segments(self, _item_id):
            return [{"Id": "theirs", "Type": "Credits"}]

    plugin = Plugin()
    assert _reset_credits(state, plugin, "item") == [
        {"Id": "theirs", "Type": "Credits"}
    ]
    assert plugin.hidden == ["ours-1"] and plugin.restored == ["theirs"]
    assert state.markers_hidden == [intro]  # the intro's change stays


def _line(t, seconds=3.0, text="a line long enough to count as talking here"):
    return SimpleNamespace(start=t, end=t + seconds, text=text)


def test_a_scene_after_the_credits_is_found():
    from curatarr import markers

    lettered = [(2500.0, 2560.0)]
    stinger = [_line(2565.0), _line(2570.0)]
    assert markers.scene_after(stinger, lettered, 2600.0) == 2560.0
    # one word over a logo card isn't a scene; nor is a song over the credits
    assert markers.scene_after([_line(2565.0, 1.0)], lettered, 2600.0) is None
    song = [_line(2500.0 + 6 * i) for i in range(10)]
    assert markers.scene_after(song, lettered, 2600.0) is None
    fragments = [_line(2565.0, 3.0, "missing moon"), _line(2570.0, 3.0, "missing you")]
    assert markers.scene_after(fragments, lettered, 2600.0) is None
    # a scene between two stretches of credits
    between = [(2500.0, 2530.0), (2550.0, 2590.0)]
    middle = [_line(2535.0), _line(2540.0)]
    assert markers.scene_after(middle, between, 2600.0) == 2530.0


def test_credits_stop_before_a_scene_after_them(monkeypatch):
    from curatarr import enrichment

    monkeypatch.setattr(
        credits,
        "credits_start",
        lambda _p, _d, guess: credits.Found(guess, "Intro Skipper's"),
    )
    monkeypatch.setattr(
        enrichment, "_lettered_spans", lambda _ep, _seg: [(2498.0, 2562.0)]
    )
    ep = _ep(speech=[_line(2566.0), _line(2572.0)])
    plugin, hidden = FakePlugin(), []
    segment = {"Id": "theirs", "Start": 2500.0, "End": 2600.0, "Source": "Chromaprint"}
    assert _place_credits(ep, plugin, "item", [segment], hidden) == "credits cut short"
    assert plugin.added == [("Credits", 2500.0, 2562.0)]
    assert hidden[0]["new_end"] == 2562.0 and "scene after" in hidden[0]["reason"]
    # no scene: Intro Skipper's marker is left as it is
    assert _place_credits(_ep(), FakePlugin(), "item", [segment], []) is None


def _card(level=230, ground=0):
    pic = np.full((credits.TEXT_H, credits.TEXT_W), ground, np.uint8)
    for row in range(130, 136):
        pic[row, 190:290:4] = level
    return pic


def test_faint_lettering_counts_only_on_black():
    assert credits.credit_score(_card(level=100)) == credits.TEXT
    assert credits.credit_score(_card(level=100, ground=40)) < credits.TEXT


def test_long_credits_on_black_join_across_bright_logos():
    start, duration = 1000.0, 1180.0
    # credits on black, 15 s of logos (one on white), then the dubbing credits
    scores = [0] * 60 + [900] * 60 + [0] * 15 + [900] * 45
    bright = [80.0] * 60 + [3.0] * 60 + [200.0] * 15 + [3.0] * 45
    black = [False] * 60 + [True] * 60 + [False] * 15 + [True] * 45
    assert credits.last_run(scores, start, duration, bright) == start + 135
    assert credits.last_run(scores, start, duration, bright, black) == start + 60
    # lettering over a scene before them isn't the credits
    scene = [False] * 180
    assert credits.last_run(scores, start, duration, bright, scene) == start + 135


def test_credits_run_to_where_the_picture_ends(monkeypatch):
    # The file's sound runs 90 seconds past its picture.
    pics = np.stack([np.full_like(_card(), 80)] * 200 + [_card()] * 70)
    monkeypatch.setattr(credits, "frames", lambda *_a: pics)
    assert credits.lettering_start("file", 1360.0) == 1200.0


def _reel(monkeypatch, pic_at):
    monkeypatch.setattr(credits, "snapped", lambda _path, t: (t, "black"))
    monkeypatch.setattr(credits, "lettering_start", lambda _path, _d: 2425.0)
    monkeypatch.setattr(
        credits,
        "frames",
        lambda _p, start, seconds, *_a: np.stack(
            [pic_at(start + i) for i in range(int(seconds))]
        ),
    )
    return credits.credits_start("file", 2550.0, guess=2400.0).start


def test_a_start_under_the_last_scene_moves_to_the_lettering(monkeypatch):
    """The credits' music began under a silent last scene, and Skip Credits
    skipped it."""
    scene = np.full_like(_card(), 40)
    assert _reel(monkeypatch, lambda t: _card() if t >= 2425 else scene) == 2425.0
    # names over the last scene: the credits have started
    named = _card(ground=40)
    named[:, 100:300:4] = 230
    assert _reel(monkeypatch, lambda t: _card() if t >= 2425 else named) == 2400.0
    # lettering that doesn't start on black: not sure enough
    assert _reel(monkeypatch, lambda t: named if t >= 2425 else scene) == 2400.0


def test_credits_only_the_seasons_sound_shows_are_added(monkeypatch):
    monkeypatch.setattr(credits, "snapped", lambda _path, t: (t - 1, "black"))
    monkeypatch.setattr(credits, "credits_start", lambda _p, _d, _g: None)
    plugin, hidden = FakePlugin(), []
    ep = _ep(heard=(2541.0, 2598.0))
    assert _place_credits(ep, plugin, "item", [], hidden) == "credits added"
    assert plugin.added == [("Credits", 2540.0, 2600.0)]
    assert "season's credits share" in hidden[0]["reason"]
    # The sound stops long before the end: so do the credits.
    plugin = FakePlugin()
    ep = _ep(heard=(2441.0, 2530.0))
    assert _place_credits(ep, plugin, "item", [], []) == "credits added"
    assert plugin.added == [("Credits", 2440.0, 2530.0)]
    # The picture read only their last part.
    late = credits.Found(2570.0, "credit lettering")
    monkeypatch.setattr(credits, "credits_start", lambda _p, _d, _g: late)
    plugin = FakePlugin()
    _place_credits(_ep(heard=(2541.0, 2598.0)), plugin, "item", [], [])
    assert plugin.added == [("Credits", 2540.0, 2600.0)]
    # Lettering that starts on black needs no second opinion.
    sure = credits.Found(2570.0, "credit lettering", True)
    monkeypatch.setattr(credits, "credits_start", lambda _p, _d, _g: sure)
    plugin = FakePlugin()
    _place_credits(_ep(heard=(2541.0, 2598.0)), plugin, "item", [], [])
    assert plugin.added == [("Credits", 2570.0, 2600.0)]


def _without_intro_skipper(monkeypatch, state, speech=()):
    """An episode checked once Intro Skipper is uninstalled: only Curatarr's
    own segment store is left."""
    from curatarr import enrichment, segments

    monkeypatch.setattr(enrichment, "jellyfin_item_id", lambda _p, _m: "item")
    monkeypatch.setattr(enrichment, "client", lambda _name: None)
    monkeypatch.setattr(
        segments, "store", lambda _j=None: segments.SegmentStore(forward=False)
    )
    monkeypatch.setattr(enrichment, "_settle_recap_guesses", lambda _ep: None)
    monkeypatch.setattr(enrichment, "_lettered_spans", lambda _ep, _seg: [])
    ep = _ep(speech=speech)
    ep.state, ep.part, ep.media = state, None, None
    return ep


def _placed_state(**rules):
    """Credits Curatarr moved from 2553 to 2550."""
    from curatarr import db
    from curatarr.models import MediaSegment

    for sid, start, hidden in (("ours-1", 2550.0, False), ("theirs", 2553.0, True)):
        db.session.add(
            MediaSegment(
                id=sid, item_id="item", kind="Credits", start=start, end=2600.0,
                hidden=hidden,
            )
        )  # fmt: skip
    db.session.commit()
    return SimpleNamespace(
        id="state", preview_start=None, preview_end=None,
        markers_hidden=[
            {"id": "theirs", "type": "Credits", "start": 2553.0, "end": 2600.0}
            | {"replaced_by": "ours-1", "placed": True}
        ],
        **rules,
    )  # fmt: skip


def _showing():
    from curatarr import db
    from curatarr.models import MediaSegment

    return [
        (s.kind, s.start)
        for s in db.session.query(MediaSegment).filter_by(hidden=False)
    ]


def test_curatarrs_own_credits_arent_taken_for_intro_skippers(app, monkeypatch):
    """With Intro Skipper gone nothing says whose a marker is. Curatarr's own,
    placed by older rules, counted beside the original put back: two to choose
    from, so neither was placed again."""
    from curatarr import enrichment

    state = _placed_state(credits_rule=1, intro_rule=enrichment.INTRO_RULE)
    monkeypatch.setattr(enrichment, "_place_intro", lambda *_a: None)
    monkeypatch.setattr(
        credits, "credits_start", lambda _p, _d, _g: credits.Found(2545.0, "lettering")
    )
    ep = _without_intro_skipper(monkeypatch, state)
    assert enrichment._check_markers(ep) == "markers: credits moved"
    assert _showing() == [("Credits", 2545.0)]
    assert [h["new_start"] for h in state.markers_hidden] == [2545.0]
    # checked again under the same rules, nothing changes
    assert enrichment._check_markers(ep) == "markers: ok"
    assert _showing() == [("Credits", 2545.0)]


def test_the_database_is_free_while_the_intro_is_looked_for(app, monkeypatch):
    """Moving the credits started a write that was held while the season's
    sound was read, and other jobs failed with "database is locked"."""
    from conftest import database_free

    from curatarr import enrichment

    state = _placed_state(credits_rule=1, intro_rule=1)
    free, saved = [], []

    def intro(*_a):
        free.append(database_free(app))
        saved.append([h["new_start"] for h in state.markers_hidden])

    monkeypatch.setattr(enrichment, "_place_intro", intro)
    monkeypatch.setattr(
        credits, "credits_start", lambda _p, _d, _g: credits.Found(2545.0, "lettering")
    )
    enrichment._check_markers(_without_intro_skipper(monkeypatch, state))
    assert free == [True]
    assert saved == [[2545.0]]  # what was done is recorded with it


def test_an_episode_intro_skipper_doesnt_answer_for_is_still_checked(app, monkeypatch):
    """Intro Skipper, just uninstalled, answered "not found": the episode was
    ticked off without a look, and stayed without skip buttons."""
    from curatarr import enrichment, segments

    class Gone:
        def __init__(self, _jellyfin):
            pass

        def segments(self, _item_id):
            return None

        def add(self, *_a):
            raise AssertionError("nothing is there to add it to")

    state = SimpleNamespace(
        id="state", preview_start=None, preview_end=None, markers_hidden=None,
        credits_rule=enrichment.CREDITS_RULE, intro_rule=None,  # ticked off unlooked at
    )  # fmt: skip
    monkeypatch.setattr(enrichment, "_place_intro", lambda *_a: None)
    monkeypatch.setattr(
        credits,
        "credits_start",
        lambda _p, _d, _g: credits.Found(2545.0, "lettering", True),
    )
    ep = _without_intro_skipper(monkeypatch, state)
    monkeypatch.setattr("curatarr.integrations.IntroSkipper", Gone)
    monkeypatch.setattr(
        segments, "store", lambda _j=None: segments.SegmentStore(forward=True)
    )
    assert enrichment._check_markers(ep) == "markers: credits added"
    assert _showing() == [("Credits", 2545.0)]
    assert state.intro_rule == enrichment.INTRO_RULE
