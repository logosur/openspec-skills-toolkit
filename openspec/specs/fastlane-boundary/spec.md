# fastlane-boundary Specification

## Purpose

TBD - created by archiving change access-setup-assistant. Update Purpose after archive.

## Requirements

### Requirement: The wrapper is an allow-list that writes the command itself
`stores fastlane` SHALL run fastlane only for the operations of design D8, with an argument list the wrapper builds from validated values. Any other operation, parameter, repeated parameter, value or `-` option SHALL exit 6 without starting fastlane.

#### Scenario: Production, review and lane requests
- **GIVEN** a configured Play app and iOS app, an existing file `F` ending in `.aab` and a fake `fastlane`
- **WHEN** each of these runs: `upload track:production aab:F`, `upload aab:F` (no track), `promote from:internal to:production version_code:3`, `promote from:production to:beta version_code:3`, `upload track:beta aab:F rollout:0.5`, `upload track:beta aab:F release_status:inProgress`, `supply track:production`, `deliver`, `upload_to_app_store submit_for_review:true`, `upload_to_testflight`, `precheck`, `run upload_to_play_store`, `release`, `lane check_metadata`
- **THEN** each exits 6 and the fake `fastlane` was never started

#### Scenario: Look-alike values and smuggled options
- **GIVEN** the otherwise valid request `upload track:beta aab:F`, which exits 0
- **WHEN** it runs with `track:beta` replaced by `track:Production`, `track:wear:internal` or `track:qa-team`, or with one of these added: a second `track:`, `--track production`, `track_promote_to:production`, `package_name:com.example.other`, `json_key:/x`, `metadata_path:/x` or `skip_upload_metadata:false`
- **THEN** each exits 6 and fastlane was never started

#### Scenario: Refused even when nothing is configured
- **GIVEN** an empty configuration
- **WHEN** a production upload is requested
- **THEN** it exits 6, not 5

#### Scenario: Operation of the other provider
- **WHEN** `upload track:beta aab:missing.aab` runs for an iOS app
- **THEN** it exits 6

#### Scenario: Too few words
- **WHEN** `stores fastlane` and `stores fastlane demo` run
- **THEN** each exits 2

### Requirement: Values are validated exactly
A parameter word SHALL be split at its first `:` only. Keys, tracks and release statuses SHALL be matched by exact set membership, patterns SHALL be matched with `re.fullmatch`, digits SHALL be ASCII `[0-9]+`, and a value that is empty or holds whitespace, a control character or NUL SHALL be refused.

#### Scenario: Trailing newline and non-ASCII digit
- **WHEN** `promote from:internal to:alpha` runs with `version_code:7` followed by a newline, or with `version_code:` followed by the Arabic-Indic digit seven (U+0667)
- **THEN** each exits 6 and fastlane was never started

#### Scenario: Newline, empty value and space in a track
- **WHEN** `upload aab:F` runs with `track:beta` followed by a newline, with `track:`, or with `track: beta`
- **THEN** each exits 6 and fastlane was never started

#### Scenario: NUL and control characters
- **WHEN** the parser is given a value holding NUL or an escape character
- **THEN** it refuses

#### Scenario: Only the first colon splits
- **WHEN** `upload track:beta aab:a:b.aab` runs with that file present
- **THEN** the fake receives the absolute path of `a:b.aab`

### Requirement: The order of checks fixes the code
A request refused by the grammar SHALL exit 6 before any configuration or file is looked at; a missing file, a wrong suffix or a mapping holding a private key SHALL exit 2 only after the request, the app and its provider were accepted (design D7).

#### Scenario: Policy beats the file
- **WHEN** `upload track:production aab:/no/such.txt` runs
- **THEN** it exits 6

#### Scenario: Bad file
- **GIVEN** a configured Play app
- **WHEN** `upload track:beta aab:missing.aab` runs, and again with an existing file ending in `.txt`
- **THEN** each exits 2 and fastlane was never started

### Requirement: A named file is what it resolves to
Each file of `aab:`, `apk:` and `mapping:` SHALL be resolved with `realpath`; the suffix SHALL be checked on the resolved path and that path SHALL be the one passed to fastlane. A `mapping:` file whose content holds a PEM private-key block, whole or started, with real or escaped newlines, SHALL be rejected. Each rejection exits 2 without starting fastlane.

#### Scenario: A link with an allowed name to another file
- **GIVEN** links named `x.aab`, `x.apk` and `x.txt` that point to a service-account file, to a `.p8` or to a file with another suffix, directly or through a chain
- **WHEN** an upload names one as `aab:`, `apk:` or `mapping:`
- **THEN** it exits 2 and fastlane was never started

#### Scenario: A link to a file of the right kind
- **GIVEN** `latest.aab` and `latest.txt`, links to `out/real.aab` and `out/real.txt`
- **WHEN** an upload names them
- **THEN** the argument list holds the resolved absolute paths and not the link names

#### Scenario: A private key as a mapping
- **GIVEN** `.txt` files holding a PEM key, a service-account JSON, a key block among mapping lines or a block with no end, and a link ending in `.txt` to one of them
- **WHEN** `upload track:beta aab:F mapping:` names one
- **THEN** it exits 2, nothing of the key is printed and fastlane was never started

### Requirement: Testing-track writes touch only the track
An `upload` or `promote` SHALL name its track explicitly, SHALL accept only `internal`, `alpha` and `beta`, and SHALL always disable listing, image, screenshot and release-note uploads.

#### Scenario: Upload to a testing track
- **WHEN** `upload track:beta aab:app.aab` runs
- **THEN** the fake received exactly the arguments of design D8, with an absolute file path and all four listing skips true

#### Scenario: Promotion between testing tracks
- **WHEN** `promote from:internal to:alpha version_code:7` runs
- **THEN** the fake received the D8 arguments with both binary skips true and the four listing skips true

### Requirement: Reads pass
The read operations SHALL run for their provider; production SHALL be accepted as a track only by the two Play reads.

#### Scenario: Reads
- **WHEN** `track_version_codes track:production`, `track_release_names track:internal`, and on iOS `testflight_build_number` and `app_store_build_number` run
- **THEN** the fake receives the matching `run` action and the exit code is 0

### Requirement: Operations ignore the project and the caller's environment
An operation SHALL run in a new empty private directory with an environment built from an allow-list, a closed stdin and a `fastlane` found only on absolute `PATH` entries.

#### Scenario: Hostile surroundings
- **GIVEN** a caller directory with `fastlane/Fastfile`, `Supplyfile`, `.env` and a `fastlane` script, a relative `PATH` entry, and the variables `SUPPLY_TRACK`, `SUPPLY_TRACK_PROMOTE_TO`, `DELIVER_SUBMIT_FOR_REVIEW`, `FASTLANE_SESSION`, `RUBYOPT`
- **WHEN** an upload runs from there
- **THEN** the fake ran in an empty directory, saw none of those variables, was the one on the absolute entry, and the directory is gone afterwards

### Requirement: Credentials come by environment and never reach the output
Credentials SHALL be passed only through the variables of design D11, never in an argument list. The Play key SHALL be read in memory only to redact it. Key material in fastlane's output SHALL be replaced before the output is cut and printed, in its escaped form, with real newlines, and for the iOS `.p8`. A temporary iOS key file SHALL be private and removed when the run ends.

#### Scenario: Play
- **WHEN** an operation runs
- **THEN** `SUPPLY_JSON_KEY` holds the configured path, no argument holds it, and the wrapper wrote no copy of the key

#### Scenario: iOS, success and failure
- **WHEN** an iOS read runs, again with a fake that fails, and again with a wrapper that receives `SIGTERM`
- **THEN** the fake saw a 0600 JSON file named by `APP_STORE_CONNECT_API_KEY_PATH` outside its working directory, and the file no longer exists afterwards

#### Scenario: Escaped Play key
- **GIVEN** a fake that prints the service-account file as it is, with literal backslash-n inside the key
- **THEN** the output holds `[redacted]` and no body line of the key

#### Scenario: Play key with real newlines
- **GIVEN** a fake that prints the decoded private key
- **THEN** the output holds `[redacted]`, no key block and no body line of 8 characters or more

#### Scenario: iOS key
- **GIVEN** a fake that prints the `.p8`, and the temporary JSON file it was given
- **THEN** no body line of the key appears in the output

#### Scenario: Key cut by the line limit
- **GIVEN** a fake that prints the key followed by enough lines for the 60-line limit to fall inside the key block
- **THEN** no body line of the key appears in the output

#### Scenario: Key not set or absent
- **WHEN** `play.key_file` is unset, or names a path where nothing exists
- **THEN** the wrapper exits 5 without starting fastlane

#### Scenario: A key pasted where its path belongs
- **GIVEN** a `key_file` setting that holds the private key itself instead of a path
- **WHEN** an operation runs, and `stores doctor` runs
- **THEN** both exit 3, say that the setting holds a private key, print nothing of it and start no operation

#### Scenario: Key not private or not parsable
- **WHEN** the key file has mode 0644, or is not a service-account key
- **THEN** the wrapper exits 3 without starting fastlane

### Requirement: Failures are plain
A missing `fastlane` SHALL exit 3, a failing run SHALL exit 1 naming fastlane's status, a run past the timeout SHALL be killed with its process group and exit 1, and output SHALL be cut to the last 60 lines with the total stated.

#### Scenario: Failure, absence, timeout
- **WHEN** the fake exits 7, is absent, or sleeps past a one-second timeout
- **THEN** the codes are 1, 3 and 1 respectively and no child survives

#### Scenario: Long and coloured output
- **GIVEN** a fake that prints 200 lines with terminal escape sequences
- **THEN** the last 60 lines are printed, the total 200 is stated and no escape character appears

### Requirement: Doctor detects fastlane
`stores doctor` SHALL report fastlane's version or its absence without changing its exit code.

#### Scenario: Present and absent
- **GIVEN** a fake that answers `--version`, then a `PATH` without it
- **THEN** the line shows the version, then `absent`, and the exit code is the same in both

#### Scenario: Version unknown
- **GIVEN** a fake whose `--version` fails, prints no version line, or does not return in time
- **THEN** the line says the version is unknown and the exit code is unchanged

### Requirement: The limits are written down
The design SHALL state what the boundary does not cover, and the `stores` help SHALL list the operations, the exit codes 5 and 6, and say that the wrapper is not a sandbox.

#### Scenario: Help
- **WHEN** `stores --help` runs
- **THEN** it lists the six operations, the exit codes 5 and 6, and says the wrapper is not a sandbox
