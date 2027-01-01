# VERIFY — unattended-never-blocks

> **Date:** 2026-12-30

## Checks run

| Check | Result |
|-------|--------|
| `python3 -m unittest scripts.toolkit.tests.pieces.test_ask_gate_meanwhile` | 28 tests, OK |
| `…test_cross_project_message_gate` | 148 tests, OK; its dialog helper now offers and chooses the exact option |
| `…test_cross_project_gate_options` | 84 tests, OK |
| `…test_ask_gate_dialog_presence` | 36 tests, OK |
| `global/scripts/supervisor-lock self-test` | exit 0, 0 failed, on the final code |
| `python3 scripts/validate-toolkit.py` | 0 errors, 0 warnings |
| `python3 scripts/privacy-check.py` | 0 findings |
| `openspec validate unattended-never-blocks --strict` | valid |

## Requirement → evidence

| Requirement | Evidence |
|-------------|----------|
| One definition | the rule and the pointers, by reading; no automatic check compares the wordings |
| Presence does not turn a decision into a question | the rule, by reading; the control covers only the line |
| A dialog says what goes on | `test_ask_gate_meanwhile` |
| A claim is compared with what was launched | `test_ask_gate_meanwhile`, with synthetic transcripts |
| No denial tells a session to stop on a dialog | `test_the_bypass_denial_tells_supervised_sessions_not_to_open_the_dialog`; the queue hook text, by reading |
| The line is ignored when questions are compared | `test_ask_gate_meanwhile` |
| The retry needs one exact option | `test_cross_project_gate_options`, `DefaultsTest`: the legitimate path, refusals in other words, a yes to something else, typed words, a session title, two recipients |
| A prior yes opens one send | `test_cross_project_gate_options`, `PriorApprovalTest` and `PriorApprovalNoLimitTest` |

## Not verified

- The full suite, `test_ask_queue` included: it goes to the cloud.
- The control in a real session: nothing is installed.
- The wording changes made after the second round of readers: no reader has seen them.
- What a hook cannot know: `design.md`, «Limits».

## Delivery check, 2026-12-30 (main 08130228)

- 9: full suite in the cloud, run 20261230-023951-b1f7, 7499 tests, 0 failures.
- 11: installed, with the private versions of the rules changed too. The question gate denied and then allowed in a
  real CLI session on a scratch project. No dialog of a desktop app session had been judged yet, and the cross-project
  gate was not seen denying in a real session.
