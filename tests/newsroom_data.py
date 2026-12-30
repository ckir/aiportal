"""The clock, the constants and the plain helpers of the newsroom's tests."""

import json
import re
from datetime import UTC, datetime, timedelta

import httpx

from aiportal.db import to_db, transaction
from aiportal.newsroom import ANSWER_INSTRUCTIONS, start_edition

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


# Each problem with the query that finds a row showing it.
INVARIANTS = {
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
    "a published matchup has no salt": (
        "SELECT id FROM matchup WHERE state = 'published' AND (range_v4_bits IS NULL OR (range_salt IS NULL AND NOT ("
        # Erased: voting is over, and no reaction still has a number. Without a time no erasure is expected.
        " coalesce(voting_closes_at <= :now, 0)"
        " AND NOT EXISTS (SELECT 1 FROM reaction WHERE matchup_id = matchup.id AND reader_id IS NOT NULL))))"
    ),
    "a published interview has an answer without text": (
        "SELECT interview.id FROM interview JOIN interview_answer ON interview_answer.interview_id = interview.id"
        " WHERE interview.state = 'published' AND interview_answer.text IS NULL"
    ),
    "an interview that is not published has a suggestion": (
        "SELECT question_suggestion.id FROM question_suggestion"
        " JOIN interview ON interview.id = question_suggestion.interview_id WHERE interview.state != 'published'"
    ),
    "an interview attempt has an assignment or an edition": (
        "SELECT id FROM attempt WHERE purpose = 'interview'"
        " AND (assignment_id IS NOT NULL OR edition_id IS NOT NULL)"
    ),
    "a portrait attempt has an assignment, an edition or an interview": (
        "SELECT id FROM attempt WHERE purpose IN ('portrait', 'painting')"
        " AND (assignment_id IS NOT NULL OR edition_id IS NOT NULL OR interview_id IS NOT NULL)"
    ),
    "an interview has used more calls than it has attempts": (
        "SELECT id FROM interview WHERE calls_used >"
        " (SELECT count(*) FROM attempt WHERE attempt.interview_id = interview.id)"
    ),
}


def check_invariants(db, now=None):
    """What must hold of the database whatever the newsroom was asked to do; `now` where duels may be erased."""
    values = {"now": now and to_db(now)}
    broken = [problem for problem, sql in INVARIANTS.items() if db.execute(sql, values).fetchone() is not None]
    assert not broken, broken


def on_duty(g, *ids):
    g.set_models([{"id": id, "execution_status": "ready"} for id in ids])


def rows(newsroom, sql, *values):
    return newsroom.db.execute(sql, values).fetchall()


def one(newsroom, sql, *values):
    (row,) = rows(newsroom, sql, *values)
    return row


def answers(g, editor_id, text=GOOD, **extra):
    g.answer(editor_id, text, routed_via=f"host/up/{editor_id}", **extra)


def suggests(g, chief_id, *suggest, text=GOOD):
    """The chief may also be a writer of the edition: what it says depends on what it is asked."""

    def behave(request):
        writes = json.loads(request.content)["messages"][0]["content"] == ANSWER_INSTRUCTIONS
        answers(g, chief_id, text if writes else json.dumps({"suggest": suggest}))

    answers(g, chief_id)
    g.on_request(chief_id, behave)


def started(newsroom, g, *ids):
    """An edition with the given writers, no chief among them; its assignment ids by slot."""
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
        if state == "published":
            newsroom.db.execute(
                "UPDATE matchup SET range_salt = ?, range_v4_bits = 24 WHERE id = ?", ("s" * 32, matchup_id)
            )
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


def add_published(newsroom, *editor_ids):
    """A closed edition whose published matchup holds an entry of each of these editors."""
    number = one(newsroom, "SELECT count(*) AS n FROM edition")["n"]
    at = to_db(START)
    with transaction(newsroom.db):
        edition_id = newsroom.db.execute(
            "INSERT INTO edition (day, started_at, deadline_at, closed_at, planned_by) VALUES (?, ?, ?, ?, 'rotation')",
            (f"2025-01-{number + 1:02}", at, at, at),
        ).lastrowid
        matchup_id = newsroom.db.execute(
            "INSERT INTO matchup (edition_id, kind, prompt_id, prompt_text, instructions, state, published_at,"
            " range_salt, range_v4_bits) VALUES (?, 'prompt', 'p', 'text', 'instructions', 'published', ?, 's', 24)",
            (edition_id, at),
        ).lastrowid
        for slot, editor_id in enumerate(editor_ids, 1):
            assignment_id = add_assignment(newsroom, matchup_id, slot, editor_id, "delivered")
            newsroom.db.execute(
                "INSERT INTO entry (matchup_id, assignment_id, editor_id, family, text, routed_via, created_at)"
                " VALUES (?, ?, ?, ?, 'text', 'host/up', ?)",
                (matchup_id, assignment_id, editor_id, editor_id, at),
            )
    return matchup_id


def add_attempt(newsroom, editor_id, accepted):
    matchup_id = add_matchup(newsroom, newsroom.prompts[0].id, "returned")
    assignment_id = add_assignment(newsroom, matchup_id, 1, editor_id, "failed")
    newsroom.db.execute(
        "INSERT INTO attempt (assignment_id, editor_id, purpose, started_at, outcome, accepted)"
        " VALUES (?, ?, 'answer', ?, 'answered', ?)",
        (assignment_id, editor_id, to_db(START), accepted),
    )


def numbered_lines(request):
    """The numbered English sentences of a request to a translator."""
    content = json.loads(request.content)["messages"][0]["content"]
    return [(int(number), line) for number, line in re.findall(r"^\[(\d+)\] (.*)$", content, re.MULTILINE)]


def greek(line):
    """A Greek line that passes the checks: as many words as the English one."""
    return " ".join(["λέξη"] * len(line.split()))


def translated(upstream_id, line=greek, *, finish_reason="stop"):
    """A translator's streamed answer: `line` makes each Greek line out of its English one."""

    def behave(request):
        text = "\n".join(f"[{number}] {line(english)}" for number, english in numbered_lines(request))
        chunk = {"choices": [{"index": 0, "delta": {"content": text}, "finish_reason": finish_reason}]}
        body = f"data: {json.dumps(chunk, ensure_ascii=False)}\n\ndata: [DONE]\n\n".encode()
        headers = {"Content-Type": "text/event-stream", "X-Routed-Via": f"host/{upstream_id}"}
        return httpx.Response(200, headers=headers, content=iter([body]))

    return behave


def refusing(clock, seconds=None):
    """A 429 that names a time `seconds` from when it is asked, or no time."""

    def behave(request):
        retry_at_ms = None
        if seconds is not None:
            retry_at_ms = int((clock.now + timedelta(seconds=seconds)).timestamp() * 1000)
        return httpx.Response(429, json={"error": {"retryAtMs": retry_at_ms}})

    return behave


def in_turn(g, model_id, *behaviours):
    """One behaviour for each call of the model; the last one stays."""
    left = list(behaviours)
    g._behaviours[model_id] = lambda request: (left.pop(0) if len(left) > 1 else left[0])(request)
