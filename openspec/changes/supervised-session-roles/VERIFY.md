# VERIFY — supervised-session-roles

State on 2026-12-29: specification only. No requirement has code, so none is verified. The table says which test has to
prove each one; class names are those of `tasks.md`.

| Req | Proof required | Task | State |
|-----|----------------|------|-------|
| SR1 roles | `TransitionTest`, `GateFileTest`, `GateShellTest`, `MarkerTest` | 2.3, 5.1, 5.2, 6.1 | pending |
| SR2 no role, no change | `GateFileTest`, `GateTextTest` | 5.1, 5.4 | pending |
| SR3 product file | `ProductFileTest` | 4.1 | pending |
| SR4 shell | `RedirectionTest`, `CommandTest`, `ReadOnlyTest`, `GateShellTest` | 3.1, 3.2, 3.4, 5.2 | pending |
| SR5 commit | `CommitTest`, `GateShellTest` | 3.3, 5.2 | pending |
| SR6 signals | `SignalTest` | 4.2 | pending |
| SR7 new change | `FindChangeTest`, `SignalTest` | 1.1, 4.2 | pending |
| SR8 declaring | `TransitionTest`, `RoleCommandTest`, `GateSubagentTest` | 2.3, 2.4, 5.3 | pending |
| SR9 releasing | `TransitionTest`, `RoleCommandTest` | 2.3, 2.4 | pending |
| SR10 steps | `PreparaTest`, `RepasaTest`, `RunTest`, `FindChangeTest` | 1.1 to 1.4 | pending |
| SR11 no steps, no product | `GateFileTest`, `GateShellTest` | 5.1, 5.2 | pending |
| SR12 which change | `FindChangeTest`, `GateFileTest` | 1.1, 5.1 | pending |
| SR13 subagents | `GateSubagentTest` | 5.3 | pending |
| SR14 end of turn | `StopTest` | 6.5 | pending |
| SR15 line of missing steps | `StopLineTest`, probe 0.1 | 6.6, 0.1 | pending |
| SR16 `steps` | `StepsCommandTest` | 7.1 | pending |
| SR17 listing | `ListingTest`, `CensusTest` | 7.2 | pending |
| SR18 briefs | `BriefTest` | 6.2 | pending |
| SR19 marker | `MarkerTest` | 6.1 | pending |
| SR20 one support, one order | `OrderTest` | 6.3 | pending |
| SR21 finished feature | `TransitionTest`, `OrderTest` | 2.3, 6.3 | pending |
| SR22 survival | `StoreTest`, `SurvivalTest` | 2.1, 6.4 | pending |
| SR23 not loadable | `LoadableTest`, `UnloadableWarningTest` | 7.3, 7.4 | pending |
| SR24 outside | `WhoTest` | 2.2 | pending |
| SR25 off, fails open | `GateConfigTest`, `GateFailOpenTest`, `GateCostTest` | 5.5, 5.6 | pending |
| SR26 texts | `RoleTextTest`, catalogue validator | 8.2 to 8.4 | pending |
| SR27 the flow writes its files | `FlowTextTest`, `GateTextTest` | 8.5, 5.4 | pending |

## Acceptance scenarios

| # | Scenario | Test |
|---|----------|------|
| 1 | Feature in words, child session: no code without the steps | `test_supervised_roles_e2e` 1 |
| 2 | The same in a session the developer opened, with and without a live supervisor | 2a, 2b |
| 3 | Support child: as today | 3 |
| 4 | Declared support, creates a change: feature | 4 |
| 5 | Role after compaction and account switch | 5 |
| 6 | Required skill that cannot be loaded: visible warning | 6 |

## Checked in this phase

| Check | Result |
|-------|--------|
| Causes 1 to 5 of the proposal, in the code | confirmed, facts F1 to F6 |
| `openspec validate supervised-session-roles --strict` | valid |
| Independent review of the specification against the code, one round | 18 findings, all closed in the text (`GAPS.md`) |
| `python3 scripts/privacy-check.py` | 0 findings |

## Not verified

- That the desktop app draws the line of missing steps on the screen (F16): only that it receives and records it.
- The time of a judged call (task 5.6).
