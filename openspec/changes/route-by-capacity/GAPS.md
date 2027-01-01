# GAPS — route-by-capacity

> **Date:** 2027-01-01
> **Mode:** A (change-id, before the implementation)
> **Reviewer:** independent; did not write the spec

`CT` is `global/scripts/cloud-tests`, `HJ` is `global/scripts/heavy-job`. Where the evidence says «run», today's functions
were called in memory, with throwaway state, on entries shaped as the design describes them; no suite, heavy job or cloud run
was started. Everything else was read in the code.

| ID | Finding | Evidence | Class | Severity (blocker / important / minor) | Proposed change to the spec |
|----|---------|----------|-------|----------------------------------------|-----------------------------|
| G-01 | `settle` cannot bring back a run from here while the account is out of usage, which is one of the two cases the change is for (LR2, second scenario). A dead job or an unfulfilled reservation stays `sent` until the limit ends, and every new request of that code answers WAIT for it. When a limit window ends, the deadline of a run here is moved as if it were a cloud session. D3, D6, LR5 («the job is killed») and LR8 («the launcher dies») do not hold there. | CT:942 returns before any deadline is looked at; CT:797 and CT:949-954 extend by `dispatched`; CT:1829 gives WAIT. Run: with a limit in force and the deadline passed, the state stays `sent`; with a window that ended meanwhile, the deadline moves 64 min | FACT | blocker | D6: `settle` handles runs with `where: here` first, before the early return of the limit, and no limit rule touches them. Scenario in LR5 and LR8: the same with the account at its limit |
| G-02 | The list of exits that mean «the suite did not run» (D6, LR5) is lost in the usual commands, so a false red is recorded and «SHALL NOT be repeated in the cloud». `make` turns any inner failure into 2. The command of an `--affected` run turns any step failure into 1. A shell turns a child killed by a signal (out of memory) into 137, which is not «a death by signal» for the parent. Later requests answer REUSE with that red. | CT:1583-1598 (`failed=$((failed + 1))`, last test gives 0 or 1). Run: `make` with a missing command, with an inner exit 76 and with SIGKILL gives 2 in the three; the affected command gives 1 in the three; `bash -c` with a killed child gives 137. CT:1817-1828 reuses any exit not in 96-98 | FACT | blocker | D6: (a) `here-run` runs the affected steps itself and looks at the exit of each one; (b) 128 and above count as no result; (c) a red from here is reported but not reused: the next plain request of that code goes to the cloud. Scenarios: a step that does not exist in an affected run; a suite killed inside `make` |
| G-03 | The two halves of the change feed each other. A `--no-wait` try renews the CPU escape clock and may use the escape. The pump tries every 60 s and the clock stays valid 90 s, so after 20 min of saturated CPU a run that has the cloud as alternative starts here «by emergency», with nobody waiting, and it uses up the escape of the next real waiter. That is not «room» (LR3). | HJ:5455-5456 and HJ:5527 do not ask for a ticket; HJ:2421 (90 s); CT:2125 (60 s). Run: CPU at 99 %, empty queue: the first `--no-wait` try exits 75 and writes the clock; with the clock 21 min old the same try is admitted with `cpu_escape` | FACT | important | LR13 and D9: a job without a ticket neither renews nor uses the CPU and I/O escapes. Scenario: CPU saturated for longer than the escape time and only `--no-wait` tries: none starts |
| G-04 | A run that comes back «with its place» can expire at once: the queue limit of 3 h counts from `queued_at`. A run that waited 2 h 40 and then spent 30 min here without a result expires in the next pass and never reaches the cloud. | CT:977, CT:856. Run: a queued run with its old `queued_at` of 3 h 5 min ends `expired reason=queue` | FACT | important | D6: after an execution here, keep `created` (the place) and set `queued_at` to now, as `settle` does at CT:974. D3 (not admitted, seconds later) may keep both |
| G-05 | Newer code on the same branch is not considered. The common sequence is request, HERE, edit, commit, request again. The old run is `sent`, so it is not superseded; its result is already void, but it keeps the slot and blocks the new run in that checkout (D5). Then it returns to the queue ahead of the new one, and the cloud spends its turn on old code. | CT:1962-1964 supersedes only `queued` runs; CT:849-852 orders by `created`. Run: dispatch order `['old', 'new']` | FACT | important | New rule: a request of newer code of the same suite and branch stops the run here and marks it `superseded`. A run that returns when a newer one of its kind exists goes to `superseded`, not to the queue. One scenario for each |
| G-06 | The token is checked only at the start. At the end `here-run` may write over a run that is no longer its own: returned past its deadline, sent to the cloud meanwhile, or already `done` by a late cloud result of its first try. The design also needs the id of the job («its job has ended», `heavy-job stop`) and says that nobody has to record it. `stop` only sends a signal and returns, so the job may still be alive when the run is queued again. | `design.md` D2 (third and fourth points), D3, D6; CT:834 and CT:921-932 (any `sent` run takes a cloud result); HJ:7040-7049 | FACT | important | D3: the launcher (not admitted), `here-run` (start and end) and `settle` change the run only under the lock and only if the token is still theirs. `here-run` records its own job id and pid when it claims the run. Scenario: a run returned to the queue while its job goes on: the late result is dropped |
| G-07 | D1 says that processes started before the install «already treat `sent` as pending». They also settle and dispatch. Past the deadline an old `wait` marks the run `expired` if it has no `dispatched`; if it has it, it sends the run to the cloud and leaves `where: here` in it, and the new code would take that cloud run for a local one. | CT:957-975, CT:2158-2165 (`wait` settles in each turn). Run: without `dispatched`, `expired`; with it, `sent`, `where=here`, `session=sess-new`, one launch | FACT | important | D1: say which fields a run here has and which it must not have (`dispatched`, `session`), and define «runs here» as `where: here` without `session`. Test with a `settle` of the previous version |
| G-08 | A run started by the pump does not have the environment of who asked, but of whoever started the pump: another session, or a systemd unit that gets only PATH, HOME and a few prefixes. D8 says «the caller's environment». A suite that needs a virtual environment, a Docker context or a variable fails here for that reason, and the red is final. | CT:1889-1901 (names passed on), CT:1904-1922 (the child inherits the first requester's environment) | FACT | important | D8: the run keeps PATH, VIRTUAL_ENV and the names listed in a recipe key `here.env`, and the job uses them whoever launches it. Scenario: request with a PATH of its own, started later by the pump |
| G-09 | LR9 does not say what `request --cloud` does when the same code is running here at that moment. Today it would answer WAIT with the run here, which cannot give a cloud proof. | `spec.md` LR9 covers a stored result and a queued run only; CT:1829-1830. Run: `find_existing` gives `WAIT r1 session=None` for it | FACT | important | LR9: with a run here in flight, `--cloud` queues its own run with the same key and leaves the other alone. Scenario for it |
| G-10 | Hiding the suite behind `here-run` (D2) also hides it from the controls of `heavy-job` that read the command: the refusal of app builds, the kind, the weight of ML jobs and the pool. With `here.kind: lint` a whole suite goes to the light pool, without the CPU slots and rules. And LR14 promises what no code can tell: a load test is not recognised. | HJ:5795-5806 and HJ:5727 look at `args.cmd`. Run: `pool_for(here-run, 'lint')` gives `light`; `classify_command` gives nothing for `k6 run load.js` and for this repository's stress script, and `render` for `make video` | FACT | important | LR14: `cloud-tests` classifies the real `here` command (and each affected step) with the classifier of `heavy-job`, refuses app build, emulator and render, and takes kind and weight from it. Drop `here.kind`. Load tests: a rule for who writes the recipe, not a SHALL |
| G-11 | D2 says that neither the guard nor the cleanup needs an exception. It holds for the outer job only. If the suite calls `heavy-job run` inside with a command that the recipe declares as the same suite, the guard runs before the check of nested jobs, finds the run `sent` with the same tree and refuses it with 76; behind `make` that is a red (G-02). | HJ:6494-6495 (`cloud_guard` before `nested_job`); CT:2214-2227 | FACT | important | D2 and LR7: `here-run` exports a mark with its run, and `local-guard` lets pass what carries the mark of that same run. Scenario: a `here` command that wraps itself in `heavy-job` |
| G-12 | LR12 and D8 remove every `HEAVY_JOB_*` variable. Some are marks of a job, others say where the state is and how many slots there are. Without them the job goes to another state directory than the one just looked at, and the tests «with the real `heavy-job`» (VERIFY, LR2) would take slots of the real machine. | Marks: HJ:1558-1559, HJ:5788-5792, HJ:6974. Settings: HJ:575, HJ:611, HJ:6773; CT:206 | FACT | important | LR12: remove only the marks, by name (`ID`, `OWNER`, `STATE`, `KIND`, `SLOT`, `LIGHT_SLOT`, `LABEL`, `POOL`, `YIELD_FILE`), and keep the rest |
| G-13 | `job_vitals` «used as it is» can call light a job that is the cause. It follows child processes only, so a suite that runs in containers reads as almost idle. Without a recent sample it measures one second, and a pause between two tests reads as 0. Both open the escape that LR13 wants shut. | HJ:4048-4070 (by parent pid), HJ:4160-4162 (1 s sample); CT:1288 exists because processes inside a container do not hang from their client | FACT | important | D9: a job with a container client in its tree counts as busy, and so does one read for less than 30 s (`VITALS_KEEP_S`). Two scenarios in LR13 |
| G-14 | LR13 speaks of «the jobs that hold slots» and of «any job in a slot» with 0. Today a `hold` (an emulator) and the light jobs do not count, on purpose: an emulator never ends and would keep the escape shut for ever. Read literally, the change brings that back, and F8 («any `run` job») is not exact either. Also, the reading is a percentage of one core and the threshold one of the machine. | HJ:2686-2700 (the docstring gives the reason); HJ:4177 (`100 * delta / clk / window`) | FACT | important | LR13: «the gated `run` jobs, those counted today». Say that the sum is divided by the number of threads. Scenario: an emulator held and nothing else: the escape opens |
| G-15 | With the cloud unable to launch and room here, the request still ends with `LAUNCH_FAILED`, exit 5 and «run it locally with heavy-job»: the machine is asked to wait for a person. LR2 covers only what «would end as QUEUED», and the «launch backoff» it names never starts from the request itself. | CT:898-899 (raised before CT:903 sets the backoff), CT:1979-1983 (nothing is recorded) | FACT | important | LR2: a request whose launch fails is tried here too, and only without room does it end as LAUNCH_FAILED. Scenario for it |
| G-16 | A red from here does not say what failed. The summary is the last line of the output, which with `make` is `make: *** [...] Error`, and there are no per-test lines. The session would run the suite again to see it. | `design.md`, «Settled without a source»; LR5 asks for the exit only; CT:2316 (`--tests` reads the results branch). The output is in the log of the detached job, which the spec never names | FACT | important | LR5: the result keeps the path of the log, and the line of a red prints it. Scenario: after a red, the line has a path that exists and contains the failure |
| G-17 | The change alone moves no suite. Every recipe lacks `here`, adding it to any project is excluded, and the request that waits for that reason says nothing. The owner asked that this machine goes on when it has resources; VERIFY leaves that proof for later. | `proposal.md`, Scope («Excluded») and Impact («see no difference»); LR1 first scenario; this repository's `.claude/cloud-tests.json` has no `here` | FACT | important | Add `here` to this repository's own recipe as the first real user (`affected.here`, once its steps are seen to be safe on a developer's machine), and make the proof of 7.5 with it. LR1: a QUEUED suite without `here`, with room in the machine, says so in one line |
| G-18 | The cheap look of D4 (a free slot and an empty queue) does not see memory, settle time, CPU, I/O or disk. While one of them blocks, each pass creates a detached job, its directory and its systemd unit for nothing, which is what D4 wants to avoid. | HJ:4308 already publishes `admission.admitted` and its reason, with every rule; HJ:6916-6931 writes the directory of each try, kept for days | FACT | minor | D4: read `admission.admitted` of `heavy-job status --json`, and nothing else |
| G-19 | «Skip rows with `where: here`» (D7, LR9) misses the results noted by hand, which are `local` without `where`, so `--cloud` would reuse them. In this repository the one reader that asks for a cloud proof takes a run by its id and already demands `done`; no search of «the newest row» was found. Three texts would say «in the cloud» about a run here. | CT:2355-2374; `global/scripts/actions-launch`:419; CT:1328, CT:2225; `lib/supervisor/waits.py`:762 | FACT | minor | LR9: a cloud proof is `state: done`; `--cloud` ignores every `local`. Drop the last sentence of LR9, or name the reader it is for. Add the three texts to task 4.2 |
| G-20 | Over-built: the mode `first` (a second order of steps inside `enqueue`, its own scenario, never chosen by `auto`, and against the vote «cloud first»), and the keys `here.kind`, `here.weight` and `here.note`. | `design.md` D5, D10 and «Decisions»; the goal is met with `when-queued` | INFERENCE | minor | Leave `first` and those keys out of this change |
| G-21 | A suite that writes a file git does not ignore (a report, a snapshot) changes the tree by itself: every run here is void, and then the cloud runs it. That is slower than today, every time, and the reason would say «the code changed». | CT:1116-1127 counts untracked files; D6 compares before and after | INFERENCE | minor | LR5: the reason names the first changed paths. Scenario: the suite itself writes an untracked file |
| G-22 | The spec does not say that the tree of the checkout is read outside the lock. `here_candidate` includes it, and D5 places it next to `settle` and `dispatch`, which run under the lock (F6). It may take up to 120 s and blocks every `wait` of the project. | CT:1126 (`timeout=120`); CT:1956-1990 (`enqueue` under the lock); D5 | INFERENCE | minor | D3: mode, recipe and machine first; then the tree, outside the lock; then the reservation, under it |

## What was checked and holds

F1, F2, F3, F4, F5, F6, F7 and F10 agree with the code. F8 does with the correction of G-14. F9 was seen in the recipe of this
repository only. A run without `session` does
not make the runner busy; the outer `here-run` is not taken for the suite (`same_suite` gives False), and with kind `test` it goes to
the CPU pool.

Not checked by running it: G-11 (read in the code only) and the real time that an immediate admission takes.

## Resolution (before any code)

All 22 were accepted. «Changed» means that the solution differs from the proposed one.

| ID | Where it is settled |
|----|---------------------|
| G-01 | D6, LR5 and LR8: `settle` handles the runs here first; scenarios with the account at its limit |
| G-02 | D6, LR5, LR15: each step looked at, 128 and above is no result, a red is not reused |
| G-03 | D9, LR18 |
| G-04 | D6, LR5 |
| G-05 | LR16 |
| G-06 | D3, LR8 |
| G-07 | D1, LR6 |
| G-08 | D8, LR12. Changed: a fixed list of names instead of a recipe key, which would write unchecked values in the ledger |
| G-09 | D7, LR9 |
| G-10 | D2, LR14 |
| G-11 | D2, LR7 |
| G-12 | D8, LR12 |
| G-13 | D9, LR17. Changed: the escape takes its own sample of at least 10 s between two polls, so 30 s are not needed |
| G-14 | D9, LR13 |
| G-15 | D5, LR2 |
| G-16 | LR15 |
| G-17 | `proposal.md`, LR1, task 7.5 |
| G-18 | D4, LR4 |
| G-19 | D7, LR9, task 4.2 |
| G-20 | D11 |
| G-21 | D6, LR5 |
| G-22 | D3, LR8 |

Second pass, on LR19 to LR22:

| ID | Gap | Resolved in |
|----|-----|-------------|
| G-23 | Two runners push to the results branch at the same time | the brief already retries after a rebase (D12); seen with four at once |
| G-24 | A launch that fails would expire a run that another runner can take | LR19, «Another one cannot be launched» |
| G-25 | `sweep` would archive a runner that is free but useful, or keep three idle ones for ever | LR19, «Nobody needs the second one any more» |
| G-26 | A session that waits would lose its run as `outdated` | LR20, «Somebody waits for it»; entries without the mark are not judged |
| G-27 | Slots above the count would be invisible to `status` and to the guards | D14: real slots for every reader |
| G-28 | A container job looks quiet because its work hangs from another process | LR21, «A job in a container» |

Third pass, on LR26, found when the change was installed on a machine with a queue:

| ID | Gap | Resolved in |
|----|-----|-------------|
| G-29 | A job that waits does not know of the version installed meanwhile | LR26 |
| G-30 | The environment of a detached job is taken off the disk when it starts: a second start would find none | LR26, «A detached job» |
| G-31 | The installer replaces the files one by one, and a rollback may bring a program that knows nothing of this | LR26, «A version that cannot go on» |
| G-32 | `exec` shows the environment of a detached job in `/proc`, with the mark of the job that asked for it: the end of that one stops it | LR26, «The job that asked for a detached one ends» |
| G-33 | A signal between the start of the new program and its handlers ends the job without a record | LR26, «A stop while it loads» |
| G-34 | The program that is loaded is not the one that was tried, or does not take an option of the job | LR26, «A version that changes while it is tried» |
| G-35 | With a third slot no job fills the pool, so nobody gives a slot back any more | LR27 |
| G-36 | A slot given back to somebody who waits for memory only hides the real weight of the job | LR27, «Who waits lacks memory» |
| G-37 | A job that saves files and says nothing reads as `stalled`, and somebody may stop it | LR29 |
| G-38 | The guard of the suite compares numbers: a lost test and one more cancel out | D20 |
| G-39 | With no slot free, who waits for memory says only that it needs a slot, and the long job gives one back for nothing | LR27, «Who waits lacks memory» |
| G-40 | The slots of a quiet job do not count: giving them back makes no room | LR27, «Slots that make no room» |
| G-41 | A job that wrote once and hung is never `stalled` for who looks every quarter of an hour | LR29, «Nothing at all» |
| G-42 | A file of tests that leaves half way with exit code 0 reads as `ok` in its line; one that hangs does not say in which test | D20; the guard was already red |
| G-43 | A step of the example depends on a process of a test that runs next to it | the example starts its own |
| G-44 | Somebody who did not write it, running cases: files without a single test ended green in parts, and red in series | the guard; `CS-CHOSEN-FILES-IN-PARTS` |
| G-45 | Seen red once in the cloud: a test compared the ticket of a waiter before its first look had completed it | `test_heavy_job_reload`, `queued` waits for it |

Seen while this was done and left for another change, one line each:

- `cloud-tests wait` on a run that another one replaced goes on until its limit: it should end at once and name the new one.
- A request in the queue cannot be withdrawn, and a run already sent cannot be stopped.
- Nobody counts the tests launched by hand: one session had four test processes alive at once outside the queue.
- The command of a request is not tried when it is queued: one that cannot start is known after its turn.
- In parts, each file has a home of its own: a test that looks for a piece installed on the machine is skipped there. The last line counts it.
- `behavior_check run` in parts has no time limit, as it had none in series; stopped by its number, it leaves the part that was running.
- A `SkipTest` raised in `setUpClass` is red for the guard. No test does it today.
- A child of a test past its time that ignores the first signal stays alive.
- A few tests have limits of 1 to 2.5 s and fail on a busy machine.
- The jobs that work in a container count with the whole weight, because their threads are not seen from outside.
- `heavy-job status` takes about five seconds, and says there is no free place while the first one in the queue is being looked at.

Gaps pending (mejora + apply): 0
