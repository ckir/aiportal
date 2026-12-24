"""Ask every model the gateway lists as ready one short question, once, and record what came back.

Stage one of re-picking the roster. Retries nothing. Writes one JSON line per model.
"""

import argparse
import json
import sys
import time
from collections.abc import Sequence
from dataclasses import asdict
from datetime import UTC, datetime

from aiportal.cli import make_client
from aiportal.gateway import GatewayUnreachable
from aiportal.settings import SettingsError, load_settings

_MESSAGES = [{"role": "user", "content": "Reply with the single word: ready"}]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeout", type=float, default=45, metavar="SECONDS", help="time limit of each call")
    parser.add_argument("--pause", type=float, default=1.0, metavar="SECONDS", help="wait between calls")
    args = parser.parse_args(argv)
    try:
        settings = load_settings()
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        out_path = settings.data_dir / f"roster-sweep-{stamp}.jsonl"
        counts: dict[str, int] = {}
        with make_client(settings) as client, out_path.open("x", encoding="utf-8") as out:
            ready = [entry for entry in client.list_models() if entry.is_ready]
            for entry in ready:
                attempt = client.complete(
                    entry.id, _MESSAGES, purpose="sweep", max_tokens=512, timeout_s=args.timeout
                )
                line = asdict(attempt)
                line["started_at"] = attempt.started_at.isoformat()
                line["retry_at"] = None if attempt.retry_at is None else attempt.retry_at.isoformat()
                line["text"] = None if attempt.text is None else attempt.text[:200]
                line["name"] = entry.name
                line["context_window"] = entry.context_window
                out.write(json.dumps(line, ensure_ascii=False) + "\n")
                out.flush()
                counts[attempt.outcome] = counts.get(attempt.outcome, 0) + 1
                time.sleep(args.pause)
    except (SettingsError, GatewayUnreachable, OSError) as error:
        print(f"roster sweep stopped: {error}", file=sys.stderr)
        return 1
    print(f"{out_path}: {len(ready)} asked, " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
