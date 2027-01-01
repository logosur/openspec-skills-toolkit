# Tasks — account-switch-wakes

- [x] A. Supervisors first by lock ownership, with tests.
- [x] B. A place in a wave only for a row that can go, with tests.
- [x] C. One live place for the question nobody can present, with tests.
- [x] D. The switch lives while rows wait; a second cut continues in waves, with tests.
- [x] E. The detector of supervisors still stopped, with tests.
- [x] F. The optional pass for supervisors after a switch, and the refusals of a relay, with tests.
- [x] G. Remote Control back in every session that had it, with tests.
- [x] H. End to end: every supervisor is woken or in a question the owner sees.
- [x] I. Damaged state never reads as nothing pending, with tests.

Independent review, each one with the case that broke it as a test:

- [x] J. The pass lasts until the supervisor is back: bounded, with an end, and a failed send uses nothing.
- [x] K. Waves do not pile up, and the stop applies when sending.
- [x] L. The switch stays open for Remote Control; a report is confirmed by the app; an unreadable record stays listed.
- [x] M. Lost decisions wake nobody; a switch record of another shape is damage, and never makes a wake cheap.
- [x] N. No relay while a lock cannot be read.

Found in a real switch:

- [x] O. The previous account's quota is never taken for the new one's, and a stored stop is worked out again, with tests.
- [x] P. A large plan without a 5-hour window is a large plan, with tests.

Registry of behaviours:

- [x] Q. The revised requirement has its own id, `AS-REMOTE-NOTICE`, and `AS-REMOTE-CONTROL` is removed by the waiver
  `AS-REMOTE-CONTROL-behavior-20270101`, which counts only once the owner approves it.

Second round of the independent review, each one with its case as a test:

- [x] R. Nothing is sent while the account answers nobody, whatever its plan.
- [x] S. Whole waves: the claimant opens one every ten minutes until none is left, two supervisors in each on every plan.
- [x] T. His refusal stands until he says otherwise, and his yes is used only by a wake that reached the session.
- [x] U. A supervisor quiet for days is one more; a damaged relay, decision or account record is damage.
- [x] V. The switch does not close over a supervisor that was not sent its wake.

Found in real use:

- [x] W. `revive --look` changes nothing, and what he approved goes first in a pass.
- [x] X. A session left asleep by order (`asleep`) is out of everything automatic.
- [x] Y. A questions session with a long thread never holds its question back.
- [x] Z. The questions sessions that owe a question return right after the supervisors.

The shape of a machine in real use (`max` in the small plans, no 5-hour window, approval on, long threads) is a fixture, and the
tests of the waves, the pass and the refusals run under it.

Two independent refutations, each one with its cases as tests (`test_refute_switch_controls`, `test_refute_switch_reporting`,
`test_account_switch_refutation_wakes`, `test_account_switch_life`, `test_account_switch_unread_use`):

- [x] AA. A use that cannot be read never leaves the supervisors asleep: last reading, ten minutes, then one probe.
- [x] AB. The pass covers only the exact notice printed for that session and that switch.
- [x] AC. Supervisors cut again after `done`, within the life of the switch, come back in waves without asking him.
- [x] AD. The 60 % and the spent week hold at each send and in `revive`, for a session of any size.
- [x] AE. The life of a switch counts from when the account answers: seven days, and fourteen from the switch at most.
- [x] AF. A supervisor whose record arrives late is listed; one that no wake can reach is named with its reason.
- [x] AG. Each stop is told once, a later one again; every supervisor without Remote Control is told, also if it was off before.
- [x] AH. `account-switch doctor` fails while one of `asleep_ordered` has no `asleep` in its project.
- [x] AI. The notice to reload the skill is not planned, asked about nor written down for one left asleep.

Installation, in this order:

- [x] Write `asleep` in the `supervision.json` of each project with a supervisor he ordered asleep (`*`, or its subproject).
- [x] List the same ones in `asleep_ordered` of the machine's `resume-approval` piece, next to `after_switch_supervisors`.
- [x] `account-switch doctor` shows no failure about them before the next switch.

Left for later, none of them leaves a supervisor asleep or spends without his yes:

- [x] The rehearsal of every wave with a real list to its end: every session back once, its supervisors within forty minutes.
- [x] The requirements of AA to AI in the spec and in the registry of behaviours (`AS-UNREAD-USE` to `AS-ASLEEP-NO-RELOAD`).
- [x] `test_remote_next_asks_heavy_job_and_a_wait_defers_by_memory_and_sends_nothing` read the cold-wake budget of the machine
  it runs on: `next_remote` now runs with the fake HOME, so it reads the configuration of the test.
- [x] A wake can be sent twice before the app shows its first one (`test_25` of the controls): same text and same pass, one pass
  used, refused once it landed. The reason is in `design.md`.
- [x] The reset hour with a year in a limit message is read by `session-nudge` (`test_reset_with_a_date_that_carries_its_year`).
- [x] A test proves the sandbox keeps `notify-send` and the session bus away from a child with a clean environment
  (`test_notify_send_and_the_bus_stay_away_from_a_child_with_a_clean_environment`).
