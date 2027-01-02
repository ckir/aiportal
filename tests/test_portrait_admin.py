from contextlib import closing
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from aiportal.db import open_db, to_db
from aiportal.portrait_admin import (
    ListingConfig,
    list_portraits,
    restore,
    status_lines,
    withdraw,
)
from aiportal.portrait_config import Painter
from aiportal.roster import Editor, Roster

ATHENS = ZoneInfo("Europe/Athens")
NOW = datetime(2026, 12, 29, 8, 0, tzinfo=UTC)
AT = datetime(2026, 12, 29, 4, 15, tzinfo=UTC)
NAMES = ("flux-2-klein-9b", "flux-2-klein-4b", "flux-2-dev", "flux-1-schnell", "lucid-origin", "phoenix-1.0")
CONFIG = ListingConfig(ATHENS, tuple(Painter(name, f"@cf/{name}") for name in NAMES))
ROSTER = Roster(
    tuple(Editor(id, id, "family", "maker", (f"up/{id}",)) for id in ("gpt-oss-120b", "gemma-4-31b", "glm-5.3"))
)
PAINTERS_LINE = (
    "painters: flux-2-klein-9b (default), flux-2-klein-4b, flux-2-dev, flux-1-schnell, lucid-origin, phoenix-1.0"
)


@pytest.fixture
def db(tmp_path):
    with closing(open_db(tmp_path / "a.db")) as connection:
        yield connection


def add_portrait(db, editor_id, state, *, painter="flux-2-klein-9b", at=AT, made_by="timer"):
    """A stored portrait; its pictures are not UTF-8 text, and nothing here has a use for them."""
    painted = state != "words"
    return db.execute(
        "INSERT INTO portrait (editor_id, display_name, maker, family, state, words, routed_via, words_at,"
        " painter, picture, small, painted_at, made_by, changed_at)"
        " VALUES (?, ?, 'maker', 'family', ?, 'I am sixty-one.', 'host/up', ?, ?, ?, ?, ?, ?, ?)",
        (
            editor_id,
            editor_id,
            state,
            to_db(at),
            painter if painted else None,
            b"\xff" if painted else None,
            b"\xfe" if painted else None,
            to_db(at) if painted else None,
            made_by,
            to_db(at),
        ),
    ).lastrowid


def add_failure(db, editor_id, at, reason="error 502", step="picture", made_by="timer"):
    db.execute(
        "INSERT INTO portrait_failure (editor_id, day, at, step, reason, made_by) VALUES (?, ?, ?, ?, ?, ?)",
        (editor_id, at.astimezone(ATHENS).date().isoformat(), to_db(at), step, reason, made_by),
    )


def states(db):
    return [tuple(row) for row in db.execute("SELECT id, state, changed_at FROM portrait ORDER BY id")]


def test_no_portraits(db):
    assert list_portraits(db, ROSTER, CONFIG) == [
        "no portraits yet",
        "without a portrait: gpt-oss-120b, gemma-4-31b, glm-5.3",
        PAINTERS_LINE,
    ]


def test_the_first_painter_on_a_space_is_marked_as_the_backup(db):
    painters = (
        Painter("flux-2-klein-9b", "@cf/flux-2-klein-9b"),
        Painter("flux-2-dev", "@cf/flux-2-dev"),
        Painter("space-x", "x", "owner/space", "x"),
        Painter("space-y", "y", "owner/space"),
    )
    line = "painters: flux-2-klein-9b (default), flux-2-dev, space-x (backup), space-y"

    assert list_portraits(db, ROSTER, ListingConfig(ATHENS, painters))[-1] == line
    assert list_portraits(db, ROSTER, ListingConfig(ATHENS, painters, space_fault="m"))[-2:] == [
        line,
        "the painters on a Space cannot be used: m",
    ]


def test_a_model_without_an_upstream_id_cannot_be_asked(db):
    roster = Roster((*ROSTER.editors[:2], Editor("glm-5.3", "glm-5.3", "family", "maker", ())))

    assert list_portraits(db, roster, CONFIG)[1] == (
        "without a portrait: gpt-oss-120b, gemma-4-31b, glm-5.3 (cannot be asked)"
    )


def test_the_list_newest_first_with_local_dates(db):
    add_portrait(db, "gpt-oss-120b", "replaced")
    # 22:30Z belongs to the next day in Athens.
    add_portrait(db, "gpt-oss-120b", "public", painter="lucid-origin", at=datetime(2026, 12, 28, 22, 30, tzinfo=UTC))
    add_portrait(db, "gemma-4-31b", "words")
    statements = []
    db.set_trace_callback(statements.append)

    assert list_portraits(db, ROSTER, CONFIG) == [
        "2  2026-12-29  gpt-oss-120b  lucid-origin  public",
        "1  2026-12-29  gpt-oss-120b  flux-2-klein-9b  replaced",
        "words kept, not painted: gemma-4-31b",
        "without a portrait: gemma-4-31b, glm-5.3",
        PAINTERS_LINE,
    ]
    assert not [s for s in statements if "*" in s or "picture" in s or "small" in s]


def test_the_kinds_with_nothing_to_say_are_left_out(db):
    for editor in ROSTER.editors:
        add_portrait(db, editor.id, "public")

    lines = list_portraits(db, ROSTER, ListingConfig(ATHENS, ()))

    assert len(lines) == 3
    assert all(line.endswith("  public") for line in lines)


def test_the_list_cannot_move_the_cursor(db):
    add_portrait(db, "gone\x1b[31m\nmodel", "public")
    add_portrait(db, "kept\x1b[2J", "words")

    lines = list_portraits(db, ROSTER, CONFIG)

    assert lines[0] == "1  2026-12-29  gone[31m model  flux-2-klein-9b  public"
    assert lines[1] == "words kept, not painted: kept[2J"


def test_withdraw(db):
    add_portrait(db, "glm-5.3", "replaced")
    add_portrait(db, "glm-5.3", "public")
    add_portrait(db, "gemma-4-31b", "public")
    before = states(db)

    assert withdraw(db, "glm-5.3", NOW) == "portrait 2 of glm-5.3 withdrawn"

    assert states(db) == [before[0], (2, "withdrawn", to_db(NOW)), before[2]]


@pytest.mark.parametrize("state", [None, "words", "withdrawn", "replaced"])
def test_withdraw_refusals(db, state):
    if state:
        add_portrait(db, "glm-5.3", state)
    before = states(db)

    with pytest.raises(ValueError, match="^glm-5.3 has no public portrait$"):
        withdraw(db, "glm-5.3", NOW)

    assert states(db) == before
    assert not db.in_transaction


@pytest.mark.parametrize("state", ["replaced", "withdrawn"])
def test_restore_replaces_the_public_one(db, state):
    add_portrait(db, "glm-5.3", state)
    add_portrait(db, "glm-5.3", "public")
    add_portrait(db, "glm-5.3", "replaced")
    add_portrait(db, "gemma-4-31b", "public")
    before = states(db)

    assert restore(db, 1, NOW) == "portrait 1 of glm-5.3 is public"

    assert states(db) == [(1, "public", to_db(NOW)), (2, "replaced", to_db(NOW)), before[2], before[3]]


@pytest.mark.parametrize(
    ("portrait_id", "message"),
    [(9, "no portrait 9"), (2, "no portrait 2"), (2**63, f"no portrait {2**63}"), (1, "portrait 1 is already public")],
)
def test_restore_refusals(db, portrait_id, message):
    add_portrait(db, "glm-5.3", "public")
    add_portrait(db, "glm-5.3", "words")
    before = states(db)

    with pytest.raises(ValueError, match=f"^{message}$"):
        restore(db, portrait_id, NOW)

    assert states(db) == before
    assert not db.in_transaction


def test_status_says_nothing_when_there_is_nothing(db):
    add_portrait(db, "glm-5.3", "words")
    assert status_lines(db, ATHENS, NOW) == []


def test_status_names_each_portrait_and_failure(db):
    add_portrait(db, "gpt-oss-120b", "public")
    add_failure(db, "glm-5.3", AT + timedelta(minutes=15))
    add_failure(db, "gemma-4-31b", AT + timedelta(minutes=30), "too_short", "words", "command")

    assert status_lines(db, ATHENS, NOW) == [
        "portrait made: gpt-oss-120b at 2026-12-29T04:15:00.000000Z by timer, painter flux-2-klein-9b",
        "portrait failed: glm-5.3 at 2026-12-29T04:30:00.000000Z by timer: picture: error 502",
        "portrait failed: gemma-4-31b at 2026-12-29T04:45:00.000000Z by command: words: too_short",
    ]


def test_status_covers_today_and_yesterday_by_the_owners_time_zone(db):
    # 22:30Z on the 28th is the 29th in Athens: still listed all through the 30th.
    late = datetime(2026, 12, 28, 22, 30, tzinfo=UTC)
    add_portrait(db, "gpt-oss-120b", "withdrawn", at=late)
    add_failure(db, "glm-5.3", late)

    for now in (late, datetime(2026, 12, 30, 21, 59, tzinfo=UTC)):
        assert len(status_lines(db, ATHENS, now)) == 2
    # The 31st in Athens: the 29th is the day before yesterday.
    assert status_lines(db, ATHENS, datetime(2026, 12, 30, 22, 0, tzinfo=UTC)) == []


def test_status_cannot_move_the_cursor(db):
    add_portrait(db, "a\x1b[2J", "public", at=AT)
    add_failure(db, "b\nc", AT, "bad\x1b")

    assert status_lines(db, ATHENS, NOW) == [
        "portrait made: a[2J at 2026-12-29T04:15:00.000000Z by timer, painter flux-2-klein-9b",
        "portrait failed: b c at 2026-12-29T04:15:00.000000Z by timer: picture: bad",
    ]


@pytest.mark.parametrize(
    ("state", "listed"), [("withdrawn", False), ("replaced", False), ("words", True), (None, True)]
)
def test_without_a_portrait_are_only_those_that_never_had_one(db, state, listed):
    if state:
        add_portrait(db, "glm-5.3", state)

    lines = list_portraits(db, ROSTER, CONFIG)

    without = "without a portrait: gpt-oss-120b, gemma-4-31b"
    assert (without + ", glm-5.3" if listed else without) in lines
    assert ("words kept, not painted: glm-5.3" in lines) == (state == "words")
