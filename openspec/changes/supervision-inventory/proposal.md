# Proposal — supervision-inventory

## Why

The supervision is a list of recognisers. Each one knows one way of going wrong and says nothing about the rest, so whatever
nobody thought of looks the same as health. No piece holds the set of what is alive; therefore none can notice what is missing.

Measured on one machine, read only (design D2): 8,383 wakes of supervisors gave 6 `HUNG` and 2 `WAITLOOP`, while the owner of the
machine kept finding hung work by hand; a helper silent for more than three hours is not looked at any more; one cut by an error
of the API counts as finished; the watcher renews the sign of life of its own supervisor, so one that does nothing looks alive; and
errors while reading count as "nothing found".

## Current and expected behaviour

| | Today | Expected |
|---|---|---|
| What is known | what each recogniser looks for | every session, helper and background process, and a count of what was left out |
| Something unknown, or that cannot be read | silence | an alarm |
| Sign of life | written by the watcher, or said by the session | measured on the thing |
| A hung session | often found by the owner | its supervisor at 15 minutes, with a watcher alive |
| An alarm nobody solves | told again to the same one | the owner of the machine, until it is solved |

## What Changes

**Every live thing has an owner, a deadline and a dated, measured proof of progress. Whatever lacks one of them is an alarm.**

- An inventory of the machine, one row for each session, helper and background process, of every project, supervised or not.
- One signal, `UNACCOUNTED`, to the supervisor, and one grouped notice to the owner while it is open.
- Waits come from a closed list and end. Nobody extends a deadline with words.
- It ships `off`; `shadow` writes what it would have told; `on` project by project.

## Scope

This is the first of two deliveries. The second, in `tasks.md`, adds what is not a session, a helper or a process, and what is owed.

| Out | Where |
|---|---|
| Containers, the queue, the cloud, the orders of the owner; what is owed after something was stopped; the waking task as one more step; retiring the signals it covers | second delivery |
| Recovering a supervisor whose turn is hung | `recover-hung-supervisor`; its interface is design D8 |
| The time limit of the unit of the timer, and starting it again | a change of its own |
| Planting failures in a working installation | `supervision-drill` |
| Judging the background work of a live session, with that session first | `bound-background-work` |

It never stops, restarts nor changes anything it lists.

## Impact

- New spec `supervision-inventory`; new package `global/scripts/lib/supervisor/inventory/`; one call each in `watchdog.py`,
  `watch.py` and `hook.py`; the command `supervisor-lock inventory`; the key `inventory` of `global/config/supervision.json`; the
  signal and deadline tables of the skill; behaviour contracts.
- No specification in force changes: no signal is retired and no lock changes.
- No other change has to be integrated before. `bound-background-work` can leave to this one its limit of a session.

## Accepted when

1. A session, a helper, a helper of a helper, a command and a process without a session have their row in the next pass.
2. Each of them, hung on purpose, is in alarm in its time, and so is an unknown kind and each source broken on purpose.
3. A hung session reaches its supervisor at 15 minutes; a hung supervisor reaches the owner within 60, with the timer alive.
4. Nothing but a fact closes an alarm.
5. A pass ends within its time and changes nothing it lists.

## Risks

Design D11. What is weaker than asked: design D10.
