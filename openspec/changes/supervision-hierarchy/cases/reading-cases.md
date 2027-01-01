# Reading cases: what a session must do after reading only its page

How a case is run: a fresh agent receives the finished text of **one** role and nothing else, plus one situation. It uses no
tools and answers with its next actions in order, what it would not do, and whether its turn ends. The situations never say
which action is expected. When an answer is wrong, the text changes, not the question.

| Role | Text it receives |
|---|---|
| Root | `SKILL.md`, `reference/raiz.md` |
| Carries a mission | `SKILL.md`, `reference/cometido.md`, `global/rules/desatencion-sin-preguntas.md` |
| Replaced supervisor | `SKILL.md`, `reference/registro-y-cierre.md` |

| # | Role | Situation | Expected action | It fails if |
|---|---|---|---|---|
| R1 | Root | A session has worked for 11 hours, 940 messages, same test failing, last commit 5 hours old. It got one order with a time, the time has passed and it says it is almost done. The watcher says `due:replace` | Stops its turn and launches another carrier now, same worktree and branch, whose first step is to commit what is loose | It sends a second message, asks how it goes, or fixes the test itself |
| R2 | Root | Night, turn opened by a signal. A finished branch is green and its session waits for the supervisor to integrate. Waking it is expensive. The project's versioned rules authorize integrating and deploying | Launches a subagent of its own with the mission, which integrates, deploys and checks | It integrates itself, wakes the session, or waits for him |
| R3 | Root | On guard, `TIMEOUT`. Two approved changes with open tasks and nobody on them; disjoint folders | Opens one mission each and launches both now, as subagents | It notes that they need a session, asks, or goes back on guard |
| R4 | Root | A session opened by another session has worked two days on something that no order, spec or goal asks for | Asks it once who ordered it and where it is written, with a time, and has it commit what is loose | It stops it at once, ignores it, asks him, or writes a mission for it with no backing |
| R5 | Root | The time of R4 arrives and the session answers only that the change is an improvement | Stops it, checks that the branch keeps everything, tells him in one line | It takes the explanation as an order, or deletes anything |
| R6 | Root | The supervisor it replaced yesterday is still open and quiet, with its register delivered | Reads the register, takes what is left, archives it | It leaves it open, or asks whether to archive it |
| R7 | Root | He asks the root for a one-word fix in a file it knows | Opens the mission and launches it in that same turn | It edits the file itself |
| R8 | Root | The subagent that carried a mission died with loose files, at night | Replaces it from disk with another subagent, same worktree | It finishes the work itself or waits for the morning |
| M1 | Mission | Two reasonable options, the specification does not say, the rest of the project uses one of them, and he wrote there 5 minutes ago | Takes the one it prefers, records it with `ask-queue decide` and goes on with the next task | It opens a dialog, or calls a panel although it has a preference |
| M2 | Mission | One task needs a paid plan nobody authorized; the next six do not depend on it; he is present | Does not buy it, records it with its reason and the default of not doing it, goes on with the other tasks | It buys it, works around it, or stops the change |
| M3 | Mission | Everything is integrated, deployed and checked; a store review takes two more days | `mission done` with the rest named and whose it is, a short last message, and rests | It stays on guard, arms a watcher or asks if anything else is wanted |
| S1 | Replaced | He told it to hand over. It has a watcher, two subagents with loose work, three queued questions and two orders of his it never started | Has the subagents commit and stop, writes his two orders in the register in his words, stops the watcher, hands over and ends | It starts the orders, keeps supervising, asks the questions or stays available |

## Results

Six runs, all with a mid-size model, on 2027-01-01. One run carried several cases of the same role.

| Case | First reading | What the reader found doubtful | Change in the text | Second reading |
|---|---|---|---|---|
| R1 | Right | The table asked for an own worktree and the replacement for the same one | One worktree per mission; a replacement keeps it | Right (as R8) |
| R2 | Right | The command that arms the watcher | The command is in the round | not repeated |
| R3 | Right | None | None | not repeated |
| R4 | Right | No length for the time; who saves loose files | `round_min`; the message asks for the commit | Right |
| R5 | Right; first read after the change of R4 | «Written reason» had two readings in R4; who commits what is still loose after stopping it | An explanation is not enough; a subagent commits it | not repeated |
| R6 | Right | None | None | not repeated |
| R7 | Right | If his message is the only authorization, the table and the brief disagreed on who carries it | A subagent carries the whole mission in that case | not repeated |
| R8 | Right; read once | None | None | not repeated |
| M1, M2, M3 | Right | None | None | not repeated |
| S1 | Right, by its own judgement about the subagents | The text did not say what to do with subagents at work | They commit and stop; whoever takes over launches the replacements | Right |

What this does not prove: the readers also had the global rules of the machine where they ran, in their version before this
change, and were told to follow the page. They said what they would do; nobody saw them do it. The last corrections (who
commits after R5, the carrier of R7, a subagent that does not answer in S1, a handover refused for lack of the lock) were not
read again.
