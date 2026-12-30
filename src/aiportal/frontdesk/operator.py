"""Who runs the site, for the privacy page: read from a file that stands only on the server."""

import re
import tomllib
import unicodedata
from dataclasses import dataclass, fields
from pathlib import Path

from aiportal.newsroom_config import ConfigError

OPERATOR_FILE = "operator.toml"  # beside the front desk's settings

# The rules stand once more in ops/public/release.py, which can import nothing from here;
# test_the_script_and_the_program_refuse_the_same_files holds the two together.
_LONGEST = 200
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_PLAIN_KEY = re.compile(r"[A-Za-z0-9_-]{1,40}")
_EXAMPLES = ("example", "παραδειγμα")


@dataclass(frozen=True)
class Operator:
    name: str
    name_el: str
    address: str
    address_el: str
    email: str
    host: str  # the company the server is rented from, and where it is
    host_el: str


def _is_example(value: str) -> bool:
    """Whatever the case and the accents, which Greek capitals often leave out."""
    letters = unicodedata.normalize("NFKD", value).casefold()
    plain = "".join(letter for letter in letters if not unicodedata.combining(letter))
    return any(example in plain for example in _EXAMPLES)


def load_operator(path: Path, *, public: bool) -> Operator:
    """The details; `public` refuses those of the example. No message holds a value or other text of the file."""
    # Raised after the `try`: inside `except` the new error would keep the old one, which quotes the file.
    # Not through `read_settings`, whose message quotes it too.
    failure = None
    try:
        with path.open("rb") as file:
            values = tomllib.load(file)
    except OSError as error:
        failure = f"cannot read {path}: {error.strerror}"
    except (ValueError, RecursionError):  # bad TOML, bad UTF-8, and lists in lists without end
        failure = f"{path} is not valid TOML in UTF-8"
    if failure is not None:
        raise ConfigError(failure)

    names = [field.name for field in fields(Operator)]
    for key in names:
        if key not in values:
            raise ConfigError(f"{path}: {key} is missing")
    for key in values:
        if key not in names:
            # Anything else may be a detail that stands where a key belongs.
            if not _PLAIN_KEY.fullmatch(key):
                raise ConfigError(f"{path}: a key that is no plain word is not known")
            raise ConfigError(f"{path}: {key} is not a known key")
    for key in names:
        value = values[key]
        if not isinstance(value, str) or not value.strip():
            raise ConfigError(f"{path}: {key} must be a text that is not blank")
        if not value.isprintable():
            raise ConfigError(f"{path}: {key} must be one line of printable characters")
        if len(value) > _LONGEST:
            raise ConfigError(f"{path}: {key} must be at most {_LONGEST} characters")
        if key == "email" and not _EMAIL.fullmatch(value):
            raise ConfigError(f"{path}: {key} must be an e-mail address")
        if public and _is_example(value):
            raise ConfigError(f"{path}: {key} is still an example")
    return Operator(**values)
