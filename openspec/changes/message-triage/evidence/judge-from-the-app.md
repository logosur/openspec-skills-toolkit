# The call of the judge, from a hook

30 December 2026, one machine, CLI 2.1.358. The hook was the one of a headless run in a throwaway folder, not one started by the app.
The environment of the call was built from a list (`HOME`, `PATH`, `LANG`, `CLAUDE_CONFIG_DIR` if there is one, and a mark), as
in D2, so it does not take anything else from who starts it.

| What (task 1.3, MT24) | Result |
|------|------|
| It logs in | yes |
| With which account | the same organisation and address as the session of the app that started the probe, compared by program without writing them. Not told by a count of usage: one call is too small to show |
| No tools | the only tool call is the one of the schema (`StructuredOutput`), and no permission was denied. **`--tools ""` leaves the advisor of the server on**: the debug log says that it was enabled, with a stronger model. With `CLAUDE_CODE_DISABLE_ADVISOR_TOOL=1` in the environment it is not. The variable is now part of the list of D2 |
| No hook ran in it | none, neither in an empty folder nor in one with its own hooks. Its log says that no hook was registered. Hooks of managed settings would still run; this machine has none that showed |
| It left no session | no session file, in either folder |
| Plugins and connectors | disabled in safe mode |
| Time | 2.6 s and 2.8 s for the whole process inside a hook; 1.7 to 2.1 s of it is the request |
| One request for each judge | yes, although it reports two turns |
| List price | 0.0003 to 0.0004 USD |
| The same after a change of account | unobserved |
| Started by the app | unobserved. What the app could change is `HOME` and `PATH`: the passive logger now writes if `claude` is on the path of its hook (`env_marks.claude_on_path`) |
