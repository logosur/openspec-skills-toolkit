# Design — access-setup-assistant

Marks: **FACT** (read or run), **INFERENCE**, **HYPOTHESIS** (to be proven by a task), **UNKNOWN**.

fastlane facts below come from its public source (main branch) read while writing this change. fastlane was not installed while writing it.

## D1 — Exit codes and the machine-readable line

**FACT:** `lib/access/output.py` uses 0 ok, 1 error, 2 usage, 3 unavailable, 4 not found, 10 delegated. This change adds `NOT_CONFIGURED = 5` and `REFUSED = 6`.

On 5, the command prints exactly one line on stdout, compact JSON, with or without `--json`:

```json
{"missing":[{"setting":"play.key_file","why":"file_missing"}],"not_configured":true,"piece":"stores","setup":"access-setup stores","skipped":false}
```

and one human line on stderr (a configuration-problem line the command already prints may come before it). The line never carries file content or a configured value.

- `setting` is a dotted path inside the piece: `accounts`, `accounts.<name>.<field>`, `apps`, `apps.<alias>.<field>`, `play.<field>`, `ios.<field>`.
- `why` is one of `unset`, `placeholder`, `file_missing`, `invalid_config`. `invalid_config` is used, on `accounts` or `apps`, when a layer's piece file exists but cannot be read as a JSON object and nothing usable is left.
- `missing` lists what blocks this command.
- `skipped` says whether `access-setup <piece> --skip` is recorded.

## D2 — What is "not configured", and what is not

| Case | Code |
|------|------|
| Access command that needs an account or app, and the piece has no usable one (absent, empty, only placeholders, or unreadable JSON) | 5 |
| Access command on an account or app whose entry holds a placeholder | 5 |
| A named account or app does not exist while others are usable | 2 (unchanged) |
| An entry that is wrong in another way (no address, unknown backend, unknown provider) | 2 (unchanged) |
| Account whose **only** backend is `imap`: `host` or `credentials_file` unset, the named file absent, or the private file holds no password variable (`accounts.<name>.imap.password_var`, `unset`) | 5 |
| Account with a second backend, `imap` not configured: another backend answers, or none does | 0, or 3 (unchanged), also with `--backend` |
| Store read or `url`: `key_file` (iOS also `key_id`, `issuer_id`) unset or the named file absent; app without `id`; `url` without `developer_id` or `console_id` it needs | 5 |
| A key or credentials file that exists but is not private (mode 0644), is not a regular file or does not parse; a rejected login; a missing `openssl` while everything is configured; a service error; a connector or local store that is not there | unchanged (3 or 1) |

"Absent" means no file system entry at that path; anything that exists there is not "absent". When a setting is missing and `openssl` is also missing, the setting wins (5). `apps --remote` follows the store-read row for the `ios` settings; having no iOS app keeps its present code.

Access commands are: `mailbox folders|search|show|thread|save|where|whoami`; `stores tracks|reviews|listing|versions|builds|review|public|url|fastlane` and `apps --remote`. `accounts`, `apps`, `doctor`, `self-test` and `--help` answer a question about the configuration itself and keep their present codes, so the existing contract probes keep their meaning.

## D3 — Marked placeholders

A template value starts with `__FILL_IN__`. Any string containing that marker is treated as not set. An `accounts` or `apps` entry holding a placeholder in any value is not used by an access command and is reported as missing until it is filled in or deleted; `accounts` and `apps` (the listing commands) still list it. A placeholder in `play` or `ios` unsets that one setting. Templates give their example entries neutral names (`main`, `my-app`) and put placeholders only in fields that are required.

## D4 — Where the configuration is written, and read

**FACT:** the installed `~/.claude/toolkit/config/<piece>.json` is generated from the toolkit defaults plus the override; an install refuses when that file was edited in place (`plan.py`, `cli.py`). So the assistant writes `<override>/config/<piece>.json`, where `<override>` is `$CLAUDE_TOOLKIT_OVERRIDE`, else `~/.config/claude-toolkit` (the installer's own rule, `paths.resolve_override`).

So that an edit works at once, `mailbox`, `stores` and `access-setup` read three layers: code defaults, the installed piece, the override piece (deep merge). The next install writes the same values into the installed piece, so the layers agree.

- An override piece that is not a JSON object is reported in one line and that layer is ignored.
- `CLAUDE_TOOLKIT_CONFIG_DIR` set and `CLAUDE_TOOLKIT_OVERRIDE` unset: the override layer is skipped, so a redirected configuration stays closed. `CLAUDE_TOOLKIT_OVERRIDE=""` also skips it. In both cases `access-setup` without `--check` or `--skip` writes nothing, says why and exits 3: it would create a file nothing reads.
- Known limit: a key removed from the override stays in the installed piece until the next install.
- Only these two pieces get the extra layer; `toolkit_config.load` is not touched.

## D5 — `access-setup`

```
access-setup [mailbox|stores] [--check [--json]] [--skip] [--no-open]
```

Without a piece it works on both. It never prompts: a session asks in its own conversation and then runs it. `--check` with `--skip`, `--json` without `--check` and an unknown piece are usage errors (2).

What is missing (computed by `lib/access/setup_check.py` from the merged configuration and `stat` calls only; it reads no key or credentials file content, so "has no password variable" is found only at access time and by `mailbox doctor`):

- **mailbox:** `accounts` when no entry is usable (an object without a placeholder); `accounts.<name>.<field>` for each placeholder in an entry; and, for each usable account whose **only** backend is `imap` (backends derived as `mailbox` derives them), `imap.host` unset and `imap.credentials_file` unset or absent. An account with a second backend is not reported for `imap`, as D2 never gives it a 5.
- **stores:** `apps` when no entry is usable (an object with provider `play` or `ios` and no placeholder); `apps.<alias>.<field>` for each placeholder; `apps.<alias>.id` unset; for each provider that has a usable app, `play.key_file`, or `ios.key_id`, `ios.issuer_id` and `ios.key_file`. `developer_id`, `console_id` and `name` are never required here.

Modes:

- `--check`: writes nothing. Per piece, one line per missing item or "configured"; with `--json` one document `{"pieces":{"<piece>":{"missing":[{"setting":…,"why":…}],"skipped":bool}}}`. Exit 0 when nothing is missing, 5 otherwise.
- `--skip`: records `{piece: date}` in `~/.claude/state/access-setup/skipped.json`; creates and opens nothing; exit 0. The record changes only the `skipped` field of D1 and the wording of the check. It never silences code 5. An unreadable record file counts as no record and is rewritten.
- Default: for each piece with something missing, create the override piece if it does not exist (mode 0600, missing directories created 0700, exclusive creation), print `edit <absolute path>` and the missing items, and open the path. Exit 0 when that was done, even though the items are still missing; a complete piece prints "configured" and the override path, creates and opens nothing and loses its skip record. The path is printed because two cases of 5 are invisible here (a credentials file without the password variable, and `apps --remote` on a machine with no `ios` setting): the `missing` list of the D1 line says what to add.
- **An existing override piece is never rewritten.** It is printed and opened as it is.
- **A new override piece never changes an effective value.** Nothing configured: the full template. Something configured: only the missing settings, each with its current value (a path whose file is absent) or a placeholder (unset). By D3, an app that lacked only `id` is then unused until it is filled in, `url` included.
- The templates hold invented names and placeholders only: no address, host, id, path of a real key, and never a password or key.
- Opening: `xdg-open <path>`, started detached and waited for at most 5 seconds. It is skipped with `--no-open` or with no `DISPLAY` and no `WAYLAND_DISPLAY`; a missing or failing opener is reported and the path is still printed. `$EDITOR` is not used: a session has no terminal for it. Which application opens a JSON file is the desktop's choice.

## D6 — The installer's check

At the end of a successful `install` (the "already installed" path included, `--dry-run` and a refused install excluded), when `access` is among the installed modules, `cli.py` imports `setup_check` **from the repository source** and prints the missing items and the `access-setup` command. It reads the planned config values only (they already include the override given to the install). It executes no installed piece (the repository runs pieces only in a throwaway `HOME`), writes nothing, and any exception becomes one `note` line. The install's exit code does not change.

## D7 — The fastlane boundary: an allow-list that builds the command

Why not a deny-list: fastlane has hundreds of actions, tool aliases (`upload_to_play_store` is `supply`, `upload_to_app_store` is `deliver`), an option file per tool (Ruby code), `.env` files, an environment variable per option, and lanes that run anything. **FACT:** `supply`'s default track is `production`, and a default `supply` run also uploads the public store listing, images, screenshots and release notes found under the working directory.

Therefore:

1. The caller's words are parsed into one of the operations of D8. Anything not recognised, any extra or repeated parameter and any `-` option is refused (exit 6).
2. The wrapper **writes the fastlane argument list itself** from the validated values. No caller word is forwarded except those validated values.
3. Operations run where no project file can speak (D9).

Order, and so which code wins:

1. Words, no I/O at all: any word starting with `-` → 6; fewer than `APP OPERATION` → 2; operation and parameters against D8 → 6. A forbidden request is therefore refused on an unconfigured machine and also when it names a file that does not exist or has the wrong suffix.
2. App and config: unknown app → 2, not configured → 5, operation of the other provider → 6, package or bundle id that is not a dotted identifier → 2.
3. Files named by the caller, links followed: missing, not a regular file, wrong suffix, or a mapping holding a private key → 2.
4. Credentials: setting unset or file absent → 5; file not private, not regular or not parsable → 3.
5. fastlane present → else 3.
6. Run → 0, or 1 with fastlane's own status in the message.

On 6, one line on stderr names what was refused and stdout is empty.

## D8 — Operations and parsing

`stores fastlane APP OPERATION [key:value ...]`. `APP` is a configured alias; the package or bundle id comes from config and cannot be passed.

| Provider | Operation | Parameters (exact, case-sensitive) | fastlane arguments |
|---|---|---|---|
| play | `track_version_codes` | `track:` internal, alpha, beta, production | `run google_play_track_version_codes package_name:ID track:T` |
| play | `track_release_names` | same | `run google_play_track_release_names package_name:ID track:T` |
| play | `upload` | `track:` internal, alpha, beta (required); exactly one of `aab:PATH`, `apk:PATH`; `release_status:` completed (default), draft; `mapping:PATH` | `supply --package_name ID --track T --aab P --release_status S` + `--skip_upload_aab false --skip_upload_apk true` (the reverse for `apk`) + `--skip_upload_metadata true --skip_upload_changelogs true --skip_upload_images true --skip_upload_screenshots true` [+ `--mapping M`] |
| play | `promote` | `from:`, `to:` internal, alpha, beta, different; `version_code:` digits (required); `release_status:` as above | `supply --package_name ID --track F --track_promote_to T --version_code N --track_promote_release_status S` + all six `--skip_upload_*` flags true |
| ios | `testflight_build_number` | none | `run latest_testflight_build_number app_identifier:ID` |
| ios | `app_store_build_number` | none | `run app_store_build_number app_identifier:ID` |

Parsing rules:

- The operation and each parameter key are matched by exact membership of a fixed set; no prefix, case folding or trimming.
- A parameter word is split at the **first** `:` only. A word without `:` is refused.
- A value is refused when it is empty or holds any whitespace, control character or NUL. This applies to every value as typed, paths included.
- `track`, `from`, `to` and `release_status` values are matched by exact membership of their set.
- Every pattern is applied with `re.fullmatch` (never `match` or `search` with `^…$`, which accept a trailing newline). Digits are ASCII `[0-9]+` (never `\d` or `str.isdigit`).

Other rules:

- `alpha` is Play's default closed testing track and `beta` its open testing track. Production is readable and never writable. Custom closed track names and form-factor tracks (`wear:…`) are refused: a name alone does not prove it is a testing track.
- Rollouts (`rollout`, `inProgress`, `halted`), `track_promote_force`, `changes_not_sent_for_review`, `root_url`, `json_key*`, `package_name`, `metadata_path` and `validate_only` do not exist in the grammar.
- Files: an existing regular file with suffix `.aab`, `.apk` or (mapping) `.txt`. A relative path is resolved against the caller's directory. Every path is resolved with `realpath`: the suffix is checked on the resolved path and that path is what fastlane gets, so a link named `x.txt`, `.aab` or `.apk` that points to another file (a key, say) is not uploaded. The typed name alone decides nothing. A parent or a link target may hold spaces; the typed value may not.
- A `mapping:` file whose content has the start of a PEM private-key block anywhere (real or escaped newlines, so a service-account JSON too) is rejected: it would leave as a text file. The file is read in memory for this and nothing of it is printed.
- `package_name` or bundle id from config must be a dotted identifier (`[A-Za-z][A-Za-z0-9_-]*(\.[A-Za-z0-9_-]+)+`, full match).
- **FACT:** `supply` promotion does not modify the source track; with a binary upload, `track_promote_to` is ignored; command-line values win over environment variables, which win over option files.
- `lane`, `deliver`, `upload_to_app_store`, `upload_to_testflight`, `pilot`, `precheck`, `supply` and `run <anything>` typed by the caller are all refused: they are not operations of this grammar. `precheck` only reads, and is left out because nothing needs it.

## D9 — Isolation

- **Working directory:** a new private directory (0700) whose parent is also new and empty, removed afterwards. **FACT:** fastlane looks for `Fastfile`, `Appfile`, `Supplyfile`, local actions, plugins, `.env*`, `*.aab`, `*.apk` and a metadata folder relative to the working directory (`.env*` also in its parent). None can be there.
- **Environment:** built from an allow-list: `PATH` (absolute entries only), `HOME`, `USER`, `LOGNAME`, `SHELL`, `LANG`, `LANGUAGE`, `LC_*`, `TERM`, `TMPDIR`, `TZ`, `GEM_HOME`, `GEM_PATH`, `RBENV_ROOT`, `ASDF_DIR`, `ASDF_DATA_DIR`, `JAVA_HOME`, `ANDROID_HOME`, `ANDROID_SDK_ROOT`, `XDG_RUNTIME_DIR`, `SSL_CERT_FILE`, `SSL_CERT_DIR`, `http(s)_proxy`, `no_proxy` (both cases). Then the wrapper adds `FASTLANE_SKIP_UPDATE_CHECK`, `FASTLANE_OPT_OUT_USAGE`, `FASTLANE_HIDE_CHANGELOG`, `FASTLANE_DISABLE_COLORS`, a UTF-8 locale if none, and the credential variable. Every `SUPPLY_*`, `DELIVER_*`, `PILOT_*`, `FASTLANE_*`, `SPACESHIP_*`, `APP_STORE_*`, `RUBYOPT`, `RUBYLIB` and `BUNDLE_*` of the caller is gone.
- **Binary:** `fastlane` found on the absolute entries of `PATH`, run by absolute path, without a shell.
- stdin is closed, so fastlane cannot prompt. The child runs in its own process group, killed after the timeout or when the wrapper receives `SIGINT`, `SIGTERM` or `SIGHUP` (the wrapper then exits 1).
- **Timeout:** `fastlane.timeout_seconds` of the `stores` piece, a positive number, else 1800. It is the only key under `fastlane`.

## D10 — Custom lanes: not in this change

The wrapper runs no project lane: `lane` is not an operation and is refused. The request does not ask for it, and a lane can do anything its Fastfile does, a production release included, which the allow-list could not bound. Possible follow-up, not a task here: custom lanes listed one by one in the private config, with their own design for name checks and for what that list would and would not guarantee.

## D11 — Credentials and output

- **Play:** `SUPPLY_JSON_KEY=<play.key_file>`. The file must pass the existing private-file check and parse as a service-account key (`store_auth.read_google_key`), else exit 3 and fastlane is not started. The wrapper reads it **in memory only, to know what to redact**; nothing of it is copied, written or passed on.
- **iOS:** **FACT:** fastlane takes the API key from `APP_STORE_CONNECT_API_KEY_PATH`, a JSON file with `key_id`, `issuer_id`, `key`. The `.p8` must pass the private-file check and look like a PEM private key. The wrapper writes the JSON (0600) in a private temporary directory outside the working directory and its parent, and removes it when the run ends, also on error, timeout, `SIGINT`, `SIGTERM` or `SIGHUP`. A `SIGKILL` of the wrapper leaves it behind.
- No credential and no key path appears in an argument list. `openssl` is not needed.
- A `key_file` value that is itself a private key (pasted where the path belongs) is never quoted: error and `doctor` lines name the path, so such a value exits 3 (a missing prerequisite in `doctor`) before any of them. Only a PEM header is recognised.
- **Output:** fastlane's output (stdout and stderr merged) is captured whole, then redacted, then cut to the last 60 lines (with the total when cut), with control characters replaced. Redaction before cutting, so a key block cut in half cannot slip through.
- **Redaction** replaces with `[redacted]`:
  - every key body line of 8 characters or more, wherever it appears in a line. This covers the form with real newlines and the escaped form, where the lines are joined by a literal backslash-n as in the service-account JSON and in the iOS JSON file; also the same line with `/` written as backslash-slash;
  - every PEM private-key block whole, with real or escaped newlines, short last line included; a block with a start and no end is redacted to the end of the output.
- The same redaction covers the Play key and the iOS `.p8`.

## D12 — What the boundary does not cover

It protects against a session using the wrapper wrongly. It is not a sandbox.

- A direct `fastlane`, `curl` or API call that reads the key file: the key belongs to the same user. No hook blocks it.
- Editing the config (add an app, another key file), the wrapper, `PATH`, the `fastlane` installation, Ruby gems or files under `HOME`.
- A key that fastlane prints transformed (re-encoded, wrapped, split inside a line) is not recognised by the redaction.
- What the uploaded binary contains, and Google's own review of testing releases (open testing releases are reviewed by Google; that is allowed).
- **UNKNOWN:** whether committing the edit of a testing release also sends other changes already pending in the console.
- **UNKNOWN:** the working directory and its parent are new, but the directories above them are those of `TMPDIR`. Whether the installed fastlane, or the Ruby tooling behind it, searches that far up (for a `Gemfile`, say) is not verified; a `TMPDIR` inside a project would then expose that project to the run.
- A promotion can replace the release the destination testing track has.
- A hard link or a copy of a secret under an allowed suffix is not a link to follow. Only a `mapping:` is read, and only PEM private-key headers are recognised in it: not a binary key (DER, `.p12`), a re-encoded one or another secret. An `aab:` or `apk:` is not read. A file changed between the check and fastlane's own read is not seen.
- A process of fastlane that opens a session of its own leaves the process group, so it escapes the group kill (end of run, timeout, signal) and can outlive the wrapper.
- The key's own permissions. An owner who wants production impossible grants the service account testing tracks only; the wrapper cannot do that.
- Ruby version shims: variables that pick a version (for example `RBENV_VERSION`) are not passed and the project's version file is not seen, so a shim uses its global version; if that one has no fastlane, the run fails closed.
- **HYPOTHESIS:** `fastlane run …` and `fastlane supply …` work from an empty directory with only these variables; proven against a fake executable only, until the `[prod-verify]` task runs a read with a real fastlane and key.
- **UNKNOWN:** behaviour of the installed fastlane version. The facts above are from the current source; every safety-relevant option is passed explicitly, and an option unknown to an old version makes fastlane fail.

## D13 — Detection

`stores doctor` adds one line: `fastlane  ok  version X.Y.Z`, `fastlane  absent  optional …` or `fastlane  ok  version unknown` (`--version` with a 15 s timeout, run as D9, no credential). The version is the last output line that fully matches `fastlane N.N.N`; a non-zero status, a timeout or no such line is "unknown". JSON: `"fastlane": {"present": bool, "version": string|null}`. It never changes the exit code: fastlane is optional.

## D14 — Skill and documentation

**FACT:** the body of `cuentas-externas` is 1861 characters and existing tests cap it at 1862 (and the `external-access` spec at 2000), require the words "no envían" and forbid words about credential files. Those assertions stay.

- The body gains one short pointer: on code 5 or 6, and before `stores fastlane`, read `setup.md` in the skill's folder. Its "read only" sentence and its last paragraph name the one exception; other wording is tightened to fit, without dropping a rule.
- New `global/skills/cuentas-externas/setup.md`, installed with the skill: on code 5, stop what needs that access, say what is missing in plain words, offer to set it up now (`access-setup <piece>`) or skip (`access-setup <piece> --skip`), carry on with work that does not need it, and ask again the next time the code appears; never ask for a password or key in the conversation, never fill a placeholder with a guess; if `access-setup` says configured and the code is still 5, the `missing` list says what to add (`mailbox doctor` for the password variable). On code 6: do not work around the refusal (no direct `fastlane`, no edit of the config or the wrapper to get through). It lists the `stores fastlane` operations by pointing to `stores --help`.
- The "read only" sentences of the skill and its description, the `stores` help, the module manifest, the README and the example override's README name the one exception.

## D15 — Tests and hygiene

- Every test process, contract probe and `try.sh` run uses temporaries: `HOME`, `CLAUDE_TOOLKIT_CONFIG_DIR`, `CLAUDE_TOOLKIT_OVERRIDE`, `XDG_CACHE_HOME`. **The owner's real override is never read.** A test of the "unset" or "empty" cases of D4 does it under a temporary `HOME`.
- None of them can open anything: `DISPLAY` and `WAYLAND_DISPLAY` are removed, or a fake `xdg-open` that records its argument is first on `PATH`.
- No test or probe runs a real `fastlane`: a fake one on `PATH`, or a `PATH` without it. A test that expects absence checks it.
- The fake `fastlane` records its arguments, environment, working directory and files **next to its own file** (the environment allow-list drops any variable that would tell it where), and can print key material to test redaction.
- **FACT:** `test_stores.py` builds its environment from the caller's, `test_mailbox.py` patches `os.environ` in process; neither sets `CLAUDE_TOOLKIT_OVERRIDE`, so with D4 both could read a real override. Both, and the two `self-test` commands, set it to a temporary directory.
- **FACT:** the contract runner passes the caller's environment plus a probe's `env`, and writes the corrupt file under the probe's `config` name or else the piece name (`scripts/toolkit/contracts.py`). So every access probe sets `env: {CLAUDE_TOOLKIT_OVERRIDE: ""}`; the `stores doctor` probe also sets a `PATH` with nothing in it; the `access-setup` contract names `config: stores` and probes only `--help`, `--check` and usage errors; and the test helpers that replay probes apply their `env`.
- No real editor, no fastlane installation, no network.
