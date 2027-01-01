"""The background work of a session against its limits: one look at it, what its session and its supervisor are told, and
what is recorded about it.

A task is a helper, a command, a loose process, a detached job or a cloud run (`worklist`). Its clock belongs to the work
and not to the attempt: the ledger of the project keeps its tries by goal (`goals`), what advanced is measured
(`progress`), and the limits, the refusals and the lines follow from that (`limits`, `exits`, `overdue`, `account`).

There is one rule and two ways to run it. With `share.speaks()` it speaks: real answers move `clock`. Until the check of
the records passes, it only writes down what it would say, over `shadow`, where each review that it would ask for counts as
answered; aloud it says what is certain and asks for the account of long work. See the change `bound-background-work`."""
import contextlib
import fcntl
import json
import os
import re
import sys
import time
from collections import Counter

from .. import fairness, settings, stalls, transcripts, util, waits
from . import account, exits, first, goals, left, limits, overdue, programs, progress, share, signed, total, worklist
from .worklist import clock, when

SAMPLE_GAP_S = 600              # two looks that saw a cloud run sent further apart than this say nothing in between
LOCK_WAIT_S = 2
PIPE = re.compile(r'(?<!\|)\|(?!\|)')    # a single bar: a pipe, also one inside quotes, which only warns more
LOOP_ERRORS = 3
QUIET_S = 5 * 60
RESULTS_KEPT = 20
TEXTS_KEPT = 40
LINGERS_S = 10                  # a process that is stopped may stay this long after its result
SEEN_LATE_S = 50                # the record of an end may be written after its process is gone
EXITS = ('park', 'replaced', 'not-needed')
CHECKS = ('Antes de parar nada, mira que no sea un límite de uso, un diálogo abierto, una herramienta larga o un merge o '
          'despliegue en curso, y guarda lo que solo exista en la tarea.')


def limit_s():
    return settings.TASK_REVIEW_MIN * 60


def minutes(seconds):
    return f'{int(seconds // 60)} min'


# ---------------------------------------------------------------- the state files

def base_path(session):
    return os.path.join(util.home(), 'reviews', re.sub(r'[^\w.-]', '_', str(session)))


def moved_back(data, seconds):
    """Every time in `data`, `seconds` earlier."""
    if isinstance(data, dict):
        return {k: moved_back(v, seconds) for k, v in data.items()}
    if isinstance(data, list):
        return [moved_back(v, seconds) for v in data]
    return data - seconds if isinstance(data, (int, float)) and not isinstance(data, bool) and data > 1e9 else data


class State:
    """A file of this piece, read and written under its own lock. When the clock of the machine went back, all its times go
    back with it (R1e)."""

    def __init__(self, name, tables=('tasks', 'helpers', 'origins', 'left'), now=None, boot=None):
        self.path, self.tables, self.now, self.boot = base_path(name) + '.json', tables, now, boot

    def __enter__(self):
        first.at(self.now)              # before any file of these limits is there
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.fh = open(self.path[:-len('.json')] + '.lock', 'w')
        deadline = time.monotonic() + LOCK_WAIT_S
        while True:
            try:
                fcntl.flock(self.fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() > deadline:
                    self.fh.close()
                    raise TimeoutError('the review file is busy') from None
                time.sleep(0.05)
        data = util.read_json(self.path, {})
        self.data = data if isinstance(data, dict) else {}
        self.before = json.dumps(self.data, sort_keys=True)
        looked = util.num(self.data.get('looked'))
        if self.now and looked:
            booted = (util.num(self.data.get('boot')) or 0) - self.boot if self.boot else 0
            if booted > worklist.START_S or self.now < looked - 60:
                self.data = moved_back(self.data, booted if booted > worklist.START_S else looked - self.now)
        for name in self.tables:
            table = self.data.get(name)
            self.data[name] = {k: v for k, v in table.items() if name == 'origins' or isinstance(v, dict)} \
                if isinstance(table, dict) else {}
        if self.now:
            self.data.update(looked=self.now, **({'boot': self.boot} if self.boot else {}))
        return self.data

    def __exit__(self, kind, *exc):
        try:
            # without the mark of the first round, this file would make the next look take it for lost
            if kind is None and first.known() and json.dumps(self.data, sort_keys=True) != self.before:
                util.write_json_atomic(self.path, self.data)
        finally:
            self.fh.close()


def session_file(session, now, machine):
    return State(f'{session}.bounded', now=now, boot=machine.snap.boot)


@contextlib.contextmanager
def ledger(cwd, now=None, machine=None):
    """The goals of the project of `cwd`. Taken after the file of a session, never before."""
    with State('goals-' + goals.key_of(cwd), ('goals',), now, machine.snap.boot if machine else None) as data:
        yield data['goals']


# ---------------------------------------------------------------- how a task ended

def outcome(session, cwd, rec, machine, ended, main, now, helpers):
    """(how, exit code, when) of a task that is not listed any more, or None while that is not known. `how` is one of
    `result`, `neither`, `cut`, `lost`, `left`, `environment`, `failed`, `unhealed` and `owner` (D1)."""
    cli = machine.cli_pids.get(session)
    if rec['type'] == 'job':
        state, info = waits.detached_state(rec['id'], machine.snap)[:2]
        if state in ('queued', 'running'):
            return None
        code = info.get('code') if state == 'finished' else None
        return ('result' if state == 'finished' and not goals.was_killed(code, '') else 'cut'), code, \
            when((info or {}).get('ended')) or now
    if rec['type'] == 'run':
        record = worklist.cloud_ledger(cwd).get(rec['id']) or {}
        if record.get('state') in ('queued', 'sent'):
            return None
        if record.get('expired_reason') == 'outdated':      # `cloud-tests` saw that nobody waited for it nor had its commit
            return 'neither', None, when(record.get('finished')) or now
        good = record.get('state') in ('done', 'mismatch', 'local')
        code = (record.get('result') if isinstance(record.get('result'), dict) else {}).get('exit', 0)
        return ('result' if good else 'cut'), code if good else None, when(record.get('finished')) or now
    if rec['type'] == 'agent':
        if rec['id'] in ended:
            return ended[rec['id']][0], 0, ended[rec['id']][1]
        with contextlib.suppress(OSError):
            how = worklist.helper_end(rec['path'], rec['id'], now)
            if how:
                return how[0], 0, how[1]
        return ('environment', None, gone_at(rec, now)) if cli is None else None
    return command_outcome(rec, machine, main, cli, now, helpers, ended)


def gone_at(rec, now):
    """When something that nobody saw ending was cut: after the last look that saw it alive, and by the next one."""
    return min(now, rec.get('looked', now) + 60)


def launched_by(rec, call, main):
    """What a command is, from the call that launched it: whose, and whether its thread waits for it."""
    rec['call'] = call
    if call:
        rec['parent'] = call['path'] if call['path'] != main else ''
        rec['turn'] = bool(rec['parent']) and not call['ask'] and not call.get('name')


def written_end(rec, call, main, now, helpers, ended, restarted):
    """((exit code, status, when) or None, the text of its result) of what is written about the end of one call."""
    told = goals.notice([p for p in dict.fromkeys((main, call['path'])) if p], rec['id'], call['id'])
    if told or call['ask']:
        return told, ''
    item, at, went_on = worklist.answered(call)
    seen, text = (stalls.result_of(item), worklist.said(item)) if item else (None, '')
    if seen and worklist.moved(text, rec['id']):
        rec['turn'] = False                     # nobody waits for it: its end is a notice
        return None, ''
    if seen:
        return ((None, 'stopped', at) if seen['refused'] else (seen['code'] or 1 if seen['error'] else 0, '', at)), text
    if went_on and not restarted:               # a turn does not go on without a result: it is written in a way not known here
        return (None, '', rec.get('looked', now)), ''
    if (helpers.get(call['path']) or {}).get('id') in ended:        # with a helper ends what it was waiting for
        return (None, 'stopped', rec.get('looked', now)), ''
    return None, ''


def command_outcome(rec, machine, main, cli, now, helpers, ended):
    """The end of a command is the one that is written of its own call. The result of a call in the background names its task, and then it
    is that call; one in a turn names none, and of several equal ones that may be its own, the end of another is never taken for it."""
    if rec.get('loose') and (cli is not None or rec.get('alone')):
        return 'neither', None, now
    calls, unread = [rec.get('call') or {}], False
    if calls[0].get('name') != rec['id']:       # now its call is written
        found, unread = worklist.launchers(rec['id'], rec['command'], rec['start'], main, list(helpers))
        calls = found or [c for c in calls if c]
        if len(calls) == 1 or not rec.get('call'):
            launched_by(rec, calls[0] if calls else {}, main)
    restarted = cli is None or machine.snap.procs[cli]['start'] > rec.get('cli', 0) + 1
    gone, text = rec.setdefault('gone', now), ''
    told = goals.notice([p for p in dict.fromkeys([main, rec.get('parent')] + [c['path'] for c in calls]) if p], rec['id'])
    if told is None:
        ends = [written_end(rec, call, main, now, helpers, ended, restarted) for call in calls]
        if len(calls) > 1:                      # what was written while it was still there is the end of another
            ends = [e if e[0] and (e[0][2] or now) >= rec.get('looked', now) - LINGERS_S else (None, '') for e in ends]
        seen = [e for e in ends if e[0]]
        open_ = [call for call, e in zip(calls, ends) if not e[0]]
        if seen and (len(calls) > 1 or unread):
            if now - gone < SEEN_LATE_S:
                return None                     # the end of the others may be about to be written
            if unread or len(seen) > 1:
                if not any(c['ask'] for c in open_):
                    return 'neither', None, seen[0][0][2] or now    # it ended, and which of these ends is its own is not known
                seen = []
            elif restarted or any(c['ask'] for c in open_):
                seen = []
        if seen:                                # the only one, or the one that ended while its equals still run
            told, text = seen[0]
    if told is None:
        if restarted:
            return 'environment', None, gone_at(rec, now)
        return ('lost', None, rec.get('looked', gone)) if now - gone >= SEEN_LATE_S else None
    code, status, end = told
    end = end or now
    if status == 'owner':
        return 'owner', code, end
    if goals.was_killed(code, status):
        return 'cut', code, end
    if rec.get('output'):
        with contextlib.suppress(OSError):
            with open(rec['output'], 'rb') as fh:
                fh.seek(max(0, os.path.getsize(rec['output']) - progress.OUTPUT_BYTES))
                text += '\n' + fh.read().decode('utf-8', 'replace')
    rec['text'] = text
    return 'ended', code, end


def judged(rec, found, view_clock, code, thread):
    """What a command that ended by itself was: a `result`, a `cut` or `neither` (R1c, R1d). `thread` is the table of news of
    what launched it. The result of a command in a turn is read again with its thread: here it is only looked at."""
    text, seen = rec.pop('text', ''), rec.get('seen') or {}
    if rec.get('tested'):
        return 'result'
    error = progress.errors(text) if code else None
    same = error is not None and error == found.get('error')
    found['error'] = error
    if code:
        return 'cut' if same else 'result'
    table = {'lines': list(thread.get('lines') or [])} if rec.get('turn') else thread
    told, owed = progress.news(table, text, rec['command']), view_clock.get('due')
    if owed:
        if (seen.get('advanced') or 0) > owed or told:
            return 'result'
        # exit code 0 ends it, unless a pipe may have hidden what died inside: then it stays cut
        if code != 0 or rec['type'] == 'agent' or PIPE.search(rec['command']):
            return 'cut'
    return 'result' if told or seen.get('advanced') or programs.only_way_out(rec['command']) else 'neither'


SURE = ('lost', 'environment', 'failed', 'unhealed')
WHAT = {'lost': 'su proceso ya no está y nadie ha visto cómo acabó', 'cut': 'cortada', 'environment': 'cortada con su sesión o por '
        'el proveedor', 'failed': 'acabó sin resultado', 'unhealed': 'acabó por un error que repetirla no arregla',
        'left': 'acabó y dejó algo en marcha', 'neither': 'acabó sin decir nada'}


def end(session, cwd, state, rec, table, machine, ended, main, now):
    """Record in the ledger how a task that left the list ended. False while it is not known."""
    seen = outcome(session, cwd, rec, machine, ended, main, now, state['helpers'])
    if seen is None:
        return False
    how, code, at = seen
    found = goals.entry(table, rec['goal'])
    clock_now = found['clock'] if share.speaks() else found['shadow']
    if rec.get('output') and rec['type'] != 'agent':
        progress.output(rec.setdefault('seen', {}), [rec['output']], now, own=rec['output'])
    spans = rec.get('spans')
    # it was still executing its test when last seen: that stretch reaches to its end
    if spans and how != 'environment' and spans[-1][1] >= rec.get('looked', now) and 0 < at - spans[-1][1] <= SAMPLE_GAP_S:
        rec['tested'] += at - spans[-1][1]
    inner = rec['type'] == 'command' and rec.get('parent') and rec.get('turn') \
        and any(h['id'] not in ended for p, h in state['helpers'].items() if p == rec['parent'])
    if how == 'ended':
        parent = next((r for r in state['tasks'].values() if r.get('path') and r['path'] == rec.get('parent')), None)
        how = judged(rec, found, clock_now, code, parent.setdefault('seen', {}) if parent else state.setdefault('main', {}))
        if inner and how == 'cut' and not code:
            how = 'neither'                     # its helper goes on: so does what it waits for
    found['at'] = now
    share.ended(session, rec, found, how, code, at, now)
    if how in ('result', 'owner'):
        seconds = (rec.get('tested') or at - rec['start']) if code == 0 and how == 'result' and rec['type'] != 'agent' else None
        kept = {'kept': {k: found[k] for k in ('clock', 'shadow')}} if rec['type'] == 'agent' else {}
        goals.finished(found, seconds, session, now, 'owner' if how == 'owner' else 'result')
        state.setdefault('results', {})[rec['id']] = {'goal': rec['goal'], 'start': rec['start'], 'end': at, **kept}
        state['results'] = dict(list(state['results'].items())[-RESULTS_KEPT:])
        return True
    goals.cut(found, rec, at, how)
    found.pop('last', None)
    if how == 'neither':
        goals.leave(found, rec, programs.program_of(rec['command']), programs.clock_wait(rec['command']))
    opens = clock_now.get('due') or how in ('failed', 'unhealed', 'left', 'lost') or how == 'environment' and not rec.get('service') \
        or goals.too_many(found, clock_now)
    if opens and how != 'neither' and not inner:
        found['case'] = {'id': rec['id'], 'type': rec['type'], 'title': rec['title'], 'session': session, 'cwd': cwd, 'at': at, 'how': how,
                         'env': how == 'environment', 'ran': at - rec['start'], 'pid_of': rec.get('pid_of'), 'sure': how in SURE and not rec.get('loose')}
        share.case(session, rec, found, now)
    return True


# ---------------------------------------------------------------- one look

def new_record(session, state, task, table, machine, now):
    rec = {'id': task['id'], 'type': task['type'], 'title': task['title'], 'session': session, 'start': task['start'],
           'goal': goals.goal_of(task), 'parent': task.get('parent', ''), 'command': task['command'], 'path': task.get('path', ''),
           'loose': bool(task.get('loose')), 'pid_of': machine.cli_pids.get(session)}
    if task['type'] == 'agent':
        rec['goal'] = goals.same_order(table, rec['goal'], task['order'], session, now)
        goals.entry(table, rec['goal'])['order'] = task['order']
    elif task['type'] == 'command':
        # a command that was moved to the background keeps its clock under its new name
        before = next((r for r in state['tasks'].values() if r.get('command') == task['command'] and r['type'] == 'command'
                       and abs(r['start'] - task['start']) < 5 and r.get('pid') == task['commands'][0][0]), None)
        if before:
            return dict(before, id=task['id'])
    cli = machine.cli_pids.get(session)
    if cli is not None:
        rec['cli'] = machine.snap.procs[cli]['start']
    return rec


def test_began(task, machine, cwd, pids, now):
    """(since when a test or a build of this task executes, whether in the cloud), or (None, False). A queue is not
    one."""
    snap, found = machine.snap, set(programs.tests_in(machine.snap, pids))
    if task['type'] == 'run':
        return (task.get('sent') or now, True) if task.get('state') == 'sent' else (None, False)
    for pid, command in task['commands'] if task['type'] == 'command' else []:
        wait = waits.parse_wait(command)
        if not wait:
            continue
        here, inside = snap.cwd(pid) or cwd, snap.subtree(pid)
        wait = waits.resolve_variable_targets(wait, pid, snap)[0]
        for path in wait['content']:
            for holder in snap.holders(os.path.realpath(waits.resolve_path(path, here))) - inside:
                found |= set(programs.tests_in(snap, snap.subtree(holder)))
        if not found and any(waits.cloud_run_state(run, cwd) == 'sent' for run in wait['runs'] or stalls.cloud_runs(command, here)):
            return now, True
    return (min(snap.procs[p]['start'] for p in found), False) if found else (None, False)


def executed(rec, began, cloud, now):
    """The seconds this try has spent executing tests, from the stretches seen."""
    spans = rec.setdefault('spans', [])
    if began is not None:
        if spans and began <= spans[-1][1] + (SAMPLE_GAP_S if cloud else 0):
            spans[-1][1] = now
        else:
            spans.append([began, now])
    return sum(b - a for a, b in spans)


def observe(task, rec, found, machine, cwd, now):
    """Bring the measures of a live task up to `now`: progress, test time and state."""
    snap, facts = machine.snap, {'waiting': '', 'queued': False, 'moving': False, 'still': 0, 'pool': '', 'entry': None}
    pids = task['pids'] = set().union(set(), *(snap.subtree(pid) for pid, _ in task['commands']))
    seen = task['seen'] = rec.setdefault('seen', {})
    began, cloud = test_began(task, machine, cwd, pids, now)
    if task['type'] == 'agent':
        try:
            progress.thread(seen, task['path'], now)
        except OSError:
            task['broken'] = task['broken'] or 'no se puede leer su registro'
    else:
        paths = progress.writing(pids, snap) | ({task['output']} if task['output'] else set())
        progress.output(seen, paths, now, began is not None, rec['start'], task['output'])
    progress.settle(seen, now)
    state = stalls.process_state(pids, machine, now) if began is None else None
    lined = worklist.place(task, pids, machine)
    if lined and began is None:
        entry = lined['entry']
        since = util.parse_ts((entry or {}).get('queued')) or task['start']
        moved = worklist.cloud_moved(cwd) if lined['pool'] == 'nube' else worklist.moves().get(lined['pool'], 0)
        still = max(moved, since) if moved else since
        facts.update(queued=True, still=still, pool=lined['pool'], entry=entry,
                     moving=bool(moved) and now - still < limits.cap(settings.TASK_HARD_LIMIT_MIN),
                     waiting=stalls.queue_words(entry, now) if entry else 'cola de la nube')
    elif began is None and not state:
        waiting = next(((waits.parse_wait(c), pid, c) for pid, c in task['commands'] if waits.parse_wait(c)), None)
        if waiting:
            state = stalls.target_state(waiting[0], waiting[1], machine, now, cwd, waiting[2])
            if state and state[0] == 'queued':
                facts.update(queued=True, still=task['start'], waiting=state[1], pool='otra')
    service = began is None and not facts['queued'] and bool(state and state[0] == 'service' or programs.listening(snap, pids))
    rec['tested'], rec['service'] = executed(rec, began, cloud, now), service
    if task.get('usual') and not found['durations']:
        found['durations'] = task['usual']
    facts['mode'] = 'test' if began is not None else 'service' if service else 'other'
    task['facts'] = facts


def viewed(task, clock_used, now, sure=False, aside=False):
    """The view of a live task over one clock."""
    rec, seen, facts = task['rec'], task['seen'], task['facts']
    view = limits.measure(task['found'], clock_used, rec['start'], now, facts['mode'], rec['tested'], seen.get('advanced'),
                          progress.stuck(seen), sure, aside)
    view.update(facts, given=clock_used.get('given'), third=goals.too_many(task['found'], clock_used))
    return view


def parked(tasks, state, task, cwd, now):
    """True while a queued task waits aside: the session parked it and goes on producing something else, or a way out
    of the queue recorded for it still holds (R8)."""
    mine = task['found']['clock']
    if not task['facts']['queued']:
        mine.pop('parked', None)
        return False
    since = mine.get('parked')
    if since is not None:
        if now - since < settings.QUEUED_EXIT_RENEW_MIN * 60 and other_product(state, tasks, task, now):
            return True
        del mine['parked']
        mine['due'] = mine['lapsed'] = now
    key = goals.key_of(cwd)
    return any(fairness.valid_record(key, 'exits', job, now) for job in [task['id']] + [str(p) for p in task['pids']])


def other_product(state, tasks, task, now):
    """True when the session, or a helper of it, produced something in something else not long ago (R8)."""
    seen = [state.get('main') or {}] + [t['seen'] for t in tasks if t['type'] == 'agent' and t is not task]
    return now - max(s.get('product') or 0 for s in seen) <= settings.OTHER_WORK_IDLE_MIN * 60


def look(session, cwd, state, table, now, machine):
    """The live tasks of a session, each with its record, the ledger entry of its goal, `view` (over what was really
    answered) and, while the rule is only recorded, `strict` (over its shadow). What left the list is recorded as ended."""
    speaks = share.speaks()
    tasks, ended, main = worklist.tasks_of(session, cwd, now, machine, state)
    state['cwd'], live = cwd, {}
    # a helper that closed while what it launched goes on did not end (R7c)
    busy = {t['parent'] for t in tasks if t['type'] == 'command' and t['parent']}
    for path, mine in state['helpers'].items():
        if path in busy and ended.get(mine['id'], ('',))[0] == 'result':
            ended[mine['id']] = 'left', ended[mine['id']][1]
    here = {t['id'] for t in tasks} | {(t['command'], t['commands'][0][0]) for t in tasks if t['type'] == 'command'}
    for name, rec in list(state['tasks'].items()):      # first what ended: what begins now may go on with it
        if name in here or rec['type'] == 'command' and (rec['command'], rec.get('pid')) in here:
            continue
        if rec['type'] == 'agent' and over_before(session, state, rec, table, ended, now):
            continue
        if rec['type'] == 'command' and not rec.get('loose') and worklist.alive(machine.snap, rec):
            # it is there and out of the list: that is not an end. The watcher of the supervision has its own beat, which is told when it
            # stops; nothing tells of a wait for a job that dies, so it stays here
            if not programs.only_watcher(session, rec['pid'], machine.snap):
                rec.update(looked=now)
                rec.pop('gone', None)
                live[name] = rec
        elif not end(session, cwd, state, rec, table, machine, ended, main, now):
            live[name] = rec
    for task in tasks:
        rec = state['tasks'].get(task['id'])
        if rec and rec['type'] == 'agent' and rec['start'] < task['start'] - 1:
            goals.finished(goals.entry(table, rec['goal']), None, session, now, 'result')    # between two looks (R16f)
        if rec is None or rec.get('gone') or rec['type'] == 'agent' and rec['start'] < task['start'] - 1:
            rec, past = new_record(session, state, task, table, machine, now), state.get('results', {}).get(task['id']) or {}
            if past.get('kept') and past['start'] == task['start']:     # it goes on with the order that it had answered (R16f)
                goals.entry(table, rec['goal']).update(past['kept'])
        if rec['type'] == 'agent':
            rec['start'] = task['start']
        rec.update(output=task['output'], command=task['command'], parent=task.get('parent', ''), path=task.get('path', ''),
                   pid=task['commands'][0][0] if task['commands'] else 0)
        rec['since'] = worklist.since_boot(machine.snap, rec['pid'])
        if task.get('call'):
            launched_by(rec, task['call'], main)
        live[task['id']] = task['rec'] = rec
        if rec['type'] == 'command' and not rec['loose']:
            goals.take_over(table, rec['goal'], rec, programs.program_of(task['command']), programs.clock_wait(task['command']))
    newly_ended(session, cwd, state, table, machine, ended, main, now)
    state['tasks'] = live
    if main:
        with contextlib.suppress(OSError):      # what its own record does not say hides nothing of the rest (R13)
            progress.thread(state.setdefault('main', {}), main, now)
    for task in tasks:
        found = task['found'] = goals.entry(table, task['rec']['goal'])
        found['at'] = now
        if found['case']:
            goals.close(found, 'alive-again', session, now)
            found['clock'].pop('line', None)
        observe(task, task['rec'], found, machine, cwd, now)
        task['rec']['looked'] = now
    for task in tasks:                       # the time that a helper waits for a test of its own does not count as its age (R2)
        if task['type'] == 'agent':
            began = [t['rec']['spans'][-1][0] for t in tasks if t['type'] == 'command' and t['parent'] == task['path']
                     and t['rec'].get('turn') and t['facts']['mode'] == 'test' and t['rec']['spans']]
            task['rec']['tested'] = executed(task['rec'], min(began, default=None), False, now)
    for task in tasks:                       # after all of them: parking looks at what the others produced
        mine, aside = task['found']['clock'], parked(tasks, state, task, cwd, now)
        task['view'] = viewed(task, mine, now, not speaks, aside)
        settle(task, mine, task['view'], speaks, now)
        if not speaks:
            shadow = task['found']['shadow']
            task['strict'] = viewed(task, shadow, now, False, aside)
            task['snap'] = machine.snap
            share.step(session, task, shadow, task['strict'], gone(task, machine.snap), now)
        if task.get('loose'):
            left_over(session, state, task, speaks, machine, now)
        if task['view']['past'] or task.get('left') is not None:
            task.update(total.state_of(task, tasks, machine.snap))
    state['left'] = {t['id']: t['left'] for t in tasks if t.get('left') is not None}
    goals.prune(table, now)
    mark(session, table, tasks)
    return tasks


def left_over(session, state, task, speaks, machine, now):
    """A loose process past the most of a service goes on only with an hour that somebody gave it (R16a). `task['left']` is
    what was said of it."""
    rec, view = task['rec'], task['view']
    rec['alone'] = session not in machine.cli_pids          # it outlived its session: its end is not a cut
    mine, before = state['left'].get(task['id']) or {}, task['found'].get('loose')
    if before and not mine and before['pid'] != rec['pid'] and rec['start'] >= before['at'] - goals.SAME_MOMENT_S:
        mine = {'ran': before['ran']}      # the same work in another process (R16f)
    start = left.began(mine, rec['start'])
    if not left.old(start, now):
        return
    task['left'] = mine
    if now >= left.last(start):
        task['found']['loose'] = {'pid': rec['pid'], 'at': now, 'ran': now - start}
    if not speaks:
        view['due'] = left.asks(mine, start, now)
    elif left.owed(mine, start, now) is None:
        view['due'] = False


def over_before(session, state, rec, table, ended, now):
    """True for a helper whose end had been seen and which came back to the list because its record was out of sight for a
    while: it leaves without an end, and what was counted of it meanwhile does not count."""
    how, at = ended.get(rec['id'], ('', None))
    if at is None or not any(h['id'] == rec['id'] and h.get('counted') == at for h in state['helpers'].values()):
        return False
    written = any(c['session'] == session and c['end'] == at for e in table.values() for c in e['cuts'])
    if not written and how not in ('result', 'owner') and now - at <= limit_s():
        return False                            # it failed while it was told as live: nobody was told of that
    found = goals.entry(table, rec['goal'])
    found.update(clock={}, shadow={})
    if (found['case'] or {}).get('id') == rec['id']:
        goals.close(found, how, session, now)
    return True


def newly_ended(session, cwd, state, table, machine, ended, main, now):
    """A helper that failed between two looks was never in the list: it is a case as well."""
    for path, mine in state['helpers'].items():
        how = ended.get(mine['id'])
        if mine.get('counted') == (how or [0, 0])[1] or not how:
            continue
        mine['counted'] = how[1]
        if mine['id'] in state['tasks'] or how[0] in ('result', 'owner') or now - how[1] > limit_s():
            continue
        task = {'id': mine['id'], 'type': 'agent', 'title': mine['title'], 'cwd': cwd, 'command': '', 'start': mine['start'],
                'path': path, 'order': mine['order']}
        end(session, cwd, state, new_record(session, state, task, table, machine, now), table, machine, ended, main, now)


def settle(task, mine, view, speaks, now):
    """Whether the session owes an answer about a live task, and since when. While the rule is only recorded, what it owes
    is the account of long work (R16d)."""
    since = []
    if speaks and (view['due'] or mine.get('bad')):
        since.append(view['owed'] if view['due'] else now)
    if (speaks or not task['rec'].get('loose')) and not view['aside']:
        owes = account.owed(mine.get('acc') or {}, view, now)
        passed = (mine.get('acc') or {}).get('until')
        if owes is not None and (not speaks or passed and passed <= now):
            since.append(owes)
    if task.get('nothing') and not speaks and now - task['rec']['start'] >= limit_s():
        since.append(task['rec']['start'] + limit_s())      # what it waits for is over or never was: that is certain
    if since:
        mine.setdefault('due', min(since))
    else:
        mine.pop('due', None)
        mine.pop('ruled', None)         # what is owed later is owed anew, with its own grace
    view['due'] = 'due' in mine


def cases_of(session, table, quiet=False):
    """The entries of the ledger whose case is open for a session. What is only recorded is not one yet."""
    return [f for f in table.values() if f['case'] and f['case']['session'] == session and (quiet or not f['case'].get('quiet'))
            and (share.speaks() or f['case'].get('sure'))]


def mark(session, table, tasks):
    """The file the Stop hook tests to start at all: something is owed, or a case is open."""
    path = base_path(session) + '.case'
    if cases_of(session, table) or any(t['view']['due'] for t in tasks):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, 'a').close()
    else:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(path)


# ---------------------------------------------------------------- what the session is told

def gone(task, snap):
    """Why the processes of a task are gone while it is still listed, or ''."""
    if task['type'] == 'command' and task['commands']:
        pid, command = task['commands'][0]
        words = programs.simple(command)
        if not snap.children.get(pid) and waits.parse_wait(command) is None and not task.get('loose') \
                and not (words and programs.name_of((snap.procs[pid]['argv'] or [''])[0]) not in programs.SHELLS):
            return 'posible zombi: su proceso no tiene ningún hijo vivo'
    return ''


def silence(task, scan, now):
    """What a silent helper looks like, or ''."""
    quiet = now - util.file_mtime(task['path'])
    pending = scan['pending']
    if quiet < QUIET_S or any(c['name'] in stalls.AGENT_TOOLS for c in pending):
        return ''
    if any(c['name'] == 'Bash' for c in pending):
        return f'no escribe desde hace {util.span(quiet)}; mira si su orden sigue en marcha'
    return f'posible zombi: no escribe desde hace {util.span(quiet)} y no tiene ninguna orden en marcha'


def name_of(kind, task_id, title):
    return f'{"ayudante" if kind == "agent" else "orden"} {task_id} «{title}»'


def progress_words(seen):
    if seen.get('advanced'):
        return f'último avance medido a las {clock(seen["advanced"])}'
    return 'sin ningún avance medido' if seen.get('measured') or seen.get('pos') else 'el programa no puede medir su avance'


def measure(task, now):
    """The facts of one task for its review, as one line."""
    view, rec, seen = task['view'], task['rec'], task['seen']
    bits, hints = [progress_words(seen)], [progress.stuck(seen)]
    if task.get('broken'):
        bits.append(task['broken'])
    elif task['type'] == 'agent':
        scan = stalls.scan(task['path'], now) or {'pending': [], 'calls': []}
        full = stalls.scan(task['path'], now, since=rec['start']) or scan
        if (task.get('born') or rec['start']) < rec['start'] - 60:
            bits.append(f'desde su último encargo; el ayudante existe desde hace {util.span(now - task["born"])}, que no cuenta')
        bits.append(f'{util.span(stalls.waited(full["calls"], rec["start"], now, ("wait",)))} en esperas')
        pending = next(iter(scan['pending']), None)
        bits.append(f'ahora «{stalls.head(pending["command"], 80) or pending["name"]}» desde hace '
                    f'{util.span(now - pending["start"])}' if pending else 'ahora entre dos órdenes')
        errors = Counter(goals.alike(c['error']) for c in full.get('every') or [] if c.get('error')).most_common(1)
        if not hints[0] and errors and errors[0][1] >= LOOP_ERRORS:
            hints.append(f'posible bucle: el mismo error {errors[0][1]} veces («{util.clip(errors[0][0], 70)}»)')
        hints.append(silence(task, scan, now))
    else:
        if view['queued'] or waits.parse_wait(task['command']):
            bits.append(f'{util.span(now - rec["start"])} en esperas')
        written = util.file_mtime(task['output']) if task['output'] else 0
        bits.append(f'última salida a las {clock(written)}' if written else 'no se ve cuándo escribió por última vez')
        bits.append(f'ahora «{task["title"]}»' + (f' ({view["waiting"]})' if view['queued'] else ''))
    if task.get('nothing'):
        hints.append('espera algo que ya terminó o que no existe')
    hints.append(gone(task, task['snap']) if task.get('snap') else '')
    head = f'{name_of(task["type"], task["id"], task["title"])}: {minutes(view["age"])} en marcha'
    if view['tries'] > 1:
        head += f', {view["tries"]} intentos'
    if view['allowed']:
        reason = ((task['found']['clock'].get('acc') or {}).get('decided') or {}).get('reason')
        head += f', quien puede decidirlo dijo que siga hasta las {clock(view["allowed"])}' + (f' («{util.clip(reason, 120)}»)' if reason else '')
    elif view['past']:
        head += f', {limits.why_past(view)}'
    if spent(task, now):
        head += f', {overdue.SPENT}'
    if task.get('under_way'):
        bits.append(f'está en medio de {task["under_way"]}, que no se corta')
    if task.get('mentions') and spent(task, now):
        bits.append(overdue.MENTIONS + task['mentions'])
    passed = (task.get('left') or task['found']['clock'].get('acc') or {}).get('until')
    if passed and passed <= now:
        bits.append(f'dijiste que acababa a las {clock(passed)}')
    answers = [f'{a["verdict"]} a las {clock(a["at"])}' for a in (rec.get('records') or [])[-2:]]
    if answers:
        bits.append('respuestas anteriores: ' + ', '.join(answers))
    how = (f'pregúntaselo con SendMessage a {task["id"]}' if task['type'] == 'agent'
           else f'lee su salida ({task["output"] or "la herramienta que lee tareas en segundo plano"})')
    return (f'{head}; ' + '; '.join(bits) + ''.join(f'. Pista: {h}' for h in dict.fromkeys(filter(None, hints)))
            + f'. Para revisarla, {how}.')


def case_age(found):
    return sum(c['seconds'] for c in found['cuts'])


def case_line(found):
    case = found['case']
    return (f'{name_of(case["type"], case["id"], case["title"])}: {minutes(case_age(found))} de trabajo, '
            f'{WHAT.get(case.get("how"), "cortada")} a las {clock(case["at"])} y sin cerrar. Relánzala, o registra `--exit replaced '
            '--by <id>` o `--exit not-needed --reason "<por qué nadie la necesita>"`.')


def spent(task, now):
    """True when nobody but the owner can give this work more time (R16f)."""
    mine = task.get('left')
    return total.over(task['view']) if mine is None else left.over(mine, left.began(mine, task['rec']['start']), now)


def notice(session, items, now):
    """The text of one review, with everything that is owed: one wake-up for all of it."""
    lines = '\n'.join('- ' + (measure(task, now) if task else case_line(found)) for _, task, found in items)
    verdicts = 'correcto|bucle|zombi|atascada'
    loose = any(task and task.get('left') is not None and not spent(task, now) for _, task, _ in items)
    long = [task for _, task, _ in items if task and task.get('left') is None and account.limit(task['view'], now)]
    asks = (' Las que pasan de su límite dan cuenta de sí, con datos del disco: añade `--produced "<qué ha producido desde la '
            'revisión anterior>" --time-in "<en qué se le va el tiempo y a quién espera>" --until HH:MM` (la hora a la que acaba, '
            f'{settings.TASK_HARD_LIMIT_MIN} min como mucho; en una cola que avanza vale `--position N`).') if long else ''
    if any(not task['view']['allowed'] for task in long):
        asks += ' Si no puedes darla, córtala o pásasela a otro.'
    if any(task and task['view']['old'] and not task['view']['allowed'] and not spent(task, now) and task.get('left') is None and not task['rec'].get('loose')
           and party(session, task['cwd']) == 'alone' for _, task, _ in items):
        asks += signed.SIGN.format(session=session)
    asks += ' ' + left.ASK.format(most=settings.SERVICE_MAX_MIN // 60) if loose else ''
    gone_by = [{'over': True, 'mentions': task.get('mentions')} for _, task, _ in items
               if task and spent(task, now) and not task.get('under_way')]
    asks += ' ' + overdue.ends(gone_by, session) if gone_by else ''
    return (f'Revisión de tareas en segundo plano: {len(items)} lleva(n) tiempo sin una revisión válida o se cortó sin '
            f'cerrar. Las lanzaste tú y solo tú respondes de ellas.\n{lines}\n'
            'Estos datos ayudan, no son la revisión, y que haya actividad no basta. Pregunta a cada ayudante qué está '
            'haciendo, o lee la salida de cada orden; comprueba que hace lo que encargaste, que no da vueltas sobre lo mismo y que '
            f'no está muerta. Si algo va mal, corrígela, párala o relánzala. {CHECKS} Después regístralo, una vez por '
            f'tarea: `~/.claude/scripts/supervisor-lock review --session {session} --task <id> --doing "<qué está '
            f'haciendo>" --as-ordered yes|no --verdict {verdicts} --did "<qué has preguntado o leído y qué has '
            'hecho>"`. Respuestas que se admiten: `correcto` solo con avance medido y por debajo de su límite o de la hora que le dieron; '
            '`--expect-min <minutos en total>` para dar más tiempo a algo que avanza; `--exit park` para algo que solo '
            f'espera en cola mientras haces otra cosa.{asks}')


def owed(session, tasks, table):
    """What the session is asked about: [(where `asked` and `kept` are written, live task or None, ledger entry)]."""
    return [(t['left'] if t.get('left') is not None and not share.speaks() else t['found']['clock'], t, t['found'])
            for t in tasks if t['view']['due']] \
        + [(f['case'], None, f) for f in cases_of(session, table)]


def to_tell(items, now):
    """True when the session has to be told now: something was never told, or a step ago; or an hour came."""
    for holder, task, _ in items:
        acc = (holder.get('acc') or {}) if task else {}
        hour = acc.get('until') or holder.get('until') or 0
        if now - (holder.get('asked') or 0) >= limit_s() or hour and holder['asked'] < hour <= now:
            return True
    return False


def told_now(items, now):
    for holder, task, _ in items:
        holder['asked'] = now
        if task:
            task['rec']['asked'] = now


# ---------------------------------------------------------------- what the supervisor is told

def holder_words(machine):
    """Who is in front in the queue."""
    for holder in machine.holders().values():
        started = util.num(holder.get('started_ts'))
        return (f', el hueco lo tiene «{util.clip(holder.get("label"), 40)}» del proyecto {holder.get("project")}'
                + (f' desde las {clock(started)}' if started else ''))
    return ''


def facts(task, found, machine):
    """What the supervisor is told about one piece of work: state, last progress and, when queued, who is in front."""
    if task is None:
        reason = found['case'].get('reason')
        return (f'{WHAT.get(found["case"].get("how"), "cortada")} a las {clock(found["case"]["at"])} y sin cerrar'
                + (f'; su sesión dice que no hace falta: «{reason}»' if reason else ''))
    view = task['view']
    if view['queued']:
        since = util.parse_ts((view['entry'] or {}).get('queued'))
        words = 'en cola' + (f' desde las {clock(since)}' if since else '') + f' ({view["waiting"]})' + holder_words(machine)
        if task['type'] == 'job' and task['rec']['session'] not in machine.cli_pids:
            words += ', y la sesión que lo lanzó ya no está'
    else:
        words = {'test': 'ejecutando un test o una compilación', 'service': 'sirve sin terminar',
                 'other': 'en marcha sin test ni compilación'}[view['mode']]
    if task.get('nothing'):
        words += '; espera algo que ya terminó o que no existe'
    if task.get('broken'):
        words += f'; {task["broken"]}'
    return f'{words}; {progress_words(task["seen"])}'


def overdue_items(row, tasks, table, machine, now):
    """What the supervisor is due to hear of one session now: [item], each with its place in the queue, if it has one."""
    speaks, items, session = share.speaks(), [], row['cli']
    for task in tasks:
        mine, view, found = task['found']['clock'], task['view'], task['found']
        said, mine_left = [], task.get('left')
        if mine_left is not None and not speaks:
            alive = session in machine.cli_pids
            if left.due(mine_left, left.began(mine_left, task['rec']['start']), alive, now):
                items.append(left.item(task, mine_left, name_of(task['type'], task['id'], task['title']), alive, now,
                                       share.tree(dict(task, snap=machine.snap)), facts(task, found, machine), task['under_way'], task['mentions']))
            continue
        if mine_left is not None and left.owed(mine_left, left.began(mine_left, task['rec']['start']), now) is None:
            continue
        if not view['aside'] and (speaks or not task['rec'].get('loose')):
            acc = mine.setdefault('acc', {})
            if mine.get('told') and not acc.get('told'):
                acc['told'] = mine['told']
            said = account.facts(acc, view, now, not speaks)
        quiet = (mine.get('acc') or {}).get('decided', {}).get('how') == 'justified'
        rule = (speaks or task.get('nothing')) and overdue.due(mine, view, now)
        over = spent(task, now)
        fresh = over and mine.setdefault('acc', {}).get('cut') != task['rec']['start']      # told at once, in each try (R16f)
        if not said and not fresh and (not rule or quiet and not speaks):
            continue
        if over:
            said = [overdue.SPENT] + said
            mine['acc']['cut'] = task['rec']['start']
        if over and task.get('mentions'):
            said = said + [overdue.MENTIONS + task['mentions']]
        if task.get('under_way'):
            said = said + [f'está en medio de {task["under_way"]}']
        words = facts(task, found, machine)
        about = account.words(mine.get('acc') or {}, task['seen']) if account.limit(view, now) else ''
        items.append({'clock': mine, 'name': name_of(task['type'], task['id'], task['title']), 'age': view['age'], 'live': True,
                      'tries': view['tries'], 'account': not rule, 'pool': view['pool'] if view['queued'] else '',
                      'tree': share.tree(dict(task, snap=machine.snap)), 'over': over, 'under_way': task.get('under_way'),
                      'mentions': task.get('mentions'),
                      'repeat': bool(mine.get('told')), 'facts': '; '.join(filter(None, [words, *said, about]))})
    for found in table.values():
        case = found['case']
        if case and case['session'] == session and (speaks or case.get('sure')) and overdue.case_due(found, found['clock'], now):
            items.append({'clock': found['clock'], 'name': name_of(case['type'], case['id'], case['title']), 'age': case_age(found),
                          'tries': sum(not c['env'] for c in found['cuts']), 'facts': facts(None, found, machine), 'pool': '',
                          'gone': True})
    return items


def lines_for(row, now, machine, queues):
    """(the `TASKOVERDUE` line of one session in this poll or '', its tasks). Queued work goes to `queues`, for a line of its
    own."""
    session, cwd = row['cli'], row.get('cwd')
    with session_file(session, now, machine) as state, ledger(cwd, now, machine) as table:
        tasks = look(session, cwd, state, table, now, machine)
        if tasks or any(found['case'] and found['case']['session'] == session for found in table.values()):
            queues.setdefault('pending', set()).add(session)    # something that time alone can make due
        if waits.driven_by_developer(row, now):
            return '', tasks
        items = overdue_items(row, tasks, table, machine, now)
        waiting = [i for i in items if i['pool']]
        for item in waiting:
            pool = queues['pools'].setdefault(item['pool'], {})
            # one that gets to its limit soon after the line of its queue goes in the next one
            if not item['repeat'] and now - pool.get('told', 0) < limits.cap(settings.TASK_HARD_LIMIT_MIN) \
                    and pool.get('told') != now:
                (item['clock'].get('acc') or {}).pop('told', None)
                continue
            pool['told'] = now
            queues['lines'].setdefault(item['pool'], []).append(overdue.line(session, row['id'], [item], now))
        items = [i for i in items if not i['pool']]
        share.told(session, items, now)
        return overdue.line(session, row['id'], items, now) if items else '', tasks


def left_behind(key, known, now, machine, still):
    """The lines of the loose processes of this project whose session is over and is in no list any more (R16a)."""
    lines, snap = [], machine.snap
    for session, tops in programs.started_by(snap).items():
        if session in known or session in machine.cli_pids or not any(left.old(snap.procs[pid]['start'], now) for pid in tops):
            continue
        saved = util.read_json(base_path(session) + '.bounded.json', {})
        cwd = (saved.get('cwd') if isinstance(saved, dict) else None) or snap.cwd(tops[0])
        if not cwd or goals.key_of(cwd) != key or still(cwd):
            continue
        with session_file(session, now, machine) as state:
            state['cwd'], items, kept = cwd, [], {}
            for task in worklist.tasks_of(session, cwd, now, machine, state)[0]:
                if not task.get('loose') or not left.old(task['start'], now):
                    continue
                mine = kept[task['id']] = state['left'].get(task['id']) or {}
                if left.due(mine, left.began(mine, task['start']), False, now):
                    tree = share.tree(dict(task, rec={'loose': True}, snap=snap))
                    items.append(left.item(task, mine, name_of('command', task['id'], task['title']), False, now, tree,
                                           **total.state_of(task, [], snap)))
            state['left'] = kept
            if items:
                share.told(session, items, now)
                lines.append(overdue.line(session, session, items, now))
    return lines


def queue_line(pool, lines):
    """All the queued work of one queue, in one line (R8b)."""
    if len(lines) == 1:
        return lines[0]
    works = [re.sub(r'^TASKOVERDUE (\S+) 1 tarea\(s\) por encima de su límite: (.*?\.) (?:' + overdue.ENDS.pattern + r').*$', r'\1 \2', line)
             for line in lines]
    flags = [{'over': overdue.SPENT in line, 'mentions': overdue.MENTIONS in line, 'under_way': 'está en medio de ' in line, 'live': True}
             for line in lines]
    return (f'TASKOVERDUE cola «{pool}»: {len(lines)} tarea(s) por encima de su límite: {" ".join(works)} '
            f'{overdue.ends(flags, "<la de cada una>")}')


def held(cwd, now, still):
    """What holds the end of the supervisor's turn: the told work that is still open after looking again (R9c)."""
    with ledger(cwd) as table:
        sessions = overdue.told(table)
    machine = stalls.Machine(ask=dict) if sessions else None
    for session in sessions:
        where = (util.read_json(base_path(session) + '.bounded.json', {}) or {}).get('cwd') or cwd
        try:
            if not still(where):
                with session_file(session, now, machine) as state, ledger(where, now, machine) as table:
                    look(session, where, state, table, now, machine)
        except (Exception, SystemExit):     # the turn is held with what was told; the watcher reports a failing look
            continue
    with ledger(cwd) as table:
        lines = overdue.hold(table) if sessions else ''
    return 'Antes de terminar el turno. ' + lines if lines else ''


# ---------------------------------------------------------------- what is answered

def party(session, cwd):
    """Who answers: `supervisor` (holds the supervision of the session's project), `session` (supervised by another) or
    `alone` (no other session supervises it). Without the variable of the CLI it is taken for the session."""
    from .. import census, lock as lock_mod
    asker = os.environ.get('CLAUDE_CODE_SESSION_ID') or session
    held_lock = lock_mod.lock_containing(cwd, list(lock_mod.read_locks().values()), session)
    if not held_lock:
        return 'alone'
    owner = {held_lock['session_id']: held_lock}
    if census.local_owner_of(session, owner):
        return 'alone'
    return 'supervisor' if asker != session and census.local_owner_of(asker, owner) else 'session'


def park(state, tasks, task, mine, now):
    if not task['view']['queued']:
        return 'solo se aparca lo que espera en una cola; lo que ejecuta tiene su límite'
    if mine.get('parks'):
        return 'este trabajo ya se aparcó una vez'
    if not other_product(state, tasks, task, now):
        return (f'ni tú ni tus ayudantes habéis producido nada en otra cosa en los últimos '
                f'{settings.OTHER_WORK_IDLE_MIN} min')
    limits.attended(mine)
    mine.update(parked=now, parks=1, since=task['view']['counted'], reviewed=now)
    return ''


def answer(args, state, tasks, task, session, cwd, now):
    """Record the review of a live task. '' or why it is refused (R5, R6, R8, R16d)."""
    rec, found, view, seen = task['rec'], task['found'], task['view'], task['seen']
    mine, speaks = found['clock'], share.speaks()
    why = exits.badly_written(args, mine.get('texts') or [] if speaks else [])
    if why:
        return why
    acc = mine.setdefault('acc', {})
    measured = (seen.get('advanced') or 0) > (mine.get('reviewed') or rec['start'])
    if args.exit == 'park':
        why = park(state, tasks, task, mine, now)
    elif args.exit:
        why = f'--exit {args.exit} solo vale para una tarea cortada'
    elif task.get('left') is not None and args.verdict == 'correcto':
        task['left']['title'] = task['title']
        why = left.give(args, 'justified', task['left'], rec['start'], session, cwd, now)
    elif args.expect_min:
        who = party(session, cwd)
        why = limits.declare(found, mine, view, args.expect_min, who, seen, rec['start'], now)
        if not why:
            acc.update(hours=[], until=None, at=now, bare=True)
            if who == 'supervisor':
                account.ruled(acc, 'justified', now + limits.cap(args.expect_min) - view['counted'], now)
    elif args.verdict == 'correcto':
        if speaks:
            why = exits.untrue(mine, view, seen, progress.stuck(seen), gone(task, task['snap']), now)
        elif view['old'] and not view['aside'] and not view['allowed']:
            why = f'lleva {util.span(view["counted"])}, más de lo que se puede aprobar: cámbialo, párala o registra una salida'
        elif task.get('nothing'):
            why = 'espera algo que ya terminó o que no existe: párala'
        why = why or account.refused(args, acc, view, now)
        if not why:
            limits.approved(mine, view, measured, now)
            if view['mode'] == 'test' and view['past'] and acc.get('until'):
                # its hour is its limit from here on (R16d); it ends before when nothing advances, as with --expect-min
                mine.update(expect=view['counted'] + acc['until'] - now, expect_at=now)
            account.reviewed(acc, measured)
    else:
        mine.update(bad=now, answered=now)
        mine['reviewed'] = mine.get('reviewed') or 0
        if not mine['reviewed']:
            del mine['reviewed']
    if why:
        return why
    records = (rec.get('records') or [])[-9:]
    rec['records'] = records + [{'at': now, 'doing': util.clip(args.doing, 400), 'as_ordered': args.as_ordered,
                                 'verdict': args.verdict, 'did': util.clip(args.did, 400), 'advanced': seen.get('advanced')}]
    mine['texts'] = ((mine.get('texts') or []) + [exits.mark(args)])[-TEXTS_KEPT:]
    rec['reviewed'] = now
    return ''


def decide(args, task, session, cwd, now):
    """Who supervises some work answers about it (R16d); past its most, with nobody above, another agent (R16e). '' or why not."""
    mine, view, loose, who = task['found']['clock'], task['view'], task.get('left'), party(session, cwd)
    acc = mine.setdefault('acc', {})
    if who == 'session':
        return '--decide es de quien supervisa esta sesión'
    if loose is not None:
        loose['title'] = task['title']
        return left.give(args, args.decide, loose, task['rec']['start'], session, cwd, now, who == 'supervisor')
    if not (args.reason or '').strip() and args.decide == 'justified':
        return 'falta --reason: di por qué se justifica que siga'
    until = None
    if args.decide == 'justified':
        most = limits.given_most(view['mode'])
        until = account.hour(args.until or '', now, most)
        if until is None:
            return f'para justificarla hace falta --until HH:MM, una hora que esté por venir y a {most // 3600} h como mucho'
        why = signed.unsigned(task, session, cwd, now) if who == 'alone' and view['old'] else ''
        why = why or total.give(args, acc, until, total.last(view, now), session, cwd, now)
        if why:
            return why
    acc['decided'] = {'how': args.decide, 'at': now, 'until': until, 'reason': util.clip(args.reason or '', 300),
                      'title': task['title'], **({'order': acc['order']} if acc.get('order') else {})}
    account.ruled(acc, args.decide, until, now)
    if until and 'due' in mine:             # the supervisor attended it: what is still owed is owed from the next question on
        mine['due'] = max(now, (mine.get('asked') or 0) + limit_s())
        mine.pop('ruled', None)
    mine.pop('line', None)
    mine.pop('held', None)
    return ''


def heir_of(args, state, tasks, cwd):
    """(goal, start) of what `--by` names, or None."""
    for task in tasks:
        if args.by in [task['id']] + [w for w, _ in task.get('waiters') or []]:
            return task['rec']['goal'], task['rec']['start']
    done = (state.get('results') or {}).get(args.by)
    if done:
        return done['goal'], done['start']
    record = worklist.cloud_ledger(cwd).get(args.by)
    if record and record.get('state') in ('queued', 'sent', 'done'):
        return goals.goal_of(worklist.run_task(args.by, record, cwd)), when(record.get('created')) or 0
    return None


def close_case(args, state, tasks, table, goal, session, cwd, now):
    """A way out for a task that was cut: replaced by another, or nobody needs it (R7d, R7e). '' or why not."""
    found = table[goal]
    case = found['case']
    if args.exit == 'replaced':
        heir = heir_of(args, state, tasks, cwd) if args.by else None
        if not heir:
            return f'--by {args.by}: no hay ninguna tarea viva, terminada bien ni pasada en la nube con ese id'
        if heir[1] < case['at'] - goals.SAME_MOMENT_S:
            return f'--by {args.by} empezó antes de que esta se cortara: no la sustituye'
        if any(e['how'] == 'replaced' and e['by'] == args.by for other in table.values() for e in other['ends']):
            return f'--by {args.by} ya sustituye a otra'
        goals.inherit(table, goal, heir[0], session, args.by, now)
    elif args.exit == 'not-needed':
        if exits.vague(args.reason or ''):
            return '--reason no dice nada concreto: di qué ha pasado para que nadie necesite este trabajo'
        if party(session, cwd) == 'session':
            case.update(quiet=True, reason=util.clip(args.reason, 300))
        else:
            goals.close(found, 'not-needed', session, now, reason=util.clip(args.reason, 300))
            if not (found['clock'].get('acc') or {}).get('cut'):       # its time was spent: relaunched, it goes on with it (R16f)
                found.update(clock={}, shadow={}, cuts=[])
    else:
        return 'la tarea ya no vive: registra `--exit replaced --by <id>` o `--exit not-needed --reason "…"`'
    return ''


def called(task, wanted):
    """True when `wanted` names a task: by its id, by a wait for it, or by its process."""
    names = {task['id']} | {w for w, _ in task.get('waiters') or []}
    return wanted in names or ':' in wanted and any(wanted.split(':')[0] == str(pid) for pid, _ in task['commands'])


def record(args, session, cwd, now, machine):
    """One answer, from whoever gives it: (exit code, what is said, the live task or None, whether it is owed here)."""
    with session_file(session, now, machine) as state, ledger(cwd, now, machine) as table:
        tasks = look(session, cwd, state, table, now, machine)
        wanted = re.sub(r'^agent-', '', args.task)
        task = next((t for t in tasks if called(t, wanted)), None)
        if task:
            task['snap'] = machine.snap
            if args.decide:
                why = decide(args, task, session, cwd, now)
            else:
                said = share.speaks() and args.verdict == 'correcto' and not args.exit and not args.expect_min
                word = said and share.refusal(task['found']['clock'], task['view'], task['seen'], progress.stuck(task['seen']),
                                              gone(task, machine.snap), now)
                why = answer(args, state, tasks, task, session, cwd, now)
                if said:
                    share.answered(session, task, word or ('account' if why else ''), now)
        else:
            goal = next((g for g, f in table.items() if f['case'] and f['case']['id'] == wanted
                         and f['case']['session'] == session), None)
            if goal is None:
                return 1, f'{args.task} no es una tarea viva de esta sesión; si ha terminado, no hay nada que registrar', None
            why = close_case(args, state, tasks, table, goal, session, cwd, now)
        if why:
            return 2, f'no se registra, {why}', task
        mark(session, table, [t for t in tasks if t['found']['clock'].get('due')])
        hours = task and (task.get('left') or task['found']['clock'].get('acc'))
        until = (hours or {}).get('until') or 0
    what = args.decide or args.exit or args.verdict
    if task and task.get('left') is not None and until > now:
        return 0, (f'registrada {args.task} ({what}); nadie vuelve a preguntar por ella hasta las '
                   + time.strftime('%H:%M del %d/%m', time.localtime(until))), task
    return 0, (f'registrada {args.task} ({what})' + (f'; su hora son las {clock(until)}' if until > now else '')
               + f'; si sigue viva, la siguiente vence a las {clock(now + limit_s())}'), task


# ---------------------------------------------------------------- what the rest of the supervisor calls

def due_now(session, cwd, renew, now, machine):
    """(live tasks, or None when nothing of the session is left; text of what is owed to tell now, or ''; whether anything
    is owed). With `renew` it is told once, and again only after another `task_review_min` without an answer."""
    with session_file(session, now, machine) as state, ledger(cwd, now, machine) as table:
        tasks = look(session, cwd, state, table, now, machine)
        if session not in machine.cli_pids:
            return (tasks or None), '', False
        items = owed(session, tasks, table)
        if not items or renew and not to_tell(items, now):
            return tasks, '', bool(items)
        for task in tasks:
            task['snap'] = machine.snap
        if renew:
            told_now(items, now)
        return tasks, notice(session, items, now), True


def gate(session, cwd, now, machine):
    """(live tasks, text that holds the end of the turn or '', whether anything is owed)."""
    with session_file(session, now, machine) as state, ledger(cwd, now, machine) as table:
        tasks = look(session, cwd, state, table, now, machine)
        items = owed(session, tasks, table)
        held_now = [holder for holder, *_ in items if (holder.get('kept') or 0) < settings.WAITS_STOP_BLOCKS_MAX]
        for holder in held_now:
            holder.update(kept=(holder.get('kept') or 0) + 1, asked=now)
        for task in tasks:
            task['snap'] = machine.snap
        return tasks, notice(session, items, now) if held_now else '', bool(items)


def listing(session, cwd, now, machine, as_json):
    with session_file(session, now, machine) as state, ledger(cwd, now, machine) as table:
        tasks = look(session, cwd, state, table, now, machine)
        for task in tasks:
            task['snap'] = machine.snap
        cases = cases_of(session, table)
        if as_json:
            print(json.dumps([{'id': t['id'], 'type': t['type'], 'title': t['title'], 'start': t['start'],
                               'testing': t['view']['mode'] == 'test', 'due': t['found']['clock'].get('due'),
                               'records': t['rec'].get('records') or [], 'facts': measure(t, now)} for t in tasks]
                             + [dict(f['case'], due=f['clock'].get('due'), facts=case_line(f)) for f in cases],
                             indent=2, ensure_ascii=False))
            return 0
        for task in tasks:
            word = 'DUE' if task['view']['due'] else 'TEST' if task['view']['mode'] == 'test' else 'OK'
            print(f'{word} {measure(task, now)}')
        for found in cases:
            print(f'CASO {case_line(found)}')
        print(f'review: {len(tasks)} tarea(s) en segundo plano' + (f' y {len(cases)} caso(s) sin cerrar' if cases else ''))
    return 0


def covers(session, agent, now, window):
    """True when a helper was asked about or answered for in the last window."""
    data = util.read_json(base_path(session) + '.bounded.json', {})
    rec = ((data.get('tasks') if isinstance(data, dict) else None) or {}).get(agent) or {}
    return now - (rec.get('reviewed') or 0) < window or now - (rec.get('asked') or 0) < window
