# Analysis: What the "too few models" warning in `newsroom-status` should count

Reviewed at commit `ffb979f` (`src/aiportal/cli.py`, `config/newsroom.toml`, `docs/superpowers/specs/2026-12-22-aiportal-design.md`, `docs/measurements/2026-12-24-availability.md`).

## Summary

The brief's success criterion ("silent on a healthy day when a full matchup published and every asked model answered, and present when fewer than five roster models are in fact usable") cannot be met by any passive count of `attempt` rows when `matchup_size = 4` and one edition runs per day. Without asking the idle models, the database cannot tell an idle good model from an idle dead one.

## Seats

### Axiom Breaker
- The premise "`answering < 5` in 24 hours" contradicts `matchup_size = 4` with one edition per day. On a healthy day where nothing fails, at most 4 distinct editors receive an `answer` attempt with `accepted = 1`.
- Therefore the current warning in `src/aiportal/cli.py:272-273` (`if answering < 5:`) is guaranteed to fire on every healthy day.
- Option E (lowering the threshold to `<= matchup_size`) silently abandons the goal of warning when standbys are exhausted.

### Mechanism Gamer
- **Option A (7-day window):** Reads healthy when a model died mid-week. `nemotron-3-ultra-550b` answered 4 times on 2026-12-23 and then returned `404` on all 5 turns from 2026-12-24T00:00Z on. A 7-day window keeps counting it as usable for days after it disappeared.
- **Option B (latest reached attempt accepted, no window):** Reads healthy when a previously good model quietly goes `404`/`502` while idle (again `nemotron-3-ultra-550b` before it is next picked).
- **Option C (ready flag AND latest reached attempt accepted or never asked):** Reads healthy when the gateway's ready flag lies. In `docs/measurements/2026-12-24-availability.md`, 5 of 9 models were listed ready on all 80 ticks; only `gpt-oss-120b` answered reliably. A never-asked dead model (`minimax-m3.1-flash`, `glm-5.3`, `gemma-4-31b`) counts as usable.
- **Option D (daily probe of idle models):** Can still read healthy if a model answers a short probe (`max_tokens=512`) and later fails a full `answer` (`max_tokens=8000`) or goes down after the probe, though it is far stronger than A/B/C/E.
- **Option E (lower threshold to 4):** Reads healthy with zero standbys left.

### Operator's Eyes
- Today, `WARNING: fewer than five roster models answered in the last 24 hours` fires on every healthy day, training the owner to ignore it.
- Putting a probe inside `newsroom-status` breaks its contract (`cli.py:296`: `"say what the newsroom has done; no model is called"`). Operators expect status commands to be fast, read-only, and free of side effects.
- Reporting *both* published health (`last published matchup` age / outcome) and bench depth (distinct usable models minus `matchup_size`) tells the owner immediately whether today's edition is broken or just thin on standbys.

### Cost Accountant
- **Options A, B, C, E:** 0 extra gateway calls per day, 0 new tables.
- **Option D:** Up to `len(roster) - matchup_size` short probe calls per day (5/day on a 9-model roster when 4 already answered that day). On a free tier where OVH models hit 2–14 hour retry-after windows after a single 429, probing them daily uses minimal quota but may still return 429 if timed poorly.
- **Existing poll:** `availability.jsonl` already spends poll ticks every 30 minutes (8–9 turns per model over 39.5 h) until 2026-12-30T04:00Z. Reusing that data costs 0 extra calls while the poll is running.

## Open Questions

### 1. False warning and false silence per option
Your guess is **right**: without a probe, no passive signal can distinguish an idle good model from an idle dead one.

- **Option A (7-day window):**
  - *False warning:* A healthy newsroom runs 4 reliable models every day for a week; no standby is ever asked, so `answering == 4 < 5` warns every day.
  - *False silence:* `nemotron-3-ultra-550b` answered on 2026-12-23 and returned 404 on 2026-12-24; it still counts as usable for the rest of the 7-day window.
- **Option B (latest reached attempt accepted):**
  - *False warning:* Only 4 models have ever been asked, or a healthy 5th model hit a single transient 429 on its last attempt.
  - *False silence:* A model that previously answered (`nemotron-3-ultra-550b`) silently disappears upstream while idle.
- **Option C (ready flag AND latest reached attempt accepted or never asked):**
  - *False warning:* A working model is briefly off duty (OVH models were listed ready on only 1–9 of 80 ticks) or had one transient 429.
  - *False silence:* All 5 always-ready models (`gpt-oss-120b`, `nemotron`, `glm-5.3`, `gemma-4-31b`, `minimax-m3.1-flash`) are counted if never asked or previously accepted, even though only 1 answered reliably.
- **Option D (daily probe of idle models):**
  - *False warning:* A healthy model hits a single transient 429 during its one daily probe (like the OVH models did on their single asks).
  - *False silence:* A model answers a short probe (`max_tokens=512`) but fails a full `answer` (`max_tokens=8000`) or goes down later that day.
- **Option E (threshold depends on `matchup_size`, e.g. `< 4`):**
  - *False warning:* None on a healthy 4-slot day.
  - *False silence:* Only 4 usable models exist (zero standbys), yet the warning stays silent.

### 2. Unnamed option
**Option F: Separate published health from bench depth, and reuse existing poll data.** Warn on (1) `last published matchup` age / failed edition (the actual outage signal), and (2) bench depth read from the existing `availability.jsonl` poll (while it runs) or a single daily rotation probe inside `newsroom-run` (not `newsroom-status`).

### 3. Is "fewer than five usable" the right quantity?
Not by itself. "Fewer than five" is `matchup_size (4) + 1 standby`, which conflates *can we publish today?* with *how many standbys remain?*. The owner needs two distinct facts:
1. Whether today's edition published (critical).
2. How many standbys remain beyond `matchup_size` (capacity warning).

### 4. Fewest new gateway calls and least new state?
With zero new gateway calls and zero new state, **no option meets the success criterion** because passive counts cannot detect idle deaths. Among options that do meet it, **Option D** (run inside `newsroom-run`, never inside `newsroom-status`) is the smallest direct mechanism, costing up to `len(roster) - matchup_size` (5) short calls per day with no new database table if probes are recorded as attempts or in the existing poll log.

[VERIFIED: docs/superpowers/specs/2026-12-22-aiportal-design.md (ffb979f, sections 5 and 9), src/aiportal/cli.py (ffb979f, lines 190-320), config/newsroom.toml (ffb979f), docs/measurements/2026-12-24-availability.md (ffb979f), .clavity/seams/n1-warning-signal-first.md]

End of the warning signal fork brief b61f0d44.

[VERDICT: NEGOTIATE - move the warning away from passive 24h answer counts to either a daily probe outside newsroom-status (Option D) or a two-part alert separating published health from bench depth]
