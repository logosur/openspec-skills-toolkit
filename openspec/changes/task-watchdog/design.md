# Design — task-watchdog

## Context

Labels: **FACT** read in the code or measured; **INFERENCE** follows from facts; **HYPOTHESIS** to be settled by a task
0.x; **UNKNOWN** nobody has observed it yet. Measurements are in `evidence/diagnosis.md` (M1–M4).

| # | Statement | Label | Evidence |
|---|---|---|---|
| F1 | The watcher (`supervisor-lock wait --owner`) polls the census every `--interval` and the machine queue every 60 s (`HEAVY_POLL_S`) | FACT | `watch.py`, `machine_queue.py` |
| F2 | Items announced with `cloud.announce_once` are persisted per lock under `<home>/announced/<key>.<name>.json` and repeated after a re-announce interval | FACT | `cloud.py` |
| F3 | The Stop hook of a lock owner chains `developer_block`, `paused_limit_block`, `cut_block`, `titles`, `actions`, `rc`, `closable_block`, `cloud_block`, `guard_block`, `idle_block`, `english_block`, `report_block`, only when a watcher is armed and `stop_hook_active` is false | FACT | `hook.py` |
| F4 | A supervised session's Stop path is `stop_supervised_question` and `stop_supervised_english`; a closing session's is `closer_stop` | FACT | `hook.py`, `supervised.py`, `closing.py` |
| F5 | The hook runs under `timeout 4` (`SUPERVISOR_STOP_GATE_TIMEOUT`); the closable check reads a cache the watcher writes, so the hook costs nothing | FACT | `supervisor-stop-gate`, `closable.write_closable_cache` |
| F6 | Bash-tool commands appear in `/proc` as `bash -c source <…/shell-snapshots/…> … eval '<command>'` under the session's CLI process | FACT | M4.1 |
| F7 | Foreground Bash is bounded by the tool (≤ 600 000 ms); `Monitor` by `timeout_ms` (≤ 30 min); background Bash and the app terminal are not bounded | FACT | M4.10 |
| F8 | `heavy-job wait` has no limit by default; `cloud-tests wait` 3600 s; `cloud-tests build-wait` the target's timeout or 60 min | FACT | M4.8 |
| F9 | `heavy-job` keeps detached jobs in `~/.local/state/heavy-job/detached/<id>/` with `job.json`, `runner.json`, `log` and, at the end, `exit.json`; `detached_state` answers `queued`, `running`, `finished` or `dead` | FACT | `heavy-job` |
| F10 | The `project` field of a `heavy-job` slot or ticket is the base name of the job's working directory; for a worktree it names the worktree, not the repository | FACT | `heavy-job status --json` (M1) |
| F11 | Queue admission is strict head-of-line by ticket time; a priority exists only by the developer's order in the calling session | FACT | `heavy-job` docstring «Queue», `cmd_priority` |
| F12 | `process-kill-gate` refuses killing a process of another session; a supervisor cannot end a child's loop | FACT | M4.15 |
| F13 | The supervisor may message any session of its own project without a dialog | FACT | rule `mensajes-entre-sesiones-solo-mismo-proyecto.md`, `cross-project-message-gate` |
| F14 | `heavy-job-gate` is the model for a fail-open PreToolUse gate on `Bash|Monitor|mcp__.*__run_in_terminal`, with a contract of probes | FACT | `global/hooks/heavy-job-gate`, `global/contracts/heavy-job-gate.yaml` |
| F15 | New watcher signals stay quiet in a paused project and during a provider-fallback episode | FACT | `watch.hold_while_paused`, `hold_while_fallback`; commit «Leave the new signals quiet while the provider fallback mode is on» |
| F16 | `cloud-tests` stops a local copy of a suite that runs (or ran green) in the cloud for the same code | FACT | `cloud-tests` docstring |
| H1 | Reading `/proc/*/cmdline`, `/proc/*/stat` and `/proc/*/fd` for about 60 sessions takes well under one second | FACT (task 0.1, 2026-12-05): one pass over 511 processes of the uid with `cmdline`, `stat` and the `fd` links took a median of 79 ms (max 93 ms) in 10 runs, and 21 ms without `fd`; no need to read `fd` only for file targets, but the code still reads it lazily. Re-measured with the real `waits.snapshot` (cmdline and stat only, `fd` on demand): median 21 ms, max 33 ms over 482 processes; the lazy `fd` pass costs about 57 ms more | task 0.1 |
| H2 | When a session's background Bash command ends (killed or not), the harness delivers its completion to the session, which wakes it | FACT (task 0.2, the supervisor's real test of 2026-12-05 14:18): a wait started in the background with Bash and killed by pid from another call of the same session makes the app deliver the end to that session within seconds (state «failed», exit code 144). So a session killing its own wait is told. (Review C-b: the D5 text no longer says only `kill <PID>`: see D5.) Killing it from another session was not tried (the process-kill guard forbids it anyway) | task 0.2 |
| H3 | The state of a cloud run can be read without network and without side effects | **CORRECTED (review C1).** The first reading, that `cloud-tests result RUN --repo DIR` was free of effects, was wrong: it takes the ledger lock exclusively and rewrites the ledger, and the pump and each turn of `cloud-tests wait` hold that lock while they run `git ls-remote` / `git fetch` without a timeout, so the call can block for its whole 20 s limit. The ledger is replaced atomically (`os.replace`), so the file `<CLOUD_TESTS_STATE>/<project>.json` can be read without the lock: `waits.cloud_run_state` reads it directly, reports `runs[RUN].state` (`queued`, `sent`, `done`, `mismatch`, `expired`, `superseded` or `local`) and starts nothing | task 0.3, review C1 |
| U1 | Which long jobs of consuming projects can stop at a checkpoint and continue | UNKNOWN | answered per project, by its own declaration (`--resumable`) |

## Goals / Non-Goals

**Goals:**
- Every wait alive in any session of a supervision is known to the supervisor within two minutes, with its class and the
  fact that proves it.
- A dead wait cannot be left unattended across a supervisor's turn end, nor a supervised session's.
- A new background wait is born with a bound no longer than the supervisor's re-look interval, through the canonical
  command when there is one.
- A stalled queue gets a recorded way out; a monopoly of the slots gets a recorded decision by its holder.
- Arrival order and memory admission are untouched.

**Non-Goals:** see `proposal.md`.

## Decisions

### D1 — One detector, three readers
`global/scripts/lib/supervisor/waits.py` holds:

- `snapshot(proc_root)`: one pass over `/proc` (pid → ppid, argv, start time, cwd, open file targets of the current uid);
- `session_waits(project, rows, snap, now)`: for each census row with a live CLI process, the Bash-tool commands that
  descend from it (F6) and match a wait shape (D2), each classified (D3–D6);
- `classify(cmd, snap, providers, now)`: pure, so the tests feed synthetic snapshots.

Readers:
1. `supervisor-lock wait --owner` runs it every `waits_poll_s` (60), emits `DEADWAIT` (D7) and writes the cache
   `<home>/waits/<key>.json` the hooks read (like the closable cache, F5).
2. `supervisor-lock wait-closer` emits the closing session's share (D10).
3. `supervisor-lock waits [--session ID] [--json] [--text ID] [--sent ID --pid PID]` for the supervisor's tick.

`proc_root` is a parameter (default `/proc`, env `SUPERVISOR_PROC_ROOT` for tests), as `heavy-job` does with
`HEAVY_JOB_PROC_ROOT`.

*Rejected: reading the transcripts' `run_in_background` tool calls.* The transcript says what was launched, not what is
still alive, and it misses commands started by subagents of a session in other files.

### D2 — What counts as a wait
A Bash-tool command whose `eval` text, after stripping a leading `timeout [opts] N`, matches one of:

| Shape | Examples |
|---|---|
| canonical | `heavy-job wait ID`, `heavy-job memory --wait`, `cloud-tests wait RUN…`, `cloud-tests build-wait ID` |
| poll loop | `until …; do … sleep …; done`, `while …; do … sleep …; done`, `for i in $(seq N)` / `{1..N}` with `sleep` |
| follow | `tail -f`, `inotifywait -m`, a bare `sleep N` |

The supervisor's own watcher (`supervisor-lock wait`, `wait-closer`) is never a wait of this detector: it has its own
gate (`wait_armed`). A `heavy-job run|hold` is a job, not a wait: the queue rules of `machine-queue-fairness` cover it.
Anything else is ignored.

### D3 — Classes, in order of precedence (first match wins)

| Class | Needs action | Fact that proves it |
|---|---|---|
| `JOB_DONE` | yes | the target heavy job is `finished` or `dead` (F9), or the target cloud run is in a final state (task 0.3) |
| `TARGET_DEAD` | yes | the target pid is gone; or the `pgrep -f` pattern matches no process outside the loop's own subtree and ancestors (self-match) while the loop waits for its presence to end, or a process exists for a loop waiting for it to appear |
| `STALE_OUTPUT` | yes | the loop tests a file that has not grown for `wait_stale_output_min` and that no live process outside the loop's subtree holds open |
| `DEVELOPER` | yes | the target is a path under a developer path (D6) |
| `UNBOUNDED` | yes | no bound (D4), alive for `wait_unbounded_after_min`, and its target not alive: a `heavy-job wait`, or a poll loop of a detached job or a cloud run, whose job is queued or running or whose run is in progress ends when that target does and is classified by it (`QUEUED_TARGET` / `LIVE`), never `UNBOUNDED` (second review, C-a) |
| `OVERLONG` | report only | bound above `wait_max_bound_min` |
| `QUEUED_TARGET` | report only | the target heavy job is still queued: the queue rules decide (`QUEUESTALL`) |
| `LIVE` | no | bounded, inside its bound, target alive |
| `UNKNOWN_TARGET` | no | bounded, inside its bound, target not resolved |

A class that needs action is a **dead wait**. `OVERLONG` and `QUEUED_TARGET` appear in `waits` and in the round report,
never in a Stop gate.

### D4 — Bounds and target resolution
- **Bound**: the smallest of a leading `timeout N`, `--timeout S` (`heavy-job wait`, `cloud-tests wait`),
  `--timeout-min M` (`build-wait`), `--max-wait S` (`heavy-job memory --wait`), and `N × sleep` of a counted `for` loop;
  `cloud-tests wait` and `build-wait` without the option take their documented defaults (F8); `heavy-job wait` without
  it, and a poll loop or follow without any of them, have none.
- **Target**: a detached job id (`\d{8}-\d{6}-[0-9a-f]{6}`) looked up in the detached store, a cloud run id looked up
  through the reading found in task 0.3, a pid in `kill -0 N`, `ps -p N`, `/proc/N`, a `pgrep -f` pattern, a path in
  `[ -e|-f|-s path ]`, `test -e|-f|-s path`, `ls path`, or the file argument of `grep`, `tail` or `cat`. Variables
  assigned in the same command (`F=…; until [ -s "$F" ]`) are substituted; anything else unresolved is
  `UNKNOWN_TARGET`.

*Rejected: judging a `grep` pattern against the file's content* (the `passed|failed` against `FAILED` case). It is a
guess about intent; `STALE_OUTPUT` catches the same wait from facts (no growth, no writer), and the launch gate makes
the canonical command, which returns the exit code, the normal way to wait for a job.

### D5 — Who acts: always the session that owns the wait
A supervisor may not kill a child's process (F12), and it should not: the child is the one that has to act on the result
it was waiting for. So:

1. `supervisor-lock waits --text <session>` prints one fixed message for that session: «[espera muerta]», then per dead
   wait its pid, class, age, the proof (for example «the job ended with code 143 at 10:34; its last log lines: …»), and
   the instruction: stop it (below), read the result, act on it, and from now on wait with the
   canonical bounded command. The marker at the start lets the receiving session's Stop gate and the watcher tell this
   message from the developer's.
2. The supervisor sends that text unchanged with `SendMessage` (same project, F13) and records it:
   `supervisor-lock waits --sent <session> --pid <pid> --delivery delivered|queued|error`.
   **Stopping leaves no orphan (second review, C-b).** The shell of a Bash-tool command is the head of its pipeline: a
   `kill` of its pid alone leaves `heavy-job wait` or a `tail -f | grep` running, out of the detector's sight. Each wait
   record carries `members` (the shell and all that descends from it), `pgid` and `leader` (the shell's pgid, read from
   `/proc`, equals its pid) and `strays` (members that left the group). The advice is, in this order: the app's task tool
   when the session launched the command as a background task (it stops the whole task); else `kill -- -<pid>` when the
   shell leads its group (the process-kill guard evaluates the group's members, which are all the session's own), plus
   the pids of the strays; else `kill` with the pids of every member, because then the shell's group is the session's
   own and a group kill would reach the session. Never `pkill` or `killall`.
3. Its own dead waits it stops itself (they are its processes), the same way.
4. A session the developer is driving (written to within `presence_min`) is left alone, as the skill already says; its
   waits are listed with `driven`, never escalated, and never block the supervisor's Stop.

### D6 — Developer waits
Waiting for something only the developer can do is a question, and an unasked question blocks nobody
(`desatencion-sin-preguntas`). Developer paths: the keys of `developer_wait_paths` in the `supervision` piece; the
default is the two XDG tokens `"$XDG_DOWNLOAD_DIR"` and `"$XDG_DESKTOP_DIR"`, resolved at run time with `xdg-user-dir`
and falling back to `~/Downloads` and `~/Desktop`. No machine path is shipped. The remedy is `ask-queue add` with
what it blocks in `--blocks`, then continue without the wait.

### D7 — Signal, re-announce and escalation
`DEADWAIT <session> <class> pid=<pid> <age> step=<n> «<first 60 chars of the command>» — <proof>`, also on guard
(added to `GUARD_EVENTS`), announced once per `(session, pid, step)` with `announce_once` (F2). Step `n` grows when the
same dead wait is still alive `deadwait_reannounce_min` (30) after the previous announcement, whether the supervisor
recorded a `--sent` or not:

| Step | What the remedy in `vigilancia.md` says | Mirrors the ladder |
|---|---|---|
| 1 | send `waits --text` and record `--sent` | push |
| 2 | `stop_session` on its turn if it is busy, then send the text again | interrupt |
| 3 | relief or F5, and «Trabajo en vuelo» marks it `STALLED` | relief / decision |

From step 3 the line repeats every `deadwait_reannounce_min` without growing. Quiet in a paused project and during a
fallback episode (F15).

### D8 — Gates at turn end
- **Supervisor** (`waits.stop_block(owner, local)` in the F3 chain, right after `cut_block`): reads the cache; blocks
  when a dead wait of a session not driven by the developer has no `--sent` record for its current step, or is the
  supervisor's own. At most `waits_stop_blocks_max` (2) blocks per `(pid, step)`, like `actions.stop_block`, so a
  supervisor that cannot fix it never loops.
- **Supervised, questions and closing sessions** (`waits.own_stop_block(payload)`, in the supervised and closer paths of
  F4): scans only its own CLI process's subtree (H1) and blocks once per `(pid, class)` when one of its own waits is dead,
  with the same text as D5. It also fires in a session the supervisor has not reached yet, which is the point: the child
  learns at its own turn end.
- **One block for all of them (second review, C-c).** Both checks gather every dead wait that is due (each is still
  counted against its own limit, so the limits do not grow) and name them in a single reason: a session with six dead
  waits is stopped once, not on six consecutive turn ends.
- Both fail open, like every gate of the chain.
- **The supervisor's gate checks again (review C2).** The cache may be 20 minutes old and the watcher does not run during
  the supervisor's turn, so before blocking on a cached record the gate looks the process up again (the pid exists and its
  start second is the one in the record's `wid`); a wait that ended, or a pid that was reused, blocks nothing and its
  record is dropped from the cache. `waits --text`, which recomputes, then agrees with the block.
- **Each block of the chain stands alone (review C3).** `hook.first_block` evaluates the blocks in order and logs and
  skips one that raises, so a corrupt state file (a delivery record that is not an object, a count that is not a number,
  broken JSON) is read as empty and the blocks after it are still evaluated.
- **The turn-end path has a time budget (review C1).** `own_stop_block` classifies with `END_OF_TURN_BUDGET_S` (2 s, half
  of the 4 s of `supervisor-stop-gate`); when it runs out the turn is let through and the fact is written to `hook.log`.
  `classify` looks at the wait's age before any query, reads the run state from the ledger without a process or a lock,
  and skips the expensive questions (run state, process scans, open files) once the budget is spent. The watcher has
  `WATCHER_BUDGET_S` (20 s) a round; what it did not reach is judged in the next one.

### D9 — Launch gate `wait-gate`
A new PreToolUse hook on `Bash|mcp__.*__run_in_terminal` (supervision module; contract `wait-gate.yaml`). It looks only
at `Bash` with `run_in_background: true` and at the terminal tool (F7: foreground Bash and `Monitor` are already
bounded). For each wait (D2) of the command it denies, with the rewritten command in the reason:

1. no bound, or a bound above `wait_max_bound_min` (above `wait_max_canonical_bound_min` for a canonical wait, which
   ends by itself when its explicit limit does) → «wrap it in `timeout <s>` or pass `--timeout`»;
2. a `pgrep -f`/`pkill -f` pattern that appears literally in the same command → «wait on the pid (`kill -0 <pid>`) or
   on the job (`heavy-job wait <id> --timeout <s>`)»;
3. a poll loop whose target is a detached job id or a cloud run id → the canonical command;
4. a target under a developer path → «this waits for the developer: `ask-queue add …` and go on».

Exempt: the supervisor's watcher commands. Every deny is logged; any error lets the command go ahead.

**Every stage is judged by itself (review B1, B2).** A compound command is split into stages (`;`, `&&`, `||`, pipes,
newlines, loop bodies and `bash -c` strings); each stage that waits is judged as a wait, whatever surrounds it, with a
path in front of the command name, `env VAR=…`, `nice`, `exec` or `command` ignored. A passive filter after a pipe
(`tail`, `head`, `grep`, `tee`, `cat`, `sed`, `awk`, `cut`) and a report stage (`echo`, `date`, `tail FILE`) are not
«other work». Another job counts as work only inside the body of a loop: such a loop that does real work on each turn is
never called a dead wait, but without a bound it is still a background command that never ends and is denied with a
proposal that passes. A hand-made poll of what has a canonical command is denied per stage even when the canonical wait
follows.

**The shell's own `wait` is judged through its children (second review, C-d).** `wait` and `wait $PID` end when the
children of that shell end: they are never an offender for lacking a bound. A child that is a wait without a limit
(`tail -f x & wait`, `heavy-job wait <id> & wait`) is denied for what it is, with its own stage bounded; a child that is
work (a build, a development server) is not a wait and is left alone. A proposal never wraps real work in `timeout`: the
whole-command fallback is not offered when the command also does work, and a stage inside a `bash -c` script is not wrapped
through its whole script when the script has other work next to it. The reason then says «No hay una orden lista».

**A here-document's body is data (second review, C-e).** The tokenizer skips from the line after a `<<` / `<<-` to the
line that is exactly its delimiter (leading tabs ignored for `<<-`; several on one line are read in order), so nothing in
it is judged as a stage and no edit of a proposal lands in it; `<<<` is a here-string, not a here-document. The command that
runs the script afterwards (`timeout 60 bash x.sh`) is judged as written.

**…unless a shell reads it as its program (second retouch, point 1).** A body is code, not data, when the stage that holds
the `<<` is a shell with no `-c` and no script file (`bash`, `sh -s -- a b`, `bash -`, `zsh`, `dash`, also behind `timeout`,
`env`, `nohup`…), is `source /dev/stdin`, or is `cat`/`tee`/`envsubst` and a later stage of the same pipeline is such a shell
(`cat <<'EOF' | sh -s`). A shell that runs `-c` or a file (`bash run.sh <<EOF`), a body to `python3 -`, `tee`, a file,
`git commit -F-` or `gh … --body-file -`, and a descriptor other than 0 (`3<<EOF`) keep it as data. The tokenizer still
gives no tokens for any body; `waitparse.shell_bodies` lists the code ones with the stage that consumes them, and
`waits.analyze_bodies` judges each one when it reaches that stage, inside the stage's own bound (`timeout 600 bash <<EOF`
bounds the loop in it). A body inside such a body is found the same way. A part found there carries `heredoc: true`, and
`gate_check` then gives no proposal at all, whatever the rule: the reason says the wait is in a here-document that feeds a
shell and to put the limit inside the script, or to keep the script in a file run with `timeout`. The live-wait detector goes
through the same `parse_wait`, so a `bash <<EOF` with a loop in it that has run for a long time is classified like any wait.
Known limit: a shell run through another program (`ssh host bash <<EOF`, `docker exec -i c sh <<EOF`) is not recognised, and
its body stays data.

**The proposal is the same command with its limit in place (review B3).** The offending stage is edited: a canonical
wait gets `--timeout N` (replacing the one it has, or `--timeout-min` or `--max-wait` where that is the option its
subcommand reads), a loop or `tail -f` is prefixed `timeout N` or wrapped as `timeout N bash -c '…'`, a hand-made poll
becomes the canonical wait keeping the smaller bound the author chose, and the whole command is wrapped only when no
stage can be edited. `N` is `PROPOSAL_S` (3600 s: one look an hour; the wait is armed again when it ends), never above the
cap of the stage. A proposal is returned only when it passes the same judge and `bash -n`; otherwise the reason says
«No hay una orden lista» and how to bound it by hand.

**Options are read as the CLI reads them (review C4).** Per subcommand: `heavy-job wait --timeout` is float seconds and 0
means no limit; `heavy-job memory --max-wait` is seconds; `cloud-tests wait --timeout` is integer seconds (default 3600);
`cloud-tests build-wait --timeout-min` is minutes and its abbreviation `--timeout` is also minutes (default: the build
target's 60 min plus two overheads of 15, so 90). Unique prefixes of long options (`--time`), `--opt=value` and the last
use are honoured, as argparse does.
`wait_gate_enabled` (true) turns it off. It never stops a running process, so it is on by default.

*Rejected: changing `heavy-job wait`'s default to a bound.* Callers outside sessions (scripts, timers) rely on «wait
until it ends»; the gate bounds what sessions launch, which is where the hang was.

### D10 — Dead waits are not work
`closable.background_work` ignores commands the detector classifies as dead waits. A quiet session whose only live
commands are dead waits is listed `STUCK <id> <class> pid=<pid>` (new category) instead of `WORKING`, and is not a
closing candidate (its work is unfinished: it never read its result). If the session has already said «Sí, puedes
cerrar», or has been quiet for `CLOSE_IDLE_S` with nothing else alive, it stays a `CLOSABLE` candidate and
`wait-closer` hands it to the closing session with reason `deadwait`; the closing session's `/cierra-sesion` message
carries the D5 text first.

### D11 — Stalled queue: a recorded way out
`QUEUED` keeps its current first announcement (20 min). After `queued_exit_after_min` (60) of waiting, the job also
produces `QUEUESTALL <pid> <waited> pos=<n> ahead=<n> holder=«label» of <project> streak=<s> vitals=<verdict>`,
which needs `supervisor-lock queue-exit --session <owner> --job <pid|detached id> --exit cloud|other-work|park --reason "…"`:

| Exit | Checked by the command |
|---|---|
| `cloud` | `--run <id>` is required and must exist for the project (H3 reading); `cloud-tests` then stops the queued local copy by itself (F16) |
| `other-work` | `--reason` names the session or task launched meanwhile (free text, ≥ 20 characters) |
| `park` | `--reason` ≥ 20 characters |

A record holds for `queued_exit_renew_min` (120); then `QUEUESTALL` comes back. The Stop gate (`queue_block`, after
`waits.stop_block`) asks for the record, at most 2 blocks per `(job, renewal)`.

**ALLIDLE.** A queued job hides `ALLIDLE` only while it has waited less than `queued_exit_after_min` or has a fresh
exit record. A job holding a slot still hides it (that is work).

### D12 — The slot holder answers
`SLOTHELD` keeps its trigger (60 min with others waiting) and gains the fields
`streak=<s> all=<yes|no> waiting=<n> oldest=<s> vitals=<verdict> cpu=<tree %> rss=<GiB> output=<age>`.

- **Streak**: time during which jobs of the same **repository** (git common dir of the job's `cwd`, F10; the folder
  name is not enough) held every slot of the pool, gaps of at most `streak_gap_s` (120) included, so consecutive jobs of
  one project form one streak.
- When `all=yes`, `waiting>0` and `streak ≥ slot_streak_decision_min` (120), or `vitals=stalled`, the holder's
  supervisor records `supervisor-lock slot-decision --session <owner> --job <pid|id> --decision continue|yield|cloud|stop-own --reason "…"`,
  renewed every `slot_decision_renew_min` (120). The Stop gate asks for it (`slot_block`, same bounds).
- `yield` is accepted only for a job launched `--resumable` with the yield on (D13); `stop-own` stops the project's own
  job by its supported command (`heavy-job stop <id>`); `cloud` needs a run id as in D11.
- The holder's project is paused, or has no live lock: no decision is required; the waiting supervisors' `QUEUESTALL`
  lines say `holder paused` or `holder unsupervised`, and the yield (if on) is the only automatic mechanism.
- Another project's job is never touched by anybody's supervisor.

### D13 — Share policy: checkpoint yield, inside arrival order (opt-in)
Options weighed against the developer's constraints (arrival order, admission by memory, priority only by his order):

| Option | Arrival order | Memory admission | Fixes M1 | Verdict |
|---|---|---|---|---|
| A. FIFO only (today) | kept | kept | no: M1.5 | rejected |
| B. Let waiters overtake a long holder's next job | broken | kept | yes | rejected: contradicts arrival order |
| C. A separate pool for long ML and render jobs | kept per pool | weakened: the long pool's job runs next to the test pool's, so two memory-heavy jobs coexist where today one waits; on a 2-slot machine a weight-2 job no longer fits a 1-slot pool | partly | rejected for now; reconsider if D13 is not enough, with a measurement of memory |
| D. Preempt (stop) any long holder | kept | kept | yes | rejected: kills work that cannot resume |
| E. **Yield at a checkpoint, re-enter at the tail** | kept: a yielded job is a new arrival | kept: it is admitted again by the same rules | yes, for resumable jobs | **chosen**, off by default |

Mechanics (heavy-job, detached jobs only, because they live outside a session and their runner can re-queue):
- `heavy-job run --detach --resumable …` declares that the command can stop between units of work and continue when run
  again. The job gets `HEAVY_JOB_YIELD_FILE` in its environment.
- With `yield.enabled`, when the job's repository streak holding every slot of its pool reaches `yield.streak_max_min`
  (180) **and** someone waits, `heavy-job` writes that file. The job stops at its next checkpoint and exits with 78.
- On 78 the runner releases the slots, records `yielded` in the job's directory and takes a new ticket at the tail of
  the queue, keeping its id, so `heavy-job wait <id>` follows it. It runs again only when it is the head and passes
  admission.
- A job that has not exited `yield.grace_min` (20) after the request is left running; the holder's `SLOTHELD` line says
  `yield-late`. Nothing is killed.
- Without `--resumable`, or with the yield off, nothing changes; the detection and the decision of D12 still apply.

Default `streak_max_min` 180 (INFERENCE): longer than the documented gates and suites of a 2-slot machine are expected
to take, so a normal job is never asked to yield; much shorter than the 12 h of M1.

### D14 — Relation to `session-recycling`
Its blocker B6 holds a recycle while a session has live child processes other than its watcher. A dead wait would hold
it for ever; once this change stops dead waits at the source (D8, D9) the blocker clears. The two changes do not
conflict; `waits.classify` is a candidate for B6 to tell a legitimate wait from a dead one, left to that change.

### D15 — Vitals of a job
`heavy-job status --json` adds per running job `vitals`: `tree_cpu_pct` (CPU of every process of the job's tree over the
interval since the previous sample stored in the state dir, or a 1 s sample when there is none younger than 10 min),
`tree_rss_kib`, `output_age_s` (the detached log's mtime; `null` for an attached job) and `verdict`:
`progressing` when `tree_cpu_pct ≥ vitals_min_cpu_pct` (5) or `output_age_s ≤ vitals_output_stale_s` (600), `stalled`
when neither holds over at least `vitals_output_stale_s`, `unknown` when unreadable. The text status prints one line
per job with these values. `machine_queue` copies them into `SLOTHELD`/`QUEUESTALL`; the skill's report example uses
them instead of `ps -p`.

### D16 — Coverage lint
`skill-lint` gains two checks over `reference/vigilancia.md`:
1. every signal in the first column of the signal table appears as an emitted prefix in the supervision code (a list
   `watch.SIGNALS` kept next to `GUARD_EVENTS`; the lint compares both ways);
2. the «Plazos por defecto» table has a `Detector` column, and every row names a signal or command, or the literal
   `ninguno (solo texto)`. The lint fails on an empty cell and prints how many rows are text only.

### D17 — Configuration

Supervision piece (`global/config/supervision.json`); a wrong value falls back to the default with one stderr line:

| Key | Default | Why this default |
|---|---|---|
| `waits_poll_s` | 60 | the queue poll interval (F1); a minute's delay is nothing next to the hours measured |
| `wait_unbounded_after_min` | 20 | the same as `nowake_min` and `--hung-after`: 20 min of silence is already suspicious |
| `wait_max_bound_min` | 120 | the re-announce interval: no wait outlives the supervisor's next look; re-arming costs one turn; M4.7 waits ran 44–297 min. Applies to loops and hand-made waits |
| `wait_max_canonical_bound_min` | 480 | a canonical wait with an explicit limit ends by itself and cannot hang; the test-in-the-cloud reference arms `cloud-tests wait --timeout` past the end of an account usage limit (hours). Never shorter than `wait_max_bound_min` |
| `wait_stale_output_min` | 10 | the skill's own deadline for a background command without new output |
| `deadwait_reannounce_min` | 30 | the ladder's push gives 10 min; 30 leaves room for the session to wake and act |
| `waits_stop_blocks_max` | 2 | the bound already used by `actions` and `rc` |
| `developer_wait_paths` | `["$XDG_DOWNLOAD_DIR", "$XDG_DESKTOP_DIR"]` | generic tokens, no machine path (D6) |
| `wait_gate_enabled` | true | it denies a new command, never stops a running one |
| `queued_exit_after_min` | 60 | the `SLOTHELD` trigger: one normal job ahead has had time to finish |
| `queued_exit_renew_min` | 120 | the existing re-announce interval |
| `slot_streak_decision_min` | 120 | two `SLOTHELD` intervals of holding everything while others wait |
| `slot_decision_renew_min` | 120 | the same cadence |
| `streak_gap_s` | 120 | two queue polls: a hand-over between two jobs of one project is not a break |

A project may declare a longer `wait_max_bound_min` or `wait_max_canonical_bound_min` in `.claude/toolkit-override/supervision.json`; it relaxes a control,
so it is a key of class *concede*, valid only with the file approved by the machine's owner.

`heavy-job` piece (`global/config/heavy-job.json`): `vitals_min_cpu_pct` 5, `vitals_output_stale_s` 600,
`yield`: `{"enabled": false, "streak_max_min": 180, "grace_min": 20}`. The yield stops a job at its checkpoint and
re-queues it, so it ships off.

### D18 — Skill text
`reference/vigilancia.md`: rows `DEADWAIT`, `QUEUESTALL` and the new `SLOTHELD` fields in the signal table, each with
the command of its remedy; the `QUEUED`/`SLOTHELD` row loses «decir en cola, puesto N» as the whole remedy; the
«Parte» example proves liveness with `heavy-job status` vitals; «Plazos» gets its `Detector` column (D16).
`reference/cambios.md`: one entry — run `supervisor-lock waits` once, send the texts it prints, and record any stalled
queue or slot decision now. `SKILL.md` is not touched. `global/rules/trabajos-pesados.md`: one line — background waits
carry a bound; `--resumable` and the yield exist, off unless the owner turns them on.

### Decisions taken while implementing (2026-12-05)
- **Grace before a dead verdict.** A dead class that needs a fact about the target (`JOB_DONE`, `TARGET_DEAD`,
  `STALE_OUTPUT`) is reported only when the wait is at least 120 s old (an unknown age counts as old): a loop about to
  end by itself is not signalled. Tests give explicit ages.
- **A failed delivery is not attention.** A delivery record `error` does not stop the escalation or the supervisor's
  turn-end gate; `delivered` and `queued` do.
- **Read the run state from the ledger file.** `JOB_DONE` for a cloud run uses the ledger state (`done`,
  `mismatch`, `expired`, `local`), read without a lock or a process (H3, corrected); `superseded` follows its successor and
  is not final.
- **Direction of `until`/`while`.** The target is awaited as absent when the keyword is `while` and the test is not
  negated, or `until` and it is negated.
- **`timeout N` is a bound only when it starts a command before the first loop keyword;** inside the loop it bounds one
  call, not the wait. `--timeout`, `--timeout-min` and `--max-wait` count only on the canonical commands.
- **`STALE_OUTPUT` needs three facts:** a content-testing form (`grep`, `tail`, `cat`), a file older than
  `wait_stale_output_min`, and no process outside the loop's own subtree holding the file open.
- **Compound commands are not `UNBOUNDED` and not stuck.** A command that does other work besides waiting (a loop run
  in the background next to a real job in the same command) has a different purpose than the wait it contains, so it is
  parsed with `compound` set, never classified `UNBOUNDED` and ignored by the stuck check of `closable`.
- **A quiet child with only dead waits and no verdict is `STUCK`, not `CLOSABLE`.** The spec read both ways; only a
  close verdict plus dead waits gives `CLOSABLE <id> deadwait`, so a child that never reported is not closed on a
  leftover loop alone.
- **Canonical waits have their own cap, never shorter than the hand-made one.** The canonical cap is the larger of
  `wait_max_canonical_bound_min` and `wait_max_bound_min`, so a project that raises the general bound is not surprised by a
  shorter cap on `heavy-job wait`.
- **A proof never says «acotada» for a loop without a bound.** A loop or `wait` that has no limit but does its own work is
  `LIVE` with «sin límite de tiempo, pero hace su propio trabajo».
- **The grace is overridable for tests** with `SUPERVISOR_WAITS_GRACE_S`; the default is 120 s.
- **Invalid new settings fall back with one stderr line** through `settings.watchdog_value`, because the generic loader
  drops wrong shapes silently.

- **Streaks are polled, not reconstructed.** `streaks.json` (machine-wide, per pool) keeps the repository that holds every
  slot, the start and the last poll that saw it; a poll within `streak_gap_s` plus one poll interval (60 s) continues it,
  a later one starts a new streak at the earliest start of the current holders. Every supervisor's poll refreshes it, so
  the first poll after a restart sees only the current holders' start. Slots held by two repositories, or free, end it.
- **`waiting` and `oldest` are per pool.** A holder of the test pool is not waited for by a job of the light pool, so
  `SLOTHELD` counts the waiters of the holder's own pool (the first announcement still needs the 60 min of holding).
- **A decision owed also raises `SLOTHELD`.** A holder that owes a decision (every slot held by its repository for the
  streak, or stalled, with waiters) is announced even before its own job has held a slot 60 min: the gate and the
  signal must not disagree. `decision=needed|<kind>` closes the line.
- **A stalled holder is signalled even with nobody queued.** A holder whose vitals say `stalled` (heavy-job's own
  constants) raises `SLOTHELD ... waiting=0` for its project's supervisor although the queue is empty, unless its project is
  paused or in a fallback episode. It owes no decision and enters no cache the Stop hook reads: nothing is stopped,
  yielded or reordered, it is only reported so a hung suite does not hold a slot unnoticed.
- **Job names in the records.** A job is recorded under its detached id when it has one (it survives a yield), else its
  pid. Both are accepted by the commands. The record of a slot-decision or a queue-exit renews by time
  (`generation` = the time of the newest record), so an expired record produces a new announcement id.
- **The gates read a snapshot.** The Stop hooks never run `heavy-job`; the watcher writes `<home>/queue/<key>.cache.json`
  on each heavy poll (the stalls and the decisions owed) and a snapshot older than 15 min blocks nothing. A paused
  project and a fallback episode ask nothing.
- **`project_job_queued` follows the revised ALLIDLE requirement,** so two fixtures that queued a job «since the 26th»
  or «two hours ago» (and expected it to hide ALLIDLE) now queue it five and thirty minutes ago: the assertions are
  unchanged, the wait they describe is the one the requirement still lets hide it.

- **Only another repository's waiters ask for a yield.** A resumable job is asked to yield when the pool streak passes
  `yield.streak_max_min` and a waiter whose working folder belongs to a different repository queues behind it; waiters of
  its own repository never do. `yield_late` is computed in `heavy-job status` (request age past `grace_min`), not stored.
- **A yield that the runner re-queues keeps the detached id.** The runner loop starts a new run after exit 78 only when the
  request file exists; an exit 78 on its own is an ordinary failure and `yielded.json` is not written.
- **The coverage lint reads three things.** The signal table of the vigilance reference, `watch.SIGNALS` and the source of
  the supervision package; a signal in the list that no module prints is reported too (`SIGNAL_NOT_IN_CODE`), so the list
  cannot drift from the code. A deadline cell counts as naming a detector when it has a code span or an upper-case signal
  word, or is the literal `ninguno (solo texto)`. A skill without the reference is left to `REFERENCE_MISSING`.
- **Three deadlines are text only today:** «Turno de escritura», «Informe de F2» and «Espera externa»; the lint prints the
  count on every run.

## Risks / Trade-offs

- **False dead waits** → each class needs a fact about the target, not a pattern about intent; the supervisor never
  stops a process (D5); the gates block at most twice per item.
- **Hook time** → the owner's gate reads a cache; a session's own gate walks only its subtree (H1, task 0.1).
- **More wakes** → `DEADWAIT` is announced once per step and `QUEUESTALL` once per renewal; both replace hours of silent
  waiting, which is the cost this change removes.
- **A legitimate wait longer than two hours** → it re-arms; a project with long suites declares a longer bound in its
  approved override.

## Known limits (second review, kept on purpose)

- **Waits the parser does not see.** A wait inside a command substitution `$(…)`, inside a shell function body, or made
  by the follow commands of other tools (`docker compose logs -f`, `journalctl -f`, `kubectl logs -f`) is not discovered:
  neither the launch gate nor the detector judges it. Seeing them needs a list of follow commands per tool and a function
  table in the parser; neither is worth the false positives for now.
- **`SLOTHELD waiting=0` can be a false alarm.** «Stalled» is CPU under 5 % and more than 600 s without output, which a
  long download or a quiet network job also is. The line is informational (no decision is registered, nothing is stopped)
  and repeats every `SLOTHELD_REANNOUNCE_S` without a cap; it has its own announcement key, so it never delays the line
  that owes a decision once somebody queues.
- **Hook start-up cost.** `wait-gate` starts Python on every Bash call (about 70 ms, about 210 ms when it judges a
  command). It is the price of one gate with the same parser as the detector; a shell pre-filter would split the rule in two.

## Testing strategy

All tests run in a temporary `HOME` with a synthetic `/proc` (`SUPERVISOR_PROC_ROOT`, `HEAVY_JOB_PROC_ROOT`), a fake
detached store and fake `heavy-job`/`cloud-tests` (`SUPERVISOR_HEAVY_JOB`, `CLOUD_TESTS_BIN`). One test per scenario of
the specs; the gate also gets contract probes. Full suite: the `full` cloud suite on the pushed branch.
