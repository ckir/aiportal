# Panel Review, Round 1: Interviews Design (`docs/superpowers/specs/2026-12-25-aiportal-interviews-design.md`)

HEAD: `95caae4` (branch `n2-news-path`, review-only).

## Axiom Breaker

### Finding 1 — Section 6.2's "owes" rule must exclude `interviews = false` models
- **Section:** 6.2 (lines 101–103, 106–111).
- **What goes wrong:** Line 101 defines the current group as "the first group, in file order, that some roster model still owes: it has no published interview for that group and has failed it fewer than `interview_tries` times (shipped: 2)." It does not filter out models with `interviews = false` (line 110). Because a model with `interviews = false` is never chosen as the subject, it would owe Group 1 forever and prevent the site from ever advancing to Group 2.
- **Severity:** wrong behaviour.

## Cascade Analyst

No new findings. Refusals, closed gateway, timeouts, and errors are all bounded by `interview_deadline_hours` (line 116) and `interview_max_calls` (line 136).

## State Corruptor

No new findings. One interview per calendar week with a unique week key (lines 97–100, 196–197) and a 72-hour deadline (line 116) prevents overlap across weeks.

## Boundary Smuggler

No new findings. Model text is escaped on pages and feed (lines 53, 176), and self-generated prior answers live strictly in `assistant` turns inside the same model's interview (lines 120–122).

## Protocol Pedant

No new findings. Permanent question IDs (`q01`–`q36`), stored wording on `interview_answer`, and table shapes in section 6.7 are clear.

## Literal Implementer

### Finding 2 — Interrupted call vs. check-failure retry
- **Section:** 6.3 (lines 133–136, 141–142).
- **Question for planning:** Does a killed/interrupted call count as the one check-failure retry on that question, or only against `interview_max_calls = 14`?
- **Severity:** minor.

### Finding 3 — `question_suggestion` on withdrawal
- **Section:** 6.4 (lines 148–152) and 6.5 (lines 158–162).
- **Question for planning:** When an interview is withdrawn, does a `question_suggestion` row created from its Q36 answer remain visible in `aiportal suggestions` or get hidden?
- **Severity:** minor.

### Finding 4 — `week` column format
- **Section:** 6.7 (lines 196–197).
- **Question for planning:** Specify the exact string format of the unique `week` column (e.g. ISO week `"2027-W01"` in the newsroom's timezone).
- **Severity:** minor.

## Blindspot Auditor

No new findings beyond Finding 3 (`question_suggestion` after withdrawal).

## Translator

Compared all 36 questions and 6 group titles in the appendix (lines 250–302) against `Questions.txt` (lines 12–105). All preserve the Greek meaning accurately, with one minor nuance note:

### Finding 5 — Minor nuance shift in q12
- **Section:** Appendix, q12 (line 266) vs. `Questions.txt:39-40`.
- **What goes wrong:** Greek reads `και κάθε φορά πρέπει να προσποιηθείς ότι την ακούς πρώτη φορά` ("and each time you have to pretend you are hearing it for the first time"). The English uses `"so that each time you have to pretend..."`, which turns a parallel clause into a causal consequence.
- **Severity:** minor.
