# The voting cookie, consent to be counted, and the privacy page

Status: approved by the owner on 2026-12-29. Not legal advice; what no source settles is said below.

## Intent

The public site must meet Greek law 3471/2006, article 4(5), and the GDPR for what it keeps in a reader's browser and about voters, without a banner.
Today one cookie lives a year, serves both the vote and the counting of returning readers, and the reader's number and the scrambled network address are kept for ever.
No page says who runs the site or what it keeps.

## Approaches

1. An unticked box beside the vote for the counting, everything else without consent and short-lived. **Chosen by the owner.**
2. The question after the vote: a second form and page load for the same answer.
3. A banner: asks everybody, also those who never vote.
4. No counting of returning readers: nothing to ask. The owner wants the count.

## What is kept

| What | Whose | Purpose | Ends |
|---|---|---|---|
| Voting cookie: a random number for each duel still open | who votes or skips | one vote per duel; showing the names after it | when the last of those duels closes, at most a day |
| The vote or skip | the same | the result | stays, tied to nobody |
| Random number and scrambled network address beside it, and the duel's scrambling salt | the same | one vote per duel and per network | erased at the first firing after the duel closes |
| Counting cookie: another random number | who ticks the box | counting returning readers | 180 days after the tick; asked again after that |
| The days that number acted, and nothing about duel, choice or network | the same | the same | each day 180 days after it, or at once on "Stop counting me" |

- The two numbers are never stored together, and a voting number is different for each duel.
- Backups lose erased data within 14 days. The site writes no reader's address to its logs.
- After a duel closes the site no longer knows which answer a reader chose, and does not show it to them any more.

## What the reader sees

- Beside vote and skip, not ticked: "Remember this browser, so the site can count how many readers come back. You can vote without this."
  Voting works the same with and without it. Whoever has ticked it sees instead that they are counted, with a link to the privacy page.
  A form without the tick, from another tab, does not withdraw an earlier yes.
- "Privacy" at the foot of every page leads to `/privacy`: the operator's name and contact, the table above in plain words, the legal ground of each line, the rights of the reader
  and the Greek authority for complaints. In English and in Greek, both on that one page until the site has Greek pages.
- There, "Stop counting me" erases the days and the counting cookie at once. It works without scripts, only from the site's own page, and also for a reader without an IPv4 address, who cannot vote.

## What the owner sees

- `readers` calls the count "readers who agreed to be counted", and shows votes and skips per day beside it. It is a lower bound.
- `newsroom-status` warns of closed duels whose numbers are not yet erased. The erasing is the first thing of a firing, so that no fault of the gateway delays it; a command does it by hand.

## The change-over

- The year-old cookie is never taken as consent. It is removed at the reader's next request; a vote in a duel still open is carried over to the new voting cookie, so that nobody votes twice.
- The upgrade erases numbers, scrambled addresses and salts of all closed duels. Votes and results do not change. The count of returning readers starts from zero.
- Only `db-upgrade` changes the database, as always; on the public server the release runs it, after a backup. The backups from before the upgrade hold the old data until they leave the fourteen; copies kept by hand are listed for the owner to decide on.

## The operator's details

In a file on the server, outside the repository, which is public; an example file without real data is in it. The public site does not start without a complete file, and the release checks that before it stops anything.
In development a placeholder stands there. **Open:** the owner's spelling, postal address and e-mail address.

## Acceptance

| Line | Checked by |
|---|---|
| Reading any page sets no cookie; voting without the tick sets only the voting cookie, which ends with the duel | tests, and once live |
| One vote per duel and per network holds as before while the duel is open, also over the change-over | tests |
| After closing, no number, scrambled address or salt is left in the database; votes and results are the same | tests, and once live |
| No stored row ties a counting number to a duel, a choice or a time of day | tests |
| "Stop counting me" leaves no row and no counting cookie; the names of today's duel stay visible | tests, and Claude in Chrome |
| The repository holds no operator's details | a search before the push |
| The pages say what the site does | the owner reads them |

## What no source settles

- Whether a voting cookie of up to a day is exempt from consent: the EU opinion WP194 (3.1) speaks of the session or a few hours, but also (2.3) of what the reader may reasonably expect. It rests on that.
- Whether a private operator must give a postal address where an e-mail address is given.

## Left to the builder

Names, tables, the form of the cookies. The release is its own, after the portraits and before the portal; the portal's pages carry the box and the link over.
