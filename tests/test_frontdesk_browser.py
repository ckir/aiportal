"""The site in a real browser: the look, the reading glass and the vote, on wide and narrow screens.

`tests/browser/run.mjs` plays a scenario in headless Chrome and says what it saw; the judging is done here.
The site is that of `browser_site.py`. To see the pages of one scenario, name a folder for their pictures:
AIPORTAL_BROWSER_SHOTS=/tmp/shots uv run pytest tests/test_frontdesk_browser.py -k glass_on_a_phone
"""

import json
import math
import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

import pytest
from browser_site import (
    CLOSED_PROMPT,
    CLOSED_PROMPT_EL,
    MODELS,
    PAINTED,
    PLAIN,
    PLAIN_EL,
    PROMPT,
    PROMPT_EL,
    browser_site,
)

from aiportal.brushwork import SIZE
from aiportal.frontdesk.texts import text
from aiportal.newsroom_config import load_prompts

BROWSER = Path(__file__).parent / "browser"
ANSWER_S = 60  # for one scenario
END_S = 15
# Chrome's own line about a request that a test has stopped; the page itself has said nothing.
LOAD_FAILED = "error: Failed to load resource"

Play = Callable[..., dict]


def why_not() -> str | None:
    """Why there can be no browser here. One that is there and does not start is no reason: the tests then fail."""
    if os.environ.get("AIPORTAL_SKIP_BROWSER"):
        return "AIPORTAL_SKIP_BROWSER is set"
    if shutil.which("google-chrome") is None:
        return "google-chrome is not installed"
    if shutil.which("node") is None:
        return "node is not installed"
    version = subprocess.run(["node", "--version"], capture_output=True, text=True, check=True).stdout.strip()
    return None if int(version[1:].split(".")[0]) >= 22 else f"node 22 or later is needed, this is {version}"


WHY_NOT = why_not()
pytestmark = pytest.mark.skipif(WHY_NOT is not None, reason=str(WHY_NOT))


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    with browser_site(tmp_path_factory.mktemp("browser-site")) as running:
        yield running


class Browser:
    """The one Chrome of the module, behind `run.mjs`. One that hangs or ends is replaced for the next scenario."""

    def __init__(self, url: str) -> None:
        self._url = url
        self._node: subprocess.Popen | None = None
        self._folder: tempfile.TemporaryDirectory | None = None

    def _start(self) -> subprocess.Popen:
        # The profile and everything else that Chrome writes lies in here. In /tmp itself, whatever TMPDIR says:
        # a socket of Chrome's lies in it too, whose whole path may have 107 letters.
        self._folder = tempfile.TemporaryDirectory(prefix="aiportal-browser-", dir="/tmp")
        self._node = subprocess.Popen(
            ["node", str(BROWSER / "run.mjs"), self._url],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            env={**os.environ, "TMPDIR": self._folder.name},
            start_new_session=True,  # a group of its own, Chrome with it, which can be ended as one
        )
        return self._node

    def ask(self, scenario: str, needs: dict) -> dict:
        node = self._node or self._start()
        # Not yet waited for, so its number is still its own.
        late = threading.Timer(ANSWER_S, os.killpg, (node.pid, signal.SIGKILL))
        late.start()
        line = ""
        try:
            with suppress(BrokenPipeError):
                print(json.dumps({"scenario": scenario, **needs}), file=node.stdin, flush=True)
                line = node.stdout.readline()
        finally:
            late.cancel()
        if not line:
            self.end()
            raise RuntimeError(f"the browser ended, or was ended after {ANSWER_S} s, in {scenario}; a new one follows")
        return json.loads(line)

    def end(self) -> None:
        """Nothing of it is left afterwards."""
        node, folder, self._node, self._folder = self._node, self._folder, None, None
        if node is None:
            return
        with suppress(BrokenPipeError):
            node.stdin.close()
        with suppress(subprocess.TimeoutExpired):
            node.wait(END_S)
        for _ in range(100):
            try:
                os.killpg(node.pid, signal.SIGKILL)
            except ProcessLookupError:
                break
            node.poll()
            time.sleep(0.05)
        node.wait()
        node.stdout.close()
        folder.cleanup()


@pytest.fixture(scope="module")
def play(site):
    """`play(scenario, **what it needs)`: what one scenario saw."""
    browser = Browser(site.url)

    def ask(scenario: str, **needs) -> dict:
        seen = browser.ask(scenario, needs)
        if "error" in seen:
            raise RuntimeError(f"{scenario}: {seen['error']}")
        assert "missing" not in seen, f"{scenario}: {seen['missing']}"
        return seen

    try:
        yield ask
    finally:
        browser.end()


def author(answer: str) -> str:
    """Who wrote this answer, by the thing that only its author writes of."""
    return next(model.name for model in MODELS if model.thing in answer or model.thing_el in answer)


def assert_revealed(seen: dict, models=PAINTED) -> None:
    """Every author's name on its own answer, and every picture whole."""
    assert sorted(card["name"] for card in seen["cards"]) == sorted(model.name for model in models)
    for card in seen["cards"]:
        assert card["name"] == author(card["text"])
        painted = card["name"] in {model.name for model in PAINTED}
        assert card["picture"] == ({"loaded": True, "visible": True} if painted else None)


def flights(seen: dict) -> list[float]:
    """How long each overlay was there, in milliseconds."""
    return [flight["to"] - flight["from"] for flight in seen["record"]["flights"]]


def assert_seals_broke(seen: dict) -> None:
    """Every card was sealed, and each seal was there to be seen when it began to break."""
    breaking = sorted(seen["record"]["breaking"], key=lambda card: card["id"])
    assert breaking == [{"id": f"card-{number}", "seal": True} for number in (1, 2, 3)]


def own_messages(seen: dict) -> list[dict]:
    return [message for message in seen["messages"] if not message["text"].startswith(LOAD_FAILED)]


def votes(site, matchup: int) -> list[tuple[str, str | None]]:
    """What is stored: "vote" or "skip", and the name of the model voted for."""
    names = {model.id: model.name for model in MODELS}
    rows = site.db.execute(
        "SELECT reaction.kind, entry.editor_id FROM reaction LEFT JOIN entry ON entry.id = reaction.entry_id"
        " WHERE reaction.matchup_id = ? ORDER BY reaction.id",
        (matchup,),
    )
    return [(row["kind"], names.get(row["editor_id"])) for row in rows]


# Every page


def pages(site) -> list[str]:
    english = ["/", "/arena", "/models", *(f"/models/{model.id}" for model in MODELS), "/about", "/privacy",
               "/interviews", f"/interviews/{site.interview}", "/questions/q01",
               f"/matchup/{site.duel}", f"/matchup/{site.closed_duel}"]
    return english + ["/el" + path for path in english]


def test_every_page_fits_every_width_and_says_nothing_to_the_console(site, play):
    seen = play("sweep", paths=pages(site), widths=[360, 800, 1440])["seen"]
    assert len(seen) == len(pages(site))
    for one in seen:
        # Asked for by the browser itself, as long as no page names an icon.
        one["messages"] = [said for said in one["messages"] if not said["text"].endswith("/favicon.ico")]
    assert [one for one in seen if one["tooWide"] or one["messages"] or one["elsewhere"]] == []


# The front page


@pytest.mark.parametrize("path", ["/", "/el/"], ids=["en", "el"])
def test_the_front_page_is_light_enough_for_a_phone(play, path):
    seen = play("front-weight", path=path)
    weights = {request["path"]: request["bytes"] for request in seen["requests"]}
    print(f"{path}: {sum(weights.values())} bytes", weights)
    assert sum(request["bytes"] for request in seen["requests"]) <= 450_000
    asked = " ".join(weights)
    assert "/middle.webp" in asked  # the face is among what was weighed
    assert "large.webp" not in asked
    assert "stroke.woff2" not in asked
    assert "Portal Text" in seen["fonts"]  # and so are the fonts
    assert ("text-greek" in asked) == (path == "/el/")


@pytest.mark.parametrize(("path", "prompt"), [("/", PROMPT), ("/el/", PROMPT_EL)], ids=["en", "el"])
def test_a_phone_first_shows_the_prompt_an_opening_and_the_whole_face(play, path, prompt):
    seen = play("first-view", path=path, prompt=prompt)
    assert (seen["height"], seen["scrolled"]) == (844, 0)
    for part in ("prompt", "opening", "face"):
        assert seen[part] is not None, f"no {part}"
        assert seen[part]["top"] >= 0
        assert seen[part]["bottom"] <= 844, f"the {part} ends at {seen[part]['bottom']}"
    assert seen["face"]["width"] > 0
    assert seen["face"]["height"] > 0


BANK = load_prompts(Path(__file__).parents[1] / "config" / "prompts.toml")


@pytest.mark.parametrize("language", ["en", "el"])
def test_a_phone_s_first_view_holds_the_face_whatever_the_question(site, play, language):
    def texts(prompt):
        return {"en": prompt.text, "el": prompt.text_el}

    # The longest of those set large, and the longest of all.
    questions = sorted((texts(prompt)[language] for prompt in BANK), key=len)
    large = [question for question in questions if len(question) <= 80]
    column = {"en": "prompt_text", "el": "prompt_text_el"}[language]
    before = site.db.execute(f"SELECT {column} FROM matchup WHERE id = ?", (site.duel,)).fetchone()[0]
    ends = {}
    try:
        for question in {*large[-3:], *questions[-3:]}:
            site.db.execute(f"UPDATE matchup SET {column} = ? WHERE id = ?", (question, site.duel))
            seen = play("first-view", path={"en": "/", "el": "/el/"}[language], prompt=question)
            ends[question] = seen["face"]["bottom"]
    finally:
        site.db.execute(f"UPDATE matchup SET {column} = ? WHERE id = ?", (before, site.duel))
    print(ends)
    assert {question: end for question, end in ends.items() if end > 844} == {}


def test_the_face_is_whole_at_once_for_who_wants_no_motion(play):
    seen = play("front-calm", path="/")
    assert seen["calm"]["face"] is not None, "no face in .frame .zoom"
    assert seen["calm"]["face"] == seen["calm"]["frame"]
    assert seen["calm"]["all"] == 0
    # The same page draws back from the close view for everyone else.
    assert seen["lively"]["running"] > 0


# The vote


def test_a_duel_is_voted_on_by_keyboard_without_the_script(site, play):
    with site.open_duel() as duel:
        seen = play("keyboard-vote", path=f"/matchup/{duel}")
        assert seen["order"] == ["1", "2", "3"]
        assert [(card["name"], card["text"]) for card in seen["cards"]][1] == (author(seen["text"]), seen["text"])
        assert_revealed(seen)
        assert votes(site, duel) == [("vote", author(seen["text"]))]


def machine_was_busy(seen: dict) -> str | None:
    """What other work on the machine may have done to the flight, if anything."""
    if not flights(seen):
        return "no words flew, as when the preparation takes over 600 ms"
    gaps = seen["record"]["frames"]
    late = any(sum(gap > 67 for gap in gaps[at : at + 6]) >= 4 for at in range(len(gaps)))
    return "the flight ended early, after four late frames of six" if late and flights(seen)[0] < 1200 else None


def test_the_words_of_the_last_answer_paint_its_author_on_a_phone(site, play):
    for again in (True, False):
        with site.open_duel() as duel:
            seen = play("vote", path=f"/matchup/{duel}")
            stored = votes(site, duel)
        print("milliseconds from frame to frame:", seen["record"]["frames"])
        print("milliseconds from sending to the finished picture:", round(seen["now"] - seen["record"]["sent"]))
        busy = machine_was_busy(seen)
        if not (again and busy):
            break
        print(f"{busy}: once more")
    chosen = seen["cards"][seen["chosen"] - 1]
    assert_revealed(seen)
    assert len(seen["posts"]) == 1
    assert stored == [("vote", chosen["name"])]
    assert len(flights(seen)) == 1
    assert flights(seen)[0] >= 1200
    assert seen["looks"] is not None, "nothing is drawn on the overlay"
    first, second = seen["looks"]
    assert second is not None, "the overlay was gone 400 ms later"
    for look in (first, second):
        assert 0 < look["painted"] < look["pixels"]
        assert look["place"], "the picture's place is not on the screen while the words fly"
        assert look["focus"], "the focus is not on the result line while the words fly"
    assert first["sum"] != second["sum"]
    assert seen["now"] - seen["record"]["sent"] <= 3500
    assert_seals_broke(seen)
    assert seen["place"], "the picture is not on the screen after the flight"
    assert seen["focus"]
    assert seen["messages"] == []
    assert seen["wide"] <= 360


def test_a_vote_whose_strokes_are_slow_shows_all_else_at_once(site, play):
    with site.open_duel() as duel:
        seen = play("vote-slow-strokes", path=f"/matchup/{duel}")
        assert seen["ready"] <= 1000
        assert_seals_broke(seen)
        assert seen["finished"], "after four seconds the picture does not stand there"
        assert flights(seen) == []
        assert_revealed(seen)
        assert seen["focus"]


def test_a_vote_from_a_page_out_of_date_is_refused_in_the_page(site, play):
    with site.open_duel() as duel:
        path = f"/matchup/{duel}"
        seen = play("refused", path=path, spoil=True)
        assert votes(site, duel) == []
    assert seen["message"] == text("out_of_date", "en")
    assert seen["focus"]
    assert seen["path"] == path
    assert seen["reloaded"] == {"path": path, "status": 200}


def test_a_vote_after_the_close_is_refused_in_the_page(site, play):
    with site.open_duel() as duel:
        path = f"/matchup/{duel}"
        play("refused", path=path, step="open")
        site.close_voting(duel)
        seen = play("refused", path=path, step="vote")
        assert votes(site, duel) == []
    assert seen["message"] == text("voting_closed", "en")
    assert seen["focus"]
    assert seen["path"] == path
    assert seen["reloaded"] == {"path": path, "status": 200}


@pytest.mark.parametrize("fault", ["blocked", "gateway"])
def test_a_vote_that_gets_no_page_of_the_site_is_sent_again_by_the_browser(site, play, fault):
    with site.open_duel() as duel:
        path = f"/matchup/{duel}"
        seen = play("vote-post-fails", path=path, fault=fault)
        assert [post["type"] for post in seen["posts"]] == ["Fetch", "Document"]
        assert seen["path"] == path
        assert_revealed(seen)
        assert votes(site, duel) == [("vote", seen["cards"][1]["name"])]


def test_no_overlay_comes_back_with_the_page(site, play):
    with site.open_duel() as duel:
        path = f"/matchup/{duel}"
        seen = play("vote-history", path=path, front="/")
        assert seen["away"] == "/"
        assert seen["path"] == path
        assert seen["again"] == {"left": False, "shown": False}
        assert_revealed(seen)


@pytest.mark.parametrize("without", ["strokes", "picture", "canvas", "drawing"])
def test_a_stored_vote_shows_names_and_pictures_whatever_else_fails(site, play, without):
    with site.open_duel() as duel:
        seen = play("vote-without", path=f"/matchup/{duel}", without=without)
        chosen = seen["cards"][1]
        if without == "picture":  # its place is there all the same, with the picture's words
            assert chosen["picture"] == {"loaded": False, "visible": True}
            chosen["picture"]["loaded"] = True
        assert_revealed(seen)
        assert votes(site, duel) == [("vote", chosen["name"])]
        assert len(seen["posts"]) == 1
        assert seen["focus"]
        assert own_messages(seen) == []
        assert seen["notices"] == [text("vote_counted", "en")]
        assert seen["faults"] > 0, "nothing has failed in this test"


def test_a_vote_after_one_in_a_second_tab_shows_that_one(site, play):
    with site.open_duel() as duel:
        seen = play("vote-second-tab", path=f"/matchup/{duel}")
        assert author(seen["mine"]) != author(seen["theirs"])
        assert votes(site, duel) == [("vote", author(seen["theirs"]))]
        assert seen["shown"] == seen["served"]
        assert_revealed(seen)
        assert flights(seen) == []
        assert seen["focus"]


def test_a_translation_that_comes_before_the_vote_shows_its_own_cards(site, play):
    with site.open_duel(translated=False) as duel:
        path = f"/el/matchup/{duel}"
        read = play("late-translation", path=path, step="open")
        site.translate(duel)
        seen = play("late-translation", path=path, step="vote")
        assert votes(site, duel) == [("vote", author(read["cards"][0]["text"]))]
        assert seen["cards"][0]["text"] != read["cards"][0]["text"]
        assert seen["shown"] == seen["served"]
        assert_revealed(seen)
        assert flights(seen) == []
        assert seen["focus"]


def test_a_skip_breaks_the_seals_and_nothing_flies(site, play):
    with site.open_duel() as duel:
        seen = play("skip", path=f"/matchup/{duel}")
        assert votes(site, duel) == [("skip", None)]
        assert_seals_broke(seen)
        assert flights(seen) == []
        assert_revealed(seen)
        assert seen["focus"]


def test_a_closed_duel_shows_its_authors_without_seal_or_flight(site, play):
    seen = play("closed-duel", path=f"/matchup/{site.closed_duel}")
    assert_revealed(seen, MODELS)
    assert seen["seals"] == 0
    assert seen["overlays"] == 0


def test_a_vote_without_motion_shows_the_chosen_picture_at_once(site, play):
    with site.open_duel() as duel:
        seen = play("vote-calm", path=f"/matchup/{duel}")
        assert votes(site, duel) == [("vote", seen["cards"][2]["name"])]
        assert_revealed(seen)
        assert seen["seals"] == 0
        assert seen["record"]["breaking"] == []
        assert flights(seen) == []
        assert seen["animations"] == 0
        assert seen["focus"]


def test_a_flight_whose_frames_come_late_gives_way_to_the_picture(site, play):
    with site.open_duel() as duel:
        seen = play("vote-late-frames", path=f"/matchup/{duel}")
        assert len(flights(seen)) == 1
        assert flights(seen)[0] <= 1200
        assert_revealed(seen)


def test_the_flight_moves_with_the_picture_on_scroll_and_hides_canvases_from_assistive_tech(site, play):
    with site.open_duel() as duel:
        seen = play("flight-scroll-and-aria", path=f"/matchup/{duel}")
        assert seen["position"] == "absolute"
        assert seen["flightAriaHidden"] == "true"
        assert seen["paintAriaHidden"] == "true"
        assert seen["scrolled"] > 50
        assert abs(seen["gapAfter"] - seen["gapBefore"]) <= 1.5
        assert seen["scrollWidth"] <= seen["clientWidth"]
        assert seen["docHeightDuring"] <= seen["docHeightAfter"] + 1
        assert_revealed(seen)


@pytest.mark.parametrize("by", ["width", "tab"])
def test_a_flight_ends_at_once_when_the_width_changes_or_the_tab_is_hidden(site, play, by):
    with site.open_duel() as duel:
        seen = play("flight-interrupted", path=f"/matchup/{duel}", by=by)
        left = seen["left"]
        assert left["overlays"] == 0, "the overlay outlived the change"
        assert (left["hidden"], left["width"]) == ((False, 1140) if by == "width" else (True, 1440))
        assert len(flights(seen)) == 1
        assert_revealed(seen)
        assert seen["focus"]
        assert seen["messages"] == []


def test_enter_on_the_box_to_be_counted_stores_nothing_and_the_next_press_votes(site, play):
    with site.open_duel() as duel:
        path = f"/matchup/{duel}"
        seen = play("consent-enter", path=path, step="open")
        assert seen["posts"] == [{"type": "Document", "status": 204}]
        assert votes(site, duel) == []
        assert seen["form"] == {"ariaBusy": None, "disabled": 0, "sending": 0, "path": path}
        voted = play("consent-enter", path=path, step="vote")
        assert [post["type"] for post in voted["posts"]] == ["Fetch"]
        assert_revealed(voted)
        assert votes(site, duel) == [("vote", voted["cards"][1]["name"])]


def counted_readers(site) -> int:
    return site.db.execute("SELECT count(*) FROM counted_reader").fetchone()[0]


def test_a_vote_with_the_box_ticked_counts_the_reader_with_the_script_as_without(site, play):
    kept = {}
    for script in (False, True):
        before = counted_readers(site)
        with site.open_duel() as duel:
            seen = play("counted-vote", path=f"/matchup/{duel}", script=script)
            assert len(votes(site, duel)) == 1
        assert seen["ticked"]
        assert seen["posts"] == (["Fetch"] if script else ["Document"])
        assert counted_readers(site) == before + 1
        kept[script] = sorted(seen["cookies"], key=lambda cookie: cookie["name"])
    assert "aiportal_count" in [cookie["name"] for cookie in kept[False]]
    assert kept[True] == kept[False]


def a_watched_flight(site, play, duel, path: str, **needs) -> tuple[dict, list]:
    """What a vote in a fresh duel of `duel` showed, and what it stored; once more where the machine was busy."""
    for again in (True, False):
        with duel() as number:
            seen = play("flight-watched", path=path.format(number), **needs)
            stored = votes(site, number)
        busy = machine_was_busy(seen)
        if not (again and busy):
            break
        print(f"{busy}: once more")
    return seen, stored


def test_the_greek_words_of_a_translated_duel_fly_into_the_greek_picture(site, play):
    model = PAINTED[1]
    seen, stored = a_watched_flight(site, play, site.open_duel, "/el/matchup/{}", word=model.thing_el, screen="phone")
    chosen = seen["cards"][seen["chosen"] - 1]
    assert seen["language"] == "el"
    assert stored == [("vote", model.name)]
    assert chosen["name"] == model.name
    assert_revealed(seen)
    assert len(flights(seen)) == 1
    assert seen["picture"].endswith("/el.webp")
    assert seen["strokesFile"].endswith("/el.json")
    assert seen["strokesFile"] in seen["asked"]
    words = seen["watched"]["words"]
    assert len(words) > 10
    assert [word for word in words if word not in chosen["text"]] == []
    assert re.search("[α-ω]", "".join(words))
    assert seen["messages"] == []


def test_a_vote_with_no_answer_for_ten_seconds_is_handed_to_the_browser(site, play):
    with site.open_duel() as duel:
        seen = play("vote-timeout", path=f"/matchup/{duel}")
        pending = seen["pending"]
        assert pending["ariaBusy"] == "true"
        assert pending["pressedDisabled"] and pending["otherDisabled"]
        assert pending["pressedOpacity"] > 0.99
        assert pending["otherOpacity"] < 0.8
        assert pending["pressedBg"] != pending["otherBg"]
        assert [post["type"] for post in seen["posts"]] == ["Fetch", "Document"]
        assert 9_000 <= seen["handoverMs"] <= 13_000
        assert_revealed(seen)
        assert votes(site, duel) == [("vote", seen["cards"][1]["name"])]


@pytest.mark.parametrize("mode", ["pageshow", "stopped"])
def test_a_vote_form_lives_again_after_a_failed_or_stopped_handover(site, play, mode):
    with site.open_duel() as duel:
        seen = play("vote-form-recovers", path=f"/matchup/{duel}", mode=mode)
        locked = seen["locked"]
        assert locked["ariaBusy"] == "true"
        assert locked["disabledCount"] == locked["buttonCount"] > 0
        assert locked["sendingCount"] == 1
        recovered = seen["recovered"]
        assert recovered["ariaBusy"] is None
        assert recovered["disabledCount"] == 0
        assert recovered["sendingCount"] == 0
        if mode == "stopped":
            assert 9_000 <= seen["recoveredMs"] <= 13_000
        assert_revealed(seen)
        assert votes(site, duel) == [("vote", seen["cards"][1]["name"])]


def test_a_vote_form_lives_again_after_both_posts_fail_and_back(site, play):
    with site.open_duel() as duel:
        seen = play("vote-form-recovers", path=f"/matchup/{duel}", mode="back")
        assert True in seen["pageShows"], f"Back did not restore the page from bfcache: {seen['pageShows']}"
        after_back = seen["afterBack"]
        assert after_back["ariaBusy"] is None
        assert after_back["disabledCount"] == 0
        assert after_back["sendingCount"] == 0
        assert_revealed(seen)
        assert votes(site, duel) == [("vote", seen["cards"][1]["name"])]


# The reading glass


@pytest.mark.parametrize("without", ["script", "file", "strokes", "font", "style", "canvas", "observer"])
def test_a_models_page_stays_readable_where_the_glass_cannot_start(play, without):
    """`file`: the browser runs scripts, and the site's own does not come. `style`: with the style sheet goes the name of the strokes' font, and the browser loads none.
    `observer`: the strokes fail in a browser that cannot say when the painting comes onto the screen."""
    model = PAINTED[0]
    seen = play("model-without", path=f"/models/{model.id}", without=without)
    assert seen["face"] == {"loaded": True, "visible": True}
    assert seen["glasses"] == 0
    assert not seen["heard"]
    assert seen["room"] == 0, "an empty place is left where the glass would speak"
    assert seen["wordsVisible"]
    assert model.thing in seen["words"]
    assert len(seen["answers"]) == 1
    assert model.thing in seen["answers"][0]
    assert own_messages(seen) == []
    if without != "script":
        assert seen["faults"] > 0, "nothing has failed in this test"


@pytest.mark.parametrize("language", ["", "/el"])
@pytest.mark.parametrize(("width", "height"), [(360, 740), (390, 844), (430, 932), (768, 1024), (820, 1180), (1024, 768), (1440, 900),
                                               (1920, 1080)])
def test_nothing_moves_on_a_models_page_when_the_glass_arrives(play, language, width, height):
    seen = play("model-still", path=f"{language}/models/{PAINTED[0].id}", width=width, height=height)
    assert seen["heard"]
    assert seen["counting"] == 0
    assert seen["shift"] < 0.04, seen["moved"]


def test_the_room_of_the_glass_stays_for_a_reader_who_comes_in_below_it(play):
    seen = play("model-below", path=f"/models/{PAINTED[0].id}")
    assert seen["scrolled"] > 0 and not seen["begun"]
    assert seen["counting"] == 0
    assert seen["room"] > 300


def assert_hears(visit: dict, *, greek: bool) -> None:
    """The sentence of the stroke beside the painting, and its element opened with the focus on it."""
    wanted, heard, opened = visit["wanted"], visit["heard"], visit["opened"]
    assert heard["visible"]
    assert heard["sentence"] == wanted["sentence"]
    assert heard["mark"] == wanted["run"]
    assert heard["beneath"] == ({"text": wanted["original"], "language": "en"} if greek else None)
    assert wanted["label"] in heard["from"]
    assert heard["open"] == wanted["address"]
    assert opened == {"text": wanted["sentence"], "target": True, "onScreen": True}


def assert_beside_the_face(glass: dict) -> None:
    """Something is drawn in the glass, and it stands where it must begin: on the longest sentence, off the middle
    and with room for all of it."""
    middle = glass["side"] / 2
    assert glass["drawing"]["painted"] > 0
    assert glass["drawing"]["colours"] > 10
    assert math.dist((glass["x"], glass["y"]), (middle, middle)) > glass["radius"]
    unit = SIZE / glass["side"]
    room = glass["radius"] * unit

    def may_begin(stroke: dict) -> bool:
        place = (stroke["x"], stroke["y"])
        return math.dist(place, (SIZE / 2, SIZE / 2)) > 480 and all(room <= at <= SIZE - room for at in place)

    longest = max(len(stroke["sentence"]) for stroke in glass["strokes"])
    places = [(stroke["x"], stroke["y"]) for stroke in glass["strokes"]
              if len(stroke["sentence"]) == longest and may_begin(stroke)]
    assert places, "the test's own painting has no such place"
    assert len(glass["sentence"]) == longest
    assert min(math.dist(place, (glass["x"] * unit, glass["y"] * unit)) for place in places) < 12


@pytest.mark.parametrize("language", ["en", "el"])
def test_the_glass_reads_the_stroke_under_the_mouse_and_a_click_opens_it(play, language):
    greek = language == "el"
    seen = play("glass-mouse", path=f"{'/el' if greek else ''}/models/{PAINTED[0].id}")
    assert_beside_the_face(seen["start"])
    assert seen["start"]["heard"]["visible"]
    for visit in seen["visits"]:
        assert visit["heard"]["sentence"] != seen["start"]["sentence"]
        assert_hears(visit, greek=greek)
        assert visit["messages"] == []


@pytest.mark.parametrize("language", ["en", "el"])
def test_the_glass_is_led_by_arrow_keys_and_enter_opens_the_sentence(play, language):
    greek = language == "el"
    seen = play("glass-keys", path=f"{'/el' if greek else ''}/models/{PAINTED[0].id}")
    for visit in seen["visits"]:
        assert_hears(visit, greek=greek)


@pytest.mark.parametrize("language", ["en", "el"])
def test_the_glass_shows_what_looks_like_markup_as_the_letters_it_is(play, language):
    greek = language == "el"
    sentence, title = (PLAIN_EL, CLOSED_PROMPT_EL) if greek else (PLAIN, CLOSED_PROMPT)
    seen = play("glass-plain", path=f"{'/el' if greek else ''}/models/{PAINTED[1].id}", part="<b>&amp;")
    for visit in seen["visits"]:
        heard = visit["heard"]
        assert heard["sentence"] == sentence
        assert heard["mark"] == visit["wanted"]["run"]
        assert heard["beneath"] == ({"text": PLAIN, "language": "en"} if greek else None)
        assert heard["from"].endswith(f": {title}")
        assert visit["elements"] == ["mark"]
    with_it, without = (visit["heard"]["mark"] for visit in seen["visits"])
    assert "<b>&amp;" in with_it
    assert "<" not in without
    assert seen["messages"] == []


def test_the_glass_reads_strokes_as_the_engine_itself_paints_them(site, play):
    with site.engines_duel():
        seen = play("glass-widths", path=f"/models/{PAINTED[-1].id}")
    assert seen["strokes"] > 300
    assert min(seen["lone"].values()) > 10, "the painting's strokes are too much alike"
    widest, narrowest, most_bent = seen["visits"]
    assert widest["band"] > 1.5 * narrowest["band"]
    assert most_bent["bends"] > 7
    for visit in seen["visits"]:
        assert visit["heard"]["visible"]
        assert visit["heard"]["sentence"] == visit["wanted"]["sentence"]
        assert visit["heard"]["mark"] == visit["wanted"]["run"]
        assert visit["elements"] == ["mark"]
    assert seen["drawing"]["colours"] > 10
    assert seen["messages"] == []


def test_every_stroke_of_the_engines_own_painting_lands_in_the_flight(site, play):
    """Strokes of many widths land in one frame. Each must be painted: until the picture itself comes, the overlay
    is all there is of it. What is drawn is counted, and no pixel is looked at."""
    model = PAINTED[-1]
    seen, stored = a_watched_flight(site, play, site.engines_duel, "/matchup/{}", word=model.thing)
    watched = seen["watched"]
    assert stored == [("vote", model.name)]
    assert_revealed(seen)
    assert len(flights(seen)) == 1
    assert seen["strokes"] > 300
    assert len(watched["widths"]) > 3, "the painting's strokes are too much alike"
    assert watched["dropped"] == 0
    assert 0 < watched["painted"] <= seen["strokes"]
    if flights(seen)[0] >= 2400:  # it was not cut short
        assert watched["painted"] == seen["strokes"]
    assert len(watched["words"]) > 10
    assert [word for word in watched["words"] if word not in seen["cards"][seen["chosen"] - 1]["text"]] == []
    assert seen["messages"] == []


def test_the_glass_on_a_phone_begins_wholly_on_the_painting(play):
    glass = play("glass-phone", path=f"/models/{PAINTED[0].id}")["start"]
    assert_beside_the_face(glass)
    for place in (glass["x"], glass["y"]):
        assert place - glass["radius"] >= -1
        assert place + glass["radius"] <= glass["side"] + 1


def place_of(glass: dict) -> tuple[float, float]:
    return pytest.approx((glass["x"], glass["y"]), abs=2)


def test_a_finger_places_the_glass_pulls_it_by_its_handle_and_scrolls_everywhere_else(play):
    path = f"/models/{PAINTED[0].id}"
    seen = play("glass-touch", path=path)
    tapped = seen["tapped"]
    assert tapped["path"] == path
    assert (tapped["x"], tapped["y"]) == pytest.approx((tapped["wanted"]["x"], tapped["wanted"]["y"]), abs=2)
    for drag in (seen["onGlass"], seen["besideGlass"]):
        assert drag["after"]["scrolled"] - drag["before"]["scrolled"] > 75
        assert (drag["after"]["x"], drag["after"]["y"]) == place_of(drag["before"])
        assert drag["after"]["path"] == path
    handle, pulled = seen["handle"], seen["byHandle"]
    assert min(handle["width"], handle["height"]) >= 44
    assert pulled["after"]["scrolled"] == pulled["before"]["scrolled"]
    moved = (pulled["after"]["x"] - pulled["before"]["x"], pulled["after"]["y"] - pulled["before"]["y"])
    assert moved == pytest.approx((pulled["by"]["x"], pulled["by"]["y"]), abs=4)
    before, after = seen["lower"]["before"], seen["lower"]["after"]
    assert (after["x"], after["y"]) == place_of(before)
    assert after["drawing"] == before["drawing"]


def test_the_glass_handle_stays_inside_the_painting_at_every_edge(play):
    seen = play("glass-handle-edges", path=f"/models/{PAINTED[0].id}")
    assert len(seen["places"]) == 7
    for place in seen["places"]:
        handle, side = place["handle"], place["side"]
        assert min(handle["width"], handle["height"]) >= 44
        assert handle["left"] >= -0.5
        assert handle["top"] >= -0.5
        assert handle["right"] <= side + 0.5
        assert handle["bottom"] <= side + 0.5
    top, left, right, bottom, top_left, bottom_left, bottom_right = seen["places"]
    assert top["glassY"] < 10
    assert left["glassX"] < 10
    assert right["glassX"] > right["side"] - 10
    assert bottom["glassY"] > bottom["side"] - 10
    assert top_left["glassX"] < 10 and top_left["glassY"] < 10
    assert bottom_left["glassX"] < 10 and bottom_left["glassY"] > bottom_left["side"] - 10
    assert bottom_right["glassX"] > bottom_right["side"] - 10 and bottom_right["glassY"] > bottom_right["side"] - 10
    pulled = seen["pulled"]
    assert pulled["after"]["scrolled"] == pulled["before"]["scrolled"]
    assert pulled["before"]["y"] - pulled["after"]["y"] > 40


def test_a_screen_reader_on_a_phone_is_told_of_the_glass_and_of_no_button(play):
    seen = play("glass-spoken", path=f"/models/{PAINTED[0].id}")
    assert seen["glass"] == [{"role": "application", "name": text("glass_label", "en")}]
    assert seen["buttons"] == []
    assert seen["focus"] != "glass-handle"
    assert seen["messages"] == []


def test_a_tap_in_a_gap_reads_the_nearest_stroke_in_the_glass(play):
    seen = play("glass-gap-tap", path=f"/models/{PAINTED[0].id}")
    wanted = seen["found"]["wanted"]
    assert wanted["sentence"] != seen["start"]
    assert seen["heard"]["sentence"] == wanted["sentence"]
    assert seen["heard"]["mark"] == wanted["run"]
    assert seen["heard"]["open"] == wanted["address"]
    assert seen["whiteNear"] > 10
    assert seen["opened"] == {"text": wanted["sentence"], "target": True, "onScreen": True}


def test_enter_right_after_arrow_keys_opens_the_stroke_under_the_middle(play):
    seen = play("glass-keys-burst", path=f"/models/{PAINTED[0].id}")
    assert seen["wanted"]["sentence"] != seen["start"]
    assert seen["heardAtEnter"] == seen["wanted"]["sentence"]
    assert seen["opened"] == {"text": seen["wanted"]["sentence"], "target": True, "onScreen": True}


def rgb_contrast(first: tuple[int, int, int], second: tuple[int, int, int]) -> float:
    def luminance(rgb):
        linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (part / 255 for part in rgb)]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    lighter, darker = sorted((luminance(first), luminance(second)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def test_keyboard_focus_on_the_glass_is_seen_inside_the_circle_on_light_and_dark(play):
    seen = play("glass-focus", path=f"/models/{PAINTED[0].id}")
    assert not seen["unfocused"]["focusVisible"]
    assert seen["afterMouse"]["hasFocus"]
    assert not seen["afterMouse"]["focusVisible"]
    assert seen["afterMouse"]["drawing"]["sum"] == seen["unfocused"]["drawing"]["sum"]
    focused = seen["focused"]
    assert focused["hasFocus"]
    assert focused["focusVisible"]
    assert focused["outlineStyle"] != "none"
    assert focused["outlineWidth"] >= 3
    assert focused["outlineOffset"] <= -focused["outlineWidth"]
    outline_rgb = tuple(int(part) for part in re.findall(r"\d+", focused["outlineColor"])[:3])
    inner_rgb = tuple(focused["innerRing"])
    assert rgb_contrast(outline_rgb, (255, 255, 255)) >= 3.0
    assert rgb_contrast(inner_rgb, (0, 0, 0)) >= 3.0
    assert rgb_contrast(outline_rgb, inner_rgb) >= 3.0
    assert focused["drawing"]["sum"] != seen["unfocused"]["drawing"]["sum"]


# The script's pure functions


@pytest.mark.parametrize("name", [
    "prepare",
    "strokeAt",
    "strokeInGlass",
    "findRun",
    "sameCards",
    "Pace",
    "packWordSheet",
])
def test_the_scripts_own_functions(name):
    ran = subprocess.run(
        ["node", "--test", "--test-reporter=tap", f"--test-name-pattern=^{name} ", str(BROWSER / "site.test.mjs")],
        check=False, capture_output=True, text=True, timeout=ANSWER_S,
    )
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert int(re.search(r"^# pass (\d+)$", ran.stdout, re.MULTILINE)[1]) > 1  # the pattern found them
