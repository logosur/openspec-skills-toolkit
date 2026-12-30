# GAPS — test-strength (honest multiagent review)

> **Date:** 2026-12-30
> **Mode:** A
> **Real status:** gaps verified → pending, nothing hydrated

## Review objective

Show whether the specification falls short of the order: the tests define the specification, with every case and combination
of success and of failure, and at least 95 % of the code covered, guaranteed. The reviewer took no part in the change and
wrote its own cases before opening it.

## Methodology — 5-iteration loop (early stop allowed)

| Iter | Focus | Honest result |
|------|-------|---------------|
| **1** | Cases from the order, then TS1 to TS8 against them | met by a warning without a tool; old code never measured; tests loosened |
| **2** | `.claude/cloud-tests.json`, `scripts/cloud/`, hooks and tests against the runner that is claimed | tools not installed; Bash pieces cannot be measured |
| **3** | Operation: an honest late start, faults that hang, total time, quota | no way out, no limits |
| **4** | Proposal, design, spec, tasks, VERIFY and siblings against each other | TS3 with TS8, TS1 with RV8, TS7 not met by these changes |
| **5** | Stop check | no new FACT; stopped |

`spec` stands for `specs/test-strength/spec.md`.

## Consolidated matrix

Legend: **FACT** (pending) | **HYDRATED** | **ALREADY** | **INFERENCE** | **REJECTED** | **UNKNOWN**

| ID | Sev | Gap | Evidence (FACT) | Status | Req |
|----|-----|-----|-----------------|--------|-----|
| G-01 | must | A project without a tool delivers for ever. Past its deadline it is only listed as overdue, so the 95 % is met by a warning, in every project that never declares one | spec 113-114, 118-126; design D7 (30-31), «does not hold the delivery» | FACT | (proposed REQ-TS5-01) |
| G-02 | must | Only changed lines are measured and the rest is out of scope. The code that exists below 95 % is never measured nor raised, and no plan or stated limit tells the owner so | spec 57; proposal 29; Limits 40-43 say nothing of it | FACT | (proposed REQ-TS9) |
| G-03 | must | Code first has no way out. An agent that says so is held for good; one that hides the code, records the red run and brings it back passes, and the design knows that no program looks for it | spec 11-19; design 41-42 | FACT | (proposed REQ-TS1-01) |
| G-04 | must | Tests that fail because the module does not exist yet are «told apart» and nothing says if they count. That is the usual red run of any new file, and also the emptiest: it passes with tests that check nothing | spec 38-39; no scenario; VERIFY 6 has only «not loaded» | FACT | (proposed REQ-TS2-01) |
| G-05 | must | Loosening, skipping or deleting an existing test is in no requirement of the five changes. It is the shortest way to a green suite, and TS2 looks only at tests that changed and fail before | spec 1-184; grep «weaken, skipped, removes a test, loosen» over the five changes finds nothing about tests | FACT | (proposed REQ-TS10) |
| G-06 | must | TS7 is met by none of the five specifications, and nobody is named to notice that a requirement has several conditions that meet: a spec without any table passes in silence. The only scenario starts from a table that exists | `grep -c '^\|'` gives 0 in the five specs; spec 158-165; design D8 (33-35) | FACT | (proposed REQ-TS7-01) |
| G-07 | must | A changed file that no report names counts as not run. The measure of this repository is for Python, and it also has Bash hooks and scripts: a change in one can never reach 95 % and is rejected always. The same happens in any project with a second language | spec 88-90, 102-105; design 7-8; `global/hooks/supervisor-stop-gate:1`; `git ls-files` gives 11 `.sh` files | FACT | (proposed REQ-TS4-01) |
| G-08 | should | A test written to catch a surviving fault is new, passes on the first run and answers to no scenario. TS3 needs it, TS8 throws it out and TS1 cannot give it a red run | spec 59 and 62-65 against 173 and 176-179, 6-8 | FACT | (proposed REQ-TS8-01) |
| G-09 | should | TS2 requires the changed tests to fail on the old product. It does not say if all or at least one. A test that protects what must not change passes before and after, and would be refused | spec 37-38 and 41-44 | FACT | (proposed REQ-TS2-02) |
| G-10 | should | No format for the link between a scenario and its tests, no task for the control of TS7 and TS8 beyond their red tests, and none of the five changes has the link | spec 173-174; tasks 3-9 (only 1b); VERIFY 5-12 name cases, not tests | FACT | (proposed REQ-TS8-02) |
| G-11 | should | A changed line «whose faults no counting test reached is not counted», but some lines have no possible fault (an import, a constant, a `pass`), so 95 % may be out of reach. It is not said either what to do with a tool that gives no branches | design D2 (20-21); spec 58-59 | FACT | (proposed REQ-TS3-01) |
| G-12 | should | The tools are listed as «use» with no probe on this repository, whose scripts have no extension, are started as processes and sometimes with another HOME. They are not installed, and neither the Impact nor a task fixes their versions where the cloud is prepared | design 7-8; proposal 22-23; `scripts/cloud/setup.sh:42-43` installs only pyyaml; `import coverage` gives ModuleNotFoundError | FACT | (proposed REQ-TS6-01) |
| G-13 | should | The first piece that declares a tool is judged with the declaration from before, which is none: «not measured». This change is that piece, and its task 6 asks for its own figures | spec 115-116, 133-136; tasks 9; no `.claude/toolkit-override` folder in the repository | FACT | (proposed REQ-TS5-02) |
| G-14 | should | Nothing is said of a fault that hangs its test, of a test that fails only sometimes, of the total time of the measure, or of a cloud without quota. «Does not finish» stops the acceptance, so each one holds the work without a way on | spec 114-115, 143-145; design has no limit of time | FACT | (proposed REQ-TS6-02) |
| G-15 | should | A small fix has no figures at all. Work cut into small fixes is never measured, and the limit says that nothing knows what its test notices | spec 34; design 43 | FACT | (proposed REQ-TS3-02) |
| G-16 | should | The voters say that no behaviour changes and no red run is asked for; the outside check may find that it did change, when the red run can no longer come first. RV8 asks for «the test» then, and TS1 refuses it | spec 34 and 16-19; `feature-or-fix-by-vote` spec 262-265 | FACT | (proposed REQ-TS1-02) |
| G-17 | should | «The faults he has seen, each one a test with the real data» is only a row of real use: no requirement and no task, nor how that data is kept out of a public repository | VERIFY 19; spec and tasks do not name it | FACT | (proposed REQ-TS11) |
| G-18 | should | A table with every pair of values can leave out the three conditions that the order itself puts together, and nothing asks for the interactions that have already failed once | spec 160; design D8 (34-35) leaves it to the acceptor, without a requirement | FACT | (proposed REQ-TS7-02) |
| G-19 | low | The floor of the sample for a small change is a third of its lines: with thirty lines, ten faults are enough | spec 107-110 | FACT | (proposed REQ-TS4-02) |
| G-20 | low | A percentage of so few faults moves in steps: with ten, one survivor is 90 % and is rejected even if it is explained | spec 58-60 | INFERENCE | — |
| G-21 | low | The versions and features claimed of the outside tools were not checked against their documentation | design 7-11 | UNKNOWN | — |

## Text that closes each gap

- **G-01** TS5: «Past the deadline a feature SHALL be refused until the project declares a tool or its owner approves, in
  writing and with a date, that it has none. What is integrated before SHALL be said as not measured in every listing.»
  Scenarios: past the deadline; approved exception; a language with no tool known.
- **G-02** New TS9: a first measure of the whole code of each project with a tool, kept by file. «No file SHALL go down, and
  what is below 95 % SHALL be raised as work with an order and a date.» If that is not to be done, a Limit that says it
  openly, and the owner is told.
- **G-03** TS1: «Code written first SHALL be taken back to the base, the red run recorded, and the code brought back. The record
  SHALL say that it was so.» And: «the program SHALL look in the author's transcript for product changes from before the red
  run, and name them.» Scenarios: said by the author; hidden.
- **G-04** TS2: «A test that could not be loaded SHALL NOT count as a red run by itself. It counts when the same test fails by
  an assertion against an empty version of what is missing, or notices a fault on the accepted commit.» Scenario: a new module.
- **G-05** New TS10 «A test is not loosened to pass»: a test deleted, skipped, or with fewer or weaker checks SHALL be listed
  by the program with its scenario, and the acceptor answers each one. The old version of each changed test is run on the new
  code; one that fails needs the clause of the order that changes the behaviour.
- **G-06** TS7: «Each requirement SHALL have its table or the sentence that no conditions meet, with the reason. A requirement
  with neither SHALL be named by the program when the red run is recorded, and the acceptor SHALL list the conditions on its
  own.» Then write the tables of these five changes.
- **G-07** TS4: a rule by kind of file: «A file in a language the declared tool cannot measure SHALL be named apart, with its
  lines. Each of its scenarios SHALL be proven by use and by faults put in by hand, and it is not counted as zero.» State the
  tool for Bash, or that these pieces carry no logic.
- **G-08** TS8: «A test that exists to notice a survivor SHALL name the scenario whose fault it notices. It needs no red run
  before the code: it is proven by noticing that fault.»
- **G-09** TS2: «Each new scenario SHALL have at least one test that fails there. Tests of what must not change MAY pass, and
  are listed as such.» A mixed scenario.
- **G-10** TS8: fix the form (a line `Tests:` under each scenario, with file and test name), who reads it, and an implementation
  task for TS7 and for TS8.
- **G-11** D2 and TS3: «A line for which the tool lists no possible fault counts as run when a test that counts runs it.»
  «Without branches in the report, the figure is said to be of lines only», and whether that is enough.
- **G-12** A task before the others: a probe with a script without extension, started as a process with another HOME, with its
  output recorded in the design; the versions fixed in `scripts/cloud/setup.sh`, named in the Impact.
- **G-13** TS5: «The first declaration SHALL be used for the piece that brings it, and the acceptor SHALL look at the runner as
  part of the piece.»
- **G-14** TS6: a table: a fault that hangs its test counts as noticed after its time; a test that fails without any fault
  stops the measure and is named; a total time, with what was left out said as a sample; without quota the request waits and
  is raised, and the declared tool may run where the project allows it.
- **G-15** TS3: «The figures of a small fix SHALL be measured after it is integrated, without holding it, and what is below is
  raised.» Or a Limit that says it, with the count of small fixes on the same files.
- **G-16** TS1: «When the outside check finds that behaviour changed, the red run SHALL be taken on the product from before
  (TS2) and the record says that it came afterwards.»
- **G-17** New TS11: «A failure seen in real use SHALL be reproduced by a test that fails with what caused it, before it is
  repaired. Private data is replaced by data with the same shape, and the acceptor checks that it still fails the same way.»
  A task with the list.
- **G-18** TS7: «A combination that the order names, or that has failed once, SHALL be a row, whatever its number of
  conditions.»
- **G-19** TS4: «With fewer than 100 possible faults, all of them SHALL be used.»

## Useful casuistics (documentation, not always new REQ)

- A test that replaces the piece it should prove by a double: it notices faults in nothing. D1 finds it only if the changed
  code runs.
- A change that only deletes code: no changed executable lines, and still behaviour that has to be proven.
- A renamed file without other changes; generated files.

## Out of v1 (does not block APPLY)

- Faults that the tool does not know how to inject: declared in Limits (40).

## Verification (this document)

- **Verified:** every line cited was read in this worktree at 8f994ea5; `openspec validate test-strength --strict` passes;
  `coverage` cannot be imported on this machine.
- **Not verified:** whether the coverage and fault tools work on scripts without extension and through the Bash hook; what a
  measure costs in time; how much of the present code is below 95 %. No suite was run and no outside documentation was read.

## Pending count

| Metric | Count |
|--------|------:|
| FACT pending hydrate (`/mejora-tarea`) | 19 |
| HYDRATED (spec OK; `/aplica-tarea` only) | 0 |
| Non-blocking (INFERENCE / REJECTED / ALREADY / UNKNOWN) | 2 |

Gaps pending (mejora + apply): 19
