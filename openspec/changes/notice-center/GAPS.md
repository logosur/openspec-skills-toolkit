# GAPS — notice-center (spec review)

> **Mode:** A
> **Real status:** nothing implemented. Review of the artefacts against the code of `origin/main` and the sources of GNOME Shell 46.

## Methodology

Independent reviewer, read-only, who did not write the change; the author confirmed each FACT in the source before changing the artefacts.

| Iter | Focus | Result |
|------|-------|--------|
| 1 | Senders, GNOME, contradictions, packaging, security | G-01 to G-23 |
| 2 | The project's supervisor: what may interrupt, and who answers for the temporary session | G-24, G-25 |
| 3 | The rewritten artefacts, by the same reviewer | see «Confirmation» |

## Consolidated matrix

| ID | Sev | Gap | Evidence | Status | Where |
|----|-----|-----|----------|--------|-------|
| G-01 | blocker | GNOME decides the banner with the urgency before the replacement | `notificationDaemon.js:203-240`, `messageTray.js:574,911` | HYDRATED | D4, three operations; task 1.2 |
| G-02 | high | A notice without `default` action turns a press into a close | `notificationDaemon.js:236` | HYDRATED | D4; "Pressing the notice that could not be opened" |
| G-03 | blocker | After a restart nobody hears the earlier notice | forwarding daemon, `_untrackSender`, `_emitSignal` | HYDRATED | D9; "The service restarts" |
| G-04 | high | A notice sent directly is deaf and would coexist | the same | HYDRATED | D9, D10 |
| G-05 | blocker | One alert per stop hides the later decision | `watchdog.py`, `alert_due` | HYDRATED | D12; "A stop that gets worse"; 5.3 |
| G-06 | high | No healthy pass for a released lock or a paused project | `cmd_watchdog`, `continue` on pause | HYDRATED | D12, `--still` |
| G-07 | high | The audit posts after the event ended | `account-switch`, `audit --notify` | HYDRATED | D12 |
| G-08 | high | A notice that asks to open a session was informative | `account-switch:1961` | HYDRATED | D12, `account:incomplete` |
| G-09 | high | The opposite fallback events are only logged | `cli.py:148`, `runner.py:1251,1287` | HYDRATED | D12; 5.6 |
| G-10 | high | A routine that never runs again stays open | `routines` | HYDRATED | D12; "A routine that will not run again" |
| G-11 | blocker | A restricted routine could store any command | `routines:411`, `machine-role exec-if-active` | HYDRATED | D1, list of commands; "A restricted routine" |
| G-12 | high | The session has tools and holds the senders' text | former D8 | HYDRATED | D8, `notice choose` |
| G-13 | high | An app started by a press dies with the service | systemd control groups (INFERENCE) | HYDRATED | D7; "The service restarts after a press"; 7.2 |
| G-14 | high | `services` only knows timers | `services.py:362,393` | HYDRATED | D13; 6.2 |
| G-15 | high | Exit 0 before being ready is a failure for systemd | `Type=notify` (INFERENCE) | HYDRATED | D9 |
| G-16 | high | Joining in 30 s against an interval of 300 s | former D4 | HYDRATED | D5; "Another one within the interval" |
| G-17 | high | Two sections of the design had no requirement or task | — | HYDRATED | spec; 2.5, 4.4 |
| G-18 | high | The cloud runner has neither Gio nor a bus | `scripts/cloud/setup.sh` | HYDRATED | D13; 3.4 |
| G-19 | low | The client names a script of another module | `global_tree.py` | HYDRATED | D13 |
| G-20 | low | `routines notify` always exits 0 | `routines:1490` | HYDRATED | D12; 5.2 |
| G-21 | low | A passing notice behind an urgent one comes out late | `messageTray.js` | HYDRATED | D4; "News held behind an urgent banner" |
| G-22 | low | Two scenarios that could not fail | former spec | HYDRATED | spec; 7.2 |
| G-23 | low | The body of a notice with an action did not explain | former D7 | HYDRATED | D7 |
| G-24 | high | A decision without an admitted reason would be a second channel of questions | request of the supervisor | HYDRATED | D2; "A decision says where its answer goes" |
| G-25 | high | Nobody answered for the temporary session or archived it | request of the supervisor | HYDRATED | D8; "The temporary session has an owner and an end" |
| G-26 | high | A direct notice stays deaf next to the real one when a stuck service recovers | former D9 | HYDRATED | D9 |
| G-27 | high | Third failure in a row silenced by the 12 hours between notices, and no count kept | `routines:1053` | HYDRATED | D12; "Three failures in a row"; 5.2 |
| G-28 | high | An urgent informative matter would stay until closed | `messageTray.js:1075,1186` | HYDRATED | D4, passing slot always normal; severities in D12 |
| G-29 | high | `queue:<id>` had no sender and would repeat the question | former D2 | HYDRATED | removed; «Not done» |
| G-30 | high | Nothing recorded that a session was archived | former D8 | HYDRATED | D8, `notice sessions --archived` |
| G-31 | low | Texts that contradicted each other: options of `routines notify`, default life, rewriting while absent, idle service taken for stuck, row of `no-watcher` | former D2, D5, D12, spec | HYDRATED | the same places |
| G-32 | high | `claude --resume --desktop` refuses a redirected output | tried on the real app (1.1) | HYDRATED | D7; 4.2 |
| G-33 | high | A press, a check or an end of an earlier situation closed the newer one | `store.end`, `store.mark` by key | HYDRATED | D6, versions; `Elsewhere` in `test_notice_break.py` |
| G-34 | high | A choice could be applied to a batch that had changed after it was explained | `notice choose KEY N` | HYDRATED | D8, `VERSION`; "Choosing too late"; the refusal names its sessions (D12) |
| G-35 | high | An unseen decision withdrawn without an answer never came back | `policy.py` | HYDRATED | D5; `test_held_while_on_screen_comes_back` |
| G-36 | high | With slow checks the round started again and nothing was shown | `center.py` | HYDRATED | D5, one round; `test_nine_checks_that_time_out` |
| G-37 | high | With the clock moved back nothing was shown until it caught up | `policy.py` | HYDRATED | «Edge cases»; `test_clock_back_*` |
| G-38 | high | With the disk full each start left one more notice and repeated for ever | `center._save`, `desktop.py` | HYDRATED | D9; `DiskFull` |
| G-39 | high | Two senders at once took each other for a service, and one could stop the start of the real one | `store.service_alive` | HYDRATED | D9, shared lock and retries; `Together` |
| G-40 | high | After a restart of the desktop while the developer was away, presence was not heard again | `desktop.py` | HYDRATED | `Restarted` |
| G-41 | high | The explanation opened although the matter was solved while it was prepared | `explain.open` | HYDRATED | D7.2; `Opening` |
| G-42 | high | The draft carried the texts of the senders as if they were instructions | `explain.draft` | HYDRATED | D7.6; `test_notice_explain.py` |
| G-43 | high | A supervision that had just stopped without a watcher resolved its own notice | `watchdog.py` | HYDRATED | D12, 60 s; `test_notice_senders.py` |
| G-44 | low | A sender could wait several limits in a row, and a broken center was asked twice through the stand-in | `notice_client.py` | HYDRATED | D10; `Slow`, `StandIn` |
| G-45 | high | A session that ran and stopped again between two passes was never asked about again | `resume_batch.sync` | HYDRATED | D12, `asked`; `test_one_that_runs_and_stops_again_between_two_passes_is_asked_about_again` |
| G-46 | high | The yes to a resume was a command inside the data, which the session may not copy | `resume_batch._notice_fields`, `explain.RULES` | HYDRATED | D8, `--order`; `Choose::test_a_command_that_asks_for_his_words_gets_them_whole_and_runs_in_his_session` |
| G-47 | high | The first thing a stopped supervision wrote within a minute of its notice did not end it | `watchdog.still` | HYDRATED | D12; `test_a_stop_that_the_watchdog_found_ends_with_the_first_thing_the_session_writes` |
| G-48 | high | Without `gi` in this Python the desktop tests could be skipped where they have to fail | `test_notice_desktop.py` | HYDRATED | D13; the condition is on `DesktopTest` |
| G-49 | medium | Closed after being over and back with the same words, it came out once more | `center.tick` | HYDRATED | `Again` |
| G-50 | medium | An urgent one waited for the checks of the seen ones | `policy._decisions` | HYDRATED | D5; `Again` |
| G-51 | low | Answers of a round that the desktop cut counted when it returned | `center.on_owner` | HYDRATED | `Again` |
| G-52 | low | The second session without a project took the first one out of their notice | `resume_batch._note_unresolved` | HYDRATED | D12; `test_those_without_a_project_are_all_named_with_their_option` |
| G-53 | low | With no room for one byte each start leaves one more notice | `center._save` | HYDRATED | «Edge cases», a known limit |
| G-54 | high | Closing marked as seen a matter that had got worse and had not come out yet | `center.tick`, `center._do` | HYDRATED | `Again::test_closing_does_not_see_what_got_worse_and_has_not_come_out` |
| G-55 | high | A check could record an approval without the developer | `commands.allowed`, `notices.json` | HYDRATED | D1, `checks` and `commands`; `test_an_approval_is_neither_a_check_nor_a_command_without_his_words` |
| G-56 | medium | The yes to the sessions without a project also approved one that had left | `resume_batch._note_unresolved` | HYDRATED | D12; `test_those_without_a_project_are_all_named_with_their_option` |
| G-57 | medium | Without VERSION a yes covered what joined after the explanation | `notice choose` | HYDRATED | D8; `Choose` |
| G-58 | low | One session too long to be reopened makes the yes to those without a project fail for all | `resume-approval approve` | HYDRATED | «Edge cases», a known limit, off by default |
| G-59 | high | A supervisor that only the last resort told of stayed silent once a session took the switch, or its notice ended while the quota held her | `account-switch`, `audit_notify` | HYDRATED | D12; `test_notice_senders.SwitchNotice` |
| G-60 | medium | A notice came back with what an audit had already found right | `account-switch audit` | HYDRATED | D12; `test_notice_senders.SwitchNotice` |
| G-61 | medium | The notice of a supervisor that no wake reaches went away with the switch, and she was still missing | `supervisors_stopped` | HYDRATED | D12; `test_notice_senders.SwitchNotice` |
| G-62 | low | Without the module each notice repeated the stops already told, and as an ordinary one | `audit_notify` | HYDRATED | D12; `test_notice_senders.SwitchNotice` |
| G-63 | low | A stop that the last resort had told of was told again while its notice was open | `supervisors_notice` | HYDRATED | D12; `test_notice_senders.SwitchNotice` |
| G-64 | low | The notice of the last resort stayed when who took the switch found everybody back | `account-switch`, `claim` | HYDRATED | D12; `test_notice_senders.SwitchNotice` |
| G-65 | low | An audit withdrew a stop that the watchdog told of while it looked | `account-switch audit` | HYDRATED | D12; `test_notice_senders.SwitchNotice` |
| G-66 | low | The second of two news told in one second was not taken as news | `audit_notify` | HYDRATED | D12; `test_notice_senders.Accounts` |
| G-67 | low | An audit said "the same" and named a difference, when a supervisor stopped or came back while it looked | `account-switch audit` | HYDRATED | D12; `test_notice_senders.SwitchNotice` |
| G-68 | low | A notice whose record was never written stayed after an audit that found all well | `account-switch audit` | HYDRATED | D12; `test_notice_senders.SwitchNotice` |
| G-69 | low | What an audit told of while the watchdog looked left the notice until the next audit | `audit_notify` | HYDRATED | D12; `test_notice_senders.SwitchNotice` |
| G-70 | high | An audit that ended while the watchdog told of a stop could take its notice away for good, or tell of it twice | `telling` | HYDRATED | D12, one look at a time; `test_notice_senders.SwitchNotice` |
| G-71 | low | The reason of one that "has just written" was still said hours later | `supervisors_stopped` | HYDRATED | D12; `test_notice_senders.SwitchNotice` |
| G-72 | medium | A claim, or the last resort, while the watchdog looked was written over with its older copy: a stop told hours late, or twice | `audit_notify`, `mark_told` | HYDRATED | D12; `test_notice_senders.SwitchNotice` |
| G-73 | low | A frozen audit kept the watchdog quiet | `telling` | HYDRATED | D12, 15 minutes; `test_notice_senders.SwitchNotice` |
| G-74 | low | An audit that froze took a true notice away, or posted an old one, when it went on | `audit_and_tell` | HYDRATED | D12: after 15 minutes it tells nothing; `test_notice_senders.SwitchNotice` |
| G-75 | high | On the real machine a press took 37 seconds: every record of the app, 4 GB, was read before writing | `Explanations._ready`, `_of_the_app` | HYDRATED | D8; `test_notice_explain.Session` |
| G-76 | low | The last resort speaking, or another switch recorded, in the instant between an audit reading the record and telling: told twice, or told of the switch before | `audit_notify` | HYDRATED | «Edge cases», a known limit of well under a second; the next look puts it right |
| G-77 | high | Most decisions had nothing to choose: only the resumes carried options | `explain.facts`, senders | HYDRATED | D8, two options for every sender; `test_notice_explain.Text` |
| G-78 | high | The same stopped sessions came back two minutes after being closed: each batch was another matter | `resume_batch.sync`, rule «burst» | HYDRATED | D12, a matter for each project; `test_notice_senders.Resumes` |
| G-79 | high | What the machine was still mending, a paused project or the reports session took his screen | `cmd_watchdog`, `_notice_fields` | HYDRATED | D2, D4, D12, `low`; `test_notice_policy.Content`, `test_notice_senders` |
| G-80 | high | A supervision without a watcher, or stopped by the usage limit, never became a decision | `tell_unwatched`, `what_was_tried` | HYDRATED | D12; `test_notice_senders.Supervision` |
| G-81 | medium | Three lines with the same text and another project; an explanation that named sessions by their identifier | `policy.content`, `figures` | HYDRATED | D4, D12; `test_notice_policy.Content`, `test_notice_senders.Resumes` |
| G-82 | medium | A script that told a trouble could not say that it was over | `notify-send-gate`, `routines notify` | HYDRATED | D11, D12; `test_notice_client.StandIn`, `test_routines` |
| G-83 | medium | After an audit that froze nobody told the differences | `audit_and_tell` | HYDRATED | D12, a second look; `test_notice_senders.SwitchNotice` |
| G-84 | low | A batch told by the earlier version had no matter in the list | `sync` | HYDRATED | D12; `test_notice_senders.Resumes` |
| G-85 | high | A rehearsal of another session put a false notice on the real desktop | `notice_client`, `notify-send-gate`, `account-switch` | HYDRATED | D10; `test_no_desktop.RehearsalTests` |
| G-86 | high | A supervision told by the earlier version never entered the list, so it was never shown again | `alert_due` | HYDRATED | D12; `test_notice_senders.Supervision` |
| G-87 | medium | One that waited for an answer spent its first hour only in the list | `what_was_tried` | HYDRATED | D12; `test_notice_senders.Supervision` |
| G-88 | medium | The temporary session was told to archive itself, and the app asked for permission | `explain.RULES`, `listing` | HYDRATED | D8, the scheduled task, after 10 quiet minutes; `test_notice_explain.Session` |
| G-89 | low | A project without questions session took the screen with nothing to decide | `cmd_watchdog` | HYDRATED | D12, `low`; `test_notice_senders` |
| G-90 | medium | A session sent from a draft stayed a day with nothing left to decide | `listing` | HYDRATED | D8, 30 quiet minutes; `test_notice_cli.Sessions` |
| G-91 | medium | A rehearsal could open a session in the real app | `commands.may_open` | HYDRATED | D10; `test_notice_explain.Session` |
| G-92 | medium | Leaving a matter as it is was recorded nowhere, so its session stayed a day | `choose` | HYDRATED | D8; `test_notice_cli.Choose`, `Sessions` |
| G-93 | high | A press took the notice away for good: once the session ended by its limit, a matter nobody had decided was only in the list | `Explanations.archived` | HYDRATED | D3, by time; `test_notice_center.Press` |
| G-94 | high | That return hung on noting the archive, which failed when the app already said it was archived: the order the task follows | `Explanations.archived` | HYDRATED | D3, D8; `test_notice_center.Press`, `test_notice_explain.Session` |
| G-95 | high | A matter whose session the developer archived or deleted, whose draft was never sent, or that was prepared and not shown stayed hidden for good | `center._opened` | HYDRATED | D3; `test_notice_center.Press`, `test_notice_store.Merge` |
| G-96 | high | A supervision still stopped after a pause was never told again | `cmd_watchdog` | HYDRATED | D12; `test_notice_senders.Supervision` |
| G-97 | high | A decision of a routine or of a script of somebody else ran out without having been seen | `store.end_of`, `routines`, `notify-send-gate` | HYDRATED | D3, D11; `test_notice_store.Merge`, `test_routines`, `test_notice_client.StandIn` |
| G-98 | medium | A draft stayed a day while any decision was open, also of another project | `listing` | HYDRATED | D8; `test_notice_explain.Session`, `test_notice_cli.Sessions` |
| G-99 | low | A session deleted in the app was offered to archive for ever, and what was left as it is was counted in every later notice | `listing`, `policy` | HYDRATED | D8; `test_notice_explain.Session` |
| G-100 | high | The yes to an expensive resume went on being asked for sessions that were already archived: three of the three open ones, seen in use | `resume_batch.sync` | HYDRATED | D12; `test_resume_approval_batch.BatchTests` |
| G-101 | high | The matter of an account change went on naming a supervision that was working again: a look that found nobody late was taken for a look that could not see, and an audit that was not asked to tell did not touch it | `audit_notify` | HYDRATED | D12; `test_notice_senders.SwitchNotice` |
| G-102 | high | It asked for the developer also when none of it had a step for them | `audit_notify` | HYDRATED | D12; `test_notice_senders.Accounts` |
| G-103 | high | Without the center, each repetition of a notice was another one on the desktop | `notice_client._plain` | HYDRATED | D10; `test_notice_client.WithoutTheModule` |
| G-104 | medium | The commonest notice of the old pile asked for nothing: sessions copied from another account | `claude-sessions-sync` | HYDRATED | D12, `low`; its self-test |
| G-105 | medium | Past the life of the switch, what the watchdog no longer looks at stayed in the notice while a supervision was stopped | `audit_notify` | HYDRATED | D12; `test_notice_senders.SwitchNotice` |
| G-106 | medium | Without the center, a notice could take the place of another key after a new login, and two simultaneous ones were two | `notice_client._in_its_place` | HYDRATED | D10; `test_notice_client.WithoutTheModule` |
| G-107 | low | After the life of a switch nobody repeats the audit, so its notice, pressed and not decided, comes back a day later with the text of the last audit. A `check` of its own would close it | `account-switch`, `audit_notify` | NON-BLOCKING | the next change, together with G-108 |
| G-108 | low | Without the center, a damaged file with a number from 2^31 to 2^32 makes each repetition another notice, because `notify-send` takes none above 2^31 - 1 | `notice_client._in_its_place` | NON-BLOCKING | the next change, together with G-107 |
| G-109 | low | The desktop app announces each session that an agent archives. The cause is the reanimation task, which opens a session every 15 minutes and archives its earlier run: three of the eight notices of the first hour, and a fourth for a session that was cleared. They do not go through the center, and GNOME keeps three at most | `scheduled-tasks/reanimar-supervisoras` | NON-BLOCKING | the change that stops that task from opening a session each time |

## Confirmation

The reviewer read the rewritten artefacts again: 19 of the first 23 closed, 4 still wrong and 6 new points, all resolved in
G-26 to G-31 and in the rows they belong to (G-04, G-06, G-10, G-11). Two findings rest on the semantics of systemd and are
proved in 6.2 and 7.2, not in the text.

A second reviewer, who had not written it, tried to break the finished code and found twelve more (G-33 to G-44). Each has its
correction and a test; those tests stay in the suite. In a second reading, the same reviewer closed ten of the twelve and found
G-45, G-46 and G-48 to G-51 and G-53; G-47 came from the self-test of the supervision, and G-52 from reading the code of G-46.
A third reading, only of those corrections, found G-54 to G-58. A fourth one, of the union with the wakes of an account switch,
found G-59 to G-62, and the reading of those corrections G-63 to G-65. The cloud suite found G-66, and three more readings G-67
to G-74 and G-76. G-75 came from the trial on the real desktop, and G-77 to G-99 from
comparing what is installed with the order of the developer. G-100 to G-104 came from the first hour in use and from
the pile of notices that was on the desktop, and G-105 and G-106 from a review that ran a case of each correction. G-107 to G-109 were seen after the
installation: they stay open on purpose, each with the change that takes it.

## Pending count

| Count | N |
|---|---|
| Pending (FACT / PENDING) | 0 |
| HYDRATED | 106 |
| Non-blocking | 3 |

Gaps pending (mejora + apply): 0
