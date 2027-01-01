# VERIFY — reuse-panel-brevity

## Automatic

| Command | Result |
|---|---|
| `openspec validate reuse-panel-brevity --strict` | valid |
| `python3 -m unittest` on `test_reuse_and_brevity_texts`, `test_validate_toolkit`, `test_installer`, `test_sync` | 180 tests, OK |
| `python3 scripts/validate-toolkit.py` | 0 errors, 0 warnings |
| `python3 scripts/privacy-check.py` | 0 findings |

`test_reuse_and_brevity_texts` proves that every stage names the contract in both trees and that the sections exist. It does
not prove how a model behaves; the trials below are samples of that, one run each unless said.

## Trials with readers who did not write the texts

Synthetic requests, code and projects. "Before the last wording" means the text was clarified after the trial.

| Scenario | How it was tried | Result |
|---|---|---|
| A spec that names no outside source; mixed piece | Three readers prepared the table of a five-point request (before the last wording) | PASS: the same rules on the domain side and the same machinery on the common side; only common pieces searched |
| The repository already solves it | Same request, a class for phone numbers in the repository | PASS in the three |
| Independent readers | Two new readers, a second six-point request, wording of sections 1 to 3 almost final | PASS: they agree on every rule and every common mechanism; one listed more small pieces than the other |
| A rule only this product has | Review of a proposal with one rule and `Reuse: none, <reason>` | PASS: no gap, twice. Preparing one from zero was not tried |
| A text change | Review, and classification of one point | PASS: no gap and no record |
| Only "inspired by" | Review of a proposal with that phrase | PASS: reported as a gap, twice |
| A common piece with no search | Review of two requests without a record | PASS: each one reported. That `run-spec` stops was checked only by reading its text |
| Half of an outside module | A reader wrote the declaration for one function of a module of three | PASS: taken and left out separated inside the function, with reasons |
| An undeclared outside rule in the code | Code with a rule the declaration leaves out | PASS: FAIL with the lines on both sides, twice |
| The outside repository cannot be read | Asked in the same trial | PASS: NOT VERIFIABLE (stated, not run) |
| "Base it on something from GitHub" | A reader said what the panel text orders | PASS: panel without asking. Not tried in a real session |
| Famous project with little to use | One member voted on two candidates after reading their code (before the last wording) | PASS: small one in, famous one out |
| An ordinary library | Classification trials: a library was chosen with no panel | PASS |
| Unanimity with five members | Read in the text | NOT TRIED: no real panel of five was convened |
| Long result, failure, the rest, one matter | Two readers wrote the three messages from a technical log (before the last shortening of the rule) | PASS: no library or file names; the failure in one sentence; one line per matter; detail only when asked. One of them gave a memory figure in the headlines |
| Budget of the default installation | `test_default_installation_budget` | PASS |

## Sentences changed because a reader read them in two ways

Which side the chosen values of a mixed piece go to; where an official component not yet installed is searched; what makes an
empty search valid; what a few lines of code are exempt from; that `Reuse: none` does not apply when something is taken from
another repository; when the panel has five members; that what goes to the panel is a complicated decision.
