# Panel Review, Round 1: Plan F (Front Desk)

Artifact: `docs/superpowers/plans/2026-12-25-aiportal-f-front-desk.md` at commit `406e8b9`.

## Axiom Breaker
No new findings.

Not examined: Python 3.14 compatibility of Flask 3.1, Werkzeug, Jinja2, and itsdangerous (HYPOTHESIS); Caddy and Unix-socket behavior (deferred to plan D).

## Cascade Analyst
No new findings.

Not examined: Full `src/aiportal/newsroom.py` outside `settle` (lines 380–460 read); live database contents.

## State Corruptor
No new findings.

Not examined: Actual SQLite locking behavior under `mode=rw` URI with `busy_timeout = 5000` on this filesystem (plan reports 0/60 failures for `open_db`; not re-measured).

## Boundary Smuggler

### BS-1 (MINOR) — `URLSafeSerializer` token is signed, not encrypted
- **Task / quoted text:** Task 6, line 556: "`choice` is `skip` or a position `1`..`k` in the token's order - entry ids never appear in a page while authors are hidden"; Task 3, line 255: "`Signer` uses `itsdangerous.URLSafeSerializer(secret, salt=\"reader\")` and `(secret, salt=\"form\")`. The form payload is `{\"m\": matchup_id, \"o\": list(order), \"d\": digest, \"t\": to_db(now)}`."
- **What breaks:** `URLSafeSerializer` (HYPOTHESIS: standard `itsdangerous` behavior) base64-encodes the JSON payload and appends an HMAC signature; anyone viewing the HTML can decode the hidden `token` input and read the raw `entry_id`s and `range_digest`. It does not reveal author names on its own, so it is MINOR, but the claim that entry ids never appear in a page is slightly overstated.
- **Concrete input/sequence:** Reader fetches `GET /matchup/<id>`, base64-decodes the first segment of the `token` field, and reads `"o": [12, 10, 11]`.

Not examined: `itsdangerous` implementation details (labelled HYPOTHESIS); Flask/Werkzeug cookie flag serialization.

## Protocol Pedant
No new findings.

Not examined: `tests/test_newsroom.py` lines 201–1212; `tests/test_cli.py`; `tests/test_settings.py`; `tests/test_newsroom_config.py`.

## Literal Implementer

### LI-1 (BLOCKING) — Task 2 adds a `check_invariants` rule that breaks the existing `add_matchup` helper in `tests/test_newsroom.py`
- **Task / quoted text:** Task 2, lines 186–187: "In `tests/test_newsroom.py`, add to `check_invariants` the problem `\"a published matchup has no salt\"` (`SELECT id FROM matchup WHERE state = 'published' AND (range_salt IS NULL OR range_v4_bits IS NULL)`), and add:"
- **What breaks:** The existing `add_matchup` helper at `tests/test_newsroom.py:142-164` inserts published matchups with `INSERT INTO matchup (edition_id, kind, prompt_id, prompt_text, instructions, state, published_at)` — without `range_salt` or `range_v4_bits`. Because the `newsroom` fixture calls `check_invariants(db)` on teardown (`tests/test_newsroom.py:89`), every existing test that calls `add_matchup(..., "published", ...)` will fail until `add_matchup` is updated to populate both columns. Task 2 does not mention updating `add_matchup`.
- **Concrete input/sequence:** Implementer adds the new SQL check to `check_invariants` and runs `uv run pytest -q tests/test_newsroom.py` without touching `add_matchup`. Teardown fails with `AssertionError: ['a published matchup has no salt']`.
- **Evidence:** `tests/test_newsroom.py:89`, `tests/test_newsroom.py:149-153`.

Not examined: `tests/test_newsroom.py` lines 201–1212 (cannot confirm the exact list of tests calling `add_matchup(..., "published", ...)`).

## Summary of findings
- **BLOCKING:** LI-1 (Task 2 `check_invariants` vs existing `add_matchup` in `tests/test_newsroom.py:149-153`).
- **MATERIAL:** none.
- **MINOR:** BS-1 (Task 6 claim vs `URLSafeSerializer` plaintext payload).

PANEL VERDICT: FINDINGS-2
