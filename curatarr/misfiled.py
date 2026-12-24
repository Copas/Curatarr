"""Episodes Sonarr filed under the wrong episode.

A release numbered one way and read another (scene numbering applied to a
release already numbered the TVDB way, a special counted into the season)
lands on another episode's slot and is renamed to match. Two independent
pieces of evidence say which episode a file really is:

- **its download's name.** Sonarr's import history keeps it, and it often
  carries the episode's title ("…S03E02.Blood.in.the.Water…") even when the
  number was misread;
- **what's said in it.** Its transcript (from chapter, skip-marker or
  subtitle work) is scored against every episode's title and summary.

When the name gives another episode's title and the transcript fits that
episode best, the file is moved there in Sonarr (Settings → Automatic does it
unattended). When that slot already has a file, the file there must be shown
to be the same episode before the worse copy is deleted; a file there that's
itself waiting to move elsewhere is moved first. When the transcript fits the
episode the file is filed under, the name was wrong and nothing is listed.
Anything less certain is listed on Problems for a person.

The vacated episode is searched for again, unless the show uses scene
numbering and the release's own number was the other episode's: then a
search would ask indexers for that number and bring the mix-up straight
back, so it's unmonitored instead.

The other way round, Sonarr can have a file right and its *name* wrong: a
special refiled where it belongs that kept the season episode's name. Jellyfin
numbers episodes from the name alone, so it shows the wrong one. Every file's
name is compared with Sonarr's number, a few seconds' worth of shows at a time
(_misnamed), and Sonarr renames the ones that differ.
"""

import difflib
import os
import re
import time
from datetime import timedelta

from . import db, own_subtitles
from .identity import MIN_SCORE, scores
from .integrations import IntegrationError
from .models import ChapterState, MediaIdentity, MediaPart, utcnow

KEY = "misfiled_episodes"
EVERY = timedelta(minutes=30)
RECENT = timedelta(days=14)
RUN_SECONDS = 20
FIXES_PER_RUN = 2
COMMAND_SECONDS = 180  # moving a file across a network share takes a while
FIXES = {"move", "replace", "discard", "redownload", "remove", "rename"}
NAME_SECONDS = 5  # comparing names with Sonarr, each time it looks
AGAIN_AFTER = timedelta(days=7)  # one automatic download again per episode
CLEAR = 1.15  # the fitting episode must beat every other by this much
OVER_OWN = 1.25  # …and the one it's filed under by this much
RUN = 3  # files in a row, each the same number of slots off: a misnumbered release

_NOISE = re.compile(
    r"[ ._-](?:\d{3,4}p|MULTi|FiNAL|HEVC|AV1|x26[45]|h\.?26[45]|WEB|WEBRip|WEB-DL|"
    r"BluRay|HDTV|EAC3|AAC|DDP?|REPACK|PROPER|AMZN|NF|ATVP|DSNP|HMAX|MAX|HULU|"
    r"iNTERNAL)\b",
    re.IGNORECASE,
)
_SOURCE_RANK = {
    "unknown": 0,
    "dvd": 1,
    "television": 2,
    "televisionraw": 3,
    "webrip": 4,
    "web": 5,
    "bluray": 6,
    "blurayraw": 7,
}


class _Changed(ValueError):
    """Sonarr's episodes aren't as they were when the problem was found."""


# Release names -------------------------------------------------------------


def norm(text) -> str:
    return re.sub(r"[^a-z0-9]+", "", (text or "").lower())


def titles_agree(a, b) -> bool:
    a, b = norm(a), norm(b)
    if not a or not b:
        return False
    if a == b or (min(len(a), len(b)) >= 6 and (a in b or b in a)):
        return True
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.8


def release_title(name) -> str:
    """The episode title in a release name: "Jail Break" from
    Show.S01E49.Jail.Break.1080p.WEB…"""
    stem = os.path.splitext(os.path.basename(name or ""))[0]
    match = re.search(r"S\d+E\d+(?:-?E?\d+)*[ ._-]+(.*)", stem, re.IGNORECASE)
    if not match:
        return ""
    return re.sub(r"[._]", " ", _NOISE.split(match[1])[0]).strip(" -")


def release_number(name) -> str | None:
    match = re.search(r"S(\d+)E(\d+)", os.path.basename(name or ""), re.IGNORECASE)
    return f"S{int(match[1]):02}E{int(match[2]):02}" if match else None


def name_codes(name) -> set[str]:
    """Every episode number in a file name: S01E01-E02 is both."""
    match = re.search(
        r"S(\d+)((?:[ ._-]?E\d+)(?:-?E?\d+)*)",
        os.path.basename(name or ""),
        re.IGNORECASE,
    )
    if not match:
        return set()
    return {f"S{int(match[1]):02}E{int(n):02}" for n in re.findall(r"\d+", match[2])}


def code(episode) -> str:
    return (
        f"S{int(episode.get('seasonNumber') or 0):02}"
        f"E{int(episode.get('episodeNumber') or 0):02}"
    )


def _rank(quality) -> tuple[int, int]:
    inner = (quality or {}).get("quality") or {}
    source = str(inner.get("source") or "").lower()
    return int(inner.get("resolution") or 0), _SOURCE_RANK.get(source, 0)


def _quality_name(quality) -> str:
    return ((quality or {}).get("quality") or {}).get("name") or "unknown quality"


# Transcripts ---------------------------------------------------------------


def _transcript(episode_id) -> str | None:
    from .enrichment import cache_dir
    from .transcribe import load

    state = (
        db.session.query(ChapterState)
        .join(MediaPart, ChapterState.media_part_id == MediaPart.id)
        .filter(
            MediaPart.sonarr_episode_id == episode_id,
            MediaPart.has_file.is_(True),
            ChapterState.transcript_key.isnot(None),
        )
        .first()
    )
    if state is None:
        return None
    hit = load(cache_dir() / "transcripts" / f"{state.transcript_key}.json")
    if not hit:
        return None
    # Recaps and previews are clips of other episodes; leave them out.
    spans = [
        (start, end)
        for start, end in (
            (state.recap_start, state.recap_end),
            (state.preview_start, state.preview_end),
        )
        if end is not None
    ]
    return " ".join(
        s.text for s in hit[0] if not any(a <= s.start < b for a, b in spans)
    )


def _fit(text, episodes, own_id, other_id) -> dict:
    """How well a transcript fits each episode of the season (and the other
    episode, if it's in another season)."""
    own = next(e for e in episodes if e["id"] == own_id)
    summaries = {
        e["id"]: f"{e.get('title') or ''}. {e.get('overview') or ''}"
        for e in episodes
        if e.get("seasonNumber") == own.get("seasonNumber") or e["id"] == other_id
    }
    return scores(text or "", summaries)


def fits(text, episodes, own_id, other_id) -> str:
    """Which of two episodes a transcript is: "other" when it fits the other
    episode best, clearly; "own" when it fits its own best, clearly; else
    "unsure". Scored against the whole season (and the other episode, if it's
    in another season), so vague summaries can't win by default."""
    fit = _fit(text, episodes, own_id, other_id)
    if own_id not in fit or other_id not in fit:
        return "unsure"
    order = sorted(fit, key=fit.get, reverse=True)
    best, top = order[0], fit[order[0]]
    second = fit[order[1]] if len(order) > 1 else 0.0
    if top < MIN_SCORE or top < CLEAR * second:
        return "unsure"
    if best == other_id and top >= OVER_OWN * fit[own_id]:
        return "other"
    if best == own_id:
        return "own"
    return "unsure"


def own_fit(text, episodes, own_id) -> str:
    """Whether a transcript is the episode it's filed under, when the name
    gives no single other episode: "own" when it fits its own best, clearly;
    "not_own" when another episode of the season clearly fits better; else
    "unsure" (a file of another show fits none of them well)."""
    fit = _fit(text, episodes, own_id, own_id)
    if own_id not in fit:
        return "unsure"
    order = sorted(fit, key=fit.get, reverse=True)
    best, top = order[0], fit[order[0]]
    second = fit[order[1]] if len(order) > 1 else 0.0
    if top < MIN_SCORE or top < CLEAR * second:
        return "unsure"
    if best == own_id:
        return "own"
    return "not_own" if top >= OVER_OWN * fit[own_id] else "unsure"


def leaning(text, episodes, own_id, other_id) -> str | None:
    """ "other" or "own" when that episode fits a transcript best of all,
    however narrowly; else None. Too weak alone, but a run of files all
    leaning the same way is evidence (see _confirm_runs)."""
    fit = _fit(text, episodes, own_id, other_id)
    if not fit:
        return None
    best = max(fit, key=fit.get)
    if fit[best] < MIN_SCORE:
        return None
    return {other_id: "other", own_id: "own"}.get(best)


def _confirm_runs(found) -> None:
    """Confirm misfiled files that come as a run.

    A release numbered from another starting point (a pilot counted into the
    season, a special left out) puts a run of files each the same number of
    slots from where it belongs. Episode summaries are often too alike to
    settle any one of them clearly, but RUN or more files in a row, each named
    for the episode that offset away and each leaning towards it, none fitting
    where it's filed, settle the run. So does the file just before it, filed
    into another season's empty slot (the pilot itself) when nothing it says
    places it where it's filed.
    """
    groups: dict = {}
    for finding in found.values():
        if finding.get("to_id") and finding.get("verdict") in {"other", "unsure"}:
            key = (finding["series_id"], finding["from_season"])
            groups.setdefault(key, {})[finding["from_number"]] = finding

    def offset(finding):
        if finding["to_season"] != finding["from_season"]:
            return None
        return finding["to_number"] - finding["from_number"]

    for slots in groups.values():
        runs, current = [], []
        for number in sorted(slots):
            finding = slots[number]
            step = offset(finding)
            if (
                current
                and step is not None
                and number == current[-1]["from_number"] + 1
                and step == offset(current[-1])
            ):
                current.append(finding)
                continue
            if current:
                runs.append(current)
            current = [finding] if step is not None else []
        if current:
            runs.append(current)
        for run in runs:
            if len(run) < RUN or not all(
                f["verdict"] == "other" or f.get("leans") == "other" for f in run
            ):
                continue
            for finding in run:
                if finding["verdict"] == "unsure":
                    finding |= {"verdict": "other", "by": "run", "run": len(run)}
            head = slots.get(run[0]["from_number"] - 1)
            if (
                head is not None
                and head["verdict"] == "unsure"
                and offset(head) is None
                and not head["target_file_id"]
                and head.get("leans") != "own"
            ):
                head |= {"verdict": "other", "by": "run", "run": len(run)}


# Finding them ----------------------------------------------------------------


def _findings(sonarr, now) -> dict:
    """{file id: finding} for recent imports whose download name gives another
    episode's title."""
    since = (now - RECENT).strftime("%Y-%m-%dT%H:%M:%SZ")
    records = sonarr.imports_since(since) or []
    series = {s["id"]: s for s in sonarr.series() or []}
    episodes_by_series, files_by_series, found = {}, {}, {}
    for record in records:
        data = record.get("data") or {}
        dropped = data.get("droppedPath") or record.get("sourceTitle") or ""
        linked = record.get("episode") or {}
        got = release_title(dropped)
        if len(norm(got)) < 5 or titles_agree(got, linked.get("title")):
            continue
        try:
            file_id = int(data.get("fileId") or 0)
        except (TypeError, ValueError):
            continue
        series_id = record.get("seriesId")
        if not file_id or file_id in found or series_id not in series:
            continue
        if series_id not in episodes_by_series:
            episodes_by_series[series_id] = sonarr.episodes(series_id) or []
            files_by_series[series_id] = {
                f["id"]: f for f in sonarr.episode_files(series_id) or []
            }
        episodes = episodes_by_series[series_id]
        current = next((e for e in episodes if e.get("id") == linked.get("id")), None)
        if current is None or current.get("episodeFileId") != file_id:
            continue  # fixed, replaced or deleted since the import
        matches = [
            e
            for e in episodes
            if e["id"] != current["id"] and titles_agree(got, e.get("title"))
        ]
        if not matches:
            continue
        show = series[series_id]
        finding = {
            "series_id": series_id,
            "series_title": show.get("title") or "",
            "folder": os.path.basename(str(show.get("path") or "").rstrip("/")),
            "file_id": file_id,
            "download": os.path.basename(dropped),
            "from_id": current["id"],
            "from_code": code(current),
            "from_title": current.get("title") or "",
            "from_monitored": bool(current.get("monitored")),
            "file_quality": _quality_name(
                (files_by_series[series_id].get(file_id) or {}).get("quality")
            ),
        }
        if len(matches) > 1:
            finding["verdict"] = "ambiguous"
            finding["candidates"] = [f"{code(e)} “{e.get('title')}”" for e in matches]
            finding["named"] = got
            text = _transcript(current["id"])
            finding["own_fit"] = (
                "no_transcript"
                if text is None
                else own_fit(text, episodes, current["id"])
            )
            if finding["own_fit"] == "own":
                continue  # what's said fits where it's filed: the name was wrong
            found[file_id] = finding
            continue
        target = matches[0]
        target_file = (
            files_by_series[series_id].get(target.get("episodeFileId"))
            if target.get("hasFile")
            else None
        )
        scene = bool(show.get("useSceneNumbering")) and release_number(dropped) == code(
            target
        )
        finding |= {
            "to_id": target["id"],
            "to_code": code(target),
            "to_title": target.get("title") or "",
            "target_file_id": int((target_file or {}).get("id") or 0),
            "target_quality": _quality_name((target_file or {}).get("quality")),
            "better_than_target": target_file is not None
            and _rank(files_by_series[series_id].get(file_id, {}).get("quality"))
            > _rank(target_file.get("quality")),
            "scene": scene,
        }
        finding |= {
            "from_season": current.get("seasonNumber"),
            "from_number": current.get("episodeNumber"),
            "to_season": target.get("seasonNumber"),
            "to_number": target.get("episodeNumber"),
        }
        text = _transcript(current["id"])
        finding["verdict"] = (
            "no_transcript"
            if text is None
            else fits(text, episodes, current["id"], target["id"])
        )
        if finding["verdict"] == "unsure":
            finding["leans"] = leaning(text, episodes, current["id"], target["id"])
        if target_file is not None:
            target_text = _transcript(target["id"])
            finding["target_is_target"] = target_text is not None and (
                fits(target_text, episodes, target["id"], current["id"]) == "own"
            )
        found[file_id] = finding
    _confirm_runs(found)
    _add_subtitle_findings(sonarr, series, episodes_by_series, files_by_series, found)
    return found


def _summaries_disagree(current, target, episodes) -> bool:
    """Whether what's said in a file clearly fits another episode's summary
    than the one its subtitle evidence names.

    Downloaded subtitles are found for a file's release, so a misnumbered
    release gets subtitles numbered the same wrong way: they agree with the
    file and point one episode off in the other direction. And evidence is
    kept by the file's name, which a file moved into that slot inherits. The
    episodes' own summaries are independent of both: when they clearly place
    the file where it's filed (it was moved there since), or at a third
    episode, the subtitles' word isn't taken.
    """
    text = _transcript(current["id"])
    if text is None:
        return False
    if fits(text, episodes, current["id"], target["id"]) == "own":
        return True
    fit = _fit(text, episodes, current["id"], target["id"])
    best = max(fit, key=fit.get) if fit else None
    return best not in (None, target["id"], current["id"]) and (
        fits(text, episodes, current["id"], best) == "other"
    )


def _subtitles_fit(state) -> bool:
    """Whether a file's own downloaded subtitles were found to match its
    speech: then it is the episode it's filed as."""
    files = ((state.subtitle_sync or {}).get("files") or {}).values()
    return any(entry.get("outcome") in {"in_sync", "resynced"} for entry in files)


def _add_subtitle_findings(sonarr, series, episodes_by_series, files_by_series, found):
    """Files the subtitle check found to be another episode: their own
    subtitles don't match what's said, and another episode's hold most of it
    (enrichment._other_episode). Independent of the download's name, so a
    release named for the right episode that holds another is caught too."""
    rows = (
        db.session.query(ChapterState, MediaPart, MediaIdentity)
        .join(MediaPart, ChapterState.media_part_id == MediaPart.id)
        .join(MediaIdentity, MediaPart.media_identity_id == MediaIdentity.id)
        .filter(
            ChapterState.subtitle_sync.isnot(None),
            MediaPart.kind == "episode",
            MediaPart.has_file.is_(True),
            MediaIdentity.sonarr_id.isnot(None),
        )
        .all()
    )
    for state, part, media in rows:
        evidence = (state.subtitle_sync or {}).get("episode")
        if not evidence or media.sonarr_id not in series:
            continue
        if evidence.get("file") != os.path.basename(part.file_path or ""):
            continue  # about a file that has since been replaced
        if (
            evidence.get("size")
            and part.size_bytes
            and evidence["size"] != (part.size_bytes)
        ):
            continue  # another file moved in under the same name
        series_id = media.sonarr_id
        if series_id not in episodes_by_series:
            episodes_by_series[series_id] = sonarr.episodes(series_id) or []
            files_by_series[series_id] = {
                f["id"]: f for f in sonarr.episode_files(series_id) or []
            }
        episodes = episodes_by_series[series_id]
        current = next(
            (
                e
                for e in episodes
                if e.get("seasonNumber") == part.season_number
                and e.get("episodeNumber") == part.episode_number
            ),
            None,
        )
        target = next(
            (
                e
                for e in episodes
                if e.get("seasonNumber") == part.season_number
                and e.get("episodeNumber") == evidence["fits"]
            ),
            None,
        )
        file_id = int((current or {}).get("episodeFileId") or 0)
        if not current or not target or not file_id or file_id in found:
            continue
        if _summaries_disagree(current, target, episodes):
            continue
        target_file = (
            files_by_series[series_id].get(target.get("episodeFileId"))
            if target.get("hasFile")
            else None
        )
        target_state = (
            db.session.query(ChapterState)
            .join(MediaPart, ChapterState.media_part_id == MediaPart.id)
            .filter(
                MediaPart.media_identity_id == media.id,
                MediaPart.season_number == part.season_number,
                MediaPart.episode_number == evidence["fits"],
                MediaPart.has_file.is_(True),
            )
            .first()
        )
        show = series[series_id]
        own_file = files_by_series[series_id].get(file_id, {})
        found[file_id] = {
            "series_id": series_id,
            "series_title": show.get("title") or "",
            "folder": os.path.basename(str(show.get("path") or "").rstrip("/")),
            "file_id": file_id,
            "download": os.path.basename(part.file_path or ""),
            "from_id": current["id"],
            "from_code": code(current),
            "from_title": current.get("title") or "",
            "from_monitored": bool(current.get("monitored")),
            "file_quality": _quality_name(own_file.get("quality")),
            "to_id": target["id"],
            "to_code": code(target),
            "to_title": target.get("title") or "",
            "target_file_id": int((target_file or {}).get("id") or 0),
            "target_quality": _quality_name((target_file or {}).get("quality")),
            "better_than_target": target_file is not None
            and _rank(own_file.get("quality")) > _rank(target_file.get("quality")),
            "scene": False,
            # The subtitles settle which episode it is; the release was
            # named for the wrong one, so a search mustn't bring it back.
            "verdict": "other",
            "by": "subtitles",
            "mislabelled": True,
            "subtitle_match": f"{evidence['found']} of {evidence['spoken']}",
            "target_is_target": target_state is not None
            and _subtitles_fit(target_state),
        }


def _misnamed(sonarr, names, found) -> tuple[dict, int]:
    """Files whose name gives another episode's number than Sonarr does, as
    findings, and the last show looked at. ``names`` is what the last look
    left: that show's id ("after") and the shows with findings ("shows"),
    which are looked at again first so a fixed one goes."""
    shows = {s["id"]: s for s in sonarr.series() or []}
    again = [i for i in sorted(set(names.get("shows") or [])) if i in shows]
    after = int(names.get("after") or 0)
    order = sorted(shows, key=lambda i: (i <= after, i))
    result, started = {}, time.monotonic()
    for n, series_id in enumerate(again + [i for i in order if i not in again]):
        if n >= len(again):
            if time.monotonic() - started > NAME_SECONDS:
                break
            after = series_id
        result |= _misnamed_in(sonarr, shows[series_id], found)
    return result, after


def _misnamed_in(sonarr, show, found) -> dict:
    episodes = sonarr.episodes(show["id"]) or []
    by_file = {}
    for episode in episodes:
        if episode.get("episodeFileId"):
            by_file.setdefault(episode["episodeFileId"], []).append(episode)
    result = {}
    renames = None
    for file in (sonarr.episode_files(show["id"]) or []) if by_file else []:
        filed = by_file.get(file["id"])
        named = name_codes(file.get("path"))
        if not filed or not named or file["id"] in found:
            continue
        if named & {code(e) for e in filed}:
            continue
        if renames is None:
            renames = {
                r.get("episodeFileId"): r.get("newPath")
                for r in sonarr.rename_candidates(show["id"]) or []
            }
        # Nothing to offer when renaming is off in Sonarr, or its naming
        # wouldn't put the number right.
        new_name = renames.get(file["id"])
        if not name_codes(new_name) & {code(e) for e in filed}:
            continue
        current = filed[0]
        target = next((e for e in episodes if code(e) in named), None)
        text = _transcript(current["id"])
        finding = {
            "by": "name",
            "series_id": show["id"],
            "series_title": show.get("title") or "",
            "folder": os.path.basename(str(show.get("path") or "").rstrip("/")),
            "file_id": file["id"],
            "download": os.path.basename(file.get("path") or ""),
            "from_id": current["id"],
            "from_code": code(current),
            "from_title": current.get("title") or "",
            "from_monitored": bool(current.get("monitored")),
            "file_quality": _quality_name(file.get("quality")),
            "new_name": os.path.basename(new_name),
            "named_code": min(named),
            "verdict": "no_transcript"
            if text is None or target is None
            else fits(text, episodes, current["id"], target["id"]),
        }
        if target is not None:
            finding |= {
                "to_id": target["id"],
                "to_code": code(target),
                "to_title": target.get("title") or "",
                "target_file_id": int(target.get("episodeFileId") or 0),
                "target_quality": "",
            }
        result[file["id"]] = finding
    return result


def _plan(finding, findings) -> str | None:
    """How a confirmed finding is fixed now: "move" (the slot is free),
    "replace"/"discard" (the slot holds the same episode: keep the better
    copy), "wait" (the slot's file moves elsewhere first), or None (a person
    should look), or "redownload" (it isn't the episode it's filed under, and
    there's no one episode to move it to: download that episode again).
    A file Sonarr has right under a wrong name is a "rename"."""
    if finding.get("by") == "name":
        # What's said can't overrule Sonarr when the episode it's named after
        # has a file of its own: a recap special retells that very episode.
        # With that slot empty, Sonarr may be the one that's wrong.
        if finding.get("verdict") == "other" and not finding.get("target_file_id"):
            return None
        return "rename"
    if finding.get("verdict") == "ambiguous":
        if finding.get("own_fit") != "not_own" or _redownloaded_lately(finding):
            return None  # a person decides (a copy that came back wrong too)
        return "redownload"
    if finding.get("verdict") != "other" or _redownloaded_lately(finding):
        return None
    if not finding["target_file_id"]:
        return "move"
    moving = findings.get(finding["target_file_id"])
    if moving and moving.get("verdict") == "other":
        return "wait"
    if finding.get("target_is_target"):
        return "replace" if finding["better_than_target"] else "discard"
    return None


def sweep(now=None, *, force=False, fix_any=True) -> int:
    """Look at recent imports every half hour (``force``: now); fix confirmed
    ones when the automatic fix is on (and ``fix_any``). Returns how many were
    fixed."""
    from . import autofix
    from .services import client, set_setting, setting

    now = now or utcnow()
    from .services import _as_datetime

    stored = dict(setting(KEY, {}) or {})
    checked = _as_datetime(stored.get("checked_at"))
    if checked and now - checked < EVERY and not force:
        found = stored.get("findings") or {}
    else:
        try:
            sonarr = client("sonarr")
            db.session.rollback()  # ask Sonarr outside any transaction
            fresh = _findings(sonarr, now)
            misnamed, after = _misnamed(sonarr, stored.get("names") or {}, fresh)
            fresh |= misnamed
        except IntegrationError:
            return 0
        old = stored.get("findings") or {}
        found = {}
        for file_id, finding in fresh.items():
            previous = old.get(str(file_id)) or {}
            same = previous.get("to_id") == finding.get("to_id")
            found[str(file_id)] = finding | {
                "dismissed": bool(previous.get("dismissed") and same),
                "failed": previous.get("failed") if same else None,
            }
        stored = {
            "checked_at": now.isoformat(),
            "findings": found,
            "names": {
                "after": after,
                "shows": sorted({f["series_id"] for f in misnamed.values()}),
            },
        }
        set_setting(KEY, stored)
        db.session.commit()
    if not fix_any or not autofix.automatic("misfiled"):
        return 0
    by_file = {int(k): v for k, v in found.items()}
    fixed, started = 0, time.monotonic()
    for file_id, finding in sorted(by_file.items()):
        if fixed >= FIXES_PER_RUN or time.monotonic() - started > RUN_SECONDS:
            break
        if finding.get("dismissed") or finding.get("failed") or finding.get("fixed"):
            continue
        if _plan(finding, by_file) in FIXES:
            try:
                fix(file_id, automatic=True)
                fixed += 1
            except ValueError:
                continue
    return fixed


# Showing and fixing them -------------------------------------------------------


def rows() -> list[dict]:
    """Findings for Problems and Overview, with how each would be fixed."""
    from .services import setting

    found = {
        int(k): v for k, v in ((setting(KEY, {}) or {}).get("findings") or {}).items()
    }
    media = {
        m.sonarr_id: m
        for m in db.session.query(MediaIdentity).filter(
            MediaIdentity.sonarr_id.in_(
                {f["series_id"] for f in found.values()} or {0}
            ),
            MediaIdentity.media_type == "series",
        )
    }
    result = []
    for file_id, finding in sorted(
        found.items(), key=lambda kv: (kv[1]["series_title"], kv[1]["from_code"])
    ):
        if finding.get("dismissed") or finding.get("fixed"):
            continue
        if finding.get("verdict") == "own":
            continue  # what's said fits where it's filed: the name was wrong
        plan = _plan(finding, found)
        result.append(
            finding
            | {
                "file_id": file_id,
                "plan": plan,
                "repeat": _redownloaded_lately(finding),
                "media": media.get(finding["series_id"]),
                "evidence": evidence(finding),
            }
        )
    return result


def count() -> int:
    return len([r for r in rows() if r["plan"] != "wait"])


def needing_a_person() -> list[dict]:
    """Findings nobody but a person will settle: not ones waiting for their
    slot to be freed, nor ones the automatic fix (when on) makes itself."""
    from . import autofix

    auto = autofix.enabled()["misfiled"]
    return [r for r in rows() if not (r["plan"] == "wait" or (r["plan"] and auto))]


def evidence(finding) -> list[str]:
    if finding.get("by") == "name":
        lines = [
            f"Its file is called “{finding['download']}”, and Jellyfin goes by the name",
            f"Sonarr would call it “{finding['new_name']}”",
        ]
        if finding.get("target_file_id"):
            lines.append(f"{finding['to_code']} has a file of its own")
        elif finding.get("verdict") == "other":
            lines.append(
                f"What's said in it fits {finding['to_code']} best, so the name may be "
                "right and Sonarr wrong"
            )
        if finding.get("failed"):
            lines.append(f"Fixing it failed: {finding['failed']}")
        return lines
    if finding.get("by") == "subtitles":
        lines = [
            (
                f"Filed as {finding['from_code']} “{finding['from_title']}”, but "
                "its own subtitles don't match what's said in it"
            ),
            (
                f"{finding['to_code']} “{finding['to_title']}”'s subtitles do: "
                f"{finding['subtitle_match']} lines heard"
            ),
        ]
        if finding.get("target_file_id"):
            lines.append(
                f"{finding['to_code']} already has a file ({finding['target_quality']})"
                + (
                    ", which matches its own subtitles too: this is a second copy"
                    if finding.get("target_is_target")
                    else ""
                )
            )
        lines += _repeat_line(finding)
        if finding.get("failed"):
            lines.append(f"Fixing it failed: {finding['failed']}")
        return lines
    lines = [f"Downloaded as “{finding['download']}”"]
    if finding.get("verdict") == "ambiguous":
        named = f"“{finding['named']}”" if finding.get("named") else "Its title"
        lines.append(
            f"{named} isn't {finding['from_code']} “{finding['from_title']}”, and is "
            "only close to several episodes: " + ", ".join(finding["candidates"])
        )
        lines.append(
            {
                "not_own": f"What's said in it fits another episode, not "
                f"{finding['from_code']}",
                "unsure": f"What's said in it doesn't clearly fit {finding['from_code']} "
                "or any other episode: it may be another show with the same name",
                "no_transcript": "It hasn't been transcribed, so what's said in it "
                "can't confirm it",
            }.get(finding.get("own_fit"), "")
        )
        lines += _repeat_line(finding)
        if finding.get("failed"):
            lines.append(f"Fixing it failed: {finding['failed']}")
        return [line for line in lines if line]
    lines.append(
        f"Filed as {finding['from_code']} “{finding['from_title']}”; the name says "
        f"{finding['to_code']} “{finding['to_title']}”"
    )
    if finding.get("by") == "run":
        lines.append(
            f"One of {finding['run']} files in a row each filed the same number of "
            "slots from the episode its name gives, and leaning towards that episode: "
            "a release numbered from another starting point"
        )
    lines.append(
        {
            "other": f"What's said in it fits {finding['to_code']} best"
            if finding.get("by") != "run"
            else "",
            "unsure": "What's said in it doesn't clearly fit either episode",
            "no_transcript": "It hasn't been transcribed, so what's said in it can't confirm it",
        }.get(finding.get("verdict"), "")
    )
    lines = [line for line in lines if line]
    if finding.get("target_file_id"):
        lines.append(
            f"{finding['to_code']} already has a file ({finding['target_quality']})"
            + (", which is that episode too" if finding.get("target_is_target") else "")
        )
    lines += _repeat_line(finding)
    if finding.get("failed"):
        lines.append(f"Fixing it failed: {finding['failed']}")
    return [line for line in lines if line]


def _repeat_line(finding) -> list[str]:
    if not _redownloaded_lately(finding):
        return []
    return [
        (
            f"{finding['from_code']} was fixed this week and the same mix-up came "
            "back: its releases may all be numbered this way. Fixing it now "
            f"unmonitors {finding['from_code']} instead of searching again"
        )
    ]


def dismiss(file_id) -> None:
    from .services import set_setting, setting

    stored = dict(setting(KEY, {}) or {})
    found = dict(stored.get("findings") or {})
    if str(file_id) in found:
        found[str(file_id)] = {**found[str(file_id)], "dismissed": True}
        stored["findings"] = found
        set_setting(KEY, stored)
    db.session.commit()


def _blocklist_release(sonarr, finding) -> bool:
    """Blocklist the grab behind a misnumbered download, so searching for the
    episode it was filed under can't download it again."""
    wanted = norm(os.path.splitext(finding["download"])[0])
    for grab in sonarr.episode_grabs(finding["from_id"]) or []:
        if norm(grab.get("sourceTitle")) == wanted:
            sonarr.mark_failed(grab["id"])
            return True
    return False


def _blocklist_latest(sonarr, finding) -> bool:
    """Blocklist the latest grab for the episode the file was filed under: the
    download that brought in another episode under this one's name."""
    grabs = sonarr.episode_grabs(finding["from_id"]) or []
    if grabs:
        sonarr.mark_failed(grabs[0]["id"])
        return True
    return False


def fix(file_id, *, automatic=False, mode=None) -> str:
    """Move (or de-duplicate) one misfiled file in Sonarr. ``mode`` lets a
    person choose what the evidence couldn't settle ("move", "replace",
    "discard"); the slots are rechecked first either way."""
    from .filecheck_jobs import _dry_run
    from .services import audit, client, set_setting, setting

    stored = dict(setting(KEY, {}) or {})
    found = dict(stored.get("findings") or {})
    finding = found.get(str(file_id))
    by_file = {int(k): v for k, v in found.items()}
    plan = mode or (_plan(finding, by_file) if finding else None)
    if not finding or not (
        finding.get("to_id") or plan in {"redownload", "remove", "rename"}
    ):
        raise ValueError("Nothing is flagged for that file any more")
    if plan not in FIXES:
        raise ValueError("The evidence doesn't settle this one; choose what to do")
    if plan == "rename":
        return _rename(file_id, finding, stored, automatic)
    if plan in {"redownload", "remove"}:
        return _redownload(file_id, finding, stored, automatic, remove=plan == "remove")
    if plan == "move" and finding["target_file_id"]:
        plan = "replace"  # a person chose to move it onto a filled slot
    media = (
        db.session.query(MediaIdentity)
        .filter_by(sonarr_id=finding["series_id"], media_type="series")
        .first()
    )
    if media is not None and plan != "move" and _dry_run(media):
        raise ValueError(
            "dry run is on for this library, so Curatarr won't delete files"
        )
    sonarr = client("sonarr")
    steps = []
    try:
        source = sonarr.episode(finding["from_id"])
        target = sonarr.episode(finding["to_id"])
        if int(source.get("episodeFileId") or 0) != int(file_id) or int(
            target.get("episodeFileId") or 0
        ) != int(finding["target_file_id"]):
            raise _Changed("The episodes changed in Sonarr since this was found")
        if plan == "discard":
            sonarr.delete_episode_file(file_id)
            steps.append(
                f"deleted the misfiled copy; {finding['to_code']} already had one at "
                "least as good"
            )
        else:
            misfiled = sonarr.episode_file(file_id)
            if plan == "replace":
                sonarr.delete_episode_file(finding["target_file_id"])
                steps.append(
                    f"deleted the worse copy of {finding['to_code']} "
                    f"({finding['target_quality']})"
                )
            done = sonarr.command(
                "ManualImport",
                wait_seconds=COMMAND_SECONDS,
                importMode="move",
                files=[
                    {
                        "path": misfiled["path"],
                        "folderName": finding["folder"],
                        "seriesId": finding["series_id"],
                        "episodeIds": [finding["to_id"]],
                        "quality": misfiled.get("quality"),
                        "languages": misfiled.get("languages") or [],
                        "releaseGroup": misfiled.get("releaseGroup"),
                        "indexerFlags": 0,
                        "releaseType": "singleEpisode",
                    }
                ],
            )
            if str((done or {}).get("status")).lower() != "completed":
                raise ValueError(
                    f"Sonarr's import ended as {(done or {}).get('status')}"
                )
            steps.append(f"moved it to {finding['to_code']}")
            new_id = int(sonarr.episode(finding["to_id"]).get("episodeFileId") or 0)
            if any(
                r.get("episodeFileId") == new_id
                for r in sonarr.rename_candidates(finding["series_id"]) or []
            ):
                sonarr.command(
                    "RenameFiles",
                    wait_seconds=COMMAND_SECONDS,
                    seriesId=finding["series_id"],
                    files=[new_id],
                )
                steps.append("renamed it to match")
                if media is not None:
                    own_subtitles.put_back_all(media.id)
        # The vacated episode: unless another misfiled file is about to fill it.
        refilled = any(
            f.get("to_id") == finding["from_id"] and f.get("verdict") == "other"
            for f in found.values()
        )
        repeat = _redownloaded_lately(finding)
        if not refilled and finding.get("from_monitored") and repeat:
            sonarr.set_episodes_monitored([finding["from_id"]], False)
            steps.append(
                f"unmonitored {finding['from_code']}: the same mix-up came back after "
                "searching for it, so its releases must all be numbered this way"
            )
        elif not refilled and finding.get("from_monitored"):
            if finding.get("scene"):
                sonarr.set_episodes_monitored([finding["from_id"]], False)
                steps.append(
                    f"unmonitored {finding['from_code']}: a search for it would bring "
                    "the same mix-up back"
                )
            else:
                # The release itself is numbered wrong (its "S03E03" is
                # S03E02): a search would download it straight back.
                misnumbered = (
                    release_number(finding["download"]) == finding["from_code"]
                )
                if finding.get("mislabelled") and _blocklist_latest(sonarr, finding):
                    steps.append("blocklisted the download, which held another episode")
                elif misnumbered and _blocklist_release(sonarr, finding):
                    steps.append("blocklisted the release, which is numbered wrong")
                sonarr.episode_search([finding["from_id"]])
                steps.append(f"searched for the real {finding['from_code']}")
    except _Changed:
        # Not a failure: look again on the next pass, with Sonarr as it is now.
        stored.pop("checked_at", None)
        set_setting(KEY, stored)
        db.session.commit()
        raise
    except (IntegrationError, ValueError, KeyError) as exc:
        found[str(file_id)] = {**finding, "failed": str(exc)}
        stored["findings"] = found
        set_setting(KEY, stored)
        db.session.commit()
        raise ValueError(str(exc)) from exc
    at = utcnow().isoformat()
    found[str(file_id)] = {**finding, "fixed": at}
    stored["findings"] = found
    # A fix frees an episode another misfiled file may be waiting for: look
    # again on the next pass instead of in half an hour.
    stored.pop("checked_at", None)
    set_setting(KEY, stored)
    summary = (
        f"{finding['series_title']} {finding['from_code']} was really "
        f"{finding['to_code']} “{finding['to_title']}”: " + "; ".join(steps) + "."
    )
    audit(
        "misfiled_episode_fixed",
        media.id if media else None,
        ("Automatically: " if automatic else "") + summary,
        f"misfiled:{file_id}:{at}",
        payload={"finding": finding, "plan": plan},
    )
    db.session.commit()
    return summary[0].upper() + summary[1:]


def _rename(file_id, finding, stored, automatic) -> str:
    """Have Sonarr give a file the name of the episode it's filed under."""
    from .services import audit, client, set_setting

    found = dict(stored.get("findings") or {})

    def waiting():
        return any(
            r.get("episodeFileId") == int(file_id)
            for r in sonarr.rename_candidates(finding["series_id"]) or []
        )

    try:
        sonarr = client("sonarr")
        source = sonarr.episode(finding["from_id"])
        if int(source.get("episodeFileId") or 0) != int(file_id) or not waiting():
            raise _Changed("The file changed in Sonarr since this was found")
        sonarr.command(
            "RenameFiles",
            wait_seconds=COMMAND_SECONDS,
            seriesId=finding["series_id"],
            files=[int(file_id)],
        )
        # Sonarr calls the command done even when the file couldn't be renamed.
        if waiting():
            raise ValueError("Sonarr couldn't rename the file; its log says why")
    except _Changed:
        stored.pop("checked_at", None)
        set_setting(KEY, stored)
        db.session.commit()
        raise
    except (IntegrationError, ValueError, KeyError) as exc:
        found[str(file_id)] = {**finding, "failed": str(exc)}
        set_setting(KEY, {**stored, "findings": found})
        db.session.commit()
        raise ValueError(str(exc)) from exc
    at = utcnow().isoformat()
    found[str(file_id)] = {**finding, "fixed": at}
    stored["findings"] = found
    set_setting(KEY, stored)
    media = (
        db.session.query(MediaIdentity)
        .filter_by(sonarr_id=finding["series_id"], media_type="series")
        .first()
    )
    summary = (
        f"{finding['series_title']} {finding['from_code']} “{finding['from_title']}” "
        f"had a file named {finding['named_code']}: renamed it to match Sonarr."
    )
    audit(
        "misnamed_episode_renamed",
        media.id if media else None,
        ("Automatically: " if automatic else "") + summary,
        f"misnamed:{file_id}:{at}",
        payload={"finding": finding},
    )
    db.session.commit()
    if media is not None:
        own_subtitles.put_back_all(media.id)
    return summary[0].upper() + summary[1:]


def _redownload(file_id, finding, stored, automatic, *, remove=False) -> str:
    """The file isn't the episode it's filed under: blocklist its release,
    delete it and search for the episode again; with ``remove``, unmonitor the
    episode instead (every release of it is numbered this way). Sonarr may
    search by itself once a release is blocklisted (its Redownload Failed)."""
    from .filecheck_jobs import _dry_run
    from .services import audit, client, set_setting

    found = dict(stored.get("findings") or {})
    media = (
        db.session.query(MediaIdentity)
        .filter_by(sonarr_id=finding["series_id"], media_type="series")
        .first()
    )
    if media is not None and _dry_run(media):
        raise ValueError(
            "dry run is on for this library, so Curatarr won't delete files"
        )
    sonarr = client("sonarr")
    steps = []
    try:
        source = sonarr.episode(finding["from_id"])
        if int(source.get("episodeFileId") or 0) != int(file_id):
            raise _Changed("The episode changed in Sonarr since this was found")
        if _blocklist_release(sonarr, finding) or _blocklist_latest(sonarr, finding):
            steps.append("blocklisted its release")
        sonarr.delete_episode_file(file_id)
        steps.append("deleted the file")
        if remove:
            sonarr.set_episodes_monitored([finding["from_id"]], False)
            steps.append(
                f"unmonitored {finding['from_code']} so it isn't downloaded again"
            )
        elif finding.get("from_monitored"):
            sonarr.episode_search([finding["from_id"]])
            steps.append(f"searched for the real {finding['from_code']}")
    except _Changed:
        stored.pop("checked_at", None)
        set_setting(KEY, stored)
        db.session.commit()
        raise
    except (IntegrationError, ValueError, KeyError) as exc:
        found[str(file_id)] = {**finding, "failed": str(exc)}
        stored["findings"] = found
        set_setting(KEY, stored)
        db.session.commit()
        raise ValueError(str(exc)) from exc
    at = utcnow().isoformat()
    found[str(file_id)] = {**finding, "fixed": at}
    stored["findings"] = found
    set_setting(KEY, stored)
    summary = (
        f"{finding['series_title']} {finding['from_code']} held “{finding['download']}”, "
        "another episode: " + "; ".join(steps) + "."
    )
    audit(
        "misfiled_episode_fixed",
        media.id if media else None,
        ("Automatically: " if automatic else "") + summary,
        f"misfiled:{file_id}:{at}",
        payload={
            "finding": finding,
            "plan": "remove" if remove else "redownload",
            "from_id": finding["from_id"],
        },
    )
    db.session.commit()
    return summary[0].upper() + summary[1:]


def _redownloaded_lately(finding) -> bool:
    """Whether this episode was fixed in the last week (moved away, or
    downloaded again, by hand or automatically): the same mix-up back again
    means every release of it is numbered this way, and fixing it the same
    way again would go round in circles (Sonarr searches by itself once a
    release is blocklisted)."""
    from .models import LifecycleAction

    since = utcnow() - AGAIN_AFTER
    rows = db.session.query(LifecycleAction.payload_json).filter(
        LifecycleAction.action_type == "misfiled_episode_fixed",
        LifecycleAction.created_at >= since,
    )
    return any(
        (payload or {}).get("plan") != "remove"
        and (payload.get("from_id") or (payload.get("finding") or {}).get("from_id"))
        == finding.get("from_id")
        for (payload,) in rows
    )


def look_again() -> None:
    """Sonarr changed under a finding (often: it was fixed already, or the
    same mix-up came back): read it afresh so the page shows what's there."""
    sweep(force=True, fix_any=False)
