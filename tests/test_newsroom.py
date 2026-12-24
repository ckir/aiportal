import json
from collections import Counter
from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import UTC, datetime, time, timedelta

import pytest
from conftest import FROZEN_ENV

from aiportal import newsroom as newsroom_module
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
    run_once,
    settle,
    start_edition,
    unused_prompts,
)
from aiportal.gateway import GatewayUnreachable
from aiportal.newsroom_config import Prompt, load_newsroom_config, load_prompts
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


def check_invariants(db):
    """What must hold of the database whatever the newsroom was asked to do."""
    bad = {
        "a published matchup has fewer than two entries or two of one family": (
            "SELECT matchup.id FROM matchup LEFT JOIN entry ON entry.matchup_id = matchup.id"
            " WHERE matchup.state = 'published' GROUP BY matchup.id"
            " HAVING count(entry.id) < 2 OR count(DISTINCT entry.family) < count(entry.id)"
        ),
        "an entry was added after publication": (
            "SELECT entry.id FROM entry JOIN matchup ON matchup.id = entry.matchup_id"
            " WHERE matchup.state = 'published' AND entry.created_at > matchup.published_at"
        ),
        "a closed edition has an open matchup": (
            "SELECT matchup.id FROM matchup JOIN edition ON edition.id = matchup.edition_id"
            " WHERE edition.closed_at IS NOT NULL AND matchup.state = 'open'"
        ),
        "a closed edition has an unsettled assignment": (
            "SELECT assignment.id FROM assignment JOIN matchup ON matchup.id = assignment.matchup_id"
            " JOIN edition ON edition.id = matchup.edition_id"
            " WHERE edition.closed_at IS NOT NULL AND assignment.state IN ('pending', 'waiting')"
        ),
        "more than one edition is open": "SELECT count(*) FROM edition WHERE closed_at IS NULL HAVING count(*) > 1",
        "an answer attempt has no assignment": (
            "SELECT id FROM attempt WHERE purpose = 'answer' AND assignment_id IS NULL"
        ),
    }
    broken = [problem for problem, sql in bad.items() if db.execute(sql).fetchone() is not None]
    assert not broken, broken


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
        matchup_id = newsroom.db.execute(
            "INSERT INTO matchup (edition_id, kind, prompt_id, prompt_text, instructions, state, published_at)"
            " VALUES (?, 'prompt', ?, 'text', 'instructions', ?, ?)",
            (edition_id, prompt_id, state, published_at and to_db(published_at)),
        ).lastrowid
        if state != "open":
            newsroom.db.execute("UPDATE edition SET closed_at = ? WHERE id = ?", (to_db(START), edition_id))
        # A published matchup has two entries of different families.
        for slot, editor_id in enumerate(WRITERS[:2] if state == "published" else (), 1):
            assignment_id = add_assignment(newsroom, matchup_id, slot, editor_id, "delivered")
            newsroom.db.execute(
                "INSERT INTO entry (matchup_id, assignment_id, editor_id, family, text, routed_via, created_at)"
                " VALUES (?, ?, ?, ?, 'text', 'host/up', ?)",
                (matchup_id, assignment_id, editor_id, editor_id, to_db(published_at)),
            )
    return matchup_id


def add_assignment(newsroom, matchup_id, slot, editor_id, state):
    return newsroom.db.execute(
        "INSERT INTO assignment (matchup_id, slot, editor_id, family, state) VALUES (?, ?, ?, ?, ?)",
        (matchup_id, slot, editor_id, editor_id, state),
    ).lastrowid


def add_attempt(newsroom, editor_id, accepted):
    matchup_id = add_matchup(newsroom, newsroom.prompts[0].id, "returned")
    assignment_id = add_assignment(newsroom, matchup_id, 1, editor_id, "failed")
    newsroom.db.execute(
        "INSERT INTO attempt (assignment_id, editor_id, purpose, started_at, outcome, accepted)"
        " VALUES (?, ?, 'answer', ?, 'answered', ?)",
        (assignment_id, editor_id, to_db(START), accepted),
    )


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


def test_chief_is_offered_at_most_twenty_prompts(newsroom, g):
    bank = tuple(Prompt(f"p-{number}", f"Question {number:02}?") for number in range(1, 26))
    on_duty(g, CHIEF, *WRITERS[:2])
    chooses(g, CHIEF, WRITERS[:2])
    assert start_edition(replace(newsroom, prompts=bank)) is not None
    offered = json.loads(completions(g)[0].content)["messages"][1]["content"]
    assert [prompt.text for prompt in bank if prompt.text in offered] == [prompt.text for prompt in bank[:20]]


@pytest.mark.parametrize(("behaviour", "outcome"), [("hang", "timeout"), ("refuse", "refused")])
def test_chief_that_times_out_or_is_refused_falls_back(newsroom, g, behaviour, outcome):
    on_duty(g, CHIEF, *WRITERS[:2])
    getattr(g, behaviour)(CHIEF)
    edition_id = start_edition(newsroom)
    assert edition_id is not None
    assert one(newsroom, "SELECT planned_by FROM edition")["planned_by"] == "fallback"
    (attempt,) = attempts(newsroom, "chief")
    assert (attempt["outcome"], attempt["edition_id"]) == (outcome, edition_id)
    assert calls_used(newsroom) == 1


def test_chief_off_duty_goes_to_the_next_then_falls_back(newsroom, g):
    on_duty(g, SECOND_CHIEF, THIRD_CHIEF, *WRITERS[:2])
    chooses(g, SECOND_CHIEF, WRITERS[:2])
    first = start_edition(newsroom)
    assert first is not None
    assert one(newsroom, "SELECT planned_by FROM edition")["planned_by"] == SECOND_CHIEF
    assert len(completions(g)) == 1

    newsroom.clock.now += timedelta(days=1)
    settle(newsroom, first)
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


def test_unreachable_and_interrupted_attempts_do_not_change_the_order(newsroom, g):
    accepted, untried, unreachable, interrupted, running = WRITERS
    add_attempt(newsroom, accepted, 1)
    matchup_id = add_matchup(newsroom, newsroom.prompts[0].id, "returned")
    for slot, (editor_id, outcome, codes) in enumerate(
        (
            (accepted, "unreachable", None),
            (unreachable, "unreachable", None),
            (interrupted, "error", '["interrupted"]'),
            (running, None, None),
        ),
        1,
    ):
        assignment_id = add_assignment(newsroom, matchup_id, slot, editor_id, "failed")
        newsroom.db.execute(
            "INSERT INTO attempt (assignment_id, editor_id, purpose, started_at, outcome, check_codes, accepted)"
            " VALUES (?, ?, 'answer', ?, ?, ?, 0)",
            (assignment_id, editor_id, to_db(START), outcome, codes),
        )
    on_duty(g, *WRITERS)
    # The last four keep the roster order: none of them has an attempt that reached a model.
    roster_order = [editor.id for editor in newsroom.roster.editors if editor.id in WRITERS[1:]]
    assert [editor.id for editor in eligible_editors(newsroom)] == [accepted, *roster_order]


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
    assert all(earlier != later for earlier, later in zip(ran, ran[1:])), ran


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
    all_answer(g, *four)
    chooses(g, CHIEF, four)

    def behave(request):
        # The chief is also one of the four writers: what it says depends on what it is asked.
        if json.loads(request.content)["messages"][0]["content"] == ANSWER_INSTRUCTIONS:
            answers(g, CHIEF)

    g.on_request(CHIEF, behave)
    result = run_once(newsroom)
    edition = one(newsroom, "SELECT * FROM edition")
    assert result == {"edition": edition["id"], "matchup": "published", "calls": 5, "note": None}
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


def test_two_entries_of_one_family_are_not_published(newsroom, g):
    first, second = started(newsroom, g)
    edition_id = one(newsroom, "SELECT id FROM edition")["id"]
    # Made by hand: a standby is never of a live family, so `commission` cannot reach this.
    newsroom.db.execute("UPDATE assignment SET family = 'GLM', state = 'delivered'")
    for assignment_id, editor_id in zip((first, second), WRITERS):
        newsroom.db.execute(
            "INSERT INTO entry (matchup_id, assignment_id, editor_id, family, text, routed_via, created_at)"
            " VALUES (?, ?, ?, 'GLM', 'text', 'host/up', ?)",
            (matchup(newsroom)["id"], assignment_id, editor_id, to_db(START)),
        )
    assert settle(newsroom, edition_id) == "open"
    assert (matchup(newsroom)["state"], matchup(newsroom)["published_at"]) == ("open", None)
    past_deadline(newsroom)
    assert settle(newsroom, edition_id) == "returned"
    assert (matchup(newsroom)["state"], matchup(newsroom)["published_at"]) == ("returned", None)
    assert len(rows(newsroom, "SELECT * FROM entry")) == 2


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
    assert run_once(newsroom) == {"edition": None, "matchup": None, "calls": 0, "note": None}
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
    assert run_once(newsroom) == {"edition": None, "matchup": None, "calls": 0, "note": None}
    assert len(g.requests) == sent


def test_nothing_starts_before_the_hour(newsroom, g):
    ready(newsroom, g, *WRITERS[:2])
    newsroom.clock.now = datetime(2026, 12, 25, 3, 59, tzinfo=UTC)
    assert run_once(newsroom) == {"edition": None, "matchup": None, "calls": 0, "note": None}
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
    chooses(g, CHIEF, WRITERS[:4])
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
    # The chief's two, the closing of interrupted calls, the waiting slots, two a writer, the settling.
    assert total == 13
    for number in range(1, total + 1):
        for when in ("before", "after"):
            target = (number, when)
            fire_twice(f"{number}-{when}")


def test_fixture_invariants_catch_a_bad_database(newsroom):
    matchup_id = add_matchup(newsroom, newsroom.prompts[0].id, "returned")
    newsroom.db.execute("UPDATE matchup SET state = 'published', published_at = ?", (to_db(START),))
    newsroom.db.execute("UPDATE edition SET closed_at = ?", (to_db(START),))
    for slot, editor_id in enumerate(WRITERS[:2], 1):
        assignment_id = newsroom.db.execute(
            "INSERT INTO assignment (matchup_id, slot, editor_id, family, state)"
            " VALUES (?, ?, ?, 'GLM', 'delivered')",
            (matchup_id, slot, editor_id),
        ).lastrowid
        newsroom.db.execute(
            "INSERT INTO entry (matchup_id, assignment_id, editor_id, family, text, routed_via, created_at)"
            " VALUES (?, ?, ?, 'GLM', 'text', 'host/up', ?)",
            (matchup_id, assignment_id, editor_id, to_db(START)),
        )
    with pytest.raises(AssertionError, match="two of one family"):
        check_invariants(newsroom.db)
    # Mended, so that the fixture's own check passes.
    newsroom.db.execute("UPDATE entry SET family = editor_id")


def test_closed_gateway_stops_the_loop_without_spending_the_cap(newsroom, g):
    on_duty(g, CHIEF, *WRITERS[:2])
    chooses(g, CHIEF, WRITERS[:2])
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
