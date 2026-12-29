# VERIFY — unattended-never-blocks

> **Date:** 2026-12-30

## Checks run

| Check | Result |
|-------|--------|
| `python3 -m unittest scripts.toolkit.tests.pieces.test_ask_gate_meanwhile` | 19 tests, OK |
| `…test_cross_project_message_gate` | 148 tests, OK; its dialog helper now names the project and carries the answer |
| `…test_cross_project_gate_options` | 75 tests, OK; the new ones failed on the previous gate |
| `…test_ask_gate_dialog_presence` | 36 tests, OK |
| `global/scripts/supervisor-lock self-test` | exit 0, 0 failed on 2026-12-29; not repeated: the supervisor library has not changed since |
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
| The retry needs a yes that names the recipient | `test_cross_project_gate_options`, `DefaultsTest`: a no, another matter, an unreadable answer, the newest answer and the name written another way |

## Not verified

- The full suite, `test_ask_queue` included: it goes to the cloud.
- The control in a real session: nothing is installed.
- The wording changes made after the second round of readers: no reader has seen them.
- What a hook cannot know: `design.md`, «Limits».
