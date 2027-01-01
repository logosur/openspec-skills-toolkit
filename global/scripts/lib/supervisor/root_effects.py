"""What the root, or somebody nobody can identify, did to its project, known by its effect (supervision-hierarchy, H53).

`root_gate` reads a call before it runs and stops what it recognises. No list of commands is complete, so this looks at what
changed while the call ran: whatever the route was, it leaves a finding with the command and the hour.

  begin(payload, note)   before a call: who makes it and when. The calls of the other sessions of the project are noted too,
                         without their command, because two can work at the same time
  after(payload)         when it ended: the findings of a call of the root, and the text for it in `deny`
  look(key, checkout)    every finding since the last look, in all the worktrees. It is what the watcher and the round run
  news(key, project)     the lines `ROOT executed …` to print, once each; none in `count`, where it is only written down
  findings(key, since)   the ones written down

Three effects: the main branch moved, here or in what this repository knows of the remote; a tracked file of a checkout
changed; an agent, a session or a reserve run was born without a mission. Each has a moment (the reflog, the change time of the
file, the birth), and it belongs to the call that was running then. When a carrier was at the same time in a call that could
have done it, the finding is `shared`: it is counted in the round and accuses nobody.

What it cannot see: a change that leaves nothing in this machine, like a deployment or a merge in the other side, until a fetch
brings its commit; a file git does not have; and what a program of the root does after the two hours its background is followed.

In <supervisor home>/root-gate: <key>.calls.jsonl, <key>.effects.jsonl, <key>.seen.json and open/<id of the call>.
"""
import json
import os
import re
import time
import zlib

from . import carriers, util, work_steps

# patterns as text: most of the calls use none, and compiling them costs more than the look
OPEN_ID = r'[\w-]{1,128}'
BACKGROUND_S, NO_END_S = 2 * 3600, 600
MAX_LOG, MAX_COMMAND, MAX_LINES, MAX_MOVES = 2 << 20, 200, 5, 20
# a call that only waits, reads or hands work over: what happens meanwhile is of another one
WAITS = {'cd', 'sleep', 'tail', 'head', 'cat', 'grep', 'echo', 'true', 'false', 'test', '[', '[[', 'date', 'ls', 'wc', 'jq', 'printf', 'until',
         'while', 'read', 'kill', 'pgrep', 'cloud-tests', 'supervisor-lock', 'heavy-job'}
HANDS_OVER = (*carriers.LAUNCHERS, 'Workflow', 'SendMessage', 'AskUserQuestion', 'Skill')
STARTS = ('__move_to_cloud', '__run_scheduled_task')            # they start somebody and carry no brief
MOVES = r'\b(?:git|gh|make|integrate|merge|push|deploy)\b|\.sh\b|scripts?/|bin/'
LAUNCHES = r'\b(?:claude|codex|fallback-mode|claude-fallback)\b|\.sh\b|scripts?/|bin/'
DETACHED = r'&\s*$|\b(?:nohup|setsid|disown|at|batch|systemd-run)\b'
SECRET = r"""(?i)((?:\w*(?:token|secret|passw(?:or)?d|api_?key|credential)\w*["']?\s*[=:\s]\s*|bearer\s+|basic\s+)["']?)[^\s"']+"""
URL_SECRET = r'(://)[^/\s@]+@'
SERVER = '@github.com'         # the committer of what was merged in the server
WHAT = {'main': 'se movió la rama principal', 'file': 'cambió un fichero del producto', 'born': 'nació alguien sin misión'}


# --------------------------------------------------------------------------------------------------------------- its files

def _path(key, name):
    return os.path.join(util.home(), 'root-gate', re.sub(r'[^\w.-]', '_', str(key)) + name)


def _opened(one):
    return os.path.join(util.home(), 'root-gate', 'open', one) if isinstance(one, str) and re.fullmatch(OPEN_ID, one) else None


def _short(text):
    raw = text.encode('utf-8', 'surrogatepass')
    return f'{zlib.crc32(raw):08x}{zlib.adler32(raw):08x}'


def _append(path, *lines):
    if (os.path.getsize(path) if os.path.exists(path) else 0) > MAX_LOG:
        os.replace(path, path + '.1')
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(fd, ''.join(json.dumps(line, ensure_ascii=False) + '\n' for line in lines).encode('utf-8', 'replace'))
    finally:
        os.close(fd)


def _lines(path):
    for name in (path + '.1', path):
        try:
            with open(name, encoding='utf-8', errors='replace') as fh:
                text = fh.read()
        except FileNotFoundError:
            continue
        for line in text.splitlines():
            try:
                one = json.loads(line)
            except ValueError:
                continue
            if isinstance(one, dict):
                yield one


def findings(key, since=0):
    return [one for one in _lines(_path(key, '.effects.jsonl')) if (util.num(one.get('at')) or 0) >= since]


def _clean(text):
    """A command as it is kept: short, in one line and without what looks like a secret."""
    return util.clip(re.sub(URL_SECRET, r'\1…@', re.sub(SECRET, r'\1…', ' '.join(str(text).split()))), MAX_COMMAND)


# ------------------------------------------------------------------------------------------------------ before the call

def _only_waits(call):
    found = call.found
    return bool(found is not None and found.runs and not found.unread and not found.paths and not found.scripts and all(
        run.prog in WAITS and not (run.prog == 'supervisor-lock' and run.args[:1] == ['integrate'])
        and not (run.prog == 'heavy-job' and run.args[:1] in (['run'], ['hold'])) for run in found.runs))


def begin(payload, note, now=None):
    """Note a call that goes ahead. `note`: what `root_gate` found of it (caller, lock, key, call)."""
    path, caller, lock = _opened(payload.get('tool_use_id')), note.get('caller'), note.get('lock')
    if not path or not lock or not lock.get('checkout'):
        return ''
    now, key, given = time.time() if now is None else now, note['key'], payload['tool_input']
    tool, command = payload['tool_name'], given.get('command') if isinstance(given.get('command'), str) else ''
    watched = caller in (carriers.ROOT, carriers.UNKNOWN)
    checkout = os.path.realpath(lock['checkout'])
    line = {'id': payload['tool_use_id'], 'at': round(now, 3), 'who': caller if watched else 'other', 'tool': tool,
            'by': f'{payload.get("session_id")}/{payload.get("agent_id") or ""}', 'bg': given.get('run_in_background') is True}
    if watched:
        waits = tool in HANDS_OVER or tool.endswith('__start_session') or note.get('call') is not None and _only_waits(note['call'])
        line.update(command=_clean(command or given.get('file_path') or given.get('url') or given.get('taskId') or ''), waits=waits)
        line['bg'] = line['bg'] or bool(command and re.search(DETACHED, command))
    else:
        where = [payload.get('cwd'), given.get('file_path'), given.get('notebook_path'), *re.findall(r'(?<![\w.])~?/[\w./@+-]+', command)[:8]]
        line.update(where=[os.path.realpath(os.path.expanduser(one)) for one in where if isinstance(one, str) and one],
                    moves=bool(re.search(MOVES, command)), launches=bool(re.search(LAUNCHES, command)))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    _append(_path(key, '.calls.jsonl'), line)
    if watched:
        state = _state(key)
        if 'refs' not in state:
            common = _common(checkout)
            _save(key, {'from': now, 'refs': {ref: _value(common, ref) for ref in _mains(common)}, 'files': {}, 'gone': {}})
        line.update(key=key, checkout=checkout, cwd=payload.get('cwd'), transcript=payload.get('transcript_path'),
                    session=payload.get('session_id'), agent=bool(payload.get('agent_id')),
                    paths=(note['call'].paths[:8] if note.get('call') is not None else []))
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(line if watched else {'id': line['id'], 'who': 'other', 'key': key, 'bg': line['bg']}, fh)
    return ''


def _state(key):
    state = util.read_json(_path(key, '.seen.json'), {})
    return state if isinstance(state, dict) else {}


def _save(key, state):
    util.write_json_atomic(_path(key, '.seen.json'), state)


# ------------------------------------------------------------------------------------------------------- the main branch

def _common(checkout):
    from . import work_role
    return work_role.common_dir(checkout)


def _mains(common):
    """The references that are the main branch: the local one and the one of each remote."""
    mark, head = 'ref: refs/remotes/origin/', work_steps.read(os.path.join(common, 'refs/remotes/origin/HEAD')).strip()
    names = ['main', 'master'] + ([head[len(mark):]] if head.startswith(mark) and head[len(mark):] not in ('main', 'master') else [])
    try:
        remotes = sorted({'origin', *os.listdir(os.path.join(common, 'refs/remotes'))})
    except OSError:
        remotes = ['origin']
    return [f'refs/heads/{name}' for name in names] + [f'refs/remotes/{one}/{name}' for one in remotes for name in names]


def _value(common, ref):
    found = work_steps.read(os.path.join(common, ref)).strip()
    if found:
        return found
    return next((line.split(' ', 1)[0] for line in work_steps.read(os.path.join(common, 'packed-refs')).splitlines()
                 if line.endswith(' ' + ref)), '')


def _moves(common, ref, known, now):
    """[(new value, from, to, message)] of each move since the value `known`, by the reflog; one without message when the
    reference changed and the reflog does not say it."""
    log = os.path.join(common, 'logs', ref)
    out, value = [], _value(common, ref)
    lines = work_steps.read(log).splitlines()
    stamp = util.file_mtime(log) or 0
    for n, line in enumerate(reversed(lines)):
        head, _, message = line.partition('\t')
        words = head.split()
        if len(words) < 5 or words[1] == known or len(out) >= MAX_MOVES:
            break
        when = util.num(words[-2]) if words[-2].isdigit() else None
        when = when or int(words[-2] or 0)
        exact = not n and 0 <= stamp - when < 2
        out.append((words[1], stamp if exact else when, stamp if exact else when + 1, message))
    if not out or out[0][0] != value and value:
        stamp = util.file_mtime(os.path.join(common, ref)) or util.file_mtime(os.path.join(common, 'packed-refs')) or now
        out = [(value, stamp, stamp, '')]
    return out


def _published(checkout, new, ref, common):
    """True when a commit of the local main branch was already in the remote one: it was only brought."""
    remote = _value(common, ref.replace('refs/heads/', 'refs/remotes/origin/'))
    return bool(new and remote and (new == remote or work_steps.git(checkout, 'merge-base', '--is-ancestor', new, remote) is not None))


def _main_moves(checkout, common, state, now):
    """[(reference, new value, from, to)] of what was done here, and of what GitHub did while a call was running."""
    known, out, pushed = state.setdefault('refs', {}), [], set()
    for ref in reversed(_mains(common)):                   # the remote ones first: a push says what the local move was
        value, was = _value(common, ref), known.get(ref)
        known[ref] = value
        if was is None or value == was:
            continue
        name, local = ref.rsplit('/', 1)[1], ref.startswith('refs/heads/')
        for new, start, end, message in _moves(common, ref, was, now):
            if local:
                if name in pushed or not _published(checkout, new, ref, common):
                    out.append((ref, new, start, end))
            elif not message or message.startswith('update by push'):
                pushed.add(name)
                out.append((ref, new, start, end))
            elif was and new:
                log = work_steps.git(checkout, 'log', '-50', '--format=%H %ct %ce', f'{was}..{new}') or ''
                for sha, when, who in (line.split(' ', 2) for line in log.splitlines() if line.count(' ') >= 2):
                    if who.endswith(SERVER):
                        out.append((ref, sha, int(when) - 1, int(when) + 1))
    return out


# ------------------------------------------------------------------------------------------------------- tracked files

def _trees(checkout, common):
    """Every checkout of the repository that exists."""
    found = [checkout]
    try:
        names = os.listdir(os.path.join(common, 'worktrees'))
    except OSError:
        names = []
    for name in names:
        top = os.path.dirname(work_steps.read(os.path.join(common, 'worktrees', name, 'gitdir')).strip())
        if top and os.path.isdir(top):
            found.append(os.path.realpath(top))
    return list(dict.fromkeys(found))


def _tracked(top):
    """The files git has in a checkout, with the ones it had in the look before: what is taken out of the index is a change."""
    cache = os.path.join(util.home(), 'root-gate', 'tracked', _short(top))
    try:
        seen = os.stat(os.path.join(work_steps.git_dir(top), 'index'))
        mark = f'{seen.st_mtime_ns}:{seen.st_size}:{seen.st_ino}'
    except OSError:
        return []
    try:
        with open(cache, encoding='utf-8', errors='surrogateescape') as fh:
            was, _, old = fh.read().partition('\0')
    except OSError:
        was, old = '', ''
    old = old.split('\0') if old else []
    if was == mark:
        return old
    new = [one for one in (work_steps.git(top, 'ls-files', '-z') or '').split('\0') if one]
    os.makedirs(os.path.dirname(cache), exist_ok=True)
    with open(f'{cache}.{os.getpid()}', 'w', encoding='utf-8', errors='surrogateescape') as fh:
        fh.write('\0'.join([mark, *new]))
    os.replace(f'{cache}.{os.getpid()}', cache)
    return list(dict.fromkeys(new + old)) if old else new


def _changed(top, since, gone):
    """[(file, moment)] of the tracked files that changed since then, and the ones that are missing."""
    out, missing, since_ns, stat, base = [], [], int(since * 1e9), os.lstat, top + os.sep
    for name in _tracked(top):
        try:
            when = stat(base + name).st_ctime_ns
        except OSError:
            missing.append(name)
            continue
        if when >= since_ns:
            out.append((name, when / 1e9))
    was = set(gone or ())
    for name in missing if len(missing) <= 2000 else ():
        if name not in was:
            when = os.stat(work_steps.existing(base + name)).st_ctime
            if when >= since:
                out.append((name, when))
    return out, missing[:2000]


def _only_brought(top, checkout, common, since):
    """True when the branch of this checkout moved to something already published: then only what differs from it counts."""
    log = os.path.join(work_steps.git_dir(top), 'logs/HEAD')
    if (util.file_mtime(log) or 0) < since:
        return False
    last = work_steps.read(log).rstrip().rpartition('\n')[2]
    branch = work_steps.branch(top)
    return last.partition('\t')[2].startswith(('pull', 'merge', 'rebase')) and bool(branch) and \
        _published(checkout, last.split(' ')[1], f'refs/heads/{branch}', common)


# ---------------------------------------------------------------------------------------------------- who was born

def _born(key, checkout, common, since, cwd=None, session=None):
    """[(what, moment)] of the reserve runs and the sessions of the terminal that began since then and name no mission."""
    from . import root_routes, work_role
    out = []
    runs = os.path.join(os.path.expanduser(os.environ.get('FALLBACK_MODE_HOME') or '~/.claude/state/fallback-mode'), 'runs')
    for path in _recent(runs, since):
        run = util.read_json(os.path.join(path, 'run.json')) or {}
        when, top = util.num(run.get('created_at')) or 0, work_steps.checkout_of(run['cwd']) if isinstance(run.get('cwd'), str) else None
        if when >= since and top and work_role.common_dir(top[0]) == common \
                and root_routes.unnamed(work_steps.read(os.path.join(path, 'brief.md')), key):
            out.append((f'run {os.path.basename(path)}', when))
    for folder in dict.fromkeys(re.sub(r'[^A-Za-z0-9-]', '-', one) for one in (checkout, cwd) if one):
        for path in _recent(os.path.join(carriers.projects_dir(), folder), since, '.jsonl'):
            name = os.path.basename(path)[:-len('.jsonl')]
            when, entry, text = _first(path) if name != session else (0, '', '')
            if when >= int(since) and entry and entry != 'claude-desktop' and root_routes.unnamed(text, key):
                out.append((f'session {name}', max(when, since)))
    return out


def _recent(folder, since, end=''):
    try:
        with os.scandir(folder) as found:
            return sorted(one.path for one in found if one.name.endswith(end) and one.stat().st_mtime >= since - 0.05)
    except OSError:
        return []


def _first(path):
    """(moment, entry point, first text) of a transcript."""
    from . import root_routes
    when, entry = 0, ''
    with open(path, encoding='utf-8', errors='replace') as fh:
        for line in fh.read(1 << 16).splitlines()[:40]:
            try:
                one = json.loads(line)
            except ValueError:
                continue
            if not isinstance(one, dict):
                continue
            when, entry = when or util.parse_ts(one.get('timestamp')) or 0, entry or one.get('entrypoint') or ''
            if one.get('type') == 'user':
                return when, entry, '\n'.join(root_routes._strings((one.get('message') or {}).get('content')))
    return when, entry, ''


# ------------------------------------------------------------------------------------------------------- whose it was

def _calls(key, now, own=None):
    """[call, with the period in which it ran]. One without an end goes on until the next one of the same caller."""
    calls, ends = {}, {}
    for line in _lines(_path(key, '.calls.jsonl')):
        if 'end' in line:
            ends[line.get('id')] = line
        elif isinstance(line.get('at'), (int, float)):
            calls[line.get('id')] = line
    if own:
        calls[own['id']] = own
    out, following = [], {}
    for one in sorted(calls.values(), key=lambda call: -call['at']):
        end = ends.get(one['id'])
        if one.get('bg') or end and end.get('bg'):
            until = one['at'] + BACKGROUND_S
        elif end:
            until = end['end']
        else:
            until = min(following.get(one.get('by'), now), one['at'] + NO_END_S)
        following[one.get('by')] = one['at']
        out.append(dict(one, until=until))
    return out


def _blamed(calls, start, end, top=None, checkout=None, launches=False):
    """(call, shared) of the one that was running then, or None. Of several, the one that began last; what is in the background
    only when no other was running."""
    running = [one for one in calls if one['at'] - 0.01 <= end and start <= one['until']]
    mine = [one for one in running if one.get('who') in (carriers.ROOT, carriers.UNKNOWN) and not one.get('waits')]
    if not mine:
        return None

    def could(one):
        if launches:
            return one.get('launches')
        here = top and any(path == top or path.startswith(top + os.sep) for path in one.get('where') or ())
        return here or one.get('moves') and top in (None, checkout)
    return min(mine, key=lambda one: (bool(one.get('bg')), -one['at'])), any(one.get('who') == 'other' and could(one) for one in running)


def look(key, checkout, now=None, own=None, free=None):
    """Write down and return the new findings. `own`: the call that has just ended, and then only the checkouts it was near are
    looked at; the others wait for the next look without it. `free`: the folders where the root writes."""
    now, checkout = time.time() if now is None else now, os.path.realpath(checkout)
    state = _state(key)
    if 'refs' not in state:
        return []                                       # the root has made no call yet
    common, raw = _common(checkout), []
    for ref, new, start, end in _main_moves(checkout, common, state, now):
        raw.append(('main', ref, new, start, end, None))
    tops = [checkout] + [found[0] for found in map(work_steps.checkout_of, [own.get('cwd') or checkout, *(own.get('paths') or ())]) if found] \
        if own else _trees(checkout, common)
    for top in dict.fromkeys(tops):
        if top != checkout and _common(top) != common:
            continue
        since = state['files'].get(top) or state['from']
        found, missing = _changed(top, since, state['gone'].get(top))
        state['files'][top], state['gone'][top] = now, missing
        if found and _only_brought(top, checkout, common, since):
            differs = set((work_steps.git(top, 'diff', '--name-only', '-z', 'HEAD') or '').split('\0'))
            found = [one for one in found if one[0] in differs]
        raw += [('file', name, top, when, when, top) for name, when in found]
    born = state.get('born') or state['from']
    raw += [('born', name, '', when, when, None)
            for name, when in _born(key, checkout, common, born, (own or {}).get('cwd'), (own or {}).get('session'))]
    state['born'] = now
    if not own:
        state['files'] = {top: when for top, when in state['files'].items() if top in tops}
        state['gone'] = {top: names for top, names in state['gone'].items() if top in tops}
        _sweep(now)
    _save(key, state)
    return _write_down(key, checkout, raw, _calls(key, now, own), now, free) if raw else []


def _free(checkout):
    from . import settings
    return [util.home(), os.path.join(checkout, '.claude', 'context', 'supervisor'), *settings.root_write_dirs(checkout)]


def _write_down(key, checkout, raw, calls, now, free):
    """The findings of these changes that have whose they are and are new: one for all the files of a call in a checkout."""
    grouped = {}
    for what, ref, new, start, end, top in raw:
        blamed = _blamed(calls, start, end, top, checkout, what == 'born')
        if not blamed:
            continue
        if what == 'file':
            free = [os.path.realpath(one) for one in (_free(checkout) if free is None else free)]
            path = os.path.join(top, ref)
            if any(path == one or path.startswith(one + os.sep) for one in free):
                continue
        call, shared = blamed
        one = grouped.setdefault((what, call['id'], new or ref) if what != 'main' else (what, ref, new), {
            'at': round(start, 3), 'what': what, 'ref': ref, 'who': call['who'], 'tool': call['tool'], 'command': call.get('command') or '',
            'call': call['id'], 'shared': shared, 'files': 0})
        one['shared'] = one['shared'] or shared
        if what == 'file':
            one.update(files=one['files'] + 1, where=top)
        elif new:
            one['to'] = new[:12]
    if not grouped:
        return []
    signs = {one.get('sign') for one in findings(key)}
    fresh = []
    for group, one in grouped.items():
        one['sign'] = _short(repr((group, one['at'] if one['what'] == 'file' else '')))
        if one['sign'] not in signs:
            fresh.append(one)
    if fresh:
        _append(_path(key, '.effects.jsonl'), *fresh)
    return fresh


def _sweep(now):
    """The marks of the calls that never ended."""
    for path in _old(os.path.join(util.home(), 'root-gate', 'open'), now - 86400):
        try:
            os.unlink(path)
        except OSError:
            pass


def _old(folder, limit):
    try:
        with os.scandir(folder) as found:
            return [one.path for one in found if one.stat().st_mtime < limit]
    except OSError:
        return []


# --------------------------------------------------------------------------------------------------------- after the call

def after(payload, now=None, free=None):
    """What the hook prints when a call ended, or ''. The one of another session only says that it ended."""
    path = _opened(payload.get('tool_use_id'))
    own = util.read_json(path) if path else None
    if not isinstance(own, dict) or not own.get('key'):
        return ''
    now = time.time() if now is None else now
    answer = payload.get('tool_response')
    background = bool(own.get('bg') or isinstance(answer, dict) and answer.get('backgroundTaskId'))
    os.unlink(path)
    _append(_path(own['key'], '.calls.jsonl'), {'id': own['id'], 'end': round(now, 3), **({'bg': True} if background else {})})
    if own['who'] == 'other':
        return ''
    own['bg'] = background
    fresh = look(own['key'], own['checkout'], now, own, free)
    if own['tool'].endswith(STARTS) and payload.get('hook_event_name') == 'PostToolUse':
        one = {'at': own['at'], 'what': 'born', 'ref': own['tool'].rsplit('__', 1)[-1], 'who': own['who'], 'tool': own['tool'],
               'command': own.get('command') or '', 'call': own['id'], 'shared': False, 'files': 0, 'sign': own['id']}
        _append(_path(own['key'], '.effects.jsonl'), one)
        fresh.append(one)
    fresh = [one for one in fresh if not one['shared']]
    if not fresh or not _denies(own['checkout']):
        return ''
    return json.dumps({'hookSpecificOutput': {'hookEventName': payload['hook_event_name'], 'additionalContext': _text(fresh, own)}})


def _denies(checkout):
    from . import root_gate, settings
    return root_gate.mode(settings, cwd=checkout) == root_gate.DENY


def _said(one):
    more = f' y {one["files"] - 1} más' if one.get('files', 0) > 1 else ''
    return f'{WHAT[one["what"]]}: {one["ref"]}{more}'


def _text(fresh, own):
    from .root_gate import COMMAND
    who = 'Este subagente no se sabe qué misión lleva' if own['who'] == carriers.UNKNOWN else 'La supervisora no ejecuta acciones ella misma'
    what = '; '.join(f'{_said(one)} ({_clock(one["at"])}, `{one["command"] or one["tool"]}`)' for one in fresh[:MAX_LINES])
    return (f'Hallazgo del control de la supervisora: {what}. Ocurrió mientras corría esa llamada y ningún encargado de una misión lo '
            f'explica. {who}, así que no sigas por ahí ni lo deshagas a ciegas: pasa ese trabajo a quien lleve una misión. Si no la '
            f'hay, ábrela con `{COMMAND} mission open --goal "<qué>" --source "<orden, spec o hallazgo>" --finish "<resultado que se '
            f'puede mirar>" --worktree <ruta> --branch <rama>` y dile a quien la lleve qué ha quedado hecho. Ha quedado anotado.')


def _clock(moment):
    return time.strftime('%H:%M', time.localtime(moment))


# ------------------------------------------------------------------------------------------------------- what it is told

def news(key, project, now=None):
    """The lines for the watcher of the root. What was found while the mode is `count` is never announced later."""
    checkout = project['checkout']
    look(key, checkout, now)
    path, told = _path(key, '.effects.jsonl'), _path(key, '.told.json')
    seen = util.read_json(told, [])
    seen = seen if isinstance(seen, list) else []
    fresh = [one for one in _lines(path) if one.get('sign') not in seen]
    if not fresh:
        return []
    util.write_json_atomic(told, (seen + [one.get('sign') for one in fresh])[-5000:])        # before they are printed, so never in a loop
    fresh = [one for one in fresh if not one.get('shared')]
    if not fresh or not _denies(checkout):
        return []
    lines = [f'ROOT executed {one["what"]} {one["ref"]}' + (f' +{one["files"] - 1}' if one.get('files', 0) > 1 else '')
             + f' at {_clock(one["at"])}' + (' by somebody unidentified' if one['who'] == carriers.UNKNOWN else '')
             + f': {one["command"] or one["tool"]}' for one in fresh[:MAX_LINES]]
    return lines + ([f'ROOT executed {len(fresh) - MAX_LINES} more: supervisor-lock root-gate --report'] if len(fresh) > MAX_LINES else [])


def round_text(key, since):
    """What the line of the round adds, or ''."""
    found = findings(key, since)
    alone = [one for one in found if not one.get('shared')]
    shared = len(found) - len(alone)
    out = f' Por su efecto, {len(alone)} acciones hechas por ella o por alguien sin identificar: {_said(alone[-1])}.' if alone else ''
    return out + (f' Otras {shared} coinciden con el trabajo de quien lleva una misión, y no se le atribuyen.' if shared else '')


def report_text(key, since):
    return '\n'.join(f'effect {one["what"]}{" (shared)" if one.get("shared") else ""} {_clock(one["at"])} {one["ref"]}: '
                     f'{one.get("command") or one.get("tool")}' for one in findings(key, since))
