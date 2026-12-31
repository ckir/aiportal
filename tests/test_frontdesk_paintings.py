"""The addresses of the paintings, and who may ask for them."""

import json
import re
import sqlite3
from datetime import date, timedelta
from zoneinfo import ZoneInfo

import pytest
from conftest import FROZEN_ENV
from flask import abort
from frontdesk_app import (
    CONFIG,
    COOKIE,
    NOT_FOUND,
    OLD_COOKIE,
    OPERATOR,
    SECRET,
    browser,
    page,
    reactions,
    remove_database,
    text_of,
    view_and_react,
)
from frontdesk_data import (
    T0,
    add_interview,
    add_matchup,
    add_painting,
    add_portrait,
    add_translation,
    entry_ids,
    painted_bytes,
)
from markupsafe import escape
from test_paintings import Engine
from werkzeug.exceptions import NotFound

from aiportal.frontdesk import face_store
from aiportal.frontdesk.app import create_app
from aiportal.frontdesk.identity import Signer
from aiportal.frontdesk.pages import snapshot, stroke_data
from aiportal.frontdesk.texts import text
from aiportal.newsroom import Newsroom
from aiportal.newsroom_config import load_newsroom_config, load_prompts
from aiportal.paintings import paint_faces
from aiportal.portal_config import load_portal_config
from aiportal.settings import load_settings

AUTHORS = {"alpha-1": "Alpha One", "beta-2": "Beta Two", "gamma-3": "Gamma Three"}
ANSWERS = ("Red is first. It is warm.", "Green comes next.", "Blue is last.")  # no author named
CLOSES = T0 + timedelta(hours=24)
SIGNER = Signer(SECRET)
SIZES = ("small", "middle", "large", "near")
# A bell, a delete and a C1 control: white space to nobody, so they stay in a stored sentence.
CONTROLS = "\x07\x7f\x9b"


def open_duel(db, *, languages=("en", "el"), **more):
    """An open duel with a painting of each answer in `languages`."""
    if db.execute("SELECT 1 FROM entry").fetchone() is None:
        # Entry ids that no other number in an answer can be taken for.
        spare = add_matchup(db, editors=("spare-1",), published_at=T0 - timedelta(days=9))
        db.execute("UPDATE entry SET id = 70000 WHERE matchup_id = ?", (spare,))
    for editor_id, name in AUTHORS.items():
        if db.execute("SELECT 1 FROM portrait WHERE editor_id = ?", (editor_id,)).fetchone() is None:
            add_portrait(db, editor_id=editor_id, display_name=name)
    matchup = add_matchup(db, **{"texts": ANSWERS} | more)
    translation = add_translation(db, "duel", matchup)
    for editor_id, entry in entry_ids(db, matchup).items():
        for language in languages:
            sources = [("entry", entry)] + ([("translation", translation)] if language == "el" else [])
            add_painting(db, editor_id=editor_id, language=language, entry_id=entry, sources=sources)
    return matchup


def full_face(db, language="en", **interview):
    """Alpha One's face of its portrait, a closed duel and an interview, each with its translation; the numbers."""
    made = {
        "portrait": add_portrait(db, words="I am sixty. I hold a compass.\n\nI wait."),
        "duel": add_matchup(db, published_at=T0 - timedelta(days=2), texts=["One. Two.", "Three.", "Four."]),
        "interview": add_interview(db, **{"texts": ["Yes. Perhaps.", "No."]} | interview),
    }
    translations = {kind: add_translation(db, kind, number) for kind, number in made.items()}
    sources = [("entry", entry_ids(db, made["duel"])["alpha-1"]), ("interview", made["interview"])]
    if language == "el":
        sources += [("translation", number) for number in translations.values()]
    add_painting(db, editor_id="alpha-1", language=language, sources=sources)
    return made | {"translations": translations}


def answer_addresses(matchup, position):
    """Every address of one answer's paintings, with the language of each."""
    base = f"/matchup/{matchup}/answers/{position}/"
    return [prefix + base + end for prefix, ends in (("", ("en.webp", "el.webp", "en.json", "el.json")),
                                                     ("/el", ("en.json", "el.json"))) for end in ends]


def face_addresses(editor_id, language):
    base = f"/paintings/{editor_id}/{language}/"
    return [base + f"{size}.webp" for size in SIZES] + [base + "strokes.json", "/el" + base + "strokes.json"]


def whole(response):
    return response.status_code, response.data, sorted(response.headers)


def refused_like_an_unknown_duel(client, matchup, positions=range(5), **request):
    for position in positions:
        for address, unknown in zip(answer_addresses(matchup, position), answer_addresses(999, position), strict=True):
            for method in ("get", "head"):
                answer, other = (getattr(client, method)(path, **request) for path in (address, unknown))
                assert answer.status_code == 404, address
                assert whole(answer) == whole(other), address
                assert "Set-Cookie" not in answer.headers


def order_of(db, matchup):
    """The authors in the order of the one reader who has voted in this duel."""
    [row] = [row for row in reactions(db) if row["matchup_id"] == matchup]
    names = {entry: editor_id for editor_id, entry in entry_ids(db, matchup).items()}
    return [names[int(number)] for number in row["entry_order"].split(",")]


def sent(path, client=None):
    response = (client or browser()).get(path)
    assert response.status_code == 200
    return json.loads(response.data)


# Who may see an answer painting.


@pytest.mark.parametrize("choice", ["1", "skip"])
def test_a_painting_of_an_open_duel_is_only_for_who_has_voted(app, db, clock, choice):
    matchup = open_duel(db)
    reader, other = browser(), browser("198.51.100.9")
    refused_like_an_unknown_duel(reader, matchup)

    assert view_and_react(reader, matchup, choice).status_code == 303
    order = order_of(db, matchup)
    assert order != sorted(order)  # so that the order of the entries' ids would show
    texts = dict(zip(AUTHORS, ANSWERS, strict=True))
    for position, editor_id in enumerate(order, 1):
        for language in ("en", "el"):
            response = reader.get(f"/matchup/{matchup}/answers/{position}/{language}.webp")
            assert response.status_code == 200
            assert response.data == painted_bytes("large", editor_id, language)
            for prefix in ("", "/el"):
                data = sent(f"{prefix}/matchup/{matchup}/answers/{position}/{language}.json", reader)
                said = " ".join(sentence[0 if language == "en" else 1] for sentence in data["sentences"])
                assert said == texts[editor_id]
    refused_like_an_unknown_duel(reader, matchup, (0, 4, 10**30))
    refused_like_an_unknown_duel(other, matchup)

    clock.now = CLOSES - timedelta(microseconds=1)
    assert reader.get(f"/matchup/{matchup}/answers/1/en.webp").status_code == 200
    clock.now = CLOSES
    assert db.execute("SELECT count(*) FROM painting").fetchone()[0] == 6  # still there
    refused_like_an_unknown_duel(reader, matchup)


def test_other_cookies_open_nothing_and_change_no_refusal(app, db):
    first, second = open_duel(db), open_duel(db)
    voter = browser()
    view_and_react(voter, first)
    refused_like_an_unknown_duel(voter, second)
    old = browser("198.51.100.9")
    old.set_cookie(OLD_COOKIE, SIGNER.reader_cookie("a" * 32))
    refused_like_an_unknown_duel(old, first)
    # A number of this site's own making, for this duel, that never voted in it.
    cookie = SIGNER.vote_cookie({first: "c" * 32})
    assert SIGNER.read_votes(cookie) == {first: "c" * 32}
    unvoted = browser("198.51.100.9")
    unvoted.set_cookie(COOKIE, cookie)
    refused_like_an_unknown_duel(unvoted, first)
    for name in (COOKIE, OLD_COOKIE):
        forged = browser("198.51.100.9")
        forged.set_cookie(name, "x.y")
        refused_like_an_unknown_duel(forged, first)


@pytest.mark.parametrize("headers", [
    {"Range": "bytes=0-3"},
    {"If-None-Match": "*"},
    {"If-None-Match": '"a-tag"'},
    {"If-Modified-Since": "Fri, 01 Jan 2100 00:00:00 GMT"},
])
def test_a_request_for_a_part_or_a_change_gets_the_same_refusal(app, db, headers):
    matchup = open_duel(db)
    refused_like_an_unknown_duel(browser(), matchup, headers=headers)
    assert whole(browser().get(f"/matchup/{matchup}/answers/1/en.webp", headers=headers)) == whole(
        browser().get("/matchup/999/answers/1/en.webp"))


def test_a_voter_known_by_the_old_cookie_sees_the_paintings(app, db):
    matchup = open_duel(db)
    order = ",".join(str(entry_ids(db, matchup)[editor_id]) for editor_id in ("beta-2", "gamma-3", "alpha-1"))
    db.execute(
        "INSERT INTO reaction (matchup_id, reader_id, kind, range_digest, counted, entry_order, created_at)"
        " SELECT id, ?, 'skip', 'digest', 1, ?, published_at FROM matchup WHERE id = ?", ("a" * 32, order, matchup))
    reader = browser()
    reader.set_cookie(OLD_COOKIE, SIGNER.reader_cookie("a" * 32))
    for position, editor_id in enumerate(("beta-2", "gamma-3", "alpha-1"), 1):
        response = reader.get(f"/matchup/{matchup}/answers/{position}/en.webp")
        assert response.data == painted_bytes("large", editor_id)
        assert "Set-Cookie" not in response.headers


def test_a_language_without_a_painting_is_refused_as_an_unknown_duel(app, db):
    matchup = open_duel(db, languages=("en",))
    reader = browser()
    view_and_react(reader, matchup)
    assert reader.get(f"/matchup/{matchup}/answers/1/en.webp").status_code == 200
    assert sent(f"/el/matchup/{matchup}/answers/1/en.json", reader)
    for end in ("matchup/{}/answers/1/el.webp", "matchup/{}/answers/1/el.json", "el/matchup/{}/answers/1/el.json"):
        answer, unknown = (reader.get("/" + end.format(number)) for number in (matchup, 999))
        assert answer.status_code == 404 and whole(answer) == whole(unknown)


def test_no_response_of_an_open_duel_holds_an_entry_id_or_a_name(app, db):
    matchup = open_duel(db)
    reader = browser()
    ids = [str(number) for number in entry_ids(db, matchup).values()]
    assert min(map(int, ids)) > 70000
    hidden = [*ids, *AUTHORS, *AUTHORS.values()]
    addresses = [address for position in range(5) for address in answer_addresses(matchup, position)]
    for address in addresses:
        response = reader.get(address)
        said = text_of(response) + str(response.headers)
        assert not [word for word in hidden if word in said]
    view_and_react(reader, matchup)
    seen = 0
    for address in addresses:
        response = reader.get(address)
        said = str(response.headers) + (text_of(response) if address.endswith(".json") else "")
        assert not [word for word in hidden if word in said]
        seen += response.status_code == 200
    assert seen == 18


def test_a_picture_has_one_address_and_strokes_one_in_each_language(app, db):
    matchup = open_duel(db)
    add_painting(db, editor_id="alpha-1")
    reader = browser()
    view_and_react(reader, matchup)
    ordinary = reader.get("/el/nothing")
    for path in (f"/matchup/{matchup}/answers/1/en.webp", "/paintings/alpha-1/en/small.webp"):
        assert reader.get(path).status_code == 200
        assert whole(reader.get("/el" + path)) == whole(ordinary)
    for path in (f"/matchup/{matchup}/answers/1/en.json", "/paintings/alpha-1/en/strokes.json"):
        assert reader.get(path).status_code == reader.get("/el" + path).status_code == 200


# The faces.


def test_the_four_sizes_give_their_own_bytes(app, db):
    full_face(db, "el")
    add_painting(db, editor_id="alpha-1")
    for language in ("en", "el"):
        for size in SIZES:
            response = browser().get(f"/paintings/alpha-1/{language}/{size}.webp")
            assert response.data == painted_bytes(size, "alpha-1", language)
            assert response.headers["Content-Type"] == "image/webp"
            assert response.headers["Cache-Control"] == "no-store"
        response = browser().get(f"/paintings/alpha-1/{language}/strokes.json")
        assert response.headers["Content-Type"] == "application/json"
        assert response.headers["Cache-Control"] == "no-store"


def test_what_does_not_exist_is_404(app, db):
    add_portrait(db)
    add_painting(db, editor_id="alpha-1")
    for path in (f"/matchup/{2**63}/answers/1/en.webp", f"/matchup/{2**63}/answers/1/en.json",
                 "/paintings/nobody-1/en/small.webp", "/paintings/nobody-1/en/strokes.json",
                 "/paintings/alpha-1/el/small.webp", "/paintings/alpha-1/el/strokes.json",
                 "/paintings/alpha-1/fr/small.webp", "/paintings/alpha-1/en/huge.webp", "/matchup/1/answers/-1/en.webp"):
        response = browser().get(path)
        assert response.status_code == 404 and NOT_FOUND in text_of(response), path
        assert response.headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize("source", ["portrait", "interview", "translation"])
def test_withdrawing_a_source_hides_the_painting_at_the_next_request(app, db, clock, source):
    made = full_face(db, "el")
    reader = browser()
    assert all(reader.get(path).status_code == 200 for path in face_addresses("alpha-1", "el"))
    assert face_store.faces(db, "el", clock.now).keys() == {"alpha-1"}
    if source == "interview":
        db.execute("UPDATE interview SET withdrawn_at = published_at WHERE id = ?", (made["interview"],))
    elif source == "portrait":
        db.execute("UPDATE portrait SET state = 'withdrawn' WHERE id = ?", (made["portrait"],))
    else:
        db.execute("UPDATE translation SET state = 'withdrawn' WHERE id = ?", (made["translations"]["duel"],))
    assert [reader.get(path).status_code for path in face_addresses("alpha-1", "el")] == [404] * 6
    assert face_store.faces(db, "el", clock.now) == {}


@pytest.mark.parametrize("source", ["portrait", "translation"])
def test_withdrawing_a_source_hides_an_answer_painting(app, db, clock, source):
    matchup = open_duel(db)
    reader = browser()
    view_and_react(reader, matchup)
    position = order_of(db, matchup).index("alpha-1") + 1
    entry = entry_ids(db, matchup)["alpha-1"]
    assert entry in face_store.answer_views(db, matchup, "el", clock.now)
    if source == "portrait":
        db.execute("UPDATE portrait SET state = 'withdrawn' WHERE editor_id = 'alpha-1'")
    else:
        db.execute("UPDATE translation SET state = 'withdrawn'")
    assert entry not in face_store.answer_views(db, matchup, "el", clock.now)
    for end in ("el.webp", "el.json"):
        assert reader.get(f"/matchup/{matchup}/answers/{position}/{end}").status_code == 404


def test_a_face_painted_again_is_found_under_the_same_address(app, db):
    add_portrait(db)
    before = add_painting(db, editor_id="alpha-1")
    assert browser().get("/paintings/alpha-1/en/small.webp").status_code == 200
    # Another model's painting takes the freed number.
    db.execute("DELETE FROM painting WHERE id = ?", (before,))
    add_portrait(db, editor_id="beta-2", display_name="Beta Two")
    assert add_painting(db, editor_id="beta-2") == before
    add_painting(db, editor_id="alpha-1")
    assert browser().get("/paintings/alpha-1/en/small.webp").data == painted_bytes("small", "alpha-1")


def test_a_greek_face_lists_its_credits_once_by_translation(db, clock):
    portrait = add_portrait(db)
    interview = add_interview(db)
    duel = add_matchup(db, published_at=T0 - timedelta(days=2))
    numbers = [add_translation(db, "interview", interview, translator="Zeta"),
               add_translation(db, "portrait", portrait, translator="Delta + Echo"),
               add_translation(db, "duel", duel, translator="Zeta")]
    sources = [("translation", number) for number in reversed(numbers)]
    add_painting(db, editor_id="alpha-1", language="el", near_place=7, sources=[
        ("interview", interview), ("entry", entry_ids(db, duel)["alpha-1"]), *sources])
    add_painting(db, editor_id="alpha-1", near_place=2)
    assert face_store.faces(db, "el", clock.now) == {
        "alpha-1": face_store.FaceView("alpha-1", "el", 7, ("Zeta", "Delta + Echo"))}
    assert face_store.faces(db, "en", clock.now) == {"alpha-1": face_store.FaceView("alpha-1", "en", 2, ())}


def test_a_greek_page_takes_the_english_face_where_there_is_no_other(app, db, clock):
    full_face(db, "el")
    add_portrait(db, editor_id="beta-2", display_name="Beta Two")
    add_painting(db, editor_id="beta-2")
    found = face_store.faces(db, "el", clock.now)
    assert {editor_id: face.language for editor_id, face in found.items()} == {"alpha-1": "el", "beta-2": "en"}
    assert face_store.faces(db, "en", clock.now).keys() == {"beta-2"}
    # The strokes do not fall back: they would not fit the picture.
    assert face_store.face_strokes(db, "beta-2", "el", clock.now) is None


def test_the_lists_read_no_picture_and_no_strokes(app, db, clock):
    matchup = open_duel(db)
    add_painting(db, editor_id="alpha-1")
    read = set()

    def note(action, table, column, *_):
        if action == sqlite3.SQLITE_READ and table == "painting":
            read.add(column)
        return sqlite3.SQLITE_OK

    db.set_authorizer(note)
    try:
        assert face_store.faces(db, "en", clock.now)
        assert face_store.answer_views(db, matchup, "en", clock.now) == set(entry_ids(db, matchup).values())
    finally:
        db.set_authorizer(None)
    assert "near_place" in read and not read & {*SIZES, "strokes"}


def test_the_store_itself_gives_nothing_of_a_closed_duel(app, db):
    matchup = open_duel(db)
    entry = entry_ids(db, matchup)["alpha-1"]
    for now, there in ((CLOSES - timedelta(microseconds=1), True), (CLOSES, False)):
        assert bool(face_store.answer_views(db, matchup, "en", now)) is there
        assert (face_store.answer_picture(db, entry, "en", now) is not None) is there
        assert (face_store.answer_strokes(db, entry, "en", now) is not None) is there


def test_the_face_of_the_day(app, db, clock):
    assert face_store.face_of_day({}, date(2026, 12, 25)) is None
    for editor_id, name in AUTHORS.items():
        add_portrait(db, editor_id=editor_id, display_name=name)
        add_painting(db, editor_id=editor_id)
    found = face_store.faces(db, "en", clock.now)
    days = [date(2026, 12, 25) + timedelta(days=number) for number in range(6)]
    chosen = [face_store.face_of_day(found, day).editor_id for day in days]
    assert set(chosen[:3]) == set(AUTHORS) and chosen[3:] == chosen[:3]
    turned = dict(reversed(found.items()))
    assert [face_store.face_of_day(turned, day).editor_id for day in days] == chosen
    for editors in (("alpha-1", "beta-2"), ("beta-2", "gamma-3")):
        open_duel(db, editors=editors, texts=ANSWERS[:2])
        now = face_store.faces(db, "en", clock.now)
        assert [face_store.face_of_day(now, day).editor_id for day in days] == chosen


# The stroke data as sent.


def test_the_strokes_of_a_face_as_sent(app, db):
    made = full_face(db)
    db.execute("UPDATE matchup SET prompt_text_el = 'Τι θα αλλάζατε;' WHERE id = ?", (made["duel"],))
    duel, interview = made["duel"], made["interview"]
    sentences = [["I am sixty.", None, 0, "w-0"], ["I hold a compass.", None, 0, "w-1"], ["I wait.", None, 0, "w-2"],
                 ["One.", None, 1, f"d{duel}-0"], ["Two.", None, 1, f"d{duel}-1"],
                 ["Yes.", None, 2, "a1-0"], ["Perhaps.", None, 2, "a1-1"], ["No.", None, 2, "a2-0"]]
    strokes = [[18.5, 12.25, 0.5, number % 2, number, sentence[0], [number, 10, 20, 30]]
               for number, sentence in enumerate(sentences)]
    english = [["Its description of itself", "/models/alpha-1", "en"],
               ["Matchup: What would you change?", "/models/alpha-1", "en"],
               ["Interview: On its existence", f"/interviews/{interview}", "en"]]
    greek = [[text("piece_portrait", "el"), "/el/models/alpha-1", "el"],
             [text("piece_duel", "el", title="Τι θα αλλάζατε;"), "/el/models/alpha-1", "el"],
             [text("piece_interview", "el", title="ΓΙΑ ΤΗΝ ΥΠΑΡΞΗ ΤΟΥ"), f"/el/interviews/{interview}", "el"]]
    for prefix, pieces in (("", english), ("/el", greek)):
        data = sent(f"{prefix}/paintings/alpha-1/en/strokes.json")
        assert data == {"strokes": strokes, "sentences": sentences, "pieces": pieces}
        assert list(data) == ["strokes", "sentences", "pieces"]


def test_the_strokes_of_an_answer_painting_as_sent(app, db):
    matchup = open_duel(db)
    reader = browser()
    view_and_react(reader, matchup)
    position = order_of(db, matchup).index("alpha-1") + 1
    data = sent(f"/el/matchup/{matchup}/answers/{position}/el.json", reader)
    assert data["sentences"] == [["Ελληνικά: Red is first.", "Red is first.", 0, f"a{position}-0"],
                                 ["Ελληνικά: It is warm.", "It is warm.", 0, f"a{position}-1"]]
    # Without a stored Greek prompt the whole label is the English one, and says so.
    assert data["pieces"] == [["Matchup: What would you change?", f"/el/matchup/{matchup}", "en"]]


def test_a_label_without_a_greek_title_is_english_throughout(app, db):
    made = full_face(db)
    db.execute("UPDATE interview SET group_title_el = ''")
    pieces = sent("/el/paintings/alpha-1/en/strokes.json")["pieces"]
    assert [(label, language) for label, _, language in pieces] == [
        (text("piece_portrait", "el"), "el"),
        ("Matchup: What would you change?", "en"),
        ("Interview: On its existence", "en"),
    ]
    assert pieces[2][1] == f"/el/interviews/{made['interview']}"


def test_no_control_character_reaches_the_json(app, db):
    duel = add_matchup(db, published_at=T0 - timedelta(days=2), prompt=f"Why{CONTROLS} so?",
                       texts=[f"One{CONTROLS} two.", "Three.", "Four."])
    db.execute("UPDATE matchup SET prompt_text_el = ? WHERE id = ?", (f"Γιατί{CONTROLS} έτσι;", duel))
    interview = add_interview(db, group_title=f"On{CONTROLS} it", group_title_el=f"Για{CONTROLS} αυτό")
    add_portrait(db, words=f"I am{CONTROLS} sixty.")
    sources = [("entry", entry_ids(db, duel)["alpha-1"]), ("interview", interview)]
    add_painting(db, editor_id="alpha-1", sources=sources)
    sources += [("translation", add_translation(db, "duel", duel))]
    add_painting(db, editor_id="alpha-1", language="el", sources=sources)
    for prefix in ("", "/el"):
        for language in ("en", "el"):
            address = f"{prefix}/paintings/alpha-1/{language}/strokes.json"
            said = json.dumps(sent(address), ensure_ascii=False) + text_of(browser().get(address))
            assert "One two." in said
            for mark in CONTROLS:
                # As it is and as JSON writes it.
                assert mark not in said and f"\\u{ord(mark):04x}" not in said


def test_a_piece_that_is_no_longer_to_be_seen_gives_no_strokes(app, db, clock):
    made = full_face(db)
    stored = face_store.face_strokes(db, "alpha-1", "en", clock.now)

    def data():
        with snapshot(db):
            return stroke_data(db, stored, editor_id="alpha-1", words=lambda name, **values: text(name, "en", **values),
                               address=lambda endpoint, **values: "/", language="en")

    assert data() is not None and not db.in_transaction
    db.execute("UPDATE interview SET withdrawn_at = published_at WHERE id = ?", (made["interview"],))
    assert data() is None
    stored["pieces"][2][1] = 999  # a row that is missing
    assert data() is None


@pytest.mark.parametrize("error", [NotFound, ValueError, sqlite3.OperationalError])
@pytest.mark.parametrize("rolled_back", [False, True])  # as SQLite does by itself after some errors
def test_a_snapshot_ends_whatever_happens_inside(db, error, rolled_back):
    with pytest.raises(error), snapshot(db):
        db.execute("SELECT count(*) FROM painting").fetchone()
        assert db.in_transaction
        if rolled_back:
            db.execute("ROLLBACK")
        if error is NotFound:
            abort(404)
        raise error
    assert not db.in_transaction
    add_portrait(db)
    with snapshot(db):
        assert db.in_transaction
        assert db.execute("SELECT count(*) FROM portrait").fetchone()[0] == 1
    assert not db.in_transaction


def without_element(addresses, client):
    """The sentences of these strokes whose element is not on the page they name, or holds another text there.

    A Greek page shows what `add_translation` makes of each English sentence."""
    missing, checked = set(), 0
    for address in addresses:
        data = sent(address, client)
        for said, original, piece, element in data["sentences"]:
            href = data["pieces"][piece][1]
            checked += 1
            # A sentence with an original is Greek, one without is English.
            if href.startswith("/el/"):
                shown = said if original else "Ελληνικά: " + said
            else:
                shown = original or said
            if f'<span id="{element}">{escape(shown)}</span>' not in page(href, client):
                missing.add((href, element))
    assert checked
    return missing


@pytest.mark.parametrize("prefix", ["", "/el"])
def test_every_sentence_of_a_face_has_its_element_on_the_page_it_leads_to(app, db, prefix):
    full_face(db, "el")
    add_painting(db, editor_id="alpha-1", sources=[
        (row["kind"], row["source_id"]) for row in db.execute("SELECT * FROM painting_source").fetchall()
        if row["kind"] != "translation"])
    addresses = [f"{prefix}/paintings/alpha-1/{language}/strokes.json" for language in ("en", "el")]
    assert without_element(addresses, browser()) == set()


@pytest.mark.parametrize("prefix", ["", "/el"])
def test_a_face_painted_past_an_unanswered_question_leads_to_the_answered_one(app, db, client, roster, clock, prefix):
    """The program's own painting, not `add_painting`: the numbers of the answers are its to give."""
    portrait = add_portrait(db)
    interview = add_interview(db, texts=["Never said.", "No. Never."])
    db.execute("UPDATE interview_answer SET text = NULL, accepted_at = NULL WHERE position = 1")
    add_translation(db, "portrait", portrait)
    add_translation(db, "interview", interview)
    settings = load_settings(FROZEN_ENV)
    newsroom = Newsroom(db=db, client=client, roster=roster, prompts=load_prompts(settings.prompts_file),
                        config=load_newsroom_config(settings.newsroom_file, roster), clock=clock,
                        portal=load_portal_config(settings.portal_file, roster))
    assert paint_faces(newsroom, "alpha-1", Engine()) == ["face alpha-1 en: painted", "face alpha-1 el: painted"]

    addresses = [f"{prefix}/paintings/alpha-1/{language}/strokes.json" for language in ("en", "el")]
    assert without_element(addresses, browser()) == set()
    for address in addresses:
        data = sent(address)
        led = [data["pieces"][piece][1] for _, _, piece, _ in data["sentences"]]
        assert led.count(f"{prefix}/interviews/{interview}") == 2


@pytest.mark.parametrize("prefix", ["", "/el"])
@pytest.mark.parametrize("choice", ["1", "skip"])
def test_every_sentence_of_an_answer_painting_has_its_element_on_the_duels_page(app, db, prefix, choice):
    matchup = open_duel(db)
    reader = browser()
    view_and_react(reader, matchup, choice)
    addresses = [f"{prefix}/matchup/{matchup}/answers/{position}/{language}.json"
                 for position in (1, 2, 3) for language in ("en", "el")]
    assert without_element(addresses, reader) == set()


@pytest.mark.parametrize(("prefix", "language"), [("", "en"), ("/el", "el")])
def test_the_strokes_a_card_names_carry_the_sentences_of_that_card(app, db, prefix, language):
    matchup = open_duel(db)
    reader = browser()
    view_and_react(reader, matchup)
    shown = page(f"{prefix}/matchup/{matchup}", reader)
    named = re.findall(r'<div class="canvas" data-strokes="([^"]*)">', shown)
    assert named == [f"{prefix}/matchup/{matchup}/answers/{position}/{language}.json" for position in (1, 2, 3)]
    for address in named:
        for sentence, _, _, element in sent(address, reader)["sentences"]:
            assert f'<span id="{element}">{sentence}</span>' in shown


# The rest of the site.


def test_pictures_and_strokes_are_not_counted_as_pages(app, db, tmp_path, clock, roster):
    counted = []
    client = create_app(db_file=tmp_path / "a.db", config=CONFIG, roster=roster, secret=SECRET, clock=clock,
                        timezone=ZoneInfo("Europe/Athens"), operator=OPERATOR, count_page=counted.append).test_client()
    matchup = open_duel(db)
    add_painting(db, editor_id="alpha-1")
    view_and_react(client, matchup)
    counted.clear()
    for path in (*face_addresses("alpha-1", "en"), *answer_addresses(matchup, 1)):
        assert client.get(path).status_code == 200
    assert counted == []


def test_an_unreadable_database_is_said_as_everywhere(app, db):
    remove_database(db)
    for path in ("/paintings/alpha-1/en/small.webp", "/el/paintings/alpha-1/en/strokes.json"):
        assert browser().get(path).status_code == 503
