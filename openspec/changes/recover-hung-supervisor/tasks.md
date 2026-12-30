# Tasks — recover-hung-supervisor

Each one ends with its own check. In brackets, the requirements. Tests first, seen failing for the right reason. No test touches a real
session, process, unit or project: everything goes through replaced readers and temporary folders.

- [x] 0.1 Evidence of the application, proposal, design, specifications and plan of proof
- [ ] 0.2 Independent gap review with zero open gaps

## First delivery: the supervisor that hangs

- [ ] 1.1 Failing tests of `rules`: findings and their order, outcomes, budget, success (R1, R3, R5, R6)
- [ ] 1.2 Failing tests of the attempt: a run that dies after each step, stop once, message owed, process with another start (R2, R3, R4)
- [ ] 1.3 Failing tests of the held post and of the sign of life (P1, P2, R7)
- [ ] 2.1 `recovery/rules.py`
- [ ] 2.2 `recovery/facts.py`; the reader of the deploy lock moves out of `fallback-gate`, whose tests stay green
- [ ] 2.3 `recovery/record.py`
- [ ] 2.4 `recovery/texts.py`: message and notices
- [ ] 2.5 `recovery/run.py` and `supervisor-lock recover` (`--begin`, `--answer`, `--prove`, `--show`, `--list`, `--keep`, `--rearm`)
- [ ] 3.1 `revival.py`: the field `recover` and the kind of the plan; no other reason while an attempt is open (R3, R8)
- [ ] 3.2 `watchdog.py`: the verdict from the timer (R5)
- [ ] 3.3 `human_turns.py`: the interruption of an attempt (R7)
- [ ] 3.4 `lock.py`: `former` (P1); `recovery/post.py` and its call in `supervised-skills-gate`, the stop of the task included (P1, P2, R2)
- [ ] 3.5 Configuration `recovery` with its limits; shipped in `look` (R8)
- [ ] 3.6 Text of the task `reanimar-supervisoras`, supervision skill, behaviour contracts, help of the command

## Second delivery: without the application

- [ ] 4.1 Failing tests: conditions one by one, gated entry, one holder, return, shifts, answers of the gate (L1 to L6)
- [ ] 5.1 `relief/rules.py`: conditions, turn, result, rest
- [ ] 5.2 `relief/facts.py`: application, desktop, order, unit
- [ ] 5.3 `lock.py`: the field `relief`, take and return under the lock file; `acquire` and `reclaim` while it lasts (L2)
- [ ] 5.4 `relief/shift.py`: unit, gated entry, start of the CLI, fixed text (L2, L4, L6)
- [ ] 5.5 `relief/run.py`, `supervisor-lock relief` (`--end`, `--return`, `--list`) and the calls of the timer and of `revive` (L3)
- [ ] 5.6 The refusal to the relieved supervisor and to the relief that returns; the end of the turn of a relief (L2, L3, L4)
- [ ] 5.7 Configuration `relief`, shipped in `look`; skill and contracts

## Proof, each by somebody who is not the author

- [ ] 6.1 What a turn of `claude -p` does with hooks and helpers, on a throwaway project (design B8), **before 5.4**
- [ ] 6.2 First delivery in `look` on the machine, with the inventory; then a hung supervisor provoked in a throwaway project (P-01 to P-04)
- [ ] 6.3 Second delivery on a throwaway project, with the application taken for missing (P-05, P-06)
- [ ] 6.4 An agreed restart of the machine (P-07). The owner says when

## Closing

- [ ] 7.1 Whole suite in the cloud and `validate-toolkit`, by whoever coordinates
- [ ] 7.2 `verifica-tarea` against `VERIFY.md`

Do not implement yet. No implementes todavía.

**Stop.** Run **`/aplica-tarea recover-hung-supervisor`** in a **new** message when you want implementation.
