"""The sessions: those of the application that are not archived, those of the command line whose process lives, and a
supervision whose session is gone. Facts only: each one is looked at in its own transcript, never in what it says.

A ref of `find` says `id`, `cwd`, `project` (main checkout) and `lock` (the supervision it holds, or None)."""
import contextlib
import glob
import importlib.machinery
import importlib.util
import io
import os
import re

from ... import appindex, backlog, census, human_turns, lock as lock_mod, projects, providers, revival, settings, stalls, transcripts, util, waits
from .. import steps
from . import Thing

NAME = 'sessions'
ENDS_AT_ONCE = ('Read', 'Grep', 'Glob', 'LS', 'Edit', 'Write', 'MultiEdit', 'NotebookEdit', 'TodoWrite')
PERSON = ('AskUserQuestion', 'ExitPlanMode')
SHELL_WAITS = ('Bash',) + stalls.WAIT_TOOLS
OWN_COMMANDS = re.compile(r'supervisor-lock(?![\w-]).*?(?<![\w-])wait', re.S)     # the watchers of the toolkit
LABEL_WORDS = 6
SECRETLIKE = re.compile(r'=|://[^/]*@|^(?=.*\d)(?=.*[A-Za-z])[A-Za-z0-9_+/.-]{24,}$')


# ---------------------------------------------------------------- what exists

def _newest(records, key, rank):
    out = {}
    for rec in records:
        sid = key(rec)
        if sid and (sid not in out or rank(rec) > rank(out[sid])):
            out[sid] = rec
    return out


def _app_records(only):
    """The records of the application that are not archived. With `only` just those of these ids, without opening the
    thousands of the others: an id of the application is the name of its file."""
    if only is None:
        return census.read_json_files(census.app_glob(), live_only=True)
    folder = os.path.dirname(census.app_glob())
    found = []
    for sid in only:
        if str(sid).startswith('local_'):
            found.extend(census.read_json_files(os.path.join(folder, glob.escape(sid) + '.json'), live_only=True))
        else:
            found.extend(r for path in appindex.may_carry(sid, census.app_glob())
                         for r in census.read_json_files(glob.escape(path), live_only=True)
                         if r.get('cliSessionId') == sid)
    return found


def find(ctx, supervisors_only=False):
    locks = {o['session_id']: o for o in lock_mod.all_lock_files() if o.get('session_id')}
    apps = _newest(_app_records(set(locks) if supervisors_only else None), lambda r: r.get('sessionId'),
                   lambda r: util.num(r.get('lastActivityAt')) or 0)
    clis = _newest((dict(r, _live=census.process_alive(r))
                    for r in census.read_json_files(os.path.join(census.cli_dir(), '*.json'))),
                   lambda r: r.get('hostSessionId') or r.get('sessionId'),
                   lambda r: (r['_live'], util.num(r.get('updatedAt')) or 0))
    ids = set(apps) | set(locks)
    if not supervisors_only:
        ids |= {sid for sid, rec in clis.items() if rec['_live'] and not _archived(sid)}
    # a lock may name the id of the conversation of a session that is listed under the id of the application
    other = {r.get('cliSessionId'): sid for sid, r in apps.items()}
    other.update({r.get('sessionId'): sid for sid, r in clis.items()})
    for held in list(locks):
        if held not in apps and held not in clis and other.get(held) in ids:
            locks[other[held]] = locks.pop(held)
            ids.discard(held)
    mailboxes = {o.get('mailbox') for o in lock_mod.all_lock_files()} - {None}
    return [dict(ref, questions=ref['id'] in mailboxes or ref['cli'] in mailboxes
                 or revival.is_questions_title(ref['title']))
            for ref in (_ref(ctx, sid, apps.get(sid), clis.get(sid), locks.get(sid)) for sid in sorted(ids))
            if ref is not None]


def _archived(sid):
    """An application session that is not among the open ones and has a record: it was archived."""
    if not str(sid).startswith('local_'):
        return False
    pattern = os.path.join(os.path.dirname(census.app_glob()), glob.escape(sid) + '.json')
    records = list(census.read_json_files(pattern))
    return bool(records) and all(r.get('isArchived') for r in records)


def _ref(ctx, sid, app, cli, owner):
    app, cli = app or {}, cli or {}
    live = bool(cli.get('_live'))
    cwd = (cli.get('cwd') if live else None) or app.get('cwd') or cli.get('cwd') or (owner or {}).get('checkout') or ''
    conversation = (cli.get('sessionId') if live else None) or app.get('cliSessionId') or cli.get('sessionId')
    if _asleep(owner, sid, cwd, conversation):
        return None                 # the developer ordered it left asleep: never a row
    project = (owner or {}).get('checkout')
    if not project:
        project = _checkout(ctx, cwd if os.path.isdir(cwd) else app.get('originCwd') or cwd)
    return {'id': sid, 'cwd': cwd, 'project': project, 'lock': owner, 'live': live,
            'pid': cli.get('pid') if live else None,
            'cli': conversation,
            'title': app.get('title') or cli.get('name') or (owner or {}).get('title') or '',
            'gone': bool(owner) and not live and not app}


def _checkout(ctx, cwd):
    if cwd not in ctx.commons:
        try:
            with contextlib.redirect_stderr(io.StringIO()):     # a folder outside git is said aloud by `resolve`
                ctx.commons[cwd] = projects.resolve(cwd)['checkout'] if os.path.isdir(cwd) else cwd
        except SystemExit:
            ctx.commons[cwd] = cwd
    return ctx.commons[cwd]


def _asleep(owner, sid, cwd, conversation):
    try:
        from ... import asleep      # another change: without it nothing is asleep
    except ImportError:
        return False
    if owner and asleep.lock(owner):
        return True
    return bool(hasattr(asleep, 'holds') and asleep.holds(sid, cwd, ids=[conversation] if conversation else []))


# ---------------------------------------------------------------- one session

def _he_is_there(path, now):
    """Whether the developer typed in that transcript within `presence_min`. One that cannot be told is not taken for
    him: the alarm is raised."""
    window = settings._load_raw('supervision', {}).get('presence_min', 20) * 60
    try:
        return human_turns.last_proven_human_input(path, now - window) is not None
    except (OSError, TimeoutError):
        return False


def measure(ref, ctx):
    owner, pid, project = ref['lock'], ref['pid'], ref['project']
    watcher = _watcher(ctx, ref) if owner else None
    marks = {'alive': ref['live'], 'watcher': watcher, 'paused': bool(providers.pause_of(project)),
             'standby': providers.machine_standby(), 'questions': ref.get('questions', False)}
    if owner:
        marks.update(scope=owner.get('subproject'), on_guard=backlog.on_guard(owner),
                     heartbeat=util.parse_ts(owner.get('heartbeat')))
    evidence = {'app_session': ref['id'] if ref['id'].startswith('local_') else None, 'cli_session': ref['cli'],
                'pid': pid, 'pid_started': census.proc_start(pid) if pid else None, 'last_step': None,
                'open_order': None, 'watcher': {'pid': watcher} if watcher else None, 'limit_until': None,
                'background': []}
    thing = Thing(id=f"session:{ref['id']}", kind='supervisor' if owner else 'session', state='rest',
                  label=util.clip(ref['title'], 80), folder=ref['cwd'], project=project, marks=marks, evidence=evidence)
    if ref['gone']:
        thing.state = 'vacant'
        return thing
    path = transcripts.session_files(ref['cli'], ref['cwd'])[0]
    if path is None:
        if owner:
            thing.error = 'transcript not found'
        return thing
    turn = ctx.commons.get(path) or steps.read(path, ctx.now, whole_closed=bool(owner))   # read once in a look
    ctx.commons[path] = turn
    if turn is None:
        thing.error = 'transcript could not be read'
        return thing
    _facts(thing, turn, ctx, ref)
    if ctx.brief:
        evidence['background'] = None
        return thing
    if _he_is_there(path, ctx.now):
        marks['owner_present'] = True                  # nobody is told about a session he is writing in
    evidence['background'] = _background(ctx, ref) if pid else []
    if turn.open and thing.state == 'turn':
        thing.waits = _waits(ctx, ref, path, turn)
    return thing


def _facts(thing, turn, ctx, ref):
    marks, evidence = thing.marks, thing.evidence
    step, product = turn.last_step, turn.last_product
    thing.started = turn.started_at if turn.open else None
    thing.step_at = step.at if step else None
    thing.product_at = product.at if product else None
    marks.update(ended_at=turn.ended_at, repeats=turn.repeats if turn.open else 0)
    evidence['last_step'] = {'at': step.at, 'kind': step.kind} if step else None
    order = turn.pending[-1] if turn.open and turn.pending else None
    running = False
    if order:
        running = bool(order.command) and order.command.strip() in {c.strip() for _, c in _commands(ctx, ref['pid'])}
        evidence['open_order'] = {'kind': order.kind, 'since': order.at, 'has_process': running}
    if not turn.open:
        if turn.api_error and turn.api_error[1] == 'rate_limit':
            until = _renewal(turn.api_error[2], turn.api_error[0])
            thing.state, thing.waits = 'limit', [{'kind': 'limit', 'until': until}]
            evidence['limit_until'] = until
    elif not ref['live']:
        thing.state = 'dead'
        thing.step_at = turn.last_at
    elif any(o.kind in PERSON or o.kind.startswith(transcripts.HUMAN_TOOLS) for o in turn.pending):
        thing.state = 'dialog'
        marks['pending_since'] = order.at
    elif order and not running and (order.kind in ENDS_AT_ONCE
                                    or order.kind == 'Bash' and stalls.kind_of('Bash', {'command': order.command}, 0)[0] == 'read'):
        thing.state = 'approval'
        marks['pending_since'] = order.at
    else:
        thing.state = 'turn'


def _renewal(text, stamp):
    """When the account has usage again, by the reader of the message that `session-nudge` already has."""
    try:
        path = os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'session-nudge')
        loader = importlib.machinery.SourceFileLoader('session_nudge_for_inventory', os.path.realpath(path))
        module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(module)
        return module.reset_epoch(text, stamp)
    except Exception:
        return None


def _commands(ctx, pid):
    """The background and foreground shell commands below a session, without the watchers of the toolkit."""
    if not pid:
        return []
    return [(p, c) for p, c in waits.commands_under(ctx.snap, pid) if not OWN_COMMANDS.search(c)]


def _watcher(ctx, ref):
    """The pid of a live `supervisor-lock wait` for this supervisor, or None."""
    ids = {ref['id'], ref['cli']} - {None}
    wanted = {f'{flag}={i}' for flag in ('--owner', '--exclude') for i in ids}
    for pid, proc in sorted(ctx.snap.procs.items()):
        argv = proc['argv']
        if 'wait' in argv and any(os.path.basename(a) == 'supervisor-lock' for a in argv) and any(
                a in wanted or a in ('--owner', '--exclude') and argv[n + 1:n + 2] and argv[n + 1] in ids
                for n, a in enumerate(argv)):
            return pid
    return None


def label_of(command):
    """The program and its first words. An option and what follows it, and what looks like a key, are dropped."""
    text = stalls.LEAD.sub('', command) or command
    words, skip = [], False
    for word in text.split():
        if word in ('|', '&&', '||', ';', '>', '>>', '<', '2>&1', '&') or len(words) >= LABEL_WORDS:
            break
        if word.startswith('-'):
            skip = '=' not in word
            continue
        if skip or SECRETLIKE.search(word):
            skip = False
            continue
        words.append(word)
    return ' '.join(words)


def _helpers(ctx, ref):
    """[(thread, step_at)] of the helpers of a session that have not ended."""
    row = {'cli': ref['cli'], 'cwd': ref['cwd']}
    out = []
    for thread in stalls.threads(row, ctx.now, with_main=False):
        turn = steps.read(thread['path'], ctx.now)
        step = turn.last_step.at if turn and turn.last_step else turn.started_at if turn else None
        out.append((thread, step))
    return out


def _background(ctx, ref):
    """What would be lost if the process of the session ended; None when it could not be read."""
    try:
        out = []
        for pid, command in _commands(ctx, ref['pid']):
            start = census.proc_start(pid)
            out.append({'row': f'command:{pid}:{start}', 'kind': 'command', 'label': label_of(command),
                        'folder': ctx.snap.cwd(pid), 'pid': pid, 'pid_started': start, 'step_at': None})
        for thread, step in _helpers(ctx, ref):
            out.append({'row': f"helper:{thread['agent']}", 'kind': 'helper', 'label': thread['title'],
                        'folder': ref['cwd'], 'pid': None, 'pid_started': None, 'step_at': step})
        return out
    except Exception:
        return None


def _waits(ctx, ref, path, turn):
    """What the open turn is waiting for, as far as something of it can be seen running: facts, not a verdict."""
    out = []
    pending = turn.pending
    for order in pending:
        if order.kind in stalls.AGENT_TOOLS or order.kind in stalls.WAIT_TOOLS:
            out.extend({'kind': 'helper', 'since': order.at, 'step_at': step} for _, step in _helpers(ctx, ref))
            break
    waiting = [o for o in pending if o.kind in SHELL_WAITS] or \
        ([turn.last_order] if not pending and turn.last_order and turn.last_order.wait else [])
    if not waiting:
        return out
    # The orders the turn waits in, already read: `stalls.scan` would read and weigh every order of a long turn again.
    calls = [{'kind': 'wait' if o.wait else 'open', 'command': o.command} for o in waiting]
    scan = {'calls': calls, 'pending': calls if pending else []}
    state, words = stalls.activity({'path': path, 'scan': scan}, {'cli': ref['cli'], 'cwd': ref['cwd']},
                                   ctx.machine, ctx.now)
    if state:
        started = [ctx.snap.procs[p]['start'] for p, _ in _commands(ctx, ref['pid'])]
        # how old what is awaited is: its oldest process, or without one the last new thing the turn did
        since = min(started) if started else turn.last_step.at if turn.last_step else turn.started_at
        out.append({'kind': state, 'since': since, 'words': words})
    return out
