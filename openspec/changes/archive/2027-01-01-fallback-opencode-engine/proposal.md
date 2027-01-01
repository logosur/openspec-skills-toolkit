# Proposal — fallback-opencode-engine

> **Status:** specification only. No product code is written by this change document.
> **Related:** `fallback-provider-chain` (the ordered chain and how a run passes on), `supervisor-fallback-relay` (the
> isolated clone, the sandbox and the quarantine), `fallback-credit-wait` (what a run does while a provider refuses).

## Why

The reserve mode can only use providers that speak the Anthropic wire format, because its single engine is the Claude
CLI against `/v1/messages`. Some providers serve only part of their catalogue there: their current open models, which
have tool calling and work as agents, answer 400 on `/v1/messages` and are reachable only through
`/v1/chat/completions` or `/v1/responses`. Those models are paid for and unused, and the chain has fewer providers to
pass a run on to when the first ones run out of credit.

The opencode client is a single binary, speaks that format, runs without a terminal and prints JSON events. It has
already answered against such a provider. What it does not have is what the Claude CLI brings to a run: an inner shell
sandbox, the `fallback-gate` hook and the structured result the runner reads. This change specifies those three pieces
along with the engine, so that a run of it is held to the same contract.

## What changes

- **A new optional field `engine` in an entry of `providers`:** `"claude"` (default, unchanged) or `"opencode"`. An
  opencode entry also takes `wire` (only `"openai-compatible"`) and the optional `limit`, `stall_s` and `binary`.
- **A second launcher for runs,** `fallback-opencode`. The runner picks the launcher by the engine of the selected
  provider. It writes a private configuration with one provider, runs `opencode run --pure --format json` inside the
  same outer sandbox and network relay, and prints one result object in the shape the runner already reads.
- **A shell wrapper.** Every command the model runs goes through the existing gate decision and then through its own
  inner sandbox, without the credential, the network or write access to `.git`.
- **Failures** (credit, credential, unknown) are read from the engine's error events and take today's paths: latch and
  pass on, mark and pass on, or `model_failed`. A silent engine is stopped by a stall limit.
- **A provider whose engine cannot run is skipped** as `no_engine` and never blocks the chain. `status` and `doctor`
  show engine, binary, version and model.
- **Token usage** of an opencode run is recorded. Claude runs record none today; that gap is stated, not closed here.

Not changed: how the mode is entered and left, `plan_projects`, excluded projects, the run queue, the quarantine and its
review, the check of a run, Claude-engine providers, and `claude-fallback`, which offers Claude-engine providers only.

Not included: a gateway or any other network service, the codex engine, the `/v1/responses` format, an interactive
opencode session.

## Impact

- `global/scripts/lib/fallback_mode/`: `config.py`, `chain.py`, `runner.py`, `runs.py`, `cli.py`, `sandbox.py`,
  `isolation.py`, `redact.py`; new `opencode.py`.
- New `global/scripts/fallback-opencode` (launcher) and `global/scripts/fallback-opencode-shell` (wrapper);
  `global/scripts/claude-fallback` only refuses or skips the entries it cannot serve.
- `global/config/fallback-mode.json`, `global/contracts/fallback-mode.yaml`, `global/modules/provider-fallback.yaml`,
  `global/rules/proveedor-de-reserva.md`, `global/skills/supervisa-sesiones/reference/modo-reserva.md`,
  `examples/override-full/config/fallback-mode.json`.
- Tests in `scripts/toolkit/tests/pieces/test_fallback_mode.py`.
- The opencode binary is an optional dependency that the module never installs or updates.
