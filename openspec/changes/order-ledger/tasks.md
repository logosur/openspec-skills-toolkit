# Tasks — order-ledger

> **State on 2026-12-30: NOT READY.** The first code (tasks 1 to 5) was refuted by two agents and rejected by a judge. The
> specification was amended for it (`GAPS.md`, «Eighth review» to «Twelfth review»), and nothing of tasks 8 to 18 begins
> before an independent review
> of that text. A task without its evidence is not ticked: 2e, 2f, 2g and 3b were, and are not now. Nothing is installed.
> The rest waits for other changes or their owners (3d, 4b to 4f) or for an installation (6, 7).

- [x] 1 Red tests: what is an order, typed, spoken and in the middle of a turn; clauses; claims; limits (OL1 to OL3, OL8)
- [x] 2 Red tests: pending checks, late, silence, announcement (OL4 to OL7)
- [x] 2c Red tests: left halfway, closed as a question, work from before (OL12, OL13)
- [x] 2b Red tests: repeated, replaced, contradicted; one project first (OL9 to OL11)
- [x] 2d Red tests: dialog, image, copy of a conversation, filling that stops, two orders and one claim, reach (OL1, OL3, OL14)
- [ ] 2e Red tests: the cut, what is left out, context that asks, dictated, made by the author (OL2); `results` (OL3); an
  image, two supervisors, two writers, an answer nobody reviews (OL1); a module that declares nothing (OL11)
- [ ] 2f Red tests: the fixture of planted sequences with its expected orders, before anything else of this row; the place, what
  moves it and what cannot (OL15, OL16); talk of a call, with the shape of F4 (OL17); before answering and closing (OL18); the
  line (OL19); the sentence that must not be there (OL20). The first one says whether the host takes text in the middle of a
  turn (D22): not observed yet
- [ ] 2g Red tests: signals in every wait that hold nothing (OL5, OL7, OL12); division and withdrawal (OL2); record of the
  installation (OL6); states of a control and a refusal that nobody declared (OL11); standing orders of any age (OL14)
- [x] 3 Library, format and command
- [ ] 3b (its reader and `orders place` go away with 10f to 10k) The place: brief of the reader with the rules of D17,
  `orders place`, `orders line`, `orders answering`, `orders.may_begin`, and `orders_gate`, that also acts for the owner of a
  lock (D22)
- [x] 3c `refusal(control, text)` and its exits, the names of what `work_gate` and `child_skills` refuse today, the list of
  files not changed yet, the file of declared names, the search by form, the installer (D16)
- [ ] 3d With `steps-whoever-launches` and `feature-or-fix-by-vote`: `request` in the record of a piece, written by the vote
  and by the brief (D19). Failing tests: `place::Hold::test_the_vote_names_the_request`,
  `place::Hold::test_the_brief_names_the_request`, `base::LeftHalfway::test_a_vote_is_a_fact_of_work` (12.1). The owner of a
  lock can name its request by hand today (`role --request` with no role, that does not ask who holds the lock):
  `place::Hold::test_the_owner_of_a_lock_names_its_request` keeps it so. What waits for `steps-whoever-launches` (SW2) is
  that its record says it by itself
- [x] 4 Who fills it (D11), release, record of an installation under observation in `lint` (D5), `rollout.acts` (D14), the
  installer (D16)
- [ ] 4b With `supervision-inventory`, in its second delivery and not before: the same fields, `raised_by`, `replaced` as a
  closed row. This change does not wait for it
- [ ] 4c With `quiet-automatic-turns`: its reader against the same file. OL3 is not ticked before.
  Failing test, there: a text that tells an open request as finished is counted (3.1). Until then `missing` has `claims`
- [ ] 4d Asked of the owners of those files. In `watch.py`: `machine_events` asks `orders.events(project)` in every wait, and
  `ORDER_LATE` is in `GUARD_EVENTS` and in the table of signals. Failing tests, each with a real `wait`:
  `signals::Wait::test_nobody_took_it` (1.5), `test_the_deadline_passes` (5.1), `test_late_while_the_supervisor_works` (5.2),
  `test_a_guard_with_nothing_else_to_do` (5.5), `test_the_acceptor_does_not_answer` (7.1), `test_nobody_reads_it` (15.11),
  `test_he_has_it_and_its_check_is_late` (18.17). OL5, OL7 and OL12 are not ticked before. In `hook.py`: the end of the turn
  of the owner of a lock calls `orders_gate`. Failing test, with the real hook:
  `exits::TurnEnd::test_the_owner_of_a_lock_is_asked` (18.2). OL18 and OL19 are not ticked before
- [ ] 4e Owner: who keeps the private configuration. The sentence of D26 in the skill and in the global rule that speak of what
  goes first. The reference that supervised sessions load is of this repository: task 16c. OL20 is not ticked before
- [ ] 4f In `feature-or-fix-by-vote`: the brief of the voters takes its list from `orders list --for-vote` (D25), and a
  replacement gives the two stretches (OL10). OL14 is not ticked before, and until then `missing` has `voters`
- [ ] 4g With `independent-acceptance`: it calls the interface of the verdict (D10), and OL4 is not ticked before. Failing
  tests, there: archiving a change with a check pending is refused (4.1); the brief of the acceptor asks if a text says the
  old sentence in other words (20.2); an order reaches `accepted` through the command, with an agent that is proven. Its IA1
  asks that the first message be the brief: there it has to say the line, and the digest of the file (D28)
- [ ] 4h **For whoever integrates the second of the two branches, this one or `message-triage`** (D40; OL34). Not before, and
  no branch edits the other. The ledger does not lack anything without it, so it is not in `missing`. (1)
  `supervisor/reading.py` is the only place that calls a model for a message: if this change is second, the call of
  `message_triage/judge.py` (`call`, `ask`, `refusal`, `slot`, `start`, `run`) goes there; if it is first, that file calls it
  and loses its own. (2) The triage leaves its questions in `reading-questions/`, with what turns them on, and takes the
  stretches from the ledger. (3) Its hooks start or join the reading and do not wait for it: MT1, MT10 and MT11 (`wait_s`,
  `total_s`) and its D2 change there, with its own review. While it is not in, what it holds is what a program can tell. (4)
  Its limits of MT20 are those of D12, one count. (5) Its messages are tied as D40 says, in one function. (6) Its bar (MT19)
  and 18e are measured again with the form that has both. (7) Its removal leaves the form of the ledger alone (MT17). Failing
  tests, in the second one: `reading::Shared::test_one_call_with_both`, `test_only_one_module_calls_a_model_for_a_message`,
  `test_taken_out_leaves_the_same_form`, `test_its_hooks_do_not_wait`, `test_one_count_for_the_two`
- [x] 5 Contract, module, behaviour registry; reference of the supervision
- [ ] 6 [prod-verify] Owner: the supervisor of this project. One review by an outside agent of the orders delivered before the
  installation (OL13)
- [ ] 7 [prod-verify] An order on a call, without a commit, open and then accepted in a real session

## The amendment: tests first, one group after another

Each task is its failing tests, seen failing, and then the least code that passes them. `base` is `test_order_ledger`,
`place` is `test_order_ledger_place`, `signals` and `controls` are the other two, and `store`, `proof` and `exits` are new
modules `test_order_ledger_<name>`, all in `scripts/toolkit/tests/pieces/`. The numbers in brackets are the findings of
`GAPS.md`.

**8 The files** (D30, D31; OL22, OL27). First, because the rest writes on them.

- [ ] 8a `store::Two::test_killed_after_the_private_file`, `test_killed_after_the_public_file`,
  `test_older_public_is_written_again`: one truth, `generation`, private first, `.previous` (R1.4)
- [ ] 8b `store::Text::test_half_a_character_is_kept`, `test_the_rest_of_the_batch_keeps_its_words` (R1.5)
- [ ] 8c `store::Damaged::test_words_cut_in_half`, `test_public_of_one_byte`, `test_damaged_file_is_kept_aside`,
  `test_never_shown_as_an_image`, `test_nothing_left_but_the_transcripts`, `test_repair_says_what_was_lost` (R1.4, R2.2)
- [ ] 8d `store::Unread::test_folder_that_cannot_be_listed`, `test_transcript_deleted_of_a_live_session`,
  `test_transcript_read_to_its_end_of_a_dead_one`, `test_state_folder_read_only`: claim «unknown», closing and release
  refused, work not refused (R1.9, R1.10)
- [ ] 8e `store::Lines::test_message_after_half_a_line`, `test_last_line_without_its_end`,
  `test_an_old_cut_line_spoils_only_its_time` (R1.7)
- [ ] 8f `store::Hands::test_a_file_tool_on_the_ledger`, `test_a_shell_that_deletes_it`,
  `test_the_names_file_and_the_configuration`, `test_the_installer_is_not_refused` (R2.2, R2.3)

**9 What a message is** (D2, D13; OL1)

- [ ] 9a `base::Copies::test_same_text_same_second_two_sessions`, `test_two_names_that_differ_in_a_sign`,
  `test_a_fork_is_one_order` (R1.8)
- [ ] 9b `base::Marks::test_he_writes_the_mark`, `test_he_begins_with_the_mark`, `test_a_whole_block_of_the_host_is_left_out`
  (R1.6)
- [ ] 9c `base::Clock::test_the_order_is_that_of_the_transcript`, `test_later_words_with_an_earlier_hour` (R1.13)
- [ ] 9d `base::WhatIsAnOrder::test_thanks_and_close_join_the_one_before`, `test_a_phrase_with_something_else_is_an_order`
  (R2.9)

**10 Who speaks for a request** (D28, D29; OL26)

- [ ] 10a `proof::Token::test_a_name_is_refused_by_every_function`, `test_a_token_serves_once`,
  `test_the_line_and_the_file_of_30000_characters`, `test_a_file_that_changed` (R1.3, R2.4, G-73)
- [ ] 10b `proof::Launch::test_a_transcript_that_nobody_launched`, `test_launched_with_another_line`,
  `test_somebody_wrote_to_it`, `test_a_fork`, `test_a_kind_that_the_session_defined`, `test_a_model_that_is_not_in_the_list`
  (R2.4, G-74)
- [ ] 10c `reading::Door::test_no_command_nor_function_takes_an_answer`, `test_a_transcript_made_by_hand_places_nothing`,
  `test_a_cut_that_a_session_gives` (2.5) (R1.12, R2.4)
- [ ] 10d `proof::Workers::test_asked_by_two_sessions`, `test_only_named_the_request`, `test_wrote_with_the_shell`,
   `test_lost_list_counts_everybody_since`, `test_a_fresh_agent_can` (R1.3)
- [ ] 10e `proof::Kept::test_a_transcript_changed_afterwards_is_said`

**10, second half: readings made by the program** (D36, D38 to D40; OL29, OL30, OL32 to OL34). Before 11 and 12, that use
them. The call is a fake binary in the tests, planted where the installer writes the path; the module is `reading`,
`test_order_ledger_reading`, and what it proves is in `supervisor/reading.py`, that names neither the ledger nor any other
caller.

- [ ] 10f `reading::Call::test_made_when_the_message_arrives`, `test_the_advisor_is_off`,
  `test_the_installed_binary_with_a_clean_environment`, `test_no_tool_and_fixed_instructions`, `test_model_from_the_list`
  (G-74)
- [ ] 10g `reading::Brief::test_no_reason_nor_choice_of_the_session`, `test_every_text_he_got`,
  `test_200_open_and_30000_characters`, `test_what_does_not_fit_goes_in_another_call` (G-73, G-74)
- [ ] 10h `reading::Answer::test_only_what_it_moves`, `test_a_quotation_that_is_not_his`,
  `test_a_text_that_speaks_to_the_reader`, `test_refused_twice_is_not_read`, `test_two_calls_of_one_brief_are_one_answer`
- [ ] 10i `reading::Fails::test_no_network`, `test_the_plan_is_held`, `test_orders_read_makes_it_again`,
  `test_orders_read_in_a_loop_makes_one`
- [ ] 10j `reading::Cost::test_a_question_costs_two_calls_with_two_messages`, `test_a_phrase_costs_none`,
  `test_no_text_given_costs_none`, `test_the_listing_adds_them`
- [ ] 10k `reading::Dialog::test_his_choice_in_the_text_of_the_program`, `test_other_words_change_nothing`,
  `test_dismissed_changes_nothing`
- [ ] 10l `reading::Apart::test_every_hook_ends_in_its_time_with_a_call_of_a_minute` (message, tool, end of the turn,
  archive), `test_a_hold_a_stop_and_a_closing_still_refuse`, `test_a_call_that_hangs_is_ended_with_its_children`,
  `test_a_reading_whose_process_died`, `test_the_ledger_locked_and_a_long_transcript`, `test_the_installed_limits` (reads the
  entries of `hooks.supervision.json`), `test_past_the_hour`, `test_those_that_wait_go_in_one_call` (G-80). First of all, one
  look in the application, with a throwaway hook and invented text, written down with its date: the hook runs for a typed
  message, and the process it starts lives after it and can make the call (F9). If it does not live, the design comes back to
  review before any code of 10l
- [ ] 10m `reading::Front::test_every_call_fails_and_his_newer_order_passes_the_hold`, `test_the_older_one_is_still_held`,
  `test_after_a_stop_and_not_read_it_waits`, `test_after_a_stop_and_under_way`, `test_read_at_last_goes_to_its_place`,
  `test_named_for_another_work_is_counted`, `test_older_than_the_hold`, `test_talk_that_was_not_delivered`,
  `test_three_and_the_newest_first`, `test_no_row_moves` (G-81)
- [ ] 10n `reading::Whose::test_a_notice_changes_nothing`, `test_in_the_middle_of_a_turn_with_the_identifier_of_another`,
  `test_a_command_of_a_skill_has_another_text`, `test_no_record_is_thrown_away`, `test_the_hook_did_not_run`;
  `reading::Form::test_alone_when_there_is_no_other_piece`, `test_the_same_sign_by_sign_when_it_is_off_or_gone`,
  `test_both_sets_in_one_call`, `test_a_wrong_part_does_not_spoil_the_other`, `test_three_quarters_of_the_limit`,
  `test_no_file_of_the_call_names_a_caller`. The other piece is a false one, planted in the folder of the questions (OL34)


**11 Nobody ends a request alone** (D27; OL21). It needs 10.

- [ ] 11a `proof::Alone::test_answered_changes_nothing`, `test_take_back_changes_nothing`, `test_a_result_without_a_text`,
  `test_answering_alone_does_not_lift_a_hold_nor_a_closing` (R1.1, R1.2, R2.1, R2.5)
- [ ] 11b `proof::Pair::test_two_readings_close_a_question`, `test_the_second_is_not_told_what_the_first_said`,
  `test_work_marked_as_a_question` (G-75), `test_a_request_to_do_something_is_never_answered`, `test_the_second_says_no`
  (1.4, 1.8, R2.10)
- [ ] 11c `proof::Pair::test_a_withdrawal_needs_the_reading_of_that_message`, `test_an_option_that_he_did_not_choose`,
  `test_context_by_one_reading_is_still_open` (R1.2, R1.12)
- [ ] 11d `proof::Pending::test_the_closing_makes_one_call_for_all`, `test_one_reading_is_enough_to_close_the_session` (R2.10)

**12 The place** (D32; OL15, OL28)

- [ ] 12a `place::First::test_the_newest_first_is_on_top`, `test_left_last_is_refused`,
  `test_nothing_passes_it_without_its_rule`, `test_a_complaint_goes_below_it`, `test_what_the_first_one_needs`,
  `test_a_word_alone_is_refused` (R1.11)
- [ ] 12b `place::Place::test_a_phrase_of_an_earlier_message_is_refused`, `test_a_move_that_nobody_explains`,
  `test_a_second_answer_is_refused` (OL16, R1.h)

- [ ] 12c `place::Hold::test_what_he_puts_above_passes_it`, `test_below_is_still_held`, `test_leaving_it_for_later_ends_it`,
  `test_a_remark_does_not_end_it` (G-78)

**13 Ways out** (D22, D33; OL16, OL23)

- [ ] 13a `exits::Stop::test_a_phrase_stops_with_no_reading`, `test_only_as_a_sentence_that_orders_it`,
  `test_for_everything_stops_nothing`, `test_what_the_configuration_adds_has_the_same_form` (G-83),
  `test_no_failed_reading_lifts_it` (failed, hour used, places taken, process ended; change, push, deployment, discard),
  `test_its_own_reading_does_not_lift_a_sentence`, `test_a_whole_message_stops_at_once` (each one of `stop_messages`, with
  capitals, accents, signs and spaces), `test_a_whole_message_stands_when_its_reading_fails`,
  `test_the_answer_to_a_question_is_lifted_by_its_reading` (G-84), `test_a_go_on_that_is_not_in_his_message` (G-82),
  `test_a_word_to_go_on`, `test_other_short_words_are_read`, `test_a_notice_does_not_lift_it`, `test_nothing_else_open`
  (R2.6)
- [ ] 13b `exits::Stop::test_push_and_deploy`, `test_throwing_work_away`, `test_commit_that_ends_a_merge`,
  `test_a_piece_half_made` (R2.h, R2.h1, 16.11)
- [ ] 13c `exits::Piece::test_its_request_is_accepted`, `test_told_once_and_goes_ahead`, `test_a_hold_still_refuses` (R2.7)
- [ ] 13d `exits::Close::test_his_command`, `test_his_words`, `test_thanks`, `test_other_words_by_their_reading`,
  `test_under_way_waits_with_the_command_in_that_turn`, `test_not_read_and_obeyed`, `test_the_text_he_got_is_not_read`, each
  with the configuration as it is installed (R2.9, G-79)
- [ ] 13e `exits::Close::test_leave_keeps_them_open_and_raised`, `test_leave_when_nothing_can_be_written`,
  `test_no_reading_can_be_made`, `test_another_session_takes_it` (R2.10)
- [ ] 13f `exits::Close::test_folder_gone`, `test_other_repository`, `test_delete`, `test_clear_moves_the_requests` (R2.8)
- [ ] 13g `exits::Every::test_each_refusal_ends_as_its_text_says`, `test_an_error_of_the_gate_refuses_only_a_closing`

**14 The list again, and questions** (D11, D35; OL18, OL25)

- [ ] 14a `exits::Again::test_after_a_compaction`, `test_in_the_middle_of_a_turn`, `test_after_a_restart` (A.1),
  `test_five_answered_and_the_sixth_is_shown`, `test_the_one_that_holds_is_always_shown` (G-77)
- [ ] 14b `exits::Asked::test_a_question_in_the_queue`, `test_a_refused_dialog`, `test_open_and_dismissed`,
  `test_answered_waits_no_more`, `test_a_dialog_about_another_thing`, `test_his_words_in_the_dialog` (G-76),
  `test_the_text_of_the_turn_is_given_back_once` (A.2)

**15 Controls and installation** (D5, D14, D16; OL6, OL11)

- [ ] 15a `controls::Refusals::test_an_empty_names_file_does_not_turn_off_the_old_ones`, `test_a_shorter_one` (R2.3)
- [ ] 15b `controls::SearchByForm::test_a_constant`, `test_an_exit_with_a_name`, `test_two_spaces` (R2.11)
- [ ] 15c `controls::Installing::test_a_new_reason_under_an_old_name` (11.6), `test_it_says_what_acts_everywhere` (11.2),
  `test_no_list_is_said` (11.5)
- [ ] 15d `signals::Observation::test_empty_proving_and_no_project_is_refused`, `test_the_project_that_proves_gets_it` (A.3),
  `test_two_in_a_row` (6.6), `test_back_to_what_was_proven` (6.7)

- [ ] 15e `controls::Words::test_each_list_with_the_configuration_installed`, `test_an_empty_list_takes_nothing_away`,
  `test_the_two_languages`, `test_the_file_is_not_there` (G-79)

**16 What it says today** (D26, D34; OL20, OL24)

- [ ] 16a `signals::Missing::test_nobody_can_accept`, `test_the_release_goes_ahead_and_names_it`,
  `test_nothing_raises_what_is_late`, `test_each_task_that_waits_has_its_word`, `test_the_part_arrives`,
  `test_no_control_is_proven_without_an_acceptor`
- [ ] 16b `controls::OldSentence::test_an_empty_list_is_not_looked_at`, `test_the_forms_that_ship_find_it` (20.1)
- [ ] 16c `controls::OldSentence::test_the_reference_has_the_new_sentence` (20.3),
  `signals::Missing::test_the_reference_claims_no_more`

**17 What was right in the text and is not in the code**

- [ ] 17a Scope: `base::WhatIsAnOrder::test_two_supervisors_through_the_command` (1.9),
  `signals::Checks::test_nobody_waits_and_he_writes` (5.7)
- [ ] 17b The interface of the verdict: `base::Repeated::test_a_verdict_says_which_order_repeats` (9.2),
  `test_given_again_needs_two_critics` (OL9), `base::Replaced::test_the_old_rule_still_in_force_is_refused` (10.1),
  `test_only_a_part_changes` (10.2), `base::BeforeAndEverywhere::test_said_again_in_another_project` (14.2),
  `test_a_reach_that_nobody_gave` (OL14)
- [ ] 17c From before: `base::BeforeAndEverywhere::test_the_review_has_an_owner_and_an_end` (13.1),
  `test_said_to_be_from_before` (13.2)
- [ ] 17d The piece: `place::Hold::test_a_piece_without_a_name_is_counted` (15.6), `place::Order::test_something_urgent` (16.12)
- [ ] 17e The line: `place::Line::test_what_moved_and_what_is_next` (19.1), `test_the_reading_taken_is_said` (15.12, 19.4),
  `test_not_told_is_asked_at_the_end` (19.5)
- [ ] 17f The talk: `place::Talk::test_leave_that_is_told_to_him` (17.6), `test_an_unknown_record_is_said` (17.7)
- [ ] 17g The listing: `place::Listing::test_who_has_it` (18.3), `test_passed_over_is_counted` (18.4),
  `test_a_false_question_is_counted` (18.10), `test_since_when_it_stopped` (18.14), `test_the_result_can_be_read` (18.18)

**18 What no test could make fail**

- [ ] 18a `base::Clauses::test_a_part_voted_by_itself` (2.7), `base::LeftHalfway::test_work_of_another_order_in_the_checkout`
  (12.3)
- [ ] 18b `place::Place::test_three_things_in_one_message` (15.5), `place::Order::test_one_part_of_three` (16.5)
- [ ] 18c `place::Answering::test_three_results_while_he_is_away` (18.5), `test_the_first_waits_for_somebody` (18.9),
  `test_the_new_one_done_and_the_first_not_forced` (18.12), `test_he_had_it_and_it_was_not_met` (18.15),
  `place::Line::test_moved_twice` (19.3)
- [ ] 18d The evidence of 2e (`base::WhatIsAnOrder::test_a_proposal_that_is_not_read_is_late`; two supervisors is 17a), of
  2f (one real message in the middle of a turn, read in the transcript with its date), of 2g (the tests of 4d) and of 3b
  (that of 4d in `hook.py`). Each of those four is ticked with its evidence, not before
- [ ] 18e The real model reads the planted sequences and thirty synthetic messages more, once, and once more with the
  questions of the triage if that piece is there; the share of right places, marks and withdrawals goes to `VERIFY.md`. With
  a wrong withdrawal that two readings confirm, or less than nine of ten right, the next model of the list is tried before
  any installation
- [ ] 18f Two outside agents attack the new code, with the probes of the first two and their own; then a judge that is
  neither, against this text
