"""Ask each named model for one newsroom answer, once, and record how it fares against the answer check.

Stage two of re-picking the roster. Uses the newsroom's own instructions, allowance and time limit.
Names are checked against the current roster's names only. Retries nothing.
"""

import argparse
import json
import sys
import time
from collections.abc import Sequence
from datetime import UTC, datetime

from aiportal.checks import check_answer
from aiportal.cli import make_client
from aiportal.gateway import GatewayUnreachable
from aiportal.newsroom import ANSWER_INSTRUCTIONS
from aiportal.newsroom_config import ConfigError, load_newsroom_config, load_prompts
from aiportal.roster import RosterError, load_roster
from aiportal.settings import SettingsError, load_settings


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", nargs="+", metavar="MODEL", help="gateway model ids to ask")
    parser.add_argument("--prompt", default="meet-a-person", metavar="ID", help="prompt id from the bank")
    parser.add_argument("--pause", type=float, default=3.0, metavar="SECONDS", help="wait between calls")
    args = parser.parse_args(argv)
    try:
        settings = load_settings()
        roster = load_roster(settings.roster_file)
        config = load_newsroom_config(settings.newsroom_file, roster)
        prompt = next(p for p in load_prompts(settings.prompts_file) if p.id == args.prompt)
        names = roster.names()
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        out_path = settings.data_dir / f"roster-sweep-answers-{stamp}.jsonl"
        with make_client(settings) as client, out_path.open("x", encoding="utf-8") as out:
            for model in args.models:
                attempt = client.complete(
                    model,
                    [{"role": "system", "content": ANSWER_INSTRUCTIONS}, {"role": "user", "content": prompt.text}],
                    purpose="sweep-answer",
                    max_tokens=config.answer_max_tokens,
                    timeout_s=config.answer_timeout_s,
                )
                text = attempt.text or ""
                codes = (
                    check_answer(
                        text,
                        attempt.finish_reason,
                        names,
                        min_words=config.answer_min_words,
                        max_words=config.answer_max_words,
                    )
                    if attempt.outcome == "answered"
                    else None
                )
                line = {
                    "model_id": model,
                    "prompt_id": prompt.id,
                    "started_at": attempt.started_at.isoformat(),
                    "outcome": attempt.outcome,
                    "status_code": attempt.status_code,
                    "finish_reason": attempt.finish_reason,
                    "routed_via_raw": attempt.routed_via_raw,
                    "fallback_trail": attempt.fallback_trail,
                    "duration_s": attempt.duration_s,
                    "completion_tokens": attempt.completion_tokens,
                    "reasoning_chars": attempt.reasoning_chars,
                    "words": len(text.split()),
                    "check_codes": codes,
                    "text": text,
                }
                out.write(json.dumps(line, ensure_ascii=False) + "\n")
                out.flush()
                print(f"{model}: {attempt.outcome} via {attempt.routed_via_raw} words={line['words']} codes={codes}")
                time.sleep(args.pause)
    except StopIteration:
        print(f"no prompt with id {args.prompt}", file=sys.stderr)
        return 1
    except (SettingsError, ConfigError, RosterError, GatewayUnreachable, OSError) as error:
        print(f"roster sweep stopped: {error}", file=sys.stderr)
        return 1
    print(out_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
