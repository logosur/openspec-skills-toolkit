# Design — bound-background-work

Rn is a requirement of `specs/bounded-background-work/spec.md`. Minutes are of the defaults.

## Reuse

| Piece | Domain or common | Where it was searched and what was found | Decision |
|---|---|---|---|
| Limits, what is progress, what closes a case, who is told when | domain | — | own |
| A limit of tries, then the one above | common idea | `gastownhall/gastown` at `c781c120`, MIT, `internal/deacon/redispatch.go`: a count for each piece of work, 3 tries, then escalated once. `paperclipai/paperclip` at `c2987ef4`, MIT, `unattended-work-limit.ts`: one count over all paths, which a success of another path does not reset | the idea, on the ledger of the goals (R15); no code: theirs is Go over their own store, and TypeScript over PostgreSQL |
| Classes of failure that count, do not count or trip at once | common idea | `NousResearch/hermes-agent` at `0443a25e`, MIT, `kanban_db_dispatch.py`; `kubernetes/kubernetes` at `9480e993`, Apache-2.0, `pod_failure_policy.go` | the idea (R15, R15b); no code |
| Which processes a task has, whether a runner executes | common | this repository: `waits.Snapshot`; `reviews.tests_in`, which also accepts names | the first reused; the second corrected to look at the process below the wrapper |
| Reading what a thread did | common | `stalls.scan`, `transcripts` | reused; the scan gains the end of each call and how the thread ended |
| Wrappers, options and redirections of a command | common | `stalls.LEAD`, `reviews.alike`, `waitparse`, the standard `shlex` | one function in `goals.py` over `shlex`, with `waitparse` for the waits; `alike` reused for the orders of helpers |
| Files and ports a process has open | common | `/proc` is read the same way in `heavy-job` (`fd`); `psutil` is not a dependency here | a few lines over `/proc/<pid>/fd` and `/proc/net/tcp` |
| A state file with a lock | common | `reviews.State` | reused for the goals of a project |
| State of a cloud run or a detached job | common | `waits.cloud_run_state`, `waits.detached_state` | reused |
| Holding a turn a bounded number of times | common | `waits.bump`, `hook.first_block` | reused |
| Usual duration of a test | mixed: "twice" is domain; the record is common | history of `heavy-job`: keyed by label, and only 60 of 3,074 test runs had three earlier ones with the same label; the standard library has the median | the goal keeps the durations of its own good runs |

## D1. The goal and its ledger (R1, R1b, R1c, R15)

One file per project, `reviews/goals-<key>.json`. An entry has: the tries that were cut (end, seconds, seconds of test, session, cause),
the notices given, the live try, the durations of the last ten runs that ended with 0, and the ends (`how`: `result`, `alive-again`,
`replaced`, `not-needed`, `owner`; `by`, `reason`, `session`, `at`). That list is the only record of how background work ended; the inventory
reads it and writes none of its own. A try counts for the next one when it was cut before that one started, so two copies that run at once
do not add up. An entry without news is dropped after `goal_memory_min`; an open case is not; the durations after 30 days.

How a try ended is read from the notice the CLI writes with its task id, or from the record of the job or the run:

| What is seen | End |
|---|---|
| code 0, or another code of a test or a command | a result; a test that fails gave its answer |
| the same, but its review was owed and its output has nothing new since | cut (R1c) |
| `stopped`, `killed`, 75, 76, 79, 124, 128 or more | cut |
| the process of its session is over, and it was not detached | cut by the environment |
| the record of a provider error that a retry heals (limit, overload, connection) | cut by the environment |
| the same with a credential, a permission or a model that does not exist | cut, and no retry can heal it |
| a helper whose last text is empty, or with a command of its own alive | ended without a result (R7c) |
| the owner's interruption in the record, and no stop order of an agent | ended by the owner |

An error of the provider is taken from the field of the record (`isApiErrorMessage`), never from words in an answer.

## D2. The steps

| Minute | Work that is not a running test | Running test or build (the time it executed) |
|---|---|---|
| 15 | session: first review | nothing, unless it repeats itself or doubled its usual duration |
| 25 | session: second, if nothing had been measured at the first | nothing |
| 30 | limit. Session and supervisor, if nothing was measured; session alone if the first was approved with progress | session, when its usual duration is not known |
| 35 | – | supervisor |
| every 15 | the same, until something changes | the same |
| 120 | limit for everything that advanced; only the supervisor gives more | the same |

One rule gives the column of the supervisor: past the limit, and `task_review_grace_min` with the review owed. At 30 the second review has
been owed for 5 minutes; a test was never asked before its limit, so its session gets those 5 minutes.

A first approval without progress is accepted because a queue of 15 minutes, or a slow start, is normal.

## D3. The answers of `supervisor-lock review --task <id>`

| Answer | Accepted when the program sees |
|---|---|
| `correcto` | progress since the review before, below the limit (R5); the first may have none |
| `bucle`, `zombi`, `atascada` | always; nothing closes |
| `--exit park` | it is queued, for the first time, and there are other products (R8) |
| `--expect-min N` | R6, R6b |
| `--exit replaced --by <id>`, once cut | R7d |
| `--exit not-needed --reason`, once cut | R7e |

A plain `kill` is always possible and is never a way out by itself. Moving to the cloud is stopping the job and naming the run as what
replaces it: the run then has its own clock, with the age of the goal.

## D4. Who is another party (R6b, R7e)

The session that asks is the one in `CLAUDE_CODE_SESSION_ID`. It is another party only when it is not the session of the task and holds the
supervision of that project. Without that variable it is taken for the interested one.

## D5. Idleness (R12)

Only the opening of the turns matters: a turn opened by a hook or a review, in which nothing was produced nor read, is skipped when the last
activity of a session is looked for.

## D6. The supervisor (R9, R9c)

`reviews.poll` already looks at every session in each round of the watcher; it adds the line and marks the case as told in the ledger. At
the end of the supervisor's turn, `hook.first_block` takes the told cases from the ledger, looks again only at their sessions, and holds the
turn for those still open. The time of the hook is the present one; if it is not enough, or anything fails, the turn ends.

A cloud run belongs to a session when its record has it as `requester`, or when the session has a wait or a request of it in its commands.
The first is empty in a request made outside a session.

## D7. Modules

`global/scripts/lib/supervisor/bounded/`, each with one job:

| Module | Its job |
|---|---|
| `goals.py` | says which work is the same, keeps its tries and how it ended |
| `progress.py` | says when something last advanced |
| `limits.py` | says the age, the limit and whether a review is due |
| `exits.py` | says whether an answer is true |
| `overdue.py` | writes the lines and holds the turn of the supervisor |

`reviews.py` keeps the list of tasks, the texts for the session and the command. None of the modules imports it: what they need of it
arrives as an argument, so the import cycle of the package does not grow. The inventory imports `goals.py` and `progress.py`.

## D8. The numbers

| Key | Default | Why |
|---|---|---|
| `task_review_min` | 15 (as before) | ordered, for what is not a test nor a build |
| `task_recheck_min` | 10 | puts the second look at 25, five minutes before the limit |
| `task_hard_limit_min` | 30 | the longest ordered time for work that is not a test; of 2,107 such jobs, 3 passed it. Helpers do: 269 of 1,101 in ten days, so for them it moves with each approval that has progress |
| `task_review_grace_min` | 5 (was 10) | how long the session is alone with the question once its limit has passed |
| `task_max_min` | 120 | none of 3,074 tests and builds executed for longer |
| `service_max_min` | 240 | half a working day |
| `other_work_idle_min` | 15 | one review period without work is not "other work" |
| `goal_memory_min` | 1440 | work dropped yesterday and asked for today is still the same |
| `goal_tries_max` | 3 | as in Gas Town; two may be chance |

## D9. Where it is weaker, and why

1. **A test that hangs while it prints new words** can be taken by its session to 120 minutes: the program does not understand the words.
   Any other command stops at 45 (R5.4).
2. **`not-needed` is a sentence.** Nothing can measure that nobody needs something. It is refused when generic, kept with who said it, and
   the supervisor has to say it, except about its own tasks.
3. **`cmd; echo done`** past its review and killed inside looks finished: a word is new output.
4. **A helper with another order** than the one that was lost is new work, unless `--by` links it.
5. **A command with other words among its arguments** is new work: the program cannot tell a correction from another job.
6. **Queued work of a session with nothing else to do** reaches the supervisor at 30 like the rest, not sooner.
7. **A helper that reads new things for ever** is stopped by nobody before 120.

## D10. The border with the inventory

This change judges the background work of a live session and records how it ended. The inventory looks from the timer, judges sessions as a
whole (the hour without a product included), lists everything alive and tells the owner. It adds nothing to a task that this change has told
until its own backstop.

Other orders that silence a signal with a sentence (`origin/main`, `global/scripts/lib/supervisor/`), and whose they are:

| Order | Where | Whose |
|---|---|---|
| `review` | `reviews.py:520`, `535` | here: R5 to R7e |
| `queue-exit` | `fairness.py:264` | here: R8 and the fairness delta |
| `slot-decision` | `fairness.py:285` | nobody yet; the task that holds the slot has its limit here |
| `hold` of a finished session | `closable.py:187` | inventory: a session at rest |
| `beat --no-work`, `--state paused --third-party` | `lock.py:291` | inventory: a supervisor without a product |
| `backlog --park --why` | `backlog.py:289` | nobody yet; it silences no live work |
| `waits --sent` | `waits.py:1541` | nobody yet; a wait has its limit here |

## D11. Alternatives left out

- **Stopping what passes its limit.** The one mistake it makes destroys work.
- **Judging with a model.** The failure was a wrong judgement repeated 17 times, not the lack of one.
- **A limit from the last progress and no other.** Any new line would move it, which is how it failed; hence the 120.
- **Refusing the launch of the fourth try.** A gate on every command for a rare case; the supervisor is told instead.
- **Forbidding the relaunch of what the owner stopped.** The same gate, and his next order may be that relaunch.
- **The last printed lines inside the signal.** They may hold private data; the listing of the session names the file.
- **More fixed verdicts** ("missing permission", "needs the owner"). They would be told at the limit anyway, and the reason is already text.
