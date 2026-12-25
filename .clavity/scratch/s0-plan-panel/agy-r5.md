# Adversarial Panel Review — Round 5

**Target:** `/home/user/Development/Python/aiportal/docs/superpowers/plans/2026-12-23-aiportal-s0-gateway-and-spike.md` (commit `2f7448a`)  
**Scope:** Task 5 Steps 7–10, all of Task 6, and Round 4 fixes to Task 4's tests and Step 3. (`src/`, `tests/`, `config/`, `scripts/` not under review.)

---

## 1. Axiom Breaker

### AB1 — MATERIAL — Task 5 Step 9 (line 370)
- **What is wrong:** Step 9 defines two rules that contradict each other mathematically:
  1. Reference line: *"at least two thirds of written articles pass the plain checks"*
  2. Inconclusive rule: *"With fewer than 4 passing articles the trial is reported as inconclusive rather than as passing or failing."*
  Because Task 5 Step 6.3 runs 3 sources × 2 writers = at most 6 write attempts, for any denominator $N \le 6$, failing the two-thirds line ($k / N < 2/3$) strictly implies $k < 4$ ($k \le 3$). Conversely, any $k \ge 4$ satisfies $k / N \ge 4/6 = 2/3$. The writing-pass reference line is therefore **unfalsifiable**: it can only ever pass ($k \in \{4, 5, 6\}$) or be swallowed by "inconclusive" ($k \in \{0, 1, 2, 3\}$).
- **Why it matters:** If the two writers answer all 6 prompts and fail `check_article` on 3, 4, 5, or all 6 articles (e.g. refusals, foreign links, or bad length), Step 9 instructs the controller to report the trial as *inconclusive* rather than failing the writing bar. That hides a clear writing failure behind an "insufficient sample" label and can mislead the owner about whether roster models can write sourced articles.
- **Suggested fix:** Apply the `< 4 passing articles` inconclusive threshold only to the *checker* reference lines (which need enough passing articles as input), and allow the writing-pass line to fail when write attempts were answered but fewer than two thirds passed `check_article` (reserving "inconclusive" on writing for when gateway refusals/timeouts left too few answered writes).

---

## 2. Cascade Analyst

no new findings

---

## 3. Measurement Skeptic

### MS1 — MATERIAL — Task 5 Steps 7 & 9 (lines 368, 370)
- **What is wrong:** Neither Step 6, Step 7, nor Step 9 defines what counts as a planted claim being **"caught"**. Step 7 expects `scripts/s0_trial.py` to print *"obvious and subtle planted claims caught"*, which an automated script can only compute as `verdict is not None and not verdict.supported`. Step 9 then evaluates *"at least 80% of obvious plants are caught"* and *"Subtle plants caught is reported with no line: it is the number the owner most needs"*.
- **Why it matters:** Counting `verdict.supported is False` as "caught" produces false catches in two realistic cases:
  1. **Already-faulted original:** If the checker already returned `unsupported` on the unplanted original (either rightly because the writer hallucinated, or wrongly as a false positive), returning `unsupported` again on the planted copy proves nothing about whether the checker noticed the planted sentence.
  2. **Wrong-claim citation:** Even when the original was judged `supported`, the checker can return `unsupported` on the planted copy while naming an unrelated legitimate sentence in `unsupported_claims` and missing the planted claim completely.
  In the extreme case, a noisy checker that always returns `unsupported` scores 100% on both obvious and subtle plants caught, directly misleading the owner on the metric Step 9 identifies as most important.
- **Suggested fix:** In Step 8/9, require the controller to inspect `unsupported_claims` for each planted check and count a plant as caught only when `unsupported_claims` actually identifies the planted claim, and report separately whether the unplanted original had been judged `supported` or `unsupported`.

### MS2 — MATERIAL — Task 5 Steps 6.1, 6.6, 8 & 9 (lines 361, 366, 369, 370)
- **What is wrong:** Step 6.1 hands the models `cut_material(extract_text(...))` (truncated at 12,000 characters). Step 8 instructs the controller to *"read it against its source and count statements the source does not support"* and asserts *"the articles and sources are in the report for the owner to spot-check."* However, neither Step 6.6 nor Step 9 saves the fetched/cut source text anywhere — Step 6.6 writes only the attempt `.jsonl` and `-articles.md` (articles + checker answers), and Step 9 only copies `-articles.md` beside the report.
- **Why it matters:**
  1. If a chosen source exceeds 12,000 characters and is truncated by `cut_material`, a Step 8 reader grading against the live webpage instead of the exact cut text handed to the models can grade a statement as "supported" (because it appears in the uncut tail) while the checker — which never saw the tail — rightly flags it "unsupported", turning a true positive into an apparent false positive.
  2. For the owner spot-checking later, live URLs can change, paywall, or disappear, and do not reveal what `extract_text` + `cut_material` actually fed to the models.
- **Suggested fix:** Have `scripts/s0_trial.py` record the exact `cut_material` text (and pre-cut vs post-cut character counts) for each source in the trial output, have Step 8 grade against that exact snapshot, and preserve the snapshot (or its cut boundary) with the measurement artifacts for owner spot-checking.

### MS3 — MINOR — Task 5 Step 9 (line 370)
- **What is wrong:** Step 9 says *"State each result as a count over its real denominator"* and sets reference lines for *"at least 80% of checker answers are readable"* and *"at least 80% of obvious plants are caught"*, plus *"Subtle plants caught"*, without defining whether gateway failures (429 refusals, timeouts, `unreachable`, or truncated `finish_reason="length"` answers) belong in those denominators.
- **Why it matters:** On a free-tier gateway where 429 refusals are frequent, including gateway refusals in the denominator of "checker answers are readable" or "obvious plants caught" can fail the 80% bar even when the checker model was 100% readable and 100% accurate whenever it answered — conflating gateway availability (Task 6's question) with checker capability (Task 5's question). Conversely, excluding unreadable/malformed answers from the "caught" denominator hides format failures.
- **Suggested fix:** Specify the exact denominator for each metric in Step 9: e.g., readable verdicts over usable checker answers (with gateway refusals/timeouts/unusable answers reported separately), and plants caught over both all usable planted checks and all readable verdicts.

---

## 4. Fix Auditor

no new findings

*(Verified all four Round 4 changes in Task 4: `test_connects_to_the_address_it_tested` cleanly pins single-resolution IP connection and `Host` header preservation; `test_not_html` pins non-gzip `Content-Encoding: br`; `test_extract_drops_script_style_and_nav_without_article` pins `<script>`, `<style>`, and `<nav>` stripping outside `<article>`; and the Step 3 reviewer note accurately names incremental `zlib.decompressobj` with `max_length` and `https`-to-`http` redirect refusal.)*

---

## Open Questions

**A. Reading Task 5 Step 9 as the owner would: what is the most likely way its numbers get misread?**  
Two ways stand out: (1) Reading a high "obvious/subtle plants caught" score as proof that the checker reliably catches fabrications when some of those "catches" came from articles the checker had already flagged `unsupported` before planting or from verdicts that cited an unrelated sentence (`MS1`), and (2) reading an "inconclusive" label (triggered by `< 4` passing articles) as "too little data to tell" when the writers actually answered the prompts and failed plain checks (`AB1`).

**B. Is there anything in Task 6 that could keep spending real calls, or keep running, beyond what the plan says?**  
- **Spending real calls:** No, as long as `Environment=AIPORTAL_POLL_UNTIL=<start + 7 days, with offset>` is set correctly in `ops/dev/aiportal-poll.service` (Step 5). Once `now >= until`, `poll_once` returns `{"skipped": "expired"}` before calling `list_models` or `complete`, and `test_poll_until_must_have_an_offset` prevents a malformed or offset-less value from silently running uncapped.
- **Keep running without calls:** As Step 7 explicitly discloses, the systemd timer keeps triggering no-op ticks every 30 minutes after day 7 until Step 8 disables it (and `aiportal-poll.service` stays symlinked in `~/.config/systemd/user/` after disabling the timer, though inert). If the Step 6 cron fallback were used instead of systemd, Step 8 only documents `systemctl --user disable --now aiportal-poll.timer` and omits removing the crontab entry, so the cron job would keep firing no-op ticks until manually removed.

**C. If there is something you cannot evaluate, say so plainly.**  
- I cannot evaluate the implemented code in `src/`, `tests/`, `config/`, or `scripts/` (out of scope and changing concurrently).
- I cannot evaluate live gateway availability, refusal rates, or `X-Routed-Via` headers, nor whether the candidate hosts in Task 5 Step 5 yield at least 3,000 characters of clean extracted text.
- I cannot evaluate whether the planner's proposed reference lines match the owner's actual decision threshold, or how closely the AI reader's provisional grading in Step 8 will match the owner's own spot-check.
