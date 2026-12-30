# VERIFY — recover-hung-supervisor

> **Date:** 2026-12-30. Plan written before the code; "Result" is filled with what was run. All pending.

Tests in `scripts/toolkit/tests/pieces/`: `rules` = `test_recovery_rules`, `run` = `test_recovery_run`, `wiring` = `test_recovery_wiring`,
`post` = `test_held_post`, `relief` = `test_relief_rules`, `shift` = `test_relief_run`.

| Id | GIVEN / WHEN / THEN | Proof | Result |
|----|---------------------|-------|--------|
| V-01 | R1: hung with nothing else / examined / `hung`, one attempt | rules, run | pending |
| V-02 | R1: each finding alone, and two at once / examined / the first in the order, no stop, same age | rules, run | pending |
| V-03 | R1: open merge without process; merge below the session; merge of another session / examined / passes, holds, passes | run | pending |
| V-04 | R1: rows `no-product`, `approval`, `dead`, `vacant`; list unreadable or of another format / run / as said | rules, run | pending |
| V-05 | R2: a step, another start, not in a turn, before the stop / `--begin` / no order to stop | run | pending |
| V-06 | R2: a step between stop and end / `--answer` / `false-stop`, told | run | pending |
| V-07 | R2: `stop_session` from the task: without attempt, with it, too old, for another session, with the check broken / hook / refused, passes, refused, refused, refused | wiring | pending |
| V-08 | R3: success said and same turn / 60 s / `not-executed`, no message | run | pending |
| V-09 | R3: each answer of the application and an unknown one / `--answer` / table D6 | rules | pending |
| V-10 | R3: the run dies after each of the six steps / next run / goes on, one stop, one message | run | pending |
| V-11 | R3: switch off, budget out, another reason to wake, pause, with a message owed / run / goes, goes, only this text, held and told | run, wiring | pending |
| V-12 | R4: background, helpers, changed files, open merge / recovered / all in the message, nothing changed on disk | run | pending |
| V-13 | R4: 40 things / message / at most 2,500 characters, says how many are missing | rules | pending |
| V-14 | R5: words only; orders without product; product; end of turn with watcher, without it / time passes / `still`, `no-result`, `recovered`, `recovered`, `no-result` | rules, run | pending |
| V-15 | R5: failure at each step, step 0 at minute 0 / simulated clock / the owner told before 60 | run | pending |
| V-16 | R6: four in a day; what does not count; three at once; budget again; `--rearm` without the owner / as said | rules, run | pending |
| V-17 | R7: interruption of an attempt and another one / `last_human_input` / first no, second yes | wiring | pending |
| V-18 | R8: three modes, inventory in shadow, unknown value / run / as said; `targets` never has it | run, wiring | pending |
| V-19 | R8: file of attempts, or of the inventory, that cannot be written / `--begin` / no stop | run | pending |
| V-20 | P1: each act of the post by a replaced session; its own work; the same session again; the owner; lock unreadable / hook / as said | post | pending |
| V-21 | P2: helper left behind: push, answer, kept by its supervisor, kept by another / hook / as said | post | pending |
| V-22 | L1: all conditions, and each one failing / tick / starts; does not, with its reason | relief, shift | pending |
| V-23 | L1: two projects, shipped configuration / ticks / turns, one at a time; nothing starts | shift | pending |
| V-24 | L2: two ticks at once; application back before the entry; unit that cannot be asked / as said | shift | pending |
| V-25 | L2: each act of the relieved supervisor, with and without the owner there; reading; `acquire` and `reclaim` / refused, passes, `HELD` | post | pending |
| V-26 | L3: application back; does not end; merge running; more than 30 minutes; what is left of the relief / as said | shift, post | pending |
| V-27 | L4: useful, two useless, restart in the middle, end of the turn / as said | relief, shift | pending |
| V-28 | L5: `GRANT`, `WAIT`, `DENIED`, no answer, for recovery and relief / table D20 | run, shift | pending |
| V-29 | L6: each mode and an unknown one; the command and the registers without secrets / as said | shift | pending |
| V-30 | Modules / imports read / `rules` and `texts` import nothing of the package; no cycle | rules, relief | pending |

## Proof on a working machine

Prepared by somebody who did not write the code. What is accepted is what was observed, with its times; not a simulation.

| Id | What | Accepted if | Result |
|----|------|-------------|--------|
| P-01 | In a throwaway project, a supervisor hung in a call that never ends; nobody touches anything | `stop_session` from the waking task asks nobody; new result before minute 60; its running work accounted for | pending |
| P-02 | The same, with a hung session under it | both solved before minute 60 | pending |
| P-03 | A supervisor with a test of 50 minutes that works | not stopped | pending |
| P-04 | A recovery made to fail | the owner's notice before minute 60, and again until acknowledged | pending |
| P-05 | Throwaway project, application taken for missing in that project only | one relief moves the open order; the register tells it | pending |
| P-06 | The same, and its supervisor returns | gets the post back; no act of both in the same interval, by the transcripts | pending |
| P-07 | An agreed restart, nobody signs in | a relief works within 40 minutes; after signing in, the post goes back | pending |

## Not verifiable here

- What makes the application freeze: it was seen once, without a cause (A6).
- That a notice reaches the owner outside this machine: there is no channel (D12.7).
