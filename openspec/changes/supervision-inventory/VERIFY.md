# VERIFY — supervision-inventory

> **Date:** 2026-12-30. Plan written before the code; "Result" is filled with what was run.

Tests in `scripts/toolkit/tests/pieces/`: `sources` = `test_inventory_sources`, `rules` = `test_inventory_rules`, `pass` =
`test_inventory_pass`, `wiring` = `test_inventory_wiring`. One row for each scenario of the specification, which has its GIVEN, WHEN and
THEN; each test names its row.

| Id | Requirement: scenario | Proof | Result |
|----|-----------------------|-------|--------|
| V-01 | Every session, helper and background process is a row: one of each | sources | open |
| V-02 | Every session, helper and background process is a row: A project without a supervisor | sources | open |
| V-03 | Every session, helper and background process is a row: A helper that has been silent for many hours | sources | open |
| V-04 | Every session, helper and background process is a row: cut while the machine was off | sources | open |
| V-05 | Every session, helper and background process is a row: A process whose folder is gone | sources | open |
| V-06 | What is left out is counted: processes of the desktop | sources | open |
| V-07 | What is left out is counted: A program nobody foresaw | sources | open |
| V-08 | A helper that ended has not necessarily delivered: cut by an error of the api | sources, rules | open |
| V-09 | A helper that ended has not necessarily delivered: it talks about an error | sources, rules | open |
| V-10 | A helper that ended has not necessarily delivered: it ended waiting | sources, rules | open |
| V-11 | What cannot be read is an alarm and not a death: A source hangs or fails | pass | open |
| V-12 | What cannot be read is an alarm and not a death: one transcript that cannot be read | pass | open |
| V-13 | What cannot be read is an alarm and not a death: the list of processes comes empty | pass | open |
| V-14 | What is unknown is an alarm: A new type of source | rules, pass | open |
| V-15 | What is unknown is an alarm: A limit raised until nothing is late | rules, pass | open |
| V-16 | The owner is who launched it: the one that launched it is gone | rules, sources | open |
| V-17 | The owner is who launched it: A leftover where somebody works | rules, sources | open |
| V-18 | The owner is who launched it: the supervisor is relayed | rules, sources | open |
| V-19 | What the owner of the machine started by hand is theirs: A server in a terminal and an editor from the menu | sources, rules | open |
| V-20 | Progress is measured on the thing itself: A session that repeats itself | sources, rules | open |
| V-21 | Progress is measured on the thing itself: A loop with new text | sources, rules | open |
| V-22 | Progress is measured on the thing itself: busy for ever | sources, rules | open |
| V-23 | Progress is measured on the thing itself: reading, and long work | sources, rules | open |
| V-24 | What is said is never progress: A false answer | rules, sources | open |
| V-25 | What is said is never progress: the watcher keeps the lock | rules, sources | open |
| V-26 | What is said is never progress: A helper works and its session does not | rules, sources | open |
| V-27 | Everything at work has a deadline: A hung session | rules, sources | open |
| V-28 | Everything at work has a deadline: A legitimate long test beside a hung one | rules, sources | open |
| V-29 | Everything at work has a deadline: called a test | rules, sources | open |
| V-30 | Everything at work has a deadline: an approval nobody sees | rules, sources | open |
| V-31 | Everything at work has a deadline: cut in the middle | rules, sources | open |
| V-32 | A supervisor at rest has a live watcher: its watcher died | rules, sources | open |
| V-33 | A supervisor at rest has a live watcher: on guard for hours | rules, sources | open |
| V-34 | A wait comes from a closed list and has an end: waiting for a long test | rules, sources | open |
| V-35 | A wait comes from a closed list and has an end: what it waits for hangs | rules, sources | open |
| V-36 | A wait comes from a closed list and has an end: waiting for something that ended | rules, sources | open |
| V-37 | A wait comes from a closed list and has an end: the usage limit | rules, sources | open |
| V-38 | A wait comes from a closed list and has an end: A question to the owner | rules, sources | open |
| V-39 | Many at once are one alarm: the provider does not answer | rules, pass | open |
| V-40 | Many at once are one alarm: two of six | rules, pass | open |
| V-41 | An alarm climbs until somebody can act: A hung session of a supervised project | wiring, pass | open |
| V-42 | An alarm climbs until somebody can act: many rows | wiring, pass | open |
| V-43 | An alarm climbs until somebody can act: the supervisor is in the middle of a turn | wiring, pass | open |
| V-44 | An alarm climbs until somebody can act: nobody solves it, or nobody is there | wiring, pass | open |
| V-45 | An alarm climbs until somebody can act: the notice cannot be shown | wiring, pass | open |
| V-46 | Nobody is told twice for one thing: the review did its work | rules | open |
| V-47 | Nobody is told twice for one thing: the review failed | rules | open |
| V-48 | Nobody is told twice for one thing: its session hangs too | rules | open |
| V-49 | Coming back is not being late: eight hours asleep | pass | open |
| V-50 | The pass survives: it hangs | pass, wiring | open |
| V-51 | The pass survives: the timer died and the watchers hide it | pass, wiring | open |
| V-52 | The pass survives: A slow pass that lost its turn | pass, wiring | open |
| V-53 | The pass survives: the memory is damaged | pass, wiring | open |
| V-54 | The first notice does not wait for the timer: due between two passes | wiring | open |
| V-55 | The first notice does not wait for the timer: it advanced in between | wiring | open |
| V-56 | It only looks, and it is cheap: everything in alarm | pass, sources | open |
| V-57 | It only looks, and it is cheap: A secret in a command | pass, sources | open |
| V-58 | It starts in shadow and by project: measuring the noise | wiring, pass | open |
| V-59 | It starts in shadow and by project: one project first | wiring, pass | open |
| V-60 | It starts in shadow and by project: the owner opened it and left | wiring, pass | open |
| V-61 | The listing answers what is going on: A surprise question | wiring | open |
| V-62 | The listing answers what is going on: A hung supervisor | wiring | open |
| V-63 | One place decides each thing: somebody mixes them later | rules | open |

Beyond the scenarios:

| Id | GIVEN / WHEN / THEN | Proof | Result |
|----|---------------------|-------|--------|
| V-64 | a clock that goes back, or a record dated later than the pass / a pass / `unknown-state` | rules | open |
| V-65 | every combination of supervisor in a turn, at rest with and without watcher, on guard, relayed, absent, at each age / the party of D6 | rules, wiring | open |
| V-66 | a project divided in parts / a hung session of one part / the supervisor of that part is told | wiring | open |
| V-67 | two passes at once, the timer and a watcher / both end / one file, whole | pass | open |
| V-68 | compaction of the context, a slow start, a healthy long run, a session that waits for a person / a pass / no alarm, or the reason of its wait | sources, rules | open |
| V-69 | a pass over a real machine, state in a temporary folder / within `pass_budget_s`, every alarm explained | live, read only | open |
| V-70 | 48 hours in shadow / the conditions of D9, judged by another | live | open |
| V-71 | a hung session, helper, command and supervisor planted, one project `on` / nobody helps / told at the times of D6; then seven days of normal work with a restart | live, by somebody else | open |
| V-72 | `skill-lint`, `validate-toolkit`, `privacy-check`, `behavior_check` | commands | open |
| V-73 | full suite in the cloud | the supervisor | open |

## Not proven

Filled at the end, with every row that no test executes.
