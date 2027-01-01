# Tasks — reuse-panel-brevity

## 1. Reuse

- [x] 1.1 Write `docs/openspec/reuse.md` and name it in the master prompt and in `docs/openspec/README.md`.
      Check: `python3 -m unittest scripts/toolkit/tests/test_reuse_and_brevity_texts.py`
- [x] 1.2 Point every stage to it in `.claude` and `.cursor`, homonymous rules included.
      Check: the same test, and `python3 scripts/validate-toolkit.py`
- [x] 1.3 Add the check to the supervisor's brief (`f6-f9.md`). Check: the same test

## 2. Panel

- [x] 2.1 Triggers, three or five members, unanimity and the section on base projects in `panel-de-decision`; panel row of
      `modelo-por-rol.md`. Check: the same test

## 3. Brevity

- [x] 3.1 Add `contar-lo-justo.md` to the core module, inside the budget.
      Check: `python3 -m unittest scripts/test_validate_toolkit.py`

## 4. Verification

- [x] 4.1 Blind trials with agents that did not write the texts; fix the sentences they read in two ways. Record in `VERIFY.md`
- [x] 4.2 `openspec validate reuse-panel-brevity --strict`, validator, privacy check and installer tests
