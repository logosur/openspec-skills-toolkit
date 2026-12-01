# Design — kimi-fallback

Labels: **FACT** (read on disk or run on this machine while writing this change), **INFERENCE** (follows from facts),
**HYPOTHESIS** (to be checked by a task before code depends on it), **UNKNOWN** (no evidence; the design does not depend
on it or a task finds out).

## Evidence

| # | Statement | Label | Source |
|---|-----------|-------|--------|
| E1 | The usage answer has `five_hour` and `seven_day` (`utilization`, `resets_at`), `extra_usage` (`is_enabled`, `monthly_limit`, `utilization`, `spend_limit_reached`) and a `limits[]` list whose `weekly_scoped` entry carries `scope.model` (one model family only). | FACT | the shared cache file of `account-switch`, read while writing this change |
| E2 | `account-switch usage()` caches answers for every caller (fresh 60 s, stale 10 min, 429 back-off), keyed by a hash of the CLI token. `usage_limit()` treats an account with extra usage on and its spend limit not reached as not limited. | FACT | `global/scripts/account-switch` |
| E3 | The endpoint answers only for the CLI's own account. `session-nudge` trusts it only when the app's organisation (from `account-switch`'s state) equals the CLI's. Otherwise only refused turns in transcripts (`usage_limit_reached`) tell, and only at 100 %. | FACT | `global/scripts/session-nudge`, `account_limit()` |
| E4 | Desktop sessions run the app's bundled CLI binary (under the app's config folder), not `~/.local/bin/claude`, which is a link to the updater's versioned binary. | FACT | process list and `readlink` |
| E5 | A desktop session's environment has `CLAUDE_CODE_ENTRYPOINT=claude-desktop`, `ANTHROPIC_BASE_URL=https://api.anthropic.com`, a messaging token, and account and organisation ids. | FACT | `env` in a desktop session |
| E6 | The current launcher sets `ANTHROPIC_BASE_URL` to the local Ollama service, `ANTHROPIC_AUTH_TOKEN` to a placeholder, every tier and the subagent model to one model, turns claude.ai MCP servers and non-essential traffic off, and answers with `-p`. | FACT | the launcher, run on this machine |
| E7 | The app's mode is read at launch from its config; the switch script writes it only while the app is closed and otherwise waits for a quit. In third-party mode the app uses another data folder and shows another sidebar. | FACT | the switch script and the machine's decision log |
| E8 | A project pause holds automated prompts at `UserPromptSubmit` with `decision: block` and lets typed prompts through with context; prompt origin kinds seen in one day of transcripts: `task-notification`, `peer`, `human`. | FACT | `global/scripts/project-pause`, transcripts |
| E9 | The `PreToolUse` hook is never called for the advisor. | FACT | `subagent-orchestration`, `evidence/baseline.md` |
| E10 | Routines call `claude -p … --permission-mode dontAsk` by name, inject `CLAUDE_CODE_OAUTH_TOKEN`, and run from a user timer whose `PATH` starts with `~/.local/bin`. | FACT | `global/scripts/routines`, the installed unit |
| E11 | No script of the developer's projects calls `claude -p` (search to depth 4 of `*.sh`, `*.py`, `Makefile`, without `node_modules`, `vendor` and worktrees). | FACT (bounded) | search while writing this change |
| E12 | The CLI loads the user's `settings.json` hooks in a process started by the launcher, and child processes (hooks) inherit the launcher's environment. | FACT (probe 0.1, `evidence/probes.md`) | task 0.1 |
| E13 | With `ANTHROPIC_AUTH_TOKEN` set, the CLI never sends the claude.ai OAuth token of the credentials file to the custom base URL. | FACT for the environment-variable path; the credentials-file path is INFERENCE (probe 0.2, `evidence/probes.md`) | task 0.2 |
| E14 | How an app scheduled task's first prompt looks to `UserPromptSubmit` (origin kind and first words). | FACT (probe 0.3): `origin` `task-notification`/`scheduled-trigger`; text starts with `<scheduled-task name="<id>"`, not the task's first words. Whether the hook payload carries `origin`: UNKNOWN | task 0.3 |
| E15 | Ollama's `/api/show` answers for a `:cloud` model without spending tokens, and how a refusal for lack of credit looks. | FACT: `/api/show` answers locally with no generation fields. INFERENCE: it spends no tokens, and a credit refusal shows as HTTP 402. UNKNOWN: the refusal's body (probe 0.4) | task 0.4 |
| E16 | How fast 15 % of a window is spent at this machine's pace. | UNKNOWN | the 2-minute tick is chosen to be safe without it (D3) |

## D1. A new optional module, not a branch of `usage-watch` or `account-switch`

`usage-watch` measures transcripts and must not act; `account-switch` handles switches. The fallback is a third
concern with its own state and gates. Module `provider-fallback`, opt-in, `depends: [core]`; it uses `accounts`
(usage reading) when present and is inert without it (mode stays `anthropic`, `status` says why). Every touched piece
checks for `scripts/fallback-mode` and behaves as today without it.

## D2. The trigger

- **Windows counted:** `five_hour` and `seven_day` (config `windows`). A model-scoped window (E1) is not counted by
  default: it limits one model family, and the role table runs sessions on others; reaching it does not mean the
  plan's credit is about to end. A machine can add a key to `windows`.
- **Threshold:** `threshold_pct`, default 85, machine config. Entering: any counted window with `utilization >=
  threshold_pct` and `resets_at` in the future, read in an answer at most `USAGE_STALE` old.
- **Extra usage (mirrors E2):** when `extra_usage.is_enabled`, its spend limit is not reached and `monthly_limit` is a
  positive number, the account keeps answering past 100 %; then a window over the threshold enters only when
  `extra_usage.utilization >= threshold_pct` too (about 15 % of the extra budget left). Extra usage that is enabled
  without a cap is treated as disabled: an uncapped spend is not an approved budget.
- **Refusals:** a refused turn of the app's account (E3) with its reset ahead enters at once, whatever the reading.
- **Organisation guard (E3):** a reading counts only when the app's organisation equals the CLI's. If not, only
  refusals enter, and `status` says "not measurable below 100 %".
- **Unknown reading:** keeps the current mode. `status` shows since when it is unknown.

## D3. Hysteresis, timing and switching back

- Utilization only rises inside a window until its reset (INFERENCE from E1/E2: a window is a fixed block with
  `resets_at`). So the natural exit is the reset, or an account switch (a new token hash, a new reading).
- **Exit:** a fresh, trusted reading in which every counted window is below `threshold_pct - exit_margin_pct`
  (default margin 10), no refusal still in force, and at least `min_dwell_s` (default 600) since entering. An exit
  never happens on an unknown reading. The dwell guards against noisy readings of one account, not against a new one:
  the state keeps the cache key of the account that entered (the hash `account-switch` already uses, never the token),
  and a trusted reading under another key skips the dwell.
- **Tick:** every `tick_interval_s` (default 120). At most one endpoint call per tick, usually none (the cache is
  fresh for 60 s and shared). 2 minutes keeps the overshoot small without E16; the cost is near zero.
- A weekly window over the threshold means fallback for **days**. Everything below is designed for that length.

## D4. State, notices and survival

- One file, `~/.claude/state/fallback-mode/state.json` (atomic writes): mode, episode number, since, reason (window,
  utilization, resets_at or refusal), last reading time, whether the reading was trusted, provider health, forced
  mode with expiry and scope. Hooks read only this file.
- **Stale state** (older than `state_max_age_s`, default 600): hooks act as in `anthropic` mode (fail open, like every
  hook of the toolkit) and `status`/`doctor` report the dead timer. Every writer discards stale state before building a
  write, so a late run cannot revive an old episode or active flag. The worst case of failing open is spending the
  remaining credit, which the app then refuses anyway.
- Notices at each flip and when the provider fails: `routines notify` when present, else `notify-send`, always a line
  in `flips.log`. The entering notice says, in plain words, that automatic work moved to Kimi, what stays on the plan,
  and that the app itself can be moved with `claude-desktop-provider` if he wants (optional, never asked).
- A user unit, not a session `Monitor` (rule on account switches). `account-switch on-switch` runs `fallback-mode
  tick --fresh` (ignores the cache age) right after a switch.

## D5. What "exclusively Kimi" means, piece by piece

| Piece | In fallback mode | Stays Anthropic |
|-------|------------------|-----------------|
| (a) CLI launched by toolkit scripts | routines run through `claude-fallback`; a routine that needs claude.ai connectors or `--chrome` waits and runs after the mode ends; `cloud-tests` answers `LOCAL`; `claude-fallback --if-fallback` lets any other caller opt in | cloud sessions already running; outside callers that do not opt in (none found, E11) |
| (b) subagents of desktop sessions | `Agent`/`Task` denied with a pointer to `fallback-mode run add`; Kimi processes keep their own subagents (Kimi on every tier) | advisor consultations (E9): only the rule discourages them |
| (c) new sessions | `start_session`, `spawn_task`, `hand_off_to_session` denied with the same pointer; the developer can open `claude-fallback` in a terminal | none created by agents |
| (d) desktop sessions' own turns | automated prompts held (watcher wakes, notifications, peer messages, app tasks, nudges); a session mid-turn is told once and its turn is capped; supervisors get one capped hand-off turn | the hand-off turns, the end of turns already running, prompts the developer types |

**Automatic spenders and what happens to each:**

| Spender | Fallback behaviour |
|---------|-------------------|
| supervisor watcher (`supervisor-lock wait`) | emits `FALLBACK <episode>` once; then holds every other event (as in a pause); emits `FALLBACK_END` with finished runs when the mode ends |
| task notifications, peer messages, subagent hand-backs | held at `UserPromptSubmit`, journaled with session and first words |
| `session-nudge` (LIMIT, QUESTION, HANDOFF, APIERR) | prints `HELD fallback` and sends nothing |
| `reanimar-supervisoras`, other app tasks | held by prompt prefix (config `held_prompt_prefixes`, machine values; E14) |
| account-switch resume | passes (its marker): a switch usually brings credit, and the forced tick decides at once |
| questions session dialogs | held like any automated prompt; the queue is untouched |
| routines | launcher or wait (above) |
| `cloud-tests` | `LOCAL` (exit 3), so suites go to local `heavy-job` |

**Every place where a project pause changes behaviour** (the call sites of `providers.pause_of` and the pieces that
load `project-pause`), so that no Anthropic turn is spent fighting the hold:

| Place | Fallback behaviour |
|-------|-------------------|
| `supervisor-stop-gate` → `lib/supervisor/hook.py`, Stop and SessionStart | same as pause: a supervisor may end any turn; on start it is told the mode and arms nothing but the watcher |
| `handoff-guard` (Stop, after the gate above) | new: lets every Stop pass, so a turn that ends after handing work to runs is not blocked |
| `guard_report.py` (report clock at Stop) | same as pause: no report block |
| `watchdog.py` | same as pause: no alert, no nudge |
| `revival.py` (`supervisor-lock revive`, used by the app task) | same as pause: no targets, so even an app task that is not held does nothing |
| `closing.py`, `backlog.py` | same as pause: no closer wake, no backlog work offered |
| `watch.py` | new: `FALLBACK` once, hold, `FALLBACK_END` (D5 above) |
| `ask-queue-prompt` (calls `project-pause hook`) | no change: the hold is `fallback-gate`'s own `UserPromptSubmit` branch |
| `heavy-job` (paused projects wait behind active ones) | no change: heavy jobs spend no model tokens |
| `cross-project-message-gate` (resume marker) | no change: a message to a desktop session is held at the recipient anyway |

## D6. The desktop app is never switched by a piece

E7 and the decision log stand: a restart ends every session; agents may not close the app; arming the waiting helper
would make any later quit reopen the app in another mode with another sidebar, where the app tasks that revive
supervisors do not exist. So no piece runs `claude-desktop-provider`; the entering notice mentions it once. A test
asserts that no code path of the module executes it.

## D7. How sessions learn the mode

1. **Mid-turn:** the first `PreToolUse` call of a desktop session in a new episode is denied once with the notice
   (what to do: put remaining work in Kimi runs, end the turn). A deny reason is the one channel a running turn reads
   for sure.
2. **Typed prompts:** `UserPromptSubmit` adds context (fallback mode, keep the turn short, delegate to runs).
3. **Supervisors:** the watcher signals (D5).
4. **Anyone:** `fallback-mode status` (one line) and `--json`.

## D8. The hand-off turn and its cap

After the notice, a desktop session gets `handoff_max_calls` tool calls (default 25) in the episode; each typed prompt
starts a new budget. Past it, every tool is denied except `fallback-mode` and `supervisor-lock` commands in `Bash`,
`mcp__ccd_turn__*` and `stop_session`, with "end the turn". The watcher is armed as a background `Bash` command
(`supervisor-lock wait …`, supervision reference `vigilancia.md`), so a capped supervisor can still re-arm it. The
supervisor's hand-off: queue one brief per open piece of work (worktree, check command, what is done), stop busy
children that are not mid-merge or mid-deploy (as a pause does), re-arm the watcher, end the turn.

**Never cut an operation half done.** The notice and the cap do not apply to a session whose worktree has a merge,
rebase or cherry-pick in progress, or that holds a lock named in `deploy_lock_paths` (machine values; a lock in
`/proc/locks` held by a process whose ancestors include the session's CLI process). The deploy rule's safeguards (copy,
check from outside, roll back) finish first; the session is capped at its first call after the operation ends.

## D12. The hook's cost in `anthropic` mode

The `PreToolUse` matcher is `.*`, so the hook runs on every call of every session. Its command is a shell fast path:
Python starts only when the flag file `active` (written by tick while the mode is `fallback` or forced, removed
otherwise) exists or the process carries `CLAUDE_FALLBACK_RUN=1` (the Kimi-process safety branch applies in any mode).
A stale flag costs one Python start and then fails open (D4).

## D9. Kimi runs instead of subagents and sessions

A desktop `Bash` call is capped near 10 minutes, so a run is detached (transient user unit `fallback-run-<id>`), with
a result file and `wait`, like `heavy-job --detach`. Sequential per project (later briefs build on earlier ones), at
most `max_parallel` (default 2) machine-wide, one active run per worktree. Runs start only in fallback mode, or with
`--now`. When the mode ends, running runs finish (prepaid) and pending ordinary ones are cancelled (D35); `FALLBACK_END` lists
the outcomes. A run's check command is run by the runner after the model exits, through `heavy-job run` when
`heavy-job classify` says it is heavy.

## D10. Safety and privacy

- **Environment:** the launcher starts from `env_keep` only; `CLAUDE_CODE_OAUTH_TOKEN`, the app's messaging token and
  the account and organisation ids never reach a Kimi process (E5, E10). E13 is tested before anything relies on it.
- **Secrets:** `deny_tools` (config) passed as `--disallowedTools`, and the gate denies `Read`/`Bash` on the same
  patterns and any call of the test-account store. D13 makes the CLI's required Bash sandbox the operating-system
  boundary; these text and tool-pattern checks are only its second layer.
- **Operations:** in a Kimi process the gate denies push or merge to `protected_branches`, commands matching
  `deploy_patterns`, every `ask-queue` invocation or direct read/write of the question queue, and project pauses. A Kimi
  run may commit and push its own branch, as a child
  session may. Integration and deploy wait for an Anthropic supervisor (in this machine every active project is
  supervised). Hard limits stay hard limits.
- **Family change:** moving queries to Kimi is the developer's own order, so it is not an agent changing model family.
- **Privacy:** content of a run leaves the machine for Ollama's servers. `excluded_projects` (machine values: projects
  whose rules keep data local) cannot queue runs; their work waits.
- **Credit:** the prepaid credit is the written cap. A provider refusal for credit (E15) sets `provider_ok: false`,
  sends one notice, keeps runs queued; nothing tops it up.

## D11. Install

The installer writes only under `~/.claude`. `fallback-mode install` (opt-in, like `usage-watch timer install`)
writes the timer and service, and links `bin_dir/<alias>` to the installed launchers for the names in `bin_links`
(machine values; an existing regular file is renamed `<name>.bak-<date>` first); `--print` writes nothing;
`uninstall` removes only what `install` recorded. It never touches `bin_dir/claude`.

## D13. Containment belongs to the operating system; the text gate is a second layer

The command gate cannot be the containment boundary for a process that can write and execute code: shell quoting,
interpreters, checkout switches and Git configuration always leave another spelling or another execution path. The
launcher therefore starts the CLI with its Linux Bash sandbox required (`sandbox.enabled` and `failIfUnavailable`), and
forbids unsandboxed commands. Sandboxed Bash may write only in the run's working directory and a private temporary
directory, may not read the configured secret, test-account, question-queue and other-checkout stores, and may reach
only the provider's configured hosts. Missing sandbox dependencies or a failed startup probe refuse the launch and are
shown by `fallback-mode status`; there is no unsandboxed fallback. Evidence: probe 0.6.

`fallback-gate` remains a second, fail-closed-for-uncertain-commands layer for fallback processes. It tokenizes shell
commands before matching, rejects Git operations that redirect or change their checkout, rejects implicit-refspec
pushes, denies interpreter one-liners naming protected stores, and permits only exact, resolved command forms after the
hand-off cap. This second layer reduces accidental exposure and enforces policy; it is not represented as a substitute
for the operating-system boundary.

## D14. Fallback Bash commands are allow-listed form by form

D13's deny-when-unsure rule becomes an allow-list in `fallback-gate`: a fallback `Bash` command passes only when every
segment separated by `&&`, `||`, `;`, a pipe or a newline has a recognised form. Anything unrecognised is denied as
`fallback: command form not on the allow-list`, naming the offending word. Other processes do not use this check.

The first word must be unquoted and unescaped in the original command and appear in `command_allowlist`; shell prefixes
(including `command`, `builtin`, `env` and `xargs`), assignments and `cd` are never allowed. Dollar expansion, backticks,
process substitution, backgrounding and here-documents are denied. Redirection targets must resolve inside the run's
working directory or a temporary directory. Interpreters may run only a file inside the working directory or
`python3 -m unittest` with arguments; inline-source flags are denied whether attached or separate. Git accepts only
`git_subcommand_allowlist`, under the existing checkout, protected-branch and push-refspec checks. Both lists have generic
defaults in `fallback-mode.json` and use the same machine override as the other config keys. Protected-store, queue,
deploy, pause and Git denials remain in force beneath the allow-list.

## D15. The launcher's containment includes Read, Edit and Write

D13's operating-system sandbox covers Bash, but the CLI's file tools use permission rules and also inherit every
`permissions.additionalDirectories` entry from user settings. Probe 0.7 found that an empty array in `--settings` does
not replace those inherited entries. The launcher therefore reads the user-settings list and adds every inherited
directory to the configured `sandbox.deny_read` and `sandbox.other_checkouts` paths when building file-tool denies.
Each path gets exact and recursive `Read` and `Edit` rules using the CLI's `//<absolute-path>` spelling. An
absolute rule with only one leading slash does not match. `Write(...)` alone did not deny the Write tool; the `Edit(...)`
rule did, including in bypass mode, so only `Read` and `Edit` rules are emitted: the CLI ignores `Write(...)` rules
and prints a warning on every launch (fixed after the first merge).

`permissions.blockWritesOutsideWorkingDirectories` is required, the working directory remains the run directory, and
the private temporary directory is supplied as this launch's additional directory so file tools may write there. The
probe observed outside writes denied and working/temporary writes allowed, also in bypass mode. Explicit denies contain
inherited directories, which remain additional directories because settings merge. Caller settings are still stripped,
so they cannot weaken these keys. The installed CLI can enforce the boundary; no inherited-directory launch refusal is
needed. Evidence: probe 0.7.

## D35. A refusal counts only with evidence that it still holds

Context: on a machine whose CLI is logged into another organisation than the app, there is never a trusted reading, so
the refusal path was the only way in, and `decide()` left a fallback episode only on a trusted reading. A scheduled task
of the app that starts on the previous, exhausted account has its first turn refused (`usage_limit_reached`, synthetic
assistant entry); a minute later account-switch resumes it and its turns answer on the current account. The first tick
entered an episode for a refusal that was already over, and no refusal-entered episode could ever leave. Runs queued
during that episode would have started, with stale briefs, in the next real one.

The rule: `refusal.py` keeps the newest refused desktop-app turn only while its reset is ahead, no later desktop-app
turn answered (real model, no `apiError`), it is not older than account-switch's recorded last switch (`since` in its
state file), and it has stayed unanswered for `refusal_grace_s` (300, more than two ticks). `transcript_limit` stays as
the cheap gate and is not changed (`account_limit` shares it); the check reads only transcripts modified since the
refusal and their last 256 KB. `decide()` leaves an episode a refusal started when no refusal counts and no trusted
reading is over the threshold (`refusal_cleared`), after `min_dwell_s`, or at once when an answered turn followed the
refusal. Every tick that ends in `anthropic` (no forced fallback in force) cancels pending non-immediate runs with
reason `mode_not_fallback`.

Why: the evidence is what the transcripts already say, so no new source is needed, and an answered turn is direct proof
the app works, which a missing reading cannot be. Cancelling pending runs when the mode ends keeps stale briefs out of
the next episode; their work goes back to the plan's sessions.

## D36. The app's usage history is a reading source when the CLI is in another organisation

Context: on a machine whose CLI is logged into another organisation than the app, `usage()` answers for the wrong
account, so no reading was ever trusted and the 85 % threshold could not fire (D35 only fixed the refusal path). The
desktop app keeps `plan-usage-history.json`: samples about every 15 minutes, each `{t: epoch ms, org, u: {fh, sd, xu}}`
with `fh` the five-hour percent, `sd` the seven-day percent and `xu` the extra-usage percent. The newest sample of the
app's organisation matched the app's real usage when checked.

The rule: when the CLI's organisation equals the app's, the CLI answer stays (today's trusted path). Otherwise the
reader takes the newest sample whose `org` equals the app's organisation in account-switch's state, if it is at most
`app_usage_max_age_s` (1200 s, samples arrive about every 900 s) old. `fh` becomes `five_hour.utilization` and `sd`
`seven_day.utilization`, with no reset time. The reading is trusted, `source` is `app-history`, `at` is the sample time,
`key` is a short sha256 prefix of the organisation (never the id) and `max_age_s` replaces the 600 s freshness limit in
`decide()`. A counted window without a reset time counts as live (a window the answer lacks still counts as 0). `xu` is
ignored: the history gives no budget cap, so an account with room in a capped extra budget can enter fallback at 85 %
where the CLI path would not; that errs towards moving work off the plan. The source is read-only, never raises and
never logs an organisation id; an empty `app_usage_history_path` turns it off, and a missing file on another machine is
ignored. `status` names the source and `doctor` reports it as a warning at most.

Why: it is the only trusted usage on this machine, it is written by the app itself for its own account, and it needs
no token or network call.

## D37. Live usage captured from the app's get_usage calls

Context: the app-history samples of D36 are irregular, so they leave gaps in the reading even when a desktop session
has just answered with its current usage.

The rule: a `PostToolUse` hook captures `get_usage` responses, keeping only the two organisation-wide counted windows
and their reset times in a private, atomic capture file tagged with a hash of the app's organisation. Capture also runs
while the module is disabled, so `status` can show the reading. When the CLI is in another organisation, the newer of
the fresh capture and the fresh history sample wins; both share `app_usage_max_age_s`, and another organisation's
capture is ignored. The hook makes no network call, emits no output and exits 0 on every input. `force on --session`
accepts the CLI session UUID compared by the hooks, not the desktop app's `local_…` id.

Why a PostToolUse hook: supervisors already call `get_usage` every round, and the answer is usage of the app's own
account. Capturing that existing answer keeps the reading current without another API call.

## Alternatives rejected

- **Arm the app switch for the next quit / switch while no turn runs:** D6.
- **A `claude` shim in `PATH` or replacing the updater's link:** does not reach desktop sessions (E4), is rewritten by
  updates, and would surprise every interactive use.
- **Injecting the environment into the app's bundled binary:** a hidden workaround; out of bounds.
- **Disabling routines like a pause does:** they can run on Kimi; only those that need claude.ai features wait.
- **A Kimi supervisor process:** no app session tools in the CLI; it could not drive the desktop sessions.
