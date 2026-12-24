import json
from collections import Counter
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from aiportal.db import from_db, open_db, to_db, transaction
from aiportal.newsroom import (
    ANSWER_INSTRUCTIONS,
    GatewayClosed,
    Newsroom,
    _write_note,
    appoint_standby,
    close_interrupted,
    commission,
    eligible_editors,
    start_edition,
    unused_prompts,
)
from aiportal.newsroom_config import load_newsroom_config, load_prompts
from aiportal.roster import Roster
from aiportal.settings import load_settings

START = datetime(2026, 12, 25, 8, 0, tzinfo=UTC)
CHIEF, SECOND_CHIEF, THIRD_CHIEF = "gpt-oss-120b", "nemotron-3-ultra-550b", "deepseek-v4.1-flash-1017"
# None of these is a chief: an edition started with them alone makes no chief call.
WRITERS = ("glm-5.3", "gemma-4-31b", "qwen3.5-397b", "llama-3.3-70b", "mistral-small-3.2-24b")
GOOD = " ".join(["word"] * 100)


class Clock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def newsroom(client, roster, tmp_path):
    settings = load_settings({})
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


def on_duty(g, *ids):
    g.set_models([{"id": id, "execution_status": "ready"} for id in ids])


def rows(newsroom, sql, *values):
    return newsroom.db.execute(sql, values).fetchall()


def one(newsroom, sql, *values):
    (row,) = rows(newsroom, sql, *values)
    return row


def answers(g, editor_id, text=GOOD, **extra):
    g.answer(editor_id, text, routed_via=f"host/up/{editor_id}", **extra)


def chooses(g, chief_id, editors, *, prompt=1, suggest=()):
    content = json.dumps({"prompt": prompt, "editors": list(editors), "suggest": list(suggest)})
    g.answer(chief_id, content, routed_via=f"host/up/{chief_id}")


def started(newsroom, g, *ids):
    """An edition with the given writers, made without a chief; its assignment ids by slot."""
    on_duty(g, *(ids or WRITERS[:2]))
    edition_id = start_edition(newsroom)
    assert edition_id is not None
    return [row["id"] for row in rows(newsroom, "SELECT id FROM assignment ORDER BY slot")]


def assignment(newsroom, assignment_id):
    return one(newsroom, "SELECT * FROM assignment WHERE id = ?", assignment_id)


def attempts(newsroom, purpose="answer"):
    return rows(newsroom, "SELECT * FROM attempt WHERE purpose = ? ORDER BY id", purpose)


def calls_used(newsroom):
    return one(newsroom, "SELECT calls_used FROM edition")["calls_used"]


def completions(g):
    return [request for request in g.requests if request.method == "POST"]


def note_kinds(newsroom):
    return [row["kind"] for row in rows(newsroom, "SELECT kind FROM note ORDER BY id")]


def add_matchup(newsroom, prompt_id, state, published_at=None):
    number = one(newsroom, "SELECT count(*) AS n FROM edition")["n"]
    with transaction(newsroom.db):
        edition_id = newsroom.db.execute(
            "INSERT INTO edition (day, started_at, deadline_at, planned_by) VALUES (?, ?, ?, 'fallback')",
            (f"2026-01-{number + 1:02}", to_db(START), to_db(START)),
        ).lastrowid
        return newsroom.db.execute(
            "INSERT INTO matchup (edition_id, kind, prompt_id, prompt_text, instructions, state, published_at)"
            " VALUES (?, 'prompt', ?, 'text', 'instructions', ?, ?)",
            (edition_id, prompt_id, state, published_at and to_db(published_at)),
        ).lastrowid


def add_attempt(newsroom, editor_id, accepted):
    newsroom.db.execute(
        "INSERT INTO attempt (editor_id, purpose, started_at, outcome, accepted)"
        " VALUES (?, 'answer', ?, 'answered', ?)",
        (editor_id, to_db(START), accepted),
    )


# Notes


def test_second_note_of_a_kind_on_a_day_keeps_one_row_and_the_first_time(newsroom):
    newsroom.clock.now = datetime(2026, 12, 24, 22, 30, tzinfo=UTC)  # already the 25th in Athens
    _write_note(newsroom, "gateway_closed", "first")
    newsroom.clock.now = START
    _write_note(newsroom, "gateway_closed", "second")
    row = one(newsroom, "SELECT * FROM note")
    assert (row["day"], from_db(row["at"])) == ("2026-12-25", START)
    assert json.loads(row["detail"]) == {"first_at": "2026-12-24T22:30:00.000000Z", "text": "first"}


# Starting an edition


def test_edition_is_started_from_the_chiefs_choice(newsroom, g):
    on_duty(g, CHIEF, *WRITERS[:3])
    chosen = [WRITERS[2], WRITERS[0], CHIEF, WRITERS[1]]
    chooses(g, CHIEF, chosen, prompt=2, suggest=["A new prompt?"])
    answered_at = START + timedelta(minutes=2)

    def take_time(request):
        newsroom.clock.now = answered_at

    g.on_request(CHIEF, take_time)
    edition_id = start_edition(newsroom)
    edition = one(newsroom, "SELECT * FROM edition")
    assert (edition["id"], edition["day"], edition["planned_by"]) == (edition_id, "2026-12-25", CHIEF)
    # The deadline runs from when the chief had answered, not from when it was asked.
    assert from_db(edition["started_at"]) == answered_at
    assert from_db(edition["deadline_at"]) == from_db(edition["started_at"]) + timedelta(hours=3)
    assert edition["calls_used"] == 1
    matchup = one(newsroom, "SELECT * FROM matchup")
    assert (matchup["state"], matchup["prompt_id"]) == ("open", newsroom.prompts[1].id)
    assert matchup["instructions"] == ANSWER_INSTRUCTIONS
    made = rows(newsroom, "SELECT editor_id, slot, state FROM assignment ORDER BY slot")
    assert [tuple(row) for row in made] == [(id, slot, "pending") for slot, id in enumerate(chosen, 1)]
    attempt = one(newsroom, "SELECT * FROM attempt")
    assert (attempt["purpose"], attempt["editor_id"], attempt["edition_id"]) == ("chief", CHIEF, edition_id)
    assert (attempt["outcome"], attempt["routed_via"]) == ("answered", f"host/up/{CHIEF}")
    assert from_db(attempt["started_at"]) == START
    suggestion = one(newsroom, "SELECT * FROM suggestion")
    assert (suggestion["text"], suggestion["suggested_by"]) == ("A new prompt?", CHIEF)


def test_unusable_chief_answer_falls_back(newsroom, g):
    on_duty(g, CHIEF, *WRITERS[:2])
    answers(g, CHIEF, "I would pick the first prompt.")
    assert start_edition(newsroom) is not None
    assert one(newsroom, "SELECT planned_by FROM edition")["planned_by"] == "fallback"
    assert one(newsroom, "SELECT prompt_id FROM matchup")["prompt_id"] == newsroom.prompts[0].id
    assert calls_used(newsroom) == 1


def test_chief_off_duty_goes_to_the_next_then_falls_back(newsroom, g):
    on_duty(g, SECOND_CHIEF, THIRD_CHIEF, *WRITERS[:2])
    chooses(g, SECOND_CHIEF, WRITERS[:2])
    assert start_edition(newsroom) is not None
    assert one(newsroom, "SELECT planned_by FROM edition")["planned_by"] == SECOND_CHIEF
    assert len(completions(g)) == 1

    newsroom.clock.now += timedelta(days=1)
    on_duty(g, *WRITERS[:2])
    edition_id = start_edition(newsroom)
    edition = one(newsroom, "SELECT * FROM edition WHERE id = ?", edition_id)
    assert (edition["planned_by"], edition["calls_used"]) == ("fallback", 0)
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


def test_eligible_order_prefers_recent_success(newsroom, g):
    never, failed_first, accepted_first, accepted_last, failed_last = WRITERS
    add_attempt(newsroom, accepted_last, 0)
    add_attempt(newsroom, failed_first, 0)
    add_attempt(newsroom, accepted_first, 1)
    add_attempt(newsroom, accepted_last, 1)
    add_attempt(newsroom, failed_last, 0)
    on_duty(g, *WRITERS)
    assert [editor.id for editor in eligible_editors(newsroom)] == [
        accepted_last,
        accepted_first,
        never,
        failed_first,
        failed_last,
    ]


def test_used_and_open_prompts_are_not_offered_and_returned_ones_are(newsroom):
    published, open_, returned = (prompt.id for prompt in newsroom.prompts[:3])
    add_matchup(newsroom, published, "published", START)
    add_matchup(newsroom, open_, "open")
    add_matchup(newsroom, returned, "returned")
    assert unused_prompts(newsroom) == list(newsroom.prompts[2:])


def test_bank_starts_over_when_every_prompt_is_used(newsroom):
    for days, prompt in enumerate(reversed(newsroom.prompts)):
        add_matchup(newsroom, prompt.id, "published", START + timedelta(days=days))
    assert unused_prompts(newsroom) == list(reversed(newsroom.prompts))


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
    chooses(g, CHIEF, [WRITERS[0], CHIEF])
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


def test_gateway_closing_before_the_chief_answers_starts_nothing(newsroom, g):
    on_duty(g, CHIEF, *WRITERS[:2])
    g.disconnect(CHIEF)
    assert start_edition(newsroom) is None
    assert rows(newsroom, "SELECT * FROM edition") == []
    assert note_kinds(newsroom) == ["gateway_closed"]
    attempt = one(newsroom, "SELECT * FROM attempt")
    assert (attempt["outcome"], attempt["edition_id"]) == ("unreachable", None)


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
    chooses(g, CHIEF, [WRITERS[0], CHIEF], suggest=["Why \ud800?"])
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


def test_standby_is_never_an_editor_already_asked(newsroom, g):
    first = failed(two_slots(newsroom), g)
    on_duty(g, *WRITERS[:3])
    standby = appoint_standby(newsroom, first)
    assert assignment(newsroom, standby)["editor_id"] == WRITERS[2]
    g.server_error(WRITERS[2])
    assert commission(newsroom, standby) == "failed"
    assert appoint_standby(newsroom, standby) is None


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
    for assignment_id in [*ids, None]:
        newsroom.db.execute(
            "INSERT INTO attempt (assignment_id, editor_id, purpose, started_at) VALUES (?, 'x', 'answer', ?)",
            (assignment_id, to_db(START)),
        )
    assert close_interrupted(newsroom) == 3
    for row in attempts(newsroom):
        assert (row["outcome"], row["check_codes"], row["accepted"]) == ("error", '["interrupted"]', 0)
    assert [assignment(newsroom, id)["state"] for id in ids] == ["failed", "delivered"]
    assert close_interrupted(newsroom) == 0
