# Design — notice center

## Reuse

| Piece | Domain or common | Where it was searched and what was found | Decision |
|---|---|---|---|
| Which matters need a decision, their texts and their priorities | Domain | — | own |
| What counts as present, seen, worse, resolved | Domain | — | own |
| Grouping, deduplication, inhibition, waiting times | Common | this repository: none. Prometheus Alertmanager does it for server alerts, in Go, without a desktop or presence | idea only, see below |
| Showing, replacing, withdrawing, buttons | Common | platform: `org.freedesktop.Notifications` through Gio (`python3-gi`, present with GNOME). `libnotify` gives no signal to a process that did not send the notice | Gio, no new dependency |
| Replacing the notification daemon (dunst, mako, swaync) | Common | dunst has stacking by tag and scripts, but under GNOME Shell the bus name already has an owner | not used |
| Presence | Common | platform: `org.gnome.Mutter.IdleMonitor` with watches, no polling. logind `IdleHint`: not updated by every remote desktop | Mutter; without it, present |
| Keeping the process alive | Common | platform: systemd `Type=notify`, `WatchdogSec`, `Restart=on-failure` | systemd |
| Store shared by many short processes | Common | this repository: JSON with lock and atomic replace (`resume_ledger`) | same pattern |
| Explanation session | Common | Claude Code: `claude -p --session-id`, `claude --resume --desktop`, `claude://code/new` | documented commands |
| A complete notice proxy for GNOME | Common | GitHub and the web: Keep and ntfy are servers; GNOME extensions only group visually | nothing fits; written here |

### Taken from other projects

Only ideas; no code, text or data is copied, so no licence notice has to be kept.

- **Source:** https://github.com/prometheus/alertmanager, Apache-2.0, commit `2084d0d5a1155308ce7c06da5b33ecee3671f370`,
  read through its documentation (https://prometheus.io/docs/alerting/latest/alertmanager/ and `/configuration/`).

  | Outside file | Taken | Left out, and why | Where it goes here |
  |---|---|---|---|
  | documentation, "Grouping", `group_wait`, `group_interval`, `repeat_interval` | idea: wait a moment to join what starts together, space the following ones, do not repeat what is unchanged | routing tree, receivers: one reader, one screen | `policy.py` |
  | documentation, "Inhibition" | idea: one matter hides others while it lasts | label matchers: a key pattern is enough | `inhibit` in the config piece |
  | documentation, `resolve_timeout` | nothing | resolving by silence: several senders here notify once and never repeat (K2) | — |

- **Source:** https://github.com/dunst-project/dunst, BSD-3-Clause, commit `d2f0202677c4be38adfea466517a703f5a50d4b3`, read
  through its manual.

  | Outside file | Taken | Left out, and why | Where it goes here |
  |---|---|---|---|
  | manual, `dunst_stack_tag`, `idle_threshold` | idea: a tag makes a notice replace the earlier one; do not let notices pass while the user is away | its drawing, rules and history | `store.py`, `center.py` |

Practice followed and where it was read: interrupt only for what needs a person and can be acted on
(https://sre.google/sre-book/monitoring-distributed-systems/), withdraw notices that no longer apply and do not use them for
what needs no attention (https://developer.gnome.org/hig/patterns/feedback/notifications.html), a stable key for trigger and
resolve (https://docs.pagerduty.com/developer/send-alert-event), and the notification protocol itself
(https://specifications.freedesktop.org/notification/latest-single/).

## Parts

```
pieces ──► lib/notice_client.py (core) ──► notice post|resolve ──► store (one file per matter)
                    │ no module / no service                            │ directory monitor
                    └──► single direct slot                       center (service)
                                                       policy (pure) · desktop (Gio) · explain
```

| File | One responsibility |
|---|---|
| `global/scripts/lib/notice_client.py` (module `core`) | What a piece calls: `post(...)`, `resolve(...)`. Uses `notice` when installed, else the earlier way. Never raises |
| `global/scripts/notice` | Command line, and nothing else |
| `global/scripts/lib/notices/store.py` | Matters on disk, lock, merge of repetitions |
| `global/scripts/lib/notices/policy.py` | Pure function: matters + clock + presence + screen → what each slot must show and when to look again |
| `global/scripts/lib/notices/center.py` | The service loop, against ports for desktop, clock and processes |
| `global/scripts/lib/notices/desktop.py` | Gio: notices, presence, owner of the bus name, timers |
| `global/scripts/lib/notices/direct.py` | Single slot through the real `notify-send` when there is no service |
| `global/scripts/lib/notices/explain.py` | The explanation session, its draft and the text given to the model |
| `global/scripts/lib/notices/replay.py` | A log of earlier notices through the same center, with a desktop that only counts |
| `global/scripts/lib/notices/commands.py` | Which commands are allowed, and running them with their limit |
| `global/scripts/notify-send-gate` | The stand-in for scripts outside the toolkit |

## Decisions

### D1. A matter and its fields

`notice post KEY TITLE TEXT` with:

| Field | Meaning | Default |
|---|---|---|
| `--needs KIND:VALUE` | needs the developer (a decision), and where its answer goes: D2. Without it, informative | informative |
| `--severity low\|normal\|high` | `high`: something the developer ordered is stopped, or something is being lost. `low`: something is on it already, so it is only in the list (D4) | `normal` |
| `--state S` | what distinguishes this situation of the matter; a change of state is a real change | empty |
| `--ttl SECONDS` / `--until EPOCH` / `--until-resolved` | life | informative: 600 s; decision: until resolved. The `--ttl` of a decision runs from when the developer closes it (D3) |
| `--detail TEXT` (`-`: stdin) | context for the explanation, up to 6,000 characters | empty |
| `--option JSON` (up to 4) | `{"label", "effect", "argv"}`: a choice, its consequence and, if there is one, the command that records it | none |
| `--action JSON` | `{"label", "argv"}`: an extra button that runs this | none |
| `--check JSON` | `argv` that answers 0 still holds, 1 no longer; anything else or 10 s without answer: unknown, kept | none |
| `--project DIR`, `--app NAME` | the project it is about, and who sends it | empty |

Limits: key 200, title 200, text 1,000 characters; control characters are removed; longer text is cut, never refused.

Every `argv` has to match a line of the config piece: of `checks` for what runs by itself, and of `commands` for an option or an
action, which only run when the developer chooses or presses. A line has the script, its first words and its options, for example
`routines login --window`: all of them have to be there and no other option may be, so the line of a refusal never records an
approval. The path of the script is compared after resolving it, and what is stored is the path of the config piece. A folder is
not enough: some scripts run whatever they are given. Any other `argv` is left out of the stored matter and named on stderr.
`routines notify`, which restricted routines may run, does not accept `--check`, `--action` or `--option`.

Exit codes of `post`: 0 stored, or delivered directly; 1 neither; 2 wrong usage. `resolve` of something absent is 0.

### D2. What may be a decision

A notice is not another channel of questions: it only leads to the place where the answer is kept. So a decision names that
place. A `--needs` of another kind, or empty, leaves the matter informative until resolved and says so on stderr:

| `--needs` | Meaning | Ends when |
|---|---|---|
| `resume:<batch>` | a batch of `resume-approval` waiting for approval | the batch closes |
| `hand:<what was tried>` | neither a session nor an automatic task can do it, and this says what they tried | `resolve` or its check |

What a session, an automatic task or a supervisor is still going to solve is informative, whatever its severity; it becomes
a decision when that way is exhausted. Until then, if it only says that something is stopped and being mended, it is `low`.

### D3. Merge of repetitions

Posting an open key keeps `first_at`, updates texts and adds one to `count`. It counts as **changed** only if `state`
differs, `severity` rises, or an informative matter becomes a decision. Changed clears `seen` and `shown`. A different
text, number or time is never a change. An informative life starts at `first_at`, so a repetition does not extend it; after a
change it starts again.

A decision does not run out while nobody has seen it, unless its sender gives an absolute end (`--until`). With a `ttl`, it
ends that long after the developer closed its notice, or after its last repetition if that came later: so one that nobody
will ever resolve does not stay in the list for good, and one that goes on happening stays closed. What was opened and not
decided has no end.

**A press is not an answer.** It marks the matter as seen only until `back_at`, `session_keep_h` (24) hours later. From then
on the matter reads as not seen, so its notice comes out again, unless it was resolved, left as it is, or changed before. It
depends on nothing else: neither on the scheduled task, nor on the session having been shown, sent, archived or deleted.

A resolved matter that comes back within `flap_s` (600) keeps its `seen` and `shown`. After that it is new, except that an
informative one shown in the last `repeat_s` (14,400) with the same state is stored and not shown.

### D4. What is shown

Two slots, each with one notice at most:

A matter of `low` severity is in neither: it is only in `notice list`. When it gets worse its severity rises, which is a
change, and it comes out.

- **Decision slot:** every open decision. One matter: its title and text. Several: "N matters need you" and up to 4 lines,
  by severity and then age, then "and N more". Matters whose titles are equal up to a colon ("Resumes: shop", "Resumes:
  blog") are one line that names up to 4; if there is no other line, that is the whole notice. Seen matters do not bring the notice; when something not seen does, they are
  counted in the last line.
- **Passing slot:** informative matters not shown yet, `transient` and always `normal`, so the desktop removes it by itself. Several: one notice
  with the same 4 lines. The service withdraws it anyway when the life of its last matter ends, because behind an urgent
  banner it would wait and come out late.

GNOME 46 decides the banner with the urgency the notice had **before** a replacement, and replaces without a banner only
what is being shown. So urgency never changes by replacement. There are three operations:

| Operation | How | Used for |
|---|---|---|
| appear | close the previous one, send a new one (identifier 0): `critical` if a matter not seen is `high`, else `normal` | something new, or worse |
| rewrite quietly | close, send a new one with `low`: it goes to the list without a banner. If a `high` matter is still waiting on screen, replace it as `critical`, which redraws it in place | lines that go or join |
| withdraw | close | nothing left |

Every notice of the decision slot carries the `default` action, the intermediate ones too: without it GNOME turns a press
into a plain close.

### D5. When

- Present means less than `presence_idle_s` (180) since the last input.
- Absent: nothing appears (no banner); what is already there is rewritten quietly or withdrawn.
- On return, after `return_wait_s` (3): expired matters are dropped, every check runs (at most 4 at a time), and what has
  not appeared yet does. A decision that had already appeared and was not seen appears again only after an absence of
  `reappear_after_s` (1,800) or more: three minutes without input are not a reason to insist.
- Present: a new or changed matter waits `group_wait_s` (30; 5 if `high`) and then joins the notice. It appears if the last
  appearance of its slot was at least `group_interval_s` (300) ago, or if it is `high`; otherwise it joins quietly and the
  appearance comes when the interval ends, once for all. An unseen decision that left the screen without an answer (something
  held it, or it was over and came back) waits for that turn too, and never jumps it.
- The checks before an appearance are one round: an answer counts until the round ends, however long the others take, and it
  covers the decisions already seen that the last line counts. A `high` one waits only for the unseen ones: the seen are
  checked just after, and the line is corrected without a banner.
- While a decision with a check is on screen, it and the seen ones are checked again every `recheck_s` (300), only while present.

`inhibit`: lines `WHILE => HOLD HOLD...`, each one a key pattern. While an open matter matches `WHILE`, those that match a
`HOLD` are listed and not shown. Shipped: an account without usage holds stopped supervisions and resumes, which cannot be dealt
with until it returns. `mute`: patterns that are listed and never shown.

### D6. Closing is not answering

- Closed by the developer (reason 2) without a press of that notice before it: its matters become `seen`.
- Expired, closed by the service, or lost with the desktop: not seen.
- Every mark and every end names the version of the matter it is about. What changed meanwhile, or was posted again, is
  another situation: a press or a check of the earlier one says nothing about it.

`seen` is never an answer: nothing is written in any queue.

### D7. Pressing

1. The first press of a notice counts; the rest, and the close that GNOME sends after it, are ignored.
2. Checks run again. Nothing left: passing notice "Already solved", no model call. The same if the last matter is solved while
   the explanation is prepared: nothing opens, and the prepared session counts as archived.
3. "Preparing the explanation…" appears at once in the same slot.
4. `claude -p` with a fresh `--session-id` and a `--name`, no tools, no customisations, low effort, the configured model,
   limit `explain_timeout_s` (45), in `session_dir`, without the variables of a parent session.
5. `claude --resume <id> --desktop`, limit 20 s, with a pseudo-terminal: it refuses a redirected output (seen in 1.1).
6. If 4 or 5 fail: `xdg-open claude://code/new?folder=…&q=…` with the facts and options readable in the draft. If that
   fails too, the notice comes back with "could not be opened" and the matters stay not seen. The developer sends the draft,
   so the texts of the matters go in it inside the same block declared as data.
7. Opened: matters become `seen` and the slot is withdrawn. They stay open until their sender resolves them, and come out
   again if the session ends without a decision (below).

One preparation at a time. If the same set of matters, with the same states, already has a session that is not finished,
step 4 is skipped and that one is opened. The body of the notice always explains; the extra button of `--action`, shown when
the notice is of one matter, runs its command, and if it fails a passing notice gives the command to run by hand.

Commands of steps 5 and 6 and of the button start in a scope of their own (`systemd-run --user --scope --collect`), with the
display variables that the user manager has at that moment: otherwise an app started by a press would die with the next
restart of the service.

### D8. The explanation and its session

One section for each matter, in the order of the notice: what happens, why it is for the developer, numbered options with
what each one causes, and what happens if nothing is done. A decision whose sender gives no option has two, the same for
every sender: that this session looks at it and puts it right, asking there for what needs permission, and to leave it. `choose`
applies the second: the matter stays open and quiet until it changes, and its session has nothing left to wait for. So
there is always something to choose, also for the plain text of a script of somebody else. The data goes inside a delimited block declared as data.

The same text has the standing instructions for the conversation that follows. To apply a choice, the session runs
`notice choose KEY N VERSION --order '<their words>'`, which runs the stored, allowed command of that option, and nothing
copied from the data. The words go to the commands that ask for them, where `{order}` is, with the environment of that session,
and then VERSION is required too, so a yes never covers what joined after the explanation:
the yes to an expensive resume needs both, and it refuses where the developer has not just written. An
option without a command is done by the session as any order of the developer. If the matter is no longer open, or is not the
version that was explained, `choose` says so, with what it says now, and runs nothing (exit 3). The session works with the permissions
the app gives it, and asks the developer there for what needs one. When nothing is left it says so; it does not archive itself.

- **Who answers for it:** the service, which records each session it opened (identifier, matters, states, time).
- **When it ends:** when its matters are resolved, or left as they are by the developer, and nobody has used it for 10 minutes, so it does not close on who is still
  reading or writing in it; or `session_keep_h` (24) hours after its last use; by then the notice of what was not decided is out again (D3), and a press
  prepares another one. One sent from a draft does not say its matters: it ends after 30 quiet minutes once none of those that
  a draft was opened for in the last 24 hours waits. One that is not in the app, because it was never shown or the developer deleted it, is not listed.
- **Who archives it:** the scheduled task of the app that already archives its own earlier runs, every 15 minutes, without
  asking; archiving itself would put a request for permission in front of the developer. That task
  (`reanimar-supervisoras`) asks `notice sessions --finished`, archives those that are not running and says it with `notice sessions --archived ID`. Only the app can archive, and the service never writes in the files of the app: it
  reads there which sessions of `session_dir` are archived, and so finds the drafts that were sent. `notice doctor` names the ones left.
  The app keeps thousands of records, with a copy for each account: only the newest copy of each is looked at, only those of
  `session_dir` are read whole, and a press reads them only when it may open again a session it had already prepared.
- `session_dir` defaults to a folder of its own in the state directory, outside any repository: project supervision does not
  count it. An account change and the revival task leave alone what runs in that folder. No transcript is deleted.
- The app asks once whether `session_dir` is trusted (seen in 1.1). Only the developer answers that; installation tells them.
- It is opened by the press, with the command line of the vendor, not by `start_session`, which only works inside a turn of
  a session. Task 1.1 proves it on the real app before anything relies on it.

### D9. Service

`Type=notify`, `WatchdogSec=120`, `Restart=on-failure`, `RestartSec=5`, at most 5 starts in 10 minutes. It runs with the
Python of the system, the one that has `python3-gi`. Exit 78 (`RestartPreventExitStatus`) when Gio is missing or another one
holds the lock. It does not look at the role of the machine: it only shows what the pieces of that machine post, and the
ones that a standby machine holds post nothing there.

It holds a lock file while alive: that is how the client knows, without waiting. Who asks takes it shared, so two that ask at
once do not take each other for a service, and the service tries for a second before it gives up. It writes the last revision it processed; a
matter waiting more than 20 s for an alive service counts as no service.

On start, when the owner of the bus name changes, and when it finds a direct notice of D10 (also after being stuck), it
closes the identifiers stored and sends again what corresponds: GNOME forgets to whom it has to tell the presses when the
sender ends, so an inherited notice would be deaf. After a restart of the service the notice goes back without a banner,
since it was already on the desktop; with a new owner of the bus name the desktop is empty, and it appears. A press whose
explanation was being prepared counts as not seen.

A desktop that does not answer is tried again every 30 s. An error inside the service ends it, and systemd starts it again; one
in its start also discards what it had written, or it would repeat for ever. What is on screen is written at once, so the next
process can close it. With the disk full it goes on with what it remembers and tries to write again.

`notice doctor` says: service alive, processing, desktop, presence, `claude` and its options, the real `notify-send`, whether
the stand-in is the first in `PATH`, and sessions past their end. Exit 0, or 1 with what is missing.

### D10. Without the service

The client uses the real `notify-send` by absolute path, always replacing its own previous notice, and only for decisions;
an informative one stays in the list. The same key and state is not repeated within `repeat_s`. Pressing it opens nothing,
because nobody is listening: the text ends with the command that does (`notice open`).

Without the module, or when its program fails, the client uses `notify-send` by itself. Each key keeps its own place there:
the identifier that the desktop gave is kept in the runtime folder of the user, for that desktop only (the numbers begin
again with each one), and the next notice of the key takes its place; two at once wait for each other. When nobody says which
desktop it is, or `notify-send` cannot do it, it goes as any other.

A sender waits 5 s at most, all attempts included, and the way round the center never goes through the stand-in, which would
ask the center again.

**A rehearsal reaches no desktop.** A program with another home than the one of its user, with a store of its own or inside a
test is a trial, and nothing it says is for the developer. `notice_client.desktop_env` gives the address of the real bus only
to the machine at work, also when a timer started without it, and to a trial an address that does not exist: without one the
libraries find the real bus alone. Every way out uses it: the client, the center, the way round without the service, the
stand-in and `account-switch`. A trial that wants a bus of its own names it in `$NOTICES_BUS`. It opens nothing in the app either: it prepares and opens
only with stand-ins that are in its own folder. An older program that calls
`/usr/bin/notify-send` by its path does not pass through here.

### D11. The stand-in

`notify-send-gate` accepts the usual options. With `-A`, `-w`, `-p`, `-r` or an unknown option it runs the real one
untouched. Otherwise: key `notify-send:<app>:<title>`, critical → `hand` with a `ttl` of `stray_ttl_s` (172,800: one that repeats every day stays closed), since nobody
else is known to be on it; any other → informative. It finds the real one in `/usr/bin`, `/bin`, `/usr/local/bin`, never
itself. The override declares it and links it; the installer does not write in `~/.local/bin`. A script that tells a trouble
and later its end gives both the same hint `string:x-canonical-private-synchronous:<name>`, with which desktops already
replace a notice: the key is then `notify-send:<app>:<name>` and the second takes the place of the first. What the notice center does not take
goes to the real program too.

### D12. Senders

| Sender | Key | Kind | Resolved by |
|---|---|---|---|
| watchdog, supervision stopped | `supervision:stopped:<lock>`, state = reason | informative until resolved while something will wake it; `hand` when nothing will: it waits for an answer of the developer, which no wake-up gives; its process died and the revival is not held by memory; or it has been stopped for an hour or more (six, for the usage limit, whose window is of five) and no nudge of this pass went out. Informative is `low` here: only in the list | its next good pass; check `supervisor-lock watchdog --still stopped:<lock>` |
| watchdog, no questions session | `supervision:no-questions:<lock>` | informative until resolved, `low`: the supervisor opens that session, and its questions wait in `ask-queue` | its next good pass; check `--still no-questions:<lock>` |
| watchdog, reports not seen | `supervision:reports`, state = turn | informative until resolved | no report left unseen |
| turn ended without a watcher | `supervision:stopped:<lock>`, state `no-watcher` | informative until resolved, `low`; `hand` from the watchdog, as any other stop, if nothing wakes it | check `--still stopped:<lock>`. Its last beat is recent, and the app still writes for a moment after the turn: neither is a sign of life (60 s). In a stop found by the watchdog, quiet for long, anything written is |
| resumes waiting | `resume:<project>` (a second folder with that name adds a mark of its path), state = times it has grown and which sessions it had then. A new batch of the same sessions, when the one before ended without an answer of his, goes on with its state: what he closed stays closed (D3) | `resume:<batch>`, with options; both the yes and the refusal are options with a command that names the sessions it shows, never "all". An archived session is not asked about, and leaves the question if it was in it. `low` in a paused project, and when all it would bring back is the session that writes the reports and its questions session already asks | the batch closes or is answered; check `resume-approval still <batch>`. One that leaves rewrites it quietly; one that ran and stopped again since it was asked about counts as a new one |
| resumes of unknown project | `resume:unknown-project`, state = the last time one joined | `hand`, with its option; it names them all, and is rewritten quietly when one leaves | none left |
| several projects with resumes waiting | `resume:several` | informative; only where nothing groups the notices | it is not posted with this module |
| approval not readable, or its file damaged | `resume:unreadable`, `resume:damaged` | informative, 1 h and the default | life |
| resumes of a project over their budget | `resume:spent:<title>` | informative | life |
| account switch, no usage | `account:usage` | informative until that time: nothing can be decided about it | time, usage back, another switch |
| account switch, summary | `account:switch`, state = event | informative | life |
| account switch that needs a person (sign in, last resort) | `account:incomplete`, state = cause (`login`, `stopped`) | `hand` | a session claims the switch, the switch ends, another one starts, or the sign-in works; `--until` the switch expires. A supervisor that only this notice told of and is still stopped then is told by name in the next row: at once if the switch expired, after the time of any stop if a session took it |
| account switch, differences | `account:differences`, state = the last time there was something new; it has all that still holds, and is rewritten quietly when a part of it is over | `hand` while a supervisor (`high`) or another session that only he can open is in it, or while nobody put the sidebar back, and it says the step; the rest is informative: no step of the developer changes it | every audit, and the watchdog at each tick, rewrites it with what still holds, also when it was not asked to tell. Nothing is left of what it said, or another switch; `--until` the switch expires, except with a supervisor still stopped, which is audited until it is back |
| account switch, its own file damaged | `account:damaged`, state = file | informative; `hand` when no good copy is left, `--until` the switch expires | life |
| routine failed | `routine:failed:<id>`, state = streak reached or not | informative until resolved; `hand` after `routine_failures` (3) in a row, since no session answers for a routine; the text has the command that disables it. The count is stored with the routine and the notice of that run goes out even inside the 12 hours between notices | its next good run, its disabling, removal or a new sign-in; check `routines failing <id>` |
| routines paused by usage | `routines:paused` | informative until the usage is back | that time, or the pause is cleared |
| routines sign-in | `routines:auth:<kind>` | `hand`, with action | the alert is cleared |
| `routines notify TITLE TEXT` from a prompt | `routines:<title>` | informative, 12 h (`routine_ttl_s`); with `--needs`, no end unless it is given | life, or another one with the same `--key K` (`routines:<K>`), which takes its place: "it works again" after "it is down"; the options of `post` are accepted except `--check`, `--action`, `--option` and `--until-resolved`: nobody would resolve it |
| app relaunch | `app:<kind>` | `hand` when the app does not come back; informative otherwise | the app is back, or the state is readable |
| session copies between accounts | `sessions:new`, `sessions:failing` | informative: the first `low`, only in the list, since the app reads them when it starts; the second until resolved | life; the next good pass |
| fallback mode | `fallback:mode` | informative | life |
| fallback provider | `fallback:down`, `fallback:credit`, `fallback:credential` | informative; `hand` for a refused credential or no credit left in any provider. The text names no provider: several with one cause are one matter | the opposite event, in the three places that today only log it (`cli.py`, `runner.py`), not only in `notify.py`; the return to the plan ends the first two |

Severity is `normal` except for what stops everything or an order of the developer, which is `high`: a supervision, an
account switch, an app or a sign-in of the routines in `hand`.

`supervisor-lock watchdog --still KIND:LOCK` answers 0 while it holds, and 1 when the lock is gone, paused or healthy: a pass
of the watchdog never visits those, so it could not resolve them. `alert_due` also has to fire when an informative stop becomes
`hand`, since today it alerts once per stop.

What a switch left stopped is told by the watchdog and by the audit. Only one of them looks at a time, from reading the event to
keeping what he was told (`telling`): the audit waits, and the watchdog leaves it for its next tick, unless the
other look has been on for 15 minutes; an audit that took longer than that looks once more, and if that one froze too it tells nothing. The record of the last resort, which a claim also writes, is read and changed under the
lock of the event.

Whoever records "notified" does it from the exit code: `routines notify` returns the one of the client instead of always 0.

`$SUPERVISOR_NOTIFY` and the equivalent variables keep working: when set, they receive title and text as before.

### D13. Packaging

Module `notices`, depends on `core`, config piece `notices`, contract `notice`. The client is in `core` and names
`scripts/notice` in `project_provided`, as other modules do with what they do not ship.

`services.py` learns a unit without timer: enable and start, restart when its unit, its scripts or its config changed since
the last start, disable on uninstall, and retire when its module is no longer installed.

`scripts/cloud/setup.sh` installs `python3-gi` and `dbus`; in the cloud, the test of the desktop adapter fails, and is not
skipped, when they are missing. They run with the Python of the distribution, the only one `python3-gi` is built for.

A test reads the sources of `global/` and fails if a file other than `notices/direct.py`, `notify-send-gate` and the client
starts `notify-send`.

## Edge cases

Two senders at the same instant (lock); a damaged matter file (set aside, the rest goes on); clock moved backwards (a
moment that is now in the future counts as long past, and a life that cannot be measured is over); full disk (the client falls to direct delivery, and a service that
cannot write one single byte leaves its notice on screen when it ends, so each start adds one until there is room); a session without a project that is
too long to be reopened, only with `fresh_context_tokens` on (off by default): the yes to all of them is refused and says why; more than 200 open matters (the
oldest informative ones go first, a decision is never dropped); the last resort speaking, or another switch recorded, in the
instant between an audit reading the record and telling (told twice, or of the switch before, until the next look); a press just as the matter is resolved; the desktop session
closed and opened again; two services started by mistake (the second one exits 78); markup characters in the text (escaped).
The notice carries no `desktop-entry` hint: with one, GNOME destroys it when the service stops.

## Not done

No notice for each item of `ask-queue`: its questions session shows them, and a notice would repeat the question. No own
window, no sound, no phone, no learning of what the developer usually closes, no automatic answers.
