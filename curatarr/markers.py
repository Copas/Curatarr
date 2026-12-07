"""Previews ("next time on…") and checks on Intro Skipper's markers, from transcripts.

Previews mirror recaps (recaps.py): announced by a line near the end ("Stay
tuned for scenes from our next episode", "Next time on…"), made of clips from
the next episode, so the last line quoted in the next episode anchors the end.

Competition shows narrate theirs with a bare "Next time…" ("Next time, the
five remaining bakers…"), which on its own is everyday dialogue too ("maybe
next time", "see you next week", "Next time, I'll let you do the hike"). So a
bare one counts only in the last two minutes, starting what's said rather than
ending a sign-off, with a clip after it said in the next episode and the
local model, when there is one, agreeing it's a preview. A narrated preview
quotes nobody word for word (the narrator talks over its clips), so for
"Next time…" the model's yes is enough; "next week…" is mostly a host's
sign-off ("We'll be back next week when…"), so it always needs the clip.

Marker checks hide Intro Skipper segments that are plainly wrong:

- credits shorter than 45 s ending over a minute before another credits marker
  (an 11-second music match under a finale's last scene, real credits later);
- credits in the first quarter of the runtime (opening credits);
- credits under a minute followed by minutes of dialogue (the show isn't over);
- credits that are mostly dialogue (not theme lyrics) with other credits later
  (a dark scene the black-frame check mistook for credits);
- an intro taken from chapter names or an old analysis that's mostly dialogue
  heard in no other episode (theme lyrics repeat every week; dialogue doesn't).

Every rule leaves a marker alone when in doubt.
"""

import re

from .recaps import (
    MAX_RECAP,
    SNAP_AFTER,
    SNAP_BEFORE,
    Recap,
    last_of_run,
    quoted,
    spoken_end,
    words,
)

# Reliable in a sample of 1,095 transcripts; bare "next time", "next week" or
# "coming up" are mostly dialogue ("Maybe next time") or sign-offs.
PREVIEW_OPENER = re.compile(
    r"\b(scenes from (our|the) next episode|next time,?\s+on|next week,?\s+on|"
    r"coming up next,?\s+on|on the next episode of|next episode[,:]|"
    r"sneak peek (at|of) next week)",
    re.IGNORECASE,
)
# A bare "next time"/"next week" (see the module's notes): not in "see you
# next time", "maybe next time", "better luck next time", "join us again next
# week"…, nor followed by someone doing something ("Next time I see you").
BARE_OPENER = re.compile(
    r"(?<!\byou )(?<!\bmaybe )(?<!\buntil )(?<!\bluck )(?<!\bthe )(?<!\bno )"
    r"(?<!\bin )(?<!\bfor )(?<!\bthat )(?<!\bby )(?<!\bat )(?<!\bof )"
    r"(?<!\bthan )(?<!\bbe )(?<!\ball )(?<!\bagain )(?<!\bus )"
    r"\bnext (time|week)\b(?!')"
    r"(?!,?\s+(i|i'll|i'm|i'd|you|you'll|you're|we|we'll|we're|he|she|they|maybe)\b)",
    re.IGNORECASE,
)
BARE_SEARCH = 120.0  # a bare opener must be this close to the end
PREVIEW_SEARCH = 360.0  # the opener must be this close to the end
PREVIEW_LENGTH = 120.0  # previews are looked for this far after the opener
PREVIEW_TO_END = 20.0  # a preview within this of the end runs to the end
MODEL_PREVIEW_MAX = 45.0  # an end the model picks is at most this far from the start
MIN_PREVIEW = 8.0

SHORT_CREDITS = 45.0  # a duplicate this short before the real credits is a false match
DIALOGUE_CREDITS = 60.0  # credits shorter than this are checked for dialogue after
DUPLICATE_GAP = 60.0
EARLY_SHARE = 0.25
DIALOGUE_TAIL = 150.0  # this much episode left after short credits…
DIALOGUE_AFTER = 120.0  # …and this window after them…
DIALOGUE_LINES, DIALOGUE_SECONDS = 4, 20.0  # …holding this much speech
INTRO_DIALOGUE_SHARE = 0.4
INTRO_DIALOGUE_LINES = 3
CHECKED_INTRO_SOURCES = {"Chapter", "Unknown"}
OUTRO_TRANSCRIBE = DIALOGUE_AFTER  # seconds transcribed after a suspect outro


def preview_opener(segments, duration):
    """The line announcing a preview, or None: a "Next time on…" near the end,
    else a bare "Next time…" (bare_opener) closer to it."""
    return next(
        (
            s
            for s in segments
            if s.start >= duration - PREVIEW_SEARCH and PREVIEW_OPENER.search(s.text)
        ),
        None,
    ) or next(
        (
            s
            for s in segments
            if s.start >= duration - BARE_SEARCH and bare_opener(s.text) is not None
        ),
        None,
    )


def bare_opener(text: str) -> int | None:
    """Where a bare "Next time…" starts in a line, or None. It has to begin
    what's said ("Next time, the five remaining bakers", "Next time..."), not
    end a sentence ("We'll be back next week.")."""
    for match in BARE_OPENER.finditer(text):
        rest = text[match.end() :]
        if re.match(r"\s*(\.\.\.|…)", rest):
            return match.start()
        sentence = re.split(r"(?<!\.)[.?!](?!\.)", rest)[0]
        if len(re.findall(r"[\w']+", sentence)) >= 2:
            return match.start()
    return None


def _opener_at(line) -> float:
    """When the sentence announcing the preview starts: speech recognition
    often runs it on from the line before ("…good enough for me. Next time…"),
    so from where it falls in its line."""
    match = PREVIEW_OPENER.search(line.text)
    at = match.start() if match else bare_opener(line.text) or 0
    stops = [m.end() for m in re.finditer(r"[.?!]+\s+", line.text[:at])]
    at = stops[-1] if stops else 0
    return line.start + (line.end - line.start) * at / max(len(line.text), 1)


def find_preview(
    segments,
    duration,
    *,
    later=frozenset(),
    choose_last_line=None,
    confirm=None,
    scenes=(),
) -> Recap | None:
    """The preview's span, or None when there's none or its end is unclear.

    ``later`` is recaps.earlier_grams() of the next episode(s); for the model,
    ``choose_last_line(lines)`` returns the index of the preview's last line and
    ``confirm(lines)`` whether lines are a preview (True/False/None).
    """
    tail = [s for s in segments if s.start >= duration - PREVIEW_SEARCH]
    first = preview_opener(segments, duration)
    if first is None:
        return None
    bare = PREVIEW_OPENER.search(first.text) is None
    # A narrated "Next time…" quotes nobody word for word (the narrator talks
    # over the clips), so the model's yes can stand in for a quoted clip;
    # a bare "next week" is mostly a host's sign-off, so it can't.
    narrated = (
        bare
        and confirm is not None
        and choose_last_line is not None
        and re.match(r"next time", first.text[bare_opener(first.text) :], re.IGNORECASE)
        is not None
    )
    lines = [s for s in tail if first.start <= s.start <= first.start + PREVIEW_LENGTH]
    start = max(_opener_at(first) - 0.5, 0.0)
    found = _find_end(
        start,
        lines,
        duration,
        later,
        choose_last_line,
        scenes,
        need_anchor=bare and not narrated,
    )
    if found is None or confirm is None or not (bare or found.source == "model"):
        return found
    span = [s for s in segments if found.start <= s.start < found.end]
    return found if confirm(span) is True else None


def _find_end(
    start, lines, duration, later, choose_last_line, scenes, need_anchor=False
):
    """Where the preview stops: the model's pick (around the last clip quoted in
    the next episode, when known); without the model, that clip, or the end of
    the file when the preview runs into it. With ``need_anchor`` (a bare
    opener), None unless a clip is quoted in the next episode."""
    anchor = last_of_run(lines[1:], later) if len(lines) > 1 else None
    if need_anchor and anchor is None:
        return None
    candidates = (
        [s for s in lines if anchor.start <= s.start <= anchor.end + 30]
        if anchor
        else lines
    )
    source = "next episode" if anchor else "model"
    end = None
    if choose_last_line is not None:
        try:
            index = choose_last_line(candidates)
        except Exception:  # noqa: BLE001 - fall back to the evidence alone
            index = None
        if isinstance(index, int) and 0 <= index < len(candidates):
            end = spoken_end(candidates[index])
    if end is None:
        if anchor is not None:
            end = spoken_end(anchor)
        elif lines[-1].end >= duration - PREVIEW_TO_END:
            end = lines[-1].end
        else:
            return None
    if source == "model":
        end = min(end, start + MODEL_PREVIEW_MAX)  # don't run into a final scene
    if end >= duration - PREVIEW_TO_END and end >= lines[-1].end:
        return _span(start, duration, "runs to the end", scenes=())
    return _span(start, end, source, scenes)


def _span(start, end, source, scenes) -> Recap | None:
    near = [t for t in scenes if end - SNAP_BEFORE <= t <= end + SNAP_AFTER]
    if near:
        end = min(near, key=lambda t: abs(t - end))
    if not MIN_PREVIEW <= end - start <= MAX_RECAP:
        return None
    return Recap(round(start, 3), round(end, 3), source)


# --- Checks on Intro Skipper's markers ---------------------------------------


def suspect_outros(credits: list[dict], duration: float) -> list[dict]:
    """Short credits ending long before the episode does: worth a dialogue check."""
    return [
        c
        for c in credits
        if c["End"] - c["Start"] < DIALOGUE_CREDITS
        and duration - c["End"] >= DIALOGUE_TAIL
    ]


def bad_outros(
    credits: list[dict], duration: float, speech_after=None, other_grams=None
) -> list[tuple]:
    """(segment, reason) for credits markers that are plainly wrong.

    ``speech_after(start, end)`` returns transcript lines in that span, or None
    when there's no transcript for it (then those rules are skipped);
    ``other_grams`` (recaps.said_in of other episodes) tells theme lyrics from
    dialogue.
    """
    bad = []
    for c in credits:
        length = c["End"] - c["Start"]
        if c["Start"] < duration * EARLY_SHARE:
            bad.append((c, "credits in the first quarter (opening credits)"))
            continue
        later = [
            o for o in credits if o is not c and o["Start"] >= c["End"] + DUPLICATE_GAP
        ]
        if length < SHORT_CREDITS and later:
            bad.append((c, "a short match well before the real credits"))
            continue
        followed = any(o is not c and o["Start"] >= c["End"] for o in credits)
        if followed and speech_after is not None and other_grams:
            inside = speech_after(c["Start"], c["End"])
            unique = [s for s in inside or [] if not quoted(s, other_grams)]
            seconds = sum(
                min(s.end, c["End"]) - max(s.start, c["Start"]) for s in unique
            )
            if (
                len(unique) >= DIALOGUE_LINES
                and seconds >= INTRO_DIALOGUE_SHARE * length
            ):
                bad.append((c, "mostly dialogue, with the real credits later"))
                continue
        if c in suspect_outros(credits, duration) and speech_after is not None:
            lines = speech_after(c["End"], c["End"] + DIALOGUE_AFTER)
            if lines is None:
                continue
            seconds = sum(
                min(s.end, c["End"] + DIALOGUE_AFTER) - max(s.start, c["End"])
                for s in lines
            )
            if len(lines) >= DIALOGUE_LINES and seconds >= DIALOGUE_SECONDS:
                bad.append((c, "dialogue continues for minutes after it"))
    return bad


TALK_SECONDS = 20.0  # this much unique dialogue inside a credits marker…
CREDITS_LEFT = 10.0  # …moves its start past the talking, unless less than this is left
TRIM_MIN = 15.0  # (and only when that moves it by at least this much)
TALK_PAD = 1.0


def talk_in_credits(
    credits: list[dict], speech_after, other_grams=None, ignore=()
) -> list[tuple]:
    """(segment, new_start, reason) for credits markers people are still talking in.

    Credits start once the dialogue stops. A fingerprint match can run minutes
    into the episode (a recurring music cue); its credits really begin after the
    last line spoken inside it, or not at all when the talking runs to the end
    (``new_start`` None). Lines quoted from other episodes (theme lyrics) and
    lines inside ``ignore`` spans (a marked preview) don't count.
    """
    if speech_after is None:
        return []
    found = []
    for c in credits:
        start, end = c["Start"], c["End"]
        inside = speech_after(start, end)
        if not inside:
            continue
        spoken = [
            s
            for s in inside
            if not (other_grams and quoted(s, other_grams))
            and not any(a <= s.start < b for a, b in ignore)
        ]
        seconds = sum(max(0.0, min(s.end, end) - max(s.start, start)) for s in spoken)
        if len(spoken) < DIALOGUE_LINES or seconds < TALK_SECONDS:
            continue
        talk_ends = max(min(s.end, end) for s in spoken) + TALK_PAD
        if end - talk_ends < CREDITS_LEFT:
            found.append((c, None, "dialogue runs to the end, so there are no credits"))
        elif talk_ends - start >= TRIM_MIN:
            found.append(
                (c, talk_ends, f"dialogue continues to {_clock(talk_ends - TALK_PAD)}")
            )
    return found


SCENE_LINES = 2  # lines of talking once the credit lettering has gone…
SCENE_TALK = 4.0  # …this many seconds of it: a scene after (or between) the credits
SCENE_WORDS = 3  # a line this short ("missing you") may be a song's last words


def scene_after(lines, lettered, end, other_grams=None) -> float | None:
    """Where the lettering stops before a scene: talking heard after a
    stretch of credit lettering (``lettered``, (start, end) spans) and before
    the next one, or the end. Skip Credits then stops there, so the scene
    after the credits (or between them) is seen. Lines quoted from other
    episodes (theme lyrics) don't count."""
    spoken = [
        s
        for s in lines
        if len(words(s.text)) >= SCENE_WORDS
        and not (other_grams and quoted(s, other_grams))
        and not any(a <= s.start < b for a, b in lettered)
    ]
    for (_a, b), after in zip(lettered, [*[a for a, _ in lettered[1:]], end]):
        talk = [s for s in spoken if b <= s.start < after]
        seconds = sum(min(s.end, after) - s.start for s in talk)
        if len(talk) >= SCENE_LINES and seconds >= SCENE_TALK:
            return b
    return None


def _clock(seconds: float) -> str:
    minutes, rest = divmod(int(seconds), 60)
    return f"{minutes}:{rest:02d}"


def bad_intros(intros: list[dict], segments, other_grams: set | None) -> list[tuple]:
    """(segment, reason) for intros that are mostly dialogue no other episode has.

    Only intros from chapter names or old analyses are checked; without other
    episodes to tell theme lyrics from dialogue (``other_grams`` None) none are.
    """
    if not other_grams:
        return []
    bad = []
    for intro in intros:
        if intro.get("Source") not in CHECKED_INTRO_SOURCES:
            continue
        start, end = intro["Start"], intro["End"]
        inside = [s for s in segments if s.start < end and s.end > start]
        unique = [s for s in inside if not quoted(s, other_grams)]
        seconds = sum(min(s.end, end) - max(s.start, start) for s in unique)
        if len(unique) >= INTRO_DIALOGUE_LINES and seconds >= INTRO_DIALOGUE_SHARE * (
            end - start
        ):
            bad.append((intro, "mostly dialogue, not a theme"))
    return bad
