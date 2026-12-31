"""Cuts the site's three web fonts. Run by hand, only when a font changes; the results are committed:

    uv run --no-project --with 'fonttools[woff]' python scripts/cut_fonts.py SourceSerif4Variable-Roman.ttf

The source is the variable roman of Adobe's release 4.005 of Source Serif (SIL Open Font License 1.1):
https://github.com/adobe-fonts/source-serif/raw/4.005R/VAR/SourceSerif4Variable-Roman.ttf
SHA-256 14d360ee1b76655da9276628b229e11671bc1f5d1083636144db6677d452cf55
"""

import hashlib
import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

SOURCE_SHA256 = "14d360ee1b76655da9276628b229e11671bc1f5d1083636144db6677d452cf55"
PACKAGE = Path(__file__).resolve().parents[1] / "src" / "aiportal"
STATIC = PACKAGE / "frontdesk" / "static"
STROKE = PACKAGE / "fonts" / "stroke.ttf"
# The same ranges as the `unicode-range` rules of site.css.
LETTERS = {
    "text-latin.woff2": "U+0020-007E,U+00A0-017F,U+0192,U+02C6,U+02DA,U+02DC,U+2010-2015,U+2018-201E,U+2020-2022,"
                        "U+2026,U+2030,U+2039,U+203A,U+2044,U+20AC,U+2122,U+2190-2193,U+2212",
    "text-greek.woff2": "U+0370-03FF,U+1F00-1FFF",
}
# The longer names first: the variable font calls itself "... Variable".
FAMILY = {"Source Serif 4 Variable": "Portal Text", "SourceSerif4Variable": "PortalText",
          "Source Serif 4": "Portal Text", "SourceSerif4": "PortalText"}
# The copyright and the trademark notices must stay as Adobe wrote them.
NOTICES = {0, 7}
# Family, unique name, full name, PostScript name, typographic family.
NAMES_A_READER_SEES = {1, 3, 4, 6, 16}


def rename(font: TTFont) -> None:
    for record in font["name"].names:
        if record.nameID not in NOTICES:
            said = record.toUnicode()
            for old, new in FAMILY.items():
                said = said.replace(old, new)
            record.string = said


def cut(source: Path, letters: str, target: Path) -> None:
    # The source's own date is kept, so that a second run writes the same bytes and the site's address stays.
    font = TTFont(source, recalcTimestamp=False)
    font = instantiateVariableFont(font, {"opsz": 16, "wght": (300, 600)})
    rename(font)
    options = subset.Options()
    options.hinting = False
    options.layout_features = ["kern", "liga", "mark", "mkmk", "ccmp", "locl"]
    subsetter = subset.Subsetter(options)
    subsetter.populate(unicodes=subset.parse_unicodes(letters))
    subsetter.subset(font)
    font.flavor = "woff2"
    font.save(target)


def refuse_reserved_name(target: Path) -> None:
    for record in TTFont(target)["name"].names:
        if record.nameID in NAMES_A_READER_SEES and "Source" in record.toUnicode():
            target.unlink()
            sys.exit(f"{target.name}: name record {record.nameID} still holds the reserved name")


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("usage: cut_fonts.py SourceSerif4Variable-Roman.ttf")
    source = Path(sys.argv[1])
    if hashlib.sha256(source.read_bytes()).hexdigest() != SOURCE_SHA256:
        sys.exit(f"{source.name} is not the file named at the head of this script")
    for name, letters in LETTERS.items():
        cut(source, letters, STATIC / name)
        refuse_reserved_name(STATIC / name)
    stroke = TTFont(STROKE, recalcTimestamp=False)
    stroke.flavor = "woff2"
    stroke.save(STATIC / "stroke.woff2")
    for name in (*LETTERS, "stroke.woff2"):
        print(f"{name}: {(STATIC / name).stat().st_size} bytes")


if __name__ == "__main__":
    main()
