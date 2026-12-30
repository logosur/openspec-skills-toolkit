# GAPS — quiet-automatic-turns

- **Date:** 2026-12-30
- **Mode:** the author reviewed the first draft (G-01 to G-17); an independent reader reviewed the second (G-18 on)
- **Reviewer:** the author, then a reader who wrote none of it, whose verdict was «not ready to apply». The author closed the
  rows as they say; the reader has to confirm it, and **has not**: its recheck was stopped before it wrote anything

Gaps pending (mejora + apply): 0

## Requirements of the brief → scenarios

| # | Requirement of the brief | Scenario |
|---|---|---|
| 1a | Automatic turn: nothing visible between tools nor to close; one word only if the app insists | QT1.1, QT1.10, QT3.2 |
| 1b | Openers: notification, watcher, hook feedback, other session, scheduled wake-up | QT1.1, QT1.7 |
| 1c | Five exceptions, two sentences each | QT2.1, QT2.2 |
| 2a | His turn: full answer, no commentary | QT1.2, QT1.5 |
| 2b | Spoken: shorter still | QT1.3 |
| 3a | A hook that recognises the opener, at the start of each turn | QT1.1 to QT1.6 |
| 3b | Prove which events fire; another point when one does not | design D1, QT1.7, QT3.3 |
| 4a | Read-only count per session and period, with the exceptions | QT3, QT3.4 |
| 4b | Told at the next automatic turn, with the count | QT4.1 |
| 4c | Repeated breaches reach the supervisor | QT4.2 |
| 4e | Added later: the supervisor is counted too, and its breaches leave a record another process can read | QT4.3, QT4.5 |
| 4d | No Stop blocked to rewrite a message | QT4.4 |
| 5a | Every text of ours that asks for a visible line | QT5, design D8 |
| 5b | Keep the answer to him and the ordered report | QT5.1, QT5.4 |
| 6 | Failures never hidden, tested with equal weight | QT2 |
| 7 | Replays of the two nights, 62 and 27 | QT3.1 |
| 8 | Opener × exception × voice × role × failing hook | VERIFY, rows of QT1 and QT2 |
| 9 | Fast; tail only; errors where they can be seen | QT6.1, QT2.5 |

## Where the draft was weaker than the brief

| ID | Sev | Gap | Kind | Closed in |
|----|-----|-----|------|-----------|
| G-01 | high | Hook feedback is one of the openers of the brief, fires no prompt event, and the draft had no other point | FACT | QT1.7 |
| G-02 | high | A failure of any length was free of breach; the brief allows two sentences | FACT | QT2.2 |
| G-03 | high | An English closing with an exception was still sent back; the brief forbids that block | FACT | QT4.4. In his own turns the existing control stays: it is an earlier order |
| G-04 | high | The skill orders a report at the first tick of each wait and at each change; only the periodic one is a documented order | FACT | QT5.3, D8 |
| G-05 | high | A failed task closed in silence was only counted; nobody was asked about it | FACT | QT2.4 |
| G-06 | med | «Find every one» had no inventory, and left out skills, commands and scheduled tasks | FACT | QT5, D8 |
| G-07 | med | A hook that does not fire could not be told from a session that disobeys | FACT | QT3.3 |
| G-08 | med | An error was recorded in a file nobody is told about | FACT | QT2.5, D7 |
| G-09 | med | The commentary in his own turns was ordered away and not measured | INFERENCE | QT3.0 |
| G-10 | med | His message inside an automatic turn had no scenario of its own | FACT | QT1.5 |
| G-11 | med | The session that delivers the ordered report, subagents and headless runs would get an order to be silent | FACT | QT1.8 |
| G-12 | med | Briefs from another session and the app's own continuations were taken as his | FACT | QT1.1 |
| G-13 | med | An opener beyond the tail had no defined behaviour | INFERENCE | QT1.9 |
| G-14 | low | Breaches from before the installation would be charged to the session | INFERENCE | QT4 |
| G-16 | low | An unarchived change still asks for «what comes next» in every message (`reuse-panel-brevity`, `developer-brevity`) | FACT | QT5, D8: this change supersedes that sentence |
| G-17 | med | A breach of the supervisor was visible only to whoever ran the count | FACT | QT4.5 |
| G-15 | low | No record of the search for reuse | FACT | design, Reuse |

## Still weaker than the brief, and why

- **Obedience.** The brief asks that a session writes nothing; a hook orders, counts and insists. Nothing here prevents a text.
- **A supervisor that breaks it** has no supervisor. The record and the count show it; nothing reads them by itself yet.
- **Fixtures** fail before because the hook and the count do not exist. They do not show a model changing.
- **Stop hooks outside this repository** do not get QT1.7, and `task-review`, inside it, only when its owner applies G-34.
- **A finished result needs its words in the ledger.** That field does not exist yet; from the day of D10 a claim without it is
  a breach.

## Decisions received after the review

| Decision | Closed in |
|---|---|
| Grouping never replaces an alarm not acknowledged; it is repeated until acknowledged, with no maximum | QT8.2 to QT8.4, D11 |
| A claim with an unknown ledger passes as unproven only until a written date | QT7, QT7.5, D10 |
| The text of a finished result is checked against the acceptance record | QT7.1, QT7.3, D10 |

## Independent review

- **Date:** 2026-12-30. Read only: spec, design, code, other changes and transcripts (totals). No test was run.
- **Scope:** the spec as it stands, against the order of the owner, the decisions of the coordinator and the code.

| Iteration | Looked at | New gaps |
|---|---|---|
| 1 | order and decisions → scenarios; scenarios against each other | G-18 to G-22, G-28 to G-31 |
| 2 | claims of D8, D11 and D12 against the code: senders, texts, ways of the report | G-23 to G-26, G-32 to G-35 |
| 3 | other changes, other installations, real transcripts, the author's own gap rows | G-27, G-36 to G-41 |

| ID | Sev | Gap | Evidence | Status | Closed in |
|----|-----|-----|----------|--------|----------------|
| G-18 | high | A finished order that nobody told him is raised by no change. The proposal leaves it to `order-ledger`, whose requirements raise requests without a verdict, stalled orders and unwatched projects, not this. With the silence order he may have to ask | `proposal.md:40`; `order-ledger` spec, OL3, OL7, OL8, OL12: none has it | FACT → HYDRATED | QT2.9 |
| G-19 | high | The count blames plain text after the answer in his turns, but no order tells the session so: QT1.2 asks only for a full answer without commentary, and QT2 binds the five words to the silence order. A failure told in plain words after the answer is a breach, which teaches to hide it | `spec.md:18-21,74,118-121,154-169`; `global/scripts/lib/quiet_turns.py:406-410` | FACT → HYDRATED | QT1.2, QT2.8 |
| G-20 | high | Two rules contradict each other. Once he was answered, a notice or a compaction makes the hook order «finish answering him» or «answer in full», and QT3.5 counts that text as `after_answer`. The hook does not know that the answer was given | `spec.md:28-32,39-42,154-159`; `quiet_turns.py:541-546`; D3 | FACT → HYDRATED | QT1.4, QT1.6, D3 |
| G-21 | high | Two orders accepted before the first claim: `after` is the previous claim, so the second true claim finds no acceptance and is a false breach, or unproven. He is then told a correction of something true | `spec.md:249-251,260-263`; `design.md:93-95` | FACT → HYDRATED | QT7.2, D10 |
| G-22 | high | The acceptance is not tied to the order claimed. With A accepted and B open, a claim about B is proven; for the supervisor any order of the project serves. That is a false claim shown as true | `spec.md:249-251,267` («none accepted»); `design.md:93-100` | FACT → HYDRATED | QT7, QT7.3, D10 |
| G-23 | high | QT9 asks for the whole report in the chat for hours. `kept` needs the last due report on disk, but one is written only within the grace after its hour. Missed once, or in a supervision started between two hours, it is never written, and the 30-minute stamp is always old | `global/scripts/lib/supervisor/reports.py:1012-1016`; `guard_report.py:64-75`; `design.md:137-140`; `spec.md:351-355` | FACT → HYDRATED | QT9.3, D12 |
| G-24 | high | `info` counts as shown. `show` returns «dealt with», `routines notify` always exits 0, and the watchdog marks the incident as told when the notice returns true. A hold for memory that passes its limit may then never be shown; QT8.7 forbids it and the design has no mechanism | `design.md:109-112`; `global/scripts/routines:1490`; `supervisor/watchdog.py:79-83,226-235`; `spec.md:318-332` | FACT → HYDRATED | QT8.1, QT8.7, QT8.10, D11 |
| G-25 | high | A promise is broken by design. Three texts of the account change say «I will tell you at that hour», and D11 makes the notice that usage is back an `info` nobody sees | `global/scripts/account-switch:1780,1843,1944`; `design.md:119`; `spec.md:294-297` | FACT → HYDRATED | QT8.8 |
| G-26 | high | The usage limit stops every routine and its only bubble becomes `info`, without a limit of time. With a weekly limit nothing runs for days and he is not told | `global/scripts/routines:1266-1272`; `design.md:117`; `spec.md:294-297` | FACT → HYDRATED | QT8.9 |
| G-27 | med | D9 says that the app asked for a text twice in four days. In the transcripts touched in the last five days there are 73 such requests, 70 of them in turns opened by a notice or another session, up to 24 in one day, and the 73 were answered with two words or more. Each would be a `closing` breach | `design.md:87-88`; own count of «no visible output» records, by unique id, 2026-12-30; `spec.md:125` | FACT → HYDRATED | QT1.10, D4 |
| G-28 | med | The faults of the supervisor are recorded late or never: the line is written when the session gets its notice, at its next automatic turn. One that dies, hangs or ends there leaves none | `quiet_turns.py:460,500-511`; `spec.md:199-203` | FACT → HYDRATED | QT4.5, D6 |
| G-29 | med | A false claim of one word is free. «Hecho» or «Terminado» without a colon is a `one_word` closing: no breach, not unproven, and the first text of the hook proposes it | `quiet_turns.py:239,399`; `spec.md:125,249` | FACT → HYDRATED | QT7.7, QT1.10 |
| G-30 | med | With a ledger that works, `none` (no order waiting) still makes the claim an exception. The decision allows «unproven» until the acceptance can be recorded, not after | `spec.md:251-252`; `design.md:102` | PENDING → HYDRATED | QT7, QT7.5, D10 |
| G-31 | med | The same news from two sessions reaches him twice: `repeated` looks only at one session, and VERIFY fixes that another one is not a repetition. A worker and its supervisor tell the same end or the same failure | `spec.md:107`; `VERIFY.md`, row QT2.6 | FACT → HYDRATED | QT2.6, D9 (other words are not seen) |
| G-32 | med | The table of senders is incomplete and one kind is wrong. Missing: approval that cannot be read, sessions whose project is unknown. The closing of the app for lack of memory is `problem`, though its own text says that it reopens alone | `global/hooks/cross-project-message-gate:1304`; `global/scripts/lib/resume_batch.py:284`; `global/config/app-relaunch.json:16`; `design.md:124` | FACT → HYDRATED | QT8.11, D11 |
| G-33 | med | The inventory of texts misses several that still ask for a visible line | `global/hooks/start-session-bypass-gate:62,70`; in `global/skills/supervisa-sesiones/reference/`: `arranque.md:83`, `cambios.md:71`, `f5-decisiones.md:67`, `vigilancia.md:138,142`, `informes.md:61`, `modo-reserva.md:167` | FACT → HYDRATED | QT5, D8 |
| G-34 | med | D8 says that the Stop reasons of `task-review` already get the ending of QT1.7. They do not: it is another Stop hook and prints its block by itself | `design.md:75-77`; `supervisor/reviews.py:583-590`; `global/hooks/task-review:20`; `with_ending` only in `supervisor/hook.py:119` and `handoff-guard:803` | FACT → HYDRATED | D8: handed over, not done here |
| G-35 | med | QT9 leaves other ways to the chat (`REPORTDUE`, `REPORTUNSEEN` and their rows), and closes the only way of what the skill says «in the report»: that paid extra usage is on. Money spent would be written where he does not look | `reports.py:827-833`; `vigilancia.md:138,142`; `modo-reserva.md:167`; `design.md:137-140` | FACT → HYDRATED | QT9.5, QT9.7, D12 |
| G-36 | med | It contradicts requirements of other changes and declares two of them, only in design prose: the supervisor shows the report while the session is off; one notice for a report not seen; one per death of the app; a billed turn is said in the report; a notice at each flip | `helpers-off-weak-machines` spec `:66-90`; `status-report-session` spec `:547-568`; `app-survives-memory-pressure` spec `:565-579`; `supervisor-fallback-relay` spec `:162`; `kimi-fallback` spec `:362-368`; `design.md:131-133` | FACT → HYDRATED | D13 |
| G-37 | med | Every installation changes at once. The hook is in the core module and `info` notices disappear everywhere; only QT9 has an option. `order-ledger` asks that new controls start in named projects | `global/settings/hooks.core.json:92,103`; `global/modules/core.yaml:37-39`; OL11 | FACT → HYDRATED | QT1.12, QT8.12, D13 |
| G-38 | low | READY-TO-APPLY says that it is ready and names task 6 as the independent check; the tasks say «not accepted» and it is task 12 | `READY-TO-APPLY.md:3-5`; `tasks.md:3,17` | FACT → HYDRATED | READY-TO-APPLY |
| G-39 | low | The grouping time starts again with each notice, so one bubble may grow all day and the desktop may cut it, against «none of the texts lost» | `spec.md:304-309`; `design.md:109-112` | INFERENCE → HYDRATED | QT8.5, D11 |
| G-40 | low | A claim made before its acceptance asks for a `Corrección:` even when the order was accepted before the notice arrives: noise about something already true | `spec.md:265-269` | INFERENCE → HYDRATED | QT7.3 |
| G-41 | low | Nothing counts how often he had to ask for the state, the fault that shows that silence went too far | `spec.md:56-59,130-136` | INFERENCE → HYDRATED | QT3.0 |
