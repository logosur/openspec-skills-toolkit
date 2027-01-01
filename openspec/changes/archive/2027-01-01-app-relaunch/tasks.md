# Tasks — app-relaunch

One implementer, in order; each task has its own check before the next starts. `AR` means
`python3 -m unittest scripts.toolkit.tests.pieces.test_app_relaunch -v`, `SV` means
`python3 -m unittest scripts.toolkit.tests.test_services -v` (one file each). Before any test command:
`heavy-job memory --need 3` must say GO. Never the real app: synthetic `/proc` and fake commands first on `PATH`.

## 1. Spec

- [x] 1.1 Proposal, design, spec and tasks. Check: `openspec validate app-relaunch --strict`.

## 2. Detector

- [x] 2.1 `global/scripts/app-relaunch` skeleton: config (`load_checked`), state and log under `APP_RELAUNCH_HOME`,
      `flock`, `check` printing `OFF` while off. Check: `AR` off test (no fake called, no state written).
- [x] 2.2 Process scan over `--proc-root` (D2), graphical session through `loginctl` (D3), locks and pauses (D4), the
      `after_min` clock (D3). Check: `AR` detector scenarios (alive, helpers only, `(deleted)`, wait, no session,
      locked screen, no or paused lock, stale lock).

## 3. Action

- [x] 3.1 Launcher (D5): desktop entry lookup, `systemd-run --user --scope … gtk-launch`, `gio launch` fallback, final
      re-scan (D6), `STARTING` gap, `FAILED`. Check: `AR` launcher scenarios with fake commands.

## 4. Hold

- [x] 4.1 `--hold <min> --reason <text>`, `--release`, cap and refusal (D9). Check: `AR` hold scenarios.

## 5. Brake

- [x] 5.1 Sliding window and one notification (D8). Check: `AR` brake scenarios.

## 6. Trail

- [x] 6.1 Log lines and `status [--json]` (D10). Check: `AR` status scenario.

## 7. Dry run

- [x] 7.1 `--dry-run` and `--missing-for` (D12). Check: `AR` rehearsal scenario; on this machine
      `app-relaunch check --dry-run` with the piece forced on prints `ALIVE`, and against an empty synthetic `/proc`
      prints `would relaunch with:`.

## 8. Install

- [x] 8.1 Piece `global/config/app-relaunch.json`, `supervision.yaml` (`files`, `config`, a note), templates
      `global/systemd/app-relaunch.{service,timer}.in`, `services.py` entry skipped while off. Check: `SV`.
- [x] 8.2 README (module row, services row, the D7 limit). Check:
      `python3 -m unittest scripts/test_validate_toolkit.py && python3 scripts/validate-toolkit.py`.

## 9. Gates

- [x] 9.1 `git merge origin/develop`, validator, `python3 scripts/privacy-check.py --range origin/develop..HEAD`,
      `openspec validate app-relaunch --strict`, `supervisor-lock skill-lint` unchanged. Check: each passes.
- [x] 9.2 Full suite in the cloud: green in the cloud for the integrated commit, and the independent review found it fit
      to integrate.

## 10. Fixes after the independent review

Each item: its own commit, its own test, spec and README updated when the behaviour changes.

- [x] 10.1 Helpers recognised in the shape the real app shows them (one string, one NUL). Check: `AR` real-shape tests.
- [x] 10.2 The attempt is saved before launching; an unwritable state launches nothing; an unwritable log is a warning.
      Check: `AR` `StateTrouble` tests.
- [x] 10.3 Memory pressure postpones a relaunch (`max_memory_pressure_pct`, `pressure_defer_max_min`). Check: `AR`
      `Pressure` tests.
- [x] 10.4 `services` retires the units of a piece turned off after it was on. Check: `SV` `AppRelaunchTurnedOffAgain`.
- [x] 10.5 An unreadable `/proc` is unknown, not dead. Check: `AR` `UnknownTable` tests.
- [x] 10.6 The scan reads another user's command line never, and the service has a finite `TimeoutStartSec`. Check:
      `AR` `Cost` test, `SV` units test.
- [x] 10.7 Future marks are invalid, `returned()` clears the brake mark, a lock of a vanished checkout does not count, a
      failing `project-pause` counts as not paused (design D4). Check: `AR` `Clock` and `Locks` tests.
- [x] 10.8 Final gates after the fixes: validator, privacy check, `openspec validate --strict`, `origin/develop` merged.

## 11. Follow-up after the second review (2026-12-06)

- [x] 11.1 An unwritable state is announced once per episode, marked in `$XDG_RUNTIME_DIR`, and `status` says it.
      Check: `AR` `StateTroubleNotice` tests.
- [x] 11.2 A quiet tick prints no `ALIVE` and rewrites no `state.json`; `last_seen_alive` refreshes every 5 minutes.
      Check: `AR` `QuietTick` tests.
- [x] 11.3 `services` retire/undo: a timer enabled by hand is disabled first, the unit moved aside is restored, an edited
      timer keeps its service. Check: `SV` `AppRelaunchTurnedOffAgain` (four new tests).
- [x] 11.4 The postponement count restarts after a tick that did not wait for memory (minor 1). Check: `AR` `Pressure`.
- [x] 11.5 `pressure_defer_max_min` has a ceiling of 120 minutes (minor 2). Check: `AR` `Pressure`.
- [x] 11.6 A table that lists processes and lets none be read is unknown (minor 4). Check: `AR` `UnknownTable`.
- [x] 11.7 An unknown table for 15 minutes is told once per episode (minor 5). Check: `AR` `UnknownTable`.
- [x] ~~11.8 DEFERRED, minor 3 (a clock that jumps back repeatedly, a state deleted every few minutes): needs a monotonic
      clock beside every mark; see design D14. Neither case has been seen.~~
      *(Not done, by decision of 2027-01-01: a minor case that nobody has reported in real use.)*

## 12. Follow-up after the independent review of the follow-up (2026-12-06)

One item, one commit, its test; the test fails without the change (checked by undoing it once).

- [x] 12.1 The unwritable-state mark is taken off only after a write that worked: while it exists every tick writes the
      state, and a tick that wrote nothing no longer wipes it. Check: `AR` `StateTroubleNotice`
      (`test_a_quiet_tick_that_writes_nothing_does_not_end_the_episode`, `test_a_quiet_tick_without_a_mark_still_writes_nothing`).
- [x] 12.2 The third mutation of the review no longer survives: a tick held by a hold must restart the postponement
      count. Check: `AR` `Pressure.test_the_postponement_starts_again_after_a_hold_too`.
- [x] 12.3 A timer of the developer's, enabled by hand and moved aside by `services`, is enabled again when it comes back
      (`services` turning the piece off, and `uninstall`); one that was not enabled stays disabled (the record keeps
      `backup_enabled`). Check: `SV` `AppRelaunchTurnedOffAgain` (three new tests).

## 13. Follow-up after the third review (2026-12-06)

One item, one commit, its test; the test fails without the change (checked by undoing it once).

- [x] 13.1 Our own timer, enabled by `services --enable` and then edited by the owner, is not marked as enabled by hand
      when `services` moves it aside; it is not enabled again, without its service, when the piece is turned off or on
      `uninstall` (design D15). Check: `SV` `AppRelaunchTurnedOffAgain`
      (`test_our_own_timer_edited_by_the_owner_is_not_enabled_again_after_the_piece_goes_off`,
      `test_uninstall_does_not_enable_our_own_edited_timer_either`).
- [x] 13.2 With the piece off, the unwritable-state mark is taken off (no tick writes the state then, so the episode could
      never end), and the condition that only a write that worked ends an episode now has a test: a rejected invocation
      and a dry run leave the mark. Checked by undoing each: without the `OFF` clearing the first test fails; without the
      `State.writes` condition the second fails; the dry-run test also passes without the explicit `dry_run` check, because
      a dry run never writes either, and stays as a guard. Check: `AR` `StateTroubleNotice`
      (`test_turning_the_piece_off_takes_the_mark_off`, `test_a_tick_that_wrote_nothing_and_did_not_fail_leaves_the_mark`,
      `test_a_dry_run_leaves_the_mark_of_an_episode_alone`).
- [x] 13.3 Decision, no code change: during an episode of unwritable state each tick still exits 1 (design D16).

## 14. Follow-up after the fourth review (2026-12-06)

One item, one commit, its test; the test fails without the change (checked by undoing it once).

- [x] 14.1 A path the record already has holds our unit: the copy moved aside is never given back enabled, whoever made
      the link (`services` without `--enable` and the owner's `systemctl --user enable`, then an edit), on retire and on
      `uninstall` (design D15). A timer of the owner's own, enabled by hand, still comes back enabled, also after
      `services --enable`. Check: `SV` `AppRelaunchTurnedOffAgain`
      (`test_our_timer_enabled_by_hand_and_edited_is_not_enabled_again_without_its_service`,
      `test_uninstall_does_not_enable_our_timer_the_owner_enabled_by_hand_and_edited`,
      `test_an_own_timer_enabled_by_hand_still_comes_back_enabled_after_services_enable`). Checked by undoing the
      `str(path) not in units` condition: the first two fail.
- [x] 14.2 A second move aside keeps the owner's original saved by the first, and a backup name that exists is never
      overwritten (design D17). Check: `SV` `AppRelaunchTurnedOffAgain`
      (`test_a_second_move_aside_keeps_the_owner_own_timer_saved_by_the_first`). Checked by undoing each of the two
      changes: the test fails both times.
