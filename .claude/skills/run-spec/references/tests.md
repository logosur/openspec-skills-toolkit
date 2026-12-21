### P5 — Feature tests

For P5/P6 reuse valid results only when the exact revision, environment, scope and required freshness match. Cite run and test IDs. Re-run invalidated checks. Do not duplicate a suite across phases.

- Delegate to `.claude/commands/ejecuta-tests-reporte.md` — the **narrowest** project test command that covers the change (derived from `tasks.md` + `specs/**`).
- Exit 0 → `done` (record the exact command and exit code).
- Non-zero → classify per `.claude/skills/openspec-e2e-regression-guard/SKILL.md`:

| Classification | Action |
|----------------|--------|
| Application regression | Fix forward via `aplica-tarea` (consumes budget), re-run |
| Outdated test, spec agrees | Update the test to match the spec, re-run |
| Legitimate behaviour change | Update the **spec first**, then the test, re-run |
| Ambiguous | Verdict **`BLOCKED (ambiguous test failure)`** — do not guess |

- Project documents no test command → `skipped (no project test command)`.
- Test command documented but the environment cannot run it (container bound to another working tree, service down, runner missing) → **`blocked`** → `BLOCKED (test environment unavailable)`, naming the command and the reason. **Never a skip**: a run with no test signal must not look like a clean one.
- **Never** relax, skip or delete an assertion to obtain green.

### P6 — Regression

- Run the project's **full** test command and E2E suite as documented in its override or docs.
- Same classification and fix-forward rules as P5.
- No full test/E2E command documented → `skipped (no regression signal)` **and** P8 is downgraded: the run still publishes (P7) and ends with **`READY TO DEPLOY`** without deploying.
- **Classify every P6 failure against the branch's base commit**: a test that also fails at the base, in code this run never touched, is **pre-existing** — record it, report it verbatim, let P7 publish, and do **not** run P8. A failure this run introduced blocks both. Prove the classification (the base's own result, or that the failing test depends on nothing the run changed); never assume it.
- The loop **never** reaches P7 with P5 red or with a regression it introduced, and **never** reaches P8 with any red suite.
