# Design — revive-task-never-prompts

## D1. The task observes; the supervisor switches on

In a session started by a schedule the app asks the developer before `set_remote_control`, whatever the permission
mode. A scheduled task cannot use it without depending on him, so it does not use it at all. It still has the one thing
a script lacks, the app's view of each session (`list_sessions`), and reports it with `rc --report`. The supervisor, a
session the developer opened, can switch Remote Control on without a dialog: it is told by `RCOFF` and by the
end-of-turn block, as before.

The task never runs `rc --declined`. A scheduled task sees the same immediate return whether the developer refused or
nobody answered, and a `declined` mark hides the session from its supervisor for 24 hours. `--declined` is kept for the
supervisor, which does receive a real refusal.

## D2. The gate: a list in one place and a clause-level reading

`scripts/approval-tools.yaml` holds the tools that ask for approval in a scheduled session, each with its reason:
`set_remote_control`, `start_session`, `set_session_permission_mode`, `delete_session`, `set_setting`,
`suggest_connectors`, `AskUserQuestion`. The rule `scheduled-task-approval` of `validate-toolkit.py` reads every
`global/scheduled-tasks/*/SKILL.md` (frontmatter included) and finds each mention of a listed tool, bare or as
`mcp__<server>__<tool>`.

The check is structural, not a reading of the wording. A first version allowed a mention «inside a prohibition» by
looking for a negated verb before it; the review found sentences it let through as prohibitions that are orders («No
olvides llamar a…», «Do not skip calling…», «If it is not on call…»), and no list of verbs and negations closes that.
So a listed tool may appear in a scheduled task only as an item of a forbidden block, with a fixed marker:

```
Prohibido en esta tarea (piden permiso al desarrollador en una sesión programada):
- `mcp__<server>__<tool>`
```

The block is the marker line, exactly, followed by one item per line (`- <tool>` or `- mcp__<server>__<tool>`,
optionally in backticks), and it ends at the first blank line or the end of the file. Any other line inside a block is
an error, so a name in it never carries an order; a block in the frontmatter does not count; any mention elsewhere is
an error, whatever its wording, a prohibition in prose included. The marker reads as a prohibition to the model that
runs the task, and the prose of the task points at «the list at the end» instead of naming the tools.

Names are searched after folding the text: without markdown backslashes, ignoring case, `-` read as `_`, for the long
and the short name, with the boundary rule of a word (a name that is the head or the tail of a longer word is not the
name) judged on the original characters. So `set\_remote\_control`, `SET_REMOTE_CONTROL` and `set-remote-control` are
the name, outside the block and inside it, where only the exact form of the list is an item (`- SET_REMOTE_CONTROL` is an
error). The folding also reads every dash (U+2010 to U+2015, U+2011, U+2212, U+FF0D) as `_`, drops invisible format characters
(zero width, soft hyphen), reads full-width letters as the letters (compatibility form), and compares the name with an
optional separator between its words, so `setRemoteControl`, `ask-user-question` and a name wrapped over two lines next to
an underscore are the name. Blanks beside the underscore (`set_remote _control`), HTML character references
(`&#95;`, `&lowbar;`, `&#x5f;`) and combining marks over a letter are folded too. Underscores written around a name do not make a longer word of it (`_set_remote_control_`
is the name); a letter or a digit behind them does (`start_session_x` is not). Not covered: look-alike letters from
another alphabet, a name split over two lines with no separator at the break, words separated only by blanks (it is the
sentence «set remote control», which prose says), and a name cut by markdown code spans (`set`_`remote`). The limit of the method: it sees names, so an order that describes the tool without naming it («activa el
control remoto de esa sesión con la herramienta de la app») gets through; for what a task follows from a command, the
source of that text is checked instead (next paragraph). The same limit is written in `README.md`.

Orders can also arrive indirectly: a task that runs a command and does what it prints. `account-switch brief` told an
interactive session to call the tool that offers the Connect buttons; with `--scheduled`, the form the scheduled task
runs, it prints the missing connectors only as data for the summary and orders no listed tool (a test checks its output
against the list in `scripts/approval-tools.yaml`).

The rule runs in `validate-toolkit.py`, which every catalog change runs before closing; `evidence/gate-fails-on-develop.txt`
shows it failing on the tasks of `origin/develop` and on the prose prohibitions of the reviewed branch.

## D3. What the script computes by itself

`rc` already knew each session's app record; it now also reads the CLI process files (the same source as the census
column `live`). From that:

- `needs_wake` is `true` when the session has no live process. The task's `--wake` is accepted and ignored for this.
  A process is live when its pid exists and, if the record carries `procStart`, the process with that pid started at
  that time (field 22 of `/proc/<pid>/stat`, read after the last `)`): a reused pid is not the session's process. The
  census column `live` uses the same check (`census.process_alive`).
- Remote Control lives only while the session has a process. A reported session (`on` or `off`) that has no process
  has lost it: it counts as off at once, with no grace (`lost`), so the supervisor hears of it in its next poll instead
  of after the task's next run plus the grace. After an app restart the task writes `off` on every session it sees;
  that write restarts nothing, because lost depends on the process, not on what was written.
- Lost is sticky: the script stores `lost_at` the first time it sees the reported session without a process (`rc`, the
  watcher, the end-of-turn hook, `--report off`), and only an `on` report clears it. A lost session that its supervisor
  woke has a process again but still no Remote Control; without the mark the grace would hide it.
- The grace (`off_since` + `rc_off_grace_min`) is only for a session that has a process and is off: someone switched it
  off by hand. A session never reported is left to the task's next report (covering it would need the full read of
  the app's records in the end-of-turn hook, which its time budget does not allow).

## D4. A wake is a local session start: memory admission and pacing

A session without a process is proposed for a wake only through an admission:

1. Order: supervisor, questions session, closing session, other children (by id). The questions session is first among
   the ones that can be woken, because it is where the developer answers from his phone. The order holds across the
   machine too: each admission notes, in `rc.json` (`pending`) and under the same lock, which roles of its supervision
   are still waiting, and a wake of a lower role (closing session, children) is deferred (`priority`) while another
   supervision has a questions session waiting, noted less than three windows ago. A note older than that is dropped,
   so a supervisor that died cannot hold the others back (a note dated in the future is not valid and is dropped too);
   a supervision with nothing left to wake removes its note.
   The first pass needs one more rule: the notes only exist after each supervision's first call, so with several of
   them calling at the same moment one could take its questions session **and** its closing session before the others had
   noted theirs. A supervision therefore does not grant itself a wake of a lower role while its own note is less than
   one window old (`deferred=settle`): the first call only notes (and grants its questions session, which is never held
   back); from the second window on it may grant them. The note keeps its first date while it is refreshed (`noted` in
   `rc.json`), and is dropped with it. A supervision alone on the machine waits at most that one window for its
   auxiliaries (the next poll of its watcher, 2 minutes later), never forever. When memory says WAIT or the cap is
   spent the reason shown stays `memory` or `cap`: the hold only matters when a grant was possible.
2. Cap: at most `rc_wakes_per_pass` (default 2) proposed wakes machine-wide in each `rc_wake_pass_min` (default 2: one
   poll of the watcher) minutes, kept in `rc.json` (`wakes`). A session already granted in the current pass keeps its grant. The cap is
   atomic across supervisors: `heavy-job` is asked outside the lock (it may take seconds, and the verdict cache has
   its own lock), for the room seen without it; then one file lock covers reading the grants, deciding and writing
   them, with the clock read inside the lock. A grant counts while `now - stamp < window`, so a stamp taken a moment
   later by another process counts too; expired grants are pruned in place and new ones are added, never written over
   a copy; and no call grants more than the number its memory verdict covered. The decision is a pure function
   (`rc.decide`) of the state, the rows, the clock and the verdict.
3. Memory: before granting new wakes, `heavy-job memory --need <rc_wake_need_pct x new grants>` (default 3 % per
   session). GO grants; WAIT or UNKNOWN grants nothing. `heavy-job` answers a usage error when the need plus its
   reserve (`memory_reserve_pct` of its own piece, 15 by default) passes 100, so `rc_wakes_per_pass` is clamped to
   `(100 - reserve) // rc_wake_need_pct` and `rc` prints a `NOTE` saying so; a need that not even one wake fits is said
   in the same `NOTE`, and an exit 2 is logged in `rc.log` instead of passing as a silent UNKNOWN. A verdict is cached for one watcher poll (120 s) and answers a
   later question it covers (a GO for at least that need, a WAIT for at most that need). Without `heavy-job` installed
   (the module is optional) there is no admission to pass.
4. Time budget. The end-of-turn hook is cut at 4 s and other checks run after this one, so in the hook the memory
   question uses the fresh cached verdict or, without one, waits at most 1 s; no answer is UNKNOWN (no block, no
   proposal), and that UNKNOWN is not cached, so the watcher asks again with its long timeout (15 s) outside any hook.
   `sessions` and `status` never ask `heavy-job`: they only read what the last admission stored. `rc --report` takes
   several sessions in one call (`ID=on ID=off …`, or bare ids with `--state`) and reads the app's records once, only
   for the sessions it names; the task reports all of them in one call.

A session left out is `deferred`: `memory`, `cap` or `priority`. `rc` shows it (`deferred=memory`, «aplazada por memoria»), the
census shows `rc=off(aplazada por memoria)`, and `status` adds `rc_deferred` (JSON) and one `RC-DEFERRED` line. A
deferred session is not in `RCOFF` and does not block the end of a turn: it is neither a failure nor a refusal.
The mark has no expiry: it is shown while the session still has no process and no `on` report, and a grant, an `on`
report or a process again clears it from view. Sessions with a process are never deferred.

`RCOFF` is one signal per **episode of loss**, not per set of sessions. The memory of «already told» is the session's
own `signaled_at` in `rc.json`: it is stamped when the line names the session and cleared when the session is seen
recovered (on and with a process: an `on` report of a live session, or the watcher finding it so), so a second loss of
the same session, even within the 48 hours of the shared announcement memory it replaces, is signalled at once. While
the episode stays open and signalled, the watcher repeats the line at most once every `rc_resignal_min` minutes (30; 0
never), so a supervisor that lost it does not depend on ending a turn for another reason. A pass takes a grant of the
cap only for a session that will be named in that same pass, in an `RCOFF` or in an end-of-turn block: the watcher
admits only the sessions due for a signal (new, or past the repeat period), and the end-of-turn hook only those that
still have a block left in their window; a session already told that waits for its wake takes no grant until its repeat
is due, so quiet passes never use a place of the cap. A session already told that has a process is named again in a
line another session caused, as context, and takes no grant.

A session that `RCOFF` names also blocks the end of its supervisor's turn, naming each session at most twice in each
`rc_block_window_min` minutes (default 60), whatever the set it comes in. Counting per set, as before, restarted from
zero every time the set changed, and a memory verdict that alternates GO and WAIT changes the set on every pass; per
session and per window the number of blocks stays bounded.

## D5. Less than 12.5 minutes once the supervisors are back, with nothing from the developer

After an app restart every session has lost its process. Two paths reach the supervisor:

- a supervisor that came back on its own polls `rc` every 2 minutes in `wait`, and `lost` sessions need no grace;
- a supervisor that stayed dead is woken by the task within 15 minutes; the `dead` wake-up text now tells it to run
  `rc` and switch Remote Control on in that same turn, and its end-of-turn block enforces it.

The count, for 10 supervisions with 10 questions sessions and 19 auxiliaries (closing sessions and children), all
without a process, memory GO and the defaults (2 wakes per 2-minute window machine-wide, watchers polling every 2
minutes, one turn of about a minute to wake a session and switch it on):

- The cap gives one wake a minute. The 10 questions sessions go first machine-wide, and no closing session takes a place
  before them (the first-pass hold above), so they take exactly 5 windows: the last one is granted 8 minutes after the
  supervisors' first admission pass and is on about a minute later (simulated: 9.0 min from that pass; 9.9 min from the
  return of the app when the supervisors come back at once, which adds their first poll).
- The 19 auxiliaries follow at the same rate: about 20 minutes more (simulated: 31.7 min from the return).
- The count above is from a supervisor's **first admission pass**, which is the end of its revive turn: its last
  questions session is granted 8 minutes after it (5 windows of 2 minutes, the first at minute 0) and is on 1 minute
  later, so 9 minutes. From the moment the supervisor has a process the time is those 9 minutes plus the minutes until
  that first pass, one for one (simulated: 0 minutes 9.0, 2 minutes 11.0, 3 minutes 12.0, 4 minutes 13.0, 5 minutes
  14.0). So **less than 12.5 minutes holds only while the first pass comes within 12.5 - 9 = 3.5 minutes of the process**;
  a revive turn that lasts 5 minutes gives about 14. The count also assumes `revive_max_per_pass` 0 (no cap on how
  many supervisors the task revives in one pass); a cap spreads the supervisors over several passes of the task and the
  time grows by the number of 15-minute passes it needs.
- The bound is **12.5 minutes from the moment the supervisors have a process again, under that condition**, with memory GO. It does not
  count the time until they have one: a supervisor that came back with the app polls `rc` at once, but one that stayed
  dead is woken only by the task of the app, which runs every 15 minutes, so from the return of the app the questions
  sessions are on between about 10 minutes (supervisors back at once, 9.9 simulated from the return of the app) and about 25 minutes (every
  supervisor woken by the first run of the task at minute 15: 24.9 simulated; two woken then and the rest back: 18.1;
  four: 20.3). The documents and tests say these two figures; none promises 20 minutes from the return of the app.
- **Known limit: a clock that steps back.** A grant dated more than a window ahead of `now` is invalid and no longer
  fills a place of the cap (D14, minors). When the clock steps back by more than a window (120 s) the grants taken just
  before it are dropped all at once, so for one pass the cap can be exceeded by the number of wakes already granted. It
  happens once per step and the next pass counts from the new clock; fixing it would need a monotonic clock shared by
  every process that takes a grant, which the state file does not give. Not changed here.
- With the task every 5 minutes the worst case would be 14.9 minutes; 4 wakes per window instead of 2 would give 20.9.
  Neither is changed here: the task's period is set in the app, and the cap was decided for memory.

With memory WAIT nothing is woken. The test runs this count with the real admission function and a fake clock, and
the other tests build the state, the processes and the memory verdict synthetically.

## D6. Open hypothesis, not implemented

Waking a session spends one model turn for a line that asks it to do nothing. A `UserPromptSubmit` hook could
recognise the wake marker and stop the prompt before the model runs, keeping the process alive at no model cost. It is
not implemented: whether the app counts a session as active (and accepts `set_remote_control`) when its prompt is
stopped by a hook cannot be tested without the real app.

## Decisions taken while implementing

- The list lives in `scripts/` (a tool of this repository, not exported) because only the validator reads it.
- `heavy-job` UNKNOWN is treated as WAIT (the rule of the memory admission: never as if it were GO).
- The gate also caught the account-switch scheduled task (`suggest_connectors` and `set_remote_control`, evidence
  `evidence/gate-fails-on-develop.txt`). It is fixed in the same change, and what that task no longer does is a
  decision, not an omission:
  - **Missing connectors go to the summary as «Necesita decisión: conectar <nombres> en esta cuenta».** That is the
    documented way for a scheduled task to hand over something only the developer decides; authorising a connector is
    his alone, from a session in front of him. The task runs `account-switch brief --scheduled`, which gives the
    missing connectors as data and names no tool of the list; the interactive `brief` keeps its Connect step.
  - **Remote Control of the sessions of a supervision is restored by their supervisor**, without grace: after an
    account switch those sessions have no process, so they are lost (D3) and `RCOFF` names them at once, within the
    admission (D4).
  - **Remote Control of sessions outside any supervision is not restored by the task**, which could only do it with
    `set_remote_control`: that opens an approval dialog in a scheduled session, so it never worked without his click. It was
    a known limit of this change, and they were restored by nobody after an account switch; `account-switch-wakes` lifted it: the first session in bypass permissions that starts
    after the switch gives it back to every session that `account-switch remote-check` still lists.
