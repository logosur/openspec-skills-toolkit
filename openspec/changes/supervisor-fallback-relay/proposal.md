# Proposal — supervisor-fallback-relay

> **Created by:** the spec author of the supervision toolkit — 2026-12-07
> **Status:** spec only. Nothing is implemented by this change's branch; implementation is ordered later by the
> project's supervisor from these files.
> **Related:** `task-watchdog` (merged; its rule «a standing order ships as detector + signal + gate» is applied
> here to the reserve mode). The module this change extends has no spec of its own in `openspec/specs/`; everything
> it does today is cited below as FACT and is not specified again unless this change alters it.

## Why

The module `provider-fallback` already moves work to a reserve provider when the plan is nearly spent, and its
gate already refuses subagents and new sessions while that mode is on. It was built around one provider: a local
service with a health URL, a systemd unit to start and a credential written into the configuration piece. What is
missing or wrong for the order it now has to carry:

- **One threshold for two windows, and 85.** The same number decides for the 5-hour and the weekly window
  (`decide.entering`, `config.DEFAULTS['threshold_pct']`). The order is 90, and different per window.
- **Paid extra usage hides the problem.** When extra usage is on with a cap, the decision does not enter the reserve
  mode until the extra budget is itself near its threshold (`decide.capped_extra`). Every turn of a supervisor then
  runs on billed usage and nothing says so: the two app-side reading sources drop the extra-usage block
  (`session_usage.py`, `app_history.py`) and the status line never shows it.
- **The provider is hard-wired to a local service.** The default base URL, health URL and systemd unit name a local
  Ollama service; `doctor` fails when the health URL does not answer; the launcher puts the token from the
  configuration piece into the environment of the child.
- **A provider without credit stays dead.** After one refusal for lack of credit the state is latched and the timer
  never probes or dispatches again until the state file goes stale. A quota that recovers is never used, and the run
  that was refused is recorded as failed, so its work does not «wait»: it is lost until somebody queues it again.
- **The supervisor can do nothing during an episode.** The watcher emits `FALLBACK` once and then holds without
  emitting anything else until the episode ends, and the gate gives a session 25 tool calls for the whole episode.
  A weekly episode lasts days: finished reserve runs pile up unintegrated, a failed one is seen only at the end, and
  the next brief of a piece cannot be queued.
- **The rule exists as text only.** The skill says «no advisor» during an episode; the gate does not deny the
  advisor. The skill also names one provider and a fixed 85 % / 75 % pair in five places.

## What Changes

All of it extends the `provider-fallback` module and the supervision skill; no new module.

- **Detection per window.** `threshold_pct_by_window` (default 90 for each counted window; `threshold_pct` stays as
  the value for a window the map does not name, and its default becomes 90). Paid extra usage no longer delays the
  entry: it is not plan, it is money. The state file, `fallback-mode status`, the flip notice, the gate's notice and
  the `FALLBACK` signal all say whether paid extra usage is on and what could be read of its use.
- **Any Anthropic-compatible endpoint.** The provider's base URL and model names live in the private machine
  configuration. The credential is read from a file at launch (path and variable name are configuration; the token is
  not) and is redacted from everything the module writes. Two model tiers: main and small.
- **Optional health and service.** An empty `health_url` or `service` means «none»: no probe, no unit to start. A
  provider is then known by its runs.
- **Quota exhausted means wait.** A run refused for lack of credit goes back to the queue; one run is tried again
  per retry interval; nothing selects another provider or a plan model.
- **Gate on delegation.** Past the threshold the gate refuses, from the first call of a turn, every tool that starts
  a subagent, a session or an advisor call, and the messages that would wake another session. It lets the supervisor
  verify, integrate and record within a budget per turn, plus one independent review per finished run.
- **Signals.** `FALLBACK` carries the reading; a new `FALLBACK_RUN` wakes the supervisor when a reserve run of its
  project finishes, fails or is held for credit, so it integrates and queues the next brief during the episode.
- **The context of a reserve run.** Today the launcher controls the environment, the network and three read
  denials; whether a reserve run also sends the machine's global rules, its memory or the data of other projects has
  not been measured. From now on a run sends only its brief, a private copy of its published branch and the rules of
  its project as the reviewed branch holds them: the launch loads no setting source and nothing of its copy, the
  sandbox denies the rest, and `fallback-mode doctor` checks it. The run works in that private repository and never
  sees the developer's; its commits come back, through checks, to a quarantine ref and no branch: nothing it wrote is
  checked out, run, loaded as configuration or fed to the next run before the supervisor reviews it, fast-forwards
  the branch and publishes it (design D15, D16, D17).
- **Skill.** `reference/modo-reserva.md` is rewritten without a provider name (one appears only as an example) and
  without fixed percentages; the manual procedure without the module is removed; new rows in `vigilancia.md`; one
  entry in `cambios.md` for running supervisors.

## Capabilities

### New Capabilities

- `reserve-provider-relay`: detection at a threshold per window, the reserve provider as any compatible endpoint
  with a credential read from a file, optional health, work that waits when the reserve quota is exhausted, the
  gate that stops delegation and lets verification through, and the context a reserve run may send.
- `supervisor-reserve-relay`: the watcher signals of an episode, what the supervisor still does during it, how it
  spends little, and how running supervisors learn the change without waking paused projects.

## Impact

- Code (`global/scripts/lib/fallback_mode/`): `config.py` (keys and defaults), `decide.py` (per-window threshold,
  extra usage reported not obeyed), `state.py` (reading fields), `cli.py` (status, doctor, latch handling),
  `provider.py` (optional health and service), `claude-fallback` (credential from file, tiers, redaction),
  `runs.py` and `runner.py` (a refused run waits, the retry probe, the lines of the preamble), `sandbox.py` (the
  mandatory read denials, the launch without the machine's context), `doctor` (the context check).
- Hook: `global/hooks/fallback-gate` (denied tools, budget per turn, review exception, the new wake marker).
- Supervision: `global/scripts/lib/supervisor/watch.py` (`FALLBACK` fields, `FALLBACK_RUN`), the skill references
  `modo-reserva.md`, `vigilancia.md`, `cambios.md`, one row of `SKILL.md` (same size or smaller), the rule
  `proveedor-de-reserva.md`.
- Configuration and wiring: `global/config/fallback-mode.json`, `global/modules/provider-fallback.yaml` (summary),
  `global/contracts/fallback-gate.yaml`, `fallback-mode.yaml`, `examples/override-full/config/fallback-mode.json`.
- Tests: `scripts/toolkit/tests/pieces/test_fallback_mode.py` and the supervision piece tests, always in a temporary
  `HOME` with a fake CLI (`FALLBACK_CLAUDE_BIN`) and a fake usage answer.
- Behaviour for a consumer: opt-in as before (the module is inert as shipped). A machine that already uses the module
  notices four things after this change: the default threshold is 90 instead of 85; a capped extra usage no longer
  keeps the mode off; `provider.auth_token` is ignored (a `doctor` warning says which key replaces it); a session in
  an episode gets its budget back at every turn.
- Risk: a remote provider receives every reserve brief off the machine. Unchanged in kind (the module says so
  today). The controls are the privacy exclusion of a project and, from this change, the context of a run: its brief,
  a private copy of its branch and nothing else of the machine. What a run sends today is measured first (task 0.4), because nobody
  has recorded it.
- `proveedor-de-reserva.md` says today that the launcher starts from an allowed environment and hands the process no
  credential; after this change it also says what the process may read and send.

## Non-goals

- Switching the provider or the model of a running session: the desktop application cannot do it for a session, and
  no piece of this change executes `claude-desktop-provider`.
- More than one reserve provider, or choosing between providers by price, speed or quota.
- Changing the sandbox of the launcher (bubblewrap and socat stay mandatory).
- Relaying the work of a session the developer is typing in: that session keeps its gate, and the developer may open
  `claude-fallback` in a terminal, as today.
- The usage subsupervision (`usage-watch`) and the model-per-role rule.
