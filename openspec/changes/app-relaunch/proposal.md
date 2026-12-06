# Proposal — app-relaunch

## Why

Unattended supervision lives inside the Claude desktop app: every supervisor, every worker session, and the app task
that revives supervisors run in the app's process tree. When the app dies, all of them stop, and nothing in the toolkit
brings the app back. The revive task cannot help, because it runs inside the app too.

That happened twice in one night on a machine running supervisions: the kernel's user-level OOM killer
(`systemd-oomd`) killed the app's scope under memory pressure, and the app stayed closed until the developer opened it
by hand, hours later the first time. Every supervision was stopped for that whole time. The developer's standing order
is that nothing stays stopped waiting for him.

The cause (memory: where the sessions and their heavy jobs run) is handled by another change. This one makes sure that,
whatever the cause, the app comes back by itself.

## What Changes

- New script `app-relaunch` (module `supervision`) with a `systemd --user` timer of its own that runs `app-relaunch
  check` every minute:
  - **detector**: the app's main process is missing for `after_min` minutes (default 3), the user has an active local
    graphical session, and this host holds at least one supervisor lock of a project that is not paused;
  - **action**: relaunches the app the way the desktop does (its desktop entry, through `gtk-launch`, inside a new
    transient scope of its own created with `systemd-run --user --scope`), so the app is never a child of the timer's
    service; never a second instance (re-checked under a file lock right before launching), never a repeated window;
  - **deliberate hold**: `app-relaunch --hold <min> --reason <text>` (and `--release`) for a flow that closes the app
    on purpose; capped by `hold_max_min`. Closing the app by hand without a hold brings it back after `after_min`;
  - **loop brake**: at most `max_per_hour` relaunches (default 3) in any sliding 60 minutes; the next due relaunch
    sends one desktop notification and nothing more until the window frees a slot;
  - **trail**: one log line per event and `app-relaunch status [--json]` (when it was last seen alive, when it was
    first seen missing, when it came back and how, relaunches in the last hour and 24 hours, hold, brake);
  - `--dry-run` decides and prints without launching, notifying or writing state; the rehearsal against a synthetic
    process table says `would relaunch with: <command>`.
- New config piece `app-relaunch` (`enabled` false in the toolkit). While it is off the installer writes no unit and the
  script does nothing, which a test proves.
- `./install.sh services` writes `app-relaunch.service` and `app-relaunch.timer` only when the piece is on (the
  `fallback-mode` precedent); the service runs through `machine-role exec-if-active` when `machine-role` is installed.
- README (module row, services row), the module's notes, and this change's capability `app-relaunch`.

## Out of scope

- The memory cause (`ManagedOOMPreference`, where heavy jobs run): another change.
- `heavy-job`, `supervisor-lock` (its `revival`, `rc` and `status`), the app's scheduled tasks: untouched.
- Restoring a desktop profile chosen with `claude-desktop-provider`: see design D7.
- Detecting an app that runs but hangs.

## Impact

- New files: `global/scripts/app-relaunch`, `global/config/app-relaunch.json`,
  `global/systemd/app-relaunch.{service,timer}.in`, `scripts/toolkit/tests/pieces/test_app_relaunch.py`.
- Changed: `global/modules/supervision.yaml`, `scripts/toolkit/services.py` and its test, `README.md`.
- A machine that does not turn the piece on sees no change.
