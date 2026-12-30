"""What happened, by day (MT21). His words come only from the private records; the log has none."""
import datetime
import glob
import os
import statistics
from collections import Counter, defaultdict

from . import orders, source, store, texts


def _day(stamp):
    return datetime.date.fromtimestamp(stamp).isoformat()


def never_judged(data):
    """The messages he typed in a session that have no record here: the hook did not run for them (MT1)."""
    transcript = data.get('transcript')
    if not transcript or not data.get('messages'):
        return []
    first = min(one['at'] for one in data['messages']) - 2
    known = {one.get('prompt_id') for one in data['messages']}
    typed = {' '.join(source.clean(one.get('typed') or one.get('text') or '').split()) for one in data['messages']}
    from supervisor import util
    out = []
    for record in source.tail(transcript):
        stamp = util.parse_ts(record.get('timestamp') or '') or 0
        if stamp < first or not source.typed_by_him(record):
            continue
        said = source.clean(source.text_of(record))
        if said and record.get('promptId') not in known and ' '.join(said.split()) not in typed \
                and not source.app_mark(said) and not said.startswith('/'):
            out.append((stamp, said))
    return out


def _line(message):
    return f'{message["id"]} «{" ".join(message["text"].split())[:200]}»'


def build():
    days = defaultdict(lambda: {'messages': [], 'never': [], 'events': []})
    for data in store.sessions():
        for message in data['messages']:
            days[_day(message['at'])]['messages'].append(message)
        for stamp, said in never_judged(data):
            days[_day(stamp)]['never'].append(said)
    for event in store.events():
        days[_day(event['at'])]['events'].append(event)
    out = []
    for date in sorted(days):
        out += [f'## {date}'] + _one_day(date, days[date])
    return '\n'.join(out) if out else 'Sin nada que contar todavía.'


def _one_day(date, found):
    messages, events = found['messages'], found['events']
    out = [f'Mensajes: {len([one for one in messages if one["status"] != "skipped"])}']
    kinds = Counter(one['kind'] or 'sin juzgar' for one in messages if one['status'] != 'skipped')
    out.append('Clases: ' + ', '.join(f'{kind} {count}' for kind, count in sorted(kinds.items())))
    missed = Counter(one['cause'] or 'sin causa' for one in messages if one['status'] == 'not-judged')
    for cause, count in sorted(missed.items()):
        out.append(f'Sin juzgar: {count} ({texts.CAUSES.get(cause, cause)})')
    times = [event['ms'] for event in events if event.get('event') == 'call']
    spent = store.day(date)
    out.append(f'Llamadas: {spent.get("calls", 0)}, {spent.get("cost", 0):.4f} USD'
               + (f', tiempo mediano {int(statistics.median(times))} ms, máximo {max(times)} ms' if times else ''))
    for where, label in (('change', 'Cambios retenidos'), ('end', 'Finales retenidos'), ('vote', 'Retenidos por votos')):
        count = sum(1 for event in events if event.get('event') == 'hold' and event.get('where') == where)
        would = sum(1 for event in events if event.get('event') == 'would hold' and event.get('where') == where)
        if count or would:
            out.append(f'{label}: {count}' + (f'; se habrían retenido (solo mirando): {would}' if would else ''))
    asked = [one for one in messages if orders.is_order(one) and one['sender'] != 'other']
    reasoned = [one for one in asked if one.get('reason')]
    if reasoned:
        out.append(f'Órdenes trabajadas con una razón en vez de versión: {len(reasoned)} de {len(asked)}')
        out += [f'- {_line(one)} → razón: {one["reason"]}' for one in reasoned]
    listed = (
        ('Arreglo directo sin voto', lambda one: one.get('direct_without_vote')),
        ('El voto llegó después del cambio', lambda one: one.get('vote_after_change')),
        ('El cambio llegó antes de anotar la orden', lambda one: one.get('change_before_record')),
        ('El juez propuso otra cosa que el voto o sus palabras', lambda one: one.get('differs_from_judge')),
        ('La versión sigue distinta de sus palabras', lambda one: one.get('compared') == 'still differs'),
        ('Versiones sin comparar', lambda one: one.get('version') and one.get('compared') == 'not compared'),
        ('Remitente desconocido', lambda one: one['sender'] == 'unknown'),
    )
    for label, test in listed:
        chosen = [one for one in messages if test(one)]
        if chosen:
            out.append(f'{label}:')
            out += [f'- {_line(one)}' + (f' (razón: {one["reason"]})' if one.get('reason') else '') for one in chosen]
    unknown = Counter(event.get('mark') or 'sin marca' for event in events if event.get('event') == 'not his')
    if unknown:
        out.append('Avisos juzgados que no eran suyos: ' + ', '.join(f'{m} {n}' for m, n in sorted(unknown.items())))
    if found['never']:
        out.append('Nunca juzgados (el hook no corrió):')
        out += [f'- «{said[:200]}»' for said in found['never']]
    lost = sum(1 for event in events if event.get('event') == 'error' and event.get('where') == 'record')
    if lost:
        out.append(f'Registro dañado: {lost} (apartado como .damaged; lo que tenía pendiente ya no se retiene)')
    for kind, label in (('refused switch', 'Intentos de tocar el interruptor sin orden suya'), ('error', 'Errores')):
        count = sum(1 for event in events if event.get('event') == kind)
        if count:
            out.append(f'{label}: {count}')
    return out
