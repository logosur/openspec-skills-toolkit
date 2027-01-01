# subproject-titles-questions Specification

## Purpose

Names the supervisor and the helpers of each subproject in the titles the developer sees, and keeps the questions of each one
apart: who registered them, who shows them and who is woken by an answer.

## Requirements

### Requirement: Subproject titles reuse existing templates with a scoped project name

`supervisor_title`, `questions_title`, `closer_title` and `worker_title` in
`global/scripts/lib/supervisor/settings.py` SHALL accept an optional label and then render `{project}` as
`<project> · <label>`, preserving each template and `{task}`. `titles.expected_titles`, `titles.fix_lock_title` and
`lock.new_owner` SHALL supply the declaration label, defaulting to its id. Main calls without a label SHALL produce
today's exact strings.

#### Scenario: Main titles are unchanged

- **GIVEN** any valid subproject configuration and the existing title templates
- **WHEN** titles are generated for main
- **THEN** supervisor, questions, closer and worker titles equal the unconfigured main titles

#### Scenario: App-web uses its human label

- **GIVEN** project `demo-repo`, subproject id `app-web` and label `App and web`
- **WHEN** `expected_titles` renders its supervisor, questions and closer titles
- **THEN** each template receives `demo-repo · App and web` as its project value

#### Scenario: Missing label uses the id

- **GIVEN** subproject `marketing` with no label
- **WHEN** its titles are generated
- **THEN** they use `demo-repo · marketing`

### Requirement: Title-based role detection compares exact scope

`title_names_project`, `mailbox_title_in_scope` and `is_mailbox_session` in
`global/scripts/lib/supervisor/session_roles.py`, plus `closing.is_mailbox_row` and `is_closer_row`, SHALL compare
normalized complete scoped titles or registered ids. With scope evidence, `<project> · <label>` SHALL NOT match bare
`<project>` or another label by prefix, substring or whole-word matching. Registered mailbox/closer ids remain
authoritative while titles are stale.

#### Scenario: Main does not absorb a subproject mailbox title

- **GIVEN** questions sessions titled for `demo-repo` and `demo-repo · App and web`
- **WHEN** title scope is evaluated for main
- **THEN** the bare main title matches and the `App and web` title does not

#### Scenario: One subproject does not absorb another's closer

- **GIVEN** closer titles for `demo-repo · App and web` and `demo-repo · marketing`
- **WHEN** the `marketing` lock evaluates the `App and web` title
- **THEN** it is not that lock's closer

#### Scenario: Registered helper survives a stale title

- **GIVEN** a mailbox id registered in the `app-web` lock whose visible title has not yet been repaired
- **WHEN** role recognition runs
- **THEN** the id still identifies it as the `app-web` mailbox and no other lock claims it

### Requirement: Queue entries record and filter their registering subproject

`global/scripts/ask-queue` SHALL add `entry_subproject` for registration and `item_subproject` for list, due, asked and
presentation paths. Registration SHALL resolve D3 from session/project and store null or the id. Missing/null fields
mean main. Scoped listings include only exact matches; an unscoped machine read MAY return all entries but retains the
field.

#### Scenario: Add records the caller's scope

- **GIVEN** sessions assigned to `app-web` and `marketing` in one repository
- **WHEN** each registers a question
- **THEN** the repository queue retains both entries with their respective subproject values

#### Scenario: A questions listing excludes another scope

- **GIVEN** open entries for main, `app-web` and `marketing`
- **WHEN** the `app-web` questions session obtains its presentable entries
- **THEN** it receives only the `app-web` entries

#### Scenario: Old entries belong to main

- **GIVEN** an existing repository queue entry with no `subproject` field
- **WHEN** main and `app-web` list their questions
- **THEN** main includes the old entry and `app-web` excludes it, without rewriting the stored entry

#### Scenario: Scope cannot be bypassed through a due or asked path

- **GIVEN** a due entry belonging to `marketing`
- **WHEN** an `app-web` supervisor lists due items or tries to mark entries for its mailbox
- **THEN** the due listing excludes it and the scope-filtered asked operation does not assign it to app-web

### Requirement: Due, answered and prompt wakeups use the lock's queue scope

`askdue.askdue_state`, `askdue_line` and `askdue_events` in
`global/scripts/lib/supervisor/askdue.py`; `questions_wake.queue_source`, `recent_answers` and `answered_line` in
`questions_wake.py`; and a new `session_scope` helper in `global/hooks/ask-queue-prompt` SHALL propagate the scoped lock
or questions-session membership before reading, announcing or injecting entries. Queue failures SHALL retain their
current advisory/fail-open behavior without broadening the scope to the whole repository.

#### Scenario: Another scope's due entry does not block guard

- **GIVEN** main has no due entries and `marketing` has one
- **WHEN** main computes ASKDUE or guard state
- **THEN** main receives no ASKDUE line for the marketing entry

#### Scenario: Answers wake only their own supervisor

- **GIVEN** answered entries for both `app-web` and `marketing`
- **WHEN** each lock's watcher computes ANSWERED
- **THEN** each lists only its own answered ids and records announcements under its scoped key

#### Scenario: Prompt injection follows the questions session

- **GIVEN** two live questions sessions and entries for both scopes
- **WHEN** the prompt hook runs for the `marketing` questions session after its lock allows the batch
- **THEN** it injects only marketing's ordered entries and does not mention app-web content

#### Scenario: An unreadable scoped queue does not expose all scopes

- **GIVEN** queue reading fails or returns an unknown shape
- **WHEN** a scoped questions session asks for its entries
- **THEN** the existing failure behavior applies and the implementation does not substitute an unscoped listing
