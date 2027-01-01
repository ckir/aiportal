"""The style sheet, read as text: the close view's places, the contrasts, the one dividing width."""

import re
from pathlib import Path

import pytest
from frontdesk_app import browser, text_of, view_and_react
from frontdesk_data import (
    T0,
    add_interview,
    add_matchup,
    add_painting,
    add_portrait,
    entry_ids,
)

from aiportal.brushwork import NEAR_SIDE, NEAR_X, NEAR_Y, SIZE

FRONTDESK = Path(__file__).resolve().parents[1] / "src" / "aiportal" / "frontdesk"
CSS = re.sub(r"/\*.*?\*/", "", (FRONTDESK / "static" / "site.css").read_text(encoding="utf-8"), flags=re.DOTALL)
SCREEN = CSS.split("@media print")[0]
WALL, PAPER = ":root", ".sheet, .card, .slips article"


def rules(css):
    """(selector, {property: value}) of every innermost rule, in order."""
    found = []
    for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        pairs = (line.split(":", 1) for line in body.split(";") if ":" in line)
        found.append((" ".join(selector.split()), {name.strip(): " ".join(value.split()) for name, value in pairs}))
    return found


RULES = rules(SCREEN)


def rule(selector):
    [found] = [declared for name, declared in RULES if name == selector]
    return found


# The close view.


def number(expression, **values):
    """A `calc` of plain numbers, in hundredths where it ends in "* 100%"."""
    inner = re.fullmatch(r"calc\((.*)\)", expression).group(1)
    inner = re.sub(r"var\(--(\w)\)", lambda name: str(values[name.group(1)]), inner).replace("100%", "100")
    assert re.fullmatch(r"[0-9 ()*/+.-]+", inner), inner
    return eval(inner)  # digits and signs alone, as was just asked


@pytest.mark.parametrize("place", range(9))
def test_each_close_view_lies_where_the_painting_was_cut(place):
    # `near_place` is row * 3 + column.
    left, top = NEAR_X[place % 3], NEAR_Y[place // 3]
    declared = rule(f".near-{place}")
    at = {"x": int(declared["--x"]), "y": int(declared["--y"])}
    near = next(declared for name, declared in RULES if name == ".zoom .near")
    assert number(near["left"], **at) == pytest.approx(100 * left / SIZE)
    assert number(near["top"], **at) == pytest.approx(100 * top / SIZE)
    assert number(near["width"]) == pytest.approx(100 * NEAR_SIDE / SIZE)
    zoom = rule('.zoom[class*="near-"]')
    across, down = re.fullmatch(r"(calc\(.*\)) (calc\(.*\))", zoom["transform-origin"]).groups()
    # From this point the enlarged painting shows exactly the cut.
    assert number(across, **at) == pytest.approx(100 * left / (SIZE - NEAR_SIDE))
    assert number(down, **at) == pytest.approx(100 * top / (SIZE - NEAR_SIDE))
    [scale] = re.findall(r"@keyframes draw-back \{ from \{ transform: scale\((.*?\))\); \} \}", CSS)
    assert number(scale) == pytest.approx(SIZE / NEAR_SIDE)
    assert zoom["animation"].startswith("draw-back 4.2s 0.5s ")


def test_there_are_no_other_places():
    assert len(re.findall(r"^\.near-\d", CSS, re.MULTILINE)) == len(NEAR_X) * len(NEAR_Y) == 9


def test_nothing_moves_for_a_reader_who_wants_no_motion():
    outside = re.sub(r"@media \(prefers-reduced-motion: no-preference\) \{.*?\n\}", "", CSS, flags=re.DOTALL)
    assert outside != CSS and not re.search(r"\b(animation|transition)\b(?!: none)", outside)


# The contrasts.


def names(selector):
    return {name: value for name, value in rule(selector).items() if name.startswith("--")}


GROUNDS = {WALL: names(WALL), PAPER: names(WALL) | names(PAPER)}


def value_of(value, known):
    while found := re.fullmatch(r"var\((--[\w-]+)\)", value):
        value = known[found.group(1)]
    return value


def mixed(colour, ground):
    """Red, green, blue; a half-transparent colour as it looks on `ground`."""
    digits = re.fullmatch(r"#([0-9a-f]{6})([0-9a-f]{2})?", colour)
    assert digits, f"a colour this test cannot read: {colour}"
    parts = [int(digits.group(1)[at:at + 2], 16) for at in (0, 2, 4)]
    share = int(digits.group(2) or "ff", 16) / 255
    if share < 1:
        parts = [share * part + (1 - share) * below for part, below in zip(parts, mixed(ground, ground), strict=True)]
    return parts


def contrast(colour, ground):
    def light(parts):
        linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (part / 255 for part in parts)]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    lighter, darker = sorted((light(mixed(colour, ground)), light(mixed(ground, ground))), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def lightest(selector):
    return GROUNDS[selector]["--wall-light" if selector == WALL else "--paper"]


def test_the_contrast_is_computed_as_the_standard_has_it():
    assert contrast("#000000", "#ffffff") == pytest.approx(21)
    # The two figures of the plan: the demo's quotation at 80% was too weak, full rose is not.
    assert contrast("#f6cfc2cc", "#8a2a1b") == pytest.approx(4.43, abs=0.01)
    assert contrast("#f6cfc2", "#8a2a1b") == pytest.approx(6.02, abs=0.01)


def test_the_wall_is_nowhere_lighter_than_its_lightest_colour():
    known = GROUNDS[WALL]
    used = re.findall(r"var\(--[\w-]+\)", rule("body")["background"]) + [rule("html")["background"]]
    assert "var(--wall-light)" in used
    for ground in used:
        assert contrast(value_of(ground, known), "#ffffff") >= contrast(known["--wall-light"], "#ffffff"), ground


def colours_of_text():
    """(selector, colour, ground) for every colour of text. A rule that names its own ground is judged on that; any
    other may stand on the wall or on paper, and asks for its colour by a name that both have."""
    found = []
    for selector, declared in RULES:
        colour = declared.get("color")
        if colour is None or colour in ("inherit", "currentcolor"):
            continue
        own = {name: value for name, value in declared.items() if name.startswith("--")}
        background = declared.get("background", "none")
        if background in ("none", "transparent") or "gradient" in background:
            assert colour.startswith("var(--"), f"{selector}: {colour} fits one ground only"
            found += [(selector, value_of(colour, known), lightest(ground)) for ground, known in GROUNDS.items()]
        else:
            known = GROUNDS[WALL] | own
            found.append((selector, value_of(colour, known), value_of(background, known)))
    return found


def test_every_colour_of_text_can_be_read_on_its_ground():
    found = colours_of_text()
    assert len(found) > 20
    for selector, colour, ground in found:
        assert contrast(colour, ground) >= 4.5, (selector, colour, ground)
    # A changed ground keeps the colour of the text on it.
    for selector, declared in RULES:
        if ":hover" in selector and "background" in declared:
            known = GROUNDS[WALL]
            ground = value_of(declared["background"], known)
            letters = "#ffffff" if ".card" in selector or ".skip" in selector else known["--wall-deep"]
            assert contrast(letters, ground) >= 4.5, selector


def test_the_mark_of_the_focus_is_seen_on_both_grounds():
    assert rule(":focus-visible")["outline"] == "3px solid var(--focus)"
    marks = {ground: value_of(known["--focus"], known) for ground, known in GROUNDS.items()}
    assert marks == {WALL: "#ffffff", PAPER: "#470f08"}
    for ground, mark in marks.items():
        assert contrast(mark, lightest(ground)) >= 3
    # Taken away only where the whole slip is marked instead.
    assert [name for name, declared in RULES if declared.get("outline") == "0"] == [".slips a:focus-visible"]
    assert rule(".slips a:focus-visible::after")["outline"] == "3px solid var(--focus)"


def test_the_ticked_box_is_seen_on_the_whole_wall():
    known = GROUNDS[WALL]
    box = value_of(rule(".consent input")["accent-color"], known)
    for ground in ("--wall-light", "--wall", "--wall-deep"):
        assert contrast(box, known[ground]) >= 3


# The rest.


def test_one_width_divides_narrow_from_wide():
    widths = re.findall(r"\((m(?:in|ax)-width: [^)]*)\)", CSS)
    for path in (FRONTDESK / "templates").glob("*.html"):
        widths += re.findall(r"\((m(?:in|ax)-width: [^)]*)\)", path.read_text(encoding="utf-8"))
    assert set(widths) == {"min-width: 50rem"}


def test_no_column_grows_to_its_longest_word():
    # `1fr` alone means `minmax(auto, 1fr)`, and so does a grid without columns: a long word would widen the page.
    for selector, declared in RULES:
        columns = declared.get("grid-template-columns", "")
        assert "1fr" not in re.sub(r"minmax\([^,]+, 1fr\)", "", columns), selector
        if declared.get("display") == "grid":
            assert columns, selector


def test_what_is_cut_for_a_phone_is_whole_on_paper():
    """A sheet of A4 is narrower than 50rem, so the rules of the narrow half are for a screen alone."""
    [narrow] = re.findall(r"@media screen \{\n  @media not all and \(min-width: 50rem\) \{(.*?)\n  \}\n\}", CSS, re.DOTALL)
    everywhere = CSS.replace(narrow, "")
    assert "line-clamp" in narrow and "article + article { display: none; }" in narrow
    assert "line-clamp" not in everywhere and "article + article" not in everywhere
    # Out of sight only, so that a screen reader still says it.
    [hidden] = re.findall(r"\.hidden-authors \{(.*?)\}", narrow)
    assert "clip-path: inset(50%)" in hidden and "position: absolute" in hidden and "display" not in hidden
    assert ".hidden-authors { position" not in everywhere


def test_greek_on_an_english_page_is_in_the_reader_s_own_font():
    assert rule('.own-font, html[lang="en"] [lang="el"]')["font-family"].startswith("system-ui")
    assert "Stroke Serif" not in SCREEN.split(":root")[1]  # only the script asks for that file


def test_print_has_no_wall_and_no_seals():
    printed = rules(CSS.split("@media print {")[1])
    known = dict(printed)
    assert all(known[":root, .sheet, .card, .slips article"][name] == "#000000"
               for name in ("--text", "--strong", "--quiet", "--link"))
    assert known["html, body, .sheet, .card, .slips article"] == {"background": "#ffffff"}
    [away] = [selector for selector, declared in printed if declared == {"display": "none"}]
    assert ".seal" in away.split(", ")


def test_no_page_carries_a_style_or_a_script_of_its_own(app, db):
    closed = add_matchup(db, published_at=T0.replace(day=T0.day - 2))
    opened, interview = add_matchup(db), add_interview(db)
    add_portrait(db)
    add_painting(db, editor_id="alpha-1")
    entry = entry_ids(db, opened)["alpha-1"]
    add_painting(db, editor_id="alpha-1", entry_id=entry, sources=[("entry", entry)])
    voter = browser()
    paths = ("/", "/arena", f"/matchup/{closed}", f"/matchup/{opened}", "/interviews", f"/interviews/{interview}",
             "/questions/q01", "/models", "/models/alpha-1", "/about", "/privacy", "/nothing")

    def check(path, client):
        text = text_of(client.get(path))
        assert "<main>" in text, path
        assert not re.search(r"<style\b|\bstyle=|<script\b(?![^>]*\bsrc=)|\son\w+=", text), path

    for path in paths:
        for address in (path, "/el" + path):
            check(address, browser())
    assert view_and_react(voter, opened).status_code == 303
    for address in (f"/matchup/{opened}", f"/el/matchup/{opened}"):
        check(address, voter)
