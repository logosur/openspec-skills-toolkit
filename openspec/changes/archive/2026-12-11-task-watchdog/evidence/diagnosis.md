# Diagnosis — why supervisors and their sessions stopped noticing hung work

Measured on one machine on 2026-12-05, between 13:46 and 14:02, plus a reading of the toolkit source at
`origin/develop` (`9d433ae`). Projects, sessions and jobs are anonymised: «project A» is the project that held the
machine's build-and-test slots; «a child session» is a worker session of a supervised project.

Labels: **FACT** measured or read in the code; **INFERENCE** follows from facts; **HYPOTHESIS** to be settled by a
task; **UNKNOWN** nobody has observed it.

## M1 — The machine queue was blocked by one project for more than 12 hours

| # | Statement | Label | How it was read |
|---|---|---|---|
| M1.1 | The measured machine has 2 slots in the build-and-test pool (the toolkit default is 4; the machine's override sets 2) and 3 in the light pool | FACT | `heavy-job status` |
| M1.2 | Both slots were held by one detached `ml` job of weight 2 from project A, a voice-generation job: 64 of 221 items done after 1 h 53 min, about 4.5 h left at that pace | FACT | `heavy-job status`, the job's log |
| M1.3 | Before it, another `ml` job of weight 2 from project A held both slots from 01:35 to 11:53 | FACT | supervision audit at 13:46 |
| M1.4 | The current job was requested at 09:02 and admitted at 11:53; the oldest job still waiting had been queued at about 09:20 | FACT | detached job id and `started` in `heavy-job status --json`; the queue's «esperando desde» |
| M1.5 | So first-come-first-served handed the slots to project A again: its second job had arrived before every other waiter. The monopoly happened **without** any violation of arrival order | INFERENCE from M1.3–M1.4 | |
| M1.6 | Behind it, 9 jobs of 5 projects waited, the oldest 4 h 28 min at 13:46 and 4 h 40 min at 14:00 (integration gates, e2e, a release, tests, a second ML job) | FACT | `heavy-job status` twice |
| M1.7 | The holding job was not hung: its process tree used about 200 % CPU over a 5 s sample, its child held 3.8 GiB RSS and its log had been written one minute before | FACT | `/proc/<pid>/stat` of every process of the tree, 5 s apart; log mtime |
| M1.8 | Its weight 2 is honest for memory: 3.8 GiB RSS is above the admission threshold of 2.5 GiB per weight | FACT + INFERENCE | M1.7 and `heavy-job status` («umbral de memoria 2.5 GiB disponibles por peso») |
| M1.9 | Memory was tight: about 15 GiB RAM, 3.2–3.8 GiB available, 13–14 GiB of swap in use | FACT | `heavy-job status` |
| M1.10 | Whether the voice-generation job can stop at an item boundary and continue later without losing work | UNKNOWN | not read; project code is out of scope |

Consequence for the design (INFERENCE): a fairness rule that keeps arrival order cannot act on *who goes next*. It can
only act on *how long one project keeps every slot* (D9 of `design.md`).

## M2 — The detector existed, the reaction was passive by construction

| # | Statement | Label | Evidence |
|---|---|---|---|
| M2.1 | `machine_queue.heavy_events` emits `QUEUED` for a job of the project waiting more than 20 min and `SLOTHELD` for a job of the project holding a slot more than 60 min while others wait | FACT | `global/scripts/lib/supervisor/machine_queue.py` |
| M2.2 | Both are re-announced at most every 120 min (`queued_reannounce_min`, `slotheld_reannounce_min`) | FACT | same file, `global/config/supervision.json` |
| M2.3 | The skill's remedy for both is: say «queued, position N», check that the holder advances, do what does not depend on it, never touch another project | FACT | `reference/vigilancia.md`, signal table, row `QUEUED`, `SLOTHELD` |
| M2.4 | No code asks anything of a supervisor after `QUEUED` or `SLOTHELD`: no decision is recorded, the Stop hook does not look at the queue | FACT | `hook.py` Stop chain (`developer_block` … `report_block`) has no queue entry |
| M2.5 | `ALLIDLE` is suppressed while a job of the project holds a slot **or waits in the queue**, and a suppressed report is not recorded | FACT | `watch.all_idle` passes `heavy_job_busy(project) or project_queued()`; spec `supervisor-wake-economy` |
| M2.6 | So a supervisor whose only work is a queued job sleeps until the next `QUEUED` re-announce, two hours later, and nothing pushes it to look for another way out | INFERENCE from M2.2–M2.5 | |
| M2.7 | Announcements had reached every affected supervisor recently | FACT | supervision audit at 13:46 |

## M3 — Liveness read from the wrong process

| # | Statement | Label | Evidence |
|---|---|---|---|
| M3.1 | A supervisor wrote that the other project's job was «almost not using CPU»: it read the parent process (0.1 %), not the tree (327 % at 13:46) | FACT | supervision audit |
| M3.2 | At 14:02 the same job's parent (`node`, 45 MiB) used 0 % CPU while its child (`python`, 3.8 GiB) used about 200 % | FACT | M1.7 sample |
| M3.3 | The skill's own example of a status report proves liveness with `ps -p <pid>` («alive, 41 min»), a check of one process | FACT | `reference/vigilancia.md`, «Parte», example |
| M3.4 | `machine_queue.heavy_job_items` marks a holder dead only when its parent pid is gone (`census.pid_alive`); nothing measures progress | FACT | `machine_queue.py` |

## M4 — Waits inside sessions that nobody watches

Census of Bash-tool commands alive for more than 20 min under the CLI process of each session (57 live sessions).

| # | Statement | Label | Evidence |
|---|---|---|---|
| M4.1 | A Bash-tool command is visible in `/proc/<pid>/cmdline` as `bash -c source <snapshot> … && eval '<command>'`, a descendant of the session's CLI process | FACT | `ps` on the machine |
| M4.2 | A child session had two `until … do sleep …; done` loops, alive 212 and 204 min, waiting for a job that had ended with code 143 more than 3 h before | FACT | audit census |
| M4.3 | One loop used `pgrep -f "<pattern>"` to wait for the absence of a process; the pattern is part of the loop's own command line, so `pgrep` always finds the loop's shell and the loop can never end | FACT | audit census |
| M4.4 | The other waited for `grep -qE "passed|failed|error"` in an output file that ends with `FAILED …` lines in capitals: the pattern never matches | FACT | audit census |
| M4.5 | The tests had failed at 10:34; the child session did not learn it | FACT | audit census |
| M4.6 | A session ran a 297 min wait under `timeout 432000` (5 days) for a file to appear in the developer's download folder, with no question presented to him | FACT | audit census |
| M4.7 | `heavy-job wait <id>` ran 255, 126, 111, 86 and 44 min on jobs still queued; `cloud-tests wait --timeout 28800` (8 h) ran 108 and 86 min; one `cloud-tests build-wait --timeout-min 360` | FACT | audit census |
| M4.8 | `heavy-job wait` waits without limit by default (`--timeout` defaults to 0); `cloud-tests wait` defaults to 3600 s | FACT | `global/scripts/heavy-job` parser, `global/scripts/cloud-tests` parser |
| M4.9 | The harness's own guidance for «tell me when X is ready» is a background Bash `until grep -q …; do sleep …; done` with no bound | FACT | the `Monitor` tool description |
| M4.10 | A foreground Bash command is bounded by the tool (at most 600 000 ms) and a `Monitor` by its `timeout_ms` (at most 30 min); only `run_in_background` Bash, and the app terminal, can run without end | FACT | the `Bash` and `Monitor` tool descriptions |
| M4.11 | `closable.background_work` treats any Bash-tool command or `heavy-job` under a session's CLI process as «still working»: the session is listed `WORKING`, never `CLOSABLE`, and nothing else names it | FACT | `closable.py` |
| M4.12 | `NOWAKE` fires for an idle session silent for 20 min with no dialog, hand-back or recent subagent, but it does not look at background commands and its remedy is «look at what it waits for» | FACT | `watch.nowake_line`, `vigilancia.md` row `NOWAKE` |
| M4.13 | Whether `NOWAKE` fired for the child of M4.2 and what its supervisor did with it | UNKNOWN | its transcript was not read |
| M4.14 | The table «Plazos por defecto» of `vigilancia.md` says every launched task carries its deadline and is checked when due, and «Comando en segundo plano: 10 min sin salida nueva». No code reads a session's live commands or a deadline | FACT | `grep` over `global/scripts/lib/supervisor/`: «Trabajo en vuelo» appears only inside message texts (`backlog.py`, `closable.py`) |
| M4.15 | `process-kill-gate` refuses killing a process that belongs to another session, so a supervisor cannot end a child's dead loop itself: only the child can | FACT | `global/hooks/process-kill-gate`, core module |

## Why what was specified did not happen

1. **The duty lived only in text.** «Nothing hangs and the flow does not stop» (§W), the deadline table and the
   escalation ladder are prose in `vigilancia.md`. The watcher has detectors for sessions (`HUNG`, `MODELSTALL`,
   `NOWAKE`, `SUBAGENT_SILENT`) but none for commands, and the Stop hook has no gate for them (M2.4, M4.14). A duty
   that depends on the model remembering it is skipped whenever the model is busy with something else. FACT for the
   missing code; INFERENCE for the mechanism.
2. **The one place that looked at commands read them as proof of work.** `closable` hides every session with a live
   command behind `WORKING` (M4.11), so the stuck child was never offered to F4b, to the closing session or to the
   supervisor. FACT.
3. **Waits are born without a deadline.** The canonical `heavy-job wait` has no limit by default, the harness teaches an
   unbounded `until` loop, and a 5-day `timeout` is accepted (M4.6–M4.9). A wrong exit test (M4.3, M4.4) then turns a
   wait into a permanent one. FACT.
4. **The queue signals ask for patience.** The remedy text says «say the position, do not touch» (M2.3); the code asks
   for nothing (M2.4) and hides `ALLIDLE` while a job is queued (M2.5). The supervisor was woken every two hours to read
   the same line. FACT for the code and the text; INFERENCE for the behaviour.
5. **Liveness was taught with one process.** The skill example and the holder check read the parent pid (M3.3, M3.4);
   a supervisor applied it and misread a busy job (M3.1). FACT.
6. **First-come-first-served alone does not bound a monopoly.** Arrival order was respected and still gave one project
   both slots for 12 h (M1.5). INFERENCE.

## Other duties of `vigilancia.md` that are still text only (finding, not in scope)

Read against the code on `origin/develop`. Each is a candidate for a later change built the same way (detector, signal,
gate). This change only adds the coverage lint of `specs/watch-duty-coverage`, which makes them visible.

| Duty in `vigilancia.md` | Detector today | Label |
|---|---|---|
| «Turno de escritura: 30 min» | none for an active turn that runs long; `HUNG` covers 20 min busy **without** activity | FACT |
| «Informe de F2: 15 min» | none | FACT |
| «Subagente: 20 min» | `SUBAGENT_SILENT` for the supervisor's own subagents only; a child's subagents are not read | FACT |
| «Espera externa (CI, despliegue): la del runbook o 30 min» | none | FACT |
| «Comando en segundo plano: 10 min sin salida nueva» | none (covered by this change for waits) | FACT |
| Deadline column of «Trabajo en vuelo»; «nunca más allá del plazo más cercano» for the watcher's `--timeout` | none: the registry table is not parsed | FACT |
| Escalation ladder timings (push with 10 min, interrupt, relief after two interrupts) | none: no counter of steps per session | FACT |
| «Bloqueo mutuo entre sesiones» (A waits for B and B for A) | none | FACT |
| «Consecuencias de un STALLED» (`BLOCKED`, never integrate what hangs) | none; `STALLED` exists only in `revival` for a supervisor's own cut turn | FACT |
| «Cada paso va a Trabajo en vuelo con su nuevo plazo» | none | FACT |
