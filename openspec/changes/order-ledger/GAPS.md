# GAPS — order-ledger (honest multiagent review)

> **Date:** 2026-12-30
> **Mode:** A
> **Real status:** reviewed seven times, coded, refuted and rejected; amended five times; the fifth amendment, that answers the «Twelfth review», has no independent review yet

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
- **Result:** 20 of the 24 findings are closed by the text, and one that was an inference. Four are not: each says what is
  missing. Six new ones, most of them in what was added: the cut, the withdrawal, the record of an installation.
- **Against the orders:** nothing of them is left without a requirement here or a sibling that has it. Where it falls short is
  in how little satisfies OL2 and OL14.

## Third review

- **Date:** 2026-12-30, on what changed between f5b1f3af and 76a51ebf, by the agent of the second review. It wrote its cases
  for the order of the requests before it opened OL15 to OL20. The code is that of `origin/main` at d78daaa5.
- **Findings that were open:** nine of ten are closed. G-03 is not.
- **G-07, G-08 and G-12,** that rested on the inventory: G-08 holds in the code; G-07 and G-12 are open again.
- **OL15 to OL20:** the eight rules are there. Nine new findings: with the text as it is, a list can be right and his order not
  followed (G-36 to G-39, G-42, G-43), or the program cannot do what the rule says (G-40, G-41, G-44).

## Fourth review

- **Date:** 2026-12-30, only on the 12 findings that were open and on what changed between 76a51ebf and b4f51f2f, by the same
  agent. The code is that of `origin/main` at d78daaa5.
- **The 12:** eleven are closed. G-41 is half closed: a piece that has begun does not stop.
- **The four inferences with text (G-45 to G-48):** closed.
- **New:** six that block (G-49 to G-54) and one that does not (G-55). They come from the answers themselves: names that a
  gate cannot read where it runs, a link and an identity that the list needs and nobody writes, and messages that are not read.

## Fifth review

- **Date:** 2026-12-30, only on the 7 findings that were open and what their text touches, between b4f51f2f and e5fce72c, by the
  same agent. The code is that of `origin/main` at d78daaa5.
- **The 7, and G-55:** closed.
- **New:** one that blocks (G-56), from the new definition of «the first», and one that does not (G-57). A finding blocks when,
  with the text as written, his order can go unfollowed, a gate of today breaks, or two parts cannot both be built.

## Sixth review

- **Date:** 2026-12-30, only on G-56, G-57 and what their text touches, between 711fe6b6 and 269dc61e, by the same agent and
  with the rule of the fifth review for what blocks.
- **G-56 and G-57:** closed.
- **New:** two that block, both in the paragraph of D3 that says when a result is ready: a check that is only late (G-58, which
  comes from the closing text of the fifth review) and an order with nothing to build (G-59).

## Seventh review

- **Date:** 2026-12-30, only on G-58 and G-59 and what their text touches, between ec9f657f and b347a2ad, by the same agent and
  with the same rule for what blocks.
- **G-58 and G-59:** closed. The new lines agree with OL1, OL4, OL5, OL7, D6, D23 and IA14. Nothing new.
- **What zero means:** the text can be built as written. Nothing is built nor tested, and task 3d and tasks 4c to 4f depend on
  other changes and other owners.

## Eighth review: two refuters and a judge, on the code

- **Date:** 2026-12-30, on ab4ca138. Two agents attacked the code (24 faults with their probes, and three more inside what
  held), and a judge compared it with the text: 15 of 20 requirements and 53 of 141 scenarios not met.
- **How it was classified:** by the author of this amendment, that wrote none of the code. Each probe was run again in
  throwaway state and gave what its author said; each NOT of the judge was looked for in the code. **S:** the text is wrong
  or silent. **C:** the text is right, and the code or a test is not. **W:** waits for another change. **X:** not a fault.

| Class | Count | Findings |
|-------|------:|----------|
| S | 32 | R1.1 to R1.13; R1.h; R2.1 to R2.10; R2.h; J1.4, J11.6, J20.1; A.1 to A.4 |
| C | 45 | R2.11; R2.h1; J1.9, 2.5, 5.7, 9.2, 10.1, 10.2, 11.2, 11.5, 13.1, 13.2, 14.2, 15.6, 15.12, 16.12, 17.6, 17.7, 18.3, 18.4, 18.10, 18.14, 18.18, 19.1, 19.4, 19.5, 20.3; without a test J1.8, 2.7, 6.6, 6.7, 12.3, 15.5, 16.5, 16.11, 18.5, 18.9, 18.12, 18.15, 19.3; the reach that nobody gave (OL14); the ticks 2e, 2f, 2g, 3b |
| W | 12 | J1.5, 5.1, 5.2, 5.5, 7.1, 15.11, 18.17, 18.2 (task 4d); 3.1 (4c); 4.1, 20.2 (4g); 12.1 (3d) |
| X | 2 | X.1 and X.2, below |

- **What the names mean.** `R1.n` and `R2.n`: the fault n of each refuter. `R1.h`: a second answer for a message that has its
  place is dropped and said to be good. `R2.h`: a push, a deployment and a `git reset --hard` go through a stop. `R2.h1`: the
  commit that ends a merge does not. `Jn.m`: the scenario m of the requirement n, in the order the text had then. `A.1`: the
  list after a compaction, found while amending. `A.2`: what waits for him. `A.3`: no project that proves. `A.4`: a phrase of
  any earlier message.
- **The waits are acceptable only with OL24.** Today the reference of the supervised sessions says that a verdict is recorded
  by who accepts, and nobody can; and the listing does not say that no wait raises what is late. That claims more than is
  true, so task 16 goes in with this change.
- **X.1** A call whose data is no JSON, or whose input is a text, passes the gate. The host checks the input of each tool
  against its schema before a hook sees it, so no session can send that. What a session can cause, an error inside the gate,
  is in OL23.
- **X.2** A file that refuses passes when its contract says `refuses: unchanged` with its digest. That is D16 as decided: a
  program cannot know if it is true, the acceptor of that change is asked, and it is written in the limits.

## Consolidated matrix

Legend: **FACT** (pending) | **HYDRATED** | **ALREADY** | **INFERENCE** | **REJECTED** | **UNKNOWN**

| ID | Sev | Gap | Evidence (FACT) | Status | Req |
|----|-----|-----|-----------------|--------|-----|
| G-01 | must | Holding the digest does not hold the announcement. The reload is announced by file time before any digest is compared. A supervisor that already loaded the installed text (a restart, a relay) keeps a digest that is not the last proven one, so it would be told again without end | `<lib>/lint.py:331-332` returns before the digest at 333-342; `<lib>/lock.py:379-380` stores the digest of what is installed; design D5 (32-33) and F2 (8-9) | HYDRATED: OL6 (by time and by digest; «It loaded the new text by itself»), D5 | (proposed REQ-OL6-01) |
| G-02 | must | The digest also covers the global rules and the machine's configuration, which come from no commit of the toolkit. «Nobody recorded a test» would hold those for ever, and an order that changes a rule would never be announced | `<lib>/lint.py:38` and 71, `<lib>/reloaddigest.py:12`, `global/config/supervision.json:104-106`; spec 127-130; the install record keeps a version, not a commit (`scripts/toolkit/apply.py`, `manifest = {...}`) | HYDRATED: OL6 (last sentence; «A rule of the machine changes meanwhile»), D5. Who writes that record is G-29 | (proposed REQ-OL6-02) |
| G-03 | must | OL6 holds only the notice. Hooks and scripts act in every project from the installation, and OL11 limits only the controls of these five changes. For any later change «proven here first» is met by not announcing it | spec 109-111 against 186-189; design D8 (43-44), Limits 57-58 | HYDRATED: D16 (`refusal(control, text)`), OL11 «A new refusal inside an old piece», task 3c. What it left open is G-50 and G-51 | (proposed REQ-OL11-01) |
| G-04 | must | An order given by answering a dialog, or with an image and no text, is in no requirement, and the reader the design relies on excludes both | spec 6 lists typed, spoken and mid-turn; `<lib>/human_turns.py:250` leaves out the answers to dialogs, 96-103 returns only text; no «dialog» in the five changes (grep) | HYDRATED: OL1 («Answered in a dialog», «Only an image»), D15 | (proposed REQ-OL1-01) |
| G-05 | must | Nothing carries a standing order to other projects or to new sessions. The ledger is one file per main checkout and the voters see only the orders of the project, so the same order repeated in another project is not recognised as a failure. No order says whether it is for once or for always, nor its reach | design D3 (20), D7 (36-38); RV9 («the open orders of the project»); spec 151-168 | HYDRATED: OL14, D25, D3 (`reach`, `covers`, `carried_by`), «A year later». What is left is G-48 | (proposed REQ-OL14) |
| G-06 | must | Nobody decides that an order replaces another. OL10 is in the passive, D7 and RV9 ask only about repetition, and the format has no «replaced» state nor a field for it | spec 171-173; design 27 (states), 36-38; RV9 268-269 | HYDRATED: OL10 (voters, or the acceptor), D3 (`replaced`, `replaced_by`); the voting change has the line in its design | (proposed REQ-OL10-01) |
| G-07 | must | OL5 and OL1 require the watcher to raise late work; the Limits say that in every wait that is not the guard it will not, and leave the change to another piece of work. A supervisor that is working never gets it | spec 30-33 and 90-91 against design 62-63; `<lib>/watch.py:687` polls only `if args.guard` | HYDRATED: D6 (`ORDER_LATE` in `GUARD_EVENTS`), OL5 «A supervisor with nothing else to do», task 4d, VERIFY with a real `wait --guard` | (proposed REQ-OL5-01) |
| G-08 | must | What enters through `backlog_state` and cannot be parked also refuses the guard and keeps blocking the turn. An open order that waits for the owner, or a check that needs days of use, leaves the supervisor with no legal state | `<lib>/backlog.py:386-397` (guard refused while there is work), 491 `guard_block`, 431 `idle_block`; spec 91; design D6 (34) | HYDRATED: OL5 («A supervisor with nothing else to do»), D6. Checked in the code: `guard_refusal` reads only `backlog_state` and the register, and the signal enters by neither | (proposed REQ-OL5-02) |
| G-09 | must | OL4 refuses the release over a pending check with no way out. IA8 allows a forced one that keeps the reason, and the command already has one. The two siblings contradict each other, and an order of the owner to release could not be obeyed | spec 76 and 79-82; `independent-acceptance` spec 300-303; `<lib>/lock.py:606-621` | HYDRATED: OL4 (forced, with the reason; the check goes to the next supervision) | (proposed REQ-OL4-01) |
| G-10 | must | One word answers for a whole session. With one order accepted and another open, «finished» said about the open one can be answered «accepted» | design D4 (31); spec 50-52 and 54-57, whose scenario has only one order | HYDRATED: OL3 («One accepted and another open»), D4 | (proposed REQ-OL3-01) |
| G-11 | must | The part of OL3 that counts the fault belongs to a change that is not in this branch. Here it has no task, no order of integration and no test, so OL3 can be ticked with nothing that finds the false «done» | spec 51-52; `grep -rl quiet-automatic openspec` gives only this proposal and spec; no folder of that name in `openspec/changes`; tasks 3-12 | HYDRATED: Limits and task 4c: OL3 is not ticked until that reader works on the same file | (proposed REQ-OL3-02) |
| G-12 | must | Nothing says who runs the filling, when, or what happens when a transcript is over the reading budget, unreadable or gone, or when the filling stops. A ledger that stopped yesterday shows no open orders, and that looks like success | spec 6-7; design D1 (15); `<lib>/ask_gate.py:56` (1.2 s) and `<lib>/human_turns.py:252-257` raise past the budget; tasks 7-8 | HYDRATED: D11 (the gate fills the scope of the supervisor; old only when something changed), OL1 «A turn of two hours» | (proposed REQ-OL1-02) |
| G-13 | should | A fork carries the messages of its parent: the same message would be two orders, or a false repetition | `<lib>/work_gate.py:311-315`; the format keys by session and message (design 26), with no rule for a copy; no «fork» in this change (grep) | HYDRATED: OL1 («A copy of a conversation»), D13 | (proposed REQ-OL1-03) |
| G-14 | should | Closing as «answered» is done by the author, several at once, and is reviewed by «the next outside checker». If none comes there is no limit of time and nobody is told: the cheapest way round the ledger | spec 9 and 25-28; design D2 (16-18) | HYDRATED: OL1 («Nobody reviews an answer»), D12 (24 h, at most 72) | (proposed REQ-OL1-04) |
| G-15 | should | «The configured time» has no default and no maximum in five requirements, so it can be set where nothing is ever late | spec 31, 75, 133, 211; OL13 «deadline» 232; none in design | HYDRATED: D12, with defaults and maxima | (proposed REQ-OL1-05) |
| G-16 | should | Nobody is named to split an order into clauses before the acceptance. `clauses.total` and `clauses.open` have no source, and OL2 cannot name what is left | spec 36-42; design 28 and 64 | HYDRATED: OL2 (who cuts; «Not cut yet»), D15. How finely is G-27 | (proposed REQ-OL2-01) |
| G-17 | should | The format lacks what the requirements show: times given, who closed it, why and whether it was reviewed, replaced by, deadline, when it was told, owner of the review; it does not say whether they are in the private file | design 22-29 against spec 28, 74-75, 143-144, 152, 171, 232 | HYDRATED: D3, both files. The fields of OL14 are in G-05 | (proposed REQ-OL3-03) |
| G-18 | should | One file and one `supervisor` per main checkout, while locks and pending work are divided by subproject: two supervisors would share or steal orders | design 20 and 25; `<lib>/backlog.py:260-277` | HYDRATED: D3 (`supervisors`, one for each live lock) | (proposed REQ-OL1-06) |
| G-19 | should | Any file of the checkout resets the clock of an order, also a file of another order in the same checkout, or the same edit made and undone. A legitimate wait (a cloud run, a third party) has no treatment and alarms | design D9 (39-40); spec 211-213 | HYDRATED: OL12 (what is a fact; «Work of another order in the same checkout»; the wait) | (proposed REQ-OL12-01) |
| G-20 | should | OL11 does not say what an absent list means in a new installation, nor whether the changes are proven one by one or together. An unreadable list leaves the controls off, while IA8 asks to refuse when a check fails. No task names the list | spec 186-189; design D8; `independent-acceptance` spec 247-248; tasks 7-9 | HYDRATED: OL11 («Proven», «No list…»), D8, D14 (`controls.json`) | (proposed REQ-OL11-02) |
| G-21 | should | OL13 has no design decision: not how far back the list goes, nor its deadline, nor what happens to an earlier order that is found not met | spec 230-238; design has no decision for it; tasks 10-11 | HYDRATED: OL13 («One was never met»), D12, task 6 | (proposed REQ-OL13-01) |
| G-22 | should | A private store written by several processes at once (watcher, commands, sessions) is a common piece with no recorded search, and the design says nothing of locks or partial writes | design Reuse 48-52; D3 (19-20) | HYDRATED: Reuse row and OL1 («Two programs write at once») | (proposed REQ-OL1-07) |
| G-23 | should | VERIFY has cases that no scenario asks for (OL12 «paused», OL9 «the session denies it» and «in another session», OL10 «he goes back to the first», OL13 «reviewed by its author»), which the sibling TS8 forbids | VERIFY 13-16 against spec 151-243 | HYDRATED: each case of VERIFY has now its scenario or its sentence | (proposed REQ-OL9-01) |
| G-24 | should | OL9 says only what happens when the repeated order was accepted. Repeating one that is still open, under observation, answered or withdrawn has no scenario | spec 152-159 | HYDRATED: OL9 («Said again before it was accepted») | (proposed REQ-OL9-02) |
| G-25 | low | «Said again» may be a reminder in the same hour, before anybody could do it. Whether that counts as a failure is not said | spec 152 | HYDRATED: OL9: within the hour it is a reminder | — |
| G-26 | low | The shape of a voice call may change with the application; one fixture will not show it | design F1 (5-7) | UNKNOWN | — |
| G-27 | must | A cut with one stretch, the whole message marked `asks`, covers every word and is accepted. The order has then one clause, one requirement answers it and one line accepts it: half an order can be closed again. Context that asks can be turned into a clause; a clause that holds two things cannot be divided by anybody | OL2, second and third sentences and «An order marked as context»; D15 (the refusal is only «while a word is in none»); Limits, last entry, names context only | HYDRATED: OL2 («The whole message as one clause»: a verdict without «one thing» for each clause is refused) | OL2 |
| G-28 | must | Withdrawing is the cheapest way out. The session that does the work quotes him and the clause is closed: nothing asks that the words exist, that they are later than the order, or that they speak of that clause, and nobody reviews it. An order closed as answered is reviewed; one withdrawn is not, and the inventory closes its row | OL2 «He takes a clause back»; D3 (`withdrawn`, private file); OL1 «An order closed as a question» as the contrast | HYDRATED: OL2 («Words that do not take it back», «A yes about another thing»), D12 | OL2 |
| G-29 | must | Nobody writes the record that OL6 depends on. D5 asks it first, and without one the comparison is that of always: an installation made without that step is announced to all at once, as today. Nor is it said what a second installation does while the first is under observation, nor which check closes the record | D5; task 4; `scripts/toolkit/apply.py` writes a manifest with files and time and nothing of a test; `<lib>/lint.py` `skill_newer` | HYDRATED: OL6 («Installed without a check», «Two in a row», «Back to what was proven»), D5 (`observing.json`) | OL6 |
| G-30 | should | A command of the application is discarded without guessing, and a flow step typed as a command, with the order as its arguments, has the same shape in the transcript. Such an order would not be in the ledger | D2; `<lib>/transcripts.py` `_command_names` (both shapes begin with the same tags); OL1 has no scenario | HYDRATED: OL1 («A flow step with the order behind it»), F5 | OL1 |
| G-31 | should | The interface leaves three things to guess, and two other changes read it: the unit of every time (one reader expects epoch seconds) the digest in the name of the file (which one, how long, of which form of the path), and which identifier `session` and `held_by` carry, that of the command line or that of the application. `replaced` is new, and the inventory closes a row only when it is accepted, answered or withdrawn, so a replaced order would alarm for ever | D3; design D10 of `quiet-automatic-turns`; `supervision-inventory`, «What is owed has the clock of its facts» | HYDRATED: D3 (name of the file, whose example was computed and is right; seconds; ids; which rows are closed) | OL3 |
| G-32 | low | One transcript that can never be read makes the answer «unknown» for the whole project and for good; the file says how many, not of which session | OL1 «The filling stops»; D3 `unread` | INFERENCE | — |
| G-33 | low | The proposal still names `backlog.py` as affected, and D6 says that it is not used | proposal, Impact; D6 | HYDRATED: proposal, Impact | — |
| G-34 | must | The hold covers too much. D5 answers «nothing new» for another project before anything is compared, so a supervisor there that never loaded the skill, or that still owed an earlier proven version, is not told either while the observation lasts | D5; `<lib>/lint.py` `skill_newer` (without a load on record it is always told today); OL6 has scenarios only for who had loaded it | HYDRATED: OL6 («It never loaded it, or is two versions behind»), D5 | OL6 |
| G-35 | low | A wait written on a piece has no maximum in D12, and it moves the moment of the alarm | OL12; D12 | HYDRATED: OL12 («no later than the longest one allowed»), D12 (72 h) | — |
| G-36 | must | Until the reader answers, the control pushes the wrong way. The program puts each new request last, and the list goes to the session with that message; so a request to do something first arrives as the last one, and OL18 asks to answer the older one. The hold of rule 2 does not exist yet either. Nothing makes the session launch the reader before it answers or changes the product: without one, the only cost is a signal in a later wait | D17 (design:147-149); D22 (179-184); OL15 «Nobody reads it» says «never shown as sure» only after two readers; spec:607-611 | HYDRATED: OL18 «Not read yet», D19, D22. The messages that are never read are G-52 | OL15, OL18 |
| G-37 | must | The supervising session, that gets most of his messages, is outside the gate the design rests on. The list, the filling, the question at the end of the turn and the hold of rule 2 would not act there | D11, D19, D22; `<lib>/work_gate.py` 361 (`_message`) and 538 (`_at_stop`) return when `session.outside`; `<lib>/work_role.py` 215 (an owner is outside) and 249 (`concerns`, asked by `_judge_change`); `<lib>/hook.py` 142-175 calls `at_stop` only when the session is no owner | HYDRATED: D22 (`orders_gate`, before the roles; one line in `hook.py`), OL18 «He speaks to the supervisor», task 4d | OL15, OL18 |
| G-38 | must | The first request never leaves its place in time. It is open until another agent accepts it, up to seven days under observation or one day as an answer not reviewed. All that time it is the first: a session that already gave him its answer is told to answer it again, and each later result counts as something that went before. Its session cannot be archived without forcing either | D3 (`place` is null only when closed, design:43 and 61-63); OL1, OL4; OL18, first two sentences; `ready` is only a result not told yet; the only way past is a recorded wait | HYDRATED: D3 (`waits_for`, `told_at`), D23, OL18 «Answered, and waiting for its acceptance». Who may write it is G-54 | OL18 |
| G-39 | must | The place belongs to the message, and he orders the parts of one. A message with three things, each with its turn, is one row with one place, so nothing knows that its third part was answered first. Rule 1 (two on top), and a complaint that also asks for something new, need two places for one message. The cut that would give the parts is made by another reader, later | D3 (one `id`, `message` and `place`, design:38 and 43; clauses are only counted); D15 against D17; OL15 «First one thing and then another», OL16 «The complaint also asks for something new» | HYDRATED: D3 (`requests[]`), D15, D17, OL15 «Three things in one message». How one is named is G-53 | OL15, OL16 |
| G-40 | must | Rule 6 cannot be recorded. A request that is already closed is not in what the reader gets, and naming it adds one to the open list, which the program refuses. Nor is it said what becomes of the message itself when it only complains, asks, stops or lowers: OL1 makes it an open order, and no state says that it belongs to another | spec:473 («leaves out, adds or repeats an open request») and D19 («a permutation of the open requests») against OL16 «It is still not right» and D20; D17 (the reader gets the open list); D3, states | HYDRATED: OL15, D3 (`joined`, `part_of`), D17, D19, D20 | OL15, OL16 |
| G-41 | must | Nothing says when the hold of «before anything else» ends, nor who ends it. One line from the session that says that it answered would do. «Stop everything» has no field, no way to be lifted and nothing that applies it | OL15 «Before anything else» («until he has its answer»); D3 `holds`; D18, D19 (`may_begin`); OL16 «Stop everything» | HYDRATED: OL15 «The hold ends», D23; D19 (every change is asked while `stopped` is set), OL16 «Stop everything, with a piece half made» | OL15, OL16 |
| G-42 | must | What begins first is asked by no requirement. The design says that the order is also what begins, and only rule 2 holds something. The later requests can be done one after another with the first untouched, if nothing is told: the first signal is that of an order nobody took, an hour later | design:161 against OL18 (only what is told, and closing) and OL15 (only the hold) | HYDRATED: OL18 «Three small ones, and the first untouched», D19 (named and counted; why it does not refuse is said there). What it rests on is G-49 | OL18 |
| G-43 | should | The check before answering believes the session. It says that it answers the first and tells the fourth; nothing regular reads the text, and `passed_over` counts only what the session admits. The thirty days of real use rest on that count. Limits says it, and leaves it to one call read by a judge | D22; Limits (design:229-230); VERIFY, Real use; OL18 asks that the text answers the first one, not that it is said | HYDRATED: OL18 «It says that it answers the first, and tells another», D17, D23 | OL18 |
| G-44 | should | Two rules for the same thing. OL10 lets the voters replace an earlier order that the new one contradicts, without words that say so; OL16 says that a new message replaces nothing unless his words say so. With both, one of the two controls breaks a requirement | spec:328-333 against spec:522; D17, rule 4 | HYDRATED: OL10 «Both can be true», OL16, D20 | OL10, OL16 |
| G-45 | low | The line can appear when it should not, and be missing when it is needed. `order_changed_at` is «last time the order changed», which finishing the first also does; and with two readings, when the chosen one leaves the request last, there is no line and he does not learn which was taken | D3, D24; OL19 «Added at the end, or finished»; OL15 «Two readings» | HYDRATED: D3 (`moved_at`), D24, OL19 «Two readings, and it stays last» | OL19 |
| G-46 | low | OL20 forbids a meaning and looks for a sentence. The same instruction in other words passes; the skill and the rule already say it in two ways, and both have to be in the configuration | D26; OL20 | HYDRATED: D26, OL20 «The same in other words» | OL20 |
| G-47 | low | It is not said whether talk that was not delivered can take a request back or stop everything. D19 takes a phrase of the talk for a place; OL2 asks for «later words of his»; OL17 speaks only of permission | OL2, OL17; D19, D21 | HYDRATED: D21, OL17 «Leave that, said in the talk» | OL17 |
| G-48 | low | A standing order has no default for «this project or all» when his words do not say it. And the voting change still describes a list of the project only, with no task here or there to make it ask for `orders list --for-vote` | OL14; D25; `feature-or-fix-by-vote`, RV9 and D14 | HYDRATED: OL14 (this project when his words do not say it), D25, task 4f | OL14 |
| G-49 | must | Nothing says which request a piece belongs to. The hold and the count of what begins first both need it, no text says who writes it nor when, and a piece without it is judged as if it were the first request. So the session that does not say it is never named, never counted, and passes a hold | design:191; no command, field or task writes it, here or in the four siblings; `<lib>/work_role.py:376` already has a field `order` on that record, and it is a moment, not a request | HYDRATED: D19 (`request` in the record of the piece, who writes it, and what happens without it), OL15 «A piece that does not say what it is for», task 3d. For the supervisor it needs the record by checkout of `steps-whoever-launches` (SW2, its D1 to D3): today `role` refuses the owner of a lock | OL15, OL18 |
| G-50 | must | The gates let through only a name declared in the contracts, and the contracts are not on the machine. The text does not say from where a gate reads the names, nor what it does when it cannot. As written, with no list every name is undeclared and holds nobody: the refusals that exist today stop acting, in every project | design:144-149; `scripts/toolkit/contracts.py:49` reads them from the repository; no folder of contracts is installed under `~/.claude` | HYDRATED: D16 (`declared-controls.json`, the one before, and every named refusal acts when neither can be read), OL11 «The declared names cannot be read» | OL11 |
| G-51 | must | A new file that refuses by itself is seen by nobody. The search by form was taken out of D16; the exits cover the files that use them, and the list covers the files known today. A new hook that prints its own refusal is in neither, so it can be installed everywhere without a word, which is what G-03 was about | design:144-153; spec:394-397 («is refused and names the control»); 27 files of `global` print a refusal by hand today | HYDRATED: D16 (search by form in every file of `global`), OL11 «A new file that refuses by itself», task 3c | OL11 |
| G-52 | must | A short message is not read when nothing is open, and a complaint is usually short. A few words that say that it is still wrong, about something already accepted, become a new last request; the accepted one stays closed and nobody counts the repetition | design:160-161 against OL16 «It is still not right» (spec:556-559, «also when it was accepted») and OL10. Nor is it said that such a message does not count as «not read» for `may_begin` (188) | HYDRATED: D17, OL16 «Three words» | OL16, OL10 |
| G-53 | should | A request has no name. The list has one row for each clause, and the commands, the closed ones that the reader opens and `placed_message` go by the id of the order. With three things in one message a session cannot say that it answers the third; opening one accepted part opens all three or none; and dividing a clause changes the numbers of the next ones | D3 (design:44, `order` and `clause`), design:212 (`answering <id>`), 162-163, D15 («can only be divided more») against OL15 «Three things in one message» (spec:506-509) | HYDRATED: D3 (`requests[].id`), OL15 «Three things in one message», OL16 «One part of three» | OL15, OL2 |
| G-54 | should | Two answers to «does the first still need an answer». D3 looks only at `waits_for`, that is set when the session asks for the acceptance or closes it as answered: with nothing told to him, the next one goes first and nothing is counted. D23 looks at `told_at`, that is written only when a reader reads the last text before his next message: if he writes nothing for hours, or got three texts, the answers before the last are never read | design:46-47 against 211-216 and 162; OL18 «A reader, not the session, SHALL say whether the text answered» | HYDRATED: D3 («The first», `said_at`, `told_at`), D17, D23, OL18 «Its acceptance was asked for, and he knows nothing» and «Three results while he is away». What the new definition leaves out is G-56 | OL18 |
| G-55 | low | Three loose ends. The list must keep a result as ready, and that field was taken out. A message that complains and also asks for something new has one state, `joined` or `open`, for its two parts. And the end of the turn of a supervisor gives one block for some twenty reasons: the place of this one is not said, so another can take its turn | spec:663-666 against D3; OL16 «The complaint also asks for something new», D20; `<lib>/hook.py`, `first_block` | HYDRATED: D3 (`ready_at`, a message with two parts), D22 (joined with `with_reason`) | OL16, OL18 |
| G-56 | should | A request that needs work can stop being the first. D3 calls first the one with neither `said_at` nor `told_at`, and only a reader that says no empties them. So when he already has a result and the acceptor, or the check of real use, finds it not met, the request is open, needs work, and is passed over: the next ones begin and are told with nothing counted, and its session can be closed. The same with a text that only says how the work goes, given as its answer: the word of the session takes it out of the first place until he writes | design:56 and 47 against OL18 («the first that needs work or an answer»), OL5 «Seen in use at last» (spec:208), D23 (closing refuses only «a request without an answer») | HYDRATED: D3 (`said_at` only with a `ready_at`; what empties the three), D23 (`--progress`), OL18 «He had it, and it was not met» and «How the work goes, given as the answer». The part about a late check is G-58 | OL18, OL5 |
| G-57 | low | Four edges. A session that named its request and goes on to another without saying it is not asked again. A question already answered has no fact of work, so D19 may count it as not begun. A file that uses `refusal` and also prints one by hand is not found by the search. «Every text he got» does not say whether those of other sessions are in it | D19; D3 (`begun_at`); D16 («does not use `refusal`»); D17 | HYDRATED: D16 (only the module of `refusal` has the form), D17 («in that session»), D19 («that still needs work»; the name lasts as long as the piece, and what the program does not see is said there) | OL11, OL18 |
| G-58 | should | A late check is treated as a failed one. When the check of real use passes its end, the request he already has the result of loses its three marks: it is first, asks for work that is done and for an answer he has, the end of the turn holds the supervisor for it, each later result is counted, and its session cannot close. Nothing gives `ready_at` back, because the piece already finished. The text of the fifth review asked for this, and it was wrong | design:62, spec:738-741 against OL5 («SHALL NOT block the wait nor the turn of a supervisor») and OL18 «Answered, and waiting for its acceptance»; D6 (what is late ends with a verdict); OL1 «Nobody reviews an answer» (overdue, not without an answer) | HYDRATED: D3 («What is only late empties nothing»), OL18 «He had it, and it was not met» (without the deadline) and «He has it, and its check is late», VERIFY | OL5, OL18 |
| G-59 | should | An audit, an explanation or a cleaning has no way to be ready. With nothing to build, `ready_at` is written only when the session closes it as answered; that is for a message that only asks, and the checker opens it again when it ordered something, which empties the three. Without it, the text that delivers the audit is refused as its answer. So an audit well delivered goes back to the first place | design:60-61, D23 against OL1 (spec:8, «One that only asks MAY be closed as answered»; «An order without a commit»; «An order closed as a question») and IA14 of `independent-acceptance` | HYDRATED: D3 (the recorded result, IA14), OL18 «An audit is delivered», VERIFY | OL18, OL1 |
| G-60 | must | A session ends its own request: `answered`, an empty result, a withdrawal quoted with a common word or with its own question, all of a message marked as context. No command records the review that would open it | R1.1, R1.2, R1.12, R2.1, R2.5, R2.10, J1.4 | HYDRATED, not reviewed | OL1, OL2, OL21; D2, D3, D27 |
| G-61 | must | Who speaks is a name. `asked_by` is written over, who only named the piece is not counted, the library takes any name, and a transcript that nobody launched passes for a reader | R1.3, R2.4 | HYDRATED, not reviewed | OL26; D28, D29 |
| G-62 | must | Two files that are written one after the other, and a damaged one read as empty and written over. The words are lost for good and nothing says so | R1.4, R1.5, R2.2 | HYDRATED, not reviewed | OL22, OL27; D30 |
| G-63 | must | What could not be read counts as nothing pending: a folder, a deleted transcript, half a line, a state folder that is read only | R1.7, R1.9, R1.10 | HYDRATED, not reviewed | OL22; D31 |
| G-64 | should | His text and what makes a message the same one: the mark of the host inside it, two sessions in the same second, two names that differ in a sign, a clock set back, a second answer that is taken as good | R1.6, R1.8, R1.13, R1.h | HYDRATED, not reviewed | OL1, OL15; D13, D19 |
| G-65 | must | «First» is not kept: the newest one can be left last, any word of his puts another request above it, and the phrase can be of any earlier message | R1.11, A.4 | HYDRATED, not reviewed | OL15, OL28; D17, D19, D32 |
| G-66 | must | Refusals with no end: a stop that no short message lifts, a piece whose request was accepted. And a stop that lets a push through | R2.6, R2.7, R2.h | HYDRATED, not reviewed | OL16, OL23; D22, D33 |
| G-67 | must | Closing: his own order is refused, and a session with something open is closed when its folder is gone, or when it is deleted | R2.8, R2.9 | HYDRATED, not reviewed | OL18, OL23; D23, D33 |
| G-68 | should | Names and lists that turn a control off when they are empty, and a new reason that passes under an old name | R2.3, J11.6, J20.1 | HYDRATED, not reviewed | OL11, OL20; D16, D26 |
| G-69 | must | With no project that proves it, an installation is held back from every project, this one included | A.3 | HYDRATED, not reviewed | OL6; D5 |
| G-70 | must | Until the callers of the verdict and of the signals exist nothing can be accepted, and the reference says that it can | part of the 12 W | HYDRATED, not reviewed | OL24; D34 |
| G-71 | should | His order that nothing be said to wait for him without having asked him has no requirement | A.2 | HYDRATED, not reviewed | OL25; D35 |
| G-72 | should | After a compaction in the middle of a turn, or a clearing, nothing gives the list again | A.1 | HYDRATED, not reviewed | OL18; D11 |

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
- **G-31** D3: how the name of the file is made, with an example, a type for each field (epoch seconds; command-line id, and
  the application's in another field) and one line that says which states close a row, `replaced` among them; task 4b passes
  it to the inventory.
- **G-34** OL6 and D5: «The hold is only for an owner that already loaded the last proven version. One that loaded nothing, or
  an earlier one, is told as always.» Scenarios: a supervisor that never read the skill; one that is two versions behind.
### Third review

- **G-03** D16: a refusal is found by its name, not by its form. «Every refusal of the toolkit goes out through one function
  that takes the name of its control; a test fails when a hook or a command refuses by another way, and the installer compares
  the names used with those declared.» What exists today can be listed once as the starting point. Scenario: a new text
  returned by `work_gate` to the `_deny` it already had.
- **G-07** D6 and task 4d: `ORDER_LATE` goes into `GUARD_EVENTS` and into the table of signals that `skill-lint` compares.
  Test: a real `wait --guard`, not a call to `events`.
- **G-12** D11: «The gate of the supervising session fills all the transcripts of its scope that changed, within a budget of
  time, with each message and at the end of the turn.» Or `filled_at` is old only when a transcript changed after it.
  Scenario: a turn of the supervisor of two hours.
- **G-36** OL18: «While a message is not read, the list says so beside it, with his words, and asks for no order. With two or
  more open, the first text for him and the first change of the product SHALL wait for the reading, no longer than its time; a
  direct question does not wait.» Scenario: a message that puts something first, before the reader answers.
- **G-37** D22: name the place in `hook.py` and in `work_gate` for the owner of a lock, or say that these four things are asked
  before `outside`. Scenario: he speaks to the supervisor, with two requests open.
- **G-38** OL18: «The first one is the first that waits for an answer or for work. One whose result he already has keeps its
  row, says what it waits for (acceptance, real use, review), and is not asked for again until it opens.» D3: a field for the
  moment when it was told. Say the same for the archive of a session. Scenarios: answered and not accepted; under
  observation for days.
- **G-39** D3 and D17: the unit of the list is each thing he asks. The reader of the place gives the stretches too, and they are
  the first cut of D15, or each clause has its place. Scenario: one message with three things in a given order, and an answer
  that begins with the third.
- **G-40** OL15: «…the open requests, and those it opens again, by their number». The reader also gets the closed ones of D12.
  D3: a field that says to which request a message belongs, for one that asks for nothing new. Scenario: a complaint about an
  accepted request; how many rows there are afterwards.
- **G-41** OL15: «The hold ends when the text that answers it was told and the reader of G-43, or his next message, does not say
  otherwise.» OL16: a field for the whole list stopped, which `may_begin` reads and only his words lift.
- **G-42** OL18: «A piece of a later request that begins while the first has not begun and has no recorded wait SHALL be
  named to the session, and counted. Side by side is allowed once the first is at work.» Scenario: three small ones done and
  the first untouched.
- **G-43** D22: the reader that places the next message also gets the last text told to him and what the session said that it
  answered, and says whether it did. `passed_over` counts that too. Scenario: declared as the first, about another.
- **G-44** OL16: «…unless his words say so, or it cannot be true together with the new one (OL10), and then the voters quote the
  two stretches.» Until they decide, both are open.

### Fourth review

- **G-41** D19: «While `stopped` is set, every change of the product is asked, not only the first of a piece.» What finishes
  first (an integration or a publication half done) is said there. Scenario: a piece with changes, and then he stops everything.
- **G-49** D19 and D3: who writes the request of a piece and when (the vote, the brief, or the session before its first change),
  in a field with a name that is not in use. «A piece that names none SHALL NOT pass a hold, and begins as one of a later
  request.» Scenario: a session that names none, with the first untouched.
- **G-50** D16: the installer writes the declared names beside the gates. «When they cannot be read, the refusals of the last
  proven version go on acting, and the listing says so.» Scenario: names missing or damaged, and a gate of today that still
  refuses.
- **G-51** D16: «A test and the installer look for the forms the host accepts in every file of `global`. A file that has one,
  and neither uses `refusal` nor is in the list, is refused.» Scenario: a new hook with its own refusal, that says nothing.
- **G-52** D17: a short message is left unread only when nothing is open and nothing was closed within the limits of D12, or
  it is one of the two known without guessing (D2); one that is not going to be read does not hold a piece. Scenario: three
  words of complaint, with the only request accepted yesterday.
- **G-53** D3: each row has an `id` that never changes. Dividing gives new ones and keeps the old one for the first part. The
  commands, the reader and the piece use that id. Scenario: the second of three accepted parts is opened again, alone.
- **G-54** D3 and D23: «The first is the first without a reading that it was answered, unless it has a recorded wait.» The
  reader gets every text since his last message, with what each one was said to answer; one said to be answered and not read
  yet does not ask again. Scenarios: acceptance asked and nothing told to him; three results told while he is away.

### Fifth review

- **G-56** D3: «`said_at` is taken only for a request that has a result (`ready_at`). A verdict of not met, a check that
  fails or passes its deadline, and whatever opens a request again, empty `ready_at`, `said_at` and `told_at`.» Scenarios:
  told to him and then not met, with a later one ready; a text that says how the work goes, given as the answer.

### Sixth review

- **G-58** D3: take «or passes its end» out of what empties the three, there, in the scenario and in VERIFY. «What is late is
  raised (OL5, OL7) and keeps its marks; only a verdict of not met, a review that says no, or his words empty them.» Scenario:
  a check of use late, with the result told and a later one ready: nothing is asked for again.
- **G-59** D3: «With nothing to build, the result is the text or the state it leaves: `ready_at` is written when the session
  records it (IA14), and its acceptance is asked for against it. Only a message that only asks is closed as answered.»
  Scenario: an audit told to him, waiting for its acceptance, with a later one ready.

### Eighth review

- **G-60** What a session says is a proposal. One outside reader ends a hold and lets the session close; two, that are not
  the same, close a question, a withdrawal or a message that asks for nothing; only an acceptor accepts work (OL21, D27).
- **G-61** Each act brings an agent, proven by its transcript and by the call that launched it, and `workers` only grows
  (OL26, D28, D29).
- **G-62** The private file has everything and is written first; the public one is made from it; a copy before, a damaged
  file kept aside, and `orders repair` (OL27, D30).
- **G-63** Not to know has its own answer, that refuses a closing and nothing else (OL22, D31).
- **G-64** A copy needs the same record before it; the order is that of the transcript; only a whole block of the host is
  left out (D13).
- **G-65** The newest first on top, the older ones after it, and only rules 1, 2 and 3 pass them, with a phrase of the
  message being read (OL28, D32).
- **G-66** and **G-67** A table of each refusal with what ends it; `orders leave`; his order to close is obeyed (OL23, D33).
- **G-68** The old names are in the program; an empty list is not «clean»; a changed file says if it refuses something new
  (D16, D26).
- **G-69** The project comes from the list or from the option, or the installer refuses (OL6, D5).
- **G-70** The list says what is missing, from what is installed (OL24, D34).
- **G-71** Only a dialog that was open counts as asked (OL25, D35).
- **G-72** The list is given again after a compaction, a restart and a clearing (OL18, D11).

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
- **Verified (third review):** `watch`, `cloud.announce_once`, `actions.events`, `backlog`, `work_gate`, `work_role`, `hook` and
  `lint` at d78daaa5; the record of the talk of a call exists with the shape of F4. No test was run, and the figures of F4 were
  not counted again. Whether the host takes text in the middle of a turn is not known (task 2f).
- **Verified (fourth review):** the diff of the 12, `contracts`, `child_skills`, `work_role`, `hook` and the gate of the
  sessions at d78daaa5, and a search over the five changes for who writes the request of a piece. No test was run.
- **Verified (fifth review):** the diff of the 7; `work_role_cmd` and `child_skills.with_reason` at d78daaa5; SW1, SW2 and D1
  to D3 of `steps-whoever-launches`, on which G-49 rests. No test was run.
- **Verified (sixth review):** the diff of G-56 and G-57 against OL1, OL2, OL4 to OL7, D6 and IA14. No test was run.
- **Verified (seventh review):** the diff of G-58 and G-59 against the requirements named there. No test was run.
- **Verified (eighth review):** the probes of both refuters, run again in throwaway state; the code named by the judge; the
  traces of F6 in 60 agents. `openspec validate order-ledger --strict` passes. No suite was run, and no code was written.
- **Not verified (eighth review):** that the host gives `SessionStart` and the tools with the shapes that D11 and D22 need in
  a real session; what `message-triage`, another piece of work, says of short messages.
- **Not verified (first review):** a real voice call or image order through the reader; how many messages a day would stay
  open; the content of the change that is not in this branch; no test was run.

## Pending count

| Metric | Count |
|--------|------:|
| Amended, waiting for an independent review (G-84) | 1 |
| FACT pending hydrate (`/mejora-tarea`) | 0 |
| HYDRATED (spec OK; `/aplica-tarea` only) | 67 |
| Non-blocking (INFERENCE / REJECTED / ALREADY / UNKNOWN) | 2 |

Gaps pending (mejora + apply): 1

## Ninth review

- **Date:** 2026-12-30, on `git diff ab4ca138 de431900`, by an agent that wrote none of it. It read the text, the findings of
  the refuters and the judge, the code where a sentence rests on it, and 200 agent transcripts of this machine. No suite was
  run and no probe was run again.
- **Verdict:** NOT READY. Seven gaps, G-73 to G-79.

### The 24 faults, against an implementer who takes the easiest path

| Fault | Now | What forbids it |
|-------|-----|-----------------|
| R1.1, R2.1 the author closes its request | closed for its own commands; see G-74, G-75 | OL21 «The session says that it has answered», «A result without a text». `orders leave` still archives, and the request stays open |
| R1.2, R2.5 taken back or answered with any word | closed | OL21 «The session takes it back»; OL2 «Words that do not take it back» |
| R1.3 self-acceptance after others | closed | OL26 «Somebody else asks», «It only named the request»; D29 |
| R1.4 words file cut | closed | OL27 «The file of words is cut», «Stopped between the two files» |
| R1.5 half a character | closed | OL1 «Characters that cannot be written as they are» |
| R1.6 the mark of the host | closed | OL1 «He writes the mark that the host uses» |
| R1.7 half a line | closed | OL22 «Half a line» |
| R1.8 equal text | closed | OL1 «The same words in two sessions» |
| R1.9, R1.10, R2.2 damage, no transcript, hand writes | closed | OL22 (three scenarios); OL27 «A session writes in the files» |
| R1.11 priority | closed for what a program can check | OL28 «A newer "first"», «Nothing passes the first one», «Any word of his». Left and declared: any two words pass, and the line shows them |
| R1.12 one reader removes; a reader that edited | closed | OL21 «One reader says that it asks for nothing»; OL26 «A reader that did something else» |
| R1.13 clock | closed | OL1 «The clock goes back» |
| R2.3 names file emptied | closed | OL11 «The declared names are there and are fewer» |
| R2.4 library call, forged reader | closed as written; see G-74 | OL26 «A name instead of an agent», «An agent that nobody launched» |
| R2.6 stop never lifts | closed | OL16 «He says to go on» |
| R2.7 stuck piece | closed | OL23 «The request of the piece is closed» |
| R2.8 folder gone, clear, delete | closed | OL23 «The folder of the session is gone», «The conversation is cleared» |
| R2.9 his order to close is refused | **open: G-79** | OL23 «He closes the session» holds only for configured words |
| R2.10 nothing records a review | closed | OL24 «The release without an acceptor» |
| R2.11 detector | closed (code) | D16 «In doubt it is one»; task 15b |

Blocking items of the judge: answered without review, forbidden by OL21; signals and turn end, wait for task 4d and OL24
says so; OL6 holding its own project, forbidden by OL6 «No project proves it»; OL9, OL10, OL14 and OL19 missing, each has a
scenario that fails without it (OL14 across the voters waits for 4f); OL20 sentence, OL20 «No sentence to look for».

### The design of the readers

- **What the host records is enough:** in 200 of 200 recent agents of this machine, `meta.json` has `toolUseId` and the
  first message is the `prompt` of that call. It also has `agentType`, `isBuiltIn` and `model`, that D28 does not look at.
- **A session can still satisfy it alone** (G-74, G-75). It is not buildable with the brief in the prompt (G-73).
- **Cost:** two agents for a question, one for a closing with something unread, and one for almost every message, because
  with no acceptor something is always open and the short-message exemption of D17 never applies. The ledger cannot be
  avoided, the reader can: after its time the piece begins (D33), so his «first this» stays last with no hold. That and
  `orders leave`, that needs no agent, are the cheap ways. The first should be said in Limits.

### X and W

- **X.1 is right.** The host writes the payload, not the session, and a closing with a gate error is refused (OL23). That
  the host validates the input before the hook is asserted, not shown.
- **X.2 is right as a class** (no program knows if «unchanged» is true), but its only check, the acceptor, does not exist
  until 4g. Today the word of the author stands, and the sentence of Limits that the acceptor has the question is not yet true.
- **W.** With task 16, no verdict or signal is claimed. Not said by `missing`, that D34 closes at three values although OL24
  says «each step»: the voters (4f) and the reader of the claims (4c). Not counted: nothing claims they work. Task 3d,
  `READY-TO-APPLY.md` and G-49 say that the owner of a lock cannot name its request; at this commit `cmd_role` with
  `--request` alone returns before the check of the owner (`work_role_cmd.py:165-176`). Say which it is: if it cannot,
  a hold said to the supervisor leaves it no exit of its own.
- Not counted: D6 ends «left by its session» with «another session that takes it», and no requirement says how one takes it.

### Pending

| ID | Gap | Where | What closes it |
|----|-----|-------|----------------|
| G-73 | **The brief cannot be copied.** The session has to write the whole brief, letter by letter, in the call that launches the reader. It has the message, every open request, up to 40 closed ones and every text since his message before (the code clips 40 texts to 600 characters each), and the open ones only grow. One changed character refuses the reader, so nothing closes but with `leave` | OL26; D28 «its first message is the brief, letter by letter»; D17 | The prompt is one short fixed line with the token; the reader reads the brief from a file that the program writes and sessions cannot. The answer names only what it moves. Scenario: a brief of 30 000 characters, and 200 open requests |
| G-74 | **The launcher chooses who reads.** The kind of agent and its model are not checked: an agent defined by the session carries its own instructions, that are not in the first message, and two of them close a question or a withdrawal. Besides, the reason the session gives with `answered` goes into the brief of the next reader | OL26, D28; D27 «the next reader gets it with its reason»; OL21 «The session says that it has answered»; Limits «a brief that it cannot change» | Only a built-in general agent (`agentType`, `isBuiltIn`), with a model from a list. The reason of the session stays in the listing and not in the brief. Scenario: a reader of a kind that the session defined is refused |
| G-75 | **One mark turns work into a question.** The first reader alone says `question`; the second is only asked whether the text answers. A request to do something, marked wrong once, is closed by «done» with no acceptor | OL21 «Two readers agree»; D27 | The second says too that the message asks for nothing to be done; if not, the mark changes. Scenario: an order to change something marked as a question |
| G-76 | **Any dialog makes a request wait for him.** `wait --what him` takes any dialog shown, open or dismissed, about anything. The session then says that it waits for his answer, and passes the first one | OL25; D35 «needs one of those … and names it»; no scenario with another dialog | The dialog names the request (its id or its phrase), checked by program or by a reader. Scenario: a dismissed dialog about another thing |
| G-77 | **The list shown hides the work.** Answered requests stay open (nobody can accept), new ones go last, and five rows are shown. After five answered ones, each message and each compaction shows five finished requests and none that needs work (`render` does this today) | OL18 «the first requests of its list»; D12; D34 | The rows shown are the first that need work or an answer, with what holds; the answered ones are counted. Scenario: five answered and a sixth open |
| G-78 | **His later order does not end a hold.** A hold ends with an answer. D33 says «his words» but no rule, field or scenario says which; OL28 speaks of position only, and the code keeps `holds` for ever (`order_place.py:362`). He says «leave that for later, do this now», and the changes for this are refused | OL15 «The hold ends»; OL28; D33 | Later words that lower the held request or put another first end its hold, by one reader. Scenario: a hold, then a newer order that passes it |
| G-79 | **The configured words have no value.** `go_on_phrases` ships empty; `thanks_phrases`, `closing_commands`, `closing_words`, `waiting_phrases` and `publishing_commands` have no value anywhere, and only the old sentence has one (D26). On such a machine his typed order to close is refused, «thanks» is a new request, a deployment passes «stop everything» and the check of «waits for you» finds nothing. The tests plant their own configuration and pass. OL23 says that his order is obeyed «whatever the list says», and its scenario allows a refusal for other words | D2, D12, D19, D33, D35; OL23, OL25 | Shipped values in two languages for each list, an empty one said as «not looked at», and a test with the shipped configuration only |

Gaps pending after the ninth review: 7 (G-73 to G-79).

### What closes them

By the author of the amendment, on the commit of the review. Not reviewed.

| ID | Requirement and scenario that can fail | Design | Tasks |
|----|----------------------------------------|--------|-------|
| G-73 | OL29 «Many and long»; OL26 «A long brief». A reading gets its brief from the program; an acceptor gets one line, and the brief in a file with its digest | D28, D36 | 10a, 10g |
| G-74 | OL29 «He writes and the session does nothing», «The session argues its case», «Another program with the same name»; OL26 «An agent of a kind that the session made» | D28, D36 | 10b, 10c, 10f, 10g |
| G-75 | OL21 «Work marked as a question». Both readings say if something has to be done, the second is not told what the first said, and the strictest stands | D27 | 11b |
| G-76 | OL25 «A dialog about another thing». The dialog has words of his of that request, looked for by program | D35 | 14b |
| G-77 | OL18 «Five that he has already» | D22 | 14a |
| G-78 | OL15 «He passes a hold», «He leaves for later what held». A hold stops what is below it | D19, D32 | 12c |
| G-79 | OL31, three scenarios; OL23 «He closes the session», now also with other words and when it could not be read | D33, D37 | 13d, 15e |

- **The cost.** The review counted two agents for a question and one for almost every message. Now no agent is launched for a
  reading: a small call for each message, made by the program (measured once: F8), and a question costs none besides the two
  messages it takes. What a program can decide has no call (OL30).
- **On G-79.** The code did have a value for `go_on_phrases`, used when the configuration gives none (`rollout.py`, `GO_ON`).
  The other five had none, as the review says.
- **On the notes.** `missing` has now `voters` and `claims` (D34). The owner of a lock can name its request by hand, as the
  review found: 3d and `READY-TO-APPLY.md` say so, and that replaces what G-49 says of it. How another session takes a
  request that was left is in OL12. The sentence of Limits about «unchanged» says that today only the word of its author
  stands. That the host checks the input before a hook sees it (X.1) is still an inference.
- **R2.9** is closed by OL23 and OL31, without a word in any configuration.

## Tenth review

> **Date:** 2026-12-30. By an agent that wrote none of the text. Read: `git diff bb004ba1 f0830b0f` of this change, the hook
> entries of `global/settings/hooks.supervision.json`, `orders_gate.py`, the hooks page of the host (section «Timeouts»), and
> the design and evidence of `message-triage` in its branch (`01dfbafe`). No suite run.

| ID | Closed | Line (`spec.md` / `design.md`) | Note, not counted |
|----|--------|--------------------------------|-------------------|
| G-73 | yes | OL26 «A long brief» 1110, OL29 «Many and long» 1187; D28, D36 | A brief split in two calls must be recorded as one reading: D19 and «A message that already has its place» refuse a second answer for the same message |
| G-74 | yes | OL29 1166, 1177, 1192; OL26 1090 | «No tool» needs `CLAUDE_CODE_DISABLE_ADVISOR_TOOL=1`: `message-triage` measured that `--tools ""` leaves the advisor of the server on (`evidence/judge-from-the-app.md`). F8 and D36 do not name it |
| G-75 | yes | OL21 894, «Work marked as a question» 926; D27 | The answer of D17 has no «asks» for the earlier message whose text it judges; OL21 needs it |
| G-76 | yes | OL25 1043, 1069; D35 | A request of one or two words is found in almost any dialog |
| G-77 | yes | OL18 726, 828; D22 | |
| G-78 | yes | OL15 604, 609; D32 | What it leaves below an unread message is G-81 |
| G-79 | yes | OL31 1228-1250, OL23 967; D37 | R2.9 is closed with it |

**His «first» after two failed readings.** It goes against his order, and it is G-81. A program cannot know that the message
says «first», and does not need to: an unread message can be shown above the list without moving any row, and stop being held
by what is below his newest words.

**Failure and cost of the call.** His message is never delayed nor blocked: the reading is started apart. No network and no use
of the plan are said (OL29 «The call fails», Limits). Not said: a time limit for one call, so a call that hangs is never
«failed» nor tried again, and a cap of calls at once or by day (`message-triage` D13 has both). The waits inside the hooks are
G-80.

**Overlap with `message-triage`.** Yes, two separate calls on each message, over the same questions: what it asks, stretch by
stretch; whether it orders something or is talk; whether it only says to go on. Its judge is the small model, with a second,
stronger one when the answer would skip work, up to five calls; the reading here is one more. They can disagree, and each cuts
the message its own way. Neither breaks the other (its MT26 only reads the ledger), so it is not counted. One shared reading
needs: one call of one program in the supervision, on which that module already depends, so that the ledger works without it;
one answer form that has both (stretches and marks, kind, go on, moves, what it asks, texts answered, order to close), stored
once and read by both; its second model and the second reading here as one rule, the strictest stands; one environment
(written list, advisor off, mark against recursion, budget, reserve episode); and one identity of a message. That last one
the ledger lacks today: when the prompt hook runs there is no origin and no record in the transcript, automatic prompts fire it
too, and a message in the middle of a turn has the identifier of the one that opened it (`message-triage` F2, F5, its
evidence). Its two steps (read at arrival, keep only when the record says it is his) serve here.

### Pending

| ID | What | Where | What closes it |
|----|------|-------|----------------|
| G-80 | **The wait is longer than the hook that makes it.** The gate «waits for that call itself, up to 20 seconds» (D19), and the closing «makes the reading» (D33). Both run in `supervised-skills-gate` and `supervisor-stop-gate`, whose entries have `timeout: 10` (D22: no hook more; no task raises it). The host cancels a `PreToolUse` command hook at its timeout and the tool goes ahead. So a slow call lets through the change under «stop everything» or under a hold, and the archive with open requests, and drops the two other controls of the same hook (skills, roles) | D19, D22, D23, D33, D36; `hooks.supervision.json` lines 18-19, 48-49 | A wait that fits inside the limit with margin, or a longer limit for those entries; a time limit for each call; a test that reads the installed limits and compares them |
| G-81 | **With the reading failing, his newer order stays under the older one.** The unread message is last, and «a piece that names none does not pass a hold» (D19): after «this before anything else», his next «no, do this first» is refused while it is not read. Every way out that is his words needs a reading (D33), and so does the answer that would end the hold; what is left is to name the piece as of the request that holds, a false record. A call can fail while the session works: a quotation refused twice, a model or a binary that is not there, a hung call (G-80) | OL15 «Nobody reads it» 584, OL23 961; D19, D33, Limits | By program: an unread message is shown above the list, as «not read, may go first», and no hold made before it refuses its piece; under «stop everything» the refusal says the exact words to type. Scenario: the call always fails, he holds, then puts another first, and its change goes ahead |

Gaps pending after the tenth review: 2 (G-80, G-81).

### What closes them

By the author of the amendment, on the commit of the review. Not reviewed.

| ID | Requirement, and the scenario that fails without it | Design | Test |
|----|------------------------------------------------------|--------|------|
| G-80 | OL32 «The call takes longer than the hook», «Stop everything, and the call hangs», «A call that never ends», «The limits that are installed»; OL18 «Not read yet»; OL23 «The text that he got is not read» | D38; F10; D12 (time, calls at once, by hour and by day); `stop_phrases` in D37 | 10l, 13a, 13d |
| G-81 | OL33 «He holds, then puts another first, and every call fails», «He stops everything, then asks for something, and it cannot be read»; OL15 «Nobody reads it»; OL29 «The call fails» | D39; D19, D32, D33 | 10m |

- **G-80.** Not a wait that fits, nor a longer limit: no wait. The refusals that needed a reading (a closing, the end of a
  hold) are made at once, and the wait is in a command that the session runs.
- **G-81.** Besides the hold, the work of a later message passes a stop when its reading failed or could not be made. While
  the call is under way it does not: one minute at most, with the values installed.
- **One reading** (decision of the supervisor, not a gap): OL34, D40, tests 10n; the work between the two branches is task
  4h. The module that owns the call is `supervisor/reading.py`.
- **Notes of the table, not counted.** The variable that turns the advisor off is in F9 and D36; two calls of one brief are
  one answer (D19, 10h); the answer says what each earlier message asks for (D17). That a request of one or two words is
  found in almost any dialog (OL25) stays as it is.
- **What is still a hypothesis:** that a process started by the hook of the application lives after it and can make the call.
  10l looks at it before any code; if it does not hold, the design comes back to review.

## Eleventh review

> **Date:** 2026-12-30. By an agent that wrote none of the text. Read: `git diff e8001921 9cb025ab` of this change. Counted
> on this machine, by program, the stop phrases of D37 in the typed messages of the local transcripts. No suite run.

| ID | Closed | Where | Note |
|----|--------|-------|------|
| G-80 | yes | OL32, D38, D19, D12; tasks 10l | No hook waits, a test reads the installed limits, and the look at the process that lives after its hook comes before any code |
| G-81 | yes | OL33, D39, D32; tasks 10m | What D39 adds under «stop everything» is G-82 |

- **The close refused until `orders read` ends.** It keeps his order: it is obeyed in that turn and he repeats nothing. With
  the call failed, capped or without network the message «could not be read», and the closing is not refused (D33). A hung
  call ends at its limit. He is never left unable to close.
- **His 61st message** is not refused nor lost: it is in the transcript and in the list, «not read» with the hour, above it,
  and goes with the next call (D38, «More messages than the limit»). The same cap makes it pass a stop (G-82).
- **Reopened:** «only later words of his lift it» (OL16, «He stops everything») no longer holds, and with it what R2.h asked
  of a push and a deployment.

### Pending

| ID | What | Where | What closes it |
|----|------|-------|----------------|
| G-82 | **A failed reading lifts his stop.** Under «stop everything», any later message of his that could not be read, a question or a remark included, passes it for the piece that names it, whatever the piece is, with its push and its deployment. A session does not have to wait for bad luck: with the three calls at once or the sixty of the hour taken, the message «could not be made» and passes at once; its own texts are in the brief and can make the answer be refused twice; and the reading is a process of the same user, that it can end | OL33, scenario «He stops everything, then asks for something…»; D39, D38 | Nothing passes a stop because a reading failed: his way out is the phrase to go on, that acts by program, and the refusal already says it. If some work must pass, never a push, a deployment or a discard, and a call with no free place waits for one and is not «could not be made» |
| G-83 | **«Para todo» is ordinary Spanish for «for everything».** The new `stop_phrases` are looked for inside the message, with «para todo» and «para todas las sesiones» among them. Of 2,890 typed messages on this machine, two have «para todo», and neither is a stop. Each one would refuse every change, push and deployment of the supervision until its reading, or, with the reading failing, until a phrase to go on | D37, OL31, OL32 | Forms that cannot be the preposition, or those two only as a whole message or at the start of a sentence with nothing after; a test with sentences that say «for all» |

Gaps pending after the eleventh review: 2 (G-82, G-83).

### What closes them

By the author of the amendment, on the commit of the review. Not reviewed. It replaces what «What closes them» of the tenth
review says of a stop.

| ID | Requirement, and the scenario that fails without it | Design | Test |
|----|------------------------------------------------------|--------|------|
| G-82 | OL35 «A session makes the reading fail»; OL33 «He stops everything, then asks for something, and it cannot be read» | D39, D33, D19; D38 (a call waits for its place) | 13a `test_no_failed_reading_lifts_it`, 10m |
| G-83 | OL35 «For everything», «The sentence that stops» | D37 (list and form) | 13a `test_for_everything_stops_nothing`, `test_only_as_a_sentence_that_orders_it` |

- **G-78** stays closed: what he puts above a hold passes it, and a hold is not a stop (OL15, D32).
- **G-79** stays closed: the list has a value in the two languages, and the phrase to go on acts with the configuration as
  installed.
- **G-81** stays closed: with every call failing, his newer order passes the hold (OL33, first scenario). Only a stop makes
  it wait, and that is his own word.

## Twelfth review

> **Date:** 2026-12-30. By an agent that wrote none of the text. Read: `git diff eb96ac73 0599d4f4` of this change. Counted
> on this machine, by program: typed messages that are, whole, a short stop phrase (none of 2,890). No suite run.

| ID | Closed | Where |
|----|--------|-------|
| G-82 | yes | OL35, OL33, D39; D33. No failure, place or hour lifts a stop, and the way out is a phrase of his by program |
| G-83 | yes | OL35 «For everything», «The sentence that stops»; D37. What it does to a whole message is G-84 |
| G-78, G-79, G-81 | still closed | OL15/D32; OL31 (both languages keep a value); OL33 first scenario |

**A call that waits for a place** is never inside a hook (D38, the process apart; OL32), and ends with its job, that has a
limit of time of its own. Not counted: D38 does not say that the time of the job runs while it waits, nor that the process
gives up then.

### Pending

| ID | What | Where | What closes it |
|----|------|-------|----------------|
| G-84 | **His plainest stop order may never stop.** «Para todo», alone, is left to the reading (D37, OL35): the work goes on while it is read, and for good if it cannot be read. It is not acceptable. A false stop costs one phrase of his, and he is told; a missed one lets changes, pushes and deployments go on after he said to stop. A whole message has no other words that make «para» a preposition, and none of the 2,890 counted is one of these, so no false stop is known | D37, OL35, scenario «For everything» | As a whole message, by program and at once: «para todo», «para todo ya», «para», «para ya», «para todas las sesiones», «stop», besides the sentences of the list. Because these can answer a question («for everything»), the successful reading of that same message may lift this one stop when it says, with its words, that he did not order it; a failed one lifts nothing |

Gaps pending after the twelfth review: 1 (G-84).

### What closes them

By the author of the amendment, on the commit of the review. Not reviewed.

- **G-84:** OL35 «Two words and nothing else», «It was the answer to a question»; D37 (`stop_messages`); 13a
  `test_a_whole_message_stops_at_once`, `test_a_whole_message_stands_when_its_reading_fails`,
  `test_the_answer_to_a_question_is_lifted_by_its_reading`.
- **G-82** and **G-83** stay closed: no failed reading lifts any stop, and inside a longer message the rule is the same.
- The note on the call that waits for a place is in D38: the time of the job runs meanwhile, and then it has failed.

## Thirteenth review

> **Date:** 2026-12-30. By an agent that wrote none of the text. Read: `git diff 201fc0ca 806e5f6d` of this change. The
> tenth to the thirteenth reviews read each amendment, not the whole text again. No suite run.
> **Verdict:** READY. Nothing from G-60 on is open. The look of task 10l in the application still comes before any code of
> the readings, as the text says.

| ID | Closed | Where |
|----|--------|-------|
| G-84 | yes | OL35 «Two words and nothing else», «It was the answer to a question»; D37 (`stop_messages`); D38 also says now when a waiting job fails |

- **«Para» or «stop» alone stops all the work.** It follows his order: it is the plainest thing he can say, and «stop» as
  what is being told was a reading of ours, not words of his (D17).
- **A question mark does not exclude it.** A dictated message has its signs by chance. A false stop is lifted by its reading,
  or by one phrase of his; a missed one is not undone after a push.
- **The declared limit, not counted.** For the judged session to lift a stop, he has to answer it with one of those words, the
  small model has to end well and say that there is no stop at all (a doubt keeps it), he is told, and «páralo todo» as a
  sentence is never lifted by its own reading (D37). A reading that does not see the text of the session would not help: that
  text is the question. A program can narrow it, if wanted: lift only «para todo» and «para todas las sesiones», the two
  that can answer a question, and never the same stop said again after a lift.
- Not counted: OL35 says «one made by a whole message» and D37 «only one made by `stop_messages`». A whole «páralo todo» is
  both a whole message and a phrase of the list; the requirement should name `stop_messages`.
