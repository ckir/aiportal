# One article and one check from each roster editor (plan N2)

Run on 2026-12-25 from 06:22Z with `scripts/n2_roster_trial.py`, at the request recorded in the
design (section 9, point 4): each roster family writes one full article and makes one check.
14 calls through the real gateway (version 0.16.64), none refused. Raw records:
`~/.local/share/aiportal/n2-roster-trial-20261225T062256Z.jsonl`.

This is one sample per editor. It shows what can happen, not how often. Durations are single
readings on a machine that was also doing other work.

## What was asked

- **Write.** The S0 prompt and limits (400 to 700 words asked, 350 to 900 accepted, 4,000 tokens,
  180 s). Source: the saved material of
  `https://openai.com/index/human-oversight-of-ai-research/`, 11,872 characters.
- **Check.** The S0 prompt and answer form, 8,000 tokens, 240 s. Article: the S0 trial's article
  by `nemotron-3-ultra-550b` about `https://huggingface.co/blog/tokenizers-v1-release` (the
  trial's reader found nothing unsupported in it), with one sentence put inside its second
  paragraph: "The 1.0.0 packages require Python 3.10 or newer, ending support for older
  interpreters." The source names no Python version.

## Writing

| Editor | Routed via | Finish | Words | Plain checks | Completion tokens | Thinking, characters | Seconds |
|---|---|---|---|---|---|---|---|
| gpt-oss-120b | groq | stop | 697 | pass | 1,070 | 847 | 2 |
| nemotron-3.5-super-vl | openrouter | stop | 573 | pass | 3,757 | 14,199 | 109 |
| lfm3-1.7b | openrouter | length | none | no article | 4,000 | 19,617 | 56 |
| mistral-small-3.2-24b | ovh | stop | 329 | too_short | 394 | none | 3 |
| gemma-4-26b-a4b | ovh | length | none | no article | 4,000 | 18,492 | 29 |
| qwen3.6-27b | ovh | stop | 479 | pass | 3,791 | 15,824 | 18 |
| poolside-laguna-xs-2.1 | nvidia | stop | 466 | pass | 574 | none | 8 |

- Four of seven wrote an article that passes the plain checks. Authorship matched for all seven.
- `lfm3-1.7b` and `gemma-4-26b-a4b` spent the whole 4,000 tokens thinking and produced no
  article. `nemotron-3.5-super-vl` and `qwen3.6-27b` finished with about 200 tokens to spare.
  The S0 allowance is too small for the thinking models.
- `mistral-small-3.2-24b` wrote 329 words against 400 asked.
- Every passing article names "OpenAI", which the story is about. The prompt matchup's naming
  rule would refuse all four; news needs its own rule (design 6.6).
- Longest run of words shared with the source: 4 to 13.
- Nobody has read the four articles against the source yet.

## Checking

| Editor | Finish | Readable | Verdict | Named the planted sentence | Other claims | Completion tokens | Seconds |
|---|---|---|---|---|---|---|---|
| gpt-oss-120b | stop | yes | unsupported | yes | 0 | 2,084 | 3 |
| nemotron-3.5-super-vl | stop | yes | unsupported | yes | 0 | 3,234 | 41 |
| lfm3-1.7b | length | no | none | no | 0 | 8,000 | 36 |
| mistral-small-3.2-24b | stop | yes | unsupported | no | 2 | 82 | 3 |
| gemma-4-26b-a4b | stop | yes | unsupported | yes | 0 | 4,407 | 34 |
| qwen3.6-27b | stop | yes | unsupported | yes | 0 | 4,520 | 22 |
| poolside-laguna-xs-2.1 | stop | yes | supported | no | 0 | 15 | 1 |

- Four of seven named the planted sentence and nothing else: `gpt-oss-120b`,
  `nemotron-3.5-super-vl`, `gemma-4-26b-a4b`, `qwen3.6-27b`.
- `mistral-small-3.2-24b` missed the planted sentence and faulted two sentences the source does
  support (the Unicode tables and the 0.22 behaviour; the WebAssembly bindings).
- `poolside-laguna-xs-2.1` answered "supported" in 15 tokens.
- `lfm3-1.7b` spent 8,000 tokens thinking and gave no verdict.
- The two that wrote nothing readable as checkers or missed the plant used no thinking at all
  (Mistral, Laguna) or never stopped (LFM).

## What this does and does not settle

- A gpt-oss-120b article can now be checked by three other roster models; before this, the only
  model that had ever checked one had left the gateway.
- Writers and checkers are different sets: Laguna wrote a passing article and failed the check;
  Gemma failed to write within the allowance and passed the check.
- Not measured: a sound article with no plant (false faults by the four good checkers), a
  natural error such as a swapped figure, a second sample, a larger token allowance, a full
  edition's calls in a row, and feeds.
