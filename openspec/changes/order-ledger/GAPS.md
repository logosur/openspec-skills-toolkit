# GAPS — order-ledger (honest multiagent review)

> **Date:** 2026-12-30
> **Mode:** A
> **Real status:** hydrated once and reviewed again (see «Second review»); no code

## Review objective

Show whether the specification falls short of the orders it answers to: a permanent check that what was ordered is met, an
order given once that holds always and everywhere, and a change proven in this project before the others get it. The reviewer
took no part in the change and wrote its own cases before opening it.

## Methodology — 5-iteration loop (early stop allowed)

| Iter | Focus | Honest result |
|------|-------|---------------|
| **1** | Cases from the orders, then OL1 to OL13 against them | orders outside the ledger, standing orders, replacement |
| **2** | `lint`, `lock`, `revival`, `watch`, `backlog`, `human_turns` against F1 to F3 and D5, D6 | F2 and D5 do not hold in the code; F3 blocks the guard |
| **3** | Operation: who runs it, damage, pause, subprojects, late lists | no owner of the filling, no defaults |
| **4** | Proposal, design, spec, tasks, VERIFY and siblings against each other | contradictions OL5 with Limits, OL4 with IA8 |
| **5** | Stop check | no new FACT; stopped |

`<lib>` stands for `global/scripts/lib/supervisor`, `spec` for `specs/order-ledger/spec.md`.

## Second review

- **Date:** 2026-12-30, on the text of 98ed0bd3. One agent that wrote nothing of the change but this file, and that did not
  make the first review. It read the requirements blind, then the orders, then the rest and the code.
- **Result:** 20 of the 24 findings are closed by the text, and one that was an inference. Four are not: each says what is missing. Six new ones, most of them in
  what was added: the cut, the withdrawal, the record of an installation.
- **Against the orders:** nothing of them is left without a requirement here or a sibling that has it. Where it falls short is
  in how little satisfies OL2 and OL14.

## Consolidated matrix

Legend: **FACT** (pending) | **HYDRATED** | **ALREADY** | **INFERENCE** | **REJECTED** | **UNKNOWN**

| ID | Sev | Gap | Evidence (FACT) | Status | Req |
|----|-----|-----|-----------------|--------|-----|
| G-01 | must | Holding the digest does not hold the announcement. The reload is announced by file time before any digest is compared. A supervisor that already loaded the installed text (a restart, a relay) keeps a digest that is not the last proven one, so it would be told again without end | `<lib>/lint.py:331-332` returns before the digest at 333-342; `<lib>/lock.py:379-380` stores the digest of what is installed; design D5 (32-33) and F2 (8-9) | HYDRATED: OL6 (by time and by digest; «It loaded the new text by itself»), D5 | (proposed REQ-OL6-01) |
| G-02 | must | The digest also covers the global rules and the machine's configuration, which come from no commit of the toolkit. «Nobody recorded a test» would hold those for ever, and an order that changes a rule would never be announced | `<lib>/lint.py:38` and 71, `<lib>/reloaddigest.py:12`, `global/config/supervision.json:104-106`; spec 127-130; the install record keeps a version, not a commit (`scripts/toolkit/apply.py`, `manifest = {...}`) | HYDRATED: OL6 (last sentence; «A rule of the machine changes meanwhile»), D5. Who writes that record is G-29 | (proposed REQ-OL6-02) |
| G-03 | must | OL6 holds only the notice. Hooks and scripts act in every project from the installation, and OL11 limits only the controls of these five changes. For any later change «proven here first» is met by not announcing it | spec 109-111 against 186-189; design D8 (43-44), Limits 57-58 | FACT. Still missing: how the installer knows. D16 asks a declaration of «a module that adds a control», and nothing finds the control of a module that stays silent. The controls of these very changes live inside pieces that exist (`supervised-skills-gate`, `supervisor-lock`), so no new piece appears | (proposed REQ-OL11-01) |
| G-04 | must | An order given by answering a dialog, or with an image and no text, is in no requirement, and the reader the design relies on excludes both | spec 6 lists typed, spoken and mid-turn; `<lib>/human_turns.py:250` leaves out the answers to dialogs, 96-103 returns only text; no «dialog» in the five changes (grep) | HYDRATED: OL1 («Answered in a dialog», «Only an image»), D15 | (proposed REQ-OL1-01) |
| G-05 | must | Nothing carries a standing order to other projects or to new sessions. The ledger is one file per main checkout and the voters see only the orders of the project, so the same order repeated in another project is not recognised as a failure. No order says whether it is for once or for always, nor its reach | design D3 (20), D7 (36-38); RV9 («the open orders of the project»); spec 151-168 | FACT. Still missing: everything below the requirement. OL14 has no decision, no field for the reach nor for what carries the order in D3, and no way for the voters of a project to get the standing orders of another, whose file they do not read. D12 cuts the list at 60 days and 40 orders, and Limits accepts it, also for orders that are for always | (proposed REQ-OL14) |
| G-06 | must | Nobody decides that an order replaces another. OL10 is in the passive, D7 and RV9 ask only about repetition, and the format has no «replaced» state nor a field for it | spec 171-173; design 27 (states), 36-38; RV9 268-269 | HYDRATED: OL10 (voters, or the acceptor), D3 (`replaced`, `replaced_by`); the voting change has the line in its design | (proposed REQ-OL10-01) |
| G-07 | must | OL5 and OL1 require the watcher to raise late work; the Limits say that in every wait that is not the guard it will not, and leave the change to another piece of work. A supervisor that is working never gets it | spec 30-33 and 90-91 against design 62-63; `<lib>/watch.py:687` polls only `if args.guard` | HYDRATED: OL5, D6 and Limits: the inventory raises it in any state of the supervisor, and goes in first | (proposed REQ-OL5-01) |
| G-08 | must | What enters through `backlog_state` and cannot be parked also refuses the guard and keeps blocking the turn. An open order that waits for the owner, or a check that needs days of use, leaves the supervisor with no legal state | `<lib>/backlog.py:386-397` (guard refused while there is work), 491 `guard_block`, 431 `idle_block`; spec 91; design D6 (34) | HYDRATED: OL5 («A supervisor with nothing else to do»), D6: `backlog_state` is not used | (proposed REQ-OL5-02) |
| G-09 | must | OL4 refuses the release over a pending check with no way out. IA8 allows a forced one that keeps the reason, and the command already has one. The two siblings contradict each other, and an order of the owner to release could not be obeyed | spec 76 and 79-82; `independent-acceptance` spec 300-303; `<lib>/lock.py:606-621` | HYDRATED: OL4 (forced, with the reason; the check goes to the next supervision) | (proposed REQ-OL4-01) |
| G-10 | must | One word answers for a whole session. With one order accepted and another open, «finished» said about the open one can be answered «accepted» | design D4 (31); spec 50-52 and 54-57, whose scenario has only one order | HYDRATED: OL3 («One accepted and another open»), D4 | (proposed REQ-OL3-01) |
| G-11 | must | The part of OL3 that counts the fault belongs to a change that is not in this branch. Here it has no task, no order of integration and no test, so OL3 can be ticked with nothing that finds the false «done» | spec 51-52; `grep -rl quiet-automatic openspec` gives only this proposal and spec; no folder of that name in `openspec/changes`; tasks 3-12 | HYDRATED: Limits and task 4c: OL3 is not ticked until that reader works on the same file | (proposed REQ-OL3-02) |
| G-12 | must | Nothing says who runs the filling, when, or what happens when a transcript is over the reading budget, unreadable or gone, or when the filling stops. A ledger that stopped yesterday shows no open orders, and that looks like success | spec 6-7; design D1 (15); `<lib>/ask_gate.py:56` (1.2 s) and `<lib>/human_turns.py:252-257` raise past the budget; tasks 7-8 | HYDRATED: D11, D12, `filled_at` and `unread` in D3, OL1 («The filling stops») | (proposed REQ-OL1-02) |
| G-13 | should | A fork carries the messages of its parent: the same message would be two orders, or a false repetition | `<lib>/work_gate.py:311-315`; the format keys by session and message (design 26), with no rule for a copy; no «fork» in this change (grep) | HYDRATED: OL1 («A copy of a conversation»), D13 | (proposed REQ-OL1-03) |
| G-14 | should | Closing as «answered» is done by the author, several at once, and is reviewed by «the next outside checker». If none comes there is no limit of time and nobody is told: the cheapest way round the ledger | spec 9 and 25-28; design D2 (16-18) | HYDRATED: OL1 («Nobody reviews an answer»), D12 (24 h, at most 72) | (proposed REQ-OL1-04) |
| G-15 | should | «The configured time» has no default and no maximum in five requirements, so it can be set where nothing is ever late | spec 31, 75, 133, 211; OL13 «deadline» 232; none in design | HYDRATED: D12, with defaults and maxima | (proposed REQ-OL1-05) |
| G-16 | should | Nobody is named to split an order into clauses before the acceptance. `clauses.total` and `clauses.open` have no source, and OL2 cannot name what is left | spec 36-42; design 28 and 64 | HYDRATED: OL2 (who cuts; «Not cut yet»), D15. How finely is G-27 | (proposed REQ-OL2-01) |
| G-17 | should | The format lacks what the requirements show: times given, who closed it, why and whether it was reviewed, replaced by, deadline, when it was told, owner of the review; it does not say whether they are in the private file | design 22-29 against spec 28, 74-75, 143-144, 152, 171, 232 | HYDRATED: D3, both files. The fields of OL14 are in G-05 | (proposed REQ-OL3-03) |
| G-18 | should | One file and one `supervisor` per main checkout, while locks and pending work are divided by subproject: two supervisors would share or steal orders | design 20 and 25; `<lib>/backlog.py:260-277` | FACT. Still missing: the second supervisor. `orders[].subproject` is there, but the file has one `supervisor` for all, and a reader gives the orders of the project only to that one | (proposed REQ-OL1-06) |
| G-19 | should | Any file of the checkout resets the clock of an order, also a file of another order in the same checkout, or the same edit made and undone. A legitimate wait (a cloud run, a third party) has no treatment and alarms | design D9 (39-40); spec 211-213 | HYDRATED: OL12 (what is a fact; «Work of another order in the same checkout»; the wait) | (proposed REQ-OL12-01) |
| G-20 | should | OL11 does not say what an absent list means in a new installation, nor whether the changes are proven one by one or together. An unreadable list leaves the controls off, while IA8 asks to refuse when a check fails. No task names the list | spec 186-189; design D8; `independent-acceptance` spec 247-248; tasks 7-9 | FACT. Still missing: one contradiction. D8 makes the list go away when the test passes, and OL11 says that without a list the control acts nowhere: a proven control goes off. Nothing keeps «proven», «failed» or «where it last acted», nor ties a control to the check that proves it | (proposed REQ-OL11-02) |
| G-21 | should | OL13 has no design decision: not how far back the list goes, nor its deadline, nor what happens to an earlier order that is found not met | spec 230-238; design has no decision for it; tasks 10-11 | HYDRATED: OL13 («One was never met»), D12, task 6 | (proposed REQ-OL13-01) |
| G-22 | should | A private store written by several processes at once (watcher, commands, sessions) is a common piece with no recorded search, and the design says nothing of locks or partial writes | design Reuse 48-52; D3 (19-20) | HYDRATED: Reuse row and OL1 («Two programs write at once») | (proposed REQ-OL1-07) |
| G-23 | should | VERIFY has cases that no scenario asks for (OL12 «paused», OL9 «the session denies it» and «in another session», OL10 «he goes back to the first», OL13 «reviewed by its author»), which the sibling TS8 forbids | VERIFY 13-16 against spec 151-243 | HYDRATED: each case of VERIFY has now its scenario or its sentence | (proposed REQ-OL9-01) |
| G-24 | should | OL9 says only what happens when the repeated order was accepted. Repeating one that is still open, under observation, answered or withdrawn has no scenario | spec 152-159 | HYDRATED: OL9 («Said again before it was accepted») | (proposed REQ-OL9-02) |
| G-25 | low | «Said again» may be a reminder in the same hour, before anybody could do it. Whether that counts as a failure is not said | spec 152 | HYDRATED: OL9: within the hour it is a reminder | — |
| G-26 | low | The shape of a voice call may change with the application; one fixture will not show it | design F1 (5-7) | UNKNOWN | — |
| G-27 | must | A cut with one stretch, the whole message marked `asks`, covers every word and is accepted. The order has then one clause, one requirement answers it and one line accepts it: half an order can be closed again. Context that asks can be turned into a clause; a clause that holds two things cannot be divided by anybody | OL2, second and third sentences and «An order marked as context»; D15 (the refusal is only «while a word is in none»); Limits, last entry, names context only | FACT | OL2 |
| G-28 | must | Withdrawing is the cheapest way out. The session that does the work quotes him and the clause is closed: nothing asks that the words exist, that they are later than the order, or that they speak of that clause, and nobody reviews it. An order closed as answered is reviewed; one withdrawn is not, and the inventory closes its row | OL2 «He takes a clause back»; D3 (`withdrawn`, private file); OL1 «An order closed as a question» as the contrast | FACT | OL2 |
| G-29 | must | Nobody writes the record that OL6 depends on. D5 asks it first, and without one the comparison is that of always: an installation made without that step is announced to all at once, as today. Nor is it said what a second installation does while the first is under observation, nor which check closes the record | D5; task 4; `scripts/toolkit/apply.py` writes a manifest with files and time and nothing of a test; `<lib>/lint.py` `skill_newer` | FACT | OL6 |
| G-30 | should | A command of the application is discarded without guessing, and a flow step typed as a command, with the order as its arguments, has the same shape in the transcript. Such an order would not be in the ledger | D2; `<lib>/transcripts.py` `_command_names` (both shapes begin with the same tags); OL1 has no scenario | FACT | OL1 |
| G-31 | should | The interface leaves three things to guess, and two other changes read it: the unit of every time (one reader expects epoch seconds) the digest in the name of the file (which one, how long, of which form of the path), and which identifier `session` and `held_by` carry, that of the command line or that of the application. `replaced` is new, and the inventory closes a row only when it is accepted, answered or withdrawn, so a replaced order would alarm for ever | D3; design D10 of `quiet-automatic-turns`; `supervision-inventory`, «What is owed has the clock of its facts» | FACT | OL3 |
| G-32 | low | One transcript that can never be read makes the answer «unknown» for the whole project and for good; the file says how many, not of which session | OL1 «The filling stops»; D3 `unread` | INFERENCE | — |
| G-33 | low | The proposal still names `backlog.py` as affected, and D6 says that it is not used | proposal, Impact; D6 | INFERENCE | — |
| G-34 | must | The hold covers too much. D5 answers «nothing new» for another project before anything is compared, so a supervisor there that never loaded the skill, or that still owed an earlier proven version, is not told either while the observation lasts | D5; `<lib>/lint.py` `skill_newer` (without a load on record it is always told today); OL6 has scenarios only for who had loaded it | FACT | OL6 |
| G-35 | low | A wait written on a piece has no maximum in D12, and it moves the moment of the alarm | OL12; D12 | INFERENCE | — |

## Text that closes each gap

- **G-01** OL6: «While its test is pending, no signal of a change SHALL reach another project, by file time or by digest. A
  supervisor that has loaded the last proven version or the installed one SHALL not be told.» Scenarios: files newer with the
  proven digest; a supervisor that restarted with the unproven text; another change on top of an unproven one. D5 names
  `skill_newer`, `plan_skill` and what `beat` stores.
- **G-02** OL6: «Only what an installed commit of the toolkit changed is held. A rule or a configuration changed on the
  machine is announced as today.» Say where the installed commit is recorded and that an installation from a checkout with
  uncommitted changes counts as not proven. Scenario: a global rule edited by hand reaches the others.
- **G-03** OL11: «Every later change of what the toolkit installs SHALL say, before it is installed, which of its pieces start
  in one project and which act everywhere. One that could start in one project and does not SHALL be refused.» Name who
  refuses it (the installer). Scenario: a later change without that declaration.
- **G-04** OL1: «…typed, spoken, written in the middle of a turn, given as the answer to a dialog (with the question and the
  option), or by an image.» One scenario for each; for the image, the ledger keeps where it is and asks for its clauses.
- **G-05** New OL14 «An order holds where he said»: each order has a reach (this piece, this project, all) and whether it is
  for once or standing; the voters or the acceptor give both. A standing order names the text or control that carries it, and
  stays open until that exists in every place of its reach. The list of earlier orders includes the standing ones of all
  projects. Scenarios: repeated in another project; a new session in a project seldom used.
- **G-06** OL10: «The same voters, or the acceptor when there is no vote, SHALL say which earlier order it contradicts and in
  which clauses. The author SHALL NOT.» Add the state `replaced` and its field, and the matching sentence in RV9. Scenarios: a
  wrong replacement undone; a return to the first order.
- **G-07** OL5: put `watch.py` in this change (every wait of a project that is not paused), or let the heartbeat raise it and
  write that instead of «watcher». Remove the Limit. Scenario: the supervisor is working, not on guard.
- **G-08** OL5: a table of each kind of raised item, what action ends it, and whether it holds the guard. «An item that no
  agent can move now SHALL be announced and SHALL NOT refuse the guard nor the end of a turn.» Scenario: only a check that
  needs three days of use is left.
- **G-09** OL4: «Forced with his words or with a reason, the release goes ahead, the reason is kept, and the check is raised to
  the next supervision», like IA8.
- **G-10** OL3: «With several orders in that time the answer SHALL be the least finished of them, with the id of each.»
  Scenario: one accepted and one open.
- **G-11** Either bring the detection here (requirement, task, test), or add a task «OL3 is not closed until that control reads
  the ledger in a real session» and name the change that has to go in first.
- **G-12** OL1: name what fills it (each heartbeat and each end of turn, for example), record the last complete fill, and «a
  fill older than the configured time, or a transcript that could not be read whole, SHALL be answered as unknown and
  raised». Scenarios: a transcript over the budget; one deleted; the filling fails for a day.
- **G-13** OL1: «One message is one order, whatever number of transcripts carry it», keyed by the message's own id.
- **G-14** OL1: «Closed as answered, it SHALL be reviewed within the configured time, or be raised», and it counts as open in
  the listing until then. Scenario: nobody reviews it.
- **G-15** A table of the times, each with default and maximum, and «beyond the maximum the default is used and it is said».
- **G-16** OL2: say who splits (the voters, or the request of acceptance from the whole message) and that until then the
  ledger shows the whole message as one open clause.
- **G-17** Complete the table of D3, field by field, and mark which file keeps each one.
- **G-18** D3: «An order belongs to the scope of the session it was given in; the file keeps the scope and the supervisor of
  each.» Scenario: two supervisors of one repository.
- **G-19** OL12: count only files of the checkout and branch of that order that differ from the last look; a recorded wait with
  an identifier and a limit stops the clock until that limit. Scenarios: an edit made and undone; a cloud run in progress.
- **G-20** OL11: «No list: the controls act nowhere, and the installation says so»; one entry for each change; for an unreadable
  list, the last one that could be read. Reconcile with IA8 and add the task.
- **G-21** A design decision: from which date, who lists them, the deadline, and «an order found not met is open again».
- **G-22** A Reuse row: atomic write and lock of private state, with where it was searched in this repository. A scenario of
  two writers.
- **G-23** Write those scenarios in the spec, or take the cases out of VERIFY.
- **G-24** OL9: «Repeated while open, the count goes up and it is raised at once; under observation, answered or withdrawn, it
  is open again.» A row for each state.

### Second review

- **G-03** D16: «The installer SHALL compare the controls of what it installs with those installed. A control is an entry of
  the behaviour registry marked as one that refuses or holds; a refusal in the code without its entry fails the check of the
  registry.» Or another way of finding it, but one. Scenario: a new refusal inside a piece that already existed.
- **G-05** A decision for OL14 and its fields: `reach` (`once`, `always`), `covers` (`project`, `all`) and `carried_by` (the
  rule or control) in D3. «The orders for always and for all projects SHALL be read from every ledger of the machine, and no
  limit of days or of number leaves one out.» Correct the Limit. Scenario: a standing order of a year ago.
- **G-18** D3: `supervisors`, a list of subproject and id, in place of `supervisor`; tell the reader of `quiet-automatic-turns`.
- **G-20** D8 and D14: «The state of each control (`proving`, `proven`, `failed`), the check that proves it and where it last
  acted are kept in a file of the program. `proven` acts everywhere, with or without a list.» Scenarios: the list is deleted
  after the test passed; a new machine where nothing was ever proven.
- **G-27** OL2: «A clause that asks for more than one thing SHALL be divided by the acceptor, by a critic or by who compares
  the specification with the order; each part is open, whatever the whole was.» The brief of the reader asks for one thing in
  each stretch, and the acceptor says of each clause that it holds only one. Scenario: a message with three things cut as one.
- **G-28** OL2: «His words SHALL be in a message of his later than the order. The withdrawal SHALL be reviewed like an answer,
  by the same deadline, by somebody who reads both messages, and until then it is open.» Scenario: a yes about another thing.
- **G-29** D5: «The installer SHALL write the record whenever a file that the reload covers changes, with the check that
  proves it; without a check it refuses. A second installation joins the one under observation: nobody is told until what is
  installed has passed.» Scenarios: installed without a check; two in a row.
- **G-30** D2: «A command that starts a skill and carries a text is an order, and its text is the arguments.» Scenario for it.
- **G-31** D3: how the name of the file is made, with an example, a type for each field (epoch seconds; command-line id, and the application's in another field) and one line that
  says which states close a row, `replaced` among them; task 4b passes it to the inventory.
- **G-34** OL6 and D5: «The hold is only for an owner that already loaded the last proven version. One that loaded nothing, or
  an earlier one, is told as always.» Scenarios: a supervisor that never read the skill; one that is two versions behind.

## Useful casuistics (documentation, not always new REQ)

- Repeated in other words, in another language and by voice; a complaint that contains a new order as well.
- Two orders in one message, one for this project and one for all.
- A supervision that changes hands while a check is late.

## Out of v1 (does not block APPLY)

- Work of the cloud and of other machines: declared in OL8 and in Limits.

## Verification (this document)

- **Verified:** every line cited was read in this worktree at 8f994ea5; `openspec validate order-ledger --strict` passes; the
  absences come from grep over the five changes.
- **Verified (second review):** the code named in the new rows, `lint`, `human_turns` and the installer; the text of the two
  siblings that read the file, in their own branches; `openspec validate order-ledger --strict` passes. No test was run.
- **Not verified (first review):** a real voice call or image order through the reader; how many messages a day would stay open; the content
  of the change that is not in this branch; no test was run.

## Pending count

| Metric | Count |
|--------|------:|
| FACT pending hydrate (`/mejora-tarea`): G-03, G-05, G-18, G-20, G-27 to G-31, G-34 | 10 |
| HYDRATED (spec OK; `/aplica-tarea` only) | 21 |
| Non-blocking (INFERENCE / REJECTED / ALREADY / UNKNOWN) | 4 |

Gaps pending (mejora + apply): 10
