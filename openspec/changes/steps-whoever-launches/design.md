# Design — steps-whoever-launches

## Facts

- F1 `work_role.Session.outside` is true for the owner of a lock, a helper session, the usage role and a run without a
  conversation. `concerns()` is false for all of them, so `_Change` drops their files before `judge` sees them.
- F2 A payload of a subagent carries the id of its session and an `agent_id`. The session decides; `judge(subagent=True)`
  only lets one at work go on when a new order waits.
- F3 The record holds one change (`slug`, `home`). A supervisor has several pieces at once, so one record cannot hold them.
- F4 `judge` reads the signals of the checkout (feature branch, new change). In the main checkout the new change is the one
  its session created, so there the record has to name it (D2).

## Decisions

- D1 `Session` tells `outside` apart in two: `coordinates` (owner or helper session) and the rest (usage role, headless
  run). The first are concerned by the control; the second stay out.
- D2 For who coordinates, `ids` for a place are one id made from the path of the checkout. Everything below (`read`,
  `change`, `settle`) stays the same.
- D3 `role support` and `role feature` typed by who coordinates act on the checkout of the current folder. The refusal
  `_by_itself` applies as it is.
- D4 The check of the integration is one function that reads the files of the arriving commit with git, without a checkout.
  `integrate` calls it today and the acceptance gate reuses it. The commit comes from the command when it is a merge, a push,
  a rebase or a cherry-pick that `shell_writes` can read; from `--bringing` otherwise. Afterwards the tips of the integration
  branches are compared with what was said.
- D5 The end-of-turn comparison is not extended to who coordinates: it compares the worktrees of one session's own turn, and
  the helpers of a supervisor outlive it. What a program writes there is found at the integration.

- D6 **The review of the steps is read, not believed.** `supervisor-lock steps brief <change>` writes the brief, with the
  digest of each requirement; `repasa-spec` launches its reviewer with it. The program finds in the transcripts the agent that
  got it, the `GAPS.md` it wrote and that it changed nothing else of the change. Afterwards it compares requirement by
  requirement: new, or changed and not in the `Req` column of a finding, is not reviewed. A second brief carries only those.

- D7 **What proves a step is the transcript of whoever wrote the files.** A load is a `Skill` call without error; the host
  adds a record with `sourceToolUseID` and the text of the skill with its arguments. The first word of the arguments is the
  change. A skill typed by a person as a command leaves its name and arguments too. Where the tool refuses, reading the
  whole skill file counts, by the lines the host says it returned.
- D8 The hook that sees each `Skill` call, also of a subagent, notes where to look (session, agent, call). The note is a
  pointer and proves nothing. Without it, the transcripts changed since the folder of the change exists are searched: those
  of the main checkout, of each of its worktrees and of the session that supervises, with their subagents. Two seconds at an
  edit, sixty at the integration and in `supervisor-lock steps`.
- D11 **Validation**: the program runs `openspec validate` itself, once for each version, in `steps` and at the integration.
  Without that command it checks that each requirement has a scenario, and says that it was not validated.
- D12 **The third step** is proven like the others: `run-spec` loaded and read, and its `RUN-LOOP.md` written afterwards with
  a verdict. It holds the integration, not the edit, because the code is written inside it.
- D13 **The texts of the flow change with the control.** `run-spec` told a subagent to read the first two steps: now it loads
  them, with the order. Both step skills say that the literal order goes in the request and that the reviewer writes
  `GAPS.md` and nothing else.
- D14 **The specification is compared with the order before the code** (SW12). Today the first comparison is that of the
  acceptor, when all is built. Two short agents, for a feature only:

  | Who | Gets | Gives | When |
  |-----|------|-------|------|
  | reader of the order | the message, and nothing else | the cut (`order-ledger`, D15) and the readings | before `prepara-tarea` writes |
  | reader of the specification | `proposal.md` and `spec.md`, without the table of answers | what the developer will be able to do, and what will not be done | after the hydration |
  | reader of the order, again | what the other one wrote | missing, extra, misunderstood, clause by clause | then |

  `supervisor-lock steps order <change>` and `steps reading <change>` write their briefs; who they are and what they opened is
  read in their transcripts, as in D6. A reader of the order that is gone is replaced by a new one with the message and the
  cut. The comparison is made once, and once more for what changed; then the panel.
- D15 **Two tables.** `steps answers <change> --from <file>` takes requirement, clauses, mark, words and reason, checks them
  and keeps them in the private file. In `proposal.md` it writes `## Answers`: requirement, numbers of clauses and mark. It
  takes the place of any retelling of the order there. A change of either is noticed by the digests of D6.
- D16 **What lets something out**: a stretch of his words; a decision of his in the register of the project; or the number of
  the piece that will do it. That it is difficult, long or risky is none of them.
- D17 **The brief of the review asks four things more**, without another agent: what somebody who had to build it would have
  to guess; what is the least that would make each requirement pass without doing the work; which texts contradict each other
  since the last correction; and a row for each check made, also for those that found nothing. The program refuses a launch of
  the reviewer that adds anything to the brief.
- D9 What was found is kept with the digest of the specification, because transcripts are cleaned. A kept fact stands when
  its transcript is gone; an edited one does not count.
- D10 The words compared are those of the vote of the piece, or of the message where he said the role, in one block. Spaces,
  quotation marks and the backslashes the host adds do not count; anything else does. They are read in the call, not in the
  text of the skill, that the host rewrites. An attachment is named by the request.

## Reuse

| Piece | Domain or common | Where searched and found | Decision |
|-------|------------------|--------------------------|----------|
| Who may change the product | domain | `work_role.py`, `work_gate.py` | extend |
| Steps of a change | domain | `work_steps.py` | reuse; add reading from a commit |
| Finding a loaded skill | domain | `transcripts.skill_loads_after`, `child_skills` (control: finds the loads of this very change) | extend: arguments, subagents |
| Who wrote a file from the shell | domain | `shell_writes.changes` | reuse |
| Comparing a specification with what was asked | domain | searched in fourteen projects of the same kind; see the table below | take ideas, write our own |
| Digest, private file with a lock | common, a few lines | `util.write_json_atomic`, `hashlib` | reuse |

Ideas taken; no text nor code was copied, so there are no notices to keep. All are instructions to an agent in those projects;
here a program checks what they leave.

| Outside file | Taken | Left out and why | Where it goes here |
|--------------|-------|------------------|--------------------|
| https://github.com/gmickel/flow-next, MIT, `22f0eafdb3bcdb1eb6635cf5e39118f66b378488`, `plugins/flow-next/skills/flow-next-capture/phases.md` | each requirement says whose words it is; what was added is counted | the mark is not believed: the words are looked for | SW12, D15 |
| https://github.com/bmad-code-org/BMAD-METHOD, MIT with a notice on its name, `2047f07bc848a1f92fa28790237092cf3d260427`, `skills/method/bmad-build-auto/step-02-plan.md` | list the readings that give different results | stopping to ask: here the documentation or the panel chooses | SW12, D14 |
| https://github.com/google/elephant-goldfish-model, Apache-2.0, `b3f67f34b64fa86fee6fb5998915a2f1fb5cb496`, `agents/comprehension.md` | a reader that never saw the order tells what the text proposes | — | SW12, D14 |
| https://github.com/open-gsd/gsd-core, MIT, `744bc3b402a930e9331ed815a1326e561a632ac5`, `agents/gsd-verifier.md`, `gsd-core/references/planner-source-audit.md` | the order fixes the scope; difficulty puts nothing off | exceptions by a similar text | SW12, D16 |

## Limits

- The two readers share the model with the author and can share its mistake. The comparison makes a wrong reading less
  likely; the acceptor compares the result with the order again.
- Whether a paraphrase is faithful is judged by the reader of the order, not by a program.
- Whether an agent obeys the text of a skill when the request pushes against it is measured outside this change.

- That a phase was carried out is seen by what it leaves (a review by another agent, a validation, files written later), not
  by its quality.
- A run without a conversation leaves no transcript here. It can write the code, not the steps: they are done before.

- The fact is kept on the machine that saw it. A change that arrives from another one loads its steps again (SW10).
- A headless run is not held at the call. Its work is found at the integration.
- `integrate` is where a supervisor merges. A merge made around it is covered by `independent-acceptance` (IA8).
