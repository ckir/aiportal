# AGY-CAPSTONE ledger

One row per capstone run on committed code. The range's right end is the reviewed commit.

| Date | Range | Plan | Rounds | Verdict | Evidence |
|---|---|---|---|---|---|
| 2026-12-23 | a70f718..efa7649 | S0 gateway and spike | 4 | ALIGNED, owner-confirmed GREEN | 8 findings (1 high, 3 medium, 4 low), all measured and folded: fix commits 3056be7, 3797127, 9d45cf2 and the round-3 fix at the range's tip. Round 4 returned no findings. Nothing discarded below the floor, rejected or deferred. Noted, not defects: paragraph-only text extraction; three log key sets by design; one httpx internal pinned by the lockfile only. |
