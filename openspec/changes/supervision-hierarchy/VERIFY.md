# VERIFY — supervision-hierarchy

Verification status: **NOT READY** to close. The code of tracks 1 to 6 can begin now; track 7 waits for the branch of the
account switch, and nothing here can be archived before 0.1. The probes are done;
the one about a host that dies went to the second delivery.

- **Archiving and bringing back (0.3), known:** in a turn the developer did not open, in bypass permissions, an idle helper
  session was archived, brought back and archived again at once, with no card.
- **Not known:** the same with the supervisor of another scope, and with a session in another permission mode. H19 has what to
  do if the app refuses; 8.6 tries the first.
- **Refused hand-over:** the condition that failed is known (F19).

Nothing is implemented. Every row is `pending` until its proof has run on the commit that is integrated; a test written by
the author of the code does not prove 8.4 nor 8.6.

| Requirement | Proof required | Task | State |
|---|---|---|---|
| I1 The first principle of the skill | Lint over the installed `SKILL.md`; a reader without context says what it is for | 5.1, 5.5 | pending |
| I2 A question needs an admitted reason | The real hook with a dialog from each kind of session; the same call again | 1.3, 1.4 | pending |
| I3 Each reason carries its proof | `cases/interruptions.json` through the real command and hook; one refusal and one acceptance for each reason | 1.1, 1.2 | pending |
| I5 Presence is not a reason | The real hook with a message 90 s old, with `no-limit`, and with an invitation to discuss | 1.3 | pending |
| I6 When an admitted question is shown | `list --due` over a queue with one item of each kind and a fixed clock | 1.2, 1.5 | pending |
| I7 What was decided is told, not asked | The page of a closed cycle; text check of the final batch | 1.5, 7.7 | pending |
| I8 Other ways of waiting for him | The real hook with the closing card, an offer, a plan and prose | 1.3 | pending |
| I11 An error never opens a dialog | The real wrapper with an unreadable queue, a module that raises and one that hangs; the switch | 1.3, 1.4 | pending |
| I13 One open question for each expensive resume | The same target from two sessions; a target asleep; a wake that fails | 1.2, 7.5 | pending |
| I16 A question whose session is gone is open again | The real command over a queue with items asked in a session replaced, archived, alive and unreadable; a late answer | 1.6, 6.1, 6.3 | pending |
| I17 and I18 A question with no item, and the text of its item | The real hook with prose, a card and a dialog whose text differs in one word | 1.2, 1.3 | `test_question_refuted_again`, `test_question_wrapper` |
| I19 Every question is signed by another | The real hook and the real command: who asks, another agent, two at once, a call nobody saw, only read, other options, no root | 1.2, 1.3 | `test_question_signing`, `test_question_refuted_signing` (`SignerTest`, `DialogTest`, `OptionsTest`, `RestDialogTest`) |
| I20 The default is one of four kinds | The real command with each kind and with one that confirms | 1.2 | `test_question_refuted_again` |
| I21 His answer is never lost | Conversations with a dialog, one or several typed messages, a dismissal and «later», a damaged line, one that cannot be read and one that is not here | 1.2, 6.3 | `test_question_recovered`, `test_question_refuted_signing` (`HisAnswerTest`, `LaterTest`, `ApartTest`), `test_question_recovered.SourceTest`, `test_question_refuted_doubt`, `test_question_refuted_answers` (`LastWordTest`; `NobodyTest` for the signature of I19) |
| H1 One root per project, and only the root is permanent | `beat --phase guardia` from each role | 7.2 | pending |
| H2 The root executes nothing | The real hook with each case of D7, root, subagent with a mission and without | 3.2, 3.4 | pending |
| H37 What is doubtful is counted, not denied | The report over recorded events; no whole command stored | 3.1, 3.2, 7.1 | pending |
| H38 The denial is switched on first in one project | Both values; the override of a project; the round | 0.2, 3.2, 8.4, 8.5 | pending |
| H3 The role of every session can be read | `role` and the listing for one session of each kind; a title he wrote | 6.1, 6.4, 7.1 | pending |
| H4 Work starts with a mission | The command and the role line of a brief | 2.1, 2.3, 3.4, 7.1 | pending |
| H5 The root sees the whole project | Lists of a repository with three scopes; the same output as before without scopes | 6.2 | pending |
| H6 Progress is measured on disk | Temporary repository with commits, tasks, proofs and waits | 2.2 | pending |
| H7 What nobody specified is a finding the root settles | Watcher over a session with and without a source; asked once | 4.2, 4.3 | pending |
| H8 The ladder of obligation | The two steps with a fixed clock; refusal of each jump | 2.3, 4.2 | pending |
| H9 The carrier takes its mission to the end | A feature from its brief to its deployment | 3.5 | pending |
| H11 A mission does not wait for the developer to come back | Launches with the line, without it and with `none`; in and out of its worktree | 3.3, 3.4 | pending |
| H39 The control knows who calls, the command does not | Events of a subagent, a nested one and one without metadata | 3.3, 3.4 | pending |
| H42 A launch is a carrier only once it started | A launch refused by another hook, a first call before the promotion, two in a row, with a fixed clock | 2.1, 3.3, 4.2 | pending |
| H43 A command is judged by what it runs | Shell files, installed commands, wrappers, `cloud-tests status`, `routines list`, every way to move a branch | 3.1, 3.2 | pending |
| H44 Not knowing whether a carrier lives | Silent, another host process, and a moment ago, with a fixed clock | 3.3, 4.2 | pending |
| H51 A root opens sessions only in its own project | The real hook: own folder, worktree, link, group of repositories, cloud, quoted order, order before a compaction | 3.7 | pending |
| H13 A mission ends by proof and hands over | `done` with each part missing, with a rest and with an excuse; a hand-over with questions, holds and sessions | 2.1, 2.2, 2.3, 7.2 | pending |
| H46 An order is never set aside in silence | Park and close with a reason only, his words typed or not, a queued limit, an hour that passes, a record from before | 2.4, 2.5 | pending |
| H47 One row for each order | Words typed or not, each state, merged and not installed, the author accepting, the same words twice | 2.6 | pending |
| H48 Two missions that change the same | The same file, a folder over a file, a parked one, a record that cannot be read | 2.7 | pending |
| H49 A third delivery is seen by him | Two rejections, one message twice, words not typed, a new mission of the same change | 2.8 | pending |
| H50 The size of the process is voted | No vote, one, two, four, a word that is not a choice, each result | 2.9 | pending |
| H14 The root closes and archives what ended | Each reason that stops archiving | 2.3, 6.3 | pending |
| H15 A supervisor of a scope needs a mission | `acquire --subproject` with and without a mission | 5.2, 7.2 | pending |
| H16 The root is told, and does not rest on it | The real hook at the end of a turn: attended, ignored, ignored three times, unwritable state | 4.2, 4.3 | pending |
| H17 Whoever ended can rest | End of turn, start and revival plan of a finished session | 4.3, 7.3 | pending |
| H18 Helpers and replaced supervisors end too | A reclaimed lock | 5.2, 6.3 | pending |
| H19 A questions session exists only while there is something to ask | Queue empty, with an item, with a batch of resumes | 0.3, 6.3, 7.6 | pending |
| H20 What the root does not touch | One case of each limit | 4.2, 7.3, 8.3 | pending |
| H22 A running machine moves over without stopping | `mission audit` over the machine of the scenario; nothing written | 2.3, 7.7, 8.3 | pending |
| H23 The text says it first and stays short | Lint over the source and over the installed skill | 5.1, 5.2, 5.3, 7.7 | pending |
| H24 It can be turned off and never breaks a session | Switch off, broken store, no lock | 0.2, 3.2, 4.3 | pending |
| H25 Watching is cheap | The watcher with a fixed clock: end of turn, three at once, the same facts twenty times | 4.1 | pending |
| H27 What he approved reaches its session | An approval without a turn, sent without a turn, and with one | 7.5 | pending |
| `supervised-session-roles`: SR1 A work session has one of two roles | The tests of that change, and the new scenarios | 3.4 | pending |
| `supervised-session-roles`: SR13 A subagent works under the role of its session | The tests of that change, and the new scenarios | 3.4 | pending |
| `supervised-session-roles`: SR24 Who is outside | The tests of that change, and the new scenarios | 3.4 | pending |
| `subproject-membership`: A supervisor is never closable by another scope | The same lists from three scopes, with the tests of that change | 6.2, 6.3 | pending |
| `subproject-membership`: Census and open sessions are partitioned by membership | The same lists from three scopes, with the tests of that change | 6.2, 6.3 | pending |
| `subproject-membership`: Watcher signals and heavy-job observations are scoped without changing slots | The same lists from three scopes, with the tests of that change | 4.1, 6.3 | pending |
| `subproject-work`: Integrate serializes authorized commands per repository | Two missions, a wrong worktree, a failing command | 3.5 | pending |
| `unattended-questions`: One definition of unattended work and of when he is interrupted | The text tests of that change, changed with it | 5.5 | pending |
| `unattended-questions`: Presence does not turn a decision into a question | The text tests of that change, changed with it | 5.5 | pending |
| `developer-question-batches`: A queued question is blocking-due by order or by age | `list --due` and the prompt over the queue of its scenarios | 1.2, 7.6 | pending |
| `developer-question-batches`: Behaviour without a live supervisor is unchanged | `list --due` and the prompt over the queue of its scenarios | 1.2, 7.6 | pending |
| `questions-session-top-level`: The ask gate never blocks the questions session twice | The real hook from the questions session, attached, detached and with a broken record | 1.3 | pending |

## Cases that fail today

Taken from what happened in supervised projects in a week. Each is a test that has to fail on the base commit and pass on
the change, or it does not prove the requirement.

| Case | Today | Requirement | Test |
|---|---|---|---|
| A supervisor of a scope with its work merged, hundreds of turns later; its root wrote to it and never asked it to finish | No signal | H5, H8, H14 | `test_supervisor_archive.ScopeTest.test_its_mission_is_closed_and_it_still_has_the_lock`, `test_hierarchy_findings.EndedTest.test_done_until_it_is_closed…` |
| A supervisor replaced by another, open, in which he typed afterwards | Left alone by its text | H18 | `test_supervisor_archive.ReplacedTest.test_a_replaced_supervisor_is_archived_after_presence_min` |
| A questions session replaced 13 hours ago | Not listed | H18, H19 | `test_supervisor_archive.ReplacedTest.test_a_replaced_questions_session` |
| Five questions asked in a questions session that was replaced and stayed open | `asked` for 12 hours with nobody to answer them, and the session is not closed | H14, H18, I16 | `test_question_reopened.ReopenedTest.test_five_questions_of_a_replaced_session_are_open_and_due_at_once` |
| A session stopped by a limit with its run half done and no message of its root | Nobody owns it | H7, H8 | `test_hierarchy_findings.NobodySpecifiedTest.test_a_session_nobody_gave_a_mission`, `LadderTest.test_a_mission_nobody_carries_is_due_a_carrier…` |
| A mission with everything done but what a third party owes | It can never end | H13 | `test_mission_cmd.DoneTest.test_the_rest_of_a_third_party_passes_to_the_root_with_a_day` |
| A session in which he only asked something, and it was answered | It has no finish | H4, H14 | `test_supervisor_archive.AnswerTest.test_a_question_already_answered_needs_no_mission_done` |
| A resume he approved, 40 minutes without a turn | Nobody notices | H27 | `test_hierarchy_findings.NobodySpecifiedTest.test_an_approved_resume_that_nobody_delivered` |
| «A session finished a turn», 253 turns without an act | Wakes each time | H25 | `test_hierarchy_watch.RootWatcherFilterTest.test_a_turn_that_ends_does_not_wake_the_root_in_a_cycle` |
| The root edits, merges, pushes to the main branch, merges a pull request, launches a workflow, deploys or starts a heavy job | Allowed | H2 | `test_root_gate.CertainTest` (all), `test_hierarchy_hook.RootTest.test_the_root_changes_nothing` |
| The root deploys a project that declares no command of its own | Allowed | H2 | `test_root_gate.CertainTest.test_what_it_executes`, `test_what_a_project_adds` |
| A launch that another control refused | 11 in a week never started; a carrier recorded before the launch would be one that never existed | H42 | `test_hierarchy_hook.SubagentTest.test_a_launch_that_another_control_refused` |
| A change with open tasks that nobody carries, while another one advances | No signal | H7 | `test_hierarchy_findings.NobodySpecifiedTest.test_open_changes_nobody_carries_in_one_line` |
| A command that `shell_writes` cannot read | Dropped in silence | H37 | `test_hierarchy_findings.NobodySpecifiedTest.test_callers_that_could_not_be_read` |
| The carrier of a feature integrates it | Refused | H9 | `test_hierarchy_integrate.WhoTest.test_a_session_that_carries_it`, `test_a_subagent_hosted_by_the_session` |
| Ten «Confirmar» at the end of a cycle | Ordered by the text | I3, I7 | `test_question_queue.ReasonTest.test_a_confirmation_is_refused_with_or_without_a_reason` |
| A dialog with two recommended options, 93 seconds after a message of his | Allowed | I2, I5 | `test_question_gate.CaseSetTest.test_every_case_through_the_command_and_the_hook` |
| The same dialog repeated after its denial | Allowed | I2 | `test_question_gate.KindsTest.test_the_identical_retry_is_denied_again` |
| A dialog allowed because he answered another two days before | Allowed | I5 | `test_question_gate.KindsTest.test_no_kind_of_session_opens_one_without_a_reason_even_if_he_is_there` |
| The control of questions breaks, or takes longer than its limit | The dialog opens | I11 | `test_question_wrapper.GateDoubleTest.test_a_gate_that_crashes_hangs_or_says_nothing_denies…`, `test_question_refuted.FailureTest` |
| The search of his last message runs out of time | He is counted as away | I11 | `test_ask_gate_dialog_presence.FreeSessionTest.test_a_scan_over_budget_counts_as_away`, `…test_his_last_message_is_found_from_the_end…` |
| The same request at the end of seven turns | Shown each time | I8 | `test_question_gate.KindsTest.test_a_closing_card_is_shown_once` |
| He answered in a dialog, nobody recorded it and the session went away | Due again: he is asked twice | I16 | `test_question_recovered.RecoveredTest`, `test_supervisor_lock.AskDueTest.test_the_watcher_tells_an_answer_recovered…` |
| A dialog open for 15 minutes | Copied to the queue without a reason, where nothing can show it | I2 | `test_session_nudge.TestOpenDialog.test_an_open_dialog_is_nudged_once_and_never_copied_to_the_queue` |
| An order with nothing dated on disk | Never told, or idle since the first day of the epoch | H46 | `test_hierarchy_orders.IdleTest.test_an_order_without_any_date_is_unknown_and_never_a_number`, `test_hierarchy_clock.GapsTest.test_a_mission_without_a_date_is_counted_from_what_its_session_did` |
| A project subject to an episode of the reserve mode, its root without a process | The audit and the watcher ask for what nobody can do then | H20 | `test_hierarchy_findings.…test_an_episode_of_the_reserve_mode_only_silences_a_project_subject_to_it`, `test_mission_cmd.AuditTest` |

## Cases that must keep passing

- The 27 cases marked `allow` in `cases/interruptions.json`. Ten of them are refused first for the field they lack and go out
  in the same turn: those patterns are the needed questions that a strict reading had stopped.
- A fact only he knows, with the most likely option marked (F21); a choice he asked for, with the preferred one marked.
- His yes for a hard limit he has just ordered, in the session where he is.
- What has blocked real work for 24 hours, in a batch every 12 hours.
- Every present test of `closing`, `session_roles`, `usage_role`, `shell_writes` and `integration`.
- `python3 global/scripts/cloud-tests status` and `python3 global/scripts/routines list` in the root with `deny`: their texts
  have `git push`, in their own tests and in a list of permissions, and they run none.
- The installed `actions-launch --dry-run`, and `git pull` from the branch's own upstream.
- A carrier that integrates in the main checkout, runs the installer or writes in its temporary folder.
- Inline programs, commits, light tests and work branches of the root: counted, never denied in this delivery.

## Time the gate of the root adds to a call (3.6)

Two limits, on top of a hook that costs about 50 ms: a call that is not judged, 10 ms at the 95th percentile; a call that is judged,
10 ms of median and 25 at the 95th percentile. **Both met**, by the least of five repeats; by all of them the judged calls meet theirs
too, and the reads pass 10 ms in two rows, as much as the noise of the measure.

`ROOT_GATE_COST=25`, `test_hierarchy_hook.CostTest`: the real hook as a process, without the gate and with it, both compiled, in
turns; 25 events for each row, five times each way (1 500 processes). User processor time in ms, with the machine full (load 35
to 45 on 12 threads). The events are synthetic, of five tools (Bash, Read, Grep, Edit, Agent): no recorded conversation is read.

| Who, what | Whole hook before, median | Added, median, least | Added, p95, least | Added, median, all | Added, p95, all |
|---|---|---|---|---|---|
| Root, a read | 44.9 | 0.4 | 8.6 | 1.3 | 11.4 |
| Carrier subagent, a read | 46.6 | 0.1 | 5.2 | 0.2 | 8.8 |
| Work session, a read | 46.3 | -0.4 | 9.4 | 0.0 | 12.5 |
| Root, a call to judge | 45.3 | 4.5 | 16.5 | 7.4 | 19.9 |
| Carrier subagent, a call to judge | 46.8 | 5.8 | 12.7 | 5.9 | 16.7 |
| Work session, a call to judge | 47.3 | 6.0 | 11.7 | 5.8 | 17.1 |

The noise: the same test with the hook without the gate on both sides gives a p95 of 5 to 8 by the least and 10 to 12 by all. A read
leaves before the gate is loaded, so what its rows show is that noise. Before this, a judged call of the root added 15.7 of median
and 32.4 at p95: `toolkit_config.py` loaded `pathlib`, and two small functions brought twenty modules. Nothing the gate looks at was
taken out. Not measured on a free processor, nor the first call of a session, which looks for who it is.

**How many calls are judged, an estimate and not a measure:** about half of those of a root, and two thirds at most. Two thirds (12 735
of 19 370, F28) are shell commands; edits and launches add little; the plain reads among the shell commands, which leave early, have
not been counted.

## What the root did, by its effect (H53)

`test_root_effects` and `test_root_gate_refuted`: each call goes through the real hook before and after, and in between the change
really happens in a synthetic repository with a remote of its own. The command given to the hook is `./tools/unknown`, so nothing is
found by its text. `LookTest` has the look of the round (another clone, the address of the remote, a branch put back, squash,
cherry-pick, rebase, tags, a remote that does not answer, no reference moved) and `ShellTest` the command registered after a call.

**Time.** `ROOT_EFFECTS_COST=40`, `test_root_effects.CostTest`: 1 380 tracked files and 37 worktrees, the library compiled, load 16 to
18 on 12 threads. In ms:

| Call | Processor, median | p95 | Clock, median | p95 |
|---|---|---|---|---|
| After a call of any other session, or of one that only reads, as registered (a shell) | 1.9 | 3.1 | 2.4 | 7.2 |
| After a call of the root that can write, with the look | 64.3 | 74.4 | 68.1 | 87.0 |
| Before a call of the root | 65.4 | 82.4 | 68.9 | 90.1 |
| Starting Python, with nothing in it | 20.2 | 23.8 | 21.4 | 27.6 |

The limit for the others is 5 ms: their processor time is under it, and so is the median of the clock; its p95 is not, with that load.
After a call, a tool that cannot write runs nothing, and before it only the tools that the gate judges. The look at the files stops
at 10 000 tracked files or at 0.1 s. The round asks the remote with a limit of 10 s for each of its two questions.

Not proved: a real session, since the registration only works once it is installed, and a remote that is not a folder.

## Who reads a message of his, and with what doubt

What grants something on his word reads only what is his for certain (`proven_human_input`, `last_proven_human_input`,
`developer_presence.ordered_here`): the message control, the approval of a resume, `work-role`, `helper-switch`, `order-add`, the
order to open work in another project, the order to recover a supervisor (`recovery.run.owner_said`), the alarm
that the inventory keeps quiet for him, the words behind an admitted reason, and his words that let a question in prose pass.

These stay on the reader for which doubt is «it may be him», because what they do with the doubt protects him or keeps his words:

| Caller | What the doubt does |
|---|---|
| `ask_gate.presence`, without `proven` | shows an admitted question where he may be; it grants nothing |
| `ask_gate.ask_gate_backstop` | the same in a session without a supervisor: the reason was judged before |
| `ask_gate` on a plan (`permissionMode`) | takes the plan mode as chosen by him, so his plan card is not denied |
| `recycle.developer_fresh` | does not clear a session in which he may be writing |
| `recycle_hook` | takes the clear as not done, so every control goes on applying |
| `recycle_unseen` | keeps an answer that he may not have seen |
| `questions_wake.answer_since` | takes his answer as given, so he is not asked again |
| `mission_progress._conversation` | takes the work as not answered yet, so a mission is not called finished |
| `handoff_context` | carries his last message to the new session |
| `reports_stop` (two calls) | treats the turn as his, so no report takes its place |
| `recovery.facts` | does not recover a supervisor in which he may be writing |
| `developer` | keeps the message in the list of his requests |
| `human_seen_since` in `watch`, `waits`, `mission_watch`, `closable` | does not write to, cut or close a session in which he may be |

## Present tests whose starting data or expectation changed

One line each, for the refuter; the assertions not named here are as they were.

| Test | Change | Why |
|---|---|---|
| `test_supervisor_waits_gates.GateBase` | its session carries a mission that is set aside | H7: with none, it would add its own line |
| `selftest.py`, configuration of the lock's self-test | `hierarchy: off` | it tests the controls of before |
| `test_hierarchy_findings.FindingsBase` | takes an exported git author out | the machine's one replaced the one of the test |
| `test_project_pause`, `test_resume_approval_callers` | their false reader offers `last_proven_human_input` | the callers grant |
| `test_resume_desk.test_one_question_with_the_total…` | his message carries `origin: human` | the approval grants |
| `test_ask_queue`: eight tests that run `asked` | `admit()` gives the items a reason first | I2: one that no dialog may show is not marked |
| `test_ask_queue.test_an_unreadable_scoped_queue…` | exit 3 and not 0 | I11: a damaged queue is told |
| `test_account_switch.item` | its items had no reason; now they have one (`datum`) | I2: the old ones are refused by `asked`. The account switch queues nothing itself |
| `test_account_switch.test_asked_reader_keeps_the_other_projects…`, `test_questions_selection_survives_a_corrupt_queue…` | the broken queue held bytes that are not UTF-8; now it cannot be opened | I11: with the old data nothing is lost any more, and the readable questions of that project are listed too |
| `test_ask_queue`, classes of the prompt | the items are admitted | I6 |
| `test_question_wrapper.test_a_gate_whose_code_is_broken_denies` | breaks `question_hook.py` | the code that answers moved there |
| `selftest.py`, `verdict` | reads the whole denial from its file | I11: short denials |
| `selftest.py`, end of a turn in prose, without a supervisor | held once | I8 |
| `test_question_queue_order.test_the_rest_passes`, `test_interruptions.test_the_card_names_its_item_in_its_text` | one item, one question | I3 |
| `test_supervisor_archive.test_open_and_not_yet_asked` | its item is admitted | H19 |
| `test_root_gate.LogTest.test_calls_of_somebody_unknown`, `test_hierarchy_hook.SubagentTest.test_its_metadata_cannot_be_read` | all their calls pass and are counted | H39, only the root is stopped |
| `test_root_gate.WhoTest`: `…without_a_mission_is_not_the_root`, `test_a_carrier_does_its_work`, `test_who_runs_each_command_of_mission`; `test_hierarchy_hook.SubagentTest.test_without_a_mission`; `test_root_launch.LaunchTest.test_who` | a subagent with `Mission: none` passes and is counted | H11, H39 |
| `test_root_gate.WhoTest`: `test_it_integrates_only_from_its_worktree`, `test_a_script_that_integrates_is_read_too`, `test_a_carrier_does_not_take_the_place_of_the_root`; `test_hierarchy_hook.SubagentTest.test_a_feature_without_its_steps` | refused in `deny`; in `count` only written down | H11, `count` denies nothing new |
| `test_root_gate_refuted`: `test_it_only_looks_at_a_run_while_somebody_merges`, `test_no_tool_is_denied` | the merge gives a `MAIN` line, without an author; the session brief has its role | H53; the last one was denied before this change |
| `test_root_gate_refuted_again.RootDoesItTest`, four cases of a merge or a tag | with the carrier alive, the fact is in the round and the report with who was there, and nobody is woken | H53, scenario «Somebody else was there» |
| `test_root_gate_refuted_last.NamedTest.test_a_script_that_says_it` | `./tools/do push` is a fact; `make release` and `composer deploy` are added | H53, scenario «The word is not the act» |
| `test_root_gate_refuted_again.OthersTest`, the two of a session | that session has a live process in the synthetic machine | H53: a registered session without a process is not there |
| `test_supervised_roles_e2e`, scenario 1 | the session carries a mission | H4 |
| `SubprojectBase.scope_mission` in `test_supervisor_lock` and `selftest.py` | the scope has a mission | H15 |
| `test_a_scope_is_refused_guard_whatever_its_backlog_says` (was `test_guard_refusal_lists_only_the_own_scope`) | refused always | H1 |
| `test_supervisor_kinds` | the expected failure is a pass | H1 |
| `test_mission_cmd`, texts of the commands still to come, and `test_the_module_alone_runs_nothing` (was `test_run_as_a_module`) | the commands exist; the module refuses | H18, gap R1 |
| `test_question_reopened` | the sessions have a conversation, with no answered dialog | I16: without one nobody knows whether he answered, and the item stays `asked` |
| `test_session_nudge.TestOpenDialog`, `TestScan.test_scan_lists_every_kind…` | the questions of an open dialog are not copied to the queue; its five tests of the copy are one that says so | I2: the copy had no reason, so no dialog could show it |
| `SubprojectBase.scope_mission` in `test_supervisor_lock`, `test_allidle_is_independent_per_lock` | the mission is opened now and not in 2020, and the busy session carries one | H46: the age of a mission is real |
| `test_fallback_pause_sites…` | `evidence.target_state` is declared | it says what a question may offer him; the episode holds the wake itself |
| `test_legacy_project_status_list_and_sessions_keep_their_output_shapes`, `test_legacy_output_is_exact_without_declarations` | `sessions --json` has five fields more | H3: what each session is in the project |
| `test_an_unreadable_scoped_queue_says_only_that_and_never_widens_the_scope` (was `…announces_nothing_and…`) | the damage is told | I11 |
| `test_question_refuted_source` | the only message after a dialog he put off, a command and an image are no answer; a note hides nothing; a recovered yes that he took back elsewhere | I21 |
| `test_question_recovered.SourceTest` (in place of `DoubtTest` and of `test_an_answer_recorded_by_hand_stays_as_it_was_written`) | an answer has a source: a dialog, or a message named by its id | I21 |
| Every test that recorded an answer with a text (`test_ask_queue`, `test_question_*`, `test_supervisor_lock`, `test_account_switch`, `test_usage_watch`, `test_decisions_page`) | he types it in a conversation first (`he_answers`), and the assertions stay | I21 |
| `test_question_refuted_doubt`: the slow session, the line cut and the long conversation | «Publish it» stays and is applied, where it expected that nothing was; the two others confirm with `--read-up-to` what he typed after the dialog | I21 |
| `test_question_refuted_signing.ApartTest` | the root is told once that nobody read what he typed after his answer, where it was told of a text that contradicts it | I21 |
| `test_interruptions.test_a_signature_falls_when_what_it_covers_changes`, `test_handoff_guard.test_a_dialog_whose_item_is_admitted_passes_at_once` | an `authorization` needs a signature too | I19 |
| `test_question_refuted`: three cases that open an `authorization`, a rule or a batch written by hand | they sign the item first | I19 |
| `test_question_refuted_again`: five steps, and the event of its `reword` | the changes agreed with who wrote it; the hook sees the call | I18, I19 |
| `test_question_signing.test_two_agents_at_once_are_nobody` | both write the same words | I19: a signature is tied to its text |
| `test_session_recycling_detector`, `add` of `test_supervisor_lock`, self-test | the item is signed | I19 |
| `test_question_refuted_answers` («No, para»), `test_question_refuted_signing.HisAnswerTest.test_an_older_answer…` («No, do not publish it»), `test_question_recovered…test_a_piece_of_what_he_typed_that_says_the_contrary_is_not_his` | the stored answer is his whole message, named by its id; the third is gone with the extracts | I21: an extract can say the contrary of the message |
| `test_hierarchy_stop.StopBase.parked_work`, `test_supervisor_waits_gates.GateBase` | the parked mission has the record that `mission park` writes | without it the mission is parked past its time, and the end of the turn is held for that |
| `test_hierarchy_findings`: two cases of commits without a mission; `test_hierarchy_stop.test_commits_are_held_once…` | taken out; `test_root_effects.LookTest` and `OneLineTest` have them now | H7, H53: one line for each move, of the gate |
| `test_hierarchy_stop.test_three_ignored_rounds…` | reads the first two arguments of the notice | the notice center takes a third, its key |
| `test_account_switch_end_to_end`, `test_sonnet_handoff`, `test_asleep_by_order` | his message is proved as his | the approval grants |
| `test_interruptions` and `test_question_gate`, the set of cases | the item of each case has the options of its dialog | I19 |
| `test_decisions_page.test_admitted_questions_that_are_not_due_are_there_with_their_default` | says the kind of its default; the page shows who signed | I20, I19 |
| `test_recovery_wiring`, its stand-in for `notify` | takes the key and the fields of the notice | the notice center of main |
| `test_ask_gate_dialog_presence`, its reader of denials | reads the whole denial from its file | I11: short denials |
| `test_question_gate.KindsTest.test_presence_decides_only_the_place` | the dialog carries the text of its item | I18 |
| `test_mission_cmd`: the three items `q-1` | they are signed | I19: a mission waits only behind a question that will be shown |
| `test_mission_cmd.RejectedTest` | one minute for the whole test | it failed when the minute changed |

## Not proved by any test

- That a doubt is real, that the sources were read well, or that a datum is nowhere. I3 checks the trace; 8.7 measures it.
- How many needless questions get through without a second reader. Nobody has measured it.
- That a brief is good or that a mission was worth opening: the root judges it.
- That a command of the root with an unusual name is a deployment: the built-in list and the one of the project are lists.
- That an agent obeys the text in a real project: three trials with invented ones, then 8.6 and 8.7.
- That the app archives the supervisor of another scope, or a session in another permission mode, without a card (0.3).
- That a signature means that somebody judged: two agents can sign for each other (GAPS Q1). The final batch says who signed.
- That nobody writes the record of signers by hand: it is a file of the same user (GAPS Q5).
