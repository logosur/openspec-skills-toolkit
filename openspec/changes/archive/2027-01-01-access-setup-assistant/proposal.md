# Proposal — access-setup-assistant

> **Status:** IMPLEMENTED. Task 4.6 (`[prod-verify]`, a real fastlane and key) is not run.

## Why

The `access` module ships with no account, app or key, and on a new machine it does not say so in a way a script or a session can act on:

- `mailbox` with no account exits 2 ("unknown account"), the same code as a typo. `stores` exits 3, the same code as a missing grant or a broken key. A session cannot tell "nobody has set this up" from "it is broken".
- Setting it up means knowing which config piece to write, where, with which keys. Editing the installed file makes the next install refuse, so the right place (the private override) is not obvious.
- Uploading a build to a Google Play testing track is left to each project's own fastlane setup, with nothing that stops the same command from reaching production. fastlane's own default track for an upload is `production`.

## What Changes

- **A distinct "not configured" exit code (5)** for `mailbox` and `stores`, with one machine-readable line that says what is missing.
- **A setup assistant, `access-setup`:** lists what is missing, creates the config piece in the private override from a template with marked placeholders and no secrets, prints its path and opens it in the system editor. `--skip` records that setup was skipped; the next unconfigured access returns the code again.
- **`./install.sh install` reports** at the end what the access module is missing, without failing the install.
- **A fastlane wrapper, `stores fastlane`,** built as an allow-list: a closed set of read operations, and upload and promotion between Google Play testing tracks (`internal`, `alpha`, `beta`). Everything else is refused, project lanes included. The wrapper builds the fastlane command itself; it never forwards the caller's arguments.
- **`stores doctor` detects fastlane** (version or absence).
- **Skill `cuentas-externas`:** what a session does on code 5 and on a refusal, in a `setup.md` beside the skill.
- The module's "nothing writes" statements change: the single write path of the module is `stores fastlane` to Google Play testing tracks.

## Capabilities

- `access-setup` (new): `specs/access-setup/spec.md`.
- `fastlane-boundary` (new): `specs/fastlane-boundary/spec.md`.

The `store-access` capability of the change `external-access` (not archived yet) says nothing in a store is changed. That stays true for every `stores` subcommand except `stores fastlane`, which this change specifies. The same exception applies to its `mailbox-access` requirement that the skill states nothing is changed; the size limit of the skill body is kept.

## Impact

- New: `global/scripts/access-setup`, `global/scripts/lib/access/{setup_check,fastlane_policy,fastlane_run}.py`, `global/contracts/access-setup.yaml`, tests under `scripts/toolkit/tests/pieces/`.
- Edited: `global/scripts/{mailbox,stores}`, `global/scripts/lib/access/{output,settings,store_auth,store_play,store_ios,mail_imap,mail_message,mail_selftest}.py`, `global/config/stores.json`, `global/contracts/{mailbox,stores}.yaml`, `global/modules/access.yaml`, `global/skills/cuentas-externas/SKILL.md` (and a new `setup.md` there), `scripts/toolkit/cli.py`, `README.md`, `examples/override-full/README.md`.
- Behaviour change for scripts: cases that returned 2 or 3 only because nothing was configured now return 5.
- No new dependency. fastlane is optional and is never installed by the toolkit.

## Out of scope

- Google Play production, any rollout, store listing text, images, screenshots, release notes, custom or form-factor track names, review replies.
- Every App Store write, TestFlight upload and distribution included (external TestFlight distribution goes through review).
- Creating credentials, accounts or keys, and installing fastlane or Ruby.
- Custom project lanes. Possible follow-up, with its own design (see design D10); not a task of this change.
- A hook that blocks a direct `fastlane` call (see design D12).
- macOS or Windows openers.
