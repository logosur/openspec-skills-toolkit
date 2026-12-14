# Proposal — fallback-provider-chain

> **Status:** implemented on branch `feature/fallback-provider-chain`, not merged.
> **Related:** `kimi-fallback` (the reserve provider, its launcher and runs), `fallback-handoff-delivery` (the
> credential's variable and the signals), and `fallback-credit-wait` (a sibling change, spec only: what a run does while
> the provider refuses for credit; this change does not implement it and does not contradict it).

## Why

The reserve mode moves the machine's automatic work to one reserve provider while the plan's usage is nearly spent.
The owner's standing orders for it: when the reserve provider's own allowance runs out, **stop** the work and wait;
**never** fall through to a provider that bills per token. A later order asked for the other way to avoid stopping: buy
two monthly plans from other companies and use them one after the other. With one provider the module cannot do that:
the day the first plan's allowance is spent every reserve run waits, with a second plan paid for and idle.

The design note of 2026-12-07 already named the shape: widen one provider into an ordered group, go on to the next one
when one refuses for quota, and never fall into one that charges per token.

## What changes

- A new optional config key `providers`: an ordered list of provider objects, each with the fields of `provider` plus a
  short kebab-case `name`. Invalid entries are dropped one by one. Absent or empty, nothing changes: the `provider`
  object is a chain of one called `default`, with its state fields, its launcher call and its output exactly as before.
- **Selection.** Each run starts on the first provider of the list that is usable: configured, with its credential
  available when it names one, and not waiting out a refusal. The latch (out of credit, or failed runs, with its retry
  time) and the failure streak become per provider.
- **A provider without a credential is skipped** and says so (`no credential (skipped)`); it never blocks the others.
- **Passing a run on.** When a provider refuses for credit, it is latched and the same run goes on to the next usable
  provider at once, without waiting and without counting a failed attempt. When none is left, the run waits as it
  always did (`pending credit_refused`). A provider that rejects the credential passes the run on too, without a
  retry latch, and stays marked until a run of it signs in; the run ends `blocked credential` only when no provider is
  usable.
- **Never outside the list.** No implicit fallback to an endpoint that is not in `providers` or `provider`; nothing
  enables a paid balance or extra usage.
- **Traceability.** A run records the provider that served it and the ones that refused it first. `run list`, `run
  result`, `run wait` and `status` show it; `status` lists every provider in order with one state each; `doctor`
  checks each and fails only when none is usable.
- **The launcher** serves one provider: `claude-fallback --provider NAME` (unknown name: an error that lists the
  names), or the first usable one. Only that provider's base URL, models and credential reach the process.
- Docs, example override and contract probes for the new key.

Not changed: how the mode is entered and left (`decide.py`), `plan_projects`, excluded projects, the sandbox, the
quarantine flow, and the credit-wait behaviour of `fallback-credit-wait`.

## Impact

`global/scripts/lib/fallback_mode/` (`config.py`, `state.py`, new `chain.py`, `runner.py`, `runs.py`, `cli.py`,
`redact.py`, `decide.py`), `global/scripts/claude-fallback`, `global/hooks/fallback-gate`,
`global/config/fallback-mode.json`, `global/contracts/fallback-mode.yaml`, `global/modules/provider-fallback.yaml`,
`global/rules/proveedor-de-reserva.md`, `global/skills/supervisa-sesiones/reference/modo-reserva.md`,
`examples/override-full/`, tests in `scripts/toolkit/tests/pieces/test_fallback_mode.py`.
