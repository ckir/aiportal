# Roster re-pick: counter-turn on matchup size (agy-first, negotiation round)

REVIEW-ONLY. Do not edit, create, move, or delete any file other than the one reply file named
below. Do not run mutating commands. Contact no gateway or network service. You may decline or
say you need more. Read code at commit 28f8cf7.

The owner read your recommendation (roster gpt-oss-120b, nemotron-3.5-super-vl, lfm3-1.7b;
matchup_size 2; a weekly sweep) and asked the two of us for one common recommendation. The roster
and the weekly sweep are not in question. One point is open: with a roster of three families,
`matchup_size` 2 or 3. This turn asks what you measure in the code; it states no conclusion of mine.

## Places to read

1. src/aiportal/newsroom.py, `settle`: the condition under which a matchup is published, and what
   happens before and at the deadline when some slots delivered and others failed.
2. src/aiportal/newsroom.py, `appoint_standby` and `eligible_editors`: when a standby is asked,
   who can be one, and what it costs in calls and in time (config/newsroom.toml:
   `retry_limit_minutes`, `deadline_minutes`, `max_calls_per_edition`).
3. src/aiportal/chief.py, `fallback_choice` and `read_choice`, with `eligible_editors`' ranking:
   with three roster families and `matchup_size = 2`, which two are asked on day 1, day 2, day 3?
4. docs/superpowers/specs/2026-12-22-aiportal-design.md section 6.5 (read it in full this time;
   your last reply said you read only its headings): what the reader is shown and votes on.

## Questions (your own words)

1. Trace both sizes through the code for three kinds of day: all three providers answer; one
   provider refuses all day; one provider answers only after its retry time. For each of the six
   cases: how many entries are published, from which families, how many gateway calls, and at
   what time relative to the edition's start?
2. What does a reader get under each size that they do not get under the other? Cite the design.
3. Is there a state of this three-family roster in which one size publishes and the other does not?
4. What is your call now, and what would change it? List what you withdraw from your first
   answer, or say "none".

## Reply contract

Keep your chat reply to at most 6000 characters; full reasoning to
`.clavity/scratch/roster-repick/agy-r2.md` (the only file you may write). End with a
`[VERIFIED: ...]` block naming the files and line ranges you read, then quote verbatim the last
line of this file that carries at least 8 letters or digits, then exactly one of
`[VERDICT: ALIGNED]`, `[VERDICT: NEGOTIATE - <reason>]`, `[VERDICT: REJECTED - <reason>]` as the very
last thing, with nothing after it.

End of the roster re-pick counter-turn brief a17d5f08.
