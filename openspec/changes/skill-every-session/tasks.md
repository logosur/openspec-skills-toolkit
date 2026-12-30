# Tasks — skill-every-session

Requirements **SE** in `specs/skill-every-session/spec.md`. Suites in the cloud (`cloud-tests request --affected`).

- [x] 1 Probe, with a throwaway session of the app: which tool names reach a hook with the matcher of D1. If the look-ahead is
      not taken, the matcher is every tool and the code leaves out the reading ones. *Check: `evidence/matcher.md`*
      Done with a headless run, not an app session: the app part is unobserved (`evidence/matcher.md`).
- [x] 2 Red tests for SE1 to SE5. The test of F4 changes its second half: it keeps its assertions, with the never-held list in
      the place of «every other one». `test_the_registered_matcher_is_the_list_of_the_code` changes too: matcher against that list, with `Skill` in it
- [x] 3 The list turned round, in the code and in the matcher (SE1). *Check: tests; median of 150 ms or less for a session that passed*
      Measured here: median 61 ms over 15 calls of the installed hook as a process.
- [x] 4 Loads by project, renewal, and the key (SE2, SE3). *Check: tests*
- [x] 5 The four states of the experiment (SE4), when that module exists; before, that its name is in no file of this piece
- [x] 6 Contract, registered behaviours, `README.md`, reference of the supervised role; validator and privacy check
- [ ] 7 Affected suites in the cloud, with none skipped
- [ ] 8 [prod-verify] A day of real transcripts of two projects, one with a lock and one without: each session loaded the skill before
      its first tool that acts. Read by an agent that is not the author
