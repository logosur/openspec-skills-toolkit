## Why

Two holes in pieces that already ship:

1. `mail-send-gate` matches connector tool names exactly (`^(send_message|send_email|send_mail|send_draft)$`). A
   connector that prefixes its tool names with a family passes without a decision: synthetic calls to
   `mcp__x__email_campaign_management_send_test_email` and `mcp__x__templates_send_test_template` produce no output,
   although both send mail.
2. `usage-watch status` is slow on a large state directory, because it rebuilds everything on every call: it parses
   every stored call and turn record and resolves the project and role of every session (app session records and one
   `git` process per working directory), then uses none of that attribution to print its line.

## What Changes

- `mail-send-gate` also denies, by default, a connector tool whose name contains `send_` followed, anywhere later in
  the name, by `email`, `mail`, `message`, `template` or `campaign`. Read patterns, `ignore_servers` (the desktop
  app's `ccd_*` tools), the Bash rules, the local test mailer and `exempt_paths` do not change.
- `usage-watch collect` (and so `tick`) writes a small aggregate of the stored call records. `usage-watch status`
  reads that aggregate and never parses records, resolves sessions or runs `git`. It says so when the aggregate is
  missing or old.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `mail-send-gate`: connector send names with a family prefix are denied (requirements added; the capability's first
  change is not archived yet).
- `usage-watch`: where `status` reads its figures from, and what it prints when they are missing or old (requirements
  added, same reason).

## Impact

- `global/hooks/mail-send-gate`, `global/config/mail-send-gate.json`, `global/contracts/mail-send-gate.yaml`,
  `scripts/toolkit/tests/pieces/test_mail_send_gate.py`.
- `global/scripts/usage-watch` (header), `global/scripts/lib/usage_watch/` (new `aggregate.py`; `collect.py`,
  `data.py`, `report.py`), `scripts/toolkit/tests/pieces/test_usage_watch.py`.
- `README.md` (the `core` and `usage` rows). No new configuration key, no new installed file outside the already
  listed `scripts/lib/usage_watch/` folder, no change to hooks wiring.

## Scope

Included: the two items above with their tests and texts.

Excluded: other prefixed write names of a mail connector (a prefixed trash, label or draft tool), send names without
`send_` and one of the five words after it (design D2 lists them), the speed of `page`, `detect` and `tick`, installation on any machine.
