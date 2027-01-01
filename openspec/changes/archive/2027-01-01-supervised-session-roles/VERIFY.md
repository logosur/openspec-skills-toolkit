# VERIFY — supervised-session-roles

State on 2026-12-30: groups 0 to 8 are implemented on the branch and their targeted tests pass on the machine. «proved»
means that: the classes named are green. The complete suite, the review of the code and real sessions belong to group 9
and are listed under «Not verified». `scripts/toolkit/behaviors/supervised-roles.yaml` names the test of each requirement.

| Req | Proof required | Task | State |
|-----|----------------|------|-------|
| SR1 roles | `TransitionTest`, `GateFileTest`, `GateShellTest`, `MarkerTest` | 2.3, 5.1, 5.2, 6.1 | proved |
| SR2 no role, no change | `GateFileTest`, `GateTextTest` | 5.1, 5.4 | proved |
| SR3 product file | `ProductFileTest` | 4.1 | proved |
| SR4 shell | `RedirectionTest`, `CommandTest`, `ReadOnlyTest`, `GateShellTest` | 3.1, 3.2, 3.4, 5.2 | proved |
| SR5 commit | `CommitTest`, `GateShellTest` | 3.3, 5.2 | proved |
| SR6 signals | `SignalTest` | 4.2 | proved |
| SR7 new change | `FindChangeTest`, `SignalTest` | 1.1, 4.2 | proved |
| SR8 declaring | `TransitionTest`, `RoleCommandTest`, `GateSubagentTest` | 2.3, 2.4, 5.3 | proved |
| SR9 releasing | `TransitionTest`, `RoleCommandTest` | 2.3, 2.4 | proved |
| SR10 steps | `PreparaTest`, `RepasaTest`, `RunTest`, `FindChangeTest` | 1.1 to 1.4 | proved |
| SR11 no steps, no product | `GateFileTest`, `GateShellTest` | 5.1, 5.2 | proved |
| SR12 which change | `FindChangeTest`, `GateFileTest` | 1.1, 5.1 | proved |
| SR13 subagents | `GateSubagentTest` | 5.3 | proved |
| SR14 end of turn | `StopTest` | 6.5 | proved |
| SR15 line of missing steps | `StopLineTest`, probe 0.1 | 6.6, 0.1 | proved that it is sent; not that the app draws it |
| SR16 `steps` | `StepsCommandTest` | 7.1 | proved |
| SR17 listing | `ListingTest`, `CensusTest` | 7.2 | proved |
| SR18 briefs | `BriefTest` | 6.2 | proved |
| SR19 marker | `MarkerTest` | 6.1 | proved |
| SR20 one support, one order | `OrderTest` | 6.3 | proved |
| SR21 finished feature | `TransitionTest`, `OrderTest` | 2.3, 6.3 | proved |
| SR22 survival | `StoreTest`, `SurvivalTest` | 2.1, 6.4 | proved |
| SR23 not loadable | `LoadableTest`, `UnloadableWarningTest` | 7.3, 7.4 | proved |
| SR24 outside | `WhoTest` | 2.2 | proved |
| SR25 off, fails open | `GateConfigTest`, `GateFailOpenTest`, `GateCostTest` | 5.5, 5.6 | proved |
| SR26 texts | `RoleTextTest`, catalogue validator | 8.2 to 8.4 | proved |
| SR27 the flow writes its files | `FlowTextTest`, `GateTextTest` | 8.5, 5.4 | proved |

## Acceptance scenarios

The test is `AcceptanceTest` in `scripts/toolkit/tests/pieces/test_supervised_roles_e2e.py`, with the real hook and command
over a synthetic machine. All green.

| # | Scenario | Test |
|---|----------|------|
| 1 | Feature in words, child session: no code without the steps | `test_1_…` |
| 2 | The same in a session the developer opened, with and without a live supervisor | `test_2a_…`, `test_2b_…` |
| 3 | Support child: as today | `test_3_…` |
| 4 | Declared support, creates a change: feature | `test_4_…` |
| 5 | Role after compaction and account switch | `test_5_…` |
| 6 | Required skill that cannot be loaded: visible warning | `test_6_…` |

## Checked in this phase

| Check | Result |
|-------|--------|
| `test_work_gate`, `test_work_role`, `test_work_steps`, `test_shell_writes`, `test_supervised_skills_gate` | 240 tests, green |
| `test_supervised_roles_texts`, `test_supervised_roles_e2e` | 11 and 7 tests, green |
| `test_installer`, `test_supervisor_coverage_lint`, `test_supervisor_subprojects_s7` | 69 tests, green |
| Probes of `global/contracts/supervised-skills-gate.yaml` in an isolated installation | 15 probes, green |
| `behavior_check check --base origin/main` | green, 0 findings: no test of the base was lost or weakened |
| `validate-toolkit.py` and its tests; `openspec validate --strict` | 0 errors; 125 tests, green; valid |
| `python3 scripts/privacy-check.py` | 0 findings |
| Cost of a judged call (200 calls; a loaded machine, load 25 on 12 threads) | processor: median 70 ms, p95 81 ms. Clock: median 89 ms, p95 142 ms. Of those, some 25 ms are the start of Python |
| Independent review of the specification against the code, one round | 18 findings, all closed in the text (`GAPS.md`) |

## Not verified

- That the desktop app draws the line of missing steps on the screen (F16): only that it receives and records it.
- The 100 ms of D15 by the clock on a busy machine: met in processor time and by the median, not by the p95.
- `supervisor-lock skill-lint` prints the same findings as the base with the configuration of the machine; with its own
  configuration, in `test_supervisor_coverage_lint`, it is green.
- `test_supervisor_lock`: 287 of 288 green. The other one, `LineageRuleTest`, is not of this change: on an untouched copy
  of the base it passed once and failed three times. Likely cause, not proved: the record index stops at the first record
  it reads, and the test writes them in the same instant.
- The complete suite and `behavior_check run` in the cloud, the review of the code, the installation and real sessions:
  group 9.

## Delivery check, 2026-12-30 (main 08130228)

- 9.1: two independent reviews of the controls; every finding fixed with a test or listed in `design.md` as a limit.
  Full suite in the cloud: run 20261230-023951-b1f7, 7499 tests, 0 failures.
- 9.2: merged, installed and the private copies ported; the drift check is clean.
- 9.3: every running supervisor reloaded after the installation, and the work sessions active since then show a role.
  One paused project gets its reload notice from the reanimation task.
- 9.4: the six scenarios in real CLI sessions on a scratch project with its own lock, judged by `hook.log` and the
  records on disk. Limits: they were not desktop app sessions; `claude -p` is exempt from the role control by design;
  the step files were fixtures; scenario 6 was run for a skill that is not installed (a skill only a person can start
  is covered by the repository test only); spawned-child attribution and a new CLI id under the same app id were not
  tried.
