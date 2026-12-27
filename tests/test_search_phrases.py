"""Searching what was said: text in quotes is an exact phrase."""

import pytest

from curatarr.chapters import Segment
from curatarr.search import TranscriptIndex


class Searcher:
    """The index and the transcripts it was made from."""

    def __init__(self, path, transcripts):
        self.index, self.transcripts = TranscriptIndex(path), transcripts
        self.index.update(transcripts, self.load)

    def load(self, key):
        if key not in self.transcripts:
            return None
        return [
            Segment(n * 5.0, n * 5.0 + 4, text)
            for n, text in enumerate(self.transcripts[key])
        ]

    def search(self, query, **kwargs):
        return self.index.search(query, self.load, **kwargs)


@pytest.fixture
def index(tmp_path):
    transcripts = {
        "hustle": [
            "There's no him reasoning with you.",
            "You are taking us to a very fucking dangerous place",
            "with very serious numbers.",
        ],
        "burnt": [
            "I want my restaurant to be a place where you",
            "fucking... I mean, we should be dealing in culinary orgasms.",
        ],
        "said_it": [
            "Right, that's it.",
            "Fuck this fucking place,",
            "I'm out of here.",
        ],
        "placement": ["Fuck this fucking placement exam."],
    }
    return Searcher(tmp_path / "search.db", transcripts)


def test_a_quoted_phrase_must_be_said_exactly(index):
    hits = index.search('"fuck this fucking place"')
    assert [h["key"] for h in hits] == ["said_it"]  # not "placement" either
    assert hits[0]["exact"]


def test_curly_quotes_work_too(index):
    assert [h["key"] for h in index.search("“fuck this fucking place”")] == ["said_it"]


def test_without_quotes_close_matches_still_count(index):
    keys = {h["key"] for h in index.search("fucking dangerous place")}
    assert "hustle" in keys


def test_quoted_and_loose_words_together(index):
    hits = index.search('"fucking place" out')
    assert [h["key"] for h in hits] == ["said_it"]


def test_searched_words_are_highlighted_safely():
    from curatarr.search import highlight

    line = "Fuck this fucking place, <b>I'm</b> out."
    assert str(highlight(line, '"fuck this fucking place"')) == (
        "<mark>Fuck</mark> <mark>this</mark> <mark>fucking</mark> "
        "<mark>place</mark>, &lt;b&gt;I&#39;m&lt;/b&gt; out."
    )
    # Loose words in any form; "the" and "and" aren't marked.
    assert str(highlight("They voted and the votes counted", "the vote")) == (
        "They <mark>voted</mark> and the <mark>votes</mark> counted"
    )


def test_enough_of_the_words_must_be_said_close_together(index):
    index.transcripts["far"] = ["a dangerous thing", *["nothing"] * 9, "one place"]
    index.transcripts["near"] = ["a dangerous thing", "to say in this place"]
    assert index.index.update(index.transcripts, index.load) == 0
    keys = [h["key"] for h in index.search("dangerous place")]
    assert "near" in keys and "far" not in keys
    # A phrase running on into the next line is still one phrase.
    hit = index.search('"thing to say"')[0]
    assert (hit["key"], hit["exact"], hit["at"]) == ("near", True, 0.0)


def test_the_index_follows_transcripts_made_again_and_removed(index):
    stamps = dict.fromkeys(index.transcripts, "1")
    index.index.update(index.transcripts, index.load, stamps.get)
    index.transcripts["burnt"] = ["Entirely new words."]
    stamps["burnt"] = "2"
    index.index.update(index.transcripts, index.load, stamps.get)
    assert index.search("culinary restaurant") == []
    assert [h["key"] for h in index.search("entirely new")] == ["burnt"]
    del index.transcripts["said_it"]
    index.index.update(index.transcripts, index.load, stamps.get)
    assert index.search('"fuck this fucking place"') == []
    # Only the files still there are searched.
    assert index.search("entirely new", among={"hustle"}) == []


def test_only_changed_transcripts_are_read_and_the_rest_wait_their_turn(index):
    read = []

    def load(key):
        read.append(key)
        return index.load(key)

    assert index.index.update(index.transcripts, load) == 0 and not read
    for n in range(120):
        index.transcripts[f"more{n}"] = [f"line {n}"]
    assert len(index.index.missing(index.transcripts)) == 120
    assert index.index.update(index.transcripts, load, seconds=0) == 70
    assert len(read) == 50


def test_a_damaged_index_is_made_again(index):
    for suffix in ("-wal", "-shm"):
        index.index.path.with_name(f"search.db{suffix}").unlink(missing_ok=True)
    index.index.path.write_bytes(b"not a database at all" * 500)
    assert index.index.update(index.transcripts, index.load) == 0
    assert index.search("restaurant")[0]["key"] == "burnt"
