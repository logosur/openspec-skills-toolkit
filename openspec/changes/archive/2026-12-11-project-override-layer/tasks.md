# Tasks — project-override-layer

## 1. The layer

- [x] 1.1 Write `scripts/toolkit/tests/pieces/test_project_override.py` (lookup in the working tree and the main
      checkout, non-repository folders, the home directory, the three classes, approval by content, wrong files, the
      table of keys against the README, the command's exit codes).
      Check: the file runs 28 tests and passes.
- [x] 1.2 Add `global/scripts/lib/project_override.py` and `global/scripts/project-override`
      (`show`, `check`, `approve --note`, `revoke`, `keys`, `machine`, `path`), their contract
      `global/contracts/project-override.yaml`, the rule `global/rules/override-de-proyecto.md` and the entries in
      `global/modules/core.yaml`.
      Check: the test file passes and `python3 scripts/validate-toolkit.py` reports 0 errors.

## 2. The pieces read it

- [x] 2.1 Gates and supervision: `agent-model-gate` and `mail-send-gate` (`exempt`), `cross-project-message-gate`
      (`free_messages`), the supervision deny texts (`deploy_excluded`), `subprojects.py` and `ask-queue`
      (`subprojects`, the repository's own declaration first).
      Check: `scripts/toolkit/tests/pieces/test_project_override_gates.py` runs 11 tests and passes.
- [x] 2.2 `cloud-tests` and `app_build_policy` (`excluded`; a local app build needs the approved file), `fallback-mode`
      (`excluded`), `worktree-location` (`no_worktrees`), `test-account` (`forbidden`), `routines` (`profiles`,
      `profile_lift`, `profile_deny`; denies and lifts add to the machine's, never replace them) and `stores` (`apps`).
      Check: `scripts/toolkit/tests/pieces/test_project_override_wiring.py` runs 40 tests and passes; the existing
      `test_app_build_refusal.py`, `test_stores.py` and `test_routines.py` pass unchanged (210 tests).

## 3. The catalog

- [x] 3.1 Remove one project's particulars from the commands, skills, rules and documents of both trees and
      `docs/openspec/`; make them read `toolkit-override/openspec.md` of the consuming project, then its docs, then stop
      or ask once. Add `docs/openspec/templates/TOOLKIT-OVERRIDE-template.md`.
      Check: `python3 scripts/validate-toolkit.py` reports 0 errors (parity, descriptions and routing included).
- [x] 3.2 Add the `catalog-agnostic` rule and `scripts/agnostic-patterns.yaml`, with passing and failing cases in
      `scripts/test_validate_toolkit.py` and one test on the real catalog.
      Check: `python3 -m unittest scripts/test_validate_toolkit.py` runs 76 tests and passes.

- [x] 3.3 Restore the 19 lines of the catalog whose reference to the override was cut off after its opening backtick
      (the section name was lost in 3.1), and add the `inline-code` rule so a cut-off reference fails the validator.
      Check: `python3 -m unittest scripts/test_validate_toolkit.py` runs 84 tests and passes; the new rule reports
      19 errors on the tree before the fix and 0 after it.

## 4. Documentation

- [x] 4.1 README section «Project override» with every file and key, the rules table of «Validate the catalog», the
      invariant in `CLAUDE.md`, `examples/project-override/`.
      Check: `Table.test_the_readme_names_every_key` passes; the example's files are read without problems by
      `project-override show` and `check` in a throwaway project.

## 5. Gates

- [x] 5.1 `python3 scripts/privacy-check.py --require-private` at 0 findings.
- [x] 5.2 The `full` suite in the cloud, green for the pushed branch.
      Evidence: run `20261203-050126-12e4` on the integrated develop commit `f376a5c`: 3144 tests, 0 failures,
      0 errors.
