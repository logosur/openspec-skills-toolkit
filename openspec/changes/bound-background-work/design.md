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
| code 0 without a test and without news, and no review owed | not a result and not a try: its minutes go to the next one (R1d) |
| an error, the same as in the try before, without a test | cut (R1c) |
| neither a notice, nor the result of a call, nor a record, two polls after the process went | cut: an end nobody saw is never a result |
| `stopped`, `killed`, 75, 76, 79, 124, 128 or more | cut |
| the process of its session is over, and it was not detached | cut by the environment |
| the record of a provider error that a retry heals (limit, overload, connection) | cut by the environment |
| the same with a credential, a permission or a model that does not exist | cut, and no retry can heal it |
| an ordinary helper: the notice of its end, `finished` in its `.meta.json`, or a last turn closed with a text | a result, unless a row below says otherwise |
| a helper whose last record is the result of its hand-back (`SubagentHandback`) | a result; it has no text and needs none |
| a helper of a workflow: a `result` with its `agentId` in `subagents/workflows/<run>/journal.jsonl` | a result; neither the notice nor `finished` exists for these |
| a helper whose last text is empty, that was interrupted, or with a command of its own alive | ended without a result (R7c) |
| a helper with an open call or the result of another tool as its last record, and none of the marks above | no end: alive, or cut when its session is over |
| a helper whose record was lost, cut or cannot be read | no end at all: it stays on the list (R0e) |
| the owner's interruption in the record, and no stop order of an agent | ended by the owner |

An error of the provider is taken from the field of the record (`isApiErrorMessage`), never from words in an answer. `finished` alone is not a
result: it is also written after such an error.

Checked on the records of 14 days of one machine: of 1,750 ordinary helpers, 1,613 closed with a text and `finished` (39 of them stopped by the owner, `stoppedByUser`), 73 with a hand-back and `finished`, 7
with an error of the provider and `finished`; the 57 others had been interrupted, or had no end. The 56 of workflows had their `result` in the journal, and
56 of 56 had a result of a tool as their last record. The names of these fields are of the application and may change: when a helper has none of them, it
stays on the list, and a test with a record of each shape fails (R0.12).

## D2. The steps

The session is told in the minute its review becomes due, and every 15 while it is owed. The supervisor has **one rule**: the review has been
owed for the grace (10), and the work is past its limit or no answer was recorded since it became due. A refused answer is not recorded. The
grace is counted there and nowhere else. Queued work has its own repetition (R8b), below. Every figure below follows from it, and the tests ask for the exact minute, with one poll a minute.

| Work | Session | Supervisor |
|---|---|---|
| nobody answers | 15 | 25, 40, 55… |
| hangs from the start; the first `correcto` has nothing to show | 15, 20, 35… | 30, 45… |
| approved with progress at 15, then hangs, and its session goes on answering | 15, 30, 45… | 40, 55… (no account accepted since 30: R16d) |
| advances, approved every 15 minutes, with a new hour whenever one passes | every 15; the limit at 120 | 60, 90, 120: its hours (R16d); 130, 145…: its age |
| a test nobody knows | 30 | 40 |
| a test with a usual duration D (twice D, from 15 to 120) | at its limit | 10 later |
| more time given until N, or a service declared for N | N (a service, every 15 as well) | N + 10 |
| a server or a held slot without a declaration | every 15; the limit at 30 | 40 |
| queued, no other work, and its queue moves | 15, 20, 35… | 30, once; then 120, 135…; `QUEUESTALL` at 60 on its own account |
| the same, and its queue stands still from minute S | the same | 30; then S + 30, and every 15 |
| parked, and there is other work | every 15 | 10 after that stops, or after 120 minutes |
| first answered late, at N, below 120, having advanced since N − 15 | N, and every 15 | 25, 40… until N; then nothing (limit N + 30) |
| cut by the end of its session | when it is alive again | 15 after the cut |

A first approval without progress is accepted because a queue of 15 minutes, or a slow start, is normal. A late answer cannot hide a hang for long: it needs progress of the last 15
minutes and gives 30, so the supervisor hears at most 45 minutes after the work stopped. The time owed follows from the age, or
from the moment parking stopped counting, and not from who looked when.

## D3. The answers of `supervisor-lock review --task <id>`

| Answer | Accepted when the program sees |
|---|---|
| `correcto` | progress since the review before (R5); the first may have none; past the limit, and up to 120, progress of the last 15 minutes; a service, that it still listens or holds; queued and parked work, that there is other work |
| `bucle`, `zombi`, `atascada` | always; nothing closes |
| `--exit park` | it is queued, for the first time, and there are other products (R8) |
| `--expect-min N` | R6, by its session; R6b, by the supervisor: any work that advanced in the last 15 minutes or that could never be measured. Not what was measured and stopped |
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
| `task_hard_limit_min` | 30 | the longest ordered time for work that is not a test. It is not rare to pass it: D15. Helpers do too, 269 of 1,101 in ten days, so it moves with each approval that has progress |
| `task_review_grace_min` | 10 (as before) | how long the session is alone with the question. A session cannot answer while a call of its own turn is running, and one lasts 10 minutes at most |
| `task_max_min` | 120 | none of 3,074 tests and builds executed for longer |
| `service_max_min` | 240 | half a working day |
| `other_work_idle_min` | 15 | one review period without work is not "other work" |
| `goal_memory_min` | 1440 | work dropped yesterday and asked for today is still the same |
| `goal_tries_max` | 3 | as in Gas Town; two may be chance |
| `test_runners` | empty | runners that D12 does not know |
| `limits_mode`, `limits_days_min`, `limits_tasks_min` | `record`, 7, 1000 | D15 |
| `window_programs` | the common browsers | what is opened for the owner to see is not work; one without a window (`--headless`) is |

## D9. Where it is weaker, and why

1. **A command that works well and prints no counter** is told to the supervisor at 30, although it advances. The program cannot tell its words
   from those of one that hangs, and the order prefers to ask. The supervisor gives it time (R6b), 30 minutes each. How often: D15.
2. **A counter that lies**, or a helper that writes or reads a line with new words and no use every time, is stopped by nobody before 120. A line that
   only changes in its numbers, times, paths or identifiers is not enough. The reverse too: a helper that only deletes, or only changes numbers,
   shows nothing meanwhile.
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
11. **Work that had a counter and goes quiet for more than 15 minutes** can be given time by nobody. If it is healthy, its supervisor hears every 15 minutes
    until it advances or ends. Giving time to what is seen not to advance is how the control was answered away before.
12. **A session with nothing else to do behind a queue that moves** is told to its supervisor once at 30, and then not until 120. Queued work is not
    hung. In between, `QUEUESTALL` asks at 60 for a way out, as before. When the queue stands still, it is told every 15.
13. **A wait for a run of another place** (the service of the runs itself, or a program that the queue and the cloud do not know) has no record to look at:
    it is a command like any other, told at 30, whatever limit it declares.
14. **Two quiet commands in a row of the same program**, healthy both, add their minutes: the second may be asked about early.
15. **Until the check of R16b passes, only the certain notices protect** (R16a, D15). Work that hangs and leaves its process alive is told to its supervisor
    at 130 minutes and not at 30; in between, only the controls of today look at it. The order asks for 30, so it is not met until the check passes.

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
  the servers of the application have. Only the top one of each tree is a task. Nothing of the environment is kept or printed. The mark is inherited by what
  nobody launched as work, so these trees are left out, by the program that executes, read from `/proc/<pid>/exe`, and never by a word among its
  arguments, nor by the first of them, which a program may rewrite:

  | Left out | How it is told |
  |---|---|
  | a browser and its helpers | any process above it, or itself, is in `window_programs`; or its executable is in the folder of one of them (a crash reporter hangs from nobody) |
  | servers of the application | a process above it is the application, or its executable is in the folder of the application |
  | what `git` leaves | `git` with `fsmonitor--daemon`, `credential-cache--daemon` or `maintenance` as its order |
  | pollers of the toolkit | the script that its interpreter runs is `cloud-tests`, `heavy-job` or `supervisor-lock` of the installed folder, and its run or job is in the record, unfinished |

  Everything else that has the mark is listed: the rule names what is left out, not what is looked for, so a program nobody thought of is asked about. Of
  14 trees alive at one moment, 11 are of the table and 3 stay. A poller that outlives its run is a leftover, for the inventory.
- **Waits for a job** (R2e): the program and its order, `heavy-job wait`, `cloud-tests wait`, `cloud-tests build-wait`, with the number of the job, as one simple
  command after `cd`, assignments and `timeout N`. The state is read from the record of the job, never from the wait. `heavy-job run` is the job itself.
- **Waits by the clock** (R1d): `sleep`, `wait`, `inotifywait`, `tail -f`, `watch`, a loop with one of them, and whatever `timeout` ended. Two of these are alike
  whatever they look at. For any other program, the same goal or the same program: `python3 -c` with a sleep is alike to the next `python3 -c`.
- **A queue moves** (R8b) when a job of that queue began or ended, by the times of its record. Not by the place of the job, which is no progress of it.
- **The watcher alone**: the command is parsed with `shlex` and its punctuation; one simple command is accepted, after `cd` and assignments. If
  it cannot be parsed, it is a task.
- **The clock**: each file keeps the time of its last look. When the present is more than a minute before it, the difference is taken from every time in
  that file before anything else is done.
- **News** (R4c) is one function for the end of a command, of a wait, of an order of a helper, and for what a helper writes (the content or the new text of
  a write or an edit) and reads (the result of the read): lines without numbers, times, paths and identifiers, less
  those seen, those in the order, and those of error or waiting (`pending`, `not yet`, `in progress`, `queued`… in English and Spanish). If no line is left,
  there is no news. An empty output is none. For what is written and read, the words of error and waiting are not taken out: a program about errors is work.
  The lines seen are kept for each thread as short hashes, in the state file, and leave with it.
- **The same error** is the same set of error lines after that cleaning, whatever the order. Two failures of a test with other names are two errors.
- **Cases** are read from the ledger of the project and not from the files of the sessions; cleaning removes only the file of a session without tasks or
  cases.

## D14. The three contracts that were reworded (R3, R9)

The first delivery changed three statements of `supervision-signals.yaml`, and two of them promised less. They go back to the old text plus what the order
adds. `behavior_check` protects a statement: a revised one takes a new id, and the old id disappears, which only the yes of the owner allows. It is not
given here.

| Retired | In its place | Statement |
|---|---|---|
| `SV-REVIEW-OWNER` | `SV-REVIEW-OWNER-LIMIT` | The session that launched a helper or a background command has to review it at 15 minutes and every 15 after, whether or not it advanced; the supervisor is told nothing while that session attends and the work is below its limit. |
| `SV-REVIEW-BACKUP` | `SV-REVIEW-BACKUP-REPEATS` | A review left unattended for the grace reaches the supervisor, addressed to that session, also below the limit of the work; past that limit it is told again every `task_review_min` until it is attended or the case is closed, except queued work whose queue moves, which is told again from `task_max_min`. |
| `SV-REVIEW-EXEMPT` | `SV-REVIEW-EXEMPT-LIMIT` | Only a test or a build that really runs is exempt, within its own limit; a queue is not, a service is not, and a test repeated in a loop is not. |

What the old text gave and is not kept, because the order asks for the opposite:

1. **"Nothing while that session attends"** ends at the limit: from there the supervisor hears although every review was answered.
2. **"Once"** is now every 15 minutes until something changes, past the limit. Queued work whose queue moves is the exception of R8b.
3. **The exemption of a test** ends at its limit.

The three are true in both modes of D15. While the change only records, the limit that is told is the most (`task_max_min`, `service_max_min`), and a
contract of its own says so (`SV-LIMIT-RECORD`), and another one protects the account of long work (`SV-WORK-ACCOUNT`, R16d): they take nothing away, so
they need nobody's yes.

## D15. How often healthy work is told

A notice that comes every day about nothing is answered without looking, and then the real one is too. Measured on the records of 14 days of one machine,
from the launch to the notice of its end, over every background command that ended with 0, of any length, watchers apart: 4,558.

| Kind | All | Told by this rule, at most |
|---|---|---|
| waits for a job, and jobs of the queue | 2,440 | 62: 16 executed past their own limit, the others have a job that the probe could not tie or whose queue stood still |
| waits by the clock | 629 | 82 |
| servers and followers, declared for the time they need | 308 | 0; 42 when none is declared |
| waits for a run of another place | 122 | 27 |
| any other | 1,059 | 106 |
| **together** | 4,558 | **277, 6.1 %** |

"At most", because what each one printed is no longer there: all those that passed 30 minutes are counted as if they had shown no counter. Before
R2e and R8b, the same count gave 587, 12.9 %. Of the 303 jobs queued for more than 30 minutes whose session did nothing else, only in 35 did the queue stand
still. The 6.1 % leaves out the single line for a queue that moves, which is true and asked for: 154 in the 14 days.

The third review counted about 7,600 commands with a probe of its own; the difference in the total is not explained. Those that passed 30 minutes and ended
with 0 agree: 880 there, 872 here.

In lines, with a notice each 30 minutes while they last: a median of 5 a day for one project, 18 in the worst day of ten, 35 the most.

**The ceilings**: at most 5 % of the tasks that ended with 0, of any length, told as hung; at most 8 lines a day about them for one project in nine days of
ten; at most 5 % of the `correcto` of helpers that ended well refused; no line about a tree of the table of D13. They are under the figures by
hand on purpose, and are never raised to pass.

The old records cannot say exactly whether they are met: what most of those commands printed is gone. A replay sees only part of the counters, so it counts as
told every task whose progress it cannot read; the figure it gives is the most, and passing with it is enough (amended after the sixth review). The first delivery
therefore installs with two classes of notices (R16, R16a). The certain ones say something that the program reads and that is true whatever the work printed,
so they speak from the first day. The others only go to a file, and the ceilings are measured on it:

| Matter | Decision |
|---|---|
| Mode | `limits_mode`, for the class that is recorded: `record` by default, `on` only counts with a check that passed for the same version of the rule |
| How much | `limits_days_min` 7 days in which every look could be written; `limits_tasks_min` 1,000 ended tasks. In the 14 days there were some 2,280 a week, 436 of them longer than 30 minutes and well ended |
| File | in the folder of the state of the supervision, one a day, kept 30 days or until the check passes. Numbers, kinds, states and identifiers of tasks; no line of an output, no command |
| Provoked hangs | one that stops, one that loops and one that waits for ever, at least, each in a trial project, named to the check with `--provoked <task>`. Without the three it fails: a rule that says nothing would be under any ceiling |
| Certain: the age | the tries that were seen cut, and nothing that R1d passes on. For a test, only the time executed. For queued work, from when it was asked for: told at 120 (R8b), and `QUEUESTALL` at 60 as always. What listens on a port is a service, declared or not |
| Certain: a loose process | from `service_max_min` on, whatever it does: that nobody has said until when is a fact. It is a question with one line for each process and each hour, not one every 15 minutes: a server left on purpose needs its hour once a day. Kept in the file of its session, by process (`left`), and not by goal: two with the same order are two |
| Certain: the ends | of R1c, only its first clause. A helper that closed and left a command running (R7.13) and what the owner stopped (R7.6) are recorded: either may be meant |
| Certain: the account | four facts of the disk: no account, no hour, hour passed, two reviews without product. Who hears and when: without an answer 40, 55…; approved twice with nothing to show, 30 and its hour; with an hour, nobody until it passes, 30 minutes later at most |
| Certain: how many | of 6,539 commands that ended with 0 in 14 days, 53 passed 120 minutes and 9 passed 240 (the review): some 4 a day in all the projects. Their lines count in the ceiling of 8 |
| Certain: false ones | a defect, with its evidence (R16c). None is accepted, and there is no ceiling for them |
| Meanwhile, the others | `TASKREVIEW`, `REVIEWLATE`, `QUEUESTALL`, `queue-exit` and `review` work as they do without this change; what R5 to R9 and the delta of the queue would refuse or retire is only written, except for a task with a certain notice. One past the most may be named by `REVIEWLATE` and by `TASKOVERDUE` |
| Contracts | the certain notice of work past the most already breaks two statements of today: that the supervisor hears nothing while the session attends, and that a test is exempt. The yes of the owner to D14 is needed **before installing**, not at the switch |
| If it fails | the rule goes back to the specification with those records as the proof |
| The account (R16d) | added after the sixth review. A question about long work is not a claim that it hangs: it speaks from the first day, and a healthy task that gets it is not in the 5 %. Its lines to the supervisor count in the ceiling of 8 |
| A new version | when what is told changes, the number of the rule changes, and it records again before it speaks |

By hand, 277 of 4,558 (6.1 %) would be told as hung: a replay has to read progress in at least 50 of those 277 to pass.

What it cannot measure: notices that come because a session did not answer. While it records, nobody is asked at the new minutes, so each review counts as
answered. Those notices are true ones, but they add lines; the same check goes on reading the records once it speaks, and shows them apart. Below
the most, the project stays with the controls of today, which are known to be weak, until the check passes.
