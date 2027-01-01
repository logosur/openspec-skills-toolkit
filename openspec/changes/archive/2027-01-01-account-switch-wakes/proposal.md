# Proposal — account-switch-wakes

## Why

After an account switch to a plan with little quota no stopped session woke up, the supervisors included. Three admission
controls work one after the other (the waves of the plan, the approval of expensive resumes, the memory budget) and each one
alone is right; together they stopped everything:

- A supervisor was recognised by the age of its lock's heartbeat. The limit that made the owner switch had kept the
  supervisors from beating for hours, so none was recognised and the order fell back to the titles.
- A row that waited for the approval kept its place in the wave, so a wave could send nothing.
- The approval question is asked in the project's questions session, which was stopped too and often waited for approval in
  the very batch it had to present.
- The switch expired by its age alone, with rows still waiting, and nobody was told that the supervisors were still stopped.
- Remote Control came back only with a turn, at most for six sessions per switch, and a session that was resumed was never
  checked.

## What Changes

- The owner of a supervisor lock is a supervisor however old its heartbeat. Order: supervisors, questions sessions that owe a
  dialog, the rest.
- A place in a wave is only for a row that can go.
- A question nobody can present goes to one live session of its own project, and never to one of another project.
- A switch lives while rows wait, within a bound, and `done` does not close it over rows that wait for quota or memory.
- `audit`, `status` and the watchdog name the supervisors still stopped, with the reason, and the owner is told once.
- Optional, off by default (`after_switch_supervisors` of the `resume-approval` piece): after a switch, and only then, the
  supervisors resume without the approval, in waves, in their original conversation.
- A relay to a fresh session is refused when the original is awake, says so to the original and leaves no duplicate.
- Remote Control is switched on without a turn in every live session that had it, and stays listed until it reads on.

## Impact

`account-switch`, `resume_ledger.py`, `resume_batch.py`, `supervisor/handoff.py`, `supervisor/watchdog.py`, the sender gate,
`fallback-gate`, `project-pause`, the prompt hook of the question queue, the app task of the switch and their contracts. The
thresholds of the approval do not change, and nothing is approved on the owner's behalf outside the optional key.
