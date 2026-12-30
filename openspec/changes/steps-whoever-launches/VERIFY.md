# VERIFY — steps-whoever-launches

| Requirement | Proof | State |
|-------------|-------|-------|
| SW1 | `test_steps_whoever_launches.SupervisorTest`: helper with and without steps, the supervisor itself, each helper session | red for the first two; the third pending |
| SW2 | same: two worktrees, a fix declared for one | red |
| SW3 | same: a feature called a fix; words the developer typed | red; the second pending |
| SW4 | same: coordinating | passes today; must keep passing |
| SW5 | `IntegrateTest`: a bare change; steps on disk only; git fails | red; the last two pending |
| SW6 | `test_work_role`, `test_work_gate`, `test_supervised_roles_e2e`, with one test replaced | pending |
| SW7 | `ReviewTest`: the author reviews itself; a new requirement afterwards; answers to findings; a change with a date from before, and one that only says so | pending |
| SW8 | `FrameworkTest`: files and no load, by a session, by a helper, by a supervisor; load of another change; load that failed; load after the files; read whole and in part; typed by a person; transcript gone; edited fact; two authors | pending |
| SW9 | same: request without his words, with a summary, with half of them, spoken, a task | pending |
| SW10 | same: each refusal gives the reason and one next step | pending |

## Real use

| What | How | State |
|------|-----|-------|
| The case that happened | the files of one of these changes, with no load, offered to `steps` and to `integrate` | pending |
| Held in a real session | A supervisor's subagent edits a source file in a worktree without steps, with the control installed | pending, after installation |
