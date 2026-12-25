# Panel Round 3: Plan D Design (`docs/superpowers/specs/2026-12-25-aiportal-serving-design.md`)

Commit: `09a5194` (branch `main`, clean working tree). Review-only.
Applied the round-3 severity floor: (a) internal contradiction; (b) section-2 goal unreachable/unprovable; (c) missing D1 code-contract decision that would make D1 wrong; (d) false factual claim.

## Axiom Breaker

### A1. Contradiction: `aiportal-frontdesk.service` "starts at boot" vs "starts on the first connection" (6.2) — floor (a)
- **What is wrong:** Section 6.2 line 345 states `aiportal-frontdesk.service` "starts at boot." Lines 350–351 state: "At boot the socket unit creates the socket and its folder under `/run` before anything can connect; the service starts on the first connection."
- **Consequence:** Pure socket activation defers startup errors (e.g., broken `settings.toml`, missing DB, empty/unwritable state folder) until the first reader hits the site, triggering a 502 and Caddy's error-log path. Starting at boot avoids that surprise but differs from on-demand socket activation.
- **What settles it:** Pick one wording in 6.2 (either socket-activated on first connection, or `WantedBy=multi-user.target` started eagerly at boot). (READ: spec lines 345, 350–351.)

## Cascade Analyst

### CA1. `page-totals.json` contract omits runtime flush-failure behavior and JSON shape validation (5.5) — floor (c)
- **What is wrong:** Section 5.5 (lines 233–241) covers startup read/parse/open/move failures for `page-totals.json`, but says nothing about a write failure during the once-a-minute/shutdown flush (e.g., disk full or temporarily unwritable folder), nor about valid JSON with the wrong shape/types (e.g., `[]`, or a string where an int count is expected).
- **Consequence:** A builder could let a flush `OSError` propagate into a 500 on a reader's `GET`, leave a stray temp file in `/var/lib/aiportal`, or crash on startup/flush after loading valid-JSON-wrong-shape data.
- **What settles it:** State in 5.5 that (1) a runtime flush failure is logged, removes any temp file, keeps serving pages (never 500), and retries on the next interval; (2) wrong shape/types on load are treated identically to an unparseable file (moved aside with a timestamped name). (READ: spec lines 233–241.)

## Protocol Pedant

### PP1. `settings.toml` contract omits rejecting self-referential `AIPORTAL_SETTINGS_FILE` and non-string/empty values (5.7) — floor (c)
- **What is wrong:** Section 5.7 (lines 286–290) says "Its keys are the environment variables' own names (`AIPORTAL_DB_FILE = "..."`), and any setting the environment can give may be given there." It does not exclude `AIPORTAL_SETTINGS_FILE` itself or require values to be non-empty strings.
- **Consequence:** TOML allows integers, booleans, lists, and tables; and `src/aiportal/settings.py:31` (READ) silently treats empty strings as unset. A bad `settings.toml` could either pass `AIPORTAL_SETTINGS_FILE` inside itself, crash with `TypeError`, or silently ignore an empty path setting instead of stopping with a message.
- **What settles it:** State in 5.7 that `AIPORTAL_SETTINGS_FILE` is rejected if present inside a settings file, and that every value must be a non-empty string. (READ: spec lines 286–290, `src/aiportal/settings.py:29-34`.)

## Activation Auditor

### AA1. Gunicorn must fail closed if neither a systemd socket nor a socket path is supplied (5.1) — floor (b)/(c)
- **What is wrong:** Section 5.1 (lines 143–144) says gunicorn listens on a systemd-passed socket or an operator-named path and "never listens on a network port." It does not mention that gunicorn's own default bind address is `127.0.0.1:8000` (GUESS: standard gunicorn behavior; D1 must verify at the locked version).
- **Consequence:** If a configuration or invocation omits both `LISTEN_FDS` and the socket path, gunicorn could silently bind a TCP port instead of failing to start, violating G4.
- **What settles it:** Require D1's gunicorn config/entrypoint to refuse to start when neither a systemd socket nor an explicit Unix socket path is given (matching G4 D1's test). (READ: spec lines 143–144, 466; GUESS: gunicorn default bind.)

## Boundary Smuggler

no new findings

## Set aside below the round-3 floor
1. **Backup timer `Persistent=true` / user-unit enablement (5.6):** D2 unit-template detail, not a flaw in D1's code contract.
2. **How D2 forces a live `500` for G3 (8) and `/run` subdirectory `DirectoryMode` (6.2):** D2 line-level plan concerns to be resolved once D1 is merged.

## Open Questions

1. **Minimal cut for plan D1, and anything missing from those sections:** Hand the D1 planner sections **2** (goals), **3** (what exists), **5.1–5.8**, **7** (constraints), **8** (D1 column), and **9** (builder choices), plus the path/account/header constants in **6.1** and **6.4** that 5.8's templates reference. Missing from those sections: **CA1** (runtime flush failures must not 500 + JSON shape check) and **PP1** (reject `AIPORTAL_SETTINGS_FILE` and non-string/empty values in `settings.toml`).
2. **Worst thing a wrong or hostile settings file could make the program do:** For `aiportal-web`, point `AIPORTAL_DB_FILE` at another writable SQLite file or refuse to start; it cannot escalate OS privileges or read `gateway.key` (home hidden, key unreadable, `aiportal-web` never calls `read_gateway_key()`). For the owner's CLI, a hostile `~/.config/aiportal/settings.toml` could redirect `AIPORTAL_GATEWAY_URL` to exfiltrate the gateway key on `models`/`probe`/`newsroom-run` — though writing `~/.config/aiportal/settings.toml` already implies owning that account.
3. **Sentence too detailed for a design that could mislead the D2 planner:** Section 6.2, lines 351–353: `"Caddy needs no ordering against it: a request arriving before the socket exists is answered 502, which is the case section 6.4's error handling covers."` It reads like a settled decision while 6.4 still marks the error route `[to measure, D2]` and 6.2 line 345 simultaneously says the service starts at boot.
4. **What you did not read or could not determine:** `src/aiportal/frontdesk/{config,store,server,interview_store,feed,rating}.py`, `config/frontdesk.toml`, `TODO.md`, `docs/superpowers/specs/2026-12-22-aiportal-design.md`, `tests/`, `pyproject.toml`, `gunicorn` source (including its default bind address), Caddy `reverseproxy.go`/`app.go`, host `journald.conf`, and live systemd units.

[VERIFIED: docs/superpowers/specs/2026-12-25-aiportal-serving-design.md (1-503), .clavity/seams/d-design-panel-r3.md (1-127), src/aiportal/settings.py (1-71), src/aiportal/frontdesk/app.py (1-438)]

- The page-totals file growing without bound: about ten kinds a day, well under 100 KB a year.
PANEL VERDICT: FINDINGS-4
