# GAPS — recover-hung-supervisor (honest multiagent review)

> **Date:** 2026-12-30
> **Mode:** A
> **Real status:** 26 found by the independent reader at `2d931a99`, whose line numbers are used here. The author closed the 26 in the text
> afterwards. A second review read the corrections at `f36091d4` (section below): 24 of the 26 are closed, G-01 and G-06 are not,
> and there are three new findings (G-27 to G-29). Two were closed by removing the piece (G-12, G-16); both requirements are still met.

One reader, who wrote none of this change.

## Review objective

Does the text recover a hung supervisor without leaving it stopped, can each step be done by who the text says, with the
gates that exist, do the times add up, and is what it says about the present code true. Read: the change, the code it leans
on, `docs/openspec/reuse.md`, and the designs of `supervision-inventory` and `order-ledger` in their own worktrees.

`P:n` is `proposal.md`, `D:n` `design.md`, `R:n` `specs/supervisor-recovery/spec.md`, `L:n` `specs/supervision-relief/spec.md`,
`T:n` `tasks.md`, `V:n` `VERIFY.md`, `INV:n` the design of `supervision-inventory`, `LED:n` the design of `order-ledger`. Paths
starting with `scripts/`, `hooks/`, `settings/` or `config/` are below `global/`; bare module names are below
`global/scripts/lib/supervisor/`.

## Methodology — 5-iteration loop (early stop allowed)

| Iter | Focus | Honest result |
|------|-------|---------------|
| **1** | Claims about present code, against the code | G-01, G-03, G-09, G-13, G-20, G-24 |
| **2** | Each step: who does it, with which hook and gate | G-02, G-04, G-10, G-14, G-19, G-22 |
| **3** | Holds, crashes and states without a way out | G-05, G-11, G-12, G-21, G-26 |
| **4** | Times and the two neighbour changes | G-06, G-07, G-08, G-15, G-17, G-18 |
| **5** | Proposal, design, specs, tasks, VERIFY, reuse | G-16, G-23, G-25 |

## Consolidated matrix

Legend: **PENDING** (the text has to change) | **HYDRATED** | **ALREADY** | **INFERENCE** | **REJECTED** | **UNKNOWN**

| ID | Sev | Gap | Evidence (FACT) | Status | Req |
|----|-----|-----|-----------------|--------|-----|
| G-01 | Critical | **The check on the stop never runs.** `stop_session` is in no `PreToolUse` matcher, no task or impact line adds it, and the hook lets a call through when its control fails, against "refused". **Say:** add the tool to the matcher (settings, with its install step), refuse on error for that tool, and test the matcher, not only the script. | `settings/hooks.supervision.json:44`; `hooks/supervised-skills-gate:59-65`; D:199-200, R:71-74, P:77-79, T:22, V:16 | HYDRATED (closed, third review). A15, D9; R2 «Wherever the task runs», «Who is not the task»; T 3.4; V-07 | R2 |
| G-02 | Critical | **The write that the stop depends on does not exist.** `inventory.output.tried` is in no design, spec or task of the inventory, which closed on "no command writes". With "if it cannot be written, nothing is stopped", nothing is ever stopped. **Say:** drop the write (the file of attempts is the record), or name that writer as a dependency the inventory has to add. | D:215-216, R:208-212, V:28; INV:154-165; inventory `GAPS.md:61` | HYDRATED: D11: nothing is written in the inventory; R8, V-19 | R8 |
| G-03 | High | **The gate of costs cannot be asked before the stop.** A supervisor in a turn is "not stopped", so it gets `GRANT` without a look at refusals or price; if the stop ends the process it is priced cold and the message is held then. The first delivery has no requirement or task that asks. **Say:** a way to ask "as if stopped" (a change of `resume-approval`, in impact and tasks), the requirement in `supervisor-recovery`, and correct A14. | `scripts/lib/supervisor/stopped.py:149`; `scripts/lib/resume_ledger.py:230-231`; `scripts/lib/resume_cost.py:656-660`; `hooks/cross-project-message-gate:1369-1373`; D:34, D:349, L:121, T:28 | HYDRATED: A14, D20, R9, T 2.2b, V-28, V-36 | R3, L5 |
| G-04 | High | **A stopped supervisor can stay without its message.** R3 sends it whatever happens except a pause; D20 holds it while the gate says wait; nothing covers a refusal after the stop, a denial by the wake budget, or a `revive` that plans nobody (standby, no usage, memory, quota of a change of account). **Say:** one closed list of what may hold an owed message, for how long, who is told and how the attempt ends. | R:78-79; D:139-140, D:224-225, D:349-350; `hooks/cross-project-message-gate:1536-1539`; `revival.py:1109-1117`, `1308-1330` | HYDRATED: D5, closed list; R3, V-32 | R3 |
| G-05 | High | **One held attempt blocks every recovery on the machine.** Outcomes count from the message, so a held one never ends, and `another-first` keeps all other hung supervisors waiting. A pause of one project freezes them all. **Say:** a held attempt is not "in course" (or has its own outcome and limit), with a scenario: A paused after its stop, B hangs and is recovered. | D:116, D:139-140, D:154-160; R:78-79, R:169-173 | HYDRATED: D5 «In course»; R6 «One held and another hung», V-33 | R6 |
| G-06 | High | **Words can close an attempt.** "Product" is not defined here; the only definition counts the start of a turn as a product of a supervisor, so the recovery message satisfies it, and one order such as arming the watcher does the rest. **Say:** define product and "finished order" (the start of the turn does not count, arming a watcher is not enough) and test "words plus a watcher". | D:154, R:131-132, V:23; INV:101-102 | HYDRATED (closed, third review). D6 «Nothing left to do», D12.10; R5 «Words and a watcher», «Nothing left to do»; V-14 | R5 |
| G-07 | High | **"Told until acknowledged" has nobody to do it.** The first delivery of the inventory has no acknowledgement and repeats only while a row is open: after `no-result` or `false-stop` the row is closed and there is one desktop notice; the budget has no row of its own. **Say:** recovery keeps its own open notices (repetition, proof that the owner acknowledged), or declares one notice until the second delivery. | R:155, D:177, D:217-218, P:61; inventory `tasks.md:37`; INV:131 | HYDRATED: D6 «Notices of its own»; R5, V-35 | R5, R6 |
| G-08 | High | **The times do not add up.** Alarm at 14, inventory timer up to 10 more (a hung supervisor has no watcher), this task every 15: the stop can be at 39; with 10 and 25 and a verdict read every 10, `no-result` is known at about 66 to 76, its row already closed. Before 60, "told by 42", the hung session under it and a second hung supervisor are not guaranteed. **Say:** true worst cases (or shorter limits, or the timer starting the check) and a simulated-clock test with the three periods. | P:30-32, P:84-86; D:172, D:223, D:278, D:326; R:146-150; INV:131, INV:138 | HYDRATED: D6 «The clock», with true worst cases; proposal; R5 «On time», V-15 | R5 |
| G-09 | High | **The relief's question to the gate cannot be put.** There is no way to give it a price or a fresh start (that is priced only for a session known cleared), and no exemption; asked for the supervisor it prices the old conversation and, without `--peek`, may spend an approval meant for the application's one. **Say:** the change of `resume-approval` that is needed, or drop the price. | D:267, D:344-348; `scripts/resume-approval:382-389`; `scripts/lib/resume_cost.py:556-560`; `scripts/lib/resume_ledger.py:260` | HYDRATED: D20 `--fresh`, `--peek`; L5, T 5.2b | L5 |
| G-10 | High | **If expensive resumes wait for the owner's yes, a relief that gets `WAIT` can never be answered.** The batch is asked in a questions session of the application and delivered by its task, and there is no desktop for a notice. **Say:** how that yes is obtained without the application (given in advance, with its limit), or declare before building it that with that answer the second delivery does nothing. | D:261, D:349, D:358; `scripts/lib/resume_batch.py:10-17` | HYDRATED: D20 `relief.on_wait`; declared in D21; L5, V-28 | L5 |
| G-11 | High | **`RuntimeMaxSec` cuts a merge, push or deploy.** systemd ends the unit at `shift_max_min` whatever runs below it, against L3 and D18. **Say:** a soft limit that refuses new acts before the end, the timer ending the unit with the same reader that protects the return, and `RuntimeMaxSec` only as a far backstop. | D:305, D:319-320, D:338, D:368; L:69 | HYDRATED: D19 soft end; L4 «A deploy at minute 49», V-27 | L3, L4 |
| G-12 | Medium | **A shift with the application open cannot start.** D16 asks for it missing and no desktop, and the gated entry asks again; D18 and L5 want new shifts while the gate says wait. No VERIFY row has that scenario. **Say:** the conditions of that case in D16 and D17, and its row. | D:284-285, D:306, D:326-327; L:130-134; V:37 | HYDRATED: case removed: no shift with the application open; D16, D18, L3, V-26 | L1, L5 |
| G-13 | Medium | **B5 is not true as said.** The timer and `revive` count a session alive only if its record has the application's identifier, and a relief has no watcher that beats. The text does not say which id the lock carries, taken before `claude` starts: the hooks cannot know the holder, and it can be reported dead after 10 minutes. **Say:** an id fixed beforehand (`--session-id`) and written in the lock, who beats, and how the timer reads `relief`. | D:265, D:304-309; `revival.py:72-77`; `watchdog.py:143-165`; `cli.py:206` | HYDRATED: B5, D17; L2 «Who the hooks see», «It is not taken for dead», V-24 | L2 |
| G-14 | Medium | **The relief may never start.** "Missing for `after_min`" reads `missing_since` of `app-relaunch`, which ships turned off and then writes nothing. **Say:** the relief keeps its own first sight of the absence, or requires the piece and reports that it is off. | D:284; `scripts/app-relaunch:826-830`; `config/app-relaunch.json:2` | HYDRATED: D16; L1, V-37 | L1 |
| G-15 | Medium | **The order and the result of a shift are too wide.** Every message is an open order in the ledger, and D16 ignores a ledger not filled for 15 minutes and orders that wait for the owner's verdict. The ledger counts a file of the checkout as progress, so writing the register makes a shift "useful" and the rest after two never comes. **Say:** staleness, what excludes an order, and a result without the register and supervision files. | D:287, D:339; L:92; LED:16-17, LED:26, LED:56-58 | HYDRATED: D16, D19; L1, L4, V-22, V-27, V-37 | L1, L4 |
| G-16 | Medium | **R1 contradicts itself on `no-product`.** It acts only on `quiet` and also sends a question to a `no-product` row. That question has no step, record, "once", verdict or task, and nothing is examined before it (owner there, dialog, pause, usage). **Say:** remove it (the inventory tells the owner) or specify it like an attempt, examination first. | R:5 and R:38-39; D:98, D:103-118; T:11-18 | HYDRATED: question removed: the inventory tells the owner; D4, R1, V-04 | R1 |
| G-17 | Medium | **One reason of the interface is missing.** The inventory also gives `no-watcher` (a turn that ended with nothing to wake it); D4 and R1 do not name it and `revive` covers only a turn cut. **Say:** what is done with it, with its case in V-04. | INV:160; D:95-101; R:34-39; P:62 | HYDRATED: D4, R1, V-04 | R1 |
| G-18 | Medium | **"Step" is not defined, so a loop can escape.** The inventory renews silence only for an order not given before in the turn; if `facts.py` takes any later record as a step, a supervisor going round the same calls is `went-on` for ever. **Say:** use the inventory's definition (a shared function) and add the looping case. | D:109; INV:100 | HYDRATED: D4 «A step»; R1 «Going round in a circle», V-05 | R1, R2 |
| G-19 | Medium | **Two gaps in "never left stopped".** `sent` is written before the send and nothing says how the next run knows it left (a death or a gate in between); an end that comes after `stop_proof_s` follows a `not-executed` that owes nothing. **Say:** `sent` confirmed by the digest in the transcript and resent if absent; a late end reopens the attempt. | D:134, D:137-138, D:158; R:81-85, R:94-98 | HYDRATED: D5; R3 «printed and never arrived», «ends late», V-32 | R3 |
| G-20 | Medium | **The reader named for acts of the post does not see them.** `shell_writes` detects no `git push`, `git merge`, `gh` or deploy; the parser that does is in `fallback-gate` and the search did not find it. Deploy patterns are generic and `deploy_lock_paths` ships empty. **Say:** reuse (move) that parser, and that only declared deploy commands are covered. | D:52, D:193-194; `scripts/lib/supervisor/shell_writes.py:1-16`; `hooks/fallback-gate:1405`, `1709`; `config/fallback-mode.json:124-128`, `144` | HYDRATED: Reuse, D9, D12.8; P1, V-20 | P1, P2 |
| G-21 | Medium | **A hung push or deploy is never recovered.** `working` protects a merge, push or deploy below the process with no limit, unlike a test: a push waiting for a password is such a call. **Say:** a limit for each, after which the finding goes to the owner with that reason, still without a stop. | D:115, D:120; R:14-20 | HYDRATED: D4 `act-too-long`; R1, V-34 | R1 |
| G-22 | Medium | **Today's notice works against the recovery.** After 45 minutes without a record the timer says that the supervisor ended a turn without its watcher and asks the owner to type in it. It is false for a hung turn, and a typed message makes `stop_session` do nothing. The change does not mention it. **Say:** while a row or an attempt is open, that notice says what is true and asks for no typing. | `watchdog.py:39`, `61-64`, `165-172`; `cli.py:209`; D:22; P:22 | HYDRATED: D7 «The notice of today»; R5, T 3.2, V-35 | R5 |
| G-23 | Low | **B3 holds only with lingering.** Without it the user's timers start at the first sign-in; nothing checks or asks for it. **Say:** a condition of D16 (or of the install) and its report. | D:263; no code under `global/` reads it | HYDRATED: B3, D16; L1, V-37 | L1 |
| G-24 | Low | **Three rows of the reuse record are wrong or short.** The gated start is declared left out of the borrowed file and then used, from "the study" with no source; `git_blocker` answers yes or no and cannot list what R4 names; starting a turn of the CLI (routines, the runner of the reserve mode) was searched only as readers and timer. **Say:** correct the three. | D:46, D:48, D:71, D:306; `recycle.py:254` | HYDRATED: Reuse: the three rows | reuse |
| G-25 | Low | **`recovery.on` has no precedence.** It is not said whether a listed project acts with `mode` in `look` or `off`; `look` gives the task nothing, so the provoked failure that must precede `on` cannot run as 6.2 is written. **Say:** the precedence (`off` wins) and 6.2 with the throwaway project `on`, here and in the inventory. | D:205-207, D:226; T:40; V:47 | HYDRATED: D10; R8, T 6.2, V-18 | R8 |
| G-26 | Low | **The window of the interruption can stay open.** It ends at the end of step 4; a run that dies after the stop writes no step 4. **Say:** it ends at the proven end of the turn, or `stop_proof_s` after step 3. | D:133, D:185-186; R:185-189 | HYDRATED: D8; R7 «The run died after the stop», V-17 | R7 |
| X-01 | – | A remote desktop would count as "no desktop". It does not: the reader accepts an active graphical session with `Remote=no`, which the remote desktop server tried gives. | `scripts/app-relaunch:476-480` | REJECTED | L1 |
| X-02 | – | A replaced supervisor could miss `former` through release and acquire. Only the holder releases, and `acquire` never takes another's lock. | `lock.py:179-223`, `587` | REJECTED | P1 |

## Second review (`f47d7d93..f36091d4`)

`D:n` and `R:n` are lines at `f36091d4`; code paths are below `global/`.

**The 26.** Closed: G-02, G-03 (the gate can now be asked; see G-27), G-04, G-05, G-07, G-08 (the owner is told by 56, not 55:
the timer has the default accuracy of one minute), G-09, G-10, G-11, G-12, G-13 to G-26. Not closed: G-01, G-06.

| ID | Sev | What is wrong | Evidence | What the text should say |
|----|-----|---------------|----------|--------------------------|
| G-01 | High | **The check on the stop applies by folder, and the task does not always run there.** An existing record of the task on this machine runs in a scratch folder of the application, not in the folder of the global configuration. There its `stop_session` goes "as today": no attempt is asked for. | D:251-254, R:88-92; `scripts/account-switch` `revive_task_record` (the folder is set when the record is created, and an existing record is kept as it is) | Recognise the run by something that does not depend on its folder, or make the install correct every existing record and refuse to turn `recovery` on while one differs; V-07 with a task run from another folder. |
| G-06 | Medium | **Words and a watcher still close an attempt** when no row of the project is in alarm, which is the normal state once its own quiet row has closed. An open order can stay untouched and the outcome is `recovered`. | D:175, R:174-175, V-14; R5 «Words and a watcher» covers only the case with an alarm | Allow that second way only with no open order of the owner and nothing of what was running left undone; otherwise `no-result`. |
| G-27 | High | **A cold wake can leave without the owner's yes.** The stop writes in the transcript, and the send gate counts a session as stopped by the age of its last record, or by its process being gone. A supervisor hung for more than `stale_after_min` (60) whose process lives (a stop put off by usage, the owner there, work below, another attempt, a task that did not run) gets `WAIT` before the stop, and after it is "not stopped": the message passes with no question, at the cold price. FACT for the gate; INFERENCE that the stop writes a record (A11). | D:34, D:424, R:298-299; `scripts/lib/supervisor/stopped.py` `stopped_info` (`activity` = newest of last call and transcript time); `hooks/cross-project-message-gate` `resume_approval_deny` returns early when not stopped; `config/resume-approval.json` `stale_after_min` | An answer `WAIT` from `--as-stopped` stays with the attempt and holds the send (and the `revive` one) until his yes, whatever the gate reads afterwards, unless the age of the last step before the stop was below the life of the cache. Test: hung 90 minutes, process alive. |
| G-28 | Medium | **A test run is cut.** The end of a shift, soft or by return, waits only for a merge, push or deploy, so a test running below a relief is ended with its unit. `RuntimeMaxSec` "could cut" a merge or deploy, against "never cut". | D:385-390, D:406-408, `specs/supervision-relief/spec.md:94`; `proposal.md:32` | Wait for a test or build within its limit too (the `working` finding), with its own cap; say in the proposal the one case where the backstop cuts. |
| G-29 | Low | **One yes can start a shift it was not given for.** The relief starts on an approval given to resume the application's conversation, and it only looks, so the approval stays unused and serves again. | D:418, D:423, `specs/supervision-relief/spec.md` L5 (no word on spending); V-36 | A shift starts only on a `GRANT` that does not come from an approval, or on `fresh`; an approval is for the resume it was asked for. |

**Claims tried.**

1. A `wait` does not leave the project worse than hung: the message is held and asked through the batch, and `revive` still asks
   the gate. Commands that are not a test, build or act may go with the process (A1, A12). The yes is avoided by G-27 (and G-29).
2. The clock holds before minute 60 (worst 56), with a live timer and the inventory on.
3. Holds: the matcher entry asks only the new check, which can only refuse. Its reach is G-01.
4. Does not hold for a relief's tests (G-28). In the recovery, a test past the limit of the inventory is not protected, as written.
5. Holds: a supervisor at rest with its watcher has no row; a turn waiting on work in time is excused by the inventory.

## Third review (`f20e7fe1..6b3424ba`)

`D:n`, `R:n` and `L:n` are lines at `6b3424ba`; code paths are below `global/`.

**Closed:** G-01 (D:258-263, R:94; a copied tag only makes a session more restricted, since the tag grants nothing), G-06
(D:187-190, R:186-209), G-27 for every message that is sent (D:442-468, R:350; `resume_ledger.py` `_admit` and the send gate
read the one function in `stopped.py`), G-28 (D:397-412, L:91-145), G-29 (D:455, D:470-471, L:213), the clock (worst 56).

| ID | Sev | What is wrong | Evidence | What the text should say |
|----|-----|---------------|----------|--------------------------|
| G-30 | High | **A declared path still wakes a cold conversation without his yes.** A background command that ends after the stop opens a turn that no gate looks at, at full price; the stop is what makes that turn a new one. It contradicts «No path may wake» and the acceptance line about wakes over the threshold. It can be closed: the prompt of that notice passes `UserPromptSubmit`, and the toolkit already blocks it there for a paused project and after a change of account. | D:304-305 against D:439 and `proposal.md:94`; `scripts/project-pause` (`NOT_HUMAN_PREFIXES`, its hook, called from `hooks/ask-queue-prompt`); `hooks/fallback-gate` `cold_start_stopped_task_decision` | While an attempt reached step 3, the model has not answered, the session is cold by R10 and the gate does not grant, block at `UserPromptSubmit` every prompt that nobody typed, keep what it said and deliver it with the held message. Test with a command that ends after the stop. For any way of opening a turn that skips that event, prove it with a probe and only then declare it. |

## Fourth review (`3e9f0714..6f7ab171`)

Only G-30 and what came with it. `D:n` and `R:n` are lines at `6f7ab171`.

**G-30: closed** in the text (D:337-378, R:367), pending the probe. **The declared residual is acceptable:** a hook that is
cancelled lets the prompt go and no hook can prevent it (A17); it needs a line of shell to take over 120 seconds, it is seen,
and it stops further stops. D12 and the acceptance line of the proposal should name it.

| ID | Sev | What is wrong | Evidence | What the text should say |
|----|-----|---------------|----------|--------------------------|
| G-31 | Medium | **A stale probe can still allow a stop.** Its result is tied to the machine and «the version of the CLI in use». Several versions run at once on one machine (the application keeps each session's own, the terminal has another); the ways of opening a turn belong also to the application; and nothing voids it when the entry of the hook is removed or changed. The list of ways has no wake by a hook with `asyncRewake`, which the machine wires. | D:311, D:366-374, R:411; `settings/hooks.supervision.json` (`asyncRewake`) | The version is that of the supervisor's own process (its transcript), plus that of the application; the result also carries a digest of the hook and its entry, read again at `--begin`. Add the wake by hook to the ways. |
| G-32 | Medium | **A broken hook locks the owner out of that supervisor.** If the second part fails or cannot start, the shell blocks every prompt, his too, each time; the hold stays until the model answers, and it cannot. «Once» holds only for a passing fault. | D:360-365, R:399 | A way out that does not need the second part: the reason names a command that he orders from another session and that removes the hold, or the shell lets through what he types with a mark it can read. Test: the second part missing, he writes twice. |
| G-33 | Low | **The hook and the gate can disagree on what is cold.** The hook says 60 minutes; the gate reads `stale_after_min`. Lower, a notice passes that the gate would hold; higher, the recovery message leaves without a decision and the hook blocks it for ever. | D:344, D:349; `config/resume-approval.json` `stale_after_min` | The hook uses the figure of the gate. |

**The hook and other gates:** it can only block; no path was found where it relaxes another one.

**Notes, not gaps of this change.** `project-pause` and `fallback-gate` match their markers only at the start of the text. For
the writer of `recovery-hold`: some events of the application are one reminder of the system and nothing else, so taking the
reminders out leaves an empty text; it has to count as not typed (add it to V-39).

## Fifth review (`855a3167..faeef8f4`)

Only G-31, G-32 and G-33. **All three are closed** in the text. G-32: the declared remainder (D12.13) is acceptable, because
the owner can put a word first or release the hold from any other session, with neither the model nor the second part. G-31: no
way was found from a stale result to a new stop. One gap comes with the new rule of what is typed.

| ID | Sev | What is wrong | Evidence | What the text should say |
|----|-----|---------------|----------|--------------------------|
| G-34 | High | **A wake that the session set for itself counts as typed.** It arrives as the plain words, or the `/command`, that the session wrote, and without an origin D22 lets both through: a cold turn without his yes, against R11 and the own table of D22. The transcripts of this machine record such wakes with no origin and opening with a word. «The event gives the origin» is only written down by the probe, it is not a condition to pass, and a probe whose wake opens with a tag passes. `unasked` would read the same text as his. | D22 «Typed or not», «The probe»; FACT: arrivals of `ScheduleWakeup`/`CronCreate` prompts in the transcripts (`promptSource: system`, no `origin`); A19 | Plain words are not proof by themselves. Either the hook also blocks what equals a prompt that the session scheduled (its own calls in the transcript, saved at step 3 and read again), or, without a proven origin for every way, nothing is stopped. The probe sets its wake once with plain words and once with a `/command`, and V-39 has both. |

**Notes, not pending.** «The probe» asks that an image alone passes, and D22 blocks it without an origin: say which. If it
stays as a condition, a machine whose event gives no origin never passes (safe, but nothing is ever stopped). An update of the
application after a stop leaves the sessions already held on a version that nobody probed; only `unasked` covers them.

## Sixth review (`60c46f4d..35cb80a7`)

Narrow: G-34 only. **G-34 is closed.** With the origin required for every way, a wake set by the session is decided by line 1 and blocked;
without an origin at run time, line 2 blocks it, with the list read again when the stop is proven. No new gap.

- **Origin `human` on a text equal to a scheduled prompt:** sound. The application writes that field, the session only writes the text of its
  wake, and the probe fails if any wake comes as `human`. FACT: the plain-word wake arrivals found in the transcripts of this machine carry no
  origin and `promptSource: system`. That the event has the field is still unproven (T 0.3).

Notes, not counted:

- D12.15: if the event names no origin, the probe passes nowhere and the owner is only told. Safe.
- If the shell part cannot make the comparison it goes on to line 3, which passes a plain-word wake. It needs the origin to be lost too, after a
  probe that required it.
- If after an update a text of his carried an origin other than `human`, line 1 decides and putting a word before it would not help. `recover
  --release` is still the way out.

## Seventh review (`0837a3b8..0c8692bb`)

| ID | Severity | Gap | Evidence | What closes it |
|----|----------|-----|----------|----------------|
| G-35 | High | **The check of the list against the records cannot pass as written.** It takes «the automatic turns», «by `turnOrigin`», without saying which values are automatic. In the application, records of `turnOrigin: sdk` carry free text in plain words, which no list of phrases can cover and no session scheduled. Each one voids the result for 30 days, so where that kind of turn is usual nothing is ever stopped. If such a turn can arrive in an open session, it is also a way that opens a cold one without his yes, not a new phrase. | D22 «The list against the records», R12, T 3.4e. FACT: in 30 days of this machine, 57 such turns that are not one of the known phrases, 39 of them after an answer of the model; no origin, `promptSource: sdk` | Name the values that count. Count only turns that can reach a session already open. Find what delivers an `sdk` turn there: if it is a tool or another session, it is one more way of the probe, blocked by something other than a phrase, or nothing is stopped while it is open. |

Judged and not counted:

- D12.16 is a declared limit of a new guard: the hook can only block, and today nothing blocks at that point. It belongs in front of the owner as
  one of the two exceptions of the acceptance line.
- D12.15 in part and task 0.4: sound. Where nothing is stopped he is still told.
- `replaced`: sound. Acceptance criterion 4 and D12.7 still promise minute 60, and D6 now gives 67 if a whole pass of the timer is lost: say so in both.

## Eighth review (`1c8771ab..b3f90cf3`)

Narrow: G-35 only. **G-35 is closed.** The values that count and the turns that can reach an open session are named. FACT, read again on this
machine: of the free-text `sdk` turns after an answer, the only one in a session that the application has a record of is of `sdk-cli`; and the
process of a session of the application hangs from it with one in between (A27). Nothing closed before is open again. T 0.5 and P-08 prove
line 1 before any stop.

Note, not counted, for T 0.5: line 1 also asks that the `entrypoint` is not `cli`, and that value is inherited and can be set (A26). A program
started inside a terminal session, or one that sets it, would pass as a person. It takes a program that resumes that very conversation on purpose
or from a terminal session. Closer: a person at a terminal is `cli`, with a controlling terminal and no other CLI above it.

## Useful casuistics

Cases that a test should reproduce before the provoked failure:

- Project A paused between its stop and its message; B hangs (G-05).
- The stop ends the process of a supervisor with a large context while the gate says wait (G-03, G-04).
- A supervisor hung in a push that asks for a password (G-21), and one repeating the same two reads (G-18).
- A relief with a deploy running at minute 49 (G-11).

## Out of v1

Nothing to add. To keep, although they look optional: the second look before the stop, the message written before it is sent, and
one attempt at a time.

## Answer of the author to the second review

The count stays at five until the reviewer has read this.

| ID | Status | Where |
|----|--------|-------|
| G-01 | CORRECTED | a run of the task is known by the tag of its transcript or by the record of the application, in any folder; not known, refused. A15, D9, R2, T 3.4, V-07 |
| G-06 | CORRECTED | the way without a product needs no alarm, no open order of the owner and everything saved accounted for; not known is not fulfilled. D6, D12.10, R5, V-14 |
| G-27 | CORRECTED | corrected in the one reader that every sender and the gate ask: what a stop writes is not activity, only the last answer of the model before it. Asked again at each send. A14, D5, D20, D12.2, D12.11, R9, R10, T 2.2c, V-38 |
| G-28 | CORRECTED | a test or build within its limit is waited for, like a merge or a deploy; `RuntimeMaxSec` is gone, and the first process of the unit applies the same table if the timer dies. D18, D19, L3, L4, T 5.4, V-26, V-27, proposal |
| G-29 | CORRECTED | an approval, or the grace after the application closed, never starts a shift and is not spent by it; closed list of reasons. D20, L5, L7, V-28 |
| clock | CORRECTED | the owner is told by minute 56; the other rows count the same minute. D6, proposal, R5 «On time», V-15 |

## Answer of the author to the third review

The count stays at one until the reviewer has read this.

| ID | Status | Where |
|----|--------|-------|
| G-30 | CORRECTED | a hook of its own blocks every prompt that nobody typed while the session is held and cold, keeps it, and the message delivers it. A probe of each way of opening a turn comes before any stop: if one skips the event, or is not tried, nothing is stopped on that machine. The limit D12.11 is withdrawn. A16 to A18, D5, D10, D22, R11, R12, T 1.5, 3.4b, 3.4c, 6.2a, V-39 to V-41, P-08 |
| tag | CORRECTED | the match takes the reminders out first and does not ask for the tag at the start of the raw text. Note in `tasks.md`, V-07 |

## Answer of the author to the fourth review

The count stays at three until the reviewer has read this.

| ID | Status | Where |
|----|--------|-------|
| G-31 | CORRECTED | the result is worth only for the machine, each CLI that runs, the application and a digest of the hook with its entry; all read again at `--begin`. A supervisor older than the entry is not stopped. `asyncRewake` is in the list. D10, D12.11, D22, R12, T 3.4c, V-41, P-08 |
| G-32 | CORRECTED | the first part tells what is typed and lets it pass before anything that can fail; `recover --release` ends the hold by his order. The rest that cannot be told apart, without the origin, is declared in D12.13. A19, D13, D22, R13, T 1.6, 3.4b, 3.4d, V-42 |
| G-33 | CORRECTED | the hook reads `stale_after_min` as the gate does, at each prompt; D12.2 and D20 name the key too. D12.2, D20, D22, R11, V-39 |
| residual | DECLARED | 120 seconds: D12.12 and the acceptance line of the proposal |
| note | ADDED | a text that is only reminders is not typed, unless the origin says so, because an image alone looks the same: D22, `tasks.md`, V-39 |

## Answer of the author to the fifth review

The count stays at one until the reviewer has read this.

| ID | Status | Where |
|----|--------|-------|
| G-34 (a) | CORRECTED | the origin in every way, the wakes of plain words and of a `/command` included, is a condition to pass. A21, D12.15, D22, R12, T 0.3, 3.4c, V-41, P-08 |
| G-34 (b) | CORRECTED | without an origin, what equals a prompt that the session scheduled is blocked. With the origin `human` it passes, because it is his (R13). `unasked` takes as his only what the record says is `human`. A20, D22, R11, R12, V-39, V-41 |
| image alone | SETTLED | the probe asks it to pass by its origin; without an origin it passes if the event carries it as attached, which only the tests prove. D12.13, D22, R13 |
| held at the update | DECLARED | D12.14, R12 |

**To be known before phase 3:** the documentation of the event names no origin (A21). If that is so in fact, (a) means that nothing is ever stopped.

## Changed after the sixth review, with what task 0.3 found

The verdict of the sixth review was over a text where the event could name the origin. It does not (A21, A22). What changed, for the reviewer:

| Changed | Where |
|---------|-------|
| typed or not is told only by the text and by what was scheduled; the origin is no longer a condition, and is read afterwards by `promptId` | D22, D12.13, R11, R13 |
| a way is proven by the line that blocks it; the list is checked against the records each day | D22, A23, R12, T 3.4e |
| «only told» in part: the whole machine until the common ways are proven, then only a supervisor with its own wake pending | D12.15, D22, R12 |
| the new residual: an automatic text of plain words that nobody had seen; the list of what was scheduled unreadable | D12.16, acceptance line |
| a notice does not use up the yes given for the message | D22, R11 |
| from `main`: the transfer to a new session, `replaced`, `former`; the limit of the timer; the host of the lock | A24, A25, D5, D6, D9, D17, D20, D21, R9, L2, T 3.4f, V-43 |

The two notes of the sixth review about a lost or a different origin have no object now: the first is D12.16, the second cannot happen.

## Answer of the author to the seventh review

The count stays at one until the reviewer has read this.

| ID | Status | Where |
|----|--------|-------|
| G-35, the check | CORRECTED | the values of `turnOrigin` that count are named, and only turns that can reach an open session: record of the application, after an answer, not `sdk-cli`. Passed over the records of this machine, none is left to void the result. D22, R12, T 3.4e, V-41 |
| G-35, what delivers `sdk` | FOUND | runs of the CLI without the application, which inherit its `entrypoint` when started inside a session; and once in 30 days, a program that resumed a session of the application. A26, A27 |
| G-35, as a way | CORRECTED | told by the process, not by a phrase: line 1 of D22; one more way of the probe that any supervisor has. R11, T 0.5, V-39, P-08 |
| minute 67 | CORRECTED | criteria 1 and 4, D12.1, D12.2, D12.7, R5, V-15, P-04 |
| D12.16 | LISTED | `READY-TO-APPLY.md`, for his final batch |

## What the first delivery leaves open (2027-01-01)

Not written, and the case that each one leaves open.

| Left | The case left open |
|------|--------------------|
| 0.4 and A23: the fixed phrases of the application and the forms of its events were not observed | an automatic turn with a form that is not known goes in and costs one turn; its shape is written down. A phrase of the application is found only by the check of the records |
| 0.5: a program that resumes a conversation was not tried in a real application | line 1 rests on the process names seen on one Linux machine |
| 3.4e: the list of A23 starts empty | the probe will void on the first such turn of the records that the hook does not recognise, until its line is added: nothing is stopped meanwhile. This is the safe side. On one machine, 30 days of records: 30 of about 8900 automatic turns would be taken for typed, so the probe voids there today |
| An automatic turn that is only a reminder of the system cannot be listed | it goes in, and the check of the records does not count it |
| 3.4f the outcome `replaced` and `former` in the transfer by a ticket | a replaced supervisor can be examined again, and the post can be taken from the one that replaced it |
| 4.x relief when he is away | a hung supervisor whose attempt fails stays hung until he comes: he is only told |
| What the stop writes in the transcript still counts as "it ran" for a yes of his given **before** the stop (`_last_run`, not the reader of R10) | that yes is closed as used; one given after the stop is kept |
| 5.x one post with one holder through a relief | two holders are possible once a relief exists; with none built, nothing takes a post |
| The probe needs a person on a throwaway session, and no way of it was run on a real application | until every way is proven the piece only tells, and stops nobody |

## Pending count

gaps_pending: 0
