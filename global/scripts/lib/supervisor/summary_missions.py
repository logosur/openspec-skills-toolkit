"""Fill gaps in a legacy register from scoped mission metadata, never from a transcript."""
import json
from pathlib import Path
import re

MAX_BYTES = 65536
MAX_RECORDS = 12


def recent(home, project, owner):
    key = project['key']
    if (not key or key != owner.get('key') or project.get('subproject') or
            key in ('.', '..') or Path(key).name != key):
        return []
    folder = Path(home) / 'missions' / key
    if folder.is_symlink():
        return []
    try:
        candidates = [p for p in folder.glob('m-*.json') if re.fullmatch(r'm-[0-9a-f]+\.json', p.name)
                      and not p.is_symlink() and p.is_file()]
        return sorted(candidates, key=lambda p: p.stat().st_mtime_ns, reverse=True)[:MAX_RECORDS]
    except OSError:
        return []


def fields(paths, key):
    records = []
    for path in paths:
        try:
            with path.open('rb') as stream:
                data = json.loads(stream.read(MAX_BYTES))
        except (ValueError, OSError):
            continue
        if (isinstance(data, dict) and data.get('id') == path.stem and data.get('key') == key
                and data.get('state') in ('open', 'done', 'parked', 'closed')):
            records.append(data)
    if not records:
        return {}
    pending = [r for r in records if r['state'] != 'closed']
    current = next((r for r in pending if r['state'] != 'parked'), (pending or records)[0])
    result = {'Responsable': 'raíz · ver mission list',
              'Resultado': f"{current['id']} · {current['state']}",
              'Evidencia': current['id'] + '.json',
              'Pendiente': ', '.join(r['id'] + ' ' + r['state'] for r in pending) or 'sin abiertos en la muestra',
              'Siguiente': 'mission list · verificar plazos'}
    if current.get('goal') and current['state'] in ('open', 'done'):
        result['Objetivo'] = current['id'] + ' · ' + ' '.join(str(current['goal']).split())
    return result
