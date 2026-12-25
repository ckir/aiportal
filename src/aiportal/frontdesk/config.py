"""The front desk's settings file."""

import tomllib
from dataclasses import dataclass, fields
from pathlib import Path

from aiportal.newsroom_config import ConfigError


@dataclass(frozen=True)
class FrontDeskConfig:
    host: str
    port: int
    site_url: str
    min_votes_per_matchup: int
    min_matchups_for_rating: int
    rating_prior: float
    reactions_per_minute: int
    form_token_hours: int
    cookie_secure: bool


def load_frontdesk_config(path: Path) -> FrontDeskConfig:
    try:
        with path.open("rb") as file:
            values = tomllib.load(file)
    except (OSError, ValueError) as error:  # ValueError covers bad TOML and bad UTF-8
        raise ConfigError(f"cannot load {path}: {error}") from error
    names = [field.name for field in fields(FrontDeskConfig)]

    def refuse(key: str, problem: str) -> ConfigError:
        return ConfigError(f"{path}: {key} {problem}")

    for key in names:
        if key not in values:
            raise refuse(key, "is missing")
    for key in values:
        if key not in names:
            raise refuse(key, "is not a known key")
    for field in fields(FrontDeskConfig):
        # `type`, not `isinstance`: a bool is an int to Python.
        if field.type is int and (type(values[field.name]) is not int or values[field.name] < 1):
            raise refuse(field.name, "must be a whole number, 1 or more")
    if not 1024 <= values["port"] <= 65535 or values["port"] in (3000, 3001):
        raise refuse("port", "must be between 1024 and 65535, and not 3000 or 3001")

    prior = values["rating_prior"]
    # `not prior > 0`, so that nan is refused too.
    if type(prior) not in (int, float) or not prior > 0:
        raise refuse("rating_prior", "must be a number above 0")
    values["rating_prior"] = float(prior)

    if type(values["cookie_secure"]) is not bool:
        raise refuse("cookie_secure", "must be true or false")

    url = values["site_url"]
    if not isinstance(url, str) or not url.startswith(("http://", "https://")) or url.endswith("/"):
        raise refuse("site_url", "must start with http:// or https:// and have no trailing slash")

    if not isinstance(values["host"], str) or not values["host"]:
        raise refuse("host", "must be a string")

    return FrontDeskConfig(**values)
