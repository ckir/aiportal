# N1 Capstone Review — Round 1 (`09cb5cc..ac6eedc`)

Review-only analysis of the committed implementation at `ac6eedc` on branch `n1-prompt-matchup-newsroom`.

## Seats

### Axiom Breaker
No new findings. The core invariants are checked explicitly in Python (`families >= 2` in `settle()`, `len(editors) < 2` in `read_choice()`/`fallback_choice()`/`start_edition()`) and backed by SQLite constraints (`edition.day UNIQUE`, `matchup_edition_kind`, `assignment_live_slot`, `assignment_matchup_editor`, `entry.assignment_id UNIQUE`, `note_day_kind`). One item noted below floor: `entry` has no unique index on `(matchup_id, family)`, so that invariant relies on Python ordering (`_one_per_family` and `appoint_standby`'s `exclude_families`).

### Cascade Analyst
No new findings. `close_interrupted()` closes null-outcome attempts and marks their pending assignments `failed` on the next firing. `GatewayUnreachable` in `_on_duty()`, `start_edition()`, `commission()`, and `appoint_standby()` leaves the database consistent and reverses `calls_used` for `unreachable` answer attempts. In `_fill_slots()`, if `appoint_standby()` raises `GatewayClosed`, `_work()` returns `"open"` before the deadline so transient outages do not prematurely return a matchup.

### State Corruptor
No new findings. `_newsroom_run()` acquires a non-blocking `fcntl.flock` on `newsroom.lock`; writes run inside `BEGIN IMMEDIATE` transactions; `settle()` reads the current matchup state inside the transaction and returns early if no longer `"open"`. `unused_prompts()` orders by `max(matchup.id)` across all states and drops the most recently run prompt when `len(rested) > 1`.

### Boundary Smuggler
No new findings. Model text and `finish_reason` pass through `_clean()` to replace lone surrogates before SQLite writes. `read_choice()` validates `type(number) is int` (rejecting `bool`), bounds `prompt`, filters `editors` against `eligible`, caps `suggest` count and length. `check_answer()` enforces `finish_reason == "stop"`, opening refusal check, word bounds, and `names_found()`. `authorship_ok()` gates on `X-Routed-Via`.

### Mechanism Gamer
No new findings.

### Protocol Pedant
No new findings. `to_db()` formats fixed-width UTC ISO-8601 strings ending in `Z` (with microsecond precision) so lexicographic order matches chronological order. `note.detail` stores JSON with `first_at` and `text`, updating `text` while preserving `first_at` on conflict.

## Discarded Below Floor
1. `entry` table has no `UNIQUE (matchup_id, family)` constraint in `src/aiportal/db.py`; uniqueness by family is enforced only in Python (`_one_per_family` and `appoint_standby`'s `exclude_families`). No normal code path inserts two entries of the same family for one matchup.
2. In `_fill_slots()`, when `calls_used >= max_calls_per_edition`, `appoint_standby()` writes a `cap_reached` note once per unreplaced failed assignment in the same firing. Deduplication by `(day, kind)` in `note` keeps this harmless.

## Open Questions

1. **Where is the weakest place?** Your guess about `run_once`'s loop interacting with `appoint_standby`, `commission`, and the call cap is reasonable, because that is where multi-firing state transitions live. In the code at `ac6eedc`, however, that loop is cleanly bounded: `commission` checks `calls_used >= max_calls_per_edition`, `_take_no_answer` reverses `calls_used` on `unreachable`, and `settle()` checks `max(id)` per slot for `unsettled`. The other place worth watching in practice is the DB-level lack of `UNIQUE (matchup_id, family)` on `entry` if future code paths insert entries directly.
2. **Whole class of failure the seats do not cover?** Operational/external drift outside Python logic: e.g., upstream gateway model ID changes breaking `authorship_ok`, or long-running `systemd` oneshot timeouts if multiple calls hang near `answer_timeout_s` (mitigated partially by `TimeoutStartSec=60min` in `ops/dev/aiportal-newsroom.service`).
3. **Is "at least two entries of different families" enforced by something stronger than statement order?** In `settle()`, it is enforced directly by querying `SELECT count(*), count(DISTINCT family) FROM entry WHERE matchup_id = ?` inside the `BEGIN IMMEDIATE` transaction right before updating `matchup.state = 'published'`. There is no SQLite `TRIGGER` or `CHECK` constraint preventing another writer from manually setting `state = 'published'` or inserting a duplicate family into `entry`.
4. **Which single test in `tests/test_newsroom.py` or `tests/test_cli.py` would you least trust?** I did not read every test body in `tests/test_newsroom.py` and `tests/test_cli.py` during this pass, so I will not guess a specific test name.
