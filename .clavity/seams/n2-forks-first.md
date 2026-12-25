# Plan N2 (the news path): design forks, for an independent read

REVIEW-ONLY. Do not edit, create, move, or delete any file. Do not run mutating commands. Respond
with analysis only. The one exception: write your complete analysis to
`.clavity/scratch/n2/agy-forks.md`. If you must run anything to measure, work in
`${TMPDIR:-/tmp}/agy-n2/` outside the repository. Make no network call and no call to the model
gateway. You may decline, or say you need more.

Repository: /home/user/Development/Python/aiportal, branch `n2-news-path`, HEAD 5288c31.

## Goal and success criterion

Goal: each daily edition gains news written by AI models from fetched source pages, shown beside
the existing prompt matchup, without the site publishing claims its sources do not support more
often than the owner accepts, and without the free model access running dry.

A good set of answers lets a line-level implementation plan be written with no open design
question, and names what must still be measured first.

## Read these (by path; do not rely on this summary)

- Design: `docs/superpowers/specs/2026-12-22-aiportal-design.md` sections 6.2, 6.3, 6.4, 6.6, 6.7,
  6.8, 6.10, 6.11, 9, 10.
- What S0 measured and what code exists: `.clavity/scratch/n2/s0-digest.md`.
- Today's measurement on the current roster: `docs/measurements/2026-12-25-n2-roster-trial.md`.
- Code: `src/aiportal/newsroom.py`, `chief.py`, `checker.py`, `checks.py`, `fetch.py`, `trial.py`,
  `db.py`, `frontdesk/app.py`, `frontdesk/store.py`; settings `config/newsroom.toml`,
  `config/roster.toml`; open items `TODO.md`.

## The forks. For each: options are listed evenly; pick one, or name another.

**F1. Withdrawal and the order of plans.** The design accepts that a source page can steer a
writer, and names withdrawal of a published piece as the remedy. No withdrawal exists in the code;
it is assigned to plan D (deployment). The front desk today listens on 127.0.0.1 only.
Options: (a) N2 as designed, withdrawal stays in plan D; (b) a minimal withdrawal (an operator
command that hides a piece) is built inside N2; (c) plan D comes before N2; (d) N2 builds news but
news stays unpublished or local-only until plan D.

**F2. One plan or two.** Options: (a) one plan: newsroom news path and the front desk's article
pages and "appreciate" reaction together; (b) two plans: newsroom first (articles stored,
nothing shown), front desk second; (c) another split.

**F3. Who may write and who may check.** Today's trial: 4 of 7 editors wrote a passing article, 4
of 7 named a planted sentence, and they are different sets (see the measurement). Options: (a)
every editor may be asked for either, failures are simply dropped; (b) the roster records per
editor whether it writes news and whether it checks, set by hand from measurements; (c) roles are
earned and lost automatically from recorded results; (d) another rule. Also: the token and time
allowance per call (one setting for all, per purpose, or per editor).

**F4. The checker's answer and what a verdict does.** Existing form:
`{"verdict": "supported"|"unsupported", "unsupported_claims": [...]}` (`src/aiportal/checker.py`).
The design says "claim by claim". Options for the form: (a) keep it; (b) require a quoted span of
the article per claim, which plain code can verify is in the article; (c) another form. Options
for the effect: (a) one checker, a fault drops the piece; (b) a fault is confirmed by a second
checker before the piece is dropped; (c) two checkers must both pass a piece. Note the cost in
calls of each.

**F5. Calls per edition.** `max_calls_per_edition = 16` today for one prompt matchup of three. The
design's full edition (one news matchup of three, four single stories, each checked) is about 19
calls plus the prompt matchup. Free tiers; three editors share one OVH key. Options: (a) raise
the cap and build the full edition; (b) keep roughly today's cap and shrink news to fit (say how);
(c) start with single stories only, or the news matchup only; (d) another shape.

**F6. One event from two feeds.** No code or measurement exists. Options: (a) no merging in N2:
each item is its own candidate, the chief is told not to pick two about one event; (b) plain-code
merging (normalised link, then title word overlap); (c) the chief model groups them; (d) another.

**F7. Feeds and hosts.** No feed fetcher or parser exists; `fetch_page` refuses non-HTML. The
feed list is the owner's to approve. What should the first list look like (how many, what kind of
source: makers' own blogs, research, trade press), and what would you measure about a candidate
feed before proposing it? Should the feed parser be the standard library's XML parser, hardened,
or something else?

**F8. Extraction.** `extract_text` keeps paragraph text only and drops headings and lists
(`src/aiportal/fetch.py`). Options: (a) keep as is; (b) add list items and headings as plain
lines; (c) another.

## Open questions (answer in your own words)

1. My guess is that the weakest point of the whole news path is the checker: one sample per
   model, plants easier than real errors, and S0 recorded real errors that passed. Where do YOU
   think the weakest point is? Say plainly if my guess is wrong.
2. Is there a disposition for F1 or F5 that neither this brief nor the design names?
3. Is "a second model checks the article against the source" the right mechanism at all for the
   goal above, given the measurements? If not, what would you build instead with free models and
   plain code?
4. If you cannot tell from the files whether something works (for example whether the free tiers
   can carry the calls), say so plainly rather than constructing a story.

## Reply format

Seat these lenses, each under its own heading in the analysis file: Axiom Breaker, Cascade
Analyst, Literal Implementer, Mechanism Gamer, Blindspot Auditor. A seat with nothing new writes
"no new findings". Dropped on purpose: Protocol Pedant and State Corruptor (no code to review yet).

Keep your chat reply to at most 6000 characters. Write the complete analysis to
`.clavity/scratch/n2/agy-forks.md` and let the chat reply carry only: one line per fork with your
pick and its main reason and a `path:line` where a fact supports it; your answers to the four
open questions in two lines each; then a `[VERIFIED: <files you actually read>]` block.
Immediately before your terminal verdict, quote verbatim the last line of this file that carries
at least 8 letters or digits. Quote it exactly.
Put nothing after the terminal token. It must be the LAST thing in your reply. End with exactly
one of `[VERDICT: ALIGNED]` or `[VERDICT: NEGOTIATE - <one-line reason>]`.

End of the N2 forks brief, written 2026-12-25 for HEAD 5288c31.
