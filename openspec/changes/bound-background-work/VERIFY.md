# VERIFY — bound-background-work

> **Date:** 2026-12-30. Plan written before the code; the column "Result" is filled with what was run.

`replays` = `test_background_replays`, `matrix` = `test_background_matrix`, `cases` = `test_background_cases`.

## Checks

| Id | GIVEN / WHEN / THEN | Proof | Result |
|----|---------------------|-------|--------|
| V-01 | the 234-minute night, minute by minute: session at 15, supervisor at 20 and every 15, owner once at 60 | replays | red before the code |
| V-02 | 17 approvals of a task without results: the first is refused, the supervisor hears at 30 | replays | red before the code |
| V-03 | a queue of 51 minutes, 55 minutes of chained waits, a quick test behind 15 jobs | replays | red before the code |
| V-04 | every type × state × reviewer at six ages against the rules of D13 | matrix | red before the code |
| V-05 | the same when the reviewer is the supervisor | matrix | red before the code |
| V-06 | each scenario of the specification and each acceptance case that is not a combination | cases | open |
| V-07 | the hooks on their real payloads: crash, timeout, unknown code, plain folder | cases, `test_supervisor_reviews` | open |
| V-08 | paused, fallback, driven, standby, switched off: silence | cases | open |
| V-09 | the listing changes no file and shows the whole machine | cases | open |
| V-10 | at least 95 % of the changed lines and branches run | coverage of the test files | open |
| V-11 | at least 95 % of injected faults noticed in the changed decisions; every survivor listed | a fault sampler | open |
| V-12 | recorded reviews of real long work that advanced, replayed: the share that would have been refused or told | figure, not a test | open |
| V-13 | related suites, `validate-toolkit`, `privacy-check`, `behavior_check` | commands | open |
| V-14 | full suite in the cloud | the supervisor | open |
| V-15 | a real child session on an installed machine: a queued job, a silent command, a stopped watcher | live | open |

## Not proven

Filled at the end, with every acceptance case that no test executes.
