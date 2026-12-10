# Proposal — task-watchdog

> **Created by:** the spec author of the supervision toolkit — 2026-12-05
> **Status:** spec only. Nothing is implemented by this change's branch; implementation is ordered later by the
> project's supervisor from these files.
> **Related:** `session-recycling` (in progress on its own branch; its blocker B6 counts live child processes of a
> session, see D14 of `design.md`), `watcher-wake-backoff` (archived; its `ALLIDLE` queue rule is modified here).

## Why

On one machine, at one moment, several supervised projects were stopped with nothing moving and their supervisors did
not react (measured in `evidence/diagnosis.md`):

- Two loops in a child session waited for hours for a job that had already failed; one could never end because its
  `pgrep -f` pattern matched its own shell, the other because its `grep` pattern never matched the output. The session
  never learned that its tests had failed.
- A session waited five days, by `timeout`, for a file only the developer could drop in his download folder, without
  any question presented to him.
- Several `heavy-job wait` and `cloud-tests wait` ran for hours on jobs still queued, or with eight-hour bounds.
- The machine's two build-and-test slots stayed with one project for more than 12 hours, first-come-first-served,
  while 9 jobs of 5 projects waited up to 4 h 40 min. The signals existed (`QUEUED`, `SLOTHELD`), but their remedy
  was «say the position and wait», nothing asked for a decision, and a queued job hid the «nothing moves» signal.
- A supervisor judged a busy job idle by reading its parent process.

The cause is the same everywhere: these duties were written in the supervision skill (`vigilancia.md`: «nothing hangs»,
the deadline table, the escalation ladder) but no code detects them, no signal reaches a supervisor and no gate stops a
turn from ending with them unattended. The toolkit's rule is that a standing order ships as **detector + signal +
gate**; this change does that for running waits, for the stalled queue and for the slot holder.

## What Changes

- **Waits watchdog (`session-wait-watchdog`).** A detector reads, every minute, the commands alive under the CLI
  process of every session of a supervision (supervisor, questions session, closing session, children, and their
  subagents), recognises waits and classifies each: target finished, target dead (self-matching `pgrep` included),
  output that can no longer change, waiting for the developer, without bound, legitimate. The watcher emits
  `DEADWAIT` with an escalation step; `supervisor-lock waits` lists them and prints the exact text to send to the
  session that owns the wait (only it may stop its own process). The supervisor's Stop hook refuses to end a turn with
  an unattended dead wait; a supervised session's Stop hook refuses to end its own turn with one. `closable` stops
  hiding such sessions as `WORKING`.
- **Prevention at launch.** A new PreToolUse hook, `wait-gate`, denies a background wait without a bound (or with a
  bound above `wait_max_bound_min`, or `wait_max_canonical_bound_min` for a canonical wait; every stage of a compound
  command is judged), a `pgrep -f` that would find its own loop, a hand-made poll of a heavy job or a
  cloud run that has a canonical wait command, and a wait for something only the developer can do (it points to
  `ask-queue`). Foreground Bash and `Monitor` are exempt: the tool already bounds them.
- **Stalled queue (`machine-queue-fairness`).** After `queued_exit_after_min`, a queued job of the project produces
  `QUEUESTALL`, which needs a recorded way out (`supervisor-lock queue-exit`: the cloud suite, other work that does not
  depend on the queue, or a park with its reason), renewed every `queued_exit_renew_min`; the Stop hook asks for it. A
  queued job stops hiding `ALLIDLE` once that time has passed without a fresh record.
- **The slot holder answers.** `SLOTHELD` carries how long the project has held **every** slot of the pool in a row,
  how many jobs wait and since when, and the job's vitals. Past `slot_streak_decision_min` the holder's supervisor
  records a decision (`supervisor-lock slot-decision`); the Stop hook asks for it.
- **Share policy that keeps arrival order.** An opt-in checkpoint yield for detached jobs launched `--resumable`: past a
  streak cap, `heavy-job` asks the job to stop at its next checkpoint, and its runner takes a **new** ticket at the tail
  of the queue and goes through the normal memory admission again. Nobody is moved ahead of anybody. Off by default;
  detection is on.
- **Vitals.** `heavy-job status` reports, per running job, the CPU of its whole process tree, its tree RSS and how long
  ago its output last grew, with a verdict (`progressing`, `stalled`, `unknown`). Every «is it advancing» check of the
  supervision reads that, never the parent alone.
- **Coverage lint (`watch-duty-coverage`).** `supervisor-lock skill-lint` fails when a signal named in the skill's
  signal table is emitted by no code, or a deadline row of «Plazos» does not name its detector. Rows with no detector
  are marked as such and counted, so text-only duties are visible.
- **Skill text.** New rows and remedies in `reference/vigilancia.md`, a fixed example that proves liveness with vitals,
  and a one-time step in `reference/cambios.md`. The core `SKILL.md` does not grow.

## Capabilities

### New Capabilities

- `session-wait-watchdog`: waits under every session of a supervision are read, classified, signalled with escalation
  and gated at turn end; new waits are born bounded and through the canonical commands.
- `machine-queue-fairness`: job vitals from the whole process tree, the recorded way out of a stalled queue, the slot
  holder's recorded decision and the opt-in checkpoint yield, all inside arrival order and memory admission.
- `watch-duty-coverage`: the skill-lint check that every watch duty and signal of the reference has code behind it.

### Modified Capabilities

- `supervisor-wake-economy`: a job waiting in the machine queue hides `ALLIDLE` only for a bounded time.

## Impact

- Code (supervision module): new `global/scripts/lib/supervisor/waits.py`; `watch.py` (poll, signals), `machine_queue.py`
  (`QUEUESTALL`, `SLOTHELD` fields), `closable.py` (dead waits are not work), `closing.py` (`wait-closer`), `hook.py` and
  `supervised.py` (Stop gates), `lint.py` (coverage), `cli.py` (`waits`, `queue-exit`, `slot-decision`), `settings.py`;
  new hook `global/hooks/wait-gate` with its contract `global/contracts/wait-gate.yaml` and its line in
  `global/settings/hooks.supervision.json`; `global/config/supervision.json`.
- Code (heavy-jobs module): `global/scripts/heavy-job` (`status` vitals, `--resumable`, yield, exit 78);
  `global/config/heavy-job.json`; `global/rules/trabajos-pesados.md` (one line on bounded waits and the yield).
- Skill: `reference/vigilancia.md`, `reference/cambios.md`. `SKILL.md` unchanged.
- Tests: new piece tests under `scripts/toolkit/tests/pieces/` (always in a temporary `HOME` with a synthetic `/proc`).
- Behaviour for a consumer: more signals and up to two Stop blocks per item, only in supervised projects; a background
  wait without bound is refused at launch on every session of a machine with the supervision module. No job is ever
  stopped or re-queued unless the machine's owner turns the yield on.
- Risk: false positives of the classifier (a legitimate wait taken for dead). Mitigated by classifying only on facts
  read from the target (finished job, missing pid, file without writer and without growth) and by never stopping a
  process from the supervisor: the owning session decides.

## Non-goals

- Reordering the machine queue, raising a job's priority, or relaxing memory admission (the developer keeps arrival
  order and the priority-by-his-order rule; `heavy-job priority` is untouched).
- Killing or stopping another session's process from the supervisor, or another project's job.
- Detectors for the other text-only duties listed in `evidence/diagnosis.md` (only made visible by the coverage lint).
- Recycling sessions (`session-recycling`).
- Changing `HUNG`, `NOWAKE`, `MODELSTALL` or `SUBAGENT_SILENT`.
