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
