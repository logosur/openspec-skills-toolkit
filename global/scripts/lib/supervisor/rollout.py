"""Where a new control acts, the values of the piece `acceptance`, and the announcement held while a change is on trial.

A new control acts only in the projects the configuration lists for it until its check of real use passes (order-ledger
D14). `acts` is the only function that answers that. The states live in <state>/controls.json: `proving`, `proven` or
`failed`, the order and check that prove the control, and the projects where it last acted; the verdict on that check
writes it. While an installation is on trial (<state>/observing.json, written by the installer before its first file)
a project that is not the proving one and has the last proven texts is told of nothing new (D5). Standard library only.
"""
import contextlib
import fcntl
import glob
import json
import os
import time

from . import projects, util

STATE_DIR = '~/.claude/state/orders'
LEDGER_CONTROL = 'order-ledger'
# What an installed text may not say, and where the installed texts are
TEXT_GLOBS = ('~/.claude/rules/*.md', '~/.claude/skills/*/SKILL.md', '~/.claude/skills/*/reference/*.md',
              '~/.claude/commands/*.md', '~/.claude/CLAUDE.md')
# key: (default, the most the file may say)
NUMBERS = {
    'unfilled_min': (15, 60),          # a ledger not filled for longer is «unknown»
    'nobody_min': (60, 240),           # nobody took it
    'halfway_min': (120, 480),         # no new fact
    'request_min': (60, 240),          # a request for acceptance without a verdict
    'repeat_h': (6, 24),               # the same signal again
    'wait_h': (72, 72),                # the end of a recorded wait, at most
    'review_h': (24, 72),              # the review of an order closed as answered, or taken back
    'reader_min': (3, 10),             # the reader of the place, before another one is asked for
    'shown_requests': (5, 10),         # requests shown with each message
    'phrase_words': (12, 20),
    'check_days': (7, 30),             # the deadline of a check of real use
    'closed_days': (60, 180),          # closed orders listed for the voters
    'closed_orders': (40, 80),
    'before_days': (30, 90),           # orders from before the installation: how far back
    'before_review_days': (7, 14),     # and the deadline of their review
}
GO_ON = ('go on', 'continue', 'carry on', 'keep going', 'go ahead', 'sigue', 'continúa', 'continua', 'adelante', 'prosigue')


def state_dir():
    return os.path.expanduser(STATE_DIR)


def state_file(name):
    return os.path.join(state_dir(), name)


def write_private(path, data):
    """Atomic write of a JSON file only its owner reads, in a folder only its owner enters."""
    folder = os.path.dirname(path)
    os.makedirs(folder, mode=0o700, exist_ok=True)
    os.chmod(folder, 0o700)
    tmp = f'{path}.{os.getpid()}.tmp'
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w', encoding='utf-8') as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


@contextlib.contextmanager
def locked(name):
    """One writer at a time over the files `name` guards."""
    os.makedirs(state_dir(), mode=0o700, exist_ok=True)
    with open(os.open(state_file(name + '.lock'), os.O_RDWR | os.O_CREAT, 0o600), 'r+') as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        yield


# ---------------------------------------------------------------- the piece `acceptance`

def config_path():
    base = os.environ.get('CLAUDE_TOOLKIT_CONFIG_DIR')
    base = os.path.expanduser(base) if base else os.path.expanduser('~/.claude/toolkit/config')
    return os.path.join(base, 'acceptance.json')


def _strings(value):
    return [one for one in value if isinstance(one, str) and one.strip()] if isinstance(value, list) else []


def config():
    """(the values, whether the file is there and cannot be read). A wrong or missing value gives the default, and no
    value passes its maximum."""
    data, damaged = {}, False
    try:
        with open(config_path(), encoding='utf-8') as fh:
            data = json.load(fh)
        damaged = not isinstance(data, dict)
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        damaged = True
    if damaged:
        data = {}
    values = {}
    for key, (default, most) in NUMBERS.items():
        given = util.num(data.get(key))
        values[key] = min(given, most) if given is not None and given > 0 else default
    values['proving'] = data.get('proving') if isinstance(data.get('proving'), list) else []
    values['raised_by'] = 'inventory' if data.get('raised_by') == 'inventory' else 'ledger'
    values['texts_against_the_order'] = _strings(data.get('texts_against_the_order'))
    values['go_on_phrases'] = _strings(data.get('go_on_phrases')) or list(GO_ON)
    return values, damaged


def project_of(folder):
    """The main checkout a folder belongs to, else the folder itself (real path)."""
    real = os.path.realpath(os.path.expanduser(folder or os.getcwd()))
    if projects.common_dir_of(real) or (os.path.isdir(real) and not projects.is_home_or_above(real)
                                        and projects.workspace_marks(real)):
        return projects.resolve(real)['checkout']
    return real


def listed(name, values=None):
    """The projects the configuration lists for the control `name`."""
    values = values or config()[0]
    found = []
    for entry in values['proving']:
        if isinstance(entry, dict) and entry.get('control') == name:
            found += [project_of(one) for one in _strings(entry.get('projects'))]
    return found


# ---------------------------------------------------------------- the states of the controls

def states():
    """(the states by control name, what to say about the file). A file that cannot be read gives the copy before it."""
    path, note = state_file('controls.json'), ''
    for candidate in (path, path + '.previous'):
        try:
            with open(candidate, encoding='utf-8') as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                return {k: v for k, v in data.items() if isinstance(v, dict)}, note
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            pass
        note = 'the states of the controls cannot be read: the copy before them is used, else only the list'
    return {}, note


def _change_states(change):
    with locked('controls'):
        data = states()[0]
        before = json.dumps(data, sort_keys=True)
        change(data)
        if json.dumps(data, sort_keys=True) == before:
            return
        write_private(state_file('controls.json'), data)
        write_private(state_file('controls.json.previous'), data)


def prove(name, order, check, project=None):
    """Put a control on trial: the check of this order proves it."""
    def put(data):
        one = data.setdefault(name, {'since': int(time.time())})
        one.update(state='proving', order=str(order), check=str(check), project=project)
    _change_states(put)


def verdict_on(order, check, met, project):
    def put(data):
        for one in data.values():
            if (one.get('order'), one.get('check')) == (str(order), str(check)) and one.get('project') in (None, project):
                one['state'] = 'proven' if met else 'failed'
    _change_states(put)


def proves(order, check, project):
    """Whether this check is the real test of a control or of an installation on trial."""
    if any((one.get('order'), one.get('check')) == (str(order), str(check)) and one.get('project') in (None, project)
           for one in states()[0].values()):
        return True
    record = observing()
    return bool(record and {'order': str(order), 'check': str(check)} in record.get('checks', []))


def acts(name, folder):
    """Whether the control `name` acts on this folder: everywhere once proven; until then in the listed projects; with a
    configuration that cannot be read, where it last did."""
    one = states()[0].get(name) or {}
    if one.get('state') == 'proven':
        return True
    values, damaged = config()
    project = project_of(folder)
    if damaged:
        return project in (one.get('projects') or [])
    found = listed(name, values)
    if project not in found:
        return False

    def keep(data):
        entry = data.setdefault(name, {'state': 'proving'})
        entry.setdefault('since', int(time.time()))
        entry['projects'] = sorted(set(found))
    if one.get('projects') != sorted(set(found)):
        _change_states(keep)
    return True


def exempt(dated):
    """Whether a fact of this moment is from before the ledger was installed here: only then is an earlier order exempt."""
    since = (states()[0].get(LEDGER_CONTROL) or {}).get('since') or int(time.time())
    return dated is not None and dated < since


# ---------------------------------------------------------------- the texts that said the opposite

def texts_against():
    """`path:line` of every installed text that holds one of the sentences the configuration forbids."""
    sentences = [' '.join(one.casefold().split()) for one in config()[0]['texts_against_the_order']]
    found = []
    if not sentences:
        return found
    paths = sorted({path for pattern in TEXT_GLOBS for path in glob.glob(os.path.expanduser(pattern))})
    for path in paths:
        try:
            with open(path, encoding='utf-8', errors='replace') as fh:
                for number, line in enumerate(fh, 1):
                    folded = ' '.join(line.casefold().split())
                    if any(one in folded for one in sentences):
                        found.append(f'{path}:{number}')
        except OSError:
            continue
    return found


# ---------------------------------------------------------------- the installation on trial

def observing():
    record = util.read_json(state_file('observing.json'))
    if isinstance(record, dict) and isinstance(record.get('files'), dict):
        return record
    return None


def held(lock, include_scripts):
    """The record of the installation on trial when the owner of `lock` is to be told nothing new, else None: it is not
    in the proving project and it has read the last proven texts or those installed by the trial."""
    record = observing()
    checkout = lock.get('checkout')
    if not record or not checkout:
        return None
    if project_of(checkout) in [record.get('project'), *_strings(record.get('projects'))]:
        return None
    kind = 'full' if include_scripts else 'text'
    seen = lock.get('skill_seen_hash' if include_scripts else 'skill_text_hash')
    known = {(record.get(which) or {}).get(kind) for which in ('proven', 'installed')}
    return record if seen and seen in known else None


def passed(order, check, project):
    """One check of the trial passed: the record closes with the last of them."""
    with locked('observing'):
        record = observing()
        one = {'order': str(order), 'check': str(check)}
        if not record or one not in record.get('checks', []) or record.get('project') not in (None, project):
            return
        record.setdefault('passed', [])
        if one not in record['passed']:
            record['passed'].append(one)
        if all(check_ in record['passed'] for check_ in record['checks']):
            os.remove(state_file('observing.json'))
        else:
            write_private(state_file('observing.json'), record)


def notes():
    """What a listing of controls says: states, the installation on trial and the texts against the order."""
    data, note = states()
    lines = [note] if note else []
    if config()[1]:
        lines.append(f'the list of projects cannot be read ({config_path()}): each control acts where it last did')
    for name, one in sorted(data.items()):
        lines.append(f'{name}: {one.get("state", "proving")}'
                     + (f', proven by order {one["order"]} check {one["check"]}' if one.get('order') else '')
                     + (f', last acted in {", ".join(one["projects"])}' if one.get('projects') else ''))
    record = observing()
    if record:
        checks = ', '.join(f'{c["order"]}:{c["check"]}' for c in record.get('checks', []))
        lines.append(f'an installation is on trial in {record.get("project")} until {checks} passes')
    lines += [f'text against the order: {where}' for where in texts_against()]
    return lines
