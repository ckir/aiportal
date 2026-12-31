"""The private preview: its database, a copy without readers and without open duels, and its files."""

import base64
import json
import math
import re
import runpy
import shutil
import subprocess
import sys
import tomllib
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from frontdesk_app import (
    APPS,
    CONFIG,
    OPERATOR,
    OPERATOR_TOML,
    SECRET,
    Clock,
    browser,
    form,
    react,
    text_of,
)
from frontdesk_data import (
    T0,
    add_interview,
    add_matchup,
    add_painting,
    add_portrait,
    add_translation,
    add_votes,
    entry_ids,
    painted_bytes,
)
from newsroom_data import check_invariants

from aiportal import counting
from aiportal.brushwork import WAY, Painted, Stroke
from aiportal.db import from_db, open_db, open_db_frontdesk, to_db, transaction
from aiportal.frontdesk import wsgi
from aiportal.frontdesk.app import create_app
from aiportal.frontdesk.config import load_frontdesk_config
from aiportal.frontdesk.store import list_matchups
from aiportal.paintings import EngineFailed, visible_answer, visible_face
from aiportal.roster import Editor, Roster

_ROOT = Path(__file__).resolve().parents[1]
_PREVIEW = _ROOT / "ops" / "preview"
_CONFIG = Path(__file__).parent / "data"
_SCRIPT = runpy.run_path(str(_PREVIEW / "prepare_db.py"))
NAMES = {"alpha-1": "Alpha One", "beta-2": "Beta Two", "gamma-3": "Gamma Three"}
# In every text of the open duels, and in nothing else. Short, so that it lies on one page of the file.
MARK = "zqhidden"


class Engine:
    """A stand-in for the painting engine: other pictures than those the site has, one stroke for each sentence."""

    def __init__(self, during=None, fails=False):
        self.calls, self.during, self.fails = [], during, fails

    def __call__(self, picture, sentences, *, seed, answer, timeout_s):
        self.calls.append((answer, tuple(sentences)))
        if self.during:
            self.during()
        if self.fails:
            raise EngineFailed("too slow")
        strokes = tuple(Stroke(12.5, 13.2, 0.5, True, number, text.split()[0], (1, 2, 3, 4))
                        for number, text in enumerate(sentences))
        if answer:
            return Painted({720: b"new answer"}, None, None, strokes)
        return Painted({240: b"new small", 640: b"new middle", 1120: b"new large"}, b"new near", 4, strokes)


def prepare(source, target, *, duels=4, engine=None, clock=None):
    return _SCRIPT["prepare"](source, target, duels=duels, clock=clock or Clock(), engine=engine or Engine(),
                              config=_CONFIG)


def rows(db, sql, *values):
    return [tuple(row) for row in db.execute(sql, values)]


def tables(db):
    return [name for (name,) in rows(db, "SELECT name FROM sqlite_master WHERE type = 'table'")]


def seed_open_duels(db):
    """A duel whose voting is open and an edition still being made, with a row in every table that can hold
    something of them. Returns the ids of the two matchups and of their entries."""
    writers = ("zqhidden-1", "other-zqhidden", "alpha-1")
    matchup = add_matchup(db, editors=writers, published_at=T0, voting_hours=24, prompt=f"{MARK} prompt?",
                          prompt_el=f"{MARK} ερώτηση;", texts=[f"{MARK} answer {number}." for number in range(3)])
    entries = entry_ids(db, matchup)
    translation = add_translation(db, "duel", matchup, translator=f"{MARK} translator")
    add_translation(db, "duel", matchup, translator=f"{MARK} translator", state="making")
    for language, sources in (("en", ()), ("el", (("translation", translation),))):
        painting = add_painting(db, editor_id="alpha-1", language=language, entry_id=entries["alpha-1"],
                                sources=(("entry", entries["alpha-1"]), *sources))
        # Over many pages, as a real one: more than the new rows can fill again.
        db.execute("UPDATE painting SET large = ? WHERE id = ?", (f"{MARK} painting ".encode() * 20_000, painting))
    making = add_matchup(db, editors=("zqhidden-1", "beta-2"), state="open", prompt=f"{MARK} next prompt?",
                         texts=[f"{MARK} next answer.", f"{MARK} next answer too."])
    at = to_db(T0)
    with transaction(db):
        for matchup_id in (matchup, making):
            (edition,) = db.execute("SELECT edition_id FROM matchup WHERE id = ?", (matchup_id,)).fetchone()
            db.execute("INSERT INTO suggestion (edition_id, text, suggested_by, created_at) VALUES (?, ?, ?, ?)",
                       (edition, f"{MARK} suggestion", f"{MARK}-1", at))
            # The editor-in-chief's call: an edition and no assignment.
            db.execute("INSERT INTO attempt (edition_id, editor_id, purpose, started_at, routed_via)"
                       " VALUES (?, 'gamma-3', 'chief', ?, ?)", (edition, at, f"{MARK}/up"))
            failed = db.execute(
                "INSERT INTO assignment (matchup_id, slot, editor_id, family, state) VALUES (?, 9, ?, 'F', 'failed')",
                (matchup_id, f"{MARK}-failed")).lastrowid
            standby = db.execute(
                "INSERT INTO assignment (matchup_id, slot, editor_id, family, state, replaces)"
                " VALUES (?, 9, ?, 'F', 'cancelled', ?)", (matchup_id, f"{MARK}-standby", failed)).lastrowid
            db.execute("INSERT INTO attempt (assignment_id, editor_id, purpose, started_at, fallback_trail)"
                       " VALUES (?, ?, 'answer', ?, ?)", (standby, f"{MARK}-standby", at, MARK))
            db.execute("INSERT INTO translation_failure (kind, piece_id, language, translator, at, reason, refusal,"
                       " made_by) VALUES ('duel', ?, 'el', 'T', ?, ?, 0, 'timer')", (matchup_id, at, MARK))
        for entry in entries.values():
            db.execute("INSERT INTO painting_failure (kind, language, editor_id, entry_id, day, at, reason)"
                       " VALUES ('answer', 'en', 'alpha-1', ?, '2026-12-25', ?, ?)", (entry, at, MARK))
        # A translator's call names no duel at all, so none of them can be told to be harmless.
        db.execute("INSERT INTO attempt (editor_id, purpose, started_at, routed_via) VALUES ('t', 'translation', ?, ?)",
                   (at, f"{MARK}/up"))
        for kind in ("returned", "last_run"):
            db.execute("INSERT INTO note (at, day, kind, detail) VALUES (?, '2026-12-25', ?, ?)",
                       (at, kind, json.dumps({"text": f"{MARK}-1 said"})))
        db.execute("INSERT INTO edition (day, started_at, deadline_at, planned_by) VALUES ('2027-03-01', ?, ?, ?)",
                   (at, at, f"{MARK}-chief"))  # begun, and still without a duel
    return (matchup, making), {*entries.values(), *entry_ids(db, making).values()}


def seed_site(db, closed=2):
    """Portraits, closed duels in both languages, an interview, and a face of each model and language made of them.
    Returns the closed duels, oldest first."""
    portraits = {editor: add_portrait(db, editor_id=editor, display_name=name) for editor, name in NAMES.items()}
    spoken = [add_translation(db, "portrait", portrait) for portrait in portraits.values()]
    duels, greek = [], []
    for number in range(closed):
        duels.append(add_matchup(db, published_at=T0 - timedelta(days=9 - number), prompt=f"Old question {number}?",
                                 prompt_el=f"Παλιά ερώτηση {number};"))
        greek.append(add_translation(db, "duel", duels[-1]))
        add_votes(db, duels[-1], {"alpha-1": 2, "beta-2": 1})
    interview = add_interview(db, published_at=T0 - timedelta(days=2))
    with transaction(db):
        db.execute("INSERT INTO attempt (interview_id, position, editor_id, purpose, started_at)"
                   " VALUES (?, 1, 'alpha-1', 'interview', ?)", (interview, to_db(T0)))
    for editor, portrait_translation in zip(NAMES, spoken, strict=True):
        entries = [("entry", entry_ids(db, duel)[editor]) for duel in duels]
        own = [("interview", interview)] if editor == "alpha-1" else []
        add_painting(db, editor_id=editor, sources=(*entries, *own))
        add_painting(db, editor_id=editor, language="el",
                     sources=(*entries, *(("translation", number) for number in (portrait_translation, *greek))))
    return duels


@pytest.fixture
def source(tmp_path):
    folder = tmp_path / "live"
    folder.mkdir()
    return folder / "aiportal.db"


@pytest.fixture
def live(source):
    with closing(open_db(source)) as db:
        yield db


@pytest.fixture
def target(tmp_path):
    folder = tmp_path / "preview"
    folder.mkdir()
    return folder / "aiportal.db"


def test_nothing_of_an_open_duel_is_in_the_copy(live, source, target):
    closed = seed_site(live)
    matchups, entries = seed_open_duels(live)
    add_votes(live, matchups[0], {"zqhidden-1": 3})
    seeded = {table for table in tables(live) for row in rows(live, f"SELECT * FROM {table}")
              if any(MARK.encode() in (value if isinstance(value, bytes) else str(value).encode()) for value in row)}
    assert seeded == {"edition", "matchup", "assignment", "attempt", "entry", "suggestion", "note", "translation",
                      "translation_part", "translation_failure", "painting", "painting_failure"}

    prepare(source, target)

    assert MARK.encode() not in target.read_bytes()
    assert [path.name for path in target.parent.iterdir()] == ["aiportal.db"]
    with closing(open_db_frontdesk(target)) as db:
        marks = [(table, row) for table in tables(db) for row in rows(db, f"SELECT * FROM {table}")
                 if MARK in repr(row)]
        assert marks == []
        # Nor a number that names one: what is left refers to the closed duels and to their copies.
        kept = {number for (number,) in rows(db, "SELECT id FROM matchup")}
        assert set(closed) < kept and len(kept) == 4 and not kept & set(matchups)
        numbers = {number for (number,) in rows(db, "SELECT id FROM entry")}
        assert not numbers & entries
        for sql in ("SELECT matchup_id FROM entry", "SELECT matchup_id FROM assignment",
                    "SELECT matchup_id FROM reaction", "SELECT piece_id FROM translation WHERE kind = 'duel'",
                    "SELECT piece_id FROM translation_failure WHERE kind = 'duel'"):
            assert {number for (number,) in rows(db, sql)} <= kept, sql
        for sql in ("SELECT entry_id FROM painting WHERE entry_id IS NOT NULL",
                    "SELECT source_id FROM painting_source WHERE kind = 'entry'",
                    "SELECT entry_id FROM painting_failure WHERE entry_id IS NOT NULL"):
            assert {number for (number,) in rows(db, sql)} <= numbers, sql
        # Only calls that name a closed duel or an interview; a translator's name none.
        assert rows(db, "SELECT count(*) FROM attempt WHERE purpose = 'answer'") == [(6,)]
        assert rows(db, "SELECT DISTINCT purpose FROM attempt ORDER BY purpose") == [("answer",), ("interview",)]
        assert rows(db, "SELECT count(*) FROM edition WHERE closed_at IS NULL") == [(0,)]
        assert rows(db, "PRAGMA foreign_key_check") == []
        # VACUUM leaves no page free: what is deleted would stand in one.
        assert rows(db, "PRAGMA freelist_count") == [(0,)]
        assert rows(db, "PRAGMA journal_mode") == [("wal",)]  # as the live one


def test_a_duel_that_closes_while_the_copy_is_made_counts_as_open(live, source, target):
    """The clock is read before the database: what was open then is left out, whatever the time is afterwards."""
    seed_site(live)
    seed_open_duels(live)
    clock = Clock()

    def late():
        clock.now = T0 + timedelta(hours=25)

    prepare(source, target, engine=Engine(during=late), clock=clock)

    assert MARK.encode() not in target.read_bytes()


def test_a_duel_without_a_closing_time_counts_as_open(live, source, target):
    seed_site(live)
    (matchup, _), _ = seed_open_duels(live)
    live.execute("UPDATE matchup SET voting_closes_at = NULL WHERE id = ?", (matchup,))
    prepare(source, target)
    assert MARK.encode() not in target.read_bytes()


@pytest.mark.parametrize("open_duel", [False, True])
def test_without_a_closed_duel_the_faces_stay(live, source, target, open_duel):
    seed_site(live, closed=0)
    if open_duel:
        seed_open_duels(live)
    sql = "SELECT * FROM painting WHERE kind = 'face' ORDER BY id"
    faces = rows(live, sql)
    assert len(faces) == len(NAMES) * 2

    prepare(source, target)

    assert MARK.encode() not in target.read_bytes()
    with closing(open_db_frontdesk(target)) as db:
        assert rows(db, sql) == faces
        assert rows(db, "SELECT count(*) FROM painting WHERE kind = 'answer'") == [(0,)]
        assert rows(db, "SELECT count(*) FROM matchup") == [(0,)]


def test_no_reader_is_in_the_copy(live, source, target):
    """The votes stay as the site keeps them after a closing. Also none of a duel that has closed but has not been erased yet: it still has its salt and its numbers."""
    seed_site(live)
    numbers = [counting.agree(live, T0).number for _ in range(3)]
    kept = [value for row in rows(live, "SELECT reader_id, range_digest FROM reaction") for value in row]
    assert len(kept) == 12 and None not in kept

    prepare(source, target)

    content = target.read_bytes()
    assert [text for text in (*numbers, *kept, "s" * 32) if text.encode() in content] == []
    with closing(open_db_frontdesk(target)) as db:
        assert rows(db, "SELECT count(*), count(reader_id), count(range_digest) FROM reaction") == [(6, 0, 0)]
        for table in ("counted_reader", "counted_day"):
            assert rows(db, f"SELECT count(*) FROM {table}") == [(0,)], table
        salts = [salt for (salt,) in rows(db, "SELECT range_salt FROM matchup WHERE range_salt IS NOT NULL")]
        assert len(salts) == len(set(salts)) == 2
        assert all(re.fullmatch("[0-9a-f]{32}", salt) for salt in salts)


@pytest.fixture
def visit(roster, monkeypatch):
    """A browser at the front desk on a database."""
    def at(db_file, clock):
        added = tuple(Editor(editor, name, name.split()[0], "A maker", ()) for editor, name in NAMES.items())
        application = create_app(db_file=db_file, config=CONFIG, roster=Roster(roster.editors + added), secret=SECRET,
                                 clock=clock, timezone=ZoneInfo("Europe/Athens"), operator=OPERATOR)
        monkeypatch.setitem(APPS, "app", application)
        return browser()
    return at


def test_the_copied_duels_can_be_voted_on_and_the_faces_stay(live, source, target, visit):
    closed = seed_site(live)
    addresses = [f"/paintings/{editor}/{language}/{size}.webp" for editor in NAMES for language in ("en", "el")
                 for size in ("small", "middle", "large", "near")]
    clock = Clock()
    before = {address: visit(source, clock).get(address) for address in addresses}
    assert {response.status_code for response in before.values()} == {200}

    prepare(source, target)

    client = visit(target, clock)
    assert {address: client.get(address).data for address in addresses} == {
        address: response.data for address, response in before.items()}
    with closing(open_db_frontdesk(target)) as db:
        check_invariants(db, clock.now)
        copies = rows(db, "SELECT id, prompt_text, voting_closes_at FROM matchup WHERE range_salt IS NOT NULL ORDER BY id")
        texts = {matchup: dict(rows(db, "SELECT text, editor_id FROM entry WHERE matchup_id = ?", matchup))
                 for matchup, *_ in copies}
        days = [day for (day,) in rows(db, "SELECT day FROM edition")]
    assert min(matchup for matchup, *_ in copies) > max(closed)
    # The newest last, so that it leads the front page as it did.
    assert [prompt for _, prompt, _ in copies] == ["Old question 0?", "Old question 1?"]
    assert {from_db(closes) for *_, closes in copies} == {clock.now + timedelta(days=7)}
    assert len(days) == len(set(days)) == 4

    for matchup, *_ in copies:
        page = client.get(f"/matchup/{matchup}")
        pages = text_of(page) + text_of(client.get(f"/el/matchup/{matchup}"))
        assert "Ελληνικά: An answer by" in pages
        assert [word for editor, name in NAMES.items() for word in (name, f"/models/{editor}", f"/paintings/{editor}")
                if word in pages] == []
        assert "/answers/" not in pages
        paintings = [f"/matchup/{matchup}/answers/{position}/{language}.webp" for position in (1, 2, 3)
                     for language in ("en", "el")]
        assert {client.get(address).status_code for address in paintings} == {404}

        assert react(client, matchup, form(page)[0], "1").status_code == 303

        shown = text_of(client.get(f"/matchup/{matchup}"))
        assert [name for name in NAMES.values() if name not in shown] == []
        assert {(answer.status_code, answer.data) for answer in map(client.get, paintings)} == {(200, b"new answer")}
        assert {client.get(address.replace(".webp", ".json")).status_code for address in paintings} == {200}
        assert texts[matchup] == {f"An answer by {editor}.": editor for editor in NAMES}
    with closing(open_db_frontdesk(target)) as db:
        assert rows(db, "SELECT kind, counted FROM reaction WHERE reader_id IS NOT NULL") == [("vote", 1)] * 2


def test_a_closed_duel_shows_the_results_it_had_and_its_copy_begins_without_votes(live, source, target, visit):
    closed = seed_site(live)
    live.execute("UPDATE reaction SET counted = 0 WHERE id = 1")
    clock = Clock()

    def results(db_file):
        visit(db_file, clock)
        pages = [text_of(browser().get(f"{language}/matchup/{duel}")) for duel in closed for language in ("", "/el")]
        with closing(open_db_frontdesk(db_file)) as db:
            votes = rows(db, "SELECT matchup_id, kind, entry_id, counted, entry_order, created_at, language"
                             " FROM reaction ORDER BY id")
            shown = {view.id: [entry.votes for entry in view.entries] for view in list_matchups(db)}
        return pages, votes, shown

    pages, votes, shown = results(source)
    assert list(shown.values()) == [[2, 1, 0], [1, 1, 0]]

    prepare(source, target)

    copied_pages, copied_votes, copied = results(target)
    assert copied_pages == pages
    assert copied_votes == votes
    assert {duel: copied.pop(duel) for duel in closed} == shown
    assert list(copied.values()) == [[0, 0, 0]] * 2


def test_the_newest_whole_duels_are_copied_and_no_more_than_asked(live, source, target):
    closed = seed_site(live, closed=5)
    live.execute("UPDATE translation SET state = 'withdrawn' WHERE kind = 'duel' AND piece_id = ?", (closed[4],))
    without_portrait = add_matchup(live, editors=("alpha-1", "delta-4"), published_at=T0 - timedelta(days=2),
                                   prompt="Of one without a portrait?")
    add_translation(live, "duel", without_portrait)

    said = prepare(source, target, duels=2)

    with closing(open_db_frontdesk(target)) as db:
        assert rows(db, "SELECT prompt_text FROM matchup WHERE range_salt IS NOT NULL ORDER BY id") == [
            ("Old question 2?",), ("Old question 3?",)]
    assert "duels opened again: 2 of 2" in said
    assert "answer paintings: 12 of 12" in said


def test_the_order_in_which_the_copies_are_stored_tells_nothing(live, source, tmp_path):
    seed_site(live)
    orders = set()
    for number in range(12):
        copy = tmp_path / f"{number}.db"
        prepare(source, copy)
        with closing(open_db_frontdesk(copy)) as db:
            orders.add(tuple(editor for (editor,) in rows(
                db, "SELECT editor_id FROM entry WHERE matchup_id = (SELECT max(id) FROM matchup) ORDER BY id")))
    assert len(orders) > 1


def test_a_face_painted_another_way_is_painted_anew(live, source, target):
    seed_site(live)
    live.execute("UPDATE painting SET way = ? WHERE editor_id = 'beta-2'", (WAY - 1,))
    prepare(source, target)
    now = Clock().now
    with closing(open_db_frontdesk(target)) as db:
        assert rows(db, "SELECT DISTINCT way FROM painting") == [(WAY,)]
        for language in ("en", "el"):
            assert visible_face(db, "beta-2", language, now)["large"] == b"new large"
            assert visible_face(db, "alpha-1", language, now)["large"] == painted_bytes("large", "alpha-1", language)


def test_a_failed_painting_is_said_and_names_no_author(live, source, target):
    seed_site(live)
    said = prepare(source, target, engine=Engine(fails=True))
    assert "answer paintings: 0 of 12" in said
    assert not any(editor in line for line in said for editor in NAMES)
    with closing(open_db_frontdesk(target)) as db:
        (entry,), *_ = rows(db, "SELECT max(id) FROM entry")
        assert visible_answer(db, entry, "en", Clock().now) is None


def test_the_source_is_left_as_it_was(live, source, target, tmp_path):
    """Its file and its `-wal`, which a last connection that may write would empty into the file."""
    seed_site(live)
    seed_open_duels(live)
    folder = tmp_path / "still"
    folder.mkdir()
    still = folder / "aiportal.db"
    for suffix in ("", "-wal"):
        shutil.copyfile(f"{source}{suffix}", f"{still}{suffix}")
    before = {suffix: Path(f"{still}{suffix}").read_bytes() for suffix in ("", "-wal")}
    assert before["-wal"]

    prepare(still, target)

    assert {suffix: Path(f"{still}{suffix}").read_bytes() for suffix in ("", "-wal")} == before


def test_the_source_can_be_written_all_the_while(live, source, target):
    """By a program that began before the copy and has not ended, and again while the copies are painted."""
    seed_site(live)
    live.execute("BEGIN IMMEDIATE")
    live.execute("UPDATE edition SET calls_used = 1")

    def write():
        if live.in_transaction:
            live.execute("COMMIT")
        live.execute("UPDATE edition SET calls_used = calls_used + 1")
        assert live.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] == 0  # no reader holds it off

    engine = Engine(during=write)
    prepare(source, target, engine=engine)
    assert engine.calls
    with closing(open_db_frontdesk(target)) as db:
        assert rows(db, "SELECT max(calls_used) FROM edition") == [(0,)]


@pytest.mark.parametrize("change", [
    "CREATE TABLE secret_ballot (id INTEGER PRIMARY KEY, author TEXT)",
    "ALTER TABLE matchup ADD COLUMN author TEXT",
    "CREATE VIEW authors AS SELECT editor_id FROM entry",
    "ANALYZE",  # its tables hold samples of what is stored
    "DROP TABLE translator_rest",
])
def test_a_schema_it_does_not_know_whole_is_refused(live, source, target, change):
    seed_site(live)
    live.execute(change)
    with pytest.raises(_SCRIPT["PrepareError"], match="does not know|is missing"):
        prepare(source, target)
    assert list(target.parent.iterdir()) == []


def test_the_script_says_of_every_column_what_becomes_of_it(live):
    assert _SCRIPT["TABLES"] == {
        table: {name for (name,) in rows(live, "SELECT name FROM pragma_table_xinfo(?)", table)}
        for table in tables(live)}


def test_another_version_is_refused(live, source, target):
    live.execute("PRAGMA user_version = 8")
    with pytest.raises(_SCRIPT["DatabaseError"], match="version 8"):
        prepare(source, target)
    assert list(target.parent.iterdir()) == []


@pytest.mark.parametrize("suffix", ["", "-wal", "-shm", "-journal"])
def test_a_target_that_is_there_or_belongs_to_the_source_is_refused(live, source, target, suffix):
    seed_site(live)
    linked = target.with_name("linked.db")
    linked.symlink_to(source)
    before = source.read_bytes()
    beside = Path(f"{target}{suffix}")
    beside.write_bytes(b"there")
    for refused in (target, Path(f"{source}{suffix}"), linked, Path(f"{target.parent}/../live/aiportal.db{suffix}")):
        with pytest.raises(_SCRIPT["PrepareError"]):
            prepare(source, refused)
    assert beside.read_bytes() == b"there"
    assert source.read_bytes() == before


def test_the_command_makes_a_private_file_and_says_what_went_wrong(live, source, target, capsys):
    seed_site(live)
    live.close()
    main = _SCRIPT["main"]
    assert main([str(source), str(target), "--duels", "0"]) == 0
    assert target.stat().st_mode & 0o777 == 0o600
    assert "duels opened again: 0 of 0" in capsys.readouterr().out
    assert main([str(source), str(target)]) == 1
    assert "is there already" in capsys.readouterr().err
    assert main([str(source.with_name("none.db")), str(target.with_name("new.db"))]) == 1
    assert "unable to open" in capsys.readouterr().err
    assert not source.with_name("none.db").exists()


# The files of the installation.


def _toml(name):
    return tomllib.loads((_PREVIEW / name).read_text(encoding="utf-8"))


def _lines(name):
    lines = (line.strip() for line in (_PREVIEW / name).read_text(encoding="utf-8").splitlines())
    return [line for line in lines if line and not line.startswith("#")]


_UNITS = {
    "aiportal-preview.socket": [
        "[Unit]",
        "Description=aiportal preview socket",
        "[Socket]",
        "ListenStream=/run/aiportal-preview/frontdesk.sock",
        "SocketUser=caddy",
        "SocketGroup=caddy",
        "SocketMode=0600",
        "DirectoryMode=0755",
    ],
    "aiportal-preview.service": [
        "[Unit]",
        "Description=aiportal preview",
        "Requires=aiportal-preview.socket",
        "[Service]",
        "Type=notify",
        "DynamicUser=yes",
        "UMask=0077",
        "WorkingDirectory=/opt/aiportal-preview",
        "Environment=AIPORTAL_SETTINGS_FILE=/run/aiportal-preview-conf/settings.toml",
        "Environment=HOME=/var/lib/aiportal-preview",
        "ExecStart=/opt/aiportal-preview/.venv/bin/gunicorn -c /opt/aiportal-preview/ops/public/gunicorn.conf.py",
        "StateDirectory=aiportal-preview",
        "StateDirectoryMode=0700",
        "ProtectHome=yes",
        "ProtectSystem=strict",
        "InaccessiblePaths=/var/lib/aiportal /var/lib/aiportal-web /etc/aiportal",
        "NoNewPrivileges=yes",
        "PrivateTmp=yes",
        "MemoryMax=512M",
        "Restart=on-failure",
        "RestartSec=60",
    ],
}


@pytest.mark.parametrize("name", _UNITS)
def test_each_unit_holds_exactly_the_expected_lines(name):
    assert _lines(name) == _UNITS[name]


def test_the_units_and_settings_name_only_their_own_folders():
    own = r"/(opt|var/lib|run)/aiportal-preview(-conf)?(/[\w./-]*)?"
    for name in (*_UNITS, "settings.toml", "frontdesk.toml", "Caddyfile.part"):
        lines = [line for line in _lines(name) if not line.startswith("InaccessiblePaths=")]
        paths = [path for line in lines for path in re.findall(r"(?<![\w:/.}])/[\w./-]+", line.replace("unix//", "/"))]
        assert [path for path in paths if not re.fullmatch(own, path)] == [], name
    assert _toml("settings.toml") == {
        "AIPORTAL_DB_FILE": "/var/lib/aiportal-preview/aiportal.db",
        "AIPORTAL_DATA_DIR": "/var/lib/aiportal-preview",
        "AIPORTAL_FRONTDESK_FILE": "/run/aiportal-preview-conf/frontdesk.toml",
        "AIPORTAL_COOKIE_SECRET_FILE": "/var/lib/aiportal-preview/cookie.secret",
    }


def test_the_settings_differ_from_the_public_ones_in_the_address_only():
    public = tomllib.loads((_ROOT / "ops" / "public" / "frontdesk.toml").read_text(encoding="utf-8"))
    assert _toml("frontdesk.toml") == public | {"site_url": "https://preview.kirgoussios.com"}
    load_frontdesk_config(_PREVIEW / "frontdesk.toml")


def test_the_application_starts_from_the_preview_settings(live, source, tmp_path, monkeypatch):
    seed_site(live)
    state, conf = tmp_path / "state", tmp_path / "conf"
    state.mkdir()
    conf.mkdir()
    prepare(source, state / "aiportal.db")
    for name in ("settings.toml", "frontdesk.toml"):
        moved = (_PREVIEW / name).read_text(encoding="utf-8")
        for own, here in (("/var/lib/aiportal-preview", state), ("/run/aiportal-preview-conf", conf)):
            moved = moved.replace(own, str(here))
        (conf / name).write_text(moved, encoding="utf-8")
    (conf / "operator.toml").write_text(OPERATOR_TOML, encoding="utf-8")
    # Files that stop the program if it looks at them, as /etc/aiportal does: the service may not open it.
    for place in ("USER_SETTINGS_FILE", "SYSTEM_SETTINGS_FILE"):
        other = tmp_path / place
        other.write_text("not = = toml", encoding="utf-8")
        monkeypatch.setattr(f"aiportal.settings.{place}", other)
    for line in _lines("aiportal-preview.service"):
        if line.startswith("Environment="):
            name, value = line.removeprefix("Environment=").split("=", 1)
            value = value.replace("/run/aiportal-preview-conf", str(conf))
            monkeypatch.setenv(name, value.replace("/var/lib/aiportal-preview", str(state)))

    application = wsgi.build_app()

    monkeypatch.setitem(APPS, "app", application)
    assert browser().get("/").status_code == 200
    assert "Old question 1?" in text_of(browser().get("/arena"))
    # What it writes is in its own folder.
    assert sorted(path.name for path in state.iterdir()) == ["aiportal.db", "cookie.secret"]
    assert sorted(path.name for path in conf.iterdir()) == ["frontdesk.toml", "operator.toml", "settings.toml"]


_LIVE = ["tls {", "issuer acme {", "dir https://acme-v02.api.letsencrypt.org/directory", "}", "}"]
_NO_LOG = ["log aiportal {", "output discard", "}"]


def test_the_caddy_block_holds_exactly_the_expected_lines():
    assert _lines("Caddyfile.part") == [
        "https://preview.kirgoussios.com {",
        *_LIVE,
        *_NO_LOG,
        "route {",
        "@stranger {",
        "header Authorization *",
        'not vars_regexp {header.Authorization} "^Basic cHJldmlldz[opqr]"',
        "}",
        'header @stranger WWW-Authenticate "Basic realm=restricted"',
        "respond @stranger 401",
        "basic_auth {",
        "preview @PASSWORD_HASH@",
        "}",
        "}",
        "encode zstd gzip",
        'header Strict-Transport-Security "max-age=31536000"',
        'header X-Robots-Tag "noindex, nofollow, noarchive"',
        "request_header -Incremental",
        "reverse_proxy unix//run/aiportal-preview/frontdesk.sock {",
        "request_buffers 32k",
        "response_buffers 4MiB",
        "header_up X-Aiportal-Client-Address {remote_host}",
        "transport http {",
        "keepalive 3s",
        "}",
        "}",
        "}",
        "http://preview.kirgoussios.com, http://preview.kirgoussios.com. {",
        *_NO_LOG,
        "redir https://preview.kirgoussios.com{uri} permanent",
        "}",
    ]


def test_only_the_users_name_reaches_the_password_check():
    [pattern] = re.findall(r'"(\^Basic [^"]+)"', (_PREVIEW / "Caddyfile.part").read_text(encoding="utf-8"))
    for user, passes in (("preview", True), ("previe", False), ("preview1", False), ("previewer", False),
                         ("Preview", False), ("admin", False), ("", False)):
        for password in ("", "a", "~~~", "\u03b1\u03b2"):
            header = "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()
            assert bool(re.search(pattern, header)) is passes, (user, password)


def _blocks():
    """The README's shell blocks."""
    return re.findall(r"```sh\n(.*?)```", (_PREVIEW / "README.md").read_text(encoding="utf-8"), re.DOTALL)


def test_every_command_of_the_readme_is_whole():
    blocks = _blocks()
    assert blocks
    for block in blocks:
        checked = subprocess.run(["bash", "-n"], input=block, text=True, capture_output=True, check=False)
        assert (checked.returncode, checked.stderr) == (0, ""), block


def test_taking_the_block_out_of_the_caddyfile_leaves_it_as_it_was():
    """With the README's own expression, whatever was written before and after the block."""
    part = (_PREVIEW / "Caddyfile.part").read_text(encoding="utf-8")
    [expression] = {found for block in _blocks()
                    for found in re.findall(r"sed '(/\^# aiportal-preview[^']*)'", block)}
    before, after = "https://kirgoussios.com {\n}\n", "https://aishelter.kirgoussios.com {\n}\n"
    left = subprocess.run(["sed", expression], input=before + part + after, text=True, capture_output=True, check=True)
    assert left.stdout == before + after


def test_the_password_is_random_enough_for_a_quick_hash():
    [block] = [block for block in _blocks() if "hash-password" in block]
    [code] = re.findall(r"python3 -c '([^']+)'", block)
    made = [subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.strip()
            for _ in range(2)]
    [letters] = re.findall(r'choice\("(\w+)"\)', code)
    assert len(set(letters)) == len(letters) and not set(letters) & set("0o1il5s2z8bvq9")
    assert made[0] != made[1]
    for password in made:
        assert re.fullmatch(rf"[{letters}]{{4}}(-[{letters}]{{4}}){{3}}", password)
    assert 16 * math.log2(len(letters)) >= 64
    assert "caddy hash-password --algorithm bcrypt --bcrypt-cost 8" in block


def test_the_look_afterwards_names_every_place():
    look = _blocks()[-1]
    for place in ("/var/lib/aiportal-preview", "/var/lib/private/aiportal-preview", "/run/aiportal-preview-conf",
                  "/run/aiportal-preview", "/opt/aiportal-preview", "/run/systemd/system/aiportal-preview.service",
                  "/run/systemd/system/aiportal-preview.socket", "/etc/caddy/Caddyfile", "aiportal-preview-end.timer",
                  "aiportal-preview-end.service", "worktree /opt/aiportal-preview"):
        assert re.search(rf"{re.escape(place)}(?![\w-])", look), place


def test_no_file_holds_a_password_hash_or_a_detail():
    files = [path for path in _PREVIEW.rglob("*") if path.is_file() and "__pycache__" not in path.parts]
    assert {path.name for path in files} == {*_UNITS, "Caddyfile.part", "README.md", "frontdesk.toml",
                                             "prepare_db.py", "settings.toml"}
    for path in files:
        content = path.read_text(encoding="utf-8")
        assert not re.search(r"\$2[aby]\$|\$argon2", content), path.name
        assert not re.search(r"[\w.]+@[\w-]+\.\w+", content), path.name
        assert set(re.findall(r"@[A-Z][A-Z0-9_]*@", content)) <= {"@PASSWORD_HASH@"}, path.name
