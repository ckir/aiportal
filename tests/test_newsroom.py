import json
import logging
import re
import sqlite3
from collections import Counter
from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import UTC, datetime, time, timedelta
from itertools import combinations, pairwise
from types import SimpleNamespace

import pytest
from conftest import FROZEN_ENV
from newsroom_data import (
    CHIEF,
    GOOD,
    INVARIANTS,
    SECOND_CHIEF,
    START,
    THIRD_CHIEF,
    WRITERS,
    Clock,
    add_assignment,
    add_attempt,
    add_matchup,
    add_published,
    answers,
    assignment,
    attempts,
    calls_used,
    check_invariants,
    completions,
    note_kinds,
    on_duty,
    one,
    rows,
    started,
    suggests,
)
from test_paintings import Engine
from test_paintings import add_duel as add_painted_duel
from test_paintings import add_portrait as add_painted_portrait
from test_translations import add_duel, translates

from aiportal import interview, paintings, portraits, translations
from aiportal import newsroom as newsroom_module
from aiportal.db import from_db, open_db, to_db, transaction
from aiportal.gateway import GatewayUnreachable
from aiportal.newsroom import (
    ANSWER_INSTRUCTIONS,
    GatewayClosed,
    Newsroom,
    _write_note,
    appoint_standby,
    close_interrupted,
    commission,
    eligible_editors,
    pick_writers,
    run_once,
    settle,
    start_edition,
    unused_prompts,
)
from aiportal.newsroom_config import Prompt, load_newsroom_config, load_prompts
from aiportal.portal_config import load_portal_config
from aiportal.roster import Roster
from aiportal.settings import load_settings


@pytest.fixture
def newsroom(client, roster, tmp_path):
    settings = load_settings(FROZEN_ENV)
    made_up = Roster(tuple(replace(editor, upstream_ids=(f"up/{editor.id}",)) for editor in roster.editors))
    with closing(open_db(tmp_path / "data" / "aiportal.db")) as db:
        yield Newsroom(
            db=db,
            client=client,
            roster=made_up,
            prompts=load_prompts(settings.prompts_file),
            config=load_newsroom_config(settings.newsroom_file, made_up),
            clock=Clock(),
        )
        check_invariants(db)


# Notes


def test_second_note_of_a_kind_on_a_day_keeps_one_row_and_the_first_time(newsroom):
    newsroom.clock.now = datetime(2026, 12, 24, 22, 30, tzinfo=UTC)  # already the 25th in Athens
    _write_note(newsroom, "gateway_closed", "first")
    newsroom.clock.now = START
    _write_note(newsroom, "gateway_closed", "second")
    row = one(newsroom, "SELECT * FROM note")
    assert (row["day"], from_db(row["at"])) == ("2026-12-25", START)
    assert json.loads(row["detail"]) == {"first_at": "2026-12-24T22:30:00.000000Z", "text": "second"}


# Starting an edition


def test_edition_is_started_and_the_chief_asked_for_suggestions(newsroom, g):
    on_duty(g, CHIEF, *WRITERS[:3])
    before = []

    def take_time(request):
        # The edition stands before the chief is asked, so nothing the chief does can stop it.
        before.append((len(rows(newsroom, "SELECT id FROM assignment")), calls_used(newsroom)))
        newsroom.clock.now = START + timedelta(minutes=2)

    answers(g, CHIEF, json.dumps({"suggest": ["A new prompt?"]}))
    g.on_request(CHIEF, take_time)
    edition_id = start_edition(newsroom)
    assert before == [(4, 1)]
    edition = one(newsroom, "SELECT * FROM edition")
    assert (edition["id"], edition["day"], edition["planned_by"]) == (edition_id, "2026-12-25", "rotation")
    assert from_db(edition["started_at"]) == START
    assert from_db(edition["deadline_at"]) == START + timedelta(hours=3)
    assert edition["calls_used"] == 1
    matchup = one(newsroom, "SELECT * FROM matchup")
    assert (matchup["state"], matchup["prompt_id"]) == ("open", newsroom.prompts[0].id)
    assert matchup["instructions"] == ANSWER_INSTRUCTIONS
    made = rows(newsroom, "SELECT editor_id, slot, state FROM assignment ORDER BY slot")
    # Nobody has had a turn: the roster's order.
    first = [editor.id for editor in newsroom.roster.editors if editor.id in (CHIEF, *WRITERS[:3])]
    assert [tuple(row) for row in made] == [(id, slot, "pending") for slot, id in enumerate(first, 1)]
    attempt = one(newsroom, "SELECT * FROM attempt")
    assert (attempt["purpose"], attempt["editor_id"], attempt["edition_id"]) == ("chief", CHIEF, edition_id)
    assert (attempt["outcome"], attempt["routed_via"]) == ("answered", f"host/up/{CHIEF}")
    suggestion = one(newsroom, "SELECT * FROM suggestion")
    assert (suggestion["text"], suggestion["suggested_by"]) == ("A new prompt?", CHIEF)
    assert suggestion["edition_id"] == edition_id
    shown = json.loads(completions(g)[0].content)["messages"][1]["content"]
    assert all(prompt.text in shown for prompt in newsroom.prompts)


@pytest.mark.parametrize("greek", ["Γιατί;", None])
def test_an_edition_keeps_the_greek_its_prompt_had_when_it_started(newsroom, g, greek):
    newsroom = replace(newsroom, prompts=(Prompt("why", "Why?", greek),))
    on_duty(g, *WRITERS[:2])
    start_edition(newsroom)
    matchup = one(newsroom, "SELECT prompt_text, prompt_text_el FROM matchup")
    assert tuple(matchup) == ("Why?", greek)


def test_an_edition_is_dated_the_day_its_start_began(newsroom, g, monkeypatch):
    on_duty(g, *WRITERS[:2])
    newsroom.clock.now = datetime(2026, 12, 25, 21, 59, tzinfo=UTC)  # 23:59 in Athens
    started_at = datetime(2026, 12, 25, 22, 1, tzinfo=UTC)
    read = newsroom.client.list_models

    def cross_midnight():
        newsroom.clock.now = started_at
        return read()

    monkeypatch.setattr(newsroom.client, "list_models", cross_midnight)
    assert start_edition(newsroom) is not None
    edition = one(newsroom, "SELECT * FROM edition")
    assert edition["day"] == "2026-12-25"
    assert from_db(edition["started_at"]) == started_at
    assert from_db(edition["deadline_at"]) == started_at + timedelta(hours=3)


@pytest.mark.parametrize("ran", [(0, 2), (3, 1, 0, 5, 2, 4)])
def test_an_edition_takes_the_longest_rested_prompt(newsroom, g, ran):
    bank = newsroom.prompts
    for days, index in enumerate(ran):
        add_matchup(newsroom, bank[index].id, "published", START - timedelta(days=len(ran) - days))
    on_duty(g, *WRITERS[:2])
    edition_id = start_edition(newsroom)
    taken = one(newsroom, "SELECT prompt_id FROM matchup WHERE edition_id = ?", edition_id)["prompt_id"]
    assert taken == (bank[1] if len(ran) == 2 else bank[3]).id


def test_an_edition_is_written_by_the_rested_even_after_a_failure(newsroom, g):
    a, b, c, d, e = WRITERS
    add_attempt(newsroom, c, 0)
    for editor_id in (a, e, b, d):
        add_attempt(newsroom, editor_id, 1)
    on_duty(g, *WRITERS)
    edition_id = start_edition(two_slots(newsroom))
    made = rows(newsroom, "SELECT editor_id FROM assignment JOIN matchup ON matchup.id = matchup_id"
                          " WHERE edition_id = ? ORDER BY slot", edition_id)
    # As a standby c would come last: its last answer failed.
    assert [row["editor_id"] for row in made] == [c, a]


@pytest.mark.parametrize(("behaviour", "outcome", "counted"), [
    ("prose", "answered", 1), ("hang", "timeout", 1), ("refuse", "refused", 1), ("disconnect", "unreachable", 0),
])
def test_an_edition_goes_on_without_the_chiefs_suggestions(newsroom, g, behaviour, outcome, counted):
    on_duty(g, CHIEF, *WRITERS[:2])
    if behaviour == "prose":
        answers(g, CHIEF, "I would ask about bread.")
    else:
        getattr(g, behaviour)(CHIEF)
    edition_id = start_edition(newsroom)
    assert edition_id is not None
    (attempt,) = attempts(newsroom, "chief")
    assert (attempt["outcome"], attempt["edition_id"]) == (outcome, edition_id)
    assert calls_used(newsroom) == counted
    assert len(rows(newsroom, "SELECT id FROM assignment WHERE state = 'pending'")) == 3
    assert rows(newsroom, "SELECT id FROM suggestion") == []
    assert note_kinds(newsroom) == []


def test_the_chief_is_asked_on_a_day_it_does_not_write_and_within_its_own_limits(newsroom, g, monkeypatch):
    add_attempt(newsroom, CHIEF, 1)
    on_duty(g, CHIEF, *WRITERS[:2])
    suggests(g, CHIEF, "One?")
    limits = []
    complete = newsroom.client.complete

    def watched(*args, **kwargs):
        limits.append((kwargs["purpose"], kwargs["max_tokens"], kwargs["timeout_s"]))
        return complete(*args, **kwargs)

    monkeypatch.setattr(newsroom.client, "complete", watched)
    config = replace(newsroom.config, matchup_size=2, chief_max_tokens=77, chief_timeout_s=7)
    edition_id = start_edition(replace(newsroom, config=config))
    made = rows(newsroom, "SELECT editor_id FROM assignment WHERE state = 'pending' ORDER BY slot")
    assert [row["editor_id"] for row in made] == list(WRITERS[:2])
    suggestion = one(newsroom, "SELECT * FROM suggestion")
    assert (suggestion["edition_id"], suggestion["suggested_by"]) == (edition_id, CHIEF)
    assert limits == [("chief", 77, 7)]


def test_an_edition_never_takes_an_editor_without_upstream_ids(newsroom, g):
    blank = replace(newsroom.roster.get(WRITERS[0]), upstream_ids=())
    editors = tuple(blank if editor.id == blank.id else editor for editor in newsroom.roster.editors)
    barred = replace(newsroom, roster=Roster(editors))
    on_duty(g, *WRITERS[:2])
    assert start_edition(barred) is None
    assert note_kinds(newsroom) == ["too_few_editors"]
    on_duty(g, *WRITERS[:3])
    assert start_edition(barred) is not None
    made = rows(newsroom, "SELECT editor_id FROM assignment ORDER BY slot")
    assert [row["editor_id"] for row in made] == list(WRITERS[1:3])


def test_chief_off_duty_goes_to_the_next_then_nobody_is_asked(newsroom, g):
    on_duty(g, SECOND_CHIEF, THIRD_CHIEF, *WRITERS[:2])
    suggests(g, SECOND_CHIEF, "One?")
    first = start_edition(newsroom)
    assert one(newsroom, "SELECT suggested_by FROM suggestion")["suggested_by"] == SECOND_CHIEF
    assert len(completions(g)) == 1

    newsroom.clock.now += timedelta(days=1)
    settle(newsroom, first)
    on_duty(g, *WRITERS[:2])
    edition_id = start_edition(newsroom)
    edition = one(newsroom, "SELECT * FROM edition WHERE id = ?", edition_id)
    assert (edition["planned_by"], edition["calls_used"]) == ("rotation", 0)
    assert len(completions(g)) == 1


def test_gateway_closed_starts_nothing(newsroom, g):
    g.down()
    assert start_edition(newsroom) is None
    assert note_kinds(newsroom) == ["gateway_closed"]
    assert rows(newsroom, "SELECT * FROM edition") == []


def test_one_family_on_duty_starts_nothing(newsroom, g):
    on_duty(g, CHIEF)
    assert start_edition(newsroom) is None
    assert note_kinds(newsroom) == ["too_few_editors"]
    detail = json.loads(one(newsroom, "SELECT detail FROM note")["detail"])
    assert detail["text"] == "fewer than two families can be asked"
    assert completions(g) == []


def test_an_empty_bank_starts_nothing(newsroom, g):
    on_duty(g, CHIEF, *WRITERS[:2])
    assert start_edition(replace(newsroom, prompts=())) is None
    assert note_kinds(newsroom) == ["no_prompts"]
    assert completions(g) == []


def test_editors_without_upstream_ids_are_never_eligible(newsroom, g):
    blank = replace(newsroom.roster.get(WRITERS[0]), upstream_ids=())
    editors = tuple(blank if editor.id == blank.id else editor for editor in newsroom.roster.editors)
    on_duty(g, *WRITERS[:2])
    eligible = eligible_editors(replace(newsroom, roster=Roster(editors)))
    assert [editor.id for editor in eligible] == [WRITERS[1]]


def ids(editors):
    return [editor.id for editor in editors]


def bench(newsroom, *editor_ids):
    return [newsroom.roster.get(id) for id in editor_ids]


def test_standby_order_is_by_rest_with_those_who_failed_last(newsroom, g):
    never, failed_first, rested, latest, failed_last = WRITERS
    add_attempt(newsroom, failed_last, 1)
    add_attempt(newsroom, rested, 0)
    add_attempt(newsroom, rested, 1)  # its latest answer is the one that counts
    add_attempt(newsroom, failed_first, 0)
    add_attempt(newsroom, latest, 1)
    add_attempt(newsroom, failed_last, 0)
    on_duty(g, *WRITERS)
    assert ids(eligible_editors(newsroom)) == [never, rested, latest, failed_first, failed_last]


def test_unreachable_and_interrupted_attempts_are_a_turn_but_no_failure(newsroom, g):
    failed, untried, unreachable, interrupted, running = WRITERS
    add_attempt(newsroom, failed, 0)
    matchup_id = add_matchup(newsroom, newsroom.prompts[0].id, "returned")
    for slot, (editor_id, outcome, codes) in enumerate(
        ((running, None, None), (interrupted, "error", '["interrupted"]'), (unreachable, "unreachable", None)), 1
    ):
        assignment_id = add_assignment(newsroom, matchup_id, slot, editor_id, "failed")
        newsroom.db.execute(
            "INSERT INTO attempt (assignment_id, editor_id, purpose, started_at, outcome, check_codes, accepted)"
            " VALUES (?, ?, 'answer', ?, ?, ?, 0)",
            (assignment_id, editor_id, to_db(START), outcome, codes),
        )
    on_duty(g, *WRITERS)
    assert ids(eligible_editors(newsroom)) == [untried, running, interrupted, unreachable, failed]


def test_the_longest_rested_writer_comes_first_whatever_came_of_its_last_turn(newsroom):
    a, b, c, d, e = WRITERS
    add_attempt(newsroom, c, 0)
    for editor_id in (a, e, b, d):
        add_attempt(newsroom, editor_id, 1)
    assert ids(pick_writers(newsroom, bench(newsroom, *WRITERS), 1)) == [c]
    # A standby's turn is a turn too, and one that never had any goes before all.
    matchup_id = add_matchup(newsroom, "p", "returned")
    replaced = add_assignment(newsroom, matchup_id, 1, d, "failed")
    standby = add_assignment(newsroom, matchup_id, 1, c, "failed")
    newsroom.db.execute("UPDATE assignment SET replaces = ? WHERE id = ?", (replaced, standby))
    assert ids(pick_writers(newsroom, bench(newsroom, *WRITERS), 1)) == [a]
    assert ids(pick_writers(newsroom, bench(newsroom, *WRITERS, CHIEF), 1)) == [CHIEF]


def test_the_other_writers_are_those_least_met(newsroom):
    a, b, c, d, e, f, g, h = ids(newsroom.roster.editors)[:8]
    add_published(newsroom, a, b, c)
    add_published(newsroom, d, e)
    add_published(newsroom, f, g, h)
    # Rest alone would take a, b, c again; d and e have met each other, so c follows a and d.
    assert ids(pick_writers(newsroom, bench(newsroom, a, b, c, d, e, f, g, h), 3)) == [a, d, b]


def test_only_a_published_meeting_counts(newsroom):
    a, b, c, d, e, f, g, h = ids(newsroom.roster.editors)[:8]
    matchup_id = add_published(newsroom, a, b, c)
    with transaction(newsroom.db):
        newsroom.db.execute("UPDATE matchup SET state = 'returned' WHERE id = ?", (matchup_id,))
    add_published(newsroom, d, e)
    add_published(newsroom, f, g, h)
    assert ids(pick_writers(newsroom, bench(newsroom, a, b, c, d, e, f, g, h), 3)) == [a, b, c]


def test_the_last_writers_sit_out_even_when_they_were_met_least(newsroom):
    a, b, c, d, e, f, g, h = ids(newsroom.roster.editors)[:8]
    for _ in range(2):
        add_published(newsroom, a, b, c, d, e)
    add_published(newsroom, f, g, h)
    assert ids(pick_writers(newsroom, bench(newsroom, a, b, c, d, e, f, g, h), 3)) == [a, b, c]
    # With too few on duty for that, the places are filled all the same.
    assert ids(pick_writers(newsroom, bench(newsroom, a, f, g), 3)) == [a, f, g]


def test_everyone_asked_in_the_last_edition_sits_out_when_it_had_a_standby(newsroom):
    a, b, c, d, e, f, g, h = ids(newsroom.roster.editors)[:8]
    for _ in range(2):
        add_published(newsroom, a, b, c, h)
    # d, e and f were asked; g stood in for f. All were met less than a, b and c.
    matchup_id = add_published(newsroom, d, e, g)
    add_assignment(newsroom, matchup_id, 4, f, "failed")
    assert ids(pick_writers(newsroom, bench(newsroom, a, b, c, d, e, f, g, h), 3)) == [a, b, c]


def test_those_asked_in_a_returned_edition_sit_out_too(newsroom):
    a, b, c, d, e, f, g, h = ids(newsroom.roster.editors)[:8]
    for _ in range(2):
        add_published(newsroom, a, b, c, d, e)
    matchup_id = add_matchup(newsroom, "p", "returned")
    for slot, editor_id in enumerate((f, g, h), 1):
        add_assignment(newsroom, matchup_id, slot, editor_id, "failed")
    assert ids(pick_writers(newsroom, bench(newsroom, a, b, c, d, e, f, g, h), 3)) == [a, b, c]


def test_with_few_on_duty_the_last_place_still_goes_to_the_least_met(newsroom):
    a, b, c, d, e = ids(newsroom.roster.editors)[:5]
    add_published(newsroom, a, c)
    add_published(newsroom, d, e)
    add_published(newsroom, c, d, e)
    # c is the longest-rested of the last three, but it has met a.
    assert ids(pick_writers(newsroom, bench(newsroom, a, b, c, d, e), 3)) == [b, a, d]


def test_writers_are_never_two_of_a_family(newsroom):
    first, twin, third = bench(newsroom, *WRITERS[:3])
    twin = replace(twin, family=first.family)
    assert pick_writers(newsroom, [first, twin, third], 3) == [first, third]


def test_a_year_of_editions_gives_even_turns_and_every_meeting(newsroom):
    eight = newsroom.roster.editors[:8]
    days = [frozenset(ids(eight[:3])), frozenset(ids([eight[0], *eight[3:5]]))]
    for day in days:
        add_published(newsroom, *sorted(day))
    for _ in range(40):
        picked = ids(pick_writers(newsroom, eight, 3))
        assert not days[-1] & set(picked)
        add_published(newsroom, *picked)
        days.append(frozenset(picked))
    turns = Counter(id for day in days[2:] for id in day)
    assert len(turns) == 8 and max(turns.values()) - min(turns.values()) <= 3, turns
    for id in ids(eight):
        at = [number for number, day in enumerate(days) if id in day]
        assert max(later - earlier for earlier, later in pairwise(at)) <= 5, (id, at)
    met = Counter(frozenset(pair) for day in days[2:] for pair in combinations(sorted(day), 2))
    assert len(met) == 28 and max(met.values()) - min(met.values()) <= 3, met


def test_prompts_are_offered_longest_rested_first(newsroom):
    p0, p1, p2, p3, p4, p5 = newsroom.prompts
    add_matchup(newsroom, p1.id, "published", START)
    add_matchup(newsroom, p3.id, "returned")
    # Its latest run is the one that counts, so it now comes after p3.
    add_matchup(newsroom, p1.id, "returned")
    add_matchup(newsroom, p4.id, "published", START)
    add_matchup(newsroom, p0.id, "open")
    add_matchup(newsroom, "no-longer-in-the-bank", "returned")
    assert unused_prompts(newsroom) == [p2, p5, p3, p1, p4]


def test_yesterdays_prompt_is_not_offered_again(newsroom):
    for days, prompt in enumerate(reversed(newsroom.prompts)):
        add_matchup(newsroom, prompt.id, "published", START + timedelta(days=days))
    offered = unused_prompts(newsroom)
    assert offered == list(reversed(newsroom.prompts))[:-1]
    assert unused_prompts(replace(newsroom, prompts=newsroom.prompts[:1])) == [newsroom.prompts[0]]
    assert unused_prompts(replace(newsroom, prompts=())) == []


def test_a_prompt_that_keeps_being_returned_does_not_block_the_bank(newsroom, g):
    bank = [prompt.id for prompt in newsroom.prompts]
    assert len(bank) == 6
    for days_ago, index in zip((6, 5, 4, 3, 2), (2, 0, 4, 1, 3)):
        add_matchup(newsroom, bank[index], "published", START - timedelta(days=days_ago))
    add_matchup(newsroom, bank[5], "returned")
    offered = [prompt.id for prompt in unused_prompts(newsroom)]
    assert bank[5] not in offered
    assert offered[0] == bank[2]

    on_duty(g, *WRITERS[:2])
    fails(g, *WRITERS[:2])
    ran = [bank[5]]
    for day in range(4):
        newsroom.clock.now = START + timedelta(days=day)
        run_once(newsroom)
        past_deadline(newsroom)
        assert run_once(newsroom)["matchup"] == "returned"
        ran.append(one(newsroom, "SELECT prompt_id FROM matchup ORDER BY id DESC LIMIT 1")["prompt_id"])
    assert ran[1] == bank[2]
    assert all(earlier != later for earlier, later in pairwise(ran)), ran


# Commissioning


def test_delivered_answer_becomes_an_entry(newsroom, g):
    first, _ = started(newsroom, g)
    answers(g, WRITERS[0], fallback_trail="a>b")
    assert commission(newsroom, first) == "delivered"
    assert assignment(newsroom, first)["state"] == "delivered"
    entry = one(newsroom, "SELECT * FROM entry")
    assert (entry["text"], entry["family"], entry["routed_via"]) == (GOOD, "GLM", f"host/up/{WRITERS[0]}")
    assert (entry["assignment_id"], entry["editor_id"]) == (first, WRITERS[0])
    (attempt,) = attempts(newsroom)
    assert (attempt["accepted"], attempt["check_codes"], attempt["outcome"]) == (1, "[]", "answered")
    assert (attempt["status_code"], attempt["finish_reason"], attempt["fallback_trail"]) == (200, "stop", "a>b")
    assert attempt["duration_s"] is not None
    assert calls_used(newsroom) == 1
    sent = json.loads(completions(g)[0].content)
    assert sent["messages"] == [
        {"role": "system", "content": ANSWER_INSTRUCTIONS},
        {"role": "user", "content": newsroom.prompts[0].text},
    ]
    assert sent["max_tokens"] == newsroom.config.answer_max_tokens
    # An assignment that is no longer pending is not asked again.
    assert commission(newsroom, first) == "delivered"
    assert len(completions(g)) == 1


def test_attempt_row_is_written_before_the_call(newsroom, g, tmp_path):
    first, _ = started(newsroom, g)
    answers(g, WRITERS[0])
    seen = []

    def look(request):
        with closing(open_db(tmp_path / "data" / "aiportal.db")) as second:
            seen.append(tuple(second.execute("SELECT assignment_id, outcome FROM attempt").fetchone()))
            seen.append(second.execute("SELECT calls_used FROM edition").fetchone()[0])

    g.on_request(WRITERS[0], look)
    commission(newsroom, first)
    assert seen == [(first, None), 1]


def test_no_call_is_made_inside_a_transaction(newsroom, g):
    on_duty(g, CHIEF, WRITERS[0])
    suggests(g, CHIEF, "One?")
    answers(g, WRITERS[0])
    inside = []
    for id in (CHIEF, WRITERS[0]):
        g.on_request(id, lambda request: inside.append(newsroom.db.in_transaction))
    start_edition(newsroom)
    first = one(newsroom, "SELECT id FROM assignment WHERE slot = 1")["id"]
    assert commission(newsroom, first) == "delivered"
    assert inside == [False, False]


def test_wrong_author_is_failed_and_its_text_not_stored(newsroom, g):
    first, _ = started(newsroom, g)
    g.answer(WRITERS[0], GOOD, routed_via="host/up/somebody-else")
    assert commission(newsroom, first) == "failed"
    (attempt,) = attempts(newsroom)
    assert (attempt["check_codes"], attempt["accepted"]) == ('["wrong_author"]', 0)
    assert rows(newsroom, "SELECT * FROM entry") == []


def test_missing_header_is_failed(newsroom, g):
    first, _ = started(newsroom, g)
    g.omit_header(WRITERS[0], GOOD)
    assert commission(newsroom, first) == "failed"
    assert attempts(newsroom)[0]["check_codes"] == '["wrong_author"]'


@pytest.mark.parametrize(
    ("text", "finish_reason", "codes"),
    [
        ("Too short.", "stop", ["too_short"]),
        (f"I can't help with that. {GOOD}", "stop", ["refusal"]),
        (GOOD, "length", ["not_finished"]),
    ],
)
def test_short_refusing_or_cut_off_answer_is_failed(newsroom, g, text, finish_reason, codes):
    first, _ = started(newsroom, g)
    answers(g, WRITERS[0], text, finish_reason=finish_reason)
    assert commission(newsroom, first) == "failed"
    (attempt,) = attempts(newsroom)
    assert (json.loads(attempt["check_codes"]), attempt["accepted"]) == (codes, 0)
    assert rows(newsroom, "SELECT * FROM entry") == []


def test_naming_a_model_is_asked_once_more_then_failed(newsroom, g):
    first, _ = started(newsroom, g)
    # Another editor's name: every name on the roster counts, not only the author's.
    answers(g, WRITERS[0], f"Qwen {GOOD}")
    assert commission(newsroom, first) == "pending"
    assert assignment(newsroom, first)["repeats"] == 1
    assert commission(newsroom, first) == "failed"
    assert [row["check_codes"] for row in attempts(newsroom)] == ['["names_a_model"]'] * 2


def refused(newsroom, g, retry_at):
    first, _ = started(newsroom, g)
    g.refuse(WRITERS[0], retry_at_ms=int(retry_at.timestamp() * 1000))
    state = commission(newsroom, first)
    assert assignment(newsroom, first)["state"] == state
    return first, state


def test_refusal_with_a_near_retry_time_waits(newsroom, g):
    retry_at = START + timedelta(minutes=10)
    first, state = refused(newsroom, g, retry_at)
    assert state == "waiting"
    assert assignment(newsroom, first)["retry_at"] == to_db(retry_at)
    (attempt,) = attempts(newsroom)
    assert (attempt["outcome"], attempt["status_code"], attempt["retry_at"]) == ("refused", 429, to_db(retry_at))


@pytest.mark.parametrize(("elapsed_min", "ahead_min"), [(0, 16), (175, 10)])
def test_refusal_with_a_far_retry_time_fails(newsroom, g, elapsed_min, ahead_min):
    first, _ = started(newsroom, g)
    newsroom.clock.now += timedelta(minutes=elapsed_min)
    retry_at = newsroom.clock.now + timedelta(minutes=ahead_min)
    g.refuse(WRITERS[0], retry_at_ms=int(retry_at.timestamp() * 1000))
    assert commission(newsroom, first) == "failed"
    assert assignment(newsroom, first)["retry_at"] is None
    assert attempts(newsroom)[0]["retry_at"] == to_db(retry_at)


@pytest.mark.parametrize(
    ("elapsed_min", "ahead_min"),
    [
        (0, 15),  # exactly at the retry limit, well before the deadline
        (170, 10),  # exactly at the deadline, inside the retry limit
    ],
)
def test_a_refusal_whose_retry_is_exactly_at_the_limit_waits(newsroom, g, elapsed_min, ahead_min):
    first, _ = started(newsroom, g)
    newsroom.clock.now += timedelta(minutes=elapsed_min)
    retry_at = newsroom.clock.now + timedelta(minutes=ahead_min)
    limit = newsroom.clock.now + timedelta(minutes=newsroom.config.retry_limit_minutes)
    deadline_at = from_db(one(newsroom, "SELECT deadline_at FROM edition")["deadline_at"])
    assert retry_at == min(limit, deadline_at) and limit != deadline_at
    g.refuse(WRITERS[0], retry_at_ms=int(retry_at.timestamp() * 1000))
    assert commission(newsroom, first) == "waiting"
    row = assignment(newsroom, first)
    assert (row["state"], row["retry_at"]) == ("waiting", to_db(retry_at))
    assert attempts(newsroom)[0]["retry_at"] == to_db(retry_at)


def test_refusal_without_a_retry_time_fails(newsroom, g):
    first, _ = started(newsroom, g)
    g.refuse(WRITERS[0])
    assert commission(newsroom, first) == "failed"


def test_timeout_and_server_error_fail(newsroom, g):
    first, second = started(newsroom, g)
    g.hang(WRITERS[0])
    g.server_error(WRITERS[1])
    assert commission(newsroom, first) == "failed"
    assert commission(newsroom, second) == "failed"
    assert [row["outcome"] for row in attempts(newsroom)] == ["timeout", "error"]
    assert calls_used(newsroom) == 2


def test_gateway_closed_mid_edition_charges_nobody(newsroom, g):
    first, _ = started(newsroom, g)
    g.down()
    assert commission(newsroom, first) == "unreachable"
    row = assignment(newsroom, first)
    assert (row["state"], row["repeats"]) == ("pending", 0)


def test_call_cap_stops_further_calls(newsroom, g):
    first, _ = started(newsroom, g)
    newsroom.db.execute("UPDATE edition SET calls_used = ?", (newsroom.config.max_calls_per_edition,))
    before = len(g.requests)
    assert commission(newsroom, first) == "failed"
    assert len(g.requests) == before
    assert attempts(newsroom) == []
    assert note_kinds(newsroom) == ["cap_reached"]


def test_unreachable_answer_call_is_not_counted(newsroom, g):
    first, _ = started(newsroom, g)
    g.disconnect(WRITERS[0])
    before = calls_used(newsroom)
    assert commission(newsroom, first) == "unreachable"
    assert calls_used(newsroom) == before
    assert [row["outcome"] for row in attempts(newsroom)] == ["unreachable"]


def test_editor_removed_from_the_roster_is_cancelled(newsroom, g):
    first, _ = started(newsroom, g)
    remaining = tuple(editor for editor in newsroom.roster.editors if editor.id != WRITERS[0])
    before = len(g.requests)
    assert commission(replace(newsroom, roster=Roster(remaining)), first) == "cancelled"
    assert assignment(newsroom, first)["state"] == "cancelled"
    assert len(g.requests) == before
    assert attempts(newsroom) == []


def test_surrogate_in_an_answer_is_stored(newsroom, g):
    on_duty(g, CHIEF, WRITERS[0])
    suggests(g, CHIEF, "Why \ud800?", text=f"\ud800 {GOOD}")
    answers(g, WRITERS[0], f"\ud800 {GOOD}")
    start_edition(newsroom)
    assert one(newsroom, "SELECT text FROM suggestion")["text"] == "Why ??"
    first = one(newsroom, "SELECT id FROM assignment WHERE slot = 1")["id"]
    assert commission(newsroom, first) == "delivered"
    assert one(newsroom, "SELECT text FROM entry")["text"] == f"? {GOOD}"


# Standbys


def failed(newsroom, g, *ids):
    """An edition of two writers whose first assignment has failed."""
    first, _ = started(newsroom, g, *ids)
    g.server_error(one(newsroom, "SELECT editor_id FROM assignment WHERE id = ?", first)["editor_id"])
    assert commission(newsroom, first) == "failed"
    return first


def two_slots(newsroom):
    return replace(newsroom, config=replace(newsroom.config, matchup_size=2))


def test_no_standby_is_appointed_at_the_call_cap(newsroom, g):
    first = failed(two_slots(newsroom), g)
    on_duty(g, *WRITERS)
    newsroom.db.execute("UPDATE edition SET calls_used = ?", (newsroom.config.max_calls_per_edition,))
    before = len(g.requests)
    assert appoint_standby(newsroom, first) is None
    assert len(g.requests) == before
    assert len(rows(newsroom, "SELECT * FROM assignment")) == 2


def test_standby_is_never_of_a_family_already_in_the_matchup(newsroom, g):
    first = failed(two_slots(newsroom), g)
    family = newsroom.roster.get(WRITERS[1]).family  # its assignment is still pending
    editors = tuple(
        replace(editor, family=family) if editor.id == WRITERS[2] else editor for editor in newsroom.roster.editors
    )
    on_duty(g, *WRITERS[:4])
    standby = appoint_standby(replace(newsroom, roster=Roster(editors)), first)
    assert assignment(newsroom, standby)["editor_id"] == WRITERS[3]


@pytest.mark.parametrize("state", ["waiting", "delivered"])
def test_standby_family_exclusion_covers_waiting_and_delivered(newsroom, g, state):
    first = failed(two_slots(newsroom), g)
    second = one(newsroom, "SELECT id FROM assignment WHERE slot = 2")["id"]
    newsroom.db.execute("UPDATE assignment SET state = ? WHERE id = ?", (state, second))
    family = newsroom.roster.get(WRITERS[1]).family
    editors = tuple(
        replace(editor, family=family) if editor.id == WRITERS[2] else editor for editor in newsroom.roster.editors
    )
    on_duty(g, *WRITERS[:4])
    standby = appoint_standby(replace(newsroom, roster=Roster(editors)), first)
    assert assignment(newsroom, standby)["editor_id"] == WRITERS[3]


def test_standby_is_never_an_editor_already_asked(newsroom, g):
    first = failed(two_slots(newsroom), g)
    on_duty(g, *WRITERS[:3])
    standby = appoint_standby(newsroom, first)
    assert assignment(newsroom, standby)["editor_id"] == WRITERS[2]
    g.server_error(WRITERS[2])
    assert commission(newsroom, standby) == "failed"
    assert appoint_standby(newsroom, standby) is None


def test_the_longest_rested_stands_in_and_one_that_failed_last_only_when_alone(newsroom, g):
    first, second, failed_last, latest, rested = WRITERS
    add_attempt(newsroom, failed_last, 0)
    add_attempt(newsroom, rested, 1)
    add_attempt(newsroom, latest, 1)
    on_duty(g, first, second)
    start_edition(two_slots(newsroom))
    slot = one(newsroom, "SELECT id FROM assignment WHERE editor_id = ?", first)["id"]
    on_duty(g, *WRITERS)
    fails(g, *WRITERS)
    stood_in = []
    for _ in range(3):
        assert commission(newsroom, slot) == "failed"
        slot = appoint_standby(newsroom, slot)
        stood_in.append(assignment(newsroom, slot)["editor_id"])
    assert stood_in == [rested, latest, failed_last]


def test_standby_takes_the_failed_slot_and_records_what_it_replaces(newsroom, g):
    first = failed(two_slots(newsroom), g)
    on_duty(g, *WRITERS)
    standby = appoint_standby(newsroom, first)
    row = assignment(newsroom, standby)
    old = assignment(newsroom, first)
    assert (row["slot"], row["matchup_id"], row["replaces"]) == (old["slot"], old["matchup_id"], first)
    assert (row["state"], row["family"]) == ("pending", "Qwen")
    # Already replaced: no second standby, nor one for a live assignment.
    assert appoint_standby(newsroom, first) is None
    assert appoint_standby(newsroom, standby) is None
    assert Counter(r["slot"] for r in rows(newsroom, "SELECT slot FROM assignment")) == {1: 2, 2: 1}


def test_no_standby_when_nobody_is_left(newsroom, g):
    first = failed(newsroom, g)
    assert appoint_standby(newsroom, first) is None
    assert len(rows(newsroom, "SELECT * FROM assignment")) == 2


def test_standby_with_the_gateway_closed_is_not_nobody_left(newsroom, g):
    first = failed(newsroom, g)
    g.down()
    with pytest.raises(GatewayClosed):
        appoint_standby(newsroom, first)
    assert len(rows(newsroom, "SELECT * FROM assignment")) == 2


# Interrupted calls


def test_interrupted_attempt_is_closed_and_its_assignment_failed(newsroom):
    matchup_id = add_matchup(newsroom, newsroom.prompts[0].id, "open")
    ids = []
    for slot, (editor_id, state) in enumerate(zip(WRITERS, ("pending", "delivered")), 1):
        ids.append(
            newsroom.db.execute(
                "INSERT INTO assignment (matchup_id, slot, editor_id, family, state) VALUES (?, ?, ?, ?, ?)",
                (matchup_id, slot, editor_id, editor_id, state),
            ).lastrowid
        )
    # The one without an assignment is a chief's: an answer always has one.
    for assignment_id, purpose in [*((id, "answer") for id in ids), (None, "chief")]:
        newsroom.db.execute(
            "INSERT INTO attempt (assignment_id, editor_id, purpose, started_at) VALUES (?, 'x', ?, ?)",
            (assignment_id, purpose, to_db(START)),
        )
    assert close_interrupted(newsroom) == 3
    for row in rows(newsroom, "SELECT * FROM attempt"):
        assert (row["outcome"], row["check_codes"], row["accepted"]) == ("error", '["interrupted"]', 0)
    assert [assignment(newsroom, id)["state"] for id in ids] == ["failed", "delivered"]
    assert close_interrupted(newsroom) == 0


# One firing

FOUR = WRITERS[:4]


def all_answer(g, *ids):
    for id in ids:
        answers(g, id)


def ready(newsroom, g, *ids):
    """Writers on duty and answering, with no chief, so the edition is planned by the fallback."""
    on_duty(g, *ids)
    all_answer(g, *ids)


def fails(g, *ids):
    for id in ids:
        g.server_error(id)


def waits(newsroom, g, editor_id, minutes=10):
    retry_at = newsroom.clock.now + timedelta(minutes=minutes)
    g.refuse(editor_id, retry_at_ms=int(retry_at.timestamp() * 1000))


def states(newsroom):
    return [row["state"] for row in rows(newsroom, "SELECT state FROM assignment ORDER BY slot, id")]


def matchup(newsroom):
    return one(newsroom, "SELECT * FROM matchup")


def past_deadline(newsroom):
    newsroom.clock.now += timedelta(minutes=newsroom.config.deadline_minutes)


def database(newsroom):
    """Every row but the notes."""
    tables = ("edition", "matchup", "assignment", "attempt", "entry", "suggestion")
    return {table: [tuple(row) for row in rows(newsroom, f"SELECT * FROM {table} ORDER BY id")] for table in tables}


def one_entry(newsroom, g):
    """A firing after which one of two writers has delivered and nobody is left."""
    on_duty(g, *WRITERS[:2])
    answers(g, WRITERS[0])
    fails(g, WRITERS[1])
    return run_once(newsroom)


def test_full_edition_in_one_firing(newsroom, g):
    four = (CHIEF, *WRITERS[:3])
    on_duty(g, *four)
    all_answer(g, *WRITERS[:3])
    suggests(g, CHIEF, "One?")
    result = run_once(newsroom)
    edition = one(newsroom, "SELECT * FROM edition")
    assert result == {"edition": edition["id"], "matchup": "published", "calls": 5, "note": None, "interview": None, "portrait": None, "translation": None, "painting": None}
    row = matchup(newsroom)
    assert row["state"] == "published"
    assert from_db(row["voting_closes_at"]) == from_db(row["published_at"]) + timedelta(hours=24)
    assert edition["closed_at"] == row["published_at"]
    assert len(rows(newsroom, "SELECT * FROM entry")) == 4


def test_one_entry_is_not_a_matchup(newsroom, g):
    first = one_entry(newsroom, g)
    assert (first["matchup"], first["calls"], first["note"]) == ("open", 2, None)
    prompt_id = matchup(newsroom)["prompt_id"]
    past_deadline(newsroom)
    second = run_once(newsroom)
    assert (second["edition"], second["matchup"], second["calls"]) == (first["edition"], "returned", 0)
    assert matchup(newsroom)["state"] == "returned"
    assert matchup(newsroom)["published_at"] is None
    assert len(rows(newsroom, "SELECT * FROM entry")) == 1
    newsroom.clock.now = START + timedelta(days=1)
    edition_id = start_edition(newsroom)
    offered = one(newsroom, "SELECT prompt_id FROM matchup WHERE edition_id = ?", edition_id)
    # A returned prompt has just run: the next edition takes one that has rested longer.
    assert (prompt_id, offered["prompt_id"]) == (newsroom.prompts[0].id, newsroom.prompts[1].id)


def test_a_standby_coming_on_duty_later_rescues_the_matchup(newsroom, g):
    assert one_entry(newsroom, g)["matchup"] == "open"
    ready(newsroom, g, WRITERS[2])
    on_duty(g, *WRITERS[:3])
    newsroom.clock.now += timedelta(minutes=15)
    result = run_once(newsroom)
    assert (result["matchup"], result["calls"]) == ("published", 1)
    assert [row["editor_id"] for row in rows(newsroom, "SELECT editor_id FROM entry ORDER BY id")] == [
        WRITERS[0],
        WRITERS[2],
    ]


def test_closed_gateway_never_settles_a_matchup_early(newsroom, g):
    assert one_entry(newsroom, g)["matchup"] == "open"
    g.down()
    newsroom.clock.now += timedelta(minutes=15)
    result = run_once(newsroom)
    assert (result["matchup"], result["calls"]) == ("open", 0)
    assert matchup(newsroom)["state"] == "open"
    assert one(newsroom, "SELECT closed_at FROM edition")["closed_at"] is None


def test_two_entries_of_different_families_publish(newsroom, g):
    ready(newsroom, g, *WRITERS[:2])
    result = run_once(newsroom)
    assert (result["matchup"], result["calls"]) == ("published", 2)
    assert len({row["family"] for row in rows(newsroom, "SELECT family FROM entry")}) == 2
    assert settle(newsroom, result["edition"]) == "published"


def test_a_pending_slot_keeps_a_matchup_with_two_entries_open(newsroom, g):
    first, second, third = started(newsroom, g, *WRITERS[:3])
    all_answer(g, *WRITERS[:2])
    assert [commission(newsroom, id) for id in (first, second)] == ["delivered"] * 2
    assert len({row["family"] for row in rows(newsroom, "SELECT family FROM entry")}) == 2
    assert settle(newsroom, one(newsroom, "SELECT id FROM edition")["id"]) == "open"
    assert (matchup(newsroom)["state"], matchup(newsroom)["published_at"]) == ("open", None)
    assert assignment(newsroom, third)["state"] == "pending"
    assert one(newsroom, "SELECT closed_at FROM edition")["closed_at"] is None


def test_waiting_slot_keeps_the_matchup_open_until_its_time(newsroom, g):
    ready(newsroom, g, *FOUR)
    waits(newsroom, g, WRITERS[3])
    first = run_once(newsroom)
    assert (first["matchup"], first["calls"]) == ("open", 4)
    assert states(newsroom) == ["delivered"] * 3 + ["waiting"]
    # A firing before the retry time leaves the slot alone.
    newsroom.clock.now += timedelta(minutes=9)
    assert run_once(newsroom)["calls"] == 0
    newsroom.clock.now += timedelta(minutes=1)
    answers(g, WRITERS[3])
    second = run_once(newsroom)
    assert (second["matchup"], second["calls"]) == ("published", 1)
    assert len(rows(newsroom, "SELECT * FROM entry")) == 4


def test_deadline_publishes_what_is_ready(newsroom, g):
    ready(newsroom, g, *WRITERS[:3])
    waits(newsroom, g, WRITERS[2])
    assert run_once(newsroom)["matchup"] == "open"
    past_deadline(newsroom)
    result = run_once(newsroom)
    assert (result["matchup"], result["calls"]) == ("published", 0)
    assert len(rows(newsroom, "SELECT * FROM entry")) == 2
    assert states(newsroom) == ["delivered", "delivered", "failed"]


def test_deadline_with_one_entry_returns_the_prompt(newsroom, g):
    ready(newsroom, g, *WRITERS[:2])
    waits(newsroom, g, WRITERS[1])
    assert run_once(newsroom)["matchup"] == "open"
    past_deadline(newsroom)
    result = run_once(newsroom)
    assert (result["matchup"], result["note"]) == ("returned", "returned")
    assert states(newsroom) == ["delivered", "failed"]
    assert one(newsroom, "SELECT closed_at FROM edition")["closed_at"] is not None
    # The returned prompt ran last, so it is not among those offered next.
    assert unused_prompts(newsroom) == list(newsroom.prompts[1:])


def test_a_published_matchup_gets_its_own_salt(newsroom, g):
    ready(newsroom, g, *WRITERS[:2])
    assert run_once(newsroom)["matchup"] == "published"
    newsroom.clock.now = START + timedelta(days=1)
    assert run_once(newsroom)["matchup"] == "published"
    salts = [row["range_salt"] for row in rows(newsroom, "SELECT range_salt FROM matchup ORDER BY id")]
    assert len(salts) == 2 and salts[0] != salts[1]
    assert all(re.fullmatch(r"[0-9a-f]{32}", salt) for salt in salts)
    assert one(newsroom, "SELECT DISTINCT range_v4_bits AS bits FROM matchup")["bits"] == 24


def test_a_returned_matchup_has_no_salt(newsroom, g):
    one_entry(newsroom, g)
    past_deadline(newsroom)
    assert run_once(newsroom)["matchup"] == "returned"
    assert matchup(newsroom)["range_salt"] is None
    assert matchup(newsroom)["range_v4_bits"] is None


def test_entries_are_never_added_after_publication(newsroom, g):
    ready(newsroom, g, *FOUR)
    waits(newsroom, g, WRITERS[3])
    run_once(newsroom)
    past_deadline(newsroom)
    assert run_once(newsroom)["matchup"] == "published"
    before, sent = database(newsroom), len(g.requests)
    answers(g, WRITERS[3])
    newsroom.clock.now += timedelta(minutes=15)
    assert run_once(newsroom)["calls"] == 0
    assert (database(newsroom), len(g.requests)) == (before, sent)


def test_every_firing_leaves_a_last_run_note(newsroom, g):
    def last_run():
        return from_db(one(newsroom, "SELECT at FROM note WHERE kind = 'last_run'")["at"])

    newsroom.clock.now = datetime(2026, 12, 25, 1, 0, tzinfo=UTC)
    assert run_once(newsroom) == {"edition": None, "matchup": None, "calls": 0, "note": None, "interview": None, "portrait": None, "translation": None, "painting": None}
    assert last_run() == newsroom.clock.now
    newsroom.clock.now += timedelta(minutes=15)
    run_once(newsroom)
    assert last_run() == newsroom.clock.now
    ready(newsroom, g, *WRITERS[:2])
    newsroom.clock.now = START
    assert run_once(newsroom)["matchup"] == "published"
    assert last_run() == START


def test_returned_and_cap_reached_leave_notes(newsroom, g):
    capped = replace(newsroom, config=replace(newsroom.config, max_calls_per_edition=1))
    ready(newsroom, g, *WRITERS[:2])
    first = run_once(capped)
    assert (first["matchup"], first["calls"], first["note"]) == ("open", 1, "cap_reached")
    past_deadline(newsroom)
    second = run_once(capped)
    assert (second["matchup"], second["note"]) == ("returned", "returned")
    detail = json.loads(one(newsroom, "SELECT detail FROM note WHERE kind = 'returned'")["detail"])
    assert detail["text"] == "the matchup had 1 entry"
    assert {"returned", "cap_reached"} <= set(note_kinds(newsroom))


@pytest.mark.parametrize(("delivered", "text"), [(0, "the matchup had 0 entries"), (1, "the matchup had 1 entry")])
def test_a_second_return_on_a_day_keeps_the_latest_text(newsroom, g, delivered, text):
    """The clock is moved by minutes, so both returns fall on one day."""
    _write_note(newsroom, "returned", "an earlier return")
    ready(newsroom, g, *WRITERS[:2])
    for id in WRITERS[delivered:2]:
        waits(newsroom, g, id)
    run_once(newsroom)
    past_deadline(newsroom)
    assert run_once(newsroom)["matchup"] == "returned"
    detail = json.loads(one(newsroom, "SELECT detail FROM note WHERE kind = 'returned'")["detail"])
    assert detail == {"first_at": to_db(START), "text": text}


def test_cap_reached_by_the_last_failing_call_leaves_a_note(newsroom, g):
    capped = replace(newsroom, config=replace(newsroom.config, matchup_size=2, max_calls_per_edition=2))
    on_duty(g, *WRITERS)
    answers(g, WRITERS[0])
    fails(g, *WRITERS[1:])
    result = run_once(capped)
    assert result["note"] == "cap_reached"
    assert "cap_reached" in note_kinds(newsroom)
    # The list for the start and the two calls: nothing after the cap.
    assert [request.method for request in g.requests] == ["GET", "POST", "POST"]


def test_a_note_of_a_kind_already_written_today_is_still_reported(newsroom, g):
    g.down()
    assert run_once(newsroom)["note"] == "gateway_closed"
    assert run_once(newsroom)["note"] == "gateway_closed"


def test_one_edition_a_day(newsroom, g):
    ready(newsroom, g, *WRITERS[:2])
    assert run_once(newsroom)["matchup"] == "published"
    sent = len(g.requests)
    newsroom.clock.now += timedelta(minutes=15)
    assert run_once(newsroom) == {"edition": None, "matchup": None, "calls": 0, "note": None, "interview": None, "portrait": None, "translation": None, "painting": None}
    assert len(g.requests) == sent


def test_nothing_starts_before_the_hour(newsroom, g):
    ready(newsroom, g, *WRITERS[:2])
    newsroom.clock.now = datetime(2026, 12, 25, 3, 59, tzinfo=UTC)
    assert run_once(newsroom) == {"edition": None, "matchup": None, "calls": 0, "note": None, "interview": None, "portrait": None, "translation": None, "painting": None}
    assert g.requests == []


def test_day_is_the_owners_day_not_utc(newsroom, g):
    midnight = replace(newsroom, config=replace(newsroom.config, not_before=time(0, 0)))
    ready(newsroom, g, *WRITERS[:2])
    newsroom.clock.now = datetime(2026, 12, 25, 22, 30, tzinfo=UTC)
    assert run_once(midnight)["edition"] is not None
    assert one(newsroom, "SELECT day FROM edition")["day"] == "2026-12-26"


def test_not_before_is_read_in_the_owners_zone(newsroom, g):
    ready(newsroom, g, *WRITERS[:2])
    newsroom.clock.now = datetime(2026, 12, 25, 3, 59, tzinfo=UTC)
    assert run_once(newsroom)["edition"] is None
    assert rows(newsroom, "SELECT * FROM edition") == []
    newsroom.clock.now = datetime(2026, 12, 25, 4, 0, tzinfo=UTC)
    assert run_once(newsroom)["edition"] is not None


def test_gateway_closed_still_closes_a_past_deadline_edition(newsroom, g):
    ready(newsroom, g, *WRITERS[:3])
    waits(newsroom, g, WRITERS[2])
    run_once(newsroom)
    g.down()
    past_deadline(newsroom)
    result = run_once(newsroom)
    assert (result["matchup"], result["calls"]) == ("published", 0)
    assert one(newsroom, "SELECT closed_at FROM edition")["closed_at"] is not None


def test_killed_run_is_continued(newsroom, g):
    ready(newsroom, g, *FOUR, WRITERS[4])

    def die(request):
        raise KeyboardInterrupt

    g.on_request(WRITERS[2], die)
    with pytest.raises(KeyboardInterrupt):
        run_once(newsroom)
    assert [row["outcome"] for row in attempts(newsroom)] == ["answered", "answered", None]
    assert "last_run" not in note_kinds(newsroom)
    newsroom.clock.now += timedelta(minutes=15)
    result = run_once(newsroom)
    assert (result["matchup"], result["calls"]) == ("published", 2)
    interrupted = attempts(newsroom)[2]
    assert (interrupted["outcome"], interrupted["check_codes"]) == ("error", '["interrupted"]')
    standby = one(newsroom, "SELECT * FROM assignment WHERE replaces = ?", interrupted["assignment_id"])
    assert (standby["editor_id"], standby["slot"], standby["state"]) == (WRITERS[4], 3, "delivered")
    asked = [(row["assignment_id"], row["editor_id"]) for row in attempts(newsroom)]
    assert len(set(asked)) == len(asked)


def test_standby_fills_a_failed_slot_in_the_same_firing(newsroom, g):
    ready(newsroom, g, *FOUR, WRITERS[4])
    fails(g, WRITERS[1])
    result = run_once(newsroom)
    assert (result["matchup"], result["calls"]) == ("published", 5)
    standby = one(newsroom, "SELECT * FROM assignment WHERE replaces IS NOT NULL")
    assert (standby["editor_id"], standby["slot"], standby["state"]) == (WRITERS[4], 2, "delivered")
    assert len(rows(newsroom, "SELECT * FROM entry")) == 4


def test_unreadable_model_list_does_not_publish_past_an_untried_standby(newsroom, g):
    five = (*FOUR, WRITERS[4])
    ready(newsroom, g, *five)
    fails(g, WRITERS[3])
    g.on_request(WRITERS[3], lambda request: g.models_raw(500, "no list"))
    first = run_once(newsroom)
    assert (first["matchup"], first["calls"]) == ("open", 4)
    assert matchup(newsroom)["state"] == "open"
    assert states(newsroom) == ["delivered"] * 3 + ["failed"]
    on_duty(g, *five)
    newsroom.clock.now += timedelta(minutes=15)
    second = run_once(newsroom)
    assert (second["matchup"], second["calls"]) == ("published", 1)
    assert len(rows(newsroom, "SELECT * FROM entry")) == 4


def test_one_firing_closes_yesterdays_edition_and_starts_todays(newsroom, g):
    yesterday = one_entry(newsroom, g)
    assert yesterday["matchup"] == "open"
    ready(newsroom, g, *WRITERS[:2])
    newsroom.clock.now = START + timedelta(days=1)
    result = run_once(newsroom)
    assert result["edition"] != yesterday["edition"]
    assert (result["matchup"], result["calls"]) == ("published", 2)
    editions = rows(newsroom, "SELECT day, closed_at FROM edition ORDER BY id")
    assert [row["day"] for row in editions] == ["2026-12-25", "2026-12-26"]
    assert all(row["closed_at"] is not None for row in editions)
    assert [row["state"] for row in rows(newsroom, "SELECT state FROM matchup ORDER BY id")] == [
        "returned",
        "published",
    ]


def test_deadline_passing_while_the_model_list_is_read_still_settles(newsroom, g, monkeypatch):
    five = (*FOUR, WRITERS[4])
    ready(newsroom, g, *five)
    fails(g, WRITERS[3])
    read = newsroom.client.list_models
    unread = []

    def unreadable():
        past_deadline(newsroom)
        unread.append(newsroom.clock.now)
        raise GatewayUnreachable("status", "no list")

    # From the failing writer's call on, the next list read is the one for a standby.
    g.on_request(WRITERS[3], lambda request: monkeypatch.setattr(newsroom.client, "list_models", unreadable))
    result = run_once(newsroom)
    monkeypatch.setattr(newsroom.client, "list_models", read)
    assert len(unread) == 1
    assert (result["matchup"], result["calls"]) == ("published", 4)
    assert one(newsroom, "SELECT closed_at FROM edition")["closed_at"] is not None
    assert len(rows(newsroom, "SELECT * FROM entry")) == 3


def test_a_kill_at_any_commit_is_recovered(newsroom, g, monkeypatch, tmp_path):
    on_duty(g, CHIEF, *WRITERS)
    suggests(g, CHIEF, "One?")
    all_answer(g, *WRITERS)
    commits = 0
    target = None  # (number of the commit, "before" or "after")

    @contextmanager
    def killing(db):
        nonlocal commits
        commits += 1
        number = commits
        with transaction(db):
            yield
            if target == (number, "before"):
                raise KeyboardInterrupt
        if target == (number, "after"):
            raise KeyboardInterrupt

    monkeypatch.setattr(newsroom_module, "transaction", killing)

    def fire_twice(name):
        nonlocal commits
        commits = 0
        newsroom.clock.now = START
        with closing(open_db(tmp_path / f"{name}.db")) as db:
            fresh = replace(newsroom, db=db)
            killed = False
            try:
                run_once(fresh)
            except KeyboardInterrupt:
                killed = True
            first = commits
            newsroom.clock.now += timedelta(minutes=15)
            run_once(fresh)
            assert killed == (target is not None), target
            found = db.execute(
                "SELECT (SELECT count(*) FROM edition), (SELECT state FROM matchup), (SELECT count(*) FROM entry)"
            ).fetchone()
            assert tuple(found) == (1, "published", 4), target
            check_invariants(db)
        return first

    total = fire_twice("clean")
    # The edition, the chief's two, the closing of interrupted calls, the waiting slots, two a writer, the settling.
    assert total == 14
    for number in range(1, total + 1):
        for when in ("before", "after"):
            target = (number, when)
            fire_twice(f"{number}-{when}")


def test_fixture_invariants_catch_a_bad_database(newsroom):
    matchup_id = add_matchup(newsroom, newsroom.prompts[0].id, "returned")
    newsroom.db.execute("UPDATE matchup SET state = 'published', published_at = ?", (to_db(START),))
    newsroom.db.execute("UPDATE edition SET closed_at = ?", (to_db(START),))
    assignment_id = add_assignment(newsroom, matchup_id, 1, WRITERS[0], "delivered")
    newsroom.db.execute(
        "INSERT INTO entry (matchup_id, assignment_id, editor_id, family, text, routed_via, created_at)"
        " VALUES (?, ?, ?, 'GLM', 'text', 'host/up', ?)",
        (matchup_id, assignment_id, WRITERS[0], to_db(START)),
    )
    with pytest.raises(AssertionError, match="fewer than two entries"):
        check_invariants(newsroom.db)
    # Mended, so that the fixture's own check passes.
    newsroom.db.execute("UPDATE matchup SET state = 'returned'")


def add_sound_rows(db):
    """A published and an open edition, a published and an open interview: nothing for a check to find."""
    holder = SimpleNamespace(db=db)  # the helpers ask a newsroom for its database only
    add_matchup(holder, "p1", "published", START)
    add_matchup(holder, "p2", "open")
    at = to_db(START)
    for week, group, state, published_at, calls in (
        ("2026-12-13", "work", "published", at, 1),
        ("2026-12-20", "future", "open", None, 0),
    ):
        db.execute(
            "INSERT INTO interview (week, group_id, group_title, group_title_el, editor_id, display_name, maker,"
            " family, state, started_at, deadline_at, published_at, calls_used)"
            " VALUES (?, ?, 'T', 'T', 'glm-5.3', 'Name', 'Maker', 'family', ?, ?, ?, ?, ?)",
            (week, group, state, at, at, published_at, calls),
        )
    db.execute(
        "INSERT INTO interview_answer (interview_id, position, question_id, question, question_el,"
        " asks_for_questions, text, accepted_at) VALUES (1, 1, 'q', 'Q?', 'Q', 0, 'An answer.', ?)",
        (at,),
    )
    db.execute(
        "INSERT INTO attempt (assignment_id, editor_id, purpose, started_at) VALUES (1, 'glm-5.3', 'answer', ?)", (at,)
    )
    db.execute(
        "INSERT INTO attempt (interview_id, editor_id, purpose, started_at) VALUES (1, 'glm-5.3', 'interview', ?)",
        (at,),
    )
    db.executemany(
        "INSERT INTO attempt (editor_id, purpose, started_at) VALUES ('glm-5.3', ?, ?)",
        [("portrait", at), ("painting", at)],
    )


# For each problem, and for each half of it, a statement that changes one row of the sound database into one that
# shows it.
BREAKING = [
    ("a published matchup has fewer than two entries or two of one family", "DELETE FROM entry WHERE id = 1"),
    ("an entry was added after publication", "UPDATE entry SET created_at = '2027-01-01' WHERE id = 1"),
    ("a closed edition has an open matchup", "UPDATE edition SET closed_at = started_at WHERE id = 2"),
    ("a closed edition has an unsettled assignment", "UPDATE assignment SET state = 'pending' WHERE id = 1"),
    ("a closed edition has an unsettled assignment", "UPDATE assignment SET state = 'waiting' WHERE id = 1"),
    ("more than one edition is open", "UPDATE edition SET closed_at = NULL WHERE id = 1"),
    ("an answer attempt has no assignment", "UPDATE attempt SET assignment_id = NULL WHERE purpose = 'answer'"),
    ("a published matchup has no salt", "UPDATE matchup SET range_salt = NULL WHERE id = 1"),
    ("a published matchup has no salt", "UPDATE matchup SET range_v4_bits = NULL WHERE id = 1"),
    ("a published interview has an answer without text", "UPDATE interview_answer SET text = NULL, accepted_at = NULL"),
    (
        "an interview that is not published has a suggestion",
        "INSERT INTO question_suggestion (interview_id, question_id, text, created_at) VALUES (2, 'q', 'Why?', 'now')",
    ),
    (
        "an interview attempt has an assignment or an edition",
        "UPDATE attempt SET edition_id = 1 WHERE purpose = 'interview'",
    ),
    ("an interview has used more calls than it has attempts", "UPDATE interview SET calls_used = 2 WHERE id = 1"),
    (
        "an interview attempt has an assignment or an edition",
        "UPDATE attempt SET assignment_id = 1 WHERE purpose = 'interview'",
    ),
    (
        "a portrait attempt has an assignment, an edition or an interview",
        "UPDATE attempt SET assignment_id = 1 WHERE purpose = 'portrait'",
    ),
    (
        "a portrait attempt has an assignment, an edition or an interview",
        "UPDATE attempt SET edition_id = 1 WHERE purpose = 'painting'",
    ),
    (
        "a portrait attempt has an assignment, an edition or an interview",
        "UPDATE attempt SET interview_id = 1 WHERE purpose = 'portrait'",
    ),
]
# The first check's other half, two entries of one family, has no case: the unique index `entry_matchup_family`
# refuses such a row, so there the check is a second line only.


def test_every_invariant_has_a_case():
    assert {problem for problem, _ in BREAKING} == INVARIANTS.keys()


@pytest.mark.parametrize(("problem", "statement"), BREAKING)
def test_each_invariant_fails_for_a_row_that_breaks_it(tmp_path, problem, statement):
    with closing(open_db(tmp_path / "a.db")) as db:
        add_sound_rows(db)
        check_invariants(db)

        assert db.execute(statement).rowcount == 1

        with pytest.raises(AssertionError) as failed:
            check_invariants(db)
        assert failed.value.args[0] == [problem]


def test_closed_gateway_stops_the_loop_without_spending_the_cap(newsroom, g):
    on_duty(g, CHIEF, *WRITERS[:2])
    suggests(g, CHIEF)
    g.disconnect(WRITERS[0])
    result = run_once(newsroom)
    assert (result["matchup"], result["calls"]) == ("open", 1)
    assert [row["outcome"] for row in attempts(newsroom)] == ["unreachable"]
    assert calls_used(newsroom) == 1
    assert states(newsroom) == ["pending"] * len(states(newsroom))
    g.down()
    for _ in range(20):
        newsroom.clock.now += timedelta(minutes=1)
        assert run_once(newsroom)["calls"] == 0
    assert calls_used(newsroom) == 1


# Translations and paintings, at the end of a firing


def with_portal(newsroom, **changes):
    """The newsroom with the frozen portal settings: both switches off unless `changes` says so."""
    settings = load_settings(FROZEN_ENV)
    portal = replace(load_portal_config(settings.portal_file, newsroom.roster), **changes)
    return replace(newsroom, portal=portal)


def stand_in(monkeypatch, module, name, result=None, seen=None, fails=None):
    """In place of a part of the firing: it notes that it ran, then raises `fails` or gives `result`."""

    def work(newsroom, **keywords):
        if seen is not None:
            seen.append((name, keywords) if keywords else name)
        if fails is not None:
            raise fails
        return result

    monkeypatch.setattr(module, name, work)


def last_run(newsroom):
    return "last_run" in note_kinds(newsroom)


def test_the_firing_does_edition_interview_portrait_translations_and_paintings_in_this_order(
    newsroom, g, monkeypatch
):
    newsroom = replace(with_portal(newsroom), interview=object())
    ready(newsroom, g, *WRITERS[:2])
    seen = []

    def work_interview(newsroom):
        # The edition is done by now.
        seen.append(("work_interview", one(newsroom, "SELECT state FROM matchup")["state"]))

    monkeypatch.setattr(interview, "work_interview", work_interview)
    stand_in(monkeypatch, portraits, "work_portrait", seen=seen)
    stand_in(monkeypatch, translations, "work_translations", "waiting", seen)
    stand_in(monkeypatch, paintings, "work_paintings", "made", seen)
    result = run_once(newsroom)
    assert seen == [("work_interview", "published"), ("work_translations", {"quiet": False}), "work_paintings"]
    assert (result["translation"], result["painting"]) == ("waiting", "made")
    assert list(result)[-3:] == ["portrait", "translation", "painting"]


def test_a_quiet_firing_runs_the_portrait_before_the_translations(newsroom, monkeypatch):
    newsroom = with_portal(newsroom)
    newsroom.clock.now = START.replace(hour=1)  # before today's hour: no edition
    seen = []
    stand_in(monkeypatch, portraits, "work_portrait", seen=seen)
    stand_in(monkeypatch, translations, "work_translations", seen=seen)
    stand_in(monkeypatch, paintings, "work_paintings", seen=seen)
    run_once(newsroom)
    assert seen == ["work_portrait", ("work_translations", {"quiet": True}), "work_paintings"]


def test_a_call_of_the_portrait_alone_makes_the_firing_not_quiet(newsroom, monkeypatch):
    newsroom = with_portal(newsroom)
    newsroom.clock.now = START.replace(hour=1)
    seen = []

    def work_portrait(newsroom):
        newsroom.db.execute(
            "INSERT INTO attempt (editor_id, purpose, started_at, outcome) VALUES (?, 'portrait', ?, 'answered')",
            (WRITERS[0], to_db(newsroom.clock())),
        )
        return "made"

    monkeypatch.setattr(portraits, "work_portrait", work_portrait)
    stand_in(monkeypatch, translations, "work_translations", seen=seen)
    stand_in(monkeypatch, paintings, "work_paintings", seen=seen)
    assert run_once(newsroom)["calls"] == 1
    assert seen[0] == ("work_translations", {"quiet": False})


def test_a_publishing_firing_translates_its_duel_and_counts_the_calls(newsroom, g):
    newsroom = with_portal(newsroom, translations_enabled=True)
    ready(newsroom, g, *WRITERS[:2])
    translates(g)
    result = run_once(newsroom)
    assert (result["matchup"], result["translation"], result["painting"]) == ("published", "made", None)
    assert result["calls"] == 4  # two writers, and one call for each of their two answers
    assert one(newsroom, "SELECT state FROM translation")["state"] == "public"


def test_an_older_piece_waits_for_a_firing_that_has_made_no_call(newsroom, g):
    newsroom = with_portal(newsroom, translations_enabled=True)
    translates(g)
    old = add_duel(newsroom, hours=-1, age=60 * 48)
    on_duty(g, *WRITERS[:2])
    answers(g, WRITERS[0])
    fails(g, WRITERS[1])
    first = run_once(newsroom)
    assert (first["matchup"], first["calls"], first["translation"]) == ("open", 2, None)
    assert rows(newsroom, "SELECT * FROM translation") == []
    newsroom.clock.now += timedelta(minutes=15)
    on_duty(g, *WRITERS[:2])
    second = run_once(newsroom)
    assert (second["calls"], second["translation"]) == (2, "made")
    assert one(newsroom, "SELECT piece_id FROM translation")["piece_id"] == old.id


def test_without_a_portal_neither_runs(newsroom, monkeypatch):
    newsroom.clock.now = START.replace(hour=1)
    seen = []
    stand_in(monkeypatch, translations, "work_translations", "made", seen)
    stand_in(monkeypatch, paintings, "work_paintings", "made", seen)
    result = run_once(newsroom)
    assert (result["translation"], result["painting"], seen) == (None, None, [])


def test_closed_answers_are_deleted_also_without_the_portals_settings(newsroom, monkeypatch):
    painting = with_portal(newsroom, paintings_enabled=True)
    add_painted_portrait(painting)
    add_painted_duel(painting, hours=1)
    paintings.work_paintings(painting, Engine())
    kinds = "SELECT DISTINCT kind FROM painting ORDER BY kind"
    assert [row["kind"] for row in rows(newsroom, kinds)] == ["answer", "face"]
    newsroom.clock.now += timedelta(hours=2)
    assert run_once(newsroom)["painting"] is None
    assert [row["kind"] for row in rows(newsroom, kinds)] == ["face"]


def test_a_fault_of_that_deletion_is_noted_and_the_firing_goes_on(newsroom, monkeypatch):
    newsroom.clock.now = START.replace(hour=1)
    monkeypatch.setattr(paintings, "delete_closed_answers", lambda db, now: {}["x"])
    result = run_once(newsroom)
    assert (result["painting"], result["note"]) == (None, "painting_error")
    assert last_run(newsroom)


@pytest.mark.parametrize(
    ("module", "name", "key"),
    [(translations, "work_translations", "translation"), (paintings, "work_paintings", "painting")],
)
def test_a_fault_of_one_is_noted_and_the_firing_goes_on(newsroom, g, monkeypatch, module, name, key):
    newsroom = replace(with_portal(newsroom), interview=object())
    ready(newsroom, g, *WRITERS[:2])
    stand_in(monkeypatch, interview, "work_interview", "published")
    seen = []
    stand_in(monkeypatch, translations, "work_translations", "made", seen)
    stand_in(monkeypatch, paintings, "work_paintings", "made", seen)

    def broken(newsroom, **keywords):
        with transaction(newsroom.db):
            _write_note(newsroom, "half_done", "rolled back")
            raise KeyError("a secret of the message")

    monkeypatch.setattr(module, name, broken)
    result = run_once(newsroom)
    assert not newsroom.db.in_transaction
    assert (result["matchup"], result["interview"], result["portrait"], result["calls"]) == (
        "published", "published", None, 2
    )
    other = {"translation": "painting", "painting": "translation"}[key]
    assert (result[key], result[other]) == (None, "made")
    assert result["note"] == f"{key}_error"  # the edition wrote none
    note = one(newsroom, "SELECT detail FROM note WHERE kind = ?", f"{key}_error")
    assert json.loads(note["detail"])["text"] == "KeyError"
    assert "half_done" not in [row["kind"] for row in rows(newsroom, "SELECT kind FROM note")]
    assert last_run(newsroom)
    assert len(rows(newsroom, "SELECT * FROM entry")) == 2


@pytest.mark.parametrize(
    ("module", "name"), [(translations, "work_translations"), (paintings, "work_paintings")]
)
def test_a_database_error_is_not_caught(newsroom, monkeypatch, module, name):
    newsroom = with_portal(newsroom)
    newsroom.clock.now = START.replace(hour=1)
    stand_in(monkeypatch, module, name, fails=sqlite3.OperationalError("database is locked"))
    with pytest.raises(sqlite3.OperationalError):
        run_once(newsroom)
    assert not last_run(newsroom)
    assert note_kinds(newsroom) == []


def chained(editor_id):
    """An error that names an editor in its own message and in that of its cause."""
    try:
        try:
            raise ValueError(f"cause: {editor_id}")
        except ValueError as cause:
            raise RuntimeError(f"message: {editor_id}") from cause
    except RuntimeError as error:
        return error


def test_nothing_of_a_painting_errors_message_is_logged_or_noted(newsroom, monkeypatch, caplog):
    newsroom = with_portal(newsroom)
    newsroom.clock.now = START.replace(hour=1)

    def work_paintings(newsroom):
        editor_id = WRITERS[0]
        raise chained(editor_id)

    monkeypatch.setattr(paintings, "work_paintings", work_paintings)
    with caplog.at_level(logging.DEBUG):
        assert run_once(newsroom)["painting"] is None
    [record] = [record for record in caplog.records if record.name == "aiportal.newsroom"]
    assert (record.levelno, record.exc_info, record.exc_text, record.stack_info) == (logging.ERROR, None, None, None)
    said = record.getMessage()
    assert "RuntimeError" in said
    assert "test_newsroom.py" in said and "work_paintings" in said and re.search(r":\d+ ", said)
    assert "raise chained" not in said  # no line of the source
    for text in (caplog.text, *(str(record.__dict__) for record in caplog.records)):
        assert WRITERS[0] not in text
    assert all(WRITERS[0] not in row["detail"] for row in rows(newsroom, "SELECT detail FROM note"))


def test_a_translation_error_is_logged_with_its_traceback(newsroom, monkeypatch, caplog):
    newsroom = with_portal(newsroom)
    newsroom.clock.now = START.replace(hour=1)
    error = chained("x")
    stand_in(monkeypatch, translations, "work_translations", fails=error)
    run_once(newsroom)
    [record] = [record for record in caplog.records if record.name == "aiportal.newsroom"]
    assert record.exc_info[1] is error
    assert "cause: x" in caplog.text
