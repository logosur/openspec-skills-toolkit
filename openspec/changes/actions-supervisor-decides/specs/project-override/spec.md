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
