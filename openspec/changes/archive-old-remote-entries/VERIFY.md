# VERIFY — archive-old-remote-entries

State on 2027-01-01: implemented and reviewed on the branch; the machine is pending.

| Req | Proof | State |
|-----|-------|-------|
| RE1 older entry of a connected session | `VerdictTest.test_an_older_entry_of_a_connected_session`, twelve cases; `RunTest.test_a_suffix_put_in_this_run_counts_from_the_next_one` | passes |
| RE2 entry of an archived session | `VerdictTest.test_the_entry_of_an_archived_session`; `OwnersTest` over made account folders | passes |
| RE3 a day disconnected | `VerdictTest.test_the_day_…`, `…_since_when_…`; `RunTest.test_connected_in_between_…`, `…_a_list_that_fails_or_of_another_account_…` | passes |
| RE4 what is not proven stays | the reasons in both tables; `RunTest.test_without_fix_it_says_what_it_would_do_and_sends_nothing` | passes |
| RE5 what is true now, once | `RunTest.test_it_looks_at_the_service_again_…`, `…_a_clock_that_was_ahead_…`, `…_two_runs_at_once_…`, `…_one_he_brings_back_…` | passes |
| RE6 refusals | `RunTest.test_two_entries_and_a_service_that_refuses_the_first`, `…_a_network_failure_…`, `…_after_three_refusals_…` | passes |
| RE7 cheap, and off | `RunTest.test_one_that_stays_is_looked_up_once_a_day_…`, `…_refuses_is_not_looked_up_every_time`, `…_off_and_the_runs_that_never_archive`, `…_cannot_be_written_…` | passes |
| RE8 a permanent access | `VerdictTest.test_a_permanent_access_…`; `RunTest.test_a_permanent_access_…`, through `titles --fix` and the watchdog | passes |
| On the machine | the counts before and after; the session of the first one still open; one opened again (tasks 3.2 and 3.3) | pending: each entry needs its day seen |

All the tests are in `test_remote_entries.py`: 29, in 22 s. Sixteen rules broken on purpose, one at a time: each one turned a test red.

Against the real list, read only, 2027-01-01 12:00: 80 entries, 43 disconnected. With a day seen it would archive 33 (21 older ones of open sessions and 12 of archived ones) and
leave 10 with their reason: 6 that no session of the machine has, and 4 whose open session is not connected through a newer one. The count made by hand before says the same.
None is a day old by the creation of the newer one today: all of those were created in the last day.

Full suite in the cloud on the joined version: 7991 tests, 0 failures, 0 errors, 4 expected failures. Somebody who did not write it ran cases against the version before: a permanent
access that a record named was archived, and a folder that cannot be listed was passed over (`GAPS.md`, G18 and G19). Their own cases, repeated on the corrected code, pass.

Installed 2027-01-01 13:06, and read again with the installed version's rule, nothing sent: 33 would go and 10 stay, the 4 permanent accesses among these. The 33 were looked at one by one by
another way (the list of the service and every record, read without this module): 21 have a newer connected entry of the same open session, 12 are of sessions archived in every copy.
No entry had its day seen yet, so nothing was archived that day.
