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
| Line and branch coverage, subprocesses included | common | coverage.py 7.18 (`patch = subprocess`, contexts, lcov) | use |
| Fault injection for Python | common | cosmic-ray 8.10 (works on any file, git filter); mutmut (imports packages, not scripts); own sampler | use cosmic-ray operators; the runner only picks lines, tests and order |
| Format of the fault report | common | `mutation-testing-elements`, written by Stryker and Infection; pitest through a converter | read it |
| Format of the coverage report | common | lcov and Cobertura, written by PHPUnit, Jest, Vitest, Kover, coverage.py | read both |
| Heavy runs | domain | `cloud-tests`, `heavy-job` | use |
| Reading transcripts, locks, shell commands, his words | domain | `supervisor/transcripts`, `work_role`, `shell_writes`, `human_turns` | reuse |
| Steps of a change | domain | `steps-whoever-launches` D4 | reuse |

## The chain

| Level | Answers for | Checked by | When it does not answer |
|-------|-------------|------------|-------------------------|
| Order | what is wanted, in its own words | kept literally in the request | an order without a request is stopped at the integration |
| Supervisor | that each order becomes a piece and a request | the gate, which knows no exception for it | the control that revives supervisors |
| Orchestrator | the split into small tasks | the acceptor, against the literal order | stalled-work control of the supervision |
| Implementer | code, tests, red first | the acceptor and the three figures | the same control |
| Acceptor | the verdict, item by item | the gate, against its transcript | the request is raised as pending work (IA15) |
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
- D6 **A test counts when it notices a fault.** Only those raise the figures. That discards tests without assertions without
  reading their source. The acceptor names the tests of each item and scenario; the report says what they noticed.
- D7 **A project gives one command.** It gets the base, the commit and a folder, and leaves `mutation.json` and the coverage
  (`coverage.lcov` or `cobertura.xml`) **of the tests that noticed a fault**, and the toolkit does the sums on the changed
  lines. A merged report cannot be split by test, so the toolkit crosses the two: a line said to be run whose faults no
  counting test reached is not counted.
- D12 **What moves a branch is recognised in the command, and what escapes is found by looking at the branch.** The first is a
  short list (IA8). For the second, the tips of the integration branches are noted at the installation and at every check:
  local commits without acceptance come out as pending work, whatever program made them. Published ones made on
  another machine are only counted, because records stay on the machine that made them (D3); the reflog tells which.
- D13 **The host lets a call pass when a hook dies.** So the check stops by itself before that time and refuses, and an error
  in it refuses; only for the commands of the list.
- D14 **The result of a cloud run travels as test lines** (F5): the measure writes a JUnit file with one line for each figure
  and survivor, that the runner already publishes. `cloud-tests` does not change.
- D16 **The request takes the messages of his from the vote** of the piece (`feature-or-fix-by-vote`), and adds those he
  wrote in that session until the commit. The author does not choose them.
- D15 **A text for agents is not proven by reading it.** That is how a rule was closed without anybody seeing it work. Either
  an agent uses it, or the item is pending with a deadline.
- D8 **Red run in a clean copy**: the tests of the commit over the product of the base. It proves that the tests need the
  change. It does not prove that they were written first; the record says whether a commit with only tests came before.
- D9 **Raising a late check through the pending work (F4)**: the watcher then raises it with no change of its own, the guard
  is refused over it, and it cannot be parked.
- D10 **A control that closes work fails closed**, and only on the few commands that close work. Everything else passes.
- D11 **Interpretations taken**: ticks, the state column of `VERIFY.md`, `RUN-LOOP.md` and the move to the archive do not void an acceptance; a merge whose
  conflicts were solved by hand needs its own.

## Limits

- Whoever can write the transcripts of the machine can forge an acceptor. The gate stops a shortcut, not an attack.
- It is not proven that the evidence of real use is good, only that it happened, that it was not a test run nor a read, and
  that the text cited came out.
- A merge made by a program the gate cannot read is found after `integrate`, or at the push, not before.
- What an agent writes in prose to a person is not controlled. The registers call the piece open.
- Percentages are of the faults the tool knows how to inject.
