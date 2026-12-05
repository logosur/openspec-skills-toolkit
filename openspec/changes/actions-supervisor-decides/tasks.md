# Tasks — actions-supervisor-decides

One implementer, in order; each task has its own check before the next starts. `PO` means
`python3 -m unittest scripts.toolkit.tests.pieces.test_project_override -v` and `AM` means
`python3 -m unittest scripts.toolkit.tests.pieces.test_actions_manual_only -v` (one file each, run locally).

## 1. The class and the reason (requirements: keys the supervisor decides; the reason is mandatory)

- [x] 1.1 `project_override.py`: class `DECIDE`, `actions_auto_allowed` moves to it, `reason_problem(why)` (design D2)
      used by the entry check. Check: `PO` with a test that a decided key is in force unapproved and that each filler
      `why` is a problem; the class table test accepts the four classes.
- [x] 1.2 Approval digests (design D3): `approve` records `sha256`, `content_sha256`, `grants_sha256`; `approved()`
      accepts a change only in `decide` keys; a legacy entry is upgraded when read with its file unchanged. Check: `PO`
      with the three scenarios of «Editing a decided key keeps the approval of the other keys»; the existing «any edit
      needs a new approval» test still passes unchanged.
- [x] 1.3 `project-override`: docstring, `keys` (class `decide`, shape `a list`), `show` (`no approval needed`).
      Check: `PO` asserts `keys --json` class `decide` and the `show` text.

## 2. Detector, signal and gate (requirements: undeclared signalled; supervisor decides; who writes it; texts)

- [x] 2.1 `workflow_triggers.allow_list()`: no approval; a declaration with problems gives a note with the problem.
      Check: `AM` — declared unapproved is `ALLOWED` with its why; a filler why stays `AUTO` with a note.
- [x] 2.2 `actions-trigger-gate`: deny reason without approval or `ask-queue`; refuse a change of
      `actions_auto_allowed` by a supervised child or the questions session (design D4). Check: `AM` — child denied,
      owner allowed, free session allowed, child editing another key allowed, never breaks a session.
- [x] 2.3 `supervisor/actions.py` `REMEDY`. Check: `AM` — the Stop reason has no `ask-queue`/approval and names the
      supervisor.

## 3. Texts

- [x] 3.1 `reference/vigilancia.md` (row `ACTIONS` and the criterion section), `reference/anti-patrones.md` (57),
      `reference/cambios.md` (2026-12-05 reload step), `README.md` (classes and table), `global/rules/override-de-proyecto.md`.
      Check: `grep -rn "actions_auto_allowed" global README.md` shows no text that asks the owner to approve it;
      `PO` README table test passes.

## 4. Gates

- [x] 4.1 `python3 -m unittest scripts/test_validate_toolkit.py && python3 scripts/validate-toolkit.py`,
      `python3 scripts/privacy-check.py --range origin/develop..HEAD`, `openspec validate actions-supervisor-decides --strict`,
      `supervisor-lock skill-lint` on the worktree's skill (with the repository's `global/config`). Check: all exit 0.
- [ ] 4.2 The full suite in the cloud runner (requested by the project's supervisor, not run locally).
