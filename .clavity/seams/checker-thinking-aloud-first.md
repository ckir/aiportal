# Fork: what to do about a checker model that thinks aloud (agy-first)

## Settled, not open
The owner ruled on 2026-12-23 that design section 6.6's rule stands: every news piece is checked
by a second roster model before it can be published; a checker answer plain code cannot read is
no verdict, another checker is asked, and a piece is never published unchecked.

## Measured (docs/measurements/2026-12-23-s0-trial.md; code in src/aiportal/trial.py, checker.py, gateway.py)
- Two models were usable. Each checked the other's three articles: original, obvious plant, subtle plant.
- gpt-oss-120b as checker: 9 of 9 answers readable (the JSON object alone), 1 to 3 s each.
- nemotron-3-ultra-550b as checker: 1 of 9 readable. In 8, `finish_reason=length` at max_tokens=2500;
  the `content` field held 10,000 to 13,000 characters of working ("The user wants me to fact-check...")
  and no final JSON. In the 1 that finished, content was the JSON object alone. 11 to 36 s each.
- The same model as WRITER finished all 3 articles normally (max_tokens=4000), and its 512-token
  probe answered "ready".
- The client reads `message.content` only (src/aiportal/gateway.py:99). The gateway also returns a
  separate `message.reasoning` field for some models.
- Checker prompt: system instruction + user message holding material (up to 12,000 chars), article,
  then the answer form (src/aiportal/checker.py CHECKER_FORM). No response_format is sent.
- Real calls are scarce (free tiers; the trial budget was 40 and 33 are spent). Only 2 of 9 roster
  models were usable on the day.

## The fork: what the next plan (N1/N2 newsroom) should do about such a checker
A. Raise the checker's allowance (for example 8000 tokens) and keep the strict "one JSON object" reader.
B. Change the instruction (verdict first, or "answer with the JSON only, no working") and keep 2500.
C. Read leniently: take the last well-formed verdict object found in a long answer, and/or accept a
   cut-off answer's partial reasoning as nothing.
D. Record per model whether it can serve as checker (measured), and never assign checking to one that cannot.
E. Ask the gateway for structured output (`response_format`) where the upstream supports it.
F. Something not listed.

## What an answer must settle
Which of these (or which combination) goes into the next plan, what must be measured first and at
what cost in real calls, and what each does to the rule that an unreadable answer is no verdict.
