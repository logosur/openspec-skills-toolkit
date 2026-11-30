# Proposal — subagent-orchestration

> **Created by:** `/prepara-tarea subagent-orchestration` — 2026-11-29. Spec only: nothing is implemented by this change's
> author.
> **Related:** `agent-model-gate` (which model a subagent runs on; on by the developer's answer, untouched here),
> `usage-watch` (the measuring piece this change extends; its rule `expensive-subagents` raised the finding whose answer
> asked for this work), `watcher-wake-backoff` (an earlier cut of supervision cost).
> **Excluded on purpose:** a hook that denies a subagent launch. The evidence (design D6) does not support one.

## Why

The developer asked, when he authorised `agent-model-gate`, for a second thing: optimise how sessions orchestrate their
subagents, for example by condensing several queries into one agent instead of one agent each. The goal is fewer and
better-packed launches in every session and project of the machine.

A seven-day baseline read from the local transcripts (`evidence/baseline.md`, aggregated; window
2026-11-22T17:05:24Z to 2026-11-29T17:05:24Z) shows where launches and their cost go (FACT unless marked):

- 699 subagents in 22 sessions of 9 projects, 112 of them decision-panel members. Subagents spent 2,899 of the
  7,315 list-price units of the week (39.6 %); the advisor spent another 927 (12.7 %) in 458 consultations.
- Launches concentrate: the 5 sessions with most launches made 78 % of them and 86 % of the subagent cost. Four of the
  five are project supervisors; the fifth is a long working session that delegates to subagents.
- Every launch starts by loading about 96,000 tokens of context (median of the first call; p10 84k, p90 106k), and an
  agent that writes spends 29 % of its cost before its first edit (re-orientation).
- 28 launches (4.8 % of non-panel launches, 278 units, 9.6 % of subagent cost) re-launched work a sibling agent of the
  same session had started more than 5 minutes before (near-identical prompt). 36 more sliced one piece into
  numbered parts or tasks, one agent each.
- Short lookup-style agents (5 tool calls or fewer) are rare: 24 launches, 4.8 units. Read-only parallel fan-out that
  could have been one agent: 13 launches. Condensing these is right, but it is not where most of the cost is.
- Consultations to the advisor are the larger "query" lever: 2.0 units each (median context 203k tokens), 21 of 68
  session-days above the cap of 8 per day. The cap does not act: `agent-model-gate` has never been called for the
  advisor (no counter file, no advisor line in its log), which its own rule only guessed.
- Following up an agent costs 0.04 units when its last activity was under 5 minutes before, and 0.64 units (median)
  after that, because its whole context is written to the cache again. A fresh launch's first call costs 0.25 units.
- `usage-watch` cannot measure any of this today: it never records a subagent's first prompt (0 of 3,190 agents),
  because its turn-start test skips sidechain lines. As a side effect its `expensive-subagents` rule only sees an
  escalation mark written in the description.

## What Changes

- **One rule that every session loads**, new and short: `global/rules/orquestacion-de-subagentes.md` (module `core`), with
  a bullet in `global/CLAUDE.md`. It states the packing rules of design D2 (no agent for a short lookup; one agent per
  independent piece with all its questions and micro-tasks; related questions on the same material in one agent;
  follow-ups to the same agent within the cache window, otherwise a fresh agent that carries the previous result;
  deliberate fresh agents named; the launch plan in the task list; one advisor consultation with every open question).
- **Pointers instead of copies** in the texts that tell sessions to launch subagents, each kept within its current size
  (+3 lines at most): `multiagente` (Claude and Cursor), `hazlo-en-modo-multiagente` (Cursor rule),
  `openspec-gap-analysis` (both skills and the Cursor rule), `run-spec` (both skills and the Cursor rule), the generic
  `supervisa-sesiones` skill and the generic model-per-role rule. Cursor texts carry the three key bullets inline,
  because Cursor does not load `~/.claude/rules`.
- **Two corrections**: the model-per-role rule says micro-tasks are steps inside one brief, not one agent each; the
  `subagentes-con-modelo-explicito` rule says the advisor cap is measured by `usage-watch`, because the hook is not called
  for the advisor.
- **`usage-watch`**: records each subagent's first prompt (sidechain included) and backfills it once for agents already
  in the store; new read-only report `usage-watch agents` with the orchestration metrics of design D4; new note rule
  `subagent-churn` for the project's supervisor (design D5). Ten rules instead of nine.
- **Machine-side follow-up** (outside this repository): where a machine's override replaces one of the edited texts,
  the override copy gets the same one-line edit, so the change reaches that machine.

## Capabilities

### New Capabilities

- `subagent-orchestration`: the packing rules, where they are written, how the texts that launch subagents point to them,
  and their size limits.

### Modified Capabilities

- `usage-watch`: added requirements only (first prompt of a subagent, the `agents` report, the `subagent-churn` rule and
  its configuration). The base `usage-watch` change is not archived yet, so these are written as ADDED requirements.

## Success criteria (field, measured with `usage-watch agents`)

Window A is the baseline window above, recomputed with `usage-watch agents` itself (task 7.1). Window B is the first seven
full days after the change is installed on the machine. Criteria use counts and shares per active session-day, never
units, because the 2026-11-28 model changes (Sonnet by default, the gate on, the advisor on Opus) lower units by
themselves.

| # | Metric (design D4) | A (transcripts) | Pass in B |
|---|--------------------|----------------:|-----------|
| SC1 | Re-launch share of non-panel launches | 4.8 % | at most half of A |
| SC2 | Short-agent share of non-panel launches | 4.1 % | at most half of A |
| SC3 | Non-panel launches per active session-day | 9.95 | at most 0.9 × A |
| SC4 | Share of advisor session-days above the gate's cap (8 on the measured machine) | 21 of 68 (30.9 %) | at most half of A's share |

B needs at least 20 active session-days; with fewer, B is extended to 14 days. The report shows the post-2026-11-28
subset of A next to A (8.27 launches per session-day, 6.5 % short, 5.6 % re-launch; advisor 2 of 17 session-days above
the cap), so a reader can see whether the model change already moved the counts. SC4 is expected to be dominated by that
change, and the report says so when it holds against A but not against the subset.

## Impact

- Code: `global/scripts/lib/usage_watch/` (`collect.py`, `rules.py`, `cli.py`, `config.py`, a new `agents.py`,
  `selftest.py`, `fixtures.py`), `global/scripts/usage-watch` (docstring), `global/config/usage-watch.json`,
  `global/contracts/usage-watch.yaml`, `global/modules/usage.yaml` (summary), tests in
  `scripts/toolkit/tests/pieces/test_usage_watch.py`.
- Texts: `global/rules/orquestacion-de-subagentes.md` (new), `global/rules/subagentes-con-modelo-explicito.md`,
  `global/rules/modelo-por-rol.md`, `global/CLAUDE.md`, `global/modules/core.yaml`, `global/skills/supervisa-sesiones/SKILL.md`,
  `.claude/skills/{multiagente,openspec-gap-analysis,run-spec}/SKILL.md`, `.cursor/skills/{multiagente,openspec-gap-analysis,run-spec}/SKILL.md`,
  `.cursor/rules/{hazlo-en-modo-multiagente,openspec-gap-analysis,run-spec-openspec-loop}.mdc`.
- Rule budget: the always-loaded rules grow by one file of at most 20 lines.
- Risk: a rule followed too literally merges work that should run in parallel. The rule keeps parallel agents for
  disjoint material and names the deliberate fresh agents (independent verification, panels, fresh-context phases).
- Coordination: another branch is changing `usage-watch`'s answer handling (`flow.py`) at the same time. This change
  touches other files of the same package; the implementer rebases on `main` before the `usage-watch` tasks.

## Non-goals

- Changing which model a role or a subagent uses, the advisor's model or its cap value (the developer's).
- A hook that denies or rewrites an `Agent` call because of how it is packed.
- Changing `run-spec`'s fresh-context phases or the decision panel's three members: both are deliberate.
- Batching decision panels: only 1 of 37 panels came within an hour of another in the same session.
