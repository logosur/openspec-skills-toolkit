# Tasks — recover-hung-supervisor

Each one ends with its own check. In brackets, the requirements. Tests first, seen failing for the right reason. No test touches a real
session, process, unit or project: everything goes through replaced readers and temporary folders.

- [x] 0.1 Evidence of the application, proposal, design, specifications and plan of proof
- [x] 0.2 Independent gap review, its 26 gaps closed in the text, and those of the later reviews corrected (`GAPS.md`)
- [x] 0.3 What the event of `UserPromptSubmit` carries: nothing that says who opened the turn (A21, A22). D22 was redone with that
- [ ] 0.4 What is not seen yet, with the passive logger: a wake of plain words and one of a `/command` by each tool, a typed message, an image alone
  and a voice request in the application. **Before 3.4b**, because it fixes the forms of the lists. A way that does not come through the event goes
  back to the design
- [ ] 0.5 A program that resumes a throwaway conversation from the CLI: started inside a session of the application, inside one of a terminal, and by
  a timer, also with the `entrypoint` `cli` set. Whether the event comes, with what `entrypoint`, with or without a controlling terminal, and what
  processes are above the hook (A26, A27). A person at a terminal is `cli`, with a controlling terminal and no other CLI above; what still passes is
  D12.17. **Before 3.4b.** If it cannot be told from the application, it comes back to the design

## First delivery: the supervisor that hangs

**For whoever writes it:** about one in six transcripts of the waking task has a reminder of the system before the tag, and the notices can have it
too. So neither the tag of the task (3.4) nor the form of a notice (3.4b) can be asked to be at the start of the text: take the reminders out first
(`human_turns.strip_reminders`) and look at the start of what is left. A tag quoted further down does not count. Each test has both forms. Some events
of the application are one reminder and nothing else: what is left is empty, and it counts as not typed
unless the event carries something attached.

- [x] 1.1 Failing tests of `rules`: findings and their order, outcomes, budget, success, and the clock with its three periods and every offset (R1, R3, R5, R6)
- [ ] 1.2 Failing tests of the attempt: a run that dies after each step, stop once, message owed and each thing that holds it, one held and another hung,
  process with another start (R2, R3, R4, R6)
- [ ] 1.3 Failing tests of the held post, of the sign of life and of the matcher in the settings; the present decisions of each touched hook, recorded before
  touching it (P1, P2, P3, R2, R7)
- [ ] 1.4 Failing tests of `admit --as-stopped`, and of the reader of stopped sessions after a stop, asked by each of its callers (R9, R10)
- [ ] 1.5 Failing tests of the hold: each kind of prompt, with and without a reminder of the system before; warm and cold; error, slow disk; what the
  session scheduled; result of the probe (R11, R12)
- [ ] 1.6 Failing tests of the way in: typed texts with each piece of the hold broken; release; one list of phrases and one figure, compared with those of
  `project-pause` and of the gate (R11, R13)
- [ ] 2.1 `recovery/rules.py`
- [ ] 2.2 `recovery/facts.py`; the readers of `fallback-gate` loaded from its file, without editing it; `recycle.py` lists open git operations by checkout
- [ ] 2.2b `resume-approval admit --as-stopped` (R9)
- [ ] 2.2c `stopped.py`: after a stop, only the last answer of the model counts (R10)
- [ ] 2.3 `recovery/record.py`
- [ ] 2.4 `recovery/texts.py`: message and notices
- [ ] 2.5 `recovery/run.py` and `supervisor-lock recover` (`--begin`, `--answer`, `--prove`, `--show`, `--list`, `--keep`, `--ack`, `--rearm`)
- [ ] 3.1 `revival.py`: the field `recover` and the kind of the plan; no other reason while an attempt is open (R3, R8)
- [ ] 3.2 `watchdog.py`: the verdict from the timer, the notice at minute 45, their repetition, and the text of the notice of today (R5)
- [ ] 3.3 `human_turns.py`: the interruption of an attempt (R7)
- [ ] 3.4 `lock.py`: `former` (P1); `recovery/post.py` and its call in `supervised-skills-gate`, the stop of the task included, its runs known by
  the tag and by the record, not by the folder; `stop_session` in the matcher
  of `global/settings/hooks.supervision.json` (P1, P2, P3, R2)
- [ ] 3.4b Hook `recovery-hold` in two parts: the first tells what is typed and lets it pass before anything that can fail; the second with a limit of
  30 seconds, the entry with 120; in `global/settings/hooks.supervision.json` and its install step; the file of the hold in step 3, with what the
  session scheduled; the kept notices in the message (R11)
- [ ] 3.4c `recover --probe`, its result by machine, CLI, application and digest of the hook, read again at `--begin`, each way with the line that decided;
  `unasked` in the timer (R12)
- [ ] 3.4d `recover --release` (R13)
- [ ] 3.4e The file with the phrases of A23, which only the hook reads; `project-pause` is not edited; its check against
  the records, only of turns that can reach an open session, in the probe and once a day in the timer (R11, R12)
- [ ] 3.4f The outcome `replaced`; `former` in the transfer by a ticket (R9, P1)
- [ ] 3.5 Configuration `recovery` with its limits; shipped in `look` (R8)
- [ ] 3.6 Text of the task `reanimar-supervisoras`, supervision skill, behaviour contracts, help of the command

## Second delivery: without the application

- [ ] 4.1 Failing tests: conditions one by one, gated entry, one holder, return, shifts, answers of the gate (L1 to L7)
- [ ] 5.1 `relief/rules.py`: conditions, turn, result, rest
- [ ] 5.2 `relief/facts.py`: application and its first absence, desktop, lingering, order, unit
- [ ] 5.2b `resume-approval estimate --fresh`, and `relief.on_wait` as a key that concedes; an approval starts no shift (L5, L7)
- [ ] 5.3 `lock.py`: the field `relief`, take and return under the lock file; `acquire`, `reclaim` and the transfer while it lasts (L2)
- [ ] 5.4 `relief/shift.py`: unit, gated entry with its identifier, start of the CLI, fixed text, soft end; its first process stays and never cuts
  protected work (L2, L3, L4, L6)
- [ ] 5.5 `relief/run.py`, `supervisor-lock relief` (`--end`, `--return`, `--list`) and the calls of the timer and of `revive`, which ask `relief` before
  taking a lock for dead (L2, L3)
- [ ] 5.6 The refusal to the relieved supervisor and to the relief that is ending. The hook of the end of a turn is not touched (L2, L3, L4, P3)
- [ ] 5.7 Configuration `relief`, shipped in `look`; skill and contracts

## Proof, each by somebody who is not the author

- [ ] 6.1 What a turn of `claude -p` does with hooks and helpers, on a throwaway project (design B8), **before 5.4**
- [ ] 6.2a The probe of D22 on the machine, with a throwaway session, each way of opening a turn (P-08). **If one fails, 6.2 stays in `look`** and it comes back
  to the design
- [ ] 6.2 First delivery in `look` on the machine, with the inventory; then a throwaway project, and only that one, in the lists of both, and a hung supervisor
  provoked in it (P-01 to P-04)
- [ ] 6.3 Second delivery on a throwaway project, with the application taken for missing (P-05, P-06)
- [ ] 6.4 An agreed restart of the machine (P-07). The owner says when

## Closing

- [ ] 7.1 Whole suite in the cloud and `validate-toolkit`, by whoever coordinates
- [ ] 7.2 `verifica-tarea` against `VERIFY.md`

Do not implement yet. No implementes todavía.

**Stop.** Run **`/aplica-tarea recover-hung-supervisor`** in a **new** message when you want implementation.
