# Design — supervision-structure

Paths without a folder are under `global/scripts/lib/supervisor/`.

## Source of truth

| Question | Where it is answered |
|---|---|
| What the watcher does today | the code at `235debaa`, pinned by `test_supervisor_watch_contract.py` |
| What each signal means and its remedy | the table of `global/skills/supervisa-sesiones/reference/vigilancia.md` |
| Rules the watcher already has | main specs `watch-duty-coverage`, `supervisor-wake-economy`, `session-wait-watchdog`, `machine-queue-fairness`, `developer-question-batches`, `questions-session-top-level` |
| Figures of the structure | `scripts/structure-baseline.json` |
| What must not be undone | `scripts/toolkit/behaviors/supervision-watcher.yaml` (new) |

## Analysis of the present code

| What was looked for | Found | In this change |
|---|---|---|
| Units with too many jobs | `watch.py`: loop, list of signals, nine conditions, ten pollers, fallback hold, own API cut, idle project, journal, sign of life | list of signals, conditions, runner, memory and sign of life leave; the rest is a later change |
| One field with two meanings | `heartbeat` says that the post is held and that its supervisor works, and the watcher writes it | two facts, two files, one writer each (D8) |
| Logic in an entry point | the conditions live inside `wait_events` as closures, so none can be tested alone | `conditions.py`, plain functions over values |
| Several implementations of one contract that differ | detectors differ in guard, log and moment of "told" | one runner gives all of them the same |
| One rule in several places | "was it told?" in `cloud`, `watch` (three), `interrupted`, `verdicts`, `stalls`, `rc`, `questions_wake` | one home, `told.py` |
| Hidden global dependencies | clock and configuration read directly in 48 and 33 modules | frozen by the check where it can see them; not repaired here |
| Interfaces without an implementation that needs them | none are added: a detector is a function that returns lines | no classes, no protocol types |
| Weak tests before moving code | no test runs the watcher with a detector that raises, or with its output closed | task 2, before any product code |

## Decisions

### D1. A ratchet, not a wall
The code does not meet the limits today, and a limit that fails at once would be switched off. The baseline accepts what
exists, by name and figure, and only lets it shrink. "Better but not recorded" also fails; otherwise a function that went
from 400 lines to 80 could grow back to 400 unnoticed.

Size is the weakest of the measures: it says where to look, not that something is well divided. The ones about separation
are the cycle, the single home of each question, the declared job and the table of signals. A sentence can lie; the check
only makes the job explicit, so that a reviewer has something to compare the code with.

### D2. One home for each question
`structure.py` holds the homes: which locks exist, what was told, is a process alive, is the project held, is the
developer present, who may be woken. `told.py` exists from this change. The others are named so that nobody adds a copy.

`Store` moves to `lock_store.py`, which imports only `util`, and the list of signals to `signals.py`, which imports nothing.
Then `told.py` and `detectors.py` are outside every cycle, and `watch.py` leaves the one it is in, because only the list of
signals and two paths of the reserve mode were pulling it; those two paths move to `told.py`, because what they name is the
memory of what was told about a reserve episode. `told.py` must not import `closable`, or it joins the cycle. `lock.Store`,
`watch.SIGNALS`, `watch.fallback_root` and `watch.fallback_watch_path` stay as names.

### D3. The runner owns the guarantees
`detectors.Round` is one poll. `run(name, detect)` keeps the detector's lines or, if it raises, writes the traceback and
keeps the failure. `finish()` prints, flushes and then saves. The lines that come out before the first poll use a round too. A detector cannot forget a guarantee it does not implement.
`Exception` and `SystemExit` are caught; `KeyboardInterrupt` is not, because it is the way to stop the watcher.

Each condition of each session is one run, so the failure costs one line. The name in `WATCHFAIL` is the detector's, and
the same class in many sessions is one line.

`signals.DETECTORS` maps each detector to the signals it may print. It is the place to look up "who decides this?". `APIERR`
(own and of others) becomes one detector with `CUT`, and the two forms of `CLOSABLE` another. `REGISTRY_BIG` enters the list.
`wait-closer` prints the same `CLOSABLE` for another session and is not in the table.

Some functions swallow their failure because `beat` or a hook also call them. They ask `detectors.running()`: inside a
detector the error goes on, elsewhere it is written down as today. A piece that is not installed answers "nothing" first.

### D4. Told after printed
`told.after(save)` runs `save` at once outside a round, so callers that are not watchers do not change. Inside one it is
kept until `finish`. What was not printed is dropped, by detector: its marks are saved if any of its lines came out, so a
detector with a memory may not mix signals that wake a guard with others that do not (tested on the table). What is only an
observation is saved at once: the first sight of the questions session, `worked` of a thread, `seen` of a quiet project. Something can be told twice (a stop between print and save) and
never zero times. Saving reads the file again under the lock and merges, so two watchers do not erase each other's
marks. In the same second both could tell the same line: accepted, because losing it is worse.

A flush that succeeds proves the line left the process, not that anybody read it. No stronger proof exists at this end. One
that fails ends the wait with exit code 1; the journal keeps only what left.

Three things are not deferred, and the specification names them. A grant of the wake budget and an approval are spent by
asking for them: the program that answers has no way to take one back. An attempt of `APIERR` is counted to know whether the
limit was reached, and with it whether there is a line. A closed output costs one of each; the mark of the error that was
told does wait for the line, so the next watcher tries again.

`ALLIDLE` asks whether a job of the project is queued, and a main requirement says that a failed answer counts as "not
queued". So a detector can also report the failure of a secondary question (`round.failed(error)`) and go on: its line comes
out, and so does `WATCHFAIL`.

**Printed is not taken.** A line can come out and its supervisor be cut or die before acting on it. A later change can tell it
again, and this one leaves the place ready: the journal of wakes keeps, by owner and time, exactly the lines that left, so the
next watcher can print again those of the last wake without touching any mark, in the round that runs before the first poll.
It is not done here because "a step of the supervisor after the line" is not enough proof: arming the next watcher is
itself such a step, so the test would always pass. It has to be shown that the notice entered the transcript and that a
step without an error followed it.

### D5. Already true at the start
Muting existed to avoid a wait that ends at once every round. A memory does it better: it survives the re-arm and knows
when the condition is due again. Key: `<owner or ->|<kind>:<subject>@<episode>`, in `announced/<key>.standing.json`.

| Condition | Needs | Episode | Repetition |
|---|---|---|---|
| `WAITING` | dialog older than `--waiting-after`; the developer not in front of it | time of the newest record | 120 min |
| `MODELSTALL` | session busy, older than `--model-stall-after`, helpers quiet too | time of the newest record | 120 min |
| `HANDOFF` | `--away-after` over 0; not busy | time of the newest record | 120 min |
| `IDLE` | guard; `--away-after` over 0; no `HANDOFF` | minute of the last activity | 48 h |
| `MODE` | live process | the mode; forgotten when seen live in a good one | 48 h |

A record without a time takes the time of its file, as today; no record at all is the episode `none`.

**One clock.** A condition never told is due. If one that repeats at 120 minutes is due again, all of them that still hold
are printed and stamped together. So N unchanged conditions cost one wake every 120 minutes, not N. `WATCHFAIL` is in the
same group. A session under a `hold` is told once per episode; it neither starts a repetition nor joins one: somebody
already decided to leave it. A mark is dropped after 48 hours only if its condition no longer holds, so a hold that is
renewed does not bring it back.

`IDLE` says that a session ended a turn, which is no fault, and `MODE` can be the developer's choice; 48 hours is how long
the memory lasts. The table is one constant in `conditions.py`, not a key of the configuration: `queued_reannounce_min`
stays about the queue.

`HUNG`, `CLOSABLE`, `SUBAGENT_SILENT` and `NOWAKE` keep what they do: polishing them here would delay
everybody. Which of them are retired, and when, is decided by the change on the inventory with its own evidence. `ALLIDLE`, `CUT` and the verdicts keep their own rules.

### D6. Pins before the knife
`test_supervisor_watch_contract.py` runs the real command and looks at the exit code, the lines and the files. It is
committed against the old code first. Cases that this change alters on purpose are written as they are today and changed
in the commit that alters them, so the difference can be read.

### D7. A memory that cannot be written
Without memory, everything is due in every wait. The first poll comes after 600 seconds or at the timeout, whichever is
first, and always before `TIMEOUT`: with the usual timeout of 600 seconds that is six wakes an hour, and signals still
arrive. Refusing to print would be the silence this change removes.

With a full disk the rest of the folder fails too: `util.hook_log` falls back to standard error and never raises, the memory
is read without its lock, and the list of finished sessions is returned even if its cache cannot be saved.

### D8. Who proves what
| Question | Fact | Writer |
|---|---|---|
| Is a watcher running? | `watching/<key>.json`: session and time | the watcher of the session that the lock names, every `--beat-every` seconds, also while it holds for a pause or a reserve episode |
| Is the post held? | the newest of that time, if it names the owner, and the `heartbeat` | nobody: `lock.held_age` computes it |
| Does the supervisor work? | the `heartbeat`, then its transcript | commands that the supervisor runs |

Not a field of the lock: the watcher would go on writing a file that belongs to the supervisor, and each minute would
rewrite the state that a command may be changing.

| Reader | Asks | Uses |
|---|---|---|
| `lock.is_stale`, `lock_still_supervises` and all that call them | is the post held? | `held_age` |
| `account-switch`: sessions to resume, and `mailbox_ids`, `lock_roles`, `lock_scopes` | is it a live supervision? | the newest of both |
| `revival`, key of an incident and "dead since" / "quiet since"; `watchdog`, the same texts; `hook`, minutes without a sign | since when? | the newest of both, so that a second death is another incident |
| `revival.dead_supervisors`, `watchdog` DEAD | no process, and since when | `held_age`, as grace |
| `revival.stalled_supervisors`, `watchdog` STALE | does it work? | `heartbeat`, transcript; "idle" and "unknown" do not count while a watcher was heard within the limit that check already has (45 minutes) |
| `reports`, `status` | shown to people | `heartbeat` |

One write of the lock stays in the watcher: adopting a session of reports, which the change `status-report-session` orders.
It never touches the `heartbeat`, and it is an entry of the baseline.

This part is written and not started: the four steps before it do not need it.

`beat_owner` goes away; `test_beat_owner_uses_the_scoped_project_key` keeps its question (each scope writes its own) over the
new file. The change `supervisor-subprojects` names that function in its text, which is corrected here. The change on the
inventory had planned a field in the lock for the same purpose; it reads `watching.heard` instead.

### D9. An observer never acts
The pattern comes from outside (see the declaration). Here the watcher does act in four places: it asks for wakes and
approvals (`FALLBACK_END`, `RCOFF`), counts an attempt (`APIERR`), adopts a session of reports, and writes the sign of life.
They stay in the baseline by name and cannot grow; the last one goes away with D8. What counts as acting is a list of calls:
a signal other than 0, a write of a lock, a notice to a person, an admission that is not a peek, `record_apierr_wake`,
`adopt_one` and `beat_owner`.

The observing modules are `watch`, `conditions`, `detectors`, `census`, `transcripts`, `human_turns`, `machine_queue`, `cloud`,
`interrupted`, `verdicts`, `closable`, `questions_wake`, `askdue`, `backlog`, `waits`, `stalls`, `reviews`, `unshown`, `actions`, `rc`
and `recycle`. **Limit:** the check reads calls by name; acting through a function of another module that is not in the
list is not seen, and a reviewer has to look for it.

"One writer" is measured by who builds the path of a file. Two paths are the same file when they have the same first name
under the state folder, which is how the state is divided. When more than one module builds it, each of them is an entry, so
no order decides who is the owner. A lock is written through `Store`, so there the call itself is counted. **Limits:** a
module that writes a path another one hands to it, a path whose first name is a variable, and commands outside the
package are not seen. Nor is a new store of "what was told" with a name of its own: the check knows today's names. Two
processes of one module can still write the same file; that is what the lock of the folder is for.

## Reuse

| Piece | Domain or common | Where it was searched and what was found | Decision |
|---|---|---|---|
| Which conditions exist, their episodes and repetitions | domain | — | own |
| Homes of each question, sentence of the job | domain | — | own |
| Import cycles | common | here: none (`ast.walk` finds the control, `scripts/toolkit/behavior_check.py`); PyPI: import-linter 2.18, grimp 3.21, tach 0.35, pytest-archon 0.0.7 | own, about 40 lines: they analyse importable packages, and that they read hooks without `.py` could not be confirmed; the validator runs with only PyYAML installed |
| Size and branches against a baseline | common | here: the ratchet of `behavior_check.py` compares tests, not code; PyPI: ruff (its marks do not stop growth), complexipy, riskratchet, CodeClone | own, about 60 lines over the same tree: none covers hooks, cycles and homes together, and three tools would mean three baselines |
| Isolation of detectors | common | here: a `try` in each caller; platform: `traceback`, `contextlib`; PyPI: pluggy, whose call loop ends at the first error | own, a few lines over the standard library |
| Memory of what was told | common | here: `cloud.announce_once`, with `lock.Store` and `util.write_json_atomic` | reuse: it moves to `told.py` and keeps its format |
| Repeating an alert that lasts | common | outside: Alertmanager has the same two ideas (a log of what was sent, an interval to repeat), as a service | the platform's pieces are enough; no service for one process |
| Separating what is observed from what is done about it | common | here: no rule; outside: Agent Orchestrator, declared below | its idea, as two entries of the own check |
| Tests at the command line | common | here: `Base` of `test_supervisor_lock.py` | reuse |

### Taken from another repository

- **Source:** https://github.com/OrchestratorInc/agent-orchestrator, Apache-2.0, commit
  `65a985b3bbc826c05b905b05559061a9674a44ce`.

| Outside file | Taken | Left out, and why | Where it goes here |
|---|---|---|---|
| `docs/architecture.md`, "Observer pattern" | idea: observing is apart from acting; one layer reduces what was seen to durable facts | its layers, its database and its services: this is one process with files | the two rules in `scripts/catalog/structure.py`; D8 |
| `backend/internal/observe/reaper/reaper.go` | idea: the observer reports facts and never writes the session; a probe that fails is reported as a failed probe, not as alive nor dead; one failure does not end the pass | the code, the timer, and the reading of many deaths at once as one outage: that one belongs to the inventory | `watching.py`, `detectors.py`, "A failed census invents no change" |

- **Notices:** none to keep; no code, text or data is copied.

## Sources on SOLID and what changed because of them

| Source | What changed |
|---|---|
| Martin, single responsibility, 2014 (blog.cleancoder.com) | a job is who asks for the change; hence the sentence of each module, not a size |
| Parnas, criteria for decomposing systems, 1972 | a module hides one decision; hence the memory's format has one owner and the pieces are not cut by stage |
| Liskov and Wing, behavioural subtyping, 1994 | all detectors keep the same promises on failure; hence the runner |
| Ousterhout and Martin, debate of 2024-2025 (github.com/johnousterhout/aposd-vs-clean-code) | small functions that depend on each other are not separation; hence `wait_events` is not cut further here |
| Feathers, characterization tests | task 2 before task 3 |

## Risks

| # | Risk | Answer |
|---|---|---|
| R1 | A condition ends every wait at once and burns the supervisor's quota | memory per episode and one clock for the repetitions; tested with three re-arms and with six hours |
| R2 | An episode that drifts repeats the same line | only recorded facts identify it |
| R3 | Moving code changes behaviour | pins first; a move and a change of behaviour never share a commit |
| R4 | A failure told in every poll | `WATCHFAIL` has the same memory |
| R5 | The four neighbouring changes meet in the same files | `watch.py` has one writer; the others give a function |
| R6 | A baseline raised without thought | it needs a reason, which stays in the file and in the diff |
| R7 | The first wait after the update has many lines | they are one wake; stated in the skill's reload notes |
| R8 | A supervisor at rest loses its post, or is woken for nothing, without the watcher's `heartbeat` | every reader is in the table of D8, with a test for each; an absent record is judged as before |
| R9 | A watcher that outlives its supervisor delays the notice of its death | at most until its own timeout, as today; the inventory looks at the process |
| R10 | A detector that hangs instead of failing still silences the others | not solved: no deadline is added here. The commands they start have their own |
| R11 | A line came out and its reader was cut, died or was emptied before acting | the repetition covers it, except for `IDLE` and `MODE`; the place for a real answer is ready (D4) |

## Rollback

Each task is one or more commits that can be reverted alone, last first. An older watcher ignores `<key>.standing.json` and
reads the other files as before, so going back needs no migration; it only mutes again. It ignores `watching/` too and goes
back to writing the `heartbeat` by itself. After a revert the baseline is
recorded again. On an installed machine, installing the previous revision is enough: the watcher notices that its
scripts changed and asks to be re-armed.

## Testing strategy

| Level | Where | What |
|---|---|---|
| Structure | `test_structure_check.py` | each deliberate violation, one at a time, and a clean tree |
| Command line | `test_supervisor_watch_contract.py` | pins, isolation, told after printed, standing conditions, sign of life |
| Command line with a broken piece | the same file | a small program loads the package, replaces one function by one that raises, and calls the real entry point in its own process |
| Table | the same file, without running the watcher | every signal has one detector; a line dropped on guard, with a made-up detector, because no real one has that case |
| Undoing | mutation by hand, recorded in `VERIFY.md` | removing the guard, saving before printing and muting at the start each turn a contract red |
| Self-test, `skill-lint`, `behavior_check` | commands | what other changes promised still holds |
| Complete suite | the cloud | asked for by whoever integrates |
