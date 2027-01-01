# Design — route-by-capacity

## Evidence map

FACT: read in the code or measured. INFERENCE: follows from facts.

- **F1 (FACT)** `dispatch` sends nothing while `runner_busy` or `data['limit']`; `enqueue` then prints QUEUED. No function of
  `cloud-tests` reads the load or the slots of the machine to decide where a suite runs.
- **F2 (FACT)** `runner_busy` allows one `sent` run per runner session.
- **F3 (FACT)** `cmd_wait` ends with 0 when no target is `sent` or `queued` and none is expired, mismatched or superseded: a
  state it does not know reads as green. A `wait` already running keeps the code it started with.
- **F4 (FACT)** `local-guard` and `stop_redundant` refuse and kill a local job whose command and tree match a run that is
  queued or sent (`blocking`, `same_suite`).
- **F5 (FACT)** `heavy-job run --no-wait` never takes a ticket: with somebody queued it exits 75 (`turn_split` without a
  ticket puts every waiter ahead). `run --detach` survives the session; `exit.json` holds its code.
- **F6 (FACT)** `settle` and `dispatch` run under the ledger lock.
- **F7 (FACT)** `worktree_tree` gives the tree a run in a checkout sees, with uncommitted and untracked files.
- **F8 (FACT)** `gated_run_holds_slot` is true for any `run` job that the I/O rule gates, whatever it uses. A `hold` (an
  emulator) and the light jobs do not count, on purpose.
- **F9 (FACT, seen in this repository's recipe)** The `command` of a suite begins with the cloud setup, which must not run on a
  developer's machine.
- **F10 (FACT)** `affected_problem` rejects unknown keys of `affected`: an older `cloud-tests` reads a recipe with
  `affected.here` as broken and asks for the full suite.
- **F11 (FACT)** `settle` returns before it looks at any deadline while the account is out of usage.
- **F12 (FACT, run)** `make` turns a missing command, an inner exit 76 and a SIGKILL into 2; the command of an affected run
  turns the three into 1; a shell turns a killed child into 137.
- **F13 (FACT, run)** A `--no-wait` try renews the clocks of the CPU and I/O escapes, and may start through them.
- **F14 (FACT)** The id of a detached job is its `HEAVY_JOB_ID`, and its output is the file `log` of its directory.
- **F15 (INFERENCE)** A session may edit its checkout while the suite runs, because with the cloud it always could.

## Reuse

| Piece | Domain or common | Where it was searched and what was found | Decision |
|---|---|---|---|
| Which suites may run here, and when a green counts | Domain | — | own |
| Choosing between here and remote | Common | Buck2 hybrid executor: local if the command fits in the free capacity, else remote, per action flags. Bazel dynamic execution: both at once, the first wins. Neither is a library for a shell runner | the idea of Buck2, own code. Running twice is rejected: it spends both places |
| Admission by measured resources, detached jobs, process cleanup | Common | `heavy-job`, in this repository | used as it is |
| Deduplication, ledger, pump | Common | `cloud-tests`, in this repository | extended |
| CPU of a process tree | Common | `tree_pids` and `tree_totals` of `heavy-job` | used as they are, with a longer sample than `job_vitals` |

Idea taken from https://github.com/facebook/buck2 (Apache-2.0 or MIT), file
`app/buck2_execute_impl/src/executors/hybrid.rs`: a command goes to the local side only when its weight fits now. No code is
copied, so no notice is needed.

## Decisions

Voted by a panel of three, 3-0 each: cloud first and here when it would queue; `request` launches it itself; an explicit key
per suite. The independent review (`GAPS.md`) changed D1 to D9 before any code was written.

### D1 — A run here is a `sent` run with `where: here` and no `session`
No new state. Processes that started before the install, `wait` above all, already treat `sent` as pending (F3); a new state
would read as green in them. Readers outside (`stalls`, `waits`, `revive_pumps`) also work unchanged. Without `session` it never
makes the runner busy (F2). The finished run is `local` with `where: here`, as a recorded local run.

Those old processes also settle. With `dispatched`, a run past its deadline goes back to the queue in them, and may go out to
the cloud with `where: here` still in it; without it they would expire it. So a run here has `dispatched`, and «runs here» means
`where: here` **and** no `session`.

Apart from that, `cmd_wait` changes its test: it ends only when every target is in a final state it knows, and with 0 only when
all are `done` or `local`.

### D2 — The job that heavy-job runs is `cloud-tests here-run RUN TOKEN`
A hidden command that runs the suite and writes the result. Its command line does not match the suite, so neither the guard nor
the cleanup takes the outer job for a redundant copy (F4); the tree is compared right before and right after; the result is in
the ledger the moment it ends. Two things follow from hiding the command:
- `heavy-job` cannot judge it, so `cloud-tests` does, with the same classifier, and passes the kind (LR14). The weight follows
  from the kind. What the classifier does not know goes as `test`. It cannot recognise a load test: that is a rule for who
  writes the recipe.
- `here-run` exports `CLOUD_TESTS_HERE_RUN=<run>`, and `local-guard` lets pass what carries the mark of that same run (LR7).

### D3 — Reservation with a token
1. Without the lock: the setting, the run's `here`, what `heavy-job` says of the machine, and the tree of the checkout (it may
   take seconds).
2. Under the lock: still `queued` and nobody else here in that checkout → `sent`, `where: here`, a random `token`, `dispatched`, a
   short deadline (HERE_START_S, 90 s).
3. Without the lock: `heavy-job run --detach --no-wait`. `here-run` takes the lock, checks the token, writes its job id, the path
   of the log, `started` and the real deadline, and begins.

Whoever changes the run afterwards (launcher, `here-run` at its end, `settle`) does it under the lock and only with the same
token. The launcher watches for the start or the end of the job. Not admitted: back to `queued` with the same `created` and
`queued_at`, and it may be tried again later.

### D4 — What is room
`heavy-job` decides, with `--no-wait`: slots, queue, memory, pressure and disk. `cloud-tests` copies none of those rules. Before it
launches anything it reads `admission` of `heavy-job status --json`, the same verdict with its reason, so that a pass without
room creates no job and the line of the run can say why it waits. Never behind somebody: with a queue there is no room, and the
run keeps its turn in the cloud.

### D5 — When it is tried
After `dispatch`, for a run that the cloud did not take, whatever the reason (runner busy, account out of usage, launch backoff,
a launch that failed): in `request`, and in each pass of the pump for the oldest candidate. A candidate has a valid `here`, is not
a build, is not forced to the cloud and has not been given back before. `wait` and `poll` do not launch: they run in many copies.

`enqueue` checks `here` once, with the recipe of the commit, and keeps the checked command, its limits, the checkout and the
environment in the run, so that the pump needs nothing else. A launch that fails keeps the run only while it is tried here; if it
does not start, nothing is recorded and the answer is LAUNCH_FAILED as today.

### D6 — What counts as a result
`here-run` records a result only when the command ended by itself and the tree after it is the tree of the run. Exit 0 is green.
Any other code is red, except 75, 76, 77, 79, 80, 96, 97, 98, 126, 127 and everything from 128: the suite did not run, or not
whole. It runs the steps of an affected run itself, one after another, and looks at the exit of each one, because the joined
command hides them (F12). Past the time limit it stops its process group, and an alarm ends `here-run` itself if it hangs.

`make` hides the same under its own 2, and nothing can tell it from a red. So a red from here is told at once, with its log, but
it is not reused: the next request of that code goes to the cloud (LR15).

Without a result the run returns to the queue: same `created` (its place), `queued_at` now (or the three hours of the queue could
expire it on the spot), `here_returned: <reason>`, and it is not tried here again. If a newer run of its kind exists, it is
superseded instead (LR16).

`settle` does this first, before the early return of the limit (F11), and no rule about limits touches a run here. It knows that
`here-run` died because it holds a file lock while it lives: no pid is compared, so it also holds from another pid namespace.

### D7 — Publishing
The green of a run here says that the tests passed on a developer's machine, with its ignored files and its versions. It avoids
repeating the suite in daily work, and it is not a proof to publish or build: that is `state: done`. `request --cloud` ignores every
`local` result and the runs here, keeps its run for the cloud, and turns a queued run of the same code into a cloud one.

### D8 — The environment
The run keeps the names of a fixed list from who asked (`PATH`, the active virtual environment, the Docker context, the session and
a few more), and the job has exactly those, whoever launches it. A list in the recipe was rejected: it would write values nobody
checked, perhaps secrets, in the ledger. The marks of another heavy job are removed by name; its settings stay.

### D9 — The CPU escape
After `admission_cpu_escape_after_min` above the limit, one waiting job starts if the gated jobs in slots use, together, less than
`admission_cpu_escape_jobs_max_pct` (25) of the machine's CPU (ticks of their process trees between two polls at least 10 s apart,
divided by the number of threads). They are not what saturates it, so waiting for them frees nothing. What cannot be read well
counts as busy, as today. The clock starts again after each start: one job each 20 minutes at most. A job without a ticket takes
no part in either escape (F13).

### D10 — Recipe

```json
{"suites": {"unit": {"command": "bash cloud/setup.sh && make unit", "local_commands": ["make unit"],
                     "here": {"command": "make unit", "timeout_min": 10, "need_memory": 15}}},
 "affected": {"here": true}}
```

`need_memory` is a percentage of the RAM. The command has to be one the recipe already declares as the same suite, so that «the
same suite» keeps one definition. This repository is the first user, with `affected.here`.

### D11 — Left out
A mode that tries this machine before a free cloud (the panel voted cloud first, and a free runner starts in about a minute), and
the keys `kind`, `weight` and `note`. Each can be added without changing what is stored.

## Risks

| Risk | Answer |
|---|---|
| A green that is not one | D6, D7; the tree before and after; an unknown state is not green |
| A red that is only a missing tool | told with its log, never reused (D6) |
| The suite runs twice | token (D3) |
| The ledger locked while something starts | the tree and the launch are outside the lock (D3) |
| This machine fills up | only free slots, no queue, `heavy-job`'s rules, smaller machines off |
| A suite that is not isolated breaks a shared service | explicit key, never by default |
| The session edits meanwhile | the output says so; the result is dropped, the reason names the files, and the cloud runs it |
| A file that git ignores differs from the cloud | known limit, stated in the text: a green from here is local evidence |
| An older copy reads `affected.here` | it runs the full suite, nothing is lost; install before adding the key |

## Settled without a source

`HERE_START_S` 90, the 25 % and the 10 s of D9, one execution per run, one try per pass, the fixed list of D8, and the last line of
the output that is not from `make` as the summary. All are constants or settings that can be changed without touching data.

## D12 — Several runners per project (LR19)

`data['runner']` stays what it was: the runner used last. `data['runners']` holds the others that are still usable. A runner is busy while
a `sent` run carries its session. `dispatch` takes the queue head and looks for a usable runner without a run, the last used first; with
none, it launches one if fewer than `runners_max` are busy. It sends one run per pass, as before: a launch can take two minutes and the
ledger is locked meanwhile. A runner that refuses the run or lets a deadline pass is `dead` and leaves the list for `retired`.

A failed launch used to expire the head of the queue, because nothing else could run it. With another runner at work the run stays
queued: that runner will take it. The launch backoff applies to launches only, never to a runner that exists.

An older copy of the script reads `runner` only: it sees one runner and behaves as before. The results are collected for every `sent`
run, whoever runs it, and the brief already tells a runner to fetch, rebase and retry when another one pushed first.

Why 3: the replay gives 0.7 minutes of mean wait, and the fourth would save less than that. The usage of the account does not grow
with the number of runners, since the runs are the same; it is spent sooner.

## D13 — What nobody needs (LR20)

`settle` already supersedes nothing when a run comes back: while it was `sent`, a newer request did not touch it, and it returns with its
original `created`, so it goes first. It now gives way with the rule of `leave_here`. For the rest, `wait` holds a shared lock on
`<state>/waits/<run>.lock`; who wants to expire a run asks for the exclusive one. Entries made before this version carry no mark and are
never judged. The remote is asked once, for the head of the queue, just before sending it.

## D14 — Quiet jobs (LR21 to LR23, LR25)

The pool gets real slots (`count + quiet_extra_slots` lock files), so every reader that walks the slots sees every job. The count becomes a
budget: the sum of the weights of the jobs that are not quiet. Who enters keeps to those places; who reads the slots walks every lock
file there is, because lowering a setting stops nobody.

The use is measured as in D9, per job instead of together, with the same rule for what cannot be measured. On a full machine that is not
enough: a job without its turn uses as little as an idle one. So the time its threads waited for a processor is added (second field of
`/proc/<pid>/task/<tid>/schedstat`, thread by thread, since those of a thread that ended go away with it). `cpu.pressure` of the job's own
cgroup remembers what ended between two looks, but it only completes the other: it counts one wait where many threads wait, and the kernel
averages it over the processors a thread went through (a loop that used 62 % of a thread and waited 38 % read 16 %). So with several
short processes at once the wait may still be read short. Without that cgroup (no `systemd`, or `scope` false) what the short ones waited
is nowhere, and the job counts.

A quiet job that starts to work is not stopped: nobody else enters until the budget allows it, and the memory, I/O and CPU rules bound the
rest. A `--no-wait` try has no time to measure: it uses the last measurement that a waiter or `status` wrote, if it is less than a minute
old, and otherwise nobody is quiet.

The vitals of `status` have the same blind spot, so they look for the same container client. The supervision knows three verdicts and takes
any other for `unknown`; that one is used, and the reason goes in a field of its own (LR25).

## D15 — A reserved first one enters with what there is (LR24)

A reserved waiter is never passed, so a slot that is not enough for it stays empty until the long jobs beside it end. Passing it again
would undo the reservation; running with fewer slots is something a job already does after a demotion. So it enters as a demoted one: the
same mark, the same event in the ledger (with `partial`), no second reduction. The ten minutes give the other slots a chance first.

The clock belongs to the waiting loop, as the one of an unmet memory need. It adds the time between two looks in a row that would have
let it in, so the time in which another rule says no is not in it, save the pause after another start: it ends by itself, and a stream
of short jobs would begin another for ever. For the same reason no short job enters while a reserved first one waits for it. Two looks in a row without a free slot start it again; one does not,
because whoever reads the slots takes the lock of a free one for an instant. The simulator of the policy has it too.

## D16 — A waiter goes on with what is installed (LR26)

The first version of this change was installed with three jobs in the queue, and none of them knew: a job decides its own turn, with the
code it loaded when it arrived. Reading one more value on every poll (LR1) only moves the problem to the next one, so the process loads the
whole program again. `exec` keeps the pid and the open lock of the ticket, which is what the other waiters look at, so for them nothing
happens. What is not on disk travels in one variable of the environment that the new program takes out at once: the clocks, and which ticket
is its own.

The danger is to lose a job that has waited for an hour. So the waiter first asks the installed program, in another process, whether it takes
this handover: one that is half installed, broken, or older than this rule (a rollback) gives no such answer, and the waiter goes on as it
was. The trial reads the command line of the job too, because an option may be gone, and the files are looked at once more after it. It asks
again after five minutes, or when the files change. A job of before this rule cannot learn it: it ends its wait as it began.

Three things of the same process change with `exec` and had to be put back. `/proc` shows the environment of the last start, and the end of a
job stops what carries its mark there, so a detached job goes on without the mark of the job that asked for it, as it began. The handlers
of the signals are gone until the new program sets its own, so the signals wait meanwhile. And for a millisecond the process has no command
line, so who asks whether a detached job is alive looks twice before it says no.

Discarded: a process of the machine that decides all the turns. It would know every change at once, but it is one more thing that can stop,
and today a queue has no owner that can die.

## D17 — The slots that others wait for (LR27)

With two slots, a job of weight 2 filled the pool, and that was the condition to give one back after half an hour. With a third slot the
condition never holds: the job keeps two of three for hours while others wait. What matters is that somebody waits for a slot, and the
ticket of a waiter already says it (`reason`). A waiter that lacks memory or finds the processor full would not enter with one more, and
the job would only look smaller than it is, so it keeps them. The ticket is not enough to know it: with no slot free, a waiter never gets as
far as asking for memory. So the long job asks the same rules that admit everybody, with its own slots taken as free, and gives them back
only when somebody starts with them.

## D18 — The machine of a result (LR28)

The same suite took from 31 to 37 minutes, and nothing in the result said why. Two figures tell the cases apart: a processor that is idle
half of the time (the tests wait for something, so more of them fit at a time) and one that the host shares (nothing to correct here). They
come from `/proc/stat` before and after the command, for the whole machine, which in the cloud is only for the run.

## D19 — What a job writes (LR29)

`stalled` came from two signs, processor and output, and a job that saves pictures gives neither: it waits for a browser and prints at the
end. The kernel already counts what each process sends to disk and adds the finished children to who waited for them, so it costs one small
file per process and nobody walks folders. `write_bytes` and not `wchar`: the second also counts pipes and terminals, where a job that only
talks to itself would look alive. Less than 1 MiB is not proof of work (a browser left open touches its profile), and that is why it says
`unknown` and not `progressing`. The figure is a running total, so unlike the processor sample it does not age: a job that wrote once and
hung is `stalled` also for who looks every quarter of an hour.

## D20 — The list of tests, not only their number

The guard of the full suite compared two numbers, so a lost test and a new one that ran twice would cancel out. It compares names now, and
says which ones are missing. The mark it prints lets two runs be compared without carrying seven thousand names.
