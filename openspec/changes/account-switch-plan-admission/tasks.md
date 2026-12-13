# Tasks: Account-switch plan and quota admission

- [x] Add `resume_admission` defaults to `global/config/account-switch.json` and `_sub_config` in `global/scripts/account-switch`.
- [x] Implement `destination_quota()`, `admit_resume()`, and `revive_admission_cap()` in `global/scripts/account-switch`, and wire them into `claim()`, `cmd_mine()`, `steps()`, `cmd_on_switch()`, and `audit_resumed()`.
- [x] Integrate `account_switch_admission_cap()` into `global/scripts/lib/supervisor/revival.py`.
- [x] Add cold-start stopped-task notification hold to `global/hooks/fallback-gate`.
- [x] Add quota admission bullet to `global/rules/cambio-de-cuenta.md`.
- [x] Add unit tests in `test_account_switch.py` and `test_fallback_mode.py` and verify the target test suite passes.
