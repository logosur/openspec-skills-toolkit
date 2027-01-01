## 1. Audit

- [x] 1.1 List the account-switch promises and map each to its tests (`scripts/toolkit/behaviors/accounts.yaml`)
- [x] 1.2 Compare the installed copies with the repository, read only
- [x] 1.3 Find what a later commit weakened: Remote Control after a switch (a6f084d). Measured on a real switch, the app
  links it again by itself when a session runs a turn; the hole was the idle sessions that run none

## 2. Tests for unprotected behaviours

- [x] 2.1 `detect`, `doctor` and the module wiring (`test_account_switch_contract.py`)
- [x] 2.2 Each rule of the session sync and the project order (`test_claude_sessions_sync_contract.py`)
- [x] 2.3 The pause brake's switch notice (`test_project_pause_switch_notice.py`)

## 3. Guarantee

- [x] 3.1 Checker and its unit tests (`behavior_check.py`, `test_behavior_check.py`)
- [x] 3.2 Waivers, approved only by the developer with his presence
- [x] 3.3 Cloud gate: `always` steps, full-suite steps, base fetch in setup
- [x] 3.4 Install gate, exit 5, snapshot after install, removed on uninstall (`test_installer_behavior_gate.py`)
- [x] 3.5 Merge gate evaluated and not built, for three reasons:
  - mapping a PR to its commit needs the network;
  - a merge can happen on the website, where no local hook sees it;
  - waiting for the cloud would block when the cloud is down.

  The cloud run on the PR and the install gate cover the gap.
- [x] 3.6 Docs: `README.md` section and `scripts/toolkit/behaviors/README.md`

## 4. Remote Control after a switch

- [x] 4.1 A failing test showed the gap; it asked for a text the measurement showed was not needed, so it was removed
- [x] 4.2 The fix is the account-switch change that wakes idle sessions with a short notice, under an admission; the registry
  entry `AS-REMOTE-NOTICE` (first registered as `AS-REMOTE-CONTROL`) and its sibling entries now protect it
- [x] 4.3 Register what the two fixes of the account switch promise (project order, Remote Control, audit, sidebar plan)

## 5. Suite ratchet

- [x] 5.1 Inventory of every suite test at a tree or a commit, read with one `ls-tree` and one `cat-file --batch` (`SuiteInventory`)
- [x] 5.2 Diff rules: gone, moved, newly skipped, hollowed, legacy skips counted, no double report (`SuiteRatchet`)
- [x] 5.3 Waivers for a suite test, with the same approval (`SuiteWaivers`)
- [x] 5.4 Install snapshot carries the suite and an old snapshot only records it (`SuiteGate`)
- [x] 5.5 Docs, registry entries `BC-SUITE-*`, the invariant in `CLAUDE.md`
- [x] 5.6 Audit of the real history, read only: the ratchet against an old base, with the commit behind each finding
