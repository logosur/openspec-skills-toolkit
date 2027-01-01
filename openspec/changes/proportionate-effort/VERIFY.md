# VERIFY — proportionate-effort

State: **NOT READY**. Nothing is implemented. Each row is `pending` until its proof has run on the integrated commit. The table that
goes from each sentence of the order to its requirement is in `proposal.md`, «From the order to its proof».

| Requirement | Proof needed | State |
|---|---|---|
| R1 Work has a budget before it starts | `test_effort_budget`: default, `full` refused without a reason, high damage, mission that was already open | pending |
| R2 Spending is measured against the budget, with its product | `test_effort_measure`, `test_effort_findings`, `test_effort_tasks`; C1 to C4 in `test_effort_cases` | pending |
| R3 Each budget has a named auditor, and nobody audits itself | `test_effort_exits`: carrier and root refused on their own, subagent accepted, carrier lowers and cannot raise; `test_effort_tasks`: twice the budget goes up | pending |
| R4 An excess ends in one of four exits | `test_effort_exits`: each exit, second justification, missing datum, cheaper way; `test_effort_findings`: the turn is held and then released | pending |
| R5 A met finish is enough | `test_effort_findings`, `test_effort_exits`; C5 in `test_effort_cases` | pending |
| R6 What is never cut | C6, its three scenarios, in `test_effort_cases`; no call that ends a process in the two new modules, by reading | pending |
| R7 The audit is cheap | `test_effort_measure`: second look reads nothing, CPU, damaged file; `skill-lint` on the repository and on the installed text | pending |
| R8 The real cost adjusts the next budget | `test_effort_budget`: learned value and both ends of the clamp | pending |
| R9 The developer's decision on the process counts instead of the vote | `test_effort_process`: his words, words that are not his, vote as before | pending |

| Process | Proof needed | State |
|---|---|---|
| P1 It is made as a feature, in its own session, with the whole workflow | the mission with its three steps, `GAPS.md`, `READY-TO-APPLY.md` and `RUN-LOOP.md` of this change | pending |
| P2 The six cases pass on what is installed | read by somebody who did not write it, with the output of each | pending |
| P3 This change kept to its own budget | spent against budget, in its final report | pending |
