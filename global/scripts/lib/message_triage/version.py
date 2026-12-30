"""The hydrated version of an order, or the reason in its place, checked by program alone (MT7, MT8, MT28)."""
import os
import re
import time

from . import store


def fold(text):
    return ' '.join(str(text).split()).casefold()


def _list(value):
    return value if isinstance(value, list) else []


def _covers(quoted, stretch):
    return any(one and (one in stretch or stretch in one) for one in quoted)


def problems(message, version, repo):
    """What is wrong with a version, one line for each thing; [] for one that is accepted."""
    if not isinstance(version, dict):
        return ['la versión tiene que ser un objeto JSON']
    found, words = [], 'image' if message.get('image_only') else fold(message['text'])
    requirements = [one for one in _list(version.get('requirements')) if isinstance(one, dict)]
    if not requirements:
        found.append('no tiene ningún requisito')
    quoted = []
    for number, one in enumerate(requirements, 1):
        name = str(one.get('requirement') or '').strip() or f'número {number}'
        if not str(one.get('requirement') or '').strip():
            found.append(f'el requisito {number} está vacío')
        if not str(one.get('check') or '').strip():
            found.append(f'el requisito «{name}» no tiene comprobación')
        quote = fold(one.get('quote') or '')
        if not quote or quote not in words:
            found.append(f'el requisito «{name}» cita algo que no está en el mensaje: «{one.get("quote") or ""}»')
        quoted.append(quote)
    for one in _list(version.get('not_done')) + _list(version.get('doubts')):
        if isinstance(one, dict):
            quoted.append(fold(one.get('quote') or ''))
    for stretch in message['stretches']:
        if not _covers(quoted, fold(stretch)):
            found.append(f'no cubre «{stretch}», ni lo nombra como no hecho o como duda')
    change = version.get('change')
    if change and not (re.fullmatch(r'[\w.-]+', str(change))
                       and os.path.isfile(os.path.join(repo or '.', 'openspec', 'changes', str(change), 'proposal.md'))):
        found.append(f'el cambio de OpenSpec «{change}» no existe en este repositorio')
    return found


def accept(data, message, version, repo):
    """Record a version: the problems that refuse it, or []."""
    found = problems(message, version, repo)
    if found:
        store.event('refused', session=data['session'], id=message['id'], problems=len(found))
        return found
    message.update(version=version, accepted_at=time.time(), compared='not compared')
    data['accepted'] = message['id']
    store.event('version', session=data['session'], id=message['id'])
    return []


def give_reason(data, message, why):
    """Record the reason in place of the version: '' when accepted, else why not."""
    why = (why or '').strip()
    if not why:
        return 'la razón está vacía'
    message.update(reason=why[:1000], reason_at=time.time())
    store.event('reason', session=data['session'], id=message['id'])
    return ''
