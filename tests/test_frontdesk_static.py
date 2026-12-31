"""The files that may be kept: their addresses, their headers, the browser rules and the fonts."""

import re
import tomllib
from pathlib import Path

import pytest
from frontdesk_app import browser, text_of
from PIL import ImageFont

from aiportal.frontdesk.app import static_hash

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "aiportal" / "frontdesk" / "static"
RULES = ("default-src 'none'; style-src 'self'; img-src 'self'; script-src 'self'; font-src 'self';"
         " connect-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
YEAR = "public, max-age=31536000, immutable"


def test_a_changed_file_changes_the_address_of_all(tmp_path):
    (tmp_path / "a.css").write_bytes(b"body {}")
    (tmp_path / "deeper").mkdir()
    (tmp_path / "deeper" / "b.svg").write_bytes(b"<svg/>")
    first = static_hash(tmp_path)
    assert re.fullmatch(r"[0-9a-f]{12}", first)
    (tmp_path / ".a.css.swp").write_bytes(b"an editor's")
    (tmp_path / ".hidden").mkdir()
    (tmp_path / ".hidden" / "c").write_bytes(b"c")
    assert static_hash(tmp_path) == first
    (tmp_path / "deeper" / "b.svg").write_bytes(b"<svg />")
    second = static_hash(tmp_path)
    assert second != first
    (tmp_path / "a.css").rename(tmp_path / "z.css")
    assert static_hash(tmp_path) != second


def address_of_the_sheet(application) -> str:
    [address] = re.findall(r'<link rel="stylesheet" href="([^"]+)">', text_of(browser().get("/about")))
    assert address == f"/static/{static_hash(Path(application.static_folder))}/site.css"
    return address


def test_a_static_file_may_be_kept_for_a_year_under_its_own_address_only(app):
    address = address_of_the_sheet(app)
    with browser().get(address) as response:
        assert response.status_code == 200 and response.headers["Cache-Control"] == YEAR
        tag = response.headers["ETag"]
    with browser().get(address, headers={"If-None-Match": tag}) as response:
        assert response.status_code == 304 and response.headers["Cache-Control"] == YEAR
    for other in ("/static/site.css", "/static/000000000000/site.css", address.replace("site.css", "gone.css")):
        response = browser().get(other)
        assert response.status_code == 404 and response.headers["Cache-Control"] == "no-store", other


def test_the_browser_rules_are_exactly_these(app):
    for path, status in (("/about", 200), ("/nothing", 404), (address_of_the_sheet(app), 200)):
        with browser().get(path) as response:
            assert response.status_code == status
            assert response.headers["Content-Security-Policy"] == RULES, path


def test_the_style_sheet_names_only_files_that_exist():
    css = (STATIC / "site.css").read_text(encoding="utf-8")
    named = re.findall(r"url\(\s*[\"']?([^\"')]*)", css)
    assert named
    for name in named:
        assert ":" not in name and not name.startswith("/") and (STATIC / name).is_file(), name
    assert "@import" not in css


@pytest.mark.parametrize("path, greek", [("/about", False), ("/el/about", True)])
def test_a_page_asks_early_for_the_fonts_it_needs(app, path, greek):
    text = text_of(browser().get(path))
    early = re.findall(r'<link rel="preload" href="([^"]+)" as="font" type="font/woff2" crossorigin>', text)
    names = ["text-latin.woff2", "text-greek.woff2"] if greek else ["text-latin.woff2"]
    assert early == [f"{app.static_url_path}/{name}" for name in names]
    assert text.count('rel="preload"') == len(early)


def test_the_icon_is_a_small_file_coloured_by_attributes(app):
    [address] = re.findall(r'<link rel="icon" href="([^"]+)" type="image/svg\+xml">',
                           text_of(browser().get("/about")))
    with browser().get(address) as response:
        assert response.status_code == 200 and response.mimetype == "image/svg+xml"
        icon = response.get_data()
    assert len(icon) <= 1024 and b"<style" not in icon and b"style=" not in icon
    assert b'fill="' in icon and b'stroke="' in icon


def declared_ranges() -> dict[str, set[int]]:
    """The letters site.css says each file of the text family holds."""
    css = (STATIC / "site.css").read_text(encoding="utf-8")
    ranges = {}
    for rule in re.findall(r"@font-face \{([^}]*)\}", css):
        if '"Portal Text"' not in rule:
            continue
        assert "font-weight: 300 600;" in rule and "font-display: swap;" in rule
        [name] = re.findall(r'url\("([^"]+)"\)', rule)
        [listed] = re.findall(r"unicode-range: ([^;]+);", rule)
        letters = ranges.setdefault(name, set())
        for part in listed.split(","):
            low, _, high = part.strip().removeprefix("U+").partition("-")
            letters.update(range(int(low, 16), int(high or low, 16) + 1))
    return ranges


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)


def test_the_fonts_hold_the_letters_they_must_and_no_reserved_name():
    for name, family in (("text-latin", "Portal Text"), ("text-greek", "Portal Text"), ("stroke", "Stroke Serif")):
        said = ImageFont.truetype(STATIC / f"{name}.woff2", 20).getname()
        assert said[0] == family and "Source" not in " ".join(said), name
    ranges = declared_ranges()
    assert set(ranges) == {"text-latin.woff2", "text-greek.woff2"}
    fonts = {name: ImageFont.truetype(STATIC / name, 40) for name in ranges}
    # What a file without the letter draws in its place.
    missing = {name: (font.getlength("\U000f0000"), bytes(font.getmask("\U000f0000")))
               for name, font in fonts.items()}
    letters = set()
    for path in ("src/aiportal/frontdesk/texts.toml", "config/prompts.toml", "config/interview.toml"):
        for said in strings(tomllib.loads((ROOT / path).read_text(encoding="utf-8"))):
            letters.update(c for c in said if not c.isspace())
    assert any("α" <= c <= "ω" for c in letters) and "a" in letters
    for letter in sorted(letters):
        holding = [name for name, held in ranges.items() if ord(letter) in held]
        assert holding, f"no file is declared for {letter!r}"
        for name in holding:
            drawn = (fonts[name].getlength(letter), bytes(fonts[name].getmask(letter)))
            assert drawn != missing[name], f"{name} lacks {letter!r}"
