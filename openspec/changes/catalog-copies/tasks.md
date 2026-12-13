# Tasks: catalog-copies

## 1. The command (`scripts/catalog_copies.py`, standard library only)

- [ ] 1.1 Source catalog and history of each path from a commit (D1, D2), with one `git log` and one `cat-file --batch`.
- [ ] 1.2 Classification and units (D2, D3, D4).
- [ ] 1.3 `list`, `plan` and `apply` with their options, output and exit codes (D5, D6).

## 2. Tests (`scripts/toolkit/tests/test_catalog_copies.py`)

- [ ] 2.1 One test per scenario of R1 to R4, on throwaway git repositories; none touches a real project.
- [ ] 2.2 `python3 -B -m unittest scripts/toolkit/tests/test_catalog_copies.py` passes.

## 3. The export command and the documents

- [ ] 3.1 `/exporta-spec`: command and skill in `.claude/` and `.cursor/`, and the Cursor rule, use the new command.
- [ ] 3.2 `README.md` («Use the catalog in one project only») and the export section of `CLAUDE.md`.
- [ ] 3.3 The validator, the privacy check and the whole suite pass in the cloud.

## 4. Verification on a machine

- [ ] 4.1 [prod-verify] `list` and `plan` on the real repositories agree with an independent count.
- [ ] 4.2 [prod-verify] `apply` on the repositories the owner names, then their own checks.
