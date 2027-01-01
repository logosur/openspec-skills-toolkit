"""Orders of his that must go on being fulfilled: a short list (date, what it requires, where the value in force is read, what must
come out) in the `standing-orders` config piece, and the check of it. The list is the machine's own data: the toolkit ships none.

    {"signal_to": "<checkout whose supervision hears of it>",
     "orders": [{"since": "2027-01-01", "requires": "...", "read": {...}, "expect": ...}]}

`read` is one of:
    {"config": PIECE, "key": K}         the value in force of an installed config piece, with the program's own default under it
    {"json": FILE, "key": "a.b"}        a key of a JSON file
    {"check": "helpers_on", "of": ROLE} the supervisions that use that helper without an order of his for it (expect [])
    {"check": "resume_questions"}       how many questions about a stopped session were opened today, or are open (expect 0)
    {"check": "asleep", "of": ENTRY}    whether a checkout, or `checkout#subproject`, sleeps by his order (expect true)

What cannot be read counts as not met, and says so. An order on a helper (`reports_sessions`, `closer_sessions`) also rules over
`auto`: the size of the machine never answers for him (`helper_policy.decide`).

The installer runs the check at its end and the watchdog once a day (`daily`); `events` gives the lines of its root."""
import json
import os
import time

from toolkit_config import load

PIECE = 'standing-orders'
EVERY_S = 86400
AGAIN_S = 6 * 3600
MISSING = '(no se puede leer)'


def orders():
    found = load(PIECE, {}).get('orders')
    return [o for o in found if isinstance(o, dict) and isinstance(o.get('read'), dict) and 'expect' in o] \
        if isinstance(found, list) else []


def ordered(piece, key):
    """What an order of his fixes for this key of a config piece, or None."""
    return next((o['expect'] for o in orders() if o['read'].get('config') == piece and o['read'].get('key') == key), None)


def _config(read):
    if read['config'] == 'supervision':
        import helper_policy
        under = helper_policy.DEFAULTS
    elif read['config'] == 'resume-approval':
        import resume_cost
        under = resume_cost.DEFAULTS
    else:
        under = {}
    return load(read['config'], under)[read['key']]


def _json(read):
    with open(os.path.expanduser(read['json']), encoding='utf-8') as fh:
        value = json.load(fh)
    for part in read['key'].split('.'):
        value = value[part]
    return value


def _locks():
    import glob
    import helper_policy
    return [os.path.basename(path)[:-5] for path in sorted(glob.glob(os.path.join(helper_policy.home(), 'locks', '*.json')))]


def _helpers_on(read):
    import helper_policy
    said = {key: helper_policy.decide(key, read['of']) for key in [None, *_locks()]}
    return [key or '(una nueva)' for key, one in said.items() if one.on and not (key and helper_policy.order_of(key, read['of']))]


def _resume_questions(read, since, now):
    import resume_cost
    path = os.path.join(resume_cost.state_dir(), 'batches.json')
    if not os.path.exists(path):
        return 0
    with open(path, encoding='utf-8') as fh:
        batches = json.load(fh)
    day = max(time.mktime(time.localtime(now)[:3] + (0, 0, 0, 0, 0, -1)), since)
    return sum(1 for b in batches.values() if b.get('status') == 'open' or (b.get('created') or 0) >= day)


def _asleep(read):
    import resume_cost
    directory, _, scope = read['of'].partition('#')
    return bool(resume_cost.supervisor_module('asleep').lock({'checkout': os.path.expanduser(directory), 'subproject': scope or None}))


def _since(order):
    for form in ('%Y-%m-%dT%H:%M', '%Y-%m-%d'):
        try:
            return time.mktime(time.strptime(str(order.get('since')), form))
        except ValueError:
            continue
    return 0


def value(order, now=None):
    read = order['read']
    try:
        if 'config' in read:
            return _config(read)
        if 'json' in read:
            return _json(read)
        return {'helpers_on': lambda: _helpers_on(read), 'asleep': lambda: _asleep(read),
                'resume_questions': lambda: _resume_questions(read, _since(order), now or time.time())}[read['check']]()
    except Exception as err:   # noqa: BLE001   not known is not met
        return f'{MISSING} {type(err).__name__}'


def check(now=None):
    """[{since, requires, expect, found, met}] of every order."""
    out = []
    for order in orders():
        found = value(order, now)
        met = found == order['expect'] and type(found) is type(order['expect'])
        out.append({'since': order.get('since'), 'requires': order.get('requires') or str(order['read']),
                    'expect': order['expect'], 'found': found, 'met': met})
    return out


def line(row):
    return f'ORDERUNMET {row["since"]} {row["requires"]}: debe ser {json.dumps(row["expect"], ensure_ascii=False)} y es ' \
           f'{json.dumps(row["found"], ensure_ascii=False)}'


def _state_path():
    import helper_policy
    return os.path.join(helper_policy.home(), 'standing-orders.json')


def record(rows, now=None):
    """What the last check found, for `events`."""
    os.makedirs(os.path.dirname(_state_path()), exist_ok=True)
    tmp = f'{_state_path()}.{os.getpid()}.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump({'at': now or time.time(), 'unmet': [line(r) for r in rows if not r['met']]}, fh, ensure_ascii=False)
    os.replace(tmp, _state_path())


def _recorded():
    try:
        with open(_state_path(), encoding='utf-8') as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def daily(now=None):
    """The lines of the watchdog: the check, once a day and on every pass while one is unmet (that is how it is seen to be met)."""
    now, last = now or time.time(), _recorded()
    if not orders() or not last.get('unmet') and now - (last.get('at') or 0) < EVERY_S:
        return []
    rows = check(now)
    record(rows, now)
    return [line(r) for r in rows if not r['met']]


def signal_to():
    return os.path.realpath(os.path.expanduser(str(load(PIECE, {}).get('signal_to') or '/')))


def events(project, announce, now=None):
    """The lines of the watcher of the supervision that looks after the configuration (`signal_to`)."""
    unmet = _recorded().get('unmet')
    if not unmet or project.get('subproject') or os.path.realpath(project.get('checkout') or '') != signal_to():
        return []
    return announce(project['key'], 'standingorders', [(one, one) for one in unmet], AGAIN_S, now)
