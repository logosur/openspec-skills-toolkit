"""What the root did to its project, and what reached the main branch without a mission, by the result (supervision-hierarchy, H53).

`root_gate` reads a call before it runs and stops what it recognises. No list of commands is complete, so this looks at what is
left. Two looks. What changed during a call is a fact; it counts against the root only when nobody else was at work in the project,
or when its command names it. Otherwise the fact says who was there, in the round and the report, and wakes nobody:

  begin(payload, note)   before a call of the proven root that can write and does not only read: where the main branch is. It
                         leaves the mark that the hook after the call asks for in the shell, before it starts Python
  after(payload)         when that call returns: is the main branch in another place, a tag new, or a tracked file changed? When it
                         counts against the root, in `deny` it is told at once
  look(key, checkout)    once in each round: every commit that reached the main branch, here or in the remote itself, and every
                         new tag, that no mission explains. It says what, and accuses nobody
  launched(key, …)       a launch without a mission that `count` let through
  news(key, project)     the lines to print, once each: `ROOT launched` in both modes, `ROOT executed` and `MAIN` in `deny`

What the looks miss: GAPS.md of the change. In <supervisor home>/root-gate: <key>.effects.jsonl, .seen.json, .told.json and
open/<id of the call>.
"""
import json
import os
import re
import time

from . import carriers, util, work_steps

# patterns as text: most of the calls use none, and compiling them costs more than the look
OPEN_ID = r'[\w-]{1,128}'
MAX_LOG, MAX_COMMAND, MAX_LINES, MAX_COMMITS = 2 << 20, 200, 5, 200
MAX_FILES, LOOK_S, NETWORK_S = 10_000, 0.1, 10      # a bigger checkout is left for the round
READS = {'cd', 'sleep', 'tail', 'head', 'cat', 'grep', 'rg', 'echo', 'true', 'false', 'test', '[', '[[', 'date', 'ls', 'wc', 'jq', 'printf',
         'until', 'while', 'read', 'kill', 'pgrep', 'ps', 'stat', 'pwd', 'sort', 'uniq', 'cut', 'tr', 'cloud-tests', 'supervisor-lock',
         'heavy-job'}
READS_OF = {'git': {'fetch', 'status', 'log', 'show', 'diff', 'rev-parse', 'rev-list', 'ls-files', 'ls-remote', 'ls-tree', 'blame', 'grep',
                    'for-each-ref', 'cat-file', 'merge-base', 'describe', 'shortlog'},
            'gh': {'view', 'list', 'watch', 'checks', 'status', 'diff'}, 'openspec': {'list', 'show', 'status', 'validate'}}
SECRET = r"""(?i)((?:\w*(?:token|secret|passw(?:or)?d|api_?key|credential)\w*["']?\s*[=:\s]\s*|bearer\s+|basic\s+)["']?)[^\s"']+"""
URL_SECRET = r'(://)[^/\s@]+@'
ROOTS, LAUNCH, MOVED = ('main', 'file', 'tagged'), 'launch', ('moved', 'tag')
WHAT = {'main': 'se movió la rama principal', 'file': 'cambió un fichero del producto', 'tagged': 'se puso una etiqueta'}
NONE = '0' * 40
PUBLISHES = ('main', 'push', 'merge', 'pr-merge')
TASKS = r'(?:merge|push|tag|release|deploy)(?:$|[:_-])'        # the name of a task that says it
TAG_READS = r'-[ldv]|-n\d*|--(?:list|delete|verify|(?:no-)?contains|(?:no-)?merged|points-at|sort|format)(?:=.*)?'
MAX_OPEN = 16           # the shell after each call goes over the marks, so the ones of calls that never ended do not pile up
QUIET_S = 15 * 60       # a subagent that never said it ended is not there any more


# --------------------------------------------------------------------------------------------------------------- its files

def _path(key, name):
    return os.path.join(util.home(), 'root-gate', re.sub(r'[^\w.-]', '_', str(key)) + name)


def _opened(one):
    return os.path.join(util.home(), 'root-gate', 'open', one) if isinstance(one, str) and re.fullmatch(OPEN_ID, one) else None


def _write_down(key, found):
    """Append the findings that were not there, and return them."""
    signs = {one.get('sign') for one in findings(key)} if found else ()
    fresh = [one for one in found if one['sign'] not in signs]
    if not fresh:
        return []
    path = _path(key, '.effects.jsonl')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if (os.path.getsize(path) if os.path.exists(path) else 0) > MAX_LOG:
        os.replace(path, path + '.1')
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(fd, ''.join(json.dumps(one, ensure_ascii=False) + '\n' for one in fresh).encode('utf-8', 'replace'))
    finally:
        os.close(fd)
    return fresh


def findings(key, since=0):
    out, path = [], _path(key, '.effects.jsonl')
    for name in (path + '.1', path):
        for line in _text_of(name).splitlines():
            try:
                one = json.loads(line)
            except ValueError:
                continue
            if isinstance(one, dict) and (util.num(one.get('at')) or 0) >= since:
                out.append(one)
    return out


def _text_of(path):
    try:
        with open(path, encoding='utf-8', errors='replace') as fh:
            return fh.read()
    except FileNotFoundError:
        return ''


def _clean(text):
    """A command as it is kept: short, in one line and without what looks like a secret."""
    return util.clip(re.sub(URL_SECRET, r'\1…@', re.sub(SECRET, r'\1…', ' '.join(str(text).split()))), MAX_COMMAND)


def _state(key):
    state = util.read_json(_path(key, '.seen.json'), {})
    return state if isinstance(state, dict) else {}


# ------------------------------------------------------------------------------------------------------ before the call

def only_reads(call):
    """True when every command of a call is one that changes nothing, whatever happens while it runs."""
    found = call.found
    return bool(found is not None and found.runs and not found.unread and not found.paths and not found.scripts
                and all(_reads(run.prog, [one or '' for one in run.args]) for run in found.runs))


def _reads(name, args):
    if any(one.startswith('--output') or name == 'sort' and re.match('-[a-zA-Z]*o', one) for one in args):
        return False
    words = [one for one in args if not one.startswith('-')]
    if name == 'supervisor-lock':
        return words[:1] != ['integrate']
    if name == 'heavy-job':
        return words[:1] not in (['run'], ['hold'])
    if name == 'git' and args[:1] == ['-C']:
        words = words[1:]
    if name == 'gh' and words[:1] == ['api']:
        return not any(re.match(r'-[XfF]|--(?:method|input|field|raw-field)', one) for one in args)
    return name in READS or bool(set(words[1:2] if name == 'gh' else words[:1]) & READS_OF.get(name, set()))


def _names_it(call, found):
    """True when the gate read, where a command is run, that it merges, pushes or tags, or a task whose name says it. The word in a
    text, in the name of a file or as an argument of another program says nothing: in doubt, it is a fact."""
    return any(one.action == 'deny' and one.cls in PUBLISHES for one in found or ()) or any(
        _asks(run.prog, [one or '' for one in run.args]) for run in (call.found.runs if call.found is not None else ()))


def _asks(name, args):
    from . import root_gate
    if name == 'gh':
        return [one for one in args if not one.startswith('-')][:2] == ['release', 'create']
    if name == 'git':
        return args[:1] == ['tag'] and any(not one.startswith('-') for one in args[1:]) and not any(re.fullmatch(TAG_READS, one) for one in args[1:])
    if name in ('make', 'gmake', 'just', 'task'):
        tasks = root_gate._targets(args)
    elif name in root_gate.MANAGERS:
        words = [one for one in args if not one.startswith('-')]
        tasks = words[1:2] if words[:1] in (['run'], ['run-script']) else [] if name == 'npm' else words[:1]
    else:
        return False
    return not {'-n', '--dry-run', '--just-print'} & set(args) and any(
        re.match(TASKS, one) and not root_gate.LOOKS.fullmatch(one) for one in tasks)


def begin(payload, note, now=None):
    """Leave the mark of a call of the root that goes ahead. `note`: what `root_gate` found of it (caller, lock, key, call)."""
    path, call, lock = _opened(payload.get('tool_use_id')), note.get('call'), note.get('lock') or {}
    if not path or call is None or note.get('caller') != carriers.ROOT or payload.get('agent_id') or not lock.get('checkout'):
        return ''
    if only_reads(call) or call.found is None and not (call.paths and call.outside(call.paths)):
        return ''
    now, key, checkout = time.time() if now is None else now, note['key'], os.path.realpath(lock['checkout'])
    common = _common(checkout)
    refs = {ref: _value(common, ref) for ref in _mains(common)}
    if 'refs' not in _state(key):
        _first(key, checkout, refs, now)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    _sweep(now, MAX_OPEN - 1)
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump({'key': key, 'checkout': checkout, 'cwd': payload.get('cwd'), 'at': now, 'refs': refs, 'tool': payload['tool_name'],
                   'session': payload.get('session_id'), 'named': _names_it(call, note.get('found')),
                   'command': _clean(payload['tool_input'].get('command') or (call.paths or [''])[0])}, fh)
    return ''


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


def _said(common, ref):
    """What git wrote of the last move of a reference."""
    try:
        with open(os.path.join(common, 'logs', ref), 'rb') as fh:
            fh.seek(max(0, fh.seek(0, os.SEEK_END) - 4096))
            return fh.read().decode('utf-8', 'replace').rstrip().rpartition('\n')[2].partition('\t')[2]
    except OSError:
        return ''


def _main_moves(mark, common):
    """[(reference, new value, its new commits)] of what moved during this call, but what a fetch brought."""
    out, pushed = [], False
    for ref, was in reversed(list(mark['refs'].items())):           # the remote ones first
        value = _value(common, ref)
        if value == was:
            continue
        if ref.startswith('refs/remotes/'):
            if not _said(common, ref).startswith('update by push'):
                continue
            pushed = True
        elif value and not pushed and any(_within(mark['checkout'], value, _value(common, one)) for one in mark['refs']
                                          if one.startswith('refs/remotes/')):
            continue
        new = _log(mark['checkout'], [value], [was] if was else mark['refs'].values()) if value else []
        out.append((ref, value, [one['sha'] for one in new]))
    return out


def _new_tags(mark, common):
    """{tag: commit} of the tags written during this call, without starting git when there is none. A fetch brings them too."""
    since, root = mark['at'] - 0.05, os.path.join(common, 'refs', 'tags')
    if (util.file_mtime(os.path.join(common, 'FETCH_HEAD')) or 0) >= since:
        return {}
    names = [os.path.relpath(os.path.join(top, name), root) for top, _dirs, files in os.walk(root) for name in files
             if not name.endswith('.lock') and (util.file_mtime(os.path.join(top, name)) or 0) >= since]
    tags = _tags(mark['checkout']) if names else {}
    return {name: tags[name] for name in names if name in tags}


def _within(checkout, commit, other):
    return bool(other) and (commit == other or work_steps.git(checkout, 'merge-base', '--is-ancestor', commit, other) is not None)


# ------------------------------------------------------------------------------------------------- what a mission explains

def _log(checkout, tips, without):
    """[{sha, who, at, subject}] of the commits that changed something by themselves: of a merge, the ones that it brought."""
    tips, without = [list(dict.fromkeys(filter(None, some))) for some in (tips, without)]
    if not tips:
        return []
    text = work_steps.git(checkout, 'log', '--no-merges', f'--max-count={MAX_COMMITS}', '--format=%H%x09%ct%x09%ae%x09%at%x09%s', *tips,
                          '--not', *without)
    if text is None:
        raise ValueError(f'the commits of {checkout} cannot be read')
    rows = [line.split('\t', 2) for line in text.split('\n') if line.count('\t') >= 4]
    return [{'sha': sha, 'at': int(at), 'who': who, 'subject': who.split('\t', 2)[2]} for sha, at, who in rows]


def _tips(key, checkout):
    """The commits that the missions of the project hold: the tip of each branch, or the last one read before it was deleted."""
    from . import missions
    common, out = _common(checkout), []
    mains = {ref[len('refs/heads/'):] for ref in _mains(common) if ref.startswith('refs/heads/')}
    for rec in missions.all(key):
        if not rec.get('branch') or rec['branch'] in mains:
            continue
        kept = rec.get('progress') or {}
        out += [_value(common, f'refs/heads/{rec["branch"]}'), kept.get('tip'), *(kept.get('own') or [])[:20]]
    out = list(dict.fromkeys(one for one in out if isinstance(one, str) and re.fullmatch(r'[0-9a-f]{7,64}', one)))
    if not out:
        return []
    known = work_steps.git(checkout, 'rev-list', '--no-walk', '--ignore-missing', *out)
    return (known or '').split()


def _unexplained(key, checkout, commits, without):
    """The ones of these commits that no mission holds, neither themselves nor by what they say or leave: a rebase keeps the author,
    the date and the subject, and a squash the content."""
    tips = _tips(key, checkout) if commits else []
    if not tips:
        return commits
    held = _log(checkout, tips, without)
    shas, who = {one['sha'] for one in held}, {one['who'] for one in held}
    left = [one for one in commits if one['sha'] not in shas and one['who'] not in who]
    same = _same_content(checkout, [one['sha'] for one in left], tips[:40]) if left else ()
    return [one for one in left if one['sha'] not in same]


def _same_content(checkout, commits, tips):
    """The commits whose files are, all of them, in one of those tips as the commit left them."""
    text = work_steps.git(checkout, 'show', '--raw', '--no-abbrev', '--no-renames', '--format=%x00%H', *commits) or ''
    left = {}
    for part in text.split('\0')[1:]:
        sha, *rows = [line for line in part.splitlines() if line]
        left[sha] = {path: head.split()[3] for head, _, path in (row.partition('\t') for row in rows)}
    paths, same = sorted({path for files in left.values() for path in files}), set()
    if len(paths) > 2000:
        return same
    for tip in tips if paths else ():
        rows = (line.partition('\t') for line in (work_steps.git(checkout, 'ls-tree', '-r', tip, '--', *paths) or '').splitlines())
        there = {path: head.split()[2] for head, _, path in rows}
        same |= {sha for sha, files in left.items() if files and all(there.get(path, NONE) == blob for path, blob in files.items())}
    return same


# ------------------------------------------------------------------------------------------------------- tracked files

def _entries(top):
    """How many files the index of a checkout has, without reading it."""
    try:
        with open(os.path.join(work_steps.git_dir(top), 'index'), 'rb') as fh:
            return int.from_bytes(fh.read(12)[8:12], 'big')
    except OSError:
        return 0


def _changed(top, since):
    """The files of the last commit that were written since then and are not as a change of branch left them."""
    if _entries(top) > MAX_FILES:
        return []
    out, since_ns, base = [], int(since * 1e9), top + os.sep
    names = (work_steps.git(top, 'ls-tree', '-r', '--name-only', '-z', 'HEAD') or '').split('\0')[:-1]
    limit = time.monotonic() + LOOK_S           # of the look at the files: a git that is slow to start takes nothing from it
    for n, name in enumerate(names):
        if not n % 512 and time.monotonic() > limit:
            return []
        if _written(base + name) >= since_ns:
            out.append(name)
    head = os.path.join(work_steps.git_dir(top), 'logs/HEAD')
    if out and (util.file_mtime(head) or 0) >= since and re.match(r'checkout:|pull|merge|rebase', _said(work_steps.git_dir(top), 'HEAD')):
        differs = set((work_steps.git(top, 'diff', '--name-only', '-z', 'HEAD') or '').split('\0'))
        out = [one for one in out if one in differs]
    return out


def _written(path):
    """When a file changed last, in nanoseconds; of one that is gone, when its folder did."""
    try:
        return os.lstat(path).st_ctime_ns
    except OSError:
        return os.stat(work_steps.existing(path)).st_ctime_ns


def _tops(mark):
    """The checkout of the project and the one the call was in, unless it belongs to a mission: others work there."""
    from . import missions
    out, cwd = [mark['checkout']], mark.get('cwd')
    here = work_steps.checkout_of(cwd) if isinstance(cwd, str) and cwd else None
    if here and here[0] != mark['checkout'] and _common(here[0]) == _common(mark['checkout']) and not missions.for_worktree(mark['key'], here[0]):
        out.append(here[0])
    return out


# ------------------------------------------------------------------------------------------------------- who else was there

def _others(mark, now):
    """Who else was at work in the project during a call: the carriers that are not gone, the subagents of the root, and the other
    sessions with a live process, which may have left something running."""
    from . import census, missions
    out, since, common = [], mark['at'], _common(mark['checkout'])
    for rec in missions.all(mark['key']):
        if rec.get('state') == missions.OPEN and (rec.get('carrier') or rec.get('pending')):
            found = carriers.state(rec, now)
            if not carriers.gone(rec, now, found) or (util.file_mtime(found.transcript) if found.transcript else 0) >= since:
                out.append(rec['id'])
    for folder in carriers._folders(mark.get('session')):
        for name in sorted(one for one in os.listdir(folder) if one.endswith('.meta.json')):
            path = os.path.join(folder, name)
            log = path[:-len('.meta.json')] + '.jsonl'
            last = max(util.file_mtime(path) or 0, util.file_mtime(log) or 0)
            if last >= since or last >= now - QUIET_S and not (util.read_json(path, {}) or {}).get('finished'):
                out.append(name[:-len('.meta.json')])
    for rec in census.read_json_files(os.path.join(census.cli_dir(), '*.json')):
        cli, cwd = rec.get('sessionId'), rec.get('cwd')
        here = work_steps.checkout_of(cwd) if isinstance(cwd, str) and cwd and cli != mark.get('session') and census.process_alive(rec) else None
        if here and _common(here[0]) == common:
            out.append(f'session {cli}')
    return list(dict.fromkeys(out))[:MAX_LINES]


# --------------------------------------------------------------------------------------------------------- after the call

def after(payload, now=None, free=None):
    """What the hook prints when a call of the root ended, or ''. `free`: the folders where the root writes."""
    path = _opened(payload.get('tool_use_id'))
    mark = util.read_json(path) if path else None
    if not isinstance(mark, dict) or not mark.get('key'):
        return ''
    os.unlink(path)
    now, checkout, found = time.time() if now is None else now, mark['checkout'], []
    call = {'at': round(now, 3), 'who': carriers.ROOT, 'tool': mark['tool'], 'command': mark['command']}
    for ref, value, commits in _main_moves(mark, _common(checkout)):
        found.append(dict(call, what='main', ref=ref, to=value, commits=commits, sign=f'{ref} {value}'))
    for name, sha in _new_tags(mark, _common(checkout)).items():
        found.append(dict(call, what='tagged', ref=name, to=sha, sign=f'tag {name} {sha}'))      # as the look of the round signs it
    for top in _tops(mark):
        names = [one for one in _changed(top, mark['at']) if not _is_free(os.path.join(top, one), checkout, free)]
        if names:
            found.append(dict(call, what='file', ref=names[0], where=top, files=len(names),
                              sign=f'{top} {names[0]} {_written(os.path.join(top, names[0]))}'))
    there = _others(mark, now) if found and not mark.get('named') else []
    fresh = _write_down(mark['key'], [dict(one, there=there) for one in found] if there else found)
    if not fresh or there or not _denies(checkout):
        return ''
    return json.dumps({'hookSpecificOutput': {'hookEventName': payload['hook_event_name'], 'additionalContext': _text(fresh)}})


def _is_free(path, checkout, free):
    from . import settings
    free = [util.home(), os.path.join(checkout, '.claude', 'context', 'supervisor'), *settings.root_write_dirs(checkout)] if free is None else free
    return any(path == one or path.startswith(one + os.sep) for one in map(os.path.realpath, free))


def _denies(checkout):
    from . import root_gate, settings
    return root_gate.mode(settings, cwd=checkout) == root_gate.DENY


def _what(one):
    more = f' y {one["files"] - 1} más' if one.get('files', 0) > 1 else ''
    return f'{WHAT[one["what"]]}: {one["ref"]}{more}'


def _text(fresh):
    from .root_gate import COMMAND
    what = '; '.join(_what(one) for one in fresh[:MAX_LINES])
    return (f'Hallazgo del control de la supervisora, al terminar `{fresh[0]["command"] or fresh[0]["tool"]}`: {what}. La supervisora no '
            f'ejecuta acciones ella misma, así que no sigas por ahí ni lo deshagas a ciegas: pasa ese trabajo a quien lleve una misión. Si '
            f'no la hay, ábrela con `{COMMAND} mission open --goal "<qué>" --source "<orden, spec o hallazgo>" --finish "<resultado que se '
            f'puede mirar>" --worktree <ruta> --branch <rama>` y dile a quien la lleve qué ha quedado hecho. Si no lo ha hecho esta '
            f'llamada, di quién ha sido. Ha quedado anotado.')


def launched(key, tool, given, now):
    """A launch without a mission that the mode let through."""
    said = _clean(given.get('description') or given.get('title') or given.get('taskId') or '')
    _write_down(key, [{'at': round(now, 3), 'what': LAUNCH, 'ref': tool.rsplit('__', 1)[-1], 'command': said, 'sign': f'{LAUNCH} {now}'}])


# ------------------------------------------------------------------------------------------------------- once in each round

def _first(key, checkout, refs, now):
    util.write_json_atomic(_path(key, '.seen.json'), {'from': now, 'refs': refs, 'tags': _tags(checkout)})


def _tags(checkout):
    """{tag: commit} of this repository."""
    text = work_steps.git(checkout, 'for-each-ref', 'refs/tags', '--format=%(refname:lstrip=2) %(objectname) %(*objectname)')
    return {line.split(' ')[0]: line.split()[-1] for line in (text or '').splitlines()}


def _network(checkout, *args):
    """The output of a git command that asks the remote, or None. It never asks anybody for a password."""
    import subprocess
    env = {name: value for name, value in os.environ.items() if not name.startswith('GIT_')}
    env.update(GIT_TERMINAL_PROMPT='0', GIT_ASKPASS='true', SSH_ASKPASS='true', GIT_OPTIONAL_LOCKS='0')
    try:
        done = subprocess.run(['git', '-C', checkout, '-c', 'gc.auto=0', '-c', 'maintenance.auto=false', *args], capture_output=True, stdin=subprocess.DEVNULL, timeout=NETWORK_S, env=env,
                              start_new_session=True)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.decode('utf-8', 'replace') if done.returncode == 0 else None


def _remote(checkout, refs):
    """({main branch: commit}, {tag: commit}) as the remote has them now, with the commits brought here and no reference moved;
    (None, None) when it does not answer, and empty when there is none."""
    if 'origin' not in (work_steps.git(checkout, 'remote') or '').split():
        return {}, {}
    names = [f'refs/heads/{ref.split("/", 3)[3]}' for ref in refs if ref.startswith('refs/remotes/origin/')]
    text = _network(checkout, 'ls-remote', 'origin', *names, 'refs/tags/*')
    if text is None:
        return None, None
    mains, tags = {}, {}
    for line in text.splitlines():
        sha, _, ref = line.partition('\t')
        if ref in names:
            mains[ref] = sha
        elif ref.startswith('refs/tags/'):
            tags[ref[len('refs/tags/'):].replace('^{}', '')] = sha              # the commit of an annotated one comes after it
    missing = [ref for ref, sha in mains.items() if work_steps.git(checkout, 'cat-file', '-e', sha) is None]
    if missing and _network(checkout, 'fetch', '-q', '--refmap=', '--no-tags', '--no-write-fetch-head', 'origin', *missing) is None:
        return None, None
    return mains, tags


def look(key, checkout, now=None, every=0):
    """Write down and return what reached the main branch and the tags since the last look and no mission explains."""
    now, checkout, state = time.time() if now is None else now, os.path.realpath(checkout), _state(key)
    common = _common(checkout)
    refs = {ref: _value(common, ref) for ref in _mains(common)}
    if 'refs' not in state:
        _first(key, checkout, refs, now)
        state = _state(key)
    if now - (state.get('looked') or 0) < every:
        return []
    mains, far = _remote(checkout, refs)
    said = {sha for one in findings(key) if one.get('what') == 'main' for sha in one.get('commits') or ()}      # by the look after a call
    was = set(filter(None, [*state['refs'].values(), *(state.get('remote') or {}).values()]))
    before = _here(checkout, was)
    new = _log(checkout, [*refs.values(), *(mains or {}).values()], before)
    if len(before) < len(was):                      # git threw away where the last look was: then, by the hour
        new = [one for one in new if one['at'] >= int(state.get('looked') or state['from'])]
    if 'remote' not in state:                       # what was published before the first look and never brought here is old
        new = [one for one in new if one['at'] >= int(state['from'])]
    alone, found = [one['sha'] for one in _unexplained(key, checkout, new, before)], []
    works = [one['sha'] for one in new if one['sha'] not in alone][:MAX_LINES]
    for one in new:
        if one['sha'] in alone and one['sha'] not in said:
            found.append({'at': round(now, 3), 'what': 'moved', 'ref': one['sha'][:12], 'command': _clean(one['subject']), 'sign': one['sha']})
            # a version or a change log written on top of the work of a mission, in the same integration
            if any(_within(checkout, work, one['sha']) for work in works):
                found[-1]['there'] = ['the integration of a mission']
    tags, known = {**(far or {}), **_tags(checkout)}, state.get('tags') or {}
    fresh = {name: sha for name, sha in tags.items() if known.get(name) != sha}
    if 'remote' not in state:
        fresh = {name: sha for name, sha in fresh.items() if name not in (far or {}) or name in _tags(checkout)}
    for name, sha in list(fresh.items())[:MAX_COMMITS]:
        brought = (work_steps.git(checkout, 'rev-parse', '-q', '--verify', f'{sha}^2') or sha).strip()      # of a merge, its branch
        one = (_log(checkout, [brought], [brought + '^@']) if _here(checkout, [brought]) else None) or [{'sha': sha, 'who': '', 'subject': ''}]
        if _unexplained(key, checkout, one[:1], []):
            found.append({'at': round(now, 3), 'what': 'tag', 'ref': name, 'command': f'{sha[:12]} {_clean(one[0]["subject"])}'.strip(),
                          'sign': f'tag {name} {sha}'})
    out = _write_down(key, found)
    state.update(refs=refs, tags={**known, **tags}, looked=now, unread=mains is None, failed=None)
    if mains is not None:
        state['remote'] = mains
    util.write_json_atomic(_path(key, '.seen.json'), state)
    _sweep(now)
    return out


def _here(checkout, commits):
    commits = [one for one in commits if one]
    return (work_steps.git(checkout, 'rev-list', '--no-walk', '--ignore-missing', *commits) or '').split() if commits else []


def _sweep(now, most=MAX_OPEN):
    """Throw away the marks of the calls that never ended: the old ones, and the oldest when there are more than `most`."""
    try:
        with os.scandir(os.path.join(util.home(), 'root-gate', 'open')) as found:
            marks = sorted(((one.stat().st_mtime, one.path) for one in found), reverse=True)
        for n, (at, path) in enumerate(marks):
            if n >= most or at < now - 86400:
                os.unlink(path)
    except OSError:
        pass


# ------------------------------------------------------------------------------------------------------- what it is told

def news(key, project, now=None, every=0):
    """The lines for the watcher of the root. What was found while the mode is `count` is never announced later, but the launches."""
    checkout = project['checkout']
    try:
        look(key, checkout, now, every)
    except Exception as exc:        # pylint: disable=broad-except  # what is written down already is told all the same
        util.hook_log('hook-errors.log', f'root-effects look of {key}: {exc!r}')
        util.write_json_atomic(_path(key, '.seen.json'), dict(_state(key), failed=f'{type(exc).__name__}: {util.clip(str(exc), 120)}'))
    path = _path(key, '.told.json')
    seen = util.read_json(path, [])
    seen = seen if isinstance(seen, list) else []
    fresh = [one for one in findings(key) if one.get('sign') not in seen]
    if not fresh:
        return []
    from . import cloud        # lazily: cloud imports the modules that look at the sessions
    util.write_json_atomic(path, seen)        # what cannot be written is not told, or it would come in a loop
    cloud.once_out(lambda: util.write_json_atomic(path, (seen + [one.get('sign') for one in fresh])[-5000:]))
    denies = _denies(checkout)
    lines = [_line(one) for one in _moves(fresh) if (denies or one.get('what') == LAUNCH) and not one.get('there')]
    return lines[:MAX_LINES] + ([f'ROOT {len(lines) - MAX_LINES} more: supervisor-lock root-gate --report'] if len(lines) > MAX_LINES else [])


def _moves(found):
    """One for each move: the main branch here and the same commit in the remote are one thing that happened. The first one that was
    written down stays, which is the one of the remote: it says that the commit was published."""
    out = {}
    for one in found:
        out.setdefault((one['what'], one.get('to') or one['sign']), one)
    return list(out.values())


def _line(one):
    what, hour = one.get('what'), time.strftime('%H:%M', time.localtime(one['at']))
    if what == LAUNCH:
        return f'ROOT launched without a mission {one["ref"]} at {hour}: {one["command"] or "-"}'
    there = f' (there too: {", ".join(one["there"])})' if one.get('there') else ''
    if there and what in ROOTS:
        fact = {'main': f'moved to {one.get("to", "")[:12]}', 'tagged': f'tag {one["ref"]} put'}.get(what, f'checkout changed, {one["ref"]}')
        return (f'MAIN {fact} at {hour} while the root ran: '
                f'{one["command"] or one["tool"]}{there}')
    if what == 'moved':
        return f'MAIN moved without a mission: {one["ref"]} {one["command"]}{there}'
    if what == 'tag':
        return f'MAIN tag {one["ref"]} without a mission: {one["command"]}'
    return (f'ROOT executed {"tag" if what == "tagged" else what} {one["ref"]}' + (f' +{one["files"] - 1}' if one.get('files', 0) > 1 else '')
            + f' at {hour}: {one["command"] or one["tool"]}')


def round_text(key, since, checkout=None):
    """What the line of the round adds, or ''."""
    found = findings(key, since)
    its, beside = _moves(one for one in found if one.get('what') in ROOTS and not one.get('there')), [one for one in found if one.get('there')]
    moved = [one for one in found if one.get('what') in MOVED and not one.get('there')]
    out = f' Por su efecto, {len(its)} acciones hechas por ella: {_what(its[-1])}.' if its else ''
    if moved:
        out += (f' A la rama principal o a las etiquetas han llegado {len(moved)} cambios que ninguna misión explica, el último '
                f'{moved[-1]["ref"]} «{moved[-1]["command"]}»: di de quién son, o abre la misión que faltaba.')
    if beside:
        # the publications first, so that a long list leaves out files before them; the newest of each
        facts = [_line(one) for one in sorted(_moves(beside), key=lambda one: (one['what'] == 'file', -one['at']))]
        files = [_line(one) for one in _moves(beside) if one['what'] == 'file'][-1:]
        shown = facts if len(facts) <= MAX_LINES else facts[:MAX_LINES - len(files)] + files
        out += f' Con otros trabajando a la vez, sin culpar a nadie, {len(facts)}: {"; ".join(shown)}.'
        if len(facts) > len(shown):
            out += f' Faltan aquí {len(facts) - len(shown)}: están en `supervisor-lock root-gate --report`.'
    if _state(key).get('failed'):
        out += f' No se ha podido mirar lo que ha llegado a la rama principal ({_state(key)["failed"]}): no lo des por limpio.'
    if _state(key).get('unread'):
        out += ' El remoto no ha contestado: lo publicado allí no se ha mirado.'
    if checkout and _entries(checkout) > MAX_FILES:
        out += ' El repositorio es grande: los ficheros no se miran en cada llamada, solo lo que llega a la rama principal.'
    return out


def report_text(key, since):
    return '\n'.join(f'effect {_line(one)}' for one in findings(key, since))
