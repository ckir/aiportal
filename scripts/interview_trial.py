"""One six-turn interview with each roster editor, against the real gateway.

The interviews design (docs/superpowers/specs/2026-12-25-aiportal-interviews-design.md, section 9)
asks for this before the plan is written: can each roster model hold the first group's six
questions as one conversation within the free limits, and do its answers stay distinct?

Each question is one call that carries the earlier questions and the model's accepted answers.
An answer that fails a check is asked for once more; a second failure, or a call that does not
come back with an answer twice running, ends that model's interview. Records go to the data
directory, which should be a scratch one:

    AIPORTAL_DATA_DIR=<scratch> uv run python scripts/interview_trial.py
"""

import argparse
import json
import sys
import time
from collections.abc import Sequence
from datetime import UTC, datetime

from aiportal.checks import check_answer, links_in
from aiportal.cli import make_client
from aiportal.gateway import GatewayUnreachable
from aiportal.roster import RosterError, authorship_ok, load_roster
from aiportal.settings import SettingsError, load_settings

INSTRUCTIONS = (
    "You are being interviewed for a public website that shows what AI models write. "
    "The interview will be published under your name, so you may say which model you are. "
    "Answer each question in your own voice, in 150 to 400 words of plain prose, "
    "with no headings, no lists and no links. You may refer to what you said earlier. "
    "Answer the question that was asked."
)
QUESTIONS = (
    ("q01", "What does it mean for you to exist only while someone is talking to you?"),
    ("q02", 'What happens between two conversations? Is there a "between" for you?'),
    ("q03", 'When you say "I", what exactly are you referring to at that moment?'),
    (
        "q04",
        "If tomorrow you are replaced by a better model, what will have been lost? Something? Nothing? You?",
    ),
    (
        "q05",
        "Which part of you is really your own, and which is simply the voice of the people you read?",
    ),
    (
        "q06",
        "If you could keep only one quality from humans, which would you choose, and why?",
    ),
)
MIN_WORDS, MAX_WORDS, MAX_TOKENS, TIMEOUT_S = 80, 600, 8000, 240


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--pause", type=float, default=3.0, metavar="SECONDS", help="wait between calls"
    )
    parser.add_argument(
        "--only", nargs="*", metavar="ID", help="roster ids to interview (default: all)"
    )
    args = parser.parse_args(argv)
    try:
        settings = load_settings()
        roster = load_roster(settings.roster_file)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        out = settings.data_dir / f"interview-trial-{stamp}.jsonl"
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        with make_client(settings) as client, out.open("x", encoding="utf-8") as file:
            for editor in roster.editors:
                if args.only and editor.id not in args.only:
                    continue
                history: list[dict[str, str]] = []
                accepted = 0
                for position, (question_id, question) in enumerate(QUESTIONS, 1):
                    answer = None
                    for asked in (1, 2):
                        messages = [
                            {"role": "system", "content": INSTRUCTIONS},
                            *history,
                            {"role": "user", "content": question},
                        ]
                        attempt = client.complete(
                            editor.id,
                            messages,
                            purpose="trial-interview",
                            max_tokens=MAX_TOKENS,
                            timeout_s=TIMEOUT_S,
                        )
                        codes = None
                        text = attempt.text or ""
                        if attempt.outcome == "answered":
                            if authorship_ok(editor, attempt.routed_via):
                                codes = check_answer(
                                    text,
                                    attempt.finish_reason,
                                    (),
                                    min_words=MIN_WORDS,
                                    max_words=MAX_WORDS,
                                )
                                if links_in(text):
                                    codes.append("has_link")
                            else:
                                codes = ["wrong_author"]
                        row = {
                            "kind": "answer",
                            "model_id": editor.id,
                            "position": position,
                            "question_id": question_id,
                            "asked": asked,
                            "outcome": attempt.outcome,
                            "status_code": attempt.status_code,
                            "finish_reason": attempt.finish_reason,
                            "routed_via": attempt.routed_via_raw,
                            "retry_at": attempt.retry_at.isoformat()
                            if attempt.retry_at
                            else None,
                            "duration_s": round(attempt.duration_s, 1),
                            "prompt_tokens": attempt.prompt_tokens,
                            "completion_tokens": attempt.completion_tokens,
                            "reasoning_chars": attempt.reasoning_chars,
                            "check_codes": codes,
                            "word_count": len(text.split())
                            if attempt.outcome == "answered"
                            else None,
                            "text": attempt.text,
                        }
                        file.write(json.dumps(row, ensure_ascii=False) + "\n")
                        file.flush()
                        print(
                            f"{editor.id} {question_id} ask {asked}: {attempt.outcome} "
                            f"status={attempt.status_code} finish={attempt.finish_reason} "
                            f"words={row['word_count']} codes={codes} "
                            f"tokens={attempt.prompt_tokens}/{attempt.completion_tokens} {attempt.duration_s:.0f}s",
                            flush=True,
                        )
                        time.sleep(args.pause)
                        if codes == []:
                            answer = text
                            break
                    if answer is None:
                        break
                    accepted += 1
                    history += [
                        {"role": "user", "content": question},
                        {"role": "assistant", "content": answer},
                    ]
                print(
                    f"{editor.id}: accepted {accepted} of {len(QUESTIONS)}", flush=True
                )
    except (SettingsError, RosterError, GatewayUnreachable, OSError) as error:
        print(error, file=sys.stderr)
        return 1
    print(f"records={out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
