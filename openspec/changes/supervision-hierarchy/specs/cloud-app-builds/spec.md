## MODIFIED Requirements

### Requirement: Shipped texts describe both routes and send load tests only to cloud-tests

The shipped rule, module note, docstrings and supervisor references SHALL describe Android builds as run by the Claude cloud runner and iOS builds as the project's manual Actions workflow, by hand and only when publishing. They SHALL mention `GitHub Actions`, `workflow_dispatch` or `un workflow` only in a sentence about iOS, and SHALL send load tests to `cloud-tests` without naming the project's CI.

#### Scenario: A text check finds Actions only in the iOS passages

- **WHEN** the listed shipped files are searched, case-insensitively, for `github actions`, `workflow_dispatch` and `un
  workflow`
- **THEN** every match is in a sentence that also contains `iOS`
- **AND** `CI del proyecto` has no match

#### Scenario: The load-test sentence

- **WHEN** the bullet that starts with the load-test rule of `trabajos-pesados.md` is read
- **THEN** it contains `cloud-tests` and `heavy-job` and contains neither `CI` nor `workflow`

#### Scenario: The rule keeps its enforcement facts

- **WHEN** the first bullet of `trabajos-pesados.md` is read
- **THEN** it still states exit 77, the excluded projects, local signing, and parking when `builds` is missing, and it
  names `cloud-tests build`, `build-wait` and `build-fetch`
- **AND** it says the iOS build is the project's manual Actions workflow, launched by hand and only when publishing, and that Apple signing credentials are the developer's to create

#### Scenario: The complete rule is followed

- **GIVEN** this requirement
- **WHEN** the behavior is exercised
- **THEN** the files covered are `global/rules/trabajos-pesados.md`, `global/modules/heavy-jobs.yaml`, the docstrings of `global/scripts/cloud-tests` and `global/scripts/heavy-job`, `global/skills/supervisa-sesiones/reference/piezas-opcionales.md` and the current entry of `global/skills/supervisa-sesiones/reference/cambios.md`
- **AND** the load-test sentence of `trabajos-pesados.md` sends load tests to `cloud-tests` and does not mention the project's CI or a workflow
- **AND** `cambios.md` holds only what a running supervisor does once after a change, and an entry is removed when
  no live supervisor has it pending
- **AND** `scripts/cloud/README.md` documents the artifact return channel next to the Android preset and the iOS route
- **AND** no shipped file names the developer or the date of his order
