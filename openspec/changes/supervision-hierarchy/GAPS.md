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
| R11 | A commit without a mission that a carrier brought into its own branch before the look, and a rebase that changed the author or the date (H53) | declared: the first is taken as explained, and the second comes as a `MAIN` line although it has a mission; it accuses nobody |
| R12 | A merge made by the owner by hand (H53) | declared: nothing tells it from another one, so it is a `MAIN` line once, and the root says whose it is |
| R13 | Somebody born by a route that the gate does not see: a program that launches an agent, a tool of a browser | declared: a session without a mission still comes as `NOMISSION session`; a reserve run, only by the commits that it leaves |
