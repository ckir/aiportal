import base64
import io
import json
import logging
import random
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, time, timedelta

import httpx
import pytest
from conftest import FROZEN_ENV
from newsroom_data import (
    WRITERS,
    Clock,
    answers,
    check_invariants,
    completions,
    on_duty,
    one,
    rows,
)
from PIL import Image, ImageDraw
from space_standin import SPACE, TOKEN, StandInSpace

from aiportal import paintings, pictures, translations
from aiportal.db import open_db, to_db
from aiportal.interview import start_interview
from aiportal.interview_config import load_interview_config
from aiportal.newsroom import Newsroom, run_once
from aiportal.newsroom_config import load_newsroom_config, load_prompts
from aiportal.portrait_config import Painter, load_portrait_config
from aiportal.portrait_words import SHORT_QUESTION
from aiportal.portraits import (
    Failed,
    Made,
    Unreached,
    pictures_work,
    remake,
    repaint,
    words_to_paint,
    work_backup,
    work_portrait,
)
from aiportal.roster import Roster
from aiportal.settings import SettingsError, load_settings
from aiportal.space import SpaceClient

# Three writers, in roster order.
A, B, C = WRITERS[:3]
MARKS = {A: "amber", B: "birch", C: "cedar"}


def picture():
    """Random coloured blocks: a picture that passes."""
    rng = random.Random(1)
    image = Image.new("RGB", (512, 512))
    draw = ImageDraw.Draw(image)
    for x in range(0, 512, 32):
        for y in range(0, 512, 32):
            draw.rectangle((x, y, x + 31, y + 31), fill=tuple(rng.randrange(256) for _ in range(3)))
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def black():
    out = io.BytesIO()
    Image.new("RGB", (512, 512)).save(out, "PNG")
    return out.getvalue()


PICTURE = picture()


def words(mark="plain", age="sixty-one"):
    """Words that pass; those of two marks are no copies of each other."""
    return f"I am {age}. My mark is {mark}. " + " ".join(f"{mark}{number}" for number in range(60))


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
            portraits=load_portrait_config(settings.portrait_file),
        )
        check_invariants(db)


def painter(newsroom, name=None):
    return newsroom.portraits.painter(name)


def paints(g, newsroom, data=PICTURE, **extra):
    g.paint(painter(newsroom).id, data, **extra)


def ready_to_paint(newsroom, g, *ids):
    on_duty(g, *ids)
    for id in ids:
        answers(g, id, words(MARKS.get(id, "plain")))
    paints(g, newsroom)


def painter_fails(g, newsroom, status=502):
    g._behaviours[painter(newsroom).id] = lambda request: httpx.Response(status, text="private gateway text")


def no_edition_today(newsroom):
    day = newsroom.clock.now.astimezone(newsroom.config.timezone).date().isoformat()
    at = to_db(newsroom.clock.now)
    newsroom.db.execute(
        "INSERT OR IGNORE INTO edition (day, started_at, deadline_at, planned_by, closed_at)"
        " VALUES (?, ?, ?, 'fallback', ?)",
        (day, at, at, at),
    )


def add_portrait(newsroom, editor_id, state, text=None, *, changed=0, name=None):
    """A stored portrait; `changed` is how many minutes after the clock's time its state last changed."""
    at = to_db(newsroom.clock.now + timedelta(minutes=changed))
    painted = state != "words"
    return newsroom.db.execute(
        "INSERT INTO portrait (editor_id, display_name, maker, family, state, words, routed_via, words_at,"
        " painter, picture, small, painted_at, made_by, changed_at)"
        " VALUES (?, ?, 'a maker', 'a family', ?, ?, 'host/up', ?, ?, ?, ?, ?, 'timer', ?)",
        (
            editor_id,
            name or editor_id,
            state,
            text or words(),
            at,
            "flux-2-dev" if painted else None,
            b"full" if painted else None,
            b"small" if painted else None,
            at if painted else None,
            at,
        ),
    ).lastrowid


def everybody_has_one(newsroom, **states):
    for editor in newsroom.roster.editors:
        add_portrait(newsroom, editor.id, states.get(editor.id, "public"))


def portraits(newsroom):
    return rows(newsroom, "SELECT * FROM portrait ORDER BY id")


def states(newsroom):
    return [(row["id"], row["state"]) for row in portraits(newsroom)]


def failures(newsroom):
    return [
        (row["editor_id"], row["day"], row["step"], row["reason"], row["made_by"])
        for row in rows(newsroom, "SELECT * FROM portrait_failure ORDER BY id")
    ]


def asked(g):
    """The models and painters called, in order."""
    return [json.loads(request.content)["model"] for request in completions(g)]


def question_to(g, model_id):
    bodies = [json.loads(request.content) for request in completions(g)]
    return next(body["messages"][0]["content"] for body in bodies if body["model"] == model_id)


def questions_to(g, model_id):
    bodies = [json.loads(request.content) for request in completions(g)]
    return [body["messages"][0]["content"] for body in bodies if body["model"] == model_id]


def prompts_painted(g):
    return [json.loads(r.content)["prompt"] for r in completions(g) if r.url.path == "/v1/images/generations"]


def test_a_missing_portrait_is_made_and_public(newsroom, g):
    ready_to_paint(newsroom, g, A)

    assert work_portrait(newsroom) == "made"

    row = one(newsroom, "SELECT * FROM portrait")
    editor = newsroom.roster.get(A)
    assert (row["editor_id"], row["state"], row["words"]) == (A, "public", words(MARKS[A]))
    assert (row["painter"], row["made_by"], row["routed_via"]) == ("flux-2-klein-9b", "timer", f"host/up/{A}")
    assert (row["display_name"], row["maker"], row["family"]) == (editor.display_name, editor.maker, editor.family)
    assert Image.open(io.BytesIO(row["picture"])).size == (512, 512)
    assert Image.open(io.BytesIO(row["small"])).size == (192, 192)
    assert row["words_at"] == row["painted_at"] == row["changed_at"] == to_db(newsroom.clock.now)
    assert [
        (a["purpose"], a["editor_id"], a["outcome"], a["accepted"], a["check_codes"])
        for a in rows(newsroom, "SELECT * FROM attempt ORDER BY id")
    ] == [("portrait", A, "answered", 1, "[]"), ("painting", A, "answered", 1, "[]")]
    assert asked(g) == [A, painter(newsroom).id]
    assert prompts_painted(g)[0].endswith(words(MARKS[A]))
    assert failures(newsroom) == []


def test_one_portrait_in_a_firing_in_roster_order(newsroom, g):
    ready_to_paint(newsroom, g, C, B, A)
    for count, id in enumerate((A, B, C), 1):
        assert work_portrait(newsroom) == "made"
        assert [row["editor_id"] for row in portraits(newsroom)] == [A, B, C][:count]
        assert asked(g)[-2:] == [id, painter(newsroom).id]
    assert work_portrait(newsroom) is None
    assert len(completions(g)) == 6


def test_a_model_kept_out_of_interviews_is_painted(newsroom, g):
    editors = tuple(replace(e, interviews=False) if e.id == A else e for e in newsroom.roster.editors)
    kept_out = replace(newsroom, roster=Roster(editors))
    ready_to_paint(kept_out, g, A)
    assert work_portrait(kept_out) == "made"
    assert one(newsroom, "SELECT editor_id FROM portrait")["editor_id"] == A


def test_no_request_when_nothing_is_missing(newsroom, g):
    everybody_has_one(newsroom)
    assert work_portrait(newsroom) is None
    assert g.requests == []


@pytest.mark.parametrize("case", ["before_the_hour", "edition_open", "switched_off", "not_configured"])
def test_nothing_before_the_hour_while_an_edition_is_open_or_switched_off(newsroom, g, case):
    ready_to_paint(newsroom, g, A)
    if case == "before_the_hour":
        newsroom.clock.now = datetime(2026, 12, 25, 3, 59, tzinfo=UTC)
    elif case == "edition_open":
        at = to_db(newsroom.clock.now)
        newsroom.db.execute(
            "INSERT INTO edition (day, started_at, deadline_at, planned_by) VALUES ('2026-12-24', ?, ?, 'fallback')",
            (at, at),
        )
    elif case == "switched_off":
        newsroom = replace(newsroom, portraits=replace(newsroom.portraits, portraits_enabled=False))
    else:
        newsroom = replace(newsroom, portraits=None)
    assert work_portrait(newsroom) is None
    assert g.requests == []


def test_the_words_of_others_are_shown_without_names(newsroom, g):
    add_portrait(newsroom, C, "withdrawn", words("zircon"))
    add_portrait(newsroom, "gone-model", "replaced", words("topaz"))
    ready_to_paint(newsroom, g, A, B)
    assert work_portrait(newsroom) == "made"
    assert work_portrait(newsroom) == "made"

    question = question_to(g, B)
    assert "> " + words(MARKS[A]) in question
    assert A not in question and newsroom.roster.get(A).display_name not in question
    assert "zircon" not in question and "topaz" not in question
    assert MARKS[A] not in question_to(g, A)


@pytest.mark.parametrize(("code", "text", "routed_via"), [
    ("too_short", "I am sixty-one. Short.", f"host/up/{A}"),
    ("young", words(age="sixteen"), f"host/up/{A}"),
    ("wrong_author", words(), "host/up/somebody-else"),
    ("names_a_model", words("DeepSeek"), f"host/up/{A}"),
])
def test_bad_words_are_noted_and_the_painter_is_not_called(newsroom, g, code, text, routed_via):
    ready_to_paint(newsroom, g, A)
    g.answer(A, text, routed_via=routed_via)

    assert work_portrait(newsroom) == "failed"

    ((editor_id, day, step, reason, made_by),) = failures(newsroom)
    assert (editor_id, day, step, made_by) == (A, "2026-12-25", "words", "timer")
    assert code in reason
    assert portraits(newsroom) == []
    attempt = one(newsroom, "SELECT * FROM attempt")
    assert (attempt["purpose"], attempt["accepted"]) == ("portrait", 0)
    assert code in json.loads(attempt["check_codes"])
    assert asked(g) == [A]


def test_a_copy_of_anothers_portrait_is_not_painted_and_asked_again_the_next_day(newsroom, g):
    ready_to_paint(newsroom, g, A, B)
    answers(g, B, words(MARKS[A]))

    assert work_portrait(newsroom) == "made"
    assert work_portrait(newsroom) == "failed"

    assert failures(newsroom) == [(B, "2026-12-25", "words", "copied", "timer")]
    assert [row["editor_id"] for row in rows(newsroom, "SELECT editor_id FROM portrait")] == [A]
    assert asked(g).count(painter(newsroom).id) == 1
    newsroom.clock.now += timedelta(days=1)
    no_edition_today(newsroom)
    answers(g, B, words(MARKS[B]))
    assert work_portrait(newsroom) == "made"


def refuse_b(newsroom, g, *days):
    """B's words on each of these mornings, None for an error of its host; the timer's outcome of each."""
    outcomes = []
    for text in days:
        if text is None:
            g.server_error(B)
        else:
            answers(g, B, text)
        outcomes.append(work_portrait(newsroom))
        newsroom.clock.now += timedelta(days=1)
        no_edition_today(newsroom)
    return outcomes


def test_after_two_refused_descriptions_a_model_is_asked_the_short_question(newsroom, g):
    add_portrait(newsroom, A, "public", words(MARKS[A]))
    ready_to_paint(newsroom, g, B)
    copy = words(MARKS[A])
    assert refuse_b(newsroom, g, copy, copy, copy) == ["failed"] * 3

    first, second, third = questions_to(g, B)
    assert "> " + copy in first and first == second
    assert third == SHORT_QUESTION
    # The short question quotes nobody, and a copy is refused as before.
    assert [row[3] for row in failures(newsroom)] == ["copied"] * 3
    answers(g, B, words(MARKS[B]))
    assert work_portrait(newsroom) == "made"
    assert questions_to(g, B)[-1] == SHORT_QUESTION
    # Words that passed end the row of refusals.
    remake(newsroom, newsroom.roster.get(B), painter(newsroom), "command")
    assert questions_to(g, B)[-1] == first


def test_an_error_of_the_host_or_another_author_does_not_shorten_the_question(newsroom, g):
    add_portrait(newsroom, A, "public", words(MARKS[A]))
    ready_to_paint(newsroom, g, B)
    copy = words(MARKS[A])
    assert refuse_b(newsroom, g, copy, None, None) == ["failed"] * 3
    g.answer(B, words(MARKS[B]), routed_via="host/up/somebody-else")
    assert work_portrait(newsroom) == "failed"
    newsroom.clock.now += timedelta(days=1)
    no_edition_today(newsroom)
    answers(g, B, copy)
    assert work_portrait(newsroom) == "failed"
    assert SHORT_QUESTION not in questions_to(g, B)
    # Nor do they end the row: the two copies stand on either side of them.
    newsroom.clock.now += timedelta(days=1)
    no_edition_today(newsroom)
    assert work_portrait(newsroom) == "failed"
    assert questions_to(g, B)[-1] == SHORT_QUESTION


def test_any_refusal_of_the_words_counts_not_only_a_copy(newsroom, g):
    ready_to_paint(newsroom, g, A, B)
    add_portrait(newsroom, A, "public", words(MARKS[A]))
    assert refuse_b(newsroom, g, "I am sixty-one. Short.", words(age="sixteen"), words(MARKS[B])) == [
        "failed", "failed", "made",
    ]
    assert questions_to(g, B)[-1] == SHORT_QUESTION
    assert questions_to(g, B).count(SHORT_QUESTION) == 1


def other_work(newsroom, purpose, accepted):
    newsroom.db.execute(
        "INSERT INTO attempt (editor_id, purpose, started_at, outcome, check_codes, accepted)"
        " VALUES (?, ?, ?, 'answered', ?, ?)",
        (B, purpose, to_db(newsroom.clock.now), "[]" if accepted else '["too_short"]', accepted),
    )


@pytest.mark.parametrize("purpose", ["interview", "painting"])
def test_the_models_other_work_has_no_part_in_the_portraits_question(newsroom, g, purpose):
    add_portrait(newsroom, A, "public", words(MARKS[A]))
    ready_to_paint(newsroom, g, B)
    copy = words(MARKS[A])
    for _ in range(2):
        other_work(newsroom, purpose, 0)
    refuse_b(newsroom, g, copy)
    assert SHORT_QUESTION not in questions_to(g, B)
    other_work(newsroom, purpose, 1)
    refuse_b(newsroom, g, copy, copy)
    assert SHORT_QUESTION not in questions_to(g, B)[:2]
    assert questions_to(g, B)[-1] == SHORT_QUESTION


def test_the_refusals_of_one_model_do_not_shorten_anothers_question(newsroom, g):
    add_portrait(newsroom, A, "public", words(MARKS[A]))
    ready_to_paint(newsroom, g, B)
    copy = words(MARKS[A])
    refuse_b(newsroom, g, copy, copy)
    answers(g, C, words(MARKS[C]))
    remake(newsroom, newsroom.roster.get(C), painter(newsroom), "command")
    assert questions_to(g, C)[-1] != SHORT_QUESTION


def test_a_remake_may_be_like_the_models_own_last_portrait(newsroom, g):
    add_portrait(newsroom, A, "public", words(MARKS[A]))
    ready_to_paint(newsroom, g, A)
    assert isinstance(remake(newsroom, newsroom.roster.get(A), painter(newsroom), "command"), Made)


def test_blank_lines_around_the_words_are_not_kept(newsroom, g):
    ready_to_paint(newsroom, g, A)
    answers(g, A, "\n\n" + words(MARKS[A]) + "\n ")
    assert work_portrait(newsroom) == "made"
    assert one(newsroom, "SELECT words FROM portrait")["words"] == words(MARKS[A])


def test_a_failed_model_waits_for_the_next_local_day_and_others_go_on(newsroom, g):
    newsroom = replace(newsroom, config=replace(newsroom.config, not_before=time(0, 0)))
    ready_to_paint(newsroom, g, A, B)
    g.refuse(A)

    assert work_portrait(newsroom) == "failed"
    assert failures(newsroom) == [(A, "2026-12-25", "words", "refused", "timer")]
    assert work_portrait(newsroom) == "made"
    assert one(newsroom, "SELECT editor_id FROM portrait")["editor_id"] == B

    newsroom.clock.now = datetime(2026, 12, 25, 21, 59, tzinfo=UTC)
    assert work_portrait(newsroom) is None
    assert asked(g).count(A) == 1
    newsroom.clock.now = datetime(2026, 12, 25, 22, 0, tzinfo=UTC)
    answers(g, A, words())
    assert work_portrait(newsroom) == "made"
    assert asked(g).count(A) == 2


def test_kept_words_are_painted_later_without_asking_again(newsroom, g):
    ready_to_paint(newsroom, g, A)
    painter_fails(g, newsroom)

    assert work_portrait(newsroom) == "failed"

    assert failures(newsroom) == [(A, "2026-12-25", "picture", "error 502", "timer")]
    kept = one(newsroom, "SELECT * FROM portrait")
    assert (kept["state"], kept["words"], kept["painter"]) == ("words", words(MARKS[A]), None)

    newsroom.clock.now += timedelta(days=1)
    on_duty(g)
    paints(g, newsroom)
    before = len(g.requests)
    assert work_portrait(newsroom) == "made"
    assert [request.url.path for request in g.requests[before:]] == ["/v1/images/generations"]
    assert states(newsroom) == [(kept["id"], "public")]
    assert one(newsroom, "SELECT words_at FROM portrait")["words_at"] == kept["words_at"]


def test_after_three_failed_pictures_the_timer_asks_for_new_words(newsroom, g):
    ready_to_paint(newsroom, g, A)
    painter_fails(g, newsroom)
    assert work_portrait(newsroom) == "failed"
    # Failures of commands do not count towards the three.
    for _ in range(3):
        assert repaint(newsroom, A, painter(newsroom), "command") == Failed("picture", "error 502")
    for _ in range(2):
        newsroom.clock.now += timedelta(days=1)
        assert work_portrait(newsroom) == "failed"
    assert asked(g).count(A) == 1

    newsroom.clock.now += timedelta(days=1)
    answers(g, A, words("fresh"))
    paints(g, newsroom)
    assert work_portrait(newsroom) == "made"
    assert asked(g).count(A) == 2
    assert [(row["state"], row["words"]) for row in portraits(newsroom)] == [("public", words("fresh"))]


def test_new_words_have_three_tries_of_their_own(newsroom, g):
    ready_to_paint(newsroom, g, A)
    painter_fails(g, newsroom)
    for _ in range(3):
        assert work_portrait(newsroom) == "failed"
        newsroom.clock.now += timedelta(days=1)
    answers(g, A, words("fresh"))
    assert work_portrait(newsroom) == "failed"
    assert asked(g).count(A) == 2

    newsroom.clock.now += timedelta(days=1)
    paints(g, newsroom)
    assert work_portrait(newsroom) == "made"
    assert asked(g).count(A) == 2
    assert [(row["state"], row["words"]) for row in portraits(newsroom)] == [("public", words("fresh"))]


@pytest.mark.parametrize("way", ["timer", "remake", "repaint"])
def test_a_new_portrait_leaves_those_of_others_as_they_are(newsroom, g, way):
    others = [add_portrait(newsroom, A, "public", words(MARKS[A])), add_portrait(newsroom, C, "public", words(MARKS[C]))]
    if way != "timer":
        add_portrait(newsroom, B, "public", words(MARKS[B]))
    before = [tuple(row) for row in portraits(newsroom) if row["id"] in others]
    newsroom.clock.now += timedelta(hours=1)
    ready_to_paint(newsroom, g, B)

    if way == "timer":
        assert work_portrait(newsroom) == "made"
    elif way == "remake":
        assert isinstance(remake(newsroom, newsroom.roster.get(B), painter(newsroom), "command"), Made)
    else:
        assert isinstance(repaint(newsroom, B, painter(newsroom), "command"), Made)

    assert [tuple(row) for row in portraits(newsroom) if row["id"] in others] == before
    public = [row["editor_id"] for row in portraits(newsroom) if row["state"] == "public"]
    assert sorted(public) == sorted([A, B, C])


def test_a_repaint_takes_the_models_own_words_only(newsroom, g):
    add_portrait(newsroom, A, "public", words(MARKS[A]))
    # Each would be taken before A's own, were the model not asked for: kept words, and a later change.
    add_portrait(newsroom, B, "words", words(MARKS[B]), changed=5)
    add_portrait(newsroom, C, "public", words(MARKS[C]), changed=9)
    paints(g, newsroom)

    assert isinstance(repaint(newsroom, A, painter(newsroom), "command"), Made)

    (prompt,) = prompts_painted(g)
    assert words(MARKS[A]) in prompt
    (made,) = [row for row in portraits(newsroom) if row["editor_id"] == A and row["state"] == "public"]
    assert made["words"] == words(MARKS[A])
    newsroom.db.execute("DELETE FROM portrait WHERE editor_id = ?", (A,))
    with pytest.raises(ValueError, match="has no words to paint"):
        repaint(newsroom, A, painter(newsroom), "command")
    assert len(prompts_painted(g)) == 1


def test_a_remade_model_is_not_shown_its_own_portrait(newsroom, g):
    add_portrait(newsroom, A, "public", words("quartz"))
    add_portrait(newsroom, B, "public", words(MARKS[B]))
    ready_to_paint(newsroom, g, A)

    assert isinstance(remake(newsroom, newsroom.roster.get(A), painter(newsroom), "command"), Made)

    assert MARKS[B] in question_to(g, A) and "quartz" not in question_to(g, A)


@pytest.mark.parametrize("named", [{}, {"model": None}, {"model": ""}, {"model": 7}])
def test_a_picture_that_names_no_painter_is_refused(newsroom, g, named):
    ready_to_paint(newsroom, g, A)
    body = {"data": [{"b64_json": base64.b64encode(PICTURE).decode()}], **named}
    g._behaviours[painter(newsroom).id] = lambda request: httpx.Response(200, json=body)

    assert work_portrait(newsroom) == "failed"

    assert failures(newsroom) == [(A, "2026-12-25", "picture", "wrong_painter", "timer")]
    assert [row["state"] for row in portraits(newsroom)] == ["words"]


@pytest.mark.parametrize("case", ["list", "words", "picture"])
def test_a_gateway_that_is_not_reached_is_tried_at_the_next_firing(newsroom, g, case):
    ready_to_paint(newsroom, g, A)
    if case == "list":
        g.models_raw(503, "")
    else:
        g.disconnect(A if case == "words" else painter(newsroom).id)

    assert work_portrait(newsroom) == "unreached"

    assert failures(newsroom) == []
    assert [row["state"] for row in portraits(newsroom)] == (["words"] if case == "picture" else [])
    assert len(completions(g)) == {"list": 0, "words": 1, "picture": 2}[case]
    if case != "list":
        # A command is told the same, and notes nothing either.
        if case == "words":
            assert remake(newsroom, newsroom.roster.get(A), painter(newsroom), "command") == Unreached()
        else:
            assert repaint(newsroom, A, painter(newsroom), "command") == Unreached()
        assert failures(newsroom) == []
    ready_to_paint(newsroom, g, A)
    newsroom.clock.now += timedelta(minutes=15)
    assert work_portrait(newsroom) == "made"


@pytest.mark.parametrize("case", ["wrong_painter", "one_colour"])
def test_another_painter_or_a_black_picture_is_refused(newsroom, g, case):
    ready_to_paint(newsroom, g, A)
    if case == "wrong_painter":
        paints(g, newsroom, model="@cf/somebody/else")
    else:
        paints(g, newsroom, black())

    assert work_portrait(newsroom) == "failed"

    assert failures(newsroom) == [(A, "2026-12-25", "picture", case, "timer")]
    assert [row["state"] for row in portraits(newsroom)] == ["words"]
    attempt = one(newsroom, "SELECT * FROM attempt WHERE purpose = 'painting'")
    assert (attempt["accepted"], json.loads(attempt["check_codes"])) == (0, [case])


def test_a_portrait_withdrawn_or_replaced_is_never_the_timers(newsroom, g):
    everybody_has_one(newsroom, **{A: "withdrawn", B: "replaced"})
    ready_to_paint(newsroom, g, A, B)
    assert work_portrait(newsroom) is None
    assert g.requests == []


def test_without_pillow_nothing_is_asked(newsroom, g, monkeypatch):
    def missing():
        raise pictures.PictureToolMissing

    monkeypatch.setattr("aiportal.pictures.load", missing)
    ready_to_paint(newsroom, g, A)

    assert work_portrait(newsroom) == "failed"

    assert failures(newsroom) == [(A, "2026-12-25", "picture", "pillow_missing", "timer")]
    assert completions(g) == []
    assert remake(newsroom, newsroom.roster.get(A), painter(newsroom), "command") == Failed(
        "picture", "pillow_missing"
    )
    add_portrait(newsroom, B, "public")
    assert repaint(newsroom, B, painter(newsroom), "command") == Failed("picture", "pillow_missing")
    assert completions(g) == []


def test_a_remake_replaces_and_a_failed_one_changes_nothing(newsroom, g):
    ready_to_paint(newsroom, g, A)
    assert work_portrait(newsroom) == "made"
    editor = newsroom.roster.get(A)
    first = one(newsroom, "SELECT id FROM portrait")["id"]
    newsroom.clock.now += timedelta(minutes=1)
    answers(g, A, words("second"))

    made = remake(newsroom, editor, painter(newsroom, "flux-2-dev"), "command")
    assert made == Failed("picture", "error 404")  # that painter is not set up
    g.paint(painter(newsroom, "flux-2-dev").id, PICTURE)
    made = remake(newsroom, editor, painter(newsroom, "flux-2-dev"), "command")

    assert made.public
    assert states(newsroom) == [(first, "replaced"), (made.portrait_id, "public")]
    new = one(newsroom, "SELECT * FROM portrait WHERE id = ?", made.portrait_id)
    assert (new["words"], new["painter"], new["made_by"]) == (words("second"), "flux-2-dev", "command")

    before = states(newsroom)
    g.answer(A, "Too short.", routed_via=f"host/up/{A}")
    assert remake(newsroom, editor, painter(newsroom), "command").step == "words"
    g.refuse(A)
    assert remake(newsroom, editor, painter(newsroom), "command") == Failed("words", "refused")
    g.hang(A)
    assert remake(newsroom, editor, painter(newsroom), "command") == Failed("words", "timeout")
    assert states(newsroom) == before
    answers(g, A, words("third"))
    paints(g, newsroom, black())
    assert remake(newsroom, editor, painter(newsroom), "command") == Failed("picture", "one_colour")
    assert [s for s in states(newsroom) if s[1] != "words"] == before


def test_a_failed_command_does_not_change_the_timers_next_try(newsroom, g):
    ready_to_paint(newsroom, g, A)
    g.refuse(A)
    assert remake(newsroom, newsroom.roster.get(A), painter(newsroom), "command") == Failed("words", "refused")
    assert failures(newsroom) == [(A, "2026-12-25", "words", "refused", "command")]
    answers(g, A, words())
    assert work_portrait(newsroom) == "made"


@pytest.mark.parametrize("case", ["kept", "public", "last_changed"])
def test_repaint_uses_kept_then_public_then_last_changed_words(newsroom, g, case):
    # A model that is off the roster.
    def add(state, mark, changed):
        return add_portrait(newsroom, "gone-model", state, words(mark), changed=changed, name="Gone Model")

    if case == "kept":
        source = add("words", "kept", 0)
        add("public", "public", 1)
    elif case == "public":
        add("replaced", "older", 5)
        source = add("public", "public", 1)
    else:
        source = add("withdrawn", "latest", 5)
        add("replaced", "older", 1)
    ids = [row["id"] for row in portraits(newsroom)]
    paints(g, newsroom)
    newsroom.clock.now += timedelta(hours=1)

    made = repaint(newsroom, "gone-model", painter(newsroom), "command")

    mark = {"kept": "kept", "public": "public", "last_changed": "latest"}[case]
    assert made.public
    assert prompts_painted(g)[0].endswith(words(mark))
    new = one(newsroom, "SELECT * FROM portrait WHERE id = ?", made.portrait_id)
    assert (new["state"], new["words"], new["display_name"], new["maker"]) == (
        "public", words(mark), "Gone Model", "a maker"
    )
    assert (new["routed_via"], new["painter"], new["made_by"]) == ("host/up", "flux-2-klein-9b", "command")
    # Kept words become the portrait; another portrait's words are copied.
    assert made.portrait_id == source if case == "kept" else made.portrait_id not in ids
    assert [row["state"] for row in portraits(newsroom)].count("public") == 1
    assert asked(g) == [painter(newsroom).id]


def test_repaint_without_words_says_to_remake(newsroom, g):
    with pytest.raises(ValueError, match=f"^{A} has no words to paint; use portrait-remake$"):
        repaint(newsroom, A, painter(newsroom), "command")
    assert g.requests == []


@pytest.mark.parametrize("case", ["withdrawn", "another_restored", "restored_and_withdrawn"])
def test_a_withdrawal_during_painting_stands(newsroom, g, tmp_path, case):
    old = add_portrait(newsroom, A, "replaced")
    now = add_portrait(newsroom, A, "withdrawn" if case == "restored_and_withdrawn" else "public")

    def owner(request):
        with closing(sqlite3.connect(tmp_path / "data" / "aiportal.db", isolation_level=None)) as other:

            def turn(portrait_id, state):
                newsroom.clock.now += timedelta(minutes=1)
                other.execute(
                    "UPDATE portrait SET state = ?, changed_at = ? WHERE id = ?",
                    (state, to_db(newsroom.clock.now), portrait_id),
                )

            if case == "withdrawn":
                turn(now, "withdrawn")
            elif case == "another_restored":
                turn(now, "replaced")
                turn(old, "public")
            else:
                turn(now, "public")
                turn(now, "withdrawn")

    ready_to_paint(newsroom, g, A)
    g.on_request(painter(newsroom).id, owner)
    newsroom.clock.now += timedelta(minutes=1)

    made = remake(newsroom, newsroom.roster.get(A), painter(newsroom), "command")

    assert made == Made(made.portrait_id, public=False)
    new = one(newsroom, "SELECT * FROM portrait WHERE id = ?", made.portrait_id)
    assert (new["state"], new["words"]) == ("replaced", words(MARKS[A]))
    public = [row["id"] for row in portraits(newsroom) if row["state"] == "public"]
    assert public == ([old] if case == "another_restored" else [])


def test_a_remake_after_a_withdrawal_is_public(newsroom, g):
    old = add_portrait(newsroom, A, "withdrawn")
    ready_to_paint(newsroom, g, A)
    made = remake(newsroom, newsroom.roster.get(A), painter(newsroom), "command")
    assert made == Made(made.portrait_id, public=True)
    assert states(newsroom) == [(old, "withdrawn"), (made.portrait_id, "public")]


def test_a_killed_run_leaves_nothing_in_the_way(newsroom, g):
    def kill(request):
        raise KeyboardInterrupt

    no_edition_today(newsroom)
    ready_to_paint(newsroom, g, A)
    g.on_request(painter(newsroom).id, kill)
    with pytest.raises(KeyboardInterrupt):
        run_once(newsroom)

    g.on_request(painter(newsroom).id, lambda request: None)
    newsroom.clock.now += timedelta(minutes=15)
    assert run_once(newsroom)["portrait"] == "made"

    killed = rows(newsroom, "SELECT * FROM attempt WHERE purpose = 'painting' ORDER BY id")[0]
    assert (killed["outcome"], json.loads(killed["check_codes"])) == ("error", ["interrupted"])
    assert failures(newsroom) == []
    assert [row["state"] for row in portraits(newsroom)] == ["public"]
    assert asked(g).count(A) == 1


def test_no_call_is_made_inside_a_transaction(newsroom, g):
    inside = []

    def look(request):
        inside.append(newsroom.db.in_transaction)

    ready_to_paint(newsroom, g, A)
    g.on_request(A, look)
    g.on_request(painter(newsroom).id, look)
    assert work_portrait(newsroom) == "made"
    assert inside == [False, False]


def with_interview(newsroom):
    return replace(newsroom, interview=load_interview_config(load_settings(FROZEN_ENV).interview_file))


@pytest.mark.parametrize("caller", ["edition", "interview"])
def test_a_firing_that_called_a_model_makes_no_portrait(newsroom, g, caller):
    ready_to_paint(newsroom, g, A, B)
    if caller == "interview":
        newsroom = with_interview(newsroom)
        no_edition_today(newsroom)
    else:
        # Long enough for the matchup to publish: an open edition would hold the portrait up by itself.
        answers(g, A)
        answers(g, B)

    result = run_once(newsroom)

    assert result["matchup"] == ("published" if caller == "edition" else None)
    assert result["calls"] >= 1
    assert result["portrait"] is None
    assert list(result)[-1] == "painting"
    assert portraits(newsroom) == []
    assert painter(newsroom).id not in asked(g)


def test_an_interview_that_only_waits_does_not_hold_portraits_up(newsroom, g):
    newsroom = with_interview(newsroom)
    no_edition_today(newsroom)
    ready_to_paint(newsroom, g, A)
    start_interview(newsroom)
    newsroom.db.execute("UPDATE interview SET wait_until = ?", (to_db(newsroom.clock.now + timedelta(days=1)),))

    result = run_once(newsroom)

    assert result == {
        "edition": None, "matchup": None, "calls": 2, "note": None, "interview": "open", "portrait": "made",
        "translation": None, "painting": None,
    }


@pytest.mark.parametrize("note", [None, "too_few_editors"])
def test_a_portrait_that_fails_leaves_the_note_and_the_last_run(newsroom, g, note):
    if note is None:
        no_edition_today(newsroom)
    ready_to_paint(newsroom, g, A)
    painter_fails(g, newsroom)

    result = run_once(newsroom)

    assert (result["note"], result["portrait"], result["calls"]) == (note, "failed", 2)
    assert one(newsroom, "SELECT at FROM note WHERE kind = 'last_run'")["at"] == to_db(newsroom.clock.now)
    assert "private gateway text" not in str([tuple(r) for r in rows(newsroom, "SELECT * FROM portrait_failure")])


class _Before:
    """The newsroom's connection, with one thing done just before the first statement that holds `marker`."""

    def __init__(self, db, marker, act):
        self._db, self._marker, self._act = db, marker, act

    def execute(self, statement, *args):
        if self._act is not None and self._marker in statement:
            act, self._act = self._act, None
            act()
        return self._db.execute(statement, *args)

    def __getattr__(self, name):
        return getattr(self._db, name)


def turn(newsroom, portrait_id, state):
    """What the owner's command does to a portrait, a minute later."""
    newsroom.clock.now += timedelta(minutes=1)
    newsroom.db.execute(
        "UPDATE portrait SET state = ?, changed_at = ? WHERE id = ?", (state, to_db(newsroom.clock.now), portrait_id)
    )


def test_a_withdrawal_while_a_repaint_chooses_its_words_stands(newsroom, g):
    old = add_portrait(newsroom, A, "public")
    paints(g, newsroom)
    proxy = _Before(newsroom.db, "ORDER BY state = 'words'", lambda: turn(newsroom, old, "withdrawn"))

    made = repaint(replace(newsroom, db=proxy), A, painter(newsroom), "command")

    assert made == Made(made.portrait_id, public=False)
    assert "public" not in [state for _, state in states(newsroom)]


def test_a_withdrawal_during_a_repaint_stands(newsroom, g):
    old = add_portrait(newsroom, A, "public")
    paints(g, newsroom)
    g.on_request(painter(newsroom).id, lambda request: turn(newsroom, old, "withdrawn"))

    made = repaint(newsroom, A, painter(newsroom), "command")

    assert made == Made(made.portrait_id, public=False)
    assert states(newsroom) == [(old, "withdrawn"), (made.portrait_id, "replaced")]


def test_a_withdrawal_while_a_remake_asks_for_words_stands(newsroom, g):
    old = add_portrait(newsroom, A, "public")
    ready_to_paint(newsroom, g, A)
    g.on_request(A, lambda request: turn(newsroom, old, "withdrawn"))

    made = remake(newsroom, newsroom.roster.get(A), painter(newsroom), "command")

    assert made == Made(made.portrait_id, public=False)
    assert states(newsroom) == [(old, "withdrawn"), (made.portrait_id, "replaced")]


def without_pillow():
    raise pictures.PictureToolMissing


def test_repaint_looks_for_words_before_it_looks_at_pillow(newsroom, g, monkeypatch):
    monkeypatch.setattr("aiportal.pictures.load", without_pillow)
    with pytest.raises(ValueError, match=f"^{A} has no words to paint; use portrait-remake$"):
        repaint(newsroom, A, painter(newsroom), "command")
    assert failures(newsroom) == []


@pytest.mark.parametrize("step", ["words", "picture"])
def test_a_failure_belongs_to_the_day_the_try_began(newsroom, g, step):
    newsroom = replace(newsroom, config=replace(newsroom.config, not_before=time(0, 0)))
    ready_to_paint(newsroom, g, A)
    newsroom.clock.now = datetime(2026, 12, 25, 21, 59, tzinfo=UTC)  # 23:59 in Athens
    refused = datetime(2026, 12, 25, 22, 1, tzinfo=UTC)

    def midnight_passes(request):
        newsroom.clock.now = refused

    called = A if step == "words" else painter(newsroom).id
    g.refuse(called)
    g.on_request(called, midnight_passes)

    assert work_portrait(newsroom) == "failed"

    assert failures(newsroom) == [(A, "2026-12-25", step, "refused", "timer")]
    assert one(newsroom, "SELECT at FROM portrait_failure")["at"] == to_db(refused)
    g.on_request(called, lambda request: None)
    ready_to_paint(newsroom, g, A)
    assert work_portrait(newsroom) == "made"


def test_days_without_pillow_do_not_give_kept_words_up(newsroom, g, monkeypatch):
    add_portrait(newsroom, A, "words", words("kept"))
    ready_to_paint(newsroom, g, A)
    with monkeypatch.context() as patch:
        patch.setattr("aiportal.pictures.load", without_pillow)
        for _ in range(3):
            assert work_portrait(newsroom) == "failed"
            newsroom.clock.now += timedelta(days=1)

    assert work_portrait(newsroom) == "made"

    assert asked(g) == [painter(newsroom).id]
    assert [(row["state"], row["words"]) for row in portraits(newsroom)] == [("public", words("kept"))]


def test_pillow_lost_after_the_painting_is_a_failure_and_keeps_the_words(newsroom, g, monkeypatch):
    def lost(data):
        raise pictures.PictureToolMissing

    monkeypatch.setattr("aiportal.pictures.prepare", lost)
    ready_to_paint(newsroom, g, A)

    assert work_portrait(newsroom) == "failed"

    assert failures(newsroom) == [(A, "2026-12-25", "picture", "pillow_missing", "timer")]
    assert [(row["state"], row["words"]) for row in portraits(newsroom)] == [("words", words(MARKS[A]))]


def cannot_be_asked(newsroom, *ids):
    """The newsroom with no upstream id known for these models."""
    editors = tuple(replace(e, upstream_ids=()) if e.id in ids else e for e in newsroom.roster.editors)
    return replace(newsroom, roster=Roster(editors))


def test_the_timer_asks_no_words_of_a_model_without_an_upstream_id(newsroom, g):
    ready_to_paint(newsroom, g, A, B)

    assert work_portrait(cannot_be_asked(newsroom, A)) == "made"

    assert asked(g) == [B, painter(newsroom).id]
    assert failures(newsroom) == []


def test_nothing_is_asked_when_no_missing_model_can_be_asked(newsroom, g):
    ready_to_paint(newsroom, g, A)
    everyone = [editor.id for editor in newsroom.roster.editors]
    assert work_portrait(cannot_be_asked(newsroom, *everyone)) is None
    assert g.requests == []


def test_kept_words_of_a_model_without_an_upstream_id_are_painted(newsroom, g):
    add_portrait(newsroom, A, "words")
    paints(g, newsroom)

    assert work_portrait(cannot_be_asked(newsroom, A)) == "made"

    assert asked(g) == [painter(newsroom).id]


def test_a_run_without_pillow_finishes_as_one_without_portraits(newsroom, g, monkeypatch):
    no_edition_today(newsroom)
    ready_to_paint(newsroom, g, A)
    without = run_once(replace(newsroom, portraits=None))
    newsroom.clock.now += timedelta(minutes=15)
    monkeypatch.setattr("aiportal.pictures.load", without_pillow)

    result = run_once(newsroom)

    assert result == {**without, "portrait": "failed"}
    assert one(newsroom, "SELECT at FROM note WHERE kind = 'last_run'")["at"] == to_db(newsroom.clock.now)


# The backup: a painter on the owner's Space, from the second day the usual one fails.
SPACE_PAINTERS = (
    Painter("space-flux-2-klein-4b", "flux-2-klein-4b", SPACE, "flux-2-klein-4b"),
    Painter("space-z-image-turbo", "z-image-turbo", SPACE, "z-image-turbo"),
)
ROUTE = "huggingface/ckir/portrait-painter/flux-2-klein-4b"


class _Opener:
    """What the timer opens the Space's client with: it counts, and keeps the clients to see them closed."""

    def __init__(self, standin, fails=None):
        self._standin, self._fails = standin, fails
        self.calls, self.clients = [], []

    def __call__(self, space):
        self.calls.append(space)
        if self._fails is not None:
            raise self._fails
        self.clients.append(SpaceClient(space, TOKEN, transport=self._standin.transport))
        return self.clients[-1]


@pytest.fixture
def standin():
    space = StandInSpace()
    space.paint(PICTURE)
    return space


def backed(newsroom, standin, fails=None):
    """The newsroom with the Space's two painters after the others, and a way to the stand-in."""
    config = replace(newsroom.portraits, painters=newsroom.portraits.painters + SPACE_PAINTERS)
    return replace(newsroom, portraits=config, open_space=_Opener(standin, fails))


def next_day(newsroom):
    newsroom.clock.now += timedelta(days=1)
    no_edition_today(newsroom)


def fire(newsroom):
    newsroom.clock.now += timedelta(minutes=15)
    return run_once(newsroom)["portrait"]


def add_failure(newsroom, editor_id, reason="error 502", *, days_ago=0, minutes=0, step="picture", made_by="timer"):
    at = newsroom.clock.now - timedelta(days=days_ago) + timedelta(minutes=minutes)
    newsroom.db.execute(
        "INSERT INTO portrait_failure (editor_id, day, at, step, reason, made_by) VALUES (?, ?, ?, ?, ?, ?)",
        (editor_id, at.astimezone(newsroom.config.timezone).date().isoformat(), to_db(at), step, reason, made_by),
    )


def due_for_the_backup(newsroom, editor_id=A):
    """Kept words that the usual painter failed yesterday and today; the id of their row."""
    kept = add_portrait(newsroom, editor_id, "words", words(MARKS.get(editor_id, "plain")))
    add_failure(newsroom, editor_id, days_ago=1)
    add_failure(newsroom, editor_id)
    return kept


def backup_failures(newsroom):
    return [failure for failure in failures(newsroom) if failure[3].startswith("backup: ")]


def painted_on_the_space(standin):
    """What the Space was asked to paint: the words and the painter of each call."""
    calls = [request for request, step in zip(standin.requests, standin.asked(), strict=True) if step == "call"]
    return [tuple(json.loads(request.content)["data"][:2]) for request in calls]


def lost(kind=httpx.ConnectError):
    def behave(request):
        raise kind("on the way", request=request)

    return behave


def status(code, **fields):
    return lambda request: httpx.Response(code, **fields)


def test_the_backup_steps_in_on_the_second_day(newsroom, g, standin):
    newsroom = backed(newsroom, standin)
    no_edition_today(newsroom)
    ready_to_paint(newsroom, g, A)
    painter_fails(g, newsroom)

    assert [fire(newsroom), fire(newsroom)] == ["failed", None]
    assert standin.requests == []
    assert newsroom.open_space.calls == []

    next_day(newsroom)
    assert [fire(newsroom), fire(newsroom)] == ["failed", "made"]

    row = one(newsroom, "SELECT * FROM portrait")
    assert (row["state"], row["painter"], row["made_by"]) == ("public", "flux-2-klein-4b", "timer")
    assert row["words"] == words(MARKS[A])
    assert asked(g).count(A) == 1
    assert standin.asked() == ["stage", "call", "events", "picture"]
    [(prompt, painter_id)] = painted_on_the_space(standin)
    assert prompt.endswith(words(MARKS[A])) and painter_id == "flux-2-klein-4b"
    last = rows(newsroom, "SELECT * FROM attempt ORDER BY id")[-1]
    assert (last["purpose"], last["outcome"], last["accepted"], last["routed_via"]) == ("painting", "answered", 1, ROUTE)
    assert failures(newsroom) == [
        (A, "2026-12-25", "picture", "error 502", "timer"),
        (A, "2026-12-26", "picture", "error 502", "timer"),
    ]
    assert newsroom.open_space.calls == [SPACE]
    assert all(client._http.is_closed for client in newsroom.open_space.clients)


def test_the_usual_painter_goes_first_each_day(newsroom, g, standin):
    standin.stages = ["PAUSED"]
    newsroom = backed(newsroom, standin)
    no_edition_today(newsroom)
    ready_to_paint(newsroom, g, A)
    painter_fails(g, newsroom)
    assert fire(newsroom) == "failed"

    for day in (2, 3):
        next_day(newsroom)
        usual, backup = len(asked(g)), len(standin.requests)
        assert fire(newsroom) == "failed"
        assert asked(g)[usual:] == [painter(newsroom).id]
        assert len(standin.requests) == backup
        assert [fire(newsroom), fire(newsroom)] == ["failed", None]
        assert len(standin.requests) == backup + 1
        assert len(backup_failures(newsroom)) == day - 1


def three_days_of_both_failing(newsroom, g, standin):
    """The usual painter fails on three days, and the backup on the second and the third."""
    standin.on("call", status(500))
    no_edition_today(newsroom)
    ready_to_paint(newsroom, g, A)
    painter_fails(g, newsroom)
    assert fire(newsroom) == "failed"
    next_day(newsroom)
    assert [fire(newsroom), fire(newsroom)] == ["failed", "failed"]
    next_day(newsroom)
    assert fire(newsroom) == "failed"


def test_the_third_day_still_has_its_backup(newsroom, g, standin):
    newsroom = backed(newsroom, standin)
    three_days_of_both_failing(newsroom, g, standin)
    standin.paint(PICTURE)

    assert fire(newsroom) == "made"

    assert [failure[3] for failure in failures(newsroom)] == ["error 502", "error 502", "backup: error 500", "error 502"]
    assert [(row["state"], row["words"]) for row in portraits(newsroom)] == [("public", words(MARKS[A]))]
    assert asked(g).count(A) == 1


def test_new_words_on_the_fourth_day(newsroom, g, standin):
    newsroom = backed(newsroom, standin)
    three_days_of_both_failing(newsroom, g, standin)
    assert fire(newsroom) == "failed"
    next_day(newsroom)
    answers(g, A, words("fresh"))

    assert fire(newsroom) == "failed"
    assert asked(g).count(A) == 2
    standin.paint(PICTURE)
    assert fire(newsroom) == "made"

    assert painted_on_the_space(standin)[-1][0].endswith(words("fresh"))
    assert [(row["state"], row["words"]) for row in portraits(newsroom)] == [("public", words("fresh"))]
    assert one(newsroom, "SELECT painter FROM portrait")["painter"] == "flux-2-klein-4b"


def test_the_backups_failures_are_not_the_usual_painters(newsroom, g, standin):
    newsroom = backed(newsroom, standin)
    add_portrait(newsroom, A, "words", words("kept"))
    add_failure(newsroom, A, "backup: error 500", days_ago=2, minutes=1)
    add_failure(newsroom, A, days_ago=1)
    add_failure(newsroom, A, "backup: error 500", days_ago=1, minutes=1)
    newsroom.db.execute("UPDATE portrait SET words_at = ?", (to_db(newsroom.clock.now - timedelta(days=3)),))
    paints(g, newsroom)

    # Three failed pictures of these words by the timer, and one of them the usual painter's.
    assert work_portrait(newsroom) == "made"

    assert asked(g) == [painter(newsroom).id]
    assert [(row["state"], row["words"]) for row in portraits(newsroom)] == [("public", words("kept"))]


@pytest.mark.parametrize("backups_day", ["earlier", "today"])
def test_a_failure_of_the_backup_is_none_of_the_usual_painter(newsroom, standin, backups_day):
    newsroom = backed(newsroom, standin)
    add_portrait(newsroom, A, "words")
    add_failure(newsroom, A, "backup: error 500", days_ago=1 if backups_day == "earlier" else 0)
    add_failure(newsroom, A, days_ago=0 if backups_day == "earlier" else 1)

    assert work_backup(newsroom) is None

    assert standin.requests == []


NOT_DUE = [
    "no_failure_today",
    "no_earlier_failure",
    "todays_by_a_command",
    "the_earlier_by_a_command",
    "todays_of_the_words",
    "todays_for_want_of_pillow",
    "the_earlier_for_want_of_pillow",
    "todays_before_the_words_were_kept",
    "no_words_kept",
    "withdrawn",
    "replaced",
    "public",
    "the_backup_failed_today",
]


@pytest.mark.parametrize("case", NOT_DUE)
def test_what_makes_no_model_due_for_the_backup(newsroom, standin, case):
    newsroom = backed(newsroom, standin)
    if case != "no_words_kept":
        add_portrait(newsroom, A, "words")
    earlier, today = {}, {}
    if case == "todays_by_a_command":
        today = {"made_by": "command"}
    elif case == "the_earlier_by_a_command":
        earlier = {"made_by": "command"}
    elif case == "todays_of_the_words":
        today = {"step": "words", "reason": "refused"}
    elif case == "todays_for_want_of_pillow":
        today = {"reason": "pillow_missing"}
    elif case == "the_earlier_for_want_of_pillow":
        earlier = {"reason": "pillow_missing"}
    elif case == "todays_before_the_words_were_kept":
        today = {"minutes": -1}
    if case != "no_earlier_failure":
        add_failure(newsroom, A, days_ago=1, **earlier)
    if case != "no_failure_today":
        add_failure(newsroom, A, **today)
    if case in ("withdrawn", "replaced", "public"):
        add_portrait(newsroom, A, case)
    if case == "the_backup_failed_today":
        add_failure(newsroom, A, "backup: stage PAUSED")

    assert work_backup(newsroom) is None

    assert standin.requests == []
    assert newsroom.open_space.calls == []


@pytest.mark.parametrize("case", ["the_first_day", "the_backup_failed_today"])
def test_each_model_is_judged_by_its_own_failures(newsroom, standin, case):
    newsroom = backed(newsroom, standin)
    order = [editor.id for editor in newsroom.roster.editors]
    assert order.index(A) < order.index(B)
    if case == "the_first_day":
        add_portrait(newsroom, A, "words")
        add_failure(newsroom, A)
    else:
        due_for_the_backup(newsroom, A)
        add_failure(newsroom, A, "backup: stage PAUSED")
    due_for_the_backup(newsroom, B)

    assert work_backup(newsroom) == "made"

    assert rows(newsroom, "SELECT id FROM portrait WHERE editor_id = ? AND state = 'public'", A) == []
    assert len(rows(newsroom, "SELECT id FROM portrait WHERE editor_id = ? AND state = 'public'", B)) == 1


def test_a_failed_command_does_not_stop_the_backup(newsroom, standin):
    newsroom = backed(newsroom, standin)
    due_for_the_backup(newsroom)
    add_failure(newsroom, A, "backup: timeout", made_by="command")

    assert work_backup(newsroom) == "made"


STAGES = [
    # What the Space does, the firing's result, the steps asked, and the reason of the failure noted.
    ({"stage": "RUNNING"}, "made", 4, None),
    ({"stage": "RUNNING_BUILDING"}, "made", 4, None),
    ({"stage": "RUNNING_APP_STARTING"}, "made", 4, None),
    ({"call": status(500)}, "failed", 2, "backup: error 500"),
    ({"call": status(429)}, "failed", 2, "backup: refused"),
    ({"events": lost(httpx.ReadTimeout)}, "failed", 3, "backup: timeout"),
    ({"picture": status(200, content=black())}, "failed", 4, "backup: one_colour"),
    ({"call": lost()}, "unreached", 2, None),
    ({"stage": "SLEEPING"}, "waking", ["stage", "wake"], None),
    ({"stage": "SLEEPING", "wake": status(200, json={"event_id": "abc"})}, "waking", ["stage", "wake"], None),
    ({"stage": "SLEEPING", "wake": lost()}, "unreached", ["stage", "wake"], None),
    ({"stage": "APP_STARTING"}, "waking", 1, None),
    ({"stage": "BUILDING"}, "waking", 1, None),
    ({"stage": "PAUSED"}, "failed", 1, "backup: stage PAUSED"),
    ({"stage": "RUNTIME_ERROR"}, "failed", 1, "backup: stage RUNTIME_ERROR"),
    ({"stage": lost()}, "unreached", 1, None),
    ({"stage": lost(httpx.ReadError)}, "unreached", 1, None),
    ({"stage": lost(httpx.ReadTimeout)}, "unreached", 1, None),
    ({"stage": status(429)}, "unreached", 1, None),
    ({"stage": status(500)}, "unreached", 1, None),
    ({"stage": status(503)}, "unreached", 1, None),
    ({"stage": status(404)}, "failed", 1, "backup: stage error 404"),
    ({"stage": status(200, json={"state": "RUNNING"})}, "failed", 1, "backup: stage unreadable"),
    ({"stage": status(200, text="not JSON")}, "failed", 1, "backup: stage unreadable"),
]


@pytest.mark.parametrize(("does", "result", "steps", "reason"), STAGES)
def test_the_stages(newsroom, standin, does, result, steps, reason):
    newsroom = backed(newsroom, standin)
    kept = due_for_the_backup(newsroom)
    for step, behave in does.items():
        if step == "stage":
            standin.stages = [behave]
        else:
            standin.on(step, behave)

    assert work_backup(newsroom) == result

    if isinstance(steps, int):
        steps = ["stage", "call", "events", "picture"][:steps]
    assert standin.asked() == steps
    noted = [] if reason is None else [(A, "2026-12-25", "picture", reason, "timer")]
    assert backup_failures(newsroom) == noted
    assert states(newsroom) == [(kept, "public" if result == "made" else "words")]
    assert len(rows(newsroom, "SELECT id FROM attempt")) == ("call" in steps)
    assert all(client._http.is_closed for client in newsroom.open_space.clients)


def test_a_sleeping_space_is_painted_on_at_a_later_firing(newsroom, standin):
    standin.stages = ["SLEEPING", "APP_STARTING", "RUNNING"]
    newsroom = backed(newsroom, standin)
    no_edition_today(newsroom)
    due_for_the_backup(newsroom)

    assert [fire(newsroom), fire(newsroom)] == ["waking", "waking"]
    assert rows(newsroom, "SELECT id FROM attempt") == []
    assert fire(newsroom) == "made"

    assert standin.asked() == ["stage", "wake", "stage", "stage", "call", "events", "picture"]
    assert backup_failures(newsroom) == []
    assert len(rows(newsroom, "SELECT id FROM attempt")) == 1


def test_a_lost_first_call_is_unreached_and_tried_again(newsroom, standin):
    newsroom = backed(newsroom, standin)
    due_for_the_backup(newsroom)
    standin.on("call", lost())

    assert work_backup(newsroom) == "unreached"
    assert backup_failures(newsroom) == []
    assert one(newsroom, "SELECT outcome FROM attempt")["outcome"] == "unreachable"

    standin.paint(PICTURE)
    assert work_backup(newsroom) == "made"


def test_one_model_a_firing_in_roster_order(newsroom, standin):
    newsroom = backed(newsroom, standin)
    second = due_for_the_backup(newsroom, B)
    first = due_for_the_backup(newsroom, A)

    assert work_backup(newsroom) == "made"
    assert states(newsroom) == [(second, "words"), (first, "public")]
    assert work_backup(newsroom) == "made"
    assert states(newsroom) == [(second, "public"), (first, "public")]
    assert work_backup(newsroom) is None


def test_a_model_that_left_the_roster_is_not_painted(newsroom, standin):
    newsroom = backed(newsroom, standin)
    due_for_the_backup(newsroom, "gone-1")

    assert work_backup(newsroom) is None

    assert newsroom.open_space.calls == []


def test_another_models_first_try_goes_before_the_backup(newsroom, g, standin):
    newsroom = backed(newsroom, standin)
    no_edition_today(newsroom)
    kept = due_for_the_backup(newsroom, A)
    ready_to_paint(newsroom, g, B)

    assert fire(newsroom) == "made"
    assert standin.requests == []
    assert [(row["editor_id"], row["state"]) for row in portraits(newsroom)] == [(A, "words"), (B, "public")]

    assert fire(newsroom) == "made"
    assert one(newsroom, "SELECT painter FROM portrait WHERE id = ?", kept)["painter"] == "flux-2-klein-4b"


@pytest.mark.parametrize("case", ["before_the_hour", "edition_open", "switched_off"])
def test_the_gates_hold_for_the_backup(newsroom, standin, case):
    newsroom = backed(newsroom, standin)
    if case == "before_the_hour":
        newsroom.clock.now = datetime(2026, 12, 25, 3, 59, tzinfo=UTC)
    due_for_the_backup(newsroom)
    if case == "edition_open":
        at = to_db(newsroom.clock.now)
        newsroom.db.execute(
            "INSERT INTO edition (day, started_at, deadline_at, planned_by) VALUES ('2026-12-24', ?, ?, 'fallback')",
            (at, at),
        )
    elif case == "switched_off":
        newsroom = replace(newsroom, portraits=replace(newsroom.portraits, portraits_enabled=False))

    assert work_backup(newsroom) is None

    assert standin.requests == []
    assert newsroom.open_space.calls == []


def test_without_a_token_the_firing_goes_on(newsroom, standin):
    newsroom = backed(newsroom, standin, fails=SettingsError("m"))
    no_edition_today(newsroom)
    assert fire(newsroom) is None
    assert newsroom.open_space.calls == []  # nothing is due: the file is not read

    due_for_the_backup(newsroom)
    newsroom.clock.now += timedelta(minutes=15)
    result = run_once(newsroom)
    assert (result["portrait"], result["note"]) == (None, "backup_token")
    assert fire(newsroom) is None

    assert len(newsroom.open_space.calls) == 2
    note = one(newsroom, "SELECT detail FROM note WHERE kind = 'backup_token'")
    assert json.loads(note["detail"])["text"] == "m"
    assert one(newsroom, "SELECT at FROM note WHERE kind = 'last_run'")["at"] == to_db(newsroom.clock.now)
    assert backup_failures(newsroom) == []
    assert standin.requests == []


def other_parts(monkeypatch, seen):
    """The translations and the paintings of a firing, each in the place of its part."""

    def work(name):
        def ran(newsroom, **keywords):
            seen.append(name)
            return "made"

        return ran

    monkeypatch.setattr(translations, "work_translations", work("translations"))
    monkeypatch.setattr(paintings, "work_paintings", work("paintings"))


def test_a_firing_with_other_work_is_as_without_the_backup(newsroom, g, standin, monkeypatch):
    seen = []
    other_parts(monkeypatch, seen)
    monkeypatch.setattr("aiportal.interview.work_interview", lambda newsroom: "published")
    newsroom = replace(newsroom, interview=object(), portal=object())
    with_backup = backed(newsroom, standin, fails=SettingsError("m"))
    due_for_the_backup(newsroom, C)
    on_duty(g, A, B)
    answers(g, A)
    answers(g, B)

    without = run_once(newsroom)
    # The next day's edition, with the same model due for the backup again.
    newsroom.clock.now += timedelta(days=1)
    add_failure(newsroom, C)
    result = run_once(with_backup)

    assert (without["matchup"], without["interview"], without["calls"]) == ("published", "published", 2)
    assert result == {**without, "edition": without["edition"] + 1}
    assert seen == ["translations", "paintings"] * 2
    assert with_backup.open_space.calls == []
    assert rows(newsroom, "SELECT id FROM note WHERE kind = 'backup_token'") == []


@pytest.mark.parametrize("stage,result,quiet", [("RUNNING", "made", False), ("SLEEPING", "waking", True)])
def test_a_translation_waits_after_a_painting_but_not_after_a_waking(
    newsroom, standin, monkeypatch, stage, result, quiet
):
    told = []
    other_parts(monkeypatch, [])
    monkeypatch.setattr(translations, "work_translations", lambda newsroom, quiet: told.append(quiet))
    newsroom = replace(backed(newsroom, standin), portal=object())
    no_edition_today(newsroom)
    due_for_the_backup(newsroom)
    standin.stages = [stage]

    assert run_once(newsroom)["portrait"] == result

    assert told == [quiet]


def test_without_a_backup_or_an_opener_nothing_changes(newsroom, standin):
    due_for_the_backup(newsroom)
    no_edition_today(newsroom)
    opener = _Opener(standin)

    assert work_backup(replace(newsroom, open_space=opener)) is None
    assert work_backup(replace(backed(newsroom, standin), open_space=None)) is None
    assert fire(replace(backed(newsroom, standin), open_space=None)) is None
    assert work_backup(replace(newsroom, portraits=None, open_space=opener)) is None

    assert opener.calls == [] and standin.requests == []
    assert rows(newsroom, "SELECT id FROM note WHERE kind != 'last_run'") == []


def test_an_unforeseen_fault_ends_the_backup_only(newsroom, standin, monkeypatch, caplog):
    seen = []
    other_parts(monkeypatch, seen)
    newsroom = replace(backed(newsroom, standin, fails=RuntimeError("secret words")), portal=object())
    no_edition_today(newsroom)
    due_for_the_backup(newsroom)

    with caplog.at_level(logging.DEBUG):
        result = run_once(newsroom)

    assert (result["portrait"], result["translation"], result["painting"]) == (None, "made", "made")
    assert (result["note"], seen) == ("backup_error", ["translations", "paintings"])
    note = one(newsroom, "SELECT detail FROM note WHERE kind = 'backup_error'")
    assert json.loads(note["detail"])["text"] == "RuntimeError"
    [record] = [record for record in caplog.records if record.name == "aiportal.newsroom"]
    assert (record.levelno, record.exc_info) == (logging.ERROR, None)
    assert "the backup painter failed: RuntimeError at " in record.getMessage()
    assert "test_portraits.py" in record.getMessage()
    for text in (caplog.text, *(str(record.__dict__) for record in caplog.records)):
        assert "secret words" not in text
    assert all("secret words" not in row["detail"] for row in rows(newsroom, "SELECT detail FROM note"))
    assert one(newsroom, "SELECT at FROM note WHERE kind = 'last_run'")["at"] == to_db(newsroom.clock.now)


def test_a_fault_in_the_middle_of_the_painting_ends_the_backup_only(newsroom, standin, monkeypatch, caplog):
    seen = []
    other_parts(monkeypatch, seen)
    newsroom = replace(backed(newsroom, standin), portal=object())
    no_edition_today(newsroom)
    due_for_the_backup(newsroom)
    open_rows = []

    def breaks(request):
        open_rows.extend(rows(newsroom, "SELECT id FROM attempt WHERE purpose = 'painting' AND outcome IS NULL"))
        raise RuntimeError("secret words")

    standin.on("call", breaks)

    with caplog.at_level(logging.DEBUG):
        result = run_once(newsroom)

    assert len(open_rows) == 1  # the fault came after the attempt's row was written
    [client] = newsroom.open_space.clients
    assert client._http.is_closed
    assert (result["portrait"], result["translation"], result["painting"]) == (None, "made", "made")
    assert (result["note"], seen) == ("backup_error", ["translations", "paintings"])
    note = one(newsroom, "SELECT detail FROM note WHERE kind = 'backup_error'")
    assert json.loads(note["detail"])["text"] == "RuntimeError"
    [record] = [record for record in caplog.records if record.name == "aiportal.newsroom"]
    assert "the backup painter failed: RuntimeError at " in record.getMessage()
    for text in (caplog.text, *(str(record.__dict__) for record in caplog.records)):
        assert "secret words" not in text
    assert all("secret words" not in row["detail"] for row in rows(newsroom, "SELECT detail FROM note"))
    assert backup_failures(newsroom) == []
    assert one(newsroom, "SELECT outcome FROM attempt")["outcome"] is None

    standin.paint(PICTURE)
    assert fire(newsroom) == "made"

    first, second = rows(newsroom, "SELECT outcome, check_codes, accepted FROM attempt ORDER BY id")
    assert tuple(first) == ("error", '["interrupted"]', 0)
    assert (second["outcome"], second["accepted"]) == ("answered", 1)


def test_no_request_to_the_space_is_made_inside_a_transaction(newsroom, standin):
    inside = []

    def watched(request):
        # Also for the waking call, which the stand-in leaves without an answer.
        try:
            return standin._handle(request)
        finally:
            inside.append((standin.asked()[-1], newsroom.db.in_transaction))

    standin.transport = httpx.MockTransport(watched)
    standin.stages = ["SLEEPING", "RUNNING"]
    newsroom = backed(newsroom, standin)
    due_for_the_backup(newsroom)

    assert [work_backup(newsroom), work_backup(newsroom)] == ["waking", "made"]

    assert inside == [(step, False) for step in ("stage", "wake", "stage", "call", "events", "picture")]


def test_a_database_error_of_the_backup_is_not_caught(newsroom, standin):
    newsroom = backed(newsroom, standin, fails=sqlite3.OperationalError("database is locked"))
    no_edition_today(newsroom)
    due_for_the_backup(newsroom)
    with pytest.raises(sqlite3.OperationalError):
        run_once(newsroom)
    assert rows(newsroom, "SELECT id FROM note") == []


def test_the_owners_later_word_stands(newsroom, standin):
    newsroom = backed(newsroom, standin)
    kept = due_for_the_backup(newsroom)
    answer = standin._steps["call"]

    def owner(request):
        # As a restore and a withdrawal of an older portrait would leave it.
        add_portrait(newsroom, A, "withdrawn", changed=1)
        return answer(request)

    standin.on("call", owner)

    assert work_backup(newsroom) == "made"

    assert [state for _, state in states(newsroom)] == ["replaced", "withdrawn"]
    assert one(newsroom, "SELECT painter FROM portrait WHERE id = ?", kept)["painter"] == "flux-2-klein-4b"


def test_a_paused_space_costs_one_question_a_day(newsroom, standin):
    standin.stages = ["PAUSED"]
    newsroom = backed(newsroom, standin)
    no_edition_today(newsroom)
    due_for_the_backup(newsroom)

    assert [fire(newsroom) for _ in range(4)] == ["failed", None, None, None]

    assert standin.asked() == ["stage"]
    assert backup_failures(newsroom) == [(A, "2026-12-25", "picture", "backup: stage PAUSED", "timer")]
    assert rows(newsroom, "SELECT id FROM note WHERE kind != 'last_run'") == []


@pytest.mark.parametrize("case", ["paused", "painting_fails"])
def test_a_try_across_midnight_counts_for_the_day_it_began(newsroom, g, standin, case):
    newsroom = backed(replace(newsroom, config=replace(newsroom.config, not_before=time(0, 0))), standin)
    newsroom.clock.now = datetime(2026, 12, 25, 21, 59, tzinfo=UTC)  # 23:59 in Athens
    later = datetime(2026, 12, 25, 22, 1, tzinfo=UTC)
    due_for_the_backup(newsroom)

    def midnight_passes(request):
        newsroom.clock.now = later
        return httpx.Response(200, json={"stage": "PAUSED" if case == "paused" else "RUNNING"})

    standin.stages = [midnight_passes]
    standin.on("call", status(500))

    assert work_backup(newsroom) == "failed"

    reason = "backup: stage PAUSED" if case == "paused" else "backup: error 500"
    assert backup_failures(newsroom) == [(A, "2026-12-25", "picture", reason, "timer")]
    assert rows(newsroom, "SELECT at FROM portrait_failure ORDER BY id")[-1]["at"] == to_db(later)
    paints(g, newsroom)
    assert work_portrait(newsroom) == "made"
    assert asked(g) == [painter(newsroom).id]


def test_without_pillow_the_backup_fails_before_the_space_is_asked(newsroom, standin, monkeypatch):
    monkeypatch.setattr("aiportal.pictures.load", without_pillow)
    newsroom = backed(newsroom, standin)
    due_for_the_backup(newsroom)
    assert not pictures_work()

    assert work_backup(newsroom) == "failed"
    assert work_backup(newsroom) is None

    assert backup_failures(newsroom) == [(A, "2026-12-25", "picture", "backup: pillow_missing", "timer")]
    assert standin.requests == []
    assert newsroom.open_space.calls == []


@pytest.fixture
def space(standin):
    with SpaceClient(SPACE, TOKEN, transport=standin.transport) as client:
        yield client


def test_a_space_painter_by_command(newsroom, g, standin, space):
    newsroom = backed(newsroom, standin)
    flux, turbo = SPACE_PAINTERS
    editor = newsroom.roster.get(A)
    on_duty(g, A)
    g.disconnect(A)
    assert remake(newsroom, editor, flux, "command", space) == Unreached("gateway") == Unreached()
    assert standin.requests == []

    answers(g, A, words(MARKS[A]))
    standin.on("call", lost())
    assert remake(newsroom, editor, flux, "command", space) == Unreached("painter")
    assert failures(newsroom) == []

    standin.paint(PICTURE)
    made = repaint(newsroom, A, turbo, "command", space)
    assert made == Made(made.portrait_id, public=True)
    row = one(newsroom, "SELECT * FROM portrait")
    assert (row["painter"], row["made_by"], row["words"]) == ("z-image-turbo", "command", words(MARKS[A]))
    assert painted_on_the_space(standin)[-1][1] == "z-image-turbo"

    again = remake(newsroom, editor, flux, "command", space)
    assert one(newsroom, "SELECT painter FROM portrait WHERE id = ?", again.portrait_id)["painter"] == "flux-2-klein-4b"
    assert prompts_painted(g) == []  # no painter behind the gateway was asked


def test_a_space_painters_failures_by_command_say_backup(newsroom, g, standin, space, monkeypatch):
    newsroom = backed(newsroom, standin)
    flux = SPACE_PAINTERS[0]
    editor = newsroom.roster.get(A)
    on_duty(g, A)
    g.refuse(A)
    assert remake(newsroom, editor, flux, "command", space) == Failed("words", "refused")

    answers(g, A, words(MARKS[A]))
    standin.on("picture", status(200, content=black()))
    assert remake(newsroom, editor, flux, "command", space) == Failed("picture", "backup: one_colour")
    standin.on("call", status(500))
    assert repaint(newsroom, A, flux, "command", space) == Failed("picture", "backup: error 500")

    monkeypatch.setattr("aiportal.pictures.load", without_pillow)
    asked_before = len(standin.requests)
    assert repaint(newsroom, A, flux, "command", space) == Failed("picture", "backup: pillow_missing")
    assert remake(newsroom, editor, flux, "command", space) == Failed("picture", "backup: pillow_missing")
    assert remake(newsroom, editor, painter(newsroom), "command") == Failed("picture", "pillow_missing")
    assert len(standin.requests) == asked_before
    assert [failure[2:] for failure in failures(newsroom)] == [
        ("words", "refused", "command"),
        ("picture", "backup: one_colour", "command"),
        ("picture", "backup: error 500", "command"),
        ("picture", "backup: pillow_missing", "command"),
        ("picture", "backup: pillow_missing", "command"),
        ("picture", "pillow_missing", "command"),
    ]


def test_the_words_a_repaint_would_paint(newsroom):
    assert words_to_paint(newsroom.db, A) is None
    shown = add_portrait(newsroom, A, "public")
    assert words_to_paint(newsroom.db, A) == shown
    kept = add_portrait(newsroom, A, "words")
    assert words_to_paint(newsroom.db, A) == kept
    assert words_to_paint(newsroom.db, B) is None
