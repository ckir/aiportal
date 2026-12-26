"""The front desk's settings file."""

import ipaddress
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from aiportal.newsroom_config import read_settings

# A host in lower case (a name, an IPv4 address or a bracketed IPv6 address), and a port.
_ORIGIN = re.compile(r"(https?)://([a-z0-9._-]+|\[[0-9a-f:.]+\])(?::([1-9][0-9]{0,4}))?")
_HEADER_NAME = re.compile(r"[A-Za-z][A-Za-z0-9-]*")
_DEFAULT_PORTS = {"http": 80, "https": 443}
# Far below it the rating's elimination divides by zero or gives wrong ratings.
_SMALLEST_PRIOR = 1e-6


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
    client_address_header: str  # empty: the connection's address


def load_frontdesk_config(path: Path) -> FrontDeskConfig:
    values, refuse = read_settings(path, FrontDeskConfig)
    if not 1024 <= values["port"] <= 65535 or values["port"] in (3000, 3001):
        raise refuse("port", "must be between 1024 and 65535, and not 3000 or 3001")

    prior = values["rating_prior"]
    # A chained comparison, so that nan is refused; it is exact for integers too large for a float.
    if type(prior) not in (int, float) or not _SMALLEST_PRIOR <= prior <= sys.float_info.max:
        raise refuse("rating_prior", "must be a number from 0.000001 up")
    values["rating_prior"] = float(prior)

    if type(values["cookie_secure"]) is not bool:
        raise refuse("cookie_secure", "must be true or false")

    if not _is_origin(values["site_url"]):
        raise refuse(
            "site_url",
            "must be the site's origin as a browser sends it, like https://example.org"
            " (no path, no trailing slash, lower case)",
        )

    if not isinstance(values["host"], str) or not values["host"]:
        raise refuse("host", "must be a string")
    if values["host"] not in ("127.0.0.1", "::1"):
        raise refuse("host", "must be 127.0.0.1 or ::1: this command is for this machine only")

    header = values["client_address_header"]
    if not isinstance(header, str) or (header and not _HEADER_NAME.fullmatch(header)):
        raise refuse("client_address_header", "must be empty or a header name of letters, digits and hyphens")

    return FrontDeskConfig(**values)


def _is_origin(url: object) -> bool:
    """True when a browser's Origin header can be exactly this text; votes are refused otherwise."""
    found = _ORIGIN.fullmatch(url) if isinstance(url, str) else None
    if found is None:
        return False
    scheme, host, port = found.groups()
    if port is not None and not (int(port) <= 65535 and int(port) != _DEFAULT_PORTS[scheme]):
        return False
    try:
        # A browser rewrites an address to one spelling; a name ending in a number is an IPv4 address.
        if host.startswith("["):
            address = ipaddress.IPv6Address(host[1:-1])
            if address.ipv4_mapped is None:
                return address.compressed == host[1:-1]
            # A browser writes the IPv4 part in hex; `compressed` may write it dotted.
            high, low = divmod(int(address.ipv4_mapped), 0x10000)
            return host[1:-1] == f"::ffff:{high:x}:{low:x}"
        last = host.rstrip(".").rsplit(".", 1)[-1]
        if re.fullmatch(r"0x[0-9a-f]*", last):
            return False  # a number in hex to a browser, which rewrites the host as an IPv4 address
        if last.isdigit():
            return str(ipaddress.IPv4Address(host)) == host
    except ValueError:
        return False
    return True
