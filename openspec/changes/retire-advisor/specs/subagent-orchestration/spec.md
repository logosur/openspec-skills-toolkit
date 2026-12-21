## MODIFIED Requirements

### Requirement: One always-loaded rule holds the packing rules
The toolkit SHALL ship `global/rules/orquestacion-de-subagentes.md`, installed by the `core` module to `rules/orquestacion-de-subagentes.md`, stating the packing points of design D2 in at most 20 lines. `global/CLAUDE.md` SHALL point to it in one bullet.

#### Scenario: Installed by core
- **WHEN** `python3 scripts/validate-toolkit.py` runs on the tree
- **THEN** it exits 0, and `global/modules/core.yaml` lists the rule with destination `rules/orquestacion-de-subagentes.md`

#### Scenario: Short enough to load everywhere
- **WHEN** the lines of `global/rules/orquestacion-de-subagentes.md` are counted
- **THEN** there are at most 20

#### Scenario: Every point is present
- **WHEN** the rule is read
- **THEN** it names: about five tool calls as the lookup limit; one agent per piece with its micro-tasks as steps of one brief; parallel agents only for disjoint material; `SendMessage` within 5 minutes or with a smaller context, otherwise a fresh agent carrying the previous result; role or model change, independent verification, panel members and fresh-context phases as deliberate fresh agents; the plan in the task list; a complex decision settled with the documents and then the decision panel, with no separate second opinion; `usage-watch agents` and `subagent-churn`

#### Scenario: The global instructions point to it
- **WHEN** `global/CLAUDE.md` is read
- **THEN** one bullet cites `~/.claude/rules/orquestacion-de-subagentes.md`

## REMOVED Requirements

### Requirement: The advisor cap is described as it works
**Reason**: the advisor tool is retired, so no rule describes its cap or its measurement any more.
**Migration**: `subagentes-con-modelo-explicito.md` states that `agent-model-gate` enforces explicit models and the `[opus: ...]` mark, and that `advisor_max_per_day` is retired and ignored.
