# developer-question-batches Specification

## MODIFIED Requirements

### Requirement: The supervisor is told when a partial batch is due
`supervisor-lock` SHALL report `ASKDUE <n> <ids> (…)` to the owner of a project's lock when `ask-queue` allows a partial batch: on stderr after every `beat`, and as an event of `wait --owner`, also with `--guard`. The watcher SHALL announce the same set of ids at most once per 6 hours, and at once if it gained an id. A missing queue SHALL be silent. A failed read SHALL change neither the exit code nor the other output; only the watcher SHALL tell it, as `WATCHFAIL askdue`.

#### Scenario: Beat with a due batch
- **WHEN** the lock owner runs `beat` and its project has one due item carrying an order
- **THEN** stderr carries a line starting with `ASKDUE 1 ` that names the item id and `ask-queue list --due`

#### Scenario: Window closed
- **WHEN** the project's due items carry no order and the window is closed
- **THEN** neither `beat` nor the watcher prints `ASKDUE`

#### Scenario: Guard
- **WHEN** the watcher runs with `--guard`
- **THEN** `ASKDUE` is one of the events it reports

#### Scenario: Unchanged set
- **WHEN** the watcher has announced a set of due ids and is re-armed an hour later with the same set
- **THEN** it does not announce it again

#### Scenario: No queue available
- **WHEN** `ask-queue` cannot be loaded
- **THEN** `beat` exits as it would otherwise and prints no `ASKDUE` line

#### Scenario: A queue that cannot be read
- **WHEN** reading the queue raises an error while the watcher polls
- **THEN** no `ASKDUE` line is printed, `WATCHFAIL askdue` names the failure, and the other events are reported
