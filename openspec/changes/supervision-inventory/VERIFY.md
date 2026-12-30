# VERIFY — supervision-inventory

> **Date:** 2026-12-30. Plan written before the code; "Result" is filled with what was run.

Tests in `scripts/toolkit/tests/pieces/`: `sources` = `test_inventory_sources`, `rules` = `test_inventory_rules`, `pass` =
`test_inventory_pass`, `wiring` = `test_inventory_wiring`. Every scenario of the specification has a row here; the last table
says which.

| Id | GIVEN / WHEN / THEN | Proof | Result |
|----|---------------------|-------|--------|
| V-01 | one planted thing of each kind / a pass / its row, with project, parent and owner | sources | open |
| V-02 | a helper silent 15 hours; cut before three days off; a removed folder; only a session in the environment / a pass / rows | sources | open |
| V-03 | a corrupt record among good ones; an old list of the cloud; `/proc` unreadable / a pass / alarm, the rest listed | sources | open |
| V-04 | orders untaken, halfway, without verdict, late, of an archived session; a damaged ledger / a pass / each reason | sources, rules | open |
| V-05 | a token among the arguments of a process / a pass / in no file | sources | open |
| V-06 | launcher alive, gone, unknown; a relay; the folder of a working session; a terminal / the owner / as the specification | rules | open |
| V-07 | same orders; new text without product; the same file rewritten; long work that advances; only reading / limits / as said | rules, sources | open |
| V-08 | false answers, a watcher that polls, a helper that works for a hung session / the deadline / in alarm | rules, sources | open |
| V-09 | each wait of the list, before and past its end; one that is not in it; a cycle; the limit with and without its time | rules | open |
| V-10 | every kind and state of the table: a limit; a hole, zero or a word / `unknown-kind` | rules | open |
| V-11 | a test of 50 minutes that works, next to a hung one / every pass / only the second in alarm | pass | open |
| V-12 | a container used, forgotten, or of a silent session / a pass / as said | sources, rules | open |
| V-13 | cut and launched again every 13 minutes; ended by itself and launched again / the total / inherited, new | rules, pass | open |
| V-14 | each combination of session, supervisor, waking task alive, in alarm or absent, at each step / the party of D8 | rules | open |
| V-15 | a dialog with and without supervisor, and of the supervisor / its limit / its party | rules | open |
| V-16 | eight that die at once, seven that come back; two of six / a pass / one alarm, one missing; two alarms | rules, pass | open |
| V-17 | a kind nobody knows, added only to the list of sources / a pass / `unknown-kind` | pass | open |
| V-18 | a source that raises, hangs, answers rubbish, disappears, never was / a pass / as said | pass | open |
| V-19 | one thing that never ends being measured, one that breaks a rule, 18 good / two passes / 18 and two `unread` | pass | open |
| V-20 | a relay, a restart, a late pass, a sleep / an alarm / same age | pass | open |
| V-21 | stopped before anybody was told; launched again; ended by itself; false replacement; account refused / as said | pass, wiring | open |
| V-22 | the third time, with the same name and with others / the supervisor at once, with the three | pass | open |
| V-23 | everything in alarm / ten passes / no process, container, session or queue touched | pass | open |
| V-24 | a `standing` of the owner and one of a project; shadow; 49 hours; one project `on`; a signal on its date in each / as said | pass, wiring | open |
| V-25 | the file missing, old, or of a failed pass; the timer dead without supervisor; the task dead; a vacant post / told | wiring | open |
| V-26 | a deadline between two passes; one that advanced; ten watchers; one that hangs with the lock / one pass, told or not | wiring | open |
| V-27 | 30 rows; nothing new; already true at the start / the watcher polls / one signal, silence, told | wiring | open |
| V-28 | a cap reached by the waking task; three days without acknowledging; one by an agent; one by the owner / the notices / `brake` to the owner, repeated, refused, quiet 24 h | wiring | open |
| V-29 | the watcher polls and its supervisor is hung, or at rest / the lock / held, with its last step; not given away | wiring | open |
| V-30 | the listing, `--json`, `--would`, `--hung`; the order that ends each kind / as said, nothing changed; paused, fallback, driven | wiring | open |
| V-31 | a pass over a real machine / within its time, every alarm explained | live, read only | open |
| V-32 | 48 hours in shadow / the four conditions of D11, judged by another | live | open |
| V-33 | a hung thing of each kind planted, a supervisor among them, `on` / nobody helps / told at the time of D8 | live, by `supervision-drill` | open |
| V-34 | the direction of the imports; one reader of each limit | rules | open |
| V-35 | `skill-lint`, `validate-toolkit`, `privacy-check`, `behavior_check` | commands | open |
| V-36 | full suite in the cloud | the supervisor | open |

## Requirements and their proof

| Requirement | Proof |
|---|---|
| Everything live or owed is a row | V-01, V-02 |
| What is owed has the clock of its facts | V-04 |
| What is left out is counted | V-01, V-02 |
| Only the owner exempts | V-24, V-30 |
| A source that fails is an alarm | V-03, V-18 |
| A look that fails says nothing about the thing | V-19 |
| Many deaths at once are one alarm | V-16 |
| What is unknown is an alarm | V-10, V-17 |
| The owner is who launched it | V-06 |
| What the owner of the machine started by hand is not a leftover | V-06 |
| A vacant post is an alarm | V-25, V-06 |
| Progress is measured on the thing itself | V-07, V-11 |
| What is said is never progress | V-08, V-29 |
| What stays up by design is judged by its use | V-12 |
| Every row can reach an alarm | V-10, V-11, V-15 |
| A new try keeps the age of the work | V-13, V-20 |
| A wait comes from a closed list and has an end | V-09 |
| A watcher is watched | V-08, V-10, V-25 |
| One signal climbs with the age of the alarm | V-14, V-27 |
| The owner is told until they acknowledge it | V-28 |
| A brake that trips is an alarm | V-22, V-28 |
| The waking task looks with fresh eyes, and little | V-14, V-30 |
| A hung supervisor leaves what its recovery needs | V-30, V-33 |
| Every alarm reaches somebody who can act | V-14, V-15, V-28 |
| The first notice does not wait for the timer | V-26 |
| The notice says how to end it | V-30 |
| What does not come from a deadline waits one pass | V-19, V-20 |
| Nobody is told twice for one thing | V-14, V-21 |
| Stopping something does not resolve it | V-21 |
| Closing without a replacement needs an account | V-21 |
| Work that fails again and again is told differently | V-22 |
| Those who watch, watch each other | V-25 |
| It only looks, and it is cheap | V-05, V-23, V-31 |
| The trial has an end and somebody who answers for it | V-24, V-32 |
| An old signal goes on a written date | V-24 |
| Quiet only where the owner ordered it | V-30 |
| The listing answers what is going on | V-30 |
| One place decides each thing | V-17, V-34 |

## Not proven

Filled at the end, with every scenario that no test executes.
