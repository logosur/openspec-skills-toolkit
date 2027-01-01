## MODIFIED Requirements

### Requirement: A supervisor is never closable by another scope
`closable.closable_report` and `backlog.idle_block` SHALL leave a supervisor of another scope out of the closable
candidates, cache, closer announcements and Stop reasons of every scope but `main`. The root SHALL have as a candidate a
supervisor of any scope whose mission is closed, or that owns no live lock. A supervisor that owns a live lock with an open
mission SHALL be a candidate of nobody. One that is asleep by order SHALL be a candidate of nobody.

#### Scenario: A live supervisor with its mission open
- **GIVEN** the live `app-web` lock is owned by a session with an open mission, idle for hours
- **WHEN** `closable` runs for `main`, `marketing` and `app-web`
- **THEN** that session is a candidate of none of them

#### Scenario: A supervisor that released its lock
- **GIVEN** a `marketing` supervisor whose lock was released, recorded in `closed/<key>--marketing.json`, and still open
- **WHEN** `closable` runs for `main` and `app-web`
- **THEN** it is a candidate of `main` and not of `app-web`

#### Scenario: A supervisor with no lock on record
- **GIVEN** an idle session titled as the `marketing` supervisor that no lock registers
- **WHEN** `closable` runs for `main` and `app-web`
- **THEN** it is a candidate of `main` only

#### Scenario: Asleep by order
- **GIVEN** that same session in a scope the project declares asleep
- **WHEN** `closable` runs for `main`
- **THEN** it is not a candidate
