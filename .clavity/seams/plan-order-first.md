# Fork: how to split and order the building of aiportal's first version

## Context

The approved design is `docs/superpowers/specs/2026-12-22-aiportal-design.md` (read it in full;
sections 6, 10 and 11 matter most here). The repository contains no code. Implementation plans
must be written only against code that exists, so a plan for a later piece cannot be written
at line level until the earlier piece is merged.

The design contains four separable pieces:

- P. Measurements the design says must precede reliance on it (section 10): gateway behaviour
  on the installed version, how many roster models answer over a day, the routed-via value for
  each roster model, whether a roster model can write a full article and act as checker, how
  many feed items yield enough page text, and that the web server passes the true reader
  address.
- N. The newsroom: database, gateway client, roster and settings, sources, orchestrator,
  commissioning with standby and retry, checks including the second-model check, publishing,
  the operator commands, the timer.
- F. The front desk: pages, the reveal rule, votes with the one-per-network rule, ranking,
  profiles, the feed.
- D. Deployment on the owner's machine: install outside the home directory, two accounts,
  services, the web server change that replaces the site now at the public address, backups.

One builder (an AI agent with subagents) and one owner who reviews. Free-tier model calls are
scarce; a full-day availability measurement takes a day of wall-clock time.

## Goal

Choose the split into plans and their order so that wrong assumptions are found at the lowest
cost and the owner sees something real as early as possible.

## Checkable criterion

Each plan produces working, tested software or a recorded measurement on its own; no plan
cites code that does not yet exist; no plan must be rewritten because a later measurement
contradicts a value it hard-coded.

## Orders named so far

- O1. P, then N, then F, then D. Each as its own plan, written when the previous is merged.
- O2. F first, fed by hand-made sample content, then P, N, D.
- O3. A thin end-to-end slice first (one prompt matchup from timer to public page to vote),
  then widen: news, second check, ranking, feed, operations.

## Open questions for the reviewer

1. Claude thinks the costliest wrong assumption is the model-call budget (whether a daily
   edition can be filled at all from free tiers). Where do YOU think the costliest wrong
   assumption sits, and which order exposes it soonest? Say plainly if Claude is wrong.
2. Is there a split or order that is not on this list?
3. Is "split by piece" the right way to cut this at all?
4. What in P can run unattended in the background while other work proceeds, and what cannot?
   If you cannot tell from the design, say so plainly.

End of the aiportal plan order fork file.
