# GAPS: account-switch-wakes

Cases that are known and left as they are, with what happens in each.

| ID | Case | What happens | Why it stays |
|----|------|--------------|--------------|
| G-01 | An answer that the old process wrote in the same second as the switch, or moments after it was noticed | It counts as a turn on the new account, so the session is settled and is sent nothing | The date is all there is to tell a last line of the old account from a first one of the new: a margin would send a notice to sessions that came back at once |
| G-02 | A work session cut by the usage limit more than six hours before the switch, whose record or conversation could not be read when the switch was noticed | No later pass finds it | The passes only open the records written in the six hours before the switch; opening all of them costs seconds in each pass. One that could be read then is listed as always |
| G-03 | A questions session with nothing unanswered that was cut in the middle of a command | It is not listed | It is brought back by what it owes (`owed_questions`), and it owes nothing |
| G-04 | A conversation that cannot be read at all, for the whole life of the switch | Two notices leave for it although the first may have been answered | No answer can be seen, and in doubt a session is not given up with the first one |
| G-05 | A command that runs for more than fifteen minutes in a process born after the switch, with no answer written yet on the new account | It is sent one notice while it works | The limit on doubt. An answer of any kind, also the call of a tool, settles the session, so the case needs a turn that has written none |
