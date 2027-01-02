"""What a mission changed on disk (supervision-hierarchy, H6, H13). It writes one thing: the tips a branch with work of its
own has had, kept in the record each time it is read, because the flow deletes a branch right after its merge.

  fingerprint(mission)    one line that moves only with progress: a commit of its own on its branch, a ticked task, a step of
                          the flow, a proof that stopped being pending, a result it named
  waiting(mission, now)   True while a recorded wait with an end holds its deadline
  rest_due(mission, now)  True when the day to look again at what a finished mission left to the root has come
  park_due(mission, now)  why an order of the developer that was set aside has to be told to him, or None
  missing(mission)        the parts of its finish that nothing on disk proves, as «part (why)»

What cannot be read proves nothing: the part is missing, and the print stays the one already recorded, so that a failure
never looks like progress or like the end of the work.

The change of a mission is read in its worktree while it exists, and in the checkout of the repository afterwards.
"""
import hashlib
import json
import os
import re
import time

from . import archive_evidence, human_turns, missions, providers, util, waits, work_steps

CHANGES = work_steps.CHANGES
WAIT_MAX_S = 24 * 3600         # the longest a wait holds a deadline, whatever the record says
CLOCK_SLACK_S = 300             # a clock this far behind the start of a wait cannot be trusted to end it
NEWER_SLACK_S = 60
LATER_TRIES = 100     # later commits of main tried, in one look, for what the final one no longer holds as it was
WAIT_KINDS = ('cloud', 'job', 'mission', 'third', 'ask')
RUN_OVER = ('done', 'mismatch', 'expired', 'local')
EDITS = ('Edit', 'Write', 'MultiEdit', 'NotebookEdit')

_REVERTS = re.compile(r'This reverts commit ([0-9a-f]{40})')
_ARCHIVED = re.compile(r'(\d{4}-\d{2}-\d{2})-')
_STATE_COLUMNS = ('state', 'status', 'estado', 'result', 'resultado', 'verdict', 'veredicto', 'proved')
_NOT_PROVED = re.compile(r'(pending|pendiente|fail|todo\b|tbd\b|blocked|not (yet|proved|run|verified)|unproved|sin probar'
                         r'|no probad)', re.I)
_RULE = re.compile(r'\|?[\s:|-]*-[\s:|-]*')


class Unreadable(Exception):
    """Something the answer depends on could not be read."""


# ------------------------------------------------------------------------------------------------------------- reading

def _git(top, *args, ok=(0,)):
    out = work_steps.git(top, *args, ok=ok)
    if out is None:
        raise Unreadable(f'git {args[0]} failed')
    return out


def _text(path):
    """The text of a file, '' when there is none."""
    try:
        with open(path, encoding='utf-8', errors='replace') as fh:
            return fh.read(work_steps.MAX_BYTES)
    except FileNotFoundError:
        return ''
    except OSError as exc:
        raise Unreadable(f'{os.path.basename(path)}: {exc.strerror}') from None


def _trees(mission):
    """Where its files are read: its worktree while it exists, then the checkout."""
    named = [mission.get(field) for field in ('worktree', 'repo') if mission.get(field)]
    found = [path for path in dict.fromkeys(named) if os.path.isdir(path)]
    if named and not found:
        raise Unreadable('neither the worktree nor the repository is there')
    return found


def _repo(mission):
    path = mission.get('repo') or mission.get('worktree')
    if path and not os.path.isdir(path):
        raise Unreadable('the repository is not there')
    return path


def _of_this_mission(folder, archived, mission):
    """An archive dated before the mission was opened is an older change of the same name."""
    dated = _ARCHIVED.match(os.path.basename(folder)) if archived else None
    if not dated:
        return True
    opened = util.parse_ts(mission.get('opened')) or time.time()
    return dated.group(1) >= time.strftime('%Y-%m-%d', time.gmtime(opened - 86400))      # its date is the local one


def _change(mission):
    """The folder of the change of a mission, or None."""
    slug, scope = mission.get('slug'), mission.get('scope') or 'main'
    if not slug:
        return None
    for top in _trees(mission):
        for tree in ((top,) if scope == 'main' else (os.path.join(top, scope), top)):
            try:
                os.listdir(os.path.join(tree, CHANGES))
            except FileNotFoundError:
                continue
            except OSError as exc:
                raise Unreadable(f'openspec/changes: {exc.strerror}') from None
            found = work_steps.find(tree, slug)
            if found and _of_this_mission(*found, mission):
                for name in ('tasks.md', 'VERIFY.md', 'GAPS.md', 'READY-TO-APPLY.md', 'RUN-LOOP.md'):
                    _text(os.path.join(found[0], name))         # the step readers take an unreadable file for an empty one
                return found[0]
    return None


def _tasks(text):
    """(ticked, [open ones]) of a tasks.md; those only production can show do not count as open."""
    lines = text.split('\n')
    return (sum(bool(work_steps._BOX.match(line)) and not work_steps._OPEN.match(line) for line in lines),
            [line for line in lines if work_steps._OPEN.match(line) and '[prod-verify]' not in line])


def _cells(line):
    return [cell.strip().strip('*`').strip() for cell in re.split(r'(?<!\\)\|', line.strip().strip('|'))]


def _proofs(text):
    """(how many proved, [names of those that are not]) of a VERIFY.md: its table rows with a state, and its boxes."""
    proved, pending, column, header = 0, [], None, False
    lines = [line.strip() for line in re.sub(r'<!--.*?-->', '', text, flags=re.S).split('\n')]
    for n, line in enumerate(lines):
        if work_steps._OPEN.match(line):
            pending.append(util.clip(line.split(']', 1)[1].strip(), 80))
        elif work_steps._BOX.match(line):
            proved += 1
        if not line.startswith('|'):
            header = False
            continue
        after = lines[n + 1] if n + 1 < len(lines) else ''
        if after.startswith('|') and _RULE.fullmatch(after):
            names = [cell.lower() for cell in _cells(line)]
            column = next((i for i, name in enumerate(names) if name.endswith(_STATE_COLUMNS)), None)
            header = True
            continue
        if not header or _RULE.fullmatch(line):
            continue
        cells = _cells(line)
        name = util.clip(next((cell for cell in cells if cell), '(a row)'), 80)
        if column is None:
            if any(_NOT_PROVED.match(cell) for cell in cells[1:]):
                pending.append(name)
            continue
        said = cells[column] if column < len(cells) else ''
        if not said or _NOT_PROVED.match(said):
            pending.append(name)
        else:
            proved += 1
    return proved, pending


def _keep(mission, tip, heads):
    try:
        missions.update(mission['key'], mission['id'], lambda rec: rec['progress'].update(tip=tip, own=heads))
    except Exception as exc:        # pylint: disable=broad-except  # what is not kept proves nothing later, no more
        _log(mission, exc)


def _commits(repo, *args):
    """[{sha, parents, title, body, files: {path: (old mode, mode, old blob, new blob)}}] of `git log`, newest first; a merge
    is read against its first parent."""
    out = _git(repo, 'log', '--raw', '--no-renames', '--no-abbrev', '--diff-merges=first-parent',
               '--format=%x01%H%x02%P%x02%s%x02%B%x03', *args, '--')
    found = []
    for chunk in out.split('\x01')[1:]:
        head, _, raw = chunk.partition('\x03')
        sha, parents, title, body = head.split('\x02', 3)
        files = {}
        for line in raw.splitlines():
            if line.startswith(':'):
                fields, _, path = line.partition('\t')
                files[path] = tuple(fields[1:].split()[:4])
        found.append({'sha': sha, 'parents': parents.split(), 'title': title, 'body': body, 'files': files})
    return found


def _changes(repo, old, new):
    """{path: (mode, blob)} of what `new` changes from `old`."""
    found = {}
    for line in _git(repo, 'diff-tree', '-r', '--no-commit-id', '--no-renames', '--no-abbrev', old, new, '--').splitlines():
        fields, _, path = line.partition('\t')
        _was, mode, _blob, blob = fields[1:].split()[:4]
        found[path] = (mode, blob)
    return found


def _states(commit):
    return {(path, mode, new) for path, (_was, mode, _old, new) in commit['files'].items()}


def _main_refs(repo, branch):
    refs = [ref for ref in work_steps.INTEGRATION if ref != f'refs/heads/{branch}']
    have = _git(repo, 'for-each-ref', '--format=%(refname)', *refs).split()
    if not have:        # none of the usual names: the branch of the main checkout stands for them
        common = _git(repo, 'rev-parse', '--path-format=absolute', '--git-common-dir').strip()
        head = _git(repo, '--git-dir', common, 'symbolic-ref', '-q', 'HEAD', ok=(0, 1)).strip()
        have = [head] if head and head != f'refs/heads/{branch}' else []
    return have


def main_at_open(repo, branch):
    """The commits of the main branches now: what `open` keeps, so that only what comes after them is own work."""
    try:
        return [_git(repo, 'rev-parse', '--verify', ref + '^{commit}').strip() for ref in _main_refs(repo, branch)]
    except Unreadable:
        return []


def files_at_open(mission):
    """{name: content hash, None when it is not there} of the named results, as `open` finds them."""
    out = {}
    for part in mission.get('finish') or []:
        if part.startswith(missions.FILE_PART):
            name = part[len(missions.FILE_PART):]
            path = _result(mission, name)[0]
            out[name] = path and _content(path)
    return out


class _Work:
    """What the branch of a mission holds of its own. `end` is its final state ('' when nothing of it was ever read), `own`
    the commits it has or had since the mission was opened that the main branch had not reached then, and `product` what
    its final state changes."""

    def __init__(self, mission):
        self.branch, self.repo = mission.get('branch'), _repo(mission)
        self.named = bool(self.branch and self.repo)
        self.end, self.tip, self.own, self.product, self.base = '', '', [], {}, []
        self.mains, self.tries = {}, LATER_TRIES
        if not self.named:
            return
        progress, ref = mission.get('progress') or {}, f'refs/heads/{self.branch}'
        self.tip = _git(self.repo, 'rev-parse', '--verify', '-q', ref + '^{commit}', ok=(0, 1)).strip()
        had = _git(self.repo, 'log', '-g', '--format=%H', ref, '--').split() if self.tip else []
        given = mission.get('given')
        heads = [one for one in dict.fromkeys([self.tip, *had, *(progress.get('own') or []), progress.get('tip'), given])
                 if isinstance(one, str) and one]
        # a record with no main kept (not made by `open`) counts from where the branch was made
        self.base = mission.get('base') or had[-1:]
        self.end = self.tip or given or progress.get('tip') or ''
        if not heads or not self.end:
            return
        self.own = _commits(self.repo, '--topo-order', *heads, '--not', *self.base)
        synced = self._synced()
        if self.tip or not given:
            start = _git(self.repo, 'merge-base', self.end, *self.base, *synced, ok=(0, 1)).strip() if self.base else ''
        else:
            start = f'{given}^'
        changed = _changes(self.repo, start or self.end, self.end)
        if self.base:       # what main already held when it was opened is not its work
            new = _changes(self.repo, self.base[0], self.end)
            changed = {path: state for path, state in changed.items() if path in new}
        self.product = changed
        shas = {one['sha'] for one in self.own}
        if shas:
            _keep(mission, self.end, [one for one in heads if one in shas])

    def _synced(self):
        """The commits of the main branch that a merge brought into the branch: they are taken out of its own."""
        merges = [one for one in self.own if len(one['parents']) > 1]
        if not merges or not self.base:
            return []
        line = {one['sha'] for ref in self.refs() for one in self.main(ref)}
        tips = [parent for one in merges for parent in one['parents'][1:] if parent in line]
        if tips:
            theirs = set(_git(self.repo, 'rev-list', *tips, '--not', *self.base).split())
            brought = {one['sha'] for one in merges if set(one['parents'][1:]) & set(tips)}
            self.own = [one for one in self.own if one['sha'] not in theirs | brought]
        return tips

    def refs(self):
        """The main branches to look at: those of the remote once the local branch is gone."""
        if not self.tip and _git(self.repo, 'remote').strip():
            refs = [ref for ref in work_steps.INTEGRATION if ref.startswith('refs/remotes/')]
            have = _git(self.repo, 'for-each-ref', '--format=%(refname)', *refs).split()
            if not have:
                raise Unreadable('not known: the remote has no main branch to look at')
            return have
        return _main_refs(self.repo, self.branch)

    def main(self, ref):
        """What `ref` took since the mission was opened, along its own line."""
        if ref not in self.mains:
            self.mains[ref] = _commits(self.repo, '--first-parent', ref, '--not', *self.base)
        return self.mains[ref]

    def look(self, ref):
        """(the own commits whose content is not in `ref`, whether anything of it reached `ref`)."""
        main = self.main(ref)
        tip = _git(self.repo, 'rev-parse', '--verify', ref + '^{commit}').strip()
        had = {state for one in main for state in _states(one)}
        changed = {path for one in main for path in one['files']}
        blobs = {blob for _path, _mode, blob in had if blob.strip('0')}
        reached = bool(set(self.product) & changed or {blob for _mode, blob in self.product.values()} & blobs)
        absent = set(_git(self.repo, 'rev-list', self.end, *[one['sha'] for one in self.own], '--not', *self.base, ref,
                          '--').split())

        def holds(sha, states):
            paths = {path for path, _mode, _blob in states}
            if states and states <= had:
                return True
            if not paths & changed:
                return False
            if _adds_nothing(self.repo, tip, sha):
                return True
            later = [one['sha'] for one in main if paths & set(one['files'])][:min(50, self.tries)]
            self.tries -= len(later)
            return any(_adds_nothing(self.repo, one, sha) for one in later)

        final = {(path, mode, blob) for path, (mode, blob) in self.product.items()}
        covered = set()
        if final and (self.end not in absent or holds(self.end, final)):
            # every commit its final state stands on is a draft of what the main branch has
            parents, left = {one['sha']: one['parents'] for one in self.own}, [self.end]
            while left:
                sha = left.pop()
                if sha in parents and sha not in covered:
                    covered.add(sha)
                    left += parents[sha]
        out = [one for one in self.own if one['files'] and one['sha'] in absent and one['sha'] not in covered
               and not holds(one['sha'], _states(one))]
        return out, reached

    def reverted(self, ref):
        """The commit of `ref` that takes the work out on purpose, by its text or by the exact inverse patch, else None."""
        own = {one['sha'] for one in self.own}
        final = {(path, mode, blob) for path, (mode, blob) in self.product.items()}

        def arrival(one):
            return one['sha'] in own or bool(set(one['parents'][1:]) & own) or bool(_states(one) & final)

        def inverse(undo, done):
            return set(undo['files']) == set(done['files']) and all(
                undo['files'][path] == (mode, was, new, old) for path, (was, mode, old, new) in done['files'].items())

        before, taken = [], None
        for one in reversed(self.main(ref)):
            if one['sha'] not in own:
                named = set(_REVERTS.findall(one['body']))
                if named & own or any(arrival(done) and set(done['files']) & set(self.product)
                                      and (done['sha'] in named or inverse(one, done)) for done in before):
                    taken = one
                elif taken and (_states(one) & final or set(one['parents'][1:]) & own):
                    taken = None            # brought back since
            before.append(one)
        return taken and taken['sha']


MERGES_KEPT = 5000


def _merges_path():
    return os.path.join(util.home(), 'cache', 'merges.json')


def _adds_nothing(repo, onto, commit):
    """Merging `commit` into the commit `onto` would change nothing: its content is there, by whatever road it came.

    Both are commit hashes, so the answer never changes: it is kept on disk, for every watcher and the next one. A git
    that did not run is not an answer and is not kept."""
    name = f'{onto} {commit}'
    kept = util.read_json(_merges_path(), {})
    if isinstance(kept, dict) and isinstance(kept.get(name), bool):
        return kept[name]
    codes = []
    merged = work_steps.git(repo, 'merge-tree', '--write-tree', onto, commit, codes=codes)      # None on a conflict
    if codes not in ([0], [1]):
        return False
    found = bool(merged) and merged.split()[0] == _git(repo, 'rev-parse', f'{onto}^{{tree}}').strip()
    kept = dict(kept) if isinstance(kept, dict) else {}
    kept[name] = found
    for old in list(kept)[:-MERGES_KEPT]:
        del kept[old]
    try:
        util.write_json_atomic(_merges_path(), kept)
    except OSError:
        pass
    return found


def _looked(work):
    """(there is a main branch, own commits not in it, reached, reverted by), in the main branch that holds most of it."""
    best = None
    for ref in work.refs():
        left, reached = work.look(ref)
        found = (True, left, reached, work.reverted(ref))
        if best is None or (bool(found[3]), len(left), not reached) < (bool(best[3]), len(best[1]), not best[2]):
            best = found
    return best or (False, [], False, None)


def _discarded(mission):
    return {one[0] for one in (mission.get('discarded') or {}).get('commits') or []}


def _titles(commits):
    return _some([f'{one["sha"][:12]} {util.clip(one["title"], 50)}' for one in commits])


def left_out(mission):
    """[[sha, title]] of the own commits of a mission that are not in the main branch: what `done --discarded` accepts."""
    work = _Work(mission)
    if not work.product:
        return []
    return [[one['sha'], one['title']] for one in _looked(work)[1]]


def _unsaved(mission):
    """What `git status` shows in the worktree of the mission, when it has one of its own."""
    tree = mission.get('worktree')
    if not tree or not os.path.isdir(tree) or tree == mission.get('repo'):
        return []
    return [line[3:] for line in _git(tree, 'status', '--porcelain').splitlines()]


def _result(mission, name):
    """The path of a named result that is there, and the checkout that holds it."""
    for path in ([name] if os.path.isabs(name) else [os.path.join(tree, name) for tree in _trees(mission)]):
        if os.path.isfile(path):
            checkout = work_steps.checkout_of(path)
            return path, checkout[0] if checkout else None
    return None, None


def _content(path):
    try:
        with open(path, 'rb') as fh:
            return hashlib.sha256(fh.read(work_steps.MAX_BYTES)).hexdigest() + f':{os.fstat(fh.fileno()).st_size}'
    except OSError as exc:
        raise Unreadable(f'{os.path.basename(path)}: {exc.strerror}') from None


def _file(mission, name):
    """None when the named result is there, says something and is not what it was at `open`; else what is wrong."""
    path = _result(mission, name)[0]
    if path is None:
        return 'it is not there'
    now = _content(path)
    if now.endswith(':0'):
        return 'it is empty'
    return 'it is what it was when the mission was opened' if (mission.get('files') or {}).get(name) == now else None


# --------------------------------------------------------------------------------------------------------- fingerprint

def _print(mission):
    work = _Work(mission)
    commit = hashlib.sha1(repr(sorted(work.product.items())).encode()).hexdigest()[:12] if work.product else '-'
    folder = _change(mission)
    ticked, steps, proved = 0, [], 0
    if folder:
        ticked = _tasks(_text(os.path.join(folder, 'tasks.md')))[0]
        steps = [step['name'] for step in work_steps.steps(folder) if step['done']]
        proved = _proofs(_text(os.path.join(folder, 'VERIFY.md')))[0]
    files = [part[len(missions.FILE_PART):] for part in mission.get('finish') or []
             if part.startswith(missions.FILE_PART)]
    files = [name for name in files if _file(mission, name) is None]
    return f'commit={commit} tasks={ticked} steps={",".join(steps) or "-"} proofs={proved} files={",".join(files) or "-"}'


def code_of(mission):
    """The final state of the branch of a mission that has work of its own, else None. Raises Unreadable."""
    work = _Work(mission)
    return work.end if work.product else None


def has_change(mission):
    return bool(_change(mission))


def fingerprint(mission):
    try:
        return _print(mission)
    except Exception as exc:        # pylint: disable=broad-except  # whatever fails, it is not progress
        _log(mission, exc)
        return (mission.get('progress') or {}).get('print') or ''


# ------------------------------------------------------------------------------------------------------------- waiting

def _moment(value):
    if isinstance(value, (int, float)):
        return float(value)
    if hasattr(value, 'timestamp'):
        return value.timestamp()
    return util.parse_ts(value) if isinstance(value, str) else None


def asked(named):
    """Whether the question `ask:<id>` still waits for him. Raises when the queue cannot be read."""
    queue = providers.ask_queue_module()
    item = queue.find_items([named[len('ask:'):]]).get(named[len('ask:'):])
    return bool(item) and item.get('status') in queue.UNANSWERED


def over(mission, kind, one):
    """Whether what is waited for has ended before its end."""
    if kind == 'ask':
        return not asked(one)
    if kind == 'cloud':
        state = waits.cloud_run_state(one)
        return state is None or state in RUN_OVER
    if kind == 'job':
        return waits.detached_state(one, waits.snapshot())[0] not in ('queued', 'running')
    if kind == 'mission':
        other = missions.get(mission.get('key'), one)
        return other is None or other['state'] in (missions.DONE, missions.CLOSED)
    return False


def waiting(mission, now=None):
    wait = mission.get('wait')
    if not isinstance(wait, dict) or wait.get('kind') not in WAIT_KINDS or not str(wait.get('id') or '').strip():
        return False
    now = time.time() if now is None else _moment(now)
    until, at = _moment(wait.get('until')), _moment(wait.get('at'))
    if until is not None and at is not None:
        until = min(until, at + WAIT_MAX_S + CLOCK_SLACK_S)
    if until is None or now is None or now >= until or at is not None and now < at - CLOCK_SLACK_S:
        return False
    try:
        return not over(mission, wait['kind'], str(wait['id']))
    except Exception as exc:        # pylint: disable=broad-except  # what cannot be asked about holds no deadline
        _log(mission, exc)
        return False


def rest_due(mission, now=None):
    """`remaining` is {what, who, mission, next, class, moved}: what a done (or closed since) mission left to the root.
    A day that cannot be read is due: it is never lost."""
    rest = mission.get('remaining')
    if not isinstance(rest, dict) or mission.get('state') not in (missions.DONE, missions.CLOSED):
        return False
    now = time.time() if now is None else _moment(now)
    again = _moment(rest.get('next'))
    return again is None or now is None or now >= again


def _limit_over(named):
    try:
        if asked(str(named)):
            return None
    except Exception:               # pylint: disable=broad-except
        return f'whether the question {named} still holds it is not known'
    return f'the question {named} that held it no longer waits for him'


def parked_over(mission, now=None):
    """Why nothing holds a parked mission any more, or None. `park` is {at, why, by: words|limit|hour,
    words|limit|until, times}: his words hold it until he says otherwise, a hard limit while its question waits, anything
    else until its hour."""
    if mission.get('state') != missions.PARKED:
        return None
    park = mission.get('park')
    if not isinstance(park, dict) or park.get('by') not in ('words', 'limit', 'hour'):
        return 'it is parked with no words of his, no hard limit and no hour'
    if park['by'] == 'words':
        return None
    if park['by'] == 'limit':
        return _limit_over(park.get('limit'))
    now = time.time() if now is None else _moment(now)
    at, until = _moment(park.get('at')), _moment(park.get('until'))
    if now is None or at is None or until is None:
        return 'its hour cannot be read'
    if now < at - CLOCK_SLACK_S:
        return 'the clock is behind the moment it was parked: its hour cannot be trusted'
    return f'its hour passed ({park["until"]})' if now >= until else None


def park_due(mission, now=None):
    """H46: the same, for an order of the developer, which is told to him."""
    return parked_over(mission, now) if (mission.get('source') or {}).get('kind') == 'order' else None


# ------------------------------------------------------------------------------------------------------------- missing

def _need_change(mission):
    folder = _change(mission)
    if not folder:
        raise Unreadable(f'there is no folder of the change «{mission.get("slug")}» of this mission')
    return folder


def _some(names):
    return ', '.join(names[:5]) + (f' and {len(names) - 5} more' if len(names) > 5 else '')


def _part_steps(mission, folder=None):
    left = work_steps.missing(work_steps.steps(folder or _need_change(mission)))
    return _some(left) if left else None


def _part_tasks(mission, folder=None):
    ticked, left = _tasks(_text(os.path.join(folder or _need_change(mission), 'tasks.md')))
    if left:
        return f'{len(left)} open: ' + _some([util.clip(line.split(']', 1)[1].strip(), 80) for line in left])
    return None if ticked else 'tasks.md has no ticked task to read'


def _signature(mission, part):
    if part in (mission.get('signed') or {}):
        return None
    return f'nobody but its carrier has signed that it was checked: `mission sign {mission.get("id")} {part}`'


def _part_proofs(mission, folder=None):
    proved, pending = _proofs(_text(os.path.join(folder or _need_change(mission), 'VERIFY.md')))
    if pending:
        return 'not proved: ' + _some(pending)
    if not proved:
        return 'VERIFY.md does not say what is proved'
    return _signature(mission, 'proofs') if mission.get('kind') == missions.FEATURE else None


def _part_deployment(mission, folder=None):
    if not mission.get('slug'):         # a deployment with no folder of a change is what whoever checked it signs
        return _signature(mission, 'deployment')
    said = work_steps.run_verdict(_text(os.path.join(folder or _need_change(mission), 'RUN-LOOP.md')))
    if not said.upper().startswith('DEPLOYED') or work_steps._RUN_OTHER.search(said.split('(')[0].upper()):
        return f'RUN-LOOP.md says «{util.clip(said, 60) or "nothing"}», not DEPLOYED'
    return _signature(mission, 'deployment') if mission.get('kind') == missions.FEATURE else None


def _only_papers(mission, work):
    if mission.get('kind') != missions.FEATURE or mission.get('documents'):
        return None
    if any(f'{CHANGES}/' not in path for path in work.product):
        return None
    return f'a feature whose work is all inside {CHANGES}: nothing of it does what was asked'


def _no_work(mission, work):
    thrown = [one for one in work.own if one['files']]
    if thrown and work.end and _looked(work)[1]:
        return (f'own work not integrated: {_titles(thrown)}: all of it was discarded, and a mission like that is closed '
                'with its reason')
    return f'the branch {work.branch} has no commit of its own that changes a file'


def _part_integration(mission):
    work = _Work(mission)
    if not work.named:
        return 'the mission names no branch'
    if not work.end:
        return (f'not known: the branch {work.branch} is gone and no commit of it was ever read: `mission done --commit '
                '<the commit of the main branch that holds it>`')
    if not work.product:
        return _no_work(mission, work)
    papers = _only_papers(mission, work)
    if papers:
        return papers
    looked, left, reached, reverted = _looked(work)
    if not looked:
        return f'{work.branch} is not in the main branch: there is none to look at'
    if reverted:
        return f'reverted in the main branch by {reverted[:12]}'
    where = 'the main branch' if work.tip else 'the main branch of the remote'
    if not reached:
        return f'own work not integrated: {_titles(left or work.own)} is not in {where}'
    left = [one for one in left if one['sha'] not in _discarded(mission)]
    if left:
        return (f'own work not integrated: {_titles(left)} is not in {where}; if left out on purpose, `mission done '
                f'--discarded "<why>"` says it for all of them')
    left = _unsaved(mission)
    return f'uncommitted in the worktree: {_some(left)}' if left else None


def _part_commit(mission):
    work = _Work(mission)
    if not work.named:
        return 'the mission names no branch'
    if not work.product:
        return f'no commit of its own on {work.branch} that changes a file since it was opened'
    return _only_papers(mission, work)


PARTS = {'steps': _part_steps, 'tasks': _part_tasks, 'proofs': _part_proofs, 'deployment': _part_deployment,
         'integration': _part_integration, 'commit': _part_commit}


def _conversation(path):
    """(answered since his last message, [files it edited]) of a transcript."""
    replied, edited = False, []
    try:
        with open(path, 'rb') as fh:
            for line in fh:
                if b'"user"' not in line and b'"assistant"' not in line and b'"queued_command"' not in line:
                    continue
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(rec, dict):
                    continue
                if human_turns.human_input(rec):
                    replied = False
                if rec.get('type') != 'assistant':
                    continue
                for part in (rec.get('message') or {}).get('content') or []:
                    if not isinstance(part, dict):
                        continue
                    if part.get('type') == 'text' and str(part.get('text') or '').strip():
                        replied = True
                    elif part.get('type') == 'tool_use' and part.get('name') in EDITS:
                        given = part.get('input') or {}
                        edited.append(given.get('file_path') or given.get('notebook_path') or '')
    except OSError as exc:
        raise Unreadable(f'the transcript: {exc.strerror}') from None
    return replied, [one for one in dict.fromkeys(edited) if one]


def _running(path, session, found):
    """What the carrier of an answer still has at work."""
    from . import reviews, stalls
    now = time.time()
    seen = stalls.scan(path, now, main=session)
    if seen is None:
        raise Unreadable('the transcript')
    left = [call['name'] for call in seen['pending']]
    if not session:
        return left or (['the subagent'] if found.alive else [])
    cli = os.path.basename(path)[:-len('.jsonl')]
    return left + [task['title'] for task in reviews.tasks_of(cli, '', now, stalls.Machine(), {}) or []]


def _answer(mission):
    """A question is finished with its reply, no work of its own left on disk and nothing running."""
    from . import carriers
    found = carriers.state(mission)
    if not found.transcript:
        return ['reply (there is no transcript of its carrier to read)']
    replied, edited = _conversation(found.transcript)
    out = [] if replied else ['reply (his last message has none)']
    work = []
    for path in edited:
        checkout = work_steps.checkout_of(path)
        if checkout and _git(checkout[0], 'status', '--porcelain', '--', path).strip():
            work.append(os.path.basename(path))
    work += _unsaved(mission)
    mine = _Work(mission)
    if mine.product:
        looked, left = _looked(mine)[:2]
        if not looked or [one for one in left if one['sha'] not in _discarded(mission)]:
            work.append(f'commits of {mission["branch"]}')
    if work:
        out.append(f'work of its own ({_some(list(dict.fromkeys(work)))})')
    session = (missions.carrier_of(mission) or {}).get('kind') == 'session'
    running = _running(found.transcript, session, found)
    if running:
        out.append(f'running ({_some(running)})')
    return out


def _log(mission, exc):
    try:
        util.hook_log('hook-errors.log', f'mission {mission.get("id")} not read: {type(exc).__name__}: {exc}')
    except OSError:
        pass


def _checked(mission, part, check):
    try:
        return check()
    except Exception as exc:        # pylint: disable=broad-except  # what cannot be read is not proved
        _log(mission, exc)
        return f'it could not be read: {exc}'


def missing(mission):
    if (util.num(mission.get('version')) or 1) > missions.VERSION:
        return ['finish (written by a newer version)']
    if mission.get('kind') == missions.ANSWER:
        try:
            return _answer(mission)
        except Exception as exc:        # pylint: disable=broad-except
            _log(mission, exc)
            return [f'reply (it could not be read: {exc})']
    if not mission.get('finish'):
        return ['finish (none is written)']
    tree = mission.get('worktree')
    evidence = {'tasks', 'steps', 'proofs', 'deployment'}
    if (tree and not os.path.isdir(tree) and mission.get('slug') and 'integration' in mission['finish']
            and evidence.intersection(mission['finish'])):
        try:
            if not _change(mission):
                with archive_evidence.snapshot(mission, work_steps.git, _of_this_mission, work_steps.MAX_BYTES) as folder:
                    if folder:
                        return _check_parts(mission, folder)
        except (OSError, ValueError, Unreadable) as exc:
            return [f'archive evidence unavailable ({exc})']
    return _check_parts(mission)


def _check_parts(mission, folder=None):
    out = []
    for part in mission['finish']:
        if part.startswith(missions.FILE_PART):
            wrong = _checked(mission, part, lambda: _file(mission, part[len(missions.FILE_PART):]))
        elif folder and part in ('tasks', 'proofs', 'steps', 'deployment'):
            wrong = _checked(mission, part, lambda: PARTS[part](mission, folder))
        elif part in PARTS:
            wrong = _checked(mission, part, lambda: PARTS[part](mission))
        else:
            wrong = 'nobody knows how to look at it'
        if wrong:
            out.append(f'{part} ({wrong})')
    return out
