"""The `aiportal` command."""

import argparse
import fcntl
import os
import subprocess
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from aiportal.gateway import GatewayClient, GatewayUnreachable
from aiportal.poll import authorship_or_none, poll_once, poll_report
from aiportal.roster import Roster, RosterError, load_roster
from aiportal.settings import Settings, SettingsError, load_settings, read_gateway_key


def make_client(settings: Settings) -> GatewayClient:
    return GatewayClient(
        settings.gateway_url,
        read_gateway_key(settings.gateway_key_file),
        call_log=settings.data_dir / "calls.jsonl",
    )


def _models(settings: Settings, roster: Roster) -> int:
    with make_client(settings) as client:
        models = client.list_models()
    print(f"entries={len(models)}")
    print(f"ready={sum(model.is_ready for model in models)}")
    print(f"on-duty={', '.join(editor.id for editor in roster.on_duty(models)) or 'none'}")
    return 0


def _probe(settings: Settings, roster: Roster, model_id: str) -> int:
    editor = roster.get(model_id)
    if editor is None:
        print(f"{model_id} is not on the roster {settings.roster_file}", file=sys.stderr)
        return 1
    with make_client(settings) as client:
        try:
            attempt = client.complete(
                model_id,
                [{"role": "user", "content": "Reply with the single word: ready"}],
                purpose="probe",
                max_tokens=512,
                timeout_s=60,
            )
        except OSError as error:  # only the call log touches the file system here
            path = error.filename or settings.data_dir / "calls.jsonl"
            print(f"cannot write the call log at {path}: {error.strerror}", file=sys.stderr)
            return 1
    authorship = authorship_or_none(editor, attempt)
    items = {
        "outcome": attempt.outcome,
        "status": attempt.status_code,
        "routed-via": attempt.routed_via_raw,
        "fallback-trail": attempt.fallback_trail,
        "retry-at": attempt.retry_at.isoformat() if attempt.retry_at else None,
        "duration": f"{attempt.duration_s:.2f}s",
        "authorship": None if authorship is None else "ok" if authorship else "fail",
    }
    for name, value in items.items():
        print(f"{name}={'none' if value is None else value}")
    return 0


def _gateway_version() -> str | None:
    try:
        result = subprocess.run(
            ["dpkg-query", "-W", "-f=${Version}", "freellmapi-desktop"], capture_output=True, text=True, timeout=5
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return (result.stdout.strip() or None) if result.returncode == 0 else None


def _cannot_use(error: OSError, fallback: Path) -> int:
    print(f"cannot use {error.filename or fallback}: {error.strerror}", file=sys.stderr)
    return 1


def _poll_once() -> int:
    value = os.environ.get("AIPORTAL_POLL_UNTIL")
    until = None
    if value is not None:
        try:
            until = datetime.fromisoformat(value)
        except ValueError:
            pass
        if until is None or until.utcoffset() is None:
            print(
                "AIPORTAL_POLL_UNTIL must be a date-time with an offset, such as 2026-12-30T12:00:00+00:00",
                file=sys.stderr,
            )
            return 1
    # An expired timer keeps firing: leave before the key file or the data directory is touched.
    if until is not None and datetime.now(UTC) >= until:
        print("poll expired: nothing done")
        return 0
    settings = load_settings()
    roster = load_roster(settings.roster_file)
    try:
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        with (settings.data_dir / "poll.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                print("another tick holds the lock: nothing done")
                return 0
            with make_client(settings) as client:
                line = poll_once(
                    client,
                    roster,
                    state_path=settings.data_dir / "poll-state.json",
                    out_path=settings.data_dir / "availability.jsonl",
                    now=datetime.now(UTC),
                    until=until,
                    gateway_version=_gateway_version(),
                )
    except OSError as error:
        return _cannot_use(error, settings.data_dir)
    if "skipped" in line:
        print("poll expired: nothing done")
    else:
        print(f"gateway={line['gateway']} probed={line['probed'] or 'none'} outcome={line['outcome'] or 'none'}")
    return 0


def _poll_report() -> int:
    settings = load_settings()
    roster = load_roster(settings.roster_file)
    out_path = settings.data_dir / "availability.jsonl"
    try:
        print(poll_report(out_path, roster))
    except OSError as error:
        return _cannot_use(error, out_path)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="aiportal")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("models", help="count the gateway's models and name the roster members on duty")
    probe = commands.add_parser("probe", help="make one call to a roster member")
    probe.add_argument("model_id")
    commands.add_parser("poll-once", help="run one tick of the availability poll")
    commands.add_parser("poll-report", help="summarise what the availability poll has recorded")
    args = parser.parse_args(argv)
    try:
        if args.command == "poll-once":
            return _poll_once()
        if args.command == "poll-report":
            return _poll_report()
        settings = load_settings()
        roster = load_roster(settings.roster_file)
        if args.command == "models":
            return _models(settings, roster)
        return _probe(settings, roster, args.model_id)
    except (SettingsError, RosterError, GatewayUnreachable) as error:
        print(error, file=sys.stderr)
        return 1
