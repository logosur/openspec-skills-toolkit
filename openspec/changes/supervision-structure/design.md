# Design — supervision-structure

Paths without a folder are under `global/scripts/lib/supervisor/`.

## Source of truth

| Question | Where it is answered |
|---|---|
| What the watcher does today | the code at `235debaa`, pinned by `test_supervisor_watch_contract.py` |
| What each signal means and its remedy | the table of `global/skills/supervisa-sesiones/reference/vigilancia.md` |
| Rules the watcher already has | main specs `watch-duty-coverage`, `supervisor-wake-economy`, `session-wait-watchdog`, `machine-queue-fairness` |
| Figures of the structure | `scripts/structure-baseline.json` |
| What must not be undone | `scripts/toolkit/behaviors/supervision-watcher.yaml` (new) |

## Analysis of the present code

| What was looked for | Found | In this change |
|---|---|---|
| Units with too many jobs | `watch.py`: loop, list of signals, nine conditions, ten pollers, fallback hold, own API cut, idle project, journal | conditions, runner and memory leave; the rest in task 5 |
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

### D3. The runner owns the guarantees
`detectors.Round` is one poll. `run(name, detect)` returns the detector's lines or, if it raises, writes the traceback and
keeps the failure. `finish()` prints, flushes and then saves. A detector cannot forget a guarantee it does not implement.
`Exception` and `SystemExit` are caught; `KeyboardInterrupt` is not, because it is the way to stop the watcher.

Each condition of each session is one run, so the failure costs one line. The name in `WATCHFAIL` is the detector's, and
the same class in many sessions is one line.

`detectors.DETECTORS` maps each detector to the signals it may print. It is the place to look up "who decides this?".

### D4. Told after printed
`told.after(save)` runs `save` at once outside a round, so callers that are not watchers do not change. Inside one it is
kept until `finish`. What was not printed is dropped. Something can be told twice (a stop between print and save) and
never zero times. Saving reads the file again under the lock and merges, so two watchers do not erase each other's
marks. In the same second both could tell the same line: accepted, because losing it is worse.

A flush that succeeds proves the line left the process, not that anybody read it. No stronger proof exists at this end.

### D5. Already true at the start
Muting existed to avoid a wait that ends at once every round. A memory does it better: it survives the re-arm and knows
when the condition is due again. Key: `<owner or ->|<kind>:<subject>@<episode>`, in `announced/<key>.levels.json`.

| Condition | Episode | Repetition |
|---|---|---|
| `WAITING` | time of the newest record of the assistant | 120 min |
| `MODELSTALL`, `HANDOFF` | time of the newest record | 120 min |
| `HUNG`, `NOWAKE`, `CLOSABLE` | minute of the last activity | 120 min |
| `SUBAGENT_SILENT` | time of the last write of its file | 120 min |
| `IDLE` | minute of the last activity | 48 h |
| `MODE` | the mode; forgotten when the session is seen live in a good one | 48 h |

120 minutes is `queued_reannounce_min`, which `NOWAKE` already uses. `IDLE` says that a session ended a turn, which is no
fault, and `MODE` can be the developer's choice; 48 hours is how long the memory lasts. The table is one constant in
`conditions.py`: changing a repetition touches one line.

Cost: one wake with all the lines together on the first wait after the update, then at most one wake every 120 minutes
for conditions that nobody fixes. `ALLIDLE`, `CUT` and the verdicts keep their own rules.

### D6. Pins before the knife
`test_supervisor_watch_contract.py` runs the real command and looks at the exit code, the lines and the files. It is
committed against the old code first. Cases that this change alters on purpose are written as they are today and changed
in the commit that alters them, so the difference can be read.

### D7. A memory that cannot be written
Without memory, everything is due in every wait. 600 seconds before the first poll bound the cost to six wakes an hour,
and signals still arrive. Refusing to print would be the silence this change removes.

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
| Tests at the command line | common | here: `Base` of `test_supervisor_lock.py` | reuse |

Nothing is copied from another repository.

## Sources on SOLID and what changed because of them

| Source | What changed |
|---|---|
| Martin, single responsibility, 2014 (blog.cleancoder.com) | a job is who asks for the change; hence the sentence of each module, not a size |
| Parnas, criteria for decomposing systems, 1972 | a module hides one decision; hence the memory's format has one owner and the pieces are not cut by stage |
| Liskov and Wing, behavioural subtyping, 1994 | all detectors keep the same promises on failure; hence the runner |
| Ousterhout and Martin, debate of 2024-2025 (github.com/johnousterhout/aposd-vs-clean-code) | small functions that depend on each other are not separation; hence task 5 stops where a piece needs half the local state |
| Feathers, characterization tests | task 2 before task 3 |

## Risks

| # | Risk | Answer |
|---|---|---|
| R1 | A condition ends every wait at once and burns the supervisor's quota | memory per episode; tested with three re-arms for each of the nine |
| R2 | An episode that drifts repeats the same line | only recorded facts identify it |
| R3 | Moving code changes behaviour | pins first; a move and a change of behaviour never share a commit |
| R4 | A failure told in every poll | `WATCHFAIL` has the same memory |
| R5 | The four neighbouring changes meet in the same files | `watch.py` has one writer; the others give a function |
| R6 | A baseline raised without thought | it needs a reason, which stays in the file and in the diff |
| R7 | The first wait after the update has many lines | they are one wake; stated in the skill's reload notes |

## Rollback

Each task is one or more commits that can be reverted alone, last first. An older watcher ignores `<key>.levels.json` and
reads the other files as before, so going back needs no migration; it only mutes again. After a revert the baseline is
recorded again. On an installed machine, installing the previous revision is enough: the watcher notices that its
scripts changed and asks to be re-armed.

## Testing strategy

| Level | Where | What |
|---|---|---|
| Structure | `test_structure_check.py` | each deliberate violation, one at a time, and a clean tree |
| Command line | `test_supervisor_watch_contract.py` | pins, isolation, told after printed, standing conditions |
| Table | the same file, without running the watcher | every signal has one detector |
| Undoing | mutation by hand, recorded in `VERIFY.md` | removing the guard, saving before printing and muting at the start each turn a contract red |
| Self-test, `skill-lint`, `behavior_check` | commands | what other changes promised still holds |
| Complete suite | the cloud | asked for by whoever integrates |
