# VERIFY — supervision-hierarchy

Verification status: **READY TO APPLY** once tasks 0.1 and 0.2 are done. Nothing is implemented. Every row is `pending` until its
proof has run on the commit that is integrated; a test written by the author of the code does not prove 9.4.

| Requirement | Proof required | Task | State |
|---|---|---|---|
| I1 The first principle of the skill | Lint over the installed `SKILL.md`; a reader without context says what it is for | 3.1, 3.3 | pending |
| I2 A question needs an admitted reason | The real hook with a dialog from each kind of session | 2.1, 2.3 | pending |
| I3 Each reason carries its proof | One refusal and one acceptance per reason | 1.1, 1.2 | pending |
| I4 Whoever can recommend, decides | Dialogs with a recommended option, one per reason | 1.1, 2.2 | pending |
| I5 Presence is not a reason | The real hook with a message 90 s old, `no-limit`, and an invitation to discuss | 2.1 | pending |
| I6 When an admitted question is shown | `list --due` over a queue with one item of each kind | 1.3 | pending |
| I7 What was decided is told, not asked | Text check; the batch built from a closed cycle | 3.3 | pending |
| I8 Other ways of waiting for him | The real hook with `wrap_up`, an offer, a plan and prose | 2.2 | pending |
| I9 No text pushes towards asking | The lint fails over the texts of today and passes over the new ones | 3.2 | pending |
| I10 Interruptions are measured | Log and summary over a synthetic week; figure before and after on the machine | 2.4, 9.5 | pending |
| I11 It fails without stopping work | Unreadable queue; switch off | 2.5 | pending |
| H1 One root per project, and only the root is permanent | `beat --phase guardia` from each role | 7.3 | pending |
| H2 The root executes nothing | The real hook with each operation of the scenarios, root and subagent | 6.1, 6.2 | pending |
| H3 The role of every session can be read | `role` and the listing for one session of each kind | 5.1, 5.2 | pending |
| H4 Work starts with a mission | The command and the gate of `start_session` | 4.1, 4.2, 4.4 | pending |
| H5 The root sees the whole project | Lists of a repository with three scopes; same output as before without scopes | 5.3 | pending |
| H6 Progress is measured on disk | Temporary repository with commits, tasks, proofs and waits | 4.3 | pending |
| H7 What nobody specified is a finding the root settles | Watcher over a session with and without a source; asked once | 7.1, 10.1 | pending |
| H8 The ladder of obligation | The ladder with a fixed clock; refusals of each jump | 4.2, 7.1 | pending |
| H9 The mission supervisor carries its feature to the end | A feature from its brief to its turn | 6.3 | pending |
| H10 The root grants turns, one at a time | Two missions at once; a dead holder | 6.3 | pending |
| H11 A mission does not wait for the developer to come back | Subagent recorded and not recorded, in and out of its worktree | 4.2, 6.2 | pending |
| H12 The death of a carrier loses nothing and is not missed | The root killed for real in the middle of a mission | 0.3, 4.2, 7.2, 9.4 | pending |
| H13 A mission ends by proof and hands over | `done` with each part missing; a hand-over with questions, holds and sessions | 4.1, 4.2, 7.4 | pending |
| H14 The root closes and archives what ended | Each reason that stops archiving | 4.2, 7.5 | pending |
| H15 A supervisor of a scope needs a mission | `acquire --subproject` with and without a mission | 7.4 | pending |
| H16 The root is told, and does not rest on it | The real Stop hook: attended, ignored, repeated, unwritable state | 7.1, 7.2 | pending |
| H17 Whoever ended can rest | End of turn, start and revival plan of a finished session | 7.3 | pending |
| H18 Helpers and replaced supervisors end too | A reclaimed lock | 7.5 | pending |
| H19 A questions session exists only while there is something to ask | Queue empty, with one item, with a batch of resumes | 0.4, 7.5 | pending |
| H20 What the root does not touch | One case of each limit | 7.1, 9.3 | pending |
| H21 Cost is evidence of inefficiency | With and without the usage module | 10.2 | pending |
| H22 A running machine moves over without stopping | `mission audit` over the machine of the scenario; nothing written | 8.5, 9.3 | pending |
| H23 The text says it first and stays short | Lint over the source and over the installed skill | 8.1 to 8.3, 9.1 | pending |
| H24 It can be turned off and never breaks a session | Switch off, broken store, no lock | 6.1, 7.2 | pending |
| `supervised-session-roles`: SR1 A work session has one of two roles | The tests of that change, and the new scenarios | 6.2, 6.3, 5.2 | pending |
| `supervised-session-roles`: SR13 A subagent works under the role of its session | The tests of that change, and the new scenarios | 6.2, 6.3, 5.2 | pending |
| `supervised-session-roles`: SR24 Who is outside | The tests of that change, and the new scenarios | 6.2, 6.3, 5.2 | pending |
| `subproject-membership`: A supervisor is never closable by another scope | `closable` from three scopes | 5.3, 7.5 | pending |
| `subproject-work`: Integrate serializes authorized commands per repository | Two missions, a wrong worktree, a failing command | 6.3 | pending |
| `unattended-questions`: One definition of unattended work and of when he is interrupted | Text tests of that change, changed with it | 3.1 | pending |
| `unattended-questions`: Presence does not turn a decision into a question | Text tests of that change, changed with it | 3.1 | pending |

## Not proved by any test

- That a doubt is real, that the sources were read well, or that a datum is nowhere: I3 checks the trace, I10 measures the result.
- That a brief is good or that a mission was worth opening: the root judges it.
- That the app shows a brought back session to the developer as before (probe 0.4).
