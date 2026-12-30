# GAPS — test-strength

Gaps pending (mejora + apply): 0

Reviewed by two agents that wrote none of it and only read. One made its own cases first and went over the text three times;
the other compared it with the orders. Their last findings are answered here and have not been read by them again.

## What was required and what covers it

| Required | Requirement | Scenarios |
|---|---|---|
| Tests first: the red run is recorded before the code, failure and combined cases included | TS1 | Code first; The red run is asked for with the code already there; Only the good cases fail first; The code of a second task |
| The tests need the change | TS2 | Tests that pass without the code; No changed test; Same behaviour, other code |
| Three figures, 100, 95 and 95 per cent, every survivor explained | TS3 | A survivor nobody explained; Below the threshold; Code that runs as another process; An item without a test |
| Tests without a meaningful assertion raise nothing; reading a text is not behaviour | TS4 | A test that only reads a text; Tests without assertions; Lines hidden from the measure; A sample too small |
| Any stack; no tool is a missing requirement, and the 100 % of listed situations stays | TS5 | No tool declared; The declared tool is missing or crashes; The piece changes its own measure; No tool and a situation without proof |
| Heavy measures in the cloud | TS6 | Measured in the cloud; Measured on another commit |

## Where the specification was weaker

| # | Severity | What was missing | Closed in |
|---|---|---|---|
| 1 | high | It was only checked that tests fail without the code, not that they came first | TS1 |
| 2 | high | Without a tool the piece was delivered with nothing said to be missing | TS5 |
| 3 | high | A refactor and a change without code could never be accepted | TS2, TS4 |
| 4 | high | No link between an item and its tests, and no coverage per test | TS3, D1, D2 |
| 5 | high | The author could change or remove its own measure, or sample little | TS5, TS4 |
| 6 | medium | Lines marked out of the measure disappeared from it | TS4 |
| 7 | low | Tests that do not load counted as red | TS2 |

## Still weaker than required

- Without a tool there are no percentages. No date is set to declare one: it is raised once and stays listed.
- Code written, put away and brought back after the red run is not looked for.
- Faults may be a sample. The record says how many of how many.
