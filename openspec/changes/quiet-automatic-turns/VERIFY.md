# VERIFY — quiet-automatic-turns

> **Date:** 2026-12-30. Before the code: nothing here has run yet.

`T` = `scripts/toolkit/tests/pieces/test_quiet_turns.py`, `X` = `…/test_quiet_turns_texts.py`. A test runs the installed hook or
command as a process; where a row says «reads», it only reads a text and proves nothing about behaviour.

| Scenario | Input | Expected | Where |
|---|---|---|---|
| QT1.1 | each opener × reminder or not × worker, supervisor, questions, unsupervised | silence order with its three exceptions and the register | T |
| QT1.2, QT1.3 | typed; voice by reminder; voice by first words; image only; slash command | full-answer order, shorter for voice, no «one word» | T |
| QT1.4, QT1.5 | his turn open, his message queued, dialog answered; then a notice; then the close and another notice | finish answering; after the close, silence | T |
| QT1.6 | compaction × automatic, his, no turn, subagent | order again, order again, nothing, nothing | T |
| QT1.7 | Stop block × automatic, his × ordinary reason, answer to him, report | ending only on the first | X |
| QT1.8 | subagent, headless, report session | nothing | T |
| QT1.9 | opener beyond the tail | answers him first | T |
| QT2.1–2.3 | each word × between tools, closing × one, two, three sentences | exception; too long at three; duty restated | T |
| QT2.4 | failed task × silent, declared | asked once, not asked | T |
| QT2.5 | library missing, corrupt state, unreadable transcript, bad JSON, unwritable state | exit 0, no silence order, error on record, shown in the count and to the supervisor | T |
| QT3.1 | fixtures of the two nights, as they were and without noise | 62 and 27; 0 breaches | T, `TwoNights` |
| QT3.2–3.4 | one word between tools; no order; files before and after | breach; turn without order; identical | T |
| QT4.1–4.3 | breach, notice, silence, breach again; supervisor | one notice each; the supervisor hears it once | T |
| QT4.5 | notices of a worker, a supervisor and a session on its own | one line each in the record, with its role; the last two listed apart | T |
| QT4.4 | English closing × opener | ends, or is sent back in his turn | X |
| QT5.1, QT5.2, QT5.4 | real Stop payloads | obligation kept, no line offered | X |
| QT5.3, scheduled tasks | — | reads | X |
| QT6.1 | 60 MB | under two seconds; bytes read | T |

## Method

1. The tests are committed before the code, with their red output saved.
2. At least 95 % of the changed lines and branches run.
3. At least 95 % of the faults injected into the changed decisions are noticed; every survivor is listed.
4. `scripts/privacy-check.py`, `scripts/validate-toolkit.py`, `openspec validate quiet-automatic-turns --strict`, and the
   existing tests of each file touched.
5. Someone other than the author checks the result against the order.

## Not provable here

- That a model obeys. The fixtures prove the count and the orders, not the obedience: only
  `~/.claude/scripts/quiet-turns count --since 12h` on real sessions, after installing, says so.
- That a declared exception deserved to be one, or that a silent failure was really harmless.
- QT5.3 and the texts of skills and scheduled tasks: a test can only read them.
