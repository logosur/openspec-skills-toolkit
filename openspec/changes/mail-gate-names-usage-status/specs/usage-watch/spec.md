## ADDED Requirements

### Requirement: collect keeps an aggregate of the stored calls
`usage-watch collect` (and therefore `tick`) SHALL leave `<state_dir>/aggregate.json` describing the call records on disk after appending and pruning: call counts and token sums per UTC hour, model and kind, the skipped-line count, the time of the run and the names and sizes of the record files used. It SHALL rebuild the sums whenever those files differ from the ones recorded or the aggregate is absent, unreadable or of another version, and SHALL write it atomically.

#### Scenario: Same figures as the records
- **WHEN** records of several hours, days, models and kinds, with a message id repeated across two files and a call exactly at the week start, are collected in one run or in several
- **THEN** `status --json` gives the same `calls`, `tokens`, `unpriced_models` and `skipped_lines` as a computation from the records at the same clock, and `week_units` and `total_units` within 0.001 of it

#### Scenario: Damaged or interrupted aggregate
- **WHEN** the aggregate is deleted, is not JSON, has another version, or records were appended after it was written, and `collect` runs with nothing new to read
- **THEN** the aggregate is rebuilt and `status --json` says `aggregate` `ok`

#### Scenario: Pruned records
- **WHEN** `collect` deletes a record file older than `retention_days`
- **THEN** its calls are no longer in the figures of `status`

### Requirement: status reads the aggregate and recomputes nothing
`usage-watch status` SHALL take its usage figures from the aggregate, applying `prices`, the budget and the week start when it reads. It SHALL NOT open a call or turn record, a transcript, an app session record, `sessions.json` or `cursors.json`, SHALL NOT run a subprocess and SHALL write nothing new. A change of `prices` SHALL show without a new `collect`.

#### Scenario: No record is read
- **WHEN** the record reader, the session attribution and `subprocess.run` are made to raise after a `collect`
- **THEN** `status` still prints the right figures, and the files it opened include no record, transcript, app record, `sessions.json` or `cursors.json`

#### Scenario: New prices
- **WHEN** `prices` changes after a `collect`
- **THEN** `status --json` shows the units and the `unpriced_models` of the new table

#### Scenario: Time on a large state
- **WHEN** tens of thousands of synthetic call records have been collected
- **THEN** the CPU time of the status computation (best of five) is at most one fifth of the CPU time of rebuilding the data from the records (best of three) in the same process, with no limit expressed in seconds

### Requirement: status says when its figures are missing
`status --json` SHALL carry `aggregate` (`ok`, `stale` or `missing`) and `collected_at`. It SHALL be `missing` when record files exist and no readable aggregate of the current version does: usage figures are then `null`, the pace `unknown`, the line says `usage not aggregated yet (run usage-watch collect)` and the exit is 0. With neither records nor aggregate it SHALL print zeros as before.

#### Scenario: Missing aggregate
- **WHEN** record files exist and `aggregate.json` does not, or holds invalid JSON
- **THEN** the line says `usage not aggregated yet`, `week_units` and `calls` are `null`, the finding counts are shown, the exit is 0 and no file changes

#### Scenario: Empty home
- **WHEN** nothing was ever collected
- **THEN** `status` prints zero units, `pace unknown` and no stale or missing note

### Requirement: status says when its figures are old
`aggregate` SHALL be `stale` when the record files differ from the ones the aggregate used, or the aggregate is older than twice `timer_interval_min`. The figures are then shown, the line says `stale`, the time they are from and to run `usage-watch collect`, and the exit is 0.

#### Scenario: Old aggregate
- **WHEN** `status` runs with a clock more than twice `timer_interval_min` after the last `collect`
- **THEN** `aggregate` is `stale`, the figures are those of that `collect` and the line says `stale`

#### Scenario: Records newer than the aggregate
- **WHEN** a record file grew after the aggregate was written
- **THEN** `aggregate` is `stale`

### Requirement: The page does not depend on the aggregate file
`usage-watch page` SHALL compute its figures from the call records, with the same arithmetic as `status`, and SHALL never be `stale` or `missing`.

#### Scenario: The page does not depend on the file
- **WHEN** the aggregate is deleted and `page` runs
- **THEN** the page shows the figures computed from the records and no stale or missing note
