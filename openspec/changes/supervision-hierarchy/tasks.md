# Tasks — supervision-hierarchy

Each task ends with its own check. Tests go in `scripts/toolkit/tests/pieces/`, over a synthetic machine, with the real
hook and command. Complete suites only in the cloud. Delivery 1 is parts A and B; A does not need B and is merged first.

## 0. Before writing code
- [ ] 0.1 Archive `supervised-session-roles`, `supervisor-subprojects` and `unattended-never-blocks`, or record why not: this change modifies their requirements
- [ ] 0.2 Base on `main` after the sleeping-session setting and the closing census fix; announce the deleted references to the open branches of `design.md`, «Other changes»
- [ ] 0.3 Probe: a subagent whose host process is killed; what its transcript and `stalls.threads` say (F8, H12)
- [ ] 0.4 Probe: `unarchive_session` of a questions session from a turn that the developer did not open (F11, H19). If it is refused, the question waits in the queue and H19 keeps its last sentence
- [ ] 0.5 Reproduce a refused hand-over and find which condition fails (F19, H28)

## Part A — unattended first

### 1. The reason of a question
- [ ] 1.1 `interruptions.py`: reasons and proofs, pure functions over the item and the transcript (I3, I4)
- [ ] 1.2 `ask-queue add --reason --proof`, refusal with exit 2; the items already stored without a reason are listed to be re-decided, never asked as they are (I3)
- [ ] 1.3 `ask-queue list --due` by I6; `ask_due_after_h` stops bringing questions forward (I6)
- [ ] 1.4 One open item for each matter; dismissed items; approvals not spent by a failed wake (I13)
- [ ] 1.5 `cases/interruptions.json` as the test set, before the control exists: the needless ones fail today (I14)
### 2. The control
- [ ] 2.1 `ask_gate`: one test for owner, supervised, free and questions sessions; presence only chooses the place (I2, I5)
- [ ] 2.2 `wrap_up` with the same test, offers, plans, and prose at the end of a turn (I4, I8)
- [ ] 2.3 Denials shorter than today's, with the command that records a decision (I2)
- [ ] 2.4 The log with reason and items, and its summary for the round (I10)
- [ ] 2.5 The hook denies and writes down when the control fails; switch (I11)
- [ ] 2.6 The identical retry of `handoff-guard` needs an admitted item (I2)
- [ ] 2.7 The verdict of the second reader in the item, and its brief; what it rejects goes back once (I12)
- [ ] 2.8 The collected set, which is private, through the finished control by readers who did not write it: both error rates against D15 (I14)
### 3. The texts
- [ ] 3.1 The rule of unattended work, and the rules that point to it (I1, `unattended-questions`)
- [ ] 3.2 Every row of «Texts that push towards asking»; lint of I9
- [ ] 3.3 First section of `SKILL.md`; the final batch without confirmations, and the page of decisions, in the index of the project (I1, I7)
- [ ] 3.4 The runner of the trials, and A1 with its variant over the text of before and the new one (H35)
- [ ] 3.5 Parity of the changed commands and skills between `.claude` and `.cursor`

## Part B — the hierarchy

### 4. Missions
- [ ] 4.1 `missions.py`: record, transitions, file lock, atomic write (H4, H13)
- [ ] 4.2 `mission open|list|show|carry|step|wait|resume|done|close|reopen|park` (H4, H8, H11 to H14)
- [ ] 4.3 `mission_progress.py`: fingerprint and waits (H6)
- [ ] 4.4 The mission in the role line of a brief and in the role record (H4)
- [ ] 4.5 Hashes of the checks at the opening and at the approval; acceptance of a new one by the root (H33)
- [ ] 4.6 `budgets.py`: limits by kind, what is in use, extensions (H29)
### 5. What each session is
- [ ] 5.1 `kinds.py`; `closing`, `session_roles` and `usage_role` call it with no change in their own tests (H3)
- [ ] 5.2 `role` and the listing for every session (H3)
- [ ] 5.3 The whole project for the root in `sessions`, `open`, `closable`, `backlog` (H5, `subproject-membership`)
### 6. The root does not execute
- [ ] 6.1 `root_gate.py` from the shell reading that exists; `deploy_commands` as a key of the project (H2)
- [ ] 6.2 Subagents of the root judged by their mission (H2, H11, SR13)
- [ ] 6.3 `turns.py` and `integrate` by turn (H9, H10, `subproject-work`, SR1)
- [ ] 6.4 The hook of the root with the control broken, and its way out (H36)
### 7. Watching and obliging
- [ ] 7.1 `mission_watch.py`: findings, ladder, what is left out (H7, H8, H16, H20)
- [ ] 7.2 One call from the watcher, the census, the start and the end of a turn (H12, H16)
- [ ] 7.3 Guard, end of turn, revival and start of whoever ended (H1, H17)
- [ ] 7.4 `release --handover`, `acquire --subproject` with a mission (H13, H15)
- [ ] 7.5 Archiving: closed missions, replaced supervisors and helpers, questions session; its reminder goes (H14, H18, H19)
- [ ] 7.6 The list of events of the root in every phase; grouping; signals held and named (H25, H26)
- [ ] 7.7 Approvals owed until the session has a turn (H27)
- [ ] 7.8 One refusal per condition in `handoff.recipient`; successors that never take over (H28)
- [ ] 7.9 The last stretch of a mission over its budget, never in the middle of an operation (H29)
- [ ] 7.10 One reminder to whoever stops without declaring it (H30)
- [ ] 7.11 `loops.py`, and the hint that calls it (H31)
- [ ] 7.12 Subagents at once, in total and in depth (H32)
### 8. The text
- [ ] 8.1 `SKILL.md`, `raiz.md`, `cometido.md`; the files they replace deleted in the same commit (H23)
- [ ] 8.2 Isolation and permanence out of the other references; sizes of delivery 1 (H23)
- [ ] 8.3 `skill-lint`: sizes, reading path, forbidden statements, dead links, anchors of `supervision.json` (H23)
- [ ] 8.4 `run-spec` and `multiagente`: who integrates and deploys under a supervision; parity
- [ ] 8.5 `supervisor-lock guide` by role; what the controls add to the context of a worker (H34)
- [ ] 8.6 Trials A2 to A5 over both texts, with what they cost (H35)
- [ ] 8.7 `mission audit` and the entry of `cambios.md` (H22)
### 9. On the machine, by whoever installs
- [ ] 9.1 Overlay cut down to the policy file and what exists only there; `skill-lint` over the installed skill
- [ ] 9.2 The machine's own rules: who deploys, what is archived at the end, when he is interrupted, the table of roles and models
- [ ] 9.3 Install; each awake root runs `mission audit`; asleep, paused and expensive ones untouched (H20, H22)
- [ ] 9.4 Acceptance by somebody who did not write the code: a project with one of each kind of session, the root's process killed in the middle
- [ ] 9.5 A week later, with the same method as the audit: interruptions (380 in two weeks before) and needless questions (42 % before; D15 expects 16 % or less), needed questions that were denied (from the log of denials, judged by somebody who did not write the control), share of idle turns (61 % before), replaced or finished sessions open (7 before), orphans (2 before), and projects where he had to push (5 before)
- [ ] 9.6 On 2027-01-29, or with 20 finished features if that comes first: the P95 of their calls, minutes and tokens becomes their limit and `feature` leaves `budget_warn_only`. With fewer than 20, the numbers of D16 (H29)

## Delivery 2
- [ ] 10.1 Worktrees and branches as findings; join with `supervision-inventory` by mission id (H7)
- [ ] 10.2 Cost since the last progress (H21)

## Delivery 3
- [ ] 11.1 The rest of the text to its final size
- [ ] 11.2 Owner and end of the usage sub-supervisor
- [ ] 11.3 With four weeks of data: retire the lock of a scope if no mission needed one, and each signal that `MISSION` covers, with its date
