# Design — quiet-automatic-turns

## D1. Which events fire, from what the machine recorded

- `UserPromptSubmit` fires for task notifications, messages from other sessions and scheduled tasks. The transcripts hold a
  `hook_additional_context` record of that event with the time of each notification, and the log of `ask-queue-prompt` has
  one line for each.
- It fires too for what is queued in the middle of a turn. So a notification can reach the hook while the session is
  answering him, and an order of silence there would swallow his answer (D3).
- The payload does not say who sent the prompt: in 32,961 automatic prompts the origin was never what identified them, only
  the text. The transcript does say it, in `origin` and `turnOrigin`, but that record is written after the hook.
- It does not fire when a Stop hook sends the turn back: the turn goes on, with the order it had.
- `SessionStart` with source `compact` fires in the middle of a turn, and the summary may lose the order.

## D2. One library, two readers

`lib/quiet_turns.py` classifies a prompt by its text (the hook) and a record by its origin (the count), and walks a
transcript as a list of turns. The hook, the command and the Stop texts use the same walk.

## D3. A notification in the middle of a turn

A turn is running while its last assistant record asked for a tool, or a prompt has no closing message yet. If that turn is
his, there are two cases. No message of the session after his last one: the order is «finish answering him», also when the
process died there, because he is still owed an answer. An answer already given: the order is that of the rest of the turn,
silence until the closing. A dialog he answered counts as a message of his. A walk that cannot tell gives the first order.

## D4. Exceptions are declared with a word

The session writes the word; nothing guesses from the text whether a message is important. The cost is that a session can put
the word on something that does not deserve it. Three things limit it: a claim is compared with the ledger (D10), the same
text a second time is a breach, and the count shows the exceptions by kind. A failure is always an exception; when it runs
over two sentences, or lacks its word, only that is held against it, and the notice says so.

A text counts once, by the first of these: a claim not accepted, repeated, too long, out of place. Only the time of day is
ignored to compare two texts: a figure that changes is news, and blaming it would teach to hide it. What a session of the
project has already declared is in `told.jsonl` (`at`, `project`, `session`, `kind`, `text`: a digest), so two sessions that
tell the same are seen, and so is a result that nobody told.

The word offered when the app insists is «Visto»: it claims nothing. The app does insist: 73 times in five days, against 468
automatic turns that ended empty in four and were accepted. Its request is a record of its own, so that turn is recognised.

## D5. State

One small file per session: how far the transcript was read, the open turn, the breaches not told yet and the notices of the
last 24 hours, the breaches not recorded yet and, in a turn of his, which message was the answer. Writes are atomic and under
a lock that is not waited for. A transcript that shrank or grew past the tail is read from its tail, and what could not be
read is not blamed on the session.

## D6. The supervisor

The breach is written to a file with the lock it belongs to; the supervisor's own hook reads it at its next automatic turn. It
wakes nobody: a wake costs more than the noise.

A supervisor has nobody above, so every breach, whatever the role, is also added to `breaches.jsonl` at the end of the turn or,
if it was missed there, at the next one. The hook is registered in `Stop` for that alone: it writes nothing to the session and
never blocks. One JSON object per line, with the newest 1,000 kept. Its fields: `at` (epoch), `session` (the CLI id), `cwd`, `role` (`owner`, `supervised`, `mailbox`,
`free`, `unknown` and the other roles of `session_roles`), one number per kind (`between`, `closing`, `long`, `repeated`,
`after_answer`, `unaccepted`, `observing`) and `notices_24h`. It is the interface for any other process; the count lists from
it the breaches of sessions with nobody above.

## D7. Errors

Every error goes to `errors.log` next to the state. `count` prints how many there were in the period and the last one, and the
next order of a supervisor names them once: nobody runs a command to look for an error nobody mentioned.

## D8. Inventory of our texts

| Where | Asked for | Now |
|---|---|---|
| `supervisor/developer.py`, unanswered message | «a line with what you are doing» as the most | the answer; if already given, close without more |
| `supervisor/supervised.py`, closing question; `handoff-guard`, hand-back | «end the same», which repeats the message | end without writing it again |
| `handoff-guard`, a global rule changed | correct what was said | the same, and nothing when there is nothing to correct |
| `supervisor/language.py`, English closing | the whole message again | only in his turns |
| `supervisor/recycle_hook.py`, after recycling | a line in the next report | a line in the register |
| `vigilancia.md`, report | at the first tick of each wait and at each change | when the Stop hook asks for it |
| `vigilancia.md`, tick without news | the waiting line | nothing visible, one line in the history |
| `account-switch`, four endings; its scheduled task; the revival task | a closing line | no visible text, or the declared exception |
| `quiet_turns.py`, the order and the ending of its first version; `vigilancia.md`; `cambios.md` | «one word at most» | no visible text; one word only if the app insists |
| `cross-project-message-gate`, foreign message; `spawn-task-duplicate-gate`, duplicate | a line to him | the same in his turn; in an automatic one, to the register |
| `contar-lo-justo.md` | «what comes next» in every message | only what ended and what changes for him, and the rule of the automatic turns |
| `reports_stop.py`, `guard_report.py` | the ordered report | unchanged, except with the option of D12 |
| `recycle_unseen.py` | unseen deliverables | unchanged |
| `start-session-bypass-gate`, card refused | «say so in one line» | the same in his turn; in an automatic one, to the register |
| `arranque.md`, machine in reserve; `cambios.md`, a helper he opened; `f5-decisiones.md`, a partial batch | a line to him | in his turn; in an automatic one, to the register |
| `vigilancia.md`, `REPORTCMD` and `REPORTUNSEEN`; `informes.md`, the report as last message | the report or its failure in the chat | the same, except with the option of D12 |
| `modo-reserva.md`, paid usage | a line in every report | with the option of D12, once with `Decisión:` |
| `reviews`, `stalls`, `waits`, `watch`, `machine_queue`, `fairness`, `settings` | edited by another change | handed over as exact replacements; what leaves through the supervision hook already gets the ending of QT1.7 |
| `task-review` | edited by another change; it prints its own block | it does **not** get the ending: the exact change is handed over with the rest |

The ending of QT1.7 is added in one place, where the supervision hook composes its answer, so a block written later has it too.

## D9. Limits

- A hook can order and count; it cannot stop a text already written.
- A false claim written with other words («it is fixed») is not found: only the declared word is checked.
- Whether a declared exception deserved its word is not checked, except for `Terminado:`.
- A Stop hook that is not in this repository does not add the ending of QT1.7.
- A background command that failed while its notice says «completed» is not seen as a failure.
- A session that dies in the middle of a turn leaves its last breaches only in its transcript, where the count finds them.
- The app's own reminders have no documented switch.
- The same news told by two sessions with different words is not seen as the same.
- An alarm is shown again by the timers of `routines` and of the supervision. With neither installed it waits for the next notice.

## D10. The ledger

`lib/claims.py` reads the file that `order-ledger` documents (its D3), not its library: the format is the interface. The file of a
project is found from the main checkout of the folder where the session wrote. The scope is the orders of that session, or all
of them for the session named as `supervisor`.

It needs one more field, asked of that change: `orders[].results`, a list of `{"at": <epoch>, "text": "<16 hex>"}`. The one who
accepts writes down there the sentences with which the result will be told, and the digest is that of the text without its
first word, in lower case, without anything but letters and figures between single spaces. So the words are accepted together
with the work, two orders are not confused, and no text of his is in the file. The claim is the first paragraph of the message.

| The ledger has | Before 2027-01-31 | From that day |
|---|---|---|
| that text, accepted before the message | exception | exception |
| not that text, and an order that waits | `unaccepted` | `unaccepted` |
| not that text, and an order under observation | `observing` | `observing` |
| accepted orders without `results`, no order, no file, or it cannot be read | exception, shown as `unproven` | `unaccepted` |

The day is a constant in the code. Moving it is a change of this spec, not of a configuration.

## D11. Desktop notices

`lib/desktop_notices.py`, core module, is the only way out: `show(kind, title, text, key)` answers `shown`, `recorded` or `failed`,
and `end(key)` ends an alarm. Senders that go through a command that can be replaced (`$SUPERVISOR_NOTIFY`, `routines notify`)
keep its arguments, and the kind and the key travel in `DESKTOP_NOTICE_KIND` and `DESKTOP_NOTICE_KEY`. Only `shown` counts as told.

- **Record:** `~/.claude/state/desktop-notices/notices.jsonl` (`at`, `kind`, `key`, `title`, `text`, `outcome`).
- **Alarms:** `alarms.json`, one per key (without one, the title and the text), with its first time and when it was last shown.
  One bubble, critical, lists all that are pending, the oldest first, and has the button «Visto», that acknowledges those it
  lists. The notifier has to stay alive for the button, so it runs in a process of its own, as the login alert does today.
- **Again:** `tick()` shows them when four hours have passed, called by the timer of `routines` and by the watchdog of the
  supervision, that already run every few minutes.
- **Results:** another bubble, normal, replaced by its id for 30 minutes from the first.
- **Off:** without the option, one plain `notify-send` per notice, the same as today.

`supervision-inventory` sends its grouped notice as `problem`, with a key of its own, and calls `end` when its rows are
acknowledged. «Visto» does not acknowledge a row there: its next pass raises the alarm again, by its own rule.

| Sender | Notice | Kind | Ends |
|---|---|---|---|
| `routines` | a routine or its check failed | problem | when it runs well |
| `routines` | the login or the token; own button | recorded only here | by itself, as today |
| `routines` | paused by the usage limit: back in six hours or less; later or not known | info; problem | when they run |
| `account-switch` | everything resumes alone; usage is back and the revival task goes on | info | – |
| `account-switch` | no usage, sign in, not completed, differences, usage back and nobody resumes | problem | when the change ends |
| `account-switch` | connectors to authorise; a plan too small to go on | decision | – |
| `claude-sessions-sync` | restart the app to see the sessions | result | – |
| `claude-sessions-sync` | the copy fails again and again | problem | at the next good copy |
| `app-relaunch` | the app does not stay open, cannot be watched, cannot write its state | problem | when it is alive again |
| `app-relaunch` | the app was closed for lack of memory and reopens | result: he saw it close | – |
| `fallback-mode` | work moved to the reserve provider; provider down, no credit, credential refused | problem | at the opposite flip |
| `fallback-mode` | back on the plan; provider or credit back | info | – |
| supervision | stopped, without watcher or without questions session, reports not seen | problem | when it is healthy again |
| supervision | the revival waits for memory, inside its limit | info | – |
| `resume-approval` | sessions that wait for his yes, also those of no known project | decision | when they are answered |
| `cross-project-message-gate` | the approval cannot be read, so nothing is sent | problem | – |

## D12. The report on disk

`supervisor/quiet_report.py` answers one question, `kept(owner)`: the option is on, the reports session is off for this
supervision and its reports are enabled. The slots are already written by three independent callers, so nothing new writes.
Four places ask it: `report_block`, `reports.due_slots`, `reports.unseen_slots` and `report --status`. The second and the third
feed the Stop block, `REPORTDUE`, `REPORTUNSEEN` and the bubble, so `watch.py` does not change. A report that was due and is not
there (`MISSED` in the status) is a `problem` with the key of that hour, from the watchdog. An error answers no: the report is
asked for as before. The option is read with `load_checked`, as `helper_policy` does.

The reports session is off by the order, the configuration or the machine (`helper_policy.decide`); the new option adds no way to
turn it off.

## D13. Where it acts, and what it replaces

The piece `quiet-turns` ships `{"projects": [], "notices": false}`: installed and still. `projects` names main checkouts, or `*`.
The rule `contar-lo-justo.md`, the texts of the skills and `quiet-turns count` act in every installation from the first day: a
text cannot be limited to a project.

These requirements of other changes, none archived yet, stop holding in the case given; their other scenarios stand:

| Change | What | Case |
|---|---|---|
| `reuse-panel-brevity` | «what comes next» in every message | always |
| `helpers-off-weak-machines` | the supervisor shows the stored report; the bubble says where it comes out | `status_report_to_disk` on |
| `status-report-session` | one bubble for a report not seen | `status_report_to_disk` on |
| `kimi-fallback` | a bubble at each flip | `notices` on: the return is recorded only |
| `memory-guard` | the bubble that says that nothing has to be done | `notices` on, inside the limit |
| `supervisor-fallback-relay` | paid usage said in each report | `status_report_to_disk` on: told once |

`app-survives-memory-pressure` keeps its one notice per death: as a `result` it is shown.

## Sources of truth

| Matter | Source |
|---|---|
| What is important, and how it is told | the order of the owner, outside the repository; here, QT1, QT2 and QT7 |
| Who opened a turn | the text of the prompt for the hook, `origin` and `turnOrigin` of the transcript for the count |
| Whether an order is accepted | the ledger of `order-ledger` |
| Whether the reports session is used | `helper_policy.decide` |
| What was shown on the desktop, and what still waits for him | `notices.jsonl`, `alarms.json` |

## Evidence map

| Claim | Kind | Evidence |
|---|---|---|
| The prompt hook fires for notifications, messages of other sessions and scheduled tasks | FACT | D1 |
| The two nights had 62 and 27 visible texts | FACT | the count over the real transcripts, same hours |
| An automatic turn may end without text, and sometimes the app sends it back | FACT | D4, counted in the transcripts |
| The report has three ways to him | FACT | `guard_report.report_block`, `reports_stop.due_block`, `watchdog.warn_unseen_reports` |
| The report of the hour is on disk without any session | FACT | `reports.ensure_for` in the beat, the watcher and the watchdog |
| The notifier can print and replace an id | FACT | `notify-send --help`, version 0.8.3; an older one gets QT8.7 |
| The real desktop groups the bubbles | HYPOTHESIS | to be seen after installing |
| The short closings come from our order and not from the model | INFERENCE | sessions without the order also closed empty |
| The ledger has `results` | UNKNOWN | asked of `order-ledger`; without it a claim is `unproven`, and a breach from the day of D10 |
| A session obeys | NOT VERIFIABLE here | only real use shows it |

## Risks

| # | Risk | What limits it |
|---|---|---|
| R1 | Bad news hidden by the silence | QT2, QT3.8: always allowed; an unknown opener, kind or error never silences; the count of failed tasks closed in silence |
| R2 | A failure not told because it was told before | only an identical text is repeated (QT2.7), and it is never blocked |
| R3 | The report disappears with nothing in its place | QT9.3: a missed report is a `problem`; an error or reports disabled brings the periodic report back |
| R4 | An alarm declared `info` by mistake, or taken away by another | the table of D11, one test per sender, QT8.2 |
| R5 | A new library breaks programs that run alone (`app-relaunch`, the copy of sessions) | they fall back to a plain notice (QT8.7) |
| R6 | A slow hook | QT6; the ledger is read only when there is a claim |
| R7 | The same news by another way: questions, windows, voice | the notices follow QT8; the question gate is another control and does not change |
| R8 | An alarm that is over goes on ringing | each sender ends its own (D11), and «Visto» |
| R9 | The day of D10 comes without a ledger | every claim is then a breach, and the count shows it: it cannot be missed |

## Edge cases

A claim in the answer or in the closing of his turn; the last second before the day of D10 and the first after; two texts in
the message that answers him; his message queued in the middle of an automatic turn; a compaction between the answer and the
next text; a transcript read from its tail, where the answer is not known: nothing is blamed; a clock that goes back; a
ledger of a later format; «Visto» pressed while another alarm arrives; two notices at the same instant from two processes; a
reports session turned on or off between two turns; the option on in a project without supervision.

## Testing strategy

Unit tests that run the hook, the command and the senders as processes, with a temporary home, a stand-in for the notifier and
a file of the ledger. Each new decision has its failure case. The red run is saved before the code. Then changed lines and
branches, injected faults, and the existing tests of every file touched. What only a person or a real desktop can see is in
`VERIFY.md` as pending.

## Reuse

| Piece | Domain or common | Where it was searched and what was found | Decision |
|---|---|---|---|
| What counts as noise, the exceptions, the texts | domain | — | own |
| An order at the start of a turn | common | platform: `UserPromptSubmit` and `SessionStart` add context; an output style applies to the whole session, not per opener | the hook events |
| Who opened a turn | mixed | this repository: `supervisor/human_turns.py` (prefixes, reminders), `ask-queue-prompt`; both belong to the optional supervision module and lack scheduled tasks, voice and the app's continuations | own list in the core library, checked by a test against theirs |
| Reading what was added to a transcript | common | this repository: `human_turns.iter_lines_reverse`, `util`; they read backwards by time, and a count needs the turns in order | own reader, a few lines |
| Configuration and paths | common | `toolkit_config`, `helper_policy.load_checked` | reused |
| Which notices deserve a bubble | domain | — | own |
| Showing, grouping and acknowledging | common | this repository: every sender calls `notify-send` on its own, none groups; the login alert of `routines` already waits for a button in a transient unit. Platform: `notify-send --replace-id --action`, already required | the platform's options behind one module, and the way of the login alert |
| Writing the report to disk | common | this repository: `reports.ensure_for` already does it | reused; nothing new |
| Whether an order is accepted | common to the toolkit | `order-ledger`, another change | its documented file; a few lines to read it |
| Comparing two texts | common, a few lines | — | own |
