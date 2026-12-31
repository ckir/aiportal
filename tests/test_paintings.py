import ast
import io
import json
import logging
import multiprocessing
import os
import re
import signal
import threading
import time
import zlib
from contextlib import closing
from dataclasses import replace
from datetime import timedelta
from itertools import repeat
from pathlib import Path

import pytest
from conftest import FROZEN_ENV
from newsroom_data import START, WRITERS, Clock, one, rows, translated
from PIL import Image
from test_brushwork import _make_picture

from aiportal import brushwork, paintings
from aiportal.brushwork import WAY, Painted, Stroke
from aiportal.cli import _status_of_database
from aiportal.db import open_db, to_db, transaction
from aiportal.newsroom import Newsroom
from aiportal.newsroom_config import load_newsroom_config, load_prompts
from aiportal.paintings import (
    EngineFailed,
    Line,
    answer_material,
    material,
    paint_faces,
    run_engine,
    visible_answer,
    visible_face,
    work_paintings,
)
from aiportal.portal_config import load_portal_config
from aiportal.sentences import split
from aiportal.settings import load_settings
from aiportal.translations import piece_of, texts_of, work_translations

EDITOR, OTHER = WRITERS[:2]
WORDS = "I would be a gardener. I rise early."
ANSWER = "The sea is calm. It waits for me."
RIVAL = "A lamp burns low. Nobody reads here."
SAID = "Rain is a friend. I keep a jar of it."


@pytest.fixture
def newsroom(client, roster, tmp_path):
    settings = load_settings(FROZEN_ENV)
    portal = replace(load_portal_config(settings.portal_file, roster), paintings_enabled=True)
    with closing(open_db(tmp_path / "data" / "aiportal.db")) as db:
        yield Newsroom(
            db=db,
            client=client,
            roster=roster,
            prompts=load_prompts(settings.prompts_file),
            config=load_newsroom_config(settings.newsroom_file, roster),
            clock=Clock(),
            portal=portal,
        )


def configure(newsroom, **changes):
    object.__setattr__(newsroom, "portal", replace(newsroom.portal, **changes))


def later(newsroom, **delta):
    newsroom.clock.now += timedelta(**delta)


class Engine:
    """A stand-in: one stroke for each sentence given, and what it was asked."""

    def __init__(self, during=None, result=True, fails=None):
        self.calls, self.during, self.result, self.fails = [], during, result, fails

    def __call__(self, picture, sentences, *, seed, answer, timeout_s):
        self.calls.append(
            {"picture": picture, "sentences": list(sentences), "seed": seed, "answer": answer, "timeout_s": timeout_s}
        )
        if self.during:
            self.during()
        if self.fails:
            raise EngineFailed(self.fails)
        if not self.result:
            return None
        strokes = tuple(
            Stroke(12.5, 13.2, 0.5, number % 2 == 0, number, text.split()[0], (1, 2, 3, 4))
            for number, text in enumerate(sentences)
        )
        if answer:
            return Painted({720: b"answer"}, None, None, strokes)
        return Painted({240: b"small", 640: b"middle", 1120: b"large"}, b"near", 4, strokes)


def add_portrait(newsroom, editor=EDITOR, words=WORDS, state="public", picture=b"picture"):
    at = to_db(newsroom.clock.now - timedelta(days=30))
    return newsroom.db.execute(
        "INSERT INTO portrait (editor_id, display_name, maker, family, state, words, routed_via, words_at,"
        " painter, picture, small, painted_at, made_by, changed_at)"
        " VALUES (?, 'E', 'M', 'F', ?, ?, 'host/up', ?, 'p', ?, x'00', ?, 'timer', ?)",
        (editor, state, words, at, picture, at, at),
    ).lastrowid


def add_duel(newsroom, texts=(ANSWER, RIVAL), editors=(EDITOR, OTHER), hours=-1, age=60):
    """A published duel whose voting ends `hours` from now, published `age` minutes ago: (matchup id, entry ids)."""
    now = newsroom.clock.now
    number = one(newsroom, "SELECT count(*) AS n FROM edition")["n"]
    published = to_db(now - timedelta(minutes=age))
    entries = []
    with transaction(newsroom.db):
        edition_id = newsroom.db.execute(
            "INSERT INTO edition (day, started_at, deadline_at, closed_at, planned_by) VALUES (?, ?, ?, ?, 'x')",
            (f"2025-01-{number + 1:02}", published, published, published),
        ).lastrowid
        matchup_id = newsroom.db.execute(
            "INSERT INTO matchup (edition_id, kind, prompt_id, prompt_text, instructions, state, published_at,"
            " voting_closes_at, range_salt, range_v4_bits) VALUES (?, 'prompt', 'p', 'What?', 'i', 'published', ?, ?,"
            " 's', 24)",
            (edition_id, published, to_db(now + timedelta(hours=hours))),
        ).lastrowid
        for slot, (editor, text) in enumerate(zip(editors, texts), 1):
            assignment_id = newsroom.db.execute(
                "INSERT INTO assignment (matchup_id, slot, editor_id, family, state)"
                " VALUES (?, ?, ?, ?, 'delivered')",
                (matchup_id, slot, editor, editor),
            ).lastrowid
            entries.append(
                newsroom.db.execute(
                    "INSERT INTO entry (matchup_id, assignment_id, editor_id, family, text, routed_via, created_at)"
                    " VALUES (?, ?, ?, ?, ?, 'host/up', ?)",
                    (matchup_id, assignment_id, editor, editor, text, published),
                ).lastrowid
            )
    return matchup_id, entries


def add_interview(newsroom, texts=(SAID,), editor=EDITOR, age=30):
    number = one(newsroom, "SELECT count(*) AS n FROM interview")["n"]
    at = to_db(newsroom.clock.now - timedelta(minutes=age))
    interview_id = newsroom.db.execute(
        "INSERT INTO interview (week, group_id, group_title, group_title_el, editor_id, display_name, maker,"
        " family, state, started_at, deadline_at, published_at) VALUES (?, ?, 'G', 'Γ', ?, 'E', 'M', 'F',"
        " 'published', ?, ?, ?)",
        (f"2026-11-{number + 1:02}", f"g{number}", editor, at, at, at),
    ).lastrowid
    for position, text in enumerate(texts, 1):
        newsroom.db.execute(
            "INSERT INTO interview_answer (interview_id, position, question_id, question, question_el,"
            " asks_for_questions, text, accepted_at) VALUES (?, ?, 'q', 'Q?', 'Ε;', 0, ?, ?)",
            (interview_id, position, text, at),
        )
    return interview_id


def greek(sentence):
    return " ".join(["λέξη"] * len(sentence.split()))


def translate(newsroom, kind, number, language="el", line=greek):
    """A public translation of a piece, stored as the translations store one; its id."""
    piece = piece_of(newsroom.db, kind, number)
    at = to_db(newsroom.clock.now)
    translation_id = newsroom.db.execute(
        "INSERT INTO translation (kind, piece_id, language, translator, state, made_by, started_at, finished_at,"
        " changed_at) VALUES (?, ?, ?, 'T', 'public', 'timer', ?, ?, ?)",
        (piece.kind, piece.id, language, at, at, at),
    ).lastrowid
    for text in texts_of(newsroom.db, piece):
        pairs = [[sentence.paragraph, sentence.text, line(sentence.text)] for sentence in split(text.text)]
        newsroom.db.execute(
            "INSERT INTO translation_part (translation_id, text_id, part, parts, pairs, routed_via, created_at)"
            " VALUES (?, ?, 1, 1, ?, 'host/up', ?)",
            (translation_id, text.id, json.dumps(pairs, ensure_ascii=False), at),
        )
    return translation_id


def set_translation(newsroom, translation_id, state):
    newsroom.db.execute("UPDATE translation SET state = ? WHERE id = ?", (state, translation_id))


def set_portrait(newsroom, portrait_id, state):
    newsroom.db.execute("UPDATE portrait SET state = ? WHERE id = ?", (state, portrait_id))


def set_withdrawn(newsroom, interview_id, withdrawn=True):
    newsroom.db.execute(
        "UPDATE interview SET withdrawn_at = ? WHERE id = ?",
        (to_db(newsroom.clock.now) if withdrawn else None, interview_id),
    )


def of(newsroom, editor=EDITOR, language="en"):
    return material(newsroom.db, editor, language, newsroom.portal, newsroom.clock.now)


def face(newsroom, editor=EDITOR, language="en"):
    return visible_face(newsroom.db, editor, language, newsroom.clock.now)


def answer(newsroom, entry_id, language="en"):
    return visible_answer(newsroom.db, entry_id, language, newsroom.clock.now)


def stored(newsroom, kind="face"):
    return rows(newsroom, "SELECT * FROM painting WHERE kind = ? ORDER BY id", kind)


def failures(newsroom):
    return [
        (row["kind"], row["language"], row["editor_id"], row["entry_id"], row["reason"])
        for row in rows(newsroom, "SELECT * FROM painting_failure ORDER BY id")
    ]


def texts(found):
    return [line.text for line in found.sentences]


# What a painting is made of.


def test_material_is_the_portraits_words_then_the_visible_texts_newest_first(newsroom):
    portrait_id = add_portrait(newsroom, picture=b"the picture")
    old, (old_entry, _) = add_duel(newsroom, age=90)
    interview_id = add_interview(newsroom, ("First one.", "Second one. And more."), age=60)
    new, (new_entry, _) = add_duel(newsroom, ("New words.", RIVAL), age=30)
    found = of(newsroom)
    assert (found.portrait_id, found.picture) == (portrait_id, b"the picture")
    assert found.pieces == (
        ("portrait", portrait_id),
        ("duel", new, new_entry),
        ("interview", interview_id),
        ("duel", old, old_entry),
    )
    assert found.sources == (("entry", new_entry), ("interview", interview_id), ("entry", old_entry))
    assert found.sentences[:3] == (
        Line(0, None, 0, "I would be a gardener.", None),
        Line(0, None, 1, "I rise early.", None),
        Line(1, None, 0, "New words.", None),
    )
    assert found.sentences[3:6] == (
        Line(2, 1, 0, "First one.", None),
        Line(2, 2, 0, "Second one.", None),
        Line(2, 2, 1, "And more.", None),
    )


def test_an_interview_of_another_model_and_one_not_visible_are_left_out(newsroom):
    add_portrait(newsroom)
    add_interview(newsroom, editor=OTHER)
    set_withdrawn(newsroom, add_interview(newsroom))
    assert texts(of(newsroom)) == ["I would be a gardener.", "I rise early."]


def test_an_interview_that_is_still_open_is_left_out_and_hides_a_painting_of_it(newsroom):
    """Its answers are stored before anybody may read them."""
    add_portrait(newsroom)
    add_interview(newsroom)
    work_paintings(newsroom, Engine())
    assert face(newsroom)
    newsroom.db.execute("UPDATE interview SET state = 'open', published_at = NULL")
    assert texts(of(newsroom)) == ["I would be a gardener.", "I rise early."]
    assert face(newsroom) is None


def test_a_question_left_without_an_answer_is_passed_over(newsroom):
    add_portrait(newsroom)
    add_interview(newsroom, texts=(SAID, ANSWER))
    newsroom.db.execute("UPDATE interview_answer SET text = NULL, accepted_at = NULL WHERE position = 1")
    assert texts(of(newsroom))[2:] == ["The sea is calm.", "It waits for me."]


def test_an_answer_keeps_its_questions_number_when_one_before_it_has_none(newsroom):
    """The interview's page names its sentences by that number."""
    add_portrait(newsroom)
    add_interview(newsroom, texts=(SAID, ANSWER))
    newsroom.db.execute("UPDATE interview_answer SET text = NULL, accepted_at = NULL WHERE position = 1")
    assert [line.answer for line in of(newsroom).sentences[2:]] == [2, 2]


def test_without_a_public_portrait_there_is_nothing_to_paint(newsroom):
    add_duel(newsroom)
    for state in ("replaced", "withdrawn"):
        add_portrait(newsroom, state=state)
    assert of(newsroom) is None


def test_whole_pieces_are_taken_up_to_the_words_and_it_stops_at_the_first_that_does_not_fit(newsroom):
    add_portrait(newsroom)  # 8 words
    add_interview(newsroom, ("One two three four five six seven.",), age=60)
    add_interview(newsroom, ("Too long " * 6 + "end.",), age=30)
    configure(newsroom, painting_words=20)
    assert texts(of(newsroom)) == ["I would be a gardener.", "I rise early."]
    configure(newsroom, painting_words=28)
    assert len(of(newsroom).pieces) == 3  # 8 + 13 + 7: exactly the limit
    configure(newsroom, painting_words=27)
    assert [piece[0] for piece in of(newsroom).pieces] == ["portrait", "interview"]
    configure(newsroom, painting_words=7)
    assert of(newsroom) is None


def test_another_language_takes_only_translated_pieces_in_their_lines(newsroom):
    portrait_id = add_portrait(newsroom)
    duel, (entry_id, _) = add_duel(newsroom)
    add_interview(newsroom)
    assert of(newsroom, language="el") is None
    translation_id = translate(newsroom, "duel", duel)
    found = of(newsroom, language="el")
    assert found.portrait_id == portrait_id
    assert found.pieces == (("duel", duel, entry_id),)
    assert found.sources == (("entry", entry_id), ("translation", translation_id))
    assert found.sentences[0] == Line(0, None, 0, "λέξη λέξη λέξη λέξη", "The sea is calm.")


def test_a_language_that_is_not_greek_is_made_the_same_way(newsroom):
    portrait_id = add_portrait(newsroom)
    translate(newsroom, "portrait", portrait_id, "fr", str.upper)
    found = of(newsroom, language="fr")
    assert texts(found) == ["I WOULD BE A GARDENER.", "I RISE EARLY."]


def test_the_digest_changes_with_the_way_the_portrait_the_language_and_the_sources(newsroom, monkeypatch):
    portrait_id = add_portrait(newsroom)
    translate(newsroom, "portrait", portrait_id)
    english = of(newsroom).digest
    assert of(newsroom).digest == english
    assert of(newsroom, language="el").digest != english
    monkeypatch.setattr(paintings, "WAY", WAY + 1)
    assert of(newsroom).digest != english
    monkeypatch.setattr(paintings, "WAY", WAY)
    add_interview(newsroom)
    with_interview = of(newsroom).digest
    assert with_interview != english
    set_portrait(newsroom, portrait_id, "replaced")
    add_portrait(newsroom)
    assert of(newsroom).digest != with_interview


def test_an_answers_material_is_one_entry_of_an_open_duel(newsroom):
    portrait_id = add_portrait(newsroom)
    add_interview(newsroom)
    duel, (entry_id, _) = add_duel(newsroom, hours=1)
    found = answer_material(newsroom.db, entry_id, "en", newsroom.portal, newsroom.clock.now)
    assert (found.portrait_id, found.pieces, found.sources) == (
        portrait_id,
        (("duel", duel, entry_id),),
        (("entry", entry_id),),
    )
    assert texts(found) == ["The sea is calm.", "It waits for me."]
    assert answer_material(newsroom.db, entry_id, "el", newsroom.portal, newsroom.clock.now) is None
    translate(newsroom, "duel", duel)
    assert texts(answer_material(newsroom.db, entry_id, "el", newsroom.portal, newsroom.clock.now))[0].startswith("λ")
    later(newsroom, hours=1)
    assert answer_material(newsroom.db, entry_id, "en", newsroom.portal, newsroom.clock.now) is None


def test_no_word_of_an_open_duel_is_in_a_face(newsroom):
    add_portrait(newsroom)
    duel, _ = add_duel(newsroom, ("Secret words here.", RIVAL), hours=1)
    translate(newsroom, "duel", duel)
    engine = Engine()
    work_paintings(newsroom, engine)
    assert all("Secret words here." not in call["sentences"] for call in engine.calls if not call["answer"])
    assert [row["language"] for row in stored(newsroom)] == ["en"]
    assert "Secret" not in stored(newsroom)[0]["strokes"]
    assert of(newsroom, language="el") is None
    # The same words, once voting has closed.
    later(newsroom, hours=1)
    assert "Secret words here." in texts(of(newsroom))


# Who may see a painting.


@pytest.fixture
def painted(newsroom):
    """A face in both languages over a portrait, an interview and a closed duel: what each source is."""
    portrait_id = add_portrait(newsroom)
    interview_id = add_interview(newsroom)
    duel, (_, _) = add_duel(newsroom)
    greek_ids = [translate(newsroom, *piece) for piece in (("portrait", portrait_id), ("duel", duel))]
    assert work_paintings(newsroom, Engine()) == "made"
    assert face(newsroom) and face(newsroom, language="el")
    return {"portrait": portrait_id, "interview": interview_id, "duel": duel, "greek": greek_ids}


def test_a_withdrawn_portrait_interview_or_translation_hides_its_paintings_at_once(newsroom, painted):
    set_portrait(newsroom, painted["portrait"], "withdrawn")
    assert face(newsroom) is None and face(newsroom, language="el") is None
    set_portrait(newsroom, painted["portrait"], "public")
    assert face(newsroom) and face(newsroom, language="el")

    set_withdrawn(newsroom, painted["interview"])
    assert face(newsroom) is None
    assert face(newsroom, language="el")  # its Greek was never of the interview
    set_withdrawn(newsroom, painted["interview"], False)
    assert face(newsroom)

    for translation_id in painted["greek"]:
        set_translation(newsroom, translation_id, "withdrawn")
        assert face(newsroom, language="el") is None
        assert face(newsroom)
        set_translation(newsroom, translation_id, "public")
        assert face(newsroom, language="el")


def test_an_entry_of_a_returned_duel_or_one_without_a_closing_time_hides_the_face(newsroom, painted):
    duel = painted["duel"]
    closes = one(newsroom, "SELECT voting_closes_at FROM matchup")["voting_closes_at"]
    for change, value in (
        ("state = ?", "returned"),
        ("voting_closes_at = ?", None),
        ("voting_closes_at = ?", to_db(newsroom.clock.now + timedelta(seconds=1))),
    ):
        newsroom.db.execute(f"UPDATE matchup SET {change} WHERE id = ?", (value, duel))
        assert face(newsroom) is None, (change, value)
        newsroom.db.execute("UPDATE matchup SET state = 'published', voting_closes_at = ? WHERE id = ?", (closes, duel))
        assert face(newsroom)


@pytest.mark.parametrize(
    ("damage", "hidden"),
    [
        ("UPDATE painting_source SET source_id = source_id + 1000 WHERE kind = 'entry'", ["en", "el"]),
        ("UPDATE painting_source SET source_id = source_id + 1000 WHERE kind = 'interview'", ["en"]),
        ("UPDATE painting_source SET source_id = source_id + 1000 WHERE kind = 'translation'", ["el"]),
        ("DELETE FROM painting_source WHERE kind = 'translation'", ["el"]),
        ("UPDATE translation SET language = 'fr'", ["el"]),
        ("UPDATE portrait SET editor_id = 'somebody'", ["en", "el"]),
        ("UPDATE interview SET editor_id = 'somebody'", ["en"]),
        ("UPDATE entry SET editor_id = 'somebody' WHERE editor_id = 'glm-5.3'", ["en", "el"]),
    ],
)
def test_a_missing_or_strange_row_hides(newsroom, painted, damage, hidden):
    assert newsroom.db.execute(damage).rowcount
    assert [language for language in ("en", "el") if face(newsroom, language=language) is None] == hidden


def test_an_answer_painting_is_seen_only_while_voting_is_open(newsroom):
    portrait_id = add_portrait(newsroom)
    duel, (entry_id, _) = add_duel(newsroom, hours=1)
    translation_id = translate(newsroom, "duel", duel)
    assert work_paintings(newsroom, Engine()) == "made"
    assert answer(newsroom, entry_id) and answer(newsroom, entry_id, "el")
    set_translation(newsroom, translation_id, "replaced")
    assert answer(newsroom, entry_id, "el") is None
    set_portrait(newsroom, portrait_id, "withdrawn")
    assert answer(newsroom, entry_id) is None
    set_portrait(newsroom, portrait_id, "public")
    for change in ("state = 'returned'", "voting_closes_at = NULL"):
        with transaction(newsroom.db):
            newsroom.db.execute("SAVEPOINT change")
            newsroom.db.execute(f"UPDATE matchup SET {change}")
            assert answer(newsroom, entry_id) is None
            newsroom.db.execute("ROLLBACK TO change")
    assert answer(newsroom, entry_id)
    later(newsroom, hours=1)  # no firing in between
    assert answer(newsroom, entry_id) is None


# The firing.


def test_an_answer_painting_is_gone_after_the_close(newsroom):
    add_portrait(newsroom)
    add_duel(newsroom, hours=1)
    work_paintings(newsroom, Engine())
    assert len(stored(newsroom, "answer")) == 1
    later(newsroom, minutes=59)
    work_paintings(newsroom, Engine())
    assert len(stored(newsroom, "answer")) == 1
    later(newsroom, minutes=1)
    configure(newsroom, paintings_enabled=False)
    assert work_paintings(newsroom, Engine()) is None
    assert stored(newsroom, "answer") == []
    assert rows(newsroom, "SELECT * FROM painting_source WHERE painting_id NOT IN (SELECT id FROM painting)") == []


def test_without_the_settings_closed_answers_are_still_deleted_and_nothing_is_painted(newsroom):
    add_portrait(newsroom)
    add_duel(newsroom, hours=1)
    work_paintings(newsroom, Engine())
    later(newsroom, hours=1)
    object.__setattr__(newsroom, "portal", None)
    engine = Engine()
    assert work_paintings(newsroom, engine) is None
    assert stored(newsroom, "answer") == [] and engine.calls == []


def test_open_duels_are_painted_first_then_the_missing_faces_then_the_longest_unchanged(newsroom):
    third = WRITERS[2]
    for editor in (EDITOR, OTHER, third):
        add_portrait(newsroom, editor)
    configure(newsroom, painting_faces=1)
    engine = Engine()
    for _ in range(3):
        work_paintings(newsroom, engine)
        later(newsroom, minutes=1)
    order = [row["editor_id"] for row in stored(newsroom)]
    assert sorted(order) == sorted([EDITOR, OTHER, third])
    # All three are due again: the oldest first. A missing one goes before them.
    for editor in (EDITOR, OTHER, third):
        add_interview(newsroom, editor=editor)
    add_portrait(newsroom, WRITERS[3])
    add_duel(newsroom, hours=1)
    engine = Engine()
    assert work_paintings(newsroom, engine) == "made"
    assert [call["answer"] for call in engine.calls] == [True, True, False]
    assert engine.calls[-1]["seed"] == zlib.crc32(WRITERS[3].encode())
    later(newsroom, minutes=1)
    engine = Engine()
    work_paintings(newsroom, engine)
    assert [call["seed"] for call in engine.calls] == [zlib.crc32(order[0].encode())]


def test_at_most_that_many_faces_and_the_rest_wait(newsroom):
    for editor in WRITERS[:4]:
        add_portrait(newsroom, editor)
    engine = Engine()
    assert work_paintings(newsroom, engine) == "made"
    assert len(engine.calls) == 2
    assert work_paintings(newsroom, engine) == "made"
    assert work_paintings(newsroom, engine) is None
    assert len(engine.calls) == 4


def test_greek_answers_are_painted_only_with_a_public_translation(newsroom):
    add_portrait(newsroom)
    duel, (_, _) = add_duel(newsroom, hours=1)
    work_paintings(newsroom, Engine())
    assert [row["language"] for row in stored(newsroom, "answer")] == ["en"]
    translate(newsroom, "duel", duel)
    engine = Engine()
    work_paintings(newsroom, engine)
    assert [row["language"] for row in stored(newsroom, "answer")] == ["en", "el"]
    assert engine.calls[0]["sentences"][0].startswith("λέξη")


def test_an_unchanged_painting_is_not_made_again(newsroom):
    add_portrait(newsroom)
    add_duel(newsroom, hours=1)
    work_paintings(newsroom, Engine())
    engine = Engine()
    assert work_paintings(newsroom, engine) is None
    assert engine.calls == []


def test_none_is_begun_that_could_end_after_the_minutes(newsroom):
    for editor in WRITERS[:3]:
        add_portrait(newsroom, editor)
    configure(newsroom, painting_minutes=5, painting_timeout_s=120, painting_faces=3)
    engine = Engine(during=lambda: later(newsroom, seconds=90))
    assert work_paintings(newsroom, engine) == "made"
    # Begun at 0, 90 and 180 seconds: the third ends at 300, not after it.
    assert len(engine.calls) == 3
    newsroom.db.execute("DELETE FROM painting")
    engine = Engine(during=lambda: later(newsroom, seconds=91))
    work_paintings(newsroom, engine)
    assert len(engine.calls) == 2
    assert engine.calls[0]["timeout_s"] == 120
    configure(newsroom, painting_timeout_s=300, painting_minutes=4)
    engine = Engine()
    assert work_paintings(newsroom, engine) == "waiting"
    assert engine.calls == []


def test_a_failure_is_noted_and_the_timer_tries_again_the_next_day_only(newsroom):
    add_portrait(newsroom)
    _, (entry_id, _) = add_duel(newsroom, hours=72)
    assert work_paintings(newsroom, Engine(fails="too slow")) == "failed"
    assert failures(newsroom) == [
        ("answer", "en", EDITOR, entry_id, "too slow"),
        ("face", "en", EDITOR, None, "too slow"),
    ]
    engine = Engine()
    add_interview(newsroom)  # the same painting all the same
    assert work_paintings(newsroom, engine) is None
    assert engine.calls == []
    later(newsroom, days=1)
    assert work_paintings(newsroom, engine) == "made"
    assert len(engine.calls) == 2


def test_the_day_of_a_failure_is_the_local_one_on_which_it_was_begun(newsroom):
    add_portrait(newsroom)
    newsroom.clock.now = START.replace(hour=21, minute=59)  # 23:59 in Athens
    work_paintings(newsroom, Engine(during=lambda: later(newsroom, minutes=2), fails="stopped"))
    assert one(newsroom, "SELECT day FROM painting_failure")["day"] == "2026-12-25"
    assert work_paintings(newsroom, Engine()) == "made"


def test_too_few_words_where_the_engine_gives_none(newsroom):
    add_portrait(newsroom)
    assert work_paintings(newsroom, Engine(result=False)) == "failed"
    assert failures(newsroom) == [("face", "en", EDITOR, None, "too_few_words")]
    assert stored(newsroom) == []


def test_one_made_makes_the_outcome_made(newsroom):
    add_portrait(newsroom)
    add_portrait(newsroom, OTHER)
    seeds = iter([None, "stopped"])

    def engine(*args, **kwargs):
        return Engine(fails=next(seeds))(*args, **kwargs)

    assert work_paintings(newsroom, engine) == "made"


@pytest.mark.parametrize(
    ("engine", "said"),
    [
        ({"result": False}, "too few words to paint with"),
        ({"fails": "too slow"}, "too slow"),
        ({"fails": "KeyError"}, "the painting program failed (KeyError)"),
    ],
)
def test_the_owners_command_says_a_reason_in_plain_words(newsroom, engine, said):
    add_portrait(newsroom)
    assert paint_faces(newsroom, EDITOR, Engine(**engine))[0] == f"face {EDITOR} en: failed: {said}"


def test_the_owners_command_hands_on_each_line_as_its_face_is_done(newsroom):
    add_portrait(newsroom)
    add_portrait(newsroom, OTHER)
    heard = []

    def engine(*args, **kwargs):
        if heard:
            raise KeyboardInterrupt
        return Engine()(*args, **kwargs)

    with pytest.raises(KeyboardInterrupt):
        paint_faces(newsroom, None, engine, say=heard.append)
    assert heard[0] == f"face {EDITOR} en: painted"


def test_the_owners_command_tries_always(newsroom):
    add_portrait(newsroom)
    add_portrait(newsroom, OTHER)
    configure(newsroom, paintings_enabled=False, painting_minutes=1, painting_faces=1)
    assert paint_faces(newsroom, EDITOR, Engine(fails="stopped")) == [
        f"face {EDITOR} en: failed: stopped",
        f"face {EDITOR} el: nothing to paint",
    ]
    assert failures(newsroom) == [("face", "en", EDITOR, None, "stopped")]
    engine = Engine()
    assert paint_faces(newsroom, EDITOR, engine)[0] == f"face {EDITOR} en: painted"
    assert paint_faces(newsroom, EDITOR, engine)[0] == f"face {EDITOR} en: painted"  # unchanged, painted again
    assert len(engine.calls) == 2 and len(stored(newsroom)) == 1
    engine = Engine()
    assert len(paint_faces(newsroom, None, engine)) == 4
    assert len(engine.calls) == 2


def test_the_command_refuses_a_model_without_a_public_portrait_and_missing_settings(newsroom):
    with pytest.raises(ValueError, match="nobody has no public portrait"):
        paint_faces(newsroom, "nobody", Engine())
    object.__setattr__(newsroom, "portal", None)
    with pytest.raises(ValueError):
        paint_faces(newsroom, None, Engine())


# Storing.


def test_a_painting_is_stored_whole_with_its_sources(newsroom, painted):
    (english, greek_face) = stored(newsroom)
    assert (english["editor_id"], english["portrait_id"], english["way"]) == (EDITOR, painted["portrait"], WAY)
    assert (english["small"], english["middle"], english["large"]) == (b"small", b"middle", b"large")
    assert (english["near"], english["near_place"]) == (b"near", 4)
    assert english["made_from"] == of(newsroom).digest
    assert english["painted_at"] == to_db(newsroom.clock.now)
    sources = rows(newsroom, "SELECT kind, source_id FROM painting_source WHERE painting_id = ?", greek_face["id"])
    assert sorted(tuple(row) for row in sources) == sorted(of(newsroom, language="el").sources)


def test_each_face_and_each_answer_is_found_as_its_own(newsroom):
    portraits = [add_portrait(newsroom), add_portrait(newsroom, OTHER)]
    _, entries = add_duel(newsroom, hours=1)
    work_paintings(newsroom, Engine())
    ids = {(row["kind"], row["editor_id"]): row["id"] for row in rows(newsroom, "SELECT * FROM painting")}
    assert len(ids) == len(portraits) + len(entries) == 4
    for editor, entry_id in zip((EDITOR, OTHER), entries):
        assert face(newsroom, editor)["id"] == ids["face", editor]
        assert answer(newsroom, entry_id)["id"] == ids["answer", editor]


def test_a_portrait_withdrawn_while_another_is_painted_is_passed_over(newsroom):
    add_portrait(newsroom)
    other = add_portrait(newsroom, OTHER)
    engine = Engine(during=lambda: set_portrait(newsroom, other, "withdrawn"))
    assert work_paintings(newsroom, engine) == "made"
    assert len(engine.calls) == 1 and failures(newsroom) == []


def test_a_failure_is_said_though_a_later_one_was_no_longer_wanted(newsroom):
    add_portrait(newsroom)
    add_portrait(newsroom, OTHER)
    add_duel(newsroom, hours=1)
    engine = Engine()

    def fails_then_the_voting_ends():
        engine.fails = "stopped" if len(engine.calls) == 1 else None
        if len(engine.calls) == 2:
            later(newsroom, hours=1)

    engine.during = fails_then_the_voting_ends
    configure(newsroom, painting_faces=0)
    assert work_paintings(newsroom, engine) == "failed"
    assert len(engine.calls) == 2 and stored(newsroom, "answer") == []


def test_an_answer_painting_has_one_picture(newsroom):
    add_portrait(newsroom)
    add_duel(newsroom, hours=1)
    work_paintings(newsroom, Engine())
    (row,) = stored(newsroom, "answer")
    assert row["large"] == b"answer"
    assert (row["small"], row["middle"], row["near"], row["near_place"]) == (None,) * 4


def test_the_new_painting_replaces_the_old_in_one_transaction(newsroom):
    add_portrait(newsroom)
    work_paintings(newsroom, Engine())
    # The whole row: a new painting may get the number of the one it replaces.
    old = [tuple(row) for row in stored(newsroom)]
    sources = [tuple(row) for row in rows(newsroom, "SELECT * FROM painting_source")]
    add_interview(newsroom)
    newsroom.db.execute(
        "CREATE TEMP TRIGGER no_source BEFORE INSERT ON painting_source BEGIN SELECT RAISE(ABORT, 'no'); END"
    )
    with pytest.raises(Exception, match="no"):
        work_paintings(newsroom, Engine())
    assert [tuple(row) for row in stored(newsroom)] == old
    assert [tuple(row) for row in rows(newsroom, "SELECT * FROM painting_source")] == sources
    newsroom.db.execute("DROP TRIGGER no_source")
    work_paintings(newsroom, Engine())
    assert len(stored(newsroom)) == 1
    assert rows(newsroom, "SELECT * FROM painting_source WHERE painting_id NOT IN (SELECT id FROM painting)") == []


def test_an_entry_whose_voting_closed_meanwhile_is_not_stored(newsroom):
    add_portrait(newsroom)
    add_duel(newsroom, hours=1)
    engine = Engine(during=lambda: later(newsroom, hours=1))
    work_paintings(newsroom, engine)
    assert engine.calls[0]["answer"]
    assert stored(newsroom, "answer") == [] and failures(newsroom) == []


def test_a_source_withdrawn_while_painting_leaves_it_hidden(newsroom):
    add_portrait(newsroom)
    interview_id = add_interview(newsroom)
    assert work_paintings(newsroom, Engine(during=lambda: set_withdrawn(newsroom, interview_id))) == "made"
    assert len(stored(newsroom)) == 1
    assert face(newsroom) is None
    work_paintings(newsroom, Engine())
    assert face(newsroom)


def test_a_portrait_withdrawn_while_painting_leaves_it_hidden(newsroom):
    portrait_id = add_portrait(newsroom)
    work_paintings(newsroom, Engine(during=lambda: set_portrait(newsroom, portrait_id, "withdrawn")))
    assert len(stored(newsroom)) == 1 and face(newsroom) is None


@pytest.mark.parametrize("remade", [False, True])
def test_a_translation_taken_away_while_painting_leaves_the_greek_face_hidden(newsroom, remade):
    portrait_id = add_portrait(newsroom)
    translation_id = translate(newsroom, "portrait", portrait_id)

    def take_away():
        set_translation(newsroom, translation_id, "replaced" if remade else "withdrawn")
        if remade:
            translate(newsroom, "portrait", portrait_id)

    def engine(picture, sentences, **options):
        during = take_away if sentences[0].startswith("λ") else None
        return Engine(during=during)(picture, sentences, **options)

    assert work_paintings(newsroom, engine) == "made"
    assert [row["language"] for row in stored(newsroom)] == ["en", "el"]
    assert face(newsroom, language="el") is None
    assert face(newsroom)


def test_the_engine_gets_the_picture_the_sentences_and_the_editors_seed(newsroom):
    add_portrait(newsroom, picture=b"the picture")
    engine = Engine()
    work_paintings(newsroom, engine)
    assert engine.calls == [
        {
            "picture": b"the picture",
            "sentences": ["I would be a gardener.", "I rise early."],
            "seed": zlib.crc32(EDITOR.encode()),
            "answer": False,
            "timeout_s": newsroom.portal.painting_timeout_s,
        }
    ]


def test_a_remade_translation_hides_the_old_greek_face_and_a_new_one_comes(newsroom, painted):
    old = face(newsroom, language="el")["made_from"]
    set_translation(newsroom, painted["greek"][0], "replaced")
    translate(newsroom, "portrait", painted["portrait"])
    assert face(newsroom, language="el") is None
    work_paintings(newsroom, Engine())
    assert face(newsroom, language="el")["made_from"] != old


def test_a_new_closed_duel_or_interview_leads_to_a_new_face(newsroom):
    add_portrait(newsroom)
    work_paintings(newsroom, Engine())
    for add in (lambda: add_duel(newsroom), lambda: add_interview(newsroom)):
        old = face(newsroom)["made_from"]
        add()
        assert face(newsroom)["made_from"] == old  # the old one stays until then
        assert work_paintings(newsroom, Engine()) == "made"
        assert face(newsroom)["made_from"] != old


def test_every_stroke_leads_to_its_sentence_piece_and_answer(newsroom):
    portrait_id = add_portrait(newsroom)
    interview_id = add_interview(newsroom, ("Rain.", "A jar. Full of it."))
    duel, (entry_id, _) = add_duel(newsroom, age=90)
    translate(newsroom, "portrait", portrait_id)
    work_paintings(newsroom, Engine())
    english, greek_face = (json.loads(row["strokes"]) for row in stored(newsroom))
    assert english["way"] == WAY
    assert english["pieces"] == [["portrait", portrait_id], ["interview", interview_id], ["duel", duel, entry_id]]
    assert english["strokes"][0] == [12.5, 13.2, 0.5, 1, 0, "I", [1, 2, 3, 4]]
    assert english["strokes"][1][3] == 0
    found = [english["sentences"][stroke[4]] for stroke in english["strokes"]]
    assert [(english["pieces"][piece][0], number, place, text) for piece, number, place, text, _ in found] == [
        ("portrait", None, 0, "I would be a gardener."),
        ("portrait", None, 1, "I rise early."),
        ("interview", 1, 0, "Rain."),
        ("interview", 2, 0, "A jar."),
        ("interview", 2, 1, "Full of it."),
        ("duel", None, 0, "The sea is calm."),
        ("duel", None, 1, "It waits for me."),
    ]
    assert all(original is None for *_, original in found)
    assert greek_face["sentences"][1] == [0, None, 1, "λέξη λέξη λέξη", "I rise early."]
    assert set(english) == {"way", "strokes", "sentences", "pieces"}


# The child process.


def _tell(picture):
    """Write the child's pid and priority to the path in `picture`, whole at once."""
    told = Path(picture.decode())
    told.with_suffix(".new").write_text(f"{os.getpid()} {os.nice(0)}")
    told.with_suffix(".new").rename(told)


def _sleeps(picture, sentences, *, seed, answer):
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    _tell(picture)
    time.sleep(60)


def _holds(picture, sentences, *, seed, answer):
    """A busy C call: no other thread of the child runs, and no handler in Python."""
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    _tell(picture)
    sum(repeat(1, 10**11))


def _finishes(picture, sentences, *, seed, answer):
    _tell(picture)


def _lingers(picture, sentences, *, seed, answer):
    """Gives its result, then does not exit."""
    _tell(picture)
    threading.Thread(target=time.sleep, args=(60,)).start()


def _ends(picture, sentences, *, seed, answer):
    if picture == b"exit":
        os._exit(3)
    if picture == b"raise":
        raise KeyError("model text")
    if picture == b"unpicklable":
        return threading.Lock()


def _until(true, seconds=30):
    end = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < end, "waited too long"
        time.sleep(0.02)


def _gone(pid):
    """Ended: no process, or one that only waits to be reaped."""
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] == "Z"
    except (FileNotFoundError, ProcessLookupError):  # the second when it ends between the opening and the reading
        return True


def _once_told(monkeypatch, told, then=lambda pid: None):
    """The time limit counts from when the child is at work, so that a loaded machine's slow spawn is not in it."""
    real = paintings.wait

    def wait(futures, timeout):
        _until(told.exists)
        then(int(told.read_text().split()[0]))
        return real(futures, timeout)

    monkeypatch.setattr(paintings, "wait", wait)


def test_a_child_that_is_too_slow_and_ignores_the_polite_signal_is_ended(tmp_path, monkeypatch):
    monkeypatch.setattr(brushwork, "paint", _sleeps)
    monkeypatch.setattr(paintings, "_GRACE_S", 60)  # only the parent can end it in time
    told = tmp_path / "pid"
    _once_told(monkeypatch, told)
    started = time.monotonic()
    with pytest.raises(EngineFailed) as failed:
        run_engine(str(told).encode(), ["A."], seed=1, answer=False, timeout_s=1)
    assert str(failed.value) == "too slow"
    assert time.monotonic() - started < 30  # not the 60 seconds the child would sleep
    pid, niceness = map(int, told.read_text().split())
    assert niceness == min(os.nice(0) + 15, 19)
    _until(lambda: _gone(pid), 5)


def test_a_child_ends_by_itself_after_its_time_even_in_a_busy_call(tmp_path, monkeypatch):
    monkeypatch.setattr(brushwork, "paint", _holds)
    monkeypatch.setattr(paintings, "_GRACE_S", 1)
    told = tmp_path / "pid"
    ended = []

    def stays_away(pid):
        """A parent that does not act on the time limit."""
        _until(lambda: _gone(pid), 10)
        ended.append(pid)

    _once_told(monkeypatch, told, stays_away)
    with pytest.raises(EngineFailed) as failed:
        run_engine(str(told).encode(), ["A."], seed=1, answer=False, timeout_s=4)
    assert str(failed.value) == "stopped"
    assert ended


def test_a_child_that_does_not_exit_after_its_result_is_not_waited_for_without_end(tmp_path, monkeypatch):
    monkeypatch.setattr(brushwork, "paint", _lingers)
    monkeypatch.setattr(paintings, "_GRACE_S", 1)
    told = tmp_path / "pid"
    _once_told(monkeypatch, told)
    started = time.monotonic()
    assert run_engine(str(told).encode(), ["A."], seed=1, answer=False, timeout_s=5) is None
    assert time.monotonic() - started < 30
    _until(lambda: _gone(int(told.read_text().split()[0])), 5)


def _parent(stand_in, told):
    """A newsroom's firing as far as the engine goes, to be killed."""
    brushwork.paint = stand_in
    if stand_in is _finishes:  # it has the result, and has not yet ended the child
        real = paintings.wait
        paintings.wait = lambda futures, timeout: (real(futures, timeout), Path(f"{told}.done").touch(), time.sleep(60))
    run_engine(str(told).encode(), ["A."], seed=1, answer=False, timeout_s=60)


@pytest.mark.parametrize("stand_in", [_sleeps, _finishes])
def test_a_child_ends_with_its_killed_parent_whether_at_work_or_finished(tmp_path, stand_in):
    told = tmp_path / "pid"
    parent = multiprocessing.get_context("spawn").Process(target=_parent, args=(stand_in, told))
    parent.start()
    try:
        _until(Path(f"{told}.done").exists if stand_in is _finishes else told.exists)
        pid = int(told.read_text().split()[0])
        assert not _gone(pid)
    finally:
        parent.kill()
        parent.join()
    try:
        _until(lambda: _gone(pid), 5)
    finally:
        if not _gone(pid):
            os.kill(pid, signal.SIGKILL)


def test_the_real_engine_paints_a_face_in_its_child_and_it_is_stored(newsroom):
    """The one test in which nothing stands in for the painting program."""
    sentence = "Quiet habits shape a clear voice in the morning."
    add_portrait(newsroom, words=" ".join([sentence] * 6), picture=_make_picture())
    assert work_paintings(newsroom) == "made", failures(newsroom)
    (row,) = stored(newsroom)
    for name, side in (("small", 240), ("middle", 640), ("large", 1120), ("near", 720)):
        with Image.open(io.BytesIO(row[name])) as image:
            assert (image.format, image.size) == ("WEBP", (side, side))
    kept = json.loads(row["strokes"])
    assert kept["way"] == WAY and len(kept["strokes"]) > 100
    assert all(stroke[5] and stroke[5] in sentence for stroke in kept["strokes"])
    assert face(newsroom)


def test_a_dead_or_raising_child_is_an_engine_failure(monkeypatch):
    monkeypatch.setattr(brushwork, "paint", _ends)
    for picture, reason in ((b"exit", "stopped"), (b"raise", "KeyError"), (b"unpicklable", "TypeError")):
        with pytest.raises(EngineFailed) as failed:
            run_engine(picture, ["A."], seed=1, answer=False, timeout_s=30)
        assert str(failed.value) == reason
    assert run_engine(b"none", ["A."], seed=1, answer=True, timeout_s=30) is None


def test_a_child_that_cannot_be_started_fails_this_painting_alone(newsroom, monkeypatch):
    def refuses(process):
        raise OSError("no more processes")

    monkeypatch.setattr(multiprocessing.context.SpawnProcess, "start", refuses)
    add_portrait(newsroom)
    add_portrait(newsroom, OTHER)
    assert work_paintings(newsroom) == "failed"
    assert failures(newsroom) == [("face", "en", EDITOR, None, "OSError"), ("face", "en", OTHER, None, "OSError")]


# What an open duel may not give away.


# All that the front desk may take from the paintings and the translations.
_ALLOWED = {
    "face_store.py": {("aiportal.paintings", name) for name in ("VISIBLE", "visible_answer", "visible_face")},
    "pages.py": {("aiportal.translations", name) for name in ("Piece", "shown")},
    "reading.py": {
        ("aiportal.translations", name)
        for name in ("Piece", "Translated", "piece_of", "public_translation", "texts_of")
    },
}
_NAMED = re.compile(r"\baiportal\.(paintings|translation)")


def _taken(source: str) -> tuple[set[tuple[str, str]], bool]:
    """What a front desk module imports by `from … import` from the paintings and the translations, as module and
    name; and whether its other code names them, or takes `aiportal` whole. Comments and docstrings do not count."""
    imports, whole = set(), False

    class Rest(ast.NodeTransformer):
        def visit_ImportFrom(self, node):
            # A relative import, as from a module that lies in aiportal/frontdesk.
            above = ["aiportal", "frontdesk"][: 3 - node.level] if node.level else []
            module = ".".join([*above, *filter(None, [node.module])])
            found = {(module, one.name) for one in node.names if _NAMED.match(f"{module}.{one.name}")}
            imports.update(found)
            return None if found else node

        def visit_Import(self, node):
            nonlocal whole
            whole = whole or any(one.name == "aiportal" for one in node.names)
            return node

        def visit_Expr(self, node):
            # A docstring, or another string that does nothing.
            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                return None
            return self.generic_visit(node)

    rest = ast.unparse(Rest().visit(ast.parse(source)))
    return imports, whole or _NAMED.search(rest) is not None


def test_no_table_or_note_of_a_failure_names_an_open_duels_author_to_the_front_desk(newsroom, g, caplog, capfd):
    def query(tables):
        return re.compile(rf"\b(FROM|JOIN|INTO|UPDATE)\s+({tables})\b", re.IGNORECASE)

    # `note` holds the newsroom's own notes, a stopped step's among them.
    failure = query("painting_failure|translation_failure|translator_rest|note")
    painting, translation = query("painting|painting_source"), query("translation|translation_part")
    assert failure.search("SELECT 1 FROM painting_failure") and failure.search("join translation_failure")
    assert failure.search("UPDATE translator_rest") and failure.search("insert into note")
    assert painting.search("FROM painting WHERE") and painting.search("join painting_source AS used")
    assert translation.search("FROM translation WHERE") and translation.search("JOIN translation_part")
    for source, imports in (
        ("from aiportal.paintings import x as z", {("aiportal.paintings", "x")}),
        ("def f():\n    from aiportal.translations import y", {("aiportal.translations", "y")}),
        ("from aiportal.translation_admin import y", {("aiportal.translation_admin", "y")}),
        ("from aiportal.paintings import *", {("aiportal.paintings", "*")}),
        ("from aiportal import db, paintings", {("aiportal", "paintings")}),
        ("from .. import translations", {("aiportal", "translations")}),
        ("from ..paintings import x", {("aiportal.paintings", "x")}),
    ):
        assert _taken(source) == (imports, False), source
    for source in (
        "import aiportal.paintings",
        "import aiportal.translations as t",
        "import aiportal",
        "import aiportal as a",
        "x = aiportal.paintings.x",
        'importlib.import_module("aiportal.paintings")',
        'importlib.import_module("aiportal." "translation_admin")',
    ):
        assert _taken(source) == (set(), True), source
    harmless = '"""Of `aiportal.paintings`."""\n# aiportal.translations\nfrom aiportal import db\nfrom . import feed\n'
    assert _taken(harmless + 'def f():\n    """aiportal.paintings"""') == (set(), False)
    modules = list((Path(paintings.__file__).parent / "frontdesk").rglob("*.py"))
    assert {path.name for path in modules} >= _ALLOWED.keys()
    for path in modules:
        name, source = path.name, path.read_text(encoding="utf-8")
        assert not failure.search(source), path
        assert name == "face_store.py" or not painting.search(source), path
        assert name in ("face_store.py", "reading.py") or not translation.search(source), path
        assert _taken(source) == (_ALLOWED.get(name, set()), False), path
    caplog.set_level(logging.DEBUG)
    add_portrait(newsroom)
    add_portrait(newsroom, OTHER)
    duel, _ = add_duel(newsroom, hours=1)
    configure(newsroom, translations_enabled=True)
    for translator in newsroom.portal.translators:
        g._behaviours[translator.id] = translated(translator.upstream_ids[0], lambda line: line)
    assert work_translations(newsroom, quiet=False) == "failed"
    assert work_paintings(newsroom, Engine(fails="stopped")) == "failed"
    assert any(kind == "answer" for kind, *_ in failures(newsroom))
    status = _status_of_database(
        newsroom.db, newsroom.config, newsroom.clock.now, newsroom.roster, None, portal=newsroom.portal
    )
    assert any(line.startswith(f"translation failed: duel {duel} ") for line in status)
    notes = [f"{row['kind']} {row['detail']}" for row in rows(newsroom, "SELECT * FROM note")]
    said = capfd.readouterr()
    everything = "\n".join([*status, *notes, caplog.text, said.out, said.err])
    authors = [editor for editor in newsroom.roster.editors if editor.id in (EDITOR, OTHER)]
    assert len(authors) == 2
    for editor in authors:
        assert editor.id not in everything
        assert editor.display_name not in everything
