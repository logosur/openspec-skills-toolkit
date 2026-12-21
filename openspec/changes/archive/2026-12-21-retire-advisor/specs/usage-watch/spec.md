## MODIFIED Requirements

### Requirement: Cache writes and advisor calls are split out
A response's cache writes SHALL be split into 5-minute and 1-hour writes from `cache_creation`; when only `cache_creation_input_tokens` is present, all of it SHALL count as 5-minute writes. Old records with `advisor_message` iterations SHALL still be counted as separate calls, so past totals do not change.

#### Scenario: Cache split
- **WHEN** a response reports 100 one-hour and 50 five-minute cache-write tokens
- **THEN** the call records `cw1h` 100 and `cw5` 50

#### Scenario: Only the total is present
- **WHEN** a response reports `cache_creation_input_tokens` 80 and no `cache_creation`
- **THEN** the call records `cw5` 80 and `cw1h` 0

#### Scenario: Advisor iteration
- **WHEN** a stored response (written while the retired advisor existed) carries one `message` iteration and one `advisor_message` iteration
- **THEN** the session has one main call and one call of kind `advisor`, each with its own tokens, and no rule or report treats it specially

### Requirement: A finding is complete and is never raised twice
Each finding SHALL carry an id `<rule>-<10 hex>` derived only from the rule, the scope and the rule's discriminator, the scope, the evidence in figures, an estimated saving per day, the proposal with its kind (`config`, `session-model`, `session-effort`, `note`), who applies it, how it is undone, its state and its history. `detect` SHALL NOT add a finding whose id is already stored, and SHALL only refresh the evidence of a finding still `new`.

#### Scenario: Detected again while new
- **WHEN** `detect` runs twice over the same fixtures
- **THEN** the store holds one finding per rule and scope, with `last_seen` updated

#### Scenario: One config proposal from many sessions
- **WHEN** three sessions each trigger `expensive-subagents`
- **THEN** the store holds one machine-wide finding proposing `agent-model-gate` `enabled` = true, listing the sessions as evidence

#### Scenario: Value already in effect
- **WHEN** the installed `agent-model-gate` piece already has `enabled` true
- **THEN** no finding proposing that change is raised

#### Scenario: Detected again after being asked or rejected
- **WHEN** a finding is `asked` or `rejected` and `detect` sees the same pattern again
- **THEN** no new finding is added and the stored one is unchanged

### Requirement: Thresholds and paths are configuration with generic defaults
Every threshold, pattern, path, price weight and text of `usage-watch` SHALL come from the `usage-watch` config piece read with `toolkit_config`; a value of the wrong shape SHALL keep the default; a missing or corrupt piece SHALL give the defaults. The default piece SHALL contain no price, figure or name observed on a particular machine, and `order_text` SHALL default to empty.

#### Scenario: Corrupt config
- **WHEN** the installed `usage-watch.json` is not valid JSON
- **THEN** every subcommand runs with the defaults and exits as it would with them

#### Scenario: Wrong shape
- **WHEN** the config sets `expensive_subagents_min` to the string "many"
- **THEN** the rule uses the default threshold

#### Scenario: A retired key
- **WHEN** an old config still sets `advisor_max_per_day`
- **THEN** it loads without an error, the key is not in the loaded values and the other keys of that file apply

### Requirement: `usage-watch agents` reports the orchestration metrics
`usage-watch agents [--days N | --since TIME] [--project P] [--json]` SHALL compute every field of design D4, with
D4's definitions, from the store only and writing nothing, for the window that ends at the clock and lasts `N` days
(default 7, any positive number) or starts at `TIME`. `--json` SHALL print one JSON object; without it, one line per
field. A bad argument SHALL exit 2.

#### Scenario: Every field is present
- **WHEN** `agents --json` runs on an empty store
- **THEN** the object holds `window`, `subagents`, `panel_members`, `nonpanel`, `sessions_with_subagents`,
  `active_session_days`, `launches_per_session_day`, `short`, `short_share`, `relaunch`, `relaunch_share`,
  `relaunch_unknown`, `first_call_ctx_median`, `first_call_units`, `first_call_share`, `units` (`main`, `subagent`,
  `subagent_share`), all zero, and the exit code is 0; there is no `advisor` section

#### Scenario: Panel members are apart
- **WHEN** the window holds three subagents described `Panel …` and two others
- **THEN** `panel_members` is 3, `nonpanel` is 2, and no panel member counts in `short` or `relaunch`

#### Scenario: Short agent
- **WHEN** one non-panel agent's calls carry 5 tool calls in total and another's carry 6, with `short_agent_max_tools` 5
- **THEN** `short` is 1

#### Scenario: Re-launch inside the gap bounds
- **WHEN** a session has two non-panel agents whose first prompts share at least 60 % of their words, the second started
  10 minutes after the first
- **THEN** `relaunch` is 1

#### Scenario: Templated parallel work is not a re-launch
- **WHEN** the same two agents started 2 minutes apart, or 7 hours apart
- **THEN** `relaunch` is 0

#### Scenario: Unknown prompt
- **WHEN** a non-panel agent has no `first_prompt`
- **THEN** it counts in `relaunch_unknown` and is neither a re-launch nor a reference for another agent

#### Scenario: Session-days are local calendar days
- **WHEN** one session launches a non-panel agent at 23:50 and another at 00:10 local time
- **THEN** `active_session_days` is 2

#### Scenario: Advisor cap source
- **WHEN** the installed `agent-model-gate` piece sets `advisor_max_per_day` 8 and a session-day has 6 old advisor calls
- **THEN** the report holds no `advisor` section, no cap and no over-cap count

#### Scenario: Read-only
- **WHEN** `agents` runs on a populated store
- **THEN** no file under `state_dir` or `page_path` changes (same modification times and contents)

#### Scenario: A past window
- **WHEN** `--now` names a past time and `--days 7`
- **THEN** only calls whose agents started inside those 7 days count, and later records are ignored


## REMOVED Requirements

### Requirement: Advisor-excess rule
**Reason**: the advisor tool is retired and the rule only measured a cap that no hook enforced.
**Migration**: none; findings already stored with the rule id stay readable and are measured with the generic figure.
