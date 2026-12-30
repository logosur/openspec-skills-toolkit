# Design — bound-background-work

## D1. The clock

`asked` is when the goal was first asked for. A goal is identified, inside one session, by the target of a canonical wait
(`job:<id>`, `run:<id>`), else by the `--label` of a heavy job, else by the command without what changes from one try to
the next (numbers, ids, blanks, a leading `cd`). A new task takes over the age, the reviews and the decisions of an
earlier one with the same goal that ended less than `goal_memory_min` minutes before **with its goal unmet**: it never got
its turn, whatever the session did meanwhile; or it failed or was stopped and the session changed nothing (no file written,
no work command) in between. A test run again after an edit is a new goal: otherwise ten quick runs of a normal fix cycle
would read as one long task.

A command inside a helper has its own clock too: the helper is due when the command it is running is `task_review_min`
minutes old, although the helper was reviewed a moment before that command started.

Every deadline is a moment computed from the clock (`asked + limit`), never "when somebody looked". So a machine that
slept, a dead watcher or a late poll do not move it.

## D2. States

| State | How the tool knows | Kind of limit |
|---|---|---|
| `testing` | a test runner or a compiler executes now in the process tree of the task or of the job it waits for; or a cloud run that was dispatched and whose session is seen working | test limit |
| `queued` | a `heavy-job run` with no child process, a detached job not admitted, a cloud run `queued` | normal |
| `waiting` | a wait whose target is neither running nor queued, or cannot be told | normal |
| `running` | any other live command, helper or job | normal |
| `finished` | the target of a wait is over, or the task ended and its session wrote nothing since | due |
| `dead` | the shell has no child left, the job's runner is gone, the helper's command has no process | due |
| `service` | a program that stays up by design (`stalls.SERVICES`, `heavy-job hold`) or a watcher of the supervision | none by age |

A label, a script name or `--kind` never gives `testing`. A `sent` cloud run that no fresh reading confirms is `waiting`.

**A test without progress loses its exemption.** When its output can be read, shows nothing new for `task_review_min`
minutes and its processes used no CPU meanwhile, it is treated as any other work from there on. That is how a build that
waits for a lock and a stuck suite are found before the test limit.

## D3. Progress

Measured by the tool, for commands and jobs on the files their processes write as standard output (or the job's log):

- **advanced**: a line that was not there before once numbers and ids are taken out, a higher `n/m` or percentage, or more
  test dots; for a helper, a file written or a work command that ended, unless it repeats the same order or the same
  error; for a job that was queued, being admitted;
- **none**: the output can be read and brings nothing new and no CPU was used, or it repeats itself; anything queued,
  finished or dead;
- **unknown**: the output cannot be read (a pipe), or it is silent while CPU is used, or a helper only reads.

Queue position, CPU and repeated text are shown as activity and never as progress. CPU is only used in the other
direction: no CPU and no output together mean `none`. Text about waiting (`position 4 of 9`, `attempt 3/10`) never counts.

## D4. The steps of one task, and who is responsible at each

| Minute (defaults) | Step | Responsible |
|---|---|---|
| 15 | first check due | the session that launched it |
| 20 | the turn of the session is over and all it has is queued or waiting | the supervisor (`IDLEWAIT`) |
| check + 10 | second check, when the first found no measured progress | the session |
| check + 15 | next check, when there was progress | the session |
| 30 | nobody checked, or no progress and no decision in force | the supervisor (`REVIEWLATE`, `TASKOVERDUE`) |
| every 15 after | the same, until a real action is recorded or the task ends | the supervisor |
| supervisor's step + 30 (60) | nothing was done | the owner, one desktop notice |
| 120 | total age, whatever was answered and even if it advances | the supervisor (`TASKOVERDUE`) |

One step has one responsible session. Once a step belongs to a living supervisor, the session is not woken for it again.

For a running test or build the first check is at 30 minutes of execution, or at 15 if it already doubled its usual
duration, then every 30; the supervisor's step comes 15 minutes after a missed check, as for any other work.

## D5. What a review has to contain

`correcto` alone is accepted when there was measured progress since the last check, or on the first check of work that is
queued, waiting or cannot be measured. It is refused when the machine says otherwise (dead, finished, repeating the same
order, running with neither output nor CPU), and on a second check without measured progress. Any other verdict, and a
second check without progress, need `--action`, and the tool verifies it:

| Action | Verified by |
|---|---|
| `cloud` | `--run` exists in the ledger of the project, and the local task is gone in `task_action_grace_min` |
| `relaunched`, `split`, `stopped`, `parked`, `collected` | the task is gone in `task_action_grace_min` |
| `redirected` | only for a helper; the next check is `task_recheck_min` later and needs measured progress |
| `other-work --until` | the session or a helper of it really works, from the answer to the cut-off (D6) |
| `wait --until --start` | once per goal, at most `task_supervisor_after_min` ahead, with the estimated start |

`wait` is also accepted for work that measurably advances, up to `task_cutoff_max_min`, with another reason each time; and
it is refused when the holder of the slot does not exist. After two void decisions for one goal, a new one no longer holds
back the owner's notice: only the end of the task does.

A decision that is not carried out is void: the review is due again at once and the supervisor's step stands. The reason
of a decision cannot be used twice for the same goal.

## D6. "I am doing other work" is checked

It is void when `task_action_grace_min` minutes after the answer the turn of the session is over and it has no live helper
nor other running task, or when nobody in the session did any work (a file, a commit, a work command that ended) for
`other_work_idle_min` minutes. The same check voids `queue-exit --exit other-work` of a supervisor.

## D7. The supervisor

`TASKOVERDUE`, `IDLEWAIT` and `REVIEWLATE` name the session, the task, its age, the last progress, the reviews and, for a
queue, who holds the slot and since when. They are answered with `task-action --target --task --action --reason`, under the
same verification as the session's. Owed answers are cached for the Stop hook, which holds the turn
`waits_stop_blocks_max` times for each one and then lets go: the desktop notice is the way out of a supervisor that does
not answer. A valid `queue-exit` for the same job counts as the answer.

A supervisor's own tasks have the same clocks. The other party is the machine's watchdog.

## D8. The machine's watchdog

The existing timer (`supervisor-lock watchdog --notify --nudge`, every 10 minutes) does one more thing: it looks at every
live session of the machine with the same functions, so a dead supervisor or a dead watcher changes nothing. It never
answers for anybody. It sends one notice per task and renewal, at most three per pass, and none for a paused project, a
fallback episode, a session the owner drives or a standby machine. Work that measurably advances is not told to the owner
before the total limit.

## D9. Failures are visible and never wedge a session

A crash of the hook, an unknown exit code, or a gate that ran out of time leaves a mark next to the review file. The
supervisor's watcher and the listing turn it into `REVIEWFAIL`; the next healthy run removes it. A session whose turn is
over for `watcher_silent_min` minutes with live work and no watcher gives the same signal, which covers a watcher that died
without a word. The hooks still end with 0: the turn goes on.

## D10. The numbers

| Key | Default | Why |
|---|---|---|
| `task_review_min` | 15 (as before) | stated by the owner for work that is not a test or a build |
| `task_recheck_min` | 10 | without progress, the decision has to be carried out by minute 30, so the second check has to come before it |
| `task_review_grace_min` | 15 (was 10) | puts the supervisor's step at 30, one full review period after the session's |
| `task_supervisor_after_min` | 30 | the age at which "no progress and no decision" is the supervisor's |
| `task_idle_signal_min` | 20 | five minutes for the session to answer its own check; after that an idle session only wastes the time |
| `task_action_grace_min` | 5 | time to stop a process and start its replacement |
| `task_signal_repeat_min` | 15 | one review period; two repeats fit before the owner's notice |
| `test_review_min` | 30 | audit of a running test or build |
| `test_overrun_factor` | 2 | twice the usual duration is no longer a normal variation; under 15 minutes nothing is asked |
| `test_review_cap_min` | 120 | a documented duration may raise the audit up to here, never remove it |
| `task_cutoff_max_min` | 60 | the longest cut-off of `other-work`: four review periods |
| `other_work_idle_min` | 15 | one review period without any work is not "other work" |
| `goal_memory_min` | 60 | a goal that was dropped for longer than the longest cut-off is asked for anew |
| `task_max_age_min` | 120 | eight review periods. Work that advances and was checked eight times still needs one look from outside |
| `owner_notice_after_min` | 30 | the supervisor was told at 30 and 45 and did nothing: at 60 it has failed |
| `watcher_silent_min` | 15 | one review period without a sign of life |

`usual duration` is the median of the finished jobs of the same project with the same label, else of the same kind, from
the history of `heavy-job`, with at least three of them; without data the limit is `test_review_min`. A documented longer
duration is `review --expect-min N --source <file>`: the file must be committed in the project and carry the number in a
line that names a word of the command.

## D11. Differences with the acceptance cases

- **T8, T11, rule 4 "tests found by 30".** Met through the lost exemption (D2) when the output can be read. A stuck test
  that keeps using CPU, or whose output goes through a pipe, is found by its audit at 30 and reaches the supervisor at 45,
  not at 30: the tool cannot tell it from a long test, and both told at once would be two alerts for one step (N12).
  T8 also asks for the name of the stuck test: the text gives the last line of the output; the tool does not parse names.
- **Rule 5 for a test that is seen executing but whose output goes through a pipe.** The state is known (a runner executes),
  only its progress is not, so it keeps the audit at 30. When it cannot be told what executes, the name of the command
  gives nothing and the check is at 15.
- **"Repeats the same answer" while the work advances.** The first answer is true and needs no action (rule 3). The same
  words a second time are refused, and the supervisor hears 15 minutes after that, at 45, not at 30.
- **Progress against the goal.** The tool reads new results; it cannot judge that they are the results the goal needs.
  That comparison is what the reviewer writes, and the total limit is the net under a wrong one.
- **Q8.** Whether another place can run the job is not decided by the tool: the text says when the project has a cloud
  recipe, and the answer has to be an action in any case.
- **Rule 6 for a supervisor's own tasks, "someone else by 30".** The watchdog runs every 10 minutes: it records the missed
  check between 30 and 40, visible in `tasks`; a person is told at 60. No second session exists that could be woken.
- **T4 (a helper on the wrong thing).** The tool shows the assignment and the latest orders; only the reviewer can compare.
- **T12, N8.** Nothing tells a deploy from other work. It is reviewed by reading, and no text of this change asks to kill it.
- **N7 "still needed and responds".** A service is listed and never judged by age; whether it responds is not measured.
- **B12.** An open dialog is the case of `WAITING` and `ask-queue`; its task keeps its own clock here.
- **S1.** Existing signals (`NOWAKE`, `HANDOFF`, `CLOSABLE`, `CUT`) look at idle sessions; the listing shows them, and no
  new signal is added.
- **S8.** A process launched outside the normal way is only listed (`ORPHAN`) when it carries the session in its environment.
- **S10.** Ages come from the wall clock, so they are not reset; a real suspension was not observed.

## D12. Alternatives not taken

- Stopping an overdue task automatically: a deploy or a migration would be cut in the middle, and the owner of the work is
  a session that can read it.
- Asking a model to judge each task: it costs a turn per task and period, and the case was a wrong judgement, not a lack of
  judgement.
- A second timer: the watchdog already runs outside every session.

## D13. Case matrix

Rows are generated by the tests as task type × state × reviewer × age and compared with these rules, which do not come from
the implementation. "Session" and "supervisor" say who has been told by that age.

| State | Type | 9, 14 | 16 | 29 | 31 | 61 |
|---|---|---|---|---|---|---|
| queued | all | nobody | session | session | + supervisor unless decided | + owner unless decided |
| running, advances | test, build, confirmed cloud run | nobody | nobody | nobody | session | supervisor if never checked |
| running, advances | the rest | nobody | session | session | supervisor if never checked | the same; never the owner |
| running, no progress | all | nobody | session | session | + supervisor unless decided | + owner unless decided |
| looping, dead, finished | all | nobody | session | session | + supervisor unless decided | + owner unless decided |
| executes, its output goes through a pipe | test, build | nobody | nobody | nobody | session | supervisor if never checked |
| cannot be told | all | nobody | session | session | + supervisor unless decided | + owner unless decided |

At 29, a session that only waits (queued work, a cloud run) may already have been told to its supervisor (`IDLEWAIT`).

"Decided" is the reviewer who checks and acts. The other five (checks and does not act, repeats the answer, answers what is
false, never checks, is dead) are not decided. For a reviewer who is the supervisor, its own watcher takes the place of the
session and the watchdog the place of the supervisor.

Impossible or merged combinations:

| Combination | Reason |
|---|---|
| test or build × queued | it is not executing: the row "queued" covers it |
| helper × unreadable | its transcript is always readable; one that only reads files is `unknown` |
| helper × killed by a restart | its thread dies with the process of the session: it is the row "finished" of its session |
| cloud run × looping | the tool sees the run, not its text |
| any × "gives a false answer" when it advances | the claim is then true |
| paused, fallback × any | silent, one case each |
| session without a supervisor × supervisor's step | nobody is there: the session is asked again, and the owner at 60 |
