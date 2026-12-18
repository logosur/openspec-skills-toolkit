# VERIFY — access-setup-assistant

## Confirmation after apply

| Check | Result |
|---|---|
| Test modules `test_mailbox`, `test_stores`, `test_fastlane`, `test_access_setup`, `test_access_helpers`, one at a time, temporary override, no display | pass (fake fastlane only) |
| `mailbox` header index from the main branch next to the changes here | both sets of `mailbox` tests pass together; one probe fixed (`GAPS.md` G-27) |
| Repository validator and its tests, `openspec validate --strict`, privacy scan, example run | pass |
| Whole suite | run in the apply phase (task 4.4) and repeated by CI; not repeated here |
| Real fastlane and key (task 4.6, 2026-12-12) | pass: fastlane 2.224.0, `stores fastlane <alias> track_version_codes track:internal` exited 0 and returned one version code; no key material in the output |

## Preparation and review (before apply)

| Check | Result |
|---|---|
| Scope of the request: exit code and line, assistant with `--skip`, installer report, skill text, fastlane wrapper and doctor detection | each has a requirement with scenarios and at least one task |
| Safety boundary | allow-list that builds the command (design D7–D9, D11); limits stated (D12); custom lanes left out (D10) |
| FACT (repository) | exit codes, config generation and the edited-file refusal, store checks, test and contract layout: read |
| FACT (fastlane source, main branch) | `supply` options and default track, upload and promotion paths, value precedence, option-file and `.env` lookup, tool and alias dispatch, API key variables: read |
| HYPOTHESIS | built-in operations run from an empty directory with a real fastlane (design D12): fastlane was not available |
| UNKNOWN | installed fastlane version behaviour; whether a testing release commit sends other pending console changes |
| Review of the artefacts (`GAPS.md`) | gaps closed in design, specs and tasks; none pending |
| Not run | no test, no `try.sh`, no fastlane: the checks of `tasks.md` belong to the apply phase |
| Product code | none written |

## Verdict

**READY TO APPLY**: the unknowns above do not block the implementation, which is tested against fakes and fails closed on an option fastlane does not know. The real read of task 4.6 passed on 2026-12-12 and is recorded again below (2026-12-13).

## Task 4.6: real read with fastlane (2026-12-13)

fastlane 2.224.0, real service-account key, one configured app: `stores fastlane <alias> track_version_codes
track:internal` exited 0, found one version code and printed no key material. Two other configured apps answered
"The caller does not have permission": the service account has not been granted access to them.
