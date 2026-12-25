# Plan I2, Task 5: the interview pages on a real interview

Date: 2026-12-25. Run by the controller only. No gateway call, no port, nothing on the live data.

## What was used

- A copy, made with SQLite's `.backup`, of the scratch database of plan I1's Task 9: schema version 3,
  integrity `ok`, one published interview (id 1, `gpt-oss-120b`, group `existence`, six answers), no matchup.
- The code of branch `i2-interview-pages` at `423fcea`, with the shipped `config/frontdesk.toml` and
  `config/roster.toml`.
- A script outside the repository that builds the application with `create_app` and fetches pages through
  Flask's test client.

## Every page, with the interview published

| Address | Status | Bytes | Links to the interview |
|---|---|---|---|
| `/` | 200 | 1035 | 1 ("Latest interview") |
| `/interviews` | 200 | 829 | 1 |
| `/interviews/1` | 200 | 13441 | - |
| `/questions/q01` to `q06` | 200 each | 2754 to 3170 | 1 each |
| `/models/gpt-oss-120b` | 200 | 1126 | 1 |
| `/feed.xml` | 200 | 549 | 1 item (link and identifier) |
| `/about` | 200 | 2749 | - |

The interview page showed, in order: the label "Interview", "GPT-OSS 120B", "Made by OpenAI · On its
existence · 2026-12-25", "ΓΙΑ ΤΗΝ ΥΠΑΡΞΗ ΤΟΥ", then the six questions, each with its Greek original
beneath it and its answer:

| Question | Paragraphs | Words |
|---|---|---|
| q01 | 3 | 298 |
| q02 | 3 | 285 |
| q03 | 2 | 277 |
| q04 | 2 | 300 |
| q05 | 3 | 328 |
| q06 | 2 | 268 |

The word counts lie in the 268 to 328 range recorded when the interview was made
(`docs/measurements/2026-12-25-i1-first-interview.md`). Read as a reader would: paragraphs are kept,
quotation marks and apostrophes in questions and answers are shown once, and no page holds a doubly
escaped character (`&amp;amp;`, `&amp;#39;`, `&amp;lt;` searched for in every page: none).

There is no "Other models on these questions" line, as only one model has answered this group.

## Withdrawn, then restored

`aiportal interview-withdraw 1`, with `AIPORTAL_DB_FILE` and `AIPORTAL_DATA_DIR` both set to the scratch
copy, answered `interview 1 withdrawn`. At the next request:

- `/interviews/1` and `/questions/q01` to `q06`: 404.
- `/` (615 bytes), `/interviews` (655), `/models/gpt-oss-120b` (938) and `/feed.xml` (216, no item): 200,
  with no link to the interview.

`aiportal interview-restore 1` answered `interview 1 restored`, and every address then answered exactly as
in the first table (same statuses and byte counts).

## What this did not check

- A browser: the pages were read as text, not looked at as rendered.
- Two interviews on one group, a reworded question and a model that has left the roster: covered by the
  tests only.
- The live front desk, which still runs the earlier code.
