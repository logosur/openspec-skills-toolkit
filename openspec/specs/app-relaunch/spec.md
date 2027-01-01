# app-relaunch Specification

## Purpose

TBD - created by archiving change app-relaunch. Update Purpose after archive.

## Requirements

### Requirement: Relaunch only when the app is missing and a supervision needs it

`app-relaunch check` SHALL relaunch the app only when its main process has been missing for `after_min` minutes, the
user has an active local graphical session, and this host holds a supervisor lock of a project that is not paused.

#### Scenario: The app runs

- **GIVEN** the piece on and a synthetic process table with the app's main process
- **WHEN** `app-relaunch check` runs for the first time
- **THEN** it prints `ALIVE`, launches nothing and records the time it was last seen alive

#### Scenario: Missing for less than after_min

- **GIVEN** the piece on, no app process, a graphical session and an unpaused lock
- **WHEN** `check` runs for the first time
- **THEN** it records `missing_since`, prints `WAIT` and launches nothing

#### Scenario: Missing long enough with every condition met

- **GIVEN** the app missing since more than `after_min` minutes, a graphical session and an unpaused lock
- **WHEN** `check` runs
- **THEN** it runs the launcher once, prints `RELAUNCHED` and logs one line

#### Scenario: Helpers alone do not count as the app

- **GIVEN** only processes of the app's binary whose command line includes `--type=`, whether the process table shows
  it as separate NUL-terminated arguments or, as the real app does, as one string with spaces and a single trailing NUL
- **WHEN** `check` runs
- **THEN** the app counts as missing, and a relaunch follows once it has been missing for `after_min` minutes

#### Scenario: The main process among its helpers is the app

- **GIVEN** helpers in the real shape and one process of the binary with no `--type=`
- **WHEN** `check` runs
- **THEN** it prints `ALIVE` with the PID of the main process

#### Scenario: A binary replaced by an upgrade still counts

- **GIVEN** the main process whose executable reads `<path>/claude-desktop (deleted)`
- **WHEN** `check` runs
- **THEN** it prints `ALIVE`

#### Scenario: No graphical session

- **GIVEN** the app missing long enough and an unpaused lock, but no active local x11 or wayland session
- **WHEN** `check` runs
- **THEN** it prints `NO-SESSION` and launches nothing

#### Scenario: A locked screen does not stop the relaunch

- **GIVEN** every condition met and the session's `LockedHint=yes`
- **WHEN** `check` runs
- **THEN** it relaunches

#### Scenario: Only paused projects or no lock

- **GIVEN** the app missing long enough and a graphical session, and either no lock on this host or only locks of
  paused projects
- **WHEN** `check` runs
- **THEN** it prints `NO-SUPERVISION` and launches nothing

#### Scenario: Another user's processes are never read

- **GIVEN** processes of another user and a zombie of this one, next to the app
- **WHEN** `check` scans the process table
- **THEN** it opens the command line only of this user's live processes

#### Scenario: A lock whose checkout is gone does not count

- **GIVEN** a lock on this host whose `checkout` directory no longer exists, and no other lock
- **WHEN** `check` would relaunch
- **THEN** it prints `NO-SUPERVISION`; a live lock next to it makes it relaunch

#### Scenario: A pause script that fails counts as not paused

- **GIVEN** a `project-pause` that raises when asked
- **WHEN** `check` would relaunch for a lock of that project
- **THEN** it relaunches

#### Scenario: A stale lock still counts

- **GIVEN** a lock whose heartbeat is hours old
- **WHEN** `check` runs with every other condition met
- **THEN** it relaunches

### Requirement: An unreadable process table is unknown, never dead

When the process table cannot be read, `check` SHALL decide nothing: no relaunch, no change to its clocks, one trail
line per episode and `status` SHALL report the app as unknown.

#### Scenario: The table cannot be read

- **GIVEN** every condition for a relaunch met, but a process table that cannot be listed
- **WHEN** `check` runs three times
- **THEN** each run prints `UNKNOWN`, the launcher is not run, `missing_since` is unchanged and the log has one
  `UNKNOWN` line

#### Scenario: It vanishes right before the launch

- **GIVEN** the first scan found the app missing and the table is unreadable at the second scan under the lock
- **WHEN** `check` reaches the launch
- **THEN** it prints `UNKNOWN` and runs no launcher

### Requirement: The relaunch is the desktop's launch, outside the timer's service

The launcher SHALL run the desktop entry through `gtk-launch` (or `gio launch`) inside a new transient scope of
`app.slice` created with `systemd-run --user --scope`, and never a second instance.

#### Scenario: The exact launcher

- **GIVEN** every condition met and the desktop entry present
- **WHEN** `check` relaunches
- **THEN** the fake `systemd-run` receives `--user --scope --quiet --collect --slice=app.slice --unit=app-relaunch-…`
  followed by `gtk-launch <desktop id>`

#### Scenario: Without gtk-launch

- **GIVEN** no `gtk-launch` on `PATH`
- **WHEN** `check` relaunches
- **THEN** the scope runs `gio launch <path of the desktop entry>`

#### Scenario: The app appears right before launching

- **GIVEN** every condition met, and the app's main process appears between the first scan and the launch
- **WHEN** `check` reaches the launch
- **THEN** it records `RETURNED`, prints `ALIVE` and does not run the launcher

#### Scenario: Waiting for a launched app to start

- **GIVEN** a relaunch less than `after_min` minutes ago and the app still missing
- **WHEN** `check` runs
- **THEN** it prints `STARTING` and does not launch again

#### Scenario: No desktop entry

- **GIVEN** no `<desktop id>.desktop` in the XDG data directories
- **WHEN** `check` would relaunch
- **THEN** it prints `NO-ENTRY` and launches nothing

### Requirement: The attempt is remembered before it is made

`check` SHALL write the relaunch attempt to its state before it runs the launcher, and SHALL launch nothing when the
state cannot be written, so that the brake and the wait after a launch always see every attempt. A log that cannot be
written SHALL be a warning and never stop the state from being saved.

#### Scenario: A state folder that cannot be written

- **GIVEN** every condition met and a state folder that cannot be written (read-only)
- **WHEN** `check` runs repeatedly
- **THEN** each run prints `NO-STATE` to stderr, exits 1 and the launcher is never run

#### Scenario: A log that cannot be written

- **GIVEN** every condition met, a writable state and a log that cannot be written
- **WHEN** `check` runs every `after_min` minutes for more than an hour's worth of attempts
- **THEN** at most `max_per_hour` relaunches happen in the hour, the later runs print `BRAKE`, and a warning about the
  log goes to stderr

#### Scenario: A failed launcher is already counted

- **GIVEN** a launcher that exits 1
- **WHEN** `check` runs three times, `after_min` minutes apart
- **THEN** the state holds the three attempts

### Requirement: A relaunch waits while the memory is under pressure, for a bounded time

While `some avg10` of the memory pressure file (`/proc/pressure/memory`, read directly) is above
`max_memory_pressure_pct`, `check` SHALL postpone a due relaunch without using a relaunch slot, with one trail line
per episode, and SHALL relaunch anyway once `pressure_defer_max_min` minutes have passed since the first postponement.
`max_memory_pressure_pct` 0 SHALL turn the check off, and a missing or unreadable pressure file SHALL never postpone.

#### Scenario: Postponed without using a slot

- **GIVEN** every condition met and a pressure of 45 % with the limit at 30 %
- **WHEN** `check` runs three times a minute apart
- **THEN** each run prints `DEFER`, the launcher is not run, no relaunch is recorded for the brake and the log has a
  single `DEFER` line

#### Scenario: The pressure drops

- **GIVEN** a relaunch postponed one minute ago and a pressure now below the limit
- **WHEN** `check` runs
- **THEN** it relaunches and says how long it was postponed

#### Scenario: The cap is reached

- **GIVEN** a pressure that stays above the limit and `pressure_defer_max_min` 15
- **WHEN** 15 minutes have passed since the first postponement
- **THEN** `check` relaunches anyway; one second earlier it still printed `DEFER`

#### Scenario: Off, or no data

- **GIVEN** `max_memory_pressure_pct` 0, or no pressure file, or one without a readable `some avg10`
- **WHEN** `check` would relaunch
- **THEN** it relaunches without waiting

#### Scenario: The brake comes first

- **GIVEN** `max_per_hour` relaunches in the last hour and a high pressure
- **WHEN** `check` would relaunch
- **THEN** it prints `BRAKE`

### Requirement: A deliberate hold keeps the app closed for a bounded time

`app-relaunch --hold <min> --reason <text>` SHALL stop relaunches until it expires or `--release` runs, capped by
`hold_max_min`; a hold without a reason SHALL be refused.

#### Scenario: Held

- **GIVEN** a hold of 30 minutes with a reason
- **WHEN** `check` runs with every condition met
- **THEN** it prints `HELD` with the reason and launches nothing

#### Scenario: Expired or released

- **GIVEN** a hold that expired, or one cleared with `--release`
- **WHEN** `check` runs with every condition met
- **THEN** it relaunches

#### Scenario: Capped and refused

- **GIVEN** `hold_max_min` 120
- **WHEN** `--hold 600 --reason x` runs, and then `--hold 10` without a reason
- **THEN** the first hold ends after 120 minutes and says so, and the second exits 2 and changes nothing

#### Scenario: Closed by hand without a hold

- **GIVEN** no hold and the app closed by the user
- **WHEN** `after_min` minutes pass with every other condition met
- **THEN** `check` relaunches it

### Requirement: At most max_per_hour relaunches in any 60 minutes

When `max_per_hour` relaunches happened in the last 60 minutes and another is due, `check` SHALL send one desktop
notification, then only print `BRAKE` until a slot frees.

#### Scenario: The fourth one is braked

- **GIVEN** three relaunches in the last hour and another due
- **WHEN** `check` runs twice
- **THEN** the fake `notify-send` is called once, both runs print `BRAKE` and the launcher is not run

#### Scenario: A new brake episode notifies again

- **GIVEN** a brake that notified, and then the app seen alive by `check`
- **WHEN** the app dies again within the hour with the three relaunches still in the window
- **THEN** `check` prints `BRAKE` and sends a second notification

#### Scenario: A slot frees

- **GIVEN** the oldest of the three relaunches is now older than 60 minutes
- **WHEN** `check` runs with a relaunch due
- **THEN** it relaunches, and a later brake notifies again

### Requirement: Marks from the future are invalid

`check` SHALL treat a timestamp in its state that is later than now (a clock that jumped back) as never written, and
SHALL shorten a hold longer than `hold_max_min` from now to that cap.

#### Scenario: A missing_since in the future

- **GIVEN** `missing_since` and `session_since` two hours ahead of the clock
- **WHEN** `check` runs, and again `after_min` minutes later
- **THEN** the first run prints `WAIT` with `missing_since` set to now, and the second relaunches

#### Scenario: Launches in the future

- **GIVEN** four launches and a `last_launch` all later than now
- **WHEN** `check` runs with a relaunch due
- **THEN** it relaunches, and the state keeps only the new launch

#### Scenario: A hold from the future

- **GIVEN** a hold that ends ten hours from now and `hold_max_min` 120
- **WHEN** `check` runs, and again 121 minutes later
- **THEN** the first prints `HELD` with the end moved to 120 minutes from now, and the second relaunches

### Requirement: Every event leaves a trail

`check` SHALL log `MISSING`, `RELAUNCHED`, `RETURNED`, `BRAKE`, `DEFER`, `UNKNOWN`, `HOLD`, `RELEASE` and `FAILED` events, and
`app-relaunch status` SHALL say when the app was last seen alive, when it was first seen missing, when and how it came
back, and how many relaunches happened.

#### Scenario: Status after a relaunch and a return

- **GIVEN** a relaunch and then a `check` that sees the app again
- **WHEN** `app-relaunch status --json` runs
- **THEN** it reports `last_return.by` `relaunch`, one relaunch in the last hour and the missing and return times

#### Scenario: A failed launcher

- **GIVEN** a fake `systemd-run` that exits 1
- **WHEN** `check` relaunches
- **THEN** it logs `FAILED` with the exit code, exits 1 and counts the attempt for the brake

### Requirement: Off by default and a dry run that changes nothing

The toolkit SHALL ship the piece with `enabled` false; while off, `check` SHALL change nothing and `services` SHALL
write no unit. `--dry-run` SHALL never launch, notify or write state.

#### Scenario: Off

- **GIVEN** the shipped piece and every condition for a relaunch met
- **WHEN** `check` runs and `./install.sh services` runs
- **THEN** `check` prints `OFF`, no fake is called, no state is written, and no `app-relaunch` unit is written

#### Scenario: Turned off again after it was on

- **GIVEN** the piece was on and `./install.sh services --enable` wrote and enabled the two units
- **WHEN** the piece is turned off and `./install.sh services` runs again
- **THEN** it disables `app-relaunch.timer`, removes both units it wrote, runs a daemon-reload and drops them from its
  record; a unit edited since stays and is reported, and a second run has nothing left to remove

#### Scenario: Turned off again after it was enabled by hand

- **GIVEN** the units were written without `--enable` and the timer was enabled by hand (its link is in a `.wants` folder)
- **WHEN** the piece is turned off and `./install.sh services` runs, or `uninstall` runs
- **THEN** the timer is disabled before its file goes and the manager is reloaded, so no dangling link is left

#### Scenario: The unit that was moved aside comes back

- **GIVEN** a unit of the same name was there before `services` first wrote its own, and was kept as `.bak-…`
- **WHEN** the piece is turned off and `services` runs again
- **THEN** the removed unit's predecessor is put back in its place, as `uninstall` does

#### Scenario: A timer that was enabled by hand is enabled again when it comes back

- **GIVEN** the unit moved aside was a timer the developer had enabled by hand
- **WHEN** the piece is turned off and `services` runs again, or `uninstall` runs
- **THEN** after the manager reloads, the restored timer is enabled again; a moved-aside timer that was not enabled
  stays disabled

#### Scenario: Our own timer, edited by the owner, is not enabled again without its service

- **GIVEN** `services --enable` enabled our timer, and the owner then edited it, so the next `services` moved the edited
  copy aside
- **WHEN** the piece is turned off and `services` runs again, or `uninstall` runs
- **THEN** the service is removed, the timer is disabled, and the restored edited copy is not enabled: the link in
  `*.wants` was ours, not the owner's

#### Scenario: Our timer enabled by hand and edited is not enabled again without its service

- **GIVEN** `services` wrote our timer without `--enable`, the owner enabled it with `systemctl --user enable` and edited
  it, and the next `services` moved the edited copy aside
- **WHEN** the piece is turned off and `services` runs again, or `uninstall` runs
- **THEN** the service is removed and the restored edited copy is not enabled: the record already had that path, so the
  unit was ours

#### Scenario: A second move aside keeps the owner's original

- **GIVEN** the owner's own timer of the same name was moved aside by `services`, and our timer, edited since, is moved
  aside by a later `services`
- **WHEN** the piece is turned off and `services` runs again, or `uninstall` runs
- **THEN** the owner's original is what comes back (and is enabled again if it was enabled by hand); the edited copy of
  ours stays as a plain `.bak-…` file and is reported

#### Scenario: An edited timer keeps its service

- **GIVEN** the timer was edited by hand and the service was not
- **WHEN** the piece is turned off and `services` runs again
- **THEN** both stay and are reported, because a timer must not fire a service that was deleted

#### Scenario: On, the units

- **GIVEN** the piece turned on in the override
- **WHEN** `./install.sh services` runs
- **THEN** it writes `app-relaunch.service` and `app-relaunch.timer`, the service running `app-relaunch check`, with a finite
  `TimeoutStartSec` so that a read that blocks cannot hang the timer for good

#### Scenario: Rehearsal

- **GIVEN** an empty synthetic process table, every other condition met
- **WHEN** `check --dry-run --missing-for 600` runs
- **THEN** it prints `would relaunch with: ` and the exact command, and no fake is called and no state is written

### Requirement: An unwritable state is announced

When `check` cannot write its state it SHALL tell the developer once per episode, leave a mark in `$XDG_RUNTIME_DIR`,
and `status` SHALL report it, because nothing is relaunched while the state cannot be written.

#### Scenario: The first failing run notifies

- **GIVEN** every condition met and a state folder that cannot be written
- **WHEN** `check` runs three times in a row
- **THEN** exactly one desktop notification is sent, the mark `app-relaunch-state.json` exists in `$XDG_RUNTIME_DIR`
  with the time and the reason, and the launcher is never run

#### Scenario: status says it

- **GIVEN** the mark exists
- **WHEN** `app-relaunch status` runs, plain or with `--json`
- **THEN** it reports that the state cannot be written, since when and why, instead of an apparently healthy line

#### Scenario: The episode ends

- **GIVEN** the mark exists and the state folder is writable again
- **WHEN** `check` runs and writes its state
- **THEN** the mark is removed, and a later failure notifies again

#### Scenario: A tick that writes nothing does not end the episode

- **GIVEN** the mark exists, the app is alive and nothing in the state would change, and the state folder cannot be written
- **WHEN** `check` runs
- **THEN** it fails with `NO-STATE` and the mark stays; once the folder is writable the next `check` writes the state
  (even unchanged) and only then removes the mark

#### Scenario: Turned off, the episode ends

- **GIVEN** the mark exists and the piece is turned off
- **WHEN** `check` runs (not a dry run)
- **THEN** it prints `OFF`, removes the mark, and `status` no longer says the state cannot be written; a rejected
  invocation (`--missing-for` outside a dry run) and a dry run leave the mark alone

### Requirement: A quiet tick leaves no trace

With the app alive and nothing to change, `check` SHALL print nothing and SHALL NOT rewrite its state file; the time
it was last seen alive is refreshed at most every five minutes.

#### Scenario: Ticks while the app stays alive

- **GIVEN** the app is alive and the first tick has already printed `ALIVE`
- **WHEN** `check` runs again within five minutes
- **THEN** it prints nothing and `state.json` keeps the same bytes and modification time

#### Scenario: The refresh and the return

- **GIVEN** the app is alive
- **WHEN** more than five minutes have passed, or the app comes back after being missing
- **THEN** `last_seen_alive` is updated, and a dry run still prints `ALIVE`

### Requirement: A postponement counts only the time spent waiting for memory

The postponement for memory pressure SHALL start again after any tick that stopped before the pressure check (no
graphical session, no supervisor lock, a hold), and SHALL never last longer than 120 minutes whatever
`pressure_defer_max_min` says.

#### Scenario: Hours without a supervisor in between

- **GIVEN** a relaunch postponed for pressure, then hours with no supervisor lock on the host, then a lock again with the
  pressure still high
- **WHEN** `check` runs
- **THEN** it prints `DEFER` again and launches nothing, instead of relaunching because the old postponement counts
  hours it did not spend waiting

#### Scenario: A huge cap

- **GIVEN** `pressure_defer_max_min` set to 100000 and the pressure high
- **WHEN** 120 minutes have passed since the first `DEFER`
- **THEN** the next `check` relaunches

### Requirement: An unreadable process table is unknown, and a lasting one is told

A process table that lists processes and lets none be read SHALL count as unknown, never as a dead app. A table
unknown for 15 minutes SHALL be told once per episode with a desktop notification.

#### Scenario: Listed but unreadable

- **GIVEN** every process is listed in the table and none has a readable `status`
- **WHEN** `check` runs
- **THEN** it prints `UNKNOWN` and launches nothing

#### Scenario: Unknown for a quarter of an hour

- **GIVEN** the table has been unreadable for 15 minutes
- **WHEN** `check` runs again and again
- **THEN** exactly one notification is sent for the episode and a new one only after the table was readable and failed again
