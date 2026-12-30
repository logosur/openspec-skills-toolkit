# GAPS — quiet-automatic-turns

- **Date:** 2026-12-30
- **Mode:** review of the first draft of the spec against the brief and the code, before any product code
- **Reviewer:** the author. No independent reader has seen it

Gaps pending (mejora + apply): 0

## Requirements of the brief → scenarios

| # | Requirement of the brief | Scenario |
|---|---|---|
| 1a | Automatic turn: nothing visible between tools, one word at most to close | QT1.1, QT3.2 |
| 1b | Openers: notification, watcher, hook feedback, other session, scheduled wake-up | QT1.1, QT1.7 |
| 1c | Three exceptions, two sentences | QT2.1, QT2.2 |
| 2a | His turn: full answer, no commentary | QT1.2, QT1.5 |
| 2b | Spoken: shorter still | QT1.3 |
| 3a | A hook that recognises the opener, at the start of each turn | QT1.1 to QT1.6 |
| 3b | Prove which events fire; another point when one does not | design D1, QT1.7, QT3.3 |
| 4a | Read-only count per session and period, with the exceptions | QT3, QT3.4 |
| 4b | Told at the next automatic turn, with the count | QT4.1 |
| 4c | Repeated breaches reach the supervisor | QT4.2 |
| 4e | Added later: the supervisor is counted too, and its breaches leave a record another process can read | QT4.3, QT4.5 |
| 4d | No Stop blocked to rewrite a message | QT4.4 |
| 5a | Every text of ours that asks for a visible line | QT5, design D8 |
| 5b | Keep the answer to him and the ordered report | QT5.1, QT5.4 |
| 6 | Failures never hidden, tested with equal weight | QT2 |
| 7 | Replays of the two nights, 62 and 27 | QT3.1 |
| 8 | Opener × exception × voice × role × failing hook | VERIFY, first ten rows |
| 9 | Fast; tail only; errors where they can be seen | QT6.1, QT2.5 |

## Where the draft was weaker than the brief

| ID | Sev | Gap | Kind | Closed in |
|----|-----|-----|------|-----------|
| G-01 | high | Hook feedback is one of the openers of the brief, fires no prompt event, and the draft had no other point | FACT | QT1.7 |
| G-02 | high | A failure of any length was free of breach; the brief allows two sentences | FACT | QT2.2 |
| G-03 | high | An English closing with an exception was still sent back; the brief forbids that block | FACT | QT4.4. In his own turns the existing control stays: it is an earlier order |
| G-04 | high | The skill orders a report at the first tick of each wait and at each change; only the periodic one is a documented order | FACT | QT5.3, D8 |
| G-05 | high | A failed task closed in silence was only counted; nobody was asked about it | FACT | QT2.4 |
| G-06 | med | «Find every one» had no inventory, and left out skills, commands and scheduled tasks | FACT | QT5, D8 |
| G-07 | med | A hook that does not fire could not be told from a session that disobeys | FACT | QT3.3 |
| G-08 | med | An error was recorded in a file nobody is told about | FACT | QT2.5, D7 |
| G-09 | med | The commentary in his own turns was ordered away and not measured | INFERENCE | QT3.0 |
| G-10 | med | His message inside an automatic turn had no scenario of its own | FACT | QT1.5 |
| G-11 | med | The session that delivers the ordered report, subagents and headless runs would get an order to be silent | FACT | QT1.8 |
| G-12 | med | Briefs from another session and the app's own continuations were taken as his | FACT | QT1.1 |
| G-13 | med | An opener beyond the tail had no defined behaviour | INFERENCE | QT1.9 |
| G-14 | low | Breaches from before the installation would be charged to the session | INFERENCE | QT4 |
| G-16 | low | An unarchived change still asks for «what comes next» in every message (`reuse-panel-brevity`, `developer-brevity`) | FACT | QT5, D8: this change supersedes that sentence |
| G-17 | med | A breach of the supervisor was visible only to whoever ran the count | FACT | QT4.5 |
| G-15 | low | No record of the search for reuse | FACT | design, Reuse |

## Still weaker than the brief, and why

- **Obedience.** The brief asks that a session writes nothing; a hook orders, counts and insists. Nothing here prevents a text.
- **A supervisor that breaks it** has no supervisor. The record and the count show it; nothing reads them by itself yet.
- **Fixtures** fail before because the hook and the count do not exist. They do not show a model changing.
- **Stop hooks outside this repository** do not get QT1.7.
