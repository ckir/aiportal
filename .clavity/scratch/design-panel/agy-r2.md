# Panel review, round 2 (panel-r2), agy

Artifact: `docs/superpowers/specs/2026-12-22-aiportal-design.md`, 499 lines, read in full as it is now.
This was review only. No file was changed except this one and the driver's reply file.

---

## Fold Auditor

I looked only at edits (a) to (k), and at how they sit against the text around them.

### FA-1 (c, with step 6). MATERIAL. A gateway outage longer than the deadline loses the whole day, which is the opposite of what the edit promises.

Quotes:
- 6.2: "An edition interrupted by a crash, or begun while the gateway was closed, is therefore picked up within minutes of the gateway returning rather than a day later."
- 6.3 step 6: "past the edition's deadline (default: three hours after the edition started)"
- 6.2: "starts today's if it is due and not yet started"

Why it fails: The wording "begun while the gateway was closed" means an edition can start while the gateway is down. Plain code then makes the choices ("If the orchestrator is unavailable ... plain code takes over"). Section 3 says the gateway stays down after a reboot "until the owner logs in and opens it". So if the edition is due at, say, 06:00 and the owner logs in at 10:00, the 09:00 deadline has already passed. A heartbeat run closes that edition with every assignment recorded as missed. Today's edition then counts as started, so "not yet started" is false, and nothing more appears until tomorrow. Section 3 makes the overnight reboot the expected case, and in that case the edit's promise does not hold. The builder has two literal readings that conflict, and the owner gets empty days.

Suggestion: start the deadline clock only once the gateway has answered, or do not count an edition that closed with nothing published as today's edition.

### FA-2 (a against b). MATERIAL. The "your vote is not counted" notice leaks exactly what hiding the shares is meant to protect.

Quotes:
- (a): "is told plainly that a vote from their network was already recorded, so theirs is not counted"
- (b): "Showing them earlier would tell a manipulator whether their votes were being counted"

Why it fails: The stated reason for hiding shares is to keep a manipulator from learning whether a vote was counted. The notice from (a) tells every voter exactly that, on every vote. Someone rotating through networks gets a free signal for which networks are spent. A builder who implements both lines ships a rationale the product itself contradicts, and the owner thinks they bought a protection they did not get.

Suggestion: either accept the leak and change the stated reason in (b), or word the notice so it does not depend on whether the vote counted.

### FA-3 (k). MATERIAL. "Who or what the author is" refuses the most common opening of an AI answer.

Quote (6.6): "In a prompt matchup the text must not name any roster model, family or maker ... nor state who or what the author is."

Why it fails: Every author is an AI model, so a statement of what the author is ("As an AI, I don't have a body, but ...") identifies nobody. Read literally, though, it states what the author is. The sample prompt on the matchup page, "Which person would you like to meet if you were human?", practically invites that sentence. Such pieces are "requested once more and then dropped", the matchup falls below "at least two valid entries", and the headline feature fails on the design's own example prompt. There is also a second, smaller source of false hits: maker and family names that are ordinary words ("Llama", "Mistral", "Meta"), and the doc does not say whether the match is on whole words.

Suggestion: refuse only statements that point to a particular model, family or maker. "An AI" should pass.

### FA-4 (f against 6.7). MINOR. "Ends that matchup" has no mechanism in the clock-based reveal rule.

Quotes:
- (f): "Withdrawing any entry from an open matchup ends that matchup without a result: voting stops"
- 6.7: "Each matchup stores the moment its voting closes ... Nothing is scheduled to 'perform' the reveal"

Why it fails: Reveal, profile visibility and the results feed item all key off the stored closing moment. If withdrawal moves that moment to now, every remaining byline is revealed at once and the results item goes out at once. If it does not, the matchup sits for up to 24 hours with no vote possible and its authors still hidden. Neither reading says whether the withdrawn entry's author is ever named. The builder has to pick one, and the owner may be surprised either way.

### FA-5 (g against f, and h). MINOR. "Computed from what is currently published" contradicts reliability counted per attempt.

Quotes:
- (f): "The ranking and all profile figures are always computed from what is currently published"
- (g): "It is counted per model per attempt"

Why it fails: Reliability is an attempt statistic, and attempts are not published content. A withdrawn piece was an accepted attempt. Count it, and the withdrawal leaves a trace, against (f). Drop it, and the model is charged with a miss, against (g). There is a related case. A piece that passed its own checks but is "recorded as missed" because "no checker is available" counts against the author for the checker pool's absence. That is a cost the "not charged for time it never had" clause clearly means to avoid.

### FA-6 (j). MINOR. One account gives the internet-facing front desk the gateway key.

Quotes (6.11):
- "with its own account, database and secrets"
- "readable only by the account that runs aiportal"

Why it fails: The doc names one account for the running copy. The front desk "never talks to the gateway", yet under one account it can read the gateway key. The gateway listens on 127.0.0.1 and any local process can reach it. A compromise of the public piece therefore yields gateway access, which undercuts the least-privilege purpose of (j). If the builder splits the programs into two accounts instead, both need write access to one WAL database (the file, its -wal and -shm files, and the directory), and the doc does not say so.

### FA-7 (a). MINOR. Dual-stack readers hold two ranges.

Quotes:
- 6.7: "the first 24 bits of an IPv4 address and the first 48 bits of an IPv6 address"
- 6.9: "so that one person rotating addresses within their own range gains nothing"

Why it fails: Most mobile and many home connections are dual-stack. Voting once over IPv4 and once over IPv6 (two browsers, or forcing one protocol) gives one person two counted votes, the second cast with the authors known. That is the very harm (a) exists to prevent, and it needs no "many networks". This is casual stuffing, which 6.9 claims to stop. (Network fact; mechanism stated from general IP behaviour, not measured here.)

---

## Protocol Pedant

### PP-1. MINOR. An orchestrator answer can be on the lists and still be invalid.

Quote (6.3 step 4): "Plain code validates the answer against the lists it supplied. Anything not on a list is ignored."

Why it fails: Checking each item against a list does not catch an answer whose items are all valid but whose combination is not. Examples: the same editor given two slots in one matchup; a "head-to-head" story that is not among the stories chosen for coverage; more stories than the edition allows; an editor of the same family as another entry. Only the "nothing usable" case has a fallback. A partly usable answer passes, its calls are spent, and the result fails "at least two valid entries from different model families" at publication.

### PP-2. MINOR. A checker answer that cannot be read has no defined meaning.

Quote (6.6): "it answers in a fixed form that plain code reads. A piece the checker faults is dropped and the assignment goes to a standby."

Why it fails: Free models often break fixed forms. If an unreadable answer counts as a fault, the author is charged and a standby is spent on a sound piece. If it counts as "no checker available", the piece waits. The choice changes reliability figures and call spend, so it is not merely mechanism.

### PP-3. MINOR. A story from two feeds has two links, but the checks assume one.

Quotes:
- 6.4: "The same event reported by two feeds is one candidate story"
- 6.4: "A story is offered to the orchestrator only if its link is on an allowed host"

Why it fails: The editor gets "the item's title, summary, link". A merged story has two items, two links and two pages. The doc does not say whether the editor gets both, which link must pass the host and length tests, or which links count as "the links it was given" in the sources check.

---

## Resource Vampire

### RV-1. MINOR. A literal reading fetches every feed every 15 minutes.

Quotes:
- 6.2: "each firing is cheap"
- 6.3 step 2: "Gather material. Plain code fetches the configured news feeds"

Why it fails: Step 2 comes before any check on whether an edition is due. A builder who follows 6.3 in order fetches every feed, and extracts every linked page needed for the length test, 96 times a day for an edition made once a day. Source hosts may throttle or ban the address, and the 6.2 claim of cheapness is false.

### RV-2. MINOR. Uncovered items pile up with no limit.

Quotes:
- 6.3 step 2: "keeps the items not yet covered"
- step 4: "a numbered list of candidate stories"

Why it fails: Nothing ages items out. With about four stories covered a day out of many fetched, the candidate list grows every day. It eventually exceeds an orchestrator's context window, which leads to failed calls or a silent fall-back to plain code. Before that, the orchestrator may pick weeks-old items as "Developments in AI".

---

## Blindspot Auditor

### BA-1. MINOR. A withdrawal cannot be undone, and it ends a matchup for good.

Quotes:
- 6.11: "An operator command unpublishes an article or matchup entry"
- 6.7: "it never counts toward the ranking"

Why it fails: There is no republish command. Withdrawing the wrong entry (a typo in an id) permanently ends an open matchup, takes a closed one out of the ranking, and strips the other entrants' results. The single operator has no undo, and the page says "withdrawn" either way.

### BA-2. MINOR. Cookies and address digests carry legal duties the doc never mentions. HYPOTHESIS: the owner is in the EU (inferred from the +02:00 timezone).

Quote (6.11): "daily visitors and returning visitors, by the same signed cookie used for voting"

Why it fails: Counting returns means setting a cookie on every visitor, not just on voters. Under the ePrivacy Directive 2002/58/EC, Art. 5(3), a cookie that is not strictly necessary needs consent. A salted digest of an IP range may also count as personal data (CJEU C-582/14, Breyer, on dynamic IP addresses). Section 9 item 7 raises a licence question, but nothing raises this one. The owner would publish without knowing about the duty.

---

## Dependency Cynic

### DC-1. MINOR. A gateway change after launch would go unnoticed.

Quotes:
- 3: "`freellmapi-desktop` 0.16.64 ... anything taken from source must be re-checked against the running gateway"
- 6.11: the status command reports "whether the gateway answers"

Why it fails: Section 10 checks the version once, before launch. Several things depend on the installed version: the authorship check (`X-Routed-Via`), the on-duty rule (`execution_status`), the way fake entries are spotted (a missing field), and pinning. An update would change them silently. Pieces would be discarded as unattributed, or (worse) attributed wrongly, and status would still show "gateway answers". HYPOTHESIS: the desktop app updates itself; not verified. Suggestion: have status report the gateway version and the header it last saw.

---

## Answers

1. **Edit most likely to have opened a hole:** (c). The 15-minute heartbeat is sold as recovering "within minutes of the gateway returning". Combined with the untouched 3-hour deadline and "begun while the gateway was closed", the expected overnight reboot instead closes the day's edition empty and marks it started, so nothing is published until the next day.
2. **Taken for granted and never stated:** that each reader has exactly one network range. Dual-stack IPv4 and IPv6 gives most mobile readers two, which doubles the strict rule's allowance with no effort.
3. **First thing that would not work if followed literally:** the first prompt matchup. Answers to the sample prompt open with "As an AI ...", which the anonymity check refuses as stating "what the author is". The retry says the same, and the matchup is never published.
4. **What I examined least:** sections 4 and 7 and the page list in 6.10, which I skimmed. I also did not check Caddy's actual handling of forwarded headers over a unix socket. I treated it as out of seat, and section 10 already lists it.

Totals: 3 MATERIAL (FA-1, FA-2, FA-3) and 11 MINOR.
