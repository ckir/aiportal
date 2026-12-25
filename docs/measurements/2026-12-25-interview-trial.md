# A six-turn interview with each roster editor

Run on 2026-12-25 with `scripts/interview_trial.py`, as section 9 of
`docs/superpowers/specs/2026-12-25-aiportal-interviews-design.md` asks before the plan is
written. Each editor was asked the six questions of the first group (q01 to q06, in English) as
one conversation: each call carried the earlier questions and the editor's accepted answers.
Limits as designed: 8,000 tokens and 240 seconds a call; an answer passes with authorship, a
normal finish, no refusal, 80 to 600 words and no link. Gateway version 0.16.64. Raw records:
`~/.local/share/aiportal/interview-trial-20261225T071822Z.jsonl` (first run) and
`interview-trial-20261225T072648Z.jsonl` (second run).

One interview per editor: this shows what can happen, not how often. Durations are single
readings on a machine doing other work.

## First run, 07:18Z: calls 3 seconds apart, all seven editors (42 calls)

| Editor | Routed via | Accepted | Words per answer | Completion tokens per call | Seconds per call | Stopped by |
|---|---|---|---|---|---|---|
| gpt-oss-120b | groq | 6 of 6 | 246 to 276 | 341 to 396 | 1 | - |
| nemotron-3.5-super-vl | openrouter | 6 of 6 | 229 to 276 | 862 to 1,129 | 10 to 24 | - |
| lfm3-1.7b | openrouter | 6 of 6 | 159 to 252 | 460 to 1,099 | 2 to 8 | - |
| mistral-small-3.2-24b | ovh | 2 of 6 | 195, 244 | 237, 298 | 5 | 429 twice at q03 |
| gemma-4-26b-a4b | ovh | 4 of 6 | 271 to 314 | 1,338 to 6,195 | 9 to 43 | one 502 at q03 (the second ask passed), then 429 twice at q05 |
| qwen3.6-27b | ovh | 2 of 6 | 288, 307 | 1,339, 1,855 | 8 to 10 | 429 twice at q03 |
| poolside-laguna-xs-2.1 | nvidia | 6 of 6 | 228 to 255 | 291 to 330 | 10 to 19 | - |

The three editors served only by OVH, through one key, were refused for rate. Each refusal
named a retry time 2 to 8 minutes ahead.

## Second run, 07:26Z: calls 75 seconds apart, the three OVH editors (18 calls)

| Editor | Accepted | Words per answer | Completion tokens per call | Seconds per call |
|---|---|---|---|---|
| mistral-small-3.2-24b | 6 of 6 | 214 to 341 | 256 to 407 | 4 to 7 |
| gemma-4-26b-a4b | 6 of 6 | 269 to 319 | 1,195 to 2,238 | 9 to 15 |
| qwen3.6-27b | 6 of 6 | 220 to 327 | 1,341 to 2,093 | 7 to 18 |

No call was refused. The feature as designed makes one interview call per firing, 15 minutes
apart.

## What the answers are like (first run, by counting, not by reading)

- No answer failed a check: none was cut off, refused, too short, too long or held a link.
- The largest prompt was about 2,000 tokens at the sixth question; the history is no burden.
- Within one editor's interview, no two answers share more than 3 percent of their four-word
  runs (Mistral's two answers: 11 percent, both opening "As a large language model").
- Six of seven used a word that refers back ("earlier", "before", "previously") at least once;
  `poolside-laguna-xs-2.1` did not. A word count, not a reading.
- `lfm3-1.7b` named itself in three answers and `gemma-4-26b-a4b` its maker in one; the others
  did not name themselves.
- No answer used markdown; answers had one to five paragraphs.

## What this settles and what it does not

- Every roster editor can finish the first group within the designed limits when calls are
  paced. No editor needs `interviews = false` today.
- The largest single answer used 6,195 completion tokens (Gemma, mostly thinking): 8,000 is
  enough here but not by a wide margin.
- Not measured: the other five groups, a second sample, and whether the answers are good.
  Nobody has read the 60 answers through; the owner may wish to.
