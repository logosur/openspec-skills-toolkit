# Design — test-strength

## Reuse

| Piece | Domain or common | Where searched and found | Decision |
|-------|------------------|--------------------------|----------|
| Line and branch coverage, subprocesses included | common | coverage.py 7.18 (`patch = subprocess`, contexts, lcov) | use |
| Fault injection for Python | common | cosmic-ray 8.10 (works on any file, git filter); mutmut (imports packages, not scripts); own sampler | use cosmic-ray operators; the runner only picks lines, tests and order |
| Format of the fault report | common | `mutation-testing-elements`, written by Stryker and Infection; pitest through a converter | read it |
| Format of the coverage report | common | lcov and Cobertura, written by PHPUnit, Jest, Vitest, Kover, coverage.py | read both |
| Rows for every pair of values | common | `allpairspy` (small, MIT, not installed); a table written by the agent and checked by a few lines | check the table, no dependency |
| Heavy runs | domain | `cloud-tests`, `heavy-job` | use |

## Decisions

- D1 **A test counts when it notices a fault.** Only those raise the figures. That discards tests without assertions without
  reading their source. The acceptor names the tests of each item and scenario; the report says what they noticed.
- D2 **A project gives one command.** It gets the base, the commit and a folder, and leaves `mutation.json` and the coverage
  (`coverage.lcov` or `cobertura.xml`) **of the tests that noticed a fault**, and the toolkit does the sums on the changed
  lines. A merged report cannot be split by test, so the toolkit crosses the two: a line said to be run whose faults no
  counting test reached is not counted.
- D3 **The result of a cloud run travels as test lines** (`independent-acceptance`, F5): the measure writes a JUnit file with one line for each figure
  and survivor, that the runner already publishes. `cloud-tests` does not change.
- D4 **Red run in a clean copy**: the tests of the commit over the product of the base. It proves that the tests need the
  change. It does not prove that they were written first; the record says whether a commit with only tests came before.
- D5 **The red run is recorded while the product is untouched.** The tool compares the working copy with the base, runs the
  tests and keeps which ones failed, with the time. In a change of several tasks the product of the earlier ones is there:
  what counts then is that the new tests fail and that no product file is changed and not committed.
- D6 **D4 and D5 prove different things.** D5, that the tests came first. D4, that the final tests still need the change.
- D7 **The missing tool is raised per project, with a deadline** (thirty days, configurable). It is a requirement of the
  project, not of each piece, and it does not hold the delivery. The listed situations are proven by the acceptor with its own hands in any project.

- D8 **Combinations are listed in the specification**, in a table under the requirement: conditions, values, and for each row
  its scenario or the reason why it cannot happen or is the same as another. For more than three conditions every pair of
  values has to appear, which is the usual measure of combinatorial testing; the acceptor adds the ones the order names.
- D9 **95 is a floor.** A project may ask for more, never for less.

## Limits

- The percentages are of the faults the tool knows how to inject, in the changed lines, maybe in a sample.
- Somebody can write the code, put it away, record the red run and bring it back. The transcript of the author shows it; no
  program looks for it.
- A small fix has a red run and no figures (`feature-or-fix-by-vote`, RV8), so nothing measures how many faults its test notices.
