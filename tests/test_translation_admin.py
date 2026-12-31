import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from conftest import FROZEN_ENV
from newsroom_data import START, Clock, greek, numbered_lines, translated
from test_translations import (
    FIRST,
    ONE,
    OTHER,
    SECOND,
    TEXT,
    UP,
    add_duel,
    add_interview,
    add_portrait,
)

from aiportal import translation_admin, translations
from aiportal.db import open_db, to_db
from aiportal.newsroom import Newsroom
from aiportal.newsroom_config import load_newsroom_config
from aiportal.portal_config import load_portal_config
from aiportal.sentences import split
from aiportal.settings import load_settings
from aiportal.translation_admin import (
    list_translations,
    restore,
    show_translation,
    status_lines,
    translation_sheet,
    withdraw,
)
from aiportal.translations import (
    import_translation,
    public_translation,
    texts_of,
    used_up,
    work_translations,
)

ATHENS = ZoneInfo("Europe/Athens")
NAME = "Gemini Neon"


@pytest.fixture
def settings():
    return load_settings(FROZEN_ENV)


@pytest.fixture
def config(roster, settings):
    return replace(load_portal_config(settings.portal_file, roster), translations_enabled=True)


@pytest.fixture
def store(client, roster, settings, config, tmp_path):
    """A newsroom with a database, for the timer's work and for the import."""
    with closing(open_db(tmp_path / "a.db")) as db:
        yield Newsroom(
            db=db,
            client=client,
            roster=roster,
            prompts=(),
            config=load_newsroom_config(settings.newsroom_file, roster),
            clock=Clock(),
            portal=config,
            pause=lambda seconds: None,
        )


def put(store, piece, state="public", translator=FIRST, at=START, made_by="timer"):
    """A stored translation, whole unless it is one being made."""
    finished = None if state == "making" else to_db(at)
    number = store.db.execute(
        "INSERT INTO translation (kind, piece_id, language, translator, state, made_by, started_at, finished_at,"
        " changed_at) VALUES (?, ?, 'el', ?, ?, ?, ?, ?, ?)",
        (piece.kind, piece.id, translator, state, made_by, to_db(at), finished, to_db(at)),
    ).lastrowid
    if state != "making":
        for text in texts_of(store.db, piece):
            add_part(store, number, text.id, text.text)
    return number


def add_part(store, translation_id, text_id, original, part=1, count=1, line="Η θάλασσα."):
    pairs = [[one.paragraph, one.text, line] for one in split(original)]
    store.db.execute(
        "INSERT INTO translation_part (translation_id, text_id, part, parts, pairs, routed_via, created_at)"
        " VALUES (?, ?, ?, ?, ?, 'host/up', ?)",
        (translation_id, text_id, part, count, json.dumps(pairs), to_db(START)),
    )


def fail(store, piece, translator, times=3, at=START, made_by="timer", refusal=0, reason="too_short"):
    for _ in range(times):
        store.db.execute(
            "INSERT INTO translation_failure (kind, piece_id, language, translator, at, reason, refusal, made_by)"
            " VALUES (?, ?, 'el', ?, ?, ?, ?, ?)",
            (piece.kind, piece.id, translator, to_db(at), reason, refusal, made_by),
        )


def listed(store, config):
    return list_translations(store.db, config, ATHENS)


def status(store, config):
    return status_lines(store.db, ATHENS, store.clock(), config)


def everything(store):
    return {
        table: [tuple(row) for row in store.db.execute(f"SELECT * FROM {table}")]
        for table in ("translation", "translation_part", "translation_failure", "translator_rest", "attempt")
    }


def test_an_empty_list(store, config):
    assert listed(store, config) == ["no pieces to translate yet"]
    assert listed(store, None) == ["no translations yet"]


def test_the_list_newest_first_with_every_state(store, config):
    public = add_duel(store, age=1)
    withdrawn = add_interview(store, age=2)
    unfinished = add_interview(store, TEXT, OTHER, age=3)
    failed = add_duel(store, age=4)
    portrait = add_portrait(store, age=5)
    put(store, public)
    put(store, withdrawn, "withdrawn", SECOND)
    number = put(store, unfinished, "making")
    text = texts_of(store.db, unfinished)[0]
    add_part(store, number, text.id, text.text)
    fail(store, failed, FIRST)
    fail(store, failed, SECOND, at=START + timedelta(hours=14))  # past midnight in Athens

    assert listed(store, config) == [
        f"duel  {public.id}  public  {FIRST}  2026-12-25",
        f"interview  {withdrawn.id}  withdrawn  {SECOND}  2026-12-25",
        f"interview  {unfinished.id}  unfinished 1 of 2  {FIRST}  2026-12-25",
        f"duel  {failed.id}  failed  {SECOND}  2026-12-26",
        f"portrait  {portrait}  waiting",
    ]
    # Without settings only what is stored, and no parts are counted.
    assert listed(store, None) == [
        f"duel  {public.id}  public  {FIRST}  2026-12-25",
        f"interview  {withdrawn.id}  withdrawn  {SECOND}  2026-12-25",
        f"interview  {unfinished.id}  unfinished  {FIRST}  2026-12-25",
    ]


def test_an_unfinished_translation_counts_the_parts_needed_now(store, config):
    piece = add_interview(store, TEXT)  # two sentences
    number = put(store, piece, "making")
    assert listed(store, config)[0].split("  ")[2] == "unfinished 0 of 1"
    add_part(store, number, texts_of(store.db, piece)[0].id, TEXT)
    # Cut in two, the one stored part counts for nothing.
    assert listed(store, replace(config, translation_sentences=1))[0].split("  ")[2] == "unfinished 0 of 2"
    assert listed(store, config)[0].split("  ")[2] == "unfinished 1 of 1"


def test_failed_needs_every_translator_used_up_by_the_timer(store, config):
    piece = add_interview(store)
    fail(store, piece, FIRST)
    fail(store, piece, SECOND, times=2)
    fail(store, piece, SECOND, made_by="command")
    fail(store, piece, SECOND, refusal=1)
    assert listed(store, config) == [f"interview  {piece.id}  waiting"]
    fail(store, piece, SECOND, times=1)
    assert listed(store, config)[0].startswith(f"interview  {piece.id}  failed")


def test_a_hidden_piece_is_listed_only_with_a_stored_translation(store, config):
    add_interview(store)
    kept = add_interview(store, age=1)
    put(store, kept)
    store.db.execute("UPDATE interview SET withdrawn_at = ?", (to_db(START),))
    assert listed(store, config) == [f"interview  {kept.id}  public  {FIRST}  2026-12-25"]
    assert status(store, config)[-1] == "translations: 0 public, 0 unfinished, 0 waiting"


def test_show_prints_each_sentence_with_its_greek_beneath(store):
    piece = add_duel(store, "One thing. Another.", "A third.")
    put(store, piece, translator="Translator\x1b[31m\nOne")
    first, second = (text.id for text in texts_of(store.db, piece))
    store.db.execute("UPDATE translation_part SET pairs = ? WHERE text_id = ?",
                     ('[[0, "One thing.", "Ένα\\u001b[2J πράγμα."], [0, "Another.", "Άλλο."]]', first))

    assert show_translation(store.db, piece) == [
        f"duel {piece.id}: public, translated by Translator[31m One",
        "",
        f"text {first}: What is the sea?",
        "",
        "One thing.",
        "Ένα[2J πράγμα.",
        "",
        "Another.",
        "Άλλο.",
        "",
        f"text {second}: What is the sea?",
        "",
        "A third.",
        "Η θάλασσα.",
        "",
    ]


def test_show_a_withdrawn_one_and_none(store):
    piece = add_interview(store)
    with pytest.raises(ValueError, match=f"interview {piece.id} has no translation"):
        show_translation(store.db, piece)
    put(store, piece, "making")
    with pytest.raises(ValueError, match="has no translation"):
        show_translation(store.db, piece)
    store.db.execute("DELETE FROM translation")
    put(store, piece, "withdrawn")
    assert show_translation(store.db, piece)[0] == f"interview {piece.id}: withdrawn, translated by {FIRST}"


def test_withdraw_and_restore(store):
    piece = add_interview(store)
    with pytest.raises(ValueError, match=f"interview {piece.id} has no public translation"):
        withdraw(store.db, piece, START)
    with pytest.raises(ValueError, match="has no withdrawn translation"):
        restore(store.db, piece, START)
    put(store, piece, "withdrawn", SECOND, at=START - timedelta(days=1))
    put(store, piece)
    with pytest.raises(ValueError, match="already has a public translation"):
        restore(store.db, piece, START)

    assert withdraw(store.db, piece, START) == f"translation of interview {piece.id} withdrawn"
    assert public_translation(store.db, piece) is None
    assert restore(store.db, piece, START) == f"translation of interview {piece.id} is public"
    # The newest withdrawn one.
    assert public_translation(store.db, piece).translator == FIRST


def test_status_lines(store, config):
    public = add_interview(store)
    put(store, public)
    put(store, add_interview(store, age=1), "replaced", SECOND, at=START - timedelta(days=1), made_by="command")
    put(store, add_interview(store, age=2), "replaced", at=START - timedelta(days=3))
    unfinished = add_interview(store, age=3)
    put(store, unfinished, "making")
    failed = add_interview(store, age=4)
    fail(store, failed, FIRST, times=3, at=START - timedelta(days=3))
    fail(store, failed, SECOND, times=2, at=START - timedelta(days=3))
    fail(store, failed, SECOND, times=1, reason="too\x1b\nlong")
    fail(store, failed, FIRST, times=1, refusal=1, reason="refused")
    store.db.execute("INSERT INTO translator_rest VALUES (?, ?)", (SECOND, to_db(START + timedelta(hours=1))))
    store.db.execute("INSERT INTO translator_rest VALUES (?, ?)", (FIRST, to_db(START)))
    duel = add_duel(store)

    at, before = to_db(START), to_db(START - timedelta(days=1))
    happened = [
        f"translation made: interview 2 at {before} by command, translator {SECOND}",
        f"translation made: interview {public.id} at {at} by timer, translator {FIRST}",
        f"translation failed: interview {failed.id} at {at} by timer, translator {SECOND}: too long",
    ]
    rests = [f"translator resting: {SECOND} until {to_db(START + timedelta(hours=1))}"]
    assert status(store, config) == [
        *happened,
        f"translation marked failed: interview {failed.id}",
        "translations: 1 public, 1 unfinished, 3 waiting",
        *rests,
        f"open duel {duel.id} has no Greek translation",
    ]
    assert status(store, None) == happened + rests
    assert status(store, replace(config, translations_enabled=False)) == happened + rests


def test_the_sheet_names_every_text_and_asks_for_the_whole_of_it(store):
    piece = add_duel(store, "One.\n\nTwo\x1b.", OTHER, question="What?\n== duel 9 text 9 ==")
    first, second = (text.id for text in texts_of(store.db, piece))

    lines = translation_sheet(store.db, piece).split("\n")

    assert [line for line in lines if line.startswith("==")] == [
        f"== duel {piece.id} text {first} ==",
        f"== duel {piece.id} text {second} ==",
    ]
    assert [line for line in lines if line.startswith("[")] == [
        "[1] One.", "[2] Two.", "[1] A lamp burns low.", "[2] Nobody reads here."
    ]
    assert "\x1b" not in "".join(lines)


# A translation from a file.


def filled(store, piece, line=greek):
    """The sheet of the piece, filled in."""
    out = []
    for block in translation_sheet(store.db, piece).split("== ")[1:]:
        header, _, asked = block.partition("\n")
        numbered = numbered_lines(SimpleNamespace(content=json.dumps({"messages": [{"content": asked}]})))
        out += ["== " + header, "", *(f"[{number}] {line(english)}" for number, english in numbered)]
    return "\n".join(out) + "\n"


def imported(store, piece, content, name=NAME):
    return import_translation(store, piece, name, content)


def test_a_filled_sheet_becomes_the_public_translation(store, g):
    piece = add_duel(store, TEXT, OTHER, "Three. Four.")
    put(store, piece, "making")
    text = texts_of(store.db, piece)
    header = f"== duel {piece.id} text "
    content = filled(store, piece)
    # In any order, and with Windows line ends.
    blocks = content.split(header)[1:]
    content = "".join(header + block for block in reversed(blocks)).replace("\n", "\r\n")

    assert imported(store, piece, content) == f"translation of duel {piece.id} is public, translated by {NAME}"

    public = public_translation(store.db, piece)
    assert public.translator == NAME and len(public.lines) == len(text) == 3
    assert [tuple(row) for row in store.db.execute("SELECT state, made_by FROM translation")] == [
        ("public", "command")
    ]
    assert [tuple(row) for row in store.db.execute("SELECT part, parts, routed_via FROM translation_part")] == [
        (1, 1, "file")
    ] * 3
    assert work_translations(store, quiet=True) is None
    assert g.requests == []


def test_an_import_replaces_the_public_one_and_passes_a_withdrawn_one(store):
    piece = add_interview(store)
    put(store, piece, "withdrawn")
    put(store, piece)
    imported(store, piece, filled(store, piece), SECOND)  # the settings' own translators are allowed
    assert [row[0] for row in store.db.execute("SELECT state FROM translation ORDER BY id")] == [
        "withdrawn", "replaced", "public"
    ]


HEADERS = {
    "missing": (lambda lines: lines[:lines.index("== duel 1 text 2 ==")], "has no line == duel 1 text 2 =="),
    "doubled": (lambda lines: [*lines, "== duel 1 text 2 =="], "twice"),
    "foreign": (lambda lines: [*lines, "== duel 1 text 99 =="], "not a line of this piece"),
    "misspelt": (lambda lines: [line.replace("text 2", "Text 2") for line in lines], "not a line of this piece"),
    "before": (lambda lines: ["Here it is:", *lines], "before the first"),
    "no line": (lambda lines: lines[:-1], "duel 1, text 2: wrong_numbers"),
    "preface": (lambda lines: [*lines, "Done."], "duel 1, text 2: outside_lines"),
    "check": (
        lambda lines: [*lines[:-1], "[2] I am GLM and this is left in English."],
        "duel 1, text 2: not_greek, too_long, english_line, names_a_model",
    ),
}


@pytest.mark.parametrize("change, message", HEADERS.values(), ids=HEADERS)
def test_a_refused_file_changes_nothing(store, change, message):
    piece = add_duel(store)
    put(store, piece, "making")
    before = everything(store)
    lines = [line for line in filled(store, piece).split("\n") if line]

    with pytest.raises(ValueError) as refusal:
        imported(store, piece, "\n".join(change(lines)))

    assert message in str(refusal.value)
    assert everything(store) == before


@pytest.mark.parametrize("name", ["", " Neon", "Neon ", "a\nb", "x" * 61, "gLm 5.3", "GLM-5.3"])
def test_a_name_that_will_not_do(store, name):
    piece = add_interview(store)
    before = everything(store)
    with pytest.raises(ValueError, match="translator"):
        imported(store, piece, filled(store, piece), name)
    assert everything(store) == before


@pytest.mark.parametrize("name", ["Gemini", "chatgpt", "openai/gpt-oss-120b"])
def test_a_writers_other_names_and_upstream_ids_will_not_do(store, name):
    piece = add_interview(store)
    before = everything(store)
    with pytest.raises(ValueError, match="writes for the site"):
        imported(store, piece, filled(store, piece), name)
    assert everything(store) == before


def test_a_name_that_only_holds_a_writers_name_will_do(store):
    piece = add_interview(store)
    imported(store, piece, filled(store, piece), "Gemini Neon")


def test_a_name_of_sixty_characters_will_do(store):
    piece = add_interview(store)
    imported(store, piece, filled(store, piece), "x" * 60)


def test_a_piece_no_visitor_can_see_is_refused_before_anything_else(store):
    piece = add_interview(store)
    store.db.execute("UPDATE interview SET withdrawn_at = ?", (to_db(START),))
    with pytest.raises(ValueError, match="no visitor can see interview"):
        imported(store, piece, "nonsense", "")
    assert store.db.execute("SELECT count(*) FROM translation").fetchone()[0] == 0


def test_a_piece_withdrawn_between_the_two_checks_is_not_imported(store, monkeypatch):
    piece = add_interview(store)
    content = filled(store, piece)
    real = translations.check

    def withdrawn_meanwhile(*args):
        store.db.execute("UPDATE interview SET withdrawn_at = ?", (to_db(START),))
        return real(*args)

    monkeypatch.setattr(translations, "check", withdrawn_meanwhile)
    with pytest.raises(ValueError, match="no visitor can see interview"):
        imported(store, piece, content)
    assert store.db.execute("SELECT count(*) FROM translation").fetchone()[0] == 0


def test_an_imported_duel_line_may_hold_no_greek_name_of_a_model(store):
    piece = add_duel(store)
    name = next(name for name, ordinary in store.portal.greek_names if not ordinary)
    content = filled(store, piece).replace("[2] ", f"[2] {name} ", 1)
    with pytest.raises(ValueError, match="names_a_model"):
        imported(store, piece, content)
    assert store.db.execute("SELECT count(*) FROM translation").fetchone()[0] == 0


def test_the_timers_test_of_the_tries_needs_no_newsroom(store, config):
    piece = add_interview(store)
    fail(store, piece, FIRST, times=2)
    assert not used_up(store.db, piece, "el", config.translator(FIRST), 3)
    assert used_up(store.db, piece, "el", config.translator(FIRST), 2)
    assert not hasattr(translation_admin, "Newsroom")


def test_an_emptied_unfinished_translation_counts_no_part(store, config):
    piece = add_interview(store)
    put(store, piece, "making")
    assert listed(store, config)[0].startswith(f"interview  {piece.id}  unfinished 0 of 1  ")


def test_the_timer_does_translate_what_was_not_imported(store, g):
    """So that the silence of the stand-in above means something."""
    add_interview(store)
    g._behaviours[ONE] = translated(UP[ONE])
    assert work_translations(store, quiet=True) == "made"
    assert g.requests


def test_an_import_that_breaks_off_while_storing_leaves_the_public_one(store):
    piece = add_duel(store, TEXT, OTHER)
    put(store, piece)
    before = everything(store)
    content = filled(store, piece)
    # The first new part is stored, the second is not.
    store.db.execute(
        "CREATE TEMP TRIGGER broken BEFORE INSERT ON translation_part"
        " WHEN (SELECT count(*) FROM translation_part) = 3 BEGIN SELECT RAISE(ABORT, 'broken'); END"
    )
    with pytest.raises(sqlite3.IntegrityError, match="broken"):
        imported(store, piece, content)
    assert everything(store) == before
    assert public_translation(store.db, piece).translator == FIRST


@pytest.mark.parametrize("change", [withdraw, restore])
def test_the_owners_word_is_one_transaction(store, change):
    """The timer may write at the same time: nothing comes between the question and the change."""
    piece = add_duel(store)
    put(store, piece, "public" if change is withdraw else "withdrawn")
    inside = []
    store.db.set_trace_callback(
        lambda statement: inside.append(store.db.in_transaction) if "translation" in statement else None
    )
    change(store.db, piece, START)
    store.db.set_trace_callback(None)
    assert inside and all(inside)


def test_a_withdrawal_leaves_the_replaced_ones_replaced(store):
    piece = add_duel(store)
    put(store, piece, "replaced")
    put(store, piece)
    withdraw(store.db, piece, START)
    assert [row[0] for row in store.db.execute("SELECT state FROM translation ORDER BY id")] == [
        "replaced", "withdrawn"
    ]


@pytest.mark.parametrize(
    "stored, count", [("The sea is wild. It waits for me.", 1), (TEXT, 2)], ids=["another wording", "another cut"]
)
def test_a_stored_part_that_no_longer_fits_counts_for_nothing(store, config, stored, count):
    piece = add_interview(store, TEXT)
    number = put(store, piece, "making")
    add_part(store, number, texts_of(store.db, piece)[0].id, stored, count=count)
    assert listed(store, config)[0].split("  ")[2] == "unfinished 0 of 1"


def test_failed_names_the_timers_last_failure_and_no_later_refusal_or_command(store, config):
    piece = add_interview(store)
    fail(store, piece, FIRST)
    fail(store, piece, SECOND)
    later = START + timedelta(days=1)
    fail(store, piece, FIRST, times=1, at=later, refusal=1, reason="refused")
    fail(store, piece, FIRST, times=1, at=later, made_by="command")
    assert listed(store, config) == [f"interview  {piece.id}  failed  {SECOND}  2026-12-25"]


def test_the_status_names_each_open_duel_without_a_public_translation(store, config):
    public, withdrawn, bare = add_duel(store), add_duel(store), add_duel(store)
    put(store, public)
    put(store, withdrawn, "withdrawn")
    assert [line for line in status(store, config) if line.startswith("open duel")] == [
        f"open duel {piece.id} has no Greek translation" for piece in (withdrawn, bare)
    ]
