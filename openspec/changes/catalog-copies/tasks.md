# Tasks: catalog-copies

## 1. The command (`scripts/catalog_copies.py`, standard library only)

- [x] 1.1 Source catalog and history of each path from a commit (D1, D2), with one `git log` and one `cat-file --batch`.
- [x] 1.2 Classification and units (D2, D3, D4).
- [x] 1.3 `list`, `plan` and `apply` with their options, output and exit codes (D5, D6).

## 2. Tests (`scripts/toolkit/tests/test_catalog_copies.py`)

- [x] 2.1 One test per scenario of R1 to R4, on throwaway git repositories; none touches a real project.
- [x] 2.2 `python3 -B -m unittest scripts/toolkit/tests/test_catalog_copies.py` passes.

## 3. The export command and the documents

- [x] 3.1 `/exporta-spec`: command and skill in `.claude/` and `.cursor/`, and the Cursor rule, use the new command.
- [x] 3.2 `README.md` («Use the catalog in one project only») and the export section of `CLAUDE.md`.
- [x] 3.3 The validator, the privacy check and the affected tests pass in the cloud (run `20261213-015530-bd4f`, 7/7
      steps, 1833 tests, 0 failures).

## 4. Verification on a machine

- [x] 4.1 [prod-verify] `list` and `plan` on the real repositories agree with an independent count. 2026-12-13: eleven
      repositories; after `apply`, a separate check with git alone found that all 375 files were an earlier version of the
      toolkit before and are its current version now.
- [ ] 4.2 [prod-verify] `apply` on the repositories the owner names, then their own checks.
