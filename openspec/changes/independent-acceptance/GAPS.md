# GAPS — independent-acceptance (honest multiagent review)

> **Date:** 2026-12-30
> **Mode:** A
> **Real status:** gaps verified → pending, nothing hydrated

## Review objective

Show whether the specification falls short of the order: a permanent role, with more agents that discuss critically, checks
that everything ordered is met. The reviewer took no part in the change and wrote its own cases before opening it.

## Methodology — 5-iteration loop (early stop allowed)

| Iter | Focus | Honest result |
|------|-------|---------------|
| **1** | Cases from the order, then IA1 to IA14 against them | majority over a proven failure; evidence that is no command |
| **2** | The hook, `shell_writes`, `integration`, `backlog` and `lock` against F2 to F4, D12, D13 | the recogniser and the fail-closed base do not exist yet |
| **3** | Operation: no agents available, time limits, other ways to move a branch | no end for a missing acceptor; ways outside the hook |
| **4** | Proposal, design, spec, tasks, VERIFY and siblings against each other | contradictions IA3 with OL4, IA13 with IA3, IA5 with IA7 |
| **5** | Stop check | no new FACT; stopped |

`<lib>` stands for `global/scripts/lib/supervisor`, `spec` for `specs/independent-acceptance/spec.md`.

## Consolidated matrix

Legend: **FACT** (pending) | **HYDRATED** | **ALREADY** | **INFERENCE** | **REJECTED** | **UNKNOWN**

| ID | Sev | Gap | Evidence (FACT) | Status | Req |
|----|-----|-----|-----------------|--------|-----|
| G-01 | must | A critic that shows, with a command, that something ordered fails on the accepted commit can be outvoted and the piece is accepted. For the acceptor an item not met always rejects; for a critic it is only a vote. That is the false «done» this change exists to stop | spec 407-408 and 415-418 against 87-90 (IA3); proposal 53 admits it; design D17 (68-70) | FACT | (proposed REQ-IA13-01) |
| G-02 | must | Evidence from the installed version is always refused. The late checks of OL4 and OL5 can be proven only in the installed one, so they can never close | spec 107-110; `order-ledger` spec 73-77 and 98-101 | FACT | (proposed REQ-IA3-01) |
| G-03 | must | «A check that fails refuses» cannot rest on the present hook. It swallows every error and lets the call go, also when the library does not load, and then nobody knows if the command was on the list. The other end is open as well: a check that always takes longer than the 10 s of the hook refuses for ever, and no way on is specified | `global/hooks/supervised-skills-gate:59-65` and 31; `global/settings/hooks.supervision.json:49`; spec 247-248 and 295-298; design D10, D13 (61-62, 67) | FACT | (proposed REQ-IA8-01) |
| G-04 | must | The recogniser of merges, pushes and moved refs does not exist, and the Impact does not name the files it needs: `shell_writes.py`, and `backlog.py`, which skips a change with every box ticked although IA8 requires it to stay open | `<lib>/shell_writes.py:59-64` (fields of `Found`) and its git handlers 736-802 (rm, mv, apply, am, cherry-pick, add, commit); `<lib>/backlog.py:176-177`; proposal 38-41; spec 305-308 | FACT | (proposed REQ-IA8-02) |
| G-05 | must | IA8 refuses to turn on the automatic merge of a pull request, but the hook sees only the shell, the file tools and the session tools. A connector, the application's own pull request tool or a browser moves the branch without passing it | matcher in `global/settings/hooks.supervision.json:44`; spec 280-283; design D12 (57-58) speaks only of commands | FACT | (proposed REQ-IA8-03) |
| G-06 | must | IA6 has no end. If the second set of three does not answer either, if there is no usage left, or in a reserve episode, where subagents are refused, the work stays held for ever, or somebody goes round the gate | spec 195-207; `global/hooks/fallback-gate:1184`; no scenario for any of the three | FACT | (proposed REQ-IA6-01) |
| G-07 | must | The only evidence is a command with an exit and a text. What is judged by looking or listening, or through a browser or an emulator, has no valid evidence: such an order can never be met, or is met with a command that proves nothing | spec 77-78; no «screenshot», «browser» or «emulator» in the change (grep) | FACT | (proposed REQ-IA3-02) |
| G-08 | must | The specification does not follow its sibling: no table of combinations (TS7) and no scenario that names its test (TS8). The combinations are one paragraph in VERIFY that no scenario requires, although several of these conditions meet | `grep -c '^\|'` gives 0 in the five specs; VERIFY 22-27; `test-strength` spec 157-160 and 172-174 | FACT | (proposed REQ-IA8-04) |
| G-09 | should | Files identical to an accepted commit need no acceptance. Going back to an old accepted commit therefore undoes later accepted work in silence, and its order stays accepted. The scenario that opens the order again covers only a recorded incident | spec 125-126 and 153-156 | FACT | (proposed REQ-IA4-01) |
| G-10 | should | After a rejection any change of a file opens a new acceptance. No count and no escalation: a trivial edit gives another set of agents until one accepts | spec 385-388, 197 | FACT | (proposed REQ-IA11-01) |
| G-11 | should | The order given in another session is «found» without saying how, and «no order of his found» lets the piece go on as a task that is only listed. An answer to a dialog is not looked for | spec 337-338 and 365-368; design D16 (63-64) looks only in that session; `<lib>/human_turns.py:250` | FACT | (proposed REQ-IA10-01) |
| G-12 | should | For a result without a commit it is not said whether one agent or three check it: IA5 depends on a vote and an order that changes no product has none. A state that moves by itself (a listing, a log) has a digest that is never the same again | spec 164 and 436-438; `order-ledger` design D7 (37-38); design D22 (82-83) | FACT | (proposed REQ-IA14-01) |
| G-13 | should | A small fix may not be told as done before its check, but nothing says whether it may be deployed or installed. No text of the five changes speaks of a deploy | spec 214-217; grep «deploy»: no result in the five changes | FACT | (proposed REQ-IA7-01) |
| G-14 | should | No number for the time of an acceptor, the limit of a small fix, the lines and the weekly count of the exemption, nor a maximum for whoever configures them | spec 195, 215, 317-318, 331; none in design | FACT | (proposed REQ-IA6-02) |
| G-15 | should | The Reuse table has two domain rows. The common pieces have no recorded search: detecting a clean automatic merge, an isolated copy of a commit, a private store with a digest, the reading of git commands | design 28-33; spec 78, 148-151, 260-263; `docs/openspec/reuse.md`, «Review of the spec» | FACT | (proposed REQ-IA8-05) |
| G-16 | should | What is published from the cloud or another machine is only counted, and brings no pending work. Integrating there avoids the acceptance completely | spec 290-293; design 59-60 and 94 | FACT | (proposed REQ-IA8-06) |
| G-17 | should | A small fix that came back needs two critics, but it is not said if they come before or after its integration. IA7 and RV8 say that a small fix never waits | spec 164, 189-192 and 232 against 214; `feature-or-fix-by-vote` spec 248-250 | FACT | (proposed REQ-IA7-02) |
| G-18 | should | The effect of an item «not proven» is missing. Only «not met» rejects; «pending» has a deadline; «not proven» has neither, so a piece where nothing could be proven may be accepted | spec 77 and 87-90, 392-393 and 400-403; design D5 (55); `order-ledger` spec 36 | FACT | (proposed REQ-IA3-03) |
| G-19 | should | A long acceptor is compacted, and that adds a user record. The design knows it and no requirement, scenario or VERIFY row says that it is not coaching | design F1 (7); spec 30-33; VERIFY 7 | FACT | (proposed REQ-IA1-01) |
| G-20 | should | IA8 holds «in a supervised project» without defining it. If it means a lock that is held, releasing with the branch not merged yet and merging afterwards passes: the release looks only at the integration branch | spec 245 and 300-303 | FACT | (proposed REQ-IA8-07) |
| G-21 | should | When the owner himself orders to integrate now, the gate refuses like for anybody. Nothing says that it is explained to him in one sentence, nor what he can say to go on | spec 246 («whoever asks»), 270-273; no scenario of his direct order | FACT | (proposed REQ-IA8-08) |
| G-22 | low | A subagent receives the general instructions of the machine, that may tell it to load a skill or read a file first; IA2 would then void it | spec 51 and 56-59 | INFERENCE | — |
| G-23 | low | The three have the same model and the same brief, so they tend to miss the same thing | design 93 states it as a limit | INFERENCE | — |
| G-24 | low | The end of a subagent's transcript may not be on disk when its own command checks the evidence | design D2 (50-51) | UNKNOWN | — |

## Text that closes each gap

- **G-01** IA13: «A failure that is shown with a command on the accepted commit, on something the order asks for, SHALL reject
  the piece until it no longer fails or until its own author withdraws it. The majority SHALL decide only what the order
  means.» The program runs the command again to know if it fails. Change the scenario «One keeps its objection» and D17.
- **G-02** IA3: «For a pending check, a command on the installed version SHALL count when its files are those of the delivered
  commit.» Say how that is compared. Scenarios: same files; an installation that is newer.
- **G-03** IA8: «The list of commands SHALL be recognised by code that needs no library. If that code finds one of them and the
  rest fails or is late, it SHALL refuse.» Add the way on: the same check run outside the hook leaves a result that the hook
  reads. Scenarios: the library does not load; bad input; a check that always takes longer than the hook.
- **G-04** Impact and tasks name `shell_writes.py` (merge, push, pull, reset, branch, update-ref, pull request) and
  `backlog.py` (a change with every task ticked and no acceptance). Give the closed list of forms, with one that must pass
  for each that must not.
- **G-05** IA8: name the tools other than the shell that are held, extend the matcher, and say of the rest that they are found
  afterwards and raised. A VERIFY row for each.
- **G-06** IA6: «After two sets without an answer, or when agents cannot be launched, the piece SHALL be shown as waiting for a
  check, with the reason. It is not accepted, the supervisor goes on with other work, and it is asked for again when agents
  can be launched.» Scenarios: no usage; reserve episode; the second set hangs.
- **G-07** IA3: a table of kinds of evidence (command, screen, sound, document) and what each has to leave: the tool call in the
  acceptor's transcript, the file and its digest, and what was seen against what was ordered. What only a person can judge
  stays pending with its deadline.
- **G-08** Under IA4, IA5, IA7, IA8 and IA13, a table of conditions and rows with its scenario or reason, and the name of the
  test in each scenario. Move the paragraph of VERIFY there.
- **G-09** IA4: «…unless they undo work accepted later; that SHALL need its own acceptance and open those orders again.»
- **G-10** IA11: count the rejections of an order; from the third, the supervisor has to change the plan, the author or the
  split, with a reason, before another request. A new request says which finding each change answers to.
- **G-11** IA10: how it is looked for (the session that launched it, up to the first one with a message of his, answers to
  dialogs included), and «when none is found the acceptance needs the supervisor to name the order or the task it comes from».
- **G-12** IA14: «It SHALL have the acceptor and the two critics, except when he asked only for an explanation», or the rule
  that is chosen; and for a state that moves, the digest is of the answer to a question with a fixed result.
- **G-13** IA7: say it. For example: «It MAY be deployed where the project deploys without asking; what is rejected
  afterwards is undone first.» The same for the installation of the toolkit, together with OL6.
- **G-14** A table with default and maximum for each.
- **G-15** A row for each common piece, with where it was searched, or the reason to write it.
- **G-16** IA8: «Commits published from elsewhere that answer to an order of this ledger SHALL be raised as pending an
  acceptance.» Those of other people are only counted.
- **G-17** IA7: «The second attempt SHALL be integrated after the three accept», or «goes direct and the three come after».
  Write the same in RV8.
- **G-18** IA3: «A piece with an item not proven SHALL NOT be accepted, unless the item is pending with its deadline.» A
  table: met, not met, not proven, pending, against accepted or not.
- **G-19** IA1: a scenario: «an acceptor whose conversation was summarised by the application still counts; the summary is
  not a message of another agent».
- **G-20** IA8: «A project is supervised when the configuration names it or it had a supervision since the installation,
  although nobody holds it now.» The release also names the branches with work that was not accepted.
- **G-21** IA8: «When he orders it in his own words, the refusal SHALL be one sentence for him, with what is missing. His
  answer to it SHALL be obeyed and recorded, and the order SHALL stay without acceptance.»

## Useful casuistics (documentation, not always new REQ)

- A rejected feature in the same push as an accepted one; a merge of an integration branch that carries unaccepted commits.
- An acceptor that asks for the heavy measure and ends before it comes back.
- The first integration of this change, which has no gate installed yet: said in VERIFY 33.

## Out of v1 (does not block APPLY)

- Forged transcripts: declared in Limits (88).
- Whether the evidence is good, not only real: declared in Limits (89-90).

## Verification (this document)

- **Verified:** every line cited was read in this worktree at 8f994ea5; `openspec validate independent-acceptance --strict`
  passes; the shape of a subagent's transcript and its `meta.json` (type, call, depth, first record) agree with F1.
- **Not verified:** how long the check would take with real transcripts; the figures of the proposal (6 of 14, 1170 of 1215);
  the merge tools of the connectors in use; no test was run.

## Pending count

| Metric | Count |
|--------|------:|
| FACT pending hydrate (`/mejora-tarea`) | 21 |
| HYDRATED (spec OK; `/aplica-tarea` only) | 0 |
| Non-blocking (INFERENCE / REJECTED / ALREADY / UNKNOWN) | 3 |

Gaps pending (mejora + apply): 21
