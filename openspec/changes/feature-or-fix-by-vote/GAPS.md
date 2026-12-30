# GAPS — feature-or-fix-by-vote (independent review)

- **Date:** 2026-12-30
- **Mode:** A (change id), before the code
- **Real status:** specification with red tests; no control written. `openspec validate` passes.
- **Who:** one agent that wrote no other file of the change. It wrote its own list of cases from the order before opening the change.

Paths: `spec` = `specs/feature-or-fix-by-vote/spec.md`; `design`, `tasks`, `proposal`, `VERIFY` = the files of this folder; `SR` = `supervised-session-roles`, in its `spec.md`; code without a folder is in `global/scripts/lib/supervisor/`; tests are in `scripts/toolkit/tests/pieces/`.

## Methodology — 5-iteration loop (early stop allowed)

| Iter | Focus | Honest result |
|------|-------|---------------|
| 1 | Requirements against the code they extend | 7 FACT |
| 2 | Edge cases: mixed orders, failures of the voters, growth | 10 FACT |
| 3 | Operation: fallback mode, transition, pilot, other projects, store | 5 FACT |
| 4 | Proposal, design, spec, tasks, VERIFY, red tests and siblings against each other | 6 FACT |
| 5 | Stop check | 0 new FACT; 1 INFERENCE and 1 UNKNOWN left |

## Consolidated matrix

Legend: **FACT** (open) | **HYDRATED** | **ALREADY** | **INFERENCE** | **REJECTED** | **UNKNOWN**

| ID | Sev | Gap | Evidence (FACT) | Status | Req |
|----|-----|-----|-----------------|--------|-----|
| G-01 | High | Every message that is not a bare "go on" needs a new vote: a question, a correction or a detail of the piece in hand costs three agents and up to six minutes, and the ballot has no answer for "this is not new work". Legitimate work is held | spec:24-27; `work_gate.py:350-353`; design:42-43 (`VOTE` has two values); proposal:31 counts only orders that change a product | FACT | RV1, RV2 |
| G-02 | High | Design F2 is partly false. An order is left waiting only for a support role or a finished change, so a new order during an unfinished feature never waits; and nothing is heard for a supervisor or a helper session. RV1 and RV5 hang from a mechanism that is not there, and no task adds it | design:7-8; `work_gate.py:350-353`; `work_gate.py:361-362`; SR:457-459; tasks:11-16 | FACT | RV1, RV5 |
| G-03 | High | A failure of the machine is decided as "feature" for good. Late voters, a usage limit, a restart in mid-vote or one agent launched by mistake too many give a feature, and a piece is voted once. A one-line fix is then forced through the steps, against the order | spec:79-82, 118-121, 124-133; `test_role_vote.py:289-291` (seven votes for a fix give a feature) | FACT | RV3, RV4 |
| G-04 | High | A message with a fix and a feature: the feature is listed as not voted, and the design says that this stops nothing. It can be written under the vote of the fix, up to the size limit, without vote or steps | spec:35-38; design:63-64; against spec:6-7 | FACT | RV2 (proposed RV10) |
| G-05 | High | A feature can be cut into several small fixes: separate quotes of one message are separate pieces, size is counted per vote, and no voter is told of the pieces already voted. No scenario, no test | design:25-26; spec:197-199; VERIFY:8, 10 | FACT | RV6 (proposed RV10) |
| G-06 | High | What the voters are told a feature and a small fix are is written nowhere. The design says only that the brief contains it. The whole result depends on that text, and an author can change it later without contradicting anything | design:23-24; spec:30-33, 69-72 | FACT | RV3 |
| G-07 | High | Creating an OpenSpec change has two contradictory effects: it opens a new vote, that can say small fix again, or it decides feature over the vote. The sibling adds a third reading: a vote frees only a branch name | spec:197-200 against spec:227-230 and design:38-39; `steps-whoever-launches` spec:46-47 | FACT | RV6 |
| G-08 | High | The list of requirements it replaces is incomplete, and D10 and task 2.4 work from that list. Also contradicted: SR1 (words decide nothing), SR19 (the marker gives the role), SR20 (declared again by itself), SR21 (the session itself declares support after a finished feature) | proposal:27-28; design:48-49; tasks:15; SR:19, 386-412, 417-435, 443-455 | FACT | Impact |
| G-09 | High | Which words of the developer "state the role" cannot be decided by a program as written: no closed list, no rule for a denial, no time window, no scope when the message has several pieces, no scenario where he says feature against a vote for small. Today there is a list of three words and a window of minutes, that refuses his words when the work is unattended | spec:232-245; design:40-41; `work_role_cmd.py:16`, `work_role_cmd.py:79` | FACT | RV7 |
| G-10 | High | A task of an agent cannot be voted while any message waits. A supervisor always has messages about other things, so its own legitimate fixes wait for votes that have nothing to do with them | spec:31-32, 53-56 | FACT | RV2, RV5 |
| G-11 | High | Declaring *feature* alone is not covered. RV1 and task 2.2 speak only of support. Nothing says if a session or a brief may call a piece a feature without a vote; doing it for everything also breaks the order, that wants small fixes direct | spec:9-12, 156-158; tasks:13 | FACT | RV1, RV5 |
| G-12 | Med | Fallback mode: subagents are denied, so there can be no vote, while a run has to be voted before it is queued; and the control is off for the project then. The outcome is not written | `global/hooks/fallback-gate:1184`; `work_role.py:251-262`; spec:156-158, 176-179 | FACT | RV5 |
| G-13 | Med | An order given by choosing an option of a dialog never waits for a vote: the hook hears only typed prompts, and the reader of his words leaves answers out | `human_turns.py:248-251`; `work_gate.py:376-381`; spec:44-47 covers only a typed yes | FACT | RV2 |
| G-14 | Med | Looking for the original message behind the words of an agent has no design: which sessions, what counts as a match, how long, what if two match | spec:58-61; design has no decision for it | FACT | RV2 |
| G-15 | Med | The count of growth is not defined for: the shared main checkout with files of others, a merge of the integration branch into the fix, a folder without git, generated files and lockfiles, renames and deletions, and a git that fails or is slow. "Documents for people" and "instructions for agents" have no rule | spec:197-200; SR:63-66; `work_gate.py` lets errors through (`_fails_open`) | FACT | RV6 |
| G-16 | Med | How many times a fix can be voted again is contradictory: one second vote, or one at each doubling without end | spec:125-126 against spec:217-220 | FACT | RV4, RV6 |
| G-17 | Med | "Read only the order" is neither true nor checked. A subagent also receives the instructions of the project and of the machine as attachments (60 of 60 looked at), and a voter that opened files counts | spec:71-72, 248; `test_role_vote.py:308-324` has no such case; count over the first records of 60 local transcripts | FACT | RV3, RV8 |
| G-18 | Med | An edited record counts for nothing and a record with cleaned transcripts still stands, but no mechanism tells one from the other, nor where the record lives. The protection of today covers another folder | spec:145-148; `work_gate.py:127-131`; design has no decision | FACT | RV4 |
| G-19 | Med | "No change shall pass" against a control that lets every error through. What happens when a transcript or a ballot cannot be read, or takes too long, is not said | spec:6; SR:503-505; `global/settings/hooks.supervision.json` (10 s for the hook) | FACT | RV1 |
| G-20 | Med | The answer of a voter has four lines in the design and two in the red tests. What a vote without `BEHAVIOUR` or `REPEATS` is worth is not said, so the tests will accept an implementation without RV9 | design:42-43; `test_role_vote.py:69` | FACT | RV3, RV9 |
| G-21 | Low | The command has two names, and extending and showing a vote are in no task | tasks:13 (`role vote`); `test_role_vote.py:50` (`vote open`, `count`, `show`, `cover`) | FACT | Tasks |
| G-22 | Med | RV8 and RV9 need the ledger, the acceptance and the red run of three siblings. No dependency or order of installation is written, nor what these requirements do without them. The list of sixty days of orders has no size limit | spec:247-285; design:44-45; tasks:3-21; VERIFY:13 names `test_acceptance_gate`, that does not exist | FACT | RV8, RV9 |
| G-23 | Med | Neither the start in one named project (`order-ledger`, OL11) nor the work already begun has a requirement, a task or a test here. On installation every support session of today is without a vote | `order-ledger` spec:185-204; tasks:11-21 | FACT | (proposed RV11) |
| G-24 | Med | The rule acts only in supervised projects, and Scope and Limits do not say that the rest, the cloud and another machine are out. A reader takes the order as met everywhere | spec:6; proposal:38-41; design:59-67 | FACT | Scope |
| G-25 | Med | Common pieces without a recorded search: the private store with a lock and a digest, the count of changed lines and files from a base, the classifier of tests, documents and generated files | design:51-57; `docs/openspec/reuse.md` | FACT | Reuse |
| G-26 | Med | The real test of a feature called a small fix in a hurry does not say who calls it so. If it is the developer, RV7 frees it without a vote and the test proves nothing | VERIFY:20; spec:233 | FACT | VERIFY |
| G-27 | Low | "Nine of ten repairs fit" is false with its own table: the 90th percentile of lines is 220 and the limit 200 | design:21-22; design:10-15 | FACT | D1 |
| G-28 | Low | Scenarios without an entry in VERIFY: said on a call (RV2), what the record shows (RV4), another session cannot extend a vote (RV5), his word on a call and what the record keeps (RV7). Tasks 1.1 to 1.3 are open although 52 of 54 tests of the file fail today as wanted | VERIFY:5-13; tasks:4-9; `python3 -m unittest …test_role_vote`: 54 run, 52 failures | FACT | VERIFY |
| G-29 | Med | A tie as a feature is a decision of the author. Another reading of the order is to ask one more voter, because the number allowed includes five | design:27-28, 66 | INFERENCE | RV3 |
| G-30 | Med | Whether a voter really ends in three minutes, and whether counting several transcripts fits the time of the hook, was not measured | nothing in the change measures it | UNKNOWN | D12 |

## Text that closes each gap

- **G-01** RV2: "A voter SHALL answer `feature`, `small fix` or `same piece`. When most answer `same piece`, the message belongs to the piece already voted, whose vote covers it, and its size keeps adding to that piece. A message that asks and orders nothing SHALL need no vote while no product file changes." Scenario: a correction of the piece in hand. Scenario of failure: `same piece` for a new report is outvoted. Proposal, Impact: the real cost, one vote per message that is followed by a product change.
- **G-02** F2: "Today an order waits only for a support role or a finished change, and never for who coordinates." RV1: "Any new order SHALL wait, also during an unfinished feature: there, what is already prepared goes on, and what the new order adds needs its vote." Task: "hear and keep the orders of supervisors and helper sessions, by checkout".
- **G-03** RV3: "A vote that could not be completed for a cause outside the voters' answers (late, killed, denied, limit of use, extra agents) SHALL be `undecided`, not a feature. The product waits, and the program opens the same ballot again, once, with the same brief. If that also fails the piece is a feature, and it SHALL be open to one new vote when the cause is over." Extra agents: "SHALL be ignored and named". Scenarios: limit of use in mid-vote; one agent too many. Change the test at 289-291.
- **G-04** RV10: "While a message has a part that no vote covers, that part SHALL be shown as not voted at each product change and the integration of the checkout SHALL be refused until it is voted or left for later with a reason, that stays open in the ledger." Scenario: the fix is voted, the report is written. Remove the sentence of Limits.
- **G-05** RV10: "Pieces of one message voted as small fixes SHALL add up their size, whatever the checkout or session, and the brief of the second SHALL show the earlier ones with their result." Scenario: one feature quoted in three parts.
- **G-06** RV3: write both definitions in the requirement, in full, and "the text of the brief SHALL be one file of the repository, its digest SHALL be kept in each record, and a change to it SHALL need an acceptance". Test: the brief contains both definitions.
- **G-07** Choose one, and write it in RV6, D8 and SW3 with the same words. Proposed: "A new OpenSpec change decides feature; only words of the developer undo it." Remove "or when it creates an OpenSpec change" from the causes of a new vote.
- **G-08** Impact: "SR1, SR6, SR7, SR8, SR9, SR12, SR18, SR19, SR20, SR21 and SR24", with the scenarios that change, one by one, in D10.
- **G-09** RV7: "The phrases that state a role SHALL be a closed, configurable list in each language. They count when they are the whole clause or follow a form of *it is*, without a denial in that clause. They count for the message they are in and, while it has no result, for the piece of the message before; no limit of minutes SHALL apply inside the session that got the order. In a message with several pieces they count for the clause that carries them." Scenarios: said two hours ago in the order itself; he says feature against a vote for small; two pieces, one named.
- **G-10** RV2: "A task SHALL be voted while messages wait when its text answers to none of them; the brief SHALL show those messages, and most voters SHALL say that it does not come from them." Scenario: a supervisor repairs a test while an unrelated order waits.
- **G-11** RV1: "A session SHALL be able to start the steps of a feature without a vote, because it only adds control; the record SHALL say *not voted*, and the share of those SHALL be listed. A brief that says feature without a vote SHALL do the same." Or the opposite rule; but one of the two, with a scenario.
- **G-12** RV5: "In fallback mode no vote can be held: a run SHALL be queued as *not voted*, and its branch SHALL be refused at the integration until a vote is held after the episode." Scenario and entry in Limits.
- **G-13** RV2: "An answer chosen in a dialog SHALL be an order like a typed one, with the question and the option as its text." Task: hear it after the dialog ends. Test with the record of a real answer.
- **G-14** Decision: "The program follows the chain of briefs from the session to the one that launched it, up to three, and takes the newest message of his from which the brief shares a run of words; two candidates are both shown. Past its limit of time it says that none was found."
- **G-15** RV6: "The count starts at the commit where the vote was opened, plus what was not committed then, which SHALL be noted and not counted. Commits that come from the integration branch SHALL NOT count. In a shared folder or without git, only files that the session changed count. A rename counts as one file and its changed lines; a deletion as its lines; lockfiles and files that git marks as generated do not count. If git cannot answer, the change SHALL be held with its reason." Rule of paths for documents and for instructions of agents, configurable.
- **G-16** RV4: "Growth opens a new vote each time RV6 says; the third time the piece SHALL be a feature." Scenario.
- **G-17** RV3: "A voter that used any tool to read SHALL NOT count." RV8: "The vote reads the order; the instructions that the host gives to every subagent are not removed and are declared in Limits." Test: a voter with a `Read`.
- **G-18** Decision: "The record lives in `<supervisor home>/votes/`, with mode 0600, and holds the digest of its content, of the brief and of each vote. While the transcripts exist they decide; afterwards the digest does. The folder is protected like `session-roles`, against tools and shell. The digest does not stop somebody who rewrites both: said in Limits." Test: a write to that folder is denied.
- **G-19** RV1: "An error of the control SHALL let the edit pass, be logged and mark the checkout *not judged*; the integration SHALL refuse it until it is judged." Scenario: a transcript that cannot be read.
- **G-20** RV3: "A vote without its line of behaviour SHALL count for the size and as *yes* for the behaviour; without its line of repetition, as *none*." Tests: votes with the four lines, and one for each that is missing.
- **G-21** One name in tasks, design and tests: `supervisor-lock vote open|count|show|cover`. Task 2.2 lists the four.
- **G-22** Tasks, first line: "After `order-ledger`; RV8 and RV9 are installed with `independent-acceptance` and `test-strength`. Until then the vote gives only its result." D14: "at most the newest fifty orders and a limit of characters; what was left out is said".
- **G-23** RV11: "The vote SHALL act only in the projects named while it is being proven (OL11). Work with a commit or a role from before the installation SHALL go on until its next order, listed as *not voted*." Scenario for each; tasks and tests.
- **G-24** Scope, Out: "projects without a supervisor, sessions in the cloud and other machines. There the order is met only by the texts, and that is not a control."
- **G-25** Three rows in Reuse, each with where it was searched, what was found and the control search.
- **G-26** VERIFY: "the session that launches says it, not the developer; the order itself is complete".
- **G-27** D1: "about nine of ten repairs fit by files, and fewer by lines (the 90th percentile is 220)", or a limit of 220 or more.
- **G-28** Add the named cases to VERIFY; put 1.4 before 1.5; tick 1.1 to 1.3 with the output that shows them failing, once G-20 is corrected.

## Useful casuistics (documentation, not always new REQ)

- An order with a pasted text that contains the line of a vote: the program reads only the answers of the voters, never the order.
- An urgent incident: the vote also applies, and only the developer's words shorten it.
- Voters launched by a subagent of the session are in the same folder of transcripts as the others.
- Two sessions that get the same message: RV4 covers it with the quote; VERIFY has it.

## Out of v1 (does not block APPLY)

- Choosing the model of the voters (D6) and measuring how each model leans.

## Verification (this document)

- **Verified:** every line cited was read; `openspec validate feature-or-fix-by-vote` passes; the test file was run alone; the first message of 44 direct subagents is exactly the prompt they were given, so that part of RV3 can be built.
- **Not verified:** the time a real vote takes; how the host writes the answer of a dialog; `test-strength` beyond what is cited; the whole test suite was not run.

## Pending count

| Metric | Count |
|--------|------:|
| FACT pending hydrate (`/mejora-tarea`) | 28 |
| HYDRATED (spec OK; `/aplica-tarea` only) | 0 |
| Non-blocking (INFERENCE / REJECTED / ALREADY / UNKNOWN) | 2 |

Gaps pending (mejora + apply): 28
