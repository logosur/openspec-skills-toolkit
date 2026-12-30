# Recover a hung supervisor

## Why

A supervisor can hang in the middle of a turn: its process lives, it says *busy*, and it gives no step. It cannot notice that
by itself. Today nothing outside does anything either: the task that wakes supervisors leaves out everyone who says *busy*,
and the timer takes the silence for a long turn. Its project stands still until the owner looks.

The change `supervision-inventory` finds that supervisor and says so. This one brings it back.

There is a second way to stay down. The supervisors live inside the desktop application. After a restart of a machine that nobody signs in
to there is no desktop, so there is no application and no supervisor, although the timers of the user do come back. The **second delivery**
of this change lets one supervisor without the application go on with the owner's open order until the application's one returns.

## Current behaviour

Line numbers are those of `235debaa`, under `global/scripts/lib/supervisor/`. F = FACT, read in the code or measured.

| # | Label | What happens today | Evidence |
|---|---|---|---|
| E1 | F | The waking task prints `BUSY … not woken` for a supervisor whose process says *busy*, however long it has said so | `revival.py:198`, `cmd_revive` |
| E2 | F | The timer treats a supervisor as busy when its transcript, or that of any helper, was written within its window | `watchdog.py`, `stale_reason` |
| E3 | F | A message does not reach it: a session in a turn reads it after the running tool call, which never ends | the application, design D2 |
| E4 | F | No gate looks at whether the one who integrates, deploys or writes to sessions still holds the post | `work_gate.py`, `lock.py:206-223`; the installed deploy gate |
| E5 | F | The interruption that a stop leaves in the transcript is taken for the owner writing there | `human_turns.human_input`; 91 records of 40 days, none with an author mark |
| E6 | F | Without a desktop, `app-relaunch` answers `NO-SESSION` and nobody continues the work | `global/scripts/app-relaunch`, `run_check` |

## Expected behaviour

From a last step at minute 0: usually found between 14 and 24, stopped in the next run of the task (up to 15 minutes later), and at work a few minutes
afterwards. In the worst case the owner knows at minute 56, or 67 if a whole pass of the timer is lost, that it is not recovered yet, and is told
again until he acknowledges it (design D6).
Nobody is stopped only for being silent, and a test, merge or deploy in progress is never cut, neither by the recovery nor by the end of a relief. A test past
the limit of the inventory is a hung one. No expensive conversation is woken without the owner's yes (design D20).

## What Changes

- **An examination before any act.** A closed list of findings, each with its evidence. It is done again in the second before
  the stop, and a new step ends it.
- **A stop and an exact message**, by the task that already wakes supervisors. The same session goes on: there are never two.
- **Six written steps.** Each is on disk before the next begins, so a recovery that dies halfway is taken up, not repeated.
- **Proof by results.** Neither the answer of the application nor what the supervisor says closes it.
- **Notices of its own.** What fails is told again until the owner acknowledges it, also when the inventory has closed its row.
- **A budget that alarms.** One attempt at a time, at most three in 24 hours for a project. Beyond that nothing is stopped,
  looking goes on and the owner is told.
- **What was running is not lost.** It is saved before the stop and named in the message.
- **Whoever lost the post does not act for it.** A replaced supervisor, and a helper left behind by a recovery, keep their work
  and do not integrate, deploy or write to sessions.
- **A cold supervisor stays asleep until the owner says yes.** A new hook blocks what would open a turn in it by itself, and its message delivers what
  was blocked. Nothing is stopped where a probe has not shown, with the versions and the hook in use, that nothing gets round it.
  The event does not say who opened the turn, only its text does. So today, with several ways not seen yet, nothing is stopped and he is only told;
  once they are proven, that remains for a supervisor with a wake of its own pending if that way is not.
- **A switch of its own**, `recovery.mode`: `off`, `look` (shipped), `on`.

**Second delivery**

- **A relief in shifts.** With the application missing, no desktop and an open order of the owner, the existing user timer starts one
  headless supervisor at a time.
- **One post, one holder.** The lease is the supervision lock itself; the application's supervisor cannot act for the post while it lasts,
  and gets it back when it can work again.
- **Both answers to the question of costs.** Whether these starts need the owner's yes is decided by the gate that exists. If he keeps his rule, the
  relief starts for a large conversation only with his yes given in advance; as shipped it does not.
- **Its own switch**, `relief.mode`, shipped in `look`, and first only for a throwaway project.

## Scope

| Out | Where, or why |
|---|---|
| Finding that a supervisor is hung, its limits, telling the owner again and the acknowledgement | `supervision-inventory` (its D7, D8 and D10) |
| A dead supervisor, one at rest with its turn cut, one paused for the usage limit | `revive`, unchanged |
| A hung session that is not a supervisor | its supervisor, which can already stop it |
| A supervision without its session (`vacant`) | the owner: no session can be opened without a person (design D2) |
| Opening the desktop by itself, or telling the owner outside this machine | his decision: a password on disk, or an account |
| Provoking the failure on a working installation | somebody who is not the author, with the plan of `VERIFY.md` |

The recovery kills no process; the relief ends only its own unit. No hook, permission or approval is relaxed: every change to a hook refuses more.

## Impact

- New specs `supervisor-recovery`, `supervision-held-post` and, for the second delivery, `supervision-relief`.
- Second delivery: new package `global/scripts/lib/supervisor/relief/`, one call in `watchdog.py` and `revival.py`, the field `relief` of the lock,
  the command `supervisor-lock relief`, the key `relief` and `resume-approval estimate --fresh`. It is integrated after `order-ledger` and the change
  that makes `beat` write the machine of the lock.
- New package `global/scripts/lib/supervisor/recovery/`; one call each in `revival.py`, `watchdog.py` and `human_turns.py`; `lock.py` (`reclaim`
  remembers whom it replaced); the command `supervisor-lock recover`; the key `recovery` of `global/config/supervision.json`; a check in
  `global/hooks/supervised-skills-gate`, and `stop_session` in its matcher (`global/settings/hooks.supervision.json`); `resume-approval admit
  --as-stopped`; the new hook `global/hooks/recovery-hold` with its entry in the same settings; `stopped.py`, that does not take what a stop writes
  for activity; the notice of the timer about a silent supervisor; the text of the task `reanimar-supervisoras`; the supervision skill; behaviour
  contracts.
- Integrated after `supervision-inventory`. Without it there is no row to act on, and this change does nothing and says so.

## Accepted when

1. A hung supervisor, provoked by somebody who is not the author in a project made for it, gives results again with nobody helping, before
   minute 60 in the usual case; and in every case the owner knows before 60 if it does not, or by 67 if a whole pass of the
   timer is lost.
2. The same with a hung session under it: its supervisor, once recovered, solves it first; the same times.
3. A supervisor with a test, a merge or a deploy that works is not stopped.
4. A recovery that fails, stays unknown or runs out of budget reaches the owner before minute 60, or by 67 if a whole pass of the timer is lost.
5. Everything that was running before the stop is accounted for after it.
   No conversation over the threshold of the gate of costs woke without the owner's yes, neither by a message nor by itself. Three exceptions are known and
   declared (design D12.12, D12.16, D12.17): a machine so loaded that the hook does not end in 120 seconds, an automatic text of plain words that
   nobody had seen before, and a program that passes as a person at a terminal. If it
   is seen he is told, and nothing else is stopped.
   What he typed in a stopped supervisor got in, whatever failed.
6. Second delivery, on a throwaway project: with the application taken for missing, one relief moves its open order; when its supervisor
   returns it gets the post back, and at no moment did both act.
