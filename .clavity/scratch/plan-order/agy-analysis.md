# Plan-order consult: full analysis (agy)

Inputs I read in full: `.clavity/seams/plan-order-first.md` (56 lines) and
`docs/superpowers/specs/2026-12-22-aiportal-design.md` (549 lines). I measured nothing and called
no service. Any number below that I did not read in those files is a HYPOTHESIS.

Side note: the fork says "sections 6, 10 and 11 matter most", but the design has no section 11.
It most likely means 6.11, "Operating it". This does not change the analysis.

---

## Axiom Breaker

**AB-1. P cannot be measured without code from N or D, so it is not a separate piece.** Of the
seven items in design section 10, only three need nothing but a gateway client: gateway
behaviour, availability over a day, and the routed-via values. The other four depend on parts
that belong to later pieces:
- "That Caddy, as configured here, passes the reader's true address and discards a forged one"
  needs the front desk on "a local socket that only Caddy's account may open" (6.9) and a root
  Caddyfile change (6.11). Those are F and D.
- "How many items from the chosen feeds yield enough page text" depends on the feed list (still
  open, 9.2), the fetcher with its safety rules (6.4) and the extraction method and minimum length
  (left to the builder). Measure with a throwaway extractor and you have measured the wrong thing.
- "How often the second check catches a planted unsupported claim" depends on the checker prompt
  and the "fixed form that plain code reads" (6.6). Both belong to N. Change the prompt later and
  the measurement no longer applies.
- "Whether a roster model can write a complete news article from supplied material" needs
  supplied material, which means the news sources.

So O1's "P first, as its own plan" either builds pieces of N, F and D as throwaway code, or
finishes with items still unmeasured. Either way it fails "each plan produces ... a recorded
measurement on its own" for those items.

**AB-2. Most of P does not need to come first, given the criterion.** The criterion forbids a
rewrite caused by "a value it hard-coded". The design has already turned the numbers into
settings: edition size ("the numbers are settings, to be raised once real throughput is known"),
the 15-minute retry limit, the 3-hour deadline, the 24/48-bit range widths and the warning
threshold. The upstream ids are roster data ("Each roster entry lists the upstream model ids").
The day-long availability count therefore only feeds settings and cannot force a rewrite. Putting
it at the front of O1 spends a day of wall-clock time to protect nothing. Only measurements that
could change the shape of the code have to come first:
- whether a model can write an article within the free limits;
- whether a checker can return a fixed-form answer that can be parsed;
- possibly, how the installed gateway handles refused and streamed requests.

**AB-3. N and F meet at the database, and nobody owns it.** "They share one SQLite database file"
and "The database tables" are left to the builder. F reads N's published state, its attempt
records (reliability is "computed from the record of attempts") and its withdrawal state. F also
owns votes, digests and cookies. Split by piece, whichever plan comes first fixes the schema for
the other without having seen its needs. O2 is the worst case: F invents an attempts table before
N exists.

**AB-4. D runs through F, not after it.** The rule "Accept connections from Caddy alone", the
forged-header test and the IPv6 vote refusal (6.7) are F requirements that can only be checked
inside D. O3's first slice, "from timer to public page to vote", needs D on day one: the timer
must be registered, which needs root; the public page replaces CMS2; and a public vote is only
safe once the true-address test passes. So the "thin" slice is in fact thick.

**AB-5. Hand-made sample content conflicts with a stated goal.** O2 uses hand-made sample content,
but the goals say "Content is produced with no human writing" and the site "is public from the
first day", and feed identifiers are permanent. Fixtures written by hand must never reach the
production database or the feed. O2 creates that hazard and nothing in it guards against it.

## Resource Vampire

**RV-1. Probing for a day consumes the budget it is measuring.** A full edition is "about eleven
writing calls, seven checking calls and one orchestrator call", 19 in all, before retries,
standbys, anonymity re-requests and checker re-asks. HYPOTHESIS: in a bad hour that is about
twice as many. A naive day probe that pings 9 models every 15 minutes makes 864 calls a day
(HYPOTHESIS: arithmetic only, the free daily caps are unknown). That is roughly 45 editions' worth
of calls, and it may trip the very rate limits it is trying to measure. Suggestions:
- Poll `GET /v1/models` for `execution_status`; the on-duty rule is defined on that field.
  HYPOTHESIS: the list is served locally and costs no provider call.
- Add a sparse real ping, for example one per model per hour (216 calls).

**RV-2. A day of pings does not answer the budget question.** The real question is whether about
19 calls can be completed inside a 3-hour deadline, given correlated refusals: five models were
refused together, with pauses of about 10 minutes, all on shared OpenRouter free keys. A spread
of single pings over a quiet day does not test that. The real test is a real edition. Every
attempt is already recorded with "its outcome, status code, X-Routed-Via, fallback trail and
duration", so the newsroom's own attempt log is the best availability instrument. That favours
building N early and treating its runs as the measurement.

**RV-3. Experiments contaminate each other.** The day probe, the capability spikes and the
builder's own integration runs all draw on the same correlated free keys. Run at the same time,
they push down each other's success rates and corrupt the measurement. Suggestion: run the
capability spike before the day probe starts, or label every call with its purpose.

**RV-4. The builder's verification runs are an unbudgeted drain.** An agent with subagents that
tests against the real gateway would spend the owner's scarce calls. The design already requires
"Tests run against a stand-in gateway". Suggestion: allow real-gateway calls only through one
explicit command with a per-run cap, and make every plan's acceptance step name its call budget.

**RV-5. The orders differ in wall-clock time.**
- O1: at least 24 hours of probing before N starts. That window is also fragile, because the
  gateway "needs the owner's login session", so a reboot or logout restarts the day.
- O2: no calls until P, so the cheapest start, but the structural risk is found last.
- O3: about 5 calls per prompt slice (1 orchestrator plus up to 4 writers), and every day of
  operation adds real availability data. News, about 14 more calls, comes only when it widens.

## Literal Implementer

**LI-1. O1, plan P.** The builder would have to guess:
- the feed list (9.2 is open);
- the extraction method and minimum length, on which the yield figure depends;
- the checker prompt and fixed form, on which accuracy depends;
- the article length bounds;
- how to test Caddy with no front desk socket in existence.

It would either build stubs that later plans throw away, or leave items unmeasured.

**LI-2. O1, plan N.** It must guess the tables F needs: votes, digests, closing moment, withdrawn
state. Because N creates the database, it ends up deciding schema it does not use, without F's
requirements in front of it.

**LI-3. O2, plan F.** It must guess:
- the attempts table behind reliability;
- edition and entry states;
- what "withdrawn" looks like;
- above all, what real model output looks like.

The design says output is "never placed into a page as raw markup", but not whether Markdown
headings, lists and code fences are rendered or escaped. F built on hand-written samples settles
that blind, and real output will probably force a change.

**LI-4. O3, first slice.** It must guess or fake D: the timer registration, the public address and
the Caddy socket. It must also guess the vote-protection inputs (the true address) before the
address test exists. News columns, checker verdicts and fallback trails get added later as
migrations, which is fine. But the most expensive unknown, whether a model can write a sourced
article, stays unknown until the widening.

**LI-5. Every order.** Upstream ids for six models are roster data and need no code, so nothing
has to be guessed there.

---

## The four open questions

**1. Where the costliest wrong assumption sits.** Claude has picked the most likely wrong
assumption, not the costliest one. The budget will very likely fall short. But the cost of that is
settings plus an owner decision that is already queued (9.5: fewer pieces, a longer wait, a
different roster, or paid access). No code has to be rewritten.

The costliest is structural: that a free-tier roster model can turn the extracted page text into
a complete, sourced article, and that a second model can judge it claim by claim in a fixed form
that can be parsed, all within free context and output limits and the time limit. If that fails,
the news half has to be redesigned:
- 6.4: how material is supplied and how much of it;
- 6.6: the second check, which accounts for 7 of the 19 calls;
- the matchup-entry checks.

That is most of N. Only one-sentence answers have ever been requested ("Only one-sentence answers
have been requested so far"). Second in line, but cheap to check and to fix: the installed 0.16.64
gateway's handling of refused and streamed requests.

No named order exposes this risk early. O1 reaches it after a day's wait and a fair amount of
harness work. O2 reaches it last. O3 reaches it only when it widens to news. What exposes it
soonest is a half-day spike: 2 or 3 real AI news pages, each on-duty roster model writes an
article, and another model checks it, with one planted false claim. HYPOTHESIS: about 20-40 calls.
As a bonus, the owner gets real AI articles to read on day one.

**2. Orders not on the list.**
- **Build first, let running be the measurement** (nothing measured first). Build N against the
  stand-in gateway with every number as a setting, then run it privately. Its attempt log measures
  availability and routed-via values for free. Tradeoff: the structural risks surface only after N
  is built.
- **Public page soonest.** Put D-lite plus a read-only F online on a temporary subdomain, with no
  votes and no feed, showing a prompt matchup produced by a hand-run newsroom command. Tradeoff:
  it touches the owner's shared Caddy config early, and it must not use the permanent address,
  because feed ids are permanent and votes are unsafe until the address test passes. Replacing
  CMS2 before the site is ready makes things worse for the owner.
- **The dumbest order.** One big plan against the stand-in, then measure and adjust settings, then
  deploy. It meets the criterion only if nothing structural is wrong. Tradeoff: a huge review for
  the owner and the latest possible discovery.
- **Analogy: a building site.** Engineers test-bore the soil before pouring the foundation, but they
  do not wait a year for the groundwater record. They install the monitoring well and keep
  building. In this project the capability spike is the soil test and the day probe is the well.

**3. Is "split by piece" the right cut?** No. The pieces leak into one another (AB-1, AB-3, AB-4).
Cut by risk retired and by contract instead:
- the gateway client and core schema first, as the shared seam;
- then vertical slices, each of which builds only on code already merged.

That satisfies "no plan cites code that does not yet exist" more naturally than four horizontal
pieces do.

**4. What in P can run unattended, and what cannot.**
- **Can run unattended:**
  - The day availability poll, given the gateway open in the owner's session, the machine awake,
    the key available and a call cap.
  - Routed-via values for the six models, collected opportunistically from that poll.
  - Feed-extraction yield, which needs no model calls, once the owner has approved a feed list
    and the real fetcher exists.
- **Cannot run unattended:**
  - Article capability and checker quality: a person has to plant claims and judge the results.
  - The Caddy true-address test: it needs the owner to apply the root change, plus a client
    elsewhere on the internet.
  - Provoking substitution, timeouts and over-long requests: you cannot cause these on demand.
- **I cannot tell from the design:**
  - How to reach "every provider that can serve each of the nine". Requests are pinned per model,
    and the provider is chosen by the gateway, so you cannot ask for a particular one.
  - Whether free quotas reset daily, and therefore whether one 24-hour window is representative.

---

## Recommendation

Build in five plans, in this order:
1. **S0.** Build the gateway client and stand-in (kept as N's client), with a probe command that
   writes to the real attempts table. Run the article and checker feasibility spike first, then
   start the capped background poll. The builder proposes the feed list.
2. **N1.** The newsroom for prompt matchups: orchestrator, commissioning, retry and standby,
   authorship, completeness and anonymity checks, publishing. Run privately.
3. **F.** The front desk run locally against N1's real output: reveal rule, votes, ranking,
   profiles.
4. **N2.** The news path: fetcher, extraction yield, final checker prompt and quality measurement,
   single-author stories.
5. **D.** Accounts, install outside the home directory, timer, Caddy socket and address test, feed,
   backups, the switch from CMS2.

Main tradeoff: the public page comes last. In return, the owner reads real AI output from S0 and
uses a working local site after F, and the most expensive structural assumption is tested within
the first day.
