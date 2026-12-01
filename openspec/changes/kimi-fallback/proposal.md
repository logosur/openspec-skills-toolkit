# Proposal — kimi-fallback

> **Created by:** `/prepara-tarea kimi-fallback`, spec only. Nothing is implemented by this change's author.
> **Related:** `usage-watch` (measures transcripts; not touched), `agent-model-gate` (which model a subagent runs on;
> not touched), `subagent-orchestration` (pending, how subagents are packed; its rules are referenced, not repeated),
> `omniroute-llm-pool` (a pool of models *beside* the main model; this change *replaces* the provider for a while, and
> the two do not overlap), `questions-resume-after-switch` and the `accounts` module (usage reading and account
> switches, reused).

## Why

The developer ordered that, once the plan's usage is close to running out (about 15 % left), the machine's model
queries go exclusively to Kimi, an Ollama cloud model he already chose for every tier and prepaid. He also said earlier
that he does not want manual steps: the machine manages it. Today:

- FACT: a launcher outside the toolkit starts Claude Code against the local Ollama service with the chosen model on
  every tier, and it answers (`claude-ollama -p`, checked on this machine). A second script switches the desktop app to
  a third-party profile, but only while the app is closed, and closing the app ends every session of every project.
- FACT: nothing watches usage against a threshold. `account-switch` reads the plan's windows (`five_hour`,
  `seven_day`, extra usage) through a shared, account-keyed cache with a 429 back-off, and only reacts when a window is
  exhausted (100 %).
- FACT: the desktop sessions run on the app's own bundled CLI binary, not on the one in `PATH`, so no `PATH` shim or
  environment variable can move them to another provider while the app runs.
- FACT: the machine's decision log keeps the app in Anthropic mode unless the developer switches it, because a
  restart ends every session and the kill gate forbids agents to close the app.

So "exclusively" cannot mean that every token on the machine moves at once. This change makes it mean the most the
machine can honestly do, piece by piece, and says what stays on Anthropic and why.

## What Changes

A new opt-in module, `provider-fallback`:

- **`fallback-mode` (the watcher and its state).** A `systemd --user` timer runs `fallback-mode tick` every 2 minutes.
  It reads usage only through `account-switch`'s shared cache, decides the machine's mode (`anthropic` or
  `fallback`) with a threshold (default 85 % used) and hysteresis, writes one state file that every hook reads without
  network, checks that the provider answers, and sends a desktop notice at each flip. It survives account switches
  (the cache is keyed by the account's token, and an account switch forces a fresh tick).
- **`claude-fallback` (the launcher).** Today's launcher, moved into the toolkit: provider URL, model and limits come
  from config; it starts from an allow-listed environment (no OAuth token, no app tokens or account ids), exports a
  marker that hooks recognise, and passes deny rules for secret paths.
- **`claude-desktop-provider`.** Moved into the toolkit with its paths in config. No piece ever runs it by itself.
- **`fallback-gate` (one hook script).** In fallback mode, for desktop sessions: holds every automated prompt at
  `UserPromptSubmit` (as a project pause does, with a separate marker), lets the developer's typed prompts through with
  a note, denies `Agent`/`Task` and the tools that create app sessions with a pointer to a Kimi run, tells a session in
  the middle of a turn once, and caps the length of the hand-off turn. Inside Kimi processes it denies what no child
  session may do (merge or push to a protected branch, deploy, read secrets).
- **Kimi runs (`fallback-mode run …`).** A queue of briefs, each in a worktree with its own check command, run
  detached as transient user units through the launcher, sequential per project, with a result file, `wait`, `logs`
  and `stop`. This is how subagent work, new sessions and the open work of supervisors continue on Kimi.
- **Integrations, each optional and guarded by the presence of `fallback-mode`:** routines run through the launcher
  (or wait, when they need claude.ai connectors or the browser extension); `session-nudge` holds its nudges;
  `cloud-tests` answers `LOCAL`; the supervisor's watcher emits `FALLBACK` once, holds the other events, and emits
  `FALLBACK_END` with the finished runs; `account-switch` forces a tick after a switch.
- **A rule** (`proveedor-de-reserva.md`) and a supervision reference saying what a session does in fallback mode.

## Capabilities

### New Capabilities

- `fallback-mode`: the trigger, the hysteresis, the state file, the timer, the notices, forcing and the live check.
- `fallback-launcher`: the CLI launcher, its environment, its marker, and the desktop provider script.
- `fallback-routing`: what each automatic spender does in fallback mode, the gate for desktop sessions, how sessions
  learn the mode, and how the supervisor hands its work off.
- `fallback-runs`: the queue of Kimi runs, their execution, results and limits.
- `fallback-safety`: secrets, forbidden operations, privacy exclusions and the provider's credit.

### Modified Capabilities

None in `openspec/specs/`. The touched pieces (`routines`, `session-nudge`, `cloud-tests`, `supervisor-lock`'s
watcher, its Stop hook and the other places where a pause changes behaviour, `handoff-guard`, `account-switch`) gain
small optional branches described in `fallback-routing`.

## What stays on Anthropic (honest scope)

- The desktop app's own turns: the hand-off turn of each supervisor (capped), a session already in the middle of a
  turn until it ends (it is told once and capped), and every prompt the developer types in the app. Moving them needs
  an app restart that only he may do; the notice mentions `claude-desktop-provider` once, as optional.
- Advisor consultations: the hook is never called for them (evidence in `subagent-orchestration`), so only the rule
  discourages them in fallback mode.
- Cloud sessions (`claude --cloud`): they can never run on another provider; `cloud-tests` sends suites to local
  `heavy-job` instead, and nothing new is started in the cloud.
- Callers of `claude -p` outside the toolkit: none found in the developer's projects (search to depth 4), and any that
  appears opts in with `claude-fallback --if-fallback`.

## Impact

- New: `global/modules/provider-fallback.yaml`, `global/scripts/fallback-mode` with `global/scripts/lib/fallback_mode/`,
  `global/scripts/claude-fallback`, `global/scripts/claude-desktop-provider`, `global/hooks/fallback-gate`,
  `global/settings/hooks.fallback.json`, `global/config/fallback-mode.json`, `global/contracts/fallback-mode.yaml`,
  `global/rules/proveedor-de-reserva.md`, `global/skills/supervisa-sesiones/reference/modo-reserva.md`, piece tests.
- Touched: `global/scripts/routines`, `global/scripts/session-nudge`, `global/scripts/cloud-tests`,
  `global/scripts/lib/supervisor/` (watcher, providers, Stop hook, report clock, watchdog, revive, closer, backlog),
  `global/scripts/handoff-guard`, `global/scripts/account-switch`, the supervision skill
  (one pointer), `README.md`, `examples/override-full/`.
- No catalog change under `.claude/` or `.cursor/`: Cursor/Claude parity is unaffected; the validator still runs.
- External: the Ollama service and the developer's prepaid credit, both already in place. Content sent to Kimi leaves
  the machine for Ollama's servers.

## Non-goals

- Closing, restarting or killing the desktop app, arming it to reopen in another mode, or patching its bundled binary.
- Replacing `~/.local/bin/claude` (the updater's versioned link) or putting a `claude` shim in `PATH`.
- Choosing the model per task (that is `omniroute-llm-pool`), measuring Kimi's cost (`usage-watch` may list it as
  unpriced), or topping up the provider's credit.
- A Kimi supervisor that drives desktop sessions: a CLI process has no app session tools.
