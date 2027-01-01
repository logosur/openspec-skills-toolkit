# Tasks — revive-task-never-prompts

One implementer, in order; each task has its own check before the next starts. Tests run in a throwaway `HOME` with
synthetic app records, CLI process files and a fake `heavy-job`; at most 5 test files per command, one command at a
time, after `heavy-job memory --need 3` answers GO. `RC` means
`python3 -m unittest scripts.toolkit.tests.pieces.test_remote_control_always`.

## 1. The task only observes (requirement: the revive task never asks the developer)

- [x] 1.1 Step 4 of `global/scheduled-tasks/reanimar-supervisoras/SKILL.md` reads and reports only; no
      `set_remote_control`, no `rc --declined`; the closing line forbids tools that ask for approval; the `description`
      says the same. Check: `grep -c set_remote_control` only in prohibitions; task 2.2 passes on it.

## 2. The gate (requirement: scheduled tasks are checked against the approval list)

- [x] 2.1 `scripts/approval-tools.yaml` (tools and reasons) and rule `scheduled-task-approval` in
      `scripts/validate-toolkit.py` (design D2). Check: `python3 scripts/validate-toolkit.py` passes on the tree.
- [x] 2.2 Tests in `scripts/test_validate_toolkit.py`: the step of the task before this change fails, a prohibition
      passes, a bare description fails, an unknown tool passes. Check: `python3 -m unittest scripts/test_validate_toolkit.py`.
      Evidence: `evidence/gate-fails-on-develop.txt` (3 errors on the tasks of `origin/develop`, exit 1).

## 3. The script computes (requirement: the script decides whether a session needs a wake)

- [x] 3.1 `rc.py`: `needs_wake` from the live CLI process; `on` without a process is `lost` and skips the grace; docstring
      and Stop text (the task observes, the supervisor switches on). Check: `RC`.

## 4. Memory admission and pacing (requirement: wakes pass the memory admission and are paced)

- [x] 4.1 Config keys `rc_wake_need_pct`, `rc_wakes_per_pass`, `rc_wake_pass_min`; admission, order and cap in `rc.py`
      (design D4); `deferred` in `rc`, the census and `status`. Check: `RC` with the WAIT, GO-with-cap and live-session
      scenarios, and `test_toolkit_config`.
      Evidence: `RC` 37 tests OK (memory GO before the run).

## 5. Same-turn check and docs (requirement: a revived supervisor checks Remote Control in the same turn)

- [x] 5.1 `revival.revive_text`: with the option on, the `dead` text names `supervisor-lock rc`. Check: a test in `RC`.
- [x] 5.2 `reference/vigilancia.md` (`RCOFF`), `reference/arranque.md`, `reference/cambios.md` (2026-12-06), module
      manifest, README, anti-pattern 61. Check: `supervisor-lock skill-lint` on the worktree skill no worse than before;
      the core `SKILL.md` unchanged.
      Evidence: skill-lint `FAIL 2` before and after (the same two anchors that only the machine's private config
      requires); `git diff origin/develop -- global/skills/supervisa-sesiones/SKILL.md` is empty.

## 6. Checks

- [x] 6.1 Touched test files and the contract ones (`test_supervisor_lock`, `test_project_override`,
      `test_validate_toolkit`), at most 5 per command. Check: green.
      Evidence: `test_remote_control_always` 37 OK; `test_validate_toolkit` 93 OK; `test_supervisor_titles`,
      `test_toolkit_config`, `test_project_override`, `test_supervisor_subprojects_s6`, `test_skill_reload_notice` 115 OK;
      `test_supervisor_lock`, `test_cross_project_message_gate`, `test_account_switch` 512 OK.
- [x] 6.2 `python3 scripts/validate-toolkit.py`, `python3 scripts/privacy-check.py --range origin/develop..HEAD`,
      `openspec validate revive-task-never-prompts --strict`. Check: all pass.
      Evidence: 0 errors, 0 findings, valid.

## 7. Fixes after the independent review

Each fix has its own test; the note says which test fails when the fix is undone (checked in a copy outside the
worktree; each undone fix and its failing test in `evidence/fixes-undone.txt`).

- [x] 7.1 Lost means no process, whatever was reported (design D3): `is_lost`, sticky `lost_at` until an `on` report;
      the grace only for a live session that is off. Check: `RC` scenarios `off written on a session without a process`,
      `reported off without a process`, `lost session woken again`.
- [x] 7.2 Atomic machine cap (design D4.2): `rc.decide` under one lock, clock read inside it, future stamps counted,
      grants added and pruned in place, no more grants than the memory verdict covered. Check: `RC`
      `AtomicCapTest` (10 real processes at once, cap 3: 3 granted and 3 recorded).
- [x] 7.3 Priority across the machine and the questions-first count (design D4.1, D5): `pending` notes per supervision and
      role under the admission lock, `deferred=priority`; default window 2 minutes. Check: `RC` `PriorityTest` (the
      count simulated with `rc.decide` and a fake clock; a child held back by another supervision's questions session).
- [x] 7.4 Time budget of the hook (design D4.4): cached verdict or a 1 s query in the end-of-turn hook, its UNKNOWN not
      cached; `rc --report` for several sessions in one read of the app's records; the task uses it. Check: `RC`
      `HookBudgetTest` (a `heavy-job` that answers after 6 s: the hook call stays under 2.5 s, no block; `status`
      and `sessions` stay under 2.5 s and ask `heavy-job` nothing).
- [x] 7.5 Block budget per session and window (design D4): at most 2 blocks naming one session within
      `rc_block_window_min` (60) minutes, whatever the set. Check: `RC` `BlockBudgetTest` (six passes with memory
      alternating GO and WAIT: each session named twice; named again once the window passed).
- [x] 7.6 Structural catalog gate (design D2): a listed tool, long or short name, only as an item of the forbidden
      block (fixed marker line, items up to a blank line); any other mention or line in a block is an ERROR. The
      scheduled form `account-switch brief --scheduled` gives missing connectors as data for the summary and names
      no listed tool; `account-switch-resume` uses it. Check: `scripts/test_validate_toolkit.py`
      `ScheduledTaskApproval` (the reviewer's four orders, the short name and an English order fail) and
      `test_account_switch.py` `test_the_scheduled_brief_names_no_tool_that_asks_for_approval`.
- [x] 7.7 What `account-switch-resume` no longer does, written as a decision (design «Decisions taken while
      implementing», task steps 4 and 5): connectors as «Necesita decisión» in the summary; Remote Control of a
      supervision's sessions by its supervisor, without grace (7.1); sessions outside any supervision: known limit, lifted by `account-switch-wakes`.
      Check: `test_account_switch.py` `test_the_scheduled_task_says_what_it_no_longer_does`.
- [x] 7.8 Minor fixes (design D3, D4): a deferred wake shown while the session has no process and no `on` report (no
      expiry); `rc_wakes_per_pass` clamped to what `heavy-job` can grant with its reserve, said in a `rc` `NOTE`, and
      an exit 2 logged; the 2026-12-06 entry of `cambios.md` says what the code does with a declined mark; a process
      is live only if its start time matches `procStart` when the record has it (`census.process_alive`). Check: `RC`
      `MinorFixesTest` (five tests, one per fix and the changelog).

## 8. Fixes after the second independent review

Each fix has its own test; `evidence/fixes-undone.txt` says which one fails when the fix is undone.

- [x] 8.1 `RCOFF` per episode of loss, not per set (design D4, «one signal per episode»): `signaled_at` per session,
      cleared when recovered; repeat every `rc_resignal_min` (30; 0 never); a grant only for a session named in the
      same pass (the watcher admits only the sessions due; the hook only those with a block left). Check: `RC`
      `EpisodeTest`.
- [x] 8.2 The time objective, said as it is (design D5): less than 12.5 minutes from the moment the supervisors have a
      process (with a condition added in 9.4), and between about 10 and about 25 minutes from the return of the app (it depends on the 15-minute task
      that wakes the dead supervisors); no text promises 20 minutes from the return of the app. No change of behaviour.
      Check: `RC` `PriorityTest` (both figures asserted on the simulated count); `grep` of the change, README and skill.
- [x] 8.3 Catalog gate on the folded text (design D2): names searched without backslashes, ignoring case, `-` as `_`;
      inside the block only the exact form; the limit of the method written down. Check: `scripts/test_validate_toolkit.py`
      `ScheduledTaskApproval` (the three variants of the review and more).
- [x] 8.4 Priority on the first pass (design D4.1): a supervision does not grant itself a lower-role wake while its own
      `pending` note is less than a window old (`deferred=settle`, `noted` keeps the first date); a note dated in the
      future is invalid (also 8.5). Check: `RC` `FirstPassTest` (10 real processes at once, cap 2, GO: only questions
      sessions granted; a lone supervision wakes its auxiliary on the second window; a future note holds nobody back).
- [x] 8.5 Minor fixes (design D4): the 2026-12-06 entry of `cambios.md` wakes a declined session through the same memory
      check, one at a time, and says the episode rule; a pending note dated in the future is invalid (8.4). Check: `RC`
      `MinorFixesTest` `the_changelog_says_what_the_code_does_with_a_declined_mark` and `FirstPassTest`
      `a_pending_note_dated_in_the_future_holds_nobody_back`.

## 9. Follow-up after the third review (2026-12-06)

One item, one commit, its test; the test fails without the change (checked by undoing it once).

- [x] 9.1 The catalog gate no longer misses a name with underscores stuck to it (`_set_remote_control_`,
      `__AskUserQuestion__`, `set_remote_control_`, `_start_session_`), and closes the variants of the review's minors:
      camel case, hyphens, U+2011 and other dashes, zero-width and soft-hyphen characters, full-width letters, a name
      split over two lines next to an underscore (design D2). Check: `scripts/test_validate_toolkit.py`
      `ScheduledTaskApproval` (seven new tests, one per variant; `test_the_real_scheduled_tasks_pass` and
      `validate-toolkit.py` stay clean).
- [x] ~~9.2 DEFERRED: look-alike letters of another alphabet, a name split over two lines with no separator at the
      break (`setRemote` / `Control`), words separated only by blanks (including no-break spaces), and a name cut by
      markdown code spans. Reason: the first needs a table of confusables; the second and the third would also flag
      ordinary prose that wraps or says «set remote control»; the fourth needs a markdown parser. None has been seen,
      and the gate states its limit (design D2). The variants of the fourth review that are small are closed in 10.3.~~
      *(Not done, by decision of 2027-01-01: nobody has reported any of these in real use, and the gate states its limit.)*

- [x] 9.3 The two fixes of the first review round that no test watched now have one: the report that finds a session on
      and with a process ends its episode at once (`record()` drops `signaled_at`), and a pass admits wakes only for the
      sessions it is due to signal. Both tests fail with their fix undone (checked once, by undoing each). Check: `RC`
      `EpisodeTest` (`test_a_loss_right_after_an_on_report_with_a_process_signals_again`,
      `test_a_pass_admits_only_the_sessions_it_is_due_to_signal`).
- [x] 9.4 The time figures say their condition (design D5): the questions sessions are on about 9 minutes after a
      supervisor's first admission pass, so less than 12.5 minutes from its process only when that pass comes within about
      3.5 minutes of it, and with `revive_max_per_pass` 0; the spec, the design, the test and the `README.md` say so, and
      the README gives only the order of magnitude. Check: `RC` `PriorityTest`
      (`test_the_12_5_minute_bound_holds_only_while_the_first_admission_comes_soon_enough`; it fails if a pass 4 minutes
      late still reads under 12.5).
- [x] 9.5 Minors of the review: a stamp dated in the future is invalid in the three places that read one (a grant that
      would fill a place of the cap is dropped when it is more than a window ahead; a `noted` date ahead is dropped; a
      `signaled_at` ahead is no signal); `evidence/fixes-undone.txt` names the test as it is now; the test of the
      changelog finds its entry by title, because there are two of the same date. Each future-stamp case fails with its
      line undone (checked). Check: `RC` `FutureStampsTest` and `MinorFixesTest`.

## 10. Follow-up after the fourth review (2026-12-06)

One item, one commit, its test where there is code; the test fails without the change (checked by undoing it once).

- [x] 10.1 The two time texts say what the simulation gives: the 9 minutes always hold from a supervisor's first admission
      pass (`README.md` no longer makes them conditional); the 12.5-minute bound from its process is the conditional
      one, and the first bullet of design D5 counts 9.0 minutes from the first pass and 9.9 from the return of the app.
      No code. Check: reading `README.md` (the `supervision` row) and design D5 against
      `RC` `PriorityTest` (`test_the_12_5_minute_bound_holds_only_while_the_first_admission_comes_soon_enough`).
- [x] 10.2 A clock that steps back by more than a window frees the grants of the cap once: written as a known limit in
      design D5, not fixed (it needs a monotonic clock shared by every process that takes a grant).
- [x] 10.3 The gate closes four more variants (design D2): a blank beside the underscore (`set_remote _control`, also a tab
      or a no-break space next to it), HTML character references for the underscore, the hyphen or a letter
      (`&#95;`, `&lowbar;`, `&#x5f;`, `&hyphen;`), and combining marks over a letter. Prose that only looks alike
      (`_start_ _session_`, `start session`, unknown entities) is not flagged, and `validate-toolkit.py` stays clean.
      Check: `scripts/test_validate_toolkit.py` `ScheduledTaskApproval`
      (`test_a_space_next_to_the_underscore_does_not_hide_a_name`, `test_html_entities_for_the_underscore_and_the_hyphen_are_the_name`,
      `test_combining_marks_inside_a_name_do_not_hide_it`, and the two prose guards). Checked by running the new tests
      before the change: 15 cases fail, the two guards pass.
