# Plan I2 (interviews shown on the site): forks before the plan is written

REVIEW-ONLY. Do not edit, create, move, or delete any file, with one exception: your analysis file
`.clavity/scratch/i2-forks/agy-analysis.md`. Do not run mutating commands. Do not call the gateway
(127.0.0.1:31415) or any network address. Do not read or touch `~/.local/share/aiportal` or
`~/.config/aiportal`. You may decline, or say you need more.

Repository: `/home/user/Development/Python/aiportal`, branch `i2-interview-pages` at `4bf7abe`.

## Goal and success criterion

Goal: a reader of the local front desk can read published weekly interviews, set two models side
by side on one question, and find interviews from the home page, a model's profile and the feed.
The owner can take one down and it is gone from every page at the next request.

Success: the approved design's sections 6.5 and 6.6 hold
(`docs/superpowers/specs/2026-12-25-aiportal-interviews-design.md` lines 192-237), with no schema
change (the database is at version 3, `src/aiportal/db.py` lines 128-168), and nothing a later
plan (D: the site goes public behind Caddy under a real address) has to break.

## What to read

- The design, lines 192-237 (6.5, 6.6) and 239-261 (6.7).
- `src/aiportal/frontdesk/app.py`, `store.py`, `feed.py`, `templates/*.html`, `static/site.css`.
- `src/aiportal/db.py` lines 128-168 (what is stored for an interview).
- `config/interview.toml` lines 1-30 (group ids, titles, Greek titles in capitals).
- `tests/test_frontdesk_pages.py` (what the existing feed and page tests pin).
- `TODO.md` lines 94-135 (front desk items left open).

## The forks

State each option's real cost. None of the options below is marked as preferred.

### Fork 1: the Greek group title

Stored per interview as `group_title_el`, in capitals without accents, as the owner's file has it
(for example ΓΙΑ ΤΗΝ ΥΠΑΡΞΗ ΤΟΥ). The design's 6.6 names "the group's title" and shows Greek only
beneath each question.

- 1a. Show the Greek title as stored, beside or beneath the English one.
- 1b. Do not show the Greek group title at all; only the questions carry Greek.
- 1c. Show it lower-cased by code (`str.lower()` or `str.capitalize()`), without the accents
  that lower-case Greek needs.
- 1d. Ask the owner for a mixed-case Greek title per group in the settings file (touches the
  newsroom's loader and stored rows; rows already stored keep capitals).

### Fork 2: permanent addresses

Feed item identifiers contain the address and are permanent once a feed reader has fetched them.

- 2a. `/interviews/<interview id>` and `/questions/<question id>` (for example `/questions/q01`).
- 2b. Addresses with words: `/interviews/<editor id>/<group id>` (there is at most one published
  interview per editor and group: index `interview_published_once`), questions as in 2a.
- 2c. `/interviews/<week>` (the week is unique per interview, for example `2027-01-03`).
- Whatever is chosen: what a failed interview followed by a second, published one for the same
  editor and group does to the address, and what a withdrawn one answers.

### Fork 3: the feed item's title and identifier

The design fixes the title as `Interview: <model> on <group title>`. The shipped English titles
begin with "On" ("On its existence"), so that reads "on On its existence".

- 3a. Keep the design's wording as written.
- 3b. `Interview with <model>: <group title>`.
- 3c. `Interview: <model>, <group title>` or another wording you prefer.
- And the item's identifier: `<link>#interview`, the bare link, or something that does not hold
  the site's address.

### Fork 4: the order of feed items

Today `feed.build` writes, for each of the newest 50 matchups, an "open" item and (after closing)
a "results" item, matchup by matchup. The design says the feed holds the newest 20 interviews
"beside its matchup items, all ordered by date".

- 4a. Sort every item by its date, newest first (this reorders the existing matchup items).
- 4b. Leave matchup items as they are and put the interview items before or after them.
- 4c. Interleave interviews by date among the matchups, each matchup's two items kept together.

## Questions (answer each in your own words)

1. My guess is that the weakest point of plan I2 is not any of these four forks but the profile
   page of a model that has left the roster (`app.py` `profile`, the 404 rule and
   `feed.display_name` both ignore interviews). Where do you think the weakest point is? Say
   plainly if my guess is wrong.
2. Is there an option for any fork that neither this file nor the design names?
3. Is "one page per question id" even the right unit for comparison, given that a question's
   wording may be edited while its id stays (design 6.1, lines 92-94), or would a reader be better
   served another way?
4. What in these pages would plan D (public address, Caddy in front, a production server) have to
   undo or change? If you cannot tell from the code, say so plainly rather than constructing a
   story.

## Reply contract

Seats: Axiom Breaker, Literal Implementer, Blindspot Auditor, State Corruptor. (Dropped: Mechanism
Gamer and Cascade Analyst - no gate and no call path is being designed here; Boundary Smuggler -
keep any untrusted-input point for the plan's panel unless it changes a fork.) Each seat writes
under its own heading; a seat with nothing new writes "no new findings".

Every factual claim about the code carries `path:line`.

Keep your chat reply to at most 6000 characters. Write the complete analysis (every seat's prose, every
finding in full) to `.clavity/scratch/i2-forks/agy-analysis.md` - writing that one file is the only exception to
"do not create any file" - and let the chat reply carry only a one-line summary per seat, then your
call per fork (one option each, with its cost) and your answers to the four questions in brief, then the echo,
then the terminal token. If the driver also asks you to copy your reply verbatim into its own reply file, that file holds
this compact chat reply; the analysis file is a separate one.

Immediately before your terminal verdict, quote verbatim the last line of this file that carries
at least 8 letters or digits. Quote it exactly.

Put nothing after the terminal token. It must be the LAST thing in your reply - no summary, no
"standing by for your feedback", no offer of next steps. The token is one of
`[VERDICT: ALIGNED]`, `[VERDICT: NEGOTIATE - <reason>]`, `[VERDICT: REJECTED - <reason>]`.

End of the brief for plan I2 forks, seam i2-forks-first.
