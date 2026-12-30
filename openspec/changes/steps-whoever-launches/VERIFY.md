# VERIFY — steps-whoever-launches

| Requirement | Proof | State |
|-------------|-------|-------|
| SW1 | `test_steps_whoever_launches.SupervisorTest`: helper with and without steps, the supervisor itself, each helper session | red for the first two; the third pending |
| SW2 | same: two worktrees, a fix declared for one | red |
| SW3 | same: a feature called a fix; words the developer typed | red; the second pending |
| SW4 | same: coordinating | passes today; must keep passing |
| SW5 | `IntegrateTest`: a bare change; steps on disk only; git fails | red; the last two pending |
| SW6 | `test_work_role`, `test_work_gate`, `test_supervised_roles_e2e`, with one test replaced | pending |
| SW7 | `ReviewTest`: the author reviews itself; a new requirement afterwards; answers to findings; a change from before | pending |

## Real use

| What | How | State |
|------|-----|-------|
| Held in a real session | A supervisor's subagent edits a source file in a worktree without steps, with the control installed | pending, after installation |
