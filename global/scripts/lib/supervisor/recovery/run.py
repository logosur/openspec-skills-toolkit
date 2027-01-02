"""The recovery as the command `recover`, the waking task and the timer use it (design D5 to D7, D10). `rules` decides,
`facts` reads, `record` keeps and `texts` writes; here they are put in order."""
import glob
import hashlib
import os
import time

from . import facts, probe, record, records, rules, texts
from .. import accounting, human_turns, lock, revival, settings, transcripts, util

SLEEP_S = 5
REPEAT_MIN = 240
_TELL_NOT = ('went-on', 'stopped', 'recovered')


def config():
    found = settings._load_raw('supervision', {}).get('recovery')
    return found if isinstance(found, dict) else {}


def _limits():
    return rules.limits(config())


def _name(project):
    return str(project or '').rstrip('/').rsplit('/', 1)[-1]


def acting(machine, project):
    """(mode, None) when an attempt may be made for `project`, else (mode, why not)."""
    given = config()
    mode = given.get('mode', 'look')
    if mode == 'off':
        return 'off', 'switched off'
    listed = given.get('on') if isinstance(given.get('on'), list) else []
    if mode != 'on' and project not in listed and _name(project) not in listed:
        return 'look', 'the mode is look and the project is not in the list'
    unproven = machine.not_proven(project)
    return ('look', unproven) if unproven else ('on', None)


def owner_said(words, session=None):
    """Whether the developer typed `words` in this session within `presence_min`, for certain: a recovery rests on it."""
    cli = session or os.environ.get('CLAUDE_CODE_SESSION_ID')
    path = transcripts.session_files(cli, os.getcwd())[0] if cli else None
    if not path or not words or not words.strip():
        return False
    presence = settings._load_raw('supervision', {}).get('presence_min', 20) * 60
    found = human_turns.last_proven_human_input(path, time.time() - presence, with_text=True)
    return bool(found) and ' '.join(words.split()).lower() in ' '.join(str(found[1]).split()).lower()


# -------------------------------------------------------------------------------------------------- notices of its own

def _tell(machine, data, project, what, detail=None):
    """Tell the owner and keep the notice, one for each project; the same one is not sent twice."""
    kept = data.setdefault('notices', {}).get(project)
    if kept and kept['what'] == what:
        return
    data['notices'][project] = {'what': what, 'detail': detail or {}, 'last': machine.now()}
    machine.notify(*texts.notice(what, project, detail or {}))


def _projects(data, given):
    """The projects of the record that `given` names, by path or by folder."""
    known = set(data.get('notices', {})) | {one.get('project') for one in data['attempts'].values()}
    return [one for one in known if one and given in (one, _name(one))] or [given]


def ack(project):
    with record.locked() as data:
        for one in _projects(data, project):
            data.get('notices', {}).pop(one, None)


def rearm(machine, project):
    with record.locked() as data:
        for one in _projects(data, project):
            data['rearmed'][one] = machine.now()
            data.get('notices', {}).pop(one, None)


# ------------------------------------------------------------------------------------------------------------ attempts

def _end(machine, data, attempt, outcome, tell=None, detail=None):
    attempt.update(step='ended', outcome=outcome, ended_at=machine.now(), held=None)
    if outcome == 'recovered':
        data.get('notices', {}).pop(attempt['project'], None)
    if tell:
        _tell(machine, data, attempt['project'], tell, detail)


def _none(why):
    return {'do': 'none', 'why': why}


def _examine(machine, data, row, lim):
    session, project = row['app_session'], row.get('project')
    found = machine.facts(session, row)
    other = record.in_course(data)
    attempts = [{'at': one['at'], 'outcome': one.get('outcome')} for one in record.of_project(data, project)
                if one['step'] != 'planned' or one['session'] != session]
    found.update(another=other['id'] if other else None,
                 budget=rules.budget(attempts, machine.now(), lim, data['rearmed'].get(project)))
    return rules.finding(found, lim, machine.now()), found


def plan(machine, session, project, row):
    """A planned attempt for `session`, or the one it has open; None when it cannot be recorded."""
    state = machine.machine(session)
    try:
        with record.locked() as data:
            open_one = record.open_of(data, session)
            if open_one:
                return open_one['id']
            return record.add(data, {'session': session, 'project': project, 'at': machine.now(), 'row': row,
                                     'process': state['process'], 'last_step': state['last_step']})
    except record.Unwritable:
        return None


def _same_process(attempt, state):
    return list(state['process'] or ()) == list(attempt['process'] or ())


def _ended(attempt, state):
    """Whether the turn that was seen is over: True, False or None when it cannot be read."""
    if not state['process'] or not _same_process(attempt, state):
        return True
    return None if state['in_turn'] is None else not state['in_turn']


def _not_to_be_stopped(machine, attempt):
    return machine.ordered(attempt['session'], attempt['project']) \
        or ('switched off' if acting(machine, attempt['project'])[1] else None)


def begin(machine, rid):
    """Step 2 and 3: save what would be lost, read again what was seen and only then order the stop."""
    lim = _limits()
    try:
        with record.locked() as data:
            attempt = data['attempts'].get(rid)
            if not attempt or attempt['step'] != 'planned':
                return _none('not-planned')
            if machine.now() - attempt['at'] > lim['step_max_min'] * 60:
                _end(machine, data, attempt, 'lapsed')
                return _none('lapsed')
            why = _not_to_be_stopped(machine, attempt)       # an order or the switch given after the plan
            if why:
                _end(machine, data, attempt, 'lapsed')
                return _none(why)
            if record.in_course(data, but=rid):
                return _none('another-first')
            attempt.update(step='saved', step_at=machine.now())
            session, row = attempt['session'], attempt.get('row') or {}
        saved = machine.saved(session, row)
        state = machine.machine(session)
        with record.locked() as data:
            attempt = data['attempts'][rid]
            if attempt['step'] != 'saved':
                return _none('not-planned')
            attempt['saved'] = saved
            if (not _same_process(attempt, state) or state['in_turn'] is not True
                    or (state['last_step'] or 0) > (attempt['last_step'] or 0)):
                _end(machine, data, attempt, 'went-on')
                return _none('went-on')
            if record.in_course(data, but=rid):
                attempt['step'] = 'planned'
                return _none('another-first')
            why = machine.hold(session, attempt['project'])   # design D22: nothing is stopped without it
            if why:
                _end(machine, data, attempt, 'unheld', tell='unheld', detail={'cause': why})
                return _none(why)
            attempt.update(step='stopping', step_at=machine.now(), ordered_at=machine.now())
    except record.Unwritable:
        machine.unhold(session)
        return _none('unrecorded')
    return {'do': 'stop', 'session': session}


def _stopped(machine, data, attempt, state):
    attempt.update(step='stopped', stopped_at=machine.now(), step_at=machine.now(), outcome=None,
                   seen_step=state['last_step'])
    if not machine.rehold(attempt['session']):
        attempt['first_schedule_only'] = True
    if state['last_step'] is not None and state['last_step'] > attempt['ordered_at']:
        attempt['false_stop'] = True
        _tell(machine, data, attempt['project'], 'false-stop')


def _owe(machine, data, attempt, lim):
    """The message of a stopped supervisor: sent, or held for one of the causes of design D5."""
    session, now = attempt['session'], machine.now()
    state = machine.machine(session)
    if not state['process'] or (state['last_step'] or 0) > max(attempt['stopped_at'], attempt.get('seen_step') or 0):
        _end(machine, data, attempt, 'went-on')
        return _none('went-on')
    holds = machine.holds(session)
    if holds.get('replaced'):
        _end(machine, data, attempt, 'replaced')
        return _none('replaced')
    why = rules.held(holds)
    if why:
        cause, when = why
        attempt.update(held=cause, outcome='held')
        attempt.setdefault('held_since', now)
        if when == 'now' or now - attempt['held_since'] >= lim['owed_max_min'] * 60:
            _tell(machine, data, attempt['project'], 'held', {'cause': cause})
        if cause == 'refused':
            attempt.update(step='ended', ended_at=now)
        return _none(cause)
    attempt.update(held=None, outcome=None, step='sent', sent_at=now, step_at=now)
    attempt.pop('held_since', None)
    attempt['kept'] = machine.kept(session)
    attempt.setdefault('message', texts.message(attempt, now, settings.REVIVE_MARKER))
    attempt['digest'] = hashlib.sha256(attempt['message'].strip().encode('utf-8')).hexdigest()
    _plan_send(session, attempt['message'])
    return {'do': 'send', 'session': session, 'text': attempt['message']}


def _plan_send(session, text):
    """The text goes into the plan of `revive`, under the key of its lock: the gate of messages lets through only
    that, once for each time it is written."""
    keys = (os.path.basename(path)[:-5] for path in glob.glob(os.path.join(util.home(), 'locks', '*.json')))
    key = next((one for one in keys if (lock.Store().read(one) or {}).get('session_id') == session), None)
    if not key:
        return
    with revival.revive_locked():
        data = revival.revive_load()
        data[key] = {'session': session, 'kind': 'recover', 'attempts': 1, 'planned_at': time.time(),
                     'message_sha': revival.message_sha(text)}
        revival.revive_save(data)


def answer(machine, rid, text):
    """Step 4: what the application answered and what the machine shows of it."""
    lim = _limits()
    attempt = record.get(rid)
    if not attempt or attempt['step'] != 'stopping':
        return _none('not-stopping')
    said, waited = rules.answer_outcome(text), 0
    while True:
        state = machine.machine(attempt['session'])
        verdict = rules.stop_verdict(said, _ended(attempt, state), waited, lim)
        if verdict:
            break
        machine.sleep(SLEEP_S)
        waited += SLEEP_S
    try:
        with record.locked() as data:
            attempt = data['attempts'][rid]
            attempt['answer'] = str(text or '')[:300]
            if verdict != 'stopped':
                _end(machine, data, attempt, verdict, tell=verdict if verdict not in _TELL_NOT else None)
                return _none(verdict)
            _stopped(machine, data, attempt, state)
            return _owe(machine, data, attempt, lim)
    except record.Unwritable:
        return _none('unrecorded')


def _result(machine, data, attempt, lim):
    verdict = rules.success(dict(machine.success(attempt['session'], attempt), sent_at=attempt['sent_at']),
                            machine.now(), lim)
    if verdict == 'recovered':
        _end(machine, data, attempt, 'recovered')
    elif verdict and attempt['step'] != 'ended':
        _end(machine, data, attempt, verdict, tell=verdict)


def _advance(machine, data, attempt, lim):
    step, now = attempt['step'], machine.now()
    if step in ('planned', 'saved'):
        if now - attempt['at'] > lim['step_max_min'] * 60:
            _end(machine, data, attempt, 'lapsed')
        return _none('planned')
    if step == 'stopping':
        if now - attempt['step_at'] < lim['step_max_min'] * 60:
            return _none('stopping')
        state = machine.machine(attempt['session'])
        if not _ended(attempt, state):
            _end(machine, data, attempt, 'not-executed', tell='not-executed')
            return _none('not-executed')
        _stopped(machine, data, attempt, state)
        return _owe(machine, data, attempt, lim)
    if step == 'stopped':
        return _owe(machine, data, attempt, lim)
    if step == 'sent':
        if not attempt.get('arrived_at'):
            if not machine.arrived(attempt['session'], attempt['digest'], attempt['stopped_at']):
                attempt.pop('sent_at', None)
                return _owe(machine, data, attempt, lim)
            attempt['arrived_at'] = now
        _result(machine, data, attempt, lim)
        return _none(attempt.get('outcome') or 'waiting')
    if attempt.get('outcome') == 'not-executed' and attempt.get('ordered_at') \
            and now - attempt['ordered_at'] < lim['gap_min'] * 60:
        state = machine.machine(attempt['session'])
        if _same_process(attempt, state) and state['in_turn'] is False \
                and (state['last_step'] or 0) <= attempt['ordered_at']:
            _stopped(machine, data, attempt, state)
            data.get('notices', {}).pop(attempt['project'], None)
            return _owe(machine, data, attempt, lim)
    if attempt.get('outcome') in ('still', 'no-result'):
        _result(machine, data, attempt, lim)
    return _none(attempt.get('outcome') or 'ended')


def advance(machine, rid):
    """Take an attempt on from whatever step it is on, by evidence; a run may die after any of them."""
    try:
        with record.locked() as data:
            attempt = data['attempts'].get(rid)
            return _advance(machine, data, attempt, _limits()) if attempt else _none('unknown-attempt')
    except record.Unwritable:
        return _none('unrecorded')


# ------------------------------------------------------------------------------------------------- the task and timer

def _command(rid):
    return f'supervisor-lock recover {rid} --begin'


def _owed(machine):
    """The messages owed, each with its text; they go whatever the switch says."""
    found = []
    for attempt in list((record.load() or {}).get('attempts', {}).values()):
        if attempt['step'] in ('planned', 'saved', 'stopping', 'stopped', 'sent'):
            try:
                if attempt['step'] in ('planned', 'saved') and machine.now() - attempt['at'] <= _limits()['step_max_min'] * 60:
                    continue
                done = advance(machine, attempt['id'])
            except Exception as exc:
                _wrote(f'recovery {attempt.get("id")}: {type(exc).__name__}')
                continue
            if done['do'] == 'send':
                found.append(dict(done, id=attempt['id']))
    return found


def _wrote(why):
    try:
        with record.locked() as data:
            data['last'] = {'why': why}
    except record.Unwritable:
        pass


def for_task(machine):
    """What the waking task gets, in a field of its own: [{id, session, do: `begin` with `command`, or `send` with
    `text`}]. Only one stop at a time; a row that is not `quiet` gets nothing."""
    found = _owed(machine)
    rows = machine.rows()
    if rows is None:
        _wrote('the list of the inventory could not be read: nothing was examined')
        return found
    lim, planned = _limits(), False
    for row in rows:
        session, project = row.get('app_session'), row.get('project')
        if not session or row.get('reason') != 'quiet' or config().get('mode') == 'off':
            continue
        try:
            with record.locked() as data:
                open_one = record.open_of(data, session)
                if open_one and open_one['step'] != 'planned':
                    continue
                try:
                    verdict, seen = _examine(machine, data, row, lim)
                except OSError as exc:
                    # A missing transcript belongs to this row, not the shared attempts file.
                    data['last'] = {'why': f'recovery examination: {type(exc).__name__}'}
                    continue
                if verdict in rules.TOLD:
                    command = next((act['command'] for act in seen.get('acts') or ()), None)
                    _tell(machine, data, project, verdict, {'command': command})
                if verdict != 'hung' or planned:
                    continue
                mode, why = acting(machine, project)
                if why:
                    data.setdefault('looked', {})[session] = {'finding': verdict, 'why': why, 'at': machine.now()}
                    continue
                if record.of_project(data, project) and not open_one:
                    nth = seen['budget']['nth']
                    if nth > 1:
                        _tell(machine, data, project, 'second' if nth == 2 else 'third')
            rid = plan(machine, session, project, row)
        except record.Unwritable:
            break
        except Exception as exc:
            _wrote(f'recovery examination: {type(exc).__name__}')
            continue
        if rid:
            planned = True
            found.append({'id': rid, 'session': session, 'do': 'begin', 'command': _command(rid)})
    return found


def _late(machine, data, rows, lim, now):
    """The clock of the owner: every `quiet` row, and every attempt not recovered, whose last step is `tell_by_min` old.
    Each is said once; a row the inventory has told him of is not said again."""
    seen = {}
    for row in rows:
        last, session = (row.get('last_step') or {}).get('at'), row.get('app_session')
        if row.get('reason') == 'quiet' and last is not None and session:
            seen[session] = (last, row.get('project'),
                             any((one or {}).get('party') == 'owner' for one in row.get('told') or ()))
    for attempt in data['attempts'].values():
        open_one = attempt['step'] != 'ended' or attempt.get('outcome') not in ('recovered', 'went-on', 'lapsed')
        if open_one and attempt.get('last_step') and now - attempt['at'] < rules.DAY_S:
            told = seen.get(attempt['session'], (None, None, False))[2]
            seen[attempt['session']] = (attempt['last_step'], attempt['project'], told)
    said = data.setdefault('late', {})
    for session, (last, project, told) in seen.items():
        if said.get(session) != last and rules.tell_due(last, now, lim, None, told) \
                and not machine.ordered(session, project):
            said[session] = last
            _tell(machine, data, project, 'late', {'minutes': int((now - last) // 60)})


def for_timer(machine):
    """The judge outside the application: results of what was sent, the clock of the owner and the notices again."""
    lim, now = _limits(), machine.now()
    for attempt in list((record.load() or {}).get('attempts', {}).values()):
        try:
            if attempt['step'] == 'sent' and attempt.get('arrived_at') or attempt.get('outcome') in ('still', 'no-result') \
                    or attempt['step'] == 'sent' and machine.arrived(attempt['session'], attempt['digest'],
                                                                     attempt['stopped_at']):
                advance(machine, attempt['id'])
        except Exception as exc:
            _wrote(f'recovery result {attempt.get("id")}: {type(exc).__name__}')
    for step in (lambda: records.sweep(machine), records.daily):
        try:
            step()
        except Exception as err:                          # the rest of the pass goes on
            _wrote(f'the records of the hold could not be read: {type(err).__name__}: {str(err)[:200]}')
    rows = machine.rows()
    if rows is None:
        _wrote('the list of the inventory could not be read: the rows were not looked at')
    try:
        with record.locked() as data:
            _late(machine, data, rows or [], lim, now)
            for project, kept in data.get('notices', {}).items():
                if now - kept['last'] >= REPEAT_MIN * 60:
                    kept['last'] = now
                    machine.notify(*texts.notice(kept['what'], project, kept['detail']))
    except record.Unwritable:
        pass


# ------------------------------------------------------------------------------------------- what `revive` and the
# watchdog call: the command gives them this module (`args.recovery`), so neither of them imports it

def busy():
    """The sessions with an open attempt: its message is the only one they get (R3). A planned one that was never begun
    stops counting when it lapses."""
    lim, now = _limits(), time.time()
    return {one['session'] for one in (record.load() or {}).get('attempts', {}).values()
            if one['step'] != 'ended' and (one['step'] not in ('planned', 'saved') or now - one['at'] <= lim['step_max_min'] * 60)}


def task_field(lines):
    """`for_task`, for the waking task: a failure here is said in `lines` and never stops the rest of its pass."""
    try:
        return for_task(facts.Machine())
    except Exception as err:
        lines.append(f'RECOVERY-FAILED {type(err).__name__}: {str(err)[:200]}')
        return []


def timer_pass():
    """The timer of the machine: one remembered pass of the inventory, where it has one, and then `for_timer`. Returns the
    lines of what failed; it never raises."""
    said = []
    try:
        from ..inventory import run as inventory
        if inventory.mode() != 'off':
            accounting.make_pass('timer')
    except Exception as err:
        said.append(f'INVENTORY-FAILED {type(err).__name__}: {str(err)[:200]}')
    try:
        for_timer(facts.Machine())
    except Exception as err:
        said.append(f'RECOVERY-FAILED {type(err).__name__}: {str(err)[:200]}')
    return said


# ------------------------------------------------------------------------------------------------------------ command

def _listing(machine):
    data = record.load()
    if data is None:
        return ['the file of attempts cannot be read: nothing is stopped']
    lines = [f'{one["id"]} {one["session"]} {_name(one["project"])} {one["step"]} {one.get("outcome") or "-"}'
             f'{" held: " + one["held"] if one.get("held") else ""}' for one in data['attempts'].values()]
    lines += [f'looked at {session}: {one["finding"]}, not acted: {one["why"]}'
              for session, one in data.get('looked', {}).items()]
    lines += [f'notice open for {project}: {one["what"]}' for project, one in data.get('notices', {}).items()]
    if data.get('last'):
        lines.append(data['last']['why'])
    return lines or ['no attempts']


def cmd_recover(args):
    if getattr(args, 'probe', False):
        if args.way and not args.of:
            util.die('recover --probe --way: give --of <cli id> too', 2)
        if args.way:
            print(probe.observe(args.way, args.of))
            held = records.hold.read(args.of)
            if held and held.get('probe'):                # ready for the next way
                probe.set_hold(args.of, held.get('without_second', False))
        elif args.of:
            print(probe.set_hold(args.of, getattr(args, 'without_second', False)))
        else:
            records.daily()
            probe.report()
        return
    machine = facts.Machine()
    if args.list:
        print('\n'.join(_listing(machine)))
        return
    if args.keep:
        with record.locked() as data:
            if args.keep not in data.setdefault('kept', []):
                data['kept'].append(args.keep)
        print(f'KEPT {args.keep}')
        return
    if getattr(args, 'release', None):
        if not owner_said(args.order):
            util.die('REFUSED --release: give --order "<his words>", in a session where the developer has just written '
                     'them', 3)
        found = records.hold.find(args.release)
        for cli in found:
            kept = records.hold.kept(cli)
            records.hold.release(cli)
            print('\n'.join([f'RELEASED {cli}', *(f'  held: {line}' for line in kept)]))
        if not found:
            print(f'NOT HELD {args.release}')
        return
    for name in ('ack', 'rearm'):
        project = getattr(args, name)
        if project:
            if not owner_said(args.order):
                util.die(f'REFUSED --{name}: give --order "<his words>", in a session where the developer has just '
                         'written them', 3)
            ack(project) if name == 'ack' else rearm(machine, project)
            print(f'OK {name} {project}')
            return
    if not args.id:
        util.die('recover needs an attempt id, or --list, --keep, --ack, --rearm', 2)
    if args.show:
        attempt = record.get(args.id)
        if not attempt:
            util.die(f'no attempt {args.id}', 3)
        print(texts.show(attempt, machine.now(), settings.REVIVE_MARKER))
        return
    if args.begin:
        done = begin(machine, args.id)
    elif args.answer is not None:
        done = answer(machine, args.id, args.answer)
    else:
        done = advance(machine, args.id)
    if done['do'] == 'stop':
        print(f'STOP {done["session"]}')
    elif done['do'] == 'send':
        print(f'SEND {done["session"]}\n{done["text"]}')
    else:
        print(f'NONE {done["why"]}')
