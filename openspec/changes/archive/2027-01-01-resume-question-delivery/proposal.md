# Proposal — resume-question-delivery

## Why

An expensive resume waits for the developer's yes, and the question is asked in the project's questions session. That session
was woken only by a line of the machine's watchdog, which ends in a service log, for the project's supervisor to deliver. The
supervisor is usually one of the stopped sessions that wait for the answer, so nobody delivered it: the question never
reached him and the sessions stayed stopped.

## What Changes

- `supervisor-lock revive`, which the app runs every 15 minutes, plans the owed question as a target of its own (reason
  `resume-question`): one message per questions session that names all its batches, before the other targets.
- Before planning it, the ledger judges the sessions of those batches again: one that is back at work, or cheap now, leaves
  its batch, and a batch with nothing left to decide asks nothing.
- The sender gate lets that text cross projects, only as planned. `revive --sent` marks the batches as told.
- A project has one open batch. Several could be left open, because the queue files an item under the subproject of the
  session that adds it; they are merged, and the old ids keep working.
- A question already delivered is asked again when the app was closed with it unanswered: the process that got it is gone, or
  the one that runs now started later and never got it. Once per lost process, with the usual spacing and attempts. A dialog
  dismissed in a process that is still alive stays dismissed, and a process that does not say when it started is left alone.
- The questions session is never asked about itself, although its own resume was one of the expensive ones.

## Impact

`resume_batch.py`, the `resume-approval` command (`wake --refresh`, `--delivered`), `revival.py`, `cross-project-message-gate`, the prompt of
the app task and the supervision skill. The watchdog still writes its `RESUME-WAKE` line. Nothing changes with the
`resume-approval` piece off. A questions session without a process is started without an approval, at the cost of its own
first call: that is the price of asking.
