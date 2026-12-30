# GAPS — steps-whoever-launches (independent review)

- **Date:** 2026-12-30
- **Mode:** A (change id), before the code
- **Real status:** specification with some red tests; no control written. `openspec validate` passes.
- **Who:** one agent that wrote no other file of the change. It wrote its own list of cases from the order before opening the change.

Paths: `spec` = `specs/steps-whoever-launches/spec.md`; `design`, `tasks`, `proposal`, `VERIFY` = the files of this folder; `SR` = `supervised-session-roles`, `IA` = `independent-acceptance`, `RV` = `feature-or-fix-by-vote`, each in its `spec.md`; code without a folder is in `global/scripts/lib/supervisor/`; tests are in `scripts/toolkit/tests/pieces/`.

## Methodology — 5-iteration loop (early stop allowed)

| Iter | Focus | Honest result |
|------|-------|---------------|
| 1 | Requirements against the code they extend | 7 FACT |
| 2 | The flow skills as they are written, against what the control asks of them | 6 FACT |
| 3 | Operation: other machines, cleaned transcripts, transition, ignored folders | 6 FACT |
| 4 | Proposal, design, spec, tasks, VERIFY, red tests and siblings against each other | 8 FACT |
| 5 | Stop check | 0 new FACT; 1 ALREADY and 1 UNKNOWN left |

## Consolidated matrix

Legend: **FACT** (open) | **HYDRATED** | **ALREADY** | **INFERENCE** | **REJECTED** | **UNKNOWN**

| ID | Sev | Gap | Evidence (FACT) | Status | Req |
|----|-----|-----|-----------------|--------|-----|
| G-01 | High | The order has three steps and only two are ever demanded. `run-spec` holds nothing in the code, SW5 asks only for the steps that would hold an edit, and SW8 names two. A feature can be integrated without its third step, by anybody, with every requirement met | `work_steps.py:263-268` (`'blocks': False`); spec:73-74, 132-133 | FACT | SW5, SW8 |
| G-02 | High | SW7 refuses the review that the flow produces. The reviewer must have written no file of the change, and the review phase itself writes `GAPS.md` inside the change. Besides, the brief must come from the program, and no command that writes it is named, nor a task that makes the review use it | spec:112-114; design:25-27; `.claude/skills/repasa-spec/SKILL.md`, Phase 1 (output `GAPS.md`); tasks:13, 18 | FACT | SW7 |
| G-03 | High | "Nothing changes for the sessions a supervisor opens" is false, and so are the Impact and SW6. SW7 to SW9 bind every session: files that count today stop counting. Also contradicted: SR10, SR11 ("prepared and reviewed" passes), SR16 (written by hand is only noted) and SR24 (owner and helpers outside) | proposal:22, 30-32; spec:102-109 against spec:134-135; SR:213-216, 253-256, 350-353, 490-501 | FACT | SW6, Impact |
| G-04 | High | The red tests of the change itself assert what SW8 forbids: a change whose files were just written by hand lets the product pass. An implementation of SW8 breaks them, or they push it out | `test_steps_whoever_launches.py:24-25, 31-32`; spec:137-140; 73 uses of the same two helpers in the folder of tests | FACT | SW1, SW8 |
| G-05 | High | `run-spec` does not load the first two steps: it tells a fresh subagent to *read* each skill file. Reading counts only where the tool refused, and a reading has no request where the literal order could be. So the documented way of the third step never satisfies SW8 and SW9 | `.claude/skills/run-spec/SKILL.md:99, 124, 130`; design:29-32; spec:157-160, 173-175 | FACT | SW8, SW9 |
| G-06 | High | A load is proven by its name only. The skill of each step cannot be started by the model, and the command of the same name is five lines that point to it, so the proof is the load of the pointer, whether the text was read or not. SR27 already warns of a command of the same name that is not the step | `.claude/skills/prepara-tarea/SKILL.md:4`; `.claude/commands/prepara-tarea.md`; SR:552-555; spec:132-133 | FACT | SW8 |
| G-07 | High | SW5 must know which commit arrives where, and `integrate` by design does not read its command. The design names the function that reads the commit, not how the commit is found. No scenario for a script, a squash, a rebase, a pull request, or a command that cannot be read | `integration.py:3-7`; design:20-21; spec:73-75; IA:280-288 has the cases | FACT | SW5 |
| G-08 | High | SW5 has no exemption for what is already integrated or published, or is older than the installation. Merging one integration branch into another, or pulling what another machine published, would be refused. The sibling exempts it | spec:72-75; IA:246-247, 265-268, 290-293 | FACT | SW5 |
| G-09 | High | A project without OpenSpec: the edit passes and its integration is refused, because the branch has neither a change nor a vote for small. A feature there cannot be integrated in any way | `work_role.py:553-554`; SR:282-285; spec:74-75, 87-90 | FACT | SW5 |
| G-10 | High | The step must be loaded by *an agent that wrote the change*. A session that loads it and gives the writing to a helper, which is how the flow and the rules of delegation work, is refused. "Two authors" is in VERIFY without a scenario | spec:132-135; design:29; VERIFY:12 | FACT | SW8 |
| G-11 | Med | "Whoever wrote the files" is not defined for files written from the shell, by a script or by the `openspec` command, nor what happens when no author is found. The reader of shell writes that exists is not in Reuse | design:29-32, 41-48; `shell_writes.py` | FACT | SW8 |
| G-12 | High | The search in the transcripts has a limit of time and nothing says what happens when it runs out or fails. The control lets errors through at the edit and must refuse at the integration; the hook has 10 s for everything | design:33-35; SR:503-505; `global/settings/hooks.supervision.json`; spec:75 speaks only of git | FACT | SW8, SW10 |
| G-13 | High | The support of a checkout ends with any new order of the developer or after twelve hours, while a piece is voted once. After any message to the supervisor, every helper at work in a voted fix is held, and how to declare again without a second vote is not said. Besides, his messages to a supervisor are not heard today | spec:26-28, 40-43; RV:124-126, 156; `work_gate.py:361-362` | FACT | SW2 |
| G-14 | Med | Steps done on another machine, or whose transcripts were cleaned before the first look, are held for ever: the fact is kept only here and only once looked at. Not in Limits | design:33-37; spec:167-170 covers only steps already found | FACT | SW8 |
| G-15 | Med | *Clause* has no rule: how a dictated message without punctuation is cut, what happens with attachments, greetings, or parts that belong to another piece. Two programs would give two answers | spec:173-175; design:38-39 | FACT | SW9 |
| G-16 | Med | *A requirement that no finding asked for* has no method. It rests on `GAPS.md`, whose words prove nothing, and an author can add a finding afterwards. A new order in mid-work asks for the whole review again, and that is not said | spec:113-114, 121-124; design:26-27 | FACT | SW7 |
| G-17 | Med | Commits of who coordinates are not judged today, and SW1 does not say if they are now | `work_gate.py:278`; SR:95-120; spec:6-8 | FACT | SW1 |
| G-18 | Med | Two pieces of one supervisor in the same checkout: the record holds one change, so the second one asks which it is at each edit. F4 is not true for the main checkout either, where new changes come from what the session created | design:9-10, 16-17; `work_role.py:326-330` | FACT | SW2 |
| G-19 | Med | A *passing validation* after the review: nothing says who runs it, how it is read, or what counts in a project without that program | spec:134; `.claude/skills/run-spec/SKILL.md:22` treats the lack of it as a stop | FACT | SW8 |
| G-20 | Med | A skill of this catalogue tells consumers to leave some change folders out of git. There "only what arrives counts" always refuses, and the text of the refusal cannot be followed | `.claude/skills/openspec-fix-changes-gitignore/SKILL.md:32-37`; spec:82-85 | FACT | SW5 |
| G-21 | Med | Who stays out is not declared in Scope or Limits: the usage role, without a reason; projects without a supervisor; a project in fallback mode; the cloud. The title and SW1 promise whoever does it | design:14-15, 50-57; proposal:44-48; `work_role.py:251-262` | FACT | Scope |
| G-22 | Med | Neither the start in one named project (OL11) nor the transition of SW8 and SW9 has a requirement, a task or a test. Only the review has a case for work from before | `order-ledger` spec:185-204; spec:126-129; tasks:9-20 | FACT | (proposed SW11) |
| G-23 | Med | *The transcripts of the project* is not defined. They are filed by the folder where the session was opened, so those of a worktree, of its supervisor and of the main checkout are in different folders | design:33-35; `transcripts.py:45-52` | FACT | SW8 |
| G-24 | Med | The verdict must be later than *the review*, and the flow reviews again after the code. Each later review would make the verdict older than it and hold the next edit, in the middle of the third step | spec:133-134; `.claude/skills/repasa-spec/SKILL.md`, Phase 4 and its loop | FACT | SW8 |
| G-25 | Low | SW4 asks nothing for *every* `supervisor-lock` command, and SW3 and SW5 refuse two of them | spec:65-66; spec:52, 73 | FACT | SW4 |
| G-26 | Low | Without a scenario or an entry in VERIFY: a subagent declares nothing (SW3), a step skill that is not installed, so that its refusal has no way out (SW10), a branch change and the twelve hours (SW2) | spec:47, 197-204; VERIFY:5-14 | FACT | SW2, SW3, SW10 |
| G-27 | Low | Task 1.1 is ticked as tests of SW1 to SW5 seen failing. The file has eight: six fail and two pass, and VERIFY says that parts of SW1, SW3 and SW5 are pending. `ReviewTest` and `FrameworkTest` do not exist yet | tasks:4; VERIFY:5-12; `python3 -m unittest …test_steps_whoever_launches`: 8 run, 6 failures | FACT | Tasks |
| G-28 | Low | The figures of the proposal (41 changes, 34 without the files, one with the three) have no command or date. A count of the history gives 45, 33 and 6, with these five changes and their removed files among them | proposal:10-12; count over `git log` since 2026-12-02 | UNKNOWN | Why |
| G-29 | — | The change as the first word of the request: both commands already ask for it so | `.claude/commands/prepara-tarea.md`, `repasa-spec.md` (`argument-hint`) | ALREADY | SW8 |

## Text that closes each gap

- **G-01** SW5: "For a feature, `integrate` SHALL also refuse a branch whose `run-spec` has no ready verdict in the commit that arrives." SW8: "`run-spec` SHALL be done only when it was loaded for that change after the other two, and its verdict was written after the last product commit." Scenario: a feature with two steps and the code written by hand is not integrated. Red test. The edit itself is not held by the third step: say it.
- **G-02** SW7: "The reviewer SHALL have written nothing of the change but `GAPS.md`." Name the command: "`supervisor-lock steps review <change>` prints the brief; the reviewer gets exactly that text". Task: Phase 1 and Phase 4 of `repasa-spec`, and `gaps-spec`, use it, in both trees. Scenario: a reviewer that writes only `GAPS.md` counts; one that also edits `spec.md` does not.
- **G-03** Proposal: "For every session of a supervised project the files alone stop being enough." Impact: "replaces SR10, SR11, SR13, SR16 and SR24 in these scenarios: …". SW6: "Nothing owed today is freed; SW7 to SW9 ask for more, also of these sessions". Count of the existing tests that change.
- **G-04** The helper of the tests also writes a transcript with the load, the request and the review, and its name says so. A second helper writes only the files, and its test expects a refusal. Correct lines 24-32 before the code.
- **G-05** Choose and write one. Proposed: `run-spec` starts each phase by *loading* the step with the change and the literal order in the request; its template (line 99) changes in both trees; task in section 3. Where the tool refuses, "the request SHALL be the first message of the agent that read the text, if it carries the change and each clause". Scenario: the first two steps done from `run-spec` count.
- **G-06** SW8: "A load SHALL count when the text that the host returned, or the file read whole afterwards, is that of the step: its digest is the one of the installed `SKILL.md`. The load of a command that only points to it SHALL need that reading." Scenario: the command loaded and the skill never read does not count.
- **G-07** Decision: "The commits that arrive are found as in IA8: the known forms are read before; whatever `integrate` cannot read runs, and the integration branch is compared before and after; what arrived without steps ends in an error and comes out as pending work." Scenarios: a script, a squash, a pull request, an unreadable command. One shared function with `independent-acceptance`, in Reuse.
- **G-08** SW5: "Commits already on an integration branch, published, or older than the installation SHALL NOT be asked for steps." Scenarios: one integration branch into another; a pull; the integration branch into a feature branch.
- **G-09** SW5: "Where the project has no OpenSpec tree no step SHALL be asked, as in SR12; the line of the integration SHALL say so. The vote is still asked for." Scenario and test.
- **G-10** SW8: "…the transcript of the agent that wrote the files, or of the one that launched it, directly or through another, shows the step loaded before the writing". Scenarios: the session loads and its helper writes, passes; two authors, one of them with no load above it, is missing.
- **G-11** D7: "A write is a file tool or a shell command that `shell_writes` recognises for that path. A file whose author is not found SHALL count as written by hand, and the refusal names the file and asks to write it again with the step loaded." Row in Reuse. Tests: a heredoc; the `openspec` command; a script.
- **G-12** SW8: "Past its limit, or with an error, the edit SHALL pass, noted as *not proven*, and the integration SHALL refuse, with the reason and a command that searches without that limit." Scenario for each.
- **G-13** SW2: "The support of a checkout lasts while its vote does: it ends with another branch, with growth (RV6) or when the checkout is integrated. A new message SHALL NOT end it; a new order for that checkout needs its own vote." Remove the twelve hours, or: "they ask only to confirm, without a vote". Scenario: he writes about something else while a helper works.
- **G-14** SW8: "The fact SHALL be recorded when the step ends, not when it is asked for. A change that comes from another machine without its fact SHALL be proven by a new review here (SW7), without writing the files again." Entry in Limits and scenario.
- **G-15** D10: "A clause ends in a full stop, a semicolon, a line break or a question mark; a message without them is one clause. Greetings are not taken out: they have to be there too. Clauses of another piece are those that its vote quotes. An attachment is not compared: the request has to name it." Tests for each, and for a dictated message.
- **G-16** D6: "Each requirement has a digest in the kept fact. A requirement added or changed later is answered when the reviewer's own transcript, not the file, wrote a finding with its id or text. Otherwise it needs a review of the new requirements only." Scenarios: a finding added by the author; a new clause of the developer in mid-work.
- **G-17** SW1: "SR5 SHALL also apply to the commits of who coordinates, except the end of a merge." Scenario and test.
- **G-18** Limits and SW2: "One checkout, one piece at a time. A second one in it is refused, and the text gives the command that opens a worktree." F4: "except in the main checkout, where new changes are those noted for that checkout".
- **G-19** SW8: "The program itself SHALL run the validation when the steps are looked at, with a limit of time, and keep the result with the digest. Where the program is not installed it SHALL be said and not asked for."
- **G-20** SW5: "If the folder of the change is ignored by git, the steps SHALL be read from the checkout of the branch, and the line SHALL say so." Or change that skill, so that a change with product files is never ignored. Scenario.
- **G-21** Scope, Out, with the reason of each: usage role, projects without a supervisor, fallback mode (its runs are looked at in the integration, also during the episode), the cloud. Or take the usage role in.
- **G-22** SW11: "SW1 to SW10 SHALL act only in the projects named while they are being proven (OL11). A change with a commit from before the installation SHALL keep the steps that its files proved, listed as *not proven*, until a requirement is added to it." Tasks and tests.
- **G-23** D8: "The transcripts of every folder whose sessions worked in a checkout of the same repository, and those of their subagents." Test: loaded in a worktree, looked at from the main checkout.
- **G-24** SW8: "The review that has to come before the verdict is the first one of the specification that is there. Later reviews of the same specification SHALL NOT ask for another verdict." Scenario: the review after the code.
- **G-25** SW4: "…and the `supervisor-lock` commands that only read or coordinate".
- **G-26** One scenario each: a subagent that declares is refused; a step that is not installed says what to install and holds nobody for ever; another branch in the checkout.
- **G-27** Open 1.1 again, or cut it to the six tests seen failing, with their output; the rest goes to 1.2.

## Useful casuistics (documentation, not always new REQ)

- A reviewer that shares the model and the brief with the author can agree with it and be wrong. SW7 proves that it is another agent, not that it looked hard.
- A load made to obtain the proof, followed by files copied from elsewhere, passes. The proposal says so in Risks; the acceptor is the control for it.
- The text of a skill read with a shell command does not count (SW8 speaks of the lines the host returned); the refusal should say it.

## Out of v1 (does not block APPLY)

- Whether each phase was done well.
- A merge made outside `integrate`, that `independent-acceptance` takes (IA8).

## Verification (this document)

- **Verified:** every line cited was read; `openspec validate steps-whoever-launches` passes; the test file was run alone.
- **Not verified:** how long a search over all the transcripts of a real project takes; the exact record the host leaves for a skill that a subagent loads; the figures of G-28; the whole test suite was not run.

## Pending count

| Metric | Count |
|--------|------:|
| FACT pending hydrate (`/mejora-tarea`) | 27 |
| HYDRATED (spec OK; `/aplica-tarea` only) | 0 |
| Non-blocking (INFERENCE / REJECTED / ALREADY / UNKNOWN) | 2 |

Gaps pending (mejora + apply): 27
