"""Another model compares his words with the version (MT9; D7). It holds nothing: the program alone accepts a version,
and «not compared» is a valid state."""
import os
import subprocess
import sys

from . import config, judge, owner, store

LABELS = {'missing': 'falta', 'added': 'añadido', 'changed': 'cambiado'}


def calls(message):
    return message.get('judge_calls', 0) + message.get('extra_calls', 0)


def _ask(cfg, sid, mid, model, task, payload, project):
    """A call for a message that has not used its five (MT20): the answer, or None."""
    with store.session(sid) as data:
        message = next(one for one in data['messages'] if one['id'] == mid)
        if not cfg['enabled'] or calls(message) >= judge.MAX_CALLS or judge.refusal(cfg, project):
            return None
        message['extra_calls'] = message.get('extra_calls', 0) + 1
    return judge.ask(cfg, model, task, payload, cfg['total_s'], project)[0]


def _record(sid, mid, **fields):
    with store.session(sid) as data:
        next(one for one in data['messages'] if one['id'] == mid).update(fields)


def compare(cfg, sid, mid, project):
    """The text to add to the answer of `hydrate`: the differences, or ''."""
    with store.session(sid) as data:
        message = next(one for one in data['messages'] if one['id'] == mid)
        payload = {'literal': message['text'], 'version': message['version']}
    answer = _ask(cfg, sid, mid, cfg['models'][0], 'compare', payload, project)
    if answer is None:
        return 'Sin comparar.'
    found = answer['differences']
    _record(sid, mid, compared='differs' if found else 'same', differences=found)
    if not found:
        return ''
    store.event('differences', session=sid, id=mid, count=len(found))
    listed = '\n'.join(f'- {LABELS[one["what"]]}: él dice «{one["literal"]}», la versión dice «{one["version"]}»'
                       for one in found)
    return (f'Diferencias que ve otro modelo (sus palabras mandan):\n{listed}\nCorrige la versión con `hydrate {mid}` o '
            f'contesta cada una con `answered {mid} --why "<respuesta>"`.')


def start(sid, mid):
    """Compare in a process of its own: a hook never waits for a model."""
    command = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                           'message-triage')
    subprocess.Popen([sys.executable, '-B', command, '_compare', sid, mid], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def later(sid, mid):
    """The comparison of a version taken from a file: what differs waits for the next call of the session."""
    cfg = owner.applied(config.load())[0]
    data = store.read_session(sid)
    if not data:
        return
    text = compare(cfg, sid, mid, data.get('project'))
    if text and text != 'Sin comparar.':
        with store.session(sid) as data:
            next(one for one in data['messages'] if one['id'] == mid).setdefault('to_tell', []).append(text)


def answered(cfg, sid, mid, why, project):
    """What the stronger model says of an answer to the differences."""
    with store.session(sid) as data:
        message = next(one for one in data['messages'] if one['id'] == mid)
        if message.get('compared') not in ('differs', 'still differs'):
            return 'No hay ninguna diferencia pendiente en ese mensaje.'
        payload = {'literal': message['text'], 'version': message['version'],
                   'differences': message['differences'], 'answer': why}
    answer = _ask(cfg, sid, mid, cfg['models'][1], 'settle', payload, project)
    if answer is not None and not answer['differs']:
        _record(sid, mid, compared='same', answer=why)
        return 'Aclarado: la versión queda como está.'
    _record(sid, mid, compared='still differs', answer=why)
    store.event('still differs', session=sid, id=mid)
    return ('La diferencia sigue: en ese punto sigue sus palabras literales, no la versión, y díselo. Queda en el '
            'informe.')
