# Design — recover-hung-supervisor

Two deliveries. **First:** D1 to D14, the supervisor that hangs while the application is open. **Second:** D15 to D21, the project
whose application is gone and cannot be opened.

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
| A14 | FACT | The gate of costs takes a session at rest for "not stopped" while its process lives and its transcript was written less than `stale_after_min` (60) ago, whoever wrote it | the record that a stop leaves makes a cold conversation look recent; corrected in D20 |
| A15 | FACT | The waking task does not always run in the folder of the global configuration: many of its runs have one of the application. All that were looked at open with the tag of the task, and the application's record of each names it | a run is recognised by those two, never by its folder (D9) |
| A16 | FACT | The notice of a background command that ends passes `UserPromptSubmit`, and a hook can block it there. In eight days of transcripts, 40 were blocked in sessions at rest and no answer of the model followed any; 11 were blocked in the middle of a turn, which went on | the way to keep a cold conversation asleep (D22) |
| A17 | FACT | A hook that passes its limit of time is cancelled and the prompt goes on. It happened 63 times in those days to hooks of that event, all with a limit of 10 seconds | the block needs an entry of its own, small and with a long limit (D22) |
| A18 | UNKNOWN | Whether every way in which the application opens a turn passes that event. Seen: the notice of a background command, in the application and in a run without it. Not seen: a wake that the session set for itself, a typed message and a voice request in the application | proven by a probe before any stop is allowed (D22) |
| A19 | FACT | What the owner sends does not always open with a word: in the transcripts of 30 days there were pasted texts, commands, artifact views, about 90 texts that open with a comment of HTML, two with the mark of an image, and some 30 with only an image | the list of what counts as typed comes from the records, not from a guess (D22) |
| A20 | FACT | A wake that a session sets for itself arrives with the same words that it wrote, or as the command: in those transcripts, 31 with equal words and 142 commands, all with `turnOrigin: scheduled` in their record | plain words prove nothing: what was scheduled is compared (D22) |
| A21 | FACT | Observed in the version 2.1.358: the event of `UserPromptSubmit` carries `cwd`, `hook_event_name`, `permission_mode`, `prompt`, `prompt_id`, `scratchpad_dir`, `session_id`, `session_title` and `transcript_path`, and nothing that says who opened the turn. The documentation names none either; it names `attachments`, not seen yet | when the hook decides it has only the text (D22) |
| A22 | FACT | When that hook runs, the transcript has no record of that turn yet. At the first call of a tool it has: `promptId` equal to `prompt_id`, with `origin`, `turnOrigin` and `promptSource`. By then the model has been called once | who opened the turn is known only after the cost has been paid: it serves to find out, not to prevent (D22) |
| A23 | FACT | Of about 27,000 automatic turns of 30 days, nearly all open with a tag or marker, or with a fixed phrase that is known. About 40 open with plain words of the application: that a limit was hit, that the application was closed or restarted, that a permission was given, a task from another session | this hook has those phrases, besides the list of `project-pause`. Two were a bare «Try again», which he could type too: that one counts only as the whole text; the next new one passes once (D12.16) |
| A24 | FACT | A supervisor over `fresh_context_tokens` is not resumed with his yes: the yes opens a new session, which takes the post by a ticket (`supervisor/handoff.py`). The gate says `WAIT` with the rule `handoff`, and `DENIED` for one already replaced | D5, D9 and D20 count with it |
| A25 | FACT | The unit of the timer has a limit of 10 minutes for each pass | a pass that hangs no longer stops the timer for ever, but it can be lost whole (D6) |
| A26 | FACT | What delivers a turn of `turnOrigin: sdk`. In the records of 30 days, those that open with words of nobody's list are of runs of the CLI without the application, which nobody can hold: 157 of 158. A run started inside a session inherits its `entrypoint`, so 50 of them look like the application, which has no record of any. In sessions that it has, a turn `sdk` opens with a tag or a known phrase, but for one: a program that resumed that conversation from the CLI (`sdk-cli`), with free words, after answers of the model | one more way to open a cold supervisor, which no phrase can cover; it is told by the process (D22) |
| A27 | FACT | The process of each session of the application hangs from the application, with one of its own in between. One started inside a session hangs from the CLI of that session. The arguments do not tell them apart: the application too uses `--print --resume` | line 1 of D22 |

## Reuse

| Piece | Domain or common | Where it was searched and what was found | Decision |
|---|---|---|---|
| Whether to stop, when it counts as recovered, what is told | domain | — | own |
| Finding a hung supervisor, its limits, telling the owner again | domain | here: `supervision-inventory`, D7, D8 and D10 | reuse; no second detector |
| Turns, dialogs and steps of a transcript | domain | here: `transcripts.waiting_on_human`, `conv_records` | reuse |
| The process of a session, with its start | domain | here: `census.process_alive`, `revival.live_hosts` | reuse |
| Starting a turn of the CLI | domain | here: `routines` (`claude -p`, in `dontAsk`, tied to its registry and its hours), `fallback_mode/runs.py` (a private copy in a sandbox, for one commit) and `rc` (remote control, waits for a person) | own, small: none starts a supervisor in the project's checkout. The environment is cleaned as `routines.claude_env` does |
| Whether the application or a desktop is there | domain | here: `app-relaunch`, `app_pids` and `graphical_session` | reuse both functions, also with that piece turned off |
| A process with a limit, one at a time, that outlives the timer | common | platform: `systemd-run --user`, already used by `routines`, `cloud-tests` and `app-relaunch` | reuse |
| A lease with one holder | common | here: `lock.Store`, a file under `flock` with whole writes; library: `filelock`, only while the process lives; projects: the gated start of the study | reuse the lock that exists |
| Whether the owner is there | domain | here: `human_turns.last_human_input` | reuse, with the fix of D8 |
| A git operation that is running or open | domain | here: `recycle.git_blocker` only answers yes or no for the whole project | its walk through the checkouts goes to a function that lists them, and `git_blocker` asks that one; whether something runs is seen in the process tree (D4) |
| A deploy that is running | domain | here: `fallback-gate`, `deploy_lock_held`; key `deploy_lock_paths`, shipped empty | load the function from the hook's file, as `app-relaunch` loads `project-pause`; the hook is not edited |
| Blocking an automatic prompt and keeping it | domain | here: `project-pause` (`is_human`, `record_block`) for a paused project; `cold_start_stopped_task_decision` of `fallback-gate`, only for commands that were stopped and after a change of account; `human_turns.strip_reminders` | reuse how a typed text is told and what is kept. Neither hook is edited: each one depends on its own state, and both share their 10 seconds with others |
| Sending one exact text once | domain | here: the plan of `revive.json`, `message_sha`, the message gate | reuse: a new kind of entry |
| Usage limit, pause, reserve mode, standby, memory, approval of cost | domain | here: `providers`, `memory_gate`, `resume_admit` | reuse, unchanged |
| Which commands integrate or deploy | domain | here: `shell_writes` sees no merge, push, `gh` nor deploy; the parser of `fallback-gate` does (`names_protected`, `remote_command`), with `protected_branches` and `deploy_patterns` | load that parser from the hook's file, not edited. Only the deploy commands that are declared are covered |
| Restarting what hangs, with a budget | common | platform: systemd (`Restart=`, `StartLimitBurst=`) restarts its own units, and a session of the application is not one; library: `tenacity`, `backoff`, retry a function in one process; projects: Gas Town and the study below | own, with ideas |
| Atomic write, lock file, desktop notice | common | here: `util.write_json_atomic`, `lock.Store`, `providers.notify` | reuse |

### What is taken from other repositories

Ideas only, written again in Python. No code, rules, data or tests are copied, so no notice has to be kept.

- **Source:** https://github.com/gastownhall/gastown, MIT, `c781c1204077a55db0f0a5413293d518ca69ee43`
- **Source:** https://github.com/Yeachan-Heo/oh-my-claudecode, MIT, `f9a1e580ad6085ad5171edb34e7748930c2be923`
- **Source:** https://github.com/NousResearch/hermes-agent, MIT, `0443a25e69cebf1c3aeba14766f65d35f71854ea`
- **Source:** https://github.com/stablyai/orca, MIT, `e4f6d84a730bf8ff40711f85c596a07023372862`

The first was read for this change; the other three, in a study made for this work.

| Outside file | Taken | Left out, and why | Where it goes here |
|---|---|---|---|
| gastown `internal/daemon/daemon.go`, `internal/daemon/restart_tracker.go` | a budget kept on disk; the usage limit is a pause and spends nothing | proof by "the session exists"; a brake that stays until somebody clears it by hand | `rules.py`, `record.py` |
| gastown issue 4954 (text of the issue) | what to avoid: the brake turned off looking as well as acting, with nothing but log lines | — | D7 |
| oh-my-claudecode `src/team/recovery-saga.ts` | unknown means that nothing is replaced; each step is written; "not known" is an outcome | its new worker, in the first delivery: the same session goes on. In the second one its gated start is used | `record.py`, D5; `relief/shift.py`, D17 |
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
| `post.py` | Says whether a session or a helper still acts for its post, and whether a stop was planned. |

`rules` and `texts` are functions of their arguments. A test reads the imports. No module of the package is imported by one that it
imports: it must not join the import cycle that `supervision-structure` measures.

## D4. The examination

The row comes from `inventory --hung --json`. Only `reason: quiet` leads to a stop.

| Row | What is done |
|---|---|
| `quiet` | the examination below |
| `no-product`, `approval`, `vacant` | nothing here: the inventory tells the owner at 44 minutes. The first one moves, so it is not stopped; the second waits for a person, and the application does not stop it; for the third no session can be opened (A8) |
| `no-watcher`, `dead` | nothing here: there is no turn to stop. `revive` wakes the second one, and the first one only where its rules of today reach it (a turn cut, sessions that nobody attends); the inventory tells the owner of both |

**A step** is the one of the inventory (its D4): an order that is not a wait and that the open turn had not given. The same function is called, not
written again. So a supervisor that goes round the same two readings gives no step.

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
| `act-too-long` | what `working` protects as an act of git or a deploy has run for more than `act_max_min` (30): a push that asks for a password is one | not stopped; the owner, with the command |
| `working` | below the process of the session, something runs that merges, rebases, pushes, deploys or holds the deploy lock; or a test or build within its limit in the inventory; or a helper with a step in the last 14 minutes | not stopped; looked at again |
| `refused` | the owner refused to have this session woken (D20) | not stopped; the owner |
| `another-first` | another attempt on the machine is in course (D5) | waits for it |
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
| 5 `sent` | the text and its digest; then, that it arrived | the same command prints it; the task sends it; `revive --sent` | it arrived when a record of that session after step 4 has that digest |
| 6 `ended` | the verdict | the timer, or `recover <id> --prove` | D6 |

- **A run that dies.** An attempt whose step is older than `step_max_min` (15) is taken up by the next run, by evidence: a turn
  that ended is sent its message; one that did not end is an outcome. The stop is never called twice in one attempt.
- **A message that did not arrive.** If its digest is not in the transcript at the next run, it is planned and sent again. If it is there, it is not.
- **An end that comes late.** A `not-executed` attempt is looked at for `gap_min`: if its turn ended after step 3 without a new step, it goes
  back to step 4 and owes its message.
- **In course** is an attempt between steps 1 and 5, not held. A held one lets the others begin.
- **One text.** While an attempt is open, `revive` plans nothing else for that supervisor.
- **A step in between.** If the supervisor gave a step between 3 and 4, that is recorded as `false-stop`: it is counted, told to the
  owner, and the message says so. The window is the seconds between two commands; it cannot be closed from outside.
- `--begin` refuses without a plan of the last 15 minutes. The stop of the task is checked against step 3 (D9).

**Never left stopped.** From step 4 the message is owed. It goes out even if the switch was turned off, the budget ran out or the
project's other reasons to be woken changed. This is the whole list of what may hold it:

| What holds it | Until | The owner |
|---|---|---|
| a pause ordered by the owner; standby | it ends | told at once |
| the gate of costs says wait (D20). It is asked at every try, at the moment of the send | he says yes to that wake | told at once, with the question in his batch |
| the gate says wait with the rule `handoff` (A24), and the conversation is cold | another session takes the post, or he says no | told at once, with the question in his batch, which says that a new session goes on |
| the gate says no | – | told at once; the attempt ends as `held` |
| no usage; the service does not answer; no memory or no slot to wake it; a change of account in course | it passes; asked at each run | told when it has been held for `owed_max_min` (15) |
| the message gate refuses or the application does not deliver | the next run | the same |

A held attempt is `held`, with its cause, and is tried at each run. It ends when the message arrives, when the supervisor gives a step by itself
(`went-on`), or when its process is gone and `revive` wakes it as `dead`: then its text is the one of the attempt.

While a cold supervisor waits, no automatic notice opens a turn in it (D22): what they said goes in this message.

The message starts with the marker that the gates know. It says that the task stopped the turn, not the owner; since when there was no step and in
what; what ended since then, by the notices that were kept; what was running, one line each, and to look before launching it again; the git operations
left open; the rows of its project that are in alarm, a hung session first; and to take the census, set its watcher and go on. At most 2,500
characters: the rest is in `recover --show <id>`.

## D6. Outcomes

| Outcome | When | Then |
|---|---|---|
| `recovered` | after the message arrived, a **product**; or **nothing left to do**: its own turn ended, its new watcher asking, and the three conditions below | closed; one line in the report of the supervisor |
| `still` | no own step in `moving_min` (8) | the owner, at once |
| `no-result` | it moves and `result_min` (15) passes without the above | the owner; not stopped. A result that comes later closes the notice |
| `held` | the list of D5 | as it says |
| `not-stopped` | the application says that a person is expected, or that it holds a typed message | the owner |
| `not-executed` | the call failed, or the proof did not come in `stop_proof_s` and the process is the same | the owner; does not count for the day |
| `replaced` | another session has the post, by a ticket or by `reclaim`: looked at before each step and at each try | nothing is stopped nor sent. Closed; what was saved in step 2 and the kept notices are left for the new one, that `recover --show` gives |
| `went-on` | the application says that it was at rest, or it moved | closed |
| `unknown` | an answer that is not in the table, a file that cannot be read | the owner |

- **Product:** the one of the inventory, except the start of a turn, which the message itself causes: a commit, a test or build that ended, a helper
  delivered, the first change of a file. A change of the register or of the files of the supervision is none.
- **Nothing left to do**, all three: no row of its project in alarm; no order of the owner that somebody can move (D16), by the file of `order-ledger`;
  and each thing saved in step 2 is accounted for: a command or a helper has ended, or runs without an alarm, and a git operation that was open is closed.
  What is not known counts as not fulfilled. So a reply and a watcher, with an order untouched, is `no-result`. Without that file, which comes after the
  first delivery, only a product closes an attempt: a supervisor that had nothing to do is then told to the owner as not proven (D12.10).
- **Own step:** a step (D4) whose order is not only of the supervision itself: setting the watcher, `beat`, `acquire` or the census do not count.
- A text without an order is no step. What the supervisor says is recorded and decides nothing.

**Notices of its own.** An outcome that goes to the owner opens a notice in the file of attempts, because the row of the inventory may be closed by
then. The timer repeats it every `owner_repeat_min` of the inventory (240) until the thing is proven recovered or he acknowledges it: `recover --ack <id>
--order "<his words>"`, accepted only in a session where he wrote within `presence_min` and with those words in what he typed. It is one notice for each project.

**The clock**, in minutes since the last step. The inventory finds it in a pass of the timer, because a hung supervisor has no watcher. The timer
runs each 10 minutes with an accuracy of one, so between two passes there are up to 11.

| | Usual | Worst |
|---|---|---|
| In alarm | 14 to 24 | 25 |
| The task begins | + up to 15 | 40 |
| Stopped, and the message sent | + 2 | 42 |
| `still` known | + 8, + up to 11 of the timer | 61 |
| `no-result` known | + 15, + up to 11 of the timer | 68 |
| **The owner told, whatever happened** | | **56** |

The last row does not depend on the task: at each pass the timer tells him of every attempt or `quiet` row whose last step is `tell_by_min` (45) old
and that is not `recovered`; if the row says that the inventory has told him already (`told`), it is not said twice. In the worst case he hears at 56
"being recovered, not proven yet", and nothing more if it is proven. So what is certain before minute 60 is that it is recovered **or** that he knows;
that it is recovered before 60 is the usual case, not a promise. If a whole pass of the timer is lost (A25), each line that depends on it is up to 11
minutes later: he hears at 67.

## D7. The budget

Keys of `recovery`, all with a test of their limits:

| Key | Value | Why |
|---|---|---|
| `gap_min` | 60 | the second attempt meets another moment, not the same one: what failed for load or service has passed |
| `day_max` | 3 | the third repetition asks for the cause |
| `moving_min`, `result_min`, `tell_by_min` | 8, 15, 45 | the clock of D6 |
| `stop_proof_s`, `step_max_min`, `owed_max_min`, `act_max_min` | 60, 15, 15, 30 | one run of the task; a push or a deploy that works takes less |

- The study proposed one recovery in 24 hours. **Not adopted:** a supervisor that hangs twice in a night would stay down until
  morning, and a stop costs one turn. The second one acts **and** tells the owner; the third also puts in its message that the cause is
  to be found; the fourth is not made.
- The brake is an alarm: a notice of its own (D6), repeated until he acknowledges it. The examination goes on, and says what it
  would do. It ends by itself when the oldest attempt is 24 hours old, or with `recover --rearm`, accepted only where the owner wrote.
- After a failed attempt the owner knows. A new one is still possible after `gap_min`, within the day.

**The notice of today.** After 45 minutes without a record the timer says that the supervisor ended a turn without its watcher and asks the owner to
type in it. For a hung turn that is false, and a typed message keeps the application from stopping it (A2). While that supervisor has a `quiet`
row or an open attempt, the text says that it is hung in a turn and being recovered, and does not ask him to type.

## D8. The owner's sign of life

The application writes "interrupted by user" for any stop, without an author (E5). For `presence_min` after a recovery the
readers of presence would believe that the owner is there: dialogs would open for nobody, and nobody would write to that session.
`last_human_input` leaves out an interruption of that session that falls between step 3 of a recorded attempt and the proven end of the turn, or
`stop_proof_s` after step 3 if there is no such proof. Any other interruption counts as today.

The gates read presence in order to **allow**, so counting one sign less can only make them refuse more. `V-17` asks each of them with and without
the interruption; one that became more permissive would go on counting it.

## D9. Who holds the post

Checked first, as asked: no gate looks at it (E4). `beat` alone answers that the lock is not theirs.

- `reclaim`, and the transfer by a ticket (A24), keep in the lock whom they replaced (`former`: session and time, the last five). Taking the post
  again takes one out.
- `post.py`, called from `supervised-skills-gate`, refuses to a session in `former`: merging in a protected branch or pushing to it,
  `gh pr merge`, `supervisor-lock integrate`, a deploy command that is declared, and a message to a session that is not the present supervisor.
  It does not refuse writing, committing, pushing its own branch, or anything where the owner wrote within `presence_min`.
- The same for a helper that a recovery left behind, by the identifier saved in step 2, until its supervisor says
  `recover --keep <helper>`. Its answer to its own session is free.
- The text says what to do: commit on its branch, name it to the present supervisor, and end. Nothing it made is thrown away.
- **The stop is checked, and today nothing looks at it.** `stop_session` is in no matcher. It is added to the one of `supervised-skills-gate` in
  `global/settings/hooks.supervision.json`, which the installer writes. For that tool the hook asks only `post.py`: a call made by a run of the waking
  task passes only for the session of an attempt in step 3, less than 5 minutes old, unless the owner wrote in that run within `presence_min`.
- **A run of the task is known by what it is, not by its folder** (A15): its transcript opens with the tag of the task, or the application's record of that
  session names it. One of the two is enough. The identifier of the task is the one of `account-switch`, not written again. If neither can
  be read, or the check fails, the call is refused, whoever makes it. When it is known that the caller is not a run of the task, it goes on as today.
- **Every change to a hook here only refuses more.** None of the decisions they take today is relaxed, and `V-31` compares both.
- No growing number is needed: a post is held by a session identifier, and one identifier has one process.

## D10. The switch

`recovery.mode`: `off`, `look` (shipped), `on`. `recovery.on` lists projects that act while the mode is `look`. `off` wins over the list. `look`
examines, writes what it would have done and gives the task nothing. A project acts only if the inventory is `on` for it too, because until then
nobody has proven its rows, and if the probe of D22 has passed with what is in use there and for the ways that this supervisor has open; otherwise it
is `look`, and `recover --list` says why. `off` begins
nothing and ends what was begun.

So the provoked failure is made with the throwaway project, and only that one, in both lists.

What the task gets comes in a field of its own (`recover`), not among the `targets`: the text of the task installed before this
change sends messages to targets, and would send one without a stop.

## D11. Interface with the inventory

- Reads: `supervisor-lock inventory --hung --json`, format 1, and the function that says what a step and a product are. Another format, or none, is
  `unreadable`.
- **Writes nothing in it.** The inventory has no command to receive it and needs none: the file of attempts is the only record of what was tried. If
  that one cannot be written, nothing is stopped.
- The inventory goes on telling the owner of its row at 44 minutes. The notices of D6 say what the recovery did.

## D12. Weaker than asked, declared

1. **The same session goes on.** If that conversation cannot work any more, nobody opens another one without the owner: the application
   does not allow it (A8). He is told by minute 56, or 67 if a whole pass of the timer is lost (D6).
2. If the stop ends the process and the conversation is large, the message is an expensive wake. The gate of costs answers, with
   the rule that is in force (D20). If it says wait, he is asked at once, in the batch that exists for it. The same holds with the process alive
   when the last answer of the model is `stale_after_min` old or more (60 as shipped): that supervisor stays at rest until he says yes, and he knows
   it by minute 56 (67, as above).
3. The stop from the waking task has not been seen (A10). Until the provoked failure shows it, the switch stays in `look`.
4. One that gives new orders without a product (`no-product`) is told to the owner and not stopped. One that repeats the same orders gives no step
   and is `quiet`.
5. With the application closed, nothing can be stopped: that is the second delivery.
6. A step given in the seconds between the last look and the stop is lost; it is recorded (D5).
7. In the worst case it is not recovered before minute 60, but he knows; if a whole pass of the timer is lost, he knows at 67 (D6). With several hung
    at once, the second begins when the message of the
   first has gone, usually in the next run.
8. Only declared deploy commands are recognised (D9), and `deploy_lock_paths` ships empty.
9. Every notice to the owner is a notice of the desktop of this machine. Nothing here reaches him outside it: that needs an account or
   a channel that only he can give.
10. Until `order-ledger` is there, a supervisor that comes back with nothing to do cannot be proven recovered, and the owner gets a notice he did not need.
11. The recovery stops nothing where the probe of D22 has not passed for the CLI of that supervisor, the application and the hook as they are now.
    After an update of any of them it goes back to `look` until somebody repeats it, and the owner is told. The same for a supervisor opened before
    the hook was installed, until it is opened again.
12. A machine so loaded that a line of shell does not end in 120 seconds lets the prompt go on (A17): a cold supervisor could then wake without his
    yes. No hook can prevent it. It is seen, he is told what it cost, and nothing else is stopped (D22).
13. The hook has only the text (A21), so some texts of his cannot be told from a notice and are blocked while the supervisor is held and cold: one
    that opens with a tag that is not in the list, one equal to a prompt that the session scheduled, and an image alone if the event does not carry it
    as attached. With a word before it passes; a command equal to a scheduled one needs `recover --release`. A voice request has not been seen: if it
    opens with a word it passes.
14. A supervisor that was already held when the application or the CLI is updated is on a version that nobody probed. No new stop is made, but that
    one is covered only by what is seen afterwards: `unasked`, when the turn has been paid.
15. **He is only told, and nobody recovers,** in part (D22, «Where nothing is stopped»): on the whole machine until the ways that any supervisor has
    are proven, and today they are not; after that, only for a supervisor with a wake of its own pending while that way is not proven.
16. An automatic text that opens with plain words, is not in the list and was not scheduled by that session is taken for his. It wakes a cold
    supervisor once, without his yes. The same if the list of what was scheduled, or the processes, cannot be read at that moment. No field of the
    event allows more. It is found from the record after the first call, he is told what it cost, and no other stop is made until the list has it.
17. **A program can pass as a person at a terminal.** The `entrypoint` `cli` is inherited and can be set by anybody, so it proves nothing by itself.
    With a controlling terminal and no other CLI above, a program that resumes that very conversation with plain words is taken for him, and can wake
    it cold without his yes. It is found afterwards only if its record does not say `human`.

## D13. Risks

| Risk | Answer |
|---|---|
| A healthy supervisor is stopped | two looks; closed list; one turn is lost and no work; `look` first; every `false-stop` is told |
| It stops and does not start again | the message is owed on disk, with a closed list of what holds it; the timer sees it, not only the task |
| The hold leaves the owner out | what he types is let through before anything that can fail; `--release` needs neither the hook nor the model |
| A cold conversation wakes by itself | D22: it is held before the stop; without a probe there is no stop; one that escapes turns the recovery off |
| Many are stopped for one cause | `service-down`; one at a time |
| The task calls the tools in the wrong order | each command prints only the next step; the stop is checked by a hook |
| A former supervisor is refused good work | only acts of the post; the owner's words pass; its work is kept |
| Reads more in each run of the task | the list is empty when nobody is hung; the examination needs no model |
| `revival.py`, `watchdog.py` and `human_turns.py` are being changed by others | short calls to the package, which holds the logic; integrated after them |

## D14. Alternatives left out

- **Ending the process:** the hook that protects other sessions refuses it, and it must.
- **A successor that takes the lock:** with the application open, no session of it can be opened (A8), and one of the CLI beside a living
  supervisor would be two. Giving the post to a working session of the project would
  mix two jobs in one, and two supervisors could live at once.
- **Only a message:** it waits for the call that hangs (A7).
- **Acting from the timer:** a program cannot call the tools of the application.
- **Stopping again at once when there is no step:** the same act without a new reason.

## D22. No turn opens by itself in a cold supervisor

The gate of messages sees what is sent. A background command that ends sends nothing: the application opens the turn. After a stop that turn is a new one
and, if the conversation is cold, an expensive one.

**The hold.** Before the stop, step 3 writes a file of its own for that session: when the model answered last and when step 3 began. If it cannot be
written, nothing is stopped. It is there until the model answers again or it is released; neither the switch nor the end of the attempt removes it.
While it is there and the conversation is cold, a hook of `UserPromptSubmit` decides. **Cold** is what the gate of costs calls so: `stale_after_min`
since that answer, not known, or its process gone. The figure is read from the configuration of the gate at each prompt, with the same loader and the
same default; it is not written in the hook nor in the hold.

| What arrives | What is done |
|---|---|
| what the owner typed, told as below | **always passes**, as his order, whatever else fails. The kept notices go with it as context, if they can be read |
| a wake that the gate let go: it opens as a message of another session, and its decision, not one that only looks, is later than step 3 and at most 5 minutes old | passes, one prompt for each decision. The notice of a command does not use it up |
| anything else that is recognised as automatic: the notice of a command, of a monitor or of a helper, a wake that the session set for itself, **though it opens with a word or a command**, an event of the application, a message without that decision | blocked and kept |

- A yes of the owner does not let a notice in. It lets in the held message, which carries what the notices said: one yes, one wake.
- **What is kept:** kind, identifier, time, state, path of the output and the first 500 characters; 20 at most, and how many more. The message gives
  one line for each, and `recover --show` the rest. If it cannot be kept it is blocked all the same: step 2 has the list of what was running, and it
  is read again before the message.
- **Recognised or not.** The event does not say who opened the turn (A21) and the transcript does not have it yet (A22), so it is told by the text. The
  hold never blocks what it does not recognise: a missed automatic phrase costs one repeated turn, a blocked message of the owner is not accepted. The
  reminders of the system that may come first are taken out, and the first line that fits decides:

| | It is |
|---|---|
| 1. The run is not of the application nor of a person at a terminal: going up from the hook, the first process of the CLI does not hang from the application (A27). A person at a terminal is all three: `entrypoint` `cli`, a controlling terminal, and no other CLI above | not typed: a program resumed the conversation |
| 2. It equals a prompt that this session scheduled | not typed |
| 3. It opens with a tag or marker of the application or of the toolkit that is known, or with one of the phrases of A23 in a file that only this hook reads | not typed |
| 4. It opens with a word, `/`, `!`, or one of the forms in which the records of the machine have shown his texts: pasted text, a command, the view of an artifact, a comment of HTML, the mark of an image | typed |
| 5. No text, and the event carries an image or a document | typed |
| 6. Anything else: a tag or marker that is not known, only reminders, nothing at all | **passes**, and its shape is written in `recovery/unknown-forms.log`, never its words; `recover --probe` shows the shapes |

  A run that resumes the conversation (line 1) is recognised only when it is started inside another session, or has no application above and neither the
  `entrypoint` of one nor a person at a terminal; a CLI that serves remote control is a person. The reason of each block ends by saying that whoever wrote
  it can put a word before it, or release the hold. If the processes cannot be read, it goes on to line 2.
- **What the session scheduled:** the prompts of its own calls to `ScheduleWakeup` and `CronCreate` in its transcript, all of them, also the cancelled
  ones. Step 3 saves them in the hold, and they are read again when the stop is proven, because one can be set in between. They are compared without
  reminders and with the spaces joined; a command, by its name and arguments, as it was written or in its tag. If the transcript cannot be read whole,
  or one of them is a mark that the application changes for another text when it arrives, that supervisor is not stopped. If the second reading fails,
  the first list stays and the list of `recover` says so.
- While the conversation is warm it blocks nothing: the turn is cheap, as today.
- With the gate of costs turned off nobody has to say yes, and nothing is held.
- A message that left while the conversation was warm and arrives when it is cold has no decision: it is blocked, and the next run asks the gate and sends it again.
- It is one more hook, and it can only block. It has its own entry in the settings and does not load the supervision package. **It must not run out of time,
  because then the prompt goes on (A17).** So it has two parts:

| Part | What it does | If it fails |
|---|---|---|
| First, in the shell | without a hold with the identifier of this session, it ends. With one, it says by itself if the text is typed, the comparison with what was scheduled included, and lets it pass. If only that comparison cannot be made, it goes on to line 3: he gets in (D12.16). Each pass of the timer reads that list, and writes it again from the transcript if it cannot be read. It starts the second part for the rest | the entry has a limit of 120 seconds |
| Second, with a limit of 30 seconds | is it cold, is there a granted wake; it keeps what it blocks. For a typed text it only adds the kept notices | what is not typed is blocked; what is typed has passed already |

- **A hold lasts one day from when it was written,** whatever became of who set it: the hook itself ends it, and the shell part too when the first
  part does not run.
- **A way out that needs neither the hook nor the model:** `recover --release <session> --order "<his words>"` removes the hold, from any session in
  which he wrote those words within `presence_min`. The reason of each block names it. The timer removes the hold of a session that has been archived
  or deleted.

**The probe.** `recover --probe` puts a hold on a throwaway session at rest, with an old last answer, and leads whoever does it through each way of
opening a turn: a command that ends; a monitor that speaks; a helper that delivers; a wake by a hook with `asyncRewake`; a notice that was waiting
when the turn was cut; a wake that the session set for itself, once with plain words and once with a `/command`, by each of the two tools; an event of
a pull request or of another session; a message; remote control; closing and opening the application with a notice waiting; a session whose
process is gone; and a program that resumes that conversation from the CLI, started inside another session and started by a timer. All of them twice:
with the second part working, and with it missing.

**What can be known, and when.**

| When | What is known | What it serves for |
|---|---|---|
| at the event, before the model | the text, the session, its hold, what it scheduled, the decisions of the gate | to block |
| from the first call of a tool, or when the turn ends | the record of the turn, joined by `promptId`: `origin` and `turnOrigin` | to find out that one got in, when its first call has been paid |

A block at the first tool is not added: the conversation is warm by then and what is left of the turn is cheap.

**A way is proven** if the event came, the hook blocked it by one of the lines 1, 2 or 3, and the transcript has no answer of the model. What the
owner sends is proven if it passes and is answered: a word, a command, a pasted text, an image alone, in the application. The probe saves the line
that decided, never the text. A way where the event does not come, or whose text would be taken for typed, is a way not proven.

**What it reads.** Of the records of the application only the two fields it needs, without parsing them; of the transcripts neither the output of
tools nor the answers after the first that schedule nothing; the summary of a compaction is no turn. Measured on one machine, 30 days: 50 s of
processor (240 s before this), so neither the window is cut nor is there a cursor.

**The list against the records.** The probe passes lines 2 to 6 over the automatic turns of the last 30 days, and the timer does it once a day with
the new ones. One that would be taken for typed voids the result, with its first words in the notice, until the list has it. So a new phrase is
usually found in a session that is not held. What counts is only a turn that could reach an open session:

| Condition | Why |
|---|---|
| the application has a record of that session | a run without it cannot be the supervisor (A26) |
| the model had answered in it before | the first prompt opens a session, it does not wake one |
| its `turnOrigin` is `task_notification`, `peer`, `scheduled`, `host_synthetic`, `auto_continuation`, `system` or `sdk`, or a value not known | `human` is a person. Without `turnOrigin`, `origin` decides; with neither, it is a record of context and not a turn |
| its `entrypoint` is not `sdk-cli` | a program resumed it: that is line 1, not the list |

Passed by hand over this machine, that rule takes about 11,000 turns, and none is left to void the result. A program started inside a session inherits
the `entrypoint`, so its record can still look like the application. If it voids the result, whoever looks at it writes in the result that it was a
program, by its `promptId`, and that one no longer counts.

**Where nothing is stopped** (`look`: the owner is told, and nobody recovers):

| | Where |
|---|---|
| a way that any supervisor has is not proven: a command, a monitor, a helper, a hook, a waiting notice, an event, a message, remote control, opening the application again, a process that is gone, a program from the CLI; or something that he sends does not pass | the whole machine |
| the wake that a session sets for itself is not proven, with that tool and that form | only a supervisor with one pending, or not known to be over |
| the list does not cover the records, or has not been checked for two days | the whole machine |

**Today it is the whole machine:** only the notice of a command has been seen in the application. Each observation takes away its line, and no code
changes with it.

**What the result is worth for.** One line for each way, and with them:

| Tied to | Read again at `--begin`, and not equal means not proven |
|---|---|
| the machine | |
| the version of the CLI. Several run at once, so each one that runs on the machine needs its own result | the one of the process of that supervisor, by its record, and the one with which the application would open it again |
| the version of the application | the installed one. If it was updated and not opened again since, it is not proven |
| a digest of the hook, of what it loads and of its entry. Not of the file of phrases: one more can only block more, and the check against the records follows it | the installed files, and the entry in the settings that this supervisor loads. An entry removed or changed, or hooks turned off there, void it |
| the time when that entry was installed | the process of the supervisor has to have started later: whether an open session takes a new entry is not known |

**If a way skips the event, or is not proven,** the mode is `look` where the table says, whatever is configured. Only the session of the probe is
exempt.

**If one appears later:** an answer of the model in a held session, cold, without the owner's text nor a granted wake, is `unasked`.
A turn is his here only if its record, joined by `promptId`, has the origin `human`; without a record or without an origin, it is not. The timer sees
it, the owner is told at once with its tokens, the result of the probe is void and nothing else is stopped until it passes again. No probe can
exclude a machine so loaded that the line of shell does not end in 120 seconds (D12.12) nor a new phrase (D12.16). Both end here, as `unasked`.

# Second delivery: a supervisor without the application

## D15. What there is

| Id | Label | What | Consequence |
|---|---|---|---|
| B1 | FACT | The supervisors live in the application, which needs a desktop. The machine in use starts without one, and nobody opens it until a person signs in | after a restart, every project stands still |
| B2 | FACT | `app-relaunch` answers `NO-SESSION` without a desktop and does nothing more. It ships turned off, and then writes nothing | the case has no owner today |
| B3 | FACT | The timers of the user start with the machine, without a desktop and without root, **only if lingering is on** for that user. They already start turns of the CLI: the routines | the way exists; lingering is a condition |
| B4 | FACT | The CLI reads its credential from a file of its own, not from the keyring of the desktop | it can work with the keyring closed |
| B5 | FACT | A session of the CLI has a process record without the identifier of the application. The timer and `revive` count as alive only records that have it | they would take a relief for dead: they have to read `relief` first (D17) |
| B6 | FACT | The tools that open, stop and write to sessions belong to the application | a supervisor without it works with its own helpers only |
| B7 | FACT | `resume_cost` prices a fresh start only for a session known to have been cleared, and the gate has no way to be asked for one | D20 |
| B8 | UNKNOWN | Which hooks and helpers of a supervisor behave otherwise in a turn of `claude -p` | proven on a throwaway project before anything else (task 6.1) |

Whether it ever happened here: no. The restart of this machine with the timers in place has not been tried.

## D16. The relief

A **relief** is a supervisor of the CLI that holds the post while the supervisor of the application cannot. It works in **shifts**: one
new conversation with one turn, which reads the register, moves the open order and writes the register again. It does not resume the
conversation of the application, so what it costs does not depend on how large that one is.

The timer of `supervisor-watchdog` looks each 10 minutes. A shift begins only if all of these hold, asked in this order:

| Question | Read from | If not |
|---|---|---|
| Is `relief.mode` `on`, or the project in `relief.on`? | configuration; `off` wins | nothing; in `look`, what it would do is written |
| Is this the active machine, and does the lock name it? | `machine-role`; `host` of the lock | nothing |
| Is the application missing for `after_min` (20)? | process table, with the function of `app-relaunch`. The first sight of the absence is kept by the relief itself, so that it does not matter whether that piece is on | nothing. An unreadable table is "not missing" |
| Is there no desktop? | `app-relaunch`, `graphical_session` | nothing: opening it is the job of `app-relaunch` |
| Did nobody close it on purpose? | the hold of `app-relaunch` | nothing |
| Was its supervisor at work when it was lost? | the lock: `running`, and not on guard | nothing: there was no work |
| Is there an order of the owner that somebody can move? | the file of `order-ledger`, format 1, filled at most 15 minutes ago (the command that reads it fills it): `state: open`, `asked_at` null, `wait_until` past or null | nothing. An order waiting for a verdict or for a date is none. Without that file, or old, `unreadable`: nothing, and it is written |
| Is the project neither in pause nor covered by the reserve mode, and its supervisor not paused for a third party? | as in D4 | nothing |
| Has its supervisor no live process, and has the owner not written in a session of the project within `presence_min`? | census, `last_human_input` | nothing |
| Is there usage, does the service answer, is there memory? | as in `revive` | next look |
| Does the gate of costs let it (D20)? | `resume-approval` | as it answers |
| Is no other relief working, and is this the project whose last shift is the oldest? | the locks, the units | its turn comes |
| Has it not had `no_result_max` (2) shifts in a row without a result in the last `rest_h` (6) hours? | the lock | it rests, and the owner is told |

One at a time in the whole machine: a shift with its helpers is the load of a session, and there is one plan of usage.
No shift begins with the application open, without exception. `supervisor-lock relief --list` says for each project which question stops it, and says
if lingering is off, because then the timer itself does not run before somebody signs in.

`global/scripts/lib/supervisor/relief/`: `rules.py` (conditions, turn, result, rest; functions of their arguments), `facts.py` (reads them), `shift.py` (unit,
gated entry, start of the CLI, fixed text) and `run.py` (command, timer, `revive`).

## D17. One post, one holder

The lease is the lock of the supervision itself, so that there is nothing to keep in agreement with it. Field `relief`: `of` (session of
the application), `session` (the one of the relief), `token`, `unit`, `shift`, `since`, `state` (`starting`, `working`, `ending`, `ended`).

| Step | What makes it safe |
|---|---|
| Start | under the lock file: the owner of the lock and its last beat are the ones seen, the application is still missing; then `starting`, with a new token and a **new session identifier fixed beforehand** |
| The unit | `systemd-run --user --unit=supervisor-relief-<key>`: systemd refuses a second one with the same name. `KillMode=control-group` |
| Gated entry | the first thing the unit does is ask again under the lock file: same token, application still missing. Only then it writes its identifier as `session_id` of the lock and starts `claude --session-id <that one>`. So the hooks know the holder from its first call. Otherwise it ends without starting it |
| While it lasts | while the unit lives, the supervisor of the application does not hold the post. If it wakes, `supervised-skills-gate` refuses it changes, commits, helpers and messages, besides what D9 says; the text says how to get the post back. Reading is free. **The owner's words do not lift this one:** they make the return begin |
| Alive or dead | the unit says it, not a beat: the timer and `revive` ask `relief` first and leave that lock alone while its unit lives |
| `acquire`, `reclaim`, the transfer by a ticket | answer `HELD` to anybody else while the unit lives |
| Return | the lock goes back only when systemd says that the unit has ended and its group has no process |

If systemd does not answer, the unit counts as alive: no return and no second start.

## D18. The return

It begins as soon as the application is alive, when the owner writes to its supervisor, or when that one asks with `supervisor-lock relief --return`.

1. `ending`: the relief is refused new helpers, integrations, deploys, tests and builds, with the text "save, write the register and end".
2. It ends by itself. After `handback_max_min` (10) its unit is ended, but **never with protected work below it**:

| Below its process | What is done |
|---|---|
| a merge, a rebase, a push or a deploy (reader of D4) | waited for, without a limit. After `act_max_min` (30) the owner is told, with the command, and again as in D6; it is not cut |
| a test or a build within its limit in the inventory (30 minutes without output, 120 in all) | waited for until it ends |
| a test or a build past that limit | it is not in progress, it is hung: it ends with the unit, and the register and a notice say which one |
| anything else, or nothing | the unit is ended |

   If what runs cannot be read, it is waited for, and the owner is told after 30 minutes.
3. The unit has ended: the lock goes back to `of`, the relief enters `former` (D9), and the lock keeps what was done: shifts, order, last
   register entry.
4. `revive` wakes that supervisor as it does today with one whose process died, and its message adds that a relief worked, from
   when to when, and to read the register first. While the relief holds the post, `revive` plans nothing for that project.

The timer and each pass of `revive` move it on: the post is back between 10 and 21 minutes after the application opens, if nothing is running. With a
test or a deploy running, it is back when that ends. If
the gate of costs then holds that wake, the project waits for the owner, as today; the question is in his batch, and there is a desktop to see it.

## D19. The shift

- Model and effort are those of the supervisor's row, from the configuration. Permission mode: that of the supervisor it replaces, never
  a wider one; if it is not known, `dontAsk`. The same hooks, limits and prohibitions hold: it is one more supervised session.
- The text it starts with is fixed. It names the register, the order by its identifier, what was running (as in D5, step 2), that
  there are no tools of the application, that nobody is there to be asked (`ask-queue`), that its helpers have to end before it does, and how
  to end: `supervisor-lock relief --end "<next step>"`.
- **No hook makes an exception for it.** The one at the end of a turn holds a supervisor without a watcher, and a relief has none. So `--end` gives up the
  post: it writes the next step and `ended`, and the relief stops being the owner of the lock before its turn ends. The post is not free
  for anybody until its unit has ended (D17). One that forgets `--end` is held by the hook as any supervisor, and its text says the command.
- **Its length has a soft end, and no other.** At `shift_max_min` (50) the state goes to `ending`, and the steps and the table of D18 follow. **The unit has no
  `RuntimeMaxSec`:** a clock of systemd cuts whatever is running. In case the timer has died, the first process of the unit, the one of the gated
  entry, stays as the parent of the CLI and applies the same table by itself. What the shift was doing stays in its worktrees; the next one reads it.
- **Its turn does not end over its own work.** `--end` answers with what still runs below, and does not give up the post until it has ended. If the CLI ends anyway,
  that first process waits for the protected work before it ends, because the unit ends with it.
- **Result of a shift**, seen by the timer: since its start, a commit in the project, one open clause less in the order, or its request for a verdict.
  The register, the files of the supervision and its words do not count, and `progress_at` is not used, because any file moves it.

## D20. The gate of costs: both answers

Whether the resumes of a supervisor with an open order go on waiting for his yes is a question that the owner has not answered. This
change **asks the gate and obeys**; it does not know the rule. **No path may wake an expensive conversation without his yes.** The turns that
nobody sends are in D22. For the messages, three things are
missing today:

- **What a stop writes is not activity.** All who wake a session, and the gate of messages, ask one function whether it is stopped (`stopped.py`), and
  that one reads the time of the transcript (A14). For a session with an attempt that reached step 3, and until the model answers again in it (an
  error of the service is no answer), that function counts only the last answer of the model before step 3: that is what kept the cache alive. So a
  supervisor hung for 90 minutes is as cold after the stop as before it, for the recovery, for `revive`, for a change of account and for a message of
  any other session. If the last answer is not known, the session counts as cold. If the file of attempts cannot be read, the time of the transcript
  counts for nobody. It can only find more sessions stopped, never fewer. The hook is not edited.
- A supervisor in a turn is not "stopped", so it is let through without looking at anything. `resume-approval admit --as-stopped` asks as if its process
  had ended. It can only be stricter than the answer of today. With `--peek` it spends no approval and leaves no question in his batch: it only looks.
- `resume-approval estimate --fresh` gives the price of a new conversation, from the recorded first calls of the machine. It only reads.

| `--as-stopped` says | Recovery, before the stop | Relief |
|---|---|---|
| `GRANT` or `BELOW`, by the rule: cheap, or he exempts these supervisors, or the gate is off | it is stopped | the shift begins, if a new conversation is below his threshold |
| `GRANT` by an approval, or by the grace after the application closed | it is stopped | as `WAIT`: he gave it to resume that conversation |
| `WAIT` | it is stopped, and the message obeys the table below. It was hung and it is at rest: nothing is lost by it | `relief.on_wait`, below |
| `WAIT` by the rule `handoff` (A24) | it is stopped: with a turn in course nobody can take its post. Warm, the message goes as below; cold, his yes opens a new session and the attempt ends as `replaced` | as `WAIT` |
| `DENIED` because another session replaced it | not stopped (`replaced`) | none for the old one |
| `DENIED`, newer than its last stop | not stopped (`refused`); the owner knows | none begins until a newer answer |
| no answer, unreadable | not stopped (`unreadable`) | none |

At the send, and again at every new try, the question is the ordinary one:

| Last answer of the model before the stop | Process | The message |
|---|---|---|
| less than `stale_after_min` (60) ago | alive | goes: it is cheap |
| that or more, or not known | alive | as the gate says; with `WAIT` the attempt is `held`, he is asked at once, and it goes only with his yes |
| any | gone | the same: as the gate says |

`recover` only looks (`--peek`) and the gate of messages spends the approval, once, when the message goes.

**One approval, one use.** An approval is for the resume it was asked for. A relief never starts on one, so it is still there, unspent, for that
conversation. The reasons that let a shift begin are a closed list, the first row; a reason that is not known counts as `WAIT`.

**`relief.on_wait`.** Without the application nobody can show him the question, so a relief that waits for his yes would wait for ever. There are two values:

- `hold`, as shipped: no shift. With this value and an owner who keeps his rule, the relief **does nothing for a supervisor whose conversation is
  over the threshold**, and `--list` and the notices say so.
- `fresh`: his yes given in advance, for a new conversation only, and only if its price is below his own threshold (`ask_from_tokens`). It is a key
  that concedes: it counts only with his order, as `project-override approve` asks.

So his answer is written in one of two places, and no code changes with it:

| He says | What is set | Effect |
|---|---|---|
| these supervisors do not wait | the exemption, in the gate | `GRANT` for both deliveries |
| they go on waiting | nothing, or `fresh` if he wants the relief | the recovery works while the conversation is warm; if it is cold it stops and asks him; the relief only with `fresh` |

A relief is not a way round a refusal: `DENIED` stops it in both values. Each row has its test, with the gate replaced.

## D21. What the second delivery does not do, and its risks

- **It does not open the desktop.** It would need the owner's password on disk, or a session open at the start: his decision.
- **It is not told to him outside the machine** (D12.9). Notices wait in the lock and are shown when there is a desktop again.
- As shipped, and if he keeps his rule on costs, it does nothing for large conversations (D20).
- A relief cannot open sessions, nor stop or write to them (B6); the sessions of the project return with the application.
- The account of the CLI can be another one than that of the application. Usage is asked for the one of the CLI.
- It needs `host` in the lock to be this machine. `beat`, `acquire` and the beat of the watcher write it since `c8a744f0`, except on a machine in
  standby. A lock that nobody has beaten since then may name another one: there it does nothing and says so.
- Needs `order-ledger`. Without its file it does nothing.
- Needs lingering. It does not turn it on: it says that it is off.

| Risk | Answer |
|---|---|
| Two supervisors at once | D17: one lock, one unit, gated entry, return only after the end is proven |
| It spends the plan while nobody looks | one at a time; only with an open order; two shifts without result and it rests |
| It hangs | the soft end of D19, by the timer or by the first process of its unit; a test past its limit does not hold it |
| A merge or a deploy below it never ends | it is not cut: the owner is told until he acknowledges it, and the post waits |
| It hides that the application is down | the inventory goes on telling it: the relief closes no row but that of the vacant post |

**Left out:** resuming the same conversation from the CLI (large and cold, and the application could open it at the same time); going on in shifts
with the application open (two ways to hold the post, when there is a person who can answer); a session that stays open between shifts
(`--bg`: another service to watch, not tried here); a new timer (one exists that looks each 10 minutes).
