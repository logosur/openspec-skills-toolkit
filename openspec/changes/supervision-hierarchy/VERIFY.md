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
| I11 An error never opens a dialog | The real hook with an unreadable queue and with a module that raises; switch off | 2.5 | pending |
| I12 Somebody who did not write it checks it | The gate with and without a verdict; a batch of the audit read by an agent without context | 2.7 | pending |
| I13 One matter is asked once | The same matter from two sessions; a dismissed item; a wake that fails | 1.4 | pending |
| I14 It is tried against the questions that were really asked | `cases/interruptions.json` through the real hook and command; the collected set by independent readers | 1.5, 2.8 | pending |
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
| H22 A running machine moves over without stopping | `mission audit` over the machine of the scenario; nothing written | 8.7, 9.3 | pending |
| H23 The text says it first and stays short | Lint over the source and over the installed skill | 8.1 to 8.3, 9.1 | pending |
| H24 It can be turned off and never breaks a session | Switch off, broken store, no lock | 6.1, 7.2 | pending |
| H25 Watching is cheap | The watcher with a fixed clock: end of turn, three at once, the same reason twenty times | 7.6 | pending |
| H26 Idle turns are measured and bounded | Five idle turns in a transcript; a `MISSION` line is not held | 7.6, 9.5 | pending |
| H27 What he approved reaches its session | An approval without a turn, sent without a turn, and with one | 7.7 | pending |
| H28 A successor takes over or ends | One refusal per condition; a successor older than `takeover_min` | 0.5, 7.8 | pending |
| H29 Every mission has a budget | A false worker that never ends; a merge half done at the limit; waiting; a feature that is only warned | 4.6, 7.9, 9.6 | pending |
| H30 Whoever stops says how it ended | The real hook: ends in prose, twice; declared and compacted | 7.10 | pending |
| H31 A loop is stopped | Transcripts with a cycle, with commands that differ in one number, and with results that change | 7.11 | pending |
| H32 A mission launches a limited number of subagents | The launch over each of the three limits | 7.12 | pending |
| H33 Who is judged does not change the check | A carrier that loosens its own test; a test it adds | 4.5 | pending |
| H34 A worker gets its own text, never the root's | The guide from each role; the context the controls give a worker; a fork | 8.5 | pending |
| H35 The text is tried with real agents | `cases/agent-scenarios.md` with the record of the runs and their cost | 3.4, 8.6 | pending |
| H36 The control of the root closes when it fails | The real hook of the root with a module that raises, and each command of the way out | 6.4 | pending |
| `supervised-session-roles`: SR1 A work session has one of two roles | The tests of that change, and the new scenarios | 6.2, 6.3, 5.2 | pending |
| `supervised-session-roles`: SR13 A subagent works under the role of its session | The tests of that change, and the new scenarios | 6.2, 6.3, 5.2 | pending |
| `supervised-session-roles`: SR24 Who is outside | The tests of that change, and the new scenarios | 6.2, 6.3, 5.2 | pending |
| `subproject-membership`: A supervisor is never closable by another scope | `closable` from three scopes | 5.3, 7.5 | pending |
| `subproject-work`: Integrate serializes authorized commands per repository | Two missions, a wrong worktree, a failing command | 6.3 | pending |
| `unattended-questions`: One definition of unattended work and of when he is interrupted | Text tests of that change, changed with it | 3.1 | pending |
| `unattended-questions`: Presence does not turn a decision into a question | Text tests of that change, changed with it | 3.1 | pending |

## Cases that fail today

Taken from what happened in supervised projects in the last week. Each is a test that has to fail on the base commit and
pass on the change, or it does not prove the requirement.

| Case | Today | Requirement |
|---|---|---|
| A supervisor of a scope with its work merged, hundreds of turns later; its root wrote to it and never asked it to finish | No signal | H5, H8, H14 |
| A supervisor replaced by another, open, in which he typed afterwards | Left alone by its text | H18 |
| A questions session replaced 13 hours ago | Not listed | H18, H19 |
| A session stopped by a limit with its run half done and no message of its root | Nobody owns it | H12 |
| A resume he approved, 40 minutes without a turn | Nobody notices | H27 |
| The same warning in 86 turns | Wakes each time | H25, H26 |
| «A session finished a turn», 253 turns without an act | Wakes each time | H25 |
| Nine successors refused with the same sentence | No cause, no owner | H28 |
| Finished session that waits for the root to publish | Nobody is late | H10, H14 |
| A dialog with two recommended options, 93 seconds after a message of his | Allowed | I2, I4, I5 |
| Ten «Confirmar» at the end of a cycle | Ordered by the text | I3, I7 |
| The same dialog repeated after its denial | Allowed | I2 |
| A question about waking a session he put to sleep | Shown | I12 |
| The queue cannot be read and a session opens a dialog | Allowed | I11 |
| The root writes while its control is broken, or with a command nobody can parse | Allowed | H36 |
| A worker of 1 253 calls, and another of 483 active minutes | Nothing says it | H29 |
| One session that launched 168 subagents in a week | Measured afterwards | H32 |
| A test that fails, and the same file read again, four times over | No signal | H31 |
| A carrier that changes the test that judges it | Accepted | H33 |
| The same request at the end of seven turns | Shown each time | I8, I13 |
| A dialog allowed because he answered another two days before | Allowed | I5 |

## Cases that must keep passing

- A fact only he knows, with the most likely option marked (F21).
- A choice he asked for, with the preferred option marked.
- His yes for a hard limit he has just ordered, in the session where he is.
- The 17 cases marked `allow` in `cases/interruptions.json`.
- The 407 needed questions of the audit: no more than 8 % stopped, and those by the reader, never by the code once the proof
  is complete.

## Not proved by any test

- That a doubt is real, that the sources were read well, or that a datum is nowhere: I3 checks the trace, I10 measures the result.
- That a brief is good or that a mission was worth opening: the root judges it.
- That a control killed by its time limit denies: the program that calls it decides then. It is kept under that limit.
- That an agent obeys the text in a real project: H35 uses invented ones, and 9.4 and 9.5 look at the real ones.
- That the app shows a brought back session to the developer as before (probe 0.4).
