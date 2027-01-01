# Tasks — proportionate-effort

One implementer, in this order, one commit for each task. Each check is `python3 -m unittest` with the modules named, all of them in
`scripts.toolkit.tests.pieces`. Tests use the synthetic machine of `test_hierarchy_findings.py`. Before editing, bring the main branch into this one: `mission_cmd.py` changed there.

- [x] 1. Budget by class, learning and its clamp in `effort.py`; the block `effort` in the configuration and `settings.py`; the options and
  the `Budget:` line of `mission open` (R1, R8). Check: `test_effort_budget`
- [x] 2. `--process` with `--his-words` in place of `--votes` (R9). Check: `test_effort_process test_mission_cmd`
- [x] 3. Spending of a mission, of its helpers and of the root, by offset; the stored file; no second read (R2, R7). Check:
  `test_effort_measure`
- [x] 4. Findings: over, advancing, enough, asked again, review rounds, root and standing watchers, joined in `mission_watch.findings`;
  the hold of the turn (R2, R4, R5, R6). Check: `test_effort_findings test_hierarchy_stop test_hierarchy_clock`
- [x] 5. Checks and helpers in `reviews.due_now`: usual length over the level, serial files, twice the budget goes up (R2, R3, R6).
  Check: `test_effort_tasks test_supervisor_reviews`
- [x] 6. `mission budget`: the four exits, the questions, the datum, who may decide, lowering by the carrier; the row of R8 at the end
  and the spent in the report (R3, R4, R5, R6, R8). Check: `test_effort_exits test_mission_record`
- [x] 7. Text of the skill (design, D6). Check: `supervisor-lock skill-lint`, and
  `test_supervision_hierarchy_texts`
- [x] 8. The six cases end to end, with the real command and hook, in `test_effort_cases.py`, one test for each. Check:
  `test_effort_cases`

- [x] 9. Join the main branch again, resolve the clash in the list of guard events, integrate, install and read the six cases on what is
  installed (R2, R7). Check: the four checks of the catalogue and `cmp` of what is installed

The new modules are part of what `install.sh install` copies; task 6 includes the budget in `mission show`.

Closing, by whoever carries the mission: the four checks of the catalogue in parallel, one complete suite in the cloud, integration,
installation, and the six cases read on what is installed by somebody who did not write it.

## Not now

Noted, and they hold nothing:

- the lines of `BUDGET` are in English; those of the clock beside them are in the language of the developer;
- the carrier is not told about review rounds, only the root;
- lowering the CPU of the watchers themselves: the line of C4 says how much it is, and its repair is another mission;
- budgets for a session that nobody supervises and has no mission;
- recognising a review without its `Review:` line;
- learning the values of `helper` and of the root;
- a page or a chart of spending;
- other machines and cloud sessions;
- one synthetic process printed the C3 line twice, under two task ids; not looked into;
- telling the carrier of a parent mission about its children (it may decide their exits, but the lines reach only the root).
