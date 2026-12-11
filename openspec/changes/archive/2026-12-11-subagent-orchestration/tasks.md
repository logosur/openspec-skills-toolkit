# Tasks — subagent-orchestration

Requirement references: **SO** = `specs/subagent-orchestration/spec.md`, **UW** = `specs/usage-watch/spec.md`. Design
decisions: **D1**–**D8** in `design.md`. Evidence: `evidence/baseline.md`.

Rules for every task:
- One goal per task, with its own check, run before the next task starts.
- The implementer is a single agent working through these tasks in order: do not launch one agent per task (D2, point 3).
- Tests run only in a temporary `HOME` with synthetic transcripts and `USAGE_WATCH_NOW`:
  `python3 -m unittest scripts.toolkit.tests.pieces.test_usage_watch -k <name>`. The whole-tree discovery is CI's.
- Never copy figures, ids, names or paths from the baseline into code, defaults or tests.
- Do not touch `global/hooks/agent-model-gate` or its config, `panel-de-decision`, or the phase model of `run-spec`.
- Rebase on `origin/main` before section 1: another branch is changing `usage-watch`'s answer handling.

## 1. First prompt of a subagent (UW: a subagent's first prompt is recorded; D7)

- [x] 1.1 In `collect.py`, record `first_prompt` for a subagent from its first `user` line with text, sidechain or not,
  truncated to 2,000 characters. Keep `is_turn_start` unchanged for main transcripts. Check: new test with a sidechain
  first line, plus the existing collect tests, pass.
- [x] 1.2 Backfill: on `collect`, an agent in the store without `first_prompt` gets it from its file's head (first text
  `user` line or 200 lines), once, without moving the cursor or counting a call twice. Check: test "backfill" (cursor
  past line 1; second collect does not read the head again: assert with a counter or a patched open).
- [x] 1.3 Check that `expensive-subagents` now sees a mark written only in the prompt. Check: test "mark in prompt" (no
  finding at threshold 2).

## 2. `usage-watch agents` (UW: the report; thresholds are configuration; D4, D8)

- [x] 2.1 Config keys of D8 with defaults and checks (types, ranges, the inverted-gap case), and the two `proposals`
  entries in `config.py` and `global/config/usage-watch.json`. Check: tests "bad similarity" and "inverted gaps";
  `python3 scripts/validate-toolkit.py` exits 0.
- [x] 2.2 New module `usage_watch/agents.py` computing every D4 field from the store for a window (end = clock; `days`
  or `since`; optional project). Check: one test per scenario of the requirement (panel apart, short, re-launch inside
  and outside the gap bounds, unknown prompt, session-days across midnight, advisor cap source, past window).
- [x] 2.3 CLI subcommand `agents` in `cli.py` (`--days`, `--since`, `--project`, `--json`; exit 2 on a bad argument) and
  its line in the `global/scripts/usage-watch` docstring. Check: test "read-only" (no file under `state_dir` or
  `page_path` changes); `usage-watch agents --help` lists the options.
- [x] 2.4 Contract: one probe for `agents --json` on an empty store (exit 0, a JSON object with `nonpanel` 0) in
  `global/contracts/usage-watch.yaml`. Check: `python3 scripts/validate-toolkit.py` exits 0 and the installer tests that
  run contracts pass.

## 3. Rule `subagent-churn` (UW: subagent-churn rule; D5)

- [x] 3.1 Add the rule in `rules.py` (session scope, note for `project-supervisor`, evidence without prompts, saving =
  flagged agents' units), in `ALL_RULES`, `NOTE_RULES` and `GROUPABLE`, reusing `agents.py` for the counts. Check: tests
  "re-launches fire", "healthy session", "prompts stay out of the finding", and one group case with
  `group_min_sessions` sessions.
- [x] 3.2 Scenarios in `scenarios.py` and cases in `selftest.py` (firing, healthy, one `agents` case). Check:
  `python3 global/scripts/usage-watch self-test` reports them ok.
- [x] 3.3 "Nine rules" becomes "ten rules" with `subagent-churn` named: `rules.py` docstring, `global/scripts/usage-watch`
  docstring, `global/modules/usage.yaml` summary, `README.md` module row (also name `agents`). Check:
  `grep -rn "nine" global/scripts/usage-watch global/scripts/lib/usage_watch global/modules/usage.yaml README.md` finds no
  rule count; validator exits 0.

## 4. The rule and its pointers (SO; D1–D3)

Before editing, note `wc -l` of every file in 4.2–4.7 (`git show origin/main:<path> | wc -l`). After each task the
growth must be at most 3 lines.

- [x] 4.1 Write `global/rules/orquestacion-de-subagentes.md` with the nine points of D2 (Spanish, at most 20 lines, the
  `usage-watch` points conditional on the `usage` module), add it to `global/modules/core.yaml`, and add one bullet to
  `global/CLAUDE.md` under "Autonomía y seguridad". Check: `wc -l` ≤ 20; validator exits 0 (no orphan, no citation
  error); `grep -c "orquestacion-de-subagentes" global/CLAUDE.md` is 1.
- [x] 4.2 `global/rules/subagentes-con-modelo-explicito.md`: the advisor sentence states that the host does not call the
  hook for the advisor and names `advisor-excess`; `global/rules/modelo-por-rol.md`: micro-tasks are steps of one brief
  per piece, citing the new rule. Check: `grep` finds `advisor-excess` in the first and `orquestacion-de-subagentes` in the
  second; growth ≤ 3 each.
- [x] 4.3 `.claude/skills/multiagente/SKILL.md` (cites the rule) and `.cursor/skills/multiagente/SKILL.md` (three
  bullets inline): step 4 and the follow-up line. Check: `grep -c "Prefer parallel subagents"` is 0 in both; growth ≤ 3.
- [x] 4.4 `.cursor/rules/hazlo-en-modo-multiagente.mdc`: follow-up to the same subagent, or to a fresh one that carries
  the previous result, plus the three bullets. Check: growth ≤ 3; `grep -c "relanza con el error exacto"` is 0.
- [x] 4.5 `openspec-gap-analysis`, in its `.claude` skill, `.cursor` skill and `.cursor/rules/openspec-gap-analysis.mdc`:
  single-hypothesis checks by the orchestrator; at most one `explore` subagent per iteration focus, carrying all its
  questions. Check: growth ≤ 3 each; the `.mdc` and both `SKILL.md` say the same thing.
- [x] 4.6 `run-spec`, in its `.claude` skill, `.cursor` skill and `.cursor/rules/run-spec-openspec-loop.mdc`: one row in
  the token-budget section saying subagents inside a phase follow the packing rule (Cursor: the bullets). Check: growth
  ≤ 3 each; the phase delegation contract is unchanged (`git diff` touches only the budget section).
  *Done:* the Cursor `.mdc` has no token-budget section, so its row went into "Budget and stop conditions" (the only
  budget section it has); the other two files got the row in §8.
- [x] 4.7 `global/skills/supervisa-sesiones/SKILL.md`: the F6 row adds "packed as the subagent orchestration rule says".
  Check: growth ≤ 3; validator exits 0.

## 5. Gates

- [x] 5.1 `python3 -m unittest scripts/test_validate_toolkit.py && python3 scripts/validate-toolkit.py`.
- [x] 5.2 `python3 -m unittest scripts.toolkit.tests.pieces.test_usage_watch` and the installer tests module.
- [x] 5.3 `python3 scripts/privacy-check.py --range origin/main..HEAD` and `bash examples/override-full/try.sh`.
- [x] 5.4 `openspec validate subagent-orchestration --strict`.
- [x] 5.5 CI green on the branch. Done: both `validate` checks green on pull request 59 before its merge.

## 6. Machine-side follow-up (outside this repository, after the merge and the install)

- [x] 6.1 Install, then `./install.sh drift`. Every edited text that the machine's override replaces shows as
  `override-base-changed`: give each override copy the same pointer or bullets (one line each, in that machine's words).
  The override's own model-per-role rule, if it replaces `modelo-por-rol.md`, gets the micro-task sentence of 4.2.
  Check: `drift` lists none of the edited texts; the new rule is installed under `~/.claude/rules/`.
  Done 2026-11-29: one pointer line added to the override's global instructions; `drift` shows only the two
  untracked files it showed before; the rule is installed.
- [x] 6.2 If the machine's `agent-model-gate` piece sets an advisor cap, check that `usage-watch agents` prints it as
  `advisor.cap`. Check: one run of `usage-watch agents --json`.
  Done 2026-11-29: `advisor.cap` is 8.

## 7. Field verification (success criteria SC1–SC4 of `proposal.md`)

- [x] 7.1 **Before 2026-12-06**, after 1.2 has run on the installed store: `usage-watch --now 2026-11-29T17:05:24Z agents
  --days 7 --json` (window A) and `usage-watch --now 2026-11-29T17:05:24Z agents --since 2026-11-28T00:00:00 --json`
  (A-post). Save both in `evidence/measurement.md` (aggregated fields only) and in the machine's notes. Check: the file
  exists with both objects, and `relaunch_unknown` is under 5 % of `nonpanel`.
  Done 2026-11-29: `relaunch_unknown` is 0 in both windows.
- [x] 7.2 Window B: the seven full local days after the install, or 14 if `active_session_days` < 20. Run the same
  command for B and add it to `evidence/measurement.md` with a pass/fail line per criterion, SC4 against A and A-post.
  Add the `--project` figures of the three projects with most launches in B (names only in the private notes; the repo
  file says "project 1, 2, 3").
  Done 2026-12-10: window B (2026-11-30 to 2026-12-07, 47 active session-days) and the recomputed A are in
  `evidence/measurement.md`. SC1 to SC4 fail against the stored and the recomputed A.
- [x] 7.3 If a criterion fails, record why in `design.md` (a new decision) and propose the next step. If all pass,
  archive the change.
  Done 2026-12-10: all four criteria fail, so the change is not archived. Decision D9 in `design.md` records the figures,
  what is not known and the proposed next step.
