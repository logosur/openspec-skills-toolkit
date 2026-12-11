# Design — subagent-orchestration

Evidence: `evidence/baseline.md` (window A). Labels: **FACT** (read in code, transcripts or the store), **INFERENCE**
(follows from facts), **HYPOTHESIS** (to be checked in the field), **UNKNOWN**.

## Context

- **FACT.** The guidance on launching subagents is spread over: the model-per-role rule (micro-tasks, model per role),
  `subagentes-con-modelo-explicito.md` (model and advisor cap), `multiagente` ("prefer parallel subagents for
  exploration"), `hazlo-en-modo-multiagente` ("relaunch with the exact error"), `openspec-gap-analysis` ("verify a single
  hypothesis" with a quick `explore` subagent), `run-spec` (one fresh-context subagent per phase, deliberate) and
  `supervisa-sesiones` (F6: "subagents or sessions on the model of their role"). None says how many agents to launch
  or how to pack questions.
- **FACT.** Only the rules under `~/.claude/rules` reach every session. Skills reach only the sessions that load them.
  Several of the skills above can be replaced on a machine by its private override (`override/files/<dest>`), so a
  repo edit to a skill may not reach that machine. A rule installed by `core` and not replaced does reach it.
- **FACT.** `agent-model-gate` decides the model of an `Agent` call. It is not called for the advisor.
- **FACT.** `usage-watch` stores per-call usage for main sessions, subagents and the advisor, each subagent's
  description, and the hashed signature of every tool call, but no subagent first prompt (store defect, baseline §
  "Store defect").

## Decisions

### D1 — One always-loaded rule, pointers elsewhere

The packing rules live in one new rule, `global/rules/orquestacion-de-subagentes.md`, installed by `core`, with one
bullet in `global/CLAUDE.md`. Every other text points to it in one line and does not repeat it.

*Why:* a rule that every session loads reaches the supervisors that make most launches (four of the top five sessions, 72 % of all launches), whatever
skill they run and whether or not an override replaces that skill. A separate file rather than more lines in
`subagentes-con-modelo-explicito.md` keeps one subject per rule: that one is about the model, this one about how many
agents and what goes in each. *Alternative rejected:* writing the rules into each skill. That means seven copies to keep
in step, and none reaches a session that runs no skill.

Cursor does not load `~/.claude/rules`. Its texts (`.cursor/skills/*`, `.cursor/rules/*.mdc`) carry the three bullets
that matter there (no agent for a short lookup, one agent per piece with all its questions, the follow-up to the same
agent) in at most three lines.

### D2 — The packing rules (normative text)

The rule file holds exactly these points, in Spanish like the other global rules, in at most 20 lines including the
title and the "why" line. Wording may be polished. Content, thresholds and exceptions may not change.

1. **Why** (one line): a new agent loads about 100,000 tokens before it does anything, and an agent that edits spends
   about a third of its cost finding its way. Many small agents, or launching the same work again, multiply that.
2. **No agent for a short lookup:** what the session can settle itself in a few tool calls (about five: a search, reading
   a file, checking that something exists) it does itself.
3. **One agent per independent piece of work, with everything for it:** all the questions about that piece go in one
   brief. The micro-tasks of the piece are steps of that same brief, each with its check before the next. Never one
   agent per micro-task.
4. **Related questions on the same material go to one agent.** Parallel agents only for disjoint material or files.
5. **A follow-up on the same piece** (a correction, the next step, an observed error) goes to the agent that did it
   (`SendMessage`) when its last activity was at most 5 minutes ago, or when its context is smaller than a fresh
   agent's. Otherwise it goes to a fresh agent whose brief carries the previous result (files, findings, the exact
   error), so it does not explore again.
6. **Deliberate fresh agents**, which are not re-launches and say so in `description`: a change of role or model (spec
   author, then implementer), independent verification or a blind reading, each member of the decision panel, and the
   `run-spec` phases that ask for fresh context.
7. **Plan before launching:** the task list names the agents there will be and the piece each one carries.
8. **Advisor:** one consultation carries every question open at that moment, at the points the model-per-role rule
   names. What documents or a cheap agent settle does not go to the advisor. Its daily cap is not enforced by a hook
   (the host does not call one for the advisor). With the `usage` module installed, `usage-watch` measures it
   (`advisor-excess`).
9. **Measured, not denied:** with the `usage` module installed, `usage-watch agents` reports these numbers and the
   `subagent-churn` rule tells the project's supervisor. No hook denies a launch for how it is packed.

*Derivation from the evidence* (FACT figures, INFERENCE for the link):

| Point | Evidence |
|-------|----------|
| 1 | first call 95.8k tokens median; 29 % of an editing agent's cost before its first edit |
| 2 | 24 short agents, 13 of 23 lookups in 15-minute bursts, first call 70 % of their cost |
| 3 | 36 task-sliced agents (265 units); re-orientation 29 % per new editing agent |
| 4 | 10 read-only parallel batches; 9.1 % of `Read` calls repeat an earlier sibling's |
| 5 | follow-up 0.037 units within 5 min, 0.64 after; fresh first call 0.25 plus re-orientation; 28 re-launches, 278 units |
| 6 | false positives seen in the re-launch list: author then implementer, blind re-reading, templated batches |
| 7 | 409 single-launch messages; the top 5 sessions decide 78 % of launches |
| 8 | 458 consultations, 2.0 units each, 21 session-days above 8; the hook never ran for the advisor |
| 9 | D6 |

### D3 — Pointers and corrections in the other texts

Each edited text grows by at most 3 lines (counted with `wc -l` before and after) and keeps its structure:

- `global/rules/modelo-por-rol.md`, Implementer row or bullet: micro-tasks are steps of one brief per piece, citing the
  new rule. This removes the contradiction between "micro-tasks" and "one agent per piece".
- `global/rules/subagentes-con-modelo-explicito.md`: the advisor sentence states the fact (the hook is not called for
  the advisor, so its cap does not act) and points to `usage-watch` `advisor-excess`. The rest stays.
- `global/skills/supervisa-sesiones/SKILL.md`: the F6 row (execution) adds "packed as the subagent orchestration rule
  says".
- `.claude/skills/multiagente/SKILL.md` and `.cursor/skills/multiagente/SKILL.md`: workflow step 4 no longer says
  "prefer parallel subagents". It says one agent per independent piece with all its questions, parallel only for
  disjoint work, and follow-ups to the same agent. The Claude copy cites the rule; the Cursor copy carries the bullets.
- `.cursor/rules/hazlo-en-modo-multiagente.mdc`: "relanza con el error exacto" becomes "send the exact error to the same
  subagent, or to a fresh one that carries the previous result". Plus the three bullets.
- `openspec-gap-analysis` (`.claude` skill, `.cursor` skill, `.cursor/rules/openspec-gap-analysis.mdc`): the row
  "verify a single hypothesis → `explore`, quick" becomes "the orchestrator itself (`Grep`/`Glob`), no subagent"; "spawn
  subagents when parallel code search helps" becomes "at most one `explore` subagent per iteration focus, carrying all of
  that iteration's questions".
- `run-spec` (`.claude` skill, `.cursor` skill, `.cursor/rules/run-spec-openspec-loop.mdc`): one row in §8 "Token budget":
  inside a phase, subagents follow the packing rule; the fresh-context phases themselves stay as they are.

`panel-de-decision` is not touched: only 1 of 37 panels came within an hour of another in the same session (FACT), so
batching panels would save almost nothing.

### D4 — `usage-watch agents`: the orchestration metrics

A read-only command over the store, with no writes anywhere, for the window that ends at the clock (`--now` /
`USAGE_WATCH_NOW`) and lasts `--days N` (default 7, a positive number). `--since TIME` sets the start instead.
`--project P` restricts to one project. `--json` prints one object; without it, one line per metric.

Definitions (each a field of the JSON):

- **agent in window:** a subagent whose first stored call is inside the window. **panel member:** its description
  matches `panel_pattern`. **non-panel:** every other agent.
- `subagents`, `panel_members`, `nonpanel`, `sessions_with_subagents`.
- `active_session_days`: distinct (session, local calendar day of the first call) pairs over non-panel agents.
  `launches_per_session_day` = `nonpanel` / `active_session_days` (0 when there are none).
- `short`: non-panel agents whose calls carry at most `short_agent_max_tools` tool calls in total (the sum of the
  lengths of their `tools` lists). `short_share` = `short` / `nonpanel`.
- `relaunch`: non-panel agents for which an earlier non-panel agent of the same session started more than
  `relaunch_min_gap_s` and at most `relaunch_max_gap_s` before, and the Jaccard index of the two first prompts' word sets
  is at least `relaunch_similarity`. Words are lower-cased `\w{3,}` tokens. An agent with no first prompt is never a
  re-launch nor a reference, and is counted in `relaunch_unknown`. `relaunch_share` = `relaunch` / `nonpanel`.
- `first_call_ctx_median`: median context of each agent's first call. `first_call_units`: sum of the input side (input,
  cache writes, cache reads; no output) of first calls. `first_call_share` = that / `units.subagent`.
- `units`: `main`, `subagent`, `advisor` (priced as everywhere in `usage-watch`), with `subagent_share` and
  `advisor_share` of their sum.
- `advisor`: `calls`, `session_days` (pairs with at least one consultation), `per_session_day`, `over_cap` (session-days
  with more consultations than the cap). The cap is the `agent-model-gate` piece's `advisor_max_per_day` when that piece
  is installed (the cap the sessions are told about), else `usage-watch`'s own `advisor_max_per_day`. `cap` is printed.

*Why the store and not the transcripts:* before and after are then counted by the same code (FACT: the baseline script
was a one-off and cannot ship). *Why no follow-up count:* the store keeps tool signatures hashed, not tool names, so
`SendMessage` cannot be told apart. Adding names to the store is out of scope.

### D5 — Rule `subagent-churn` (note for the project's supervisor)

For each session, over the last 24 hours, with the D4 definitions restricted to that session: a finding when
`relaunch` ≥ `churn_relaunch_min` (default 3) or `short` ≥ `churn_short_min` (default 3). Evidence: both counts, the
descriptions of the flagged agents (never their prompts) and the transcript locations. Saving per day: the units of the
flagged agents. Proposal kind `note`, applier `project-supervisor`, like `loop` and `large-context`. It groups by project
like the other groupable rules (`subagent-churn-group`, `group_min_sessions`), and the materiality floor applies.

*Why 3:* at 3, A had 4 session-days by re-launches and 3 by short agents (FACT). That is about one note a day across the
machine, which is in proportion to the problem.

### D6 — No deny hook

Considered: a branch in `agent-model-gate`, or a sibling hook, that denies an `Agent` call whose prompt is
near-identical to an earlier agent of the session unless the call carries a mark. Rejected:

- Only 3 re-launches in A repeated the same description (FACT).
- The near-duplicate list mixes real re-launches with legitimate ones: briefs that share a long boilerplate preamble
  but carry different tasks, an author followed by an implementer, a deliberate blind re-reading (FACT, read in the
  list).
- A false deny stalls an unattended session (INFERENCE from the gate's own fail-open design).

Measuring and noting (D4, D5) fits the concentration: the few sessions that launch most are supervisors, which read
`usage-watch` notes.

### D7 — First prompt of a subagent

`collect` records `first_prompt` for a subagent from the first `user` line of its transcript whose content has text (a
string, or a list with a `text` block), whatever its `isSidechain` value, truncated to 2,000 characters as today. An
agent already in the store without it gets it on the next `collect` from the head of its file (stop at the first such
line or after 200 lines), once per agent. This also fixes `expensive-subagents`, which could only see a mark written in
the description.

### D8 — Configuration

New keys in the `usage-watch` piece, each with a generic default and checked like the others (a wrong type or range
keeps the default): `short_agent_max_tools` 5 (int ≥ 0), `relaunch_similarity` 0.6 (0 < x ≤ 1), `relaunch_min_gap_s`
300 (int ≥ 0), `relaunch_max_gap_s` 21600 (int, greater than the minimum, else both keep their defaults),
`churn_relaunch_min` 3 (int ≥ 1), `churn_short_min` 3 (int ≥ 1), and `proposals` entries `subagent-churn` and
`subagent-churn-group`. No project name, path or title in code or defaults.

### D9 — Result of the field measurement of window B (2026-12-10)

**Decision.** The change stays open and is not archived: the four success criteria fail in window B, so task 7.3's
condition for archiving is not met. The rule and the pointers stay installed, `usage-watch agents` and `subagent-churn`
stay, and D6 (no deny hook) is unchanged, because nothing in the measurement shows that a hook would catch the cases
that fail.

**Why.** Window B (2026-11-30 to 2026-12-07 local time, `active_session_days` 47, so not extended) is in
`evidence/measurement.md`:

- SC1: re-launch share 4.37 % against a limit of 2.53 % (A stored 5.06 %).
- SC2: short-agent share 2.32 % against 2.05 % (A 4.1 %).
- SC3: 15.57 launches per active session-day against 9.38 (A stored 10.42): the count went up by half instead of down.
- SC4: 12 of 49 advisor session-days above the cap (24.5 %) against 15.4 % (A stored 21 of 68, 30.9 %), and against
  5.9 % with A-post.

The verdict holds against the recomputed A as well (the store has pruned part of A since). The three projects with most
launches hold 74 % of B's non-panel launches, and the concentration of A is still there. FACT: the rule was installed
on 2026-11-29 (task 6.1) and 7 `subagent-churn` findings exist, all in state `minor`.

**What is not known.** Why the counts did not fall. HYPOTHESIS 1: the rule is read but a text rule alone does not change
how a long-running supervisor or a working session launches agents; its follow-up rows (D2, points 4 and 5) have no
counter that the session sees. HYPOTHESIS 2: SC3 mixes packing with workload; B carried more work per day, and a
per-session-day count rises with it. HYPOTHESIS 3: the sessions that launch most do not load the texts that were edited
(a machine override can replace a skill). None of these is tested.

**Proposed next step** (the supervisor decides; nothing here changes code):

1. Before changing any text, take the 7 `subagent-churn` findings and the re-launched and short agents of the two
   projects with most launches in B, and classify each one: packed wrongly, a legitimate re-launch (D6 lists them), or a
   session that never loaded the rule. This answers hypotheses 1 and 3 with transcripts.
2. If most are packed wrongly by sessions that did load the rule, add a measured nudge instead of a deny: let
   `subagent-churn` surface in the supervisor's own round, with the count of the session, and re-measure. If most are
   legitimate, relax SC1 and SC2 in `proposal.md` with the reason written here.
3. Replace SC3 by a count that does not grow with workload (for example non-panel launches per 1,000 main-session
   responses), keeping the old figure as information, and re-measure on a window C of seven full days after step 2.
4. Archive only when the criteria, as re-stated, pass in window C or the developer accepts the figures as they are.

## Success criteria and how to measure them

The criteria are in `proposal.md` (SC1 to SC4). Procedure:

1. Before 2026-12-06 (the store keeps 15 days, and A starts on 2026-11-22), after D7 has backfilled first prompts, run
   `usage-watch --now 2026-11-29T17:05:24Z agents --days 7 --json` and `… --since 2026-11-28T00:00:00 --json`. Keep both
   outputs in `evidence/measurement.md` and in the vault. They are A and A-post. Without them the criteria cannot be
   judged, because A will be pruned.
2. Window B is the seven full local days starting the day after the install. Run `usage-watch --now <end of B> agents
   --days 7 --json`. If `active_session_days` < 20, use 14 days instead.
3. Pass when SC1 to SC3 hold against A. SC4 is reported against A and A-post. If it holds against A but not against
   A-post, the report says the 2026-11-28 change explains it.
4. **HYPOTHESIS:** most of the drop comes from the supervisors. The report gives the `--project` figures of the three
   projects with most launches in B.

## Testing strategy

- Unit tests in `scripts/toolkit/tests/pieces/test_usage_watch.py`, under a temporary `HOME`, with synthetic transcripts
  built by `usage_watch/fixtures.py`: sidechain first prompt, backfill, each D4 field (including the gap bounds, the panel
  exclusion, `relaunch_unknown`, session-days across midnight and the advisor cap source), `subagent-churn` firing and
  healthy cases, the group, and the config checks.
- `usage-watch self-test` gains the firing and healthy cases of `subagent-churn` and one `agents` case.
- Texts: the repo validator (orphans, citations, parity, frontmatter) and a line-count check of D2 and D3 in the task
  checks.
- Gates: `python3 -m unittest scripts/test_validate_toolkit.py && python3 scripts/validate-toolkit.py`,
  `python3 scripts/privacy-check.py`, `bash examples/override-full/try.sh`, and `openspec validate subagent-orchestration
  --strict`. The whole-tree test discovery is CI's.
