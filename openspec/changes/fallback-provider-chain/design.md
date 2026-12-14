# Design — fallback-provider-chain

## Decisions

### D1 — The chain, and a chain of one that is today's behaviour

`config.chain(cfg)` is the list of valid `providers` entries, or the `provider` object as one entry named `default`.
`config.explicit(cfg)` is true only for a `providers` list. With a list, `cfg['provider']` is blanked to the inert
default so that code that forgot to ask the chain fails visibly instead of reading the ignored object; `status` says
the `provider` setting is ignored when both are set. `config.for_provider(cfg, name)` returns the config as one provider
sees it (its entry in `provider`, the chain still in the copy); everything that reads one provider's settings (the
probe, the sandbox, the credential, the refusal pattern) is given that.

A chain of one `default` is the legacy shape on purpose: no credential check, no skipping, the launcher called without
`--provider`, and the state fields as they always were.

### D2 — Per-provider state, with `default` on the old fields

The provider called `default` keeps `provider_latch`, `run_fail_streak` and `provider_ok`, so an old state file is read
as the legacy provider and a single provider's file does not change. Any other name uses the maps `provider_latches`,
`provider_streaks` and `provider_oks`, written only while they hold something. The latch, its `credit_retry_min`
re-probe (one run at a time per provider) and the failure streak work as before, per name.

### D3 — Selection

`chain.states` gives each provider one status: `not_configured`, `no_credential` (a `providers` chain only), `latched`
(waiting out its retry time), `probe` (its latch expired: one run may try it), `down`, `unknown` or `ok`.
`chain.pick` takes the first `ok` or `unknown` provider, or a `probe` one whose slot is free or already belongs to the
run. The dispatcher starts a pending run on the first provider that is ready or whose probe it may take, with the
rules it always had for a single provider.

### D4 — No provider can serve the run

If nothing is usable only because of configuration and credentials, with at least one missing credential, the run
starts and ends `blocked credential` with an output that names each provider and why (never a credential). If some
provider is merely out of credit or not answering, the run goes back to the queue (`provider_unavailable`) and waits.
This is narrower than "at least one reason is a credential": a provider out of credit never turns the wait into a
block.

### D5 — Passing a run on

The runner's attempt is a loop. On a credit refusal (read from the CLI's structured result with that provider's own
`credit_refusal_pattern`, as before) that has another usable provider after it, the runner records the refusal
(`record_end`, which latches that provider), adds its name to `refused_by` and runs the same run again on the next
provider with `--provider NEXT`, the retry line in the brief and the attempt count untouched. The final refusal (no
provider left) falls through to the existing branch: attempts + 1, `pending credit_refused`. Notices about the whole
chain (`credit-out`, `unavailable`) are sent only when the chain has just become wholly waiting, and the "back" notices
only when it stops waiting; a single provider going out or coming back while another serves is a log line.

### D6 — Never outside the list

Nothing reads a provider except through the chain. When every provider is latched or unusable the dispatcher starts
nothing, `status` says every reserve provider is out and the work waits, and no endpoint is contacted. No key of the
config enables paid balance or extra usage.

### D7 — Traceability

`run.json` and `result.json` carry `provider` (who served it) and `refused_by`. `run list` and `run result` print a
provider line when the run came from a chain or was refused; a single `default` provider prints nothing new. `status`
lists `providers` in order with exactly one of: `ok`, `out of credit since <time>, retry <time>`, `no credential
(skipped)`, `not answering`, `not configured` (and `ok (not probed yet)` before the first probe); the summary says
`provider ok` while at least one is usable. `doctor` checks each provider and fails only when none is usable. The
rejected-credential record names its provider.

### D8 — The launcher serves one provider

`claude-fallback --provider NAME` picks it; without the option an explicit chain uses the first provider that is
configured, has its credential and is not waiting out a refusal. The gate hook receives the name in
`FALLBACK_MODE_PROVIDER` (only the gate, like the token file path) so that its redaction reads that provider's credential
and no other.

### D9 — A rejected credential passes the run on too

An attempt is a rejection when it is what would end the run `blocked credential`: the CLI exited with an error, its
structured result says 401 or 403 or its first line is the login message, and the attempt left no commit (nor a time or
disk stop, an import or authorship error, or a `blocked` result line). In a `providers` chain the same run then goes on
to the next usable provider: the attempt is not counted, no retry line is added (nothing was done), the rejecting
provider gets no latch (an expired one is dropped) and the run records it in `rejected_by`.

The mark is kept per provider in `credential.json` (the first record on the old fields, the others in `more`) until a
run of that provider signs in. A marked provider is still tried first by every other run, since only a run can show the
credential works again; a run does not go back to a provider of its own `rejected_by` while the mark stands, so a run
that waits for another provider's credit is not started again on every tick. `status` shows each rejection (provider,
run, time) and the provider as `credential rejected`; `doctor` fails once per rejecting provider; the owner gets one
notice per episode.

With no provider left, D4 decides: only configuration and credentials (missing or rejected) in the way ends the run
`blocked credential`, naming each provider and why; a provider out of credit or not answering puts it back in the queue
(`provider_unavailable`), attempts untouched. A final refusal for credit still takes D5's `pending credit_refused`.

## Limits

- A rejection that arrives after the attempt left commits is not passed on: the run ends as a failed attempt with
  those commits in quarantine.
- A run that waits after a rejection does not see a fixed credential by itself: another run of that provider has to
  sign in first, or the run is served by another provider.
- A chain of one `default` behaves as before: a rejection ends the run `blocked credential`.
- A refusal for credit that arrives after the CLI has already changed files in the clone starts the next provider on a
  fresh private clone, as a retry always did.
