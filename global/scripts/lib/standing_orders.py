"""Orders of his that must go on being fulfilled: a short list (date, what it requires, where the value in force is read, what must
come out) in the `standing-orders` config piece, and the check of it. The list is the machine's own data: the toolkit ships none.

    {"signal_to": "<checkout whose supervision hears of it>",
     "orders": [{"since": "2027-01-01", "requires": "...", "read": {...}, "expect": ...}],
     "retired": [{"read": {...}, "expect": ...,  "why": "<who lifted it and why>"}]}

An order does not go away by being erased: the ones a check has seen are remembered in its state, and one that is no longer
listed nor `retired` with its reason stays in force and counts as not met. A list that cannot be read counts as not met too.

`read` is one of:
    {"config": PIECE, "key": K}         the value in force of an installed config piece, with the program's own default under it
    {"json": FILE, "key": "a.b"}        a key of a JSON file
    {"check": "helpers_on", "of": ROLE} the supervisions that use that helper without an order of his for it (expect [])
    {"check": "resume_questions"}       how many questions about a stopped session were opened today, or are open (expect 0)
    {"check": "asleep", "of": ENTRY}    whether a checkout, or `checkout#subproject`, sleeps by his order (expect true)
    {"check": "held_resumable"}         sessions he refused and supervisors of paused projects that some waker has down to be
                                        woken (expect [])

What cannot be read counts as not met, and says so. An order on a helper (`reports_sessions`, `closer_sessions`) also rules over
`auto`: the size of the machine never answers for him (`helper_policy.decide`).

The installer runs the check at its end and the watchdog once a day (`daily`); `events` gives the lines of its root."""
import json
import os
import time

from toolkit_config import config_dir, load

PIECE = 'standing-orders'
EVERY_S = 86400
AGAIN_S = 6 * 3600
MISSING = '(no se puede leer)'


def _file(piece):
    """What the file of a config piece holds, as it is. FileNotFoundError or ValueError say why not."""
    with open(os.path.join(str(config_dir()), f'{piece}.json'), encoding='utf-8') as fh:
        return json.load(fh)


def _list():
    """(the list's file, None), or ({}, what is wrong with it)."""
    try:
        data = _file(PIECE)
    except FileNotFoundError:
        return {}, 'no está'
    except (OSError, ValueError):
        return {}, 'no se puede leer'
    if not isinstance(data, dict) or not isinstance(data.get('orders'), list):
        return {}, 'no tiene lista de órdenes'
    return data, None


def _whole(order):
    return isinstance(order, dict) and isinstance(order.get('read'), dict) and 'expect' in order


def _key(order):
    return json.dumps([order['read'], order['expect']], sort_keys=True)


def _listed(data):
    return [o for o in data.get('orders') or [] if _whole(o)]


def _vanished(data):
    """The orders a check saw that are neither listed nor retired with their reason."""
    retired = data.get('retired') if isinstance(data.get('retired'), list) else []
    known = {_key(o) for o in _listed(data)} | {_key(o) for o in retired if _whole(o) and str(o.get('why') or '').strip()}
    seen = _recorded().get('seen')
    return [o for o in (seen if isinstance(seen, list) else []) if _whole(o) and _key(o) not in known]


def orders():
    """The orders in force: the listed ones, and the ones erased without being retired."""
    data = _list()[0]
    return _listed(data) + _vanished(data)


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
    try:
        _file(read['config'])      # a damaged file reads as its defaults or its last good copy: that is not in force
    except FileNotFoundError:
        pass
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


def _held_resumable():
    """Sessions he refused, and supervisors of paused projects, that some waker has down to be woken."""
    import resume_cost
    import resume_ledger
    import helper_policy
    now, home = time.time(), helper_policy.home()
    providers = resume_cost.supervisor_module('providers')
    stopped = resume_cost.supervisor_module('stopped')
    approvals = resume_ledger._read_json('approvals.json', [])
    held = {target for target in {one.get('target') for one in approvals if isinstance(one, dict)} - {None}
            if resume_ledger._refused(approvals, target, stopped.stopped_info(target, now=now))}
    for name in _locks():
        with open(os.path.join(home, 'locks', f'{name}.json'), encoding='utf-8') as fh:
            owner = json.load(fh)
        if providers.pause_of(owner.get('checkout')):
            held.add(owner.get('session_id'))
    down = {row['target'] for row in resume_ledger.approved_unspent(settle=False)} | set(resume_ledger.pending())
    try:
        with open(os.path.join(home, 'revive.json'), encoding='utf-8') as fh:
            plan = json.load(fh)
    except FileNotFoundError:
        plan = {}
    down |= {e.get('session') for e in plan.values() if isinstance(e, dict) and e.get('kind') not in ('skill', 'report')
             and now - (e.get('planned_at') or 0) < 1800 and not e.get('sent_at')}
    return sorted(held & down - {None})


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
                'held_resumable': _held_resumable,
                'resume_questions': lambda: _resume_questions(read, _since(order), now or time.time())}[read['check']]()
    except Exception as err:   # noqa: BLE001   not known is not met
        return f'{MISSING} {type(err).__name__}'


def _row(order, found, met, expect=None):
    return {'since': order.get('since'), 'requires': order.get('requires') or str(order.get('read')),
            'expect': order['expect'] if expect is None else expect, 'found': found, 'met': met}


def _list_rows(data, wrong):
    """What is wrong with the list itself. A machine that never had one has nothing wrong with none."""
    own = {'since': '-', 'requires': 'la lista de órdenes permanentes'}
    if wrong:
        return [] if wrong == 'no está' and not _recorded().get('seen') else [_row(own, wrong, False, 'legible')]
    odd = len(data['orders']) - len(_listed(data))
    return [_row(own, f'{odd} sin «read» o sin «expect»', False, 'legible entera')] if odd else []


def check(now=None):
    """[{since, requires, expect, found, met}] of every order, and of what is wrong with their list."""
    data, wrong = _list()
    out = _list_rows(data, wrong)
    for order in _listed(data):
        found = value(order, now)
        out.append(_row(order, found, found == order['expect'] and type(found) is type(order['expect'])))
    out += [_row(order, 'ya no está: retirarla es anotarla en «retired» con su motivo', False, 'en la lista')
            for order in _vanished(data)]
    return out


def line(row):
    return f'ORDERUNMET {row["since"]} {row["requires"]}: debe ser {json.dumps(row["expect"], ensure_ascii=False)} y es ' \
           f'{json.dumps(row["found"], ensure_ascii=False)}'


def _state_path():
    import helper_policy
    return os.path.join(helper_policy.home(), 'standing-orders.json')


def record(rows, now=None):
    """What the last check found, for `events`, and the orders and who hears of them, for when the list is gone."""
    seen, told = orders(), _told()
    os.makedirs(os.path.dirname(_state_path()), exist_ok=True)
    tmp = f'{_state_path()}.{os.getpid()}.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump({'at': now or time.time(), 'unmet': [line(r) for r in rows if not r['met']], 'seen': seen,
                   'signal_to': told}, fh, ensure_ascii=False)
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
    data, wrong = _list()
    broken = _list_rows(data, wrong) or _vanished(data)
    if not orders() and not broken or not broken and not last.get('unmet') and now - (last.get('at') or 0) < EVERY_S:
        return []
    rows = check(now)
    record(rows, now)
    return [line(r) for r in rows if not r['met']]


def _told():
    """The checkout of the root that hears of it, as the list says or, with none to read, as it said before."""
    return str(_list()[0].get('signal_to') or _recorded().get('signal_to') or '')


def signal_to():
    return os.path.realpath(os.path.expanduser(_told() or '/'))


def events(project, announce, now=None):
    """The lines of the watcher of the supervision that looks after the configuration (`signal_to`)."""
    unmet = _recorded().get('unmet')
    if not unmet or project.get('subproject') or os.path.realpath(project.get('checkout') or '') != signal_to():
        return []
    return announce(project['key'], 'standingorders', [(one, one) for one in unmet], AGAIN_S, now)
