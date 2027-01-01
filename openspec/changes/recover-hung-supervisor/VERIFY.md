# VERIFY — recover-hung-supervisor

> **Date:** 2026-12-30. Plan written before the code; "Result" is filled with what was run. All pending.

Tests in `scripts/toolkit/tests/pieces/`: `rules` = `test_recovery_rules`, `run` = `test_recovery_run`, `wiring` = `test_recovery_wiring`,
`post` = `test_held_post`, `relief` = `test_relief_rules`, `shift` = `test_relief_run`.

| Id | GIVEN / WHEN / THEN | Proof | Result |
|----|---------------------|-------|--------|
| V-01 | R1: hung with nothing else / examined / `hung`, one attempt | rules, run | pending |
| V-02 | R1: each finding alone, and two at once / examined / the first in the order, no stop, same age | rules, run | pending |
| V-03 | R1: open merge without process; merge below the session; merge of another session / examined / passes, holds, passes | run | pending |
| V-04 | R1: rows `no-product`, `approval`, `dead`, `vacant`, `no-watcher`; list unreadable or of another format / run / as said | rules, run | pending |
| V-05 | R2: a step, another start, not in a turn, before the stop / `--begin` / no order to stop. The same two readings again and again / no step, it goes on | run | pending |
| V-06 | R2: a step between stop and end / `--answer` / `false-stop`, told | run | pending |
| V-07 | R2: `stop_session` from the task: without attempt, with it, too old, for another session, with the check broken; a run of the task in three folders, known by the tag or only by the record; the tag after a reminder of the system, and quoted in the middle of a text; another session in the folder of the global configuration; caller that cannot be read / hook / refused, passes, refused, refused, refused; refused in all; as today; refused. The matcher of the settings has the tool | wiring | pending |
| V-08 | R3: success said and same turn / 60 s / `not-executed`, no message | run | pending |
| V-09 | R3: each answer of the application and an unknown one / `--answer` / table D6 | rules | pending |
| V-10 | R3: the run dies after each of the six steps / next run / goes on, one stop, one message | run | pending |
| V-11 | R3: switch off, budget out, another reason to wake, pause, with a message owed / run / goes, goes, only this text, held and told | run, wiring | pending |
| V-12 | R4: background, helpers, changed files, open merge / recovered / all in the message, nothing changed on disk | run | pending |
| V-13 | R4: 40 things / message / at most 2,500 characters, says how many are missing | rules | pending |
| V-14 | R5: words only; words and a watcher with an alarm, with an open order, without the file of orders, with a saved thing not accounted for; orders without product; product; end of turn with watcher and nothing left to do; a late product / time passes / `still`, `no-result` in the four, `no-result`, `recovered`, `recovered`, notice closed | rules, run | pending |
| V-15 | R5: failure at each step, waiting its turn, task that never runs; timer 10 with a delay of up to 1, task 15, every offset / simulated clock / recovered or the owner told before 60; with a whole pass lost, by 67 | run | pending |
| V-16 | R6: four in a day; what does not count; three at once; budget again; `--rearm` without the owner / as said | rules, run | pending |
| V-17 | R7: interruption of an attempt, another one, one after a run that died; each gate that reads presence, with and without it / as said; same or stricter | wiring | pending |
| V-18 | R8: three modes, in the list and out, inventory `on` and in shadow, unknown value / run / as said; `targets` never has it | run, wiring | pending |
| V-19 | R8: file of attempts that cannot be written / `--begin` / no stop | run | pending |
| V-20 | P1: each act of the post by a replaced session; its own work; the same session again; the owner; lock unreadable / hook / as said | post | pending |
| V-21 | P2: helper left behind: push, answer, kept by its supervisor, kept by another / hook / as said | post | pending |
| V-22 | L1: all conditions, and each one failing / tick / starts; does not, with its reason | relief, shift | pending |
| V-23 | L1: two projects, shipped configuration / ticks / turns, one at a time; nothing starts | shift | pending |
| V-24 | L2: two ticks at once; application back before the entry; first call seen by a hook; 40 minutes without a beat; unit that cannot be asked / as said | shift | pending |
| V-25 | L2: each act of the relieved supervisor, with and without the owner there; reading; `acquire` and `reclaim` / refused, passes, `HELD` | post | pending |
| V-26 | L3: application back, also with a gate that says wait; does not end; merge, test within its limit, test past it, unreadable; more than 30 minutes; what is left of the relief / as said | shift, post | pending |
| V-27 | L4: useful, two that only touch the register, deploy at minute 49, test battery from 45 to 130, timer dead, `--end` with a test below, unit without limit of time, restart in the middle, end of the turn with the hook unchanged / as said | relief, shift | pending |
| V-28 | R9, L5, L7: `GRANT` by the rule, by an approval and by the grace, `WAIT`, `DENIED`, no answer, a reason not known, for recovery and for relief in `hold` and `fresh`; price over the threshold; key without approval / tables D20 | run, shift | pending |
| V-29 | L6: each mode and an unknown one; the command and the registers without secrets / as said | shift | pending |
| V-30 | Modules / imports read / `rules` and `texts` import nothing of the package; no cycle | rules, relief | pending |
| V-31 | P3: the cases of the present tests of each touched hook / before and after / nothing refused before passes after | post, wiring | pending |
| V-32 | R3: each thing that holds the message, then gone; dead and woken by `revive`; printed and not arrived; late end / as said | run | pending |
| V-33 | R6: A paused after its stop, B hung / run / B recovered, A gets its message later | run | pending |
| V-34 | R1: push of 10 and of 31 minutes below the process / examined / `working`; `act-too-long`, the owner | rules, run | pending |
| V-35 | R5: notice repeated, acknowledged by an agent, by him; text of the notice of today / as said | run, wiring | pending |
| V-36 | R9: any session, `--as-stopped --peek` / compared with today / never more permissive, no approval spent, no question added | wiring | pending |
| V-38 | R9, R10: hung 40 and 90 minutes, process alive and gone, last answer not known, file of attempts unreadable; a record of the stop one minute old; becomes cold while owed / recovery, `revive`, change of account, message of another session / goes only the warm one; the others with his yes, spent once | run, wiring | pending |
| V-37 | L1: `app-relaunch` off; lingering off; supervisor on guard; order file old, order waiting for a verdict / as said | relief, shift | pending |
| V-39 | R11: each kind of prompt of the table of D22, with and without a reminder before, and a reminder alone; a wake of plain words and one of a `/command` that the session scheduled, before and after step 3; each fixed phrase; a program from the CLI, inside a session of the application and one of a terminal, by a timer with `cli` set, and a person at a terminal; processes unreadable; a notice between the yes and the message; the figure of the gate at 30, 60, 90 and unreadable; warm, cold, answered, untouched; 25 notices; disk that fails; mode `off` / hook / passes or is blocked as said; what was kept is in the message | wiring, run | pending |
| V-40 | R11: hold that cannot be written before the stop; second part late, failing and missing, with the session held and with another one / as said / nothing stopped; blocked before the limit of the entry; passes | run, wiring | pending |
| V-41 | R12: each result of the probe; a way of all not proven; a wake of its own not proven, with one pending, over and never set; records with a phrase not in the list, one by one with each condition of the table of D22; check two days old; transcript unreadable, or a mark that changes on arrival; plain words whose record is not of a person; two versions of the CLI; application updated; hook or entry changed, removed or turned off, also after the plan; process older than the entry; an answer in a held session without a yes / task and timer / attempt only with what is in use and proven; void and the owner told | run, wiring | pending |
| V-42 | R13: each piece of the hold broken / he types twice, with a notice between / both pass, the notice is blocked. A command, a pasted text, a comment of HTML, an image alone and a pasted notice; release by an agent and by him / as said | wiring, run | pending |
| V-43 | R9, P1, L2: supervisor over `fresh_context_tokens`, warm and cold; replaced before the stop, and with the message owed; a ticket used while a relief works / as said / `replaced`, nothing sent to the old one, `former`, refused | run, wiring, post | pending |

## Proof on a working machine

Prepared by somebody who did not write the code. What is accepted is what was observed, with its times; not a simulation.

| Id | What | Accepted if | Result |
|----|------|-------------|--------|
| P-01 | In a throwaway project, a supervisor hung in a call that never ends; nobody touches anything | `stop_session` from the waking task asks nobody; new result with nobody helping, or the owner told, before minute 60 (67 if a pass of the timer is lost); its running work accounted for; the observed times written | pending |
| P-02 | The same, with a hung session under it | the supervisor recovered, and the session solved by it; the owner told of what is not solved at minute 60 | pending |
| P-03 | A supervisor with a test of 50 minutes that works | not stopped | pending |
| P-04 | A recovery made to fail | the owner's notice before minute 60 (67 if a pass of the timer is lost), and again until acknowledged | pending |
| P-05 | Throwaway project, application taken for missing in that project only | one relief moves the open order; the register tells it | pending |
| P-06 | The same, and its supervisor returns | gets the post back; no act of both in the same interval, by the transcripts | pending |
| P-07 | An agreed restart, nobody signs in | a relief works within 40 minutes; after signing in, the post goes back | pending |
| P-08 | Throwaway session, held and cold; each way of opening a turn of D22, one by one, a wake of plain words and one of a `/command` included, with the second part of the hook and without it, for each version of the CLI that runs, **before any stop** | by its transcript, no answer of the model except after what the owner types and after a granted wake; the line that decided, for each. A program from the CLI, each way of T 0.5. Lines 2 to 6 over the automatic turns of 30 days that can reach an open session: none taken for typed. What fails or is not tried: no stop where the table of D22 says | pending |

## Turning it on

Installed is not on. The piece ships doing nothing to any session, and it must not be reported as working until the last
row of this table has been seen. Both keys are in `supervision.json`.

| Order | Key | What is then seen on the machine | What still does not happen |
|---|---|---|---|
| 0 | as shipped: `inventory.mode` `off`, `recovery.mode` `look` | `supervisor-lock inventory --hung` answers when somebody runs it; the waking task writes what it would do (`supervisor-lock recover --list`, lines `looked at`) | no `UNACCOUNTED`, no attempt |
| 1 | `inventory.mode` `shadow`, then `on` | in `shadow`, `inventory --would`; in `on`, the inventory's desktop notice and `UNACCOUNTED` in the watcher of a supervisor | no attempt: `recover --list` says `the mode is look` |
| 2 | `recovery.mode` `on`, or `look` with the project in `recovery.on` | attempts, only when `recover --probe` has passed on this machine and the waking task's text handles the `recover` field (tasks 3.4b, 3.4c, 3.6): `recover --list` shows their steps, `revive` prints `RECOVER` lines | until those three tasks are done, `recover --list` keeps saying why nothing is done |

`off` in `recovery.mode` stops new attempts at any time; a message already owed still goes.

**The probe cannot pass yet.** `recover --probe` holds the gate and records each way from what the hook `recovery-hold`
writes; the hook (task 3.4b) is not written, and with it the daily check of the records against its list and the notice of
a held session that answers by itself (rest of task 3.4c). So with both keys on, today's machine still only tells.

## Not verifiable here

- What makes the application freeze: it was seen once, without a cause (A6).
- That a notice reaches the owner outside this machine: there is no channel (D12.9).
