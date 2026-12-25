# Plan I1, Task 9: one real interview on scratch data

Date: 2026-12-25, 10:00 to 10:09 UTC. Code: branch `i1-interviews` at `2058e3c` for the interview itself, `7cdf4a5` for the commands. Run by the controller only, at the top level.

## What was run

- A scratch database and data directory in the session scratchpad; the live database was not touched.
- The shipped roster, newsroom settings and prompts; a copy of `config/interview.toml` with only `interview_weekday` changed to today's weekday (Friday), so that an interview week had begun.
- A short script built a `Newsroom` with the real gateway client and called `work_interview` once per firing, 75 seconds apart (the trial's pacing), until it returned `published` or `failed`. Only real time moved.

## Result

The interview was published: model `gpt-oss-120b` (the first in the roster; no model had been interviewed before), group `existence`, six calls of the fourteen allowed, no re-ask, no refusal, no timeout.

| Question | Outcome | Words | Check codes | Seconds | Routed via |
|---|---|---|---|---|---|
| q01 | answered, accepted | 298 | none | 1.1 | groq/openai/gpt-oss-120b |
| q02 | answered, accepted | 285 | none | 0.9 | groq/openai/gpt-oss-120b |
| q03 | answered, accepted | 277 | none | 0.8 | groq/openai/gpt-oss-120b |
| q04 | answered, accepted | 300 | none | 1.1 | groq/openai/gpt-oss-120b |
| q05 | answered, accepted | 328 | none | 1.2 | groq/openai/gpt-oss-120b |
| q06 | answered, accepted | 268 | none | 1.0 | groq/openai/gpt-oss-120b |

The answers refer back to one another (the fifth speaks of "the same weight matrix" in the terms of the third), as in the trial. The whole text, as `aiportal interview-show 1` printed it, is kept outside the repository in `~/.local/share/aiportal/interview-scratch-20261225T1000Z.txt`.

## What went wrong

- The controller's reporting script asked for two columns that `attempt` does not have (`passed`, `latency_ms`; they are `accepted`, `duration_s`) and stopped after the first call. The script was corrected and started again about two minutes later. The interview went on from the stored state: the second run asked q02 with q01's answer in the conversation, and the six calls are six rows. So the wall time of 305 seconds for the second run covers five calls; the first call was made in the first run. The first firing of the second run was not 75 seconds after the first call but about two minutes.
- Nothing failed in the feature.

## The commands, on the same scratch data

- `aiportal interviews`: `1  2026-12-25  gpt-oss-120b  existence  published`
- `aiportal interview-show 1`: the heading `Interview 1: GPT-OSS 120B (OpenAI), On its existence, week 2026-12-25, published`, then the six questions at the margin with their answers indented.
- `aiportal newsroom-status`: `last interview: id=1 week=2026-12-25 model=gpt-oss-120b group=existence state=published answers=6/6 calls=6/14`, `next interview: this week's is made`, `new suggestions: 0`.
- `aiportal suggestions`: `no suggestions yet` (this group does not hold q36).
- `aiportal interview-withdraw 1`: `interview 1 withdrawn`; the list then shows `published withdrawn`.
- `aiportal interview-restore 1`: `interview 1 restored`; the list shows `published` again.

## Not covered by this run

- A group holding q36, and so a stored suggestion.
- A model that is rate-limited when asked (the three that share the OVH key), a re-ask, a refusal with a wait, a deadline.
- The timer: the run called `work_interview` directly, not `aiportal newsroom-run`, and 75 seconds apart, not fifteen minutes.
