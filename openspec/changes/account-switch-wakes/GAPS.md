# GAPS: account-switch-wakes

Cases that are known and left as they are, with what happens in each.

| ID | Case | What happens | Why it stays |
|----|------|--------------|--------------|
| G-01 | An answer dated within five seconds after the switch in a session that came back at once by itself, without a prompt | It is sent one notice until it answers again | Those seconds are of the process that was stopped; a prompt, or any later answer, settles the session |
| G-02 | A work session cut by the usage limit more than six hours before the switch, whose record or conversation could not be read when the switch was noticed | No later pass finds it | The passes only open the records written in the six hours before the switch; opening all of them costs seconds in each pass. One that could be read then is listed as always |
| G-03 | A questions session with nothing unanswered that was cut in the middle of a command | It is not listed | It is brought back by what it owes (`owed_questions`), and it owes nothing |
| G-04 | A conversation that cannot be read at all, for the whole life of the switch | Two notices leave for it although the first may have been answered | No answer can be seen, and in doubt a session is not given up with the first one |
| G-05 | A command that runs for more than fifteen minutes in a process born after the switch, with no answer written yet on the new account | It is sent one notice while it works | The limit on doubt. An answer of any kind, also the call of a tool, settles the session, so the case needs a turn that has written none |
| G-06 | A command or a subagent that had run for more than fifteen minutes at the switch, when the app's log cannot be read or changes its words | It is not sent its notice: the audit names it and so does `CUT <id> switch` to its supervisor | Only the app's log says that its process was alive then |
| G-07 | A session stopped before the switch in a project without a supervisor | Only the audit names it, and the owner gets no notice | The switch did not stop it, and there may be many after a day of work |
| G-08 | The owner interrupts a turn in the same ten seconds in which the app closes it for the switch | It is sent its notice | The process writes the same words for both |
