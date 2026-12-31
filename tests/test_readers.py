from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest
from conftest import FROZEN_ENV
from frontdesk_data import add_interview, add_matchup, add_votes

from aiportal import cli, counting
from aiportal.db import open_db, to_db, transaction
from aiportal.erasure import erase
from aiportal.frontdesk.store import record_reaction
from aiportal.readers import agreed, by_day, by_language, votes_by_language

FIRST = datetime(2026, 12, 24, 6, 0, tzinfo=UTC)
NOW = FIRST + timedelta(days=2)
AGREED = "2 readers agreed to be counted, 1 of them acted on more than one day (a lower bound)\n"
READERS = ("2026-12-25  {} pages{}  3 votes, 1 skip\n2026-12-24  0 pages  1 vote, 0 skips\n" + AGREED
           + "Counted votes by language: en 3\n")


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("AIPORTAL_DB_FILE", str(tmp_path / "a.db"))
    monkeypatch.setenv("AIPORTAL_DATA_DIR", str(tmp_path / "data"))
    with closing(open_db(tmp_path / "a.db")) as db:
        one = add_matchup(db, published_at=FIRST, voting_hours=72)
        two = add_matchup(db, published_at=FIRST, voting_hours=72)
        entries = [db.execute("SELECT min(id) FROM entry WHERE matchup_id = ?", (m,)).fetchone()[0]
                   for m in (one, two)]
        # The third reaction shares a network with the second, so it does not count; it is shown all the same.
        for matchup, reader, network, kind, day, expected in (
            (0, "A", "A", "vote", 0, "counted"),
            (0, "B", "B", "vote", 1, "counted"),
            (0, "C", "B", "vote", 1, "not_counted"),
            (1, "A", "A", "vote", 1, "counted"),
            (1, "B", "B", "skip", 1, "counted"),
        ):
            outcome = record_reaction(db, matchup_id=(one, two)[matchup], reader_id=reader, kind=kind,
                                      entry_id=entries[matchup] if kind == "vote" else None, range_digest=network,
                                      entry_order=(1, 2, 3), language="en",
                                      now=FIRST + timedelta(days=day, hours=1))
            assert outcome == expected
        back = counting.agree(db, FIRST)
        counting.act(db, back, FIRST + timedelta(days=1))
        counting.agree(db, FIRST)
    return tmp_path


def test_what_is_counted_outlives_the_erasing_of_the_numbers(folder):
    with closing(open_db(folder / "a.db")) as db:
        days = {"2026-12-24": (1, 0), "2026-12-25": (3, 1)}
        assert by_day(db) == days and agreed(db) == (2, 1)
        assert erase(db, FIRST + timedelta(days=10)).duels == 2
        assert db.execute("SELECT count(reader_id) FROM reaction").fetchone()[0] == 0
        assert by_day(db) == days and agreed(db) == (2, 1)


@pytest.mark.parametrize(("others", "returned", "line"), [
    (0, False, "0 readers agreed to be counted, 0 of them acted on more than one day (a lower bound)"),
    (1, False, "1 reader agreed to be counted, 0 of them acted on more than one day (a lower bound)"),
    (3, True, "3 readers agreed to be counted, 3 of them acted on more than one day (a lower bound)"),
])
def test_the_last_line(tmp_path, monkeypatch, capsys, others, returned, line):
    monkeypatch.setenv("AIPORTAL_DB_FILE", str(tmp_path / "a.db"))
    monkeypatch.setenv("AIPORTAL_DATA_DIR", str(tmp_path / "data"))
    with closing(open_db(tmp_path / "a.db")) as db:
        for _ in range(others):
            consent = counting.agree(db, FIRST)
            if returned:
                for day in (1, 2):  # three days are still one reader
                    counting.act(db, consent, FIRST + timedelta(days=day))
    assert cli.main(["readers"]) == 0
    assert capsys.readouterr().out.splitlines()[-2:] == [line, "Counted votes by language: none yet"]


def test_pages_and_readers_newest_day_first(folder, capsys):
    (folder / "page-totals.json").write_text('{"2026-12-25": {"matchup": 12, "home": 3}}', encoding="utf-8")
    assert cli.main(["readers"]) == 0
    captured = capsys.readouterr()
    assert captured.out == READERS.format(15, " (home 3, matchup 12)") and captured.err == ""


def test_a_day_with_one_page(folder, capsys):
    (folder / "page-totals.json").write_text('{"2026-12-25": {"home": 1}}', encoding="utf-8")
    assert cli.main(["readers"]) == 0
    assert capsys.readouterr().out.splitlines()[0] == "2026-12-25  1 page (home 1)  3 votes, 1 skip"


def test_no_page_totals_yet(folder, capsys):
    assert cli.main(["readers"]) == 0
    captured = capsys.readouterr()
    assert captured.out == f"no page totals yet: {folder / 'page-totals.json'}\n" + READERS.format(0, "")
    assert captured.err == ""


def test_totals_of_the_wrong_shape_are_reported(folder, capsys):
    (folder / "page-totals.json").write_text("[]", encoding="utf-8")
    assert cli.main(["readers"]) == 1
    captured = capsys.readouterr()
    assert captured.out == READERS.format(0, "")
    assert captured.err.startswith("cannot read page totals: ") and str(folder / "page-totals.json") in captured.err
    assert (folder / "page-totals.json").read_text(encoding="utf-8") == "[]"


def test_the_command_writes_nothing(folder, capsys):
    def names():
        return sorted({entry.name for entry in folder.iterdir()} - {"a.db-wal", "a.db-shm"})

    before = names()
    assert cli.main(["readers"]) == 0
    assert names() == before


@pytest.fixture
def voted(tmp_path, monkeypatch):
    """An empty database for the command, and its clock at two days after `FIRST`."""
    monkeypatch.setenv("AIPORTAL_DB_FILE", str(tmp_path / "a.db"))
    monkeypatch.setenv("AIPORTAL_DATA_DIR", str(tmp_path / "data"))
    for key, value in FROZEN_ENV.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(cli, "_now", lambda: NOW)
    with closing(open_db(tmp_path / "a.db")) as db:
        yield db


def told(capsys):
    """The lines about languages, which end the output."""
    assert cli.main(["readers"]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    lines = captured.out.splitlines()
    return lines[next(n for n, line in enumerate(lines) if line.startswith("Counted votes by language")):]


def test_votes_in_one_language_name_no_duel(voted, capsys):
    one = add_matchup(voted, published_at=FIRST)
    add_votes(voted, one, {"alpha-1": 2}, language="el")
    assert votes_by_language(voted) == {"el": 2} and by_language(voted, NOW) == []
    assert told(capsys) == ["Counted votes by language: el 2"]


def test_votes_in_both_languages_name_the_closed_duels_newest_first(voted, capsys):
    older = add_matchup(voted, published_at=FIRST - timedelta(days=1), editors=("gpt-oss-120b", "qwen3.5-397b"))
    newer = add_matchup(voted, published_at=FIRST, editors=("gpt-oss-120b", "qwen3.5-397b", "old-1"))
    add_votes(voted, older, {"gpt-oss-120b": 1})
    add_votes(voted, older, {"qwen3.5-397b": 2, "gpt-oss-120b": 1}, language="el")
    # A tie, all named, by name and not by id; a model that has left the roster goes by its stored name.
    add_votes(voted, newer, {"gpt-oss-120b": 4, "old-1": 4, "qwen3.5-397b": 1})
    add_votes(voted, newer, {"old-1": 2, "qwen3.5-397b": 1}, language="el")
    add_interview(voted, editor_id="old-1", display_name="Ancient\x1b One")   # nothing of it may move the cursor
    # A vote that did not count and a skip are in no figure.
    with transaction(voted):
        voted.execute(
            "INSERT INTO reaction (matchup_id, reader_id, kind, entry_id, range_digest, counted, entry_order,"
            " created_at, language) SELECT matchup_id, 'other', 'vote', entry_id, 'digest-1', 0, entry_order,"
            " created_at, 'el' FROM reaction WHERE matchup_id = ? LIMIT 1", (older,))
        voted.execute(
            "INSERT INTO reaction (matchup_id, reader_id, kind, range_digest, counted, entry_order, created_at,"
            " language) VALUES (?, 'skipper', 'skip', 'its-own', 1, '', ?, 'el')", (older, to_db(FIRST)))
    assert by_language(voted, NOW) == [
        (newer, {"en": {"gpt-oss-120b": 4, "old-1": 4, "qwen3.5-397b": 1}, "el": {"old-1": 2, "qwen3.5-397b": 1}}),
        (older, {"en": {"gpt-oss-120b": 1}, "el": {"qwen3.5-397b": 2, "gpt-oss-120b": 1}}),
    ]
    assert votes_by_language(voted) == {"en": 10, "el": 6}
    assert told(capsys) == [
        "Counted votes by language: en 10, el 6",
        f"duel {newer}: en 9 (Ancient One 4, GPT-OSS 120B 4), el 3 (Ancient One 2)",
        f"duel {older}: en 1 (GPT-OSS 120B 1), el 3 (Qwen3.5 397B 2)",
    ]


def test_an_open_duel_is_counted_and_never_named(voted, capsys):
    one = add_matchup(voted, published_at=FIRST, voting_hours=72)
    add_votes(voted, one, {"alpha-1": 2})
    add_votes(voted, one, {"beta-2": 1}, language="el")
    assert by_language(voted, NOW) == []
    assert votes_by_language(voted) == {"en": 2, "el": 1}
    assert told(capsys) == ["Counted votes by language: en 2, el 1"]
    closing_instant = FIRST + timedelta(hours=72)
    assert [number for number, _ in by_language(voted, closing_instant)] == [one]
    # An erased duel has closed, though the clock may have been read before that.
    erase(voted, closing_instant)
    assert [number for number, _ in by_language(voted, NOW)] == [one]


@pytest.mark.parametrize("empty", [False, True])
def test_no_database_yet(tmp_path, monkeypatch, capsys, empty):
    monkeypatch.setenv("AIPORTAL_DB_FILE", str(tmp_path / "a.db"))
    monkeypatch.setenv("AIPORTAL_DATA_DIR", str(tmp_path / "data"))
    if empty:
        (tmp_path / "a.db").touch()
    assert cli.main(["readers"]) == 0
    captured = capsys.readouterr()
    assert (captured.out, captured.err) == ("no newsroom data yet\n", "")
