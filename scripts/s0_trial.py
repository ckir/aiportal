"""Run the S0 article/checker trial once against the real gateway."""

import sys
import time
import tomllib
from datetime import UTC, datetime
from pathlib import Path

from aiportal.cli import make_client
from aiportal.fetch import extract_text, fetch_page
from aiportal.gateway import GatewayUnreachable
from aiportal.roster import RosterError, load_roster
from aiportal.settings import SettingsError, load_settings
from aiportal.trial import run_trial

_SOURCES = Path(__file__).resolve().parents[1] / "config" / "trial_sources.toml"


def main() -> int:
    with _SOURCES.open("rb") as file:
        config = tomllib.load(file)
    hosts = frozenset(config["allowed_hosts"])

    def fetch(url: str) -> str:
        return extract_text(fetch_page(url, allowed_hosts=hosts).html)

    try:
        settings = load_settings()
        roster = load_roster(settings.roster_file)
        with make_client(settings) as client:
            summary = run_trial(
                client=client,
                roster=roster,
                sources=config["source"],
                fetch=fetch,
                data_dir=settings.data_dir,
                clock=lambda: datetime.now(UTC),
                monotonic=time.monotonic,
            )
    except (SettingsError, RosterError, GatewayUnreachable) as error:
        print(error, file=sys.stderr)
        return 1
    print(" ".join(f"{name}={'none' if value is None else value}" for name, value in summary.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
