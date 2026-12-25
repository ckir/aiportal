# N1 Capstone Round 3 Analysis (`09cb5cc..17a4cd0`)

## Seats

### Fold Auditor
No new findings. Reviewed `b465465`, `55f509d`, `17a4cd0`, and `ac6eedc` (plus stats of `e5f8dd9`, `93e26ac`, `af03238`).
- `b465465` adds `Minimax`/`MINIMAX` and `GOOGLE` to both `other_names` and `ordinary_words` in `config/roster.toml`, matching the owner's ordinary-word rule (ledger #3).
- `55f509d` refuses unknown top-level and editor keys in `load_roster` and rejects blank `display_name`, `family`, `maker`, `other_names`, and `ordinary_words`. Whitespace-only `id`/`upstream_ids` remain tracked (ledger #19).
- `17a4cd0` replaces the `< 5` 24-hour answer warning with a 48-hour publication warning using `coalesce((SELECT max(published_at) FROM matchup), (SELECT min(started_at) FROM edition)) < to_db(now - timedelta(hours=48))`. No editions returns `NULL` (no warning); never-published editions measure from `min(started_at)`; published matchups measure from `max(published_at)`.
- `ac6eedc` orders prompts longest-rested first by `max(id)` in `matchup` across all states and drops the most recently run when more than one prompt is in the bank (ledger #10).

### Schema Lawyer
No new findings. `src/aiportal/db.py` schema, CHECKs, and unique indexes match every `INSERT` and `UPDATE` in `src/aiportal/newsroom.py`:
- `edition.day` uniqueness is guarded by `_may_start`.
- `matchup_edition_kind` matches one prompt matchup per edition.
- `assignment_live_slot` and `assignment_matchup_editor` are respected by `appoint_standby` (inserts only after `'failed'`/`'cancelled'` and excludes all previously asked `editor_id`s).
- `entry.assignment_id` uniqueness is respected because `_take_answer` inserts once on transition to `'delivered'`.
- `note_day_kind` uses `ON CONFLICT (day, kind) DO UPDATE`.

### Time Keeper
No new findings. All persisted timestamps use `to_db()` (UTC, fixed-width `%Y-%m-%dT%H:%M:%S.%fZ`), so SQLite text comparisons match chronological order. `edition.day` uses `started_at.astimezone(newsroom.config.timezone).date().isoformat()`. `deadline_at`, `voting_closes_at`, `retry_at`, and the 24h/48h windows in `cli.py` are all computed in UTC.

### Cascade Analyst
No new findings. `close_interrupted` recovers killed runs by closing null-outcome attempts and failing their pending assignments. Unreachable gateway calls leave assignments `pending` and decrement `calls_used`. `ops/dev/aiportal-newsroom.service` sets `TimeoutStartSec=60min`, covering 16 calls × 180 s (48 min) plus model-list lookups.

### Protocol Pedant
No new findings. `newsroom-status` prints `published_at=...`, emits `WARNING: no matchup published in the last 48 hours` immediately after `last published matchup:`, and keeps `roster answered in the last 24 hours: <n>` informational.

## Discarded Below the Floor
1. `cli.py:216` uses `max(published_at) FROM matchup` without `WHERE state = 'published'`. Since only `state = 'published'` rows ever receive `published_at` in `newsroom.py:428-431`, this is equivalent in normal operation.
2. `newsroom_status` reads `now = _now()` before opening the read-only DB snapshot, which is benign for 24h/48h windows.

## Open Questions
1. None of the fix commits (`b465465`, `55f509d`, `17a4cd0`, `ac6eedc`) introduces a blocking defect; the 48-hour warning's `coalesce` handles empty, never-published, and published databases cleanly, and the rotation rule matches the owner's decision.
2. With foreign keys enabled and normal newsroom writes, no schema-permitted state causes `run_once` to raise on every firing indefinitely.
3. The full end-to-end live-gateway firing sequence under `systemd` (`aiportal-newsroom.timer` -> `aiportal-newsroom.service` -> `flock` -> `newsroom-run`) has not been executed in this review.
4. This round did not read `src/aiportal/gateway.py` in full or the middle spans of `tests/test_cli.py` and `tests/test_newsroom.py`, and did not re-read the full diffs of `e5f8dd9`, `93e26ac`, and `af03238`.
