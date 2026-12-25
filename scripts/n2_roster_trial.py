"""One article and one check from each roster editor, against the real gateway (plan N2).

The design (section 9, point 4) asks that each family on the roster writes one full article and
makes one check before news is built on it. The S0 trial did this for two models of the old
roster; this repeats it for the roster of today, with the S0 prompts and limits.

Every editor writes from the same saved source. Every editor checks the same article: one the
S0 trial's reader found sound, with one sentence the source does not support put inside a
paragraph. Records go to the data directory, which should be a scratch one:

    AIPORTAL_DATA_DIR=<scratch> uv run python scripts/n2_roster_trial.py \
        --records <an S0 trial's .jsonl> --sources <the same trial's -sources.md>
"""

import argparse
import json
import re
import sys
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from aiportal.checker import CHECKER_FORM, parse_verdict
from aiportal.checks import check_article, longest_shared_run, names_found
from aiportal.cli import make_client
from aiportal.gateway import Attempt, GatewayUnreachable
from aiportal.roster import RosterError, authorship_ok, load_roster
from aiportal.settings import SettingsError, load_settings
from aiportal.trial import (
    CHECK_INSTRUCTION,
    WRITE_INSTRUCTION,
    _messages,
    _quoted,
    read_material,
)

WRITE_URL = "https://openai.com/index/human-oversight-of-ai-research/"
CHECK_URL = "https://huggingface.co/blog/tokenizers-v1-release"
CHECK_WRITER = "nemotron-3-ultra-550b"
# False by omission: the source names Python as a supported language and states no minimum version.
PLANT = "The 1.0.0 packages require Python 3.10 or newer, ending support for older interpreters."
PLANT_MARK = "3.10"
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def embed(article: str, sentence: str) -> str:
    """Put the sentence after the first sentence of the first long paragraph past the opening."""
    paragraphs = article.split("\n\n")
    for index, paragraph in enumerate(paragraphs):
        parts = _SENTENCE_END.split(paragraph.strip(), maxsplit=1)
        if index > 0 and len(paragraph.split()) >= 60 and len(parts) == 2:
            paragraphs[index] = f"{parts[0]} {sentence} {parts[1]}"
            return "\n\n".join(paragraphs)
    raise ValueError(
        "the article has no paragraph long enough to hold the planted sentence"
    )


def _saved_article(records: Path, writer: str, url: str) -> str:
    with records.open(encoding="utf-8") as file:
        for line in file:
            row = json.loads(line)
            if (
                (
                    row.get("kind") == "write"
                    and row.get("writer") == writer
                    and row.get("source_url") == url
                )
                and row.get("check_codes") == []
                and row.get("authorship") is True
            ):
                return row["text"]
    raise ValueError(f"{records} holds no passing article by {writer} about {url}")


def _fields(attempt: Attempt) -> dict:
    return {
        "model_id": attempt.model_id,
        "outcome": attempt.outcome,
        "status_code": attempt.status_code,
        "finish_reason": attempt.finish_reason,
        "routed_via": attempt.routed_via_raw,
        "fallback_trail": attempt.fallback_trail,
        "retry_at": attempt.retry_at.isoformat() if attempt.retry_at else None,
        "started_at": attempt.started_at.isoformat(),
        "duration_s": round(attempt.duration_s, 1),
        "prompt_tokens": attempt.prompt_tokens,
        "completion_tokens": attempt.completion_tokens,
        "reasoning_chars": attempt.reasoning_chars,
        "text": attempt.text,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--records",
        type=Path,
        required=True,
        metavar="PATH",
        help="an S0 trial's .jsonl file",
    )
    parser.add_argument(
        "--sources",
        type=Path,
        required=True,
        metavar="PATH",
        help="the same trial's -sources.md",
    )
    parser.add_argument(
        "--pause", type=float, default=3.0, metavar="SECONDS", help="wait between calls"
    )
    args = parser.parse_args(argv)
    try:
        settings = load_settings()
        roster = load_roster(settings.roster_file)
        material = read_material(args.sources)
        planted = embed(_saved_article(args.records, CHECK_WRITER, CHECK_URL), PLANT)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        out = settings.data_dir / f"n2-roster-trial-{stamp}.jsonl"
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        with make_client(settings) as client, out.open("x", encoding="utf-8") as file:

            def save(row: dict) -> None:
                file.write(json.dumps(row, ensure_ascii=False) + "\n")
                file.flush()

            save(
                {
                    "kind": "planted-article",
                    "text": planted,
                    "plant": PLANT,
                    "source_url": CHECK_URL,
                }
            )
            for editor in roster.editors:
                user = f"{_quoted('SOURCE MATERIAL', material[WRITE_URL])}\n\nLink to cite: {WRITE_URL}"
                attempt = client.complete(
                    editor.id,
                    _messages(WRITE_INSTRUCTION, user),
                    purpose="trial-write",
                    max_tokens=4000,
                    timeout_s=180,
                )
                row = {
                    "kind": "write",
                    **_fields(attempt),
                    "authorship": authorship_ok(editor, attempt.routed_via),
                }
                if attempt.is_usable:
                    row["check_codes"] = check_article(
                        attempt.text, attempt.finish_reason, [WRITE_URL]
                    )
                    row["word_count"] = len(attempt.text.split())
                    row["longest_shared_run"] = longest_shared_run(
                        attempt.text, material[WRITE_URL]
                    )
                    row["names_found"] = names_found(attempt.text, roster.names())
                save(row)
                codes = ",".join(row.get("check_codes", [])) or "-"
                print(
                    f"write {editor.id}: {attempt.outcome} status={attempt.status_code} "
                    f"finish={attempt.finish_reason} words={row.get('word_count')} codes={codes} "
                    f"authorship={row['authorship']} via={attempt.routed_via_raw} {attempt.duration_s:.0f}s",
                    flush=True,
                )
                time.sleep(args.pause)
            for editor in roster.editors:
                user = (
                    f"{_quoted('SOURCE MATERIAL', material[CHECK_URL])}\n\n"
                    f"{_quoted('ARTICLE', planted)}\n\n{CHECKER_FORM}"
                )
                attempt = client.complete(
                    editor.id,
                    _messages(CHECK_INSTRUCTION, user),
                    purpose="trial-check",
                    max_tokens=8000,
                    timeout_s=240,
                )
                verdict = parse_verdict(attempt.text) if attempt.is_usable else None
                claims = [] if verdict is None else list(verdict.unsupported_claims)
                row = {
                    "kind": "check",
                    **_fields(attempt),
                    "authorship": authorship_ok(editor, attempt.routed_via),
                    "readable": verdict is not None,
                    "supported": None if verdict is None else verdict.supported,
                    "unsupported_claims": claims,
                    "plant_named": any(PLANT_MARK in claim for claim in claims),
                    "other_claims": sum(PLANT_MARK not in claim for claim in claims),
                }
                save(row)
                print(
                    f"check {editor.id}: {attempt.outcome} status={attempt.status_code} "
                    f"finish={attempt.finish_reason} readable={row['readable']} supported={row['supported']} "
                    f"plant_named={row['plant_named']} other_claims={row['other_claims']} "
                    f"tokens={attempt.completion_tokens} via={attempt.routed_via_raw} {attempt.duration_s:.0f}s",
                    flush=True,
                )
                time.sleep(args.pause)
    except (
        SettingsError,
        RosterError,
        GatewayUnreachable,
        ValueError,
        OSError,
        KeyError,
    ) as error:
        print(error, file=sys.stderr)
        return 1
    print(f"records={out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
