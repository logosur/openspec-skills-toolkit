# Tasks — supervision-hierarchy

Each task ends with its own check, over a synthetic machine, with the real hook or command; its tests go in a new file of
`scripts/toolkit/tests/pieces/`. Complete suites only in the cloud, once, over the branch that joins the tracks.

**How to hand them out.** Tracks 1 to 6 write separate files and can go at the same time, one implementer each, against the
contracts of `design.md`, D2. «Today» means that the task touches no file of the open branch of the account switch. «After»
means that it waits for that branch to be merged. A file belongs to one track only, the one that names it.

| Track | Files only it writes | Starts |
|---|---|---|
| 1 Questions | `interruptions.py`, `ask_gate.py`, `deny.py`, `decisions_page.py`, `global/scripts/ask-queue`, `global/scripts/handoff-guard`, `global/hooks/supervisor-stop-gate`, `global/hooks/spawn-task-duplicate-gate` | Today |
| 2 Missions | `missions.py`, `mission_progress.py`, `mission_cmd.py` | Today |
| 3 The root does not execute | `root_gate.py`, `root_launch.py`, `carriers.py`, `shell_writes.py`, `work_gate.py`, `work_role.py`, `integration.py`, `global/hooks/supervised-skills-gate` | Today |
| 4 Watching | `watch.py`, `mission_watch.py`, `hook.py` | Today |
| 5 Text | `SKILL.md`, the references but three, `lint.py`, rules of the repository but one, `run-spec`, `multiagente` and the other commands | Today |
| 6 Who is who | `kinds.py`, `census.py`, `closing.py`, `closable.py`, `backlog.py`, `subprojects.py`, `session_roles.py`, `usage_role.py`, `titles.py` | Today |
| 7 Joining | `cli.py`, `lock.py`, `revival.py`, `handoff.py`, `child_skills.py`, `askdue.py`, `ask-queue-prompt`, `session-nudge`, `supervision.yaml`, three references | After |

## 0. Before, or beside
- [x] 0.1 Today, one person: archive `supervised-session-roles`, `supervisor-subprojects` and `unattended-never-blocks`, or record why not. This change modifies their requirements and cannot be archived before. It stops no track. Archived on 2027-01-01
- [x] 0.2 Today, first, half an hour: the keys `hierarchy`, `root_executes`, `root_write_dirs`, `deploy_commands`, `progress_min`, `order_max_min` and `round_min` in `global/config/supervision.json` and `settings.py`, with their class in the override of a project: `root_executes: deny` restricts, `hierarchy: off` needs approval (H24, H38)
- [x] 0.3 Probe, by the supervisor: `archive_session`, `unarchive_session` and `archive_session` of an idle helper session, in bypass permissions, from a turn that the developer did not open. The three worked at once, with no card (H19). Not tried: the supervisor of another scope, and a session in another permission mode

## 1. Questions — today
- [x] 1.1 `interruptions.py`: reasons, proofs and what is missing, pure functions. First the test that runs `cases/interruptions.json`, which fails today; the five cases of the second delivery are expected to pass through and say so (I3)
- [x] 1.2 `ask-queue add --reason …`, exit 2 that names the field; `list --due` by order or by a day of blocked work, only admitted; one item for each target of a resume (I3, I6, I13, `developer-question-batches`)
- [x] 1.3 `ask_gate` and `deny`: one test for every kind of session, presence only chooses the place, closing card, offers, plans, prose; the log with reason and item, read by the round; not knowing whether he is present counts as away (I2, I5, I8, I11, `questions-session-top-level`)
- [x] 1.4 The wrapper denies when the module ends badly or hangs, and is silent when it is healthy; the second identical call of `handoff-guard` needs an admitted item (I2, I11)
- [x] 1.5 `ask-queue decide` and `ask-queue page`: decisions with reason, undo and its cost, dear ones first, and the admitted items that are not due (I6, I7)
- [x] 1.6 In `ask-queue`, each read returns to `open` what was asked in a session that is gone, by `kinds.gone` (a double until 6.1): the five questions of a replaced session, an archived one, a live one, a state that cannot be read, a late answer (I16)
## 2. Missions — today
- [x] 2.1 `missions.py`: record, legal transitions, file lock, atomic write, one open mission for each change, always by the base key; pending launch and carrier, search by session, worktree and launch; a change that raises writes nothing (H4, H13, H42)
- [x] 2.2 `mission_progress.py`: fingerprint, recorded waits with an end, parts of the finish not proved, in the repository the record names (H6, H13)
- [x] 2.3 `mission_cmd.py`: `open`, `list`, `show`, `step`, `wait`, `done --remaining`, `close`, `reopen`, `park`, `audit`, over its own parser until 7.1 joins it; `--worktree`, `--branch` and `--brief`; a rest left to the root names an open mission, and a day put off twice says what was answered (H4, H8, H13, H14, H22)
- [x] 2.4 `mission park` and `close` of an order of his: his words as typed, a queued hard limit, or an hour; `mission_progress.park_due` (H46)
- [x] 2.5 The watcher tells `park_due` and `ORDER <id> idle` after `order_idle_min`, and the next message to him names what was set aside (H46)
- [x] 2.6 `order_rows.py` and `mission orders`, `order-add`, `order-accept`: rows in his words, state from disk, no self-acceptance (H47)
- [x] 2.7 `--paths` in `open` and `step`: the open missions that share one are named (H48)
- [x] 2.8 `mission reject` and `present`: after two rejections nothing ends or starts before he saw the next delivery (H49)
- [x] 2.9 `--votes` in `open`: a feature records the vote of three or five agents (H50)

## 3. The root does not execute — today
- [x] 3.1 `shell_writes`: says «could not read» instead of dropping the command, and reads the commands of a shell script; its present tests unchanged (H37, H43)
- [x] 3.2 `root_gate.py`: `judge` by caller with the classes of D7, shell files, installed commands by name, wrappers taken off and every way to move the main branch, the built-in list, the count and its report; `mode`, the only reader of `root_executes`, with the reserve mode; errors pass and are logged (H2, H24, H37, H38, H43)
- [x] 3.3 `carriers.py`: the line `Mission:`, the record by the identifier of the call, the chain of parents; pending, promoted and expired launches, the metadata looked for before a second one; `state` and its three answers; metadata that cannot be read counts and does not deny (H11, H39, H42, H44)
- [x] 3.4 The call from `supervised-skills-gate` and `work_gate`: root, subagent with a mission and without; who may run each command; the mission in the role line of a brief (H2, H4, H11, H39, SR1, SR13, SR24)
- [x] 3.5 `integrate` from the worktree of an open mission whose carrier, or its host, is the session; one function checked before the ownership of the lock and of the scope, and again after the wait (H9, `subproject-work`)
- [x] 3.6 Time the gate adds to the hook, over synthetic events of the 5 tools the test uses (Bash, Read, Grep, Edit, Agent; no recorded conversation is read): a call that is not judged, under 10 ms at the 95th percentile; a judged one, under 10 ms of median and 25 at the 95th percentile
- [x] 3.7 `root_launch.py`: a session of the root in another project is denied, unless the brief quotes his order of that same session (H51)
## 4. Watching — today
- [x] 4.1 **First of all.** In every phase the watcher of the root ends only with the events of guard, findings together, the same facts once (H25)
- [x] 4.2 `mission_watch.py`: findings, one finding with the open changes without a mission, also while others work, callers that could not be read, the two steps with `carriers.state`, what is left out, with a fixed clock (H7, H8, H16, H20, H39, H42, H44)
- [x] 4.3 The end of a turn: the root held once for each set printed, his line after three ignored rounds with what the root failed to do, whoever ended can rest, the free line of the round; a broken store holds nothing (H7, H16, H17, H24)
- [x] 4.4 `mission_clock.py`: the clock of each open mission, what the round says of stalls, waits, queues, approvals and the pace of the usage window, and the minutes in the report (H45)
## 5. Text — today
- [x] 5.1 `SKILL.md`, `raiz.md` and `cometido.md` (H23, I1)
- [x] 5.2 The other references without isolation nor permanence, and the six files deleted, in the commit that 7.7 joins (H15, H18, H23)
- [x] 5.3 `lint.py`: sizes, what each role reads, forbidden statements, dead links (H23)
- [x] 5.4 `run-spec`, `multiagente`, and the rows of «Texts that push towards asking» that are commands or skills; parity between `.claude` and `.cursor`
- [x] 5.5 The rules of the repository: unattended work, what the supervisor decides, deployment and hard limits, model of each role (I1, `unattended-questions`)
## 6. Who is who — today
- [x] 6.1 `kinds.py`; `closing`, `session_roles` and `usage_role` call it, with their present tests unchanged; `gone`, by the app id and by the CLI id (H3, I16)
- [x] 6.2 The whole project for the root in the census, `closable` and `backlog`; the same output as today in a project without scopes (H5, `subproject-membership`)
- [x] 6.3 What may be archived: closed missions, replaced supervisors and helpers, questions session; an item `asked` holds only a session that is not gone (H14, H18, H19, I16, `subproject-membership`)
- [x] 6.4 Title with project, role and mission, never over one that the developer wrote (H3)

## 7. Joining — after the branch of the account switch
- [x] 7.1 `cli.py`: `mission`, `role`, `root-gate`; columns of `sessions` (H3, H4, H37)
- [x] 7.2 `lock.py`: guard only for the root, `acquire --subproject` with a mission, `release --handover` (H1, H13, H15)
- [x] 7.3 `revival.py`, and the start of a session: nobody wakes or rearms whoever ended (H17, H20)
- [x] 7.4 `handoff.py`: one sentence for each of the five conditions, with the value it found and the one it expected (F19)
- [x] 7.5 Approved resumes owed until the session has a turn; an approval not spent by a wake that failed; targets asleep or paused refused (H27, I13)
- [x] 7.6 `ask-queue-prompt`, `askdue` and the text of `session-nudge` about a question without an answer: only admitted items; the questions session brought back before a batch (H19, `developer-question-batches`)
- [x] 7.7 `f5-decisiones.md`, `cambios.md` with its entry, `piezas-opcionales.md`; the list of references in `supervision.yaml` (H22, H23, I7)
- [x] 7.8 The suite in the cloud over everything together, and the rows of «Cases that fail today» in `VERIFY.md`

## 8. On the machine, by whoever installs
- [x] 8.1 The three trials of `cases/agent-scenarios.md`, one run each, read by somebody who did not write the text. Before installing. Run on 2027-01-01 by someone who did not write the text: the three pass; one sentence of `raiz.md` corrected (the root signed a deployment it had not seen from outside)
- [x] 8.2 The overlay cut down to the policy file; the rules of the machine in `design.md`, «Rules of the machine that contradict this»; the written authorization to archive what ended. Before 8.4: a carrier that reads «only the supervisor deploys» refuses. Done with c2cbad9f
- [x] 8.3 Install. Done with c2cbad9f
- [ ] 8.3b Each awake root runs `mission audit` that day; asleep, paused and expensive ones untouched (H20, H22)
- [ ] 8.4 Once 8.2 and 8.3 are done, one real merge was made by a subagent that carries a mission, and each case of the table of D7 passes over the installed files: `root_executes: deny` in the override of this toolkit's own project, and the denials read by somebody who did not write the control (H9, H13, H20, H38, H39, H42, H44)
- [ ] 8.5 With the conditions of D7, the reserve mode seen reading as `count` in an episode among them, `deny` becomes the value shipped. Looked at on the third day and on the seventh; if one fails, the root of this project opens the mission that corrects it. H38 changes in the same commit (H38)
- [ ] 8.6 Acceptance by somebody who did not write the code: a project with one session of each kind, its root forbidden to execute, a mission from its opening to its archive without the developer
- [ ] 8.7 A week later, with the method of the audit, against its figures: interruptions (380 in two weeks) and how many were needless (33 % without one question that needed him); needed questions refused and never shown (expected none); idle turns (61 %), by hand; replaced or finished sessions open (7); projects where he had to push (5); new tokens a day of the carriers (1.1 to 1.9 million expected) against what the root stopped spending, which nobody has measured
