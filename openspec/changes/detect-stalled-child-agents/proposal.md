# Proposal — detect-stalled-child-agents

## Why

A helper of a child session can spend most of an hour in waits of a few minutes each (a service that does not start,
then the machine queue) and nobody notices:

- `SUBAGENT_SILENT` reads only the helpers of the session that owns the lock.
- `HUNG` takes the newest activity among the main thread and every helper, so one that writes hides the others.
- Both measure silence. A wait cut into bounded pieces writes to the transcript at every piece.
- `timeout N script.sh`, where the script asks for a heavy-job slot, spends N in the queue and dies before it starts.
- The skill asks to verify what is said to be done, not what is said to be running, and nothing obliges the session that
  launched a task to look at it.

## What Changes

- **The session that launches background work reviews it.** At `task_review_min` (15) minutes, and every 15 after, each
  helper or background command that is not really running a test or a build has to be asked or read, judged and recorded
  with `supervisor-lock review`. Activity does not count as a review. The notice brings facts (time alive, minutes in
  waits, newest progress, what it does now) and hints of a loop or a dead task.
- New hook `task-review`: `watch` sleeps in the background without spending tokens and wakes the session when a review is
  due (`asyncRewake`); `gate` holds the end of a turn with a review due, or with live work and no watcher, twice at most.
- The supervisor is the backup: `TASKREVIEW` for its own tasks through its own `wait`, and `REVIEWLATE` (`TASKOVERDUE` since `bound-background-work`) for a session that
  left a review unattended for `task_review_grace_min` (10) more minutes.
- `WAITLOOP`: a session whose own thread only chains waits, which cannot review itself.
- `supervisor-lock waits --agents` lists every live thread with its newest progress and what it waits for.
- `heavy-job-gate` denies a `timeout` around `heavy-job run|hold`, also through a script, and names where the limit goes.
- A command that is still running `cloud-tests request` is not a dead wait yet.
- The rule on subagents and the skill references say who is responsible, and briefs to child sessions include it.

## Impact

`global/scripts/lib/supervisor/` (`reviews.py`, `stalls.py` new; `watch.py`, `waits.py`, `cli.py`, `settings.py`),
`global/hooks/task-review` and its wiring, `global/scripts/lib/heavy_job_classifier.py`, `global/hooks/heavy-job-gate`,
`global/config/supervision.json`, one global rule and the references of `supervisa-sesiones`. One sleeping process per
session with live background work, none without it. `task_review_min: 0` turns the reviews off.

Limits: a session blocked by a helper in the foreground cannot review it until it returns, so there only the backup
signal works; a session without supervision has no backup; the record proves that something concrete was written, not that
the helper was asked.
