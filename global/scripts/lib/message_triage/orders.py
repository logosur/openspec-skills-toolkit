"""The messages of a session and what is known of each: the judge's answer, the version or the reason.

An order is a message that asks for something and is not known to be somebody else's. It waits until it has an accepted
version (MT7) or a reason (MT28)."""
import contextlib
import os
import re
import time

from supervisor import child_skills, settings, util

from . import judge, source, store

_YES = re.compile(r'^(ok|vale|si|yes|adelante)\W*$')


def project_of(cwd, sid=None):
    """The checkout of the project under the skill that the session belongs to, else None (MT1): the one of `cwd` (a lock
    that still supervises, or what `skill-every-session` counts when that is installed), or the one of the supervisor the
    session hangs from, in whatever folder it works."""
    from supervisor import lock as lock_mod
    if not isinstance(cwd, str) or not os.path.isdir(cwd):
        return None
    locks = [one for one in lock_mod.all_lock_files() if lock_mod.lock_still_supervises(one)]
    found = lock_mod.lock_containing(cwd, locks)
    if found:
        return found.get('checkout') or cwd
    counted = getattr(child_skills, 'project_counts', None)
    if counted and counted(cwd):
        return cwd
    if sid and locks:
        from supervisor import session_roles
        parent = session_roles.hangs_from(session_roles.app_record_of_cli(sid))
        owner = next((one for one in locks if parent and one.get('session_id') == parent), None)
        if owner:
            return owner.get('checkout') or cwd
    return None


def loads_the_skill(name):
    """True for one of the skills that put a project under supervision, by its exact name."""
    return child_skills.skill_name(name) in settings.SUPERVISED_SESSION_SKILLS


def only_go_on(text):
    """True for a message of the closed list of the supervision that says nothing but «go on». A bare yes is left to the
    models: it may accept something the session has just proposed, and that is a new order (MT15)."""
    from supervisor import developer
    words = getattr(developer, '_RE_JUST_GO_ON', None)
    folded = util.fold_text(text).strip()
    return bool(words and words.match(folded)) and not _YES.match(folded)


def new(data, **fields):
    data['next'] = data.get('next', 0) + 1
    message = dict({'id': f'm{data["next"]}', 'at': time.time(), 'via': 'prompt', 'sender': 'pending', 'status': 'judged',
                    'kind': None, 'order': True, 'confirmed': False, 'going_on': False, 'stretches': [], 'cause': ''},
                   **fields)
    data['messages'].append(message)
    return message


def job_name(data, message):
    return f'{data["session"]}.{message["id"]}'


def get(data, mid):
    return next((one for one in data['messages'] if one['id'] == mid), None)


def can_go_on(data, message):
    """True when the last order before this message that got a record got a version: that is what there is to go on with
    (MT15). One that still waits for its own is held by itself, whatever this message is."""
    before = data['messages'][:next((at for at, one in enumerate(data['messages']) if one['id'] == message['id']), 0)]
    last = next((one for one in reversed(before) if one['sender'] != 'other'
                 and (one.get('version') or one.get('reason'))), None)
    return bool(last and last.get('version'))


def apply(data, message, found):
    """Take what the judge has said so far into the record."""
    verdict = dict(found['verdict'])
    if verdict['going_on'] and not can_go_on(data, message):    # nothing open to go on with: it is an order
        verdict.update(going_on=False, order=True, stretches=[message['text']])
    message.update(verdict)
    if found.get('ledger_id'):
        message['ledger_id'] = found['ledger_id']
    message.update(first=found.get('first', ''), second=found.get('second', ''), judge_calls=found.get('calls', 0))


def absorb(data):
    """The answers of the judges that came since the last event. Returns the messages that changed."""
    changed = []
    for message in data['messages']:
        if message['status'] != 'judging':
            continue
        name = job_name(data, message)
        found = judge.result(name)
        before = (message['kind'], message['order'], message['confirmed'])
        if found and found.get('verdict'):
            apply(data, message, found)
        if found and found.get('done'):
            message['cause'] = found.get('cause', '')
            message['status'] = 'judged' if found.get('first') else 'not-judged'
            message['judge_ms'] = int((time.time() - message['at']) * 1000)
            with contextlib.suppress(FileNotFoundError):
                os.remove(judge.job_path(name, 'result'))
        elif time.time() > message.get('until', 0) + 3:         # the judge died
            message.update(status='not-judged', cause='the judge did not finish')
        if message['status'] != 'judging':
            store.event('judged', session=data['session'], id=message['id'], kind=message['kind'],
                        order=message['order'], status=message['status'], cause=message['cause'])
        if (message['kind'], message['order'], message['confirmed']) != before:
            changed.append(message)
    return changed


def is_order(message):
    """While its judge works, a message counts as an order: a mistake falls on that side (MT5)."""
    return message['status'] == 'judging' or bool(message['order'])


def waiting(message):
    """True for an order with neither a version nor a reason, that may be his."""
    return bool(is_order(message) and message['sender'] != 'other' and not message.get('version')
                and not message.get('reason'))


def held(message):
    """True for one that a change or an end waits for. A sender that cannot be read counts as him: only a transcript that
    names another origin lets a message go."""
    return waiting(message)


def opened_a_turn(message):
    """False for one that arrived in the middle of a turn that has not ended: its work is never held (MT13)."""
    return not message.get('middle') or bool(message.get('turn_over'))


def resolve(data, transcript):
    """Ask the transcript who sent each message that is still without a sender (MT2). Returns (the ones of another
    origin, that are dropped, and his that carried a mark of the app and have not been judged)."""
    pending = [one for one in data['messages'] if one['sender'] in ('pending', 'unknown')]
    if not pending:
        return [], []
    offsets = [one['offset'] for one in pending if isinstance(one.get('offset'), int)]
    records, used = source.tail(transcript, min(offsets) if offsets else None), data.get('used', [])
    if offsets and not all(source.find(records, one, set(used)) for one in pending):
        records += source.tail(transcript)                  # it was rewritten or it is further back than one read
    dropped, late = [], []
    for message in pending:
        found = source.find(records, message, set(used))
        if not found:
            continue
        key, record = found
        used.append(key)
        message['sender'] = source.sender(record)
        if record.get('type') == 'attachment':
            message['middle'] = True                        # a queued one: it came while a turn ran
        elif not message.get('prompt_id'):
            message['middle'] = False
        if message['sender'] == 'his':
            message.update(voice=source.voice(record), image=source.image(record))
            if message['status'] == 'skipped':
                late.append(message)
        elif message['sender'] == 'other':
            data['messages'].remove(message)
            store.event('not his', session=data['session'], id=message['id'], mark=message.get('mark', ''))
            dropped.append(message)
    data['used'] = used[-400:]
    return dropped, late
