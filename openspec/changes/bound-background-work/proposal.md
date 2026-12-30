# Proposal — bound-background-work

Orders `O-01` to `O-04` are the maintainer's, kept outside this public repository with their acceptance cases (`O-01a`,
`O-01b`…). They are the source of truth: where this text and an order differ, the order wins.

## Problem

Work launched in the background by a session stays for hours without advancing, and nobody ends it. A background job lived
234 minutes, about 210 of them in a queue, while its session had nothing else to do. Every review was asked for and
answered, and each answer started the clock again.

## Current behaviour (FACT)

| Evidence | Where |
|---|---|
| The limit counts from the last answer; any verdict resets it | `reviews.py`, `cmd_review` |
| Any concrete sentence with `correcto` is accepted. 1,170 of 1,215 recorded reviews say it; one task was approved 17 times in a row | `reviews.py`, `refusal`; records of real sessions |
| A test or a build is exempt without any limit, and a detached job is one by its declared kind | `reviews.py`, `testing`; scenario "Long test" of `detect-stalled-child-agents` before this change |
| The supervisor hears of a review only when it is missing, once | `reviews.py`, `poll` |
| A wait for a job or a cloud run is no task | `reviews.py`, `own_watcher` |
| `queue-exit --exit other-work` is valid for 120 minutes on a sentence of 20 characters | `fairness.py`, `cmd_queue_exit`, `_check_reason` |
| Answering a review counts as activity of the session, so it never looks idle | `census.py`, `idle_s` |
| A task that was killed is forgotten, whether or not its work was done | `reviews.py`, `look` |
| The `Stop` part of the hook ends at once when no task is alive, so nothing about a killed one can be asked | `hooks/task-review`, the test of `background_tasks` |

Durations, from the history of the machine queue: of 3,074 finished tests and builds, 46 ran for more than 30 minutes, 12 for
more than 60 and none for more than 120. Of 2,107 jobs of any other kind, 3 passed 30 minutes.

## Expected behaviour

1. **The clock belongs to the work**, not to the process nor to the last answer.
2. **Everything has a limit.** A test that runs has a longer one, its own, and never none.
3. **The session that launched it answers first**; its supervisor hears at the limit, again and again until something changes.
4. **An answer is compared with what the program measured.** Activity, new words and a place in a queue are not progress.
5. **A case ends with an action the program sees.** Stopping something is not the end: what replaces it exists, or it is
   written why nobody needs it.
6. **Long legitimate work is left in peace**: nothing here stops a process, and work that advances can get more time.

## Scope

Included: the commands, helpers, waits, detached jobs and cloud runs that a live session has in the background; the reviews of
the session; `TASKOVERDUE` for its supervisor; the turn of a supervisor with an open case; `queue-exit`; the idleness of a
session that only answers; the supervisor's own tasks.

Excluded, and covered by the inventory (change `supervision-inventory`): whatever is looked at from the timer of the machine
and any notice to the owner; sessions that hang themselves; processes, containers and helpers without a live session; projects
in reserve or in pause; the timer; cloud sessions and other machines; the listing of everything alive.

Excluded, and nobody's yet: recovering a hung supervisor (`recover-hung-supervisor`, named by the inventory), and judging
whether the result is the one that was ordered (`independent-acceptance`).

## Orders and where they are met

| Case | Here | Elsewhere |
|---|---|---|
| O-01a, a task hangs | R1 to R9 | |
| O-01b, a whole session hangs | R11, while it has something in hand | inventory |
| O-01c, a process without a session | | inventory |
| O-01d, the case that was seen that night | | supervisor, by hand, with its record |
| O-01e, seven days without finding one | | observation, by somebody else |
| O-02a, who launched it answers | R3 | |
| O-02b, and the supervisor if it does not | R9 | |
| O-02c, the supervisor fails too | R10 for its own tasks | inventory |
| O-02d, the turn ended and the tasks go on | R3, R7 | inventory, when the session is dead |
| O-03a, a loop that writes | R4, R5 | |
| O-03b, c, a long good test beside a hung one | R2, R6 | |
| O-03d, called a test and is not | R2 | |
| O-03e, a false answer | R5, R8 | |
| O-03f, queued work | R2, R9; a dead holder frees its slot by itself (`heavy-job`) | |
| O-04a, d, what was left over | | inventory; observation |
| O-04b, unsaved work | R7 | |
| O-04c, the work of others | R14 | |

## Reuse

See `design.md`, "Reuse". Nothing comes from another repository.

## Risks

| Risk | Answer |
|---|---|
| Healthy long work interrupted | nothing is stopped; a limit of its own for tests; the share of real reviews that would be refused is measured (`VERIFY.md`) |
| Work that advances silently looks still | said as "cannot be measured", and the supervisor can give it time |
| More wake-ups | one line per session and step; counted in the replays |
| A supervisor locked in its turn | held a bounded number of times per step |
| Two goals taken for one, or one for two | the rules of D1, with their cases; an error shows an age, it stops nothing |

## Impact

`global/scripts/lib/supervisor/bounded/` (new), and small changes in `reviews.py`, `stalls.py`, `fairness.py`, `census.py`,
`watch.py`, `hook.py`, `cli.py`, `settings.py`; `global/hooks/task-review`; `global/config/supervision.json`; the signal table of
the skill; the behaviour contracts. Requirements of `detect-stalled-child-agents`, not archived yet, are corrected there.
