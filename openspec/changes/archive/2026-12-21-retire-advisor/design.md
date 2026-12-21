# Design — retire-advisor

## Facts

| # | Fact | Source |
|---|------|--------|
| F1 | Claude Code announces that the advisor will be switched off in early January and recommends choosing one strong model. | the client's deprecation notice (summarised in the proposal) |
| F2 | The advisor was a server-side tool: the host never fired `PreToolUse` for it, so the gate's cap never acted and `usage-watch` only measured it. | `openspec/specs/subagent-orchestration` (requirement "The advisor cap is described as it works") |
| F3 | The pieces that went to the advisor already had a non-advisor path: an `[opus: ...]` `Agent` for spec writing, the decision panel for a decision documents do not settle. | `global/rules/modelo-por-rol.md` |
| F4 | `load_checked` keeps only the keys of a piece's defaults, so a key removed from the defaults is ignored in an old override. | `global/scripts/lib/toolkit_config.py` |

## Decisions

- **D1. No replacement tool, no new key.** The advisor is not replaced by anything that imitates it. Model choice stays
  by role and by the objective of the piece (the Opus cases of the role rule); a second opinion becomes either the
  capable author (spec, brief) or the panel (a decision). Reason: the order of deciders already ended in the panel.
- **D2. Austerity gets simpler, not weaker.** Under `austerity: true` Opus and Fable stay denied except for the panel;
  the pieces that would go to Opus go to Sonnet alone. The panel stays on the capable model.
- **D3. The retired key is tolerated, never an error.** `advisor_max_per_day` is removed from the shipped defaults of
  `agent-model-gate` and `usage-watch`. Because only default keys count (F4), an override that still carries it loads and
  the value is ignored. The hook's docstring says so; a test pins it for both pieces and for the installer.
- **D4. Old records keep counting.** The collector keeps reading `advisor_message` iterations as calls of kind `advisor`:
  dropping them would lower the totals of transcripts that already exist. Only what watched the cap goes: the rule, its
  proposal, its metric and the `agents` section. A stored `advisor-excess` finding stays readable; `measure` falls back to
  the generic figure for it.
- **D5. Reserve mode loses the special case.** The matcher of the gate hook for `fallback` is `.*`, so removing `advisor`
  from `relay_denied_tools` needs no registration change. A stray `advisor` call during an episode is an ordinary tool call
  counted in the turn budget.
- **D6. Pending changes are edited, archived ones are not.** The active changes that spec'd the advisor refusal
  (`supervisor-fallback-relay`) or its mention in texts (`kimi-fallback`, `fallback-switch-resume`) are edited to match the
  code. Their dated evidence tables (E9, F17, F18) stay as history.
- **D7. Skill reload.** `supervisa-sesiones/reference/cambios.md` gets a dated entry whose only step is to stop consulting
  the advisor; no watcher rearm, no command.

## Risks

- A session whose context still tells it to consult the advisor fails softly: the tool is gone or ignored once it is switched off,
  and until then nothing counts it. Mitigation: the rule files and the skill reference say what to do instead.
- Stored findings with the old rule id still exist: they are read, never produced again.
