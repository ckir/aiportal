# Fork: how to cut the interviews work into plans

**Pick:** **Option B** (two plans: backend + front desk accepts v3 first; pages, feed, and About second).

Both A and B satisfy the two goals in the brief:
- Goal (a): `ops/dev/aiportal-newsroom.service:10` and `ops/dev/aiportal-frontdesk.service:9` both run from the same checkout (`%h/.local/share/aiportal-runtime/newsroom`), and `src/aiportal/db.py:238-258` (`open_db_frontdesk`) checks `SCHEMA_VERSION` strictly against the checkout's own constant (`src/aiportal/db.py:10`). So whichever cut is merged, rolling out that checkout upgrades the newsroom and front desk together.
- Goal (b): `interview-withdraw` and `interview-restore` ship in Plan 1 under B (and in the single plan under A), so no interview is ever rendered without a takedown command.

Option B is preferred because it lets the riskiest part — the weekly multi-turn newsroom loop, `interview_try` / `interview_group` state machine, and live gateway behavior — run on the live site before readers see any interview pages.

## Seats

### Cascade Analyst
- Both units share one checkout (`ops/dev/aiportal-newsroom.service:10`, `ops/dev/aiportal-frontdesk.service:9`). A v2 front desk against a v3 database fails `_version_of` (`src/aiportal/db.py:159-167`), and `Restart=on-failure` / `RestartSec=60` (`ops/dev/aiportal-frontdesk.service:12-13`) only retries until the checkout matches.
- Under Option B, Plan 1 must bump `SCHEMA_VERSION = 3` and ensure `open_db_frontdesk` accepts 3 (no extra front-desk queries yet). Because the new tables are additive and `attempt` rows use `purpose = 'interview'`, existing front-desk queries keep working unchanged while interviews are stored unseen.
- Under Option A, one rollout brings both schema v3 and all new routes/templates at once.

### State Corruptor
- Data written by Plan 1 (under B) must be readable by Plan 2 without migration: `interview` stores `display_name`, `maker`, `family`, and `group_titles` as asked; `interview_answer` stores the English and Greek wording as asked (`docs/superpowers/specs/2026-12-25-aiportal-interviews-design.md:242-248`). That makes Plan 2 a pure read/render layer with no schema change.
- One edge to watch: if a test or operator withdraws an interview during Plan 1 before Plan 2 ships, `withdrawn` is already populated when Plan 2 first serves pages; Plan 2 must filter `withdrawn IS NULL` on every surface (list, interview page, question page, profile, home, feed).

### Literal Implementer
- Option B leaves slightly less to guess inside each plan: Plan 1 owns the database schema, `config/interview.toml`, `newsroom.py` integration (`run_once` at `src/aiportal/newsroom.py:518-544`), `interview-withdraw`/`interview-restore`/`suggestions`/`newsroom-status`, and the `ops/dev/aiportal-newsroom.service` timeout bump (`TimeoutStartSec=60min` -> `70min`). Plan 2 owns only the read queries, Flask routes, HTML templates, feed interleaving, and About page copy.
- Option A keeps everything in one plan with zero temporary "accept v3 but show nothing" state, which is simpler to implement if Plan 2 would follow immediately in the same week.

### Resource Vampire
- Option B pays two review/panel/rollout cycles instead of one, and temporarily holds unpublished interviews on disk between the two rollouts.
- Option A pays one review/panel/rollout cycle, but puts both the backend state machine and the public UI/feed changes in a single diff.
- Option C (pages first, or three plans) adds extra cycles or ships dead UI against empty tables.

## Open questions

1. **Where is the real risk concentrated, and does either cut isolate it?**
   The real risk is in the **newsroom's weekly multi-turn loop and failure/retry state machine** (`interview_try`, `interview_group`, `interview_max_calls`, `retry_at`, and live gateway pacing/thinking-token spikes — `docs/measurements/2026-12-25-interview-trial.md:27-28,57-58` saw OVH 429s at 3s spacing and Gemma at 6,195 completion tokens vs. the 8,000 cap). Option B isolates that risk by running it on the live site before any page renders interviews. Option A bundles it with the front-desk UI and feed changes.

2. **Is there a cut neither A nor B names that is better?**
   No. Option C (UI first, or three plans) either ships dead templates against empty tables or adds a third rollout for a modest feature. A feature flag (Option D) adds runtime branching that isn't needed when Option B already gives the same "collect before showing" separation.

3. **Is "plans" even the right unit to decide here, or is the real decision something else?**
   "Plans" is only half of it; the real operational decision is **what gets rolled out together** (since `aiportal-newsroom.service` and `aiportal-frontdesk.service` share one checkout) and **whether you want a live-site soak of the first interview before turning on public pages**. If you want that soak, B is the right cut. If you are confident from the trial and plan to roll out once, A is simpler.

4. **How long would interviews sit unseen under B?**
   I cannot tell from the code. The code fixes the cadence (one interview per week starting at `interview_weekday`, shipped Sunday), not how many days or weeks pass between merging Plan 1 and merging Plan 2.

## What would change my mind
- If Plan 2 is ready to merge and roll out in the same week as Plan 1 (leaving zero soak window), Option A is strictly simpler and avoids a second rollout.
- If the owner wants readers to see the first published interview immediately without waiting for a second merge, Option A is better.
