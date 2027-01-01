"""What a mission changed on disk (supervision-hierarchy, H6, H13). It writes one thing: the tip of a branch with work of its
own, kept in the record each time it is read, because the flow deletes a branch right after its merge.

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

from . import human_turns, missions, providers, util, waits, work_steps

CHANGES = work_steps.CHANGES
WAIT_MAX_S = 24 * 3600         # the longest a wait holds a deadline, whatever the record says
CLOCK_SLACK_S = 300             # a clock this far behind the start of a wait cannot be trusted to end it
NEWER_SLACK_S = 60
WAIT_KINDS = ('cloud', 'job', 'mission', 'third', 'ask')
RUN_OVER = ('done', 'mismatch', 'expired', 'local')
EDITS = ('Edit', 'Write', 'MultiEdit', 'NotebookEdit')

_OWN = re.compile(r'(commit|cherry-pick|revert|am)\b')      # reflog entries that are work of the branch itself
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


def _since(mission):
    at = util.parse_ts(mission.get('opened'))
    return (at - NEWER_SLACK_S) if at else time.time()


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


def _keep(mission, tip, own):
    try:
        missions.update(mission['key'], mission['id'], lambda rec: rec['progress'].update(tip=tip, own=own))
    except Exception as exc:        # pylint: disable=broad-except  # what is not kept proves nothing later, no more
        _log(mission, exc)


def _who(repo, commit):
    """Author, date of writing and subject: what a rebase keeps of a commit."""
    return _git(repo, 'show', '-s', '--format=%ae%x09%at%x09%s', commit, '--').strip()


def _reflog_work(repo, rows):
    """(the commits the branch made itself, newest first; those an amend or a rebase wrote again)."""
    work, replaced = [], set()
    for number, (sha, _at, said) in enumerate(rows):
        former = rows[number + 1][0] if number + 1 < len(rows) else None
        if _OWN.match(said):
            work.append(sha)
            if said.startswith('commit (amend)') and former:
                replaced.add(former)
        elif said.startswith(('rebase', 'pull --rebase')) and '(finish)' in said and former:
            onto = said.split()[-1]
            new = {_who(repo, one): one for one in _git(repo, 'rev-list', f'{onto}..{sha}', '--').split()}
            for one in _git(repo, 'rev-list', f'{onto}..{former}', '--').split():
                again = new.get(_who(repo, one))
                if again and again != one:
                    replaced.add(one)
                    work.append(again)
    return [one for one in dict.fromkeys(work) if one not in replaced], replaced


def _branch_work(mission):
    """(tip, [(commit, time)] of its own work, newest first) of the branch of a mission. (None, []) when it names none,
    ('', []) when it is not there; the list is None when git keeps no record of what was done on it. A commit of its own
    stays in the list, and in the record, until an amend or a rebase writes it again: moving the branch away from it does
    not make it disappear."""
    name, repo = mission.get('branch'), _repo(mission)
    if not name or not repo:
        return None, []
    kept = [one for one in (mission.get('progress') or {}).get('own') or [] if isinstance(one, str)]
    ref = f'refs/heads/{name}'
    tip = _git(repo, 'rev-parse', '--verify', '-q', ref + '^{commit}', ok=(0, 1)).strip()
    rows = []
    if tip:
        rows = [line.split('\t', 2)
                for line in _git(repo, 'log', '-g', '--format=%H%x09%ct%x09%gs', ref, '--').splitlines()]
        rows = [row for row in rows if len(row) == 3]
        if not rows and not kept:
            return tip, None
    own, replaced = _reflog_work(repo, rows)
    own += [one for one in kept if one not in own and one not in replaced]
    if tip and own:
        _keep(mission, tip, own)
    return tip, [(one, int(_git(repo, 'show', '-s', '--format=%ct', one, '--').strip())) for one in own]


def _product(repo, commits):
    """What these commits, newest first, leave changed: {path: its content after the last one that touched it}. A commit
    that changes no file, and one undone by another of them, leave nothing."""
    first, last = {}, {}
    for commit in reversed(commits):
        for line in _git(repo, 'diff-tree', '-r', '--root', '--no-commit-id', '--no-renames', '--full-index',
                         commit, '--').splitlines():
            fields, _, path = line.partition('\t')
            _old_mode, mode, old, new = fields.split()[:4]
            first.setdefault(path, old)
            last[path] = (new, mode)
    return {path: after for path, after in last.items() if after[0] != first[path]}


def _is_ancestor(repo, commit, of):
    return work_steps.git(repo, 'merge-base', '--is-ancestor', commit, of) is not None


def _adds_nothing(repo, ref, commit):
    """Merging the commit into `ref` would change nothing: its content is there, by whatever road it came."""
    merged = work_steps.git(repo, 'merge-tree', '--write-tree', ref, commit)         # None on a conflict
    return bool(merged) and merged.split()[0] == _git(repo, 'rev-parse', f'{ref}^{{tree}}').strip()


def _holds(repo, ref, commit):
    """Whether the content of a commit is in `ref`: by ancestry, or as a patch equal to it (a squash), today or at a
    commit of `ref` since they parted, when it was rewritten afterwards."""
    if _is_ancestor(repo, commit, ref) or _adds_nothing(repo, ref, commit):
        return True
    paths = list(_product(repo, [commit]))
    base = _git(repo, 'merge-base', ref, commit, ok=(0, 1)).strip()
    if not paths or not base:
        return False
    later = _git(repo, 'rev-list', '--max-count=50', f'{base}..{ref}', '--', *paths).split()
    return any(_adds_nothing(repo, one, commit) for one in later)


def _left_out(repo, own, refs):
    """The newest commit of its own with a change whose content is in none of `refs`, else None."""
    left = list(own)
    while left:
        commit = left.pop(0)
        if any(_holds(repo, ref, commit) for ref in refs):
            left = [one for one in left if not _is_ancestor(repo, one, commit)]
        elif _product(repo, [commit]):
            return commit
    return None


def _main_refs(repo, branch):
    refs = [ref for ref in work_steps.INTEGRATION if ref != f'refs/heads/{branch}']
    have = _git(repo, 'for-each-ref', '--format=%(refname)', *refs).split()
    if not have:        # none of the usual names: the branch of the main checkout stands for them
        common = _git(repo, 'rev-parse', '--path-format=absolute', '--git-common-dir').strip()
        head = _git(repo, '--git-dir', common, 'symbolic-ref', '-q', 'HEAD', ok=(0, 1)).strip()
        have = [head] if head and head != f'refs/heads/{branch}' else []
    return have


def _integrated(repo, own, branch):
    """(whether there is a main branch to look at, the commit of its own that is not in it)."""
    refs = _main_refs(repo, branch)
    return bool(refs), _left_out(repo, own, refs) if refs else None


def _published(repo, own, branch):
    """(whether there is one to look at, the commit not in it) for the main branch of the remote; with no remote, publishing
    is the local main branch."""
    if not _git(repo, 'remote').strip():
        return _integrated(repo, own, branch)
    refs = [ref for ref in work_steps.INTEGRATION if ref.startswith('refs/remotes/')]
    have = _git(repo, 'for-each-ref', '--format=%(refname)', *refs).split()
    if not have:
        raise Unreadable('not known: the remote has no main branch to look at')
    return True, _left_out(repo, own, have)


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


def _file(mission, name):
    """None when the named result is there, says something and is of this mission; else what is wrong."""
    path, top = _result(mission, name)
    if path is None:
        return 'it is not there'
    try:
        found = os.stat(path)
    except OSError as exc:
        raise Unreadable(f'{name}: {exc.strerror}') from None
    if not found.st_size:
        return 'it is empty'
    changed = found.st_mtime
    if top and not _git(top, 'status', '--porcelain', '--ignored', '--', path).strip():
        # a checkout writes old files again: a tracked one is as new as its last commit
        changed = int(_git(top, 'log', '-1', '--format=%ct', '--', path).strip() or 0)
    return None if changed >= _since(mission) else 'it was there before the mission'


# --------------------------------------------------------------------------------------------------------- fingerprint

def _print(mission):
    tip, work = _branch_work(mission)
    changed = _product(_repo(mission), [one for one, _at in work]) if work else {}
    commit = hashlib.sha1(repr(sorted(changed.items())).encode()).hexdigest()[:12] if changed else \
        tip[:12] if tip and work is None else '-'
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
    """The newest commit of its own of a mission whose commits leave something changed, else None. Raises Unreadable."""
    _tip, work = _branch_work(mission)
    own = [one for one, _at in work or []]
    return own[0] if own and _product(_repo(mission), own) else None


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


def park_due(mission, now=None):
    """H46. His words hold it until he says otherwise; a hard limit while its question waits; anything else until its
    hour. `park` is {at, why, by: words|limit|hour, words|limit|until, times}."""
    if mission.get('state') != missions.PARKED or (mission.get('source') or {}).get('kind') != 'order':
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


# ------------------------------------------------------------------------------------------------------------- missing

def _need_change(mission):
    folder = _change(mission)
    if not folder:
        raise Unreadable(f'there is no folder of the change «{mission.get("slug")}» of this mission')
    return folder


def _some(names):
    return ', '.join(names[:5]) + (f' and {len(names) - 5} more' if len(names) > 5 else '')


def _part_steps(mission):
    left = work_steps.missing(work_steps.steps(_need_change(mission)))
    return _some(left) if left else None


def _part_tasks(mission):
    ticked, left = _tasks(_text(os.path.join(_need_change(mission), 'tasks.md')))
    if left:
        return f'{len(left)} open: ' + _some([util.clip(line.split(']', 1)[1].strip(), 80) for line in left])
    return None if ticked else 'tasks.md has no ticked task to read'


def _part_proofs(mission):
    proved, pending = _proofs(_text(os.path.join(_need_change(mission), 'VERIFY.md')))
    if pending:
        return 'not proved: ' + _some(pending)
    return None if proved else 'VERIFY.md does not say what is proved'


def _part_deployment(mission):
    said = work_steps.run_verdict(_text(os.path.join(_need_change(mission), 'RUN-LOOP.md')))
    if said.upper().startswith('DEPLOYED') and not work_steps._RUN_OTHER.search(said.split('(')[0].upper()):
        return None
    return f'RUN-LOOP.md says «{util.clip(said, 60) or "nothing"}», not DEPLOYED'


def _part_integration(mission):
    branch = mission.get('branch')
    tip, work = _branch_work(mission)
    if tip is None:
        return 'the mission names no branch'
    own = [one for one, _at in work or []]
    if not tip and not own:
        # a record of before: only the last commit read was kept
        own = [one for one in [(mission.get('progress') or {}).get('tip')] if one]
        if not own:
            return f'not known: the branch {branch} is gone and no commit of it was ever read'
    if not own or not _product(_repo(mission), own):
        return f'the branch {branch} has no commit of its own that changes a file'
    looked, out = (_integrated if tip else _published)(_repo(mission), own, branch)
    if not looked:
        return f'{branch} is not in the main branch: there is none to look at'
    if out:
        where = 'the main branch' if tip else 'the main branch of the remote'
        return f'own work not integrated: {out[:12]} of {branch} is not in {where}, by ancestry or by an equal patch'
    left = _unsaved(mission)
    return f'uncommitted in the worktree: {_some(left)}' if left else None


def _part_commit(mission):
    tip, work = _branch_work(mission)
    if tip is None:
        return 'the mission names no branch'
    own = [one for one, at in work or [] if at >= _since(mission)]
    if own and _product(_repo(mission), own):
        return None
    return f'no commit of its own on {mission.get("branch")} that changes a file since it was opened'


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
    tip, own = _branch_work(mission)
    if tip and own:
        looked, out = _integrated(_repo(mission), [one for one, _at in own], mission.get('branch'))
        if out or not looked:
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
    out = []
    for part in mission['finish']:
        if part.startswith(missions.FILE_PART):
            wrong = _checked(mission, part, lambda: _file(mission, part[len(missions.FILE_PART):]))
        elif part in PARTS:
            wrong = _checked(mission, part, lambda: PARTS[part](mission))
        else:
            wrong = 'nobody knows how to look at it'
        if wrong:
            out.append(f'{part} ({wrong})')
    return out
