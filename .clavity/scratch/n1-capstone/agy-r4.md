# N1 Capstone Review — Round 4 (`09cb5cc..12caafe`)

## Seats

### Name Hunter
No new findings. Walking every editor in `config/roster.toml` at `12caafe` through `Roster.names()` (`src/aiportal/roster.py:37-43`):
- `glm-5.3`: `GLM 5.3`, `GLM`, `Z.ai`, `Zhipu`, `ChatGLM` (all case-insensitive).
- `deepseek-v4.1-flash-1017`: `DeepSeek V4.1 Flash`, `DeepSeek` (all case-insensitive).
- `gpt-oss-120b`: `GPT-OSS 120B`, `GPT-OSS`, `OpenAI`, `ChatGPT`, `GPT` (all case-insensitive).
- `minimax-m3.1-flash`: `MiniMax M3.1 Flash`, `MiniMax` (all case-insensitive after `12caafe`).
- `nemotron-3-ultra-550b`: `Nemotron 3 Ultra 550B`, `Nemotron`, `NVIDIA` (all case-insensitive).
- `gemma-4-31b`: `Gemma 4 31B`, `Google`, `Gemini` (case-insensitive after `12caafe`); `Gemma` (ordinary, exact case).
- `qwen3.5-397b`: `Qwen3.5 397B`, `Qwen`, `Tongyi`, `Alibaba` (all case-insensitive).
- `llama-3.3-70b`: `Llama 3.3 70B` (case-insensitive); `Llama`, `Meta`, `LLaMA`, `LLAMA`, `META` (ordinary, exact case).
- `mistral-small-3.2-24b`: `Mistral Small 3.2 24B`, `Mistral AI` (case-insensitive); `Mistral` (ordinary, exact case).

Aside from `Google` and `MiniMax` (owner decision 2026-12-25, ledger #3), there are no common lower-case English words left unmarked as ordinary. `Gemini` is the only non-ordinary name that doubles as an English word/proper noun, and it is rare in lower case in ordinary prose.

### Revert Auditor
No new findings. Comparing `12caafe` against `af03238` and `b465465`:
- `minimax-m3.1-flash` in `config/roster.toml:30-36` no longer has `other_names` or `ordinary_words`; `MiniMax` matches in any capitalisation (covering `MiniMax`, `Minimax`, `MINIMAX`, `minimax`).
- `gemma-4-31b` in `config/roster.toml:46-54` is back to `other_names = ["Gemini"]` and `ordinary_words = ["Gemma"]`; `Google` matches in any capitalisation (covering `Google`, `GOOGLE`, `google`).
- `tests/test_checks.py:168-178` moved `"I would google it."` and `"a minimax strategy"` into the matching assertions with the owner decision comment, added `"I was trained by google."` and `"I run on minimax-m3.1-flash."`, and kept only `"a llama in a meta sense"` in the non-matching assertions.
- No leftover `Minimax`, `MINIMAX`, or `GOOGLE` entries remain in `config/roster.toml`.

### Gateway Reader
No new findings. Checking `src/aiportal/gateway.py` in full:
- `complete()` returns `outcome` in `{"answered", "refused", "timeout", "error", "unreachable"}` (`gateway.py:58, 259-278`).
  - `newsroom.py` handles `"answered"` in `commission` (`_take_answer`) and `start_edition` (`read_choice`); `"unreachable"` keeps the assignment `pending` (or writes `gateway_closed` and returns `None` in `start_edition:200-204`); `"refused"` waits if `retry_at` fits within `min(limit, deadline_at)` else fails (`_take_no_answer:355-358`); `"timeout"` and `"error"` fail the assignment (or fall back to `fallback_choice` in `start_edition:208`).
- `list_models()` raises `GatewayUnreachable` with `reason` in `{"timeout", "connect", "status", "malformed"}` (`gateway.py:80, 227-240`).
  - `cli.py:272-275` (`_newsroom_status`) catches `GatewayUnreachable` and shows the response string for `"status"`/`"malformed"` or `"did not answer"` otherwise.
- `httpx.ConnectTimeout` is still mapped to `"timeout"` rather than `"unreachable"`, which is already tracked in ledger #8.

### Test Skeptic
No new findings in `tests/test_checks.py` (1–178), `tests/test_roster.py` (1–182), or the read sections of `tests/test_cli.py` (1–116, 135–250, 251–352, 383–487). The 48-hour publication warning has 7 parametrized boundary cases in `test_newsroom_status_warns_when_nothing_was_published_for_48_hours`. `test_committed_roster_spellings` covers the `12caafe` revert. `tests/test_newsroom.py` was not read in full this round (disclosed below).

## Discarded below the floor
1. `gemma-4-31b` / `mistral-small-3.2-24b`: all-caps `GEMMA` and `MISTRAL` are not in `other_names`, unlike `LLAMA`/`META`.
2. `src/aiportal/cli.py:216`: `max(published_at) FROM matchup` omits `WHERE state = 'published'`, though only published rows receive `published_at`.

## Open questions
1. **Common English words not marked ordinary**: Your guess is mostly wrong outside the two already-decided words (`Google`, `MiniMax`, ledger #3). The remaining non-ordinary names are technical/brand tokens (`GLM`, `Z.ai`, `Zhipu`, `ChatGLM`, `DeepSeek`, `GPT-OSS`, `OpenAI`, `ChatGPT`, `GPT`, `Nemotron`, `NVIDIA`, `Qwen`, `Tongyi`, `Alibaba`, `Mistral AI`) plus `Gemini`, which is a proper noun/English word but rarely appears in lower case in ordinary prose.
2. **Gateway outcome/exception misclassification**: Other than `httpx.ConnectTimeout` (ledger #8), no new misclassification was found. `complete()` maps `httpx.ConnectError` to `"unreachable"`, `httpx.TimeoutException` to `"timeout"`, other `_TRANSPORT_ERRORS` to `"error"`, HTTP 429 to `"refused"`, and HTTP 200 with a valid choice to `"answered"`.
3. **Global Constraints test coverage**: Because `tests/test_newsroom.py` (1160 lines) was not read this round, I cannot certify every Global Constraint across the full suite. In the test files read (`test_checks.py`, `test_roster.py`, `test_cli.py`), the name-matching and `newsroom-status` rules are covered.
4. **Not examined this round**: `tests/test_newsroom.py` (1160 lines); minor truncated spans in `src/aiportal/cli.py` (110–127), `src/aiportal/newsroom.py` (104–178, 363–440), and `tests/test_cli.py` (117–134, 353–382).

## Findings JSON

```json
[]
```

[VERIFIED: .clavity/seams/n1-capstone-r4.md, config/roster.toml:1-82, src/aiportal/roster.py:1-119, src/aiportal/checks.py:1-106, src/aiportal/gateway.py:1-338, src/aiportal/cli.py:1-109,128-327, src/aiportal/newsroom.py:1-103,179-362,441-535, tests/test_checks.py:1-178, tests/test_roster.py:1-182, tests/test_cli.py:1-116,135-352,383-487]

End of the N1 capstone round four brief 5a0c77de.

[VERDICT: ALIGNED]
