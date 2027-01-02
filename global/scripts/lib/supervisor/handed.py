"""Which session took over from which, read only: what the controls ask without loading the takeover itself."""
from pathlib import Path

import safe_state

from . import missions


def state():
    import resume_cost as cost
    return Path(cost.state_dir()) / 'handoffs.json'


def valid(items):
    return isinstance(items, dict) and all(
        isinstance(t, dict) and isinstance(t.get('old'), str) and isinstance(t.get('cli'), str) for t in items.values())


def read():
    import resume_ledger as ledger
    return safe_state.read(str(state()), {}, kind=valid, on_damage=lambda kept: ledger._say_damaged(
        'handoffs.json', kept, 'un relevo en curso hay que pedirlo otra vez, y una sesión ya relevada puede recibir un aviso.'))


def redirected(items, ids):
    return any(t.get('to') and (t['old'] in ids or t['cli'] in ids) for t in items.values())


def former_carrier(key, ids):
    """(the session that one of `ids` took over from, the open mission that it still carries), along the chain of
    handoffs; None without one."""
    handed = [one for one in read().values() if one.get('to')]
    seen, current = set(), set(ids)
    while current:
        former = [one for one in handed if one['to'] in current and one['old'] not in seen]
        for one in former:
            seen.add(one['old'])
            for sid in (one['old'], one['cli']):
                rec = missions.for_session(key, sid)
                if rec and rec['state'] == missions.OPEN:
                    return sid, rec['id']
        current = {one['old'] for one in former}
    return None
