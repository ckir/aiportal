# Warning signal fork: counter-turn (round 2)

Reviewed strictly at commit `55f509d` (no working-tree assumptions, no mutating commands, no gateway contact).

## What I measured at the four places (`55f509d`)

1. **`src/aiportal/poll.py` (`poll_once` lines 37–59, `_probe_next` lines 62–88, `_read_line` lines 115–128, `poll_report` lines 151–180)**
   - One tick checks `until` (lines 48–49), opens `out_path` in `"a+b"` (line 56), calls `client.list_models()` (line 64), computes `on_duty` (line 68), reads the round-robin index from `state_path` (line 69), picks one `editor = roster.editors[index]` (line 70), and advances the index before probing (line 72).
   - If `editor.id not in on_duty`, it records `outcome = "not_ready"` and makes no model call (lines 74–76).
   - Otherwise it makes **one** call: `client.complete(editor.id, _PROBE_MESSAGES, purpose="poll", max_tokens=512, timeout_s=60)` where `_PROBE_MESSAGES` is `"Reply with the single word: ready"` (lines 12, 77).
   - Each roster model is asked once every `len(roster.editors)` ticks (on a 9-model roster with `OnCalendar=*:0/30`, once every 4.5 hours).
   - Results are appended as JSONL to `out_path` with `_KEYS` (lines 14–29) and read back by `_read_line` / `poll_report`.

2. **`ops/dev/aiportal-poll.service` and `ops/dev/aiportal-poll.timer`**
   - Runs every 30 minutes (`OnCalendar=*:0/30`, timer line 6).
   - Stops at `AIPORTAL_POLL_UNTIL=2026-12-30T04:00:00+00:00` (service line 10).
   - Runs from a frozen checkout at `%h/.local/share/aiportal-runtime/poll` (service lines 9, 11).

3. **`docs/superpowers/plans/2026-12-24-aiportal-n1-prompt-matchup-newsroom.md`**
   - Line 45 records the 2026-12-24 owner ruling: warn when fewer than five roster models had an accepted answer in the last 24 hours, not the ready flag.
   - Task 7 (line 342) specifies `newsroom-status` makes no model call (model list only) and prints `WARNING: fewer than five roster models answered in the last 24 hours` when below five.
   - "Not in this plan" explicitly leaves out how a warning reaches the owner beyond `newsroom-status` (line 368) and re-picking the roster from the sweep (line 369).

4. **`src/aiportal/cli.py` (`_status_of_database` lines 177–221, `_newsroom_status` lines 224–284)**
   - `last published matchup` (lines 203–212) selects `prompt_id`, `voting_closes_at`, and entry count ordered by `published_at DESC LIMIT 1`, but does not print `published_at` or its age.
   - `roster answered in the last 24 hours` (lines 246–250, 271–273) counts distinct `editor_id` with `purpose = 'answer' AND accepted = 1 AND started_at >= now - 24h` in the current roster, and emits `WARNING: fewer than five roster models answered in the last 24 hours` if `answering < 5`.
   - From the database alone, `newsroom-status` can compute `published_at` / age since the last published matchup, `last_run` age, last edition state/matchup_state/calls, and the 24h distinct-editor count.

## Answers to the four questions

### 1. Does a probe of idle roster models already exist?
Yes. `poll.py` (`_probe_next`) already probes every roster model in round-robin order with a single short call (`max_tokens=512`, `timeout_s=60`), including idle ones. What separates it from the Option D probe I recommended:
- **Storage**: appended to a standalone JSONL file (`out_path`), not the newsroom SQLite database.
- **Reader**: only `poll_report` reads it; `newsroom-status` does not.
- **Lifetime**: capped by `AIPORTAL_POLL_UNTIL=2026-12-30T04:00:00+00:00` and running from a separate frozen checkout (`%h/.local/share/aiportal-runtime/poll`).
- **Smallest change to let `newsroom-status` use it**: keep `poll.py` as-is (or point a non-expiring unit at the same `poll-once` command after the roster re-pick) and have `newsroom-status` optionally summarize recent lines from the poll JSONL file (if present) without calling any model.

### 2. Smallest change to `newsroom-status` for merging THIS branch
Keep `newsroom-status` strictly read-only and DB-only (no model calls, no poll-file coupling yet):
- In `_status_of_database` (`cli.py` lines 203–212), also select `published_at` on the `last published matchup` query (and print it, or its age).
- In `_newsroom_status` (`cli.py` lines 271–273):
  - Keep printing `roster answered in the last 24 hours: {answering}` as an informational line.
  - **Stop warning on `answering < 5`** (it is always true on a healthy 4-slot day).
  - Instead, warn on **publishing health** from the DB: when `last edition` is absent or older than expected / has `matchup_state != 'published'`, or `last published matchup` is `None` or older than the publishing cadence (e.g. > 26–36 h). No line is then false on a healthy 4-slot day, and publishing stoppage is never silent.

### 3. Keep, change, withdraw from my first recommendation
- **Keep**: `newsroom-status` must never call a model (`cli.py:296`); the `< 5` 24h answer-count warning is guaranteed false on a healthy `matchup_size = 4` day; publishing health and bench depth are separate concepts.
- **Change**: Instead of building a new daily probe inside `newsroom-run` (Option D), recognize that `poll.py` already exists as a standalone round-robin probe. Any bench-depth signal should either reuse `poll.py`'s JSONL output or wait until after the roster re-pick.
- **Withdraw**: My implicit framing in round 1 that no idle-model probe exists in the repository and that Option D would require adding a new probe loop from scratch inside `newsroom-run`.

### 4. What would change my mind on question 2?
A measurement from the real gateway (after the roster re-pick and `newsroom-run` Step 6) showing that `last published matchup` stays fresh while silent model failures leave fewer than `matchup_size` usable models before a day's run, **and** that the existing `poll.py` timer is kept running (or replaced) with an updated `AIPORTAL_POLL_UNTIL` and acceptable false-warning rate against `max_tokens=8000` answers.
