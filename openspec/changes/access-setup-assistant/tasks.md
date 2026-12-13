# Tasks — access-setup-assistant

One goal and one check per task; a task is done when its check passes. Four batches, one per section, in order. Test classes named below are created by their task; existing tests keep passing. An existing assertion changes only where design D2 changes the behaviour.

`T=scripts.toolkit.tests.pieces`. Checks that start with `H` run through this helper, so they use temporaries and cannot open anything (design D15):

```sh
H() { local t; t=$(mktemp -d); env -u DISPLAY -u WAYLAND_DISPLAY \
  CLAUDE_TOOLKIT_CONFIG_DIR="$t/config" CLAUDE_TOOLKIT_OVERRIDE="$t/override" "$@"; }
```

Each test builds its own temporary `HOME`, config directory, override and cache for the processes it starts; no real editor, fastlane or network.

## 1. Not configured

- [x] 1.1 `output.py`: `NOT_CONFIGURED = 5`, `REFUSED = 6`. Check: `H python3 -m unittest $T.test_access_helpers.Output`.
- [x] 1.2 `settings.py`: override layer and its skip conditions (D4). Check: `H python3 -m unittest $T.test_access_helpers.OverrideLayer`.
- [x] 1.3 `settings.py`: placeholder detection for entries and provider settings (D3). Check: `H python3 -m unittest $T.test_access_helpers.Placeholders`.
- [x] 1.4 Hygiene of existing checks: `test_mailbox.py`, `test_stores.py` and both self-tests set `CLAUDE_TOOLKIT_OVERRIDE` to a temporary directory and drop `DISPLAY` and `WAYLAND_DISPLAY`; their probe replays apply a probe's `env` (D15). Check, with `CLAUDE_TOOLKIT_OVERRIDE` pointing at a temporary directory whose two pieces add an account and an app: `python3 -m unittest $T.test_mailbox $T.test_stores && python3 global/scripts/mailbox self-test && python3 global/scripts/stores self-test`.
- [x] 1.5 `lib/access/setup_check.py`: missing items of each piece from merged config and `stat` only, with the `setting` and `why` values of D1 and the rules of D5. Check: `H python3 -m unittest $T.test_access_setup.MissingItems` (empty, placeholder, file absent, one provider only, complete, invalid piece, no file content read).
- [x] 1.6 `setup_check`: builder of the D1 line, with the skip record read (an unreadable record is no record). Check: `H python3 -m unittest $T.test_access_setup.NotConfiguredLine`.
- [x] 1.7 `mailbox`: 5 for no usable account and for a placeholder entry; typo and listing commands unchanged. Check: `H python3 -m unittest $T.test_mailbox.NotConfiguredAccounts`.
- [x] 1.8 `mailbox`: 5 for the `imap` rows of D2 (a `NotConfigured` subclass of `Unavailable`), `--backend local` and unsafe files unchanged. Check: `H python3 -m unittest $T.test_mailbox.NotConfiguredImap`.
- [x] 1.9 `mailbox` help, self-test and `mailbox.yaml`: unknown account `exit: [2, 5]`, `stdout: any`; a `corrupt_config` probe expecting 5 and `not_configured`; every probe `env: {CLAUDE_TOOLKIT_OVERRIDE: ""}`. Check: `H python3 -m unittest $T.test_mailbox.Contract $T.test_mailbox.SelfTest`.
- [x] 1.10 `stores`: 5 for no usable app, placeholder entry and app without `id`; unknown app and listing commands unchanged. Check: `H python3 -m unittest $T.test_stores.NotConfiguredApps`.
- [x] 1.11 `stores`: 5 against 3 for credentials and `url` (a flag on `store_auth.Check`; absent is not "not a regular file"; settings before `openssl`). Check: `H python3 -m unittest $T.test_stores.NotConfiguredKeys`.
- [x] 1.12 `stores` help, self-test and `stores.yaml`: unknown app `exit: [2, 5]`, `stdout: any`; a corrupt-config access probe expecting 5; every probe the empty override, `doctor` also a `PATH` with nothing in it. Check: `H python3 -m unittest $T.test_stores.ContractTest $T.test_stores.SelfTestTest`.

## 2. Assistant

- [x] 2.1 New `global/scripts/access-setup`: `--check`, `--json`, usage errors. Check: `H python3 -m unittest $T.test_access_setup.CheckMode`.
- [x] 2.2 `--skip` and its record. Check: `H python3 -m unittest $T.test_access_setup.Skip`.
- [x] 2.3 Default run: templates, exclusive 0600 creation, never rewrite, never change an effective value, disabled override exits 3, `--no-open`. Check: `H python3 -m unittest $T.test_access_setup.CreatePiece`.
- [x] 2.4 Opening: `xdg-open`, headless, failing, hanging or absent opener (D5). Check: `H python3 -m unittest $T.test_access_setup.Opening` (fake `xdg-open` only).
- [x] 2.5 Add the script to `global/modules/access.yaml` and add `global/contracts/access-setup.yaml` (`config: stores`; help, `--check` exit `[0, 5]`, corrupt config with `--check`, unknown piece exit 2; every probe the empty override). Check: `H python3 -m unittest $T.test_access_setup.Contract`.
- [x] 2.6 Installer check in `scripts/toolkit/cli.py` (D6). Check: `H python3 -m unittest $T.test_access_setup.InstallerReport` (empty home, raising check, dry run, without the module, already installed).

## 3. fastlane boundary

- [x] 3.1 `lib/access/fastlane_policy.py`, pure: parsing rules and refusals (D8). Check: `H python3 -m unittest $T.test_fastlane.PolicyRefusals` (a table with every refused request and value of the spec, `lane` included).
- [x] 3.2 `fastlane_policy`: the argument list of each of the six operations. Check: `H python3 -m unittest $T.test_fastlane.PolicyArguments` (exact lists).
- [x] 3.3 `lib/access/fastlane_run.py`: private working directory, environment allow-list, binary resolution, closed stdin (D9). Check: `H python3 -m unittest $T.test_fastlane.Isolation`.
- [x] 3.4 `fastlane_run`: process group, timeout and its setting, signals, absent binary, exit status. Check: `H python3 -m unittest $T.test_fastlane.Failures`.
- [x] 3.5 `fastlane_run`: redaction, then the 60-line cut and control characters (D11). Check: `H python3 -m unittest $T.test_fastlane.Redaction` (escaped, real newlines, iOS `.p8`, cut block, unterminated block; keys generated at run time).
- [x] 3.6 `stores fastlane` command in the order of D7; words handled before `argparse`. Check: `H python3 -m unittest $T.test_fastlane.CommandOrder` (6 before 5 and before 2; 2 for few words and bad files).
- [x] 3.7 Play and iOS credentials: 5 against 3, key read in memory only, temporary iOS file removed also on failure and signal. Check: `H python3 -m unittest $T.test_fastlane.Credentials`.
- [x] 3.8 `stores` help (six operations, codes 5 and 6, not a sandbox) and `"fastlane": {}` in `global/config/stores.json` and the script's defaults. Check: `H python3 -m unittest $T.test_fastlane.Help`.
- [x] 3.9 `stores doctor` reports fastlane (D13), text and JSON; existing doctor tests run no real fastlane. Check: `H python3 -m unittest $T.test_fastlane.Doctor $T.test_stores.DoctorTest`.
- [x] 3.10 `stores fastlane` files: suffix checked on the `realpath`, which is what fastlane gets; a `mapping:` holding a private-key block is rejected (D8). Check: `H python3 -m unittest $T.test_fastlane.LinkedFiles` (exact argument lists and the "never started" marker).

## 4. Text and closing checks

- [x] 4.1 `cuentas-externas`: pointer and exception in `SKILL.md` (body at most 1862 characters, description updated), new `setup.md` added to the module (D14). Check: `H python3 -m unittest $T.test_access_setup.SkillText $T.test_mailbox.Neutrality`.
- [x] 4.2 The exception named in module summary and notes, README module row and `examples/override-full/README.md`. Check: `H python3 -m unittest $T.test_access_setup.ExceptionNamed` (each file names `stores fastlane`).
- [x] 4.3 Example run. Check: `env -u DISPLAY -u WAYLAND_DISPLAY bash examples/override-full/try.sh` exits 0 (it builds its own clean environment and throwaway `HOME`).
- [x] 4.4 Whole suite under a temporary home. Check, exit 0: `env -u DISPLAY -u WAYLAND_DISPLAY -u CLAUDE_CONFIG_DIR -u CLAUDE_TOOLKIT_CONFIG_DIR -u CLAUDE_TOOLKIT_OVERRIDE HOME="$(mktemp -d)" PYTHONUSERBASE="$(python3 -m site --user-base)" python3 -m unittest discover -s scripts/toolkit/tests -t .`
- [x] 4.5 Repository checks. Check, exit 0: `python3 -m unittest scripts/test_validate_toolkit.py && python3 scripts/validate-toolkit.py && openspec validate access-setup-assistant --strict && python3 scripts/privacy-check.py --require-private` (the last one reads the owner's private denylist by design; it is a scan, not a test).
- [x] 4.6 [prod-verify] One read with a real fastlane and a real key, on a machine that has both: `stores fastlane <alias> track_version_codes track:internal` exits 0 and prints no key material. Record the fastlane version in `VERIFY.md`.

  - Done 2026-12-13: fastlane 2.224.0 with the real key: `stores fastlane <alias>
    track_version_codes track:internal` exited 0 (one version code found) and printed no key material. The service
    account lacks permission on other configured apps. Recorded in `VERIFY.md`.
