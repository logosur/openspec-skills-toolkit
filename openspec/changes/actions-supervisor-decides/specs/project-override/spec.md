## ADDED Requirements

### Requirement: Keys the project's supervisor decides

A key of class `decide` SHALL be an operational decision of the project's supervisor, written with its reason. It
SHALL be in force as soon as the file says so, without the owner's approval. `project-override keys` SHALL print its
class, and `project-override show` SHALL mark it in force and SHALL say `no approval needed` for a file whose keys need
none.

#### Scenario: A file with only decided keys needs no approval

- **GIVEN** an unapproved `supervision.json` with only a valid `actions_auto_allowed`
- **WHEN** `project-override show` runs
- **THEN** the file says `no approval needed` and the key says `in force`

### Requirement: Editing a decided key keeps the approval of the other keys

`project-override approve` SHALL record, next to the SHA-256 of the bytes, a digest of the file's content and a digest
of its content without its `decide` keys. An approval SHALL stay in force when the bytes are unchanged, or when the
content changed only in `decide` keys; any other edit, a formatting-only one included, SHALL withdraw it. An approval
recorded before this requirement SHALL be upgraded the first time it is read with its file unchanged.

#### Scenario: Declaring a workflow keeps an approved grant

- **GIVEN** an approved `supervision.json` with `{"free_messages": true}`
- **WHEN** the file is rewritten with an added valid `actions_auto_allowed` entry
- **THEN** `free_messages` is still in force

#### Scenario: Changing the grant withdraws it

- **GIVEN** the same approved file
- **WHEN** `free_messages` changes, or only the formatting of the file changes
- **THEN** `free_messages` is not in force and `show` says it needs approval

#### Scenario: An approval recorded before keeps working and is upgraded

- **GIVEN** an approval entry with only `sha256` of the current bytes of a `supervision.json` with `free_messages`
- **WHEN** a piece reads `free_messages`, and the file is then rewritten adding a valid `actions_auto_allowed` entry
- **THEN** both reads find `free_messages` in force

#### Scenario: Returning to the approved content in another format withdraws the grant

- **GIVEN** an approved `supervision.json` with `{"free_messages": true}`, to which the supervisor added a valid
  `actions_auto_allowed` entry and then removed it by rewriting the file with other formatting
- **WHEN** `free_messages` is read
- **THEN** it is not in force (a formatting-only edit needs a new approval), and it is again in force if the exact
  bytes that were approved are restored

### Requirement: A digest that cannot be computed never approves

The content digests SHALL be computable for any text a JSON file can hold, a lone surrogate included, with the same
canonical form for every text that was encodable. For a file whose digests cannot be computed no content-digest match
SHALL ever count as an approval.

#### Scenario: A lone surrogate in a reason does not break the approvals

- **GIVEN** an approved `supervision.json` with `free_messages` and an entry whose `why` has a lone surrogate
- **WHEN** `approve`, `show` and `check` run and a decided key of the file changes
- **THEN** none of them fails with a traceback, the entry is a problem of the file (not text), and `free_messages`
  stays in force

### Requirement: Approvals are never lost by a read or a failed write

The approvals file SHALL be written only by an explicit `approve` or `revoke` of the owner, or by the upgrade of a legacy
entry that was found in it. A file that cannot be read SHALL never be written over, and every write SHALL be atomic
(temporary file in the same folder, then replace) under the same lock.

#### Scenario: A failed read never empties the approvals

- **GIVEN** a legacy approval entry, and a second read of the approvals file that fails after the first one saw it
- **WHEN** the upgrade of the legacy entry runs
- **THEN** the approvals file keeps exactly the bytes it had; a broken or unreadable file is never rewritten by a read,
  and an explicit `approve` keeps a broken file aside before starting a new one
