"""The site's own words, English beside Greek."""

import re
import tomllib
from collections.abc import Sequence
from pathlib import Path

LANGUAGES = ("en", "el")
_FILE = Path(__file__).with_name("texts.toml")
_PLACEHOLDER = re.compile(r"\{(\w+)\}")


def language_of(path: str) -> str:
    return "el" if path == "/el" or path.startswith("/el/") else "en"


def load_texts(path: Path = _FILE) -> dict[str, dict[str, str]]:
    with path.open("rb") as file:
        texts = tomllib.load(file)
    for name, entry in texts.items():
        if not (isinstance(entry, dict) and set(entry) == set(LANGUAGES)
                and all(isinstance(value, str) and value.strip() for value in entry.values())):
            raise ValueError(f"{path}: {name} must be a text in en and in el, and nothing else")
        if len({frozenset(_PLACEHOLDER.findall(value)) for value in entry.values()}) > 1:
            raise ValueError(f"{path}: {name} has other placeholders in Greek than in English")
    return texts


_TEXTS = load_texts()


def named(name: str) -> str:
    """A text's name that is kept to be asked for later; a name the catalogue lacks fails at once."""
    _TEXTS[name]
    return name


def text(name: str, language: str, /, **values: object) -> str:
    return _TEXTS[name][language].format(**values)


def translated_by(credits: Sequence[str], language: str) -> str:
    """The line under a translation, from the stored names: "A", or "A + B" for a translator and a proofreader."""
    credits = list(dict.fromkeys(credits))
    names = list(dict.fromkeys(name for credit in credits for name in credit.split(" + ") if name))
    if not names:
        raise ValueError("a translation without a name")
    if len(names) == 1:
        return text("translated_by_one", language, name=names[0])
    if len(credits) == 1 and len(names) == 2:
        return text("translated_by_pair", language, translator=names[0], proofreader=names[1])
    return text("translated_by_several", language, names=", ".join(names[:-1]), last=names[-1])
