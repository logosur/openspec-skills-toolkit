# Design — supervision-inventory

## D1. Two pieces, one line between them

`bound-background-work` judges the work a live session has in the background, minute by minute, with that session as the
first to answer. This change holds the set: it knows that the work exists, and it covers what has no session, what nobody
foresaw, the sessions themselves and the pieces that watch. It copies no rule of the other: it sees the same command, gives
it a row, and tells about it only when the time in which the other had to solve it is over (D7).

## D2. Where it runs

In the timer of the machine, every 10 minutes, inside the command that already runs there, wrapped so that neither can
break the other. Not in a watcher: a watcher belongs to a supervisor and dies or hangs with it. Not in a session: it would
need the thing it has to watch.

A pass reads the sources, updates the rows, computes alarms and who to tell, and writes one file. Whoever tells reads that
file: the watcher of the supervisor, the end of a turn, the task that wakes supervisors. The pass itself only sends the
desktop notice of the owner.

**Between two passes.** Every deadline is in the file. The watcher of a supervisor that finds one passed since the last pass,
in any project, makes a pass then, under a lock that only one of them gets and at most once a minute. A row that advanced
gets a new deadline and does not call again; one in alarm does not either. So with one supervisor alive on the machine the
first notice leaves a minute after the deadline, and the timer is what remains when nobody watches.

## D3. Modules

`global/scripts/lib/supervisor/inventory/`

| Module | Its job, in one sentence |
|---|---|
| `model.py` | Says what a source reports (`Thing`) and what is kept (`Row`). |
| `sources/<kind>.py` | Reports the things of one type that exist now. |
| `registry.py` | Lists the sources. |
| `gather.py` | Runs every source with its time limit and turns its failure into a row. |
| `owners.py` | Says who answers for a thing. |
| `state.py` | Says the deadline of a row and why it is in alarm. |
| `ladder.py` | Says which party has to be told now. |
| `ledger.py` | Keeps what must survive between passes. |
| `output.py` | Writes the texts. |
| `run.py` | Makes a pass. |
| `tell.py` | Gives each reader its part of the file. |
| `cli.py` | Serves the command. |

`owners`, `state` and `ladder` are functions of their arguments: no clock, no file, no process. The time is a parameter.
Sources import `model` and the readers of the package that already exist (`waits.Snapshot`, `census`, `stalls.scan`,
`providers`), never another source or a rule. A test reads the imports and fails on any other.

A source is a module with `NAME` and `read(ctx) -> Report(things, skipped, bad)`. `ctx` has the snapshot of processes, the
time and the settings, so that all of them see the same moment. A new type is one file and one line in the registry; if it
reports a kind without limits, its rows are alarms until somebody writes them (`unknown-kind`).

## D4. What a source reports

`Thing`: `id`, `kind`, `state`, `label`, `folder`, `claims` (session, helper, process that launched it), `started`,
`result_at` (dated by the thing itself), `marks` (values whose change means activity: processor time, size of the output),
`waits_for`, `due` (a deadline the record brings), `gone_wrong` (`dead`, `unknown-state`).

| Source | What it lists | Identity | Progress |
|---|---|---|---|
| `sessions` | every session of the application or the command line that is not archived; the supervisor is one more | application id, else session id | last result in its **own** transcript |
| `helpers` | every helper whose transcript has no end and whose session process is the one that launched it; after a restart, those cut in the last 24 hours, as `dead` | helper id | last result in its transcript |
| `commands` | the commands below the process of a session | process id and its start | processor time and output |
| `processes` | top of each tree of the user outside every session that is in a project, or carries a session | process id and its start | processor time and output |
| `containers` | running containers, one row per compose folder, else per container | folder or id | that of its owner |
| `jobs` | detached jobs and holders of the heavy-work queue | job id | its log and processor time |
| `cloud_runs` | runs of the ledgers that are queued or sent | run id | the times of the record |
| `cloud_sessions` | cloud sessions of the last listing | session id | last event of the session |

**Two traps, both measured.** The reader of helpers that exists drops those silent for more than three hours; the source
uses the scanner below it, so that a helper silent for 15 hours is still a row. The heartbeat of a supervisor is written by
its watcher; it is shown and is never progress.

**What is left out.** Processes in no project, without a session variable and below no session: counted. Known classes
that support the application or the queue, such as its terminal or its pumps: a list in the configuration, `ignored`, each
with a pattern and a reason, counted by class. Everything else is a row. Of 577 processes measured, 12 were unexplained and
were 3 things: the noise is small enough to demand an answer for each.

Commands are kept as program, first words and folder. Words after an option, with `=`, or that look like a key are dropped.

## D5. Clock and progress

The ledger compares `marks` with those of the pass before. A change dates *activity* at this pass; `result_at` dates a
*result*. The first time a thing is seen, its activity is the later of its start and the last write of its output.

- quiet deadline = last result or activity + `quiet` of the kind
- total deadline = last result, else start, + `total` of the kind
- the deadline is the earlier; a deadline of the record (`due`) replaces the total when it is earlier

Processor time under `cpu_min_pct` of one core since the last pass is not activity: a loop that sleeps and asks uses less.

Everything is a moment, so a relay, an account change, a sleep or a late pass moves nothing. The ledger belongs to the
machine, not to a supervisor: there is nothing to inherit.

**What counts as a result of a session.** The reader that exists counts only orders that change something; a session that
reads for an hour would look hung. Here a result is the end of any order that is not a wait and was not run before, with the
same arguments, in the last two hours; numbers are ignored in the orders of the shell. The start of the turn counts as the
first one. So reading new files is progress and going round the same three orders is not.

**Waiting is not hanging.** A thing with `waits_for` (a session with an open command or helper, a session at rest with work
running) is in time while a matching row is in time, and gives no alarm of its own when that row is in alarm. If nothing
matches, it is judged alone: a call to an external tool that never returns is found that way.

## D6. Limits

Minutes; one table in `supervision.json`, key `inventory.limits`, read only by `state.py`.

| Kind | quiet | total | Why |
|---|---|---|---|
| `session` with an open turn | 14 | none | a result renews it; with the minute of the watcher, told at 15 |
| `supervisor` with an open turn | 14 | none | same; nobody is exempt |
| `session` at rest, supervised | 60 | – | half of the two hours in which what is finished has to be closed |
| `session` at rest, unsupervised | none | none | nobody is in charge of closing it; what it left running has its own row |
| `session` in a dialog | 120 | – | then its supervisor looks; the owner is not told here |
| `helper`, `command`, `process` | 14 | 120 | the 120 of `bound-background-work` |
| `test` | 30 | 120 | a compiler or runner that executes now |
| `watcher` | none | none | its end is what matters: the supervisor's row is then in alarm |
| `container`, `service` | 60 | – | they give no result; their owner does |
| `job` queued | – | 60 | the queue has its own signals before |
| `job` running | 14 | 120 | as a command |
| `cloud-run` | – | its record | the ledger already writes a deadline |
| `cloud-session` working / at rest | 14 / 60 | – | as a local one; its listing can be 5 minutes old |

`none` needs a reason next to it in the table of the configuration. A kind that is not there is an alarm.

## D7. The ladder

Age is counted from the alarm: the deadline that passed or, for `no-owner`, `unknown-*`, `dead` and a failed source, the
first sight. Those last ones are told from their second pass, so that something in the middle of being created or closed is
not noise; that pass is due two minutes later.

| Age | Party | How it hears | Skipped when |
|---|---|---|---|
| 0 | the session that owns it | the end of its turn is held once with the list | it is in alarm, has no process, already ended its turn, or the row is the session itself |
| 10 | the supervisor of the project | `UNACCOUNTED` in its watcher, again every 15 minutes; the end of its turn | there is none, or it is in alarm |
| 20 | the task that wakes supervisors | its list, without its own wait of 45 minutes | there is no live supervisor |
| 45 | the owner | one grouped notice, once a day for each row | never |

A skipped party passes the row on at once. So an alarm whose launcher is dead reaches the supervisor in the pass that sees
it; with the supervisor in alarm too, the task that wakes supervisors in that same pass. Without a supervisor the owner is
told at 45, not before.

Rows of the background of a live session (`command`, `test`, `helper`, `job`) add `backstop_min` (20) to every step, unless
they are `dead`. The notice of the owner is written down only when the desktop took it.

**Worst cases**, in minutes since the last progress, with a watcher on the machine (without one, up to 10 more) and the wake
task every 15:

| Case | Limit | Told |
|---|---|---|
| hung command of a session, review working | – | at 15 by the review |
| the same, review broken | 14 | supervisor at 45; at 35 if its session is hung or at rest |
| hung session | 14 | supervisor at 15 |
| process or container nobody owns, dead holder of the queue | 0 | supervisor at 13: up to 10 to be seen, 3 to be confirmed |
| process that a session in its turn left apart | 14 | that session, when its turn ends; supervisor at 25 |
| finished session | 60 | supervisor at 61 |
| session and what it launched, both hung | 14 | supervisor at 15, for the session |
| supervisor hung | 14 | wake task at 15 + 15; owner at 60 |

**A supervisor that is busy and hung.** Today the task that wakes supervisors leaves out one whose process says *busy*. For
a supervisor whose row is in alarm that exemption goes: *busy* is what it says, the row is what was measured. The message
waits in its queue until the turn ends; a turn that never ends does not read it. Only ending that turn from outside fixes
it, and this change ends nothing: the change `recover-hung-supervisor` does it from that same task. Until it exists the
owner is told at 60 minutes, and that is weaker than what was asked.

**The command that removes it.** `output.py` writes it from the kind: `kill <pid>` for the top of a tree, with its start time
to check that it is still the same one; `docker compose --project-directory <folder> stop` or `docker stop <id>`;
`heavy-job` and `cloud-tests` with their own order for a job or a run. For a session, what to do with it, not a command. The
tool shows it and never runs it.

## D8. Closing

A row that disappears and was never told above its session is dropped. If it was told to a supervisor it becomes `ended`,
owes an outcome, and after `outcome_min` (30) is in alarm like the others, addressed to the supervisor. The command
`outcome` writes to its own file, which the pass reads: each file has one writer. The outcome of who recorded it is a claim
and the listing says "says". Checking it belongs to `independent-acceptance`.

The same work (project, kind, label without numbers) that gives a third alarm in 24 hours skips the first step, and its
text asks for the cause.

## D9. When a source or the inventory fails

`gather.py` gives each source `source_budget_s` (5) in its own thread. An error, a time-out or an unreadable answer is a row
`source:<name>`, kind `source`. Its rows stay as they were with `stale_since`; they keep their alarm and cannot close. A
corrupt record is a row of kind `record`; the rest of the source is used. A source that never answered and says it is not
installed is `absent`; one that worked and is now not installed is a failure.

The file has `at`, `complete` and `error`. `tell.py` never gives the rows of a file older than `stale_after_min` (30) as
current: its answer is then one line, that the inventory is stopped, with the time. A project without a supervisor has no
watcher; for it the timer service of the system is the only witness, and D12 says so.

## D10. Modes

`inventory.mode`: `off`, `shadow` (shipped), `on`. In shadow every notice goes to a journal with party, row and time.
`supervisor-lock inventory --would` sums it up: how many each party would have had each day, and which rows. It passes to
`on` when 48 hours of shadow show that each supervisor would have had at most one signal an hour, and that whoever reads the
rows finds no legitimate work among the alarms. That decision is written with its figures.

While the piece is in shadow, a stopped inventory is not told either; the listing shows it.

## D11. Not told

Paused project, fallback episode, standby machine: listed, silent. The deadline does not move, so what is still there when
the project goes on is told in the first pass. The session the owner drives has no alarm for its own turn during
`presence_min`.

## D12. Weaker than asked, declared

1. A supervisor that hangs in the middle of a turn is detected, and not recovered (D7).
2. A leftover is told, with its command, until somebody removes it; the tool removes nothing. An automatic removal could
   destroy work that only lives in that process or folder.
3. The outcome of ended work is what somebody says.
4. In a paused project the leftovers stay until it goes on.
5. Another machine, and sessions of the cloud when its listing cannot be read: the second is an alarm, the first is not
   seen.
6. If the timer dies on a machine without any supervisor, nobody notices until somebody asks for the listing.
7. A thing that lives less than 10 minutes between two passes has no row.
8. Activity is dated by the pass that sees it, up to 10 minutes late; a result is dated by itself.
9. A supervisor that works and is wrong gives results: that is judged by other changes.
10. On a machine where no supervisor watches, a deadline is seen up to 10 minutes late.
11. Where there is no supervisor, only the owner can be told: a leftover there stays until the owner sees the notice.

## D13. Left for other changes

- **`inventory-order-rows`**: a row for each order of the owner and each documented piece of work, with the evidence that
  closes it. It needs a reader of orders with its own mistakes and its own tests; a source here once it exists.
- **`retire-covered-signals`**: with the figures of the shadow period, retire one by one the signals that the row state
  covers: `HUNG`, `MODELSTALL`, `NOWAKE`, `SUBAGENT_SILENT`, `WAITLOOP`, `DEADWAIT`, `SLOTHELD`, `QUEUED`, `CLOUD`, `GONE`,
  `CLOSABLE`. Not before: two nets for some weeks are cheaper than a hole.
- **`recover-hung-supervisor`**: see D7.

## D14. Alternatives left out

- **More signals.** Each one covers one case and hides that the rest is not looked at. It is what there is now.
- **A service of its own.** One more thing to watch; the timer exists and its failures are already seen.
- **Judging with a model.** It costs on every pass, and its answer would be one more claim.
- **Stopping what is in alarm.** The one mistake it makes destroys the work it was there to protect.
