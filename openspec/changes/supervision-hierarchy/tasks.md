# Tasks — supervision-hierarchy

Each task ends with its own check. Tests go in `scripts/toolkit/tests/pieces/`, over a synthetic machine, with the real
hook and command. Complete suites only in the cloud. Delivery 1 is parts A and B; A does not need B and is merged first.

## 0. Before writing code
- [ ] 0.1 Archive `supervised-session-roles`, `supervisor-subprojects` and `unattended-never-blocks`, or record why not: this change modifies their requirements
- [ ] 0.2 Base on `main` after the sleeping-session setting and the closing census fix; announce the deleted references to the open branches of `design.md`, «Other changes»
- [ ] 0.3 Probe: a subagent whose host process is killed; what its transcript and `stalls.threads` say (F8, H12)
- [ ] 0.4 Probe: `unarchive_session` of a questions session from a turn that the developer did not open (F11, H19). If it is refused, the question waits in the queue and H19 keeps its last sentence

## Part A — unattended first

### 1. The reason of a question
- [ ] 1.1 `interruptions.py`: reasons and proofs, pure functions over the item and the transcript (I3, I4)
- [ ] 1.2 `ask-queue add --reason --proof`, refusal with exit 2; the items already stored without a reason are listed to be re-decided, never asked as they are (I3)
- [ ] 1.3 `ask-queue list --due` by I6; `ask_due_after_h` stops bringing questions forward (I6)
### 2. The control
- [ ] 2.1 `ask_gate`: one test for owner, supervised, free and questions sessions; presence only chooses the place (I2, I5)
- [ ] 2.2 Recommended option, `wrap_up`, offers, plans, and prose at the end of a turn (I4, I8)
- [ ] 2.3 Denials shorter than today's, with the command that records a decision (I2)
- [ ] 2.4 The log with reason and items, and its summary for the round (I10)
- [ ] 2.5 Errors and switch (I11)
### 3. The texts
- [ ] 3.1 The rule of unattended work, and the rules that point to it (I1, `unattended-questions`)
- [ ] 3.2 Every row of «Texts that push towards asking»; lint of I9
- [ ] 3.3 First section of `SKILL.md`; the final batch without confirmations (I1, I7)
- [ ] 3.4 Parity of the changed commands and skills between `.claude` and `.cursor`

## Part B — the hierarchy

### 4. Missions
- [ ] 4.1 `missions.py`: record, transitions, file lock, atomic write (H4, H13)
- [ ] 4.2 `mission open|list|show|carry|step|wait|resume|done|close|reopen|park` (H4, H8, H11 to H14)
- [ ] 4.3 `mission_progress.py`: fingerprint and waits (H6)
- [ ] 4.4 The mission in the role line of a brief and in the role record (H4)
### 5. What each session is
- [ ] 5.1 `kinds.py`; `closing`, `session_roles` and `usage_role` call it with no change in their own tests (H3)
- [ ] 5.2 `role` and the listing for every session (H3)
- [ ] 5.3 The whole project for the root in `sessions`, `open`, `closable`, `backlog` (H5, `subproject-membership`)
### 6. The root does not execute
- [ ] 6.1 `root_gate.py` from the shell reading that exists; `deploy_commands` as a key of the project (H2)
- [ ] 6.2 Subagents of the root judged by their mission (H2, H11, SR13)
- [ ] 6.3 `turns.py` and `integrate` by turn (H9, H10, `subproject-work`, SR1)
### 7. Watching and obliging
- [ ] 7.1 `mission_watch.py`: findings, ladder, what is left out (H7, H8, H16, H20)
- [ ] 7.2 One call from the watcher, the census, the start and the end of a turn (H12, H16)
- [ ] 7.3 Guard, end of turn, revival and start of whoever ended (H1, H17)
- [ ] 7.4 `release --handover`, `acquire --subproject` with a mission (H13, H15)
- [ ] 7.5 Archiving: closed missions, replaced supervisors, questions session; its reminder goes (H14, H18, H19)
### 8. The text
- [ ] 8.1 `SKILL.md`, `raiz.md`, `cometido.md`; the files they replace deleted in the same commit (H23)
- [ ] 8.2 Isolation and permanence out of the other references; sizes of delivery 1 (H23)
- [ ] 8.3 `skill-lint`: sizes, reading path, forbidden statements, dead links, anchors of `supervision.json` (H23)
- [ ] 8.4 `run-spec` and `multiagente`: who integrates and deploys under a supervision; parity
- [ ] 8.5 `mission audit` and the entry of `cambios.md` (H22)
### 9. On the machine, by whoever installs
- [ ] 9.1 Overlay cut down to the policy file and what exists only there; `skill-lint` over the installed skill
- [ ] 9.2 The machine's own rules: who deploys, what is archived at the end, when he is interrupted, the table of roles and models
- [ ] 9.3 Install; each awake root runs `mission audit`; asleep, paused and expensive ones untouched (H20, H22)
- [ ] 9.4 Acceptance by somebody who did not write the code: a project with one of each kind of session, the root's process killed in the middle
- [ ] 9.5 A week later: interruptions by reason against the figure before, sessions without a mission, age of the missions

## Delivery 2
- [ ] 10.1 Worktrees and branches as findings; join with `supervision-inventory` by mission id (H7)
- [ ] 10.2 Cost since the last progress (H21)

## Delivery 3
- [ ] 11.1 The rest of the text to its final size
- [ ] 11.2 Owner and end of the usage sub-supervisor
- [ ] 11.3 With four weeks of data: retire the lock of a scope if no mission needed one, and each signal that `MISSION` covers, with its date
