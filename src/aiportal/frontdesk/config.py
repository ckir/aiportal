"""The front desk's settings file."""

import sys
from dataclasses import dataclass
from pathlib import Path

from aiportal.newsroom_config import read_settings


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
    values, refuse = read_settings(path, FrontDeskConfig)
    if not 1024 <= values["port"] <= 65535 or values["port"] in (3000, 3001):
        raise refuse("port", "must be between 1024 and 65535, and not 3000 or 3001")

    prior = values["rating_prior"]
    # A chained comparison, so that nan is refused; it is exact for integers too large for a float.
    if type(prior) not in (int, float) or not 0 < prior <= sys.float_info.max:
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
