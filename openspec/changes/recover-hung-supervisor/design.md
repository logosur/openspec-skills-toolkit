# Design — recover-hung-supervisor

## D1. The shape

| Job | Who | Never |
|---|---|---|
| Observe | `supervision-inventory` | acts |
| Examine and decide | `recovery`, a program without a model | trusts words; looks for hung supervisors by itself |
| Act | the task `reanimar-supervisoras`, a new session each time | chooses whom, when or with what text |
| Judge the result | `recovery`, from the timer of the machine | is the one who acted |

## D2. What the application lets us do

Read in the installed application (its code) and in the transcripts of one machine, 2026-12-30.

| Id | Label | What | Consequence |
|---|---|---|---|
| A1 | FACT | `stop_session` interrupts the turn of another session. If it does not acknowledge in about a second and a half, a local session's process is ended | the only stop there is; background work may go with the process |
| A2 | FACT | It does nothing when the session is at rest, archived or starting; waits for a person; or holds a message that the owner typed there | each answer is an outcome of its own (D6) |
| A3 | FACT | In real stops the turn ended in 0 to 5 seconds, a running command included | the end can be proven within a minute |
| A4 | FACT | After a stop the session stays still until a message arrives: 27 minutes in one case. With one, it worked again in seconds | a stop alone recovers nothing |
| A5 | FACT | Once, a stop and a message gave no step in 15 minutes | delivered is not recovered |
| A6 | FACT | Once, three stops in a row failed after 10 minutes each, before being executed. Cause unknown | the attempt is written before the call |
| A7 | FACT | A message to a session in a turn waits for the running tool call | a message alone does not recover it |
| A8 | FACT | `start_session` refuses in a run without a person; `clear_session` serves only oneself and one's children; `archive_session` refuses a session that works | no successor can be opened: the same session goes on |
| A9 | FACT | Of 1,805 runs of the waking task, none has called `stop_session` | nobody has seen it from there |
| A10 | INFERENCE | From a run in bypass mode it asks nobody: the text of the tool and the code agree | proven only by the provoked failure (`VERIFY.md`, P-01) |
| A11 | FACT | A stopped supervisor believed that the owner had interrupted it, and waited | the message says who stopped it, and why |
| A12 | FACT | A background command outlived the stop. In one case the helpers did too, until their session ended them | what was running may go on: look before launching it again |
| A13 | UNKNOWN | Whether helpers always outlive a stop | they are saved and named in both cases |
| A14 | FACT | A session that answers within an hour of its last step is not cold: the approval of expensive wakes does not hold it | to recover early is also cheap |

## Reuse

| Piece | Domain or common | Where it was searched and what was found | Decision |
|---|---|---|---|
| Whether to stop, when it counts as recovered, what is told | domain | — | own |
| Finding a hung supervisor, its limits, telling the owner again | domain | here: `supervision-inventory`, D7, D8 and D10 | reuse; no second detector |
| Turns, dialogs and steps of a transcript | domain | here: `transcripts.waiting_on_human`, `conv_records` | reuse |
| The process of a session, with its start | domain | here: `census.process_alive`, `revival.live_hosts` | reuse |
| Whether the owner is there | domain | here: `human_turns.last_human_input` | reuse, with the fix of D8 |
| A git operation that is running | domain | here: `recycle.git_blocker` looks for the files of an open operation in every checkout | reuse to list them; it does not say whether something runs, so the process tree does (D4) |
| A deploy that is running | domain | here: `fallback-gate`, `deploy_lock_held`; key `deploy_lock_paths` | move that reader to the package and use it from both |
| Sending one exact text once | domain | here: the plan of `revive.json`, `message_sha`, the message gate | reuse: a new kind of entry |
| Usage limit, pause, reserve mode, standby, memory, approval of cost | domain | here: `providers`, `memory_gate`, `resume_admit` | reuse, unchanged |
| Which commands integrate or deploy | domain | here: `shell_writes` reads shell; `protected_branches` and `deploy_patterns` of the reserve mode | reuse; one more field |
| Restarting what hangs, with a budget | common | platform: systemd (`Restart=`, `StartLimitBurst=`) restarts its own units, and a session of the application is not one; library: `tenacity`, `backoff`, retry a function in one process; projects: Gas Town and the study below | own, with ideas |
| Atomic write, lock file, desktop notice | common | here: `util.write_json_atomic`, `lock.Store`, `providers.notify` | reuse |

### What is taken from other repositories

Ideas only, written again in Python. No code, rules, data or tests are copied, so no notice has to be kept.

- **Source:** https://github.com/gastownhall/gastown, MIT, `c781c1204077a55db0f0a5413293d518ca69ee43`
- **Source:** https://github.com/Yeachan-Heo/oh-my-claudecode, MIT, `f9a1e580ad60`
- **Source:** https://github.com/NousResearch/hermes-agent, MIT, `0443a25e69ce`
- **Source:** https://github.com/stablyai/orca, MIT, `e4f6d84a730b`

The last three were read in a study made for this work, which gives their commits shortened.

| Outside file | Taken | Left out, and why | Where it goes here |
|---|---|---|---|
| gastown `internal/daemon/daemon.go`, `internal/daemon/restart_tracker.go` | a budget kept on disk; the usage limit is a pause and spends nothing | proof by "the session exists"; a brake that stays until somebody clears it by hand | `rules.py`, `record.py` |
| gastown issue 4954 | what to avoid: the brake turned off looking as well as acting, with nothing but log lines | — | D7 |
| oh-my-claudecode `src/team/recovery-saga.ts` | unknown means that nothing is replaced; each step is written; "not known" is an outcome | its new worker that starts gated: here the same session goes on | `record.py`, D5 |
| hermes-agent `agent/turn_liveness.py` | the stop is tied to what was observed and checked again under a lock | — | `--begin`, D5 |
| orca `worker-terminal-process-exit-proof.ts` | the end is proven from the machine, not from the answer | — | D5 |

## D3. Modules

`global/scripts/lib/supervisor/recovery/`

| Module | Its job, in one sentence |
|---|---|
| `rules.py` | Says, from facts and the time, what the examination finds, what an answer means and whether an attempt has succeeded. |
| `facts.py` | Reads the facts of one supervisor. |
| `record.py` | Keeps the attempts; the only writer of their file. |
| `texts.py` | Writes the message and the notices. |
| `run.py` | Serves the command, the waking task and the timer. |
| `post.py` | Says whether a session or a helper still acts for its post. |

`rules` and `texts` are functions of their arguments. A test reads the imports. No module of the package is imported by one that it
imports: it must not join the import cycle that `supervision-structure` measures.

## D4. The examination

The row comes from `inventory --hung --json`. Only `reason: quiet` leads to a stop.

| Row | What is done |
|---|---|
| `quiet` | the examination below |
| `no-product` | it moves, so it is not stopped: one message asks what is missing. Without a result `result_min` later, the owner |
| `approval` | the application does not stop a session that waits for a person: the owner |
| `dead` | `revive`, as today |
| `vacant` | the owner |

Findings, in this order. The first one that holds decides.

| Finding | Evidence | Then |
|---|---|---|
| `quiet-ordered` | project in pause, reserve mode that covers it, machine on standby | nothing; the inventory does not climb either |
| `unreadable` | a fact could not be read | not stopped; the owner |
| `went-on` | a step later than the row's, another process or start, or not in a turn | not stopped; the row closes by itself |
| `usage-limit` | the account has no usage, or it is not known | not stopped; looked at again |
| `service-down` | the service of the model does not answer | not stopped; looked at again |
| `person` | open dialog, or a permission asked | not stopped; the owner |
| `owner-here` | the owner wrote there within `presence_min` | not stopped; looked at again |
| `handover` | a recycle, a change of account or a relay in course | not stopped; looked at again |
| `working` | below the process of the session, something runs that merges, rebases, pushes, deploys or holds the deploy lock; or a test or build within its limit; or a helper with a step in the last 14 minutes | not stopped; looked at again |
| `another-first` | another recovery on the machine has not ended | waits for it |
| `budget` | D7 | not stopped; the owner |
| `hung` | none of the above | an attempt |

- "Looked at again" is in the next run. The row keeps its age, so the owner hears at his step however often it is put off.
- **An open merge that nothing executes does not hold.** Its files stay where they are and the message names the checkout. If
  that held, a supervisor that hung in the middle of a merge could never be recovered.
- A merge of another session does not hold: stopping the supervisor does not touch it.
- With several supervisors hung, `service-down` and `another-first` keep one common cause from turning into many stops.

## D5. The attempt

| Step | On disk before it | Who | What |
|---|---|---|---|
| 1 `planned` | the row, the finding | `revive` | gives the task the identifier and the command to begin with |
| 2 `saved` | what would be lost: the open order, background work, helpers, open git operations, changed files by checkout | `recover <id> --begin` | |
| 3 `stopping` | process, start and last step, all read again now | the same command | prints `STOP <session>`, or why not |
| 4 `stopped` | the answer, and the proof from the machine | the task stops; `recover <id> --answer "<text>"` | the turn ended after step 3: the process is not in a turn, or is gone or new. Up to `stop_proof_s` (60) |
| 5 `sent` | the text and its digest | the same command prints it; the task sends it; `revive --sent` | |
| 6 `ended` | the verdict | the timer, or `recover <id> --prove` | D6 |

- **A run that dies.** An attempt whose step is older than `step_max_min` (15) is taken up by the next run, by evidence: a turn
  that ended is sent its message; one that did not end is an outcome. The stop is never called twice in one attempt.
- **Never left stopped.** From step 4 the message is owed. It goes out even if the switch was turned off, the budget ran out or the
  project's other reasons to be woken changed. A pause ordered by the owner is the only thing that holds it, and he is told.
- **One text.** While an attempt is open, `revive` plans nothing else for that supervisor.
- **A step in between.** If the supervisor gave a step between 3 and 4, that is recorded as `false-stop`: it is counted, told to the
  owner, and the message says so. The window is the seconds between two commands; it cannot be closed from outside.
- `--begin` refuses without a plan of the last 15 minutes. The stop of the task is checked against step 3 (D9).

The message starts with the marker that the gates know. It says that the task stopped the turn, not the owner; since when there was no
step and in what; what was running, one line each, and to look before launching it again; the git operations left open;
and to take the census, set its watcher and go on. At most 2,500 characters: the rest is in `recover --show <id>`.

## D6. Outcomes

| Outcome | When | Then |
|---|---|---|
| `recovered` | a finished order of its own later than the message, within `moving_min` (10); and, within `result_min` (25), a product or its own turn ended with its new watcher asking | closed; one line in the report of the supervisor |
| `still` | no order of its own in `moving_min` | the owner, at once |
| `no-result` | it moves and `result_min` passes without a result | the owner; not stopped |
| `not-stopped` | the application says that a person is expected, or that it holds a typed message | the owner |
| `not-executed` | the call failed, or the proof did not come in `stop_proof_s` and the process is the same | the owner; does not count for the day |
| `went-on` | the application says that it was at rest, or it moved | closed |
| `unknown` | an answer that is not in the table, a file that cannot be read | the owner |

A text without an order is no step. What the supervisor says is recorded and decides nothing.

## D7. The budget

Keys of `recovery`, all with a test of their limits:

| Key | Value | Why |
|---|---|---|
| `gap_min` | 60 | the second attempt meets another moment, not the same one: what failed for load or service has passed |
| `day_max` | 3 | the third repetition asks for the cause |
| `moving_min`, `result_min`, `stop_proof_s`, `step_max_min` | 10, 25, 60, 15 | they fit in the hour: 30 + 2 + 25 = 57 |

- The study proposed one recovery in 24 hours. **Not adopted:** a supervisor that hangs twice in a night would stay down until
  morning, and a stop costs one turn. The second one acts **and** tells the owner; the third also puts in its message that the cause is
  to be found; the fourth is not made.
- The brake is an alarm: the owner is told by the inventory until he acknowledges it. The examination goes on, and says what it
  would do. It ends by itself when the oldest attempt is 24 hours old, or with `recover --rearm`, accepted only where the owner wrote.
- After a failed attempt the owner knows. A new one is still possible after `gap_min`, within the day.

## D8. The owner's sign of life

The application writes "interrupted by user" for any stop, without an author (E5). For `presence_min` after a recovery the
readers of presence would believe that the owner is there: dialogs would open for nobody, and nobody would write to that session.
`last_human_input` leaves out an interruption that falls between step 3 and the end of step 4 of a recorded attempt of that
session. Any other interruption counts as today.

## D9. Who holds the post

Checked first, as asked: no gate looks at it (E4). `beat` alone answers that the lock is not theirs.

- `reclaim` keeps in the lock whom it replaced (`former`: session and time, the last five). Taking the post again takes one out.
- `post.py`, called from `supervised-skills-gate`, refuses to a session in `former`: merging in a protected branch or pushing to it,
  `gh pr merge`, `supervisor-lock integrate`, a deploy command, and a message to a session that is not the present supervisor.
  It does not refuse writing, committing, pushing its own branch, or anything where the owner wrote within `presence_min`.
- The same for a helper that a recovery left behind, by the identifier saved in step 2, until its supervisor says
  `recover --keep <helper>`. Its answer to its own session is free.
- The text says what to do: commit on its branch, name it to the present supervisor, and end. Nothing it made is thrown away.
- `stop_session` from a session of the global configuration that the owner is not driving passes only for the session of an attempt in
  step 3, less than 5 minutes old. There an error in the check refuses the call; everywhere else it lets it pass, as that hook does.
- No growing number is needed: a post is held by a session identifier, and one identifier has one process.

## D10. The switch

`recovery.mode`: `off`, `look` (shipped), `on`; `recovery.on` lists the projects that go first. `look` examines, writes what it
would have done and gives the task nothing. `on` counts only where the inventory is `on` too, because it is the inventory that repeats
the notice to the owner; otherwise it is `look`, and `recover --list` says why. `off` begins nothing and ends what was begun.

What the task gets comes in a field of its own (`recover`), not among the `targets`: the text of the task installed before this
change sends messages to targets, and would send one without a stop.

## D11. Interface with the inventory

- Reads: `supervisor-lock inventory --hung --json`, format 1. Another format, or none, is `unreadable`.
- Writes: `inventory.output.tried(row, 'recover')` at step 3, and `tried(row, 'owner')` when the outcome is the owner's. If it cannot be
  written, nothing is stopped.
- The first notice of a failure goes out at once through `providers.notify`, with the reason. Repeating it and its acknowledgement
  belong to the inventory.

## D12. Weaker than asked, declared

1. **The same session goes on.** If that conversation cannot work any more, nobody opens another one without the owner: the application
   does not allow it (A8). He is told by minute 42.
2. If the stop ends the process and the conversation is large, the message is an expensive wake, and that waits for his yes by his own
   order. He is asked at once, in the batch that exists for it.
3. The stop from the waking task has not been seen (A10). Until the provoked failure shows it, the switch stays in `look`.
4. A supervisor that moves in a circle is asked once and then told to the owner. It is not stopped.
5. With the application closed, nothing can be stopped. The inventory tells the owner.
6. A step given in the seconds between the last look and the stop is lost; it is recorded (D5).

## D13. Risks

| Risk | Answer |
|---|---|
| A healthy supervisor is stopped | two looks; closed list; one turn is lost and no work; `look` first; every `false-stop` is told |
| It stops and does not start again | the message is owed on disk; the timer sees it, not only the task |
| Many are stopped for one cause | `service-down`; one at a time |
| The task calls the tools in the wrong order | each command prints only the next step; the stop is checked by a hook |
| A former supervisor is refused good work | only acts of the post; the owner's words pass; its work is kept |
| Reads more in each run of the task | the list is empty when nobody is hung; the examination needs no model |
| `revival.py`, `watchdog.py` and `human_turns.py` are being changed by others | one call in one line each |

## D14. Alternatives left out

- **Ending the process:** the hook that protects other sessions refuses it, and it must.
- **A successor that takes the lock:** no session can be opened (A8). Giving the post to a working session of the project would
  mix two jobs in one, and two supervisors could live at once.
- **Only a message:** it waits for the call that hangs (A7).
- **Acting from the timer:** a program cannot call the tools of the application.
- **Stopping again at once when there is no step:** the same act without a new reason.
