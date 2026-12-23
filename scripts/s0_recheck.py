"""Check one writer's saved trial articles again, against the real gateway."""

import argparse
import sys
import time
import tomllib
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from aiportal.cli import make_client
from aiportal.gateway import GatewayUnreachable
from aiportal.roster import RosterError, load_roster
from aiportal.settings import SettingsError, load_settings
from aiportal.trial import run_recheck

_SOURCES = Path(__file__).resolve().parents[1] / "config" / "trial_sources.toml"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", type=Path, required=True, metavar="PATH", help="a trial's .jsonl file")
    parser.add_argument("--sources", type=Path, required=True, metavar="PATH", help="the same trial's -sources.md file")
    parser.add_argument("--writer", required=True, metavar="ID", help="whose articles to check")
    parser.add_argument("--checker", required=True, metavar="ID", help="who checks them")
    parser.add_argument("--max-tokens", type=int, required=True, metavar="N", help="allowance of each check")
    parser.add_argument("--timeout", type=float, required=True, metavar="SECONDS", help="time limit of each check")
    args = parser.parse_args(argv)
    try:
        with _SOURCES.open("rb") as file:
            claims = {source["url"]: source["subtle_claim"] for source in tomllib.load(file)["source"]}
        settings = load_settings()
        roster = load_roster(settings.roster_file)
        with make_client(settings) as client:
            summary = run_recheck(
                client=client,
                roster=roster,
                records_path=args.records,
                sources_path=args.sources,
                subtle_claims=claims,
                writer_id=args.writer,
                checker_id=args.checker,
                data_dir=settings.data_dir,
                clock=lambda: datetime.now(UTC),
                monotonic=time.monotonic,
                max_tokens=args.max_tokens,
                timeout_s=args.timeout,
            )
    except (SettingsError, RosterError, GatewayUnreachable, ValueError, OSError, KeyError) as error:
        print(error, file=sys.stderr)
        return 1
    print(" ".join(f"{name}={'none' if value is None else value}" for name, value in summary.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
