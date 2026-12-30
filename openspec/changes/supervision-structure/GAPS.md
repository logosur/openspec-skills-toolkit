# GAPS — supervision-structure

> **Date:** 2026-12-30
> **Mode:** A, before the implementation, by a reviewer who did not write the change
> **Real status:** hydrated. The second look closed 18 of 20 rows, reopened 2 and found 13; the author closed those 15 afterwards, and nobody independent has read that

Paths without a folder are under `global/scripts/lib/supervisor/`. `watch.py` is the same as at `235debaa` (`git diff
--stat` is empty), so the line numbers below and those of the proposal count the same lines.

## Review objective

Find where the change is incomplete, wrong or not testable, before any product code; and say which cases of the request
belong to it and whether what is left out is said openly.

## Methodology — 5-iteration loop (early stop allowed)

| Iter | Focus | Honest result |
|------|-------|---------------|
| **1** | `watch.py` whole; every place that saves "told" | G-01, G-02, G-05, G-08, G-10 |
| **2** | Pollers, memory, log, lock storage | G-03, G-04, G-11, G-12, G-16 |
| **3** | Guard, pause, fallback hold, other readers of `announced/`, optional pieces absent | G-06, G-15, G-19; pause and fallback hold need no new rule (see Useful casuistics) |
| **4** | Main specs, active changes, the structure check run against the planned modules, the request | G-07, G-09, G-13, G-14, G-17, G-18, G-20 |
| **5** | Stop check | nothing new that is FACT; the rest is INFERENCE |

Second look, after the hydration and the change of scope. The text of each of the 20 rows was read again in the specs and the
design, without trusting its mark, and the new parts (D2, D5, D8, D9, the two rules of the check, the declaration, the MODIFIED
requirements) were compared with the code and the main specs. Result: G-10 and G-13 go back to PENDING; G-27 to G-41 are new.

## Consolidated matrix

Legend: **PENDING** (FACT, not in the spec yet) | **HYDRATED** | **ALREADY** | **INFERENCE** | **REJECTED** | **UNKNOWN**

| ID | Sev | Gap | Evidence (FACT) | Status | Req |
|----|-----|-----|-----------------|--------|-----|
| G-01 | must | Criterion A4 ("whatever is stuck when the supervisor re-arms is told in the first poll") is false for a session that stopped at a permission prompt, lost its process or crashed while no watcher ran. They are not in the nine, and the proposal does not say they stay out. | `AWAITING`, `GONE` and `CRASH` are only differences between two polls of one process: `watch.py:887-899`, against the snapshot of `651-653`. `WAITING` sees only `AskUserQuestion` and the human tools (`transcripts.py:116-117`). An `awaiting` session is skipped by `NOWAKE` (`watch.py:452`) and by `IDLE` (`548`); `NOWAKE` needs a live one (`448`). Only on guard does `CLOSABLE` name a session without process (`closable.py:109-112`, `watch.py:645`). | HYDRATED | narrowed: A4, proposal (Excluded) |
| G-02 | must | D5 promises "at most one wake every 120 minutes". Each condition has its own clock, so N conditions told at different moments give up to N wakes in 120 minutes, day and night, where today a re-arm mutes them. The tests tell all nine at once and cannot see it. A session parked with `hold` is repeated too. | One stamp per pair: `cloud.py:343-345`. Today's muting: `watch.py:656-659`, `907-908`. `levels()` never reads the holds (`513-566`); only `closable.py:132-137` does. Claim: `design.md:77-78`. | HYDRATED | Repetitions share one wake |
| G-03 | must | The wait of 600 seconds when the memory cannot be written equals the default and documented timeout. The loop tests the deadline before it sleeps and polls, so a delay placed before the loop ends in `TIMEOUT` on every re-arm and no signal ever comes out. The scenario uses 900 seconds and passes with that defect. | `cli.py:185` (default 600); `vigilancia.md`, row of the project watcher (`--timeout 600`); `watch.py:857-862`; `specs/watcher-told-memory/spec.md:43-46`. | HYDRATED | A memory that cannot be written… |
| G-04 | must | The spec makes only the memory folder unwritable. With a full disk or a read-only home, writing the failure down fails as well and ends the wait from inside the handler, the lock that guards the memory cannot be opened, and `CUT`, `APIERR` and `CLOSABLE` vanish because the closing cache cannot be saved. | `util.hook_log` has no guard and writes in the same home: `util.py:111-114`. `lock.py:23-26` opens `.flock` for writing. `closable.py:255-261` writes the cache and `watch.py:641-644` answers `{}` on failure. (`beat_owner` is safe: `lock.py:730`.) | HYDRATED | the same; A failure is written down…; D7 |
| G-05 | must | "What was not printed is dropped" would also drop observations. Three detectors keep, in the file and write of "told", things seen that are not announced. If those are dropped, `ANSWERED` for a turn and `ALLIDLE` never fire. | First sight recorded in silence: `questions_wake.py:105-114`; `worked` next to `told`: `stalls.py:501-513`; `seen` of a new quiet stretch: `watch.py:413-416`, needed at `424`. | HYDRATED | An observation is not an announcement |
| G-06 | must | "One table… a signal with no detector, or with two, fails" cannot pass on this code. `APIERR` has two deciders and `CLOSABLE` two. `SIGNALS` holds words the watcher never prints. `REGISTRY_BIG` is printed and is in neither list, which already breaks a main requirement. | `APIERR`: `watch.py:849`, `931`. `CLOSABLE`: `647`, `941`. Words of `titles`, `beat` and the skill check: `339-345`. `REGISTRY_BIG`: `37`, `70-75`. "`watch.SIGNALS` SHALL contain every first word the watcher can print": `openspec/specs/watch-duty-coverage/spec.md:14`. | HYDRATED | Every signal has one detector; D3 (no delta: `REGISTRY_BIG` in the list fulfils `watch-duty-coverage`) |
| G-07 | must | "No detector SHALL turn its own failure into nothing to say" contradicts two main requirements that order exactly that. The change has no MODIFIED section, so both would be in force after archiving. | "Any failure to read the queue SHALL produce no line": `openspec/specs/developer-question-batches/spec.md:78`. "SHALL print nothing while the project is paused or when reading fails", with its scenario "Unreadable queue": `openspec/specs/questions-session-top-level/spec.md`, "ANSWERED is one guard event that sees past exclude". | HYDRATED | MODIFIED in both |
| G-08 | must | "This SHALL hold for every line that `wait` and `wait-closer` print" is broken by the change's own scope and by an existing rule: `reviews.py` is excluded and marks before printing; a reserve line that the gate would hold is marked delivered and never printed, on purpose. | `reviews.py:488-489` (`late` saved inside `State`), called at `watch.py:772`; exclusion in `proposal.md`, Scope. Held lines: `watch.py:213-214`, `229-234`. | HYDRATED | What may be saved without a line is named |
| G-09 | must | The plan cannot meet "no measure higher". `told.py` over `lock.Store` joins the import cycle, and so do `conditions.py` and `detectors.py` as described. | `scripts.catalog.structure.cycle_imports` run on the real graph plus the planned imports: new entries `cloud -> told`, `told -> lock`, `watch -> conditions`, `conditions -> transcripts`, `conditions -> human_turns`, `conditions -> providers`, `watch -> detectors`, `detectors -> told`. With `Store` in a `lock_store.py` that imports only `util`, `told.py` adds none. Expectation: `VERIFY.md:47`; reuse: `design.md:98`. | HYDRATED | D2, task 4.1, VERIFY |
| G-10 | should | Three things are spent before the line is out and no task names them: an attempt of the wake counter, the grant and approval of `FALLBACK_END`, and the grants of `RCOFF`. With a closed output they are lost, and the attempt counter gives up after its maximum. | `watch.py:842` before the return at `849`, and `847-848`; `watch.py:310-322`; `rc.py`, `events`: `admit(due, key=key)` before `signaled_at` and the line. | HYDRATED | What may be saved without a line is named; D4 |
| G-11 | should | More detectors hide their failure than the three of task 3.3. And "failure" is not told apart from "the optional piece is not installed": read literally, every machine without it gets a `WATCHFAIL` every 120 minutes. | Hidden: `askdue.py:27-32` (another log), `watch.py:461-462`, `572-577`, `641-644`, `72-73`, `recycle.py:557-568`, `cloud.py:357-358` (reason dropped). Absent by design: `cloud.py:166-167`, `askdue.py:20-21`. | HYDRATED | A failure is written down…; D3 |
| G-12 | should | With the output closed, the spec does not say how the watcher ends, nor what the journal keeps. The lines printed before the first poll and in the fallback hold are outside any `Round`, so the runner's guarantee does not reach them. | `emit` does not flush and adds to `PRINTED` (`watch.py:44-47`), which the journal records (`78-79`). Outside a round: `628`, `283-288`, `321-322`, `870`, `75`. | HYDRATED | Told means printed; D3, D4 |
| G-13 | should | The check lets through what this change is about to write. A handler for `(Exception, SystemExit)` that does nothing is not "silent", nor is one whose body has a name that contains `log`, such as `dialog`. "What was told" outside `announced/` is not seen as a second home. | `is_silent` run on both samples returns `False`; the same handler with plain `Exception` returns `True`. `scripts/catalog/structure.py`, `is_silent` and `TRACES`; `HOMES` line 31 looks only for `'announced'`; other stores: `watch.py:358`, `verdicts.py:54`, `rc.py` `signaled_at`. | HYDRATED | Measured against a saved baseline; An observer never acts; Each state file has a single writer |
| G-14 | should | Evidence E6 points at the wrong lines, and E4 at one. The fact is true, the proof is not. | `watch.py:478` is `started = time.time()`, `891` a `continue`, `947` calls `machine_events`. The unguarded calls are `651`, `659`, `660`, `863`, `868`, `874`, `906`, `944`, `948`. E4: `369` is blank, the mark is at `371`. | HYDRATED | proposal, table |
| G-15 | should | "Each one SHALL be announced in the first poll" has conditions that are not written, and two of the nine hide a third. A test with one session for all nine cannot pass, and a missing line could be taken for correct. | Only on guard: `IDLE` `watch.py:548`, `CLOSABLE` `645`. Only with an owner: `558`, `652`. `HANDOFF` and `IDLE` need `--away-after` over 0: `535`. `SUBAGENT_SILENT` ends at 3 hours: `transcripts.py:132`. `NOWAKE` is hidden by `WAITING`, `HANDOFF` or `IDLE` of the same session: `watch.py:450`; so on guard an `IDLE` told once in 48 hours also mutes the `NOWAKE` of every 120 minutes. | HYDRATED | D5, column Needs; A condition that already holds… |
| G-16 | should | Two proofs cannot be done as `VERIFY.md` says. No signal with memory is outside the guard's list, so "filtered on guard" has no real case. And no seam lets the real command run with a detector that raises. | Guard list `watch.py:330-333` against every caller of a memory; `ALLIDLE` is not computed on guard (`944`). `Base.run_cli` starts the entry point with no way to inject: `scripts/toolkit/tests/pieces/test_supervisor_lock.py:72-74`; `VERIFY.md` V-05, V-10. | HYDRATED | E5; design, Testing strategy |
| G-17 | should | `queued_reannounce_min` stops being about the queue: who changes it for `QUEUED` changes nine conditions and `WATCHFAIL`. The main spec that owns the key and the economy of wakes is not modified. | `openspec/specs/supervisor-wake-economy/spec.md:87` (only `QUEUED`), `94`, `105`; `design.md:73`. | HYDRATED | D5: a constant, not the key of the queue (no delta needed) |
| G-18 | should | Three points of the request are not written down. (a) That the affected suite runs the check is done but has no requirement nor row. (b) "One job in one sentence" covers the modules of the package only; hooks, commands and texts are not named as left out. (c) That several pieces decide that work is hung is not among the exclusions. | (a) `.claude/cloud-tests.json:69-70`; no mention in `VERIFY.md` or the spec. (b) `specs/supervision-code-structure/spec.md:35-37`. (c) `HUNG` `watch.py:904`, `MODELSTALL` `530-534`, `NOWAKE` `443`, `SUBAGENT_SILENT` `562`, `stalls.poll`, `reviews.poll`; exclusions in `proposal.md`. | HYDRATED | scenario "The affected suite", V-01; proposal, Excluded |
| G-19 | low | "One finished session is one line" is only tested on guard. Off guard the plain `CLOSABLE` is not computed, so a supervisor told `cierre-ok` that then goes on guard gets the plain line of the same episode, unless the first one also marks it. | `watch.py:645-648`, `935-941`. | HYDRATED | out: `CLOSABLE` is only isolated (proposal, Excluded) |
| G-20 | low | "Never a figure rebuilt from the clock" has no answer for a session without a recorded activity: the present code rebuilds it, and the key drifts. | `census.py:268` can give `None`; `watch.py:437-440`. | HYDRATED | The same episode is not told on every re-arm |
| G-21 | — | A detector that hangs, instead of failing, still silences the others. | No deadline in the design; several detectors start processes. How often it happens is not known. | INFERENCE | say it in Risks |
| G-22 | — | A line can be out and never read: a supervisor that was emptied or recycled keeps its id, so what was told stays told. | D4 accepts "out" as the proof. The repetition of 120 minutes bounds it, except for `IDLE` and `MODE`. | INFERENCE | say it in Risks |
| G-23 | — | An episode can move without a change when a record has no time of its own. | `transcripts.py:90` uses the file's time instead. No such record was looked for. | INFERENCE | test with such a record |
| G-24 | — | The seven deliberate violations as tests, and an exception that no longer applies fails. | `scripts/toolkit/tests/test_structure_check.py`; `scripts/catalog/structure.py`, `differences`. | ALREADY | — |
| G-25 | — | Reuse: search with places and reasons for each common piece; nothing copied from outside. | `design.md:89-102` against "Review of the spec" of `docs/openspec/reuse.md`. | ALREADY | — |
| G-26 | — | The change says openly that it does not make the whole system SOLID, and lists its sources with what each changed. | `proposal.md`, Excluded; `design.md:104-112`. | ALREADY | — |
| G-27 | must | There is one watcher record per project, not per watcher. Two watchers of one project overwrite each other each minute. While the record names the other session, the post is judged by the old `heartbeat` alone: a supervisor at rest looks stale and "idle without a watcher". | Design D8, `watching/<key>.json`; `specs/supervisor-sign-of-life/spec.md:6-7` ("a file that only it writes"). A watcher left by a former supervisor is a known case: comment at `watch.py:808`. Today `beat_owner` writes only when the owner matches: `lock.py:727`. | HYDRATED | supervisor-sign-of-life |
| G-28 | must | The watcher also writes the lock when it adopts a reports session. "SHALL NOT write the supervisor lock" is false after this change, D9 counts three places that act and there are four, and no task covers it. | `watch.py:746` calls `reports.adopt_one`, which calls `store.write`: `reports.py:430-435`. The active change `status-report-session` orders that adoption to the watcher: its `specs/supervisor-status-reports/spec.md:113`. | HYDRATED | supervisor-sign-of-life; D9 |
| G-29 | must | A change of account loses the questions session of a supervisor on guard. The watcher used to renew the `heartbeat`; now it stays still, and after 24 hours that session is out of the list. D8 speaks only of "sessions to resume". If both times are used instead, the main requirement is contradicted and has no MODIFIED. | `account-switch`: `mailbox_ids`, `lock_roles` and `lock_scopes` all use `beat_within`, which reads the `heartbeat`. "A heartbeat at most 24 hours old": `openspec/specs/account-switch-questions-resume/spec.md:14`, `59`, `64`. | HYDRATED | supervisor-sign-of-life; MODIFIED in account-switch-questions-resume |
| G-30 | should | "An observer never acts" cannot be checked as written. No text says which modules observe. The list of acting calls leaves out the attempt of `APIERR`, although D9 says that it stays in the baseline. Acting through another module is not seen. | Design D9; `specs/supervision-code-structure/spec.md:47`. Attempt: `revival.py:732-762` writes `revive.json`, called at `watch.py:840-848`. Through others: `reports.py:435` from `watch.py:746`; admission at `rc.py:562`. | HYDRATED | An observer never acts |
| G-31 | should | "Whoever cannot name a file cannot write it" is false, so counting who builds the path misses real writers. "Every module past the first" gives no order, so the baseline could name the owner and not the intruder. Paths with a variable name have no rule, and scripts outside the package are not looked at. | `recycle_apply.py:46` writes `recycle.marker_path(sid)`, a path of another module. Variable names: `cloud.py:336`, `questions_wake.py:62`. Scripts that build paths of the state: `account-switch:575-578`, `project-pause:676`. | HYDRATED | Each state file has a single writer |
| G-32 | should | The list of readers in D8 is not complete, though the risks say that every reader is there. With a `heartbeat` that stands still, a second death with no command in between is the same incident and its attempts are not reset, and the texts give the time of the last command as the time of the death. | Incident key: `revival.py:789`, `1158-1159`, `1203-1205`. Texts and times: `revival.py:143`, `222-223`, `1174`, `1219`, `1256`; `watchdog.py:197`, `200`. Also `hook.py:244` and the functions of G-29. | HYDRATED | D8 |
| G-33 | should | The requirement says 5 minutes and its scenario says "longer ago than the limit", which is 45. What happens in minute 10 is not decided. The 5 minutes are also a new threshold, which the proposal excludes. A supervisor waiting for a person is hidden today, and the text does not say whether it stays so. | `specs/supervisor-sign-of-life/spec.md:39-41` against `53-56`; `revival.py:38` and `cli.py:209` (2700 seconds); `proposal.md:73`; `watchdog.py:36-38`. | HYDRATED | A live watcher does not hide a supervisor that stopped |
| G-34 | should | Two sentences on a held session contradict each other: "told once per episode and not repeated", and a repetition prints "every other condition that still holds". Its mark also expires 48 hours after it was told, so a hold renewed for longer is told again. | `specs/watcher-standing-conditions/spec.md:28-29` against `62-64`; design D5 ("does not start a repetition"); `cloud.py:341`; a hold is at most 12 hours but can be renewed: `closable.py:16`, `227`. | HYDRATED | Repetitions share one wake |
| G-35 | should | When the check of the queue fails, `ALLIDLE` would disappear. A main requirement orders the opposite, and it has no MODIFIED. | "Treated as not queued and `ALLIDLE` follows its normal rule": `openspec/specs/supervisor-wake-economy/spec.md:82-84`. The handler (`watch.py:576`) is in E7 as a swallowed failure, and `specs/watcher-detector-isolation/spec.md:33` drops the lines of a detector that fails. | HYDRATED | A failure is written down… |
| G-36 | low | Two of the lines of E11 are wrong. The fact is true. | `proposal.md:27` cites `revival.py:178` and `192`; the checks of age are at `185` and `196`. | HYDRATED | proposal, table |
| G-37 | low | Work with no task. Texts that become false; the correction of `supervisor-subprojects` that D8 promises; and where the two paths of the reserve mode go when `wake_next` stops importing `watch`. | `vigilancia.md:17`, `226`; `arranque.md:81-82`; help of `cli.py:183`; `openspec/changes/supervisor-subprojects/specs/subproject-locks/spec.md:38`; `wake_next.py:36`, `48`. None is in `tasks.md`. | HYDRATED | tasks |
| G-38 | low | The record is not renewed while the watcher holds for a pause or an episode of the reserve mode, although D8 says "every `--beat-every` seconds". Today the `heartbeat` has the same gap. | `watch.py:863-866`: the hold comes before the beat; `hold_while_fallback` (`275-320`) and `hold_while_paused` (`101-102`) do not beat. | HYDRATED | supervisor-sign-of-life |
| G-39 | low | "At most one wake every 120 minutes, however many" is not true of `IDLE` and `MODE`, which have their own 48 hours. | `specs/watcher-standing-conditions/spec.md:63-64` against the table of design D5. | HYDRATED | Repetitions share one wake |
| G-40 | — | The declaration of the outside repository meets section 4 of `docs/openspec/reuse.md`. | The commit of the clone is the declared one, `65a985b3`; its licence is Apache 2.0 and it has no NOTICE file; the pattern is in its `docs/architecture.md:270-276`, and the lines cited of `reaper.go` say what the table says. | ALREADY | — |
| G-41 | — | What D2 says about leaving the import cycle is true. | The planned imports simulated on the real graph: 378 entries today, 337 without `lint -> watch` and `wake_next -> watch`, with `watch` out. The new modules add none, as long as `told` does not import `closable` for its 48 hours. | ALREADY | — |

## Proposed fix of each gap

- **G-01:** make "awaiting a person" a standing condition with its episode, and keep the last list of sessions seen per
  owner so that `GONE` and `CRASH` between two waits are told. Otherwise narrow A4 and name the three as excluded.
- **G-02:** one repetition clock per owner. When a condition is due, print all that still hold and stamp them together. Add
  a scenario with conditions told at different minutes and a maximum of wakes. Decide whether a held session repeats.
- **G-03:** first poll at the smaller of 600 seconds and the timeout, and always before `TIMEOUT`. Test it with 600.
- **G-04:** the log never raises and falls back to standard error; the memory is read without the lock when it cannot be
  opened; the closing cache returns what it computed even if it cannot save it. Test with the whole home unwritable.
- **G-05:** separate the two: an observation is saved in the poll, "told" after printing. A scenario for each of the three.
- **G-06:** split the list into signals of the watcher and signals of other commands; one detector for `APIERR` and one for
  `CLOSABLE`; add `REGISTRY_BIG` to the list, the table and the reference. Say that `wait-closer` is outside or list it.
- **G-07:** MODIFIED requirements: a missing queue is silent, a failure to read it is `WATCHFAIL`.
- **G-08:** name the two exceptions in the requirement, `reviews.py` with the change that will close it.
- **G-09:** extract `Store` to `lock_store.py` as the first step of 3.1; give `conditions.py` values and not modules. If an
  entry still appears, say which and why, and correct `VERIFY.md`.
- **G-10:** defer the three with the rest, or state each as an accepted loss with its reason.
- **G-11:** list every detector as "raises" or "says it is not available", which is silent. Test with no optional piece.
- **G-12:** give the exit code of a closed output, flush in `emit`, journal only what left, and run those lines in a round.
- **G-13:** look at tuples, match whole names, add the other stores to the home. One test for each.
- **G-14:** correct the lines.
- **G-15:** a table with what each condition needs, one session per condition, and `NOWAKE` hidden only by a line that is
  printed in that poll.
- **G-16:** say that E5 is latent and use a made-up detector; describe the seam (a wrapper that replaces one row of the
  table and then calls the entry point).
- **G-17:** MODIFIED requirement that gives the key its new reach, or a key of its own with the same default.
- **G-18:** a scenario and a row for (a); (b) and (c) in the exclusions, with who will do them.
- **G-19:** the `cierre-ok` line marks the plain one too; scenario off guard and then on guard.
- **G-20:** a fixed episode for "no recorded activity".
- **G-10, what is missing:** D4 says that nothing can take the attempt back, but the file is the package's own
  (`revival.py:732-762`). Defer it with `told.after`, or name it in the requirement with its real reason.
- **G-13, what is missing:** a pattern in the check for marks of "told" outside `announced/`, or say openly that it does not
  see them. The scenario "A state file with one owner" accepts such a file today.
- **G-27:** write the record only while the lock names that session, or one file per project and session. Scenario: two
  watchers of one project.
- **G-28:** name the adoption as the one exception, never touching the `heartbeat`, and put it in the baseline; or take it out
  of the watcher, with its delta in `status-report-session`.
- **G-29:** the newest of both times in the three functions, and a MODIFIED requirement with its scenario.
- **G-30:** write the list of observing modules in the spec; add the attempt to the acting calls; count calls to functions of
  other modules that act, or state the limit.
- **G-31:** declare the owner of each state file; count writes over a path of another module; say that two paths are the same
  file by folder and suffix; say that scripts outside the package are not covered.
- **G-32:** add the rows to D8, and use the newest of both times for "since" and for the incident.
- **G-33:** one figure in requirement and scenario, declared in the proposal; scenarios for minute 10 and for a supervisor
  that waits for a person.
- **G-34:** say that held sessions do not join a repetition, and keep the mark while the hold lasts.
- **G-35:** report the failure of the check and keep the normal rule for `ALLIDLE`. Scenario with the queue unreadable.
- **G-36:** correct the two lines.
- **G-37:** one task for the texts, one for the other change, and the new home of the two paths in D2 and 4.1.
- **G-38:** renew the record in both holds, or say that it is not renewed there.
- **G-39:** limit the sentence to the conditions of the 120 minutes.

## Useful casuistics (documentation, not always new REQ)

- Pause: the wait sleeps before its first snapshot and wakes with `RESUMED`, which orders a complete round. Nothing to add.
- Fallback hold: `WATCHFAIL` cannot appear during an episode, because the hold runs before the detectors. Nothing to add.
- `waits.current_step` reads the file of `DEADWAIT` directly (`waits.py:972`): `told.py` has to offer that reading, or the
  second home stays.
- `NOWAKE` moves from its own file to the common one, so after the update it is told once more. It is the same first wake.
- The self-test pins the muting of `IDLE` (`selftest.py:935`); task 4 already includes the self-test.

## Out of v1 (does not block APPLY)

- One answer to "is this work hung" for the whole system, and one sentence for each hook, command and text: outside this
  change, as long as it says so (G-18).

## Pending count

| Metric | Count |
|--------|------:|
| FACT pending hydrate (`/mejora-tarea`) | 0 |
| HYDRATED (spec OK; `/aplica-tarea` only) | 18 |
| Non-blocking (INFERENCE / REJECTED / ALREADY / UNKNOWN) | 8 |

Pending by severity: must 3, should 8, low 4. All the FACT rows: must 12, should 15, low 6.

Gaps pending (mejora + apply): 0

## Verification (this document)

- **Verified:** the lines cited were read; `openspec validate supervision-structure --strict` says it is valid;
  `python3 -m scripts.catalog.structure` gives the figures of `VERIFY.md` and 59 modules in the cycle, as E9 says; the
  imports of G-09 and the handlers of G-13 were run through the functions of the check, without writing anything.
- **Not verified:** no test suite was run and no watcher was started. G-02, G-03 and G-04 are read from the code, not
  reproduced. The outside tools of the reuse table and the SOLID sources were not opened.
- **Second look, verified:** all 20 rows were compared with the text of the specs and the design; the lines cited in G-27 to
  G-39 were read in the code; G-41 is a simulation over the real graph, without writing in the repository.
- **Second look, not verified:** G-27, G-29, G-32 and G-34 are read from the code, not reproduced. No suite was run and no
  watcher was started.

## Proposed spec deltas

- G-02 → "Repetitions share one wake"
- G-05 → "An observation is not an announcement"
- G-06, G-07, G-17 → MODIFIED in `watch-duty-coverage`, `developer-question-batches`, `questions-session-top-level` and
  `supervisor-wake-economy`
- G-29 → MODIFIED in `account-switch-questions-resume`; G-35 → a scenario, or MODIFIED in `supervisor-wake-economy`
- The rest change requirements that this change already has.
