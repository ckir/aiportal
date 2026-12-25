# Untriaged anomalies (local, never committed)

- [defect] the `frontdesk` command prints `http://::1:<port>` without brackets when `host` is `::1` * src/aiportal/cli.py:248 * reviewing D1 Task 2 (2026-12-25)
- [defect] a comment in test data names a plan's task ("filled by Task 6"), against the repository's comment rule * tests/data/roster.toml:35 * reviewing D1 Task 3 (2026-12-25)
- [tool] the rtk command hook breaks `B=<file>; grep -n "a\|b" $B` in one command: "[rtk: No such file or directory (os error 2)]" (exit 127 with `&&`) instead of matches; give the path literally * n/a * reproduced by the controller, D1 Task 3 (2026-12-25)
- [defect] under `aiportal frontdesk` (this machine only) an exception that escapes the application is written by Werkzeug's `server.log` as a full traceback with the error's text; SilentRequestHandler overrides only its own `log` * src/aiportal/frontdesk/server.py:18, werkzeug/serving.py:397 * reviewing D1 Task 4 (2026-12-25)
