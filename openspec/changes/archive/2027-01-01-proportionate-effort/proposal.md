# Proposal — proportionate-effort

## Why

Sessions and processes take longer than their result is worth, and nobody compares the two. What exists finds work that
hangs (`bound-background-work`) or that does not advance (`supervision-hierarchy`). Work that runs, advances and costs three
times what it is worth passes every control.

Six real cases are the acceptance test:

| Case | What happened |
|---|---|
| C1 | A 10-minute change of three programs was given a 29-minute complete suite, because the supervisor's own brief asked for it |
| C2 | A helper waiting for a cloud run asked about it seven times and read some 163,000 tokens of context again each time |
| C3 | Fifteen test files ran in one serial batch; 13 minutes were lost before they were split into five at once |
| C4 | Nine watchers used about 3.5 cores all day and nothing measured it |
| C5 | Parts of a spec were written three times after rounds of refutation about rare cases, with the goal already met |
| C6 | Negative control: a cloud test of normal length, long work with product, and a check before something irreversible are not cut |

What is missing, checked in the code:

| Fact | Where |
|---|---|
| A mission has a goal, a finish and a clock, but no budget | `missions.py`, `open_`; `mission_clock.py`, `clock` |
| The clock reports lost and waiting time; time spent working is never too much | `mission_clock.py`, `_of_mission` |
| The limit of a task is fixed for everything, or twice its usual time; what it is for is not looked at | `bounded/limits.py`, `usual_limit` |
| Nothing says that a met finish is enough while its carrier goes on | `mission_watch.py`, `_of_mission` |
| A feature needs three or five votes on the size of its process even when the developer has decided it | `mission_cmd.py`, `_vote` |

## What changes

- Every mission, helper and check has a budget before it starts (minutes, tokens, level of check), from a default by class.
- Each one has a named auditor who is not the one who spends, the root and its briefs included.
- A new line `BUDGET …` gives what was spent, the budget and the product, and ends in one of four exits: cut, replace, accept as
  enough, or justify with a datum, once.
- A met finish ends the work: what is left is noted and does not hold the delivery.
- What each class really cost adjusts its next default.
- The developer's written decision on the size of the process counts instead of the vote.

## From the order to its proof

| Sentence of the order (paraphrased) | Requirement | Scenarios |
|---|---|---|
| Put this lesson in the skill | R3, R7 | C1, the brief asks for more than its budget; text of the skill |
| Every session or process keeps taking too long | R1, R2 | Budget by default; C1, C2, C3, C4 |
| Nobody checks, audits or criticises the time it takes | R2, R3, R4 | Over budget without product; nobody audits itself; the root spends too much; justified without a datum |
| Keep a strict balance between the goal and the resources, tokens and time | R1, R2, R8 | Budget by default; over budget without product; learning; waste does not teach |
| The AI is too perfectionist and has to be pragmatic | R5, and R6 as its limit | C5; the finish is met and the work goes on; not enough yet; C6 |
| The same can be had with less time and less redundancy | R1, R2, R4, R9 | C1, C2, C3; a cheaper way is known; he decided it |
| Some element of the skill has to supervise and audit this | R2, R3 | C1 to C4; nobody audits itself |
| It is important | R4 | Justified, once; justified without a datum (the turn of the root is held until there is an exit) |
| Use OpenSpec, as a new feature, in a new session with the whole workflow | process | the files of this change and the three steps of its mission (`VERIFY.md`, P1) |

## Impact

- New capability `proportionate-effort`.
- New `global/scripts/lib/supervisor/effort.py` and `effort_cmd.py`. Small calls from `mission_watch.py`, `mission_cmd.py`,
  `mission_clock.py`, `reviews.py` and `signing.py`; one block in `global/config/supervision.json`.
- Text: one page section and one signal row, in place of text that says the same twice.
- R9 corrects requirement H50 of `supervision-hierarchy`, which is not archived yet.

## Limits

- Nothing here stops a process: a program measures and tells; the auditor decides.
- A session that nobody supervises and has no mission is told about its helpers and checks, not about itself.
- A review round is counted only when its launch says so (`Review: <piece>`).
