"""The `aiportal` command."""

import argparse
import sys
from collections.abc import Sequence

from aiportal.gateway import GatewayClient, GatewayUnreachable
from aiportal.roster import Roster, RosterError, authorship_ok, load_roster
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
    items = {
        "outcome": attempt.outcome,
        "status": attempt.status_code,
        "routed-via": attempt.routed_via_raw,
        "fallback-trail": attempt.fallback_trail,
        "retry-at": attempt.retry_at.isoformat() if attempt.retry_at else None,
        "duration": f"{attempt.duration_s:.2f}s",
        "authorship": "ok" if authorship_ok(editor, attempt.routed_via) else "fail",
    }
    for name, value in items.items():
        print(f"{name}={'none' if value is None else value}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="aiportal")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("models", help="count the gateway's models and name the roster members on duty")
    probe = commands.add_parser("probe", help="make one call to a roster member")
    probe.add_argument("model_id")
    args = parser.parse_args(argv)
    try:
        settings = load_settings()
        roster = load_roster(settings.roster_file)
        if args.command == "models":
            return _models(settings, roster)
        return _probe(settings, roster, args.model_id)
    except (SettingsError, RosterError, GatewayUnreachable) as error:
        print(error, file=sys.stderr)
        return 1
