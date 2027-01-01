Detail of «Supervision and subprojects». It applies only when the machine's private supervision override declares subprojects for the repository (`supervisor-lock project --json` then shows a `subproject`).

- A subproject is a set of paths, with the branches and changes that belong to it. It says who writes where. It has a supervisor of its own only while an open mission names one; when that mission ends, the scope goes back to the root supervisor with nothing else to do.
- Taking a lock: resolve the scope first and use `supervisor-lock acquire --session <id> --subproject <id>`. A second live supervisor for the same scope is refused (`HELD`, exit 3): that session goes on as a supervised session.
- Census, backlog, parks and questions can be read per scope. The root supervisor sees them all, and a scope hides nothing from it.
- Integration and deployment are shared by the repository and serialized by `supervisor-lock integrate`.
- More in `reference/arranque.md` of the `supervisa-sesiones` skill, when it is installed.
