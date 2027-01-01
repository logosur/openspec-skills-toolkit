# Gaps of supervision-hierarchy

What the gate of the root (group 5 of `tasks.md`) left open, and how each one ended. Nothing here stops the mode `count`;
everything has to be closed or declared before `deny` (8.4).

| Gap | What happened | End |
|---|---|---|
| R1 | `python3 -m supervisor.mission_cmd` ran a mission command that the gate did not see | closed by refusing: the module alone runs nothing and names `supervisor-lock mission` (`test_the_module_alone_runs_nothing`) |
| R2 | `supervisor-lock integrate` in a script that a subagent runs from another folder | closed by reading the shell files a call runs, for `integrate` and for `mission` (`test_a_script_that_integrates_is_read_too`) |
| R3 | `npm run deploy:smoke` denied as a deploy | closed by counting the targets that only look at one: `smoke`, `check`, `verify`, `status`, `dry-run`, `log`, `plan`, `diff` (`test_a_command_that_looks_at_a_deploy`) |
| R4 | A script of the root that writes its pid in an ignored folder of the checkout is denied as a write | declared: the project names that folder in `root_write_dirs`; 8.5 does it with what the count shows, before `deny` |
| R5 | (Since H53 what they change is found when they end, or in the round) Inline programs, scripts in other languages, commits, light tests and what Workflow launches | declared: they are not a certain case, so they are only counted in every mode; `root-gate --report` shows them, and an inline program that runs a mission command of the library is among them |
| R6 | An answer of his in a dialog was not his order (H51) | closed by counting it, when the question or the answer names the project; the question and what he did not choose are not his words (`test_he_ordered_it_in_a_dialog`) |
| R7 | Any word of four letters or more of the name of a project counts as naming it (H51) | declared: he says «arregla la app de facturas», not the name of the folder; the quote still has to be his, letter by letter, so the risk is a true order of his taken for a neighbour project |
| R8 | Editing the state files of the supervisor by hand, or the log of the gate | declared: whoever does it is not mistaken, and no control of this kind holds it |
| R9 | A hard link, or an edit in the worktree of a mission, changes a file where the look does not go (H53) | declared: what it leads to is matched when it reaches the main branch |
| R10 | `rsync`, `scp` or `docker compose up` on a server that the project did not declare in `deploy_commands` | declared: counted as `copy` or `stack`; the project declares its command |
| R11 | A commit without a mission that a carrier brought into its own branch before the look; a rebase that changed the author or the date; a squash of a file that the main branch had changed too, or whose branch was deleted between two looks (H53) | declared: the first is taken as explained, and the others come as a `MAIN` line although they have a mission; it accuses nobody |
| R12 | A merge made by the owner by hand, or with the button of the server (H53) | declared: nothing tells it from another one, so without a mission it is a `MAIN` line once, and the root says whose it is; the work of a mission is not said again |
| R13 | Somebody born by a route that the gate does not see: a program that launches an agent, a tool of a browser | declared: a session without a mission still comes as `NOMISSION session`; a reserve run, only by the commits that it leaves |
| R14 | The root merges by a route that the gate does not read while a carrier, a subagent or another session of the project is alive (H53) | declared: it is a fact of the round and the report, with who was there, and it accuses nobody. A session that is only open counts as there: to be measured in real use |
| R15 | A subagent without a mission that writes nothing for 15 minutes is not taken as somebody there (H53) | declared: the text to the root asks who did it when it was not that call |
| R16 | More than 16 calls of the root open at once, or a call that never ended (H53) | declared: only the 16 newest marks are kept, because the shell after each call goes over them, and with an answer of 300 KB they still cost some 30 ms; the round still looks at what reached the main branch |
| R17 | A task counts by how its name begins: `npm run push-notifications` or `make tag-images` counts as a push or a tag (H53) | declared: it counts against the root only when an integration by somebody else happens during that same call |

## The proof of a mission (group 2)

Declared limits, with no code.

| Gap | What is not seen | Why it stays |
|---|---|---|
| M1 | The counter of waits is a field of the record, which a hand can put back to zero | the most an order of his may wait still bounds it, and only the root gives more |
| M2 | Work thrown away before anybody looked, with the branch deleted and made again | git keeps nothing of it; the watcher looks every round |
| M3 | A branch moved forward to commits that the main branch gained after `open` counts them as its own, and a revert of one reads as a revert of the work | nothing on disk says whose they were |
| M4 | A signature stays when the branch changes after it | `reject` and `reopen` take it off |
| M5 | A feature opened with a finish without `integration` or `commit` is not held to work outside `openspec/changes` | its finish is printed at `open` and the root reads it |
| M6 | A commit of a deleted branch that `git gc` has pruned cannot be read | the mission stays unproved and is closed with its reason |
| M7 | Past 100 later commits tried in one look, a commit that is there only as main later rewrote it is listed | `done --discarded` says it in one line, and a look stays short |

What the third attack on the questions left open (`test_question_refuted_signing.py`; the cases marked there as expected failures):

| Gap | What happens | End |
|---|---|---|
| Q1 | Two agents can sign for each other whatever they ask | declared: no program tells whether a reader read. What bounds it is that every list of questions, and so the final batch, says who signed each one and why, or that nobody did |
| Q2 | A signature can be given without printing the item first, and with the same reason for several | declared, as Q1: the command that signs needs the id and a sentence, not that it is a good one |
| Q3 | `--order` with words that no conversation has as his makes a signed item due at once | declared: who signs reads that field; without a signature an order that is not proved does not make it due |
| Q4 | Who asked is not told that the root decided and closed the question | declared: `ask-queue pending <id>` says it, and the default it works with is never one that goes on |
| Q5 | Whoever writes `who-signs.json` or the queue by hand signs what he wants | declared: a file of the same user; the controls see commands, not intentions |
| Q6 | A session can name a message of his that is about another matter, or confirm with `--read-up-to` what it did not read | declared: which question a message answers, only who reads knows. The record keeps the message whole, its hour, who recorded it and the former answer, and the watcher tells a change once |
| Q8 | What he answered on a machine or in a client whose conversation cannot be read here is not recorded as his | declared: it is kept as a note beside the question, which is shown once more with the clock of any other; if he answers it there again, it stays as asked and the root is told |
| Q7 | A dialog opened without `ask-queue asked` leaves its item open, so that what he answers there is not seen and another session may show it again | declared: the text of every list and of every denial says to mark it first |
| Q10 | He leaves a dialog and types the answer in that session, which stays alive and does not record it: the question comes back after 24 h, and nothing beside it says that he wrote there | declared: he is asked once more without need, and no wrong answer is recorded. Tested as an expected failure |
| Q11 | Shown again in a second session, he answers the first dialog, still on the screen, and that session does not record it: only the conversation of the newest showing is read | declared, as Q10. When the first session records it, it is kept |
| Q12 | Shown once, it was left on the screen without an answer, or he dismissed it and that cannot be read; within the same 24 h he orders in another session something that it stops | declared: it waits for its clock, because the first dialog may still be on his screen. One that he dismissed, when that can be read, is open again after an hour |
| Q13 | `ask-queue add --session <another session>` brings a question back by a message that he typed there about something else | declared: it is a message of his and brings it back once, and it is never taken as the answer. Tested as an expected failure |
| Q14 | `behavior_check` looks neither at the labels of the checks of `selftest.py` nor at a test that keeps its name and changes what it expects | declared: for this change both were compared by hand with main, and what changes for him is in the list that he is shown |
| Q15 | An old item without a reason, in a project without a supervisor, whose session never gets another message: nobody decides it and he never sees it | declared: I2 says that it is never shown as it is, and I6 that only the session that stored it is told. `add` asks for a reason now, so there are no new ones; the first root of the project names those left |
| Q16 | `CUT`, `APIERR`, `CLOSABLE … cierre-ok`, `RCOFF`, `WAITLOOP`, `TASKREVIEW` and `REVIEWLATE` are still written down as told before their line is printed, as in main: a watcher whose output breaks just then does not repeat them at once, and some never | declared: `sessions`, `closable`, `rc` and `waits --agents` show what they name while it lasts. The lines of questions and orders, `ROOT`, `MAIN` and the rest that `announce_once` keeps wait until they are out. Tested as an expected failure |
| Q17 | The marks of a round are written after its lines: when that write alone fails (a full disk, a lock held too long), the next wait says the same line again and ends at once, and so on while it fails | declared: the line is true and the log says why; when the file cannot be written from the start the signal is left out instead, which does not loop. Tested as an expected failure |
| Q18 | A message typed where the question was added again can only be named from that session, not from the questions session, which does not list it | declared: nothing is recorded that is not his; the session that added it lists it and records it. Tested as an expected failure |
| Q19 | A question in prose of the supervisor itself is not held | declared: I8 covers the work sessions; the end of a turn of the supervisor is held only for its watcher. Tested as an expected failure |
| Q20 | The refusal of `ask-queue answer` lists his last 20 messages: the id of an older one is not among them | declared: nothing is recorded that is not his, and an older message can still be named by whoever finds its id in the conversation. Tested as an expected failure |
| Q21 | The notice of an unread question written in bold with the full stop inside (`**….**`) is denied, and the reason does not name that full stop | declared: no dialog opens that must not; the same sentence plain, or with the full stop outside the bold, opens. Tested as an expected failure |
