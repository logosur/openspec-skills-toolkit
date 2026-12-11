# Design — actions-supervisor-decides

## D1. A fourth class, `decide`, instead of reusing `declare`

`declare` means «the project describes itself» (how its repository is divided). Keeping a workflow automatic is not a
description: it is a decision with a reason, taken by whoever supervises the project, and the toolkit has to check the
reason. A class of its own lets `project-override keys` and `show` say who decides it, lets the approval digest leave
it out (D3), and keeps the meaning of the three existing classes unchanged. In force as soon as written, like
`restrict` and `declare`.

## D2. What counts as a reason

`why` is a non-empty string of at least 20 characters and 4 distinct words (whitespace-separated, compared without
case or surrounding punctuation, so `todo todo todo todo todo` and `x x x x x x x x x x x x` are one word each), and is
not a placeholder: after lower-casing and trimming punctuation it is none of `<reason>`, `<motivo>`, `reason`, `motivo`,
`todo`, `tbd`, `n/a`, `na`, `none`, `-`, `...`, `x`, `needed`, `required`, `necesario`, `because`, `porque`, and it
contains no `<reason>`/`<motivo>` template marker. The thresholds are deliberately low: they reject filler, not short
honest reasons («builds the cloud test image when dependencies change» passes). A failing entry is a problem of the
file, like a malformed one, and it voids only itself: the other entries stay in force, `check` names the bad entry
(by its workflow, or by the missing one) and `workflows` prints a `NOTE` saying which entries are not in force and why,
so their workflows stay AUTO. When no entry is valid the key counts as absent.

## D3. Approval binding: bytes, except edits to `decide` keys

Before: an approval was the SHA-256 of the file's bytes; any byte change withdrew it. A supervisor writing
`actions_auto_allowed` into a `supervision.json` that also carries an approved `free_messages` would silently withdraw
that grant, which would bring the developer back into the loop for an unrelated reason.

Now `approve` records three digests: `sha256` (bytes, as before), `content_sha256` (canonical JSON of the whole object)
and `grants_sha256` (canonical JSON of the object without its `decide` keys). `approved()` is true when the bytes match,
or when `grants_sha256` matches and `content_sha256` does not: the content changed, and only in `decide` keys. A
formatting-only edit (same content, other bytes) still withdraws the approval, so the existing guarantee «any other
edit needs a new approval» holds. A legacy entry (only `sha256`) whose file is unchanged is upgraded in place the first
time `approved()` reads it (under the same flock as `approve`; a failure to write is ignored and retried next time), so
installed approvals gain the exception without the owner doing anything.

Details that keep this safe:

- **Canonical form.** Sorted keys, compact separators, `ensure_ascii=False`, encoded as UTF-8 with `surrogatepass`: a
  lone surrogate in a string (`"\ud800"`) encodes instead of raising, and the form of every text that was encodable
  before is unchanged, so no stored digest changes. A file whose digests cannot be computed (not an object, nested too
  deep, not UTF-8) yields `(None, None)`: `approve` records only the byte digest and `approved()` never accepts a
  content-digest match with a missing digest. A `why` or `workflow` that is not encodable is itself a problem of the
  entry, so what the detector prints is always text; `show` prints any other value with backslash escapes.
- **Back to the approved content with another format.** If the supervisor adds a decided key and later removes it by
  rewriting the file with other bytes, the canonical content equals the approved one but the bytes do not: this is the
  written rule («a formatting-only edit withdraws the approval») and it is kept, not special-cased. Restoring the exact
  bytes that were approved keeps the approval. A test fixes both.
- **Reading never writes the approvals.** `_read_approvals` tells «no file» (`{}`) from «could not be read»
  (`ApprovalsError`) and «not an object of approvals» (`ApprovalsBroken`); decisions read through `_approvals()`, which
  turns both into «no approval» and never writes. The only writers are `approve`, `revoke` and the best-effort
  `_upgrade`, all through `_write_approvals`: exclusive lock, read strictly inside the lock, temporary file in the same
  folder, `os.replace`, temporary file removed on failure. A file that cannot be read is never written over; one that was
  read and is broken is refused as well, except by the owner's explicit `approve`, which keeps it aside as
  `approved.json.broken.<time>.<pid>` and starts a new file. `_upgrade` writes nothing when it has nothing to upgrade.

## D4. Who may write the key: the hook, by the project of the file

`supervisor.session_roles.session_role(session, cwd)` already says, for the ask gate and the Stop checks, whether a CLI
session is the lock `owner`, the questions session (`mailbox`), a `supervised` child of a project with a live (or
recently stale) lock, or `free`. It is what the existing gates rely on, so it is reliable enough to reuse.

`actions-trigger-gate` (already on `Write|Edit|MultiEdit`, silent unless `actions_manual_only` is on) also looks at
`<anything>/.claude/toolkit-override/supervision.json`.

**Which project.** The one the FILE belongs to, not the session's `cwd`: the hook takes the nearest existing folder of
the file's real path and asks `supervisor.lock.lock_containing` for the lock that still supervises it (a linked worktree
is its repository's checkout, through the git common dir). No such lock: nobody supervises, the write passes. A lock
exists: `session_role(session, <that folder>)` decides, and only the owner of THAT lock passes (a supervisor of another
project is denied, a stale owner is `free` and passes, as for every other gate). A child that starts in `/`, in `~` or
in another project is judged by where the file lives.

**What counts as a change.** The current text is read as the project reads it: absent, empty, not JSON, not an object or
only a byte order mark all mean `{}` (they declare nothing), and a BOM in front of JSON is ignored. The hook compares the
value of `actions_auto_allowed` before and after: any difference is a change. A resulting text that is not a JSON
object is a change exactly when the current text declares the key (writing `{`, or an empty file, over a declaration
would erase it); when the current file declares nothing it passes, because the project reads it as absent and
`project-override check` reports it. This replaces the first version, in which an unparseable text on either side let the
write through: a child could write `{` and then the JSON with the key, or write garbage over the supervisor's
declaration.

**The path.** The path is joined to the payload's `cwd`, normalised (`//`, `.`, `..`) and its real path (symbolic links)
is looked at too; the override or workflow test accepts either spelling and the checks run on the real file.

**It fails open, on purpose.** Unparseable input, a non-object payload, a missing library, a lock or a role that cannot
be computed, or any exception lets the call through with no output; the traceback goes to `errors.log` and a role that
could not be computed is also an `allow-unknown-role` line of `decisions.log`. A hook that denied on its own failure would
stop every session of a machine whose supervision state is broken, which is worse than one unguarded edit that the
supervisor sees in `workflows` anyway (every declaration is listed with its reason). The contract of the hook says so, and
`GateFailureTest` covers a lock lookup that raises, a role lookup that raises, a missing library and an exception in
`decide`.

Known limit: a write through Bash (`cat >`, an inline script) is not gated, the same limit the workflow files already
have. The detector still shows every declaration with its reason (`ALLOWED … — <why>`) to the supervisor, who owns it.

## D5. Texts

No text of the control names an approval, `ask-queue` or the developer as the one who decides an automatic workflow.
The criterion lives in `reference/vigilancia.md`, section «Workflows automáticos: decide la supervisora», a few lines:
GitHub Actions is not for routine checks (those go to local runs or `cloud-tests`); an automatic trigger only when what
it does has no other means, and the reason says which; the panel if the documents do not settle it; recorded in the
supervisor's register and the project's decision log as a decision taken on the developer's behalf, never as an
`ask-queue` item. The `SKILL.md` core does not change.

## D6. Compatibility

- A file that already declares `actions_auto_allowed` with a real reason: in force now, approved or not.
- A file that also carries a `grant` key: that key still needs the approval; `show` marks each key on its own.
- `show` prints `no approval needed` for a file whose keys need none, instead of `not approved`.
