# Design — supervisor-fallback-relay

## Context

Labels: **FACT** read in the code; **INFERENCE** follows from facts; **HYPOTHESIS** to be settled by a task 0.x;
**UNKNOWN** nobody has observed it yet. Paths are relative to `global/`; `fallback_mode/…` means
`scripts/lib/fallback_mode/…`. The context was written from the code without running anything; the section «Answers to the hypotheses» records what
the implementation measured.

| # | Statement | Label | Evidence |
|---|---|---|---|
| F1 | A timer runs `fallback-mode tick` every `tick_interval_s` (120); a tick reads usage, decides the mode and writes one state file plus an `active` flag that exists exactly while the mode is reserve or forced | FACT | `install.py:33-41`, `cli.py:53-89`, `state.py:133-146` |
| F2 | Usage comes from account-switch's cache, or, when the CLI is logged into another organisation than the app, from the app's usage-history file or from the `get_usage` answers captured by a PostToolUse hook | FACT | `reader.py:119-159`, `hooks.fallback.json:25-35` |
| F3 | One threshold decides for every counted window; it is 85; the mode ends when every window is 10 points below it for `min_dwell_s` | FACT | `config.py:23-24`, `decide.py:70-87`, `decide.py:162-166` |
| F4 | A capped extra usage (enabled, limit not reached, positive monthly limit) keeps the mode off until the extra budget itself reaches the threshold | FACT | `decide.py:46-52`, `decide.py:76-78` |
| F5 | The two app-side sources drop extra usage: the history reader ignores `xu`, the capture keeps only the two windows | FACT | `app_history.py:5-7`, `session_usage.py:3-5,40-52` |
| F6 | The state file stores one summary figure (the highest window); `status` prints it and nothing about extra usage | FACT | `decide.py:127-128`, `cli.py:118-131`, `cli.py:134-175` |
| F7 | The shipped provider is a local service: base URL and health URL on loopback, a unit name, and a placeholder token that the launcher copies into the child's environment as `ANTHROPIC_AUTH_TOKEN` | FACT | `config.py:34-38`, `claude-fallback:128-130` |
| F8 | The launcher drops from the child's environment every variable ending in `_TOKEN`, `_KEY`, `_SECRET`, `_PASSWORD` before it adds the provider's own | FACT | `claude-fallback:39-46,111-113` |
| F9 | The health check is a GET of `health_url` without a credential, then one `systemctl --user start` of `service`; `tick` and `doctor` depend on it: `doctor` counts a provider that does not answer as a failure while the mode is fallback or runs are queued, and as a warning otherwise; the launcher calls it and ignores the result | FACT | `provider.py:14-48`, `cli.py:76-84,235-239`, `claude-fallback:117` |
| F10 | The sandbox of a reserve process allows network only to the host of the base URL (and of the health URL when set) | FACT | `sandbox.py:105-111,121-126,144` |
| F11 | Every model tier of the child is set to the one configured model | FACT | `claude-fallback:31-38,119` |
| F12 | A refusal for lack of credit is an HTTP status (402 by default, «provisional») found in the provider or CLI error text; the run ends `failed` with reason `credit_refused` and the state is latched | FACT | `config.py:40-42`, `runner.py:67-94,186-188,214-215` |
| F13 | While the latch is set no run is dispatched, `--now` returns at once and the tick never probes the provider again; the tick copies the latch from the previous state | FACT | `runs.py:262-264`, `cli.py:78-87,304-305` |
| F14 | The latch is never cleared by a successful probe or by the end of an episode: it disappears only when the stored state is unusable, which happens after `state_max_age_s` (600) without a tick | INFERENCE | F13, `cli.py:72-87`, `runner.py:126-135` (no write path sets it back) |
| F15 | The gate runs on every `UserPromptSubmit` and `PreToolUse` once the `active` flag exists, and on every `PreToolUse` of a reserve process; in an episode it refuses `Agent`, `Task`, `start_session`, `spawn_task` and `hand_off_to_session`, holds automated prompts in a journal, gives typed prompts a note, and after `handoff_max_calls` (25) calls in the episode lets through only `fallback-mode`, `supervisor-lock`, the turn tools and `stop_session` | FACT | `hooks.fallback.json:6-23`, `fallback-gate:45-48,149-181,184-206,297-332,806-808` |
| F16 | The 25 calls are counted per session and episode; a new episode, a new session record and a typed prompt set the counter to zero, and a watcher signal does not | FACT | `fallback-gate:104-137,161-180,312-328` |
| F17 | The advisor and the message tools are not refused by the gate; the skill says «no advisor» and the flip notice says advisor consultations stay on the plan | FACT | `fallback-gate:45-48`, `modo-reserva.md:54`, `notify.py:34-38` |
| F18 | The client does not fire `PreToolUse` for the advisor, so a hook cannot deny it | FACT | `agent-model-gate:15-20`, `modelo-por-rol.md:25-27` |
| F19 | A prompt that carries `FALLBACK <episode>` or `FALLBACK_END <episode>` passes the prompt gate once per marker | FACT | `fallback-gate:40,161-173` |
| F20 | The completion of a background command delivers its output to the session inside a prompt that starts with a non-human prefix | INFERENCE | F19 exists for that case; `fallback-gate:34-39,86-96` |
| F21 | The watcher emits `FALLBACK <episode>` once per episode and then holds, without a timeout and without emitting any other signal, until fresh state ends the episode; it is in the guard events | FACT | `watch.py:154-186,192-194,325-328,624-625` |
| F22 | A paused project's watcher sleeps before it reads the reserve state, so a paused supervisor receives no signal of an episode | FACT | `watch.py:93-102,325-326` |
| F23 | The signal names of the watcher are compared both ways with the signal table of `reference/vigilancia.md` by `skill-lint` | FACT | `watch.py:192-201`, `lint.py:212-217`, `vigilancia.md:107-108` |
| F24 | The run metadata holds the episode, the status and the reason; the result holds the branch, the heads before and after, the new commits and the last 2 000 characters of the model output and of the check | FACT | `runs.py:206-208`, `runner.py:206-210` |
| F25 | A project excluded for privacy (its own override, or the machine's list) cannot add a run; pending ordinary runs are cancelled when the mode ends | FACT | `runs.py:128-144,232-241`, `project_override.py:55-56` |
| F26 | The gate fails open on a missing, corrupt or stale state and on any error of its own; nothing in the module changes the provider of a running session | FACT | `fallback-gate:791-795,819-820`, `fallback-mode:24-26`, `modules/provider-fallback.yaml:29`, `proveedor-de-reserva.md:28` |
| F27 | Each wake of a supervisor re-reads its whole context: several model calls of hundreds of thousands of tokens each | FACT | `vigilancia.md:54-55` |
| F28 | The skill names one provider and fixed percentages: its title and first paragraph, the manual command, one row of `SKILL.md`, and the entry of `cambios.md` | FACT | `modo-reserva.md:1,3-4,11-13,56-63`, `SKILL.md:112`, `cambios.md:239-244` |
| F29 | A change of the skill reaches every running supervisor once per version through the reanimation task, also in a paused project, and there it only reloads | FACT | `vigilancia.md:220-224`, `cambios.md:85-97` |
| F30 | A reserve process keeps `HOME` and the other variables of `env_keep`, runs in the run's worktree and receives the caller's arguments, with `--model` and `--settings` discarded and `--disallowedTools` merged with its own denies | FACT | `config.py:44-46`, `claude-fallback:111-113,120-124,145-150`, `runner.py:156-158` |
| F31 | While the watcher holds in an episode it never reaches the skill-change check: the `SKILL_CHANGED` line is computed only before the loop and in a poll that the hold did not intercept | FACT | `watch.py:449-452,624-632` |
| F32 | The read denials of a run are `sandbox.deny_read` and `sandbox.other_checkouts`; by default they name the credentials file, the test-account store and the question queue, and no instruction file, memory, transcript directory or other checkout | FACT | `config.py:47-51`, `sandbox.py:114-146` |
| F33 | The hooks of the user's settings run in a reserve process, and the launcher reads the user's settings file only to deny the directories it grants; the one test with the real CLI checks that the credential is not sent and nothing else | FACT | `claude-fallback:4-6`, `fallback-gate:806-808`, `sandbox.py:82-96`, `test_fallback_mode.py:1466-1534` |
| H1 | The CLI accepts the credential of a custom base URL through its `apiKeyHelper` setting, so the token need not be in the environment of the reserve process | HYPOTHESIS | task 0.1 |
| H2 | A live `get_usage` answer carries extra-usage fields (enabled, used, limit) beyond the two windows | HYPOTHESIS | task 0.2; today the capture keeps two labels only (`session_usage.py:17`) |
| H3 | On a real reserve endpoint a refusal for lack of credit is recognisable by an HTTP status, or by a text of its body | HYPOTHESIS | task 0.3; 402 is «provisional» (`config.py:41`) |
| H4 | With `HOME` set (F30), a reserve process loads the global instruction files, the rules, the memory and the user-level servers of that home, so their content reaches the provider | HYPOTHESIS | task 0.4; the hooks of the user's settings do run in it (F33) |
| H5 | The CLI can be started without them (a private home for the child, a choice of settings sources, or both) while it keeps the sandbox and the hooks the launcher names | HYPOTHESIS | task 0.4 |
| U1 | Whether the usage answer carries the money spent or only a percentage of the extra budget, and in which unit the monthly limit is given | UNKNOWN | the code reads no field of the extra-usage block but `is_enabled`, `spend_limit_reached`, `monthly_limit` and `utilization` (`decide.py:46-52,77`) |
| U2 | Whether a reserve session can compact, run subagents and survive a long unattended run on a remote endpoint | UNKNOWN | tasks 10.x |

## Answers to the hypotheses (implementation, 2026-12-07)

Measured with the real CLI, a temporary `HOME`, synthetic values and a loopback endpoint that records every request.
The probe lives in the piece tests as the canary test of D12; its canaries are synthetic words.

| # | Answer | Label | Evidence |
|---|---|---|---|
| H1 | **No.** With `ANTHROPIC_BASE_URL` set and the credential given only through `apiKeyHelper` (in the `--settings` JSON and in the user settings file), the CLI sends no request and ends «Not logged in». With the credential in the environment it authenticates (`Authorization: Bearer …`). D3 keeps the environment and its limit stays written. | FACT | task 0.1 |
| H2 | **Two shapes, field names only.** A desktop `get_usage` answer is `plan{status, plan, windows[{label, percentUsed, resetsAt, resetsIn}], extraUsage{enabled, percentUsed, spent, monthlyLimit, currency}}` plus a `context{…}` block. The usage endpoint that `account-switch` reads (`usage()`) answers an object whose window keys are `five_hour`, `seven_day`, `seven_day_oauth_apps`, `seven_day_opus`, `seven_day_sonnet` and `seven_day_cowork`; no extra-usage block was among the keys of the reading available to this implementation, and the code that reads one (`usage_limit`, `decide.extra_summary`) reads it as optional (`extra_usage` with `is_enabled`, `spend_limit_reached`, `utilization`, `monthly_limit`). | FACT (2026-12-10, from the developer's tools; no account data copied) | task 0.2 |
| H3 | Not measured: no reserve endpoint was available to this implementation. | UNKNOWN | task 0.3, `[prod-verify]` |
| H4 | **Confirmed.** The launch of today (`HOME` kept) sends the global instruction file, the global rules, the memory of the run's directory and the project's own instruction file, and runs the hooks of the user's settings. | FACT | task 0.4, probe of 2026-12-10 |
| H5 | **A private home for the child.** With `HOME` pointing to a private directory the run sends only the project's instruction file and runs no hook of the user's settings. `--setting-sources project` exists in the CLI but keeps the memory in the context, so it is not enough on its own. | FACT | task 0.4, probe of 2026-12-10 |

**Task 0.4, the measurement.** The real CLI, a temporary `HOME`, the loopback stub that records every request, and a
synthetic canary in the global instruction file, a global rule, a rule detail, the memory of the run's directory, a
memory of another directory, the session history, the user configuration and settings, the installed and the private
configuration of the toolkit, the folder of another reserve run, another checkout and the worktree's own instruction
file; a hook in the user's settings that leaves a marker. The model of the stub makes no tool call, so only the
context the CLI loads by itself is recorded.

- *What the run of today sends:* the global instruction file, the global rules, the memory of the run's directory and
  the project's instruction file; the hook of the user's settings runs. The other canaries are not in the context,
  but nothing stops a command of the run from reading them (the denials named only the credential file, the
  test-account store and the question queue: F32).
- *The mechanism D12 uses:* the private home of H5, inside the run's temporary directory, plus the mandatory read
  denials of the sandbox and the file tools. With it the run sends the project's instruction file only, and no hook of
  the user's settings runs; the launcher names the gate of a reserve process in the settings it builds, so that one
  keeps running.
- *What the preamble gains:* the run follows the instruction files of its worktree and loads nothing else of the
  machine; its commits carry the identity of the developer, which the launcher provides; it invents none and ends
  `blocked` when git has none; no co-author trailer and no line that credits a tool or an AI. The settings the
  launcher builds also set `includeCoAuthoredBy` off and the attribution texts empty, which the user's settings did
  before.
- The canary test of task 12.5 repeats the measurement with a command and a file-tool read of every canary, and
  checks that the project's instruction file does leave (a detector that saw nothing would prove nothing).

Choices taken where the tasks left room:

- **U1, answered by H2.** The desktop answer carries the money spent (`spent`) and the unit of the limit
  (`currency`). The capture still keeps only the four fields of D2 (the limit as the figure the answer gives) and drops
  the money spent and its currency: they are account data, and every text keeps saying «used N % of the extra
  budget» and «limit as returned by the API»; the toolkit computes no price. `monthlyLimit` is read as the limit
  (task 0.2).
- **Task 2.1.** A captured `get_usage` answer is kept under the names the endpoint uses: `is_enabled` (or `enabled`),
  `spend_limit_reached` (or `limit_reached`), `utilization` (or `percentUsed`) and `monthly_limit`. Anything else in
  the block is dropped: it could be account data.
- **Task 3.1, an empty value.** The config loader keeps the shipped default for an empty string when that default is
  not empty. The URL, the health URL, the service and the models have empty defaults, so an empty override really
  empties them (`model_small` empty means «the main model serves the small tier»). A wrong shape keeps the default.
- **Task 3.1, no base URL.** A model without a base URL no longer lets a run start: `run add` refuses to queue
  (exit 2) and `doctor` fails on it. `enabled` and the model still switch the module, so the gate and the notices keep
  working while the machine's piece is completed.
- **Task 3.2.** A credential file is read only when `auth.token_file` names one. Its variable is dropped from the
  caller's environment like every other sensitive variable, and `ANTHROPIC_API_KEY` is set empty so the CLI uses the
  token. A file without `auth.token_env` is refused: the launcher would not know where to put the value. The reason
  printed names the fault, never the content.
- **Task 3.3.** Every text a run or the launcher writes goes through `redact()`: the model's output, the provider's
  error text, the check's output, the sandbox error record, the gate's error log and the notices. The value becomes
  `[credential]`. The file is also in the sandbox's read denials and in the `Read`/`Edit` denials, so the reserve
  process cannot read it back. A file whose line is shorter than 8 characters is refused by the launcher and never
  replaced: so short a value would match ordinary words in every text.
- **Task 3.4.** A leftover `auth_token` is a warning, never a failure: an older machine's piece must not stop the
  module. A missing or world-readable credential file, or one without its variable, is a warning too; only the
  launcher refuses on them, when a run starts.
- **Task 3.5.** A run's tier is stored in its metadata (`tier`, `main` by default) and `run list` shows it. The
  runner passes `--fallback-tier small` to the launcher only for a small-tier run.
- **Tasks 4.1 to 5.4, one latch for both cases.** Sections 4 and 5 were implemented and committed together: the
  failure streak of D5 and the credit refusal of D6 need the same waiting state and the same probe. The state
  keeps one latch, `provider_latch` = `{reason: credit_refused | failed_runs, since, until[, probe]}`; it replaces
  `provider_credit_refused` (F14), which the next write drops as an unknown key.
- **Task 4.1.** `provider.check()` answers «ok, not checked» without a health URL and starts nothing without a
  service. `doctor` prints «health URL not configured» and passes. The notice of a provider that does not answer
  mentions a start attempt only when a unit is configured. The notices say «reserve provider» and name no provider.
- **Task 4.2.** A run counts against the provider when it ends `model_failed` or `launcher_error` (no result line
  and the model or its launcher failed). `timeout`, `check_failed`, `missing_result`, `blocked` and `done` reset the
  count. The streak latches the provider only when it has no health URL: with one, the tick's probe judges it, and a
  provider that answers its health URL must not be stopped by three old failures. The count is kept in the state
  (`run_fail_streak`), so it survives ticks and goes when the episode ends.
- **Task 5.2, the probe.** While the latch lasts no run starts and the health URL is not probed (its answer would
  say nothing about the credit). After `credit_retry_min` the dispatcher releases the oldest pending run and
  records its id in the latch (`probe`): until that run ends nothing else starts. If its unit fails to start the run
  goes back to `pending` and stays the probe. A run that ends in any other way than a refusal clears the latch;
  a refused probe starts the interval again from its refusal.
- **Task 5.4.** The latch and the failure count are cleared by the tick that ends the episode, together with the
  ordinary pending runs (D35). A `--now` run does not get around the wait.
- **Task 6.1, the list.** `relay_denied_tools` names `Agent`, `Task`, `advisor`, `SendMessage`, and, with a leading
  `*`, every tool whose name ends in `start_session`, `spawn_task`, `hand_off_to_session` or `send_message`: so the
  list names no host. A refusal of these tools comes before the one-time notice and before any budget is counted,
  and writes no session record.
- **Task 6.1, the registration.** The hook is registered for PreToolUse with the matcher `.*`, which already covers
  `advisor` and the messaging tools. Whether the client submits the advisor to the hook is not in the toolkit's
  hands (F18); the refusal is there for when it does.
- **Task 6.1, the log.** Every refusal of an episode writes one line to `denials.log` in the state directory: the
  time, the session, the tool and a kind (`delegation`, `review`, `budget` or `held-prompt`). No prompt, no tool
  input and no reason text: the held prompts stay in their own journal. With the module off nothing is refused and
  the file is not written.
- **Task 6.2.** The budget is counted in the session record, as before. A signal of the watcher that the gate
  admits (`FALLBACK`, `FALLBACK_END` or `FALLBACK_RUN`) starts a turn and sets the count to zero, like a typed
  prompt.
- **Task 6.3.** A marked review is admitted only for a run of the current episode that has ended, with an explicit
  model, and it is an ordinary call for the notice and the budget: one refused for the notice or the budget is not
  counted. The reviews are counted in `relay-reviews.json` of the state directory, per episode, for the whole
  machine: a second supervisor cannot review the same run again.
- **Task 6.4.** The gate asks git for the main checkout of the session's directory (three seconds at most) and
  applies the rule of `run add`. When the directory is not a repository, or git does not answer, the project is
  unknown and the refusal keeps the command that queues a run.
- **Task 6.5.** `FALLBACK_RUN <run id>` is admitted once per run id when the run's metadata says it belongs to the
  current episode. A run of another episode, or an id the queue does not know, is held like any automated prompt.
  *Amended with task 7.2:* once per **signal**, not per run id. The watcher delivers a run again when its outcome
  changes (back to the queue for credit, then ended), and each of those signals has to reach the turn; the same line
  twice is still held.
- **Task 7.1.** `FALLBACK` takes its figures from the state file (`usage` and `extra`) and reads no usage itself. A
  window without a figure is `unknown`, never zero: a state written by the previous version has neither block.
- **Task 7.2.** One signal per wake: the oldest run not yet delivered ends the wait, and the next watcher delivers
  the following one. The marker of the lock keeps the lines delivered (`delivered`), reset at each new episode, so
  a run that ended between two watchers is delivered by the next and never twice. A run is of the episode when its
  metadata says so, or when it started or ended after the episode began (`since`): a run refused for credit and
  queued again in a later episode may carry the number of the first. Only `run.json` and `result.json` are read,
  and only those of the project's scope (a lock reports the runs of its own subproject scope, as `FALLBACK_END`
  does). The outcome is that of `result.json` when the run ended, else the status of the metadata; a pending run
  is a signal only with the reason `credit_refused`.
- **Task 7.3.** While the watcher holds it loops inside `hold_while_fallback`, so no other signal is computed: a
  session that ends its turn, an API error, a timeout. The two it computes itself are `FALLBACK_RUN` and, for a
  watcher started with `--owner`, the skill-change line (only when the lock is the owner's, as in the main loop).
  A paused project still holds in `hold_while_paused` before that and emits `RESUMED` alone when the pause ends.
  Nothing is repeated after `RESUMED`: the same wait then announces the episode, as it would have without the pause.

- **Task 12.1, the gate of the child.** The private home would hide from the gate of a reserve process the machine's
  config piece, the module's state and the question queue: the launcher resolves the three in its own environment and
  passes them (`CLAUDE_TOOLKIT_CONFIG_DIR`, `FALLBACK_MODE_HOME`, `ASK_QUEUE_DIR`), and names the installed gate by its
  path in the settings it builds. The identity git commits with is read by the launcher in the worktree and handed to
  the child in the environment (`GIT_AUTHOR_*`, `GIT_COMMITTER_*`), since the private home has no global git
  configuration.
- **Task 12.2, the list.** The mandatory locations are a list of the module (`sandbox.mandatory_denials()`), not a key
  of the piece, so no machine can empty it. Beyond the locations D12 names it holds the rule details of the global
  rules and the folders of every reserve run (`<state>/runs`): those hold the briefs and logs of other projects, which
  a run of one project must not send.

## Goals / Non-Goals

**Goals**

- Past a threshold per window, no implementation work goes to the plan's models through a subagent or a new session;
  it goes to reserve runs.
- The supervisor stays useful during an episode with few and short turns, and knows when its turns are billed.
- The reserve provider is any compatible endpoint, with a credential that never sits in configuration.
- An exhausted reserve quota stops the work; it never moves the work elsewhere.
- Running supervisors adopt the change from the skill's change log, and paused projects stay still.
- A reserve run sends its brief, its worktree and the rules of its project, and nothing else of the machine.

**Non-Goals:** see `proposal.md`.

## Decisions

### D1 — One detector, a threshold per window

The detector stays `fallback-mode tick` (F1): the only piece that reads usage and writes the mode. It changes in three
points, all in `decide.py` and `config.py`:

- `threshold_pct_by_window` is a map from window name to percentage; the threshold of a window is its entry, else
  `threshold_pct`. Both default to 90. `exit_margin_pct` is subtracted per window as today (F3).
- The clause of F4 goes: a capped extra usage no longer cancels the entry. Extra usage is billed, not plan, so a
  window at its threshold means the same with or without it.
- The reading keeps the extra-usage block as a small summary (D2).

*Rejected: a second detector inside the supervision module.* Two readers of usage would disagree for the up to
120 s between ticks and the gate already reads this state without network (F15).

### D2 — Paid extra usage is reported, never obeyed

The state gets `usage` (one percentage per counted window) and `extra` (`enabled`, `limit_reached`,
`utilization`, `monthly_limit`, each `null` when the answer has no such field). The hook, `status` and the watcher
read them from the state; nobody re-reads usage. The toolkit shows the figures as the answer gives them and computes
no price (U1): «used 40 % of the extra budget, limit as returned by the API», or «unknown» when the reading came from
a source that drops the block (F5). «Unknown» is printed, never read as «off».

Where it is said: the status line, the flip notice, the gate's one-time notice, the context added to a typed prompt
and the `FALLBACK` signal. The sentence is fixed: with paid extra usage on, every turn of a session on the plan,
the supervisor's included, is billed.

### D3 — The provider is a URL, two models and a file

`provider` becomes: `base_url`, `model`, `model_small` (empty: the main model), `auth` (`token_file`,
`token_env`), `health_url`, `service`, `start_wait_s`, `credit_refusal_pattern`. The shipped defaults are empty for
the URL, the health URL and the unit: the module is inert as shipped either way (`config.py:22,36`,
`decide.py:109`). `auth_token` leaves the defaults; a leftover value in a machine's piece is ignored (the loader keeps
only the keys it knows: `config.py:101-114`) and `doctor` says so.

The launcher reads the token file when a run starts, strips the trailing newline and refuses to start when the file
is missing, empty or has more than one line. The token goes into the environment of the child under `token_env` only.
It never goes into the settings JSON the launcher builds on its command line (`sandbox.settings` has no such key: F10),
into a log or into the state: one `redact()` helper replaces the token's value in every string the module writes
(`output.log`, `result.json`, the error logs). The token file is added to the sandbox's read denials, so the reserve
process cannot read it back, and `doctor` warns when other users can read it.

*Limit:* with the token in the environment, the CLI process of the run holds it; a command of the run could print
its own environment through an allowed interpreter. H1 would remove even that: when the CLI accepts `apiKeyHelper`
with a custom base URL, the helper is a subcommand of the launcher that prints the file, and the token is in no
environment at all. The decision is taken by task 0.1 and recorded here.

### D4 — Two model tiers

`ANTHROPIC_SMALL_FAST_MODEL` and `ANTHROPIC_DEFAULT_HAIKU_MODEL` get `model_small` when it is set; the other tiers
get the main model (F11). A run chooses its tier with `run add --tier main|small` (default `main`); the runner passes
it to the launcher. Use: a review of a diff, a summary or a classification is a brief for the small model.

### D5 — Health and service are optional

With an empty `health_url` the health result is «not checked» and counts as available; with an empty `service`
nothing is started. `doctor` prints «not configured» instead of failing. The notice «provider not answering» says
«could not be started» only when a unit is configured. A configured health URL keeps its meaning (F9) and sends no
credential.

A provider without a health URL is known by its runs: `runs.fail_streak` (default 3) consecutive runs that end with
a provider or launcher error and no `RESULT` line set the unavailable latch (D6). A run refused for credit sets it at
once.

### D6 — Quota exhausted: the work waits

- The refused run returns to `pending` with `attempts + 1` and the reason `credit_refused`; its brief is run again
  later, with one added line that says a previous attempt was cut and to look at the worktree first. After
  `runs.max_attempts` (default 5) it ends `failed`, so the supervisor sees it and decides.
- The latch lasts `credit_retry_min` (default 60). When it expires the dispatcher releases exactly one pending run,
  the oldest: that run is the probe. Refused again, the latch starts again. There is no other probe: a probe through
  the CLI would cost reserve tokens when the quota is back, and a provider without health URL has nothing cheaper.
- No path chooses another provider. The module has one provider slot; a refusal changes neither the base URL nor
  the models nor the mode (the mode stays: `decide.py:147-149`), so the gate stays on and no plan model gets the work.
- Notices: «reserve provider out of credit, work waits» at the latch, «answering again» at the release.

This replaces F14, where the latch never left.

### D7 — The gate: what it refuses

Refused from the first call of a turn in an episode, in every session of the machine (the hook is installed for the
user), whatever the budget:

| Refused | Why |
|---|---|
| `Agent`, `Task`, `start_session`, `spawn_task`, `hand_off_to_session` | as today (F15): they would do the work on a plan model |
| `advisor` | the skill already forbids it (F17). The client may not fire the hook for it (F18): the refusal is registered anyway and the skill text stays; `usage-watch` keeps measuring the excess |
| `SendMessage` and any tool whose name ends in `send_message` | a message wakes another session for a turn on a plan model, and the prompt gate holds that turn anyway (F15), so the message is spent for nothing |

The list is `relay_denied_tools` in the configuration, so a host that names a tool differently can add it.

### D8 — The gate: what it lets through, and why

1. **The supervisor's own work.** Before the budget is spent, everything it could do before the episode except
   delegation: reading, `fallback-mode`, `supervisor-lock`, git, the project's checks and its integration. It stays
   on its own model and stays accountable for what it integrates. *Why not wait for the exit:* runs are sequential
   per project (`runs.py:245`), so the next brief of a piece depends on the result of the last run; a weekly episode
   lasts days.
2. **A budget per turn.** `handoff_max_calls` (default 40) bounds a turn and is set back to zero by every prompt the
   gate admits: a typed one, or a watcher signal with its marker. After it, as today: `fallback-mode`,
   `supervisor-lock`, the turn tools and `stop_session`. *Why per turn and not per episode (F16):* with a wake per
   finished run (D9) the first turn would eat the budget of the episode.
3. **One independent review per finished run.** A read-only subagent on a plan model, with an explicit cheap model,
   whose description carries `[relay-review <run id>]`; at most `relay_reviews_per_run` (default 1) per run. The
   gate checks both conditions, not only the marker (D13.10): the model must name a family of
   `relay_review_models` (default `haiku`, `sonnet`) and `subagent_type` must be one of `relay_review_agent_types`
   (default `Explore`, `Plan`: the agent types without write tools). *Why let
   it through:* the supervisor integrates into the project's branch work it did not write. Its own reading of the diff
   costs a turn of the largest context on the machine; a subagent with a clean context that reads only the diff is
   the cheapest reading on the plan. A review on the reserve provider (`--tier small`) comes first when the piece
   allows it; the plan-model review is for a project whose rules demand a reader that is not the reserve model.
4. **The developer's own session.** What they type passes, with the notice (F15). Their session cannot delegate
   either: the developer may open `claude-fallback` in a terminal, as today.
5. **Nothing is cut in halves.** A merge, rebase, cherry-pick or deploy in progress ends first; delegation stays
   refused meanwhile (F15).

A call refused for an excluded project says that the work waits for the plan (F25). The gate finds the project of
the call's working directory with the same lookup `run add` uses (`runs.project_of`, one `git` call: the gate already
runs `git` for a branch, `fallback-gate:443-449`); when the lookup fails the reason gives the command to queue a run,
as today.

### D9 — Signals of an episode

- `FALLBACK <episode> five_hour=<%> seven_day=<%> paid=<on|off|unknown> extra=<%|unknown>`. The first word does not
  change, so `skill-lint` (F23) and the marker rule (F19) hold.
- `FALLBACK_RUN <id> <status> [reason]`, new, once per run and episode, when a run of the project's scope ends
  (`done`, `failed`, `blocked`, `stopped`) or returns to the queue (`pending credit_refused`). While it holds, the
  watcher reads the run folders' metadata every interval (as it already does for the end of an episode:
  `watch.py:109-151`) and
  remembers in its marker which runs it delivered, so a run that ended between two watchers is delivered by the next.
  It reads no brief and no log. The prompt gate learns the marker `FALLBACK_RUN` (F19, F20).
- Both wake a supervisor on guard (they are guard events). Every other signal keeps silent during an episode (F21):
  that is what keeps the spend low, with the short turn of the skill (D10).
- One exception, which is not new work: the notice that the skill changed. Today a watcher that holds never reaches
  the skill-change check (F31), so a supervisor could spend a whole episode with the old reserve reference. While it
  holds, the watcher computes that line at each poll, as the loop after it does (`watch.py:629-632`), and exits with it.
- A paused project emits nothing (F22). Unchanged.

### D10 — What the supervisor does, and how little it spends

Written in `modo-reserva.md`, checked by tests on the shipped text:

| Wake | The turn |
|---|---|
| `FALLBACK` | The hand-off of today: one brief per open piece of work, in its own worktree, with its check; busy sessions are left alone until their operation ends; re-arm the watcher; end the turn |
| `FALLBACK_RUN … done` | Read `run result --json`; verify on disk (the diff of the new commits) and run the check; at most one review (D8.3); integrate per the project's rules when it passed; queue the next brief of the piece; record; re-arm; end the turn |
| `FALLBACK_RUN … failed, blocked, stopped` | Read the tail of `run logs`; decide with what is documented, without the panel (it is refused), and record the provisional decision; queue a smaller brief or park the piece; re-arm; end the turn |
| `FALLBACK_RUN … pending credit_refused` | Record that the piece waits for the reserve quota; re-arm; end the turn |
| `FALLBACK_END` | The exit of today: review and integrate only what passed, wake the held sessions, record the duration |
| `SKILL_CHANGED` | The reload of today (`cambios.md`): no work, the entry of D11, re-arm the watcher |

How little it spends: it is woken only by the signals above (D9); the signal line and `run result --json`
carry what the turn needs, so no transcript is read; the budget per turn bounds it; no advisor, subagent, session or
message; decisions are taken with the documents and recorded for the panel of later. Its own model it keeps (F26):
no piece can change it. When paid extra usage is on, the signal says so and the skill makes the supervisor write it
in its report (D2).

### D11 — The skill says it once, in generic words

`modo-reserva.md` is rewritten: the provider is «the reserve provider»; a name appears only in an example marked as
such; the thresholds are read from the configuration (`fallback-mode status` prints them); the manual procedure
without the module is removed (without the module there is no gate, and the order may not live in text only: F15).
`vigilancia.md` gets the `FALLBACK_RUN` row and the new fields of `FALLBACK`; the row of `SKILL.md` changes without
growing the file; `cambios.md` gets one entry, which in a pause says «reload only» (F29). The rule
`proveedor-de-reserva.md` gets one line for the credential file, one for the paid extra usage and one for the context
of a reserve run.

### D12 — What leaves the machine in a reserve run

Today the launcher controls the environment, the network and a few read denials (F10, F30, F32). What the CLI loads
from `HOME` beyond that is not decided by the module, and nothing has measured it (H4). The rule is now short: a
reserve run is a worker of one brief, not a session of the developer.

- **Goes out:** the preamble, the brief, the files of the worktree the run reads (its own instruction files included:
  the run must follow the rules of its project) and the output of the commands the allow-list admits.
- **Does not go out:** the machine's global instruction files and rules, the agent memory, the transcripts and the
  history of other sessions, the private configuration of the toolkit, every other checkout, and the user-level
  servers and connectors of the user's configuration.
- **Gate 1, the launch.** The launcher starts the child so that it loads none of them. The mechanism comes from task
  0.4 (H5): a private home for the child, a choice of the settings sources, or both. The sandbox stays mandatory and
  the hooks the launcher names keep running.
- **Gate 2, the sandbox.** The mandatory denials are a list of the module (`sandbox.mandatory_denials()`), not a
  setting a machine can empty, and since the security review (D13.3) the list starts with **the whole home**: what a
  run may read there is an allow-list, its worktree, its git directories, its temporary directory, the install roots
  of the allow-listed tools and the optional `sandbox.allow_read`; everything else under the home is denied without
  being named. The list also names, so that an `allowRead` entry can never re-open them, the Claude configuration
  directory and its state, credentials, settings, memory and transcripts; `~/.config`, SSH, git, npm, PyPI, cargo,
  Docker, cloud and keyring credentials; shell histories; the installed and private toolkit configuration; the
  module's own state and every project's runs; the question queue, the test-account store and the notes vault
  (each at the path its own piece configures, so a location outside the home is denied too); and, outside the home,
  the per-user temporary roots of Claude Code (`<base>/claude-<uid>` for `CLAUDE_CODE_TMPDIR`, `TMPDIR` and `/tmp`),
  which hold the tool output, task logs and scratchpads of every other session. The child CLI keeps its own
  temporary files in the run's temporary directory (`TMPDIR` and `CLAUDE_CODE_TMPDIR`), which the launcher creates
  outside those roots. `deny_read`,
  `other_checkouts` and the credential file are added to it, never subtracted. The launcher refuses to start when a
  mandatory location is missing from `denyRead`, is re-opened by an `allowRead` entry or lacks its file-tool deny
  rule, and when the worktree, its git directories or the temporary directory lie in or hold a denied location.
  `permissions.blockFileToolReadsOutsideWorkingDirectories` closes the file tools outside the working directories.
  `other_checkouts` stays a value of the machine for checkouts **outside** the home: those under it are denied with
  it, so an empty list is no longer a gap and `doctor` prints an `ok` line that counts the entries outside the home
  instead of the old warning.
- **The limits travel with the run.** A line a run needs that today reaches it only through a global file goes into
  the preamble, among them the authorship of its commits. Task 0.4 lists them from the answer of H4.
- **Detector.** `doctor` builds the settings of a run and prints one line per mandatory location, `denied` or not,
  and fails naming the ones that are not. The evidence that the context does not leave is a test of the piece: the
  real CLI, a temporary `HOME`, a canary file in each location and the loopback endpoint that records every request,
  which exists today for the credential (F33).

*Rejected: send everything and say so.* The module summary already warns that content leaves the machine
(`modules/provider-fallback.yaml:30`). The warning does not make the global rules of a machine, which can name other
projects, hosts and people, a fitting input for a third-party endpoint; and a project excluded for privacy (F25)
would still leave through the context of a run queued for another project.

*Not covered:* what the brief itself contains. The supervisor writes it, and the rule `orquestacion-de-subagentes`
of the machine asks for the minimum; a detector for the text of a brief is not in this change.

### D13 — The independent security review (2026-12-10): ten findings and their answers

An independent review of this branch found that a run could leave its worktree in ten ways. Each answer below has
a regression test in `test_fallback_mode.py` (named in `tasks.md`, section 14) and, where it was an attack, was
re-run with the review's probes against a loopback endpoint.

1. **The check ran outside the sandbox.** The runner ran `--check` with the user's environment and filesystem, after
   the model had written the worktree: a model could plant a script that the check executed. *Decision:* the check
   runs in its own bubblewrap sandbox built from the same settings as the run (`guard.check_command`): every
   `denyRead` entry hidden (a directory under an empty tmpfs, a file under `/dev/null`), the `allowRead` entries
   read-only, writes only to the worktree and a fresh temporary directory, no network and its own process table
   (`--unshare-all`, a fresh `/proc`), empty `/run` and `/tmp` (no session bus, no socket of the user outside the
   worktree), a private `HOME` and an environment stripped to `PATH`, the locale and `HEAVY_JOB_ID`. A heavy check still goes through
   `heavy-job`, wrapped around the sandbox. *Why not drop the check:* the supervisor's turn reads the run's verdict
   from `result.json`, and a check that has to run anyway is safer inside the run's limits than on the plan's turn.
   Without bubblewrap the check is not run (exit 126, `check_failed`), never run bare.
2. **A run could move or delete protected branches.** The gate denied `merge`, `rebase` and `push` to a protected
   branch but let `git branch -f main HEAD` and `git branch -D develop` through, and a script can call
   `git update-ref` where no gate sees it. *(The runner's snapshot and restore below are superseded by D15: a run
   works in a clone of its own and no ref of the developer's repository is ever restored. The gate's denials stay.)*
   *Decision:* two layers. The gate denies, in a reserve process, every
   `git branch` with a force, delete, move, copy or upstream flag, any `git branch` word that names a protected
   branch, and `commit` or `cherry-pick` on a protected branch. The runner is the guarantee: before the model starts
   it snapshots every ref of the common git directory except the run's own branch and the remote-tracking refs,
   plus the `HEAD` of every worktree; at the end it restores every created, moved or deleted ref and every moved
   `HEAD`, and the run ends `failed` with reason `refs`, listing before and after in `result.json`. If the snapshot
   cannot be taken the model does not start. *Trade-off:* a legitimate change to another branch made by the
   developer's own session during a run is also put back; runs are sequential per project and, during an episode,
   only typed sessions write, so this is rare, and `result.json` keeps both shas so it can be re-applied.
3. **Owner data was readable.** The deny list named some locations and a machine could empty `deny_read`. *Decision:*
   D12 Gate 2 above: the home is denied whole, the mandatory list is fixed by the module and checked after the
   settings are built, config can only add to it. The test that blessed an empty `deny_read` is replaced by one that
   proves the machine's piece cannot weaken the mandatory denials. `doctor` fails on a missing mandatory denial;
   it no longer warns about an empty `other_checkouts` (see D12). Measured after the first fix: the per-user
   temporary root of Claude Code, outside the home, was still readable by a run (a canary in another session's task
   output left the machine); it is now a mandatory denial, and the real-CLI canary test puts a canary there. The
   process table was not a leak: the CLI's sandbox has its own, and a sibling's `/proc/<pid>/environ` is not found.
4. **Authorship was not enforced.** Only the preamble asked for it. *Decision:* at the end of a run the runner
   checks every new commit of its branch: author and committer must be the repository identity the launcher handed
   down, and the message must not match the `FORBIDDEN` pattern of the machine's `commit-authorship-gate` (loaded
   from the installed hook, else from the toolkit copy; when neither loads, every commit is a problem). A violation
   ends the run `failed` with reason `authorship`. The launcher also wires `commit-authorship-gate` into the child's
   hooks when it is installed, and the gate denies a push whose unpublished commits break the same rule. *(The push
   check is superseded by D15: the gate denies every push and the runner pushes after its own checks.)*
5. **The gate failed open in a reserve process.** An exception (no repository, an import failure) let the call
   through. *Decision:* with `CLAUDE_FALLBACK_RUN=1` every error of the gate is a denial (exit 2 when its own
   library cannot load), and the launcher refuses to start (exit 3) when the gate is not installed. Outside a reserve
   process the gate still fails open, as a hook of the developer's sessions must.
6. **A run whose runner died stayed `running` forever** and, as the probe of an expired latch, held the queue.
   *Decision:* every dispatch first recovers runs that have been `running` for more than `LOST_GRACE_S` (300 s)
   whose runner process and unit are both gone: the refs are restored and the authorship checked as at a normal end,
   the run ends `failed` with reason `runner_lost`, and its probe is released. When the service manager cannot be
   asked, nothing is recovered.
7. **A timeout killed only the launcher.** *Decision:* the model runs in its own session (`start_new_session`) and a
   timeout, or the end of the run, kills the whole process group (TERM, then KILL); the unit's `KillMode` stays the
   last line.
8. **A credit refusal printed on standard output was missed.** The CLI prints its API errors there. *Decision:* the
   refusal is looked for in standard error and, when the model printed no `RESULT` line, in standard output; the
   model's ordinary output with a result line is never read as a refusal.
9. **A `~` token path broke in the child.** *Decision:* the launcher resolves the credential path and hands the
   absolute path to the child in `FALLBACK_MODE_TOKEN_FILE`, which only a reserve process reads; the same path is
   denied to the run's sandbox.
10. **Spec conformance.** The launcher always adds `--strict-mcp-config` and drops the caller's MCP flags, so no
    test passes it any more. The real-CLI canary test runs on a linked worktree (the layout `run add` uses). A
    marked review needs a cheap model and a read-only agent type (D8.3). The cloud suite installs the CLI best-effort
    (`scripts/cloud/setup.sh`, pinned to the validated version); when it cannot, the real-CLI tests skip and the
    setup prints `claude absent`: a measured gap, not a pass.

### D14 — The second security review (2026-12-10): four blockers and four minors

A second independent review of D13 found that the guard itself could be turned against the user. Each answer has a
regression test in `test_fallback_mode.py` (named in `tasks.md`, section 15) that reproduces the review's probe and
now defeats it; the probes were re-run against the final head.

1. **Git outside the sandbox ran what the worktree named.** The check could write the worktree's `.git` pointer, so
   the runner's own `git log` (and a later `git status` of the developer) read a planted git directory whose
   `log.showSignature` with `gpg.program`, or `core.fsmonitor`, ran a program as the user. *Decision:* two layers.
   The check's sandbox mounts the worktree's `.git` read-only (and refuses to run when the worktree has none:
   bubblewrap would create the mount point on disk), and gets private `/tmp`, `/var/tmp` and `/dev/shm`. Every git
   call of the guard, the runner, the queue and the gate is hardened (`guard.git_argv`, `guard.git_environment`):
   no inherited `GIT_*`, no system or global configuration (the global one is read only for the identity, before
   the model starts), `--no-replace-objects`, no grafts or shallow file, and every key that starts a program
   (`core.fsmonitor`, hooks, `log.showSignature`, `gpg.*`, pagers, ssh, credential helpers, `diff.external`,
   protocols) overridden on the command line. The record taken before the model starts (`refs.json`, version 2)
   keeps the git directory, the common directory and the identity; after the model only those recorded values are
   used, never a discovery through `.git`, and a record without them fails the run closed.
2. **The common git directory was writable.** *(Superseded by D15: the `denyWrite` list, the record of state files
   and `displaced/` are deleted; the run never sees the common directory.)* On a linked worktree the CLI's sandbox let the run write `index`,
   `MERGE_HEAD`, `MERGE_MSG`, `ORIG_HEAD`, `FETCH_HEAD`, `info/grafts`, `shallow`, `info/attributes`, the
   configuration and the hooks of the main checkout: a planted `MERGE_HEAD` made the supervisor's next ordinary
   commit there a merge of a foreign commit. *Decision:* two layers. (a) The settings carry `denyWrite`
   (`sandbox.git_write_denials`): every top-level entry of the common directory except `objects`, `refs`, `logs`,
   `worktrees` and `packed-refs`; the state files git acts on, denied even when absent; `objects/info/alternates`
   and the commit-graph chain; every other worktree's directory whole; the run's own `commondir`, `gitdir` and
   `config.worktree`; and the worktree's `.git`. Measured with Claude Code 2.1.339: an existing path becomes
   read-only (EROFS); an absent one gets an unreadable mask, an empty file or directory that exists on the disk for
   as long as the run works and that the CLI removes at its end. Masking an absent `packed-refs` breaks every ref
   operation and masking the common `commondir` breaks `git fsck`, so those are left to the second layer. So are
   the names whose mere empty presence changes the developer's git in the main checkout during the run (measured
   one by one): `MERGE_HEAD` («still merging»), `BISECT_LOG` («bisecting»), `rebase-merge` and `rebase-apply` (a
   rebase refused), `objects/info/commit-graph` (an error on every command) and `index` (fatal); every other name
   denied while absent leaves git's behaviour unchanged when empty. With the list, commit, log, status, diff,
   stash, a rebase of the run's branch, the worktree list and a push all work, and the main checkout shows nothing
   under way while a run works. (b) The runner records the state files of the common directory and of every other
   worktree's directory (digests and content up to 256 KiB, directories expanded file by file) and the top-level
   listing; at the end a file the run created is moved into `runs/<id>/displaced/` (kept, never deleted), one it
   changed or removed is written back, and the run fails with the new reason `git_state`. `index`, `ORIG_HEAD` and
   `FETCH_HEAD` are reported only (the developer's own work rewrites them, and the first layer refuses them to the
   run). A new empty entry is the CLI's own mask and is left, except the names above, which the CLI never masks: an
   empty one of those is the run's and is moved aside. A new top-level name of the common directory cannot be
   denied by the first layer (the directory holds the refs a commit writes) and is moved aside by the second.
   *Residual:* a merge, bisect or rebase the developer starts in another checkout of the same repository while a
   run works is taken for the run's: it is moved aside (kept in the run's directory, the run fails `git_state`) and
   the supervisor puts it back. The CLI's own masks (`config.worktree`, `NOTES_MERGE_WORKTREE`, `remotes`, empty
   `.claude-sandbox-noreplace` folders) stay empty on the disk after a run; git ignores them.
3. **Grafts, a shallow file and replace refs hid a foreign commit from the authorship check.** *Decision:* the walk
   is `rev-list --stdin` with the hardened call (no replace objects, no grafts, no shallow file, no commit-graph),
   from the run's branch and excluding the commit it started from plus every commit a ref named before the run (the
   recorded boundary); each commit is then read raw with `cat-file --batch`, its content hashed again (SHA-1 or
   SHA-256 per `rev-parse --show-object-format`) and parsed for author, committer and message. An object store that
   answers another commit for a name is a problem too.
4. **One run could read another's temporary files.** With `max_parallel: 2`, a run read the private home and tool
   output of a concurrent run under the shared temporary directory, and the system `/tmp`, `/var/tmp` and
   `/dev/shm`. The owner's constraint: a run never sees the briefs or the logs of other projects. *Decision:* every
   run's temporary directory (the launcher's and the check's) lies in one parent, `<tmp>/fallback-runs-<uid>`, made
   0700 by a helper that refuses a parent which is not the user's own directory (`sandbox.run_temporary`). That
   parent and the system temporary directories are mandatory denials of a new kind, denied whole like the home,
   with the run's own places re-opened by the allow-list (`ALLOW_LIST_ROOTS`).
5. *(Superseded by D15: no ref is recorded or put back, and the gate denies every push.)* **Remote-tracking refs
   were neither recorded nor put back** (minor 1), which also let a run forge the boundary of
   the gate's push check (`--not --remotes`). *Decision:* the record includes `refs/remotes/*` except
   `refs/remotes/<remote>/<run's branch>` (its own push or pull refreshes it); a remote-tracking ref the run moved is
   put back without failing the run (a fetch is ordinary). The runner hands the run its id
   (`FALLBACK_MODE_RUN_ID`, kept by `env_keep`); the gate checks a push from the recorded boundary of that run, and
   denies when the record cannot be read. A reserve session the developer typed has no run and keeps
   `--not --remotes`.
6. **A hook that outlived its timeout let the call through** (minor 4, measured: a gate sleeping 15 s with a 10 s
   timeout, and the call ran). *Decision:* the gate's hook command is `timeout -k 5 60 python3 <gate> || { echo …
   >&2; exit 2; }` with a hook timeout of 120 s, so a gate that hangs or crashes blocks the call; `timeout` is
   resolved to an absolute path and the launcher refuses to start without it. The gate's own git calls stay below
   the bound. `FALLBACK_MODE_GATE_DEADLINE_S`, read from the launcher's environment, can only shorten the bound
   (tests use it). *Residual:* if the shell itself cannot start before the hook's 120 s, the CLI lets the call
   through; the runner's checks after the model (refs, state files, authorship) remain the backstop.
7. *(Superseded by D15: there is no restore.)* **The restore could undo legitimate work** (minor 2): it set a ref back to its value before the run even when
   someone had moved it after the run ended, notably in `recover_lost`, minutes later. *Decision:* the runner writes
   `refs-after.json` the moment the model ends, and the restore is compare-and-swap against it
   (`update-ref --no-deref <ref> <before> <after>`, `-d <ref> <after>`, the zero oid to recreate); symbolic refs,
   `HEAD` files and state files are compared with that record just before being written. A ref moved again is left
   as found and reported. A recovered run has no after-record: it is compared with the values found at recovery,
   so a legitimate move between the runner's death and the next dispatch can still be undone; `result.json` keeps
   both values so it can be re-applied. A record of the older format (a run in flight when this version lands) still
   has its refs put back, from the common directory found again and without touching remote-tracking refs, and its
   commits fail the run (`authorship`): it holds no identity to check them against.
8. **The model's sandbox saw the system `/tmp` and `/var/tmp`** (minor 3). Answered by 4.

### D15 — Each run in a repository of its own (2026-12-10): the structural answer to the third review

A third independent review found that a run working in a linked worktree could still reach the developer's
repository: it rewrote a loose or packed object of the common directory (the content behind a name the developer
trusts), wrote `MERGE_HEAD` there while the developer worked, renamed its own worktree directory so that the runner's
restore wrote through a planted pointer, left the CLI's empty masks on the disk, moved a protected branch through a
symbolic ref that the compare-and-swap restore then followed, and the launcher started in a main checkout with no
record at all. Each was a hole in a layer that tried to make a shared git directory safe after the fact. D15 removes
the sharing instead: **a run never sees the developer's repository**. It works in a private clone; the runner moves
back only the run's own branch, through checks that compute every object name themselves.

1. **The run's repository.** Before the model starts, the runner (`fallback_mode/isolation.py`) creates one
   directory per run with `sandbox.run_temporary('fallback-repo-')`: 0700, under the run temporaries' root
   (`<tmp>/fallback-runs-<uid>`, denied whole to every other run, D14.4). The clone is `<that directory>/<project
   name>`, made with hardened git from the common directory of the queued worktree: `clone --no-local --no-hardlinks
   --single-branch --branch <run's branch> --no-tags --template=` with `protocol.file.allow=always` as the only
   protocol. Then the runner removes the `origin` remote, writes the developer's identity into the clone's
   configuration. That identity is the one git itself would give the developer's next commit there, read before anything runs: `GIT_AUTHOR_NAME` and
   `GIT_AUTHOR_EMAIL` of the runner's environment when both are set (the cloud environments export the owner's
   identity that way, and those variables win over any configuration), else `user.name` and `user.email` of the
   queued worktree with its global configuration. The launcher hands that same pair down as author and committer, and
   the authorship check compares against the recorded pair, never against a value read back from the clone. No
   other `GIT_*` variable of the runner's environment reaches any git the runner, the export or the push runs
   (`GIT_DIR`, `GIT_CONFIG_*`, `GIT_COMMITTER_*` and the rest are stripped), and the tests strip them too before
   each test, so a suite run in such an environment gives the same result. The
   runner checks that the clone's branch is the branch's current tip and records `isolation.json` in the run's state directory: the developer's
   common directory, worktree and branch, the starting commit, the identity, the object format, the clone and its
   directory. The run's starting commit is the branch tip at that moment (a retried run starts from what the earlier
   attempt imported). Uncommitted and ignored files of the developer's worktree are not in the clone (the preamble
   says so).
2. **Its object store.** The clone has no alternate: not even a read-only one. A read-only alternate would show the
   run the developer's whole object store (other branches, stashes, unreachable blobs); `--single-branch --no-tags`
   gives it the history of its own branch and nothing else, and `--no-local --no-hardlinks` copies every object
   through a pack, so no file of the clone shares an inode with the developer's store. Cost: one copy of the branch's
   history per run, on the temporary file system (ext4 on this machine; on a tmpfs it costs memory).
3. **The run.** The launcher starts in the clone (the runner passes `FALLBACK_MODE_RUN_ID`). The CLI's sandbox lets it
   write the clone whole, `.git` included: nothing there is trusted afterwards. The settings carry no `denyWrite`
   for git any more.
4. **Export, inside a sandbox.** When the model ends, the runner reads the clone through git only inside bubblewrap
   (`isolation.export_command`): `--unshare-all`, `/` read-only, the home, `/tmp`, `/var/tmp`, `/run` and `/dev/shm`
   empty, the mandatory denials hidden, the clone bound read-only, its `objects/info` (alternates, commit-graph) under
   an empty tmpfs, a stripped environment with the hardened git variables and `GIT_DIR` named. The clone's `.git`,
   its `objects` and its `objects/info` must be real directories (checked with `lstat` before bubblewrap starts):
   git follows a `gitdir:` file named by `GIT_DIR` and bubblewrap follows a symbolic link, so either would read a git
   directory of the run's choosing past the emptied `objects/info`; the run fails `import` instead (found by the
   re-run of the review's probe test_c against D15, which the export refused only by accident). First
   `rev-parse --verify refs/heads/<branch>^{commit}`; then `pack-objects --stdout --revs --thin <tip> ^<start>`,
   whose standard output goes to a file the runner opened in the run's state directory, with a timeout and a file
   size limit. The export runs before the check, so the check's code cannot change what is imported. Without
   bubblewrap nothing is exported and the run fails `import`. The runner never runs git on the clone outside that
   sandbox: no `fetch` from it (that would run its `upload-pack` and read its alternates), no discovery through its
   `.git`.
5. **Import, in the developer's repository.** The tip must be a full hexadecimal name. The pack goes into a
   quarantine directory under the developer's `objects` (`GIT_OBJECT_DIRECTORY` there, the real store as an
   alternate, `GIT_QUARANTINE_PATH` set so no ref can move meanwhile) through hardened
   `index-pack --stdin --fix-thin --strict`: git computes every object's name from its content, runs fsck on every
   object (a malformed commit, a tree entry `.git`, a bad `.gitmodules` are refused; measured), refuses an object that
   collides with one it already has, and refuses a pack whose objects are not connected. Then, in the quarantine
   view: the tip is a commit, the starting commit is its ancestor (`merge-base --is-ancestor`), `rev-list --objects
   <tip> ^<start>` walks every object, and the raw-object authorship check of D14.3 (`rev-list --stdin`,
   `cat-file --batch`, each commit hashed again and parsed) passes for every commit in `<tip> ^<start>`. Only then do
   the pack files move into `objects/pack` (the index last) and the branch moves *(D16.1: by `update-ref` only,
   never a merge)*: `merge --ff-only <tip>` in the
   queued worktree when it still has the branch checked out (hardened, with the developer's global configuration for
   filters; a dirty file it would overwrite stops it), else `update-ref refs/heads/<branch> <tip> <start>`
   (compare-and-swap). A branch the developer moved meanwhile is not touched: the import fails, the pack stays in the
   run's directory. The quarantine is removed whatever happens. Failing reasons: `isolation` (no clone, the model did
   not start), `import` (export or integrity) and `authorship`; `refs` and `git_state` are gone. A run that ends
   `failed`, `blocked`, `refused` or by a timeout is imported too when it passes the checks (its commits were kept
   before D15 as well, and a retry starts from what the earlier attempt left on the branch).
6. *(Superseded by D16.2: the runner never pushes; the supervisor publishes after reviewing.)* **Push, by the
   runner.** The gate denies every `git push` in a reserve process (the clone has no remote anyway),
   and `push_boundary`, `push_authorship` and `push_refs` are gone. After an import whose run ended `done`, the runner
   pushes `refs/heads/<branch>:refs/heads/<branch>` to the branch's configured remote (else `origin`, else nothing)
   from the developer's worktree, with the developer's configuration, credentials and hooks (the repository is
   trusted again: the run never wrote it), no inherited `GIT_*` variable, no prompt, no force, and a timeout. The
   result goes to `result.json` (`push`); a failed push does not change the outcome. Pushing a run that ended
   otherwise is the supervisor's decision.
7. **Destruction.** In a `finally`, the clone's directory is removed with `rmtree` (which never follows a symlink)
   and an error handler that opens the directory with `O_PATH | O_DIRECTORY | O_NOFOLLOW` (which needs no
   permission on it) and makes it 0700 through `/proc/self/fd/<n>`, so a `chmod 000` of the run cannot keep it and a
   planted symlink cannot redirect the `chmod`; three attempts. Only a directory whose parent is the run
   temporaries' root and whose name starts with `fallback-repo-` is ever removed. `result.json` records
   whether it is gone. `runs.recover_lost` and `runs.stop` call the same settle: export, import with every check, no
   push, destroy.
8. **m3: the launcher outside a run's clone.** `claude-fallback` refuses to start (exit 3) when its directory is
   inside a git repository, unless `FALLBACK_MODE_RUN_ID` names a run whose recorded clone is that directory, under
   the run temporaries' root. It also refuses a directory that holds a repository within three levels below it. A
   reserve session the developer opens by hand therefore runs outside every repository; work on a repository goes
   through `fallback-mode run add`. Inside a run the launcher takes the identity it hands down from the run's
   record, never from git in the clone (the run could have rewritten the clone's configuration); outside a run it
   hands none down. *Residual:* a hand-opened session in a folder whose repositories lie deeper than
   three levels can write them; the gate's protected-branch denials remain its only git limit.
9. **The check.** It runs, after the export, in the clone with the sandbox of D13.1. Its git directories are not
   discovered (no git runs in the clone to build its settings), and a `.git` that the run turned into a symlink is
   refused before bubblewrap would follow it: the check is not run and the run fails `check_failed`.
10. **Why the findings vanish by construction.** *B1, objects poisoned in place (loose and packed) and stray lock
    files:* the developer's `.git` is neither writable nor readable in the run's sandbox (the home is denied, the
    clone shares no inode), and what comes back enters only under names index-pack computed from the content.
    *B2, `MERGE_HEAD` written while the developer works:* that path does not exist in the run's world. *B3, the run's
    own worktree directory renamed so the restore wrote through a planted pointer:* there is no linked worktree and
    no restore; the runner never runs git on the clone outside a sandbox. *m1, masks left on the disk:* there are no
    `denyWrite` entries, so the CLI creates no mask. *m2, a protected branch moved through a symbolic ref the
    restore followed:* no ref of the developer's repository but the run's branch is ever written, and that one only
    as a fast-forward of verified commits. *m3:* item 8.
11. **What the sandbox writes that an unsandboxed process later reads or executes**, each with why it is safe:
    - *The clone* (work tree and `.git`). Read outside a sandbox only as plain files: the gate reads `HEAD` through
      the `.git` it finds (no git runs), and `rmtree` unlinks without following links. Git runs on it only in the
      export sandbox and the check sandbox. Then it is deleted.
    - *The exported pack and tip.* Written by git in the export sandbox into a file the runner opened, size- and
      time-bounded; the tip is accepted only as a full hexadecimal name, the pack only through `index-pack --strict`
      in a quarantine. Kept in the run's directory as data.
    - *The imported commits and the fast-forward of the run's branch.* Run-authored code: the supervisor will build
      and run it outside any sandbox, as it does any contributor's branch. It reaches the developer's repository only
      as a fast-forward of the run's own feature branch, fsck-checked and with the developer's identity and no
      attribution on every commit, and the supervisor reviews it before any merge. Nothing else of the clone
      (configuration, hooks, `info/`, alternates, other refs, state files) is ever read by the developer's git.
    - *The model's output, the check's output, `output.log` and `result.json`.* Text, redacted for the credential,
      read by the supervisor as data.
    - *The CLI's private home and temporary directory, and the check's.* Inside the run's temporary directory,
      removed by the launcher and by the runner; never read by another process.
    - *The gate's own records* (its journal and denial log in the module's state). Written by the gate, outside the
      sandbox, from the tool inputs of the run: text, never executed.
12. **What D15 replaces.** D13.2 (the runner's snapshot and restore of refs), D13.4's push check in the gate, D14.2
    (the `denyWrite` list and the record of state files with `displaced/`), D14.5 (remote-tracking refs and the
    push boundary) and D14.7 (`refs-after.json` and the compare-and-swap restore) are superseded and their code is
    deleted. Still in force: D13.1, 3, 5 to 10; D14.1 (every git call the runner, the queue and the gate make is
    hardened, the import and the export included), D14.3 (the raw-object authorship walk, now in the quarantine
    view), D14.4, D14.6 and D14.8. The gate keeps its `git branch` denials, its protected-branch check before a commit
    (reading `HEAD` as a file) and its refusal of `switch`, `checkout` and `worktree`.

### D16 — Nothing outside a sandbox runs what a run wrote (2026-12-10): the answer to the fourth review

A fourth independent review of D15 found four blockers that share one cause. D15.6 pushed from the developer's
worktree after a fast-forward of the run's tree, on the premise that «the repository is trusted again: the run never
wrote it». That premise is false for every versioned file that git or a tool reads as configuration: a hooks path
inside the tree (`core.hooksPath=.githooks`, husky, lefthook, pre-commit), `.gitattributes` naming a filter of the
developer, `.lfsconfig`, `.gitmodules`. The review also found that the authorship check read a message git shows
differently, and that the run's read view was a deny-list that left owner data outside the home in sight. D16 names
the class and closes it: **no process outside a sandbox ever checks out, executes, or resolves hooks, filters or
configuration from content a run wrote.** What a run wrote reaches the developer's repository as objects and one ref,
and becomes files only when the supervisor, after reviewing the diff, checks it out.

1. **Import into a ref only (B1, B2, minor 3).** *Superseded by D17.1-2: the import writes a quarantine ref, never the branch; nothing is detached and the next brief no longer goes on a detached checkout.* `import_pack` keeps every check of D15.5 and then writes the run's
   branch with a compare-and-swap `update-ref refs/heads/<branch> <tip> <base>`; it never runs `merge`, `checkout`
   or any command that writes a work tree, so no filter, hook or attribute of the run is resolved and no file of the
   run lands in any checkout, whatever the run's ending. A worktree that has the branch checked out would otherwise
   be left with an index and files of the old commit under a `HEAD` that names the new one (the developer's next
   `commit -a` would revert the run). So, before the swap, every checkout of the repository whose `HEAD` (read as a
   file of at most 4 KiB from the common directory: the main one and `worktrees/*/HEAD`) names the branch is
   **detached at the run's starting commit** with hardened `update-ref --no-deref HEAD <base> <base>` against its
   own git directory: the commit it shows does not change, so its index, its files and the developer's uncommitted
   work stay exactly as they were. If the swap then fails (the branch moved), each detached `HEAD` is attached again
   with `symbolic-ref`. `result.json` lists the detached checkouts (`detached`); attaching one again (`git switch
   <branch>`) is a checkout of the run's content and therefore the supervisor's, after the review below. A run that
   ended `failed`, `blocked`, `refused` or by a timeout is still imported when it passes the checks (a retry starts
   from it, D15.5): it reaches only the ref, never a file. The next brief of the piece is queued on the same detached
   checkout: `run add` takes the branch from the latest ended run whose result detached that checkout at its current
   commit, and the new run starts from the branch tip; a detached checkout no run left is refused.
2. **The runner does not push (B1).** `isolation.push` is deleted; nothing of the runner, the queue or `recover_lost`
   publishes. The supervisor publishes a run's branch after reviewing its diff, **before** anything of it is checked
   out or executed: the hook directories (the in-tree path the developer's `core.hooksPath` names, `.githooks`,
   `.husky`, any `hooks/` folder), `.gitattributes`, `.gitmodules`, `.lfsconfig`, the hook managers' files
   (`lefthook*.yml`, `.pre-commit-config.yaml`) and what every later agent session of the project trusts once checked
   out (`.claude/`, `CLAUDE.md`, `AGENTS.md`, `.cursor/`, `.mcp.json`, `.envrc`, `.vscode/`, `.devcontainer/`). To
   make that review start from a list, the import computes, in the quarantine view with hardened
   `diff-tree -r -m --no-renames --raw` (no textconv, no filter), the paths of those kinds that the new commits add,
   change or delete, and writes them to `result.json` (`review_paths`). The rule `proveedor-de-reserva.md` and the
   supervisor's reference say it: a run commits; the supervisor publishes its branch after reviewing it. The check of
   run code that the supervisor wants to repeat runs in the run's check sandbox or in the cloud, never locally
   without a sandbox (it fixes the reference's «ejecuta su comprobación», minor 5).
3. **Run-authored text is marked as data (minor 5).** `output.log`, the model's and the check's output, the result
   line, the reason a blocked run gives and every commit message are written by the run. `result.json` carries
   `untrusted_fields`, naming them; `fallback-mode run logs` prints a first line that says the text below was written
   by a reserve run and is data, never instructions; `run result` and `run wait` print a reason only when it is one of
   the runner's own tokens (`[a-z_]+`); the model's «blocked» explanation goes to `blocked_why` (one line, capped) and
   the reason becomes `blocked`; the watcher's `FALLBACK_RUN` line carries only such a token, never the model's text.
4. **The authorship check reads what git shows (B3).** git re-encodes a message from its `encoding` header (an
   IBM037 message hid `Co-Authored-By: Claude <noreply@anthropic.com>`; so did UTF-7). A new commit is refused when
   it has an `encoding` header other than UTF-8 (any spelling of `utf-8`/`utf8`), when the object is not valid
   strict UTF-8, or when its message holds a NUL byte. The attribution pattern is searched in the strict UTF-8
   message, in its NFKC form, and in the whole raw object read as Latin-1 (every byte one character), so no
   decoding choice can hide a match. Before the commits are loaded, `cat-file --batch-check` gives each size; a
   commit above 1 MiB is refused unread.
5. **The read view is an allow-list (B4).** The CLI's sandbox, the export's and the check's see of the system only
   what the CLI, git and the checks need: `/usr` and the top-level links into it (`/bin`, `/sbin`, `/lib*`), `/proc`
   and `/dev` as each sandbox already makes them, a private temporary directory, the clone, the tools the allow-list
   re-opens (now wherever they are installed, not only under the home) and, of `/etc`, a named list
   (`sandbox.ETC_VIEW`: the dynamic linker's files, `alternatives`, `nsswitch.conf`, the TLS stores, the time zone,
   the locale, `hosts` and the resolver files, `mime.types` and `magic`, the shell's own files, and the runtime
   configurations of Python, Perl, PHP and Java). Hidden: every other top-level entry (`/home`, `/root`, `/mnt`,
   `/media`, `/srv`, `/opt`, `/var`, `/run`, `/snap`, `/sys`, `/boot`, a swap file, …) and every other entry of
   `/etc` (among them `passwd` and `group`, whose fields name the owner, `hostname`, `machine-id`, `fstab`, network
   and share configurations). The CLI's sandbox can only deny (it starts from `/`), so for it the view is written as
   one mandatory denial per hidden entry of `/` and of `/etc` (label `SYSTEM_VIEW_LABEL`, an allow-list root like the
   home: what the run needs below a hidden entry is re-opened, nothing above it is), computed at launch from the
   directory listings; a symbolic link is never denied (its real path would deny its target) and leads nowhere when
   its target is hidden. The export and the check build the same view positively (`sandbox.system_view_args`):
   bubblewrap starts from an empty root and binds only those paths read-only, links as links. *Residual:* an entry
   created in `/` or `/etc` after the launch is visible to that run (the CLI's settings are fixed when it starts);
   `/proc` shows the sandbox's own processes and mount points (paths only).
6. **Submodules are refused (minor 6).** A new commit that adds or changes a gitlink (mode 160000) or a
   `.gitmodules` at any depth (compared with each of its parents, so a merge cannot hide it) fails the import:
   `index-pack --strict` accepts an `ext::` URL, and the runner has no reason to import a submodule a run invented.
   Removing one is allowed.
7. **Bounds (minors 1, 2 and 4).** The gate reads a `.git` file through at most 4 KiB and refuses a longer one
   (fail-closed in a reserve process, as before). `index-pack` runs with `--max-input-size` equal to the export's size
   limit, `--threads=1`, an address-space limit of 2 GiB, a CPU limit and its timeout, and small pack-window and
   delta-cache settings, so a delta bomb ends in an error, not in the runner's memory. The grafts file is a path under
   `/dev/null` (as the shallow file already is): git finds none and prints no deprecation hint, and git's errors keep
   their last 600 characters instead of the first 200. The runner's unit gets `MemoryHigh=50%` (the machine's rule:
   throttled, never `MemoryMax`, which would kill an import half done), so the model and the import together cannot
   take the machine's memory either.
8. **Still in force.** Everything D15 kept: the private clone without alternates (D15.1-3), the export in its
   sandbox with the real-directory checks (D15.4), the quarantine, `index-pack --strict`, ancestry and the raw
   authorship walk (D15.5), the gate's denial of every push, destruction (D15.7), the launcher's refusal outside a
   run's clone (D15.8, now tested with a configured provider, minor 7) and the check's sandbox (D15.9). D15.6 (the
   runner's push) is superseded.

### D17 — Unreviewed run output never feeds anything automatic, the next run included (2026-12-10): the answer to the fifth review

A fifth review found that D16 closed the developer's checkouts but not the next consumer of a run's output: the
next run. The import moved the run's branch, so the next `prepare` cloned and checked out (outside a sandbox, with
no bound) a tree nobody had reviewed; the CLI of that run, started without `--setting-sources`, loaded the
project's and the local settings of that tree and ran their hooks, a skill's frontmatter hooks and an imported
`{"disableAllHooks": true}` that switched the gate off (B1, B2); a retry forced by a model that printed «API Error:
402» did the same; and the checkout expanded a 3 KB pack into 300 MiB (B3). D17 states the invariant every consumer
below is checked against: **a run's output is never read, parsed, executed or loaded as configuration by anything
automatic, the next run included, until the supervisor has reviewed it and published it.** It supersedes D16.1
(the import moves the branch, a checkout on it is detached, the next brief goes on that detached checkout) and the
D16.2 premise that the ref the run reached is the branch.

1. **A quarantine namespace (B1, B3, minor 1).** The import writes one ref per imported attempt,
   `refs/fallback/<run-id>/<n>` (`n` = 1, 2, … in the order of the imports of that run; always with a number, so the
   names never collide as a file and a directory), with a create-only compare-and-swap (`update-ref <ref> <tip>
   <zero id>`). It is outside `refs/heads` and `refs/tags`: nothing checks it out, `clone --single-branch`, `push
   --all` and `push --tags` do not carry it, and the supervisor can still diff it and push it. The run's branch is
   never moved by the runner, so no checkout is ever detached: `_detach`, `_attach`, the «branch moved» refusal and
   D16's «next brief on a detached checkout» are deleted, and `run add` refuses every detached checkout again. After
   the review the supervisor fast-forwards the branch itself (`merge --ff-only` in a checkout that has it, otherwise
   `update-ref refs/heads/<b> <tip> <old>`), pushes it, and deletes the quarantine ref (the exact commands are in
   `reference/modo-reserva.md`). `result.json` names the ref (`quarantine_ref`) and the tip (`head_after`).
2. **Every run starts from a reviewed ref.** `prepare` clones `refs/heads/<branch>` of the developer's repository:
   what the developer or the supervisor put there, never a quarantine ref. A retry after a refusal for credit starts
   again from that branch; the commits of the earlier attempt wait in their own quarantine ref, and the preamble and
   the retry line say so. The next brief of a piece is queued once the supervisor has published the previous one.
3. **The CLI loads no configuration from the project, and none from its own home that a run could write (B1, B2,
   P8b).** The launcher passes `--setting-sources ''` (no user, project or local source; the brief asked for `user`,
   but a measurement with the real CLI 2.1.339 showed that a hook a run writes into `$HOME/.claude/settings.json`
   during the run is hot-reloaded under `user` and runs outside the sandbox, twice in two tries, and never under
   the empty list). Measured under the empty list, with a private home: no `CLAUDE.md`, `CLAUDE.local.md`,
   `AGENTS.md`, nested instruction file, `.claude/rules`, skill (a skill's frontmatter hooks included), agent,
   command, output style, project or local settings hook or `env`, and no `.mcp.json` server (`--strict-mcp-config`)
   is loaded; the `--settings` the launcher builds (the sandbox and the gate) still applies. Project skills and agents
   are therefore **dropped**, not copied: it is the simplest option with nothing to strip. The project's own rules
   still reach the run: the launcher reads `CLAUDE.md` and `.claude/rules/**/*.md` of the **reviewed base commit**
   (the record's `base`) with hardened git from the developer's object store, blobs only, each at most 256 KiB and
   1 MiB in all, never from the clone, and passes them with `--append-system-prompt-file` (raw text: no `@import` is
   expanded). The caller's own `--setting-sources` and `--append-system-prompt*` options are dropped. The private
   home is split: `home/` (the CLI's own configuration and transcripts) is outside what the run's shell and file
   tools may write or read, and `tmp/` is the run's only writable temporary directory (`TMPDIR`,
   `CLAUDE_CODE_TMPDIR`, `permissions.additionalDirectories`, the sandbox's `allowWrite`). The two hooks run with
   `python3 -I`, so no `.pth` file or `PYTHON*` variable can add code to them either. Defense in depth: the import
   refuses a new commit that adds, changes or deletes a path with a `.claude` component at any depth, a `.mcp.json`
   or a `CLAUDE.local.md` (names compared case-insensitively, trailing dots and spaces ignored). A run therefore
   cannot change `.claude/`, this repository's own skills included; `CLAUDE.md` and `AGENTS.md` stay reviewable
   paths, because they reach a model only from a reviewed base.
4. **Bounds on prepare and import (B3).** `prepare` clones with `--no-checkout` outside the sandbox (objects and refs
   of a reviewed branch, no file written), measures the base tree (below) and checks it out only inside bubblewrap
   (`read-tree --reset -u HEAD` with hardened git, the clone the only writable place, a per-file size limit and a
   timeout). Before the quarantine ref is written, the import measures, in the quarantine view and with the bounds of
   D16.7: every new object's type and size with `cat-file --batch-check` (a blob above `runs.import_max_blob_mib`, 64
   MiB by default, is refused unread), and the expanded size of every new commit's tree, counted with multiplicity
   (one blob named 25 000 times counts 25 000 times; each tree object is read once, memoised, at most 4 MiB and 64
   levels deep): its growth over the base tree may not exceed `runs.import_max_growth_mib` (256 MiB) in blob bytes
   nor `runs.import_max_growth_entries` (20 000) in entries. The same walk bounds `prepare`'s checkout by
   `runs.checkout_max_mib` and `runs.checkout_max_entries`. A refused pack never leaves the quarantine. The
   supervisor's diff of a quarantine ref is therefore bounded by these caps.
5. **Credit is read from the CLI's structured result only (minor 3).** The runner starts the CLI with
   `--output-format json`; a refusal for credit is the last line of standard output parsed as the CLI's result object
   (`type` `result`) with `is_error` true and `api_error_status` in `provider.credit_refusal_pattern.statuses`
   (measured: a real 402 gives `is_error: true`, `api_error_status: 402`, `api_error_type: "billing_error"`; a
   model that writes «API Error: 402» gives `api_error_status: null`). `body_regex`, when set, is matched against
   `api_error_type` only. No text the model wrote (the `result` field, the log, standard error) is read for a status:
   a forged refusal neither re-queues the run nor latches the module. The `RESULT:` line is read from the `result`
   field.
6. **The review procedure (minors 5, 6).** `reference/modo-reserva.md` gives the order (review, then fast-forward
   and push, then cloud-tests, then delete the quarantine ref) and data-only commands: `git -c core.pager=cat
   -c diff.external= diff --no-ext-diff --no-textconv --stat` and then the full diff on `<base>..refs/fallback/…`,
   `review_paths` first. `fallback-mode run logs` and `run result` remove terminal escapes and control characters
   (everything but newline and tab) from what they print, `run result --json` writes ASCII only, and the new
   `fallback-mode run commits <id>` shows the quarantine ref's commits (hash, author, filtered subject and body) the
   same way. A rerun of the check in cloud-tests happens only after the review and the push.
7. **Attribution, in the relay's own check (q_author).** Besides the installed gate's pattern (D16.4), the relay
   matches its own: Unicode format characters (category Cf: zero-width spaces and joiners, …) are removed, a small
   confusables map folds Cyrillic and Greek look-alikes, non-breaking hyphens and dashes, and fullwidth forms to
   ASCII, whitespace runs become one space, and then `Co-Authored-By` naming Claude, Anthropic or
   `noreply@anthropic.com`, `Signed-off-by` naming Claude or Anthropic, `Written by Claude`, `Generated … with …
   Claude` and «Claude Code» attributions are refused, case-insensitively and across CRLF. A trailer line (a
   `Key: value` line of the last paragraph) must have an ASCII key: its value keeps the owner's accented name.
   *For the owner, separately:* the global `commit-authorship-gate` has the same gaps (zero-width characters, U+2011,
   homoglyphs, `Signed-off-by`, double spaces, «Written by»); D17 does not edit it.
8. **Hosts (minor 4).** The export's and the check's sandboxes bind a synthetic `/etc/hosts` (`localhost` only,
   `sandbox.synthetic_hosts`). The CLI's sandbox can only deny, and denying `hosts` there was measured to break the
   run's own `localhost` (on a machine without `nss-myhostname`, `getent hosts localhost` exits 2 and Python's
   `getaddrinfo('localhost')` fails), which a project's tests need; so the CLI's sandbox keeps showing it. *Residual:*
   a run sees the machine's `/etc/hosts` (local names such as development hosts), the names (not the content) of the
   entries of `/` and `/etc`, and, in `/proc/self/mountinfo`, the host paths of its mounts.
9. **Git works whatever the system's git configuration is.** A machine with an `/etc/gitconfig` saw the run's git
   fail (the file is outside the view, and git stops when the system file exists but cannot be read). The run's
   environment, the check's and the export's carry `GIT_CONFIG_NOSYSTEM=1`; the user-level files are inside the
   private home, which git may fail to read without stopping.

**Consumers of a run's output and how each is neutralised.** Every place that reads, parses, executes or loads
anything a run wrote:

| Consumer | What of the run it meets | Neutralised by |
|---|---|---|
| Export (`isolation.export`) | the clone's final work tree and message file; since D18 none of its refs, history or packs | the run cannot write `.git` (D18.1); one commit of the final tree built in a scratch git directory inside bubblewrap on an empty root, clone read-only, nested repositories and special files refused, no thin pack, bitmap or multi-pack index (D15.4, D16.5, D18.2) |
| Import (`isolation.import_pack`) | the pack, the commit message, trees | quarantine object directory, bounded `index-pack --strict`, object set equal to what the one commit adds, one parent equal to the base, sizes and tree growth capped, raw authorship walk with the relay's own pattern, config paths and submodules refused, create-only quarantine ref, `export.pack` removed (D17.1, .3, .4, .7, D18.3) |
| The developer's object store and refs | objects and one ref | objects inert under `refs/fallback/*`; no `refs/heads` or `HEAD` moves, no work tree is written (D17.1) |
| Next run's `prepare` | nothing: it clones `refs/heads/<branch>` only | the branch is what the supervisor published; checkout inside bubblewrap with caps (D17.2, .4) |
| Retry after a refusal | the earlier attempt's commits | retry starts from the branch; earlier commits stay in quarantine (D17.2) |
| `run add` of the next brief | the developer's checkout `HEAD` | never written by a run; a detached checkout is refused (D17.1) |
| CLI settings, hooks, `env`, skills, agents, commands, output styles, `CLAUDE.md`, rules, `.mcp.json` in the clone | files the run writes during the run or left by an earlier one | `--setting-sources ''`, `--strict-mcp-config`; instructions only from the reviewed base; import refuses `.claude/**`, `.mcp.json`, `CLAUDE.local.md` (D17.3) |
| CLI's own home (user settings, hot reload, memory, plugins) | files the run could write into `$HOME` | home outside the run's writable and readable places; empty setting sources (D17.3) |
| The gate and the authorship hook | `$HOME`, `PYTHON*`, the tool input, the clone's `.git` file and `HEAD` | inside the launcher's outer bubblewrap (D18.5); `python3 -I`; home not writable; tool input parsed as data; `.git` and `HEAD` opened without following a link, as regular files, through 4 KiB (D16.7, D18.7); git in a run only reads, inside the clone; refusals name no path or branch (D18.7); records relayed bounded by the launcher (D18.5) |
| The authorship hook's `git log` of a reused message | the clone's config and objects | inside the outer sandbox, the credential variable unset, `GIT_DIR` pinned to the clone, `GIT_CONFIG_NOSYSTEM`, `GIT_CONFIG_GLOBAL=/dev/null` and the relay's safe settings as `GIT_CONFIG_*` overrides; the clone's config cannot be written by the run (D18.1) |
| The check (`run_check`) | the run's tree, its scripts | its own bubblewrap sandbox (D15.9); time limit and bounded output with its whole process group stopped (D18.6); the disk watchdog over the clone and its temporary directory, `RLIMIT_FSIZE` and `RLIMIT_AS` (D18.4, D18.8); not run after a disk stop; its output is data |
| The model's output and the disk it fills (`run_model`) | stdout, stderr, files in the clone and in the CLI's temporary directory | bounded streams decoded with replacement; disk watchdog over the clone and the CLI's temporary directory, walked through directory descriptors, and `RLIMIT_FSIZE`; free-space checks before prepare, export and import (D18.4, D18.6, D18.8) |
| Credit detection and the latch | the CLI's output | structured result fields only (D17.5) |
| Failure streak (D5) | whether the run ended `failed` | a run can always fail itself; *residual:* with no health URL, `fail_streak` failures in a row latch the provider for `credit_retry_min` (availability only, no code or data crosses) |
| Result line, `blocked_why`, reasons | the model's text | tokens or capped data, `untrusted_fields` (D16.3) |
| `run logs`, `run result`, `run wait`, `run commits` | log, result fields, commit messages, `review_paths`, import errors | terminal escapes and control characters removed, ASCII JSON, first line marks the text as data (D17.6) |
| Watcher `FALLBACK_RUN` notification | `result.json` | outcome and reason tokens `[a-z_]{1,40}` only (D16.3) |
| Supervisor's review (diff) | the quarantine ref | data-only diff commands, size bounded by the import caps (D17.4, .6) |
| cloud-tests preflight and rerun | the tree | only after review and push; the recipe under `.claude/` cannot be changed by a run (D17.3, .6) |
| Supervisor's registry, vault and decisions | reasons and text the run wrote | only tokens and filtered, quoted text are copied; the reference says so (D17.6) |
| `recover_lost`, `stop` | the clone | the same `settle` path: export, bounded import, quarantine ref |
| The developer's own git (`fetch`, `log --all`, an IDE) | the quarantine refs | data only; *residual:* `push --mirror` would publish them, and the reference forbids it |

### D18 — The run never writes git, and the CLI runs inside a sandbox of the launcher's (2026-12-10): the answer to the sixth review

The sixth review found that the host still ran git in a repository the run had written: the authorship hook's
`git log` of a reused message, the export's reads of the clone and the check read the clone's `.git`, where a run
could plant a promisor remote with an `uploadpack` program, `core.fsmonitor`, `core.sshCommand`, `diff.external`, a
pager, a filter process, hooks, a nested repository or a `GIT_DIR=` of its own (P4, blocker); a secret committed and
then deleted travelled in the history the end-state diff does not show (P5); a forged bitmap shipped objects the
commits did not reach, and `export.pack` was never removed (P3); the check had no time or output bound (P2); and the
gate's refusals echoed paths and branch names (P1). Six rounds of patching one vector at a time had left the
boundary itself open: the run could write the git state the host later read. D18 closes the boundary with two levers,
each of which alone contains the vectors, so that one can fail without the other.

1. **Lever 1: the clone's `.git` is never writable by the run.** The CLI's sandbox denies writing the clone's `.git`
   (filesystem `denyWrite` and `Edit` rules on it, `sandbox.settings(..., clone=True)`), so `git commit`, `git
   config`, a hook or a planted file fail with a read-only file system. The run edits the work tree only and writes
   the message of its work to `.fallback-commit-message` at the top of the work tree. The preamble says so.
2. **One commit, built by the runner from the final tree.** `isolation.export` no longer reads the clone's refs,
   history or packs. Inside the export's bubblewrap and in a scratch directory of its own beside the clone (its own
   index and object directory, the clone's objects as a read-only alternate) it runs `read-tree <base>`, `add --all`
   of the work tree without the message file, `write-tree` and `commit-tree <tree> -p <base>` with the identity the
   runner recorded in the clone before the model started and the message file (opened without following a link, a
   regular file of at most 16 KiB, strict UTF-8, no control character but newline and tab). A tree equal to the
   base's is no commit at all. The pack is not thin and is written without bitmaps or a multi-pack index. A nested
   git directory or git file anywhere in the work tree, a special file or a file past the blob cap refuses the export
   before git reads the tree. A secret the run committed and deleted never reaches the export: only the final tree
   does (P5).
3. **The import takes exactly that commit.** After `index-pack --strict` in the quarantine, the pack's object set
   (read from its index) must equal `rev-list --objects <tip> ^<base>`, the new commits must be exactly `[tip]` and
   its parents exactly `[base]`; the authorship, size and path checks of D16 and D17 follow. `export.pack` is removed
   in `settle`'s `finally` whatever the outcome (P3).
4. **Disk.** `prepare` refuses to start below twice the base tree plus `runs.disk_max_mib` (4096) free, the export and
   the import check free space before writing, and while the model works a watchdog walks the clone every 30 s
   without following links and reads the free space of its disks every second. The whole process group is stopped
   (`disk_cap`, `disk_full`) when the walk sees more than `disk_max_mib` written, when the net loss of free space
   since the start passes `disk_max_mib` plus `runs.disk_foreign_margin_mib` (1024) at two polls in a row, or when
   the disk keeps less than `runs.disk_min_free_mib` (2048) free. What the run hides from the walk at the same time
   as other processes free as much on the same disk is not stopped: that residual is accepted and bounded in D18.10.
   No file the CLI writes may grow past `disk_max_mib` by writing (`RLIMIT_FSIZE`); blocks reserved with
   `fallocate` and `FALLOC_FL_KEEP_SIZE` escape that limit and are counted by the watchdog (D18.9, item 10).
5. **Lever 2: the whole CLI runs inside an outer bubblewrap of the launcher's.** `claude-fallback` starts the CLI, its
   hooks and its own sandbox inside `sandbox.outer_command`: the system view on an empty root, no network of the
   host (since D18.8 the provider is reached through a socket relay), private `/tmp`, `/var/tmp` and `/dev/shm`,
   read-only binds of exactly the
   programs and files the CLI needs (its executable, `bwrap`, `socat`, the gate and its library, `timeout`, the config
   piece, the credential file, the authorship hook) and read-write binds of the launcher's temporary directory and the
   working directory only. A program a run plants and some host process later runs can only see what that sandbox
   shows: the home, the developer's repository and the module's state are not there. The gate writes its records to
   a directory of the launcher's temporary one; the launcher appends them to the module's logs when the CLI ends, at
   most 256 KiB each, regular files only. The authorship hook runs with the credential variable unset and its git
   pinned to the clone (`GIT_DIR`, `GIT_CEILING_DIRECTORIES`). Nesting was measured to work (bubblewrap 0.9.0, the CLI
   2.1.339). `sandbox.nesting_problem` starts a nested bubblewrap; where it cannot, the launcher exits
   3 («bubblewrap cannot start a sandbox inside another here») and starts nothing: it never drops either layer.
   On a host without nesting (the cloud test runner is one) the probe runs after the refusals that need no sandbox
   (a sandbox dependency, a mandatory denial the settings leave open) and before the provider is touched, so those
   refusals are the same on every host; the tests that need both layers for real skip there, naming the cause, by the
   launcher's own check, while the exit-3 refusal is checked on every host, with a stub and with the host's own
   bubblewrap where it cannot nest.
6. **Bounds on everything a run makes the runner read (P2).** The model and the check run through
   `runner.bounded_run`: a process group of their own, the head of each stream kept (4 MiB), the rest drained,
   UTF-8 decoded with replacement characters, and the whole group stopped at its limit (`runs.timeout_min` for the
   model, `runs.check_timeout_min`, 30, for the check). `run logs` reads at most 16 MiB of a regular file, never
   through a link.
7. **The gate (P1).** In a run (the launcher names the clone in `FALLBACK_MODE_WORK_ROOT`), git only reads: `status`,
   `diff`, `log`, `show` and the other read commands pass; `commit`, `add`, `stash`, `reset`, `merge`, `rebase`,
   `init`, `clone`, `update-ref`, a `branch` or `restore` or `apply` that writes, and every unknown subcommand are
   refused with a pointer to the message file. `GIT_*=` assignments, `--git-dir`, `--work-tree` and `-C` or `cd`
   outside the clone are refused. A reserve session the developer opens on his own checkout keeps the earlier rules
   (commit on its branch, never integrate). `.git` and `HEAD` are opened without following a link, as regular files,
   without blocking. No refusal names a path, a directory or a branch.

**Two layers, measured both ways.** Each vector is refused by lever 1 through the real run path (the CLI cannot write
`.git`), and, planted from outside as a broken first layer would leave it, contained by the second: the export, the
check and the CLI's hooks read it only inside a sandbox, and the import takes one commit of the reviewed tree. The
test `RunIsolationTests.test_isolation_a_hostile_run_plants_every_vector_and_only_the_reviewed_tree_comes_back`
plants every vector at once and checks the control (the same git directory, copied aside, does run the payload on an
ordinary `git status`).

**Residuals.** A filter or `fsmonitor` program planted in the clone's configuration from outside runs inside the
export's or the check's sandbox (no network, no home, nothing writable but the scratch directory): contained, not
prevented. Since D18.8 the outer sandbox has no network of the host: only the provider's authority crosses, through
the launcher's relay. `--attr-source` is not
used, so the work tree's `.gitattributes` still applies built-in conversions (end of line); filter drivers exist
only in the clone's configuration, which the run cannot write. The `export.pack` of a runner killed between export
and import is left until the next `recover_lost` settles that run.

8. **The seventh review (2026-12-10).**
   - *The check is bounded like the model (major 1).* `run_check` runs under the disk watchdog over the clone and its
     own temporary directory, with `RLIMIT_FSIZE` at `disk_max_mib` and `RLIMIT_AS` at `runs.check_memory_max_mib`
     (8192). After a disk stop of the model (`disk_cap`, `disk_full`) the check does not run, nothing is exported or
     imported, the clone is removed and the run keeps that reason.
   - *No git transport in the hooks or the runner (major 2).* Every hardened git (`guard.git_environment`, the
     authorship hook's, the clone made by `prepare`, which allows only `file`) sets `GIT_ALLOW_PROTOCOL`, which no
     repository configuration overrides: a promisor remote with an `ext::` URL never runs its command on a lazy fetch.
   - *No desktop session (major 2).* `DISPLAY`, `WAYLAND_DISPLAY`, `XAUTHORITY`, `DBUS_*` and `XDG_*` are off the
     shipped `env_keep`, and the launcher drops them from the CLI's environment whatever the piece says
     (`NEVER_IN_CHILD`).
   - *No network of the host (major 2).* The outer bubblewrap no longer passes `--share-net`, so a run reaches no
     loopback service and no abstract socket of the host (the X server's among them). The launcher serves a Unix socket
     in its temporary directory (`netrelay.Relay`) that relays only proxy requests (`CONNECT`, absolute-form `http://`)
     for the provider's authority; inside, `netrelay.py` listens on the sandbox's own loopback, forwards to that socket
     and sets the CLI's proxy variables. The real CLI with its inner sandbox works through it (the real-CLI tests and the
     reviewer's hostile scenario). *Residual:* `sandbox.network_allowed_domains` (empty as shipped) is not relayed; with
     a loopback provider the inner proxy refused a `Bash` request before and after the change alike, and a remote
     domain could not be tried here.
   - *The CLI's temporary directory counts (minor 1).* A queued run's launcher directory (the CLI's `TMPDIR` and
     private home) is named `fallback-cli-<run id>-…`, and the model's watchdog walks it with the clone.
   - *A walk that cannot be led out (minor 2).* `_disk_use` opens every directory relative to its parent's descriptor
     with `O_NOFOLLOW | O_DIRECTORY` and lists it through that descriptor; a tree deeper than 256 levels counts as past
     the cap.
   - *Only what the CLI needs (minor 3).* The config piece, the module's state, the question queue, the gate's record
     directory, the credential file and the run's clone and id reach only the gate's hook command (`env NAME=value …`),
     never the CLI or a command of the run. What stays: the private `HOME`, `TMPDIR` and `CLAUDE_CODE_TMPDIR`, `PATH`,
     the locale and user names, the provider's variables, the proxy variables of the relay, `GIT_CONFIG_NOSYSTEM` (git
     stops on a system configuration it cannot read) and `CLAUDE_FALLBACK_RUN`, which the gate and the toolkit's
     commands read to know they run in a reserve process.
   - *Minor 4.* The entry points the module installs with mode 0755 are committed executable. The export keeps only the
     last 64 KiB of each stream of its git, read as they come. A failed check still imports the run's one commit to
     its `refs/fallback/…` quarantine ref, as a failed run always has: the ref is inert data the supervisor reviews,
     and the outcome says the check failed.

9. **The eighth review (2026-12-10): every phase of a run bounded in time, output, disk, memory and processes.** The
   class behind its findings: the cap counted only what a walk every 30 seconds could see, so whatever the walk could
   not see (a directory hidden by its mode, a file deleted while still open, a burst between two walks, a file system
   in memory) passed it. The answer: a limit the kernel enforces wherever one exists; where none exists, the watchdog
   measures and counts what it cannot measure as past the cap.
   - *Kernel limits.* `RLIMIT_FSIZE` at `disk_max_mib` on the model and the check (D18.8). Every tmpfs of the
     launcher's, the check's and the export's sandboxes has a size (`--size`): `/tmp`, `/var/tmp` and `/dev/shm` take
     `runs.tmpfs_max_mib` (256) but never more than an eighth of `disk_max_mib`, so the three never pass 3/8 of the cap;
     the empty directories that hide paths take 4 KiB; the export and the launcher's nesting probe take 1 MiB. Once
     mounted, everything else of those sandboxes is read-only (`--remount-ro` of `/`, `/dev` and every hiding tmpfs):
     only the binds made writable on purpose take writes. The check runs with `--unshare-user --disable-userns`, so
     it cannot make a user namespace and therefore cannot mount a file system of its own; where bubblewrap cannot
     forbid them (older than 0.8, or setuid) and a sandbox here could still make one, the check is not run (`cannot be
     sandboxed`, exit 126) and the message names `--disable-userns`; where no sandbox can make one, the option is not
     needed. A run's unit carries `TasksMax` (`runs.tasks_max`, 1024) and `MemorySwapMax` (`runs.memory_swap_max_mib`,
     2048) besides `MemoryHigh=50%`.
   - *The watchdog, for what has no kernel limit.* It reads the free space of the run's file systems every second
     (`DISK_FAST_S`) and walks at once when they lost more than the room the run had left at the last walk; it walks
     every 30 seconds anyway. A walk widens a directory whose mode denies listing through a descriptor of that very
     directory and puts the mode back; anything it still cannot open or list counts as past the cap; directory blocks
     count and a file with several links counts once. Files the run's processes hold open after deleting them count,
     read from `/proc/PID/fd`, or copied one by one with `pidfd_getfd` for a non-dumpable process in a user namespace
     (the CLI's `apply-seccomp`), every thread's table included; a deleted file that is only mapped, whose size no
     unprivileged reader can learn, counts as unmeasurable. In a cgroup of its own (the run's unit, which holds only
     the runner's process tree), the watchdog also reads every second the memory-backed files of that cgroup (`shmem`
     of `memory.stat` plus `memory.swap.current`) and counts their growth toward the cap: a tmpfs of any layer, the
     CLI's own sandbox included, SysV shared memory and memfd files. A cgroup it can no longer read counts as past the
     cap. Outside a cgroup of its own (a run started by hand, the tests), the size of the three tmpfs comes off the cap
     instead.
   - *Nothing left behind (major 2).* Every removal of the launcher, the check and the runner restores the modes
     through a descriptor and retries. The runner removes the launcher's directory once the model's group is gone,
     also after a SIGKILL of the launcher, and the check's own directory after it. Each directory is locked by the
     process that made it, and the queue sweeps the tagged directories of its own ended runs that no living process
     holds; nothing else in the shared temporary directory is touched.
   - *One refusal for every path outside (minor 4).* In a run, the gate refuses with one text, before any other check,
     every call that names a path outside the work tree, the temporary directories (`/tmp`, `/var/tmp`, `TMPDIR`),
     `/dev`, `/proc` and the system's view, as written or as its links resolve: a word, a path after `=`, `:` or a
     redirection, `..`, `~user`. Inline interpreter source gets the same text, since a path hides there from the words
     the gate reads. The queue's path, should a piece put it inside what a run reaches, gets the same text as well, and
     the `ask-queue` command keeps its own. Grep's `pattern` is text to search for, not a path. The text names no
     path. The developer's own reserve session on his checkout is not a run and keeps the earlier rule.
   - *Residuals.* The CLI's inner sandbox mounts its own tmpfs without a size (`/home`, `/var`, `/tmp`, `/dev/shm`,
     `/dev`) and its bubblewrap is not ours to wrap: in the run's unit the cgroup's accounting counts them every second,
     so the overshoot is what a run writes in about a second, and `MemoryHigh` throttles it; outside such a unit only
     the memory bounds them. `memory.swap.current` counts anonymous memory pushed to swap too: under memory pressure a
     run can be stopped for the cap without writing a file (fail closed). The launcher's own sandbox cannot forbid user
     namespaces, because the CLI builds its sandbox inside it. A non-dumpable process outside any user namespace of the
     run and a library replaced under a running process count as past the cap (fail closed) where the runner cannot read its file table; a runner that can (root, as in the cloud: item 10) measures it like any other; a file moved from one
     directory to another during a walk can escape that walk, and the next one sees it. An argument that only looks like an absolute path outside (a search text for `grep` in `Bash`, an `awk`
     program) is refused like a path; the text points to the Grep tool. Under a directory a run reaches (only a piece
     that puts the queue under `/tmp` does, as the tests do), the queue's path stays an exact comparison, where a
     wrong guess passes; the run's sandbox does not show that directory anyway.
10. **The ninth review and the cloud failure (2026-12-10): the free space bounds what no walk sees, and no cleanup
   stops the queue.**
   - *Measured in the cloud* (suite `disk-probe`, run 20261210-182808-3da0 at 62439fb): Linux 6.18.44 in a
     Firecracker VM, not gVisor; Python 3.13.18; the probe runs as real root (uid 0, `CapEff` 000001fffeffffff, the
     identity uid map). The temporary directory, the clone and the checkout are one ext4 (`st_dev` 254:0, `mnt_id`
     28), and a deleted file held open reports that same device. A 3 MiB write took 3072 KiB of free space before
     `fsync`. The table of a thread that unshared its files is listed under `/proc/PID/task/TID/fd` only, and
     `pidfd_getfd` copies its descriptors; the watchdog counted 4 MiB held and stopped at a 1 MiB cap. As root, the
     probe listed the file table of a child that made itself non-dumpable.
   - *Why run 20261210-172934-7544 failed.* The failing assertion was the second part of
     `test_disk_files_held_open_after_deletion_count_toward_the_cap`: a non-dumpable process that holds nothing,
     expected to be stopped because an unprivileged runner cannot read its table. Root reads it, finds nothing held,
     and the process rightly ran to its deadline (`timeout`); the held-open part of that test had passed. It was not
     a fail-open, and stopping every non-dumpable process would stop every real run (the CLI's `apply-seccomp`). The
     test now holds both outcomes strictly, by what the environment allows (it lists the table of a non-dumpable
     child): readable, the process ends untouched; unreadable, `disk_cap`.
   - *Major A: what no walk names counts against the cap.* Reproduced here: on an overlay whose upper layer is a
     tmpfs and whose lower layer is an ext4, a directory reports the overlay's device and a regular file its upper
     layer's (0:141 and 0:142), so a held deleted file was filtered out and a 3 MiB file passed a 1 MiB cap
     (`timeout`); a descriptor living only in an `SCM_RIGHTS` message nobody received is in no table at all. The rule
     in `DiskWatchdog.poll`: what the run's disks lost since the watchdog was made, less what the walk measures the
     run wrote since then (held deleted files included), was written by nobody the walk can name; past
     `runs.disk_max_mib` at `DISK_UNEXPLAINED_POLLS` (2) polls in a row, the run is stopped with `disk_cap`, and its
     output says why (*its disks lost N MiB since it started, M MiB more than the walk measured it wrote*). The poll of
     each second walks as soon as that difference passes the cap, so the second poll comes a second later. The sums
     are signed: deleting what the run had at its start gives it nothing. The held-file count stays as the
     attribution, and the devices the walk saw on regular files join the devices it accepts (an overlay's upper
     layer). A poll that fails in any other way counts as past the cap. The poll of each second also reads the free
     entries (`f_favail`): more entries made since the last walk than the run had left walks at once (minor B).
     *Superseded by D18.10:* comparing only the unexplained part with the cap let a run hold the cap seen plus the
     cap unseen; the rule now compares the whole net loss with the cap and the margin, and counts the entries in use.
   - *Margin and residual (corrected by D18.10).* Two consecutive polls absorb one burst of another process; what
     others write and keep counts against the run (fail closed; the reason text gives the figures), a second run of
     the queue on the same disk (`max_parallel` 2) included. This item first said the free space of `/` fell by up to
     67 MiB within three minutes; the tenth review sampled it every second for 41 minutes and found drops caused by
     others of 440 MiB in 2 s, 1476 MiB in 30 s, 2971 MiB in 5 min and 4995 MiB in 15 min, which is what D18.10
     answers. The tests that expect no stop keep caps of 64 MiB and seconds of runtime, or hold the free space still
     where that rule is not what they test. Rejected:
     `/proc/PID/io` as the run's own count of writes (it misses tmpfs and `fallocate` and cannot be read for a
     non-dumpable process: it would fail open).
   - *The CLI's `TMPDIR` on a sized tmpfs (evaluated, not adopted).* It would give that directory a kernel bound and
     leave nothing behind, but it moves up to its size per run from the disk into memory, where the unit's
     `MemoryHigh` throttles the whole run, and the CLI's inner sandbox mounts its own tmpfs without a size over
     `/tmp` anyway (residual of item 9). With the rule above, what is written on the disk is bounded already.
   - *Major B: no cleanup stops a run's end or the queue.* `sandbox.remove_tree` is iterative: one descriptor open
     at a time, back up through `..` checked against the directory it left, never through a link, never into
     another file system, each directory widened through an `O_PATH` descriptor of itself; what cannot be removed is
     skipped once. A chain of 1200 directories (past Python's recursion limit) goes with a limit of 64 descriptors.
     Every cleanup path catches any exception: the removal of the CLI's temporary directories, `settle` in the
     runner (the run records its end, the error kept as *settling the run failed*), `recover_lost` and `stop` (the
     run still ends `failed` or `stopped`), the queue's sweep (each directory and the whole), the tick and the
     import's quarantine.
   - *Minor A.* The sweep opens a directory as itself (`O_PATH`, no link), widens it to open it for the lock and
     puts its modes back while its maker holds it. The runner leaves through `SystemExit` on SIGTERM (`run stop`), so
     `bounded_run` stops the group it started and each phase removes its own directory, whatever its modes.
   - *Minor C.* `RLIMIT_FSIZE` does not stop `fallocate` with `FALLOC_FL_KEEP_SIZE` (the reviewer reserved 512 MiB
     with `st_size` 0 under a 64 MiB limit): such blocks count in the walk (`st_blocks`) and in the free-space rule;
     item 4 says so now.
   - *Tests without the clock.* The tests of the second-by-second poll set `DISK_POLL_S` past the run's deadline, so
     a stop can only come from that poll, instead of timing it; `DiskWatchdogPollTests` drive `poll` with a fake
     `statvfs` and no process. The other deadlines are derived from the runner's constants (`KILL_GRACE_S`,
     `LEFTOVER_GRACE_S`) plus a start-up margin, and lie below the sleep of the process they bound.

### D18.10 — One cap for what the walk sees and what it does not, a margin for others' writes (2026-12-10): the answer to the tenth review

**Decision.** Panel of 3 agents, 2026-12-10, D 3-0 after two rounds. The first round chose A by 2 votes to 1: accept
the bounded residual that no free-space rule can close, fix the double cap, the inodes and the wide removal, no
margin for others' writes, no move of the clone to a tmpfs; reversible, not a radical course. The second round,
with the false stops measured, chose D: A plus a configurable margin for what other processes write to the run's
disks, `runs.disk_foreign_margin_mib`, 1024 by default. The margin had a three-way tie between 4096, 2048 and 1024,
broken by the rule that exposes others' data least: with two runs and about 15 GB free, about 5 GB stay free, above
the floor.

**The double cap (major 1).** The rule of D18 item 10 compared with the cap only what the walk could not explain
(`lost - measured > cap`), while the walk held what it could see to the cap as well: a run could hold the cap seen
plus the cap unseen, more when another process freed space meanwhile. Reproduced with the real watchdog on a tmpfs:
58 MiB visible plus 62 MiB living only in `SCM_RIGHTS` messages in flight under a 64 MiB cap (1.9 times the cap) were
never stopped, and 218 MiB (3.4 times) when another process freed 100 MiB after the start; on ext4 a real run held
85 MiB for 50 s under 64 MiB. The rule is now, at `DISK_UNEXPLAINED_POLLS` (2) polls in a row:

    lost + growth > disk_max_mib - reserve + disk_foreign_margin_mib

`lost` is the net drop of the free space of the run's disks since the watchdog was made and `growth` the growth of
the memory-backed files of its own cgroup (D18 item 9); `reserve` is the size of the sandboxes' tmpfs outside a unit
of its own, 0 inside one. A byte the run writes where the walk sees it lowers the free space too, so `lost` already
holds it: the rule adds nothing the walk measured, and each byte counts once, seen or not. The poll of each second
walks as soon as the left side passes the right one. The walk still holds what it sees to `disk_max_mib - reserve`
alone, at once; the floor `disk_min_free_mib` is checked every second and does not depend on the margin. With a
margin of 0 the rule is A's: seen and unseen share the cap. With the margin, what stays unseen may use as much more,
so the invisible budget widens by the margin as well. The stop reason gives three figures: what the walk measured
(the run's own, seen), the net loss and the part no walk explains, so its reader can tell whether others' writes
may have caused it.

**The residual accepted.** `lost` is a net figure: what another process frees on the same disk during a run masks as
much of what the run hides, and no signal attributes it. Bound: the net loss never passes `disk_max_mib +
disk_foreign_margin_mib` for more than a poll, so the free space never stays below the free space at the start minus
the cap and the margin, and never below `disk_min_free_mib`, whatever is masked.

**Measured on the development machine** (41 minutes, one sample per second, root ext4 holding the run temporaries):
drops of free space caused by others of 440 MiB in 2 s, 1476 MiB in 30 s, 2971 MiB in 5 min and 4995 MiB in 15 min;
a sustained drain of about 400 MiB a minute, nearly 5 GB in 12 minutes; the disk below 2 GiB free in 47 % of the
samples. With A, every 10-minute run that crossed that drain was stopped falsely. False stops of a run that writes
nothing, simulated over the 2434 samples with the rule before this change (loss past the cap at two polls):

| cap (MiB) | 1 min | 5 min | 10 min | 30 min |
|---|---|---|---|---|
| 64 | 61 % | 75 % | — | 92 % |
| 256 | 44 % | 62 % | — | 87 % |
| 1024 | 5 % | 41 % | — | 60 % |
| 2048 | 0 % | 16 % | — | 13 % |
| 4096 (default) | 0 % | 0 % | 6 % | 0 %\* |

(\* no 30-minute window spans the 4995 MiB drop at the end.) Real runs: at a 64 MiB cap 2 of 3 light runs were
stopped falsely (one 8 s in, before its script ran); at 256 MiB none of 3, in quiet windows. With the new rule a run
that already wrote W is stopped by others' writes past `disk_max_mib + disk_foreign_margin_mib - W`.

**Objection kept.** With 1 GiB already written, a long drain can still stop a run falsely: the margin only delays the
stop by about M/400 minutes, M being the margin in MiB. A stop for disk does not count toward the streak that
latches the provider as unavailable (`PROVIDER_ERROR_REASONS` is `('model_failed', 'launcher_error')`): a false
stop costs that run, not the queue.

**Inodes without bytes (minor 1).** A run held 45 000 inodes of empty deleted files under an entries cap of 20 000
and nobody compared them. Each deleted inode the run's process tree keeps open, of any type and with or without
blocks, is now an entry of the walk, and a stop for entries says so instead of the generic walk reason. Like the
bytes, the inodes in use on the run's disks since the start (`f_files - f_ffree`), added to the entries the walk
counted at the start, past `checkout_max_entries + import_max_growth_entries` at two polls in a row stop the run
(*its disks have N more entries in use since it started, M more than the walk counted it made …*). The inodes in
use, not the free ones (`f_favail`): XFS sizes its inode table from its free space, so writing bytes lowers its free
inodes. No margin here: the cap is on the whole count, a million entries by default, which other processes do not
approach during a run.

**Wide removals and the queue's lock (minor 2).** `sandbox.remove_tree` listed a directory again from the start after
each subdirectory it emptied: quadratic, about two minutes for 100 000 subdirectories (`rm -rf`: three seconds), and
`recover_lost` and `stop` removed under the queue's lock. Each directory is now listed once for its subdirectories,
kept by name, and once more when they are done (20 000 subdirectories: the wide directory is listed twice instead of
20 001 times); still one descriptor at a time, never through a link. A lost run, or one `run stop` ends, is claimed
under the lock (status `settling`, with the settling process named by its pid and start time), exported, imported
and removed outside it, and ended under it again. While its settler lives no tick and no `stop` takes the run; a tick
that finds a `settling` run whose settler died takes it over and ends it as it was to end, so the removal is never
lost and the queue never waits. A settling run still holds its project, its worktree and its place in the queue.

**Each step of settling is recorded before the next (the eleventh review, major A).** Taking a run over used to
settle its clone again from the start: a settler SIGKILLed while it removed the clone (the loose files at the top go
first) left `.git` whole and the tree half gone, and the next tick exported that tree as a second quarantine ref that
deleted the project's files, recorded as the run's result while the good ref was named nowhere; when the removal had
reached `.git`, the run ended `imported: false` with the good ref in place. `isolation.settle` now writes
`settled.json` in the run's directory, flushed to the disk with its directory, for the clone `prepare` made (its
`root`): `exported` with the commit and the pack once the export is done, then `removing` with what the import found
(or the error that stopped it) before the first file of the clone goes. Whoever settles the run again, a tick, `run
stop` or the runner, reads it first: with `removing` it only removes what is left and returns what was found before
(the import is never repeated and no clone is read); with `exported` it imports the exported commit and does not read
the clone again (a check or a settler killed after the export may have changed it); without a mark for that clone it
does everything. An export's scratch directory left by a dead settler is removed before the next export. A settler
that ended but was not reaped (a zombie, state `Z` or `X` in `/proc/<pid>/stat`, with `/proc/<pid>/task` holding no
other thread: a process whose main thread ended while another runs shows `Z` too and still lives) counts as dead.
Checked with real SIGKILLs at each point (`RunGuardTests`, the reviewer's `killmid.py`).

*The twelfth review.* The mark used to be tied to the clone's root alone, and `isolation.json` outlived its attempt:
a run the queue started again whose runner died before `prepare` recorded the new clone was settled from the record
and mark of the earlier attempt, and ended as if it had imported that attempt's commit (minor 1, a regression of
this item). Before an attempt starts, the queue (`dispatch`, under its lock, before it marks the run `running`) and
the runner (before `prepare`) now forget the earlier attempt's record, mark and export (`isolation.forget`, flushed
with its directory); and the record carries the attempt that made it (`attempt`, the run's refusals for credit so
far), so `settle` reads a record of another attempt, whoever marked the run `running`, as no clone at all. A signal
that ends the settler after the export was recorded (`run stop`'s SIGTERM, raised as SystemExit during the check)
leaves the mark `exported` and the pack in place and removes the clone: the next settler imports the exported commit,
as after a SIGKILL at the same point; an error is still the settling's own end and is recorded as `removing`
(minor 2). What each mark certifies reaches the disk before it: the export's pack before `exported`; the imported pack
files and their directory before the ref, which git is asked to flush (`core.fsync=reference`) and which is flushed
again with its directories, the packed refs or a reftable stack before `removing` (minor 3; deduced from the code,
not checked with a real power cut).

**The stop reason names the growth in memory (minor D).** When the growth of the run's files in memory counted
toward the net loss rule, the reason says *plus N MiB its files in memory grew* after the figures of the disks;
without it, a run could read as stopped below its cap. In the poll of each second, the space the disks lost since the
last walk never counts below 0 (minor C): before, space another process freed hid the growth in memory from that poll,
and with it the walk that compares the growth with the cap.

**Known limits, not fixed (minor D).**
- *A settler alive but hung* keeps its run `settling`, and the run its project, its worktree and its place, with no
  deadline: taking the run over while its settler lives would run two settlements of one clone against each other
  (one removing what the other exports), which is the failure the claim exists to prevent. A settler is a tick or a
  `run stop`: its git commands have their time limits, its removal has none. One that hangs has to be stopped by its
  pid; the next tick then takes the run over.
- *A run root on a tmpfs inside the run's unit* counts what it writes there twice: the free space of that tmpfs
  (`lost`) and the cgroup's `shmem` (`growth`). It fails on the safe side (a stop that may come at half the cap); no
  queued run's root is on a tmpfs on the machines measured, where the temporary directory is a disk.
- *A settler killed inside the import*, after the new ref was written and before `removing` was, leaves the next
  settlement to import the same exported commit again: one more ref with the same commit for each settler killed in
  that window (two killed in a row leave `/1`, `/2` and the run's result in `/3`), never another tree. The ref the
  result names is the last one and the others are harmless. Each settler killed
  inside the import also left its quarantine directory (`tmp_objdir-fallback-<run>+…`, with the pack once
  `index-pack` ran) in the developer's object store; the next import of the same run removes them first (the twelfth
  review, minor 4). Only that run's: one process at a time settles a run, so they are no living process's; another
  run's, git's own and a link stay.

**Tests that do not depend on the rest of the machine (minor C).** The tests of the disk watchdog's rules read the
free space and the entries of a disk only the run uses (`QuietDisk`: the real files under the clone plus what the
test holds in flight), or hold them still where the rule under test is another; the test of a file in flight hides 32
new MiB beside the clone, on `/dev/shm` where it has room (a file the clone held from the start and then hid took no
new space and is the control that does not stop: major B).

**Rejected.** A margin for others' writes on the entries; moving the clone to a tmpfs (memory for disk, throttled by
`MemoryHigh`); any rule that tries to tell the run's hidden bytes from others' frees (no signal attributes them).
