# Example project override

What **one project** needs the toolkit to do differently lives in that project, not in the toolkit and not in your
machine's override. This folder stands for the root of such a project (a synthetic one: every value is made up). Copy
`.claude/toolkit-override/` into the project and keep only the files it needs.

| File | Class | What this example says |
|---|---|---|
| `.claude/toolkit-override/cloud-tests.json` | restrict | its code never goes to the cloud |
| `.claude/toolkit-override/supervision.json` | restrict + declare | never deployed without the developer; its repository has one subproject, `docs` |
| `.claude/toolkit-override/routines.json` | grant | a permission profile for the routines that run in it |
| `.claude/toolkit-override/openspec.md` | catalog | how the OpenSpec commands and skills run here: stack, commands, paths |

`restrict` and `declare` keys are in force as soon as the file exists. `routines.json` holds a `grant` key, so it does
nothing until the machine's owner approves that exact file:

```bash
project-override show                                   # what this project declares and what is in force
project-override approve --note 'reviewed the profile' routines
project-override check                                  # exit 1 while a file has a problem
```

Editing an approved file withdraws the approval until it is approved again. Commit the folder with the project, or
leave it untracked in the main checkout: linked worktrees read it from there.

`openspec.md` is prose for the catalog, not JSON for a piece: the OpenSpec commands and skills read it before they fall
back to the project's own documentation (`CLAUDE.md`, `README.md`, `Makefile`, `package.json`, compose files). Cursor
reads `.cursor/toolkit-override/openspec.md`.
