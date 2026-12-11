# subagent-orchestration Specification

## Purpose

Make sessions launch fewer, better-packed subagents: one always-loaded rule holds the packing rules, the texts that launch subagents point to it instead of repeating it, and it agrees with the model-per-role rule and with how the advisor cap actually works.

## Requirements

### Requirement: One always-loaded rule holds the packing rules
The toolkit SHALL ship `global/rules/orquestacion-de-subagentes.md`, installed by the `core` module to
`rules/orquestacion-de-subagentes.md`, stating the nine points of design D2 in at most 20 lines. `global/CLAUDE.md` SHALL
point to it in one bullet.

#### Scenario: Installed by core
- **WHEN** `python3 scripts/validate-toolkit.py` runs on the tree
- **THEN** it exits 0, and `global/modules/core.yaml` lists the rule with destination `rules/orquestacion-de-subagentes.md`

#### Scenario: Short enough to load everywhere
- **WHEN** the lines of `global/rules/orquestacion-de-subagentes.md` are counted
- **THEN** there are at most 20

#### Scenario: Every point is present
- **WHEN** the rule is read
- **THEN** it names: about five tool calls as the lookup limit; one agent per piece with its micro-tasks as steps of one
  brief; parallel agents only for disjoint material; `SendMessage` within 5 minutes or with a smaller context, otherwise
  a fresh agent carrying the previous result; role or model change, independent verification, panel members and
  fresh-context phases as deliberate fresh agents; the plan in the task list; one advisor consultation per moment;
  `usage-watch agents` and `subagent-churn`

#### Scenario: The global instructions point to it
- **WHEN** `global/CLAUDE.md` is read
- **THEN** one bullet cites `~/.claude/rules/orquestacion-de-subagentes.md`

### Requirement: The rule does not claim what is not installed
The rule SHALL make its references to `usage-watch` conditional on the `usage` module being installed, and SHALL NOT
cite a `~/.claude/` path that `core` does not install.

#### Scenario: Core alone
- **WHEN** the validator checks citations for the `core` module without `usage`
- **THEN** no `global-citation` error is raised for the new rule

### Requirement: The texts that launch subagents point to the rule instead of repeating it
The texts listed in design D3 SHALL each carry a pointer to the packing rule (Claude texts) or its three key bullets
(Cursor texts, which do not load `~/.claude/rules`), SHALL NOT encourage the opposite, and SHALL each grow by at most 3
lines.

#### Scenario: No advice to fan out by default
- **WHEN** the `multiagente` skills are searched for "Prefer parallel subagents"
- **THEN** there is no match, and step 4 says one agent per independent piece, parallel only for disjoint work

#### Scenario: Follow-up instead of re-launch in the Cursor multi-agent rule
- **WHEN** `.cursor/rules/hazlo-en-modo-multiagente.mdc` is read
- **THEN** a failure goes back to the same subagent with the exact error, or to a fresh one that carries the previous
  result

#### Scenario: A single-hypothesis check is not an agent
- **WHEN** the `openspec-gap-analysis` texts are read
- **THEN** checking that one file or symbol exists is done by the orchestrator with a search tool, and an iteration
  focus has at most one `explore` subagent carrying all its questions

#### Scenario: run-spec keeps its phases
- **WHEN** the `run-spec` texts are read
- **THEN** each phase still runs in a fresh-context subagent, and the token budget section has one row saying that
  subagents inside a phase follow the packing rule

#### Scenario: Cursor texts carry the bullets
- **WHEN** a `.cursor/` text of design D3 is read
- **THEN** it says: no agent for a short lookup, one agent per piece with all its questions, and the follow-up goes to
  the same agent

#### Scenario: Size kept
- **WHEN** each listed file's line count is compared with its count on `main` before this change
- **THEN** none grew by more than 3 lines

#### Scenario: Parity kept
- **WHEN** `python3 -m unittest scripts/test_validate_toolkit.py && python3 scripts/validate-toolkit.py` runs
- **THEN** both exit 0

### Requirement: The model-per-role rule and the packing rule agree
`global/rules/modelo-por-rol.md` SHALL say that micro-tasks are steps of one brief per piece of work, not one agent each,
and SHALL cite the packing rule.

#### Scenario: Implementer row
- **WHEN** the Implementer row or bullet of `global/rules/modelo-por-rol.md` is read
- **THEN** it says the micro-tasks of a piece go in one agent's brief, each with its check

### Requirement: The advisor cap is described as it works
`global/rules/subagentes-con-modelo-explicito.md` SHALL say that the host does not call `agent-model-gate` for the advisor,
so its daily cap does not act, and that `usage-watch`'s `advisor-excess` rule measures it when the `usage` module is
installed. It SHALL NOT change any other statement of that rule.

#### Scenario: No promise of enforcement
- **WHEN** the rule's advisor sentence is read
- **THEN** it does not say the gate imposes the advisor cap, and it names `advisor-excess`

### Requirement: An override that replaces an edited text gets the same edit
For a machine whose override replaces one of the edited texts, the change SHALL NOT be counted as installed there until
the override's copy carries the same pointer or bullets. This is checked with `./install.sh drift`, which lists those
files as `override-base-changed`.

#### Scenario: Override copy left behind
- **WHEN** `./install.sh drift` lists one of the edited texts as `override-base-changed` after the install
- **THEN** the machine-side task stays open until that override copy carries the pointer
