# Proposal — supervision-inventory

## Why

The supervision is a list of recognisers. Each one knows one way of going wrong and says nothing about the rest, so whatever
nobody thought of looks the same as health. No piece holds the set of what is alive or owed; therefore no piece can notice
that something is missing from it.

Measured on one machine, read only (evidence in design D2):

1. 8,383 wakes of supervisors gave 6 `HUNG`, 2 `WAITLOOP`, 1 `REVIEWLATE` and no `CRASH` or `MODELSTALL`, while the owner of
   the machine kept finding hung work by hand.
2. A container stack was up in the folder of a helper that had been silent for more than 15 hours. No signal has a word for a
   container.
3. Of 54 processes in projects and outside every session, nothing listed the 12 that no known kind explained.
4. An item told four times to the same supervisor was still open after nine hours. Nobody else was ever told.
5. The watcher renews the sign of life of its own supervisor. A supervisor that does nothing looks alive.
6. Errors while reading go to a log file and count as "nothing found".

## Current and expected behaviour

| | Today | Expected |
|---|---|---|
| What is known | what each recogniser looks for | everything alive or owed, and a count of what was left out |
| Something unknown, or that cannot be read | silence | an alarm |
| Sign of life | written by the watcher, or said by the session | measured on the thing |
| An alarm nobody solves | told again to the same one | goes up to somebody who can act, and in the end to the owner until acknowledged |
| Something hung that is stopped | solved | open until its work is done again or it is written why not |
| The watching stops | nobody knows | the other layers tell |

## What Changes

One property replaces the closed list: **every live or owed thing has a parent, an owner, a deadline and a dated, measured
proof of progress. Whatever lacks one of them is an alarm.**

- **An inventory of the machine**, one row per thing: sessions, helpers, commands, processes without a session, containers, jobs,
  cloud runs, cloud sessions and the open orders of the owner. Of every project, supervised or not.
- **Observe, decide, remember and tell are apart.** A source reports facts; a look that fails is not a death; many deaths at once
  are one outage; one bad row does not stop the others.
- **One signal, `UNACCOUNTED`**, that climbs with the age of the alarm: the session, its supervisor, the task that wakes
  supervisors, the owner. The last one is repeated until acknowledged.
- **Waits come from a closed list and end.** Nobody can extend a deadline with words.
- **Stopping is not solving**, and a new try keeps the age of the work.
- **Watching in layers**: the timer, a short triage with an empty context, the supervisor. Each notices when another stops.
- **It starts in shadow**, with a date on which that ends and somebody who answers for it. The signals it covers are retired on
  written dates.

## Scope

In: finding, saying who answers, telling and climbing, on this machine.

| Out | Where |
|---|---|
| Recovering a supervisor whose turn is hung | `recover-hung-supervisor`, by another author; its interface is design D10 |
| Planting failures in a working installation to see that they are caught | `supervision-drill`, by somebody who wrote none of this |
| Judging the background work of a live session, minute by minute, with that session first | `bound-background-work` |
| Filling the ledger of orders; whether what was finished is what was ordered | `order-ledger`, `independent-acceptance` |

It never stops a process, a container, a session or a run, and never changes a queue.

## Impact

- New spec `supervision-inventory`.
- New package `global/scripts/lib/supervisor/inventory/`; one call each in `watchdog.py`, `watch.py`, `hook.py` and `revival.py`;
  `lock.py` (the sign of life, design D6); the command `supervisor-lock inventory`; the key `inventory` of
  `global/config/supervision.json`; the signal table and the deadlines table of the skill; the text of the waking task;
  behaviour contracts.
- Order of integration: `bound-background-work`, this change, `order-ledger`.

What other changes have to adjust:

| Change | What |
|---|---|
| `bound-background-work` | takes out its R11 and the limit of a session; asks this package instead |
| `order-ledger` | adds the fields of design D5 and drops its own signals (its OL1 "Nobody took it", OL5, OL7 and OL12 are raised here) |

## Accepted when

1. A thing of each kind planted on the machine has its row in the next pass, with parent and owner.
2. One of an unknown kind, and each source broken on purpose, is an alarm.
3. A hung session is told at 15 minutes, a hung supervisor reaches somebody else by 30 and the owner by 60, with the timer dead or
   alive.
4. Nothing closes an alarm but a fact.
5. A pass ends within its time and changes nothing it lists.
6. The trial ends on its date with its figures (design D11), judged by somebody who is not the author.

## Risks

Noise, load, two readers of the same thing, the change of the lock and the order of integration: design D13. What is weaker than
asked: design D12.
