# Design — app-relaunch

Every statement is marked FACT (read or measured on a Linux machine with GNOME on X11 and systemd 255, read-only),
INFERENCE (follows from facts) or HYPOTHESIS (not proven; the real relaunch of the real app is never run by a test or a
rehearsal).

## D1. A unit of its own, not the supervisor watchdog

- FACT: `supervisor-watchdog.timer` runs every 10 minutes and its service runs `supervisor-lock watchdog`, which reads
  the census of every lock. It never looks at the app.
- INFERENCE: hooked onto it, a relaunch due after `after_min` (3) minutes could wait up to 13 minutes, and the cheap
  check would carry the watchdog's cost every minute if the timer were shortened.
- Decision: `app-relaunch.timer` every minute (`AccuracySec=5s`, `OnBootSec=2min`), a oneshot `app-relaunch.service`
  that runs `app-relaunch check`. It reads `/proc`, two small JSON files and asks `loginctl`; it does not import the
  supervisor library, so the changes other branches make to it cannot break it. When `machine-role` is installed the
  command runs through `machine-role exec-if-active`, like `claude-rc`: a standby machine relaunches nothing.

## D2. Which process is "the app"

- FACT: the app's processes are the binary of the desktop package (`claude-desktop`); the main process has no
  `--type=` argument, its helpers (zygotes, renderers, GPU, utility) all have one.
- FACT (read on the real process table): the helpers' `/proc/<pid>/cmdline` is ONE string with the arguments separated
  by spaces and a single NUL at the end (`<exe> --type=renderer --crashpad-handler-pid=…\0`), so splitting on NULs
  leaves `argv[1:]` empty. Looking for `--type=` among separate arguments therefore never matches a real helper (the
  first version of this change did that and counted 13 processes as the app instead of 1). The check is on the whole
  line, as a word that starts with `--type=`, and the fixtures include the real shape.
- FACT: the package's apt source is set for unattended upgrades; while an upgrade replaces the binary under a running
  app, the kernel reports `/proc/<pid>/exe` with a ` (deleted)` suffix.
- Decision: a process is the app when it belongs to the calling user, is not a zombie, the base name of its `exe`
  (without ` (deleted)`) or of its `argv[0]` equals `process_name` (default `claude-desktop`), and no word of its
  command line starts with `--type=`. The `/proc` root is a parameter (`--proc-root`, env `APP_RELAUNCH_PROC_ROOT`) so tests use a
  synthetic process table. The app's single-instance lock file is not used: it names the host, and `/proc` is enough.

- INFERENCE: reading `/proc` can fail (a restricted mount, a descriptor limit, memory pressure). The first version treated a
  failed listing as an empty table, that is, as a dead app, and relaunched. Now `app_pids` returns `None` for an
  unreadable table and every caller treats it as «unknown»: `check` prints `UNKNOWN`, leaves `missing_since` and the
  other clocks as they were, writes one `UNKNOWN` trail line per episode (`proc_unknown_since` in the state) and
  launches nothing, also when the table is lost between the first scan and the one under the lock. `status` reports
  `app_state` `unknown`. A process that disappears or whose file cannot be read while the table is listed is just
  skipped (it exited).

- FACT: a oneshot service has no start timeout by default (`TimeoutStartSec=infinity`). The scan therefore reads the
  `status` file first and the command line only of this user's live processes, and the unit sets `TimeoutStartSec=2min`
  (a launcher that hangs is cut at its own 60 s timeout; the rest of a run takes a fraction of a second). A blocked read under memory pressure can no longer stop the
  timer from ticking.

## D3. "An active graphical session of the user"

- FACT: `loginctl show-session` gives `Type`, `Class`, `Active`, `Remote` and `LockedHint` per session.
- Decision: some session of the calling user with `Type` `x11` or `wayland`, `Class=user`, `Active=yes`, `Remote=no`.
  `LockedHint` is not looked at: the developer is away, often with the screen locked, exactly when the app has to
  come back. Without `loginctl`, or when it fails, there is no session (fail closed: nothing is launched blind).
- The `after_min` clock starts at the later of «first seen missing» and «graphical session seen since»: after a logout
  and a new login the user gets `after_min` minutes to open the app himself.

## D4. "A supervisor lock of a project that is not paused"

- FACT: supervisor locks are `<SUPERVISOR_LOCK_HOME>/locks/*.json` with `checkout` and `host`. Only an explicit
  `supervisor-lock release` deletes one; a lock whose owner died stays (it turns STALE after 30 minutes without a
  heartbeat, and the app's death makes every owner stale).
- Decision: the lock file existing on this host counts, not a fresh heartbeat (after half an hour of outage every lock
  is stale, and those are the supervisions that need the app). A lock without `host` counts. A lock whose `checkout`
  is paused (`project-pause` `paused_marker`, loaded from `PROJECT_PAUSE_BIN` or the installed script; absent means
  nothing is paused) does not count. A lock whose `checkout` no longer exists on disk does not count either: nobody
  supervises a directory that is gone, and its lock would keep the relaunch armed forever.
- Decision, deliberate: when `project-pause` cannot answer (its script fails or raises), the project counts as NOT
  paused. Relaunching the app wakes no paused project by itself (the pause stops each session's own turns, and the
  revive task skips paused projects), while an app left closed because a helper script broke stops every other
  supervision. Covered by a test.

## D5. How the app is relaunched

- FACT: launched from the dock, gnome-shell starts the app inside a transient scope
  `app-gnome-<desktop id>-<pid>.scope`, and about a second later the app moves its main process into a scope of its own,
  `app-<desktop id>-<pid>.scope`; its helper processes stay in the first scope.
- FACT: GLib's `libgio` has no call to `StartTransientUnit`: `gtk-launch` and `gio launch` start the entry's `Exec`
  inside the caller's cgroup.
- FACT (`man systemd-run`, 255): with `--scope` the command runs synchronously as a child of `systemd-run` in a new
  scope and `systemd-run` returns when the command returns; without `--scope` it becomes a transient service whose main
  process is the command.
- INFERENCE: `gtk-launch` called straight from the oneshot service leaves the app in the service's cgroup, and the
  default `KillMode=control-group` kills it when the oneshot ends. `systemd-run --scope claude-desktop` would block the
  oneshot for the app's whole life, and the timer would stop ticking.
- Decision: `systemd-run --user --scope --quiet --collect --slice=app.slice --unit=app-relaunch-<escaped desktop
  id>-<epoch> --description=… -- gtk-launch <desktop id>` (`gio launch <entry path>` when `gtk-launch` is not
  installed). It is what gnome-shell does: a scope of its own under `app.slice`, the desktop entry's own `Exec`, the
  launcher returns at once, and the app then moves itself to its usual scope. The desktop id is checked against
  `[A-Za-z0-9._-]+` and its entry must exist in the XDG data dirs; `-` is escaped as `\x2d` in the unit name.
- FACT: the user manager's environment (`systemctl --user show-environment`) has the same keys and the same `PATH` as
  the desktop shell's own environment, minus the variables systemd sets per unit. Decision: the launcher runs with
  exactly that environment, never the caller's (a `check` run by hand from a session would otherwise pass that
  session's variables to the app and to every session it starts), and the unit sets no `Environment=`. Without it
  (`show-environment` fails) the outcome is `NO-ENV` and nothing is launched. The launcher's stdin, stdout and stderr
  are `/dev/null`: an app that inherited a caller's pipe would keep that caller waiting; the app keeps its own log.
- Rejected: a transient service (`systemd-run --user --no-block`). HYPOTHESIS: when the app moves its main process out
  of the service's cgroup the service may consider its main process gone and stop, killing the helpers left behind.
  Not worth finding out on the real app.
- HYPOTHESIS, not proven: the real relaunch end to end (the app's window appears, sessions reattach). On Wayland, that
  the user manager's environment has what the app needs to reach the display (GNOME imports it at login).

## D6. Never a second instance, never a loop of windows

- `check` holds an exclusive `flock` on its state for its whole run; two ticks never overlap.
- Right before launching it scans `/proc` again; if the app is there it records `RETURNED` and launches nothing.
- The attempt (`launches`, `last_launch`, `total_launches`) is written to `state.json` BEFORE the launcher runs. The
  brake and the wait after a launch only see what the state remembers; the first version launched first and saved
  after, so a state folder that could not be written (or a log that could not be appended to, which raised before the
  save) produced a relaunch every minute with no brake. Now an unwritable state or lock is a `StateError`: `check`
  prints `NO-STATE` to stderr, exits 1 and launches nothing («fail towards not launching»). An unwritable log is only a
  `WARN` on stderr; the journal still has the line.
- After a launch it waits `after_min` minutes before another attempt (the app may take time to start), and the brake
  (D8) bounds the rest. The app is single-instance (a second start only focuses the main window), so even a race with
  the user opening it by hand shows no new window.

## D7. The desktop provider profile is not carried over

- FACT: `claude-desktop-provider` reopens the app with `CLAUDE_CONFIG_DIR` pointing at its profile folder. The app's
  processes do not expose their launch environment: reading `/proc/<pid>/environ` returns no `KEY=VALUE` pair.
- Decision: the relaunch is the dock's launch, with the desktop entry's own environment; it is what the user gets by
  clicking the icon. A provider profile chosen by hand is not restored; written here and in the README as a limit.

## D8. Loop brake

- `max_per_hour` (default 3) relaunches in any sliding 60 minutes. When one more is due: one desktop notification
  (`notify-send`, title and text from the config piece), `notified_at` recorded, a `BRAKE` line on every tick and
  nothing else until the oldest relaunch leaves the window; the next slot re-arms the notification.

## D9. Deliberate hold, and the flows that close the app

- `app-relaunch --hold <min> --reason <text>` stores `until` and `reason`; `--release` clears it; `hold_max_min`
  (default 120) caps it, so a forgotten hold never leaves the app closed for good. A hold needs a non-empty reason.
- FACT, per flow:
  - `claude-sessions-sync` never closes the app; it copies the app's local storage within about a minute after the
    developer closes it and re-checks that it is still closed between writes. INFERENCE: the 3-minute margin covers it,
    and a relaunch in between only makes it stop writing. No hold.
  - `claude-desktop-provider` never closes the app either: it waits for the developer to quit it and reopens it within
    two seconds, long before `after_min`. No hold.
  - `account-switch` switches inside the running app. No hold.
  - `update-claude --desktop` is not part of this repository; the package's maintainer scripts neither stop nor
    restart the app. Nothing to connect here; if that script ever closes the app it should call `--hold`.
- Closing the app by hand without a hold brings it back after `after_min`, as ordered.

## D10. Trail

- State `<APP_RELAUNCH_HOME>/state.json` (default `~/.claude/state/app-relaunch/`): `last_seen_alive`,
  `missing_since`, `session_since`, `last_launch`, `launches` (epochs, pruned to 24 hours), `total_launches`,
  `last_return` (`at`, `by` `relaunch|other`, `after_s`), `hold`, `brake_notified_at`, `defer_since`,
  `proc_unknown_since`.
- Log `<APP_RELAUNCH_HOME>/log`: one line per event (`MISSING`, `RELAUNCHED`, `RETURNED`, `BRAKE`, `DEFER`, `UNKNOWN`,
  `HOLD`, `RELEASE`, `FAILED`), also printed to stdout, which the journal keeps.
- `app-relaunch status [--json]`: the app now, when it died (last seen alive / first seen missing), when it came back
  and how, relaunches in the last hour, 24 hours and in total, hold and brake. Its own command: `supervisor-lock status`
  is being changed by other branches.
- FACT: the state keeps timestamps, and a clock that jumps back (a manual change, a bad sync, a resume) leaves some of
  them in the future. Read at face value they hold the check in `WAIT` or `STARTING`, or the brake, until the real time
  catches up. Decision: on every run, before anything else, a timestamp later than now is invalid and is dropped (as if
  it had never been written): `missing_since`, `session_since`, `last_launch`, `last_seen_alive`, `brake_notified_at`,
  `defer_since`, `proc_unknown_since` and each entry of `launches`; a `hold.until` further away than `hold_max_min` from
  now is shortened to that cap. `returned()` also clears `brake_notified_at`, so the next brake episode in the same hour
  notifies again.

## D11. Configuration (piece `app-relaunch`)

`enabled` false, `after_min` 3, `max_per_hour` 3, `max_memory_pressure_pct` 30, `pressure_defer_max_min` 15,
`hold_max_min` 120, `desktop_id` `com.anthropic.Claude`, `process_name` `claude-desktop`, `notify_title`,
`notify_text`. A value of the wrong shape keeps the code's default (`load_checked`). Off: `check` prints `OFF` and
touches nothing, and `services` writes no unit.

- Turning it off after it was on: `services` retires what it wrote (the same rule `uninstall` applies): the timer is
  disabled with `systemctl --user disable --now` only if the record says it was enabled, both unit files are removed
  when their hash still matches what was written (an edited or foreign file is kept and reported), a daemon-reload
  follows and the record forgets them. The other conditioned entry, `fallback-mode`, is left as it was: it installs
  itself through its own script, and changing it is not part of this change. A timer that stayed behind kept firing every
  minute and printing `OFF`, which contradicted the README.

## D12. Dry run and tests

- `--dry-run` decides like `check` and prints the decision without launching, notifying or writing state. On a machine
  where the app runs it prints `ALIVE … nothing to do`. With `--missing-for <s>` (dry run only) it pretends the app has
  been missing that long, so a rehearsal against an empty synthetic `/proc` prints `would relaunch with: <command>`.
- Tests: synthetic `/proc`, fake `loginctl`, `systemd-run`, `gtk-launch`, `gio` and `notify-send` first on `PATH`
  recording their argv, throwaway `HOME`, `SUPERVISOR_LOCK_HOME`, `PROJECT_PAUSE_BIN` and config directory. A test that
  reached the real `systemd-run` would fail: the fakes are checked to be the ones found.

## D13. Memory pressure before relaunching

- FACT: the kill that this change recovers from comes from sustained memory pressure (`some avg10` above 50 % for 20
  s makes the user-level OOM killer act), and the app task that revives supervisors wakes every supervision again in
  fewer than 15 minutes once the app is back.
- INFERENCE: relaunching while the pressure is still high spends one of the `max_per_hour` slots on an app that the
  next kill takes away, and the wake-up of all the supervisions makes it worse.
- Decision: after the brake and before the launch, `check` reads `some avg10` of `<proc root>/pressure/memory` (the
  kernel's file; `<proc root>` is `/proc` unless a test points it elsewhere), directly and without any other script. If
  it is above `max_memory_pressure_pct` (default 30, well under the killer's 50) the relaunch is postponed: a `DEFER`
  line on every tick, one trail line per episode, `defer_since` in the state, and no slot used. After
  `pressure_defer_max_min` minutes (default 15) since `defer_since` it relaunches anyway: nothing stays stopped
  forever. `max_memory_pressure_pct` 0 turns the check off; a missing, unreadable or garbled file (or `nan`) is no
  data and never postpones. `defer_since` is cleared by a launch and by the app coming back.
- Why 30 and 15: HYPOTHESIS, a margin under the 50 % kill threshold and a wait that still brings the app back within a
  quarter of an hour; both are configuration.

## D13. Follow-up after the second review: a dead state is told, a quiet tick is quiet

- **Unwritable state (was: the app stays dead without a word).** D6 makes an unwritable state launch nothing; alone
  that is silent for as long as the disk stays full. Now the first `NO-STATE` of an episode sends one desktop
  notification (`notify_state_title`, `notify_state_text`, with `{why}` and `{since}`) and writes a mark
  `app-relaunch-state.json` in `$XDG_RUNTIME_DIR`. The mark lives in the runtime directory because the state folder is
  exactly what cannot be written, and it vanishes at logout or reboot, which ends an episode too. The mark is the
  «already told» flag, so a minute-by-minute timer sends one notification, not one per tick; the first tick that writes
  successfully removes it (while the mark exists every tick writes, even if nothing changed, so a quiet tick can neither
  prove recovery nor wipe the mark without having written). `status` reads the mark and says `CANNOT BE WRITTEN since …`. Without a runtime directory there is
  no mark and no notification (stderr and the journal remain). Dry run never writes the mark.
- **Quiet tick (was: about 4,000 `ALIVE` lines and as many state rewrites a day).** `State.save()` writes only when the
  data differ from what was read, and `last_seen_alive` is refreshed at most every `ALIVE_REFRESH_S` (300 s) unless the
  app was missing. `ALIVE` is printed on the first sighting (no `last_seen_alive` yet) and by the dry run, never by a
  routine tick. Cost: `last_seen_alive` can be up to five minutes stale, which nothing depends on (decisions use
  `missing_since`).
- **`services` retiring and undoing (second review, minors 6 to 8).** (6) Whether a timer is enabled is read from the
  record and, as well, from the symlink `systemctl enable` leaves in a `*.wants` folder of the unit folder; a read of the
  disk instead of a `systemctl is-enabled` call, so the «no systemctl call without `--enable`» rule of the other tests
  still holds. A timer enabled by hand is disabled before its file is removed and the manager is reloaded for real.
  (7) A unit moved aside to `.bak-…` is put back on retire, as `uninstall` already did. (8) The timer is retired first;
  when it stays (edited by hand) the service stays with it and is reported, because the opposite leaves a timer firing
  a unit that no longer exists. A service edited by hand while the timer is unedited still lets the timer go, which is
  harmless.

## D15. A link that the record explains is not the owner's

- When `services` moves an edited unit aside, it remembers whether the timer was enabled by the owner (`backup_enabled`)
  so that the copy can be enabled again when it returns. The link in `*.wants` alone cannot tell the owner's enabling from
  ours: `services --enable` leaves the same link. The record can: if it already says this command enabled the timer
  (`enabled`), the link is ours and `backup_enabled` is false. Only a link the record does not explain counts as the
  owner's. Without this, an edited copy of our own timer came back enabled after the piece was turned off, with its
  service already removed.
- **Follow-up (fourth review).** `enabled` alone was not enough: the owner may enable our timer with `systemctl --user
  enable` after a plain `services` (no `--enable`), and then edit it. The rule is now about the record, not about who
  enabled it: a path the record already has holds OUR unit, so the copy moved aside is ours, edited, and its link is
  never given back. Only a path the record did not have held a unit of the owner's own, and only then is its link
  remembered in `backup_enabled`. `uninstall` reads the same field, so both ends are covered.

## D17. A second move aside keeps the owner's original (fourth review)

- When `services` moves a unit aside and the record already holds a saved copy of the owner's original (`backup` exists
  on disk), the original stays the record's `backup` and its `backup_enabled` is untouched: that is the copy that returns
  when the piece goes off or on `uninstall`. The unit moved aside now is ours, edited by the owner; it stays where it was
  put (`.bak-…`) as a plain file, reported in the output, and the command never deletes the owner's edits.
- Backup names carry the second of the run (`.bak-<stamp>`). Two runs inside the same second would have renamed the second
  copy over the first and lost the owner's original; a name that already exists now gets a `-2`, `-3`… suffix.

## D16. An unwritable state keeps failing every tick (decision)

During an episode with a state that cannot be written, each tick exits 1 with `NO-STATE`, while the desktop
notification and the mark are once per episode. The exit code stays 1: the service of the timer shows as failed in the
journal and in `systemctl --user --failed` for as long as nothing can be launched, which is the one signal that does not
depend on the notification being seen, and it costs one line a minute. Exiting 0 after the first notice would turn a
broken protection into a service that looks healthy. The spec already says `NO-STATE` exits 1; nothing changes.

## D14. Minor points of the second review

- **Postponement count (1).** `defer_since` is cleared by any tick that stops at `HELD`, `NO-SESSION` or `NO-SUPERVISION`:
  the cap measures minutes spent waiting for memory, so hours without a supervisor no longer make the next `DEFER` look
  63 minutes old and relaunch at once.
- **Ceiling (2).** The effective cap is `min(pressure_defer_max_min, 120)`. A typo like 100000 would otherwise postpone a
  relaunch for days, which D5's «nothing stays stopped» forbids.
- **Unknown table (4, 5).** `app_pids` returns `None` also when it listed processes and could read none (hidepid, a
  sandbox): the one process that is always readable is the script itself, so «none» is never a real empty table.
  An empty directory (the rehearsal's synthetic table) still means «no app». A table unknown for 15 minutes
  (`UNKNOWN_NOTICE_S`) sends one notification (`notify_unknown_title`, `notify_unknown_text`), flagged in the state
  (`unknown_notified_at`) and cleared when the table is readable again; a dry run never notifies.
- **Deferred (3): a clock that jumps back repeatedly, or a state deleted every few minutes, never relaunches.** Not
  done. The proper fix is a second, monotonic clock stored beside every mark (`missing_since`, `session_since`,
  `last_launch`) and compared only within one boot, which touches every decision of `check`; the cases need a clock that
  jumps back more than every `after_min` minutes or a state wiped that often, neither seen. The single jump is already
  handled (D4: a future mark is invalid). To revisit if either is observed.
