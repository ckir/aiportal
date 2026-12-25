from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest
from frontdesk_data import add_matchup

from aiportal import cli
from aiportal.db import open_db
from aiportal.frontdesk.store import record_reaction

READERS = "2026-12-25  {} pages{}  2 readers acted\n2026-12-24  0 pages  1 reader acted\n" \
    "1 reader acted on more than one day\n"


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("AIPORTAL_DB_FILE", str(tmp_path / "a.db"))
    monkeypatch.setenv("AIPORTAL_DATA_DIR", str(tmp_path / "data"))
    first = datetime(2026, 12, 24, 6, 0, tzinfo=UTC)
    with closing(open_db(tmp_path / "a.db")) as db:
        one = add_matchup(db, published_at=first, voting_hours=72)
        two = add_matchup(db, published_at=first, voting_hours=72)
        for matchup, reader, day in ((one, "A", 0), (two, "A", 1), (one, "B", 1), (two, "B", 1)):
            outcome = record_reaction(db, matchup_id=matchup, reader_id=reader, kind="skip", entry_id=None,
                                      range_digest=reader, entry_order=(1, 2, 3),
                                      now=first + timedelta(days=day, hours=1))
            assert outcome == "counted"
    return tmp_path


def test_pages_and_readers_newest_day_first(folder, capsys):
    (folder / "page-totals.json").write_text('{"2026-12-25": {"matchup": 12, "home": 3}}', encoding="utf-8")
    assert cli.main(["readers"]) == 0
    captured = capsys.readouterr()
    assert captured.out == READERS.format(15, " (home 3, matchup 12)") and captured.err == ""


def test_a_day_with_one_page(folder, capsys):
    (folder / "page-totals.json").write_text('{"2026-12-25": {"home": 1}}', encoding="utf-8")
    assert cli.main(["readers"]) == 0
    assert capsys.readouterr().out.splitlines()[0] == "2026-12-25  1 page (home 1)  2 readers acted"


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


@pytest.mark.parametrize("empty", [False, True])
def test_no_database_yet(tmp_path, monkeypatch, capsys, empty):
    monkeypatch.setenv("AIPORTAL_DB_FILE", str(tmp_path / "a.db"))
    monkeypatch.setenv("AIPORTAL_DATA_DIR", str(tmp_path / "data"))
    if empty:
        (tmp_path / "a.db").touch()
    assert cli.main(["readers"]) == 0
    captured = capsys.readouterr()
    assert (captured.out, captured.err) == ("no newsroom data yet\n", "")
