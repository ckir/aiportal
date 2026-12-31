from contextlib import closing

import pytest
from frontdesk_data import (
    add_interview,
    add_matchup,
    add_portrait,
    add_translation,
    entry_ids,
    paragraphs,
)

from aiportal.db import open_db
from aiportal.frontdesk.reading import (
    Part,
    Reading,
    duel_readings,
    interview_readings,
    opening,
    original,
    portrait_reading,
)
from aiportal.sentences import split


@pytest.fixture
def db(tmp_path):
    with closing(open_db(tmp_path / "a.db")) as connection:
        yield connection


def parts_of(reading):
    return [part for paragraph in reading.paragraphs for part in paragraph]


@pytest.mark.parametrize("text", [
    "One. Two!\n\nThree?", "A line\nand its next.\nAnd more.", "  lead\n \t \nnext.  Two  blanks.", "No end mark",
    "Yes. Yes. Yes.", 'He said "No." Then left.', "Tab\there. A\u2028B.", "One\r\nline. Two.\r\n\r\nThree.",
])
def test_the_parts_are_the_sentences_and_the_text_is_untouched(text):
    reading = original(text)
    parts = [part for paragraph in reading.paragraphs for part in paragraph]
    assert [" ".join(part.text.split()) for part in parts] == [one.text for one in split(text)]
    assert [part.place for part in parts] == list(range(len(parts)))
    shown = ["".join(part.text + part.space for part in one).strip() for one in reading.paragraphs]
    assert shown == [paragraph.strip() for paragraph in paragraphs(text)]


def test_line_breaks_inside_and_between_sentences_are_kept():
    assert original("A line\nand its next.\nAnd\r\nmore.  Done.\n\nEnd.") == Reading(
        "en",
        (
            (Part(0, "A line\nand its next.", "\n"), Part(1, "And\nmore.", "  "), Part(2, "Done.", "")),
            (Part(3, "End.", ""),),
        ),
        None,
        None,
    )


@pytest.mark.parametrize("text", ["", " \n\n\t\n "])
def test_a_text_without_words_has_no_paragraphs(text):
    assert original(text) == Reading("en", (), None, None)


TEXTS = ("One\nline. Two.\n\nThree.", "Four. Five.", "Six.")


def test_a_translated_duel_is_greek_with_the_places_of_the_original(db):
    matchup = add_matchup(db, texts=TEXTS)
    add_translation(db, "duel", matchup, translator="Delta + Epsilon")
    entries = entry_ids(db, matchup)

    readings = duel_readings(db, matchup, "el")

    assert set(readings) == set(entries.values())
    assert readings[entries["alpha-1"]] == Reading(
        "el",
        (
            (Part(0, "Ελληνικά: One line.", " "), Part(1, "Ελληνικά: Two.", " ")),
            (Part(2, "Ελληνικά: Three.", " "),),
        ),
        "Delta + Epsilon",
        original(TEXTS[0]),
    )


def test_english_is_asked_for_and_given(db):
    matchup = add_matchup(db, texts=TEXTS)
    add_translation(db, "duel", matchup)
    assert list(duel_readings(db, matchup, "en").values()) == [original(text) for text in TEXTS]


def english_duel(db, matchup, texts=TEXTS):
    assert list(duel_readings(db, matchup, "el").values()) == [original(text) for text in texts]


@pytest.mark.parametrize("state", ["withdrawn", "replaced", "making"])
def test_a_translation_that_is_not_public_is_not_shown(db, state):
    matchup = add_matchup(db, texts=TEXTS)
    add_translation(db, "duel", matchup, state=state)
    english_duel(db, matchup)


def test_one_missing_text_leaves_the_whole_duel_english(db):
    matchup = add_matchup(db, texts=TEXTS)
    translation = add_translation(db, "duel", matchup)
    last = max(entry_ids(db, matchup).values())
    db.execute("DELETE FROM translation_part WHERE translation_id = ? AND text_id = ?", (translation, last))
    english_duel(db, matchup)


def test_a_text_changed_since_the_translation_leaves_the_whole_duel_english(db):
    matchup = add_matchup(db, texts=TEXTS)
    add_translation(db, "duel", matchup)
    db.execute("UPDATE entry SET text = 'Another.' WHERE id = ?", (max(entry_ids(db, matchup).values()),))
    english_duel(db, matchup, (*TEXTS[:2], "Another."))


def test_an_interview_is_read_by_position(db):
    add_interview(db, editor_id="beta-2")  # so that the second one's answer ids are not its positions
    interview = add_interview(db, texts=("First.", "Second."))
    assert interview_readings(db, interview, "el") == {1: original("First."), 2: original("Second.")}

    add_translation(db, "interview", interview)
    readings = interview_readings(db, interview, "el")

    assert [parts_of(readings[position])[0].text for position in (1, 2)] == ["Ελληνικά: First.", "Ελληνικά: Second."]
    assert [readings[position].original for position in (1, 2)] == [original("First."), original("Second.")]


def test_an_answer_that_is_missing_takes_no_other_place(db):
    interview = add_interview(db, texts=("First.", "Second."))
    db.execute("UPDATE interview_answer SET text = NULL, routed_via = NULL, accepted_at = NULL"
               " WHERE interview_id = ? AND position = 1", (interview,))
    for language in ("en", "el"):
        assert interview_readings(db, interview, language) == {2: original("Second.")}
    add_translation(db, "interview", interview)
    assert interview_readings(db, interview, "en") == {2: original("Second.")}
    readings = interview_readings(db, interview, "el")
    assert set(readings) == {2} and [part.text for part in parts_of(readings[2])] == ["Ελληνικά: Second."]


def test_one_changed_answer_leaves_the_whole_interview_english(db):
    interview = add_interview(db, texts=("First.", "Second."))
    add_translation(db, "interview", interview)
    db.execute("UPDATE interview_answer SET text = 'Other.' WHERE interview_id = ? AND position = 2", (interview,))
    assert interview_readings(db, interview, "el") == {1: original("First."), 2: original("Other.")}


def test_a_portrait_painted_again_shares_the_translation_of_its_words(db):
    first = add_portrait(db, words="I am sixty. I walk.", state="replaced")
    again = add_portrait(db, words="I am sixty. I walk.")
    add_translation(db, "portrait", first, translator="Delta")

    reading = portrait_reading(db, again, "el")

    assert [part.text for part in parts_of(reading)] == ["Ελληνικά: I am sixty.", "Ελληνικά: I walk."]
    assert (reading.language, reading.credit, reading.original) == ("el", "Delta", original("I am sixty. I walk."))
    assert portrait_reading(db, again, "en") == original("I am sixty. I walk.")


def test_an_untranslated_portrait_is_english(db):
    assert portrait_reading(db, add_portrait(db, words="I am sixty."), "el") == original("I am sixty.")


def test_what_is_unknown_gives_nothing(db):
    assert duel_readings(db, 99, "el") == {}
    assert interview_readings(db, 99, "el") == {}
    assert portrait_reading(db, 99, "el") is None
    assert portrait_reading(db, 2**70, "el") is None
    assert duel_readings(db, 2**70, "el") == {}
    assert interview_readings(db, 2**70, "el") == {}
    assert portrait_reading(db, add_portrait(db, state="words"), "el") is None


def test_the_opening_joins_lines_and_paragraphs():
    assert opening(original("One\ntwo.\n\nThree\tfour.")) == "One two. Three four."


def test_the_opening_is_cut_between_words_only_when_there_are_more():
    reading = original("One two.\n\nThree four five.")
    assert opening(reading, 5) == "One two. Three four five."
    assert opening(reading, 3) == "One two. Three…"
    assert opening(original(" ".join(["word"] * 29))) == " ".join(["word"] * 28) + "…"


def test_the_opening_of_a_greek_reading_is_greek(db):
    portrait = add_portrait(db, words="I am sixty.")
    add_translation(db, "portrait", portrait)
    assert opening(portrait_reading(db, portrait, "el"), 2) == "Ελληνικά: I…"
