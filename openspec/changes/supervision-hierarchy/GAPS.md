# Gaps of supervision-hierarchy

What the gate of the root (group 5 of `tasks.md`) left open, and how each one ended. Nothing here stops the mode `count`;
everything has to be closed or declared before `deny` (8.4).

| Gap | What happened | End |
|---|---|---|
| R1 | `python3 -m supervisor.mission_cmd` ran a mission command that the gate did not see | closed by refusing: the module alone runs nothing and names `supervisor-lock mission` (`test_the_module_alone_runs_nothing`) |
| R2 | `supervisor-lock integrate` in a script that a subagent runs from another folder | closed by reading the shell files a call runs, for `integrate` and for `mission` (`test_a_script_that_integrates_is_read_too`) |
| R3 | `npm run deploy:smoke` denied as a deploy | closed by counting the targets that only look at one: `smoke`, `check`, `verify`, `status`, `dry-run`, `log`, `plan`, `diff` (`test_a_command_that_looks_at_a_deploy`) |
| R4 | A script of the root that writes its pid in an ignored folder of the checkout is denied as a write | declared: the project names that folder in `root_write_dirs`; 8.5 does it with what the count shows, before `deny` |
| R5 | (Since H53 what they change is found by its effect, with the command) Inline programs, scripts in other languages, commits, light tests and what Workflow launches | declared: they are not a certain case, so they are only counted in every mode; `root-gate --report` shows them, and an inline program that runs a mission command of the library is among them |
| R6 | An answer of his in a dialog was not his order (H51) | closed by counting it, when the question or the answer names the project; the question and what he did not choose are not his words (`test_he_ordered_it_in_a_dialog`) |
| R7 | Any word of four letters or more of the name of a project counts as naming it (H51) | declared: he says «arregla la app de facturas», not the name of the folder; the quote still has to be his, letter by letter, so the risk is a true order of his taken for a neighbour project |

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
| Q6 | A sentence he typed about another matter, and that somebody records as the answer, replaces the one he gave in a dialog | declared: the words are his and the newest; which question they answer, only who reads knows. The watcher tells the change once, with both |
| Q7 | A dialog that writes two signed questions one after another as a single one opens with options nobody signed | declared: the options are compared question by question, and that text is the one of none. It names both items, and each one was signed |
| Q8 | A dialog cut because its session ended counts as put off by him, and waits an hour | declared: it is asked later, never lost |
| Q9 | A dialog opened without `ask-queue asked` leaves its item open, so that what he answers there is not seen and another session may show it again | declared: the text of every list and of every denial says to mark it first |
