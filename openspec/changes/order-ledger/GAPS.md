# GAPS — order-ledger (honest multiagent review)

> **Date:** 2026-12-30
> **Mode:** A
> **Real status:** gaps verified → pending, nothing hydrated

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

## Consolidated matrix

Legend: **FACT** (pending) | **HYDRATED** | **ALREADY** | **INFERENCE** | **REJECTED** | **UNKNOWN**

| ID | Sev | Gap | Evidence (FACT) | Status | Req |
|----|-----|-----|-----------------|--------|-----|
| G-01 | must | Holding the digest does not hold the announcement. The reload is announced by file time before any digest is compared. A supervisor that already loaded the installed text (a restart, a relay) keeps a digest that is not the last proven one, so it would be told again without end | `<lib>/lint.py:331-332` returns before the digest at 333-342; `<lib>/lock.py:379-380` stores the digest of what is installed; design D5 (32-33) and F2 (8-9) | FACT | (proposed REQ-OL6-01) |
| G-02 | must | The digest also covers the global rules and the machine's configuration, which come from no commit of the toolkit. «Nobody recorded a test» would hold those for ever, and an order that changes a rule would never be announced | `<lib>/lint.py:38` and 71, `<lib>/reloaddigest.py:12`, `global/config/supervision.json:104-106`; spec 127-130; the install record keeps a version, not a commit (`scripts/toolkit/apply.py`, `manifest = {...}`) | FACT | (proposed REQ-OL6-02) |
| G-03 | must | OL6 holds only the notice. Hooks and scripts act in every project from the installation, and OL11 limits only the controls of these five changes. For any later change «proven here first» is met by not announcing it | spec 109-111 against 186-189; design D8 (43-44), Limits 57-58 | FACT | (proposed REQ-OL11-01) |
| G-04 | must | An order given by answering a dialog, or with an image and no text, is in no requirement, and the reader the design relies on excludes both | spec 6 lists typed, spoken and mid-turn; `<lib>/human_turns.py:250` leaves out the answers to dialogs, 96-103 returns only text; no «dialog» in the five changes (grep) | FACT | (proposed REQ-OL1-01) |
| G-05 | must | Nothing carries a standing order to other projects or to new sessions. The ledger is one file per main checkout and the voters see only the orders of the project, so the same order repeated in another project is not recognised as a failure. No order says whether it is for once or for always, nor its reach | design D3 (20), D7 (36-38); RV9 («the open orders of the project»); spec 151-168 | FACT | (proposed REQ-OL14) |
| G-06 | must | Nobody decides that an order replaces another. OL10 is in the passive, D7 and RV9 ask only about repetition, and the format has no «replaced» state nor a field for it | spec 171-173; design 27 (states), 36-38; RV9 268-269 | FACT | (proposed REQ-OL10-01) |
| G-07 | must | OL5 and OL1 require the watcher to raise late work; the Limits say that in every wait that is not the guard it will not, and leave the change to another piece of work. A supervisor that is working never gets it | spec 30-33 and 90-91 against design 62-63; `<lib>/watch.py:687` polls only `if args.guard` | FACT | (proposed REQ-OL5-01) |
| G-08 | must | What enters through `backlog_state` and cannot be parked also refuses the guard and keeps blocking the turn. An open order that waits for the owner, or a check that needs days of use, leaves the supervisor with no legal state | `<lib>/backlog.py:386-397` (guard refused while there is work), 491 `guard_block`, 431 `idle_block`; spec 91; design D6 (34) | FACT | (proposed REQ-OL5-02) |
| G-09 | must | OL4 refuses the release over a pending check with no way out. IA8 allows a forced one that keeps the reason, and the command already has one. The two siblings contradict each other, and an order of the owner to release could not be obeyed | spec 76 and 79-82; `independent-acceptance` spec 300-303; `<lib>/lock.py:606-621` | FACT | (proposed REQ-OL4-01) |
| G-10 | must | One word answers for a whole session. With one order accepted and another open, «finished» said about the open one can be answered «accepted» | design D4 (31); spec 50-52 and 54-57, whose scenario has only one order | FACT | (proposed REQ-OL3-01) |
| G-11 | must | The part of OL3 that counts the fault belongs to a change that is not in this branch. Here it has no task, no order of integration and no test, so OL3 can be ticked with nothing that finds the false «done» | spec 51-52; `grep -rl quiet-automatic openspec` gives only this proposal and spec; no folder of that name in `openspec/changes`; tasks 3-12 | FACT | (proposed REQ-OL3-02) |
| G-12 | must | Nothing says who runs the filling, when, or what happens when a transcript is over the reading budget, unreadable or gone, or when the filling stops. A ledger that stopped yesterday shows no open orders, and that looks like success | spec 6-7; design D1 (15); `<lib>/ask_gate.py:56` (1.2 s) and `<lib>/human_turns.py:252-257` raise past the budget; tasks 7-8 | FACT | (proposed REQ-OL1-02) |
| G-13 | should | A fork carries the messages of its parent: the same message would be two orders, or a false repetition | `<lib>/work_gate.py:311-315`; the format keys by session and message (design 26), with no rule for a copy; no «fork» in this change (grep) | FACT | (proposed REQ-OL1-03) |
| G-14 | should | Closing as «answered» is done by the author, several at once, and is reviewed by «the next outside checker». If none comes there is no limit of time and nobody is told: the cheapest way round the ledger | spec 9 and 25-28; design D2 (16-18) | FACT | (proposed REQ-OL1-04) |
| G-15 | should | «The configured time» has no default and no maximum in five requirements, so it can be set where nothing is ever late | spec 31, 75, 133, 211; OL13 «deadline» 232; none in design | FACT | (proposed REQ-OL1-05) |
| G-16 | should | Nobody is named to split an order into clauses before the acceptance. `clauses.total` and `clauses.open` have no source, and OL2 cannot name what is left | spec 36-42; design 28 and 64 | FACT | (proposed REQ-OL2-01) |
| G-17 | should | The format lacks what the requirements show: times given, who closed it, why and whether it was reviewed, replaced by, deadline, when it was told, owner of the review; it does not say whether they are in the private file | design 22-29 against spec 28, 74-75, 143-144, 152, 171, 232 | FACT | (proposed REQ-OL3-03) |
| G-18 | should | One file and one `supervisor` per main checkout, while locks and pending work are divided by subproject: two supervisors would share or steal orders | design 20 and 25; `<lib>/backlog.py:260-277` | FACT | (proposed REQ-OL1-06) |
| G-19 | should | Any file of the checkout resets the clock of an order, also a file of another order in the same checkout, or the same edit made and undone. A legitimate wait (a cloud run, a third party) has no treatment and alarms | design D9 (39-40); spec 211-213 | FACT | (proposed REQ-OL12-01) |
| G-20 | should | OL11 does not say what an absent list means in a new installation, nor whether the changes are proven one by one or together. An unreadable list leaves the controls off, while IA8 asks to refuse when a check fails. No task names the list | spec 186-189; design D8; `independent-acceptance` spec 247-248; tasks 7-9 | FACT | (proposed REQ-OL11-02) |
| G-21 | should | OL13 has no design decision: not how far back the list goes, nor its deadline, nor what happens to an earlier order that is found not met | spec 230-238; design has no decision for it; tasks 10-11 | FACT | (proposed REQ-OL13-01) |
| G-22 | should | A private store written by several processes at once (watcher, commands, sessions) is a common piece with no recorded search, and the design says nothing of locks or partial writes | design Reuse 48-52; D3 (19-20) | FACT | (proposed REQ-OL1-07) |
| G-23 | should | VERIFY has cases that no scenario asks for (OL12 «paused», OL9 «the session denies it» and «in another session», OL10 «he goes back to the first», OL13 «reviewed by its author»), which the sibling TS8 forbids | VERIFY 13-16 against spec 151-243 | FACT | (proposed REQ-OL9-01) |
| G-24 | should | OL9 says only what happens when the repeated order was accepted. Repeating one that is still open, under observation, answered or withdrawn has no scenario | spec 152-159 | FACT | (proposed REQ-OL9-02) |
| G-25 | low | «Said again» may be a reminder in the same hour, before anybody could do it. Whether that counts as a failure is not said | spec 152 | INFERENCE | — |
| G-26 | low | The shape of a voice call may change with the application; one fixture will not show it | design F1 (5-7) | UNKNOWN | — |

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

## Useful casuistics (documentation, not always new REQ)

- Repeated in other words, in another language and by voice; a complaint that contains a new order as well.
- Two orders in one message, one for this project and one for all.
- A supervision that changes hands while a check is late.

## Out of v1 (does not block APPLY)

- Work of the cloud and of other machines: declared in OL8 and in Limits.

## Verification (this document)

- **Verified:** every line cited was read in this worktree at 8f994ea5; `openspec validate order-ledger --strict` passes; the
  absences come from grep over the five changes.
- **Not verified:** a real voice call or image order through the reader; how many messages a day would stay open; the content
  of the change that is not in this branch; no test was run.

## Pending count

| Metric | Count |
|--------|------:|
| FACT pending hydrate (`/mejora-tarea`) | 24 |
| HYDRATED (spec OK; `/aplica-tarea` only) | 0 |
| Non-blocking (INFERENCE / REJECTED / ALREADY / UNKNOWN) | 2 |

Gaps pending (mejora + apply): 24
