### P7 — Publish (commit + push the current branch, main agent)

Only after P5 and P6 meet their gates or documented exceptions. Check authorization, branch, upstream and unrelated staged paths first. A blocked P7 always blocks P8. Never publish unrelated staged work or commits. If only authorized commits await publication, skip creating an empty commit.

1. Inspect the tree so the message is accurate: `git status -sb`, `git diff --stat`.
2. **Clean tree already in sync with its upstream** → `skipped (nothing to publish)`.
3. **Current branch is the project's production branch** (`main` by default, or whatever the project override or docs name) → make **no** git mutation, record `blocked (on production branch)`, and carry that fact into the P8 record as its first line.
4. **Look at what you are about to stage** (`git status --porcelain`). Files that are not part of this change's declared Impact — unrelated edits, another session's work, build artefacts, caches, generated bundles — MUST NOT be swept in: if the project ignores them, fine; otherwise stage only the change's own paths (`git add <paths>`), and leave every file whose origin you cannot establish **out** of the commit, listed by path in the P7 evidence. Nobody is asked which files belong.
5. Commit with one English imperative message (first line ≤ 72 chars) naming the change, then `git push -u origin <current-branch>`.
6. Record the staged file list as P7 evidence, so what was published is visible without re-running git.
7. Record the commit hash, subject and pushed branch as P7 evidence.

**Authorization:** only explicit `/run-spec` invocation or equivalent written authorization covers this scoped commit and push. A push that deploys also requires deployment authorization. Respect stricter project rules. **Never** merge, rebase, cherry-pick, tag, force-push, or push any branch other than the current one. P7 runs even with `--no-deploy` — publishing is independent of deploying.

### P8 — Deploy to pre-production (main agent)

> A project's "deploy to production" is, by the developer's standing order, a deploy to **pre-production** until he says
> otherwise in writing, and that order is the approval the old P8 dialog used to ask for: P8 opens **no dialog** and
> asks nothing. The order belongs to the developer's own global rules or to the project's docs (override `## Deploy`),
> never to this toolkit; where neither documents it, nothing is deployed and the run ends at `READY TO DEPLOY`.

Decide in this order (first row that matches wins):

| Situation | Action |
|-----------|--------|
| P5/P6 skipped or any red suite | No deployment. Record missing or failing evidence |
| `no_deploy = true` | **`READY TO DEPLOY`** (P7 already published) |
| The project is **supervised** and this session does **not** carry the mission of this change (`supervisor-lock role --session <id>` says support, or shows another mission or none) | Do **not** deploy: whoever carries the mission does. End with **`READY TO DEPLOY`** |
| The project is **excluded** from unattended deploys (the project's own docs or override say so, or the developer's rules list it) | No deploy: **`READY TO DEPLOY`**, and the deploy is left to the developer as a decision, with "do not do it" as the default |
| No project deploy command | **`READY TO DEPLOY (no deploy command)`**: the missing command is reported as data and nothing waits |
| No standing written order authorizes an unattended deploy of this project | **`READY TO DEPLOY`** + print the exact command to run |
| Otherwise, **also in a supervised project when this session carries the mission of this change** | Deploy, as below. The root supervisor does not do it for you, and waiting for it is not a reason to stop |

**Deploying:**

1. Run the project's documented deploy command (override `## Deploy`, or its docs) in the main agent, exactly as a
   developer would. Its safeguards run and are **not** asked about: the backup or copy its runbook requires before a
   migration, the dry run if there is one, any lock that serializes deploys of a shared host, and verification from
   outside (URL, HTTP code, the function touched).
2. Deploy succeeded and verified from outside → **`DEPLOYED (pre-production)`**, with the URL and what was verified.
3. Deploy failed → follow the authorized rollback procedure and verify the restored version,
   quote the decisive log line and use **`BLOCKED (deploy failed, reverted)`** only after confirmed recovery. Otherwise report **`BLOCKED (rollback unverified)`**.

The loop never runs FTP, SSH or a CI dispatch of its own beyond what the project's deploy command does.

**Prohibited:** deploying a project that is excluded, or a change whose mission another session carries; skipping a safeguard of the project's
runbook; reaching a nicer verdict by deploying with a red suite.
