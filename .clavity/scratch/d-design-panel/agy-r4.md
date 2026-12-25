# Panel Round 4: Plan D Design (`docs/superpowers/specs/2026-12-25-aiportal-serving-design.md`)

Commit: `bbab9db` (branch `main`, clean working tree). Review-only.
Applied the round-4 severity floor: (a) internal contradiction; (b) section-2 goal unreachable/unprovable; (c) missing D1 code-contract decision that would make D1 wrong; (d) false factual claim.

## Axiom Breaker

no new findings

## Cascade Analyst

no new findings

## Dependency Cynic

no new findings

(Checked cited Caddy v2.11.9 claims: `modules/caddyhttp/reverseproxy/reverseproxy.go:1008-1025` confirms `X-Forwarded-For` handling; `modules/caddyhttp/app.go:409-410,934` confirms `defaultReadHeaderTimeout = caddy.Duration(time.Minute)`; `modules/caddyhttp/server.go:645-665,738-795` was verified READ in round 2. All remaining gunicorn, Caddy `header_up`, Caddy error-route, and interpreter/group behaviors are appropriately marked `[to measure]` or `[measured]`.)

## Blindspot Auditor

no new findings

(Traced the full request path browser → Caddy → Unix socket → gunicorn → Flask app → `page-totals.json` / `aiportal.db`: access logs disabled on both `:443` and `:80` blocks for both aiportal names, Caddy 5xx error logging explicitly `[to measure, D2]` and covered by G3 D2, gunicorn error paths explicitly `[to measure, D1]` and covered by 5.3's marker test, Flask `Exception on <path>` and request-data logging banned by 5.3, `page-totals.json` holds days/kinds/counts only, and `aiportal.db` stores only the salted `/24` digest.)

## Set aside below the round-4 floor
1. **Unstated `page-totals.json` exact JSON shape, thread count, and timeouts:** explicitly deferred to section 9 ("What is left to the builder").
2. **Exact systemd unit directives (`DirectoryMode`, `Persistent=true` on the backup timer) and live D2 mechanics (how D2 forces a live `500`):** line-level Plan D2 concerns, to be written against merged D1.

## Open Questions

1. **Is this design ready to hand to the owner for approval?** **Yes.** No internal contradictions, unprovable goals, or missing D1 code-contract decisions remain above the floor; open items are cleanly marked `[to measure]` or placed in section 10 for the owner.
2. **Which `[to measure]` item is most likely to force a design change?** **Section 6.4's Caddy error-route confinement** (lines 421–426): whether an error route can silence 5xx address logging for `kirgoussios.com` alone in a shared `:443` server block without altering `aishelter`. If not, the design falls back to changing Caddy's global log format, which affects the owner's other sites and requires an owner decision.
3. **What did you not read or could not determine?** `src/aiportal/frontdesk/{config,store,server,interview_store,feed,rating}.py`, `config/frontdesk.toml`, `TODO.md`, `docs/superpowers/specs/2026-12-22-aiportal-design.md`, `tests/`, `pyproject.toml`, `gunicorn` source, Caddy `modules/caddyhttp/reverseproxy/caddyfile.go`, host `journald.conf`, and live systemd units.

[VERIFIED: docs/superpowers/specs/2026-12-25-aiportal-serving-design.md (1-514), .clavity/seams/d-design-panel-r4.md (1-130), caddy-src@v2.11.9:modules/caddyhttp/reverseproxy/reverseproxy.go (1008-1025), caddy-src@v2.11.9:modules/caddyhttp/app.go (409-410,488-489,929-934)]

- The page-totals file growing without bound: about ten kinds a day, well under 100 KB a year.
PANEL VERDICT: CLEAN
