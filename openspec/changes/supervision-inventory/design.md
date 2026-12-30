# Design — supervision-inventory

## D1. The shape

One record of everything alive or owed. Four jobs that do not mix:

1. **Observe.** Each source says what exists and what was measured on it. No judgement.
2. **Decide.** Rules without clock, files or processes say the owner, the deadline, the reason of an alarm and who has to hear.
3. **Remember.** What must survive between passes: first sight, last step and product, tries, who was told, what is owed.
4. **Tell.** The readers that already exist show it. Nobody here acts on a listed thing.

Three layers watch, and none is watched by itself alone:

| Layer | What it is | What it does | Who notices that it stopped |
|---|---|---|---|
| pass | a program in the timer of the machine | observes and decides, for every project | the waking task and every supervisor's watcher, by the time of the last complete pass |
| triage | the existing task that wakes supervisors, a new conversation each time | gets only the rows at its step, does one thing of a closed list | the pass, by the time of its last run |
| supervisor | the long-lived session of a project | solves its rows | the pass, by its own steps; its watcher is a row too |

## D2. Evidence

Read only, on one machine, 2026-12-30.

| Id | Kind | What | Where |
|---|---|---|---|
| E1 | FACT | 8,383 wakes of supervisors gave 6 `HUNG`, 2 `WAITLOOP`, 1 `REVIEWLATE`, no `CRASH` nor `MODELSTALL` | logs of the watchers |
| E2 | FACT | of 577 processes of the user, 54 in projects and outside sessions, 12 unexplained: 3 things | `/proc` |
| E3 | FACT | the reader of helpers drops one silent for over 3 hours | `stalls.threads`, `LIVE_FILE_S` |
| E4 | FACT | the watcher renews the `heartbeat` of its supervisor, and with it the lock | `watch.py` calls `lock.beat_owner` in each poll |
| E5 | FACT | the waking task leaves out a supervisor whose process says *busy* | `revival.stalled_supervisors` |
| E6 | FACT | the waking task gives up after 3 tries, and that stays in its own file | `REVIVE_MAX_ATTEMPTS`; `revive.json` |
| E7 | FACT | each run of the waking task is a new conversation | one record of the application per run |
| E8 | FACT | the end of a turn is the only moment in which a session can be told without waking it | `hook.py` |
| E9 | FACT | waking a supervisor reads its whole conversation again | `supervisor-wake-economy` |
| E10 | FACT | `/proc` that cannot be read gives an empty snapshot, without an error | `waits.Snapshot` |
| E11 | INFERENCE | a pass takes seconds: the same readers run today in each poll of each watcher | to measure, V-31 |
| E12 | UNKNOWN | how many alarms a real day gives | the trial answers it, D11 |

## Reuse

| Piece | Domain or common | Where it was searched and what was found | Decision |
|---|---|---|---|
| Which work is owed, who answers, when it climbs | domain | — | own |
| Steps, open orders and loops of a transcript | domain | here: `stalls.scan` | reuse; add a digest of the arguments of each order |
| Which work is the same; new output | domain | here: `bounded/goals.py`, `bounded/progress.py` (`bound-background-work`) | reuse; that change is integrated first |
| Orders and their facts | domain | here: change `order-ledger` | reuse its file as a source, D5 |
| List of processes with parent, start, environment | common | here: `waits.Snapshot`; platform: `/proc`; library: psutil, on the system and not a dependency | reuse ours, and make it fail when it cannot read (E10) |
| Running containers | common | platform: the `docker` command; library: docker SDK, not installed | the command, `docker ps --format json` |
| Jobs, cloud runs, cloud sessions | domain | here: `providers`, `cloud.cloud_active` | reuse |
| Something that runs every few minutes | common | here: `supervisor-watchdog.timer` | reuse |
| Desktop notice | common | here: `providers.notify` | reuse |
| Atomic write, lock file | common | here: `util.write_json_atomic`, `lock.Store` | reuse |
| "Is it alive?" service (Healthchecks.io, deadcron, monit) | common | outside: they know that a signal stopped, not whose the work is, what it waits for nor its progress; monit restarts | left out: does not fit, and a service more to watch |
| Watchers of agents (tracon, claudectl, stallguard, batty) | mixed | outside: per session or per command, with a screen or a model that judges | one idea of tracon, below; the rest left out |
| Orchestrators of agents (paperclip, gastown, agent-orchestrator) | mixed | outside, read in the source | four ideas, below. As a base, no: each brings its own way of running agents and does not see the sessions of the application |

### What is taken from other repositories

No code, rules, data or tests are copied: ideas, written again in Python. No notice has to be kept.

- **Source:** https://github.com/paperclipai/paperclip, MIT, `c2987ef4cf217ef53114d9b47e86332d6544d5e1`
- **Source:** https://github.com/OrchestratorInc/agent-orchestrator, Apache-2.0, `65a985b3bbc826c05b905b05559061a9674a44ce`
- **Source:** https://github.com/gastownhall/gastown, MIT, `c781c1204077a55db0f0a5413293d518ca69ee43`
- **Source:** https://github.com/phalladar/tracon, MIT, `2a0edd9b405c87377816b2cdf6f9a86b76f4ac03`

| Outside file | Taken | Left out, and why | Where it goes here |
|---|---|---|---|
| paperclip `server/src/services/recovery/assigned-work-invariant.ts` | idea: open work has, always, something that runs, something that will run it, or a wait of a closed list; the usage limit is a wait only while its renewal is known; facts in, verdict out | its automatic continuation and its cap: here nothing is relaunched, and a cap may not end a climb; a block of 7 days reported only: here it climbs | `rules.py`, the waits |
| agent-orchestrator `backend/internal/observe/reaper/reaper.go` | ideas: the observer writes facts only; a look that fails is neither alive nor dead; many deaths in one pass are one outage | its breaker leaves the board as it was, without telling anybody: here it is an alarm that stays until each one is accounted for; its cycle of 5 seconds | `sources/__init__.py`, `rules.py` |
| gastown `docs/design/escalation.md`, `docs/design/dog-infrastructure.md`, `docs/concepts/heartbeats.md` | ideas: repeat what nobody acknowledged; a short triage with an empty context between the program and the long-lived agent; never judge by one sign of life | its maximum of 2 repetitions; the heartbeat that each agent writes for itself, and its three stores; severities | `rules.py`, the waking task |
| tracon `tracon/signals.py`, `tracon/probe.py` | ideas: an order of the kind that ends at once, open and without a process, waits for an approval; what hangs from a terminal is the user's | its screen, its model that judges, the advice to stop | `rules.py`, `sources/processes.py` |

## D3. Modules

`global/scripts/lib/supervisor/inventory/`

| Module | Its job, in one sentence |
|---|---|
| `sources/__init__.py` | Says what a source reports and lists the sources. |
| `sources/<kind>.py` | Reports the things of one type: `sessions`, `helpers`, `processes`, `containers`, `jobs`, `cloud`, `orders`, `watch`. |
| `rules.py` | Says the owner, the deadline, the alarm and the party of a row. |
| `memory.py` | Keeps what survives between passes. |
| `output.py` | Writes the texts, the listing and what each reader gets. |
| `run.py` | Makes a pass, and serves the command. |

`rules` are functions of their arguments, the time included. A source imports `sources` and the readers of the package that
already exist, never another source, `rules` or `memory`. A test reads the imports.

A source has `NAME`, `find(ctx)`, which lists cheaply what exists, and `measure(ref, ctx)`, which looks at one thing.
`run.py` calls `measure` for each one in a small pool, with `row_budget_s`; so the isolation of each row is written once and
no source can forget it. A new type is one file and one line in the list. `ctx` has the snapshot of processes, the time and
the settings: all see the same moment. A thread that never returns is abandoned and dies with the pass, which is a process of
its own in the timer.

One call each in `watchdog.py` (the pass), `watch.py` (the watcher's part), `hook.py` (the end of a turn) and `revival.py`
(the waking task's part). `lock.py` changes in D6.

## D4. What a source reports

`Thing`: `id`, `kind`, `state`, `label`, `folder`, `parent`, `started`, `step_at` and `product_at` (dated by the thing itself),
`marks` (values whose change is activity), `waits` (one of the closed list, with its end), `due` (a date its record brings),
`end` (how it ended, when its record says so), `evidence`.

| Source | What it lists | Identity | Progress |
|---|---|---|---|
| `sessions` | sessions of the application or the command line not archived; the supervisor is one; a supervision without its session is `vacant` | application id, else session id | its **own** transcript |
| `helpers` | helpers without an end; those cut since the last complete pass, however long ago that was | helper id | its transcript |
| `processes` | the commands below a session; the top of each other tree in a project or with a session in its environment | process id and start | processor time, output |
| `containers` | running containers, one row per compose folder, else each | folder or id | last start or use |
| `jobs` | jobs of the heavy-work queue, queued, running or holding | job id | its log and processor time |
| `cloud` | cloud runs of the ledgers; cloud sessions | run or session id | its record; last event |
| `orders` | orders not accepted, checks not proven, acceptances without a verdict | id of the ledger | its last fact |
| `watch` | the watchers, the waking task, the trial, the caps that were reached | role and key | last poll or run |

**Use of a container** is an order of a session that names it or its folder and is not a look (`ps`, `logs`, `inspect`,
`stats`); `ctx` offers the orders already read by `sessions` through one shared reader, so that no source reads another.

**A session that watches itself wake.** A stretch of work begins after 60 minutes without steps; turns that a session starts
by itself every few minutes are one stretch, and its total limit goes on.

**Left out and counted:** processes in no project, without a session variable, below no session; the classes of `ignored`.
Commands are kept as program, first words and folder; words after an option, with `=`, or that look like a key are dropped.

## D5. What the ledger of orders has to give

The change `order-ledger` keeps its file and the reading of the transcripts, and drops its own signals: this is the only place
that raises an order. Besides the fields of its D3, each order needs `progress_at` (its last fact), `held_by` (the session
that has it, or null), `asked_at` (an acceptance without a verdict) and `checks` with `id` and `due`. An order without
`progress_at` is `unknown-state`, an alarm. The words of the owner are not in the file, so they are not in a row: the label is
the identifier and the date, and the listing says how to read them.

## D6. The sign of life

Today one field, `heartbeat`, says two things: that the post is held, and that its supervisor works. The watcher renews it,
so the second is false (E4).

- `beat_owner` writes `watcher_at`, and no longer touches `heartbeat`.
- **The post is held** while the newest of the two is within the time of the lock, as today. A supervisor at rest behind its
  watcher does not lose it.
- **It works** is its row: the last own step in its transcript. `status`, the reports and `stalled_supervisors` read the row
  where the inventory is `on`. In the other projects they read the newest of the two fields, so nothing changes there.

## D7. Limits

Minutes, in `supervision.json`, key `inventory.limits`. Read by `rules.py` and nobody else.

| Kind and state | quiet | total | Why |
|---|---|---|---|
| `session` in a turn | 14 | 60 since its last product | told at 15; an hour without a product is the limit of a session, for this change and for `bound-background-work` |
| `supervisor` in a turn | 14 | 120 since the turn began or its last product | deciding leaves no product; nobody is exempt |
| `session` at rest, supervised | 60 | – | half of the two hours in which what is finished has to be closed |
| `session` at rest, unsupervised | 1440 | – | then one line of the grouped notice |
| `approval`, dialog | 14 / 60 | – | an approval is nobody's thinking; a dialog may need reading |
| `helper`, `command`, `process` | 14 | 120 | as in `bound-background-work` |
| `test` (what executes is one) | 30 | 120 | same |
| `terminal` | 10080 | – | the owner's; after a week, one line for the owner |
| `container`, `service` | 60 after the last step of its session | 240 since last start or use | they give no result |
| `watcher` | 14 since its last poll | its own limit and 5 more; 130 without one | – |
| `job` queued | – | 60 | – |
| `job` running | 14 | 120 | as a command |
| `cloud-run` | – | its record, else 120 | – |
| `cloud-session` working / at rest | 14 / 60 | – | as a local one |
| `order` that nobody took | – | 60 | – |
| `order` begun | – | 120 since its last fact | – |
| `order` sent to be accepted | – | 60 | ASSUMED; the trial measures it |
| `check` | – | its date | the ledger limits it |
| `wake-task` / `timer` | 45 / 30 | – | three runs of each |

The deadline is the earliest that applies. A wait with an end puts it off until that end and never beyond the total; the end of
the usage limit does put off the total, because nothing can be done before, and leaves 15 minutes more. Everything is a moment:
a relay, a change of account, a sleep or a late pass moves nothing.

**One limit for a session without progress.** Its 60 lives here. `bound-background-work` takes its R11 out and, to refuse an
answer (its R5), asks this package.

## D8. The ladder

The age counts from the deadline that passed, or from the first sight. What has no deadline (`no-owner`, `unknown-*`, `unread`,
`dead`, `outage`, a failed source) is told from the second pass, which is due two minutes after the first.

| Age | Party | How it hears | Skipped when |
|---|---|---|---|
| 0 | the session that owns it | the end of its turn, held once | in alarm, without a process, at rest, or the row is the session itself |
| 10 | the supervisor | `UNACCOUNTED` in its watcher; a new row at once, the same ones every `repeat_min` (120) | none, or in alarm, or its watcher is |
| 20 | the waking task | its list, without a wait of its own | the row is a dialog; the task is in alarm; in a fallback episode |
| 45 | the owner | one grouped notice, every `owner_repeat_min` (240) until acknowledged, then after `ack_h` (24) | never |

A skipped party passes the row on in the same pass. Rows in the background of a live session add `backstop_min` (20) to the
steps of the session and the supervisor, unless the review has already told them, in which case those two are skipped; the
other two steps are 30 and 45.

| Case, in minutes since the last progress | Told |
|---|---|
| hung session | supervisor at 15 |
| hung command, the review works / is broken | session at 15 / supervisor at 45 |
| leftover without owner | supervisor at 13 since it was left: 10 to be seen, 3 to be confirmed |
| supervisor hung | waking task between 15 and 30; owner at 60 |
| the timer dead | supervisors at 31; without them the waking task by 45, and the owner in that moment |

**The first notice does not wait for the timer.** Every deadline and every step of the ladder is a moment in the file. A
watcher that finds one passed makes a pass, under a lock with the time it was taken; one older than twice `pass_budget_s` (20)
is taken over. A row in alarm calls again only for its next step.

**Triage.** The waking task gets its rows, each with its evidence, and records one action for each: `wake`, `recover`,
`tell-session`, `owner`. After `triage_max` (3) for one row it is a `brake`, and the owner's. Its list is empty when nothing is
at its step, and then it spends one call.

**Acknowledging.** `supervisor-lock inventory ack <row>... --order '<words>'` is accepted only where the owner wrote in the last
`presence_min`, with the same check that resuming a project uses.

## D9. Closing

- Ended by itself, and its record says so: closed.
- Gone after an alarm, without that: `ended`, and after `outcome_min` (30) an alarm again. It closes when the same work is seen
  again (R1b of `bounded-background-work`), or with `outcome <row> --replaced-by <row|commit|run>`, which is looked up, or
  `--not-needed --purpose --cause --saved`, refused from the session that owned it.
- A new try takes over the first start and the age.
- The third alarm in 24 hours of the same work, or of the things of the same owner, goes to the supervisor at once and asks for
  the cause.

**The command that ends it** is written by `output.py` from the kind: `kill <pid>`, after a check of its start time;
`docker compose --project-directory <folder> stop` or `docker stop <id>`; for a job or a run, the order of its own tool. It is
shown and never run.

## D10. A supervisor that hangs

`supervisor-lock inventory --hung --json` gives a list; each element:

```
{"format": 1, "row", "project", "app_session", "cli_session", "pid", "pid_started",
 "reason": "quiet|no-product|approval|dead|vacant", "since", "last_step": {"at", "kind"},
 "open_order": {"kind", "since", "has_process"}, "watcher": {"pid", "polled_at", "state"},
 "limit_until", "background": [rows], "told": [{"party", "at"}], "tries": [{"action", "at"}]}
```

`background` is what would be lost if its process ended. The change `recover-hung-supervisor`, by another author, reads this and
writes its tries through `inventory.output.tried(row, action)`. E5 goes away for a supervisor in alarm: *busy* is what it says.

## D11. The trial and the old signals

`inventory.mode`: `off`, `shadow` (shipped), `on`; `inventory.on` lists projects that go first.
`inventory.trial`: `until`, written by the first pass (48 hours later), and `answers`, the project whose supervisor answers for
it; without one, the owner.

It ends well when **all** of this holds, written down with its figures by somebody who is not the author:

1. every alarm of the 48 hours was read, and at least 9 of 10 were true;
2. a thing of each kind was planted on the machine, a hung supervisor among them, and every one was in alarm in its time;
3. no supervisor would have had more than one signal an hour;
4. no legitimate work was among the rows that reached the step of the owner.

If one fails it is corrected and the trial has another 48 hours, with its date written again. Then `on` in one project, and
seven days later in all.

| Signal | Covered by | Retired on |
|---|---|---|
| `HUNG`, `MODELSTALL` | session, quiet | 2027-01-15 |
| `SUBAGENT_SILENT` | helper, quiet | 2027-01-15 |
| `GONE` | session, dead; outage | 2027-01-15 |
| `WAITLOOP` | a wait is no step | 2027-01-31 |
| `CLOUD` | cloud session | 2027-01-31 |

The date is in `inventory.retire`. If it arrives and the project is not `on`, the signal stays and that is an alarm.

Not retired, because they are something else: `IDLE`, `CLOSABLE`, `NOWAKE` (closing and handing over what is finished),
`QUEUED`, `QUEUESTALL`, `SLOTHELD` (decisions about the queue), `DEADWAIT`, `TASKREVIEW`, `TASKOVERDUE` (the first ones to tell
the session about its own tasks), `BACKLOG` (documented work that is no order).

## D12. Weaker than asked, declared

1. A leftover is told, with its command, until somebody removes it. An automatic removal could destroy work that lives only
   there. Without a supervisor, only the owner can act.
2. That no replacement is needed is what somebody says; it is shown as said.
3. A hung supervisor is found here and recovered by another change. Until that one is integrated, the owner is told at 60.
4. Another machine is not seen. The listing says so.
5. In a paused project the leftovers stay until it goes on.
6. A thing that lives less than 10 minutes between two passes has no row, unless it leaves something.
7. Without any watcher on the machine, everything is up to 10 minutes later.
8. A session that works, leaves products and does the wrong thing is judged by `independent-acceptance`.
9. If the timer and the application both stop, nobody is told until one comes back. The first pass then tells it.
10. An order of a project without supervision is not in the ledger, and so has no row.

## D13. Risks

| Risk | Answer |
|---|---|
| Noise: the notices are ignored again | shadow, with a measure that includes true alarms; one signal; `repeat_min` |
| It adds load where there is little | one snapshot for all, no model, `pass_budget_s`, a pass between timers only for something due |
| Two readers of one thing disagree | one limit and one definition of the same work, with one reader each |
| The lock is lost by the change of D6 | the post is held by the newest of the two fields; test with both old and new files |
| Its order of integration | `bound-background-work`, then this, then `order-ledger`: without its file the source is *not present* |
| `watch.py` is being divided by another change | one call, in one line |

## D14. Alternatives left out

- **More signals.** Each covers one case and hides that the rest is not looked at. It is what there is now.
- **A service of its own.** One more thing to watch.
- **One of the outside orchestrators as a base.** See Reuse.
- **Judging each row with a model.** It costs on every pass and gives one more claim. Only the triage uses one, on what is due.
- **Stopping what is in alarm.** Its one mistake destroys the work it was there to protect.
- **A written reason that extends a deadline.** It was in the first text. It is how a hung task was approved 17 times.
