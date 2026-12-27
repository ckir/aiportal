- Fold Auditor: no new findings on (a)-(f). Each fold is consistent: `start_edition` (newsroom.py:194-198), `chief_messages`, `read_choice`, `fallback_choice` all take one `Prompt`; the empty-bank case now ends in `prompt is None` before the chief is called, and tests/test_newsroom.py:211-212 pins it.
- Contract Lawyer: one low finding, F3 (chief.py:53): a leftover `"prompt"` key discards the whole chief answer.
- Lost-Test Detective: no new findings; see answer 2.

**1. `"prompt": 1` beside the two keys.** `read_choice` requires exactly {editors, suggest} (chief.py:53), so the answer is None and `fallback_choice` runs: the right prompt, but the chief's editors and suggestions are dropped and planned_by is "fallback". It is consistent with the strict contract (an extra `"note"` key already behaved this way, and is still pinned) and the edition publishes correctly, so it is not wrong. But it is the same loss F1 described, now from a harmless leftover key. If you want it gone, ignore a `"prompt"` key (pop it before the key check). I rate it low. No test pins the `"prompt": 1` case either way.

**2. What the old cases guarded.** The cases for a bad `"prompt"` number (99, 0, -1, True, "2", 2.0, None), the 10,000-digit prompt number, `{"prompt": [1]}` and the repeated `"prompt"` key guarded the number-to-prompt mapping, which no longer exists, so the code does not need them. Still guarded: the repeated-key case (now on `"editors"`), the 10,000-digit case (now inside the `editors` list, which exercises the same `json.loads` ValueError path in checker.py:37-40), missing keys, extra keys, wrong types. The empty bank guard moved from `fallback_choice((), ...)` to start_edition (test_newsroom.py:211). One thing no test pins now: that a chief cannot choose the prompt. A chief answer with `"prompt": 2` returns None, so the rested prompt stays; that is true by construction but only `test_choice_is_read` (returns the passed prompt) covers it indirectly.

**3. Untrue sentences.** None found in README line 49 or site/index.html line 118 ("takes the longest-rested prompt ... asks an editor-in-chief model to pick up to three editors"). Design step 4 and 6.5 are now true about the prompt. Two nearby texts are untrue but outside this diff: the design's step 4 still says "a numbered list of candidate stories" and "numbers ... taken from those lists", and the code has no stories; and docs/superpowers/plans/2026-12-24-aiportal-n1-prompt-matchup-newsroom.md:56 still speaks of "a prompt number" (a dated plan, so history).

**4. Examined least.** Tests for `start_edition` beyond the diff (I read the tests/test_chief.py and newsroom_data.py changes only), the remaining uses of `chooses(...)` in other test files, and the plan documents.

**Discarded:** (a) the prompt text is placed in the chief message unquoted; it comes from the operator's file, so not an input risk. (b) the `next(iter(unused_prompts(...)), None)` form is longer than `[:1]` but equivalent.

```json
[
 {
  "seat": "Contract Lawyer",
  "id": "F3",
  "file": "src/aiportal/chief.py",
  "line": 53,
  "quoted_line": "    if found is None or found.keys() != {\"editors\", \"suggest\"}:",
  "claim-type": "behaviour",
  "evidence": "keys must equal {editors, suggest}; a leftover \"prompt\" key makes read_choice return None",
  "trigger": "chief sends {\"prompt\": 1, \"editors\": [...], \"suggest\": [...]}",
  "severity": "low",
  "detail": "fallback_choice runs: right prompt, but the chief's editors and suggestions are dropped; no test pins this case"
 }
]
```

[VERIFIED: /tmp/agy-prompt-rotation diff c8de0df..f7af8c6 (design, chief.py, newsroom.py, tests/newsroom_data.py, tests/test_chief.py, tests/test_cli.py); chief.py, checker.py:32-41, newsroom.py:121-222, README.md, site/index.html, design 6.5 and step 4; grep of tests/test_newsroom.py]
