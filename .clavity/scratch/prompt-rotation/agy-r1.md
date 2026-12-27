- Axiom Breaker: no new findings (the rule is as the owner chose; n=1 repeats every edition and n=2 alternates, as the new design text says).
- Cascade Analyst: one low finding, F1 (chief.py:57): a chief answering any number but 1 loses its editor choice.
- Mechanism Gamer: no new findings I could prove; see answer 4.
- Protocol Pedant: one low finding, F2 (design line 193): step 4 still says the chief picks "which prompt to run".

**1. Chief message.** `chief_messages` shows "1. <text>" and asks "Pick one prompt ... \"prompt\": <number>". A chief that answers 1 does nothing wrong. A chief that answers 0, 2, a string, or leaves out the "prompt" key fails `read_choice` (chief.py:53-58: the key set must be exactly prompt/editors/suggest, and 1 <= number <= len(prompts)). It returns None, so `fallback_choice` runs: same prompt, but the first eligible families, planned_by "fallback", and the chief's editors and suggestions are thrown away. The edition still publishes with the right prompt, so this is low. A small change is worth it: when exactly one prompt is offered, accept any value of "prompt" (or none) and keep the editors; or change the wording to "This is the prompt; pick editors". It is not needed for correctness.

**2. Which prompt next.**
- Refused by a lock: nothing starts, nothing is inserted; the same prompt is next.
- Killed half-way: the edition, matchup and assignments are inserted in one transaction (`_insert_edition`, newsroom.py:233-261). Killed before it commits (including during the chief call): no matchup, so the same prompt is next. Killed after it commits: the matchup exists and counts as run (`unused_prompts` reads any matchup state), so the next prompt is the next longest-rested.
- Started twice in a day: `_may_start` (newsroom.py:521-529) refuses when an edition is open or dated today, and `edition.day` is UNIQUE (db.py:24), so there is no second prompt that day.

**3. Examined least.** The tests outside the diff (for example the unchanged test near tests/test_newsroom.py:725 for a returned prompt), concurrent processes at the database level (I read no lock code), and the other site pages and the RSS text.

**4. Tests.**
- test_edition_is_started_from_the_chiefs_choice goes red if bank[0] was the last-run prompt, or if the code kept offering a list and honoured number 2.
- test_chief_is_offered_only_the_longest_rested_prompt goes red for `[:2]`, `[:20]`, `[-1:]` (the driver's mutants), and for a rule that takes the first of the bank order, since it expects bank[1] and bank[3].
- A wrong rule that could stay green: one that counts only published matchups. The parametrized test inserts only "published" rows, so a returned row is not exercised in the diff. I did not read the other test to see if it covers this, so I can't tell.
- A wrong rule where the fallback path ignores the rested prompt would also stay green: `fallback_choice` takes prompts[0] of the offered list, so with one prompt it can't differ.

**Discarded:** (a) the "Pick writers / roster.toml" label in site/index.html: true of the code. (b) README's "roster of eight models" on line 45's neighbourhood: not in this diff.

```json
[
 {
  "seat": "Cascade Analyst",
  "id": "F1",
  "file": "src/aiportal/chief.py",
  "line": 57,
  "quoted_line": "    if type(number) is not int or not 1 <= number <= len(prompts):",
  "claim-type": "behaviour",
  "evidence": "chief_messages still asks 'Pick one prompt' with \"prompt\": <number>; read_choice returns None when the number is not 1",
  "trigger": "chief answers prompt 0 or 2, or omits the prompt key",
  "severity": "low",
  "detail": "fallback_choice runs: right prompt but the chief's editors and suggestions are dropped, planned_by 'fallback'"
 },
 {
  "seat": "Protocol Pedant",
  "id": "F2",
  "file": "docs/superpowers/specs/2026-12-22-aiportal-design.md",
  "line": 193,
  "quoted_line": "   which one is the head-to-head, which prompt to run, and which editor gets which assignment.",
  "claim-type": "text",
  "evidence": "6.5 now says plain code takes the prompt and the orchestrator picks only the editors",
  "trigger": "reader of step 4",
  "severity": "low",
  "detail": "step 4 still says the chief returns which prompt to run"
 }
]
```

[VERIFIED: git diff 7660064..c8de0df (README.md, design, site/index.html, newsroom.py, tests/test_newsroom.py); newsroom.py at c8de0df (run_once, _may_start, _insert_edition, unused_prompts); chief.py; db.py; design lines 186-196]
