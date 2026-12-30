# VERIFY — quiet-automatic-turns

> **Date:** 2026-12-30. State: `passed` has its evidence here; everything else is `pending`. Nothing is accepted: whoever wrote it
> does not accept it.

`T` = `scripts/toolkit/tests/pieces/test_quiet_turns.py`, `X` = `…/test_quiet_turns_texts.py`, `N` = `…/test_desktop_notices.py`,
`R` = `…/test_quiet_report.py`. A test runs the hook, the command or the sender as a process; where a row says «reads», it only
reads a text and proves nothing about behaviour.

| Scenario | Input | Expected | Proof | State |
|---|---|---|---|---|
| QT1.1 | each opener × reminder or not × worker, supervisor, questions, unsupervised | silence, five words, the register, no demand of a word | T | pending again: the text changes |
| QT1.2, QT1.3 | typed; voice by reminder; voice by first words; image only; slash command | full answer, shorter for voice; the five words for the rest of the turn | T | pending again: the text changes |
| QT1.4, QT1.5 | his turn open, his message queued, dialog answered × answered already or not; a notice; the close; another notice | finish answering; or silence until the closing; then silence | T | pending: the second case is new |
| QT1.6 | compaction × automatic, his unanswered, his answered, no turn, subagent | its own order, or nothing | T | pending: the third case is new |
| QT1.7 | Stop block × automatic, his × ordinary, answer to him, report | ending only on the first | X | pending again: the text changes |
| QT1.8, QT1.9 | subagent, headless, report session; opener beyond the tail | nothing; answers him first | T | passed |
| QT1.10 | automatic turn without text × each Stop hook of the toolkit; the app sends it back × five words, six, a word that claims | no block, no breach; counted apart; breach; unproven | T, X | pending |
| QT1.12 | no project, another, this one, a worktree of it, `*`, unreadable × each event; the count | nothing at all; the order; the count always works | T | pending |
| QT1.11, QT7.6 | each order | reads: the state asked for, what is unchecked, the three parts of a result | T | pending |
| QT2.1–2.3, QT2.8 | each of the five words × between, closing × one, two, three sentences; a failure without its word | exception; too long at three; duty restated; telling it was right | T | pending: two words are new |
| QT2.4, QT2.5 | failed task × silent, declared; missing library, corrupt state, unreadable transcript, bad JSON | asked once; exit 0, no silence order, error on record | T | passed |
| QT2.6, QT2.7 | same text; another time of day; another figure; after 24 hours × same session, other of the project, other project | repeated only in the first two, and in the project | T | pending |
| QT2.9 | accepted result × 59, 60 minutes × told by the worker, by the supervisor, by nobody × each one's turn | asked once to each; listed by the count | T | pending |
| QT3.1 | the two nights, as they were and without noise | 62 and 27; 0 breaches | T; and the count on the real files | passed |
| QT3.2–3.4 | one word between tools; no order; files before and after | breach; turn without order; identical | T | passed |
| QT3.0, QT3.7 | texts of two kinds; claims; results not told; notices; turns that ask for the state | each counted once, and shown | T | pending |
| QT3.5, QT3.6, QT3.8 | order, answer, progress, his message or dialog, progress, bad news, closing × answer of two blocks, compaction, tail | only the progress is a breach | T | pending |
| QT4.1–4.4 | breach, notice, silence, breach again; supervisor; English closing | one notice each; once to the supervisor; ends | T, X | passed |
| QT4.5 | breach × Stop, no Stop and next turn, both × each role × each kind; two processes | one line, once, with the fields of D6; the Stop prints nothing | T | pending |
| QT5.1, QT5.2, QT5.4 | real Stop payloads | obligation kept, no line offered | X | passed |
| QT5.3, scheduled tasks, new rows of D8 | — | reads | X | first two passed as text, not as behaviour; the rest pending |
| QT6.1 | 60 MB | under two seconds; bytes read | T | passed |
| QT7.1–7.4 | each row of D10 × automatic, his answer, his closing × worker, supervisor × accepted before, after, since | table of D10 | T | pending |
| QT7.5 | no file, damaged, other format, accepted without text, no order × last second before the day, first after | unproven; breach; error recorded except when there is no file | T | pending |
| QT7.7 | «Hecho», «Terminado», «Listo», «Visto», «Hecho:» × automatic, his | unproven; «Visto» is not | T | pending |
| QT8.1, QT8.12 | each kind, none, unknown × option on, off | record or bubble; off, one plain bubble each | N | pending |
| QT8.2, QT8.3, QT8.4 | two alarms, a result in between × 3 h 59, 4 h, days × closed, expired, «Visto», ended, raised again × two processes | both on the bubble; again; only two ways to end | N | pending |
| QT8.5, QT8.6 | two to seven results × inside, outside 30 minutes × same text; one key with two texts | one bubble, five and the rest; one alarm, first time kept | N | pending |
| QT8.7 | no notifier; it fails; does not know the options; record not writable | plain notice; `shown` or `failed`; no exception | N | pending |
| QT8.8 | account change × nothing to do, sign in, connectors, no usage; its texts | record; only what needs him; no promise | `test_account_switch.py` | pending |
| QT8.9 | pause × back in 6 h, later, not known; then they run | record; problem; problem; ended | `test_routines.py` | pending |
| QT8.10 | hold younger, older than its limit, unreadable memory; then back | recorded and not told; shown; shown; ended | `test_supervisor_memory_gate.py` | pending |
| QT8.11 | every file of `global/` that names the notifier | all in D11 | N | pending |
| QT9.1–9.3 | option × reports session on, off (order, configuration, machine) × written, not yet due, inside the grace, before the start, missed | asked as before, or nothing, or one `problem` | R | pending |
| QT9.4, QT9.7 | — | reads the skill | R | pending |
| QT9.5, QT9.6 | two supervisions, one with the option × bubble, signal, line; status | only the other; not late | R | pending |

## Method

1. The tests are committed before the code, with their red output saved.
2. At least 95 % of the changed lines and branches run.
3. At least 95 % of the faults injected into the changed decisions are noticed; every survivor is listed.
4. `scripts/privacy-check.py`, `scripts/validate-toolkit.py`, `openspec validate quiet-automatic-turns --strict`, and the
   existing tests of each file touched.
5. Somebody other than the author checks the result against the order.

## Pending until real use, not provable here

- That a model obeys. Only `~/.claude/scripts/quiet-turns count --since 12h` on real sessions, after installing, says so.
- That `Terminado:` is told only of what is accepted: until `order-ledger` is installed, with `results`, every claim is unproven.
- That a declared exception deserved to be one, or that a silent failure was really harmless.
- That the real desktop groups the bubbles, and that none of them was needless: somebody else classifies those of a week.
- QT1.11, QT5.3, QT7.6, QT9.4 and QT9.7: a test can only read them.
