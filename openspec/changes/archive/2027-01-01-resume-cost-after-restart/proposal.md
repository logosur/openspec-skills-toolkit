# Proposal — resume-cost-after-restart

## Why

After the app or the machine restarts, sessions stayed stopped although nothing was wrong with them:

- A supervisor recycled just before has no conversation yet, so its cost read «unknown» and it waited for an approval,
  although starting clean is the cheapest wake there is.
- `resume-approval` parsed every recorded call each time, and searched all of them again for each session without turns. It
  went past the callers' limit, and a question without an answer waits. A slow target used up the whole time of each pass, so
  the ones behind it were never asked about and nobody was shown them.

## What Changes

- A session known to have been cleared is estimated as a fresh start: the largest of the first calls of its own last three
  conversations, else the 90th percentile of the first calls of the main sessions of the last seven days (five at least). The
  answer, the log and the text say so. Without evidence of the clear, or without records, it stays unknown.
- A digest per day file of the call records, private and disposable, in the piece's state folder. Same verdicts, figures and
  calibration; a file that grew is read from where it was left, and only after checking that what came before is the same.
- `admit` writes its answer before it files the waiting targets, and a caller that stops it at its limit uses an answer that is
  whole. A target that timed out on its own is asked about after the others for a day.
- `app_close_grace_min` (0: off, as before): a session in use within that many minutes before the app closed, and that has not
  run since the app came back, resumes without asking, once per closure, with its cost logged.

## What does not change

No threshold. No answer is still no wake. A refusal still refuses, an unknown cost still asks, and the memory budget and the
paused projects are asked as before.

## Impact

`global/scripts/lib/` (new `resume_digest.py`; `resume_cost`, `resume_ledger`), `global/scripts/resume-approval`,
`lib/supervisor/` (`app_death`, `resume_admit`), an optional argument in `lib/usage_watch/`, and one key of the
`resume-approval` config piece.
