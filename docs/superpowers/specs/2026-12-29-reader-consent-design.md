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
| Counting cookie: another random number | who ticks the box | counting returning readers | 180 days after the tick, which the signed cookie itself states and the server checks; later visits do not lengthen it; asked again after that |
| The days that number acted, and nothing about duel, choice or network | the same | the same | all of them 180 days after the tick, or at once on "Stop counting me" |

- The two numbers are never stored together, and a voting number is different for each duel.
- The site keeps its fourteen latest daily backups, so erased data is normally gone from them after 14 days; the privacy page says it in these words. The site writes no reader's address to its logs.
- With the counting number its end is stored, so that the server can erase its days without the cookie.
- Both cookies are signed, each with a salt of its own, `HttpOnly`, `SameSite=Lax` as today (a link from another site must still show a voter the names), and on the public site `Secure`.
- From the moment a duel closes the site does not show a reader any more which answer they chose, also before the next firing has erased the number.

## What the reader sees

- Beside vote and skip, not ticked: "Remember this browser, so the site can count how many readers come back. You can vote without this."
  Below it a link to the privacy page, "What is kept, and for how long" (the footer's link on every page reads "Privacy").
  Voting works the same with and without it. Whoever has ticked it sees instead that they are counted, with a link to the privacy page.
  A form without the tick, from another tab, does not withdraw an earlier yes; a second tick keeps the first number and its 180 days.
  A tick counts whenever the site accepts the form, also when the vote itself was given before or does not count because of the network; not when the form is refused or the duel has closed. Days are UTC days, as in the rest of the site.
- "Privacy" at the foot of every page leads to `/privacy`: the operator's name and contact, the table above in plain words, the legal ground of each line, the rights of the reader
  and the Greek authority for complaints. In English and in Greek, both on that one page until the site has Greek pages.
- There, "Stop counting me" erases the days and the counting cookie at once. It works without scripts and also for a reader without an IPv4 address, who cannot vote.
  Only the site's own page can send it: the form carries a signed value tied to the counting cookie, not to a network address, and a request that names another origin is refused. It has the same limit on requests as a vote.

## What the owner sees

- `readers` calls the count "readers who agreed to be counted", and shows votes and skips per day beside it. It is a lower bound.
- `newsroom-status` warns of closed duels whose numbers are not yet erased and of counting numbers past their end. Erasing both is the first thing of a firing, before the prompts, the gateway's key
  and the gateway are looked at, so that no fault of theirs delays it; a command does it by hand.

## The change-over

- The year-old cookie is never taken as consent. It is removed at the reader's next page or vote (not at pictures or the feed); a vote in a duel still open is carried over to the new voting cookie, so that nobody votes twice.
  For every vote the number is taken from the new voting cookie if it has one for that duel, else from the old cookie, else from the form; so also a page opened before the release cannot vote again.
- The upgrade erases numbers, scrambled addresses and salts of all closed duels. Votes and results do not change. The count of returning readers starts from zero.
- Only `db-upgrade` changes the database, as always; on the public server the release runs it, after a backup. The backups from before the upgrade hold the old data until they leave the fourteen; copies kept by hand are listed for the owner to decide on.

## The operator's details

In a file on the server, outside the repository, which is public; an example file without real data is in it. The public site does not start without a complete file and refuses the placeholder that stands there in development.
The owner installs the file before the release, at a fixed place beside the front desk's settings. No settings file gets a new line: the former program refuses lines it does not know,
and could then not be started again. The release checks, before it stops anything, that it is complete and that the front desk's account can read it. **Open:** the owner's spelling, postal address and e-mail address.

## Also in this release: the publication dates

The pages show the day of publication in UTC. Duel 1 came out on 25 December 2026 at 01:12 in Athens and is dated 24 December. Every page shows the day in the site's own time zone, the one the newsroom works by. What is stored does not change, and the feed, whose times state their zone, stays as it is. The owner approved this on 2026-12-30.

## Acceptance

| Line | Checked by |
|---|---|
| Reading any page sets no cookie, except the one-time change of an old voting cookie into a new one; voting without the tick sets only the voting cookie, which ends with the duel | tests, and once live |
| One vote per duel and per network holds as before while the duel is open, also over the change-over with a page opened before it | tests |
| A request to stop counting is refused with a foreign origin, and also without the signed value or with a false one; a reader with only IPv6 can stop it | tests |
| With the operator's file in place the former program still starts | a test with the former commit, before the release |
| 180 days after the tick the cookie counts nothing and all its days are erased, also one of the day before, and also when the gateway is down | tests |
| After closing, no number, scrambled address or salt is left in the database; votes and results are the same | tests, and once live |
| No stored row ties a counting number to a duel, a choice or a time of day | tests |
| "Stop counting me" leaves no row and no counting cookie; the names of today's duel stay visible | tests, and Claude in Chrome |
| A duel and an interview published at 23:12 UTC on the 24th are dated the 25th on every page that dates them | tests, and duel 1 once live |
| The repository holds no operator's details | a search before the push |
| The pages say what the site does | the owner reads them |

## What no source settles

- Whether a voting cookie of up to a day is exempt from consent: the EU opinion WP194 (3.1) speaks of the session or a few hours, but also (2.3) of what the reader may reasonably expect. It rests on that.
- Whether a private operator must give a postal address where an e-mail address is given.

## Left to the builder

Names, tables, the form of the cookies. The release is its own, after the portraits and before the portal; the portal's pages carry the box and the link over.

## Stand-downs

Panel round 1 (agy, 2026-12-29, 9 findings): all folded. On backups the wording was changed, not the rule: pruning by age could leave no backup at all after a longer stop.
Panel round 2 (5 findings): all folded.
