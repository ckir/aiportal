# Roster availability, first 39.5 hours of the poll

Written 2026-12-24 for plan S0, Task 6 Step 8. It feeds the roster and free-tier points
still open in section 9 of the design.

## What was measured

- The poll ran every 30 minutes from 2026-12-23T04:00Z to 2026-12-24T19:30Z: 80 ticks,
  none missed, the gateway answered `/v1/models` on all 80 (gateway version 0.16.64).
- Each tick reads which roster models the gateway lists as ready ("on duty") and takes the
  next roster model in turn. If that model is on duty it gets one short question
  (`max_tokens=512`, 60 s limit); if not, the turn is recorded as `not_ready` and no call is
  made. So each model had 8 or 9 turns, and a model that was rarely on duty was rarely asked.
- Figures come from `aiportal poll-report` run by hand at 19:33Z and from
  `~/.local/share/aiportal/availability.jsonl`. The report that was scheduled for
  2026-12-24T04:10Z saved an empty file; its unit removed itself afterwards, so the cause
  was not found.
- Background load on the machine and on the providers was not controlled.

## Result

Two of the nine models ever answered. One of those two stopped answering half way through.

| Model | On duty (of 80 ticks) | Turns | Asked | Answered | Refused (429) | Error | Timed out | Served by |
|---|---|---|---|---|---|---|---|---|
| gpt-oss-120b | 80 | 9 | 9 | 9 | 0 | 0 | 0 | `groq/openai/gpt-oss-120b` |
| nemotron-3-ultra-550b | 80 | 9 | 9 | 4 | 0 | 5 (404) | 0 | `nvidia/nvidia/nemotron-3-ultra-550b-a55b` |
| glm-5.3 | 80 | 9 | 9 | 0 | 0 | 9 (502) | 0 | - |
| gemma-4-31b | 80 | 9 | 9 | 0 | 1 | 8 (502) | 0 | - |
| minimax-m3.1-flash | 80 | 9 | 9 | 0 | 0 | 0 | 9 | - |
| llama-3.3-70b | 9 | 9 | 1 | 0 | 1 | 0 | 0 | - |
| deepseek-v4.1-flash-1017 | 8 | 9 | 1 | 0 | 1 | 0 | 0 | - |
| qwen3.5-397b | 8 | 9 | 1 | 0 | 1 | 0 | 0 | - |
| mistral-small-3.2-24b | 1 | 8 | 1 | 0 | 1 | 0 | 0 | - |

Every answer (13 of 13) finished normally and passed the authorship check against the
roster's upstream ids.

## Per model

- **gpt-oss-120b**: 9 of 9, each in 0.2 to 0.8 s, always through Groq.
- **nemotron-3-ultra-550b**: answered its first four turns (2026-12-23 06:00Z to 19:30Z; 3 s,
  3 s, 14 s, 31 s) and then returned 404 on all five turns from 2026-12-24T00:00Z on. The
  trail reads `model_not_found` at both providers that carry it (nvidia and kilo). The
  gateway kept listing it as ready throughout. This is the model that served as checker in
  the S0 trial. Five consecutive failures over 18 hours look like a withdrawal, not a
  passing fault, but the poll cannot tell the two apart.
- **glm-5.3** and **gemma-4-31b**: 0 answers in 18 asks. Both are served only through
  OpenRouter. Every failure trail shows each of the gateway's OpenRouter keys ending in
  either `auth` or `rate_limited`. This matches what was found on 2026-12-23: six of the ten
  keys filed under OpenRouter in the gateway belong to another service. It is a key problem
  on this machine, not evidence about the models.
- **minimax-m3.1-flash**: 9 of 9 asks ran into the 60 s limit, with no response at all,
  while listed as ready the whole time. Same behaviour as on 2026-12-22.
- **deepseek-v4.1-flash-1017**, **qwen3.5-397b**, **llama-3.3-70b**,
  **mistral-small-3.2-24b**: all four are served through OVH. They were on duty in two short
  windows only (Qwen, Llama and briefly Mistral from 2026-12-23T21:30Z to 2026-12-24T01:30Z;
  DeepSeek from 04:00Z to 07:30Z on 2026-12-24) and each was asked exactly once, when its
  turn happened to fall inside a window. All four were refused as rate-limited, with a retry
  time 2 to 14 hours later. One ask each is not a rate; what the log does show is that they
  were listed as ready on 1 to 9 of 80 ticks.

## What it means

- "Ready" in the model list did not predict an answer. Five models were listed as ready on
  all 80 ticks; one of the five answered reliably.
- The design warns the owner when fewer than five roster models are usable (sections 5
  and 6). By the list's own count that never happened (5 to 8 on duty at every tick). By
  answers, the count was two for the first 20 hours and one after that.
- A prompt matchup needs two writers and the news path needs a writer plus a different
  checker. For the last 19.5 hours of the log only one roster model answered.
- Three separate causes are mixed here and they have different remedies: the OpenRouter
  keys on this machine (GLM, Gemma), OVH's free allowance (DeepSeek, Qwen, Llama, Mistral),
  and models that are listed but do not respond or no longer exist upstream (MiniMax,
  Nemotron).

## Roster file

No change. Both routed-via values seen split to upstream ids `config/roster.toml` already
holds (`openai/gpt-oss-120b`, `nvidia/nemotron-3-ultra-550b-a55b`). MiniMax still has
none. Ids seen only in refusal trails were not promoted.

## Still running

The poll continues until 2026-12-30T04:00Z and stops itself.
