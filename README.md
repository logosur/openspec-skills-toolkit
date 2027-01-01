# Claude Code toolkit (global, with OpenSpec)

A general toolkit for **Claude Code**, installed once per machine into `~/.claude` and personalised
with a private **override** that lives outside this repository. It bundles:

- the **OpenSpec** workflow catalog: slash commands (`run-spec`, `prepara-tarea`, `opsx-*`,
  `gaps-spec`, `repasa-spec`, …), skills and the `docs/openspec/` templates;
- **guard rails for unattended agent work**: a commit-authorship gate, a gate that only lets a
  session kill its own processes, worktree placement, and a decision panel that replaces questions;
- **local development helpers**: one fixed block of ports per project and a private store of
  test users.

Claude Code is the default target. The original **Cursor** package (`.cursor/`) is still kept in
parity and exported per project, as a secondary target.

**Stack-agnostic:** nothing assumes Drupal, DDEV, Symfony or any framework. Each consuming project
documents its own stack (commands, tests, URLs) in its `CLAUDE.md`; the toolkit reads it at runtime.

## Install on a machine

Needs Linux, Python 3.10+, PyYAML and git. `./install.sh doctor` checks the rest (below).

```bash
git clone https://github.com/<org>/openspec-skills-toolkit.git
cd openspec-skills-toolkit
./install.sh install --dry-run     # what would change, nothing written
./install.sh install               # files, hooks, settings.json keys
./install.sh services --enable     # the systemd --user units and timers the installed modules need
./install.sh doctor                # every dependency and service, one OK/WARN/FAIL line each
```

`install` writes only under `~/.claude`. `services` is the one step that writes outside it (`~/.config/systemd/user`),
and only for the modules you installed. Then do by hand what no installer can: `claude auth login`, `gh auth login`,
`routines login`, the desktop app's sign-in per account and its connectors (`doctor --manual` lists them).

To try all of it first without touching your own `~/.claude`, run `bash examples/override-full/try.sh`: it installs
every module with every option on into a throwaway `HOME`, runs every check the toolkit has and cleans up
([`examples/override-full/`](examples/override-full/README.md)).

| Command | What it does |
|---|---|
| `install [--modules a,b] [--override DIR] [--target DIR] [--dry-run] [-v] [--overwrite-edited]` | copies the modules' files, writes per-piece config, merges hook entries and the settings layer into `settings.json`; idempotent |
| `uninstall` | removes what the last install wrote (files you edited since are kept) and the bytecode Python compiled from it, restores the files it replaced, removes its hook entries and settings keys, its block in `CLAUDE.md` and the units `services` wrote; the logs and state the pieces wrote while they ran are yours and stay |
| `status` | modules, files and hooks currently installed |
| `services [--enable] [--dry-run]` | writes the `systemd --user` units and timers of the installed modules (`claude-routines`, `supervisor-watchdog`, `app-relaunch` once its config piece turns it on (turned off again, the next `services` run disables its timer and removes the two units it wrote; one you edited stays, with its service if it is the timer; a timer you enabled by hand is disabled first and a unit it replaced comes back), `claude-rc` if your override provides its script) and asks `claude-sessions-sync`, `usage-watch` and `fallback-mode` to install theirs; `--enable` also runs `daemon-reload` and `enable --now`. Units use `%h`, never a home path; `claude-rc` and `app-relaunch` run through `machine-role exec-if-active`, so a machine on standby starts no remote-control session and relaunches no app. Reports a missing linger instead of running sudo |
| `doctor [--against FILE] [--manual]` | read-only checks: runtime dependencies per installed module (flock, jq, gh, sqlite3, node, npm, claude, bwrap + socat + user namespaces, systemd session, linger), units written and enabled, authorship keys, the machine's role (`active` or `standby`), the supervision skill's `skill-lint` (a core an override made too long for the compaction cut fails here), and the wrappers and tools your override declares. Exit 1 on a `FAIL`. `--against` compares with another machine's manifest and lists the manual steps |
| `manifest [--out FILE]` | this machine's parity manifest: toolkit commit, override content hash, modules, installed file hashes, settings key names, enabled units, declared `~/.local/bin` entries, binary versions, host name. No secret, no file content |
| `verify` | runs each installed piece's contract probes with the toolkit's shipped config (never the machine's); only inside a sandbox `HOME` |
| `drift`, `pull`, `equivalence` | keep the live dir, the override and the toolkit in sync (see below) |

What the installer guarantees:

- **In `settings.json` it touches only the `hooks` key and the keys of its settings layer.** A hook the installer
  manages is identified by its event and its command (a leading `python3`/`bash`, `~`, `$HOME` and the absolute home
  are ignored), not by its matcher: when the toolkit's `hooks.*.json` or your override's `hooks/*.json` change a matcher,
  the live entry is updated in place, never added beside the old one, so a hook never runs twice.
  The override wins over the toolkit for the same event and command, and one command can still run under several
  matchers (each declared once). This holds for an entry that was there before the install too (a machine set up by
  hand, or a `settings.json` carried over from another one). A command no source declares is yours and is never
  touched, and `uninstall` removes only the entries the installer added. A hook entry that is already there (same event, matcher and command) is never duplicated.
  The settings layer is the toolkit's base
  (`global/settings/base.*.json`: today the authorship rule, empty `attribution` and `includeCoAuthoredBy: false`) plus
  the override's optional `settings.json`, `{"defaults": {...}, "managed": {...}}`: a **default** is written only when the
  live file lacks that key (objects merge leaf by leaf; a value you set is never overwritten), a **managed** value is
  written even over a different one, and `uninstall` removes exactly what install added and puts back what a managed
  value replaced (a value you changed after install is kept). Install prints key paths, never values. A
  `settings.json` or an override `settings.json` that is not valid JSON stops the install with exit 2 and nothing
  written.
- **Every file it replaces is backed up** (`~/.claude/backups/toolkit-<stamp>/`) and recorded in
  `~/.claude/toolkit/installed.json` with its hash, so `uninstall` can put it back.
- **An edit made in place after an install is never lost.** If a file the last install wrote has changed
  since, `install` stops with exit 4 and lists it: keep the edit with `pull <path>` (it moves into the
  override) or put it in the toolkit, or rerun with `--overwrite-edited`, which copies each one to the
  backups folder before replacing it. Outside its markers, `CLAUDE.md` is yours and never counts as edited.
- Your own `~/.claude/CLAUDE.md` is kept: the toolkit's global rules go in a **managed block**
  between `<!-- claude-toolkit:begin … -->` and `<!-- claude-toolkit:end -->`.
- `install` never installs symlinks, never touches systemd or the desktop app, and never runs a piece outside a
  throwaway `HOME`. A missing required binary stops it with exit 2; a missing optional one is a warning. Only
  `services` writes outside `~/.claude`, and it records every unit so `uninstall` removes exactly those.
- An override file named `*.bak*`, or an empty file under `agents/`, is not installed (a warning says so) unless
  `override.yaml` lists it under `include:`.

## Modules

`openspec`, `core` and `devtools` are installed by default. `sessions`, `supervision`, `heavy-jobs`, `accounts`,
`routines`, `access`, `usage` and `provider-fallback` are opt-in, because they change what sessions do unattended (`sessions` makes started sessions run without
permission prompts) or what runs on the machine: choose them with
`--modules openspec,core,devtools,sessions,supervision,heavy-jobs,accounts,routines,access,usage,provider-fallback` or in
the override's `modules`. A later `install` without `--modules` keeps the modules of the last install; to drop
one, name the ones you want.

| Module | Contents |
|---|---|
| `openspec` | `.claude/commands/`, `.claude/skills/`, `openspec-list.sh` and `docs/openspec/` (the catalog below) |
| `core` | `machine-role` (a per-host role, `active` or `standby`, so two machines with the same install and override never run the automation that acts outside the machine twice; every host is `active` unless the config piece says otherwise, see [Move to another machine](#move-to-another-machine)), `commit-authorship-gate`, `process-kill-gate`, `agent-model-gate` (off until its config piece sets `enabled: true`; then denies a subagent or a new session without an explicit model or on Opus or Fable without a written reason), `mail-send-gate` (denies a mail connector's write tools, also a send tool behind a family prefix such as `templates_send_test_template`, and Bash commands that send mail; reading is never blocked and the local test mailer is allowed), `worktree-location-gate` + `worktree-location`, the config helper, `project-override` (what one project needs adapted lives in that project's `.claude/toolkit-override/`, see [Project override](#project-override)), the rules that explain them, the `panel-de-decision` skill and the global `CLAUDE.md` block |
| `devtools` | `port-lease` (a fixed block of local ports per project), `test-account` (private store of the test users sessions create) and `ddev-name-guard` with `ddev-name-lease` (one directory owns a DDEV project name, so a worktree or copy cannot take over the original's containers and volumes), with their rules |
| `sessions` | for the Claude desktop app: `start-session-bypass-gate` (sessions started to work now are born in bypassPermissions: one approval card for the caller instead of one per session) and `spawn-task-duplicate-gate` (denies a proposal card that repeats one already offered for the same project) |
| `supervision` | the `supervisa-sesiones` skill and command (one supervisor per project, or per subproject you declare in your override: census, write turns, watcher, decisions, closing; it integrates, deploys or archives only with written authorisation) with the rules it relies on, `ask-queue` (decisions left for the developer) with the hook that shows each one in the session that queued it, `cross-project-message-gate` (a session only messages sessions of its own project; every exception is off until configured; with the heavy-jobs `wake_budget` option on, a message that would start a session with no process needs a grant of that budget), `actions-trigger-gate` (with the `actions_manual_only` option on, CI workflows are started by hand unless the project's supervisor declares one with its reason in the project's override: `supervisor-lock workflows` lists the others and the declared ones with their reasons, the watcher and the end-of-turn hook push their supervisor to fix or declare them, and the hook refuses to write an undeclared one and refuses the declaration to a supervised child), `project-pause` (keeps every local session of a paused project still until the developer resumes it), `session-nudge` (wakes sessions that are stuck or that handed their work back), `handoff-guard` (stops a session that ends or asks while it still has work it can do), `resume-approval` (off until its config piece turns it on: every waker of a stopped session asks it first, a cheap wake goes out logged with its figure and an expensive one waits for the developer's yes in one batch per project, shown with tokens and percent of the limit in that project's questions session; the sender gate spends each approval once), `app-relaunch` (off until its config piece turns it on; see [App relaunch](#app-relaunch); it also reads the journal for a kill by systemd-oomd and tells it once in plain words, and the supervisors' revive text and status report repeat it) and the prompt of the app task `reanimar-supervisoras` (a scheduled task declares its model in the frontmatter of its `SKILL.md`, and this wake-up task runs on the cheapest one that does the job), which waits while `heavy-job memory` is not GO (and after `revive_memory_hold_max_min` minutes of that wakes one supervisor per `revive_memory_release_window_min` window, unless the pressure is high) and revives supervisors whose process died or whose turn the usage limit cut, any session whose turn a network or API server error cut, every supervisor (a paused project's too) that has not reloaded the skill after a change, and, with the `remote_control_always` option on (off by default), records which sessions of a supervision lack Remote Control so their supervisor switches it on (the task never does: in a scheduled session the app would ask the developer first; a session without a process is woken only after the memory admission, a few per pass machine-wide, every supervision's questions session before any other; after an app restart the questions sessions are back about 9 minutes after a supervisor's first admission pass, which is about 10 to 25 minutes after the app returns when it depends on the 15-minute wake-up task reviving the supervisors that stayed dead, and those 9 minutes are counted from that first pass: from the supervisor having a process they come to less than 12.5 minutes only if the pass comes within about 3.5 minutes of it, and with `revive_max_per_pass` at 0) |
| `heavy-jobs` | `heavy-job` (one semaphore for the machine's suites, builds, installs, emulators and models; its number of slots comes from the machine's RAM, one for every 8 GiB and at most one for every two threads, unless `default_slots` fixes it, and a waiting job sees a change at once; `heavy-job status` says who keeps the threads busy: the jobs, the sessions of each project, the containers; `heavy-job memory --need <% of RAM>` says GO or WAIT before a memory-hungry local step, from RAM available and memory pressure as percentages, and prints the fixed brief of the agent that audits a wait; attached jobs run in their own user scope, out of the app's cgroup, and die whole (children included) with the session that launched them, while `--detach` survives (`pdeathsig` in the piece switches it off), and compile-and-test jobs wait while the user's memory pressure is high; `heavy-job samples` summarises the memory sample the watchdog takes each pass; `heavy-job oom-avoid`, off by default, asks systemd-oomd to spare the app while a job runs: it sets the property and the cgroup attribute oomd reads, reads it back and says per unit whether it is effective; `heavy-job` finds the app's cgroups by the app's own processes (`app_process_names`), lists the processes a dead app instance left behind in `status` and `samples`, and `heavy-job sample` records which units systemd-oomd killed) `heavy-job-gate`, which denies a heavy command launched outside it, and `cloud-tests`, which runs the suites a project declares in `.claude/cloud-tests.json` in a Claude Code cloud session instead of the local slots (or on this machine, when the cloud would leave the suite in its queue, `heavy-job` has room now and the recipe says how with `here`), and builds Android apps in the same cloud runner (`cloud-tests build`, files verified by `build-fetch`; iOS alone uses the project's manual GitHub Actions workflow): app builds are never compiled on the machine, the gate denies them and `heavy-job` refuses them with exit 77. With the option `enabled` of the piece `actions-launch` on (off by default) and a preflight tool of yours installed, `actions-launch` is the only way a session starts a workflow run on GitHub (`actions-launch-gate` denies `gh workflow run`, `gh run rerun` and their API calls, also inside a script): it runs the project's check of that exact commit or takes a passed `cloud-tests` run of it, asks your preflight tool, and stops the retries of a workflow that keeps failing. Two admission options are off by default: `wake_budget` (waking a session that has no process needs a grant from `heavy-job wake-admit`, a few per window and only with free memory; `heavy-job wakes` shows the ledger) and `stack_admission` (a container start goes through `heavy-job run --kind stack` and waits for free memory). The keys `session_scopes`, `session_process_names`, `session_memory_high` and `oom_avoid_mode` are in the piece at neutral values (no session scopes, no ceiling, mode `jobs`), so by default nothing changes; with `session_scopes` on, the SessionStart hook `session-scope` moves each session into a scope of its own (`heavy-job session-scope`, which records only what it created and stops, by exact name, the scopes of an app instance that is gone), and with `oom_avoid_mode` `app` the app and the desktop shell keep the oomd preference without a running job while no session lives inside the app |
| `notices` | `notice`, one gate between every piece and the desktop: a notice is a matter with a key, so repeating it updates it; what waits for a decision is one single notice however many matters it holds, it is held while nobody is at the computer and leaves the screen when it is over; a press on it opens an explanation in the Claude app (see [Notices](#notices)). Without this module each piece shows an ordinary notice |
| `accounts` | for several Claude accounts on one machine: `claude-sessions-sync` copies the desktop app's Code-tab session records between every account and organisation, so after a switch the sidebar lists the same sessions, and while the app is closed it copies the order the Code tab's projects were dragged into to every account (the app keeps it per account in its Local Storage); `account-switch` (with its `SessionStart` hook, its rule and the app task `account-switch-resume`) notices the switch, asks for the CLI and routines logins that are needed and hands the sessions the old account stopped to one session that resumes them (with `supervision`'s ask queue, a questions session that had unanswered questions is also asked to present them again). The installer writes no service: `python3 ~/.claude/scripts/claude-sessions-sync install` starts the sync as a `systemd --user` unit |
| `routines` | scheduled routines that belong to the machine, not to an account: a registry of prompts with a cron schedule, run by the Claude Code CLI under `dontAsk` with only the permission profiles each routine declares (profiles live in its config piece), `routines notify` for desktop notices, and a login with the CLI's own long-lived token. The installer writes no timer: a `systemd --user` timer that runs `routines tick` every 5 minutes starts them |
| `access` | access to what lives outside every repository, read-only with one exception (`stores fastlane` uploads and promotes to Google Play testing tracks): `mailbox` (the mailboxes named in its config piece, through live IMAP, a desktop mail client's local store or the session's mail connector: search, show, thread, attachments) and `stores` (Google Play and App Store Connect: what is missing to connect, releases, reviews, the public listing, the console address of an app), with one short skill, `cuentas-externas`, that routes sessions to both. It ships with no account, no app and no key |
| `provider-fallback` | moves the machine's automatic model work to a reserve provider (any endpoint the machine configures, with its credential in a file) while the plan's usage is nearly spent, and back when it recovers: `fallback-mode` decides the mode from usage with a threshold per window and hysteresis, reports paid extra usage as the reading gives it, and can install a `systemd --user` timer that runs its `tick`; when the provider runs out of credit the work waits and nothing falls through to another provider or to the plan. `claude-fallback` launches the queued runs (one brief each) with a mandatory Linux Bash sandbox (it refuses to start without `bwrap` and `socat`), and the `fallback-gate` hook refuses delegated work during an episode. It ships inert (`enabled` false, no endpoint and no model); the installer writes no timer and no link, and nothing switches the desktop app. A project ignores an episode and keeps working on the plan when its approved project override (`fallback-mode.json`, `stay_on_plan: true`, class `grant`) says so or the machine's `plan_projects` list names it (empty as shipped). Content sent in fallback mode goes to the provider's servers |
| `usage` | `usage-watch`: counts the token usage of every model response in the local transcripts (sessions and subagents, deduplicated; advisor iterations in old transcripts still count, weighted with a price table from its config piece), detects usage far above normal with nine configurable rules (loops, wake-ups that do nothing, a cheap role on an expensive model, unmarked expensive subagents, sustained large context, cache rewrites after pauses, a burst against its own pace, notices answered by an expensive model, subagents launched as re-launches or short lookups) and records each detection once as a finding with its evidence and a proposed change; a status line (`status` shows the figures of the last `collect`, from a small aggregate that `collect` writes, without reading the records again, and says when they are old or not aggregated yet), a self-refreshing page, `show` and `list`, and `agents`, a read-only report of how subagents are launched and packed. It applies nothing by itself and only reads the transcripts. The installer writes no timer: `python3 ~/.claude/scripts/usage-watch timer install` adds a `systemd --user` timer that runs `usage-watch tick`. With `supervision` too, one session per machine takes the usage role (`supervisor-lock usage-role --claim`), waits with `usage-watch wait` (it wakes only for a new finding or an answer), asks each finding once through `ask-queue` (`ask`), reads the outcome from the queue (`decide`: an answer recorded by the role itself or by nobody is not trusted), applies only what was authorised (`apply`, the single apply point: a config value written to the override and the installed piece, a one-use ticket for a session's model or effort, or a note for the project's supervisor, listed as `USAGE` work in `supervisor-lock backlog`) and measures the effect (`measure`). The `usage-apply-gate` hook lets the usage role change a session's model or effort only with such a ticket and leaves every other session alone |

Manifests are in `global/modules/<name>.yaml`; the files they install are in `global/` (and, for
`openspec`, in `.claude/`). The rule texts of `core` and `devtools` are written in Spanish, like the
catalog's task aliases.

### Notices

A desktop keeps every notice until somebody closes it, true or not. With the module `notices`, the pieces post *matters* to
`notice`, and its service decides what the screen shows:

- **One notice, not a queue.** All that waits for a decision is one notice with its lines, most urgent first. News go to
  another one that passes by. Within five minutes of a banner, what arrives joins it in silence. The same trouble in several
  projects is one line with their names.
- **Only what is for you.** What a task is still mending (`--severity low`) is in `notice list` and not on screen; if nothing
  mends it, it comes out as a decision.
- **Nothing that is over.** A matter ends when its sender resolves it, when its life ends, or when its own `--check` says so,
  asked right before showing it and every five minutes while it is on screen.
- **Nobody at the computer, nothing on screen.** After three minutes without keyboard or mouse it holds everything, and on the
  return it shows only what still holds.
- **Closing means seen.** It is never an answer: the same situation stays quiet until something in it changes, and a worse one comes back.
- **A press explains.** On a decision it prepares the text with one short model call without tools, and opens that
  conversation in the Claude app: what happens, what can be chosen and what each choice causes. If the sender gives no options,
  they are to put it right there or to leave it. Nothing is spent until the press.
  If it cannot, a draft with the same data opens instead. The session ends with its matter and is archived.

```bash
notice post backup:failed 'The backup failed' 'Exit 2.' --needs 'hand:two retries' --until-resolved
notice resolve backup:failed
notice list        # the open matters, and why each one is or is not on screen
notice doctor      # what works and what is missing
```

`./install.sh services --enable` starts the service, which needs the system package `python3-gi`. Without it a decision still
reaches the desktop, in one notice. In the override, `config/notices.json` sets the times, the language, the texts, which
matters hold others (`inhibit`) and which are only listed (`mute`). `checks` and `commands` list, with
their options, what a matter may run by itself and when you choose it; a matter with any other is stored without it. A script of your own that calls `notify-send` goes through the same gate if
`~/.local/bin/notify-send` is a link to `~/.claude/scripts/notify-send-gate`; the installer does not create that link.

### App relaunch

Every supervisor and every session it runs live inside the Claude desktop app, and so does the app task that revives
them: when the app dies (the user-level OOM killer kills its scope, a crash), nothing inside it can bring it back.
`app-relaunch check`, run every minute by its own `systemd --user` timer, relaunches it when the app's main process has
been missing for `after_min` minutes, the user has an active local graphical session (a locked screen counts) and this
host holds a supervisor lock of a project that is not paused. It starts the app's desktop entry with `gtk-launch`
(`gio launch` without it) inside a transient scope of its own, `systemd-run --user --scope --slice=app.slice`, with the
user manager's environment: what the desktop shell does, so the app is never a child of the timer's service. It never
starts a second instance, writes each attempt to its state before launching (a state folder that cannot be written means
`NO-STATE` on stderr, exit 1 and no launch, plus one desktop notification per episode and a mark that `status` shows), waits `after_min` for a launched app to come up, and after `max_per_hour` relaunches in any
60 minutes it sends one desktop notification and waits until a slot frees. While the memory is under pressure (`some avg10`
above `max_memory_pressure_pct`) it postpones a due relaunch, up to `pressure_defer_max_min`, without using a slot. A
process table it cannot read (or that lists processes and lets none be read) counts as «unknown», never as a dead app, and one unreadable for 15 minutes is told once; a timestamp in its state later than the clock
(a clock that jumped back) is ignored; a lock whose checkout no longer exists does not count; a failing `project-pause`
counts as not paused.

| Key (config piece `app-relaunch`) | Default | Meaning |
|---|---|---|
| `enabled` | `false` | off in the toolkit: `services` writes no unit (and, if you turn it off after it was on, removes the timer and service it wrote and disables the timer) and `check` prints `OFF` and does nothing |
| `after_min` | `3` | minutes the app must be missing (and the graphical session present) before a relaunch, and between attempts |
| `max_per_hour` | `3` | relaunches in any sliding 60 minutes; the next due one notifies once and waits |
| `max_memory_pressure_pct` | `30` | while `some avg10` of `/proc/pressure/memory` is above this, a due relaunch is postponed (a `DEFER` line, no slot used); `0` turns the check off, and no pressure file means no postponement |
| `pressure_defer_max_min` | `15` | longest a relaunch is postponed for memory pressure (never more than 120; time without a supervisor or a session does not count); after that it relaunches anyway |
| `hold_max_min` | `120` | cap of a hold, so a forgotten one never leaves the app closed for good |
| `desktop_id` | `com.anthropic.Claude` | the desktop entry to launch (`<id>.desktop` in the XDG data dirs) |
| `process_name` | `claude-desktop` | executable name of the app's main process |
| `notify_title`, `notify_text` | Spanish texts | the brake notification; `{count}` and `{until}` are filled in |
| `notify_state_title`, `notify_state_text` | Spanish texts | the notification for a state that cannot be written; `{why}` and `{since}` are filled in |
| `notify_unknown_title`, `notify_unknown_text` | Spanish texts | the notification for a process table unreadable for 15 minutes; `{since}` is filled in |
| `notify_oomd_title`, `notify_oomd_text` | Spanish texts | the notification, once per death, when the journal says systemd-oomd killed the app; `{at}` and `{count_24h}` are filled in |

A flow that closes the app on purpose runs `app-relaunch --hold <min> --reason <text>` first and `--release` after;
the app closed by hand without a hold comes back after `after_min`. `app-relaunch status [--json]` says when it was last
seen alive, when it was first seen missing, when and how it came back, and how many relaunches there were; every event
is a line in `~/.claude/state/app-relaunch/log` and in the journal. `check --dry-run` decides and prints without
launching, notifying or writing (`--missing-for <s>` pretends the app has been missing that long). Limit: the relaunch
is the dock's launch, so a desktop profile chosen with `claude-desktop-provider` is not restored (the app's processes do
not expose their launch environment).

### DDEV name guard

DDEV names a project's containers and volumes after the `name:` of `.ddev/config.yaml`, and every git worktree of a DDEV project checks out that same file. `ddev-name-guard` gives each name a lease: the directory that first runs `ddev start` owns it until a `ddev delete` succeeds there. Another copy with the same name cannot start, and cannot stop, delete or unlist the owner by name: the guard prints the owner and exits with code 3. `ddev-name-lease list|release NAME|claim` shows and manages the leases (state in `${XDG_STATE_HOME:-~/.local/state}/ddev-name-guard/leases`). `DDEV_NAME_GUARD=off` passes everything through, and any internal error fails open to the real `ddev`.

The installer only copies the scripts. The guard acts when a `ddev` wrapper that comes earlier in `PATH` runs it, for example `~/.local/bin/ddev`:

```sh
#!/bin/sh
exec python3 -B "$HOME/.claude/scripts/ddev-name-guard" "$@"
```

The guard finds the real ddev by itself (`DDEV_NAME_GUARD_REAL`, then `/usr/local/bin/ddev`, then the first other `ddev` in `PATH`).

## Override layer

Your personal layer: by default `~/.config/claude-toolkit/`, or `CLAUDE_TOOLKIT_OVERRIDE`, or
`--override DIR` (`--override ''` installs the toolkit alone). See [`examples/override/`](examples/override/README.md)
for a careful starting point and how to version it in a private repository of your own, and
[`examples/override-full/`](examples/override-full/README.md) for every module and option turned on, with
`try.sh`, which installs it into a throwaway `HOME` and runs every check the toolkit has (`bash examples/override-full/try.sh`).

Precedence, highest first:

- **files:** `override/files/<dest>` replaces the toolkit file → toolkit file + `override/append/<dest>`
  → toolkit file. `remove:` in `override.yaml` drops a toolkit file and the hooks that run it.
- **values:** `CLAUDE_TOOLKIT_CONFIG_DIR` (tests) → `override/config/<piece>.json` →
  `global/config/<piece>.json` → the defaults in the piece's code.

Each configurable piece reads only its own small file, `~/.claude/toolkit/config/<piece>.json`, through
`scripts/lib/toolkit_config.py`; a missing or corrupt file falls back to the defaults, so hooks fail
open. No piece hard-codes a path, host or project of a particular machine.

**Settings, machine facts and leftovers.** Three more things the override can carry:

- `override/settings.json`: `{"defaults": {...}, "managed": {...}}`, the non-hook keys of your own `settings.json`
  (model, permissions, env, status line...). Defaults only fill a key that is absent; list a key under `managed` when
  the machine must always have your value.
- `machine:` in `override.yaml`: what the machine needs that the toolkit does not install. `bin:` lists the
  `~/.local/bin` wrappers (a name, or `{name, requires, why}`), `tools:` maps a binary to why you need it, and
  `services:` lists extra units (`claude-rc`). `doctor` checks every one and `manifest` records them.
- `include:` in `override.yaml`: globs of override files to install on purpose even though they look like leftovers.
  Files named `*.bak*` and empty files under `agents/` are skipped with a warning otherwise.

**Subprojects.** Each configurable piece keeps its own file, and `config/supervision.json` can carry a `subprojects` map,
shipped empty: `{"<repository name or real path>": {"<id>": {"paths": [...], "branch_prefixes": [...], "changes": [...],
"label": "..."}}}`. It lets one repository have one supervisor per declared id plus the implicit `main` (N declarations,
at most N+1 supervisors), each with its own lock, census, questions and backlog; two supervisors for the same
subproject are refused. Integration and deployment stay shared per repository. The declarations are machine-specific, so
they live in your private override, never in a repository you publish; an invalid or ambiguous entry is ignored whole
with one warning and leaves only `main`. Subprojects do not nest, do not span repositories and never move a running
session by themselves, and the heavy-job slots are untouched. Removing a declaration first requires closing and releasing
its supervisors.
`examples/override-full/` has a synthetic `demo-repo` example, and the operating detail is in the `supervisa-sesiones`
skill's `reference/arranque.md`.

**Contracts.** A piece the override replaces must behave like the one it replaces (Liskov).
`global/contracts/<piece>.yaml` lists probes (input, expected exit code and output); `install` runs
them on the override's replacements in a throwaway `HOME` and refuses with exit 3 if one breaks
(`--allow-contract-failures` to force).

## Project override

The toolkit knows no project, and neither should your machine's override: what is true of **one** project is declared
by that project, in its own repository. A project that needs a piece to treat it differently writes a small JSON object
per piece:

```
<project>/.claude/toolkit-override/<piece>.json
```

The file is looked for in the working tree first (a branch can carry it) and then in the repository's main checkout (an
untracked file serves every linked worktree). A folder below your home directory that is not a repository counts as a
project when it has that folder; the home directory itself never does.

Every key belongs to one of five classes:

- **restrict:** the project asks for *less* than the machine allows. In force as soon as the file says so.
- **declare:** the project describes itself. In force as soon as the file says so.
- **decide:** an operational decision of the project's supervisor (or of the session, where nobody supervises the
  project), written with its reason. In force as soon as the file says so; it never needs the owner's approval.
- **grant:** the project asks for *more* than the machine allows. In force only while the machine's owner has approved
  that exact file: `project-override approve --note '<why>'` records its SHA-256 in the machine's state, and any later
  edit of the file needs a new approval, except one that changes only `decide` or `grant-each` keys. A repository is
  content somebody else may have written, so a file can never widen its own authority.
- **grant-each:** a list the project's supervisor declares entry by entry, each with its reason, and each entry in force
  only once the machine's owner has approved it (`project-override approve` records the digest of every entry it
  sees; `approve --entry <name>` records only that entry and leaves the file's other approvals as they were). A new or changed entry waits for him without withdrawing the approved ones or the file's other grants;
  removing an entry needs nobody. The entries a project already declared the first time this version of the library
  reads it are kept (a machine-wide cutoff recorded at that first read, compared with the file's modification time),
  so the owner's earlier choices keep working. The supervision registers each entry that waits once in `ask-queue`,
  non-blocking, with «No aprobarla» as the default, for the owner's final batch.

| File | Key | Class | What the project says |
|------|-----|-------|-----------------------|
| `actions-launch.json` | `checks` | declare | how each workflow is checked before `actions-launch` starts it: `{"deploy.yml": {"command": "<runs here>"}, "e2e.yml": {"cloud_suite": "<suite of its cloud recipe>"}}` |
| `actions-launch.json` | `runner_only` | grant-each | workflows nothing outside a runner can check, launched after the static checks alone: `[{"workflow": "<file name>", "why": "<reason>"}]` |
| `agent-model-gate.json` | `exempt` | grant | the model gate does not apply to its sessions |
| `cloud-tests.json` | `excluded` | restrict | its code never goes to the cloud; once the file is approved, its apps may be built on this machine |
| `fallback-mode.json` | `excluded` | restrict | no run of it goes to the fallback provider |
| `fallback-mode.json` | `stay_on_plan` | grant | ignores a fallback episode and keeps working on the plan |
| `mail-send-gate.json` | `exempt` | grant | its own shell send flow is authorised (connector tools never are) |
| `routines.json` | `profiles` | grant | permission profiles for the routines that run in it: `{name: [allow rule]}` |
| `routines.json` | `profile_deny` | restrict | extra denies one of its profiles brings along: `{name: [deny rule]}` |
| `routines.json` | `profile_lift` | grant | common denies one of its profiles takes back: `{name: [rule]}` |
| `stores.json` | `apps` | grant | its store apps: `{alias: {...}}`, as in the machine piece |
| `supervision.json` | `deploy_excluded` | restrict | never pushed or deployed without the developer, even where deploys are pre-authorised |
| `supervision.json` | `asleep` | restrict | sessions nothing automatic wakes, no question offers and no report counts as stopped, until the entry is taken out: `["*"]` (the whole project), a subproject id or `main`, or a session id. What the developer types in one still works, and "wake them all" never includes it |
| `supervision.json` | `actions_auto_allowed` | grant-each | CI workflows of it that keep an automatic trigger, declared by its supervisor and approved entry by entry by the machine's owner: `[{"workflow": "<file name>", "why": "<what it does that nothing else can>"}]`; a blank or filler `why` (under 4 words or 20 characters, a placeholder) is never in force, and only the supervisor or an unsupervised session may write it |
| `supervision.json` | `free_messages` | grant | its sessions may write to any session without a dialog |
| `supervision.json` | `subprojects` | declare | how its repository is divided among supervisors: `{id: {...}}` (wins over the machine's entry for it) |
| `supervision.json` | `reports_sections` | declare | a section it adds to the supervision reports: `{"heading": "<text>", "argv": ["<program>", "<arg>", ...]}`; only a file git tracks at HEAD runs |
| `supervision.json` | `session_roles` | grant | whether its work sessions need a support or feature role before they change a product file (`false` turns the control off there) |
| `supervision.json` | `session_role_free_paths` | grant | globs, from the root of the checkout, of the files a session may change without a role or its steps: `["docs/notes/*"]` |
| `supervision.json` | `wait_max_bound_min` | grant | the longest bound, in minutes, a background poll loop or hand-made wait of its sessions may have (a whole number, longer than the machine's) |
| `supervision.json` | `wait_max_canonical_bound_min` | grant | the longest bound, in minutes, a background `heavy-job wait` or `cloud-tests wait` of its sessions may have (a whole number, longer than the machine's) |
| `supervision.json` | `hierarchy` | grant | `off` gives back the controls of before the supervision hierarchy (`on` or `off`) |
| `supervision.json` | `root_executes` | restrict | `deny`: the root session of its supervision executes nothing; `count`, which only records what would be denied, counts once the file is approved |
| `supervision.json` | `root_write_dirs` | grant | folders the root session may write in besides the ones of the supervision, such as its notes, with all they contain: `["~/notes/demo"]` |
| `supervision.json` | `deploy_commands` | restrict | commands that deploy it under a name the built-in list does not know: `["make ship"]` |
| `supervision.json` | `progress_min` | grant | minutes a mission may go without progress: `{"feature": 60, "support": 30}` |
| `supervision.json` | `order_max_min` | grant | the longest an order of the root may give a mission, in minutes |
| `supervision.json` | `round_min` | grant | the minutes of one round of the root |
| `supervision.json` | `order_idle_min` | grant | the minutes an order of the developer may go without moving on disk before the round says so |
| `supervision.json` | `wait_share_max_pct` | grant | the percent of its time an open mission may spend not working before the round says so |
| `test-account.json` | `forbidden` | restrict | no test-account file is ever written inside it |
| `worktree-location.json` | `no_worktrees` | restrict | no worktree is ever created for it |

An unknown piece or key, a value of the wrong shape, a file that is not a JSON object, a link that leaves the project,
a file over 256 KiB and a grant that is not approved all count as absent, and the piece falls back to what the machine
says. `project-override` (module `core`) shows and manages it:

- `project-override show` lists what the current project declares and whether each key is in force; `check` exits 1 when
  a file has a problem (a grant that waits for approval is not one: `show` says it is not in force).
- `project-override approve --note '<why>' [PIECE...]` and `revoke [PIECE...]` are the owner's decision; an agent never
  approves a file a repository brought along.
- `project-override keys` prints the table above from the code, and `path [PIECE]` the file a piece would read.
- `project-override machine` lists the entries of your machine config that select one project (`excluded_names`,
  `exempt_paths`, `free_message_projects`, `subprojects`, ...) and the project file each one belongs in. It changes
  nothing.

The machine keys keep working: they are for the repositories you cannot write to (a team's, a client's). For a project
of your own, the project file is the place. The OpenSpec catalog follows the same rule: a consuming project adapts a
command or a skill in its own `.claude/toolkit-override/openspec.md` (`.cursor/toolkit-override/openspec.md` for
Cursor), which the catalog reads before it falls back to the project's documentation; nothing of one project is written
into the catalog itself (`catalog-agnostic` in `scripts/validate-toolkit.py`). See
[`examples/project-override/`](examples/project-override/README.md).

## Privacy

This repository is public; the override is not. `scripts/privacy-check.py` runs before every commit
and in the `full` suite of the cloud runner (see «How the suites run» below):

- generic patterns in the repo (`scripts/privacy-patterns.yaml`): public IPs, e-mail addresses,
  account UUIDs, home paths, dated personal orders, API keys and private keys; exceptions only with a
  reason (`scripts/privacy-allow.yaml`);
- a private layer that is never published: terms from the override's `privacy-denylist.txt` and the
  literal quotes found in the override's files. Its findings never repeat the term, only its entry number.

```bash
python3 scripts/privacy-check.py --staged --require-private    # before a commit
python3 scripts/privacy-check.py --message .git/COMMIT_EDITMSG
python3 scripts/privacy-check.py --range origin/main..HEAD       # a branch's commits
```

## Keeping the live dir, the override and the toolkit in sync

- `./install.sh drift` lists files that are `missing`, `live-changed`, `toolkit-changed`,
  `override-base-changed`, `override-unlocked` or `untracked`, and exits non-zero on any of them. The last three
  guard the override: each file of `override/files/` that **replaces a toolkit file** has a base in
  `override/override.lock.json`, the sha256 of the toolkit file it was last ported from. `install` and `pull` record a
  base for a file that has none and never move an existing one. `override-base-changed` means the toolkit moved on under
  that file (the toolkit commits since the base are listed, when this is a git checkout): port the change into the
  override by hand. `override-unlocked` means the override file has no base yet, so drift cannot see toolkit changes
  under it. After porting, `./install.sh drift --adopt [PATH...]` records the current toolkit version as the base of the
  named files (all of them with no PATH); it moves only the marker, never a file (`--dry-run` shows).
- `./install.sh pull <dest>` copies a live file into the override (private, the default) and records
  the toolkit version it was based on; `--to toolkit` copies it into the repo only if the privacy check
  is clean.
- `./install.sh equivalence --live ~/.claude` installs toolkit + override into a temp `HOME` (the live
  dir is only read) and explains every difference: `identical`, `override`, `toolkit-newer` (the live
  file is an earlier version from this repo's history), `neutral-text` (same Python AST), `declared`
  (in `override.yaml` with reason and proof), `added`, `excluded`. Anything else is `unexplained` and
  makes it exit 1.

## Move to another machine

One ordered path, the same for a new laptop, a repaired one or a fresh VPS. Nothing here copies a secret.

1. **On the old machine**, write the parity manifest: `./install.sh manifest --out ~/machine-manifest.json` (key names
   and hashes only, safe to carry). Make sure your override is committed in your private repository.
2. **On the new machine** install Python 3.10+, PyYAML, git, Node, `gh`, `jq` and `flock`, then the Claude Code CLI.
3. Clone the toolkit at the commit the manifest names, and clone or copy your private override to
   `~/.config/claude-toolkit/` (without its `secrets/` folder).
4. `./install.sh install --dry-run`, then `./install.sh install`. Exit 3 means a piece your override replaces no longer
   behaves like the toolkit's contract; exit 4 means a live file was edited by hand.
5. `./install.sh services --enable`, and once, `sudo loginctl enable-linger $USER` so the timers run without a login
   (the toolkit prints this line and never runs sudo).
6. Put the `~/.local/bin` wrappers your override declares under `machine.bin` in place (they are yours, not the
   toolkit's).
7. `./install.sh doctor --against ~/machine-manifest.json` lists every difference with the fix and the manual steps.
   Repeat 4-7 until it prints no `WARN` or `FAIL` you care about.
8. Do by hand what no installer may: `claude auth login`, `gh auth login`, `routines login`, the desktop app's sign-in
   and connectors per account, and its two scheduled tasks.

### Two machines, one of them quiet: `active` and `standby`

Two machines that install the same toolkit and the same private override would both run what acts outside the machine:
the routines, the supervisor wake-ups, the provider switch and the remote-control sessions. The config piece
`machine-role` gives each host a role, keyed by the machine's host name:

```json
{"hosts": {"laptop-a": "active", "laptop-b": "standby"}, "default": "active"}
```

Shipped, `hosts` is empty and every host is `active`, so a machine on its own works exactly as before and nothing here
needs setting. A **standby** machine holds only what has effects outside it, and everything that only reads keeps
working (`status`, `list`, `doctor`, measuring usage, a session you start by hand):

- the routines tick (it starts no routine; one log line an hour);
- `supervisor-lock`: the watchdog sends no wake-up, notice or nudge and renames nothing, `revive` plans no target, and
  `acquire`, `reclaim` and `usage-role --claim` are refused with exit 11 and a one-line reason;
- the `claude-rc` unit (`services` renders its command through `machine-role exec-if-active`);
- the `fallback-mode` tick (no provider switch, no notice);
- the usage role claim (`usage-watch` keeps measuring).

`machine-role status` prints the role, why, and this list; `doctor` prints the role; a standby session starts with one
sentence that names the way back. Any error (a missing or corrupt piece, a value that is neither word) reads as `active`:
a broken file never silences a machine. `machine-role exec-if-active -- CMD...` runs `CMD` only on an active machine
and is what you put in front of your own units.

Not held: the `cloud-tests sweep` and `heavy-job sample` lines of the `supervisor-watchdog` unit, and `heavy-job`, `ask-queue`, `mailbox` and
`stores`.

**Handing the work to the other machine** (a laptop comes back from repair, or you move to a new one):

1. On the machine that should stay quiet, run `machine-role set standby` before `./install.sh services --enable` or
   anything else that starts automation: until its host has an entry it is `active`, and two active machines run
   everything twice.
2. On the machine that should work, run `machine-role set active`.
3. `set` writes the host's entry to your override (`config/machine-role.json`, so the next install keeps it) and to the
   installed piece. Commit the override file and pull it on the other machine before you run `set` there: the
   override's `hosts` replaces the shipped `hosts` as a whole, so a machine whose copy is behind does not carry the
   other host's entry. `set` needs the override directory and refuses without it.
4. `machine-role status` and `./install.sh doctor` on each machine confirm the result.

## Migrating a machine that already has its own `~/.claude`

1. Put your personal pieces in the override (`files/`, `append/`, `config/`, `hooks/`) and list what the
   toolkit must never manage under `excluded:`.
2. Run `./install.sh equivalence --live ~/.claude` until it reports 0 unexplained differences.
3. Only then run `./install.sh install` (it backs up everything it replaces; `uninstall` reverts it).

## What is not in the toolkit, and why

- **One machine's routines and app tasks** (their prompts and schedules) and its own browser launcher: personal by
  nature. The `routines` module ships the engine that runs routines, with no routine in it.
- Pieces that still carry machine values (deploy gates, a desktop engine guard): listed one by one, with what each needs to enter, in
  `openspec/changes/archive/2026-12-02-global-claude-toolkit/evidence/core-scope.md`.
- **Third-party skills** are never redistributed; install them from their own source.

## Contents

| Path | Description |
|------|-------------|
| `install.sh`, `scripts/toolkit/` | Installer (Python package) and its tests (`scripts/toolkit/tests/`). |
| `global/` | Modules, the files they install, per-piece config defaults, hook fragments and contracts. |
| `examples/override/` | An example override to start from: the default modules, every opt-in behaviour off. |
| `examples/override-full/` | An example override with every module and option on, and `try.sh`, which tries it all from zero in a throwaway `HOME`. |
| `.claude/commands/`, `.claude/skills/` | The OpenSpec catalog for Claude Code (installed by the `openspec` module). Rule content is folded into each skill's `SKILL.md`. |
| `.claude/scripts/openspec-list.sh` | List active OpenSpec changes (Markdown + HTML). |
| `.cursor/commands/`, `.cursor/skills/`, `.cursor/rules/` | The same catalog as a Cursor package (secondary target), kept in parity, exported per project. |
| `docs/openspec/` | Index, master prompts, GAPS + RUN-LOOP templates, operator notes. |
| `scripts/` | Repo tooling, never installed: catalog validator, privacy check, the refresh of a project's copy of the catalog, their tests and declared exceptions. |
| `openspec/` | The toolkit's own OpenSpec changes (e.g. `openspec/changes/archive/2026-12-02-global-claude-toolkit/`). It ships no product `openspec/` tree for consuming applications. |

## Use the catalog in one project only (Cursor or Claude Code)

**Claude Code:** the global install already makes the catalog available in every project. To vendor it
into one repository instead, copy `.claude/commands/`, `.claude/skills/` and `docs/openspec/` (or use
`/exporta-spec`) and add a project-stack note to that project's `CLAUDE.md`.

**Cursor:** copy `.cursor/commands/`, `.cursor/skills/`, `.cursor/rules/` and `docs/openspec/` into the
target repo (or use `/exporta-spec`), and add a project-stack rule there (e.g.
`.cursor/rules/01-project-stack-quality-gate.mdc`).

**Keeping those copies up to date:** a copy ages. From this repository, `python3 -m scripts.catalog_copies list` says
which repositories next to it hold one and how old it is; `plan --target DIR` says what would change and
`apply --target DIR` updates it. Only files that are an earlier version of the toolkit are replaced: what the project
adapted stays, nothing is deleted and nothing is committed. `/exporta-spec` follows these same steps.

In both cases install the [OpenSpec CLI](https://github.com/Fission-AI/OpenSpec) and keep `openspec/`
in the application repo.

## Recommended flow (including gap analysis)

**Manual (step by step):**

```
/prepara-tarea  →  EXPLORE / PROPOSE / HYDRATE / VERIFY
/gaps-spec      →  GAPS.md (honest multiagent loop, ≤5 iter)
/mejora-tarea   →  hydrate FACT gaps + READY TO APPLY
/aplica-tarea   →  implement tasks
/archiva-tarea  →  archive change
```

**Pipeline (unattended, sequential):**

```
/repasa-spec <slug>  →  gaps → mejora-tarea → aplica-tarea → gaps
```

Runs phases **one after another** (never in parallel) for an existing change under `openspec/changes/<slug>/`. Requires the change slug — e.g. `/repasa-spec background-permission`. Also triggered by natural language (`repasa la spec`, `full openspec pipeline`, …). See `.cursor/commands/repasa-spec.md` (Cursor) / `.claude/commands/repasa-spec.md` (Claude Code).

`/gaps-spec` also accepts natural language (`analiza gaps`, `casuísticas faltantes`, `huecos en la spec`, …).

**Top layer (unattended, idea → deploy):**

```
/run-spec <slug>
<descripción de la feature>
```

`/run-spec` is the layer **above** `/repasa-spec`. From a plain description it runs, in order: `/prepara-tarea` → `/repasa-spec` → a **gap-closure loop** → an independent **confirm review** → feature tests (`/ejecuta-tests-reporte`) → the project's **regression** suite → **publish** (commit + push of the current branch) → a **deploy to pre-production** with the project's documented command, asking nothing. Phases are delegated to fresh-context subagents; the orchestrator only keeps a state table.

| Item | Detail |
|------|--------|
| Flags | `--no-deploy` (skip the deploy; the branch is still published) · `--max-iter N` (gap-closure budget, 1–5, default 3) |
| Gate | Read from disk: `Gaps pending (mejora + apply): 0` in `GAPS.md` **and** no unchecked `tasks.md` item — an agent's claim never decides it |
| `[prod-verify]` | Literal token on a task line that can only be verified in production: never blocks the gate, never auto-checked, always listed in the final report |
| State | `openspec/changes/<slug>/RUN-LOOP.md` — written after every phase, so the loop resumes after a compaction, a new session or a `/loop` tick |
| Paced mode | `/loop /run-spec <slug>` runs one phase per tick (`ScheduleWakeup` in Claude Code, monitored-shell sentinel in Cursor) |
| Git | One authorized mutation: commit + `git push -u origin <current-branch>`. Never a merge, rebase, tag, force-push or another branch, and nothing at all on the production branch |
| Deploy (pre-production) | **No dialog.** A project's "deploy to production" is, by the developer's standing order (the developer's global rules or the project's docs, never this toolkit), a deploy to pre-production, and that order is the approval. In a supervised project, whoever carries the mission of the change deploys it. Another session's change, an excluded project, a project no standing order covers, or `--no-deploy` ends at `READY TO DEPLOY` |
| Verdict | Last line, always: `Run-spec verdict: DEPLOYED (pre-production) \| READY TO DEPLOY \| BLOCKED (<reason>) \| NO PROGRESS` |

When it deploys, the deploy is **delegated** to the consuming project's `/deploy` command with its own safeguards (backup, dry run, verification from outside). A project without a deploy command ends at `READY TO DEPLOY (no deploy command)`, and a failed deploy is reverted and ends at `BLOCKED (deploy failed, reverted)` — the loop never improvises an FTP sync, an SSH release or a CI dispatch. See `.cursor/commands/run-spec.md` (Cursor) / `.claude/commands/run-spec.md` (Claude Code).

## Validate the catalog

`scripts/validate-toolkit.py` checks the catalog rules that used to be kept by hand, and the `full` cloud suite runs it with the rest of the tests (see «How the suites run» below). It needs Python 3 and PyYAML (`pip install pyyaml`). Nothing in `scripts/` is exported to consumer projects.

```bash
python3 -m unittest scripts/test_validate_toolkit.py
python3 scripts/validate-toolkit.py
```

Each finding is one line — `ERROR` or `WARN`, the file, `[rule]` and a message — and the run ends with a summary line. Any `ERROR` makes it exit `1`; warnings never change the exit code.

| Rule | What it checks |
|------|----------------|
| `command-parity`, `skill-parity` | The same commands and skills exist in `.cursor/` and `.claude/`, except declared asymmetries |
| `description-parity` | A command or skill present in both trees has the same `description`, except declared divergences |
| `frontmatter`, `keys` | Frontmatter parses as YAML and has the required keys, and only the allowed ones, for its file kind |
| `name`, `skill-folder` | Skill `name` equals its folder; names are kebab-case; every folder under `skills/` has a `SKILL.md` or is a declared group |
| `readme-coverage` | Each `skills/README.md` names every skill folder of its tree (as `` `name` ``, `name/` or a link) |
| `trigger-clause`, `description-length`, `collision` | The routing contract below, for model-invocable skills |
| `alias` | A `Deprecated alias of <skill>` is not model-invocable, names an existing skill and stays a short pointer (≤ 15 lines) |
| `exceptions` | Every declared exception has a reason and still matches something |
| `catalog-agnostic` | Nothing of one project in the catalog (`.claude/`, `.cursor/`, `docs/openspec/`): no container document root, `apps/<name>/` path, scoped package workspace, fixed local port, local development hostname, fixed stack line, framework binary, container exec command or path under a home directory, and no citation of a rule, skill or script the catalog does not ship. Patterns and exceptions are data in `scripts/agnostic-patterns.yaml`; what a project needs goes in its own `toolkit-override/openspec.md` (see [Project override](#project-override)) |
| `inline-code` | Outside a fenced block, no line of a Markdown file of the catalog has an odd number of backticks: a `code` span left open is a reference cut off in the middle |
| `scheduled-task-approval` | No scheduled task of `global/scheduled-tasks/` names a tool that asks the developer for approval in a session started by a schedule (the app asks even in bypass mode, so the task would wait for him), except as an item of a forbidden block: the exact line `Prohibido en esta tarea (piden permiso al desarrollador en una sesión programada):` followed by one `- <tool>` per line, up to a blank line. Any other mention fails, a prohibition written in prose included: the check is structural, not a reading of the wording. A name is searched without markdown backslashes, ignoring case, long (`mcp__<server>__<tool>`) or short, reading any dash as `_`, dropping zero-width characters and reading full-width letters as the letters, so `set\_remote\_control`, `SET_REMOTE_CONTROL`, `set-remote-control`, `setRemoteControl` and `_set_remote_control_` count as the name (a name inside a longer identifier, such as `start_session_x`, does not); inside the block only the exact form of the list is an item. The limit of the method: it sees names, so an order that describes a tool without naming it gets through (the text a task follows is checked at its source, as `account-switch brief --scheduled` does). The tools and why each is there are data in `scripts/approval-tools.yaml` |
| `inner-frontmatter`, `homonym-rule` (`WARN`) | A stale second frontmatter block at the top of a skill body; a Cursor rule whose description differs from its homonym skill |

**Declaring an intentional asymmetry.** Add an entry with a `reason` to `scripts/catalog-exceptions.yaml`, under `claude_only_skills`, `cursor_only_skills`, `claude_only_commands`, `cursor_only_commands`, `description_divergence` (with `kind: command` or `kind: skill`) or `skill_groups`. Remove it in the same change that removes its cause: an entry that matches nothing is an error.

**Routing contract.** A skill without `disable-model-invocation: true` is picked by its description, so the description must:

- say what the skill does and when to use it, with a trigger clause: `Use when`, `Use on`, `Auto-invoke on` or `Triggers on`;
- take its trigger phrases, Spanish ones included, from text already in the repo: this README, the skills READMEs, the command files, `CLAUDE.md` or the skill body;
- not list the skill's steps in order, and not name commands, files or behaviour the skill does not contain;
- stay within 1024 characters and below 0.50 TF-IDF cosine against every other model-invocable skill of its tree (0.30 or more is a warning: justify it or reword).

The validator checks the clause, the length and the collisions; the other points are checked in review.

**Retiring a duplicate skill.** Turn it into a deprecated alias instead of deleting it: keep the folder and `name`, set `disable-model-invocation: true`, start the description with `Deprecated alias of <canonical>`, and leave a body of a few lines that points to the canonical skill. Do the same with its homonym Cursor rule. The exporter cannot delete files, so a pointer is what brings consumer copies back in line.

**Changing the validator.** A new or changed rule ships with at least one passing and one failing case in `scripts/test_validate_toolkit.py`; a rule without a failing-case test is incomplete. The collision thresholds are named constants whose rationale is in the design of the OpenSpec change `toolkit-catalog-validation` (Decision 4). Changing them is a reviewed decision, never a way to turn CI green.


**The global tree.** When `global/` exists the validator also checks it:

| Rule | What it checks |
|------|----------------|
| `global-manifest` | Every module manifest parses; its sources, hook fragments, dependencies and config pieces exist |
| `global-orphan` | Every file in `global/` is installed by exactly one manifest entry; every fragment and config piece is used |
| `global-hooks` | A hook fragment only runs pieces its module (or a dependency) installs |
| `global-contract` | Every installed hook has a contract with probes, and every contract a piece |
| `global-citation` | A piece only cites `~/.claude/{rules,scripts,hooks,skills}/…` that its module closure installs |
| `global-skill` | A skill in `global/` follows the routing contract and does not duplicate or collide with the catalog |

The installer, contract, drift and equivalence tests run in throwaway `HOME`s:

```bash
python3 -m unittest discover -s scripts/toolkit/tests -t .
```

**How the suites run.** This repository has no CI workflow of its own. The suites run in Claude Code cloud sessions, started with `cloud-tests` from the toolkit's `heavy-jobs` module, and the recipe lives in `.claude/cloud-tests.json`:

| Suite | What it does |
|-------|--------------|
| `full` | `scripts/cloud/full-suite.sh`: the validator and its tests, the privacy check and its tests, the behaviour-contract check and its tests, the `discover -s scripts/toolkit/tests -t .` suite above, and `bash examples/override-full/try.sh`. Every step runs even when an earlier one failed, and the last line sums up tests, failures and errors. The `discover` step runs each test file in its own process, several at a time and the longest first (`scripts/cloud/suite_shards.py`; `FULL_SUITE_SHARDS=1` runs `discover` in series), next to the try-out, and fails when they ran another number of tests than `discover` finds. The contract tests are part of it, so the contracts step reads how they ended there and is red for one that was skipped or did not run |
| `affected` | Generated per change by `cloud-tests request --affected`: `scripts/cloud/setup.sh`, then the selected test files with `scripts/cloud/suite_shards.py` (each file in its own process, three at a time, since this also runs on the machine of whoever asks; red if a test of those files did not end), the selected contract probes (`scripts/cloud/contract-probes.py`, which installs the toolkit into a throwaway `HOME` and probes only the named pieces) or `try.sh`, and the validator and privacy check with their tests. Every step runs; the run fails if any failed. Its green covers those tests only |
| `stress` | `scripts/stress-selftest.sh 6 4`: the `supervisor-lock` self-test, several copies at once next to busy loops. It refuses to run outside a cloud session, so it never runs on a laptop |
| `android-probe`, `network-probe` | Measurements of what a cloud session can build and reach (`scripts/cloud/README.md`). Not gates |
| `places-load` | `scripts/cloud/places-load.py`: with how many jobs at once the work ends first. Not a gate |
| `repeat-slot-release` | `scripts/cloud/repeat-test.py`: one test file of `heavy-job` 20 times with five others beside it, to show that a race is gone. Not a gate |
| `disk-probe` | `scripts/cloud/disk-probe.py`: what the fallback runner's disk watchdog relies on in a cloud session, then its `RunDiskBoundTests`. Not a gate |

By default only the tests a change reaches run. The recipe's `affected` section maps each file to its tests and probes: a piece in `global/scripts/` or `global/hooks/` to `test_<piece>*.py` and `scripts/cloud/contract-probes.py <piece>`, a contract or config piece to its piece, a library to the pieces that load it, plus any test file that names the file. The validator and the privacy check always run. A changed test file runs itself, with the test files that import it. A change to shared infrastructure (`install.sh`, `scripts/toolkit/*.py`, the shared support of the tests, the cloud recipe and scripts…), to a file nothing is mapped to, or one that reaches more than `max_tests` test files (half of them) escalates to `full`, and says why. A module manifest runs the installer tests and the piece tests that read the modules; a subpackage of `supervisor-lock` (`bounded`, `inventory`, `recovery`) runs its own tests and the ones that cross the package, and its shared core runs both families of tests of the package. When several changes of the same while need the full suite, it is asked once, on the tip of their union, and no change waits for it: each one integrates on the green of its own tests.

```bash
~/.claude/scripts/cloud-tests affected                                      # what this branch's change would run, and why
~/.claude/scripts/cloud-tests request --affected --ref <pushed branch>      # queue only those tests; it prints a run id
~/.claude/scripts/cloud-tests request --suite full --why "<reason>" --ref <pushed branch>   # the full suite, with a reason
~/.claude/scripts/cloud-tests wait <run>                                    # wait for the result (run it in the background)
~/.claude/scripts/cloud-tests result <run>                                  # the stored result, to cite it
```

`request` first runs the recipe's `preflight` (the validator and the privacy check, a few seconds) in the checkout that asks, and queues the run only when they pass. The cloud session checks out the exact pushed commit, runs `scripts/cloud/setup.sh` (installs `socat`, `sqlite3`, `zstd`, `bubblewrap` and PyYAML only when missing) and then the suite. The same code and command are never run twice: a finished run is reused and one in flight is waited for. The cloud runs up to `runners_max` (3) suites of a project at once, each in its own session; a suite whose recipe declares `here` starts on the machine that asks when the cloud would leave it in the queue and `heavy-job` has room for it now (`request` answers `HERE`; `--cloud` asks for a cloud result only). Only the validator and the privacy check are meant to run on a laptop; the `discover` suite and `try.sh` are heavy, and a cloud result for the same tree already stands for them.

The runner publishes each result as `runs/<run>.json` on the branch `cloud-tests-results`, and that branch is public. Results are redacted before they are published: email addresses become `<email>`, public IP addresses `<ip>` and home paths `~/` (a home directory inside another path keeps its surroundings: `/tmp/x/home/<user>/y`); any other dotted quad the repository's privacy scanner flags (reserved, out of range) becomes `<ip>` too. The runner's kit does it (`cloud_tests_kit.py redact`), and `cloud-tests` redacts again what it reads back, older files included.

### Behaviour contracts: what worked keeps working

`scripts/toolkit/behaviors/<contract>.yaml` lists what a piece promised, one line each, with the tests that prove it.
Today it holds the account switch (`accounts`: session sync, project order, resume after a switch, the pause brake,
the message gate) and the guarantee itself (`behavior-contracts`).

`python3 -m scripts.toolkit.behavior_check check --base origin/main` fails in these cases:

- a behaviour has no test, or a named test is missing, skipped or an expected failure;
- compared with the merge-base, a behaviour disappeared, lost a test, or had its assertions removed wholesale;
- compared with the merge-base, any test of the suite (`scripts/test_validate_toolkit.py`, `scripts/test_privacy_check.py`
  and `scripts/toolkit/tests`) is gone, newly skipped or has lost its assertions. This ratchet needs no registry entry.
  A test that only moved to another file is a warning.

The gates:

- Every affected cloud run runs that check, then every test of the contracts the change touches. A skipped test
  counts as a failure there.
- The full suite runs both.
- `./install.sh install` refuses with exit code 5 before writing anything, also when a suite test of the last install is gone,
  skipped or hollowed.

Only the developer can waive a removal, by approving the exact waiver in a session where he has just written. How to
add a behaviour, how each gate fails and how to waive one: [`scripts/toolkit/behaviors/README.md`](scripts/toolkit/behaviors/README.md).

Licensed under [MIT](LICENSE).

## Origin

Extracted and generalized from production OpenSpec usage across multiple stacks (2025–2026). Gap-analysis
workflow added 2026-07; global install, override layer and privacy guard added 2026-11.
