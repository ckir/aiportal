import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import timedelta

import httpx
import pytest
from conftest import FROZEN_ENV
from newsroom_data import (
    START,
    WRITERS,
    Clock,
    calls_used,
    check_invariants,
    completions,
    greek,
    in_turn,
    numbered_lines,
    one,
    refusing,
    rows,
    started,
    translated,
)

from aiportal import translations as module
from aiportal.db import open_db, to_db, transaction
from aiportal.newsroom import Newsroom, _last_turns, close_interrupted, pick_writers
from aiportal.newsroom_config import load_newsroom_config, load_prompts
from aiportal.portal_config import load_portal_config
from aiportal.sentences import split
from aiportal.settings import load_settings
from aiportal.translations import (
    PORTRAIT_TITLE,
    TRANSLATED_LANGUAGES,
    Piece,
    Text,
    TranslationFailed,
    TranslationMade,
    TranslationUnreached,
    piece_of,
    public_translation,
    remake_translation,
    shown,
    texts_of,
    work_translations,
)

# The translators of the frozen settings: their ids, upstream ids and names.
ONE, TWO = "translator-one", "gemini-3.6-flash"
UP = {ONE: "Translator-One", TWO: "gemini-3.6-flash"}
FIRST, SECOND = "Translator One", "Gemini 3.6 Flash"
TEXT = "The sea is calm. It waits for me."
OTHER = "A lamp burns low. Nobody reads here."


class Killed(Exception):
    """The process dies in the middle of a call."""


@pytest.fixture
def waits():
    """The seconds of every pause the work has asked for."""
    return []


@pytest.fixture
def newsroom(client, roster, tmp_path, waits):
    settings = load_settings(FROZEN_ENV)
    portal = replace(load_portal_config(settings.portal_file, roster), translations_enabled=True)
    clock = Clock()

    def pause(seconds):
        waits.append(seconds)
        clock.now += timedelta(seconds=seconds)

    with closing(open_db(tmp_path / "data" / "aiportal.db")) as db:
        newsroom = Newsroom(
            db=db,
            client=client,
            roster=roster,
            prompts=load_prompts(settings.prompts_file),
            config=load_newsroom_config(settings.newsroom_file, roster),
            clock=clock,
            portal=portal,
            pause=pause,
        )
        yield newsroom
        check_invariants(db)
        # Of every firing and command: no translation call belongs to an edition or an interview,
        assert not db.execute(
            "SELECT 1 FROM attempt WHERE purpose = 'translation'"
            " AND coalesce(assignment_id, edition_id, interview_id) IS NOT NULL"
        ).fetchone()
        # and none that is finished lacks a part.
        assert not db.execute(
            "SELECT 1 FROM translation JOIN translation_part ON translation_id = translation.id"
            " WHERE state != 'making' GROUP BY translation.id, text_id HAVING count(*) != max(parts)"
        ).fetchone()


def settings(newsroom, **changes):
    object.__setattr__(newsroom, "portal", replace(newsroom.portal, **changes))
    return newsroom


def translates(g, *ids, line=greek):
    for id in ids or (ONE, TWO):
        g._behaviours[id] = translated(UP[id], line)


def add_duel(newsroom, *texts, hours=1, age=0, question="What is the sea?"):
    """A published duel whose voting ends `hours` from now (negative: it has ended), published `age` minutes ago."""
    now = newsroom.clock.now
    number = one(newsroom, "SELECT count(*) AS n FROM edition")["n"]
    published = to_db(now - timedelta(minutes=age))
    with transaction(newsroom.db):
        edition_id = newsroom.db.execute(
            "INSERT INTO edition (day, started_at, deadline_at, closed_at, planned_by) VALUES (?, ?, ?, ?, 'x')",
            (f"2025-01-{number + 1:02}", published, published, published),
        ).lastrowid
        matchup_id = newsroom.db.execute(
            "INSERT INTO matchup (edition_id, kind, prompt_id, prompt_text, instructions, state, published_at,"
            " voting_closes_at, range_salt, range_v4_bits) VALUES (?, 'prompt', 'p', ?, 'i', 'published', ?, ?,"
            " 's', 24)",
            (edition_id, question, published, to_db(now + timedelta(hours=hours))),
        ).lastrowid
        for slot, text in enumerate(texts or (TEXT, OTHER), 1):
            assignment_id = newsroom.db.execute(
                "INSERT INTO assignment (matchup_id, slot, editor_id, family, state)"
                " VALUES (?, ?, ?, ?, 'delivered')",
                (matchup_id, slot, WRITERS[slot - 1], WRITERS[slot - 1]),
            ).lastrowid
            newsroom.db.execute(
                "INSERT INTO entry (matchup_id, assignment_id, editor_id, family, text, routed_via, created_at)"
                " VALUES (?, ?, ?, ?, ?, 'host/up', ?)",
                (matchup_id, assignment_id, WRITERS[slot - 1], WRITERS[slot - 1], text, published),
            )
    return Piece("duel", matchup_id)


def add_interview(newsroom, *texts, age=0):
    number = one(newsroom, "SELECT count(*) AS n FROM interview")["n"]
    at = to_db(newsroom.clock.now - timedelta(minutes=age))
    interview_id = newsroom.db.execute(
        "INSERT INTO interview (week, group_id, group_title, group_title_el, editor_id, display_name, maker,"
        " family, state, started_at, deadline_at, published_at) VALUES (?, ?, 'G', 'Γ', 'e', 'E', 'M', 'F',"
        " 'published', ?, ?, ?)",
        (f"2026-11-{number + 1:02}", f"g{number}", at, at, at),
    ).lastrowid
    for position, text in enumerate(texts or (TEXT,), 1):
        newsroom.db.execute(
            "INSERT INTO interview_answer (interview_id, position, question_id, question, question_el,"
            " asks_for_questions, text, accepted_at) VALUES (?, ?, 'q', ?, 'Ε;', 0, ?, ?)",
            (interview_id, position, f"Question {position}?", text, text and at),
        )
    return Piece("interview", interview_id)


def add_portrait(newsroom, words=TEXT, state="public", editor="e", age=0):
    at = to_db(newsroom.clock.now - timedelta(minutes=age))
    painted = state != "words"
    return newsroom.db.execute(
        "INSERT INTO portrait (editor_id, display_name, maker, family, state, words, routed_via, words_at,"
        " painter, picture, small, painted_at, made_by, changed_at)"
        " VALUES (?, 'E', 'M', 'F', ?, ?, 'host/up', ?, ?, ?, ?, ?, 'timer', ?)",
        (editor, state, words, at, *(("p", b"x", b"x", at) if painted else (None,) * 4), at),
    ).lastrowid


def work(newsroom, quiet=False):
    return work_translations(newsroom, quiet=quiet)


def later(newsroom, **delta):
    newsroom.clock.now += timedelta(**delta)


def asked(g):
    return [json.loads(request.content)["model"] for request in completions(g)]


def translations(newsroom, piece):
    return [
        (row["translator"], row["state"])
        for row in rows(
            newsroom, "SELECT * FROM translation WHERE kind = ? AND piece_id = ? ORDER BY id", piece.kind, piece.id
        )
    ]


def failures(newsroom):
    return [
        (row["translator"], row["reason"], row["refusal"], row["made_by"])
        for row in rows(newsroom, "SELECT * FROM translation_failure ORDER BY id")
    ]


def translator_of(newsroom, piece):
    found = public_translation(newsroom.db, piece)
    return found and found.translator


def set_state(newsroom, piece, state):
    """The owner's withdrawal or restoring of a translation."""
    newsroom.db.execute(
        "UPDATE translation SET state = ?, changed_at = ? WHERE kind = ? AND piece_id = ? AND state IN"
        " ('public', 'withdrawn')",
        (state, to_db(newsroom.clock.now), piece.kind, piece.id),
    )


def withdraw_interview(newsroom, piece):
    newsroom.db.execute("UPDATE interview SET withdrawn_at = ? WHERE id = ?", (to_db(newsroom.clock.now), piece.id))


# Pieces, their texts and what is public.


def test_a_duel_and_an_interview_are_named_by_their_numbers(newsroom):
    duel, interview = add_duel(newsroom), add_interview(newsroom)
    assert piece_of(newsroom.db, "duel", duel.id) == duel
    assert piece_of(newsroom.db, "interview", interview.id) == interview


def test_a_portraits_number_becomes_the_first_painted_one_with_the_same_words(newsroom):
    first = add_portrait(newsroom, state="replaced")
    other = add_portrait(newsroom, "Other words.", state="replaced")
    again = add_portrait(newsroom)
    somebody = add_portrait(newsroom, editor="f")
    assert piece_of(newsroom.db, "portrait", again) == Piece("portrait", first)
    assert piece_of(newsroom.db, "portrait", other) == Piece("portrait", other)
    assert piece_of(newsroom.db, "portrait", somebody) == Piece("portrait", somebody)


def test_what_is_not_there_is_refused(newsroom):
    words = add_portrait(newsroom, state="words")
    open_duel = add_duel(newsroom)
    newsroom.db.execute("UPDATE matchup SET state = 'returned' WHERE id = ?", (open_duel.id,))
    for kind, number in (("duel", open_duel.id), ("duel", 99), ("interview", 99), ("portrait", words), ("song", 1)):
        with pytest.raises(ValueError):
            piece_of(newsroom.db, kind, number)


def test_texts_are_in_stored_order_and_an_answer_without_text_is_left_out(newsroom):
    duel = add_duel(newsroom, TEXT, OTHER)
    interview = add_interview(newsroom, TEXT, None, OTHER)
    portrait = piece_of(newsroom.db, "portrait", add_portrait(newsroom, OTHER))
    assert [(text.title, text.text) for text in texts_of(newsroom.db, duel)] == [
        ("What is the sea?", TEXT),
        ("What is the sea?", OTHER),
    ]
    assert [(text.title, text.text) for text in texts_of(newsroom.db, interview)] == [
        ("Question 1?", TEXT),
        ("Question 3?", OTHER),
    ]
    assert texts_of(newsroom.db, portrait) == [Text(portrait.id, PORTRAIT_TITLE, OTHER)]
    # No published interview keeps an empty answer: the shared invariants are checked after each test.
    newsroom.db.execute("DELETE FROM interview_answer WHERE text IS NULL")


def test_a_public_translation_holds_the_pairs_of_each_text(newsroom, g):
    duel = add_duel(newsroom, "The sea is calm.\n\nIt waits for me.", OTHER)
    translates(g)
    assert work(newsroom) == "made"
    found = public_translation(newsroom.db, duel)
    first, second = (text.id for text in texts_of(newsroom.db, duel))
    assert found.translator == FIRST
    assert found.lines[first] == (
        (0, "The sea is calm.", "λέξη λέξη λέξη λέξη"),
        (1, "It waits for me.", "λέξη λέξη λέξη λέξη"),
    )
    assert [line[1] for line in found.lines[second]] == ["A lamp burns low.", "Nobody reads here."]


def test_a_public_translation_that_lacks_a_part_is_none(newsroom, g):
    duel = add_duel(newsroom)
    translates(g)
    work(newsroom)
    newsroom.db.execute("DELETE FROM translation_part WHERE id = (SELECT max(id) FROM translation_part)")
    assert public_translation(newsroom.db, duel) is None
    newsroom.db.execute("DELETE FROM translation")


# Rule 1: open duels.


def test_open_duels_are_translated_newest_first_in_a_firing_that_is_not_quiet(newsroom, g):
    older = add_duel(newsroom, age=60, question="Old?")
    newer = add_duel(newsroom, question="New?")
    translates(g)
    assert work(newsroom, quiet=False) == "made"
    bodies = [json.loads(request.content)["messages"][0]["content"] for request in completions(g)]
    assert ["New?" in body for body in bodies] == [True, True, False, False]
    assert translator_of(newsroom, older) == translator_of(newsroom, newer) == FIRST


def test_a_failure_drops_the_unfinished_one_and_the_next_translator_starts_afresh_at_once(newsroom, g):
    duel = add_duel(newsroom)
    in_turn(g, ONE, translated(UP[ONE]), translated(UP[ONE], lambda line: line))
    translates(g, TWO)
    assert work(newsroom) == "made"
    assert asked(g) == [ONE, ONE, TWO, TWO]
    assert translations(newsroom, duel) == [(SECOND, "public")]
    assert failures(newsroom)[0][0] == FIRST and failures(newsroom)[0][2:] == (0, "timer")


def test_each_translator_is_tried_once_a_firing_until_its_tries_are_used_up(newsroom, g):
    duel = add_duel(newsroom)
    g.server_error(ONE)
    g.hang(TWO)
    for _ in range(3):
        assert work(newsroom) == "failed"
    assert asked(g) == [ONE, TWO] * 3
    assert [failure[1] for failure in failures(newsroom)[:2]] == ["error 500", "timeout"]
    assert work(newsroom) is None
    assert len(completions(g)) == 6
    assert translations(newsroom, duel) == []


def test_the_translator_of_the_unfinished_one_goes_on_with_it(newsroom, g):
    duel = add_duel(newsroom)
    # The first translator is resting: the second one starts, and is killed.
    newsroom.db.execute("INSERT INTO translator_rest VALUES (?, ?)", (FIRST, to_db(START + timedelta(minutes=5))))
    in_turn(g, TWO, translated(UP[TWO]), kill, translated(UP[TWO]))
    with pytest.raises(Killed):
        work(newsroom)
    close_interrupted(newsroom)
    later(newsroom, minutes=15)
    translates(g, ONE)
    assert work(newsroom) == "made"
    assert asked(g) == [TWO, TWO, TWO]
    assert translator_of(newsroom, duel) == SECOND


# Rule 2: refusals.


def test_a_refusal_is_noted_and_its_time_is_kept(newsroom, g, waits):
    add_duel(newsroom)
    g._behaviours[ONE] = refusing(newsroom.clock, 600)
    g._behaviours[TWO] = refusing(newsroom.clock, 700)
    assert work(newsroom) == "waiting"
    assert failures(newsroom) == [(FIRST, "refused", 1, "timer"), (SECOND, "refused", 1, "timer")]
    assert [tuple(row) for row in rows(newsroom, "SELECT * FROM translator_rest ORDER BY translator DESC")] == [
        (FIRST, to_db(START + timedelta(seconds=600))),
        (SECOND, to_db(START + timedelta(seconds=700))),
    ]
    assert waits == []


def test_a_short_wait_is_waited_out_for_an_open_duel(newsroom, g, waits):
    duel = add_duel(newsroom)
    in_turn(g, ONE, refusing(newsroom.clock, 180), translated(UP[ONE]))
    assert work(newsroom) == "made"
    assert waits == [180]
    assert asked(g) == [ONE, ONE, ONE]
    assert translator_of(newsroom, duel) == FIRST


def test_only_one_wait_in_a_firing(newsroom, g, waits):
    first, second = add_duel(newsroom), add_duel(newsroom, age=5)
    soon = refusing(newsroom.clock, 60)
    in_turn(g, ONE, soon, translated(UP[ONE]), translated(UP[ONE]), soon)
    translates(g, TWO)
    assert work(newsroom) == "made"
    assert waits == [60]
    assert asked(g) == [ONE] * 4 + [TWO] * 2
    assert (translator_of(newsroom, first), translator_of(newsroom, second)) == (FIRST, SECOND)


def test_a_longer_wait_passes_an_open_duel_to_the_next_translator(newsroom, g, waits):
    duel = add_duel(newsroom)
    g._behaviours[ONE] = refusing(newsroom.clock, 181)
    translates(g, TWO)
    assert work(newsroom) == "made"
    assert waits == []
    assert translator_of(newsroom, duel) == SECOND


def test_no_wait_where_the_call_after_it_would_not_fit(newsroom, g, waits):
    settings(newsroom, translation_minutes=5)
    add_duel(newsroom)
    g._behaviours[ONE] = refusing(newsroom.clock, 140)
    translates(g, TWO)
    assert work(newsroom) == "made"
    assert waits == []
    assert asked(g) == [ONE, TWO, TWO]


def test_a_refusal_is_no_failure(newsroom, g):
    settings(newsroom, translation_tries=1)
    duel = add_duel(newsroom)
    g._behaviours[ONE] = g._behaviours[TWO] = refusing(newsroom.clock)
    assert work(newsroom) == "waiting"
    translates(g)
    assert work(newsroom) == "made"
    assert translator_of(newsroom, duel) == FIRST


def test_a_refusal_without_a_time_leaves_no_rest(newsroom, g, waits):
    duel = add_duel(newsroom)
    g._behaviours[ONE] = refusing(newsroom.clock)
    translates(g, TWO)
    assert work(newsroom) == "made"
    assert rows(newsroom, "SELECT * FROM translator_rest") == []
    assert waits == []
    assert translator_of(newsroom, duel) == SECOND


def test_an_older_piece_asks_the_same_translator_at_the_next_firing(newsroom, g):
    interview = add_interview(newsroom)
    in_turn(g, ONE, refusing(newsroom.clock), translated(UP[ONE]))
    assert work(newsroom, quiet=True) == "waiting"
    assert asked(g) == [ONE]
    assert work(newsroom, quiet=True) == "made"
    assert asked(g) == [ONE, ONE]
    assert translator_of(newsroom, interview) == FIRST


def test_an_older_piece_is_never_waited_for(newsroom, g, waits):
    add_interview(newsroom)
    g._behaviours[ONE] = refusing(newsroom.clock, 1)
    assert work(newsroom, quiet=True) == "waiting"
    assert waits == []
    assert asked(g) == [ONE]


# Rule 3: older pieces.


def test_older_pieces_come_newest_first_only_when_quiet(newsroom, g):
    settings(newsroom, translation_older_calls=10)
    closed = add_duel(newsroom, hours=-1, age=30)
    interview = add_interview(newsroom, age=20)
    portrait = piece_of(newsroom.db, "portrait", add_portrait(newsroom, age=10))
    translates(g)
    assert work(newsroom, quiet=False) is None
    assert completions(g) == []
    assert work(newsroom, quiet=True) == "made"
    bodies = [json.loads(request.content)["messages"][0]["content"] for request in completions(g)]
    titles = [PORTRAIT_TITLE, "Question 1?", "What is the sea?", "What is the sea?"]
    assert [title in body for title, body in zip(titles, bodies, strict=True)] == [True] * 4
    assert all(translator_of(newsroom, piece) == FIRST for piece in (closed, interview, portrait))
    assert work(newsroom, quiet=True) is None


def test_no_older_piece_in_a_firing_that_translated_an_open_duel(newsroom, g):
    add_duel(newsroom)
    interview = add_interview(newsroom)
    translates(g)
    assert work(newsroom, quiet=True) == "made"
    assert len(completions(g)) == 2
    assert translator_of(newsroom, interview) is None


def test_hidden_pieces_are_not_translated(newsroom, g):
    withdraw_interview(newsroom, add_interview(newsroom))
    add_portrait(newsroom, state="replaced")
    add_portrait(newsroom, "Other words.", state="withdrawn", editor="f")
    add_portrait(newsroom, "Kept words.", state="words", editor="h")
    translates(g)
    assert work(newsroom, quiet=True) is None
    assert completions(g) == []


def test_older_pieces_have_at_most_their_calls_and_keep_their_finished_parts(newsroom, g):
    interview = add_interview(newsroom, TEXT, OTHER, TEXT)
    translates(g)
    assert work(newsroom, quiet=True) == "waiting"
    assert len(completions(g)) == 2
    assert translations(newsroom, interview) == [(FIRST, "making")]
    assert public_translation(newsroom.db, interview) is None
    assert work(newsroom, quiet=True) == "made"
    assert len(completions(g)) == 3
    assert translator_of(newsroom, interview) == FIRST


def test_a_long_text_goes_in_even_parts(newsroom, g):
    settings(newsroom, translation_sentences=2, translation_older_calls=1)
    interview = add_interview(newsroom, "One is here. Two is here. Three is here.")
    translates(g)
    assert work(newsroom, quiet=True) == "waiting"
    assert work(newsroom, quiet=True) == "made"
    assert [[number for number, _ in numbered_lines(request)] for request in completions(g)] == [[1, 2], [3]]
    (lines,) = public_translation(newsroom.db, interview).lines.values()
    assert [line[1] for line in lines] == ["One is here.", "Two is here.", "Three is here."]


def test_parts_of_another_size_are_made_again(newsroom, g):
    settings(newsroom, translation_sentences=1, translation_older_calls=1)
    interview = add_interview(newsroom)
    translates(g)
    work(newsroom, quiet=True)
    settings(newsroom, translation_sentences=20)
    assert work(newsroom, quiet=True) == "made"
    (lines,) = public_translation(newsroom.db, interview).lines.values()
    assert len(lines) == 2


def test_a_refusal_ends_the_firings_work_with_that_translator(newsroom, g):
    add_interview(newsroom)
    add_interview(newsroom, age=10)
    g._behaviours[ONE] = refusing(newsroom.clock)
    assert work(newsroom, quiet=True) == "waiting"
    assert asked(g) == [ONE]


def test_a_translator_that_refused_a_day_ago_and_again_gives_way(newsroom, g):
    interview = add_interview(newsroom)
    g._behaviours[ONE] = refusing(newsroom.clock)
    translates(g, TWO)
    work(newsroom, quiet=True)
    later(newsroom, hours=23, minutes=59)
    work(newsroom, quiet=True)
    assert translations(newsroom, interview) == []
    later(newsroom, minutes=1)
    assert work(newsroom, quiet=True) == "waiting"
    assert translations(newsroom, interview) == [(SECOND, "making")]
    assert work(newsroom, quiet=True) == "made"
    assert asked(g) == [ONE, ONE, ONE, TWO]
    assert translator_of(newsroom, interview) == SECOND


def test_a_failed_call_after_a_give_way_keeps_the_piece_with_the_next_translator(newsroom, g):
    interview = add_interview(newsroom)
    g._behaviours[ONE] = refusing(newsroom.clock)
    in_turn(g, TWO, lambda request: httpx.Response(500, text="internal error"), translated(UP[TWO]))
    work(newsroom, quiet=True)
    later(newsroom, hours=24)
    work(newsroom, quiet=True)
    assert work(newsroom, quiet=True) == "failed"
    assert translations(newsroom, interview) == [(SECOND, "making")]
    assert [row["reason"] for row in rows(newsroom, "SELECT reason FROM translation_failure WHERE refusal = 0")] == [
        "error 500"
    ]
    assert work(newsroom, quiet=True) == "made"
    assert asked(g) == [ONE, ONE, TWO, TWO]
    assert translator_of(newsroom, interview) == SECOND


def too_long(line):
    return greek(" ".join([line] * 4))


def handed_on(newsroom, g, *heirs):
    """A day of refusals of the first translator, and the piece is the second's, which answers as `heirs`."""
    interview = add_interview(newsroom, "One is here. Two is here.")
    g._behaviours[ONE] = refusing(newsroom.clock)
    in_turn(g, TWO, *heirs)
    work(newsroom, quiet=True)
    later(newsroom, hours=24)
    work(newsroom, quiet=True)
    assert translations(newsroom, interview) == [(SECOND, "making")]
    return interview


def test_a_whole_text_failure_leaves_the_piece_with_the_translator_it_was_handed_to(newsroom, g):
    settings(newsroom, translation_sentences=1, translation_older_calls=10)
    good = translated(UP[TWO])
    interview = handed_on(newsroom, g, good, translated(UP[TWO], too_long), good)
    given = one(newsroom, "SELECT id, started_at FROM translation")
    assert work(newsroom, quiet=True) == "failed"
    assert translations(newsroom, interview) == [(SECOND, "making")]
    assert tuple(one(newsroom, "SELECT id, started_at FROM translation")) == tuple(given)
    assert rows(newsroom, "SELECT * FROM translation_part") == []
    assert work(newsroom, quiet=True) == "made"
    assert asked(g) == [ONE, ONE, TWO, TWO, TWO, TWO]
    assert translator_of(newsroom, interview) == SECOND
    stored = public_translation(newsroom.db, interview)
    assert stored.id == given["id"]
    [lines] = stored.lines.values()
    assert [line[2] for line in lines] == [greek("One is here."), greek("Two is here.")]
    assert len(rows(newsroom, "SELECT * FROM translation_part")) == 2


def test_after_the_heirs_last_try_its_row_goes_and_the_first_is_asked_again(newsroom, g):
    settings(newsroom, translation_sentences=1, translation_older_calls=10, translation_tries=2)
    good, bad = translated(UP[TWO]), translated(UP[TWO], too_long)
    interview = handed_on(newsroom, g, good, bad, good, bad)
    assert work(newsroom, quiet=True) == "failed"
    assert translations(newsroom, interview) == [(SECOND, "making")]
    assert work(newsroom, quiet=True) == "failed"
    assert translations(newsroom, interview) == []
    # The first with a try left: the first translator, whose refusals are no failures. No heir is left for it.
    assert work(newsroom, quiet=True) == "waiting"
    assert asked(g) == [ONE, ONE, TWO, TWO, TWO, TWO, ONE]
    assert translations(newsroom, interview) == []


def test_a_part_finished_in_between_starts_the_day_again(newsroom, g):
    settings(newsroom, translation_older_calls=1)
    interview = add_interview(newsroom, TEXT, OTHER, TEXT)
    in_turn(g, ONE, refusing(newsroom.clock), translated(UP[ONE]), refusing(newsroom.clock))
    work(newsroom, quiet=True)
    later(newsroom, hours=1)
    work(newsroom, quiet=True)
    later(newsroom, hours=23)
    work(newsroom, quiet=True)
    assert translations(newsroom, interview) == [(FIRST, "making")]
    later(newsroom, hours=24)
    work(newsroom, quiet=True)
    assert translations(newsroom, interview) == [(SECOND, "making")]


def test_the_last_translator_does_not_give_way(newsroom, g):
    settings(newsroom, translators=newsroom.portal.translators[:1])
    interview = add_interview(newsroom)
    g._behaviours[ONE] = refusing(newsroom.clock)
    work(newsroom, quiet=True)
    later(newsroom, hours=25)
    assert work(newsroom, quiet=True) == "waiting"
    assert translations(newsroom, interview) == []


def test_after_the_tries_the_next_translator_and_after_the_lasts_the_piece_is_left(newsroom, g):
    settings(newsroom, translation_tries=2)
    add_interview(newsroom)
    g.server_error(ONE)
    g.server_error(TWO)
    for _ in range(4):
        assert work(newsroom, quiet=True) == "failed"
    assert asked(g) == [ONE, ONE, TWO, TWO]
    assert work(newsroom, quiet=True) is None
    assert len(completions(g)) == 4


def cut_short(upstream_id):
    return translated(upstream_id, finish_reason="length")


def numbers_asked(g):
    return [[number for number, _ in numbered_lines(request)] for request in completions(g)]


THREE = "One is here. Two is here. Three is here."


@pytest.mark.parametrize("how, reason", [("error", "error 500"), ("code of read", "not_finished")])
def test_an_older_piece_keeps_its_finished_parts_through_a_failed_call(newsroom, g, how, reason):
    settings(newsroom, translation_sentences=1, translation_older_calls=10)
    interview = add_interview(newsroom, THREE)
    failing = cut_short(UP[ONE]) if how == "code of read" else lambda request: httpx.Response(500)
    in_turn(g, ONE, translated(UP[ONE]), failing, translated(UP[ONE]))
    assert work(newsroom, quiet=True) == "failed"
    assert failures(newsroom) == [(FIRST, reason, 0, "timer")]
    assert translations(newsroom, interview) == [(FIRST, "making")]
    assert work(newsroom, quiet=True) == "made"
    assert numbers_asked(g) == [[1], [2], [2], [3]]
    assert translator_of(newsroom, interview) == FIRST


def test_a_whole_text_that_fails_its_check_drops_the_older_pieces_parts(newsroom, g):
    settings(newsroom, translation_sentences=1, translation_older_calls=10)
    interview = add_interview(newsroom, "One is here. Two is here.")
    in_turn(g, ONE, translated(UP[ONE]), translated(UP[ONE], lambda line: greek(" ".join([line] * 4))))
    assert work(newsroom, quiet=True) == "failed"
    assert failures(newsroom) == [(FIRST, "too_long", 0, "timer")]
    # The row stays for the same translator's next try, with no part of the failed text.
    assert translations(newsroom, interview) == [(FIRST, "making")]
    assert rows(newsroom, "SELECT * FROM translation_part") == []


@pytest.mark.parametrize("translators", [1, 2])
def test_used_up_tries_drop_the_older_pieces_parts(newsroom, g, translators):
    settings(
        newsroom,
        translation_sentences=1,
        translation_older_calls=10,
        translation_tries=2,
        translators=newsroom.portal.translators[:translators],
    )
    interview = add_interview(newsroom, THREE)
    in_turn(g, ONE, translated(UP[ONE]), lambda request: httpx.Response(500))
    translates(g, TWO)
    assert work(newsroom, quiet=True) == "failed"
    assert translations(newsroom, interview) == [(FIRST, "making")]
    assert work(newsroom, quiet=True) == "failed"
    assert translations(newsroom, interview) == []
    assert rows(newsroom, "SELECT * FROM translation_part") == []
    if translators == 1:
        assert work(newsroom, quiet=True) is None
        assert numbers_asked(g) == [[1], [2], [2]]
    else:
        assert work(newsroom, quiet=True) == "made"
        assert numbers_asked(g)[3:] == [[1], [2], [3]]
        assert translator_of(newsroom, interview) == SECOND


# Rule 4: calls that are not begun.


def test_no_call_that_could_end_after_the_minutes(newsroom, g):
    # 170 seconds a call: in 4 minutes a second one fits only if the first took at most 70.
    settings(newsroom, translation_minutes=4)
    duel = add_duel(newsroom)
    translates(g)
    g.on_request(ONE, lambda request: later(newsroom, seconds=71))
    assert work(newsroom) == "waiting"
    assert len(completions(g)) == 1
    assert translations(newsroom, duel) == [(FIRST, "making")]
    g.on_request(ONE, lambda request: None)
    assert work(newsroom) == "made"
    assert len(completions(g)) == 2


def test_no_call_for_a_translator_before_its_time(newsroom, g):
    add_interview(newsroom)
    newsroom.db.execute("INSERT INTO translator_rest VALUES (?, ?)", (FIRST, to_db(START + timedelta(seconds=1))))
    translates(g)
    assert work(newsroom, quiet=True) == "waiting"
    assert completions(g) == []
    later(newsroom, seconds=1)
    assert work(newsroom, quiet=True) == "made"


def test_no_call_for_a_piece_with_a_withdrawn_translation_and_no_public_one(newsroom, g):
    duel = add_duel(newsroom)
    translates(g)
    work(newsroom)
    set_state(newsroom, duel, "withdrawn")
    later(newsroom, minutes=15)
    assert work(newsroom) is None
    assert len(completions(g)) == 2


@pytest.mark.parametrize("off", ["switch", "settings"])
def test_no_call_with_translations_off(newsroom, g, off):
    add_duel(newsroom)
    if off == "switch":
        settings(newsroom, translations_enabled=False)
    else:
        object.__setattr__(newsroom, "portal", None)
    assert work(newsroom, quiet=True) is None
    assert completions(g) == []


# Rule 5: who answers.


@pytest.mark.parametrize("upstream", ["host/somebody-else", None])
def test_an_answer_of_another_model_is_a_failure(newsroom, g, upstream):
    duel = add_duel(newsroom)

    def other(request):
        response = translated("x")(request)
        del response.headers["X-Routed-Via"]
        if upstream:
            response.headers["X-Routed-Via"] = upstream
        return response

    g._behaviours[ONE] = other
    translates(g, TWO)
    assert work(newsroom) == "made"
    assert failures(newsroom) == [(FIRST, "wrong_translator", 0, "timer")]
    assert translator_of(newsroom, duel) == SECOND


def test_an_unreachable_gateway_stops_the_work_and_notes_nothing(newsroom, g):
    add_duel(newsroom)
    add_duel(newsroom, age=5)
    g.disconnect(ONE)
    assert work(newsroom) == "unreached"
    assert len(completions(g)) == 1
    assert failures(newsroom) == []
    assert rows(newsroom, "SELECT * FROM translation") == []


# Rule 6: finishing.


def test_a_part_with_wrong_lines_is_a_failure(newsroom, g):
    add_duel(newsroom)
    g._behaviours[ONE] = translated(UP[ONE], finish_reason="length")
    translates(g, TWO)
    work(newsroom)
    assert failures(newsroom) == [(FIRST, "not_finished", 0, "timer")]


def test_the_whole_text_is_checked_when_its_last_part_is_in(newsroom, g):
    settings(newsroom, translation_sentences=1, translation_tries=1)
    interview = add_interview(newsroom)
    # Each line is Greek, the whole text far too long.
    g._behaviours[ONE] = translated(UP[ONE], lambda line: greek(line + " " + line))
    assert work(newsroom, quiet=True) == "failed"
    assert failures(newsroom) == [(FIRST, "too_long", 0, "timer")]
    assert translations(newsroom, interview) == []
    assert rows(newsroom, "SELECT * FROM translation_part") == []
    codes = [row["check_codes"] for row in rows(newsroom, "SELECT check_codes FROM attempt ORDER BY id")]
    assert codes == ["[]", '["too_long"]']


@pytest.mark.parametrize("name", ["GLM-5.3", "Κλοντ"])
def test_a_duel_names_no_model_and_an_interview_may(newsroom, g, name):
    duel = add_duel(newsroom)
    add_interview(newsroom)
    translates(g, ONE, TWO, line=lambda line: f"{greek(line)} {name}")
    assert work(newsroom) == "failed"
    assert [failure[1] for failure in failures(newsroom)] == ["names_a_model"] * 2
    newsroom.db.execute("UPDATE matchup SET state = 'returned' WHERE id = ?", (duel.id,))
    assert work(newsroom, quiet=True) == "made"


def test_a_piece_hidden_while_translated_gets_no_public_translation(newsroom, g):
    interview = add_interview(newsroom)
    translates(g)
    g.on_request(ONE, lambda request: withdraw_interview(newsroom, interview))
    assert work(newsroom, quiet=True) != "made"
    assert translations(newsroom, interview) == [(FIRST, "replaced")]


def test_a_withdrawal_while_the_timer_translates_wins(newsroom, g):
    interview = add_interview(newsroom)
    translates(g)
    at = to_db(newsroom.clock.now)
    g.on_request(
        ONE,
        lambda request: newsroom.db.execute(
            "INSERT INTO translation (kind, piece_id, language, translator, state, made_by, started_at,"
            " finished_at, changed_at) VALUES ('interview', ?, 'el', 'By hand', 'withdrawn', 'command', ?, ?, ?)",
            (interview.id, at, at, at),
        ),
    )
    work(newsroom, quiet=True)
    assert translations(newsroom, interview) == [("By hand", "withdrawn"), (FIRST, "replaced")]


# Rule 7: every call.


def test_every_call_is_streamed_and_has_its_attempt(newsroom, g):
    add_duel(newsroom)
    translates(g)
    work(newsroom)
    request, _ = completions(g)
    body = json.loads(request.content)
    assert (body["stream"], body["temperature"], body["max_tokens"]) == (True, 0.3, 20000)
    attempt = one(newsroom, "SELECT * FROM attempt WHERE id = 1")
    assert (attempt["purpose"], attempt["editor_id"], attempt["edition_id"]) == ("translation", ONE, None)
    assert (attempt["outcome"], attempt["accepted"], attempt["check_codes"]) == ("answered", 1, "[]")


# Rule 8: the command's remake.


def remade(newsroom, piece, translator=None):
    return remake_translation(newsroom, piece, translator and newsroom.portal.translator(translator))


def test_a_remake_does_all_its_calls_and_replaces_the_public_one(newsroom, g):
    interview = add_interview(newsroom, TEXT, OTHER, TEXT)
    translates(g)
    assert remade(newsroom, interview) == TranslationMade(1, True)
    assert remade(newsroom, interview, SECOND) == TranslationMade(2, True)
    assert asked(g) == [ONE] * 3 + [TWO] * 3
    assert translations(newsroom, interview) == [(FIRST, "replaced"), (SECOND, "public")]
    assert translator_of(newsroom, interview) == SECOND
    assert {row["made_by"] for row in rows(newsroom, "SELECT made_by FROM translation")} == {"command"}


def test_a_remake_keeps_its_parts_in_memory_until_the_end(newsroom, g):
    interview = add_interview(newsroom, TEXT, OTHER)
    translates(g)
    remade(newsroom, interview)
    seen = []

    def look(request):
        seen.append((translator_of(newsroom, interview), len(rows(newsroom, "SELECT * FROM translation"))))

    g.on_request(TWO, look)
    remade(newsroom, interview, SECOND)
    assert seen == [(FIRST, 1), (FIRST, 1)]


def test_a_remake_waits_out_a_short_refusal(newsroom, g, waits):
    interview = add_interview(newsroom, TEXT, OTHER)
    in_turn(
        g,
        ONE,
        refusing(newsroom.clock, 100),
        translated(UP[ONE]),
        refusing(newsroom.clock, 100),
        translated(UP[ONE]),
    )
    assert isinstance(remade(newsroom, interview), TranslationMade)
    assert waits == [100, 100]


def test_a_remake_waits_for_a_resting_translator(newsroom, g, waits):
    interview = add_interview(newsroom)
    newsroom.db.execute("INSERT INTO translator_rest VALUES (?, ?)", (FIRST, to_db(START + timedelta(seconds=30))))
    translates(g)
    assert isinstance(remade(newsroom, interview), TranslationMade)
    assert waits == [30]


@pytest.mark.parametrize("seconds", [181, None])
def test_a_remake_gives_up_at_a_longer_refusal(newsroom, g, waits, seconds):
    interview = add_interview(newsroom)
    g._behaviours[ONE] = refusing(newsroom.clock, seconds)
    assert remade(newsroom, interview) == TranslationFailed("refused")
    assert failures(newsroom) == [(FIRST, "refused", 1, "command")]
    assert waits == []
    if seconds:
        assert remade(newsroom, interview).reason.startswith("resting until ")
        assert len(completions(g)) == 1


def test_a_remake_that_is_refused_again_after_its_wait_gives_up(newsroom, g, waits):
    interview = add_interview(newsroom)
    g._behaviours[ONE] = refusing(newsroom.clock, 10)
    assert remade(newsroom, interview) == TranslationFailed("refused")
    assert waits == [10]


def timers_part(newsroom, g):
    """An interview of two answers of which the timer has one, and a public translation of another."""
    settings(newsroom, translation_older_calls=1)
    interview = add_interview(newsroom, TEXT, OTHER)
    translates(g)
    work(newsroom, quiet=True)
    return interview


@pytest.mark.parametrize("how", ["fails", "killed", "unreached"])
def test_a_remake_that_does_not_succeed_costs_the_timer_nothing(newsroom, g, how):
    settings(newsroom, translation_tries=1)
    interview = timers_part(newsroom, g)
    if how == "fails":
        g.server_error(ONE)
        assert remade(newsroom, interview) == TranslationFailed("error 500")
    elif how == "unreached":
        g.disconnect(ONE)
        assert remade(newsroom, interview) == TranslationUnreached()
    else:
        g._behaviours[ONE] = kill
        with pytest.raises(Killed):
            remade(newsroom, interview)
        close_interrupted(newsroom)
    assert translations(newsroom, interview) == [(FIRST, "making")]
    assert len(rows(newsroom, "SELECT * FROM translation_part")) == 1
    translates(g)
    before = len(completions(g))
    assert work(newsroom, quiet=True) == "made"
    assert len(completions(g)) == before + 1


def test_a_remake_that_succeeds_takes_the_timers_unfinished_one(newsroom, g):
    interview = timers_part(newsroom, g)
    assert isinstance(remade(newsroom, interview, SECOND), TranslationMade)
    assert translations(newsroom, interview) == [(SECOND, "public")]
    assert len(rows(newsroom, "SELECT * FROM translation_part")) == 2


def test_a_remake_that_fails_leaves_the_public_one(newsroom, g):
    duel = add_duel(newsroom)
    translates(g)
    work(newsroom)
    g._behaviours[TWO] = translated(UP[TWO], lambda line: line)
    assert "english_line" in remade(newsroom, duel, SECOND).reason
    assert translator_of(newsroom, duel) == FIRST
    assert failures(newsroom)[-1][0::3] == (SECOND, "command")


def test_a_translation_withdrawn_during_a_remake_stays_withdrawn(newsroom, g):
    duel = add_duel(newsroom)
    translates(g)
    work(newsroom)
    g.on_request(TWO, lambda request: set_state(newsroom, duel, "withdrawn"))
    assert remade(newsroom, duel, SECOND) == TranslationMade(2, False)
    assert translations(newsroom, duel) == [(FIRST, "withdrawn"), (SECOND, "replaced")]
    assert public_translation(newsroom.db, duel) is None


def test_a_remake_by_hand_may_follow_a_withdrawal(newsroom, g):
    duel = add_duel(newsroom)
    translates(g)
    work(newsroom)
    set_state(newsroom, duel, "withdrawn")
    later(newsroom, minutes=1)
    assert remade(newsroom, duel).public
    assert translator_of(newsroom, duel) == FIRST


def test_a_remake_of_a_hidden_piece_is_not_public(newsroom, g):
    interview = add_interview(newsroom)
    translates(g)
    g.on_request(ONE, lambda request: withdraw_interview(newsroom, interview))
    assert remade(newsroom, interview).public is False
    assert public_translation(newsroom.db, interview) is None


# The named tests.


def kill(request):
    raise Killed


def test_a_killed_firing_goes_on_where_it_stopped(newsroom, g):
    duel = add_duel(newsroom, TEXT, OTHER, TEXT)
    in_turn(g, ONE, translated(UP[ONE]), translated(UP[ONE]), kill, translated(UP[ONE]))
    with pytest.raises(Killed):
        work(newsroom)
    assert public_translation(newsroom.db, duel) is None
    close_interrupted(newsroom)
    later(newsroom, minutes=15)
    assert work(newsroom) == "made"
    assert len(completions(g)) == 4
    assert translator_of(newsroom, duel) == FIRST


def test_a_kill_after_the_last_part_is_mended_without_a_call(newsroom, g, monkeypatch):
    duel = add_duel(newsroom)
    translates(g)

    def die(*arguments):
        raise Killed

    with monkeypatch.context() as patched:
        patched.setattr("aiportal.translations._Firing._finish", die)
        with pytest.raises(Killed):
            work(newsroom)
    assert translations(newsroom, duel) == [(FIRST, "making")]
    assert work(newsroom) == "made"
    assert len(completions(g)) == 2
    assert translator_of(newsroom, duel) == FIRST


def test_a_repainted_portrait_keeps_its_greek_without_a_call(newsroom, g):
    first = add_portrait(newsroom)
    translates(g)
    assert work(newsroom, quiet=True) == "made"
    newsroom.db.execute("UPDATE portrait SET state = 'replaced' WHERE id = ?", (first,))
    again = add_portrait(newsroom)
    assert work(newsroom, quiet=True) is None
    assert len(completions(g)) == 1
    assert translator_of(newsroom, piece_of(newsroom.db, "portrait", again)) == FIRST


def test_no_duel_is_ever_half_greek_or_of_two_translators(newsroom, g):
    settings(newsroom, translation_sentences=1)
    duel = add_duel(newsroom, TEXT, OTHER)
    seen = []

    def look(request=None):
        found = public_translation(newsroom.db, duel)
        if found is not None:
            assert sorted(len(lines) for lines in found.lines.values()) == [2, 2]
        parts = rows(
            newsroom,
            "SELECT DISTINCT translator, part.routed_via FROM translation JOIN translation_part AS part"
            " ON translation_id = translation.id WHERE translation.state != 'replaced'",
        )
        assert len(parts) <= 1
        seen.append(found and found.translator)

    good, bad = translated(UP[ONE]), translated(UP[ONE], lambda line: line)
    in_turn(g, ONE, good, good, bad)
    in_turn(g, TWO, translated(UP[TWO]), refusing(newsroom.clock), translated(UP[TWO]))
    g.on_request(ONE, look)
    g.on_request(TWO, look)
    for _ in range(4):
        work(newsroom)
        look()
    remade(newsroom, duel, SECOND)
    look()
    assert seen[0] is None and seen[-1] == SECOND


def test_the_editions_calls_and_the_writers_turns_do_not_count_a_translation(newsroom, g):
    started(newsroom, g)
    writers = list(newsroom.roster.editors)
    before = (calls_used(newsroom), _last_turns(newsroom), pick_writers(newsroom, writers, 3))
    add_interview(newsroom)
    translates(g)
    assert work(newsroom, quiet=True) == "made"
    assert (calls_used(newsroom), _last_turns(newsroom), pick_writers(newsroom, writers, 3)) == before


def test_nothing_of_a_reply_is_kept_with_a_failure(newsroom, g):
    add_duel(newsroom)
    translates(g, line=lambda line: "secret words of the model")
    work(newsroom)
    for table in ("translation_failure", "attempt", "note"):
        assert "secret" not in str([tuple(row) for row in rows(newsroom, f"SELECT * FROM {table}")])


# Other languages have their own rows. Greek alone is made.


def add_french(newsroom, piece):
    """A French translation by hand in each state, French failures up to the tries and an old French refusal."""
    now = newsroom.clock.now
    at, long_ago = to_db(now), to_db(now - timedelta(days=2))
    ids = {}
    for state, translator in (("public", "Public"), ("withdrawn", "Withdrawn"), ("making", SECOND)):
        ids[state] = newsroom.db.execute(
            "INSERT INTO translation (kind, piece_id, language, translator, state, made_by, started_at,"
            " finished_at, changed_at) VALUES (?, ?, 'fr', ?, ?, 'timer', ?, ?, ?)",
            (piece.kind, piece.id, translator, state, at, None if state == "making" else at, at),
        ).lastrowid
    for text in texts_of(newsroom.db, piece):
        lines = [[0, sentence.text, "Une ligne."] for sentence in split(text.text)]
        newsroom.db.execute(
            "INSERT INTO translation_part (translation_id, text_id, part, parts, pairs, routed_via, created_at)"
            " VALUES (?, ?, 1, 1, ?, 'host/up', ?)",
            (ids["public"], text.id, json.dumps(lines), at),
        )
    for translator in (FIRST, SECOND):
        for refusal, when in [(0, at)] * newsroom.portal.translation_tries + [(1, long_ago)]:
            newsroom.db.execute(
                "INSERT INTO translation_failure (kind, piece_id, language, translator, at, reason, refusal,"
                " made_by) VALUES (?, ?, 'fr', ?, ?, 'x', ?, 'timer')",
                (piece.kind, piece.id, translator, when, refusal),
            )


def french(newsroom):
    return [
        [tuple(row) for row in rows(newsroom, sql)]
        for sql in (
            "SELECT * FROM translation WHERE language = 'fr' ORDER BY id",
            "SELECT * FROM translation_failure WHERE language = 'fr' ORDER BY id",
            (
                "SELECT part.* FROM translation_part AS part JOIN translation ON translation.id = translation_id"
                " WHERE language = 'fr' ORDER BY part.id"
            ),
        )
    ]


def touch_french(newsroom):
    """The owner's word on a French translation, later than any Greek one was begun."""
    newsroom.db.execute(
        "UPDATE translation SET changed_at = ? WHERE language = 'fr' AND state = 'withdrawn'",
        (to_db(newsroom.clock.now + timedelta(seconds=1)),),
    )


@pytest.mark.parametrize("kind", ["open duel", "older piece"])
def test_french_rows_change_nothing_for_the_timers_greek(newsroom, g, kind):
    piece = add_duel(newsroom) if kind == "open duel" else add_interview(newsroom)
    add_french(newsroom, piece)
    before = french(newsroom)
    assert public_translation(newsroom.db, piece) is None
    translates(g)
    assert work(newsroom, quiet=True) == "made"
    assert asked(g) == [ONE] * len(texts_of(newsroom.db, piece))
    assert translator_of(newsroom, piece) == FIRST
    assert french(newsroom) == before


def test_french_refusals_and_failures_do_not_make_a_translator_give_way(newsroom, g):
    interview = add_interview(newsroom)
    add_french(newsroom, interview)
    before = french(newsroom)
    g._behaviours[ONE] = refusing(newsroom.clock)
    assert work(newsroom, quiet=True) == "waiting"
    assert [row[0] for row in rows(newsroom, "SELECT id FROM translation WHERE language = 'el'")] == []
    assert french(newsroom) == before


def test_a_failed_greek_call_leaves_the_french_unfinished_one(newsroom, g):
    duel = add_duel(newsroom)
    add_french(newsroom, duel)
    before = french(newsroom)
    g.server_error(ONE)
    g.server_error(TWO)
    assert work(newsroom) == "failed"
    assert asked(g) == [ONE, TWO]
    assert french(newsroom)[::2] == before[::2]
    assert french(newsroom)[1] == before[1]


def test_the_owners_word_on_french_does_not_stop_the_greek(newsroom, g):
    interview = add_interview(newsroom)
    add_french(newsroom, interview)
    translates(g)
    g.on_request(ONE, lambda request: touch_french(newsroom))
    assert work(newsroom, quiet=True) == "made"
    assert translator_of(newsroom, interview) == FIRST


def test_a_greek_remake_leaves_the_french_rows(newsroom, g):
    duel = add_duel(newsroom)
    add_french(newsroom, duel)
    translates(g)
    before = french(newsroom)
    assert remade(newsroom, duel).public
    g.on_request(TWO, lambda request: touch_french(newsroom))
    assert remade(newsroom, duel, SECOND).public
    assert translator_of(newsroom, duel) == SECOND
    after = french(newsroom)
    assert after[1:] == before[1:]
    assert [row for row in after[0] if row[5] != "withdrawn"] == [row for row in before[0] if row[5] != "withdrawn"]


def test_a_translation_is_read_in_the_language_asked_for(newsroom):
    duel = add_duel(newsroom)
    add_french(newsroom, duel)
    found = public_translation(newsroom.db, duel, "fr")
    assert found.translator == "Public"
    assert {line[2] for lines in found.lines.values() for line in lines} == {"Une ligne."}
    assert public_translation(newsroom.db, duel) is None


@pytest.mark.parametrize("language", ["fr", "en", "EL"])
def test_a_remake_in_another_language_is_refused_before_any_call(newsroom, g, language):
    assert TRANSLATED_LANGUAGES == ("el",)
    duel = add_duel(newsroom)
    translates(g)
    with pytest.raises(ValueError, match="Greek"):
        remake_translation(newsroom, duel, None, language)
    assert completions(g) == []


@pytest.mark.parametrize("kind", ["duel", "interview", "portrait"])
def test_a_number_too_large_for_sqlite_is_unknown(newsroom, kind):
    for number in (2**63, 2**70, -(2**70)):
        with pytest.raises(ValueError, match=f"there is no .* {number}"):
            piece_of(newsroom.db, kind, number)


# A write that breaks off, and a text that has changed.


def break_off(newsroom, when):
    newsroom.db.execute(f"CREATE TEMP TRIGGER broken {when} BEGIN SELECT RAISE(ABORT, 'broken'); END")


def outcomes(newsroom):
    return [row["outcome"] for row in rows(newsroom, "SELECT outcome FROM attempt ORDER BY id")]


def test_a_remake_that_breaks_off_while_storing_leaves_the_public_one(newsroom, g):
    duel = add_duel(newsroom, TEXT, OTHER)
    translates(g)
    work(newsroom)
    before = public_translation(newsroom.db, duel)
    # The first new part is stored, the second is not.
    break_off(newsroom, "BEFORE INSERT ON translation_part WHEN (SELECT count(*) FROM translation_part) = 3")
    with pytest.raises(sqlite3.IntegrityError, match="broken"):
        remade(newsroom, duel, SECOND)
    assert translations(newsroom, duel) == [(FIRST, "public")]
    assert public_translation(newsroom.db, duel) == before


def test_a_part_that_breaks_off_leaves_no_empty_translation_and_an_open_call(newsroom, g):
    duel = add_duel(newsroom)
    translates(g)
    break_off(newsroom, "BEFORE INSERT ON translation_part")
    with pytest.raises(sqlite3.IntegrityError, match="broken"):
        work(newsroom)
    assert translations(newsroom, duel) == []
    assert outcomes(newsroom) == [None]


@pytest.mark.parametrize("table", ["translation_failure", "translator_rest"])
def test_a_refusal_is_noted_whole_or_not_at_all(newsroom, g, table):
    add_duel(newsroom)
    g._behaviours[ONE] = refusing(newsroom.clock, 3600)
    break_off(newsroom, f"BEFORE INSERT ON {table}")
    with pytest.raises(sqlite3.IntegrityError, match="broken"):
        work(newsroom)
    assert failures(newsroom) == [] and outcomes(newsroom) == [None]


def test_a_commands_failed_call_is_noted_whole_or_not_at_all(newsroom, g):
    duel = add_duel(newsroom)
    g.server_error(ONE)
    break_off(newsroom, "BEFORE INSERT ON translation_failure")
    with pytest.raises(sqlite3.IntegrityError, match="broken"):
        remade(newsroom, duel)
    assert outcomes(newsroom) == [None]


def refused_for_a_day(newsroom, g):
    """An interview of which the first translator has one part, and has refused the other for a day."""
    interview = timers_part(newsroom, g)
    g._behaviours[ONE] = refusing(newsroom.clock)
    work(newsroom, quiet=True)
    later(newsroom, hours=25)
    return interview


def test_a_give_way_that_breaks_off_leaves_the_unfinished_one(newsroom, g):
    interview = refused_for_a_day(newsroom, g)
    break_off(newsroom, "BEFORE INSERT ON translation")
    with pytest.raises(sqlite3.IntegrityError, match="broken"):
        work(newsroom, quiet=True)
    assert translations(newsroom, interview) == [(FIRST, "making")]
    assert len(rows(newsroom, "SELECT * FROM translation_part")) == 1


@pytest.mark.parametrize("change", ["refusal = 0", "made_by = 'command'"])
def test_only_the_timers_own_refusals_of_a_day_give_way(newsroom, g, change):
    interview = refused_for_a_day(newsroom, g)
    newsroom.db.execute(f"UPDATE translation_failure SET {change}")
    work(newsroom, quiet=True)
    assert translations(newsroom, interview) == [(FIRST, "making")]


@pytest.mark.parametrize("remakes", [False, True], ids=["timer", "command"])
def test_whether_the_piece_is_shown_is_asked_where_the_translation_becomes_public(
    newsroom, g, monkeypatch, remakes
):
    """No withdrawal can come between the question and the change."""
    duel = add_duel(newsroom)
    translates(g)
    inside = []

    def look(db, piece):
        inside.append(db.in_transaction)
        return shown(db, piece)

    monkeypatch.setattr(module, "shown", look)
    assert remade(newsroom, duel).public if remakes else work(newsroom) == "made"
    assert inside == [True]


@pytest.mark.parametrize("remakes", [False, True], ids=["timer", "command"])
@pytest.mark.parametrize("how", ["refused", "unreachable"])
def test_a_call_that_came_to_nothing_is_closed_as_what_it_was(newsroom, g, how, remakes):
    duel = add_duel(newsroom)
    for translator in (ONE, TWO):
        if how == "refused":
            g._behaviours[translator] = refusing(newsroom.clock)
        else:
            g.disconnect(translator)
    if remakes:
        remade(newsroom, duel)
    else:
        work(newsroom)
    found = rows(newsroom, "SELECT outcome, accepted FROM attempt")
    assert {tuple(row) for row in found} == {(how, 0)}


def reword(newsroom, piece, text):
    """The first answer's stored English is no longer what was translated."""
    newsroom.db.execute(
        "UPDATE interview_answer SET text = ? WHERE interview_id = ? AND position = 1", (text, piece.id)
    )


def test_a_translation_of_another_wording_is_not_public(newsroom, g):
    interview = add_interview(newsroom)
    translates(g)
    work(newsroom, quiet=True)
    assert public_translation(newsroom.db, interview) is not None
    reword(newsroom, interview, "The sea is wild. It waits for me.")  # as many sentences
    assert public_translation(newsroom.db, interview) is None


@pytest.mark.parametrize(
    "text, parts",
    [("The sea is wild. It waits for me.", 2), (TEXT + " It is late.", 3)],
    ids=["another sentence", "one more sentence"],
)
def test_kept_parts_of_another_wording_are_made_again(newsroom, g, text, parts):
    settings(newsroom, translation_sentences=1, translation_older_calls=1)
    interview = add_interview(newsroom)
    translates(g)
    work(newsroom, quiet=True)
    settings(newsroom, translation_older_calls=9)
    reword(newsroom, interview, text)
    assert work(newsroom, quiet=True) == "made"
    found = public_translation(newsroom.db, interview)
    assert [pair[1] for lines in found.lines.values() for pair in lines] == [
        sentence.text for sentence in split(texts_of(newsroom.db, interview)[0].text)
    ]
    assert len(completions(g)) == 1 + parts


def test_a_repainted_portrait_can_still_be_translated(newsroom, g):
    first = add_portrait(newsroom, state="replaced")
    again = add_portrait(newsroom)
    piece = piece_of(newsroom.db, "portrait", again)
    assert piece.id == first and shown(newsroom.db, piece)
    translates(g)
    assert work(newsroom, quiet=True) == "made"
    assert translator_of(newsroom, piece) == FIRST


def test_a_portrait_with_words_that_were_replaced_is_not_shown(newsroom):
    old = add_portrait(newsroom, state="replaced")
    add_portrait(newsroom, words=OTHER)
    assert not shown(newsroom.db, piece_of(newsroom.db, "portrait", old))


def test_what_is_not_published_or_painted_is_no_piece(newsroom):
    interview = add_interview(newsroom)
    newsroom.db.execute("UPDATE interview SET state = 'open', published_at = NULL")
    with pytest.raises(ValueError, match="no published interview"):
        piece_of(newsroom.db, "interview", interview.id)
    words = add_portrait(newsroom, state="words")
    with pytest.raises(ValueError, match="no painted portrait"):
        piece_of(newsroom.db, "portrait", words)
    painted = add_portrait(newsroom)
    assert piece_of(newsroom.db, "portrait", painted).id == painted  # not the words alone


def test_what_is_not_published_is_not_shown(newsroom):
    duel, interview = add_duel(newsroom), add_interview(newsroom)
    assert shown(newsroom.db, duel) and shown(newsroom.db, interview)
    newsroom.db.execute("UPDATE matchup SET state = 'returned'")
    newsroom.db.execute("UPDATE interview SET state = 'open', published_at = NULL")
    assert not shown(newsroom.db, duel) and not shown(newsroom.db, interview)


def test_a_firing_that_made_one_says_so_whatever_comes_after(newsroom, g):
    add_interview(newsroom)
    older = add_interview(newsroom, age=10)
    hides = translated(UP[ONE])

    def answer(request):
        withdraw_interview(newsroom, older)
        return hides(request)

    in_turn(g, ONE, translated(UP[ONE]), answer)
    assert work(newsroom, quiet=True) == "made"
    assert len(completions(g)) == 2 and public_translation(newsroom.db, older) is None
