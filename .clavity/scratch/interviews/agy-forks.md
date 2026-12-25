# Interviews: Design Forks Analysis

HEAD: `80762a6` (branch `n2-news-path`, review-only).

## Fork Picks (I1–I10)

### I1. How the conversation is made — `(a)` six calls with chat history
- Each turn sends the system prompt plus prior Q&A pairs as alternating `user`/`assistant` messages.
- In `docs/measurements/2026-12-25-n2-roster-trial.md:28,30,35-37`, two of seven roster models already hit `length` on a single 4,000-token task (`lfm3-1.7b`, `gemma-4-26b-a4b`). Asking for all six answers in one call (`b`) will blow token limits and fail all-or-nothing. Six independent calls (`c`) break "reads as a conversation."

### I2. Failure half-way — `(a)` wait and resume up to a deadline
- Persist each accepted answer as it arrives; on refusal, timeout, or failed check, leave the interview open and resume from the unanswered question on the next firing until a weekly deadline.
- Dropping and restarting from Q1 (`c`) wastes free-tier calls and discards good answers. Publishing short (`b`) is only a reasonable fallback at the deadline if a threshold (e.g. ≥ 3 answers) was already saved, labelled incomplete.

### I3. Who is interviewed, and when a group changes — `(a)` finish one group across the roster
- Run Group 1 until every roster model has answered it (one model per week), then move to Group 2. That gives readers side-by-side comparisons within weeks rather than months.
- If a model is unreachable in its week, skip it for the next ready model and retry the skipped one before closing the group. New models join the current group; departed models keep their published interviews.

### I4. Where it lives in the machinery — `(b)` separate lifecycle, same timer firing
- Keep interviews on their own schedule/state beside editions, worked by the same timer firing (`src/aiportal/newsroom.py:518-544`), after the daily matchup.
- Folding a 6-call interview into a daily edition (`a`) collides with `deadline_minutes = 180` (`config/newsroom.toml:9`), `max_calls_per_edition = 16` (`config/newsroom.toml:26`), and `_may_start` / `settle` (`src/aiportal/newsroom.py:406-453,507-515`). A separate timer (`c`) adds ops surface without benefit.

### I5. Checks on an interview answer — plain quality checks, no anonymity
- Apply: authorship by `X-Routed-Via` (`src/aiportal/roster.py:114-119`), `finish_reason == "stop"`, refusal (`src/aiportal/checks.py:18-27`), and generous length bounds (e.g. 50–800 words — conversational turns vary widely).
- Do NOT apply the matchup naming rule (`src/aiportal/checks.py:73`) since interviews are signed. Ask once more on failure before waiting/marking failed.

### I6. The questions' text — `(a)` fixed English translation beside Greek, stable IDs
- Keep English and Greek together in a config file (e.g. `config/questions.toml`), approved once by the owner. Translating at runtime (`b`) wastes calls and drifts wording across models.
- Give each question a stable string `id` (following `Prompt.id` in `src/aiportal/newsroom_config.py:13,41-42`) so answers join reliably even after wording edits.

### I7. Question 36 and suggested questions — store whole answer for owner review
- Do not spend a second model call rewriting Q36; store the raw answer for the owner to read and promote to `config/questions.toml` via a CLI command (or manual edit).
- Note: the existing `suggestion` table has `edition_id INTEGER NOT NULL REFERENCES edition` (`src/aiportal/db.py:90-96`), so Q36 answers either need their own table or a nullable `edition_id`.

### I8. Reading and reacting — both views, profile now, reactions later
- Build both one page per interview (full conversation) and one page per question (side-by-side comparison across models).
- Put interviews on the model's profile page immediately (owner decision). Defer "appreciate" reactions and RSS feed items until after the core pages ship.

### I9. Schema and the parked news plan — Interviews takes v3, N2a bumps to v4
- Since interviews goes first, it takes `SCHEMA_VERSION = 3` (`src/aiportal/db.py:10`). Parked plan N2a (`docs/superpowers/plans/2026-12-25-aiportal-n2a-news-newsroom.md`) moves to version 4 and must re-verify its upgrade chain, `tests/test_db.py`, `cli.py` run/status lines, and `open_db_frontdesk` version check after interviews merges.

### I10. Withdrawal — yes, minimal withdrawal before showing
- Signed interviews are models speaking freely under a maker's name. Include a minimal `withdraw`/`restore` command (e.g. nullable `withdrawn_at` flag) before any interview page is exposed publicly.

## Lenses

### Axiom Breaker
- The existing `suggestion` table (`src/aiportal/db.py:92`) requires `edition_id NOT NULL`, so reusing it directly for interviews conflicts with keeping interviews separate from daily editions (I4b).

### Cascade Analyst
- If an interview waits past the end of its week with 3 answers saved, I2(a) needs an explicit deadline rule (close incomplete or drop) so it cannot block the next week's interview indefinitely.

### Literal Implementer
- `config/newsroom.toml` already shares `read_settings` (`src/aiportal/newsroom_config.py:54-73`) with the front desk; any new interview settings must respect its `int >= 1` rule.

### Blindspot Auditor
- Signed philosophical answers carry reputational risk under a maker's name; I10's minimal withdrawal closes the main operator blindspot.

### Boundary Smuggler
- Prior model answers fed back into chat history (I1a) are untrusted model text; they are self-generated within the same interview, so keeping them strictly as `assistant` turns (and replacing lone surrogates as `_clean` does in `src/aiportal/newsroom.py:49-51`) bounds the risk.

## Open Questions

1. **Weakest point:** I1/I2 on small/free-tier models is indeed weak (`n2-roster-trial.md:28,30`), and equally weak is **unmeasured multi-turn voice quality**: whether smaller models stay distinct and non-repetitive across six philosophical turns.
2. **Unmentioned alternative:** An adaptive interviewer (where a chief model reads answer *k* and asks a tailored follow-up *k+1*) would read more like a real interview, at the cost of breaking the owner's "same six questions to every model" comparison.
3. **Right unit of comparison?** Yes: readers can immediately compare how different models handle the exact same question (e.g. "What happens between two conversations?") without needing to read six full interviews first.
4. **Cannot tell from files:** Whether all 7 roster models complete 6 sequential turns within token/time budgets, whether their answers are distinct rather than generic boilerplate, and whether English translations preserve the nuance of `Questions.txt`.
