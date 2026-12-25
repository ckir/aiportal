# Plan F Panel Review — Round 2

- **Artifact:** `docs/superpowers/plans/2026-12-25-aiportal-f-front-desk.md` (working tree at `438a622` plus uncommitted edits)
- **Brief:** `.clavity/seams/f-plan-panel-r2.md`

## Seat-by-seat analysis

### Axiom Breaker
no new findings

*Not examined:* Live database contents, `src/aiportal/roster.py`, `src/aiportal/newsroom_config.py`, `tests/conftest.py`, `tests/test_db.py`, `tests/test_newsroom.py`.

### Cascade Analyst
no new findings

*Not examined:* SQLite locking behavior under concurrent `open_db` / `open_db_frontdesk` beyond `src/aiportal/db.py` source; Flask/Werkzeug/itsdangerous runtime internals (`HYPOTHESIS`).

### Resource Vampire
- **RV-1 (MATERIAL)** — Tasks 4 & 7:
  > "`list_matchups(db) -> list[MatchupView]` # published only, newest first, reaction None" (Task 4, line 368)
  > "**Home `/`:** ... ten most recently closed ... **Arena `/arena`:** every published matchup ... **Results passed to `standings`:** one `Result` per closed matchup ... **Feed `/feed.xml`:** ... For the 50 newest published matchups" (Task 7, lines 674–680)
  - **What breaks:** Every `GET` to `/`, `/arena`, `/models`, `/models/<editor_id>`, and `/feed.xml` loads all published matchups and all entries' full `text` into memory with no `LIMIT` and no column projection, even though Home displays 10 closed matchups, Arena renders no entry text, Models needs only `(matchup_id, editor_id, votes)`, and Feed uses only the 50 newest.
  - **Sequence:** As daily published matchups accumulate over months/years, every page load (including `/` and `/feed.xml`) linearly grows SQLite read I/O and Python memory.

*Not examined:* Actual database row sizes in `~/.local/share/aiportal/aiportal.db`.

### Mechanism Gamer
no new findings

*Not examined:* Runtime `itsdangerous` signature verification behavior (`HYPOTHESIS`); `tests/test_newsroom.py` and `tests/test_db.py` full contents.

### Blindspot Auditor
- **BA-1 (MATERIAL)** — Tasks 6 & 7:
  > "sets the `werkzeug` logger to `logging.ERROR`, because its request log prints each reader's address" (Task 7, line 684)
  > "A `DatabaseError` or `sqlite3.Error` while producing a `GET` page gives 503 ... A `DatabaseError` or `sqlite3.Error` raised anywhere in steps 3 to 6 ... 503, `Your vote could not be saved. Please try again later.`" (Task 6, lines 572, 588)
  - **What breaks:** Caught `DatabaseError` and `sqlite3.Error` exceptions are turned into 503 responses with no log entry specified, while `werkzeug` is silenced to `ERROR`. An operator running `aiportal frontdesk` has no stderr/log signal telling them whether 503s are caused by a missing file, schema mismatch, lock timeout, or disk/permission error.
  - **Sequence:** Database becomes unwritable or locked -> readers see 503 -> operator sees silent stdout/stderr.

*Not examined:* `src/aiportal/cli.py` full contents; frozen timer checkout runtime behavior.

### Dependency Cynic
no new findings

*Not examined:* `pyproject.toml`, `uv.lock`, and installed Flask/Werkzeug/Jinja2/itsdangerous versions (`HYPOTHESIS`).

End of seam f-plan-panel round 2.
PANEL VERDICT: FINDINGS-2
