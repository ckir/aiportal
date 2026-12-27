# Capstone review: writers by rest and fewest meetings (round 2, `34389bd..6c820c5`)

## Seats

- **Fold Auditor:** no new findings (`33266a1..6c820c5` folds F1 and F3 cleanly, documents F2 in design 6.5, handles an empty `matchup` table where `max(id)` is `NULL`, fixes the round-1 duplicate-family edge as a bonus, and both new tests genuinely fail without the fold).
- **Upgrade Watcher:** no new findings (schema stays at version 3; old `planned_by` values are accepted everywhere; an edition already open at deploy time finishes via `_work` and `appoint_standby` with the new `_rank`, then the next `start_edition` reads `max(id)` from `matchup` cleanly).
- **Reader's Advocate:** no new findings (`README.md`, `site/index.html`, and design sections 5, 6.3, and 6.5 all match what readers and the operator will see).

## Answers to open questions

1. **Returned / single-answer newest matchup sitting out:** Yes, right that its writers sit out. A returned matchup means most of its cohort failed, timed out, or were refused; sitting them out for one edition keeps the newsroom from immediately re-asking yesterday's failing models (the same reason failed turns count in `_last_turns`). The lone writer that did answer misses one edition and has zero new published meetings, so least-met pulls it back quickly—a small cost vs complicating the rule.
2. **Where to look first if one model wrote twice as often after a month:**
   1. **Gateway availability (`availability.jsonl` / `poll-report`):** `pick_writers` only sees models with `execution_status == "ready"`; persistent downtime (e.g., an OVH outage) lets always-ready models absorb turns.
   2. **Standby assignments (`assignment WHERE replaces IS NOT NULL`):** `appoint_standby` uses `_rank` (last-failed at the end), so reliable models accumulate extra standby turns when others fail.
   3. **Answer acceptance rate (`attempt WHERE purpose = 'answer'`):** `pick_writers` balances *assignments*, not *published entries*; a model failing half its calls publishes half as often.
   4. **Roster changes:** a model added mid-month starts behind on cumulative turns.
3. **Is there a simpler rule with the same effect?** No. `pick_writers` is now ~25 lines with `bench = [editor for editor in left if editor.id not in last_asked] or left`. Dropping `met` (e.g. a fixed stride/shuffle) breaks under variable availability and standbys; dropping `last_asked` allows back-to-back days. Nothing simpler preserves both no-repeat and full pair coverage under real gateway churn.
4. **Read least / cannot explain:** Did not read the live SQLite database or `availability.jsonl` (stayed in `/tmp/agy-writer-rotation`), and did not re-read `frontdesk/` beyond checking via `git grep` that `planned_by` is unused there. Everything in `34389bd..6c820c5` was read in full.

## Discarded items (contrived edges)

1. **`SELECT max(id) FROM matchup` while an edition is open:** Would read an open matchup if `pick_writers` were called mid-edition. Discarded because `_may_start` forbids starting an edition while `closed_at IS NULL`.
2. **Future `kind != 'prompt'` matchups (`N2`):** `SELECT max(id) FROM matchup` does not filter `kind = 'prompt'`, which `N2` will need to consider when top-story matchups are added. Discarded because `db.py` currently enforces `CHECK (kind = 'prompt')`.

```json
[]
```

[VERIFIED: /tmp/agy-writer-rotation/src/aiportal/newsroom.py, src/aiportal/chief.py, src/aiportal/cli.py, src/aiportal/interview.py, src/aiportal/db.py, src/aiportal/newsroom_config.py, config/newsroom.toml, config/roster.toml, README.md, site/index.html, docs/superpowers/specs/2026-12-22-aiportal-design.md, tests/test_chief.py, tests/test_newsroom.py, tests/newsroom_data.py, tests/test_cli.py, tests/test_interview.py]

End of seam writer-rotation-capstone round 2 range 34389bd..6c820c5.
[VERDICT: ALIGNED]
