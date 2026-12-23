"""Run the S0 article/checker trial once against the real gateway."""

import argparse
import sys
import time
import tomllib
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from aiportal.cli import make_client
from aiportal.fetch import extract_text, fetch_page
from aiportal.gateway import GatewayUnreachable
from aiportal.roster import RosterError, load_roster
from aiportal.settings import SettingsError, load_settings
from aiportal.trial import run_trial

_SOURCES = Path(__file__).resolve().parents[1] / "config" / "trial_sources.toml"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-max-tokens", type=int, default=2500, metavar="N", help="allowance of each check")
    parser.add_argument("--check-timeout", type=float, default=120, metavar="SECONDS", help="time limit of each check")
    args = parser.parse_args(argv)
    try:
        with _SOURCES.open("rb") as file:
            config = tomllib.load(file)
        hosts = frozenset(config["allowed_hosts"])

        def fetch(url: str) -> str:
            return extract_text(fetch_page(url, allowed_hosts=hosts).html)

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
                check_max_tokens=args.check_max_tokens,
                check_timeout_s=args.check_timeout,
            )
    except (SettingsError, RosterError, GatewayUnreachable, ValueError, OSError, KeyError) as error:
        print(error, file=sys.stderr)
        return 1
    print(" ".join(f"{name}={'none' if value is None else value}" for name, value in summary.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
