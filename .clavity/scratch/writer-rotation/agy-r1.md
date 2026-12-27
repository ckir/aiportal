# Capstone review: writers by rest and fewest meetings (round 1, `34389bd..33266a1`)

## Seats

- **State Corruptor:** no new findings (checked kills before/after `_insert_edition`, `_open_attempt`, `_close_attempt`, and unreachable chief; `close_interrupted` ignores `assignment_id IS NULL`, `_add_calls(-1)` refunds unreachable chief calls, and `test_a_kill_at_any_commit_is_recovered` covers all 14 commits before/after).
- **Cascade Analyst:** `bench = left[: max(1, len(rested) - size - len(picked))]` at `src/aiportal/newsroom.py:135` locks into two disconnected cliques whenever `n == 2 * size` (e.g. 6 of 8 models on duty with `size = 3` alternates `{A,B,C}` and `{D,E,F}` forever, 6/15 pairs; `(4,2)` gets 2/6; `(8,4)` gets 12/28; `(6,2)` stalls at 12/15). Also, after standbys in the previous edition, an earlier-assigned published writer can be picked back-to-back (F1/F2).
- **Axiom Breaker:** design 6.5 states "The writers of the last edition sit out while enough others are on duty", but `pick_writers` benches only the last `size` editors by `max(assignment.id)`; when the last edition used 1+ standbys, its first-assigned published writer falls inside `bench` and can repeat on the very next edition (F1). For clean editions (no standbys) across `n=2..9, size=2..4`, all other 6.5 claims hold (`n=8, size=3` gives gap 2-4 and 28/28 pairs in 17 editions from fresh start).
- **Mechanism Gamer:** no new findings (new and updated tests in `test_chief.py`, `test_newsroom.py`, `test_cli.py`, `test_interview.py` assert exact writer order, pair counts, family exclusion, chief failure modes, and DB invariants).
- **Protocol Pedant:** `chief.py` message/JSON parsing and `cli.py` `newsroom-status` (`planned_by=rotation`) are clean; one leftover phrase in design 6.3 ("the next prompt in the bank" under the stories-only fallback, F3).

## Answers to open questions

1. **Weakest spot:** I agree it is the `bench` formula at `src/aiportal/newsroom.py:135`, for two concrete reasons:
   - **Standbys break "last edition sits out":** Because `turns` is `max(assignment.id)`, an edition that used $k \ge 1$ standbys wrote $size + k$ assignment rows. Slicing off only the tail `size` leaves the first $k$ editors of that edition (often its published writers) inside `bench`, so they can write on two consecutive days even when 4+ rested editors are on duty. Querying the last matchup's `editor_id`s directly (and excluding them while enough others remain) would match design 6.5 cleanly.
   - **`n == 2 * size` clique lock:** With 6 on duty and `size = 3` (realistic on an 8-model roster with 3 OVH models), strict sit-out of the last 3 leaves only 3 others, so the same two trios alternate forever (`6/15` pairs, disconnected Bradley-Terry graph). On a live gateway, changing availability eventually breaks the lock, so this is medium rather than high, but if 2 models stay off duty for weeks it starves cross-group comparisons.

2. **First ten live editions (and what could surprise the owner):** Starting from the three recorded editions (`gpt-oss-120b` in all 3, `lfm3-1.7b` in 2, four others in 1 each, two models—including `gemini-3.5-flash-lite`—never assigned) with all 8 on duty in `config/roster.toml` order (simulated in `/tmp/agy-writer-sim/capstone_check.py`):
   - Edition 4 immediately pairs the two never-assigned models (e.g. `poolside-laguna-xs-2.1` and `gemini-3.5-flash-lite`) with the longest-rested Edition 1 writer (`nemotron-3.5-super-vl`).
   - Edition 5 takes the two Edition 2 writers (`mistral`, `gemma`) plus `lfm3-1.7b` (from Edition 3, because it has met neither `mistral` nor `gemma`).
   - **What could surprise the owner:** Edition 6 brings `gpt-oss-120b` right back (after just 2 editions off), even though it wrote in all three of the first three editions—because `pick_writers` tracks only recency (`max(assignment.id)`), not cumulative turns. Also, `lfm3-1.7b` (which already had 2 turns) appears in Edition 5 after just 1 edition off, and Google's `gemini-3.5-flash-lite` + `gemma-4-26b-a4b` share a matchup by Edition 11 (expected under distinct families `Gemini`/`Gemma`).

3. **Sentences in README, design, or site not kept by the code:**
   - `docs/superpowers/specs/2026-12-22-aiportal-design.md:279` (section 6.5): *"The writers of the last edition sit out while enough others are on duty."* Not kept when the last edition used a standby (F1).
   - `docs/superpowers/specs/2026-12-22-aiportal-design.md:229` (section 6.3): *"For stories, plain code takes over for that edition: the newest uncovered stories, the next prompt in the bank, editors in rotation."* Leftover "the next prompt in the bank" under stories (F3).
   - `README.md` and `site/index.html` match the changed code.

4. **Read least / cannot explain:**
   - I did not read the live SQLite database (staying strictly inside `/tmp/agy-writer-rotation`), so the live 10-edition trace in Q2 used the three-edition summary from round 1 and assumed `poolside-laguna-xs-2.1` was the other untried model; the exact order of Editions 4–6 shifts slightly depending on which four models wrote once and whether any of the first three editions used a standby.
   - I did not read `frontdesk/` templates or `rating.py` again in this round (checked via `git grep` that `planned_by` is unused there).

## Discarded items (contrived edges)

1. **Duplicate families in `eligible` (`newsroom.py:135`):** `len(rested) - size - len(picked)` assumes each picked editor removes 1 editor from `left`; if `rested[0]` and `rested[1]` share a family, `left` shrinks by 2 while `len(picked)` grows by 1, letting `bench` reach 1 slot into the last `size`. Discarded because `config/roster.toml` has one model per family (design 5).
2. **`_ask_for_suggestions` ignores `max_calls_per_edition` (`newsroom.py:243`):** With `max_calls_per_edition = 1`, the chief call would exhaust the cap before any writer is called. Discarded because `max_calls_per_edition` is 16 in `config/newsroom.toml`.

```json
[
  {
    "seat": "Axiom Breaker",
    "id": "F1",
    "file": "src/aiportal/newsroom.py",
    "line": 135,
    "quoted_line": "        bench = left[: max(1, len(rested) - size - len(picked))]",
    "claim-type": "design-code-mismatch",
    "evidence": "Simulated in /tmp/agy-writer-sim/capstone_check.py: after ed1=(e0,e1,e2) and ed2=(e3,e4,e5->standby e6) with turns e3=4,e4=5,e5=6,e6=7 and e7 having met e0..e2 twice, pick_writers(8, 3) returns ['e7', 'e3', 'e0'], repeating ed2 published writer e3.",
    "trigger": "On an 8-editor roster (size=3), when edition N uses 1+ standbys (creating >=4 assignment rows), edition N's earliest-assigned writer falls outside the last 3 assignment ids and can be selected again in edition N+1 despite 4+ non-edition-N editors on duty, contradicting design 6.5 line 279.",
    "severity": "medium",
    "detail": "Approximate sit-out by tail-of-turns breaks whenever standbys are appointed. Exclude editor_ids from the latest matchup's assignments (or entries) while enough other editors are on duty, or update design 6.5 to say the last `size` asked sit out."
  },
  {
    "seat": "Cascade Analyst",
    "id": "F2",
    "file": "src/aiportal/newsroom.py",
    "line": 135,
    "quoted_line": "        bench = left[: max(1, len(rested) - size - len(picked))]",
    "claim-type": "rotation-degradation",
    "evidence": "Simulated 365 editions in /tmp/agy-writer-sim/capstone_check.py for n=2..9, size=2..4: (n=6,size=3) gives 6/15 pairs (two disconnected 3-cliques forever); (n=4,size=2) gives 2/6; (n=8,size=4) gives 12/28; (n=6,size=2) stalls at 12/15.",
    "trigger": "With 6 distinct-family editors on duty and matchup_size=3 (e.g. 2 of 8 roster models off duty), repeated calls to pick_writers + add_published alternate only {e0,e1,e2} and {e3,e4,e5} with len(met)==6 forever and zero cross-group comparisons.",
    "severity": "medium",
    "detail": "Strict sit-out of `size` editors when `n == 2 * size` leaves zero degrees of freedom for least-met pairing. Either accept as a transient state when availability fluctuates, or shrink the sit-out by 1 when `len(rested) == 2 * size`."
  },
  {
    "seat": "Protocol Pedant",
    "id": "F3",
    "file": "docs/superpowers/specs/2026-12-22-aiportal-design.md",
    "line": 229,
    "quoted_line": "edition: the newest uncovered stories, the next prompt in the bank, editors in rotation. The",
    "claim-type": "stale-spec-text",
    "evidence": "Lines 227-230 separate prompt matchups from stories, but the stories fallback still lists 'the next prompt in the bank'.",
    "trigger": "Reading design 6.3 suggests the stories fallback still selects a prompt when the orchestrator is unavailable, whereas prompts are now always selected in plain code before the orchestrator is called.",
    "severity": "low",
    "detail": "Drop 'the next prompt in the bank,' from line 229."
  }
]
```

[VERIFIED: /tmp/agy-writer-rotation/src/aiportal/newsroom.py, src/aiportal/chief.py, src/aiportal/cli.py, src/aiportal/interview.py, src/aiportal/db.py, src/aiportal/newsroom_config.py, config/newsroom.toml, config/roster.toml, README.md, site/index.html, docs/superpowers/specs/2026-12-22-aiportal-design.md, tests/test_chief.py, tests/test_newsroom.py, tests/newsroom_data.py, tests/test_cli.py, tests/test_interview.py]

End of seam writer-rotation-capstone round 1 range 34389bd..33266a1.
[VERDICT: NEGOTIATE - bench formula lets last edition's writer repeat after a standby (F1) and locks into two cliques when n=2*size (F2)]
