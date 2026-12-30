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
his, the order is «finish answering him». If the process died there, the same order is right: he is still owed an answer.

## D4. Exceptions are declared with a word

The session writes the word; nothing guesses from the text whether a message is important. The cost is that a session can put
the word on something that does not deserve it: the count shows the exceptions by kind so that it can be seen. A failure
is always an exception; when it runs over two sentences only its length is held against it, and the notice says so.

## D5. State

One small file per session: how far the transcript was read, the open turn, the breaches not told yet and the notices of the
last 24 hours. Writes are atomic and under a lock that is not waited for. A transcript that shrank or grew past the tail is
read from its tail, and what could not be read is not blamed on the session.

## D6. The supervisor

The breach is written to a file with the lock it belongs to; the supervisor's own hook reads it at its next automatic turn. It
wakes nobody: a wake costs more than the noise.

A supervisor has nobody above, so every notice, whatever the role, is also added to `breaches.jsonl`: one JSON object per line
(`at`, `session`, `cwd`, `role`, `between`, `closing`, `long`, `notices_24h`), the newest 1,000 kept. It is the interface for
any other process; the count lists from it the breaches of sessions with nobody above.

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
| `account-switch`, four endings; its scheduled task; the revival task | a closing line | one word, or the declared exception |
| `cross-project-message-gate`, foreign message; `spawn-task-duplicate-gate`, duplicate | a line to him | the same in his turn; in an automatic one, to the register |
| `contar-lo-justo.md` | «what comes next» in every message | only what ended and what changes for him, and the rule of the automatic turns |
| `reports_stop.py`, `guard_report.py`, `recycle_unseen.py` | the ordered report, unseen deliverables | unchanged: ordered by him |
| `reviews`, `stalls`, `waits`, `watch`, `machine_queue`, `fairness`, `settings`, `task-review` | edited by another change | handed over as exact replacements; their Stop reasons already get the ending of QT1.7 |

The ending of QT1.7 is added in one place, where the supervision hook composes its answer, so a block written later has it too.

## D9. Limits

- A hook can order and count; it cannot stop a text already written.
- A Stop hook that is not in this repository does not add the ending of QT1.7.
- A background command that failed while its notice says «completed» is not seen as a failure.
- A supervisor has nobody above: its breaches are in the record and in the count, and no process reads them by itself yet.
- The app's own reminder to say something after a silence has no documented switch.

## Reuse

| Piece | Domain or common | Where it was searched and what was found | Decision |
|---|---|---|---|
| What counts as noise, the exceptions, the texts | domain | — | own |
| An order at the start of a turn | common | platform: `UserPromptSubmit` and `SessionStart` add context; an output style applies to the whole session, not per opener | the hook events |
| Who opened a turn | mixed | this repository: `supervisor/human_turns.py` (prefixes, reminders), `ask-queue-prompt`; both belong to the optional supervision module and lack scheduled tasks, voice and the app's continuations | own list in the core library, checked by a test against theirs |
| Reading what was added to a transcript | common | this repository: `human_turns.iter_lines_reverse`, `util`; they read backwards by time, and a count needs the turns in order | own reader, a few lines |
| Configuration and paths | common | `toolkit_config` | reused for the report marker |
