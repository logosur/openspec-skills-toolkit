# Design — app-survives-memory-pressure

Marks: **FACT** (read or run on the reference machine, read-only), **INFERENCE** (follows from facts, not observed),
**HYPOTHESIS** (to be proven; a task says how). Figures of the reference machine are given as shares, never as sizes,
and no machine, project, pid or account is named: the toolkit names none.

## Facts

- **F1 — where the sessions live (FACT).** Each session is a CLI process started by the app's main process through a
  small per-session wrapper. The wrapper, the CLI, its MCP servers and everything the CLI starts without detaching
  live in the app's main scope, `app.slice/app-<desktop id>-<pid>.scope` under the user's service cgroup. On the
  reference machine, at a quiet moment, that scope held about half of the RAM and some eighty processes for ten
  sessions.
- **F2 — containers are outside (FACT).** With the native Docker engine a container's processes run in
  `system.slice/docker-<id>.scope`. The user-level oomd monitor watches `user@<uid>.service` and only picks among its
  descendants (memory-guard, facts), so a container can never be its victim, while its memory raises the pressure that
  monitor measures.
- **F3 — what oomd saw at both kills (FACT, system journal).** Each kill logs «Considered N cgroups for killing, top
  candidates were: …» and «Killed <path> due to memory pressure for <user service> being X% > 50.00% for > 20s with
  reclaim activity». Both times N was above seventy and the first candidate, the one killed, was the app's main scope,
  with the highest pressure and by far the largest usage. The other top candidates were browsers (one of them started
  by a session's browsing tool, in its own scope), the mail client, an editor, the desktop shell
  (`session.slice/org.gnome.Shell@*.service`), a terminal scope, a toolkit service, the launcher scope left by a
  previous relaunch and an old app scope. No `heavy-job` scope or unit was among the top ten.
- **F4 — the preference was not in effect (INFERENCE from F3).** systemd-oomd selects a cgroup marked `avoid` only
  when no other viable candidate exists (`systemd.resource-control`, memory-guard facts). The app was picked first
  among more than seventy, so `avoid` was not effective on it at those moments. Whether it was not applied (memory-guard
  applies it only while a job holds a slot) or not honoured is unknown; `heavy-job` history shows jobs admitted and
  ended in the half hour before the first kill, and whether one held a slot at that second is not established.
- **F5 — the globs miss part of the app (FACT).** After a relaunch by `app-relaunch` the app moves its main process
  into `app-<desktop id>-<pid>.scope`, and its helper processes (zygote, GPU, renderers) stay in the launcher's scope,
  `app-relaunch-<desktop id>-<epoch>.scope`: about a tenth of the app's memory on the reference machine, and a separate
  oomd candidate at the second kill. A launch from the dock produced `app-gnome-<another desktop id>-<pid>.scope`. An
  old `app-<desktop id>-<old pid>.scope` survived a restart holding processes of the previous instance (at the first
  kill, a candidate as large as a browser; today a single browsing-tool MCP process). None of these matches the
  default `app_scope_globs` / `oom_avoid_globs` except the old main scope.
- **F6 — the kill is in the user journal (FACT).** The user manager logs `<unit>: systemd-oomd killed <N|some>
  process(es) in this unit.` followed by `<unit>: Consumed … memory peak …`. The wording of the count changed between
  the two kills; `systemd-oomd killed` and the unit name are stable. The candidate list (F3) is in the system journal,
  readable only to members of a log-reading group.
- **F7 — a wake costs memory later than it is admitted (INFERENCE).** Waking a session with no live process starts the
  wrapper, the CLI and its MCP servers; on the reference machine the MCP servers spent several seconds of CPU each at
  start after an account switch, and the sessions grew for minutes. A memory reading taken right after a wake does not
  yet see it, and right after an oomd kill memory looks free. A bare `--need` check per wake therefore lets a burst
  through.
- **F8 — each waker paces itself, none paces the total (FACT, code).** `account-switch` paces the Remote Control
  notices (`remote`: per pass, per minutes, `heavy-job memory --need`) and, on small plans only, the resume waves
  (`resume_admission`, by plan and 5-hour usage; on any other plan every row is admitted at once). `supervisor-lock
  revive` has a memory gate and a per-pass cap (no cap by default). `supervisor-lock rc` asks `need × wakes` per pass.
  The end of a fallback episode has no admission: each supervisor's watcher emits `FALLBACK_END` on the same poll
  after the shared state flips (also when a project leaves an episode through its override), and the supervision skill
  tells each supervisor to wake the sessions the gate held (`modo-reserva.md`, «Salir», step 3). On the first kill
  day an account switch and an episode end came within the same hour.
- **F9 — a hold at the receiver saves tokens, not memory (FACT, code).** `fallback-gate` acts on `UserPromptSubmit`:
  by then the woken session's CLI and MCP servers already run. Memory admission has to sit at the sender, before the
  message is sent. Deliveries the app makes by itself (a task notification, a session the developer opens, the app's
  own restore at start) cannot be gated before their process starts: a limit, not a requirement.
- **F10 — the message gate sees cold targets (FACT, code).** `cross-project-message-gate` runs on `PreToolUse` of
  `send_message`/`SendMessage` and already resolves the recipient through the CLI session registry, marking a row
  alive when its pid exists (`registry()`).
- **F11 — the app moves processes between scopes (FACT, app-relaunch D5).** About a second after start the app moves
  its own main process into a scope of its own; the user manager therefore accepts a transient scope that adopts live
  pids of the user. **HYPOTHESIS H1:** a scope can adopt a running session's wrapper, CLI and MCP servers
  (`StartTransientUnit` with `PIDs` on the user manager, the call the desktop uses for launched apps), the app keeps
  driving the moved session (its pipes do not depend on the cgroup), and the app does not move them back. Settled by
  task 0.1.
- **F12 — an orphan survives its app (FACT, F5).** A browsing-tool MCP process of an earlier app instance is still
  alive in that instance's old scope. **HYPOTHESIS H2:** when the app's main process dies, a session CLI moved out of
  the app scope does not always exit by itself. Settled by task 0.2 (synthetic) and observed at the next real death.
- **F13 — the causes of the app kills in the first week (task 13.4; system journal, user journal and samples).**
  `heavy-job samples --hours 168`, read on 2026-12-29, shows 19 oomd kills: 5 of kind `app` (one on 12-22, two on
  12-24, two on 12-25, none later), 9 browser or other, 3 session and 2 job. **FACT:** all five app kills were for more
  than 50 % memory pressure on the user service for over 20 s (53 % to 90 %), with 66 to 69 candidates and the app's
  scope listed first.
  - **12-22 kill: before the options were on (INFERENCE).** The first per-session scope was started almost three hours
    later, seconds after the last write of the machine's configuration file, and the app's return after this kill ran
    neither of the two steps `app-relaunch` runs when the options are on. So the app's scope still held the main process
    and the sessions (F1).
  - **The four kills of 12-24 and 12-25: the user bus was broken (FACT).** On 12-24 at 12:27 an agent started
    `heavy-job` with `bash`; the shell ran the backquoted words of its help text, one of which started a second
    `systemd --user` over the same runtime directory. From then `systemctl --user` answered «Unit … not found» for the
    app's scopes, and from 15:06 until the reboot on 12-25 every logged `set-property` answered «Failed to connect to
    bus: Connection refused», after each relaunch too; `session-scope --reap` failed there as well. The user journal
    shows no per-session scope started from 12:11 on 12-24 until the reboot. **INFERENCE:** so the sessions stayed in
    the app's scope; with more than eight session processes its median share of RAM was 33 % once the bus was dead,
    against 13 % before the fault and 14 % after the reboot.
  - **Why the app was the victim (INFERENCE).** It heads a list ordered by size, which is not where a cgroup with an
    effective `avoid` sorts (F4), and it held the sessions. With the options on and the bus healthy (before the fault
    and after the reboot) no kill of kind `app` was recorded, while other kinds were.
  - The trigger is closed: Python scripts of the toolkit now re-execute themselves with Python when a shell starts them
    (`66c0573f`, `ec3d6dc7`, 2026-12-24).
- **F14 — one of the five deaths was recorded as unknown (FACT, `app-relaunch` trail).** On 12-25 `app-relaunch` wrote
  `GONE unknown` in the same second the user manager logged «systemd-oomd killed … process(es)» for the app's scope. It
  reads the journal once, when it first finds the app gone (**INFERENCE:** it read just before the line was there), so
  that kill was neither recorded as `KILLED` nor notified. Not fixed here.

## D1 — The app's cgroups, by process (`app_cgroups()`)

- `heavy-job` gains `app_cgroups(root)`: every leaf cgroup under the user's service cgroup that holds a process of this
  uid whose `exe` (without ` (deleted)`) or `argv[0]` base name is in `app_process_names` (default `["claude-desktop"]`,
  the same rule as `app-relaunch` D2; `/proc` and the cgroup root are parameters for tests), united with the glob
  matches. The live main is the newest named process without `--type=`. Each entry carries `role`:
  - `main`: it holds the live main;
  - `helpers`: it holds a live process: a descendant of the live main, a named process started after it, or any process
    that started at or after it;
  - `leftover`: it holds processes and none of them is live. A cgroup found **by process** (it holds a named process) is
    a leftover whenever it has no live process, also when the app is not running. A cgroup that **only a glob matches**
    is a leftover whatever its processes are called (`browse serve`, `chrome_crashpad_handler`: nothing is added to
    `app_process_names` for them) when it is readable, has no live process and the live main sits in another cgroup;
  - a cgroup that only a glob matches and that holds no readable process stays `main` (counted, protected): nothing
    proves it is not the app's, and it is the reading before this change. The same when no live main exists to compare
    with (the app is not running and nothing is named in it).
- `app_scope_usage()` (samples, `admission_app_scope_max_pct`) sums `main` and `helpers`; `leftover` is reported apart
  (`status`, `samples`) with its size and the processes it holds, and `heavy-job scan` lists the processes of a
  leftover cgroup as «resto de una instancia anterior» with their pids and their cgroup, **without a kill line**: a
  process there can be a server another session still uses (a browsing server, say), and nothing can yet tell that no
  one does. The line says so and that it is not stopped on its own. The one case that could be offered a kill, a session
  process whose app main died, has no detector until the session scopes exist (D2, task 2.3), so the item carries
  `stoppable: false` for now.
- `oom-avoid status` lists any app process found in a cgroup the globs miss, so a wrong glob is visible.
- Cost: one `/proc` scan per call; `status` and `sample` already scan `/proc`.

## D2 — Each session in a scope of its own (`session_scopes`, off)

- New hook `global/hooks/session-scope` (module `heavy-jobs`), `SessionStart` with matcher `startup|resume|clear|compact`.
  It prints nothing on stdout (it adds no tokens), never blocks, and exits 0 whatever happens; it calls
  `heavy-job session-scope --pid <hook's parent> --session <id>` with a 5 s timeout.
- `session-scope` walks up from the given pid to the session CLI (`session_process_names`, default `["claude"]`); if its
  parent is a per-session wrapper (a direct child of the app's main process that is not the app binary), the wrapper
  is included. It collects the CLI's live descendants.
- Already in a `claude-session-*.scope`: nothing to do (idempotent: `resume`, `clear` and `compact` fire again). The CLI
  not under an app cgroup (a terminal session, the cloud, another tool): nothing to do.
- Otherwise it asks the user manager for a transient scope `claude-session-<first 12 of the id>-<epoch>.scope` in
  `app.slice`, adopting those pids, with `MemoryHigh` only when D4 sets one. Call: `busctl --user call
  org.freedesktop.systemd1 /org/freedesktop/systemd1 org.freedesktop.systemd1.Manager StartTransientUnit …` (the binary
  is `$HEAVY_JOB_BUSCTL`; tests use a fake). Processes started later inherit the scope.
- **The exact argv (FACT, run in task 0.3, `evidence/feasibility.md`):**

  ```
  $HEAVY_JOB_BUSCTL --user call org.freedesktop.systemd1 /org/freedesktop/systemd1 org.freedesktop.systemd1.Manager \
    StartTransientUnit 'ssa(sv)a(sa(sv))' <unit>.scope fail <N> \
    PIDs au <n> <pid>… Description s <text> Slice s app.slice [MemoryHigh t <bytes>] CollectMode s inactive-or-failed 0
  ```

  `<N>` is the number of properties (4, or 5 with `MemoryHigh`); the final `0` is the empty `aux` array. Mode `fail`, so
  a second call with the same name is an error, not a replacement. The reply is a job path; **the processes arrive in the
  new cgroup a moment after the reply** (read at once they still showed the old one, about a second later the new one),
  so a check polls for about two seconds. A pid that does not exist makes the whole call fail with exit 1 and creates
  nothing. Only the pids listed move (not their parents). Stopping the unit by its exact name kills what is inside and
  removes the unit.
- It records `{unit, session, cli_pid, cli_start, app_main_pid, app_main_start, created, memory_high, pids}` in
  `$HEAVY_JOB_DIR/session-scopes.json` (under its lock) and one log line; a failure is one log line and the session
  stays where it was (fail open). A second call before the move shows in `/proc` finds the record (same CLI pid and
  start time) and does nothing. A pid that vanished between the read and the call makes the call fail whole. Several
  `SessionStart` hooks come and go at that very moment, so the list is checked (pid and start time) right before each
  call, and the call is repeated with what is left, up to four times and always inside the four seconds of the whole
  move, only while a listed process vanished; a refusal with every process alive is final.
- **Whose app it is:** `app_main_pid` is the topmost live ancestor of the CLI that is the app's main process, never «the
  newest main process of the app» (the D1 rule, good enough for a measurement). A second launch (a link, the dock) is a
  newer main process for the second it lives; recorded as the app, its exit would make D3 stop a live session. Found in
  review, before the option was ever on.
- **Known limit:** when the user manager accepts the call but answers after the time limit, the scope exists and has no
  record: the session works, but `--list` does not show it and `--reap` never stops it. A child that a process forks
  between the reading and the move also stays in the app's scope; what starts after the move inherits the new one.
- **As built (task 2.1):** the wrapper is included only when it is the single process between the CLI and the app's main
  process (a deeper nest moves the CLI and its descendants only); the hook's own chain (the process that called, its
  shell) is never in the list, because it is short-lived and one missing pid fails the call; only processes that live in
  the app's `main` or `helpers` cgroups move, and the app's own processes never do.
- **Observed on 2026-12-21 (`evidence/feasibility.md`, 0.1):** archiving a moved session in the app ended all its
  processes and the scope disappeared by itself (`CollectMode=inactive-or-failed`): the app's own clean-up works with a
  moved session. Not observed: closing a session and the death of the app.
- `heavy-job session-scope --list [--json]` shows each recorded scope: alive, its session, its size, its pressure.
- Why a hook and not the app: the toolkit cannot change how the app spawns sessions; the hook runs inside each session
  at start, knows its own ancestry and costs one short process.
- Rejected, **B1 — per-command scopes** (a `PreToolUse` rewrite that wraps heavy Bash commands in `systemd-run --scope`):
  it covers only commands the classifier recognises, not the MCP servers (a large part of a session's memory) nor the
  CLI itself, and it rewrites what the session asked to run. Per-session scopes cover all of it with one move.

## D3 — No session scope outlives its app instance

- On the first tick that sees the app missing (`app-relaunch`, `MISSING`) and on every `heavy-job sample`, each
  recorded session scope whose `app_main_pid` is no longer the live app's main process (dead, or another instance) is
  stopped with `systemctl --user stop <exact unit>`; only units this piece recorded, never by pattern
  (`matar-procesos-solo-propios`). A scope whose CLI is gone is forgotten.
- **As built (task 2.3):** "the live app" is decided by the recorded main process (pid and start time): the record is
  stopped when that process is gone, and kept while it lives, whatever the app is called by then. A unit the user manager
  no longer knows (`systemctl stop` says «not loaded», exit 5: a session archived in the app empties and removes its
  scope by itself) counts as already stopped and its record is forgotten without an error. A stop that fails otherwise
  keeps the record for the next pass and makes `--reap` exit 1; a failing reap never fails `sample`. An unreadable or
  empty `/proc` stops nothing, and a record with a unit name that is not `claude-session-….scope` is dropped without a
  call.
- **A stop kills a session, so two checks come before it:** the recorded main process is read again from its own `/proc`
  entry, and only a missing entry, a zombie or another start time means «gone» (an entry that exists and cannot be read,
  as happens when memory is short, counts as alive); and a CLI whose own ancestry still reaches a live app is never
  stopped: its record is corrected instead.
- **What stops with a scope:** everything the session started without a scope of its own, a server other sessions share
  included (F12: a browsing server outlived its app instance). Before this change such a server survived the app.
- INFERENCE: this also frees the memory an oomd kill of the app would leave behind in orphans (F12), which would
  otherwise count against the relaunch's memory check (`app-relaunch` D13) and the wakes after it.

## D4 — An optional memory ceiling per session (`session_memory_high`, null)

- A percentage of the RAM (string `"25%"`, as `cgroup.memory_high` of memory-guard) set as `MemoryHigh` on each new
  session scope. `MemoryHigh` throttles and reclaims, it never kills. null: no ceiling. Only a percentage is valid (a size such as
  `"4G"`, `infinity`, 0 and anything above 100 % keep the default and say so once on stderr): the code accepted sizes
  before task 2.1 and the spec says percentage.
- Effect: a session that grows fast (the second kill: one descendant of the app nearly doubled in seconds) swaps and
  slows before the whole user cgroup crosses oomd's limit. Cost: that session becomes slow; its pressure rises, so if
  oomd still acts, that session is the likeliest pick (INFERENCE: oomd picks by reclaim activity).
- Value: the owner's decision (open decision 2), from the `samples` series.

## D5 — Who dies instead: the permanent preference (`oom_avoid_mode`)

Options compared (what each costs and what dies in the app's place):

| Option | What it changes | What dies instead | Verdict |
|---|---|---|---|
| A. `avoid` always on the app scope, sessions inside | the app is picked last | the browsers, the mail client, the editor, terminals, toolkit services; the shell too unless also avoided. The pressure stays (the sessions and the containers cause it, F2), so oomd works down the list and still ends at the app | rejected alone: collateral without relief, and memory-guard D6 already said so |
| B1. per-command scopes | heavy Bash commands leave the app scope | the wrapped command | partial (D2) |
| B2. per-session scopes (D2) | one candidate per session | the session with most reclaim: its CLI, its MCP servers and what it started; its conversation stays on disk and the existing paths resume it | **recommended** (after task 0.1) |
| C. `MemoryHigh` per session (D4, needs B2) | a runaway session is throttled first | nothing by itself; that session slows | recommended with a value from the samples |
| D. root-level oomd settings (limit, duration, monitoring the system slice or the Docker service) | when and where oomd acts | depends | outside the toolkit: open decision 3 |

- New key `oom_avoid_mode`: `jobs` (default, today's behaviour: `avoid` only while a job holds a slot) or `app`.
- With `app`, every `heavy-job sample` pass and `app-relaunch` (right after it sees the app alive again, D9) apply
  `avoid` to the `main` and `helpers` cgroups of D1 and to the shell (`oom_avoid_globs` minus the app patterns), never
  to a session scope, a job scope or a `leftover` cgroup — **but only while no process named in
  `session_process_names` lives in a `main` or `helpers` cgroup.** While one does (session scopes off, or a session the
  hook could not move), the mode behaves as `jobs` and `oom-avoid status` says `modo app sin efecto: N sesiones dentro
  del scope de la app`.
- This supersedes memory-guard D6 only in mode `app`. D6's objection («with no job running, avoid moves the pick to
  the shell or a project service, because the memory is in the app») does not hold once the memory has left the app:
  the session scopes are viable candidates with real memory, and the shell is avoided too. In mode `jobs` D6 stands as
  written.
- `--json` of `oom-avoid status` gains `mode`, `effective_mode` and `blocked_by` (the sessions still inside).
- **As built (task 3.1):** `oom-avoid apply --app-only` is the same reconcile a `sample` pass runs, and only that: in mode
  `jobs` it prints that there is nothing to apply and exits 0; blocked it releases what mode `app` had set and says
  `modo app sin efecto` (singular `1 sesión`), exit 0; when the preference does not hold, or no unit matched, exit 1.
  It is valid only with `apply` (exit 2 otherwise) and takes `--dry-run`. Mode `app` applies only where the attribute is
  missing and records those units in `oom-avoid-app.json`: it releases only what it recorded (an attribute set by a job
  or by hand is never taken off by it), and not while a job that asked for avoid (`oom_avoid`) runs. A job's end
  (`oom_set none`) is followed by a re-apply of the mode, so the permanent preference survives it. In mode `jobs`
  without that marker a `sample` pass does no extra work (no `/proc` scan).
- Unproven and not provable here: that oomd, under real pressure, picks a session scope rather than a browser or
  another app. The samples (D10) record which units it kills once the owner turns the mode on.

## D6 — One budget for every cold wake (`heavy-job wake-admit`)

- A **cold wake** is a message or notice that makes a session with no live process start one (F7). All of them on this
  machine come from a few wakers (F8); the budget is one ledger they all ask.
- `heavy-job wake-admit --source <name> --target <session id>… [--json]`: for each target, `GRANT` or `WAIT <reason>`
  (`budget`, `memory`, `cooldown`), exit 0 when every target was granted, 75 otherwise.
- Ledger `$HEAVY_JOB_DIR/wakes.json` under `flock`: grants `{target, source, at}`, pruned past one day.
- Rules, in order, under the lock:
  1. a target granted less than `grant_valid_min` ago is `GRANT` again and spends nothing (a retry never counts twice);
  2. the window: at most `per_window` grants in the last `window_min` minutes; during `cooldown_min` after an oomd kill
     recorded by `app-relaunch` (D9) at most `cooldown_per_window`;
  3. memory: grants younger than `warmup_s` count as in flight; the new grant passes only if `heavy-job memory --need
     <need_pct × (in flight + 1)>` answers GO (the `rc` pattern, F7). UNKNOWN is never GO.
- Targets are granted in the order given (callers put supervisors first) until a rule stops them; the rest are `WAIT`.
- `heavy-job wakes [--json]`: the window, the grants in flight, the last refusals and their reasons.
- `wake_budget.enabled` false (the default): every target `GRANT` with reason `off`, nothing written; the callers then
  behave exactly as today. A caller that finds no `heavy-job` treats every target as granted, as today.
- **Sources are free text.** `--source` accepts any name; the callers of this change use `account-switch`,
  `fallback-end` (the watcher), `wake-next`, `revive`, `rc` and `manual` (a session asking for itself or for another,
  as the sender's gate tells it to). The name only labels the grant in the ledger and in `heavy-job wakes`; it never
  changes a verdict.
- **A budget that cannot answer fails open (supervisor client, `wake_budget.py`).** An answer that is not usable (an
  exit code other than 0 and 75, an error launching it, output that is not JSON, or JSON that does not say
  `enabled: true`) is treated as «the budget is not in use»: every target is granted. A `heavy-job` that is missing,
  too old to know `wake-admit` (it exits 2) or broken must not stop the wakes that today go out unasked, and a wake
  held back by a crash would be a session lost, which D7 forbids. A budget that is simply off answers
  `enabled: false` and is not an anomaly. What is left to see: every unusable answer appends one line to
  `wake-budget.log` in the supervisor's home («unusable (exit 3): 2 target(s) of revive granted unasked»), so a budget
  that silently stopped limiting is visible; a call that merely times out is a wait (`unknown`), not a grant.
- Why `heavy-job`: it already owns the memory reading, the samples and the admission of jobs; `account-switch`,
  `supervisor-lock` and the gate already call it optionally. The supervisor side reaches it through a new
  `lib/supervisor/wake_budget.py`; the existing `lib/supervisor/wakes.py` is the watcher's wake journal, unrelated.

## D7 — The callers

- **Account switch (`account-switch`).** `admit_resume` keeps the plan and quota rule of `account-switch-plan-admission`
  and adds, on every plan, the budget: the rows admitted by plan are submitted (supervisors first) to `wake-admit
  --source account-switch`; a row not granted keeps `resume_deferred` with `resume_why: "memoria"` (shown as «aplazada:
  memoria» in `mine`, `brief` and `audit`, which does not count it as a difference). `mine --wait S` (at most the
  `remote-next` bound) asks again until a row is granted or S passes. The claimant's steps say: run `mine` until no
  row is listed as pending or deferred, then the Remote Control loop, then `done`. While rows are deferred by memory,
  `mine` renews the claim of the claimant that runs it (it writes `claim_renewed_at`, never `claimed_at`: see the
  decision for tasks 5.1 and 5.2 below), and `cross-project-message-gate` accepts the resume text of a
  granted row inside the renewed window, always within `account_switch_ttl_s`. A claimant that leaves hands over as
  today (`release`, the revive task's rescue). `remote-next` asks the budget instead of its own memory check when the
  budget is on; its per-pass caps stay as an upper bound.
- **A switch claimed before the upgrade has no `admission`.** An event written by an older `account-switch` has no
  `admission` key. `mine` still admits its rows by memory, but only in memory for that call: it does not write
  `admission.memory` or `admission.memory_deferred` into the event (it is the old file's shape, and a second claimant
  could not trust a half-written block), so each `mine` asks the budget again from the plan. The sender's gate (D8) does
  not depend on those flags, so a cold row is still refused without a grant; only the receiver-side hold below does,
  and it does not apply to such an event. The window of this case is the few events that were open at the upgrade.
- **The claim window of a resume (FACT, read in task 0.5).** What the window is made of today:
  - the field is `claimed_at` of the switch event (`event.json`, `SWITCH_EVENT` in the gate), written once, together with
    `claimed_by`, by `claim()` in `account-switch`;
  - two checks read it with the same rule, `claim_problem()` in `account-switch` (`mine`, `done`, `release` and the other
    subcommands, through `holds_claim()`) and `account_switch_resume()` in `cross-project-message-gate` (the «[cambio de
    cuenta]» text): `0 <= now − claimed_at < CLAIM_WINDOW` (`account_switch_claim_window_s`, 1800 s in both). Both also
    require the event not to be `done` and younger than `account_switch_ttl_s` counted from `max(at, not_before)`
    (`event_expired()` in `account-switch`, the inline test in the gate), which is why renewing never goes past the
    switch's lifetime;
  - **`claimed_at` has other readers that must not move:** `live_claim()` and `claim()` (a claim younger than `CLAIM_TTL`,
    15 min, cannot be taken by another session), `audit_resumed()` (activity of every listed session «after the claim»,
    `since = claimed_at`), and the deadline of the Remote Control loop in `_remote_look()` (`min(remote_loop_at +
    loop, claimed_at + CLAIM_WINDOW)`).
  - **Decision for tasks 5.1 and 5.2:** the renewal does not rewrite `claimed_at`. `mine --wait` writes a new field,
    `claim_renewed_at`, under the lock `claim()` uses, and the two window checks (`claim_problem()`,
    `account_switch_resume()`) use `max(claimed_at, claim_renewed_at or 0)` as the start of the window. `live_claim()` and
    the `CLAIM_TTL` test in `claim()` use the same maximum, because a renewal is the proof that the claimant is alive;
    without it the rescue task could take over a claimant that is still sending waves. `audit_resumed()` and the Remote
    Control deadline keep reading `claimed_at`: rewriting it would make the audit look only at activity after the last
    renewal and report the first waves as not resumed.
- **The receiver-side hold of a switch.** `fallback-gate` already holds, during `resume_admission.cold_start_min` after
  a switch to a small plan, the «stopped» task notifications of sessions that `account-switch` has not admitted yet
  (`cold_start_stopped_task_decision`, reading `admission.low_cap` and `admission.admitted` of the switch event). With
  the budget on, `account-switch` writes `admission.memory: true` in the event and the gate holds on every plan while
  that flag is set. It cannot stop the process the app already started (F9), but it stops the turn's work (agents,
  jobs, containers) until the session is admitted.
  **The hold's lifetime (task 5.5).** The hold is a `UserPromptSubmit` hook inside a session that already has its
  process. For the quota rule it ends `resume_admission.cold_start_min` minutes (15) after the switch, as before. For a
  row in `admission.memory_deferred` (with `admission.memory` set) it lasts until the budget grants the row (the next
  `mine` removes it from the list), the switch is `done`, or the switch is older than `account_switch_ttl_s` counted
  from `max(at, not_before)`. Without that, the stopped-task notice would open a turn (agents, jobs) in the live process
  after 15 minutes without a unit of the budget: not a cold start (the resume text that would wake a session without a
  process stays refused by the gate of D8 without a grant), but a turn with a cold cache that nothing counted. The hold
  still cannot stop the process the app already started (F9); it stops the turn's work.
- **End of a fallback episode (`supervisor-lock` watcher).** Before emitting `FALLBACK_END` for a project, the watcher
  asks `wake-admit --source fallback-end --target <supervisor session>` (the target is the lock's owner session, or the
  project's key when the lock has none); on `WAIT` it stays armed and asks again on its
  next poll (the supervisor's process is alive, but its turn starts checks, agents and jobs: one budget unit). The same
  path covers a project that leaves an episode through its override (F8).
- **The sessions an episode held.** New `supervisor-lock wake-next --project <dir> [--wait S] [--json]` (`--project` is
  an alias of the `--dir` every project-scoped subcommand takes; the budget source is `wake-next`), the
  `remote-next` pattern: `SEND <session> <text>` for the next held session of that project that the budget grants,
  `WAIT <reason>`, or `NONE`. `modo-reserva.md` step 3 and the `FALLBACK_END` row of `vigilancia.md` say to loop it
  until `NONE` instead of messaging the `held` list directly. A held session that already has a live process (it was
  woken by the developer) is skipped as settled.
- **Revival and Remote Control (`revival.py`, `rc.py`).** After the existing memory gate and cap, each planned target
  **that is cold** is submitted to `wake-admit --source revive|rc`; a target not granted is deferred exactly as
  `memory_gate.trim` does (entry restored, no attempt spent, a `DEFER` line), so a deferral never reaches GIVEUP or the
  developer. The budget is for cold wakes (D6): a notice to a session that has a process (a skill-reload or report
  notice to a live supervisor, an API-error retry of a session that kept its process) starts nothing, so it neither
  asks for a grant nor spends one, and cannot delay a session that is cold.
- **One definition of cold (`lib/supervisor/cold_wake.py`).** A session is warm when a CLI registry record names it by
  `sessionId` or `hostSessionId` and `census.process_alive` is true for that record (the pid exists and, when the record
  carries `procStart`, started at that time); everything else is cold. `revival.py`, `rc.py` and the gate of D8 use the
  same `alive()` test, so the three can never disagree about which sessions the budget covers.

- **The prompts of the two app tasks are not changed.** `account-switch-resume` and `reanimar-supervisoras` (under
  `global/scheduled-tasks/`) do not name the budget, and this change does not ask them to: the first runs `account-switch
  brief` and `mine` and does what `mine` prints (including «vuelve a ejecutar `mine --wait 100`» while rows are deferred
  by memory), the second sends the `message` of each target `revive --json` names, which is already after the budget.
  Both therefore follow the waves without a new instruction. No task of this change edits them; a change to what they
  say is the owner's, since a scheduled task lives in the app (`rutinas-globales.md`).

## D8 — The gate at the sender (`cross-project-message-gate`)

- With the budget on, a `send_message`/`SendMessage` to a recipient that has no live process (F10) needs a grant for
  that recipient in the ledger younger than `grant_valid_min`. Without one the gate denies, naming the reason and the
  way to get a grant: `account-switch mine` for a resume, `supervisor-lock wake-next` for a held session, `heavy-job
  wake-admit --source manual --target <id>` otherwise.
- Cold means: `resolve()` finds the recipient as a local app session (a CLI registry row or an app session record)
  and no row of it has a live process (`cold_wake.alive()`, the definition shared with D7). A recipient that `resolve()` returns as «not a local peer» (a subagent continued
  with `SendMessage`, a teammate, a remote or cloud session) is never cold: the rule must not break subagent
  follow-ups.
- Not gated: a recipient with a live process (no cold start), a recipient that is not a local session, a turn the
  developer drives (the presence rule the gate already applies), and every message when the budget is off or
  `heavy-job` is absent.
- Order with the gate's other checks: the cold-wake check runs after the existing verdicts that allow or deny a message
  (cross-project, resume, revive, report markers), so it adds a reason to wait and never lets through what they deny.
- **How the rule enters the hook.** `_main()` runs the hook's existing decision (`_decide()`) with its standard output
  captured. Whatever that wrote (a deny, an ask) is passed on untouched, so the new rule is never reached when another
  check has spoken. Only when the decision wrote nothing (an allow) does the cold-wake rule look at the recipient.
- **A failure of the rule lets the message through.** Any exception in the rule (an unforeseen record shape, a failing
  lookup; an unreadable ledger is not one, it reads as empty and so as «no grant») allows the send and appends `cold-wake-error <exception name>` to `decisions.log`; a rule that only adds a
  reason to wait must never become a reason a session cannot talk. The decision log also records `deny-cold-wake`,
  `allow-cold-wake-granted` (a grant for any id of the session: local id, CLI id) and `allow-cold-wake-developer`.
- **A turn the developer drives is not gated.** The rule asks the supervisor ask gate's own presence test
  (`ask_gate.present_verdict` with its presence window: a message of his in that session recent enough, or a dialog he
  answered), so «he told this session to wake that one» goes out without a grant. When the transcript cannot be read,
  the presence is unknown and counts as away: the rule applies.
- **Test knobs.** `CROSS_PROJECT_GATE_HEAVY_JOB` (the heavy-job file whose presence and executable bit switch the rule
  on; default `~/.claude/scripts/heavy-job`) and `HEAVY_JOB_DIR` (the ledger's directory, as `heavy-job` itself reads
  it), next to the gate's existing `CROSS_PROJECT_GATE_*` paths and the ask gate's `ASK_GATE_*`.
- Limit (F9): deliveries the app makes by itself are not gated.

## D9 — The kill is recorded, told once and shown (`app-relaunch`)

- While the app is alive, `check` stores in its state the cgroups that hold the app's processes (`app_units`, from
  the `/proc/<pid>/cgroup` of the pids it already scans), refreshed with `last_seen_alive`.
- On `MISSING` it reads the user journal once (`journalctl --user --since <last_seen_alive − 60 s> -g "systemd-oomd
  killed"`, `$APP_RELAUNCH_JOURNALCTL` for tests, 10 s timeout) for a line naming one of `app_units`. Found: cause
  `oomd`, with the time of the line. Not found or journal unreadable: cause `unknown` — never «closed by hand», never
  guessed. Pressure and size come from the **system** journal only: the «Considered N cgroups for killing» block of
  systemd-oomd (`journalctl -u systemd-oomd`) lists each candidate with `Pressure: Avg10: X` and `Current Memory Usage:
  Y`; the entry for the unit that was killed gives `pressure_pct` (that Avg10) and `size_pct` (Y as a percentage of
  `MemTotal`). When the system journal cannot be read, or has no such block for that unit, both keys are **absent** from
  the record (not zero, not null); the death is still recorded and notified. The binary is `journalctl` on `PATH`
  or `$APP_RELAUNCH_JOURNALCTL` for both the user and the system call (a test's fake tells them apart by `--user`).
- The death is recorded **on the first sighting of an outage** only (the first tick that sets `missing_since`, or the
  first `--missing-for` check), and only if no death was already recorded for that `missing_since`. Later ticks of the
  same outage and states written before this change neither record nor notify again.
- It appends `{at, cause, unit, pressure_pct, size_pct, missing_since}` to `deaths` (last 20, pruned to 7 days), writes
  one trail line `KILLED oomd <unit>` (or `GONE unknown`), and for cause `oomd` sends one desktop notification per death
  (`notify_oomd_title`, `notify_oomd_text` with `{at}` and `{count_24h}`). A dry run reads and prints, writes nothing:
  its cause lines come **after** the outcome line of `check` (the outcome stays the first line, which the existing
  callers and tests read), not before it.
- When the app is seen alive again after the outage, the matching death gets `back_at` (when) and `back_by`:
  `relaunch` when the last launch of `app-relaunch` is not older than `missing_since`, else `other` (the developer or
  the system opened it). The consumers use `back_by` for the wording («se relanzó» or «volvió a abrirse»).
- `status [--json]`: the last death with its cause and when the app came back, and the count of oomd kills in 24 h
  and 7 days.
- When the app is alive again after a `MISSING`, `check` calls two subcommands of `heavy-job`, **each behind its own
  option and tolerant of the subcommand not existing yet** (they belong to blocks 2 and 3, not yet built): `oom-avoid
  apply --app-only` only if the `heavy-job` config has `oom_avoid_mode` `app` (D5), and `session-scope --reap` only if
  it has `session_scopes` true (D3). With the defaults neither runs. If one is called and `heavy-job` has no such
  subcommand (exit 2) or fails or is missing, the trail gets `AFTER-RETURN … not available or failed` and the check
  carries on; a success is `AFTER-RETURN … done`. Tasks 2.3 and 3.1 give the subcommands their behaviour.
- Consumers, all in plain words and without codes:
  - `revival.revive_text`: one sentence when the last death is `oomd` and younger than one hour («La app se cerró por
    falta de memoria a las HH:MM y se relanzó a las HH:MM; las sesiones vuelven poco a poco.»);
  - `watchdog`: its notice of a dead supervisor names that cause instead of asking to open the app;
  - status reports: `reports.collect` adds the deaths since the previous slot to the snapshot, and `_section_queue`
    («Cola de la máquina y de la nube») prints one line per death; without `app-relaunch`, nothing;
  - the budget (D6) reads the last `oomd` death for its cool-down.

## D10 — Every oomd kill is in the samples

- `heavy-job sample` reads the user journal since the previous sample for `systemd-oomd killed` lines and stores
  `oomd_kills: [{at, unit, kind}]` (`kind`: `app`, `session`, `job`, `browser-or-other`), from D1 and the session and
  job records: `app` is a unit the previous sample listed among the app's cgroups or an `app_scope_globs` match,
  `session` a unit in `session-scopes.json` or named `claude-session-*.scope`, `job` a unit of `heavy-job`. The first
  sample ever looks back 10 min. A journal that cannot be read leaves `oomd_kills` **absent** from the sample (no data
  is not «no kills»), and the summary then has no per-day counts (`null`). `samples` adds kills per day and per kind. This is how mode `app` is judged (D5): which units oomd picks
  once the app is avoided.

## D11 — Container starts wait for memory (`stack_admission`, off)

- `heavy_job_classifier` gains the class `stack` for `ddev start|restart`, `docker compose up` (not `--dry-run`) and
  `docker run` without `--rm` (a one-shot container is short-lived). With `stack_admission` true, `heavy-job-gate`
  denies a bare call and gives the wrapped form `heavy-job run --kind stack -- <command>`; the kind `stack` goes to the
  light pool and waits for `heavy-job memory --need <stack_need_pct>` (default 10) before running, as `--need-memory`
  does today. Off: the classifier's answer for these commands is unchanged.
- Why: F2. A container cannot be oomd's victim, so the only lever the toolkit has over it is when it starts.

## D12 — Configuration, neutral by default

- `heavy-job` piece: `app_process_names` `["claude-desktop"]`, `session_process_names` `["claude"]`, `session_scopes`
  false, `session_memory_high` null, `oom_avoid_mode` `"jobs"`, `wake_budget` `{enabled: false, per_window: 2,
  window_min: 2, need_pct: 3, warmup_s: 120, grant_valid_min: 10, cooldown_min: 30, cooldown_per_window: 1}`,
  `stack_admission` false, `stack_need_pct` 10.
- `app-relaunch` piece: `notify_oomd_title`, `notify_oomd_text`; the death record needs no switch (the piece itself is
  off by default and reading the journal changes nothing).
- A wrong value keeps the default with one stderr line (`load_checked`, the house rule). Every value is a percentage, a
  count, a duration, a switch or a process name; none names a machine or a project.
- The owner turns them on in the machine's private override; a project never does (they are machine settings).

## D13 — How it is verified without loading the machine

- **No test reads the real journal.** The test package sets `HEAVY_JOB_JOURNALCTL` to a path that does not exist (so a
  sample has no `oomd_kills`), and the `app-relaunch` tests name their fake with `APP_RELAUNCH_JOURNALCTL`; a test that
  wants kills brings its own fake `journalctl`.
- Unit tests only, synthetic: a fake `/proc` and cgroup tree (`HEAVY_JOB_CGROUP_ROOT`, `APP_RELAUNCH_PROC_ROOT`), fake
  pressure files, fake `busctl`, `systemctl`, `journalctl` and `heavy-job memory` answers first on `PATH` or named by
  environment variables, a throwaway `HOME`. A test that reaches a real binary fails (the fakes are checked).
- One real-syscall test, as memory-guard's: the test starts a throwaway `sleep` tree of its own, adopts it into a
  throwaway scope through the real `busctl`, reads `/proc/<pid>/cgroup`, and stops the unit by its exact name; it
  skips where there is no user manager.
- Feasibility on the real app only with throwaway sessions (task 0.1), never on a supervisor or a session of a project.
- No pressure is generated on the laptop. Whether oomd under real pressure picks a session scope before the avoided app
  is measured by D10 after the owner turns the options on; a cloud probe is attempted only if a cloud machine with a
  user manager, PSI and systemd-oomd exists (task 0.4, UNKNOWN).
- Locally: at most five test files per command, one command at a time, each through `heavy-job run --short`; the full
  suite and the affected tests run in the cloud (`cloud-tests request --affected`).

## Open decisions (the machine owner's)

1. **Turn on session scopes and mode `app`** (`session_scopes: true`, `oom_avoid_mode: "app"`) once task 0.1 passes.
   What dies instead of the app is then one session (or a browser or another app that reclaims more). Recommendation:
   yes; the session's conversation survives and the existing paths resume it, while today everything dies.
2. **A memory ceiling per session** (`session_memory_high`). Recommendation: leave it off for a week, then set it from
   `samples` (the largest session seen, plus a margin), because a low value slows sessions that are working normally.
3. **Root-level oomd settings** (pressure limit and duration, or watching the system slice so containers can be
   picked). Recommendation: no change now; revisit only if the samples show kills that the budget and the stack
   admission did not prevent. It needs root, so it is never done by a session.
4. **Turn on the wake budget and the stack admission** with the default numbers (2 wakes per 2 minutes, 3 % of the RAM
   per wake, 10 % per stack start). Recommendation: yes; a full resume of forty sessions then takes about forty
   minutes instead of two, which is the point.

## Risks

- **A session moved but not driven any more** (H1 false). Mitigation: task 0.1 before any code; the hook fails open and
  the option is off by default.
- **Orphan sessions after an app death** (H2). Mitigation: D3 stops them by exact unit name.
- **A resume that takes longer than its claim** (D7). Mitigation: the claim renews while rows wait for memory, within
  the switch's lifetime; the rescue path takes over a claimant that leaves.
- **A gate that blocks a legitimate wake** (D8). Mitigation: off by default; the denial names the command that grants;
  warm targets and the developer's turns are never gated.
