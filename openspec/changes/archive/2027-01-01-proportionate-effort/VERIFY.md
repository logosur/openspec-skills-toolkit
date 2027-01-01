# VERIFY — proportionate-effort

State: **PASSED**, on the integrated commit `f3faa81e`, installed on this machine. The table that goes from each sentence of the
order to its requirement is in `proposal.md`, «From the order to its proof».

Runs: the seven `test_effort_*` modules with `test_supervisor_reviews`, `test_mission_cmd`, `test_mission_record`, three hierarchy
modules and `test_supervision_hierarchy_texts` on `f3faa81e`: 239 tests, 1 failure that is also on the main branch without this
change (`test_the_rules_send_to_one_definition`: another change took a motive out of a global rule and left the test). One complete
suite in the cloud on `0a441c94`: 2875 tests, 0 failures; the fixes made after it are covered by the run on `f3faa81e`. The four
checks of the catalogue on `f3faa81e`: no finding.

| Requirement | Proof needed | State |
|---|---|---|
| R1 Work has a budget before it starts | `test_effort_budget`: default, `full` refused without a reason, high damage, mission that was already open | pass |
| R2 Spending is measured against the budget, with its product | `test_effort_measure`, `test_effort_findings`, `test_effort_tasks`; C1 to C4 in `test_effort_cases` | pass |
| R3 Each budget has a named auditor, and nobody audits itself | `test_effort_exits`: carrier and root refused on their own, subagent accepted, carrier lowers and cannot raise; `test_effort_tasks`: twice the budget goes up | pass |
| R4 An excess ends in one of four exits | `test_effort_exits`: each exit, second justification, missing datum, cheaper way; `test_effort_findings`: the turn is held and then released | pass |
| R5 A met finish is enough | `test_effort_findings`, `test_effort_exits`; C5 in `test_effort_cases` | pass |
| R6 What is never cut | C6, its three scenarios, in `test_effort_cases`; no call that ends a process in the two new modules, by reading | pass: the only process started by the two new modules is a `git rev-parse` |
| R7 The audit is cheap | `test_effort_measure`: second look reads nothing, CPU, damaged file; `skill-lint` on the repository and on the installed text | pass: `skill-lint` of the installed text, 0 |
| R8 The real cost adjusts the next budget | `test_effort_budget`: learned value and both ends of the clamp | pass |
| R9 The developer's decision on the process counts instead of the vote | `test_effort_process`: his words, words that are not his, vote as before | pass |

| Process | Proof needed | State |
|---|---|---|
| P1 It is made as a feature, in its own session, with the whole workflow | the mission with its three steps, `GAPS.md`, `READY-TO-APPLY.md` and `RUN-LOOP.md` of this change | pass: mission m-922d74b0, steps on disk |
| P2 The six cases pass on what is installed | read by somebody who did not write it, with the output of each | pass: C1 to C6, 8 tests on the installed code, no blocking fault. C1 and C2 use smaller figures than the real cases. Long work with product and the met finish are proved by `test_effort_findings` and `test_effort_exits`, 20 tests on the installed code |
| P3 This change kept to its own budget | spent against budget, in its final report | pass: integrated and installed 1 h 29 min after the start, of 2 h 49 min; 4 subagents of 4; one review round; 54 Mtok by the new measure, of the 150 of a `normal` piece of work |
