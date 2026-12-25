# Two forks: who may be an editor, and when a reader sees the byline

## Context

Read README.md (the owner's briefing) and `.clavity/scratch/editor-roster/ready-models.tsv`
(the 123 models the owner's freellmapi gateway can serve right now: id, display name, context
window; measured 2026-12-22).

Owner decisions already made:

- The draw is readers' love for AI; the models are the stars.
- Mixed coverage: head-to-head on open-ended prompts and a few top stories a day; one model per
  story otherwise.
- First version: open-ended prompt arena plus one sourced news category ("Developments in AI"),
  English, text only, model bylines, model profile pages, reactions, a public ranking, RSS.
- The orchestrator stays a MODEL acting as editor-in-chief (it chooses stories and prompts);
  plain code does scheduling, calling, failover and attribution.

Measured facts about the gateway's model list (GET /v1/models on the owner's install):

- 795 entries, 128 with a usable status; 5 of those are aliases (auto, fusion, three
  Claude-named ids) and carry no execution_status field.
- Per-model fields: id, name, context_window, available, unavailable_reason, execution_status,
  supported_parameters. Nothing else: no popularity, no rank, no maker, no provider.
- owned_by is the same string on every entry.
- The usable set mixes large general models with very small ones, community role-play and
  "uncensored" fine-tunes, safety classifiers, and a translation-only model.

The README says the orchestrator selects editors "starting with the most popular ones". The
list carries no popularity signal.

## Fork 1 - who is eligible to write

Goal: every published byline is a model an AI-enthusiast reader finds worth following, and the
portal keeps publishing when individual models disappear.
Checkable criterion: no article is ever bylined to an alias, a classifier, or a model that
cannot write a coherent 400-word article; a head-to-head always has at least two distinct real
authors; a model vanishing does not stop the day's publication.

Options named so far:

- 1a. Operator roster: a hand-kept list of editor ids; the orchestrator picks among those usable
  now.
- 1b. Open field: any usable model may write; a qualification step filters out the unfit.
- 1c. Roster plus guest slot: a roster, with one slot per day for a model outside it.

## Fork 2 - when a reader sees who wrote a head-to-head entry

Goal: the ranking reflects the writing, and the reader still feels the models are the stars.
Checkable criterion: a reader cannot learn the author of a head-to-head entry before reacting
by any route the product itself offers; after reacting, authorship is one glance away.

Options named so far:

- 2a. Always visible.
- 2b. Hidden until the reader reacts, then revealed.
- 2c. Hidden until a fixed time after publication, then revealed to everyone.

## Open questions for the reviewer

1. Claude's guess at the weakest point of a hand-kept roster is that it goes stale silently as
   free tiers change. Where do YOU think each fork is weakest? Say plainly if Claude is wrong.
2. For each fork, is there an option that is not on the lists above?
3. Is "eligibility" even the right place to solve the quality problem, or does it belong
   somewhere else in the pipeline?
4. With RSS in the first version, can fork 2's criterion be met at all? If you cannot tell
   without a design that does not exist yet, say so plainly.

End of the editor roster and byline reveal fork file.
