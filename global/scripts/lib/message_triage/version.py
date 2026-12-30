"""The hydrated version of an order, or the reason in its place, checked by program alone (MT7, MT8, MT28)."""
import contextlib
import os
import re
import time

from . import acting, roles, source, store, texts, votes


def fold(text):
    return ' '.join(str(text).split()).casefold()


def _list(value):
    return value if isinstance(value, list) else []


def _covers(quoted, stretch):
    return any(one and (one in stretch or stretch in one) for one in quoted)


def made_for(message, repo, change):
    """True when a file of the change, written since the message arrived, quotes a stretch of it (MT7, MT14): an earlier
    change, or one about something else, is not the change of this order."""
    wanted = [fold(one) for one in message.get('stretches') or [message.get('text', '')] if fold(one)]
    for folder, _, names in os.walk(os.path.join(repo or '.', 'openspec', 'changes', change)):
        for name in names:
            path = os.path.join(folder, name)
            try:
                if not name.endswith('.md') or os.path.getmtime(path) < message.get('at', 0) - 1:
                    continue
                with open(path, encoding='utf-8', errors='replace') as fh:
                    text = fold(' '.join(line.lstrip('> ') for line in fh.read().splitlines()))
            except OSError:
                continue
            if any(one in text for one in wanted):
                return True
    return False


def existing_changes(*folders):
    """The names of the OpenSpec changes that the checkouts of those folders have now."""
    out = set()
    for folder in folders:
        root = acting.checkout_of(folder)[0] or folder if folder else None
        with contextlib.suppress(OSError):
            out.update(os.listdir(os.path.join(root, 'openspec', 'changes')) if root else ())
    return sorted(out)


def new_for(message, change):
    """True when the change was not there when the message arrived. An older one that quotes him is still accepted as
    the change of the order, and waives no vote: his words copied into it prove nothing (MT14)."""
    before = message.get('changes')
    return isinstance(before, list) and str(change) not in before


def openspec_form(version):
    """The hydrated text of an order that names no OpenSpec change, written as one (MT7)."""
    blocks = [f'### Requirement: {one["requirement"]}\nSus palabras: «{one["quote"]}»\nComprobación: {one["check"]}\n\n'
              f'#### Scenario: {one["requirement"]}\n- **GIVEN** {one["given"]}\n- **WHEN** {one["when"]}\n'
              f'- **THEN** {one["then"]}' for one in version['requirements'] if isinstance(one, dict)]
    return '## ADDED Requirements\n\n' + '\n\n'.join(blocks) + '\n'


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
        missing = [key for key in ('given', 'when', 'then') if not str(one.get(key) or '').strip()]
        if missing and not version.get('change'):        # with a change, its own requirements have the scenarios
            found.append(f'al requisito «{name}» le falta {", ".join(missing)} (su escenario GIVEN/WHEN/THEN)')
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
    elif change and not message.get('image_only') and not made_for(message, repo, str(change)):
        found.append(f'el cambio de OpenSpec «{change}» no es de este mensaje: ningún fichero suyo escrito desde que '
                     f'llegó cita sus palabras (cita en él «{message["stretches"][0] if message["stretches"] else message["text"]}»)')
    return found


def role_of(data, message, version, repo):
    """(fields of the role, problems): his words win over the vote; with neither, a feature by default (MT6, MT29)."""
    asked = version.get('as') if isinstance(version, dict) else None
    quote = version.get('role_quote') if isinstance(version, dict) else None
    if quote:
        role, sentence = roles.quoted(data, message, quote)
        if not role:
            return {}, [f'«{quote}» no dice el papel en ninguna frase suya de esta orden: lo deciden los votos '
                        f'(`brief {message["id"]}`)']
    else:
        role, sentence = roles.said(data, message)
    result, voters = votes.read(data, repo, message)
    if role:
        fields = {'role': role, 'role_from': 'words', 'role_words': sentence}
    elif result:
        fields = {'role': result, 'role_from': 'vote', 'voters': voters}
    elif asked in ('direct', 'feature'):
        fields = {'role': 'feature by default', 'role_from': 'default'}
    else:
        fields = {}
    feature = fields.get('role') == 'feature' or (message.get('kind') == 'feature' and fields.get('role') != 'direct')
    if feature and not version.get('change'):
        return fields, ['es una feature: se hidrata como cambio de OpenSpec, y la versión lo nombra en "change"']
    if fields.get('role') in ('direct', 'feature') and message.get('kind') in ('direct', 'feature'):
        fields['differs_from_judge'] = fields['role'] != message['kind']
    return fields, []


def accept(data, message, version, repo):
    """Record a version: the problems that refuse it, or []."""
    found = problems(message, version, repo)
    fields, more = role_of(data, message, version, repo) if isinstance(version, dict) else ({}, [])
    found += more
    if found:
        store.event('refused', session=data['session'], id=message['id'], problems=len(found))
        return found
    message.update(fields, version=version, accepted_at=time.time(), compared='not compared')
    message.pop('spec', None)
    if not version.get('change'):
        message['spec'] = openspec_form(version)
    data['accepted'] = message['id']
    store.event('version', session=data['session'], id=message['id'])
    return []


def shown(cfg, data, message):
    """The line that asks the session to show him what it understood, or '' (MT12)."""
    if cfg['show_understanding'] == 'never':
        return ''
    message['voice'] = bool(source.voice_of(data.get('transcript'), message))
    if cfg['show_understanding'] == 'voice' and not message['voice']:
        return ''
    return texts.SHOW


def give_reason(data, message, why):
    """Record the reason in place of the version: '' when accepted, else why not."""
    why = (why or '').strip()
    if not why:
        return 'la razón está vacía'
    message.update(reason=why[:1000], reason_at=time.time())
    store.event('reason', session=data['session'], id=message['id'])
    return ''
