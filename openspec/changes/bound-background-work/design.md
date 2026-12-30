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
| the same, but its review was owed and its output has no news since | cut (R1c) |
| the same, by a command that only waited by the clock and brought no news | not a result and not a try: its minutes go to the next wait (R1d) |
| an error, the same as in the try before, without a test | cut (R1c) |
| neither a notice, nor the result of a call, nor a record, two polls after the process went | cut: an end nobody saw is never a result |
| `stopped`, `killed`, 75, 76, 79, 124, 128 or more | cut |
| the process of its session is over, and it was not detached | cut by the environment |
| the record of a provider error that a retry heals (limit, overload, connection) | cut by the environment |
| the same with a credential, a permission or a model that does not exist | cut, and no retry can heal it |
| a helper whose last text is empty, that was interrupted, or with a command of its own alive | ended without a result (R7c) |
| a helper whose record was lost, cut or cannot be read | no end at all: it stays on the list (R0e) |
| the owner's interruption in the record, and no stop order of an agent | ended by the owner |

An error of the provider is taken from the field of the record (`isApiErrorMessage`), never from words in an answer.

## D2. The steps

The session is told in the minute its review becomes due, and every 15 while it is owed. The supervisor has **one rule**: the review has been
owed for the grace (10), and the work is past its limit or no answer was recorded since it became due. A refused answer is not recorded. The
grace is counted there and nowhere else. Every figure below follows from it, and the tests ask for the exact minute, with one poll a minute.

| Work | Session | Supervisor |
|---|---|---|
| nobody answers | 15 | 25, 40, 55… |
| hangs from the start; the first `correcto` has nothing to show | 15, 20, 35… | 30, 45… |
| approved with progress at 15, then hangs, and its session goes on answering | 15, 30, 45… | 45 (limit 45, owed since 30) |
| advances and is approved every 15 minutes | every 15; the limit at 120 | 130 |
| a test nobody knows | 30 | 40 |
| a test with a usual duration D (twice D, from 15 to 120) | at its limit | 10 later |
| more time given until N, or a service declared for N | N (a service, every 15 as well) | N + 10 |
| a server or a held slot without a declaration | every 15; the limit at 30 | 40 |
| parked, and there is other work | every 15 | 10 after that stops, or after 120 minutes |
| cut by the end of its session | when it is alive again | 15 after the cut |

A first approval without progress is accepted because a queue of 15 minutes, or a slow start, is normal. The time owed follows from the age, or
from the moment parking stopped counting, and not from who looked when.

## D3. The answers of `supervisor-lock review --task <id>`

| Answer | Accepted when the program sees |
|---|---|
| `correcto` | progress since the review before, below the limit (R5); the first may have none; a service, that it still listens or holds; queued and parked work, that there is other work |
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
| `task_recheck_min` | 5 | puts the second look at 20: with the grace, the supervisor hears at 30 of what never showed anything |
| `task_hard_limit_min` | 30 | the longest ordered time for work that is not a test; of 2,107 such jobs, 3 passed it. Helpers do: 269 of 1,101 in ten days, so for them it moves with each approval that has progress |
| `task_review_grace_min` | 10 (as before) | how long the session is alone with the question. A session cannot answer while a call of its own turn is running, and one lasts 10 minutes at most |
| `task_max_min` | 120 | none of 3,074 tests and builds executed for longer |
| `service_max_min` | 240 | half a working day |
| `other_work_idle_min` | 15 | one review period without work is not "other work" |
| `goal_memory_min` | 1440 | work dropped yesterday and asked for today is still the same |
| `goal_tries_max` | 3 | as in Gas Town; two may be chance |
| `test_runners` | empty | runners that D12 does not know |
| `window_programs` | the common browsers | what is opened for the owner to see is not work; one without a window (`--headless`) is |

## D9. Where it is weaker, and why

1. **A command that works well and prints no counter** is told to the supervisor at 30, although it advances. The program cannot tell its words
   from those of one that hangs, and the order prefers to ask. The supervisor gives it time (R6b). Of 2,107 such jobs, 3 lasted 30 minutes.
2. **A counter that lies**, or a helper that writes something new and useless every time, is stopped by nobody before 120.
3. **`not-needed` is a sentence.** Nothing can measure that nobody needs something. It is refused when generic, kept with who said it, and
   the supervisor has to say it, except about its own tasks.
4. **`cmd; echo done`** past its review and killed inside brings no news, because the word is in the order. `cmd; date` would not either. A last
   line that varies in words, printed by another program, still looks finished.
5. **A helper with another order** than the one that was lost is new work, unless `--by` links it.
6. **A command with other words among its arguments** is new work, waits by the clock excepted: the program cannot tell a correction from another
   job.
7. **"Not yet" said in words the program does not know** counts as news the first time, and not the second.
8. **A loose process that cleaned its environment**, or that changed to another user, cannot be tied to its session. It is for the inventory.
9. **A clock that goes forward**, or a machine that slept, adds that time to every age. The first look after it may ask too soon; it stops nothing.
10. **What a runner says about itself.** A program called like a runner is taken for one, with the limit of a test.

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
- **A limit from the last progress and no other.** Anything taken for progress would move it, which is how it failed; hence the 120.
- **New words as a weaker progress.** The first delivery did it. One line at the start was worth 15 minutes, and a chain of waits any number.
- **Forgetting what has been silent for two days.** It was the way to keep the list short. Silence is what this change is about.
- **The age by the time since the machine started.** It does not survive a restart, and the times in the records are of the wall clock.
- **Refusing the launch of the fourth try.** A gate on every command for a rare case; the supervisor is told instead.
- **Forbidding the relaunch of what the owner stopped.** The same gate, and his next order may be that relaunch.
- **The last printed lines inside the signal.** They may hold private data; the listing of the session names the file.
- **More fixed verdicts** ("missing permission", "needs the owner"). They would be told at the limit anyway, and the reason is already text.

## D12. What is a test (R2c)

`argv` of the process is read, and only its program counts: the first word, or, for an interpreter (`python`, `node`, `php`, `ruby`, `perl`,
`java -jar`, a shell), the script it runs or the module after `-m`. The options of the interpreter are skipped; everything after the script is ignored.
Extensions and versions are taken out (`php8.4`, `pytest.py`).

| Kind | Programs |
|---|---|
| Runners | `pytest`, `py.test`, `unittest`, `nose2`, `behave`, `robot`, `phpunit`, `paratest`, `pest`, `behat`, `codecept`, `phpspec`, `jest`, `vitest`, `mocha`, `ava`, `karma`, `cypress`, `rspec`, `cucumber`, `bats` and its `bats-exec-*`, `prove`, `ctest`, `maestro`, `flutter_tester`, a program that ends in `.test` (Go) |
| Compilers and builders | `gradle`, `gradlew`, `javac`, `kotlinc`, `rustc`, `cc1`, `cc1plus`, `clang`, `ninja`, `xcodebuild`, `webpack`, `tsc`, `esbuild` |
| By their first word | `test` or `build` right after `go`, `cargo`, `flutter`, `dart`, `artisan`, `playwright`, `mvn`, `docker`, `compose`, `buildx`, `next`, `vite`, `astro`; `manage.py test`; `node --test` |

With `--watch`, `serve` or `dev` it is a service or other work. What only launches (`npm test`, `make`) is not one: the process below it is.

## D13. The list, and what the program measured (R0 to R0e, R1d, R1e, R4 to R4d)

- **Helpers**: every `agent-*.jsonl` below the folder of the session, at any depth. The state file remembers those seen, so a record that is deleted
  leaves a task and not a hole. An `OSError` on a record is caught for that task alone.
- **Commands**: all those below the process of the session. The one that launched each is found as now; whether it runs in the turn of its helper only
  says whether its end leaves a case.
- **Loose processes**: `/proc/<pid>/environ` has `CLAUDE_CODE_SESSION_ID` and `CLAUDE_CODE_CHILD_SESSION`, and not `CLAUDE_PROJECT_DIR`, which hooks and
  the servers of the application have. Looked at once on one machine: 17 loose processes had that mark, some of them of a browser. Only the top one of each
  tree is a task. Nothing of the environment is kept or printed.
- **The watcher alone**: the command is parsed with `shlex` and its punctuation; one simple command is accepted, after `cd` and assignments. If
  it cannot be parsed, it is a task.
- **The clock**: each file keeps the time of its last look. When the present is more than a minute before it, the difference is taken from every time in
  that file before anything else is done.
- **News** (R4c) is one function for the end of a command, of a wait and of an order of a helper: lines without numbers, times, paths and identifiers, less
  those seen, those in the order, and those of error or waiting (`pending`, `not yet`, `in progress`, `queued`… in English and Spanish). If no line is left,
  there is no news. An empty output is none.
- **The same error** is the same set of error lines after that cleaning, whatever the order. Two failures of a test with other names are two errors.
- **Cases** are read from the ledger of the project and not from the files of the sessions; cleaning removes only the file of a session without tasks or
  cases.

## D14. The three contracts that were reworded (R3, R9)

The first delivery changed three statements of `supervision-signals.yaml`, and two of them promised less. They go back to the old text plus what the order
adds. Reworded contracts need the owner's yes; it is not given here.

| Contract | Statement |
|---|---|
| `SV-REVIEW-OWNER` | The session that launched a helper or a background command has to review it at 15 minutes and every 15 after, whether or not it advanced; the supervisor is told nothing while that session attends and the work is below its limit. |
| `SV-REVIEW-BACKUP` | A review left unattended for the grace reaches the supervisor, addressed to that session, also below the limit of the work; and again every `task_review_min` until it is attended or the case is closed. |
| `SV-REVIEW-EXEMPT` | Only a test or a build that really runs is exempt, within its own limit; a queue is not, a service is not, and a test repeated in a loop is not. |

What the old text gave and is not kept, because the order asks for the opposite:

1. **"Nothing while that session attends"** ends at the limit: from there the supervisor hears although every review was answered.
2. **"Once"** is now every 15 minutes until something changes.
3. **The exemption of a test** ends at its limit.
