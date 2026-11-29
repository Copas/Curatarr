"""Find the "previously on" recap at the start of an episode, from its transcript.

A recap is only marked when the episode announces it near the start with one
of the phrases a sample of 1,095 transcripts showed to be reliable: "Previously
on <show>", "Last time/week/season on <show>", "Here's what you missed on…",
"In our last episode". Bare "previously", "last week" or "last time" turn up
in ordinary dialogue too, so they don't count. Where it ends is decided, in
order of confidence, by:

1. The series' closing line. Narrated recaps end the same way every week
   ("…who will be voted out tonight?"), so a phrase that recurs across the
   series' recaps and is always the last recurring phrase marks the end.
2. Lines quoted from earlier episodes. Recaps are cut from earlier episodes;
   the recap ends with the last clip of the run of quoted clips it opens with.
   (Curatarr doesn't let the local model move that end: on The Last Man on
   Earth it pushed every montage recap about 30 seconds into the new episode.)
   Lines said in several earlier episodes ("get away from me") don't count:
   they match by chance and would carry a recap on into the new episode.

Recaps often run on past their last line with wordless clips. When the intro
starts soon after, the recap runs up to it; otherwise it ends on the longest
fade to black in the half minute after (settled_end).

A narrated recap (a competition show's "a parish councillor took on a
builder…") splices in only a few words from each contestant, which speech
recognition runs into the narration, so too few lines count as quotes to find
its end. When the episode goes on, before its titles, to a teaser of its own
("…and a throw down that no one saw coming"), recap_to_titles skips to the
titles: the last lines before them are said again later in the episode, which
a drama's cold open isn't.

Some recaps are announced by nobody: a montage of clips straight away, as on
Channel Zero (find_montage). Without an opener, a recap is marked only when the
episode opens with a dense run of lines each quoted from exactly one earlier
episode's body: not their openings, where theme songs and their own recaps
are, and not a line their openings share (a theme song, however speech
recognition spelled it each time). Lines that replay one earlier scene
straight through, in order, are that scene shown again, not a recap.

Nothing is marked when none of this applies: a wrong recap skips part of the
episode, which is worse than having no skip button.
"""

import re
from dataclasses import dataclass
from itertools import pairwise

OPENER = re.compile(
    r"\b(previously,?\s+on|last (time|week|season),?\s+on|"
    r"here'?s what you missed|in our last episode)\b",
    re.IGNORECASE,
)
OPENER_WITHIN = 60.0  # the opener must be spoken this early
LOGOS_WITHIN = 30.0  # wordless logos before the opener are skipped with it
SEARCH_SECONDS = 240.0  # recaps are looked for this far after the opener
MIN_RECAP = 10.0
MAX_RECAP = 300.0
GRAM = 4
QUOTED = 0.5  # share of a line's 4-word runs found in earlier episodes
EARLIER_TAIL_SKIPPED = 150.0  # "next time on…" previews quote the new episode
AFTER_ANCHOR = 30.0  # the closing narration follows the last quoted clip
QUOTE_RUN_GAP = 20.0  # a recap's clips come one after another; a longer gap ends it
COMMON = 3  # a line said in this many earlier episodes is a stock phrase
MIN_QUOTE_WORDS = 5  # shorter lines ("So, what do we have?") match by chance
SNAP_BEFORE, SNAP_AFTER = 1.5, 4.0
FUZZY_GRAM, FUZZY_QUOTED = 3, 0.6
# After the last line: the intro starting from SETTLE_BEFORE before it to
# SETTLE_AFTER after it ends the recap; otherwise the longest black of
# MIN_BLACK seconds or more up to BLACK_AFTER after it (a frame whose brightest
# pixels are at most BLACK of 255: night scenes aren't; flashes inside a
# montage are shorter). Further, a black was a scene's end in the new episode.
# BLACK_AFTER was 25: FROM's recaps end on the last episode's cliffhanger,
# ~30 s after the last line quoted (3/67 more right on the answer key at 35,
# none later).
SETTLE_BEFORE, SETTLE_AFTER, BLACK_AFTER = 3.0, 30.0, 35.0
BLACK, MIN_BLACK = 20, 1.0
CLOSER_WITHIN = 180.0  # seconds after the opener's next line
CLOSER_SPREAD = 120.0  # a closing line lands at about the same point each week
CLOSER_MIN_RUNS = 3  # shared 4-word runs in one line: a 6+ word shared sentence
# A recap nobody announces (find_montage): its first quoted clip this soon,
# at least MONTAGE_CLIPS of them, making up MONTAGE_DENSITY of the lines long
# enough to tell, quoted from the MONTAGE_EARLIER nearest earlier episodes'
# bodies (from MONTAGE_SKIP_OPENING on: their theme songs and own recaps come
# before). Tried on 1,300 episodes of 60 shows: it found the montage recaps of
# Channel Zero, Paradise, See and Slasher, and passed over theme songs.
MONTAGE_FIRST_WITHIN = 10.0
MONTAGE_CLIPS = 3
MONTAGE_DENSITY = 0.6
MONTAGE_EARLIER = 6
MONTAGE_SKIP_OPENING = 120.0
# A recap that runs into a teaser of the episode (recap_to_titles): titles
# this soon after the opener, the last TEASER_LINES lines before them said
# again later in the episode. One such line wasn't enough: FROM S3E10's cold
# open ends on a line said again later.
TITLES_WITHIN = 180.0
TEASER_LINES = 2
# Clips from one earlier episode, in order, spanning no more of it than this
# times as long as they take here, plus this, are one scene shown again.
ONE_SCENE_STRETCH, ONE_SCENE_SLACK = 2.0, 30.0


@dataclass(frozen=True)
class Recap:
    start: float
    end: float
    source: str  # "closing line" | "earlier episodes" | "model" | "montage" | "to the titles"

    def as_dict(self):
        return {"start": self.start, "end": self.end, "source": self.source}


def words(text: str) -> list[str]:
    return re.sub(r"[^a-z0-9 ]", " ", text.lower()).split()


def grams(text: str, n: int = GRAM) -> set[tuple]:
    w = words(text)
    return {tuple(w[i : i + n]) for i in range(len(w) - n + 1)}


def opener(segments):
    return next(
        (s for s in segments if s.start <= OPENER_WITHIN and OPENER.search(s.text)),
        None,
    )


def opening_lines(segments) -> list | None:
    """The lines after an episode's recap opener, or None without one."""
    first = opener(segments)
    if first is None:
        return None
    return [
        s
        for s in segments
        if s is not first and first.start < s.start <= first.start + SEARCH_SECONDS
    ]


def closing_phrases(openings: list[list]) -> set[tuple]:
    """4-word runs that end the series' recaps.

    A closing line is a whole sentence said once per recap, early, at about the
    same point every week ("…12 are left. Who will be voted out tonight?").
    Everyday phrases ("I don't know") recur too, but they're short, repeat within
    an episode or wander, so they don't qualify; nor do short mid-recap repeats
    like "the tribe has spoken".
    """
    openings = [lines for lines in openings if lines]
    if len(openings) < 3:
        return set()
    where: dict[tuple, list[tuple[int, float]]] = {}  # gram -> (episode, offset)
    repeated: set[tuple] = set()
    for episode, lines in enumerate(openings):
        origin = lines[0].start
        seen: set[tuple] = set()
        for line in lines:
            for gram in grams(line.text):
                if gram in seen:
                    repeated.add(gram)
                    continue
                seen.add(gram)
                where.setdefault(gram, []).append((episode, line.start - origin))
    # A third, not half: long-running shows change their closing line between
    # seasons (Survivor did), so no single closer covers most of the run.
    need = max(3, -(-len(openings) // 3))
    candidates = {
        gram
        for gram, places in where.items()
        if gram not in repeated
        and len(places) >= need
        and max(offset for _e, offset in places) <= CLOSER_WITHIN
        and max(o for _e, o in places) - min(o for _e, o in places) <= CLOSER_SPREAD
    }
    # A closing line is a whole shared sentence ("… are left. Who will be voted
    # out tonight?"), so its runs come in a chain; a stray shared phrase is one run.
    long_lines = set()
    for lines in openings:
        for line in lines:
            shared = grams(line.text) & candidates
            if len(shared) >= CLOSER_MIN_RUNS:
                long_lines |= shared
    # Long shared sentences that come later (often the theme song's lyrics right
    # after the recap) don't move the end: find_recap uses the first one.
    closers = candidates & long_lines
    return closers


def earlier_grams(transcripts: list[list], common: int = COMMON) -> set[tuple]:
    """What was said in earlier episodes, minus their "next time on" previews
    and minus stock phrases (said in ``common`` or more of them)."""
    from collections import Counter

    seen: Counter = Counter()
    for segments in transcripts:
        if not segments:
            continue
        cutoff = segments[-1].end - EARLIER_TAIL_SKIPPED
        here: set[tuple] = set()
        for s in segments:
            if s.start < cutoff:
                here |= grams(s.text) | grams(s.text, FUZZY_GRAM)
        seen.update(here)
    return {g for g, n in seen.items() if n < common}


def said_in(transcripts: list[list]) -> set[tuple]:
    """Everything said in some transcripts, for telling repeats from new lines."""
    found: set[tuple] = set()
    for segments in transcripts:
        for s in segments or []:
            found |= grams(s.text) | grams(s.text, FUZZY_GRAM)
    return found


def quoted(line, other: set[tuple]) -> bool:
    """Whether a line was said in other episodes (``other`` from earlier_grams).

    Four-word runs, or three-word runs when speech recognition heard a word or
    two differently in the two episodes. Short lines never count: four common
    words match some other episode by chance.
    """
    if len(words(line.text)) < MIN_QUOTE_WORDS:
        return False
    g = grams(line.text)
    if g and len(g & other) / len(g) >= QUOTED:
        return True
    g3 = grams(line.text, FUZZY_GRAM)
    return len(g3) >= 3 and len(g3 & other) / len(g3) >= FUZZY_QUOTED


_quoted = quoted


def find_recap(
    segments,
    *,
    series_openings=(),
    earlier=frozenset(),
    earlier_transcripts=(),
    choose_last_line=None,
    confirm=None,
    scenes=(),
    settle=None,
) -> Recap | None:
    """The recap's span, or None when the episode has none or it's unclear.

    ``series_openings`` are other episodes' ``opening_lines``; ``earlier`` is
    ``earlier_grams`` of the episodes before this one; ``choose_last_line(lines)``
    asks the model for the index of the recap's last line, or None;
    ``confirm(lines)`` asks it whether lines are a recap (True/False, or None
    when it can't say). ``settle(end)`` moves the end past the clips after the
    last line (settled_end), or returns None to snap it to a scene change.
    Without an opener, ``earlier_transcripts`` (the nearest earlier episodes
    first) are looked in for a montage nobody announces (find_montage).
    """
    if opener(segments) is None:
        if not earlier_transcripts:
            return None
        return find_montage(segments, earlier_transcripts, scenes=scenes, settle=settle)
    lines = opening_lines(segments)
    if not lines:
        return None
    start = recap_start(segments, opener(segments))
    found = _find_end(
        start, lines, series_openings, earlier, choose_last_line, scenes, settle
    )
    if found is None or found.source != "model":
        return found
    # The model chose the end: only keep it if the model also agrees it's a recap.
    if confirm is None:
        return found
    span = [s for s in segments if found.start <= s.start < found.end]
    return found if confirm(span) is True else None


def recap_start(segments, first) -> float:
    """Where a recap announced by ``first`` starts. Studio logos before
    "Previously on" go with it: nothing said before it, early on, the skip
    starts at the beginning (FROM S4E6's started after 15 s of logos). A cold
    open someone speaks in is kept."""
    said_before = any(
        s.start < first.start and words(s.text) for s in segments if s is not first
    )
    if first.start <= 10 or (first.start <= LOGOS_WITHIN and not said_before):
        return 0.0
    return max(first.start - 0.5, 0.0)


def recap_to_titles(segments, intro, earlier=frozenset()) -> Recap | None:
    """A recap whose end find_recap couldn't place, skipped up to the titles
    when it runs into a teaser of this episode; None otherwise.

    ``segments`` is the whole transcript (the teaser is told by its lines
    being said again later), ``intro`` where the titles start, ``earlier``
    earlier_grams of the episodes before. Needs a line quoted from them before
    the titles (it is a recap), and the last TEASER_LINES lines before the
    titles said again after them (a teaser, not new story).
    """
    first = opener(segments)
    if first is None or intro is None:
        return None
    if not first.start < intro <= first.start + TITLES_WITHIN:
        return None
    lines = [
        s
        for s in segments
        if first.start < s.start < intro and len(words(s.text)) >= MIN_QUOTE_WORDS
    ]
    if len(lines) < TEASER_LINES or not any(quoted(s, earlier) for s in lines):
        return None
    later = said_in([[s for s in segments if s.start >= intro]])
    if not all(quoted(s, later) for s in lines[-TEASER_LINES:]):
        return None
    start = recap_start(segments, first)
    if not MIN_RECAP <= intro - start <= MAX_RECAP:
        return None
    return Recap(round(start, 3), round(intro, 3), "to the titles")


def montage_sources(transcripts: list[list]) -> tuple[list, list]:
    """(what each earlier episode said in its body, what each said in its
    opening), for find_montage. Bodies leave out the opening and the "next
    time on" preview at the end."""
    bodies, openings = [], []
    for segments in transcripts[:MONTAGE_EARLIER]:
        if not segments:
            continue
        tail = segments[-1].end - EARLIER_TAIL_SKIPPED
        bodies.append(
            said_in([[s for s in segments if MONTAGE_SKIP_OPENING <= s.start < tail]])
        )
        openings.append(
            said_in([[s for s in segments if s.start < MONTAGE_SKIP_OPENING]])
        )
    return bodies, openings


def montage_clip(line, bodies, openings) -> bool:
    """A clip of one earlier episode: quoted from exactly one body, and not
    a line the openings share (a theme song)."""
    if sum(quoted(line, said) for said in openings) >= 2:
        return False
    return sum(quoted(line, said) for said in bodies) == 1


def find_montage(segments, earlier_transcripts, *, scenes=(), settle=None):
    """A recap nobody announces: the episode opens with a dense run of clips
    from earlier episodes. None unless it plainly does."""
    bodies, openings = montage_sources(list(earlier_transcripts))
    if not bodies:
        return None
    lines = [s for s in segments if s.start <= SEARCH_SECONDS]
    clips = [s for s in lines if montage_clip(s, bodies, openings)]
    if not clips or clips[0].start > MONTAGE_FIRST_WITHIN:
        return None
    run = [clips[0]]
    for clip in clips[1:]:
        if clip.start - run[-1].end > QUOTE_RUN_GAP:
            break
        run.append(clip)
    if len(run) < MONTAGE_CLIPS:
        return None
    # Mostly clips: a few chance matches among new dialogue are a cold open.
    worded = [
        s
        for s in lines
        if run[0].start <= s.start <= run[-1].start
        and len(words(s.text)) >= MIN_QUOTE_WORDS
    ]
    if len(run) < MONTAGE_DENSITY * len(worded):
        return None
    if _one_scene(run, list(earlier_transcripts)):
        return None
    return _bounded(0.0, spoken_end(run[-1]), "montage", scenes, settle)


def _source(line, transcripts):
    """(episode, time) of the earlier body line ``line`` was quoted from."""
    said = grams(line.text) | grams(line.text, FUZZY_GRAM)
    best = None
    for number, segments in enumerate(transcripts[:MONTAGE_EARLIER]):
        for s in segments or ():
            if s.start < MONTAGE_SKIP_OPENING:
                continue
            shared = len(said & (grams(s.text) | grams(s.text, FUZZY_GRAM)))
            if shared and (best is None or shared > best[0]):
                best = (shared, number, s.start)
    return best[1:] if best else None


def _one_scene(run, transcripts) -> bool:
    """Whether the clips replay one earlier scene straight through: all from
    one episode, in order, over about as long as they take here. A recap cuts
    between moments; one scene shown again (a cold open that episode also
    has, as a flashback) isn't one."""
    sources = [_source(line, transcripts) for line in run]
    if any(s is None for s in sources) or len({e for e, _t in sources}) > 1:
        return False
    times = [t for _e, t in sources]
    if any(b < a for a, b in pairwise(times)):
        return False
    here = run[-1].start - run[0].start
    return times[-1] - times[0] <= ONE_SCENE_STRETCH * here + ONE_SCENE_SLACK


def _find_end(
    start, lines, series_openings, earlier, choose_last_line, scenes, settle=None
):
    closers = closing_phrases(list(series_openings))
    closing = next((s for s in lines if grams(s.text) & closers), None)
    if closing is not None:
        return _bounded(
            start, _closing_end(closing, closers), "closing line", scenes, settle
        )

    anchor = last_of_run(lines, earlier)
    if anchor is None:
        return None
    end, source = spoken_end(anchor), "earlier episodes"
    if choose_last_line is not None:
        after = [
            s for s in lines if anchor.start <= s.start <= anchor.end + AFTER_ANCHOR
        ]
        try:
            index = choose_last_line(after)
        except Exception:  # noqa: BLE001 - the anchor alone is still usable
            index = None
        if isinstance(index, int) and 0 <= index < len(after):
            end, source = spoken_end(after[index]), "model"
    return _bounded(start, end, source, scenes, settle)


def spoken_end(line) -> float:
    """When a line's words stop. Speech recognition sometimes stretches a short
    line over the music after it ("I'm fine. I'm just..." from 1:07 to 3:06),
    so a line ends about half a second per word after it starts, at most."""
    return min(line.end, line.start + 1.0 + 0.5 * max(len(words(line.text)), 1))


def last_of_run(lines, other) -> object | None:
    """The last line of the run of quoted clips that starts the span.

    A recap (or preview) is clip after clip; the run ends at the first gap of
    over 30 seconds between quoted lines, so a stray match later on (a common
    phrase in the new material) can't stretch it.
    """
    if not other:
        return None
    clips = [s for s in lines if quoted(s, other)]
    if not clips or clips[0].start - lines[0].start > OPENER_WITHIN:
        return None
    last = clips[0]
    for clip in clips[1:]:
        if clip.start - last.end > QUOTE_RUN_GAP:
            break
        last = clip
    return last


def _closing_end(line, closers) -> float:
    """Where the closing phrase stops, when the transcript ran it into the next line.

    Speech recognition sometimes merges the closer with the new episode's first
    words ("…voted out tonight i dreamed i got shot"); estimate the closer's end
    from its position among the line's words.
    """
    w = words(line.text)
    last = max(
        (
            i + GRAM
            for i in range(len(w) - GRAM + 1)
            if tuple(w[i : i + GRAM]) in closers
        ),
        default=len(w),
    )
    if last >= len(w) - 1:
        return spoken_end(line)
    return line.start + (line.end - line.start) * last / len(w) + 1.0


def settled_end(end, intro=None, blacks=()) -> float | None:
    """Where a recap whose last line ends at ``end`` really ends: at the intro
    when it starts within the stretch after, else at the longest black in it
    (``blacks`` are (start, seconds)), else None."""
    if intro is not None and end - SETTLE_BEFORE <= intro <= end + SETTLE_AFTER:
        return intro
    near = [
        b
        for b in blacks
        if b[1] >= MIN_BLACK and end - SETTLE_BEFORE <= b[0] <= end + BLACK_AFTER
    ]
    return max(near, key=lambda b: b[1])[0] if near else None


def _bounded(start, end, source, scenes, settle=None) -> Recap | None:
    settled = settle(end) if settle else None
    if settled is not None:
        end = settled
    else:
        near = [t for t in scenes if end - SNAP_BEFORE <= t <= end + SNAP_AFTER]
        if near:
            end = min(near, key=lambda t: abs(t - end))
    if not MIN_RECAP <= end - start <= MAX_RECAP:
        return None
    return Recap(round(start, 3), round(end, 3), source)
