# Design notes — account-switch-wakes

## A wake can be sent twice before the app shows its first one

The app takes a message and shows it in the transcript of the session later, and sometimes never. Until it shows, the gate
cannot tell a lost send from a slow one. So it refuses the same notice for `ANSWER_WAIT` (ten minutes) and then lets the
same text through again with the same pass (`test_25` of the controls). If the first one shows up after that, the session
reads the same notice twice. That is accepted: a second identical notice costs one turn and uses no second pass, while
never repeating it leaves a supervisor asleep. Once the notice is in the transcript, another send is refused.
