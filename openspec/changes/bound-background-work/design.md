# Design — bound-background-work

Rn is a requirement of `specs/bounded-background-work/spec.md`. Minutes are of the defaults.

## Reuse

| Piece | Domain or common | Where it was searched and what was found | Decision |
|---|---|---|---|
| Limits, what is progress, what closes a case, who is told when | domain | — | own |
| Which processes a task has, whether a runner executes | common | this repository: `waits.Snapshot`, `reviews.tests_in` | reused |
| Reading what a thread did | common | `stalls.scan`, `transcripts` | reused; the scan gains `whole` and the end of each call |
| A state file with a lock | common | `reviews.State` | reused for the goals of a project |
| State of a cloud run or a detached job | common | `waits.cloud_run_state`, `waits.detached_state` | reused |
| Holding a turn a bounded number of times | common | `waits.bump`, `hook.first_block` | reused |
| Usual duration of a test | mixed: "twice" is domain; the record is common | history of `heavy-job`: keyed by label, and only 60 of 3,074 test runs had three earlier ones with the same label; the standard library has the median | the goal keeps the durations of its own finished runs |
| Finding counters and new lines in an output | common, a few lines | standard library (`re`, `zlib.crc32`) | written here |

## D1. The goal and its ledger (R1)

One file per project, `reviews/goals-<key>.json`. An entry has the tries that were cut (`end`, seconds, session), the notices
given, the live try and the durations of the last ten runs that ended by themselves. A try counts for the next one when it was
cut before that one started, so two copies that run at once do not add up. An entry without news is dropped after
`goal_memory_min`; the durations after 30 days.

How a try ended is read from the notice the CLI writes with its task id: `stopped`, `killed`, failed without a code, code 75, 76,
79 or 124, or 128 and above, is a cut. Any other code is a result, a failure too: a test that fails gave its answer. Without a
notice within 5 minutes it is a cut. When the process of its session is over, all that it had alive is a cut.

The command is taken without a leading `cd`, `heavy-job run … --`, `timeout`, `nohup`, `env`, assignments and redirections, and its
numbers and ids become `#`. A helper relaunched with another title is another goal: only `--by` links them.

## D2. The steps

| Minute | Work that is not a running test | Running test or build (its own time) |
|---|---|---|
| 15 | session: first review | nothing, unless it doubled its usual duration or repeats itself |
| 25 | session: second, if nothing had been measured at the first | nothing |
| 30 | limit: session and supervisor | the same, when its usual duration is not known |
| every 15 | the same, until something changes | the same |
| 120 | limit whatever was declared | the same, in total age |

A first approval without progress is accepted because a queue of 15 minutes, or a slow start, is normal; the look at 25 leaves
time to act before 30, the limit.

## D3. Exits of `supervisor-lock review --task <id>`

| Way out | Accepted when the program sees | Until |
|---|---|---|
| none: it ended by itself | its notice, or its helper finished | – |
| `--exit cloud --run <id>` | the run queued or sent in the ledger of the project | it leaves the air |
| `--exit park` | other progress of the session (R8) | that stops, or 120 minutes |
| `--expect-min N` | new progress (R6) | N |
| `--exit replaced --by <id>`, only once cut | a live task of the project, a detached job that is not dead, or a cloud run | closed |
| `--exit not-needed --reason`, only once cut | a reason that names something of the task | closed |

Each look checks `cloud` and `park` again. A plain `kill` is always possible and is never a way out by itself.

## D4. Who extends (R6)

The session that asks is the one in `CLAUDE_CODE_SESSION_ID`. It is "another party" only when it is not the session of the task
and supervises that project. Without that variable it is taken for the interested one.

## D5. The last progress of a session (R11, R12)

The newest of: progress of its thread and of its helpers, `advanced` of its tasks, and the start of its present stretch of
activity (the first record after a silence of an hour), so that a session that has just been woken is not told at once. A message
of the owner counts as a start too.

For idleness only the opening of the turns matters: a turn opened by a hook or a review, in which no work was done, is skipped.

## D6. The supervisor (R9)

`reviews.poll` already looks at every session in each round of the watcher. It adds the line, and writes what is open to
`reviews/owing-<key>.json`, because the end of a turn cannot look at the machine. That file is used while it is less than 15
minutes old.

## D7. Modules

`global/scripts/lib/supervisor/bounded/`, each with one job:

| Module | Its job |
|---|---|
| `goals.py` | says which work is the same, and keeps its tries |
| `progress.py` | says when something last advanced |
| `limits.py` | says the age, the limit and whether a review is due |
| `exits.py` | says whether a way out is true |
| `standing.py` | says whether a session stands still or only answers |
| `overdue.py` | writes the lines and holds the turn of the supervisor |

`reviews.py` keeps the list of tasks, the texts for the session and the command. None of the modules imports it: what they need of
it arrives as an argument, so the import cycle of the package does not grow.

## D8. The numbers

| Key | Default | Why |
|---|---|---|
| `task_review_min` | 15 (as before) | ordered, for what is not a test nor a build |
| `task_recheck_min` | 10 | puts the second look at 25, five minutes before the limit |
| `task_hard_limit_min` | 30 | the longest ordered time for work that is not a test; of 2,107 such jobs, 3 passed it |
| `task_max_min` | 120 | none of 3,074 tests and builds passed it |
| `service_max_min` | 240 | half a working day: a server that is still needed is declared again by the supervisor |
| `other_work_idle_min` | 15 | one review period without work is not "other work" |
| `no_progress_min` | 60 | ordered |
| `goal_memory_min` | 1440 | work dropped yesterday and asked for today is still the same |
| `task_review_grace_min` | 15 (was 10) | with 10, `REVIEWLATE` would come at 25, before the limit that replaces it |

## D9. Where it is weaker, and why

1. **Unread output of a hung test.** A test that repeats its text with new words passes for progress, and its session can take it
   to 120 minutes. The words are not understood by the program.
2. **`not-needed` is a sentence.** Nothing can measure that nobody needs something. It is refused when generic, it is written to the
   log with its session, and it only closes what is already dead.
3. **A silent command that does work** cannot get more time from anybody when its output is readable and empty: it has to be parked,
   moved or split. Taking processor time as progress would let every loop through.
4. **A helper with a new title** is new work unless `--by` links it.
5. **Queued work of a session with nothing else to do** reaches the supervisor at 30 like the rest, not sooner.

## D10. Covered by the inventory

Sessions that hang themselves, orphans, silence during reserve or pause, the timer, cloud sessions and other machines, the notice to
the owner, and the listing of everything alive with who answers for it. This change writes no row and reads no timer.

## D11. Alternatives left out

- **Stopping what passes its limit.** The one mistake it makes destroys work.
- **Judging with a model.** The failure was a wrong judgement repeated 17 times, not the lack of one.
- **A limit from the last progress instead of the age.** Any new line would move it, which is how it failed.
