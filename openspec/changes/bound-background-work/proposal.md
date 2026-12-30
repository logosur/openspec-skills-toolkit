# Proposal — bound-background-work

## Why

A background job of a supervised session spent 234 minutes alive, about 210 of them queued behind another project, while
its session had nothing else to do. Every scheduled review was asked for and answered: each answer said that the job was
still queued, and each answer restarted the clock. The supervisor never got a signal about the accumulated time.

The rules in force allowed it:

- the limit counted from the last answer, never from the moment the work was asked for;
- any concrete text with the verdict `correcto` was accepted, without comparing it with the machine or with the answer
  before it, and the other verdicts had no consequence;
- a test or a build was exempt for ever, a detached job was exempt by its declared kind, and a queue counted as health;
- a wait through a command of the toolkit was no task at all;
- `queue-exit --exit other-work` was believed for two hours without looking at whether any other work was done;
- outside a git repository the watcher of the session crashed, and only a log file knew it.

The tests were green because they were written from a specification with the same holes.

## What Changes

One rule at the centre: **no session, helper or background task goes on for long without a justification that it needs
that time.** Past its limit the default is "not allowed"; only a checked, specific and time-limited justification lets it
go on, and "still queued" or "still running" is not one.

- **Age belongs to the goal.** It counts from the first request, through queues, retries and requeues. No review, test,
  queue or wait restarts it.
- **Activity is not progress.** The tool measures what the goal needed and now exists. Queue position, CPU and repeated
  text are activity. What cannot be measured is `unknown`, and unknown is due.
- **A review without progress needs a decision that was carried out**, and the tool checks it against the machine.
- **A running test or build is audited**, at 30 minutes or as soon as it doubles its usual duration. The exemption
  depends on what executes now, not on a name or a declared kind.
- **The supervisor audits by total age** whatever the session answered: new signals `TASKOVERDUE` and `IDLEWAIT`, a
  recorded action (`supervisor-lock task-action`), and a bounded Stop block while one is owed.
- **A broken watcher is a signal** (`REVIEWFAIL`), and the folder outside a repository works.
- **A check outside every session**: the machine's watchdog timer looks at every session, and tells the owner once when a
  supervisor had its chance and nothing was done.
- **`supervisor-lock tasks [--all]`** lists, read-only, each task with who checked it, when, what advanced and what was
  done, also for the tasks that ended.

## Impact

`global/scripts/lib/supervisor/`: `evidence.py` and `overdue.py` (new); `reviews.py`, `stalls.py`, `fairness.py`,
`watch.py`, `watchdog.py`, `hook.py`, `waits.py`, `settings.py`, `cli.py`. `global/hooks/task-review`,
`global/scripts/cloud-tests` (the session that requested a run), `global/config/supervision.json`, the signal table of the
skill, and the behaviour contracts. Requirements of `detect-stalled-child-agents` that allowed the case are corrected in
that change, which is not archived yet, and one of `machine-queue-fairness` is modified here.

Nothing kills a process, reorders the queue or touches the work of another project.
