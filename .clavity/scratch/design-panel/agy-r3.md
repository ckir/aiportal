# Panel review, round 3 (panel-r3), agy

Artifact: `docs/superpowers/specs/2026-12-22-aiportal-design.md`, 541 lines. I read lines 150-541 in full as they stand now, which covers every round-2 fold and the new "Stand-downs" section. I relied on the round-2 reading for lines 1-149, which this round's folds do not touch.
This was review only. Nothing was changed except this file and the driver's reply file.

---

## Fold Auditor

### FA-1 (edit 6). MINOR. The IPv6 rule guards a DNS record, but the threat is a connection.

Quotes (6.7):
- "The public address has no IPv6 record today **[measured]**, and it must stay that way while this rule is relied on."
- "The strict rule assumes a reader arrives from one network range."

Why it fails: Leaving out the AAAA record only stops browsers that look the name up. If the machine has a global IPv6 address and Caddy accepts the site on it, a voter can reach the same site over IPv6 by pinning the name to that address, for example `curl --resolve kirgoussios.com:443:[<v6>]`. That gives a second range, which is exactly the dual-stack gap the edit set out to close. A second route comes from section 9, which leaves `www.kirgoussios.com` and the machine's hostname to the builder. "A redirect to the main address is the obvious choice", but nothing stops the builder from serving the site on an alias that does have an AAAA record. The owner would believe the rule is protected when it is not.

HYPOTHESIS: Caddy listens on every interface unless told otherwise (its `bind` directive is how you narrow it: caddyserver.com/docs/caddyfile/directives/bind). Not checked here.

Measurement to settle it (read-only): `ip -6 addr show scope global; ss -ltnH 'sport = :443'`

Suggestion: state the property itself (the front desk is reachable only over IPv4, under every name that serves it) rather than the absence of a DNS record.

---

## Activation Auditor

### AA-1 (edit 1 against step 6 and step 7). MINOR. While the gateway is closed, the deadline cannot fire, so finished matchups wait.

Quotes:
- 6.2: "a firing that finds the gateway closed does nothing except note it"
- step 7: "A matchup becomes visible only when every one of its slots is settled ... or the deadline has passed"
- step 6: "A run that finds an edition past its deadline closes that edition first"

Why it fails: Edit 1 holds back the start of an edition until the gateway answers, but its wording applies to every firing. If the gateway closes mid-edition (the owner logs out, or the machine restarts), the 3-hour deadline passes, yet no firing closes the edition or publishes the matchups. Those steps need only the database, not the gateway. Delivered matchup entries stay hidden until the owner reopens the gateway, perhaps a day later. Their 24-hour voting window starts late, and the "no edition published for longer than a set time" warning fires even though the content is ready. A builder who follows the sentence literally builds exactly this.

Suggestion: let the closed-gateway rule block only the starting of an edition and new model calls. Closing an edition and publishing need no gateway.

I checked the other triggers and found nothing new:
- The 15-minute firing is guarded by the lock.
- "Due and not yet started" now waits for the gateway. A late start (say 23:50) lets the next day's edition start right after the first closes, which is consistent with "one a day".
- The 24-hour closing moment is computed on demand, and on withdrawal it is set to now.
- The version-change warning and the usable-count warning repeat on every firing, which is acceptable for a log line.

---

## Answers

1. **Edit I'm least sure of:** edit 10, the two accounts. I found nothing that crosses my severity floor. Still, the untouched Secrets bullet says secrets are "readable only by the account that runs aiportal", in the singular, while two accounts now exist and each needs a different secret. SQLite also gives file-level write access only, so the internet-facing account can still rewrite published bylines. That is not new, but edit 10 may suggest it is protected.
2. **What I examined least:** edits 8 and 9, restoring an article and the cookie being set only on action. I read them once and checked them only against the 6.9 token rule and the reveal check. I also did not re-read lines 1-149.

Totals: 2 MINOR, 0 MATERIAL.
