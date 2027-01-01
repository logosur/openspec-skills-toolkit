# access-setup Specification

## Purpose

TBD - created by archiving change access-setup-assistant. Update Purpose after archive.

## Requirements

### Requirement: Unconfigured access has its own exit code
When an access command of `mailbox` or `stores` cannot run only because its configuration piece or a file that piece names is missing, the command SHALL exit 5, print exactly one compact JSON line on stdout with `not_configured`, `piece`, `missing`, `setup` and `skipped`, and one human line on stderr. It SHALL NOT use 5 for a broken key, a rejected login, a permission error or an unknown name while other entries are configured.

#### Scenario: Nothing is configured
- **GIVEN** a temporary home with no config piece and no override
- **WHEN** `mailbox search work` and `stores tracks demo` run
- **THEN** each exits 5 and its single stdout line names its piece and the missing setting

#### Scenario: The named credentials file is absent
- **GIVEN** an account whose only backend is `imap` with a `credentials_file` that does not exist, and a Play app whose `play.key_file` does not exist
- **WHEN** a search and a store read run
- **THEN** each exits 5 with `why` `file_missing` and nothing is sent to any server

#### Scenario: Another backend still answers
- **GIVEN** an account with `imap` not configured and a usable `local` store
- **WHEN** a search runs
- **THEN** it exits 0 with the local results

#### Scenario: A wrong file is not "not configured"
- **GIVEN** a key file that exists with mode 0644, then a directory at the configured path
- **WHEN** a store read runs
- **THEN** it exits 3 as before

#### Scenario: A setting is missing and so is openssl
- **GIVEN** a Play app with no `play.key_file` and a `PATH` without `openssl`
- **WHEN** a store read runs
- **THEN** it exits 5

#### Scenario: A second backend that is not there
- **GIVEN** an account with `imap` not configured and a `local` store that is not there
- **WHEN** a search runs, again with `--backend local`, and again with `--backend imap`
- **THEN** each exits 3 as before

#### Scenario: A credentials file without the password
- **GIVEN** an account whose only backend is `imap` and a 0600 credentials file without the password variable
- **WHEN** a search runs
- **THEN** it exits 5 and `missing` names `password_var`

#### Scenario: An address of the console that is not configured
- **GIVEN** a Play app and no `play.developer_id`
- **WHEN** `stores url play` runs
- **THEN** it exits 5 and `missing` names `play.developer_id` with `why` `unset`

#### Scenario: Unreadable piece
- **GIVEN** an installed `stores` piece that is not JSON and no override
- **WHEN** a store read runs
- **THEN** it exits 5 with `missing` `apps` and `why` `invalid_config`

#### Scenario: A typo is still a usage error
- **GIVEN** one configured account
- **WHEN** `mailbox search other` runs
- **THEN** it exits 2

#### Scenario: Listing commands keep their codes
- **GIVEN** nothing configured
- **WHEN** `mailbox accounts` and `stores apps` run
- **THEN** each exits 0 and says nothing is configured

### Requirement: Placeholders count as not set
A value containing the marker `__FILL_IN__` SHALL be treated as not set, and an account or app entry holding it SHALL NOT be used by an access command.

#### Scenario: A freshly created template
- **GIVEN** the override piece the assistant just created, unedited
- **WHEN** an access command runs
- **THEN** it exits 5 with `why` `placeholder` or `unset` and no connection is attempted

### Requirement: The override piece takes effect without reinstalling
`mailbox`, `stores` and `access-setup` SHALL read the override piece over the installed piece. They SHALL skip that layer when `CLAUDE_TOOLKIT_CONFIG_DIR` is set and `CLAUDE_TOOLKIT_OVERRIDE` is not, or when `CLAUDE_TOOLKIT_OVERRIDE` is empty.

#### Scenario: Edit and use
- **GIVEN** an installed empty piece and an override piece with one account
- **WHEN** `mailbox accounts` runs
- **THEN** the account is listed

#### Scenario: Redirected configuration stays closed
- **GIVEN** `CLAUDE_TOOLKIT_CONFIG_DIR` set, `CLAUDE_TOOLKIT_OVERRIDE` unset, and an override under the temporary home with one account
- **WHEN** `mailbox accounts` runs, and again with `CLAUDE_TOOLKIT_OVERRIDE` empty
- **THEN** the account is not listed

### Requirement: The assistant lists what is missing
`access-setup --check` SHALL write nothing, print each missing item per piece as design D5 defines them, and exit 0 when nothing is missing and 5 otherwise.

#### Scenario: Check on an empty machine
- **GIVEN** nothing configured
- **WHEN** `access-setup --check` runs
- **THEN** it exits 5, names both pieces, and the temporary home is unchanged

#### Scenario: One provider only
- **GIVEN** a Play app with its private key file and no iOS app or setting
- **WHEN** `access-setup stores --check` runs
- **THEN** it exits 0 and names no `ios` setting

#### Scenario: Machine-readable check and usage errors
- **WHEN** `access-setup --check --json` runs, then `--json` alone, `--check --skip` and `access-setup other`
- **THEN** the first prints one document with the missing items per piece, and the others exit 2 and write nothing

### Requirement: The assistant creates the piece and opens it
`access-setup [PIECE]` SHALL create `<override>/config/<piece>.json` from a template with marked placeholders and no secret when that file does not exist and something is missing, print its absolute path, and open it with the system opener. It SHALL NOT rewrite an existing file, SHALL NOT change an effective value, and SHALL NOT create anything for a complete piece.

#### Scenario: First setup
- **GIVEN** nothing configured, a desktop session and a fake opener on `PATH`
- **WHEN** `access-setup stores` runs
- **THEN** the file exists with mode 0600 and placeholders, its path is printed, the fake opener received that path, and the exit code is 0

#### Scenario: Existing file
- **GIVEN** an override piece with the owner's content
- **WHEN** `access-setup stores` runs
- **THEN** the file is byte-identical and is the path opened

#### Scenario: Partly configured
- **GIVEN** an installed piece with a real app and no `play.key_file`
- **WHEN** `access-setup stores` runs
- **THEN** the new override piece holds only the missing setting and `stores apps` still lists the real app

#### Scenario: No desktop or no opener
- **GIVEN** no `DISPLAY` and no `WAYLAND_DISPLAY`, or `--no-open`, or no `xdg-open` on `PATH`, or an `xdg-open` that fails
- **WHEN** `access-setup mailbox` runs
- **THEN** the path is printed and the exit code is 0; nothing is opened in the first three cases and the failure is reported in the last

#### Scenario: Override disabled
- **GIVEN** `CLAUDE_TOOLKIT_OVERRIDE` empty
- **WHEN** `access-setup stores` runs
- **THEN** it exits 3, says why and writes nothing

### Requirement: A skip is recorded and does not silence anything
`access-setup [PIECE] --skip` SHALL record the skip and create nothing. A later unconfigured access SHALL still exit 5, with `skipped` true.

#### Scenario: Skip then need
- **GIVEN** nothing configured
- **WHEN** `access-setup mailbox --skip` runs and then `mailbox search work`
- **THEN** the first exits 0, the second exits 5 with `"skipped":true`

### Requirement: The installer reports without failing
When the `access` module is installed, `./install.sh install` SHALL end by listing what is missing and the command that sets it up, SHALL NOT change its exit code because of it, SHALL NOT execute an installed piece, and SHALL NOT write anything for the check. A dry run SHALL NOT run it.

#### Scenario: Install on an empty machine
- **GIVEN** a temporary home
- **WHEN** `install` runs with the `access` module
- **THEN** it exits 0 and its output names the missing items of `mailbox` and `stores` and `access-setup`

#### Scenario: The check itself fails
- **GIVEN** a check that raises
- **WHEN** `install` runs
- **THEN** it exits 0 and prints one note

#### Scenario: Module not installed
- **GIVEN** an install without `access`
- **THEN** no access line is printed

### Requirement: The skill says what a session does
The `cuentas-externas` skill SHALL say what a session does on exit 5 (stop what needs the access, say what is missing, offer to set up now or skip, continue other work, ask again next time, never take a secret in the conversation) and on exit 6 (do not work around the refusal), in a file installed beside it that its body points to, without growing past the existing size limit of the body.

#### Scenario: Reading the skill
- **WHEN** the installed skill folder is read
- **THEN** the body names codes 5 and 6, `stores fastlane` and `setup.md`, `setup.md` names both codes, `access-setup` and `--skip`, and the body is at most 1862 characters

### Requirement: Checks never touch the owner's setup or desktop
Tests, contract probes and the example run SHALL use a temporary home, config directory and override, SHALL NOT be able to open a desktop application, and SHALL NOT run a real fastlane (design D15).

#### Scenario: A poisoned override in the caller's environment
- **GIVEN** `CLAUDE_TOOLKIT_OVERRIDE` pointing at a directory whose pieces add an account and an app
- **WHEN** the access tests and both self-tests run
- **THEN** they pass as without it
