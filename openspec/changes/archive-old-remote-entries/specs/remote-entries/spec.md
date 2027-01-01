# Spec — remote-entries

## ADDED Requirements

### Requirement: RE1 — An older entry of a connected session is archived
An entry (a row of kind `bridge` in the account's list of active sessions) SHALL be archived when it has been disconnected for `remote_archive_after_h` (RE3), it carried the
suffix of a previous connection before this run, and another entry of the same open session is connected and has a later last event. The session of an entry is the one
whose app record names it in `bridgeSessionIds`, never the one with its title.

#### Scenario: The session is connected through a newer entry
- **GIVEN** an open session with two entries: one with the suffix, disconnected, and one connected, created 100 hours ago
- **WHEN** `titles --fix` runs
- **THEN** the first one is archived and the second one is not touched

#### Scenario: The newer entry is disconnected too
- **GIVEN** the same session with both entries disconnected
- **WHEN** `titles --fix` runs
- **THEN** none is archived

#### Scenario: Another session with the same title
- **GIVEN** an old entry with the suffix, and a connected entry with the same title without the suffix that belongs to another session
- **WHEN** `titles --fix` runs
- **THEN** none is archived

#### Scenario: It does not carry the suffix yet
- **GIVEN** an older entry of a connected session, old enough, with the title of its session
- **WHEN** `titles --fix` runs
- **THEN** it gets the suffix and is not archived in that run

### Requirement: RE2 — The entry of an archived session is archived
An entry SHALL be archived when it has been disconnected for `remote_archive_after_h` (RE3), exactly one session of the app names it, and every record of that session, in every
account folder, is archived. The records of the session SHALL be found by the id of the session, so that one that does not name the entry counts too.

#### Scenario: Archived in every account
- **GIVEN** an old entry whose session has five records, all archived
- **WHEN** `titles --fix` runs
- **THEN** it is archived

#### Scenario: Open in one account
- **GIVEN** the same entry, and one of the five records is not archived
- **WHEN** `titles --fix` runs
- **THEN** it stays

#### Scenario: The open record does not name the entry
- **GIVEN** the same entry, and the one record that is not archived has no entries at all
- **WHEN** `titles --fix` runs
- **THEN** it stays, and the line says that its session is open

#### Scenario: A record that cannot be read
- **GIVEN** the same entry, and the file of one of the five records is cut in half
- **WHEN** `titles --fix` runs
- **THEN** it stays, and the line says that a record cannot be read

#### Scenario: A folder that cannot be listed
- **GIVEN** the same entry, archived in one account, and the folder of another account that cannot be listed
- **WHEN** `titles --fix` runs
- **THEN** it stays, and one line says which folder

### Requirement: RE3 — A day disconnected is proven, not guessed
Only the value `disconnected` of `connection_status` SHALL count as disconnected. An entry SHALL count as disconnected for `remote_archive_after_h` when every list with it that the
runs with `--fix` read in that time shows it so, no more than a day apart, or when a newer entry of its session, connected now, was created that long ago and after its
last event. The time of its last event alone SHALL NOT be a proof: a connected session that nobody uses has none for hours.

#### Scenario: An idle session has just been disconnected
- **GIVEN** an entry whose last event is two days old, seen connected an hour ago and disconnected now, of an archived session
- **WHEN** `titles --fix` runs
- **THEN** it stays

#### Scenario: Seen disconnected for a day
- **GIVEN** the same entry, seen disconnected in every list of the last 24 hours
- **WHEN** `titles --fix` runs
- **THEN** it is archived

#### Scenario: A list that failed in between
- **GIVEN** the same entry, and one list of that day that could not be read
- **WHEN** `titles --fix` runs
- **THEN** it is archived: a failed list says nothing either way

#### Scenario: Another account in between
- **GIVEN** the same entry, and eight hours of that day in which the list was the one of another account
- **WHEN** `titles --fix` runs with the first account again
- **THEN** it is archived: what was seen is kept for a day

#### Scenario: The clock goes back, or nobody looks for more than a day
- **GIVEN** the same entry, and a last look more than a day ago or in the future
- **WHEN** `titles --fix` runs
- **THEN** it stays and its day starts again

#### Scenario: Both entries were alive at once
- **GIVEN** an older entry whose last event is later than the creation of the newer one, not yet seen disconnected for a day
- **WHEN** `titles --fix` runs
- **THEN** it stays

#### Scenario: A list kept by the version before
- **GIVEN** a kept list whose rows do not say whether they are connected
- **WHEN** `titles --fix` runs
- **THEN** nothing is archived, and without `--fix` one line says that the rows do not tell

### Requirement: RE4 — What is not proven stays, and says why
An entry disconnected for `remote_archive_after_h` that meets neither RE1 nor RE2 SHALL stay as it is, and `titles` SHALL say why in one line. Without `--fix`, `titles` SHALL say
which ones it would archive and send nothing.

#### Scenario: No record on this machine
- **GIVEN** the entry of the permanent access of a project, old enough, that no app record names
- **WHEN** `titles --fix` runs
- **THEN** it stays, and the line says that no session of this machine has it

#### Scenario: Two sessions name the same entry
- **GIVEN** an old entry named by the records of two archived sessions
- **WHEN** `titles --fix` runs
- **THEN** it stays

#### Scenario: Without `--fix`
- **GIVEN** an entry that meets RE1
- **WHEN** `titles` runs
- **THEN** it says that it would archive it and why, and sends nothing

#### Scenario: Remote Control was switched off in an open session
- **GIVEN** an open session whose only entry is disconnected for a week
- **WHEN** `titles --fix` runs
- **THEN** it stays

### Requirement: RE8 — A permanent access is never touched
An entry whose title begins with `remote_permanent_prefix` ("Control remoto de " as it is shipped; empty turns this off), without counting capitals or extra blanks, SHALL be neither renamed
nor archived, whatever app record names it.

#### Scenario: A session names it
- **GIVEN** the disconnected entry of a permanent access, old enough, named by an open session connected through a newer entry, or by one archived in every account
- **WHEN** `titles --fix` or the watchdog runs
- **THEN** it keeps its title, it is not archived, and the line says that it is a permanent access

### Requirement: RE5 — It acts on what is true now, once
Before the first archive of a run the list SHALL be read again, and the entry SHALL still be disconnected there and, for RE1, its newer one connected. The only change sent SHALL be the
archive of that entry. Two runs at once SHALL send it once. Each one SHALL leave a line in `cloud-actions.log` with its id, its title and the proof, and leave the kept list.

#### Scenario: It has connected again
- **GIVEN** an entry that meets RE1 in the kept list, and a service where it is connected again
- **WHEN** `titles --fix` runs
- **THEN** nothing is archived

#### Scenario: A list kept with a clock that was ahead
- **GIVEN** a kept list dated in the future, and a service where the entry is connected again
- **WHEN** `titles --fix` runs
- **THEN** the list is read from the service and nothing is archived

#### Scenario: Somebody brings it back
- **GIVEN** an entry that was archived here and is in the list again, disconnected for more than a day
- **WHEN** `titles --fix` runs
- **THEN** it stays, and the line says so

#### Scenario: Two runs in a row
- **GIVEN** an entry that meets RE1
- **WHEN** `titles --fix` runs twice
- **THEN** the service gets one request to archive

#### Scenario: Already archived
- **GIVEN** an entry that meets RE1, and a service that answers 409
- **WHEN** `titles --fix` runs
- **THEN** it counts as archived

### Requirement: RE6 — A refusal stops neither the others nor the next try
A refusal by the service SHALL not stop the other entries. 403 and 404 SHALL count as skipped, as in a rename. A network failure SHALL end the run without counting against any entry. After
three refusals in a row of the same entry `titles` SHALL say it, and the watchdog SHALL try it once a day.

#### Scenario: The service refuses one
- **GIVEN** two entries that meet RE1, and a service that answers 500 to the first one
- **WHEN** `titles --fix` runs
- **THEN** the second one is archived, and the line of the first one says the code

#### Scenario: The network fails
- **GIVEN** an entry that meets RE1, and a service that does not answer the archive
- **WHEN** `titles --fix` runs three times, and then the service answers
- **THEN** the fourth one archives it

### Requirement: RE7 — Cheap, and it can be turned off
The records of archived sessions SHALL be looked up only for an entry that is old enough and that no open session names. An entry that stays, that the service skips, or that it has
refused three times SHALL not be taken up again by the watchdog for a day. A folder or a file that cannot be used SHALL be one line, never a failure of `titles`. `remote_archive_after_h: 0` SHALL turn all of it off. Only the run over every session with Remote Control included SHALL archive.

#### Scenario: The watchdog runs twice in ten minutes
- **GIVEN** an entry that no record names, and a watchdog that has just looked
- **WHEN** it runs again
- **THEN** it does not look up the records of any archived session

#### Scenario: Turned off
- **GIVEN** `remote_archive_after_h: 0` and an entry that meets RE1
- **WHEN** `titles --fix` runs
- **THEN** it stays and no line speaks of it

#### Scenario: One supervisor asks for its own
- **GIVEN** an entry that meets RE1
- **WHEN** `beat`, `titles --fix --session` of one supervisor or `titles --json --fix` runs
- **THEN** nothing is archived
