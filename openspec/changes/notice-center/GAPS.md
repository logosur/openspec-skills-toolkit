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

## Confirmation

The reviewer read the rewritten artefacts again: 19 of the first 23 closed, 4 still wrong and 6 new points, all resolved in
G-26 to G-31 and in the rows they belong to (G-04, G-06, G-10, G-11). Two findings rest on the semantics of systemd and are
proved in 6.2 and 7.2, not in the text.

## Pending count

| Count | N |
|---|---|
| Pending (FACT / PENDING) | 0 |
| HYDRATED | 32 |
| Non-blocking | 0 |

Gaps pending (mejora + apply): 0
