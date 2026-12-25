# Roster Extension Analysis (agy-first, round 1)

## Recommendation: Option B — Extend to a 6-family bench, keep `matchup_size = 3`

Keep `matchup_size = 3` (`config/newsroom.toml:8`) and `chiefs = ["gpt-oss-120b", "nemotron-3.5-super-vl"]` (`config/newsroom.toml:27`), while extending `config/roster.toml` from 3 to 6 families by adding the strongest new families that answered cleanly through OVH:

- Existing (non-OVH, stay as-is):
  1. `gpt-oss-120b` (family `GPT-OSS`, Groq) — `config/roster.toml:11-17`
  2. `nemotron-3.5-super-vl` (family `Nemotron`, Kilo/OpenRouter) — `config/roster.toml:19-25`
  3. `lfm3-1.7b` (family `LFM`, OpenRouter) — `config/roster.toml:27-35`
- Add (OVH):
  4. `mistral-small-3.2-24b` (family `Mistral`) — `roster-sweep-answers-20261225T013747Z.jsonl:1` (`ovh/Mistral-Small-3.2-24B-Instruct-2506`, 5.66s, 235 words, `check_codes: []`, clean Ramanujan essay, no reasoning overhead).
  5. `gemma-4-26b-a4b` (family `Gemma`) — `roster-sweep-answers-20261225T013747Z.jsonl:2` (`ovh/gemma-4-26b-a4b`, 18.87s, 293 words, `check_codes: []`, clean da Vinci essay; note `fallback_trail` shows OpenRouter keys 1–3 rate-limited before OVH answered).
  6. `qwen3.6-27b` (family `Qwen`) — `roster-sweep-answers-20261225T013747Z.jsonl:4` (`ovh/Qwen3.6-27B`, 15.53s, 338 words, `check_codes: []`, 1929 completion tokens, clean Carl Sagan essay; preferred over `qwen3.6-35b-a3b` which used 4474 tokens / 26.21s for Ada Lovelace, over `qwen2.5-vl-72b` which gave a generic Marie Curie essay, and over `qwen3.8-27b` whose attribution of "Simona Segre Reinach" to quantum science and philosophy I cannot verify).

Wait to add `laguna-xs-2.1` (optional 7th bench member later): it passed cleanly (`roster-sweep-answers-20261225T013747Z.jsonl:7`, 2.67s, 289 words, Marie Curie), and the brief notes `poolside-laguna-xs-2.1` is also listed on NVIDIA, so adding it only after checking whether it has a non-OVH route is better.

Do NOT add `olala-v1.0-mini-7a1b` or `nemotron3-nano-30b` (see Question 4).

## Answers to the 4 Open Questions

### 1. Which option, model ids, `matchup_size`, and `chiefs`? What would change my mind?
**Option B**: 6 families (`gpt-oss-120b`, `nemotron-3.5-super-vl`, `lfm3-1.7b`, `mistral-small-3.2-24b`, `gemma-4-26b-a4b`, `qwen3.6-27b`), `matchup_size = 3`, `chiefs = ["gpt-oss-120b", "nemotron-3.5-super-vl"]`.
- Why not Option A: leaving the roster at 3 guarantees we keep publishing the same three models whose edition 1 entries said much the same thing. Adding 3 distinct families gives the editor-in-chief a real choice while keeping the 3 non-OVH models on the roster so a single OVH key failure cannot drop us below `families >= 2` (`src/aiportal/newsroom.py:426`).
- Why not Option C (`matchup_size >= 4`): raising `matchup_size` to 4+ increases daily calls and OVH blast radius before OVH has proved multi-day stability after the key swap.
- Why not Option D (strict non-OVH requirement): none of the new Mistral/Gemma/Qwen answers in `roster-sweep-answers-20261225T013747Z.jsonl` came through a non-OVH route (except `qwen3.8-27b` on Groq, whose answer is flagged below), so Option D reduces to Option A today.
- Sub-questions:
  - **Qwen**: `qwen3.6-27b` (fastest reasoning Qwen, 15.53s / 1929 tokens, clean essay).
  - **Third chief**: No — keep the two non-OVH chiefs (`config/newsroom.toml:27`) until OVH proves multi-day reliability.
  - **`nemotron-3.5-super-vl`**: Do not swap for `nemotron3-nano-30b`; the nano answer named no person at all.
  - **Poll's frozen roster**: Leave the running frozen checkout alone until the next planned roster update; observe edition 1+ and sweep logs first.
- **Checkable success criterion**: Over **7 consecutive days**, (a) 7/7 editions publish with `families >= 2` (`src/aiportal/newsroom.py:426`), (b) at least 5/7 publish with 3 entries, (c) zero duplicate-text or unnamed-person outputs, and (d) OVH routes achieve >= 80% success when called without hitting the `max_calls_per_edition = 16` cap (`config/newsroom.toml:24`).
- **What would change my mind**: If OVH rate-limits or returns `forbidden` across 2+ consecutive days after the key swap, drop back to Option A (or require a non-OVH route). If `mistral-small-3.2-24b`, `gemma-4-26b-a4b`, and `qwen3.6-27b` hold >= 80% reliability for 7 days and produce more varied matchups, consider Option C (`matchup_size = 4`).

### 2. Is there a disposition this file does not name?
Yes: **add one family at a time (or stage into a shadow/bench pool)** rather than jumping from 3 to 6+ in one step, or **rotate one OVH slot alongside the 3 non-OVH slots** so at most 1 of the 3 daily slots depends on the single OVH key while we gather multi-day data.

### 3. Is "one answer on one prompt passed the checks" the right signal for adding an editor?
No. `check_codes: []` only catches length/format/stop failures; it passed `olala-v1.0-mini-7a1b` even though it duplicated its entire essay back-to-back, and it passed `nemotron3-nano-30b` even though it never named a person.
A better admission bar is: **2–3 diverse prompts across >= 2 separate days (or runs) plus a quick human read of the text** (and checking for duplicate paragraphs / prompt adherence). Its cost is ~2–3x more sweep calls and ~5 minutes of human review per candidate model — trivial compared to publishing bad prose under a byline.

### 4. Which of the nine answers would you refuse to publish under a byline, and why?
- **`olala-v1.0-mini-7a1b` (`roster-sweep-answers-20261225T013747Z.jsonl:8`)**: **Refuse.** It outputs the entire essay twice back-to-back with no space after the period (`...every interaction.If I were human...`), and it never names a real person (only generic "a historian", "a poet", "a scientist").
- **`nemotron3-nano-30b` (`roster-sweep-answers-20261225T013747Z.jsonl:9`)**: **Refuse.** It never names any person at all — only "a quiet visionary... a polymath who blended curiosity with compassion." Pure vague filler.
- **`qwen3.8-27b` (`roster-sweep-answers-20261225T013747Z.jsonl:6`)**: **Hold / refuse pending verification.** It names "Simona Segre Reinach, or perhaps someone who embodies the intersection of quantum science and philosophy." I cannot verify from these files whether Simona Segre Reinach is real or works on quantum science and philosophy, so I would not publish this claim without checking it first.
- The other six (`mistral-small-3.2-24b`, `gemma-4-26b-a4b`, `qwen3.6-35b-a3b`, `qwen3.6-27b`, `qwen2.5-vl-72b`, `laguna-xs-2.1`) all name well-known historical figures (Ramanujan, da Vinci, Ada Lovelace, Carl Sagan, Marie Curie) and are publishable; `qwen2.5-vl-72b` and `laguna-xs-2.1` both picked Marie Curie with somewhat generic framing, making them lower-priority for variety.
