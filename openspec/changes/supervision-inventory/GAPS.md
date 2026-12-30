# GAPS — supervision-inventory

> **Date:** 2026-12-30
> **Mode:** A (the specification against the orders, their acceptance cases and the code it leans on)
> **Real status:** 18 found, 18 hydrated, 0 pending. Eleven weaker points stay, declared in design D12.

One reader, the author of the change. An independent reader judges it before the code.

Gaps pending (mejora + apply): 0

## Matrix

| ID | Sev | Gap | Evidence (FACT) | Status | Where |
|----|-----|-----|-----------------|--------|-------|
| G-01 | Critical | The reader of helpers drops those silent for more than 3 hours: the longest hung would have no row | `stalls.threads`, `LIVE_FILE_S` | HYDRATED | "A helper that has been silent for many hours"; D4 |
| G-02 | Critical | The task that wakes supervisors skips one that says *busy*, which is how a hung one looks | `revival.py`, line `BUSY … not woken` | HYDRATED | D7; what is left of it, D12.1 and `recover-hung-supervisor` |
| G-03 | Critical | Progress as "an order that changes something" makes a session that only reads look hung | `stalls.kind_of` gives `read` | HYDRATED | "A session that only reads"; D5 |
| G-04 | Critical | Progress as "any order that ended" makes a loop look like work | the same function, without memory of earlier orders | HYDRATED | "A session that repeats itself"; D5 |
| G-05 | High | The sign of life of a supervisor is written by its watcher | `watch.py` renews the lock | HYDRATED | "The watcher keeps the sign of life" |
| G-06 | High | The first step was the end of a turn that may be over already | no Stop event comes from a session at rest | HYDRATED | "The one that launched it already ended its turn" |
| G-07 | High | The list of the waking task waits 45 minutes from its own first sight | `unattended.UNATTENDED_AFTER_S` | HYDRATED | D7: rows of the inventory do not wait again |
| G-08 | High | A session finished was told at 120 minutes, when it should already be closed | first text of D6 | HYDRATED | D6: 60 |
| G-09 | High | Two extensions without progress added four hours to a hung thing | first text of the requirement | HYDRATED | "Extended, and still nothing" |
| G-10 | High | The backstop also delayed what is dead, such as the holder of a queue | first text of D7 | HYDRATED | "Nobody is told twice for one thing" |
| G-11 | High | What was stopped vanished from every record, and with it its work | no piece keeps ended things | HYDRATED | "A row closes only when the thing is gone" |
| G-12 | Medium | A container gives no result: it was always or never in alarm | `docker ps` has only a state | HYDRATED | "What gives no result follows its owner" |
| G-13 | Medium | A session that waits for its own command was a second alarm for one thing | – | HYDRATED | "Waiting for something listed" |
| G-14 | Medium | A notice that the desktop refused was written down as given | – | HYDRATED | "The notice cannot be shown" |
| G-15 | Medium | Something being created or closed has no owner for seconds | – | HYDRATED | "What does not come from a deadline waits one pass" |
| G-16 | Medium | A row at rest in a project without supervisor would reach the owner for nothing | – | HYDRATED | "At rest in a project nobody supervises" |
| G-17 | High | With a pass every 10 minutes the first notice left at up to 25 | D2 of the first text | HYDRATED | "The first notice does not wait for the timer" |
| G-18 | High | The notice said that something was left over and not how to remove it | first text of the ladder | HYDRATED | "The notice says how to end it" |

## Methodology

| Iter | Focus | Result |
|------|-------|--------|
| 1 | Each acceptance case of hung work, leftovers, closing and control | G-03, G-04, G-08, G-10, G-11 |
| 2 | Each step of the ladder: who hears it, and when that one cannot | G-02, G-06, G-07, G-14 |
| 3 | The code each source leans on | G-01, G-05, G-12 |
| 4 | Ways of silencing an alarm, and of making noise | G-09, G-13, G-15, G-16 |
| 5 | Decisions of the supervisor on the first text | G-17, G-18 |
