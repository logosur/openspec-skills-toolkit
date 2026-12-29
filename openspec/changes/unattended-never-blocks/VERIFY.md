# VERIFY — unattended-never-blocks

> **Date:** 2026-12-29

## Checks run

| Check | Result |
|-------|--------|
| `python3 -m unittest scripts.toolkit.tests.pieces.test_ask_gate_meanwhile` | 19 tests, OK |
| `…test_cross_project_message_gate` | 148 tests, OK, after updating the assertion that quoted the old denial text |
| `…test_ask_gate_dialog_presence` and `…test_cross_project_gate_options` | 98 tests, OK |
| `global/scripts/supervisor-lock self-test` | exit 0, 0 failed; its dialog helper now writes the line |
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
| Cross-project gate decisions unchanged | its diff touches only the denial string; its two test files pass |

## Not verified

- The full suite, `test_ask_queue` included: it goes to the cloud.
- The control in a real session: nothing is installed.
- That fresh readers answer the comprehension cases as expected.
- What a hook cannot know: `design.md`, «Limits».
