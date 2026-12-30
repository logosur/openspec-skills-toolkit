# Design — independent-acceptance

## Facts

- F1 The first user record of a subagent's transcript is the prompt it was launched with. Its `meta.json` holds the type
  (`fork` for one that inherits a conversation), the call that launched it and its depth. Messages of another agent reach it
  with `origin.kind` `coordinator` or `peer`. A compaction adds a user record that begins «This session is being continued».
- F2 `supervisor-lock integrate` runs any command under a mutex and does not read it. `release` already refuses with 6.
- F3 `supervised-skills-gate` runs before every shell call; its two controls fail open. `shell_writes` reads the commits and
  folders of a command without running it.
- F4 Work that no agent parked reaches the supervisor through `backlog_state`: the watcher announces it, the guard is refused
  over it and `backlog` lists it. `usage-watch` findings already come in that way.
- F5 A cloud run brings back its exit code, its commit and one line per test.
- F6 Places that settle for a green run or for boxes, and none that asks whether the tests would notice a fault:

  | Where | What it asks |
  |-------|--------------|
  | `40-openspec-safe-apply` | the most specific check first; «tests relevant to the change pass» |
  | `run-spec`, P5 and P6; `references/tests.md` | the narrowest command; exit 0 |
  | `ejecuta-tests-reporte`, `00-openspec-stack-agnostic` | the narrowest command |
  | `multiagente` | the narrowest reliable checks; the main agent owns the verdict |
  | `finaliza-spec`, `run-spec/gate.py` | artifacts, gap count and ticked boxes |
  | `verifica-tarea`, `comando-verificar` | executed evidence for each scenario, judged by the agent that runs it |
  | `harness-spec` | an independent reviewer, optional, whose verdict is a file that only has to exist |

  The `.cursor` copies say the same.

## Reuse

| Piece | Domain or common | Where searched and found | Decision |
|-------|------------------|--------------------------|----------|
| Reading transcripts, locks, shell commands, his words | domain | `supervisor/transcripts`, `work_role`, `shell_writes`, `human_turns` | reuse |
| Steps of a change | domain | `steps-whoever-launches` D4 | reuse |

## The chain

| Level | Answers for | Checked by | When it does not answer |
|-------|-------------|------------|-------------------------|
| Order | what is wanted, in its own words | the ledger, that keeps it open until it is accepted | it is raised as pending work, with a commit or without (`order-ledger`, OL1) |
| Supervisor | that each order becomes a piece and a request | the gate, which knows no exception for it | the control that revives supervisors |
| Orchestrator | the split into small tasks | the acceptor, against the literal order | stalled-work control of the supervision |
| Implementer | code, tests, red first | the acceptor and the three figures | the same control |
| Acceptor | the verdict, item by item | the gate, against its transcript; two critics for a feature or an order that came back | the request is raised as pending work (`order-ledger`, OL7) |
| Gate | that the record matches the facts | its own tests, and a person in a real session | a check that fails refuses (IA8) |

## Decisions

- D1 **Independence is read, not said.** The tool writes the brief; the acceptor's first message has to be that text. So the
  one who launches it cannot add an explanation, and any agent can launch it, the supervisor included.
- D2 **The digest of the record is printed by the acceptor's own command** and has to be in its transcript. A record edited
  or written by somebody else has a digest nobody printed.
- D3 **Private state.** Orders and records live in the user's state folder, never in the repository.
- D4 **A range is accepted, not a commit alone.** Every commit between the integration branch and the tip has to be in an
  accepted range, be a clean merge, bookkeeping or an exemption.
- D5 **The verdict is computed.** The acceptor gives lines; accepted, accepted with pending checks, or rejected comes out.
  A verdict that is refused for its form is not a rejection and may be sent again.
- D12 **What moves a branch is recognised in the command, and what escapes is found by looking at the branch.** The first is a
  short list (IA8). For the second, the tips of the integration branches are noted at the installation and at every check:
  local commits without acceptance come out as pending work, whatever program made them. Published ones made on
  another machine are only counted, because records stay on the machine that made them (D3); the reflog tells which.
- D13 **The host lets a call pass when a hook dies.** So the check stops by itself before that time and refuses, and an error
  in it refuses; only for the commands of the list.
- D16 **The request takes the messages of his from the vote** of the piece (`feature-or-fix-by-vote`), and adds those he
  wrote in that session until the commit. The author does not choose them.
- D15 **A text for agents is not proven by reading it.** That is how a rule was closed without anybody seeing it work. Either
  an agent uses it, or the item is pending with a deadline.
- D10 **A control that closes work fails closed**, and only on the few commands that close work. Everything else passes.
- D17 **Critics do not vote on taste.** Each has to leave at least one command of its own on the result. Three that agree
  decide at once; otherwise they discuss once and the majority decides (D20). That is a decision taken for this change; the
  strictest of the three was the other option, and one wrong critic could have stopped everything.
- D18 **A small fix is checked after it is integrated.** It goes direct, by decision; what waits is the word «done». The cost
  is that a bad small fix can be on the integration branch until its check. A program cannot launch an agent, so the
  integration opens the request and says so, and the pending work raises it until somebody answers.
- D19 **A critic that reads the verdict first inherits it.** So the command keeps the verdict back until the critic has
  registered its cases, and the gate checks that order in its transcript.
- D20 **The discussion goes through the program.** What one says to another is a text that `acceptance` writes from their
  recorded findings. Any other message to one of them voids it (IA1). One exchange, because a longer one ends in fatigue, not
  in agreement.
- D21 **The ledger is written first and the acceptance is an interface for it**: an id of an order, a result, a verdict, a
  moment. The ledger does not know how a verdict is reached.
- D22 **What a result without a commit is.** The text delivered, as it is in the transcript, or the paths and commands that
  show the state, with a digest of what they gave when it was offered. The acceptor sees it again with its own hands.
- D11 **Interpretations taken**: ticks, the state column of `VERIFY.md`, `RUN-LOOP.md` and the move to the archive do not void an acceptance; a merge whose
  conflicts were solved by hand needs its own.

## Limits

- Whoever can write the transcripts of the machine can forge an acceptor. The gate stops a shortcut, not an attack.
- It is not proven that the evidence of real use is good, only that it happened, that it was not a test run nor a read, and
  that the text cited came out.
- A merge made by a program the gate cannot read is found after `integrate`, or at the push, not before.
- What an agent tells a person is found afterwards (`order-ledger`, OL3), not prevented.
- Three agents can be wrong together. They share the model and the order; they do not share the conversation.
- Work of another machine that is already published is counted and listed, not stopped.
