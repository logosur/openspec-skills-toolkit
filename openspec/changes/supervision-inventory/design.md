# Design — supervision-inventory

First delivery: find every session, helper and background process that hangs, and raise it until somebody can act. What does not
serve that is the second delivery, listed in `tasks.md`.

## D1. The shape

Four jobs that do not mix: **observe** (a source reports facts), **decide** (rules without clock, files or processes),
**remember** (what survives between passes) and **tell** (the readers that already exist show it). Nobody here acts on what is
listed.

## D2. Evidence

Read only, on one machine, 2026-12-30.

| Id | Kind | What | Where |
|---|---|---|---|
| E1 | FACT | 8,383 wakes of supervisors gave 6 `HUNG`, 2 `WAITLOOP`, 1 `REVIEWLATE`, no `CRASH` nor `MODELSTALL` | logs of the watchers |
| E2 | FACT | the reader of helpers drops one silent for over 3 hours | `stalls.threads`, `LIVE_FILE_S` |
| E3 | FACT | it takes as ended any helper whose last record is a message without an order, an error of the API too; 7 of 1,665 end so | `stalls.scan`, line 153; count of 14 days |
| E4 | FACT | the watcher renews the `heartbeat` of its supervisor every 60 seconds | `watch.py`, `--beat-every`; `lock.beat_owner` |
| E5 | FACT | a supervisor whose process says *busy* is returned as such, and not woken | `revival.stalled_supervisors`, `cmd_revive` |
| E6 | FACT | a watcher ends when it speaks, and is armed again at the end of the turn: during a turn there is none | `watch.py`, `hook.py` |
| E7 | FACT | the end of a turn lets a second try pass without a watcher | `hook.py`, "stopped twice without a watcher armed" |
| E8 | FACT | on guard, the watcher drops every event that is not in `GUARD_EVENTS` | `watch.py` |
| E9 | FACT | a list of processes that cannot be read is an empty snapshot, without an error | `waits.Snapshot` |
| E10 | FACT | the unit of the timer is a `oneshot` without a time limit | `supervisor-watchdog.service.in` |
| E11 | UNKNOWN | how many alarms a real day gives, and how long a pass takes | the shadow answers it |

## Reuse

| Piece | Domain or common | Where it was searched and what was found | Decision |
|---|---|---|---|
| Which work is owed, who answers, when it climbs | domain | — | own |
| Steps, open orders, dialogs and loops of a transcript | domain | here: `stalls.scan`, `transcripts` | reuse; the three ends of a helper are added in the source |
| Sessions of a project; the scope of a divided one | domain | here: `census.collect_sessions`, `subprojects` | reuse |
| Processes with parent, order, start and folder | common | here: `waits.Snapshot` (no environment, terminal nor processor time); platform: `/proc`; library: psutil, not a dependency | reuse ours; the source reads those three from `/proc`, and an empty snapshot is a failure (E9) |
| A limit of time for each look | common | platform: a process that is killed; `concurrent.futures` waits for its threads when it closes | daemon threads with a queue inside, and the whole pass in a child process with a hard limit |
| Secrets in a command | common | here: `scripts/privacy-check.py` looks for them in text, not a filter; outside: detect-secrets, a dependency | keep less: program, first words, folder. What looks like a key, has `=` or follows an option is dropped |
| Something that runs every few minutes | common | here: `supervisor-watchdog.timer` | reuse |
| Desktop notice, atomic write, lock file | common | here: `providers.notify`, `util.write_json_atomic`, `lock.Store` | reuse |
| "Is it alive?" services (Healthchecks.io, monit) | common | outside: they know that a signal stopped, not whose the work is | left out: one service more to watch |
| Supervisors of agents and of processes | mixed | outside: the four below, and a study of 15 more (Erlang/OTP, Kubernetes, Temporal, River, Orca, OpenHands, Hermes and others) | ideas; none as a base, because none sees the sessions of the application |

### What is taken from other repositories

No code, rules, data or tests are copied: ideas, written again in Python. No notice has to be kept.

| Source, licence, commit | Outside file | Idea taken | Left out, and why |
|---|---|---|---|
| https://github.com/paperclipai/paperclip, MIT, `c2987ef4cf217ef53114d9b47e86332d6544d5e1` | `server/src/services/recovery/assigned-work-invariant.ts` | open work has something that runs, or a wait of a closed list; facts in, verdict out | its automatic continuation and its cap |
| https://github.com/OrchestratorInc/agent-orchestrator, Apache-2.0, `65a985b3bbc826c05b905b05559061a9674a44ce` | `backend/internal/observe/reaper/reaper.go` | the observer writes facts; a look that fails is not a death; many deaths are one | its breaker says nothing to anybody |
| https://github.com/phalladar/tracon, MIT, `2a0edd9b405c87377816b2cdf6f9a86b76f4ac03` | `tracon/signals.py`, `tracon/probe.py` | an order that ends at once, open and without a process, waits for an approval; what hangs from a terminal is the user's | its screen, its model that judges |
| https://github.com/kubernetes/kubernetes, Apache-2.0, `9480e9938fca` | `pkg/controller/nodelifecycle/node_lifecycle_controller.go` | when most of a group looks bad, the cause is common | it stops acting; here it is told |
| https://github.com/openai/symphony, Apache-2.0, `be10a1b79df7` | `elixir/lib/symphony_elixir/orchestrator.ex` | a normal end is not a delivery | its continuation |

Adopted later or not, with the reason:

| Idea of the study | Decision |
|---|---|
| the same error in three works is one problem, and relaunches are held | second delivery: it groups what is found, it finds nothing new |
| what the owner stopped closes by itself | nothing to do now: here a stopped thing just leaves the list. It goes with the rule that asks for a replacement, second delivery |
| a false alarm a day that proves the whole path | second delivery, with the mode `on`: in shadow no path to the owner exists yet. Told apart by a mark in its row; its last step is only checked as "would send" |

## D3. Modules

`global/scripts/lib/supervisor/inventory/`

| Module | Its job, in one sentence |
|---|---|
| `sources/__init__.py` | Says what a source reports and lists the sources. |
| `sources/{sessions,helpers,processes}.py` | Reports the things of one type. |
| `rules.py` | Says the owner, the deadline, the alarm and the party of a row. |
| `memory.py` | Keeps what survives between passes, under one lock. |
| `output.py` | Writes the texts, the listing and what each reader gets. |
| `run.py` | Makes a pass, and serves the command. |

A source has `NAME`, `find(ctx)`, which lists cheaply what exists, and `measure(ref, ctx)`, which looks at one thing. `run.py`
puts the limits of time and the isolation around both, once. A new type is one file and one line in the list. `ctx` has the
snapshot of processes, the time and the settings, so all see the same moment. A test reads the imports.

Outside the package: `watchdog.py` launches the pass as a child process after its present work; `watch.py` makes one call for each
poll, and `UNACCOUNTED` enters `GUARD_EVENTS` and `SIGNALS` (E8); `hook.py` makes one call at the end of the turn of a supervisor.
`lock.py` does not change: `heartbeat` goes on saying that the post is held, and no row reads it.

## D4. What a source reports

`Thing`: `id`, `kind`, `state`, `label`, `folder`, `project`, `parent`, `launcher`, `started`, `step_at`, `product_at`, `marks`
(values whose change is activity), `waits` (of the closed list, with its end or its row), `end`, `error`, `evidence`.

| Source | What it lists | Identity | State and progress |
|---|---|---|---|
| `sessions` | those of the application not archived; those of the command line whose process lives or was alive in an earlier pass; a lock whose session is gone (`vacant`) | application id, else session id | its **own** transcript; `turn`, `rest`, `dialog`, `approval`, `dead`, `limit` |
| `helpers` | those without an end or with a bad one, in sessions that live or were seen since the last complete pass, however old their file is | helper id | its transcript; `turn`, `approval`, `cut`, `empty` |
| `processes` | the top process of each background command of a session; the top of each other tree in a project or with the identifier of a session | process id and start | processor time of the tree, output file; `running`, `test` by what executes |

**The label** is what it was asked to do: the title of a session or a helper, the first words of a command.
**Support processes** left out and counted, a list in the code with the reason of each: the CLI of a session (its row is the
session), its tool servers, the watchers and the commands of the toolkit.
**A step** is an order that is not a wait (`stalls.kind_of`) with a digest of name and arguments that the open turn had not given.
**A product** of a session or helper: a commit, a test or build that ended (`heavy-job classify` names them), a helper `delivered`,
the first change of a file since the last commit. For a supervisor, the start of a turn too.
**A process** is active when its tree used more than 5 % of one processor since the last pass, or its output grew.

## D5. Limits

Minutes, in `supervision.json`, key `inventory.limits`; the maximum in the code is 60 for quiet and 240 for total.

| Kind and state | quiet | total | Why |
|---|---|---|---|
| `session` in a turn | 14 | 60 since its last product | told at 15 |
| `supervisor` in a turn | 14 | 120 since its last product | deciding leaves no product; nobody is exempt |
| `supervisor` at rest without process or watcher | 14 | – | nothing will wake it |
| `session` at rest | – | – | in time: closing what is finished is the job of `CLOSABLE` |
| `approval` / `dialog` | 14 / 60 | – | an approval is nobody's thinking; a dialog may need reading |
| `helper` in a turn | 14 | 120 | – |
| `command`, `process` | 14 | 120 since it started | – |
| `test` (what executes is one) | 30 | 120 | – |

A wait stops both limits while it is valid. `bound-background-work` reviews the commands of a live session with a stricter rule
(30 without *measured* progress, and processor time is none): that review is first, and this is the net under it.

## D6. Who hears, and when

The only table of minutes; the specification uses its names. The age counts from the deadline that passed or, without one, from
the first pass that saw it.

| Age | Party | How it hears |
|---|---|---|
| 0, or `backstop_min` (20) for the command or helper of a live session in time | the supervisor | `UNACCOUNTED` in its watcher; without one, at the end of its turn; a new row at once, the same ones every `repeat_min` (120) |
| that and `owner_after_min` (30) | the owner of the machine | one grouped desktop notice, every `owner_repeat_min` (240) while it is open |

| Case, in minutes since the last step | Supervisor | Owner |
|---|---|---|
| hung session, a watcher alive | 15 | 44, seen by 54 |
| hung command, its review broken | 34 | 64, seen by 74 |
| the same, its session hung too | 15 | 44, seen by 54 |
| hung supervisor, or at rest without watcher | – | 44, seen by 54 |
| leftover without owner | second pass that sees it: 10 to 20 since it was left | 30 later |

Other values: timer 10 (as today), `stale_after_min` 30, `gap_min` 25, `together_min` 3 rows within `together_window_min` 5,
`presence_min` 20, `pass_budget_s` 20, 8 seconds for each source and 2 for each thing, 60 seconds for the child process.

**A deadline between two passes.** Every deadline and step is a moment in the file. A watcher that finds one passed makes a pass,
under the lock. A lock older than the hard limit is taken over; who lost it finds another mark in it and writes nothing.

## D7. The file

`~/.claude/state/supervision/inventory.json`: format, the last pass of each maker (`timer`, `watcher`) with its end and error, the
rows, the alarms with first sight and what was told, the last grouped ones, and in shadow what would have been told. It keeps no
words of the owner and no text of a transcript. Damaged: kept aside as `.damaged`, and `memory-lost`. Missing after a first pass:
the same; a mark next to it says that there was one.

## D8. A supervisor that hangs

`supervisor-lock inventory --hung --json` gives a list; each element:

```
{"format": 1, "row", "project", "app_session", "cli_session", "pid", "pid_started",
 "reason": "quiet|no-product|approval|dead|vacant|no-watcher", "since", "last_step": {"at", "kind"},
 "open_order": {"kind", "since", "has_process"}, "watcher": {"pid"} | null,
 "limit_until", "background": [rows], "told": [{"party", "at"}]}
```

`background` is what would be lost if its process ended. `recover-hung-supervisor`, by another author, reads this.

## D9. The way to `on`

Shipped `off`. On one machine, `shadow` for 48 hours. Then `on` for one project if, written down by somebody who is not the author:
at least 9 of 10 alarms were true; a hung session, helper, command and supervisor planted on purpose were in alarm in their
time; no supervisor would have had more than one signal an hour; and no legitimate work reached the step of the owner.

## D10. Weaker than asked, declared

1. Containers, the queue of heavy work, cloud runs and the orders of the owner are not seen yet. The listing says so.
2. A session at rest is listed and never in alarm: one that ended without doing what it was asked is not found here.
3. A command that is cut and launched again every few minutes starts its limits again. Its session is found by its total limit
   if it leaves no product.
4. A session whose only work is to read for more than an hour is in alarm, `no-product`. The shadow says how often.
5. Something that is stopped leaves the list; that its work is done by nobody is not raised yet.
6. A leftover is told with its command and stays until somebody runs it.
7. While the signals of today stay, one thing can be told by two of them, and a dead supervision by the notice of today too.
8. The step of the supervisor needs it to end its turn. The owner is told anyway.
9. If the timer dies and no watcher lives, nobody is told until one comes back. The limit of the unit and what starts it again
   belong to another change.
10. An agent could edit the configuration: the maximums of the code bound it, and `off` is seen in the listing only.

## D11. Risks

| Risk | Answer |
|---|---|
| Noise: the notices are ignored again | shadow with its measure; one signal; `repeat_min`; `together` |
| It adds load where there is little | one snapshot for all, no model, two limits of time |
| It breaks the protections of today | its own process, after them |
| `watch.py` is being divided by another change | one call and one name in two lists |

## D12. Alternatives left out

- **More signals.** Each covers one case and hides that the rest is not looked at.
- **A service of its own.** One more thing to watch.
- **Judging each row with a model.** It costs on every pass and gives one more claim.
- **Stopping what is in alarm.** Its one mistake destroys the work it was there to protect.
- **A written reason that extends a deadline.** It is how a hung task was approved again and again.

## D13. First part built: the sessions, and the rows the recovery reads

Built: `steps.py` (a module added to D3: D4's step and product, for every reader), `sources/__init__.py`,
`sources/sessions.py`, `rules.py`, `run.py` without memory, `output.py` and the command. Not built: the helpers and processes
sources. The calls from the timer, `watch.py` and `hook.py` and `together` came after (D14, D15). The command works whatever
`mode` says, because it only reads.

**Border.** Helpers and background processes are no rows of their own: the limits of background work (the change that bounds
it) cover them, and a second detector would tell of the same thing twice. Here they are only a wait of their session, or its
absence. `V-01` to `V-07`, `V-16`, `V-17` and `V-19` stay with that border.

The rows (format 1), a contract with `recover-hung-supervisor`: `supervisor-lock inventory --hung --json` gives the supervisors
in alarm for `quiet`, `no-product`, `approval`, `dead`, `vacant` or `no-watcher`; `--json --project DIR` gives every session of
one project, each with `alarm`. Fields in `inventory/output.py`. A machine that cannot be read gives exit 1 and no output, so
that nothing is taken for "nothing hung". `told` comes from the memory of the passes: empty while `mode` is `off` or `shadow`. A row that cannot be read is `unread`: it is in
the listing and in `--project`, said on the error output, and not in `--hung`.

Decided while building, where the text above did not say:

1. A turn ends with an answer that asks for no order, an error of the API or an interruption, unless a stop hook sent it on.
   Local commands, compaction summaries, side chains and the notice of what a dead process left behind open no turn.
2. A step counts when it ends, or when it was given while it has no result. A command repeated with another description is the
   same order. A product in the background counts when its notice arrives; a refused one, or one that never got its turn in
   the queue, is none. The total limit is counted inside the open turn only, since nothing is remembered between two looks.
3. `since` of an alarm is the moment its deadline passed. `repeats` adds to `quiet`, it is no reason of its own.
4. A session is `approval` with a pending order that ends at once (a read, an edit, a read-only command) and no process for
   it. A command that still runs keeps the turn open and is judged as quiet after its limit.
5. A wait is reported only when something of it is seen: a helper that stepped in the last 14 minutes, or `stalls.activity`
   saying running or queued. Either excuses for at most 120 minutes.
6. A paused project and a machine on standby are never `dead`, `vacant` or `no-watcher`: nothing is expected of them, and a
   paused one keeps its lock on purpose. A turn that is open and quiet is still in alarm, and nobody is told of it.
7. A supervisor that `asleep.py` says was ordered asleep is no row. Without that module nothing is asleep.
8. A list of commands and helpers that could not be read is `null`, never empty. A command is named by its program and first
   words: options and their values, assignments and what looks like a key are dropped.
9. The last step and the last product are looked for from the end, so that a turn with a thousand commands does not make
   every look read all of them.
10. `--hung` runs often on a busy machine, so it opens only the records of the sessions that hold a supervision, and looks
    for waits and background commands only for a row that is in alarm without them, then judges again. On a real machine
    with 11 supervisions and 60 sessions: 0.7 s of user processor time, of which 0.4 s is loading the command.
    With one row in alarm, on synthetic data at a load of 35 on 12 threads (user processor time of the whole command):
    0.46 s with nothing in alarm and a short turn; 0.51 s with the row in alarm and a turn of 300 orders; 2.2 s with one of 1500
    orders of 2 kB (1.4 s for that same turn in time). It was 11 s
    before three things: a command that names no test or build runner is not given to the classifier, the orders a turn
    waits in are read from the turn and not from a second scan of the transcript, and the main thread is not scanned to
    list the helpers. A turn of that size stays over the second.

### D14. The pass and its memory

`run.one_pass(maker='timer'|'watcher')`, also `supervisor-lock inventory --pass <maker>`, is one pass; `None` and nothing
written when `mode` is `off` or another pass keeps the lock for 5 s. `run.notice(<supervisor app session>)` gives the
`UNACCOUNTED` line due now, or `None`, and counts it as told. The timer makes its pass through `recovery/run.py`, and
`watch.py` and `hook.py` ask through `accounting.py`.

Decided while building:

1. The file is D7's. Beside it `inventory.seen` tells a memory that is gone from one
   that never was. `memory:lost` stays 240 min.
2. Limits: `pass_budget_s` 20, `source_budget_s` 8 to list, `thing_budget_s` 2 for each thing (an alarm signal, so only in the
   main thread; elsewhere the child process of the caller is the limit). What there was no time for keeps its row, and the
   longest unread are looked at first the next time.
3. A source that cannot list is a row `source:<name>`; a list of processes that cannot be read is `source:processes`, and
   every other row stays, stale. A row that cannot be read keeps its dates and is `unread` at the second pass.
4. An alarm keeps its first `since` while it lasts, whatever its reason becomes. The reasons without a deadline of their own
   (`dead`, `vacant`, `unread`, `source`, `memory`, unknown) are told from the second pass and age from the first.
5. Coming back: after more than `gap_min` without a complete pass, what was in time gets one quiet limit (`grace_until`).
6. In `shadow` each row and party is written down once. In `off` and `shadow` `notice` gives nothing.
7. The brief look of `--hung` is also the look of a pass: waits only for what is in alarm without them.
8. Not built of D6: the repeats of the supervisor by new row are by row (a new one is due at once and takes the others of
   that supervisor with it); `presence_min` and `backstop_min` change nothing yet, since no source reports them.

### D15. The line of a watcher, and `together`

1. Said once: `told` keeps the reason, so a change of reason is said again to the supervisor, not to the owner.
2. Not said twice: a session named by another signal of the watcher (a list of first words in `accounting.py`), in the same
   poll or in the wake journal within `repeat_min`, counts as told. A condition that already held when the watcher was armed
   and was never printed silences nothing.
3. A questions session is the mailbox of a lock or has its title. Only its open dialog excuses it.
4. `asleep` takes every session out of the rows, not only those that hold a supervision.
5. `together` lives in the memory (`together`, by kind), so the listing and `--hung`, which look afresh, show each row. "Those
   alive" are the rows of the kind not at rest, or in alarm. The supervisor reads only its own ids, with the count of all.
6. There is no way to answer an alarm (D12): it stops when the thing advances or ends.

## D16. What a watcher at rest costs

Measured on a real machine (29,162 app records, 4 GB, 12 threads), one wait over a copy of the state, steady passes only
(the first two left out), profiler on both runs, 15 s between passes:

| | CPU of one core | CPU per pass |
|---|---|---|
| Before | 51.3 % | 18 to 26 s |
| After | 17.1 % | 1.2 to 11 s |

Cause: for each question of the queue, each pass read every app record to translate one session id (2 s each), and listed
the folders again for each reader; the search for an archived questions session parsed all records. Now an id is translated
from the files it names, a folder is listed once per pass and that search reads only the head of each record.

The target of 5 % is not reached. Left, by weight: the conversation of a session where a question was asked is read again
whole while it grows (`late_answers._scan`, about a third); the review of background work and the search for results
nobody has seen, each minute; the one listing of the app folders per pass.

Installed, the live watchers of the same machine, load over 20: 27 to 65 % of a core each before (`ps`, nine of them), 18 to
32 %, mean 24 %, after (seven started after the install, 150 s window once warm).

Second pass, on the expensive polls: a conversation that grew is read from where the last look ended (it was half of the
remaining cost); a large folder of app records whose mtime did not move is not listed again within 60 s; a session with
nothing that time can make due, whose conversation is still, is reviewed every five minutes, and so is the search for
unshown results while it finds none (a delivery still settles for ten minutes before it is announced). Laboratory, same
method: 23.0 % before this pass, 10.1 % after.

The second pass did not show on the installed watchers: eight of them, 90 s window ten minutes after the install, load above
20, 20 to 48 % of a core each, mean 32 % (24 to 30 % at the earlier looks). The target of 8 % is not met there, and why
they differ from the laboratory is not established. A steady laboratory run over two other projects gave 8 % and 16 %, the
second dominated by the walk of the project's files for unshown results.
