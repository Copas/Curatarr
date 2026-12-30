"""Where an episode's end credits start, from what's on screen.

Intro Skipper finds most credits by their music, but its start is usually a
few seconds late, and it misses credits whose music changes every week. Two
pictures help:

- Credit lettering: thin bright strokes on a darker ground, second after
  second, up to (nearly) the end. The credits are the last long stretch of it.
- Picture breaks: credits nearly always begin at a fade to black or a hard cut,
  so a start is moved back to the break that leads into it.

The start is the earlier of Intro Skipper's start and the lettering's, each
moved to its break. On episodes labelled by eye this put 26 of 33 starts
within 3 seconds (Intro Skipper: 9) and 11 of 16 unseen ones (Intro Skipper:
4), never early: a late start only shows a little of the credits, an early
one would skip the end of the show.

Credits in parts (the original credits, a streaming service's logo, then the
dubbing credits) are one stretch when what's between them is a short spell
of black: the logo breaks the lettering for longer than GAP, and the last
part alone would start the skip a minute or more late.

Logos in colour or on white (a studio's, a streaming service's) join them too
when the part before is long and on black: those are the credits themselves,
and no scene has that much lettering on black.

A card of a name or two on black counts too, though its few small letters
fall short of TEXT: a frame almost entirely black is no scene from the show.
So does grey lettering on black, too faint for the usual test. The picture can
stop well before the file does (a longer soundtrack); the credits then run to
where the picture ends.

Intro Skipper's start is too early when the credits' music begins under the
last scene. When the lettering starts on black, some way after it, with none
seen in between, the credits start with the lettering.

Short end cards with no lettering (a logo, a title) aren't found; Intro
Skipper's marker is then left as it is.
"""

import os
import tempfile
from dataclasses import dataclass

from . import throttle
from .mediafile import MediaToolError, required_tool

TAIL = 360.0  # seconds at the end looked at for lettering
TEXT = 600  # stroke pixels in a frame with credit lettering
CARD_TEXT = 100  # …or, on a frame that's black around it, this few (a name card)
CARD_DARK = 12  # a black ground: nine pixels in ten at most this bright
FAINT, FAINT_EDGE = 50, 25  # grey lettering on black: this bright, by this much
GAP = 6  # seconds without, inside the credits (logo cards, a last shot)
MIN_RUN = 10  # seconds of lettering, at least
JOIN_GAP = 15  # parts of the credits this far apart are joined…
JOIN_DARK = 16  # …when the seconds between are mostly this dark (mean brightness)
LOGO_GAP = 25  # …or this far apart, whatever is between (logos), when the part
LOGO_AFTER = 15  # before is at least this long and mostly on black
LATER_MIN = 12.0  # lettering this long after Intro Skipper's start moves it later…
LATER_MAX = 60.0  # …up to this long
SPAN_JOIN = 10  # lettering this far apart is one stretch of credits on screen…
SPAN_PAD = 2  # …taken to start and end this much sooner and later
END_SLACK = 40.0  # the lettering may stop this short of the end (logos)
BACK = 8.0  # a start moves back to a break at most this far…
AHEAD = 0.5  # …or forward this far (further, it can land on a fade between
# credit cards: credits already showing)
TEXT_W, TEXT_H = 480, 270
BREAK_RATE = 10
BREAK_W, BREAK_H = 64, 36
DARK = 12  # a black frame: even its brightest pixels (98th percentile)
BRIGHT = 225  # a white flash: mean brightness
CUT = 28  # mean change from the frame before at a hard cut


@dataclass(frozen=True)
class Found:
    start: float
    how: str  # "lettering" or "Intro Skipper", and the break it moved to
    on_black: bool = False  # lettering that starts on black: surely the credits


def frames(path, start, seconds, fps, width, height):
    """Grey frames of a stretch of the file, as a (n, height, width) array."""
    import numpy as np

    from . import adaptive

    with tempfile.TemporaryDirectory(prefix="curatarr-frames-") as folder:
        out = os.path.join(folder, "frames.raw")

        def run(hardware):
            return throttle.run(
                [required_tool("ffmpeg"), "-hide_banner", "-nostats", "-nostdin",
                 "-v", "error", "-y"]
                + (["-hwaccel", "auto"] if hardware else [])
                + ["-ss", f"{max(start, 0):.3f}", "-t", f"{seconds:.3f}", "-i", path,
                   "-map", "0:V:0", "-an", "-sn", "-dn",
                   "-vf", f"fps={fps},scale={width}:{height},format=gray",
                   "-f", "rawvideo", out],
                timeout=900,
            )  # fmt: skip

        result = run(hardware=not adaptive.leave_decoder)
        if result.returncode != 0 and not adaptive.leave_decoder:
            result = run(hardware=False)
        if result.returncode != 0:
            raise MediaToolError(
                "Reading the picture failed: "
                + (result.stderr.strip().splitlines() or ["unknown error"])[-1][:200]
            )
        raw = np.fromfile(out, np.uint8)
    size = width * height
    return raw[: len(raw) // size * size].reshape(-1, height, width)


def strokes(pic, bright=150, edge=60):
    """Bright pixels with a darker one 1 or 2 pixels away on each side: the
    thin strokes of lettering."""
    import numpy as np

    p = pic.astype(np.int16)
    out = np.zeros(p.shape, bool)
    for d in (1, 2):
        left = np.zeros_like(p)
        left[:, d:] = p[:, :-d]
        for e in (1, 2):
            right = np.zeros_like(p)
            right[:, :-e] = p[:, e:]
            out |= (p >= bright) & (p - left >= edge) & (p - right >= edge)
    return out


def text_score(pic, bright=150, edge=60) -> int:
    """Stroke pixels in rows holding at least a few (lines of lettering)."""
    per_row = strokes(pic, bright, edge).sum(axis=1)
    return int(per_row[per_row >= 4].sum())


def on_black(pic) -> bool:
    import numpy as np

    return bool(np.percentile(pic, 90) <= CARD_DARK)


def credit_score(pic) -> int:
    """text_score, with a card of a few names on black, or faint lettering
    there, counted as lettering."""
    score = text_score(pic)
    if score >= TEXT or not on_black(pic):
        return score
    if score >= CARD_TEXT or text_score(pic, FAINT, FAINT_EDGE) >= CARD_TEXT:
        return TEXT
    return score


def last_run(scores, offset, duration, brightness=None, black=None) -> float | None:
    """The start of the last stretch of lettering (one score a second from
    ``offset``) that runs to within END_SLACK of the end. With each second's
    ``brightness``, an earlier stretch joins it across a short dark spell; with
    whether each second is on ``black``, a long one on black joins it across
    logos."""
    runs = []
    for i, score in enumerate(scores):
        if score < TEXT:
            continue
        if runs and i - runs[-1][1] <= GAP:
            runs[-1][1] = i
        else:
            runs.append([i, i])
    runs = [r for r in runs if r[1] - r[0] + 1 >= MIN_RUN]
    if not runs or offset + runs[-1][1] < duration - END_SLACK:
        return None
    last = len(runs) - 1
    while brightness is not None and last > 0:
        a, b = runs[last - 1]
        between = sorted(brightness[b + 1 : runs[last][0]])
        dark = len(between) <= JOIN_GAP and between[len(between) // 2] <= JOIN_DARK
        cards = (
            black is not None
            and len(between) <= LOGO_GAP
            and b - a + 1 >= LOGO_AFTER
            and sum(black[a : b + 1]) * 2 > b - a + 1
        )
        if not (dark or cards):
            break
        last -= 1
    return offset + runs[last][0]


def spans(scores, offset, join=SPAN_JOIN, pad=SPAN_PAD) -> list[tuple[float, float]]:
    """(start, end) of each stretch of lettering (one score a second from
    ``offset``), stretches up to ``join`` seconds apart taken as one (credits
    shown beside the show's pictures), each widened by ``pad``."""
    found = []
    for i, score in enumerate(scores):
        if score < TEXT:
            continue
        if found and i - found[-1][1] <= join:
            found[-1][1] = i
        else:
            found.append([i, i])
    return [(offset + a - pad, offset + b + 1 + pad) for a, b in found]


def lettered_spans(path, start, end) -> list[tuple[float, float]]:
    """The stretches from ``start`` to ``end`` with credit lettering on screen."""
    pics = frames(path, start, max(end - start, 0.0), 1, TEXT_W, TEXT_H)
    return spans([credit_score(p) for p in pics], start)


def lettering_start(path, duration) -> float | None:
    start = max(duration - TAIL, 0.0)
    pics = frames(path, start, duration - start, 1, TEXT_W, TEXT_H)
    return last_run(
        [credit_score(p) for p in pics],
        start,
        min(duration, start + len(pics)),  # the picture can end before the file
        [float(p.mean()) for p in pics],
        [on_black(p) for p in pics],
    )


def starts_later(path, guess, letters) -> bool:
    """Whether the credits start at ``letters``, not at the earlier ``guess``:
    the lettering starts on black, and there's none between the two."""
    if not LATER_MIN <= letters - guess <= LATER_MAX:
        return False
    before = frames(path, guess, letters - guess - 1, 1, TEXT_W, TEXT_H)
    after = frames(path, letters, 5, 1, TEXT_W, TEXT_H)
    return (
        len(after) > 0
        and all(on_black(p) for p in after)
        and not any(credit_score(p) >= CARD_TEXT for p in before)
    )


def find_breaks(pics, start) -> list[tuple[float, str]]:
    """(time, "black" | "white" | "cut") for frames at BREAK_RATE from start."""
    import numpy as np

    if not len(pics):
        return []
    pics = pics.astype(np.int16)
    bright = pics.mean(axis=(1, 2))
    top = np.percentile(pics.reshape(len(pics), -1), 98, axis=1)
    change = np.r_[0, np.abs(np.diff(pics, axis=0)).mean(axis=(1, 2))]
    found, n = [], 0
    while n < len(pics):
        for kind, test in (("black", top <= DARK), ("white", bright >= BRIGHT)):
            if test[n]:
                found.append((start + n / BREAK_RATE, kind))
                while n < len(pics) and test[n]:
                    n += 1
                break
        else:
            if change[n] >= CUT:
                found.append((start + n / BREAK_RATE, "cut"))
            n += 1
    return found


def blacks(pics, start, level=DARK) -> list[tuple[float, float]]:
    """(start, seconds) of each run of black frames at BREAK_RATE from start:
    frames whose brightest pixels (98th percentile) are at most ``level``."""
    import numpy as np

    if not len(pics):
        return []
    dark = np.percentile(pics.reshape(len(pics), -1), 98, axis=1) <= level
    found, n = [], 0
    while n < len(dark):
        if dark[n]:
            m = n
            while m < len(dark) and dark[m]:
                m += 1
            found.append((start + n / BREAK_RATE, (m - n) / BREAK_RATE))
            n = m
        else:
            n += 1
    return found


def blacks_near(path, start, seconds, level=DARK) -> list[tuple[float, float]]:
    """The runs of black frames in a stretch of the file."""
    return blacks(
        frames(path, start, seconds, BREAK_RATE, BREAK_W, BREAK_H), start, level
    )


def snap(t, found) -> tuple[float, str]:
    """The break leading into ``t``: the nearest fade to black, else white
    flash, else hard cut; ``t`` itself when there's none."""
    for kind in ("black", "white", "cut"):
        near = [b for b, k in found if k == kind and t - BACK <= b <= t + AHEAD]
        if near:
            return min(near, key=lambda b: abs(b - t)), kind
    return t, ""


def snapped(path, t) -> tuple[float, str]:
    a = max(t - BACK, 0.0)
    pics = frames(path, a, BACK + AHEAD, BREAK_RATE, BREAK_W, BREAK_H)
    return snap(t, find_breaks(pics, a))


def credits_start(path, duration, guess=None) -> Found | None:
    """Where the end credits start: the earlier of ``guess`` (Intro Skipper's
    start) and the lettering's, each moved to its break; the lettering's when
    the guess is plainly early (starts_later)."""
    options = []
    if guess is not None:
        t, kind = snapped(path, guess)
        options.append(
            Found(
                t,
                f"the marker there, moved to a {kind}" if kind else "the marker there",
            )
        )
    letters = lettering_start(path, duration)
    if letters is not None:
        t, kind = snapped(path, letters)
        if options and starts_later(path, options[0].start, letters):
            options.clear()
        options.append(
            Found(
                t,
                f"credit lettering, from a {kind}" if kind else "credit lettering",
                kind == "black",
            )
        )
    return min(options, key=lambda f: f.start) if options else None
