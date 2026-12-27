"""Find episodes by what's said in them, from Curatarr's saved transcripts.

"Which episode had the line about the stapler?" Each transcript is searched in
windows of a few consecutive lines; an exact phrase match ranks first, then the
share of the query's words said in that window. Only the best moment of each
episode is returned.

The words are kept in a small SQLite file of their own (full-text search),
filled in by the worker. Held in memory, 10,000 transcripts took the web app
9 GB, and the first search after a restart a minute and a half. The file only
repeats what the transcripts say: deleted, it's made again.
"""

import math
import re
import sqlite3
import time
from array import array
from bisect import bisect_right
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from contextlib import closing
from pathlib import Path

WINDOW = 3  # consecutive transcript lines searched together
# "Exact words" in straight or curly double quotes.
QUOTED = re.compile(r'["\u201c\u201d]([^"\u201c\u201d]+)["\u201c\u201d]')
MIN_SHARE = 0.75  # of the query's words, when the exact phrase isn't said
STOP = frozenset(
    [
        "a",
        "an",
        "the",
        "and",
        "or",
        "but",
        "of",
        "to",
        "in",
        "on",
        "at",
        "by",
        "for",
        "with",
        "from",
        "as",
        "is",
        "are",
        "was",
        "were",
        "be",
        "it",
        "its",
        "this",
        "that",
        "i",
        "you",
        "he",
        "she",
        "we",
        "they",
        "me",
        "my",
        "your",
        "his",
        "her",
        "our",
        "their",
        "not",
        "no",
        "so",
        "do",
        "does",
        "did",
        "have",
        "has",
        "had",
        "will",
        "would",
        "can",
        "could",
        "just",
    ]
)
BATCH = 50  # transcripts added per write, so a search never waits long


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", (text or "").lower().replace("’", "'"))


def stem(word: str) -> str:
    """A rough stem, the same for "vote", "voted", "votes" and "voting"."""
    word = _stem(word)
    return word[:-1] if len(word) > 3 and word.endswith("e") else word


def _stem(word: str) -> str:
    """A rough stem, so "frying" finds "fry", "turkeys" "turkey", "tribes" "tribe"."""
    if len(word) <= 3:
        return word
    for suffix, keep, shortest in (("ying", "y", 2), ("ies", "y", 2), ("ied", "y", 2)):
        if word.endswith(suffix) and len(word) - len(suffix) >= shortest:
            return word[: -len(suffix)] + keep
    for suffix in ("ing", "ed"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[: -len(suffix)]
            if word[-1] == word[-2] and word[-1] not in "aeiouls":
                word = word[:-1]  # "stopped" -> "stopp" -> "stop"
            return word
    if word.endswith("es") and word[:-2].endswith(("s", "x", "z", "ch", "sh")):
        return word[:-2]  # "glasses", "boxes", "watches"
    if word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def _windows(lines) -> list[str]:
    flat = [" ".join(words(s.text)) for s in lines]
    return [" ".join(flat[i : i + WINDOW]) for i in range(len(flat))]


class Query:
    """What was typed: text in quotes must be said exactly as written (whole
    words, in order); the rest ranks by how much of it is said."""

    def __init__(self, text: str):
        self.quoted = [" ".join(words(q)) for q in QUOTED.findall(text) if words(q)]
        loose = words(QUOTED.sub(" ", text) if self.quoted else text)
        self.phrase = " ".join(words(text))
        # Only "the", "and" and the like: worth finding as a phrase, not apart.
        self.common = all(w in STOP for w in loose)
        self.wanted = [stem(w) for w in loose if w not in STOP] or [
            stem(w) for w in loose
        ]
        self.need = max(1, math.ceil(MIN_SHARE * len(self.wanted)))

    def best(self, lines) -> tuple[float, int] | None:
        """(score, first line) of the best moment in one transcript."""
        best = None
        for index, window in enumerate(_windows(lines)):
            padded = f" {window} "
            if not all(f" {q} " in padded for q in self.quoted):
                continue
            if not self.wanted or f" {self.phrase} " in padded:
                return 2.0, index
            present = {stem(w) for w in window.split()}
            share = sum(w in present for w in self.wanted) / len(self.wanted)
            if share >= MIN_SHARE and (best is None or share > best[0]):
                best = (share, index)
        return best


class TranscriptIndex:
    """Which words are said where, in every transcript, in a file on disk."""

    def __init__(self, path: Path | str):
        self.path = Path(path)

    def _open(self) -> sqlite3.Connection:
        try:
            return self._connect()
        except sqlite3.OperationalError:
            raise  # busy, or a full disk: nothing wrong with the file
        except sqlite3.DatabaseError:
            for suffix in ("", "-wal", "-shm"):  # damaged: made again
                Path(f"{self.path}{suffix}").unlink(missing_ok=True)
            return self._connect()

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=20)
        try:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=NORMAL")
            # AUTOINCREMENT: a replaced transcript's words stay in the index
            # under its old number, which must never be given to another.
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS transcripts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    stamp TEXT NOT NULL,
                    starts BLOB NOT NULL
                );
                CREATE VIRTUAL TABLE IF NOT EXISTS said USING fts5(
                    words, stems, content='', tokenize="ascii tokenchars ''''"
                );
                CREATE VIRTUAL TABLE IF NOT EXISTS places
                    USING fts5vocab(said, instance);
                """
            )
        except BaseException:
            db.close()
            raise
        return db

    def missing(self, names: Iterable[str]) -> list[str]:
        """The transcripts not in the index yet."""
        with closing(self._open()) as db:
            have = {name for (name,) in db.execute("SELECT name FROM transcripts")}
        return [name for name in dict.fromkeys(names) if name not in have]

    def update(
        self,
        names: Iterable[str],
        load: Callable,
        stamp: Callable[[str], str] = lambda _name: "",
        seconds: float = math.inf,
    ) -> int:
        """Add transcripts that are new or were made again (another ``stamp``),
        for up to ``seconds``, and forget those no longer there; returns how
        many are left to add. ``load(name)`` returns its lines or None."""
        until = time.monotonic() + seconds
        names = list(dict.fromkeys(names))
        with closing(self._open()) as db:
            have = dict(db.execute("SELECT name, stamp FROM transcripts"))
            gone = have.keys() - set(names)
            with db:
                db.executemany(
                    "DELETE FROM transcripts WHERE name = ?", [(n,) for n in gone]
                )
            due = [(n, now) for n in names if have.get(n) != (now := stamp(n))]
            done = 0
            while done < len(due) and (done == 0 or time.monotonic() < until):
                batch = [
                    (name, now, load(name) or [])
                    for name, now in due[done : done + BATCH]
                ]
                with db:  # read first, then one short write
                    for name, now, lines in batch:
                        self._add(db, name, now, lines)
                done += len(batch)
            self._tidy(db)
        return len(due) - done

    @staticmethod
    def _add(db, name, stamp, lines):
        starts, said = array("I"), []
        for line in lines:
            starts.append(len(said))
            said += words(line.text)
        db.execute("DELETE FROM transcripts WHERE name = ?", (name,))
        number = db.execute(
            "INSERT INTO transcripts (name, stamp, starts) VALUES (?, ?, ?)",
            (name, stamp, starts.tobytes()),
        ).lastrowid
        db.execute(
            "INSERT INTO said (rowid, words, stems) VALUES (?, ?, ?)",
            (number, " ".join(said), " ".join(map(stem, said))),
        )

    @staticmethod
    def _tidy(db):
        """Start again once most of the words are from replaced transcripts."""
        kept, added = db.execute(
            "SELECT COUNT(*), COALESCE(MAX(id), 0) - COALESCE(MIN(id), 0) "
            "FROM transcripts"
        ).fetchone()
        if added > 1000 and added > 3 * kept:
            with db:
                db.execute("INSERT INTO said (said) VALUES ('delete-all')")
                db.execute("DELETE FROM transcripts")

    def search(self, text: str, load: Callable, limit: int = 10, among=None):
        """The best moment of each matching transcript, best first. ``among``
        limits it to those names."""
        query = Query(text)
        if not query.wanted and not query.quoted:
            return []
        hits, tried = [], set()

        def look(name):
            tried.add(name)
            if among is not None and name not in among:
                return
            lines = load(name)
            best = query.best(lines) if lines else None
            if best:
                score, index = best
                around = lines[max(index - 1, 0) : index + WINDOW + 1]
                hits.append(
                    {
                        "key": name,
                        "score": round(score, 2),
                        "exact": score >= 2.0,
                        "at": lines[index].start,
                        "lines": [s.text.strip() for s in around],
                    }
                )

        with closing(self._open()) as db:
            exact = [query.phrase] if query.wanted else query.quoted
            for name in self._saying(db, exact):
                look(name)
                if sum(h["exact"] for h in hits) >= limit:
                    break
            else:
                if not query.common:
                    # The likeliest first, so few transcripts are read.
                    for name in self._close(db, query):
                        if len(hits) >= limit:
                            break
                        if name not in tried:
                            look(name)
        hits.sort(key=lambda h: -h["score"])
        return hits[:limit]

    @staticmethod
    def _saying(db, phrases) -> list[str]:
        """Transcripts with every one of these phrases somewhere."""
        match = " AND ".join(f'words : "{p}"' for p in phrases)
        return [
            name
            for (name,) in db.execute(
                "SELECT t.name FROM said JOIN transcripts t ON t.id = said.rowid "
                "WHERE said MATCH ? ORDER BY said.rowid",
                (match,),
            )
        ]

    def _close(self, db, query) -> list[str]:
        """Transcripts saying enough of the words close together, those with
        the most of them first."""
        weights = Counter(query.wanted)
        said = defaultdict(list)  # transcript number: [(place, word)]
        for word in weights:
            for number, place in db.execute(
                "SELECT doc, offset FROM places WHERE term = ? AND col = 'stems'",
                (word,),
            ):
                said[number].append((place, word))
        allowed = set(self._saying(db, query.quoted)) if query.quoted else None
        found = []
        for number, places in said.items():
            if sum(weights[w] for w in {w for _p, w in places}) < query.need:
                continue
            row = db.execute(
                "SELECT name, starts FROM transcripts WHERE id = ?", (number,)
            ).fetchone()
            if row is None or (allowed is not None and row[0] not in allowed):
                continue
            starts = array("I")
            starts.frombytes(row[1])
            near = defaultdict(set)  # window's first line: the words in it
            for place, word in places:
                line = bisect_right(starts, place) - 1
                for first in range(line - WINDOW + 1, line + 1):
                    near[first].add(word)
            most = max(sum(weights[w] for w in there) for there in near.values())
            if most >= query.need:
                found.append((-most, number, row[0]))
        return [name for _most, _number, name in sorted(found)]


def highlight(line: str, query: str):
    """A result line with the searched words marked (HTML-safe): every word
    of a quoted phrase, and the other words (not "the", "and"...) in any form
    ("vote" marks "voted")."""
    from markupsafe import Markup, escape

    quoted = {stem(w) for q in QUOTED.findall(query) for w in words(q)}
    loose = words(QUOTED.sub(" ", query))
    wanted = {stem(w) for w in loose if w not in STOP} or {stem(w) for w in loose}
    marked = quoted | wanted
    out, last = [], 0
    for match in re.finditer(r"[A-Za-z0-9'’]+", line):
        word = match.group(0).lower().replace("’", "'")
        if stem(word) in marked or stem(word.strip("'")) in marked:
            out.append(escape(line[last : match.start()]))
            out.append(Markup("<mark>") + escape(match.group(0)) + Markup("</mark>"))
            last = match.end()
    out.append(escape(line[last:]))
    return Markup("").join(out)
