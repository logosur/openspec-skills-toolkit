# VERIFY — supervision-inventory

> **Date:** 2026-12-30. Plan written before the code; the column "Result" is filled with what was run.

Test modules: `sources` = `test_inventory_sources`, `rules` = `test_inventory_rules`, `pass` = `test_inventory_pass`, `wiring` =
`test_inventory_wiring`.

| Id | GIVEN / WHEN / THEN | Proof | Result |
|----|---------------------|-------|--------|
| V-01 | one planted thing of each of the eight sources / a pass / its row, with its project and owner | sources | open |
| V-02 | a helper silent for 15 hours; a process in a removed folder; one that only carries a session / a pass / rows in alarm | sources | open |
| V-03 | a source that reports a kind nobody knows, added only to the registry / a pass / `unknown-kind` | pass | open |
| V-04 | a source that raises, hangs, answers rubbish, or disappears / a pass / alarm with its name, old rows open, the others listed | pass | open |
| V-05 | a corrupt record among good ones / a pass / one alarm, the rest listed | sources | open |
| V-06 | busy for ever, false answers, a watcher that renews the lock, a helper that works for a hung session / the deadline / in alarm | rules, sources | open |
| V-07 | a test of 50 minutes that works, next to a hung one / every pass / only the second in alarm | pass | open |
| V-08 | an alarm / a relay of supervisor, a restart, a late pass / same age | pass | open |
| V-09 | each combination of launcher, supervisor and wake task alive, in alarm or absent, at each step / the ladder / the party of the table of D7 | rules | open |
| V-10 | a third extension; one for a failing source; a list written in a project / refused or without effect | wiring | open |
| V-11 | told and then gone / no outcome for 30 minutes / alarm that names the work; with an outcome, closed | pass | open |
| V-12 | the same work in alarm three times in a day / third / the supervisor at once | pass | open |
| V-13 | the file missing, old, or left by a failed pass / a watcher polls, a supervisor ends its turn / told | wiring | open |
| V-14 | everything in alarm / ten passes / no process, container, session or queue touched; nothing sent in shadow | pass, wiring | open |
| V-15 | a token among the arguments of a process / a pass / in no file | sources | open |
| V-16 | paused, fallback, standby, driven by the owner / a pass / listed and silent | wiring | open |
| V-17 | the listing and its JSON / a project and the machine / the same rows, what was left out, the time; nothing changed | wiring | open |
| V-18 | the imports of the package / the direction of D3 | rules | open |
| V-19 | a pass over a real machine / within its time; every alarm explained | live, read only | open |
| V-20 | `skill-lint`, `validate-toolkit`, `privacy-check`, `behavior_check` | commands | open |
| V-21 | full suite in the cloud | the supervisor | open |
| V-22 | 48 hours in shadow | live | open |
| V-24 | a deadline that passes between two passes; one that advanced; ten watchers / a poll / one pass, told or not | wiring | open |
| V-25 | a leftover process and a stack / the listing / the exact command, never run | wiring | open |
| V-23 | a hung thing of each kind planted on an installed machine with the mode `on` / nobody helps / told at the time of D7 | live | open |

## Not proven

Filled at the end, with every scenario that no test executes.
