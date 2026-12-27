**Option ranking:** C (or D with k=1, the same thing) meets the goal with the least code. A does not meet it as stated. Verdict: NEGOTIATE.

**Axiom Breaker**
- The goal is "not again while others waited longer". A only offers the longest-rested half (h = ceil(n/2)), so any of the h can be taken, and the one picked can have waited less than the others in the half. That is the weak point.
- Guaranteed minimum gap between two runs of one prompt (editions): the picked prompt goes to the back and moves up one place each edition, so gap = n-h+1, worst case a chief that always takes the last number. With h = ceil(n/2): n=1: 1; n=2: 2; n=3: 2 (3 if h = floor); n=6: 4; n=20: 11.
- Today's rule (newsroom.py:121-134, last-run excluded only) guarantees 2 for n>=2 and 1 for n=1. That is exactly the 25th and 27th (change-one-thing). C gives gap n (n=1: 1). D with fixed k gives n-k+1.
- A prompt that is always returned: if "ran" counts returned matchups it goes to the back like any other, so it costs one edition every gap days and cannot block the bank (the owner's 6.5 ruling). If it does not count, it stays "never run", A offers it first forever and A fails.
- A starves the front of the half. With the chief always taking the last number, after the 4 unrun prompts run, the offer is [misunderstood, change-one-thing, N4] -> always N4; order then cycles N4, N3, N2, N1 and `misunderstood` and `change-one-thing` are never offered-and-chosen again. A chief that always takes number 1 gives a clean round-robin of period 6.

**State Corruptor**
- Walk A from the state (runs: change-one-thing, misunderstood, change-one-thing). Editions 4-7: only the four never-run offered. Chief #1: N1,N2,N3,N4, then (all have run) misunderstood, change-one-thing, N1, N2, N3, N4 for editions 8-13. Chief last-number: N4,N3,N2,N1,N4,N3,N2,N1,N4,N3 for editions 4-13. A reader sees a 4-cycle and two prompts frozen out.
- Two prompts added after all ran: they are "never run", so A offers only them for the next two editions (a burst of two new prompts), then n=8, h=4. Removing one: last_run is keyed by prompt id, so a removed id is simply ignored; if it was the last-run one, the last-run exclusion falls on the second-last, which is harmless.
- "Ran" must keep meaning "a matchup in any state" (newsroom.py:124-125; the matchup row exists before any call). Count the returned ones: the other reading breaks the owner ruling. Cost: a prompt returned for a gateway fault, not its own, loses a turn. Acceptable.

**Literal Implementer**
- C is one line: in `start_edition` (newsroom.py:~195) use `unused_prompts(newsroom)[:1]`. `read_choice` and `chief_messages` accept a one-item list. `fallback_choice` already takes prompts[0]. The chief still picks the editors and suggests prompts.
- Words of section 6.5 that stop being true under C: "The orchestrator picks from the unused prompts, by number" and "every prompt is always in the running". Under A the same second sentence stops being true ("the most recently run one is left out" becomes "the most rested half"). I did not run tests; from reading: tests/test_newsroom.py:259-277 (`[p2,p5,p3,p1,p4]`, single-prompt case, empty bank), :286, :725 and :808 (`unused_prompts(newsroom) == list(prompts[1:])`) bind the current shape. `unused_prompts` itself can stay under C: only its use changes, so those tests keep passing and a new one for `[:1]` is needed. Under A they must be rewritten.
- `_CHIEF_PROMPT_LIMIT = 20` stops mattering under C.
- Cannot tell: whether the chief's prompt choice has value the owner wants kept. If so, D with k=2 or 3 is the compromise (gap n-k+1, still no starvation if k is small relative to n).
