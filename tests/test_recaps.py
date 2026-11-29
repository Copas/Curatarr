from curatarr import recaps
from curatarr.chapters import DEFAULTS as CHAPTER_DEFAULTS
from curatarr.chapters import RECAP_CHAPTER_NAME, Segment, semantic_plan


def lines(*rows):
    return [Segment(start, end, text) for start, end, text in rows]


EVENTS = {
    18: ("the blue tribe lost the raft race", "Marco hid the machete", "camp", "rice"),
    17: (
        "Lena found an idol in the swamp",
        "the red tribe stopped talking",
        "beach",
        "fish",
    ),
    16: (
        "a storm flattened every shelter",
        "Priya swore revenge on Tom",
        "cliff",
        "rain",
    ),
    15: ("the merge split old alliances", "Dev lied about the vote", "fire", "sleep"),
    12: (
        "two castaways fought over food",
        "the jury watched in silence",
        "hut",
        "crab",
    ),
}


def narrated(left: int, closer_at=80.0, extra=""):
    """A reality-show recap: narration and clips that change weekly, the same
    closing line every week, then a new scene."""
    event, clip, place, food = EVENTS[left]
    return lines(
        (0.5, 3.0, "Previously on Island Life."),
        (3.0, 20.0, f"This week {event}."),
        (20.0, 40.0, f"Everyone says {clip}."),
        (40.0, 60.0, f"{place.title()}person, the tribe has spoken."),
        (60.0, closer_at - 5, f"I had no idea, {food} everywhere."),
        (
            closer_at - 5,
            closer_at,
            f"{left} are left, who will be voted out tonight?{extra}",
        ),
        (closer_at + 10, closer_at + 15, f"Back at the {place} it was quiet."),
        (closer_at + 15, closer_at + 30, f"We need more {food} or we won't last."),
    )


SERIES = [narrated(n, 70 + n) for n in (18, 17, 16, 15)]


def test_closing_line_is_learned_and_ends_the_recap():
    closers = recaps.closing_phrases([recaps.opening_lines(e) for e in SERIES])
    assert ("who", "will", "be", "voted") in closers
    assert ("the", "tribe", "has", "spoken") not in closers  # too short: mid-recap
    assert ("i", "had", "no", "idea") not in closers  # too short to be a closing line
    episode = narrated(12, 95)
    found = recaps.find_recap(
        episode, series_openings=[recaps.opening_lines(e) for e in SERIES]
    )
    assert found == recaps.Recap(0.0, 95.0, "closing line")


def test_theme_lyrics_after_the_recap_do_not_extend_it():
    lyrics = " Here we go again, sailing on the open sea tonight."
    series = []
    for n in (18, 17, 16, 15):
        episode = narrated(n, 70 + n)
        episode.insert(6, Segment(72 + n, 80 + n, lyrics))
        series.append(episode)
    found = recaps.find_recap(
        series[0], series_openings=[recaps.opening_lines(e) for e in series[1:]]
    )
    assert found.end == 88.0  # the closing line, not the song after it


def test_no_opener_means_no_recap():
    cold_open = lines(
        (0, 30, "Okay everybody, the meeting starts now."),
        (30, 60, "Who took my stapler?"),
    )
    assert (
        recaps.find_recap(
            cold_open, series_openings=[recaps.opening_lines(e) for e in SERIES]
        )
        is None
    )


def test_unclear_end_marks_nothing():
    """An opener with no closing line and no earlier episodes to match: leave it."""
    assert recaps.find_recap(narrated(12, 95)) is None


def test_closer_merged_with_the_next_line_is_cut_short():
    episode = narrated(12, 95, extra=" i dreamed i got shot no way")
    found = recaps.find_recap(
        episode, series_openings=[recaps.opening_lines(e) for e in SERIES]
    )
    assert 90 < found.end < 95


def test_scene_cut_near_the_end_is_used():
    found = recaps.find_recap(
        narrated(12, 95),
        series_openings=[recaps.opening_lines(e) for e in SERIES],
        scenes=[50.0, 97.5, 140.0],
    )
    assert found.end == 97.5


def montage(quotes):
    return lines(
        (0.0, 2.0, "Previously on The Agency."),
        *[(3.0 + 10 * i, 10.0 + 10 * i, q) for i, q in enumerate(quotes)],
        (60.0, 66.0, "Narrator says everything changed after that night."),
        (80.0, 85.0, "Good morning, the coffee machine is broken again."),
    )


def test_montage_ends_after_the_last_quoted_clip_and_the_model_refines_it():
    earlier_episode = lines(
        (100, 105, "You were never supposed to see that file."),
        (200, 205, "Pack your bags, we leave for Berlin tonight."),
        (300, 305, "I trusted you and you lied to me again."),
        (
            2400,
            2410,
            "Next time: the coffee machine is broken again forever.",
        ),  # preview
    )
    earlier = recaps.earlier_grams([earlier_episode])
    episode = montage(
        [
            "You were never supposed to see that file.",
            "Pack your bags, we leave for Berlin tonight.",
            "I trusted you and you lied to me again.",
        ]
    )
    anchor_only = recaps.find_recap(episode, earlier=earlier)
    # 9 words from 0:23: the words stop at 0:28.5 even though the line runs on.
    assert anchor_only.source == "earlier episodes" and anchor_only.end == 28.5
    asked = []

    def choose(candidates):
        asked.append([c.text for c in candidates])
        return 1  # the narrator's line

    refined = recaps.find_recap(episode, earlier=earlier, choose_last_line=choose)
    assert refined == recaps.Recap(0.0, 64.5, "model")  # 7 words from 1:00
    assert asked[0][0].startswith("I trusted you")
    # The preview at the end of the earlier episode quotes the new one; ignored.
    assert not any("coffee" in line for line in asked[0][:2])


def test_recap_becomes_the_first_chapter_and_planning_starts_after_it():
    config = {
        **CHAPTER_DEFAULTS,
        "target_spacing_minutes": 10,
        "minimum_spacing_minutes": 5,
        "maximum_spacing_minutes": 15,
    }
    segments = [Segment(t, t + 5, f"line {t}") for t in range(0, 2400, 30)]
    plan = semantic_plan(
        2400.0,
        [float(t) for t in range(100, 2400, 120)],
        segments,
        config,
        lambda window, candidates, excerpt: 0,
        lambda excerpts: [f"Part {i}" for i, _ in enumerate(excerpts, 1)],
        recap=recaps.Recap(0.0, 95.0, "closing line"),
    )
    assert plan.chapters[0].name == RECAP_CHAPTER_NAME
    assert plan.chapters[1].start == 95.0 and plan.chapters[1].name == "Part 1"
    assert plan.chapters[2].start >= 95.0 + 5 * 60
    assert any("Recap until" in note for note in plan.notes)


def test_a_stray_match_after_the_recap_does_not_stretch_it():
    """Battlestar Galactica S01E03: a common phrase two minutes in had matched an
    earlier episode, and the recap was marked to 3:06 instead of about 1:05."""
    earlier = recaps.earlier_grams(
        [
            lines(
                (500, 506, "Tell the captain I expect daily reports on his prisoners."),
                (900, 903, "So what do we have here then everybody?"),
            )
        ]
    )
    episode = lines(
        (2.7, 5.0, "Previously on Battlestar Galactica."),
        (41.2, 44.0, "Tell the captain I expect daily reports on his prisoners."),
        (61.7, 64.0, "We'll run out of water in two days."),
        (111.2, 113.0, "So what do we have here then everybody?"),  # new material
        (113.2, 118.0, "We scouted the ice moon and found an ocean."),
    )
    found = recaps.find_recap(episode, earlier=earlier)
    assert found is not None and found.end < 60


def test_a_line_stretched_over_music_ends_when_its_words_do():
    stretched = Segment(67.2, 186.1, "I'm fine. I'm just...")
    assert recaps.spoken_end(stretched) < 72


def test_stock_phrases_said_in_several_episodes_dont_count_as_quotes():
    stock = "get away from me right now"
    episodes = [
        lines(
            (100, 105, stock),
            (200, 205, f"Only episode {n} has this whole line."),
            (1200, 1205, "The end."),
        )
        for n in range(3)
    ]
    found = recaps.earlier_grams(episodes)
    assert ("get", "away", "from", "me") not in found  # said in all three
    assert ("only", "episode", "1", "has") in found
    assert ("get", "away", "from", "me") in recaps.earlier_grams(episodes[:2])


def test_a_recap_runs_on_to_the_intro_or_a_fade():
    # the intro starting soon after the last line ends the recap there
    assert recaps.settled_end(60.0, intro=75.0) == 75.0
    assert recaps.settled_end(60.0, intro=58.0) == 58.0
    # otherwise the longest black of a second or more, not too far on
    blacks = [(62.0, 0.4), (66.0, 1.2), (70.0, 2.5), (100.0, 5.0)]
    assert recaps.settled_end(60.0, intro=400.0, blacks=blacks) == 70.0
    assert recaps.settled_end(60.0, blacks=[(62.0, 0.4), (100.0, 5.0)]) is None
    # FROM: the last episode's cliffhanger plays on half a minute past the last
    # line quoted, then the fade
    assert recaps.settled_end(86.2, blacks=[(117.0, 1.5)]) == 117.0
    # settled, the scene snap isn't used
    found = recaps.find_recap(
        narrated(12, 95),
        series_openings=[recaps.opening_lines(e) for e in SERIES],
        scenes=[97.5],
        settle=lambda end: end + 12.0,
    )
    assert 100 < found.end < 108
    found = recaps.find_recap(
        narrated(12, 95),
        series_openings=[recaps.opening_lines(e) for e in SERIES],
        scenes=[97.5],
        settle=lambda end: None,
    )
    assert found.end == 97.5


def episode_body(said, theme=(), step=10.0):
    """An earlier episode: its theme song in the opening, then ``said`` in its
    body, then plenty more so nothing falls in the preview at the end."""
    rows = [(5.0 + 5 * i, 9.0 + 5 * i, text) for i, text in enumerate(theme)]
    rows += [(200.0 + step * i, 205.0 + step * i, text) for i, text in enumerate(said)]
    after = max(900.0, 300.0 + step * len(said))
    rows += [
        (after + 10 * i, after + 5 + 10 * i, f"Filler line number {i} here")
        for i in range(30)
    ]
    return lines(*rows)


CLIPS = (
    "This person or thing that came out of our basement",
    "that is what killed our friend Jason last night",
    "Somehow I think I created him or invited him in",
    "When your father left this figure became real to you",
)


def test_a_montage_nobody_announces_is_a_recap():
    """Channel Zero's recaps are clips from earlier episodes, with no
    "previously on": every one was missed, and Intro Skipper's guess hidden."""
    earlier = [
        episode_body(CLIPS, step=600.0),  # moments far apart, as recaps cut
        episode_body(("Something else entirely was said here",)),
    ]
    episode = lines(
        (1.4, 5.0, CLIPS[0]),
        (6.4, 10.0, CLIPS[1]),
        (11.1, 15.0, CLIPS[2]),
        (15.6, 19.0, CLIPS[3]),
        (45.0, 50.0, "Detective Hughes, do you have any more information?"),
        (52.0, 56.0, "Nothing yet, but we are looking into the neighbours."),
    )
    found = recaps.find_recap(episode, earlier_transcripts=earlier)
    assert found.source == "montage" and found.start == 0.0
    assert 19.0 <= found.end <= 21.0  # where the last clip's words stop
    assert recaps.find_recap(episode) is None  # nothing to compare with


def test_a_theme_song_or_a_few_chance_matches_are_not_a_montage():
    lyrics = (
        "Come and listen to my story about a man named Jed",
        "a poor mountaineer barely kept his family fed",
        "then one day he was shooting at some food",
        "and up through the ground come a bubbling crude",
    )
    # The song opens every episode (and once ran over the end of a scene).
    earlier = [
        episode_body((), theme=lyrics),
        episode_body((), theme=lyrics),
        episode_body(lyrics),
    ]
    sung = lines(*((5.0 * i, 5.0 * i + 4, text) for i, text in enumerate(lyrics)))
    assert recaps.find_montage(sung, earlier) is None
    # Three lines that happen to match, among plenty of new dialogue.
    said = (
        "It's all about the tongue, man",
        "No no no no what is that",
        "Slow one at a time okay",
    )
    cold_open = lines(
        (2.9, 4.5, said[0]),
        (4.9, 7.0, "You stick it right in their mouth then"),
        (8.5, 10.0, said[1]),
        (11.8, 14.0, "Dude they really love it every time"),
        (16.9, 19.0, "Just deep enough to lick her teeth"),
        (22.9, 24.5, said[2]),
        (24.8, 26.0, "Like you are painting them one by one"),
    )
    assert recaps.find_montage(cold_open, [episode_body(said)]) is None


def test_one_earlier_scene_shown_again_is_not_a_montage():
    """A cold open the earlier episode also has (as a flashback, say) quotes
    one scene in order: that's the scene again, not a recap of the story."""
    scene = (
        "There was the first wave of guys who were accused",
        "and then there was a second wave of them afterwards",
        "and we could talk about the nuance between the two",
        "Well the first wave was really bad you have to admit",
    )
    rows = [(1900.0 + 6 * i, 1904.0 + 6 * i, text) for i, text in enumerate(scene)]
    earlier = [
        episode_body(()),
        lines(
            *rows,
            *(
                (3000.0 + i, 3001.0 + i, f"Filler {i} here and there")
                for i in range(60)
            ),
        ),
    ]
    opening = lines(*((5.0 * i, 5.0 * i + 4, text) for i, text in enumerate(scene)))
    assert recaps.find_montage(opening, earlier) is None
    # The same lines from moments far apart: a recap.
    far = [(400.0 + 700 * i, 404.0 + 700 * i, text) for i, text in enumerate(scene)]
    earlier = [
        lines(
            *far,
            *(
                (3500.0 + i, 3501.0 + i, f"Filler {i} here and there")
                for i in range(60)
            ),
        )
    ]
    assert recaps.find_montage(opening, earlier) is not None


def test_studio_logos_before_previously_on_are_skipped_with_it():
    """FROM S4E6: MGM logos for 15 s, then "Previously on From…": the skip
    started after the logos. Nothing is said before it, so it starts at the
    beginning; a cold open someone speaks in is still kept."""
    said = [
        "We have to find the way out of this town now.",
        "You will have two seizures in two days, believe me.",
        "Show him what he did to all of us last night.",
    ]
    earlier = [Segment(300.0 + 5 * n, 303.0 + 5 * n, t) for n, t in enumerate(said)]
    earlier.append(Segment(2400.0, 2403.0, "The end of that episode."))  # its tail
    clips = [Segment(19.0 + 8 * n, 22.0 + 8 * n, t) for n, t in enumerate(said)]
    opener = Segment(17.0, 18.5, "Previously on From...")
    grams = recaps.earlier_grams([earlier])
    found = recaps.find_recap([opener, *clips], earlier=grams)
    assert found and found.start == 0.0
    cold = Segment(5.0, 8.0, "Morning, did you sleep at all last night?")
    found = recaps.find_recap([cold, opener, *clips], earlier=grams)
    assert found and found.start == 16.5


# --- A narrated recap running into a teaser, skipped up to the titles ----------

KILN_EARLIER = lines(
    (300.0, 304.0, "Right, this is where the panic kicks in for me."),
    (900.0, 905.0, "The glaze cracked all the way down the side again."),
)


def kiln_wars(teaser_repeated=2, titles=94.0):
    """A pottery contest: "Previously on", a narrated recap with one contestant's
    line spliced in, a teaser of this week, the titles, then the episode, in
    which the teaser's lines are said again (as many as ``teaser_repeated``)."""
    teaser = (
        "you are not going to get it in the kiln tonight",
        "nice and delicate there Jane well done first time",
    )
    later = teaser[len(teaser) - teaser_repeated :] if teaser_repeated else ()
    return lines(
        (1.0, 3.0, "Welcome back to Kiln Wars, week two."),
        (19.8, 22.0, "Previously on Kiln Wars..."),
        (23.0, 25.0, "A baker took on a builder..."),
        (25.0, 27.0, "This is where the panic kicks in for me."),
        (27.0, 40.0, "a teacher, a vet and a singer all took a turn at the wheel"),
        (40.0, 60.0, "and now the judges have set three more challenges this week"),
        (60.0, 70.0, teaser[0]),
        (70.0, 80.0, teaser[1]),
        (titles + 40, titles + 45, "Morning, potters, your first challenge is a bowl."),
        *((600.0 + 300 * i, 605.0 + 300 * i, text) for i, text in enumerate(later)),
    )


def test_a_narrated_recap_into_a_teaser_is_skipped_to_the_titles():
    """Too few of its lines are quotes to place the recap's end, but the lines
    before the titles come again later: a teaser, skipped with the recap."""
    earlier = recaps.earlier_grams([KILN_EARLIER])
    episode = kiln_wars()
    assert recaps.find_recap(episode, earlier=earlier) is None
    found = recaps.recap_to_titles(episode, 94.0, earlier)
    assert found == recaps.Recap(19.3, 94.0, "to the titles")


def test_a_cold_open_before_the_titles_is_not_skipped():
    """A drama's cold open between its recap and titles is new story: its lines
    aren't said again later. One line that is (FROM S3E10) isn't enough."""
    earlier = recaps.earlier_grams([KILN_EARLIER])
    assert recaps.recap_to_titles(kiln_wars(teaser_repeated=0), 94.0, earlier) is None
    assert recaps.recap_to_titles(kiln_wars(teaser_repeated=1), 94.0, earlier) is None


def test_skipping_to_the_titles_needs_a_recap_and_titles_soon_after():
    earlier = recaps.earlier_grams([KILN_EARLIER])
    nothing_quoted = recaps.earlier_grams(
        [lines((300.0, 304.0, "An entirely different line said once before."))]
    )
    assert recaps.recap_to_titles(kiln_wars(), 94.0, nothing_quoted) is None
    assert recaps.recap_to_titles(kiln_wars(titles=260.0), 260.0, earlier) is None
    assert recaps.recap_to_titles(kiln_wars(), None, earlier) is None


def test_an_unplaced_recap_is_skipped_to_the_titles_from_the_saved_transcript(
    monkeypatch,
):
    from types import SimpleNamespace

    from curatarr import enrichment

    episode = kiln_wars()
    monkeypatch.setattr(enrichment, "_intro_start", lambda part, media: 94.0)
    monkeypatch.setattr(
        enrichment, "_sibling_transcripts", lambda state, part: ([], [KILN_EARLIER])
    )
    ep = SimpleNamespace(full=lambda: episode, part=None, media=None, state=None)
    assert enrichment._recap_to_titles(ep) == recaps.Recap(19.3, 94.0, "to the titles")
    # Without the whole transcript saved, nothing (a check never transcribes it).
    ep.full = lambda: None
    assert enrichment._recap_to_titles(ep) is None
    assert "to the titles" in enrichment.RECAP_FOUND
