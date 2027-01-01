"""Session recycling, detector: which sessions of a supervision are due for a fresh context, and whether it may run now.

A long-lived session re-reads its whole conversation on every cold wake. The detector decides per session of a lock
(owner, questions, closing session, children behind `roles`) whether a trigger of D3 fired in its current episode and the
saving over a fresh context reaches the role's minimum (`due`), and whether any blocker of D5 holds (`runnable`). It only
reads: applying a recycle is `recycle_apply`, the baton is `baton`. Off by default (`recycle.enabled`): with it off no
function here reads a transcript, writes a file or changes an exit code.

Triggers, in report order: T1 long idle ahead, T2 rotation ahead (only through `--usage-pct`), T3 cycle boundary, T4
compactions, T5 big after compaction, T6 age, T7 context ceiling. Each fires once per episode: `served` in the state is
the episode a recycle already answered.
"""
import contextlib
import fcntl
import glob
import json
import os
import re
import subprocess
import sys
import time

from . import (backlog, recycle_apply, recycle_report, recycle_unseen, census, ctxread, developer, lock as lock_mod, projects,
               providers, rc, settings, titles, transcripts, util)
from helper_policy import CLOSER, retired_of   # scripts/lib: settings puts it on the path

TRIGGERS = ('T1', 'T2', 'T3', 'T4', 'T5', 'T6', 'T7')
EXIT_RUNNABLE = 1
EXIT_HELD = 10
GIT_STATE = ('MERGE_HEAD', 'rebase-merge', 'rebase-apply', 'CHERRY_PICK_HEAD', 'REVERT_HEAD')
FLIGHT_TYPES = re.compile(r'deploy|despliegue|install|instal|merge|integra', re.I)
WAITED_TYPES = re.compile(r'heavy|cloud|nube|suite|test|build|e2e|compil', re.I)
FLIGHT_FINAL = re.compile(r'^\W*(hecho|ok|done|terminad|fallid|failed|error|cancelad|abortad|cerrad|completad|n/?a|-)', re.I)
CHILD = titles.CHILD_ROLE


def cfg():
    return settings.RECYCLE


def enabled():
    return bool(cfg()['enabled'])


# ----------------------------------------------------------------------------------------------------------- state

def state_path():
    return os.path.join(util.home(), 'recycle-state.json')


def marker_dir():
    return os.path.join(util.home(), 'recycle')


def marker_path(sid):
    return os.path.join(marker_dir(), re.sub(r'[^A-Za-z0-9_.-]', '_', str(sid)) + '.json')


def read_marker(sid):
    data = util.read_json(marker_path(sid), {})
    return data if isinstance(data, dict) else {}


def state_load():
    data = util.read_json(state_path(), {})
    data = data if isinstance(data, dict) else {}
    for field in ('locks', 'sessions'):
        if not isinstance(data.get(field), dict):
            data[field] = {}
    return data


@contextlib.contextmanager
def state_locked():
    """The detector's state under its own flock for the whole read-modify-write; yields the data to change in place."""
    os.makedirs(util.home(), exist_ok=True)
    with open(state_path() + '.lock', 'a') as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            data = state_load()
            before = json.dumps(data, sort_keys=True)
            yield data
            if json.dumps(data, sort_keys=True) != before:
                util.write_json_atomic(state_path(), data)
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def phase_class(lock):
    return 'guard' if backlog.on_guard(lock) else 'cycle'


def observe_lock(data, lock, now):
    """Track the lock's guard/cycle changes: each change is a cycle boundary (T3) and starts a guard stretch (T1)."""
    entry = data['locks'].setdefault(lock['key'], {})
    current = phase_class(lock)
    if entry.get('phase_class') is None:
        entry.update(phase_class=current, phase_since=now, cycle_seq=0)
    elif entry['phase_class'] != current:
        entry.update(phase_class=current, phase_since=now, cycle_seq=int(entry.get('cycle_seq') or 0) + 1)
    return entry


def observe_ceiling(entry, ctx, ceiling):
    """T7 episodes: a reading at or above the ceiling after one below (or the first one ever) opens a new episode."""
    if not ceiling or ctx is None:
        return
    if ctx >= ceiling:
        if not entry.get('above'):
            entry['above'] = True
            entry['t7_seq'] = int(entry.get('t7_seq') or 0) + 1
    else:
        entry['above'] = False


# ---------------------------------------------------------------------------------------------------------- sessions

def lock_sessions(lock, only=None):
    """[(role, local id)] of the sessions of the lock that have a live app record, restricted to the enabled roles (and
    to the ids of `only`, whose app records alone are then read)."""
    records = titles.app_records(list(only) if only is not None else None)
    wanted = set(cfg()['roles'])
    return [(role, sid) for role, sid in rc.sessions_of(lock, records)
            if role in wanted and (only is None or sid in only)], records


def role_of(lock, sid):
    """The role of a session of the lock (any role, enabled or not), else None."""
    for role, other in rc.sessions_of(lock, titles.app_records([sid])):
        if other == sid:
            return role
    return None


def cli_record(sid):
    """The CLI session file of the live process of a session (pid alive), else None."""
    best = None
    for rec in census.read_json_files(os.path.join(census.cli_dir(), '*.json')):
        if (rec.get('hostSessionId') or rec.get('sessionId')) == sid and census.pid_alive(rec.get('pid')):
            best = rec
    return best


def cli_pid(sid):
    """Pid of the live CLI process of a session (its CLI session file), else None."""
    rec = cli_record(sid)
    return rec.get('pid') if rec else None


SUBAGENT_SLACK_S = 5


def running_subagents(rec):
    """Names of the subagents of the session's live CLI process that have not finished (review defect 6).

    A subagent runs inside the CLI process. Its `<transcripts>/<cli id>/subagents/agent-<id>.meta.json` gets
    `"finished": true` when it stops, foreground or background (observed on 800 metas). A meta without it is running
    only if the current process wrote it: one last written before the process started died with an older process (a
    restart, an account switch). No live process, no running subagent."""
    if not rec or not isinstance(rec.get('sessionId'), str):
        return []
    cli = rec['sessionId']
    main, _ = transcripts.session_files(cli, rec.get('cwd'))
    base = os.path.dirname(main) if main else os.path.join(transcripts.projects_dir(), transcripts.slug_of(rec.get('cwd')))
    started = (util.num(rec.get('startedAt')) or 0) / 1000
    out = []
    for meta_path in sorted(glob.glob(os.path.join(glob.escape(base), glob.escape(cli), 'subagents', 'agent-*.meta.json'))):
        meta = util.read_json(meta_path, {})
        if not isinstance(meta, dict) or meta.get('finished') is True:
            continue
        log = meta_path[:-len('.meta.json')] + '.jsonl'
        last = max(util.file_mtime(meta_path) or 0, util.file_mtime(log) or 0)
        if started and last < started - SUBAGENT_SLACK_S:
            continue
        out.append(os.path.basename(meta_path)[:-len('.meta.json')])
    return out


def in_flight_sources(sid, path):
    """[description] of the work in flight of a session that its own process reports: its shell children other than its
    watcher and the asking command, a subagent call without its result in the transcript tail, a running subagent."""
    rec = cli_record(sid)
    found = []
    if rec and rec.get('pid'):
        found += [f'shell {line[:60]}' for line in shell_children(rec['pid'], ('supervisor-lock wait',))]
    if open_subagent(path):
        found.append('subagent call without result')
    found += [f'subagent {name}' for name in running_subagents(rec)]
    return found


def rows_by_id(project):
    return {r['id']: r for r in census.collect_sessions(project, False, {}, activity=True)}


def baseline_of(sid):
    """Epoch of the last applied recycle of the session (the start of its current context), else None."""
    stamp = util.num(read_marker(sid).get('applied_at'))
    return stamp


# ---------------------------------------------------------------------------------------------------------- triggers

def fired_triggers(role, facts, entry, sess, lock, now, usage_pct=None, wait_timeout=None):
    """{trigger: episode key} of the triggers that fired for a session in its current episode (served ones excluded)."""
    c = cfg()
    info, ctx = facts.get('info'), facts.get('ctx')
    out = {}
    ttl_s = c['cache_ttl_min'] * 60
    if role == 'supervisor':
        if phase_class(lock) == 'guard':
            out['T1'] = f'guard:{int(entry.get("phase_since") or 0)}'
        elif wait_timeout is not None and wait_timeout > ttl_s:
            out['T1'] = 'wait'
    elif facts.get('idle_s') is not None and facts['idle_s'] >= c['helper_idle_min'] * 60 and facts.get('status') != 'busy':
        out['T1'] = f'idle:{int(facts.get("last_activity") or 0)}'
    if usage_pct is not None and usage_pct >= c['rotation_usage_pct']:
        out['T2'] = f'usage:{int(now // 18000)}'
    if role == 'supervisor' and c['cycle_boundary'] and int(entry.get('cycle_seq') or 0) > 0:
        out['T3'] = f'cycle:{int(entry["cycle_seq"])}'
    base = baseline_of(facts['sid'])
    if info is not None:
        since = ctxread.compactions_since(info, base)
        # the episode is named by the summary's own stamp, not by the time the compaction is counted at: what a recycle
        # already answered (`served`) and the Stop-block count of an episode keep matching
        stamps = info['compaction_stamps']
        last = max(stamps) if stamps else None
        if since >= c['after_compactions']:
            out['T4'] = f'compact:{int(last or 0)}'
        if since >= 1 and info.get('post_compact') is not None and info['post_compact'] >= c['post_compact_tokens']:
            out['T5'] = f'compact:{int(last or 0)}'
    if c['max_age_h'] > 0 and facts.get('born') is not None:
        age = now - (base or facts['born'])
        if age >= c['max_age_h'] * 3600:
            out['T6'] = f'age:{int(age // 86400)}'
    ceiling = c['max_context_tokens']
    if ceiling and ctx is not None and ctx >= ceiling:
        out['T7'] = f'ceiling:{int(sess.get("t7_seq") or 0)}'
    served = sess.get('served') if isinstance(sess.get('served'), dict) else {}
    return {t: k for t, k in out.items() if served.get(t) != k or k == 'wait'}


def saving_of(role, ctx, reloaded=None):
    """Tokens a fresh context would spare: against what this session held once reloaded after its last recycle, the floor
    it cannot go below; without that measurement, against the configured estimate of a fresh one."""
    c = cfg()
    fresh = reloaded if reloaded is not None else \
        c['fresh_base_tokens'] + c['pickup_tokens'].get(role, c['pickup_tokens']['child'])
    return ctx - fresh


# ---------------------------------------------------------------------------------------------------------- blockers

def open_git(root):
    """{checkout: [names of git's state files]} of every checkout of the repository at `root` that has a merge, rebase,
    cherry-pick or revert in progress; None when its checkouts cannot be listed."""
    if not root or not os.path.isdir(root):
        return None
    try:
        listing = subprocess.run(['git', '-C', root, 'worktree', 'list', '--porcelain'], capture_output=True, text=True,
                                 timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return git_state([line[9:] for line in listing.splitlines() if line.startswith('worktree ')] or [root])


def git_state(paths, within_s=None):
    """{checkout: [names of git's state files]} of those checkouts that are in the middle of such an operation, begun in the last
    `within_s` when it is given."""
    found = {}
    for path in paths:
        try:
            gitdir = subprocess.run(['git', '-C', path, 'rev-parse', '--absolute-git-dir'], capture_output=True, text=True,
                                    timeout=10).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            continue
        names = [name for name in GIT_STATE if gitdir and os.path.exists(os.path.join(gitdir, name))]
        if any(within_s is None or time.time() - util.file_mtime(os.path.join(gitdir, name)) < within_s for name in names):
            found[os.path.realpath(path)] = names
    return found


def git_busy(paths, within_s=None):
    """True when one of those checkouts is in the middle of such an operation."""
    return bool(git_state(paths, within_s))


def git_blocker(lock):
    """True when a merge, rebase, cherry-pick or revert is in progress in any checkout of the project."""
    return bool(open_git(lock.get('checkout')))


def flight_rows(lock):
    """[dict(unit, type, owner, state)] of the «Trabajo en vuelo» table of the project's registry (empty when absent)."""
    registry = lock.get('registry')
    if not registry:
        return []
    folder = os.path.dirname(registry) if registry.endswith('.md') else registry
    files = sorted(glob.glob(os.path.join(glob.escape(folder), 'SUPERVISOR-*.md')), key=util.file_mtime)
    path = files[-1] if files else registry   # the newest registry of the folder is the live one (as for the guard)
    try:
        with open(path, encoding='utf-8') as fh:
            text = fh.read()
    except OSError:
        return []
    rows, inside = [], False
    for line in text.splitlines():
        if line.startswith('## '):
            inside = 'trabajo en vuelo' in line.lower()
            continue
        if not inside or not line.lstrip().startswith('|'):
            continue
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        if len(cells) < 7 or set(''.join(cells)) <= set('-: ') or cells[0].lower() == 'unidad':
            continue
        rows.append({'unit': cells[0], 'type': cells[1], 'owner': cells[2], 'state': cells[6]})
    return rows


def in_flight(row):
    return not FLIGHT_FINAL.match(row['state'] or '')


def _parents():
    """{pid: parent pid} of every process on the machine (empty when /proc cannot be listed)."""
    parents = {}
    try:
        names = [n for n in os.listdir('/proc') if n.isdigit()]
    except OSError:
        return parents
    for name in names:
        try:
            with open(f'/proc/{name}/stat') as fh:
                stat = fh.read()
            parents[int(name)] = int(stat.rsplit(')', 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            continue
    return parents


def own_chain(parents=None):
    """The pids of this process and of all its ancestors: the command that asks (the Bash tool's `bash -c`, the hook's
    shell) is never work in flight of the session it runs in."""
    parents = _parents() if parents is None else parents
    chain, pid = set(), os.getpid()
    while pid and pid not in chain:
        chain.add(pid)
        pid = parents.get(pid) or (os.getppid() if pid == os.getpid() else 0)
    return chain


def shell_children(pid, keep=()):
    """Command lines of the `bash -c` / `sh -c` descendants of `pid`, minus those that mention anything in `keep` and minus
    the chain of processes running this very command (review defect 1: the Bash tool runs every command of a session as a
    `bash -c` child of its CLI process, so without this the detector would always see itself as work in flight)."""
    parents = _parents()
    if not parents:
        return []
    kids = {}
    for child, parent in parents.items():
        kids.setdefault(parent, []).append(child)
    mine = own_chain(parents)
    found, stack = [], list(kids.get(int(pid), []))
    while stack:
        child = stack.pop()
        stack.extend(kids.get(child, []))
        if child in mine:
            continue
        try:
            with open(f'/proc/{child}/cmdline', 'rb') as fh:
                argv = [a.decode('utf-8', 'replace') for a in fh.read().split(b'\0') if a]
        except OSError:
            continue
        if len(argv) >= 3 and os.path.basename(argv[0]) in ('bash', 'sh') and argv[1] == '-c':
            line = ' '.join(argv[2:])
            if not any(k in line for k in keep):
                found.append(line)
    return found


def open_subagent(path):
    """True when the transcript tail has an Agent/Task `tool_use` without its `tool_result`."""
    if not path:
        return False
    pending = {}
    for rec in transcripts.conv_records(path):
        for item in transcripts.content_items(rec):
            if item.get('type') == 'tool_use' and item.get('name') in ('Agent', 'Task'):
                pending[item.get('id')] = True
            elif item.get('type') == 'tool_result':
                pending.pop(item.get('tool_use_id'), None)
    return bool(pending)


def dialogs(path, since=0):
    """{id: True while it has no result} of the dialogs that a transcript opened from `since` on."""
    found = {}
    for rec in transcripts.conv_records(path) if path else ():
        for item in transcripts.content_items(rec):
            if item.get('type') == 'tool_use' and item.get('name') == 'AskUserQuestion' and (rec.get('_ts') or 0) >= since:
                found[item.get('id')] = True
            elif item.get('type') == 'tool_result' and item.get('tool_use_id') in found:
                found[item['tool_use_id']] = False
    return found


def went_on(path):
    """True when the session said or did something after its last dialog, beyond the message that opened it."""
    opened, after = None, False
    for rec in transcripts.conv_records(path) if path else ():
        if rec.get('type') != 'assistant':
            continue
        if any(item.get('type') == 'tool_use' and item.get('name') == 'AskUserQuestion' for item in transcripts.content_items(rec)):
            opened, after = (rec.get('message') or {}).get('id') or '-', False
        elif opened and (rec.get('message') or {}).get('id') != opened:
            after = True
    return after


def open_dialog(path):
    return any(dialogs(path).values())


def asked_items(lock, sid):
    """Number of ask-queue items `asked` to the session, or None when the queue cannot be read."""
    script = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), '..', 'ask-queue')
    script = os.path.normpath(script)
    if not os.path.isfile(script):
        return 0
    try:
        out = subprocess.run([sys.executable, script, 'list', '--project', lock.get('checkout') or '.', '--open', '--json'],
                             capture_output=True, text=True, timeout=20)
        items = json.loads(out.stdout or '[]')
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if not isinstance(items, list):
        return None
    return sum(1 for i in items if isinstance(i, dict) and i.get('status') == 'asked' and i.get('asked_to') == sid)


def developer_fresh(path, now):
    """True when the developer wrote here (or answered a dialog here) less than `fresh_min` ago: the short threshold of
    «he is driving this session» (review defect 5). The presence window and dialog presence are not used: with
    `dialog_presence_min: no-limit` one answered dialog would hold the recycle for ever. An older unanswered message is
    B3. A scan over its budget holds the recycle (a recycle not done costs nothing)."""
    if not path:
        return False
    from . import ask_gate, human_turns  # lazily: ask_gate imports half the package
    try:
        return human_turns.last_human_input(path, now - ask_gate.ask_gate_fresh_minutes() * 60) is not None
    except TimeoutError:
        util.hook_log('wait-errors.log', 'recycle B2 presence scan over budget: held')
        return True


def bound_to_remote_client(record):
    """The app's own rule for refusing a clear (read in its bundle, D17): the session was started from Remote Control and
    has not been detached from it. No field of the record says that a client is connected now, and
    `steeredByRemoteClient` only says who steered last, so neither Remote Control being on nor that flag holds anything."""
    spawn = (record or {}).get('remoteControlSpawn')
    return isinstance(spawn, dict) and spawn.get('detachedAt') is None


def first_blocker(role, sid, lock, facts, record, now, caller, project_dir=None):
    """The id of the first blocker (D5) that holds the recycle of this session, else None."""
    c = cfg()
    if providers.pause_of(lock.get('checkout')) or providers.fallback_of(project=lock.get('checkout')):
        return 'B1'
    path = facts.get('path')
    if developer_fresh(path, now):
        return 'B2'
    if path:
        last = max([r['_ts'] for r in transcripts.conv_records(path) if r.get('type') == 'assistant'] or [0])
        if any(ts > last for ts, _, _ in developer.developer_messages(path, now)):
            return 'B3'
    if git_blocker(lock):
        return 'B4'
    rows = flight_rows(lock)
    if any(in_flight(r) and FLIGHT_TYPES.search(r['type'] or '') for r in rows):
        return 'B5'
    if in_flight_sources(sid, path) \
            or any(in_flight(r) and r['owner'] == sid and WAITED_TYPES.search(r['type'] or '') for r in rows):
        return 'B6'
    if facts.get('status') == 'busy' and sid != caller:
        return 'B7'
    if role == 'questions':
        asked = asked_items(lock, sid)
        if open_dialog(path) or asked is None or asked > 0:
            return 'B8'
    if role == 'closer' and any(in_flight(r) and r['owner'] == sid for r in rows if 'cierre' in (r['type'] or '').lower()):
        return 'B9'
    marker = facts.get('marker') or read_marker(sid)
    declined = util.num(marker.get('declined_at'))
    if declined is not None and now - declined < c['declined_wait_min'] * 60:
        return 'B10'
    applied = util.num(marker.get('applied_at'))
    if applied is not None and now - applied < 24 * 3600 and util.num(marker.get('picked_up_at')) is None \
            and marker.get('declined_at') is None and not marker.get('error') \
            and util.num(marker.get('not_cleared_at')) is None and util.num(marker.get('expired_at')) is None \
            and not (role != 'supervisor' and util.num(marker.get('cleared_at')) is not None):
        return 'B11'
    if role == CHILD:
        spawned = (record or {}).get('spawnedFrom')
        if not (isinstance(spawned, dict) and spawned.get('sessionId') == lock.get('session_id')):
            return 'B12'
    if bound_to_remote_client(record):
        return 'B13'
    return None


# ---------------------------------------------------------------------------------------------------------- report

NO_DATA_SHOWN = ('unreadable', 'budget')   # the reasons of «no data» that the text report prints (D15.22)


def hold_reason(due, role, sid, lock, facts, record, now, caller, look, needs_handoff):
    held, held_why = first_blocker(role, sid, lock, facts, record, now, caller) if due else None, None
    if due and held is None and needs_handoff:
        held, held_why = 'handoff', 'Relevo en Sonnet pendiente. Conserva el hilo original.'
    if due and held is None and role == 'supervisor':   # B14, B15: what the developer has not seen
        held, held_why = recycle_unseen.hold(lock, sid, facts["path"], facts["marker"], now, **(look or {})) or (None, None)
    return held, held_why


def evaluate(lock, now, caller=None, usage_pct=None, wait_timeout=None, project=None, only=None, look=None):
    """One row per enabled-role session of the lock (of `only`, when given: the Stop hook's own session, with no census
    and no stored row). Never raises: a session that cannot be read is not due, and its row says why (`no_data`).
    `look` is how a command asks `recycle_unseen.hold` to look (the watcher and the hooks take its cheap default)."""
    c = cfg()
    sessions, records = lock_sessions(lock, only)
    census_rows = rows_by_id(project) if project and only is None else {}
    out = []
    import resume_cost
    resume_config = resume_cost.load()
    with state_locked() as data:
        entry = observe_lock(data, lock, now)
        for role, sid in sessions:
            sess = data['sessions'].setdefault(sid, {})
            row_c = census_rows.get(sid) or {}
            record = records.get(sid) or {}
            cli = record.get('cliSessionId') if isinstance(record.get('cliSessionId'), str) else None
            path = row_c.get('transcript') or (transcripts.session_files(cli, record.get('cwd'))[0] if cli else None)
            try:
                info, no_data = ctxread.read_info(path) if path else (None, 'no-transcript')
            except Exception:
                util.hook_log('wait-errors.log', 'recycle read failed: ' + repr(sys.exc_info()[1])[:300])
                info, no_data = None, 'unreadable'
            ctx = info['ctx_now'] if info else None
            marker = recycle_apply.observe(sid, record, now, data) if os.path.exists(marker_path(sid)) else {}
            failed = recycle_apply.pickup_failed(marker, role, now)
            text_due = recycle_apply.role_text_due(role, marker, now)
            observe_ceiling(sess, ctx, c['max_context_tokens'])
            facts = {'sid': sid, 'info': info, 'marker': marker, 'ctx': ctx, 'path': path, 'cwd': record.get('cwd'),
                     'status': row_c.get('status'), 'idle_s': row_c.get('idle_s'),
                     'last_activity': row_c.get('last_activity'),
                     'born': (util.num(record.get('createdAt')) or 0) / 1000 or None}
            fired = fired_triggers(role, facts, entry, sess, lock, now, usage_pct,
                                   wait_timeout if sid == caller else None) if ctx is not None else {}
            saving = saving_of(role, ctx, recycle_apply.reloaded_ctx(sid, role, marker, record)) if ctx is not None else None
            min_saving = c['min_saving_tokens'].get(role, c['min_saving_tokens']['child'])
            # a helper that still owes nothing but its role text is not recycled again: what is read is its old transcript
            due = bool(fired) and saving is not None and saving >= min_saving and not failed and not text_due
            trigger = next((t for t in TRIGGERS if t in fired), None) if due else None
            handoff_due = resume_cost.needs_fresh(ctx, resume_config)
            held, held_why = hold_reason(due, role, sid, lock, facts, record, now, caller, look, handoff_due)
            ceiling = c['max_context_tokens']
            row = {'session': sid, 'role': role, 'ctx_now': ctx, 'max_context_tokens': ceiling,
                   'tokens_to_ceiling': (max(0, ceiling - ctx) if ceiling and ctx is not None else None),
                   'due': due, 'trigger': trigger, 'triggers': sorted(fired), 'episodes': fired if due else {},
                   'saving': saving, 'min_saving': min_saving, 'held': held, 'held_why': held_why,
                   'runnable': bool(due and not held),
                   'pickup_failed': failed, 'role_text_due': text_due, 'no_data': no_data,
                   'ctx_partial': bool(info and info.get('partial'))}
            if only is None:   # what the Stop hook knows of the other sessions (D15.22)
                sess[LAST_ROW_KEY] = dict(row, lock=lock.get('key'), at=now)
            out.append(row)
    return out


def line_of(row):
    base = f'RECYCLE {row["session"]} {row["role"]} {row["trigger"]} ctx={row["ctx_now"]} saving={row["saving"]}'
    return base + (' runnable' if row['runnable'] else f' held={row["held"]}')


def exit_code(rows):
    if any(r['runnable'] for r in rows):
        return EXIT_RUNNABLE
    return EXIT_HELD if any(r['due'] for r in rows) else 0


# ------------------------------------------------------------------------------------------------------- signals

RECYCLE_POLL_S = 120             # how often `wait` re-evaluates the recycle
LAST_ROW_KEY = 'last_row'
LAST_ROW_MAX_S = 5 * RECYCLE_POLL_S   # a stored row older than this is not trusted by the Stop hook
ANNOUNCE_S = 24 * 3600           # a trigger episode is announced once; it can only come back after this long
STOP_BLOCKS_KEY = 'stops'


def runnable_rows(lock, now=None, caller=None, usage_pct=None, wait_timeout=None, project=None):
    """The rows of the lock whose recycle is due and no blocker holds. Never raises: nothing runnable on a failure."""
    try:
        if not enabled():
            return []
        now = time.time() if now is None else now
        project = project or projects.project_of_lock(lock)
        return [r for r in evaluate(lock, now, caller=caller, usage_pct=usage_pct, wait_timeout=wait_timeout,
                                    project=project) if r['runnable']]
    except Exception:
        util.hook_log('wait-errors.log', 'recycle.runnable_rows failed: ' + repr(sys.exc_info()[1])[:300])
        return []


def beat_lines(owner, caller=None):
    """The `RECYCLE …` lines `beat` prints on stderr for the lock of `owner`: one per runnable recycle. [] when off."""
    return [line_of(r) for r in runnable_rows(owner, caller=caller or owner.get('session_id'))]


def episode_pair(row):
    return f'{row["session"]}@{row["trigger"]}@{(row.get("episodes") or {}).get(row["trigger"])}'


def events(project, wait_timeout=None):
    """`RECYCLE …` lines for `wait`, once per session and trigger episode (persisted: a cycle watcher does not repeat and a
    guard watcher exits once per idle stretch). [] when off, paused or on a failure."""
    try:
        if not enabled() or providers.pause_of(project.get('checkout')) or providers.fallback_of(project=project.get('checkout')):
            return []
        from . import cloud  # lazily: cloud imports this package's lock module
        lock = lock_mod.Store().read(project['key'])
        if not lock or not lock.get('session_id'):
            return []
        rows = runnable_rows(lock, caller=lock['session_id'], wait_timeout=wait_timeout, project=project)
        items = ([(episode_pair(r), line_of(r)) for r in rows] + expired_items(lock, time.time())
                 + [(f'{sid}@role-text@{int(util.num(m.get("cleared_at")) or 0)}', f'RECYCLE-ROLE {sid} {role}')
                    for role, sid, m in role_text_pending(lock, time.time())])
        return cloud.announce_once(project['key'], 'recycle', items, ANNOUNCE_S)
    except Exception:
        util.hook_log('wait-errors.log', 'recycle.events failed: ' + repr(sys.exc_info()[1])[:300])
        return []


def role_text_pending(lock, now):
    """[(role, local id, marker)] of the helpers of the lock whose clear was observed and whose role text was not delivered
    after it (review defect 4). Reads app records and markers only, never a transcript: the Stop hook calls it."""
    records = titles.app_records()
    out = []
    for role, sid in rc.sessions_of(lock, records):
        if role not in recycle_apply.HELPER_ROLES or not os.path.exists(marker_path(sid)):
            continue
        marker = recycle_apply.observe(sid, records.get(sid), now)
        if marker.get('lock') == lock.get('key') and recycle_apply.role_text_due(role, marker, now):
            out.append((role, sid, marker))
    return out


def lock_markers(lock):
    """[(local id, marker)] of the recycle markers written for this lock (`--apply` stores the lock key in each)."""
    out = []
    for path in sorted(glob.glob(os.path.join(glob.escape(marker_dir()), '*.json'))):
        marker = util.read_json(path, {})
        if isinstance(marker, dict) and marker.get('lock') == lock.get('key'):
            out.append((os.path.basename(path)[:-5], marker))
    return out


def expired_items(lock, now):
    """[(pair, `RECYCLE-EXPIRED <id> <role> applied=<HH:MM>`)] for the recycles of the lock that failed by themselves
    (review defect 3); `evaluate` has just observed every marker, so the expiry is already written."""
    return [(f'{sid}@expired@{int(util.num(m.get("applied_at")) or 0)}',
             f'RECYCLE-EXPIRED {sid} {m.get("role")} applied='
             f'{time.strftime("%H:%M", time.localtime(util.num(m.get("applied_at")) or 0))}')
            for sid, m in lock_markers(lock) if sid != retired_of(lock, CLOSER) and recycle_apply.expired_unseen(m, now)]


def stop_block(owner, local):
    """Stop-hook reason when a recycle of the owner's lock is runnable, at most `stop_blocks_max` times per session and
    trigger episode (the count lives in the detector's state), else ''. A held recycle never blocks. Never raises."""
    try:
        if not enabled():
            return ''
        rows = stop_rows(owner, local, time.time())
        if not rows:
            return ''
        limit = cfg()['stop_blocks_max']
        with state_locked() as data:
            for row in rows:
                stops = data['sessions'].setdefault(row['session'], {}).setdefault(STOP_BLOCKS_KEY, {})
                pair = episode_pair(row)
                if stops.get(pair, 0) >= limit:
                    continue
                stops[pair] = stops.get(pair, 0) + 1
                chosen = row
                break
            else:
                util.hook_log('hook.log', f'{owner.get("key")} {local} recycle block limit reached: not blocked again')
                return ''
        return stop_text(owner, local, chosen)
    except Exception:
        util.hook_log('hook-errors.log', 'recycle.stop_block failed: ' + repr(sys.exc_info()[1])[:300])
        return ''


ROLE_TEXT_KEY = 'role-text'   # Stop blocks that asked for a helper's role text, per helper and clear


def role_text_block(owner, local, now=None):
    """Stop-hook reason when a helper of the lock was cleared and has not received its role text (review defect 4), at most
    `stop_blocks_max` times per helper and clear, else ''. Never raises; reads no transcript."""
    try:
        if not enabled():
            return ''
        now = time.time() if now is None else now
        pending = role_text_pending(owner, now)
        if not pending:
            return ''
        limit = cfg()['stop_blocks_max']
        with state_locked() as data:
            for role, sid, marker in pending:
                stops = data['sessions'].setdefault(sid, {}).setdefault(ROLE_TEXT_KEY, {})
                pair = str(int(util.num(marker.get('cleared_at')) or 0))
                if stops.get(pair, 0) >= limit:
                    continue
                stops[pair] = stops.get(pair, 0) + 1
                chosen = (role, sid)
                break
            else:
                util.hook_log('hook.log', f'{owner.get("key")} {local} role text block limit reached: not blocked again')
                return ''
        role, sid = chosen
        return (f'La sesión {ROLE_NAMES.get(role, role)} ({sid}) se vació para reciclarse y su contexto nuevo todavía no '
                f'tiene su texto de rol: sin él no sabe cuál es su encargo. Antes de terminar el turno: ejecuta '
                f'`~/.claude/scripts/supervisor-lock recycle --wake-text {sid}` y envíale con send_message un mensaje que '
                f'empiece exactamente por el texto que imprima (con lo que quieras encargarle detrás, o solo ese texto). '
                f'Este aviso sale como mucho {limit} veces por sesión y vaciado.')
    except Exception:
        util.hook_log('hook-errors.log', 'recycle.role_text_block failed: ' + repr(sys.exc_info()[1])[:300])
        return ''


def stop_rows(lock, local, now):
    """The runnable rows the Stop hook may block on, without reading any other session's transcript (review defect 2):
    its own session evaluated now, the others as the last full evaluation (`wait`, `recycle`, `beat`) left them, if it
    is at most `LAST_ROW_MAX_S` old and no apply came after it. `--apply` re-evaluates in full before acting."""
    if providers.pause_of(lock.get('checkout')) or providers.fallback_of(project=lock.get('checkout')):
        return []
    rows = [r for r in evaluate(lock, now, caller=local, only=[local]) if r['runnable']]
    with state_locked() as data:
        stored = [(sid, sess.get(LAST_ROW_KEY)) for sid, sess in data['sessions'].items() if sid != local]
    for sid, last in sorted(stored, key=lambda item: item[0]):
        if not isinstance(last, dict) or not last.get('runnable') or last.get('lock') != lock.get('key'):
            continue
        at = util.num(last.get('at')) or 0
        applied = util.num(read_marker(sid).get('applied_at'))
        if now - at > LAST_ROW_MAX_S or (applied is not None and applied >= at):
            continue
        rows.append({k: v for k, v in last.items() if k not in ('lock', 'at')})
    return rows


def stop_text(owner, local, row):
    sid, role = row['session'], row['role']
    head = (f'Tienes un reciclaje de contexto pendiente en la supervisión de {owner.get("project")}: {line_of(row)}. Un '
            f'contexto nuevo cuesta menos que seguir releyendo este.')
    if sid == local:
        # the registry first (D7 step 2): the lint rejects a baton older than the registry and a stale registry
        return (f'{head} Antes de terminar el turno: 1) reescribe las secciones de estado del registro, como en toda '
                f'transición (no lo copies: el registro es el único sitio del estado); 2) escribe tu testigo en la ruta de '
                f'`~/.claude/scripts/supervisor-lock recycle --baton-path --session {local}` y comprueba `supervisor-lock baton '
                f'--lint --session {local}`; 3) ejecuta `~/.claude/scripts/supervisor-lock recycle --apply --session {local} '
                f'--target self` y sigue lo que imprima (vaciar tu conversación con clear_session y terminar el turno). Si el '
                f'comando se niega, dice por qué y sigues con tu trabajo. Este aviso sale como mucho {cfg()["stop_blocks_max"]} '
                f'veces por sesión y causa.')
    return (f'{head} Antes de terminar el turno: ejecuta `~/.claude/scripts/supervisor-lock recycle --apply --session {local} '
            f'--target {sid}` y envía a esa sesión ({ROLE_NAMES.get(role, role)}) con send_message exactamente el texto que '
            f'imprima. Si el comando se niega, dice por qué y sigues con tu trabajo. Este aviso sale como mucho '
            f'{cfg()["stop_blocks_max"]} veces por sesión y causa.')


ROLE_NAMES = {'questions': 'la sesión de preguntas', 'closer': 'la sesión de cierre', CHILD: 'una sesión hija',
              'supervisor': 'tu propia sesión'}


COMMAND_LOOK = {'fresh': True, 'budget_s': 5}   # under the state's lock: a Stop hook waiting for it has 10 s


def cmd_recycle(args):
    """`recycle [--session S] [--json] [--usage-pct N] [--wait-timeout SECONDS] [--dir D] [--subproject ID]`."""
    if getattr(args, 'report', False):
        return recycle_report.cmd_report(args)   # only reads markers, logs and transcripts: it works with the option off too
    if not enabled():
        if getattr(args, 'apply', False) or getattr(args, 'done', None) or getattr(args, 'picked_up', False) \
                or getattr(args, 'wake_text', None):
            print('RECYCLE-OFF session recycling is off (recycle.enabled)', file=sys.stderr)
            return 7
        if args.json:
            print(json.dumps({'enabled': False, 'off': 'RECYCLE-OFF', 'max_context_tokens': cfg()['max_context_tokens'],
                              'sessions': []}))
        print('RECYCLE-OFF session recycling is off (recycle.enabled)', file=sys.stderr)   # the reason of `--json`, on stderr
        if not args.json:
            print('RECYCLE-OFF session recycling is off (recycle.enabled)')
        return 0
    project = projects.resolve_supervision(args.dir, getattr(args, 'subproject', None), args.session)
    with lock_mod.Store() as store:
        lock = store.read(project['key'])
    if lock is None:
        print(f'NO LOCK {project["key"]}', file=sys.stderr)
        return 0
    if getattr(args, 'apply', False):
        return recycle_apply.cmd_apply(args)
    if getattr(args, 'done', None):
        return recycle_apply.cmd_done(args)
    if getattr(args, 'picked_up', False):
        return recycle_apply.cmd_picked_up(args)
    if getattr(args, 'wake_text', None):
        return recycle_apply.cmd_wake_text(args)
    if getattr(args, 'baton_path', False):
        from . import baton  # lazily: baton imports this module
        role = role_of(lock, args.session) if args.session else None
        if role is None:
            print(f'NOT A SESSION OF {lock["key"]}: {args.session}', file=sys.stderr)
            return 7
        print(baton.baton_path(lock, role, warn=lambda note: print(note, file=sys.stderr)))
        return 0
    rows = evaluate(lock, time.time(), caller=args.session, usage_pct=args.usage_pct, wait_timeout=args.wait_timeout,
                    project=project, look=COMMAND_LOOK)
    if args.json:
        print(json.dumps({'enabled': True, 'lock': lock.get('key'), 'max_context_tokens': cfg()['max_context_tokens'],
                          'sessions': rows}, indent=2, sort_keys=True))
    else:
        for row in rows:
            if row['no_data'] in NO_DATA_SHOWN:
                print(f'NO-DATA {row["session"]} {row["role"]} {row["no_data"]}')
            if row['pickup_failed']:
                print(f'PICKUP-FAILED {row["session"]}')
            if row['due']:
                print(line_of(row))
                if row['held_why']:
                    print(f'HELD {row["held"]} {row["held_why"]}')
            if row['role_text_due']:
                print(f'ROLE-TEXT {row["session"]} {row["role"]}')
    if any(r['role_text_due'] for r in rows):
        return EXIT_RUNNABLE   # something for the supervisor to do: start its next message to that helper with the text
    return exit_code(rows)
