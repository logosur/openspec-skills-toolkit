# Spec Delta — usage-watch (subagent orchestration)

## ADDED Requirements

### Requirement: A subagent's first prompt is recorded
`usage-watch collect` SHALL record, for every subagent, `first_prompt`: the text of the first `user` line of its transcript
whose content is a string or holds a `text` block, whatever that line's `isSidechain` value, truncated to 2,000
characters. A subagent already in the store without `first_prompt` SHALL get it on the next `collect`, read from the head
of its transcript (until the first such line or 200 lines, whichever comes first), once per agent, without moving the
file's counting cursor.

#### Scenario: Sidechain first line
- **WHEN** a synthetic subagent transcript starts with a `user` line marked `isSidechain: true` whose content is a string
- **THEN** after `collect` the store holds that string as the agent's `first_prompt`

#### Scenario: Backfill of an agent counted before the fix
- **WHEN** the store holds an agent with calls but no `first_prompt`, and its transcript cursor is past the first line
- **THEN** the next `collect` fills `first_prompt` from the file's head, counts no call twice, and a later `collect`
  does not read the head again

#### Scenario: The escalation mark in the prompt is now seen
- **WHEN** two expensive-model subagents carry `[opus: <reason>]` only in their prompt and the threshold is 2
- **THEN** `detect` raises no `expensive-subagents` finding for them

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
  `advisor`, `subagent_share`, `advisor_share`) and `advisor` (`calls`, `session_days`, `per_session_day`, `over_cap`,
  `cap`), all zero, and the exit code is 0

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
- **WHEN** the installed `agent-model-gate` piece sets `advisor_max_per_day` 8, `usage-watch`'s own key is 4, and a
  session-day has 6 advisor calls
- **THEN** `advisor.cap` is 8 and `advisor.over_cap` is 0

#### Scenario: Read-only
- **WHEN** `agents` runs on a populated store
- **THEN** no file under `state_dir` or `page_path` changes (same modification times and contents)

#### Scenario: A past window
- **WHEN** `--now` names a past time and `--days 7`
- **THEN** only calls whose agents started inside those 7 days count, and later records are ignored

### Requirement: Subagent-churn rule
`detect` SHALL raise a `subagent-churn` finding, a `note` for `project-supervisor`, for a session whose last 24 hours
hold `relaunch` ≥ `churn_relaunch_min` or `short` ≥ `churn_short_min` (the `agents` definitions, restricted to that
session). Its saving SHALL be the flagged agents' units; it SHALL fold into `subagent-churn-group` like the other
groupable rules and SHALL be subject to the materiality floor.

#### Scenario: Re-launches fire
- **WHEN** a session re-launched near-identical work three times in 24 hours, and `churn_relaunch_min` is 3
- **THEN** one `subagent-churn` finding is raised for that session, with applier `project-supervisor`

#### Scenario: Healthy session
- **WHEN** a session launched ten non-panel agents with distinct prompts and more than 5 tool calls each
- **THEN** no `subagent-churn` finding is raised

#### Scenario: Self-test
- **WHEN** `usage-watch self-test` runs
- **THEN** it reports a firing and a healthy case for `subagent-churn` and one `agents` case, all ok

### Requirement: A subagent-churn finding shows no prompt
A `subagent-churn` finding SHALL carry both counts, the descriptions of the flagged agents and their transcript
locations, and SHALL NOT carry any first-prompt text.

#### Scenario: Prompts stay out of the finding
- **WHEN** a `subagent-churn` finding is shown with `usage-watch show`
- **THEN** it lists descriptions and locations, and no first-prompt text

### Requirement: Orchestration thresholds are configuration with generic defaults
The `usage-watch` piece SHALL accept the keys of design D8 with its defaults. A value of the wrong type or out of range
SHALL keep the default, and a `relaunch_max_gap_s` not greater than `relaunch_min_gap_s` SHALL make both keep theirs. No
project name, path pattern or title SHALL be written in the code or the default config.

#### Scenario: Defaults
- **WHEN** the piece sets none of the new keys
- **THEN** the effective values are `short_agent_max_tools` 5, `relaunch_similarity` 0.6, `relaunch_min_gap_s` 300,
  `relaunch_max_gap_s` 21600, `churn_relaunch_min` 3 and `churn_short_min` 3, and `proposals` holds `subagent-churn` and
  `subagent-churn-group`

#### Scenario: Bad similarity
- **WHEN** the piece sets `relaunch_similarity` to 1.5
- **THEN** the report and the rule use 0.6

#### Scenario: Inverted gaps
- **WHEN** the piece sets `relaunch_min_gap_s` 600 and `relaunch_max_gap_s` 300
- **THEN** both keep 300 and 21600
