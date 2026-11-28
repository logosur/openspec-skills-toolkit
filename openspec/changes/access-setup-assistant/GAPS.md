# GAPS — access-setup-assistant (spec review)

> **Mode:** A
> **Real status:** gaps verified, then hydrated into design, specs and tasks. No product code or test written or run.

## Methodology

Single reviewer, inline, read-only on the code. The apply phase of this review touched the spec artefacts only.

| Iter | Focus | Result |
|------|-------|--------|
| 1 | Spec against `mailbox`, `stores`, `lib/access` | G-01 to G-05, G-09 to G-16 |
| 2 | Tests, contracts, installer, skill, example run | G-06 to G-08, G-17 to G-21 |
| 3 | Re-read of the hydrated artefacts | G-22 to G-25, fixed in place |
| 4 | Cross-check of requirements, design and tasks | no new FACT |

## Consolidated matrix

| ID | Sev | Gap | Evidence (FACT) | Status | Where |
|----|-----|-----|-----------------|--------|-------|
| G-01 | high | Custom lanes were not asked for and a lane could publish to production | former D10, task 3.4 | HYDRATED | removed; D10, D8 (`lane` refused), proposal |
| G-02 | high | Value parsing unspecified: trailing newline, non-ASCII digits, loose matching, splitting, empty or blank values | former D8 | HYDRATED | D8 parsing rules; "Values are validated exactly" |
| G-03 | high | "Key never copied" against redaction; escaped, real-newline and `.p8` forms unspecified | former D11 | HYDRATED | D11; redaction scenarios |
| G-04 | high | Cutting to 60 lines before redacting could leave key body lines | former D11 order not stated | HYDRATED | D11; "Key cut by the line limit" |
| G-05 | high | "exits 5, or 3" and no order between 6 and 2 | former fastlane spec and D7 | HYDRATED | D2, D7; "The order of checks fixes the code" |
| G-06 | high | Existing tests could read a real override once the override layer exists | `test_stores.py` env from the caller; `test_mailbox.py` patches `os.environ` in process | HYDRATED | D15; task 1.4 |
| G-07 | high | Corrupt-config probe of `access-setup` would corrupt a piece nothing reads; probes inherit the caller's override | `scripts/toolkit/contracts.py` (probe `config`, probe `env`) | HYDRATED | D15; tasks 1.9, 1.12, 2.5 |
| G-08 | med | `doctor` tests and probe would run a real fastlane from the inherited `PATH` | `test_stores.py` env; `stores.yaml` doctor probe | HYDRATED | D15; tasks 1.12, 3.9 |
| G-09 | high | "Missing item", `setting` names and `why` values undefined, so the check's exit code was untestable | former D1, D5 | HYDRATED | D1, D5 |
| G-10 | med | A second backend that fails: two rules of D2 contradicted each other | former D2 | HYDRATED | D2; "A second backend that is not there" |
| G-11 | med | With the override layer off, the assistant would write a file nothing reads | former D4 | HYDRATED | D4; "Override disabled" |
| G-12 | low | Flag combinations and the `--json` document undefined | former D5 | HYDRATED | D5 |
| G-13 | med | A directory at a key path would count as absent | `store_auth.key_checks` uses `isfile` | HYDRATED | D2 |
| G-14 | low | Missing setting together with missing `openssl`: code unspecified | `read_checks` order | HYDRATED | D2 |
| G-15 | low | Too few words and `-` words after `fastlane` had no code | former D7 | HYDRATED | D7 |
| G-16 | med | `SIGHUP` would leave the iOS key file; escape sequences could reach the output | former D9, D11 | HYDRATED | D9, D11 |
| G-17 | high | The skill body is 1861 characters and a test caps it at 1862: the new text could not fit | `test_mailbox.py` Neutrality; `external-access` spec | HYDRATED | D14 (`setup.md`); task 4.1 |
| G-18 | med | No task proved the HYPOTHESIS of D12 against a real fastlane | former tasks | HYDRATED | task 4.6 `[prod-verify]` |
| G-19 | low | Ruby version shims not mentioned | D9 allow-list | HYDRATED | D12 |
| G-20 | low | The fake could not be told where to record, given the environment allow-list | D9 against former D15 | HYDRATED | D15 |
| G-21 | med | Tasks held several goals each | former tasks 1.1, 3.3 | HYDRATED | tasks, four batches |
| G-22 | med | A 5 for a second-backend account that the assistant would call configured | D2 against D5 after iter 1 | HYDRATED | D2, D5 |
| G-23 | low | Two 5 cases the assistant cannot see gave no place to edit | D5 reads no file content | HYDRATED | D5, D14 |
| G-24 | med | The look-alike scenario would pass for a missing `aab:` alone | fastlane spec | HYDRATED | scenario starts from a valid request |
| G-25 | low | A placeholder written for a missing `id` unuses the whole entry | D3 against D5 | HYDRATED | stated in D5 |

## Out of v1 (does not block APPLY)

- Custom project lanes: possible follow-up with its own design (design D10).
- A key printed re-encoded or split inside a line is not redacted (D12).
- UNKNOWN: installed fastlane version behaviour; whether a testing release commit sends other pending console changes (D12).

## Verification (this document)

- **Verified:** code, tests, contracts and sizes cited above were read; `openspec validate access-setup-assistant --strict` and the privacy scan were run (see the review report).
- **Not verified:** no test, `try.sh` or fastlane run; whether the whole suite passes under a temporary `HOME` (task 4.4).

## Pending count

| Metric | Count |
|--------|------:|
| FACT pending hydrate | 0 |
| HYDRATED | 25 |

Gaps pending (mejora + apply): 0
