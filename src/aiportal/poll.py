"""The capped availability poll: one tick, at most one model call, one line."""

import json
import os
from datetime import datetime
from pathlib import Path
from typing import BinaryIO

from aiportal.gateway import Attempt, GatewayClient, GatewayUnreachable
from aiportal.roster import Editor, Roster, authorship_ok

_PROBE_MESSAGES = [{"role": "user", "content": "Reply with the single word: ready"}]

_KEYS = (
    "at",
    "gateway_version",
    "gateway",
    "on_duty",
    "probed",
    "outcome",
    "usable",
    "finish_reason",
    "status_code",
    "routed_via",
    "authorship",
    "fallback_trail",
    "retry_at",
    "duration_s",
)


def authorship_or_none(editor: Editor, attempt: Attempt) -> bool | None:
    """Whether the editor wrote the answer; None without an answer, which has no author."""
    return authorship_ok(editor, attempt.routed_via) if attempt.outcome == "answered" else None


def poll_once(
    client: GatewayClient,
    roster: Roster,
    *,
    state_path: Path,
    out_path: Path,
    now: datetime,
    until: datetime | None,
    gateway_version: str | None,
) -> dict:
    """Run one tick and return the line it wrote, or `{"skipped": "expired"}`."""
    if until is not None and now >= until:
        return {"skipped": "expired"}
    state_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    line = dict.fromkeys(_KEYS)
    line["at"] = now.isoformat()
    line["gateway_version"] = gateway_version
    # Opened before any request: a call whose result cannot be written is wasted.
    with out_path.open("a+b") as out:
        _probe_next(client, roster, state_path, line)
        _append(out, line)
    return line


def _probe_next(client: GatewayClient, roster: Roster, state_path: Path, line: dict) -> None:
    try:
        models = client.list_models()
    except GatewayUnreachable as error:
        line["gateway"] = error.reason
        return
    on_duty = [editor.id for editor in roster.on_duty(models)]
    index = _read_index(state_path) % len(roster.editors)
    editor = roster.editors[index]
    # Advanced before the probe, so a tick killed mid-probe does not repeat its editor.
    _write_index(state_path, (index + 1) % len(roster.editors))
    line.update(gateway="ok", on_duty=on_duty, probed=editor.id)
    if editor.id not in on_duty:
        line["outcome"] = "not_ready"
        return
    attempt = client.complete(editor.id, _PROBE_MESSAGES, purpose="poll", max_tokens=512, timeout_s=60)
    line.update(
        outcome=attempt.outcome,
        usable=attempt.is_usable,
        finish_reason=attempt.finish_reason,
        status_code=attempt.status_code,
        routed_via=attempt.routed_via_raw,
        authorship=authorship_or_none(editor, attempt),
        fallback_trail=attempt.fallback_trail,
        retry_at=attempt.retry_at.isoformat() if attempt.retry_at else None,
        duration_s=attempt.duration_s,
    )


def _read_index(state_path: Path) -> int:
    try:
        index = json.loads(state_path.read_text(encoding="utf-8"))["next"]
    except (OSError, ValueError, RecursionError, LookupError, TypeError):
        return 0
    return index if type(index) is int else 0


def _write_index(state_path: Path, index: int) -> None:
    temporary = state_path.with_name(state_path.name + ".tmp")
    temporary.write_text(json.dumps({"next": index}), encoding="utf-8")
    os.replace(temporary, state_path)


def _append(out: BinaryIO, line: dict) -> None:
    text = json.dumps(line) + "\n"
    # A tick killed mid-write leaves no newline; do not join this line to its remains.
    if out.seek(0, os.SEEK_END):
        out.seek(-1, os.SEEK_END)
        if out.read(1) != b"\n":
            text = "\n" + text
    out.write(text.encode())


def _read_line(raw: bytes) -> dict | None:
    """The tick a line records; None if it cannot be read as one."""
    try:
        line = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        return None
    if not isinstance(line, dict) or not line.keys() >= set(_KEYS) or not isinstance(line["gateway"], str):
        return None
    on_duty = line["on_duty"]
    if on_duty is not None and not (isinstance(on_duty, list) and all(isinstance(id, str) for id in on_duty)):
        return None
    if not all(isinstance(line[key], str | None) for key in ("probed", "outcome", "routed_via")):
        return None
    return line


_COUNTS = (
    "on-duty",
    "probes",
    "answered",
    "usable",
    "authorship-ok",
    "refused",
    "timeouts",
    "errors",
    "unreachable",
)
_OUTCOME_COUNTS = {
    "answered": "answered",
    "refused": "refused",
    "timeout": "timeouts",
    "error": "errors",
    "unreachable": "unreachable",
}


def poll_report(out_path: Path, roster: Roster | None = None) -> str:
    """Counts per editor, then the ticks without a gateway and the lines not read.

    With a roster, every one of its editors has a row, in roster order; ids not on it follow.
    """
    try:
        data = out_path.read_bytes()
    except FileNotFoundError:
        return "no poll data yet"
    counts: dict[str, dict[str, int]] = {}
    routes: dict[str, dict[str, None]] = {}  # a dict keeps first-seen order
    not_ok = unreadable = 0

    def count(id: str, name: str) -> None:
        counts.setdefault(id, dict.fromkeys(_COUNTS, 0))[name] += 1

    for raw in data.splitlines():
        line = _read_line(raw)
        if line is None:
            unreadable += 1
            continue
        if line["gateway"] != "ok":
            not_ok += 1
        for id in line["on_duty"] or ():
            count(id, "on-duty")
        id = line["probed"]
        if id is None:
            continue
        counts.setdefault(id, dict.fromkeys(_COUNTS, 0))
        name = _OUTCOME_COUNTS.get(line["outcome"])
        if name is None:  # not_ready: no call was made
            continue
        count(id, "probes")
        count(id, name)
        if line["usable"] is True:
            count(id, "usable")
        if line["authorship"] is True:
            count(id, "authorship-ok")
        if line["routed_via"] is not None:
            routes.setdefault(id, {})[line["routed_via"]] = None

    listed = [] if roster is None else [editor.id for editor in roster.editors]
    report = []
    for id in listed + sorted(counts.keys() - set(listed)):
        row = counts.get(id) or dict.fromkeys(_COUNTS, 0)
        report.append(f"{id}: " + " ".join(f"{name}={number}" for name, number in row.items()))
        if id in routes:
            report.append(f"  routed-via: {', '.join(routes[id])}")
    report.append(f"gateway-not-ok={not_ok}")
    report.append(f"unreadable-lines={unreadable}")
    return "\n".join(report)
