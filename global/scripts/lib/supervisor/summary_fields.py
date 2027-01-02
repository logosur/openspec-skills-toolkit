"""Parse the bounded, explicit operational section. Never infer state from the log."""

import re

FIELDS = ('Objetivo', 'Responsable', 'Resultado', 'Evidencia', 'Pendiente', 'Siguiente')
LABELS = {name.casefold(): name for name in FIELDS}
LABELS.update({'orden suya': 'Objetivo', 'orden suya vigente': 'Objetivo',
               'pendientes': 'Pendiente', 'siguiente paso': 'Siguiente', 'próximo paso': 'Siguiente',
               'desplegado': 'Resultado', 'en pausa': 'Pendiente'})


def summary(lines):
    fields = {}
    active = False
    for raw in lines:
        line = raw.strip()
        if line.startswith('## '):
            if active:
                break
            active = line.casefold() == '## resumen operativo'
        elif active:
            if line.startswith('|'):
                cells = line.strip('|').split('|', 1)
                if len(cells) != 2:
                    continue
                key, value = cells
            else:
                key, sep, value = line.removeprefix('- ').partition(':')
                if not sep:
                    continue
            label = key.strip(' *').casefold()
            name = LABELS.get(label)
            if label.startswith('órdenes vivas,') or re.fullmatch(r'orden suya \(\d{1,2}-\d{1,2}\)', label):
                name = 'Objetivo'
            value = ' '.join(value.removeprefix('**').split())
            if name and value and (name not in fields or label == name.casefold()):
                fields[name] = value[:130]
    if fields:
        return [f'{name}: {fields[name]}' for name in FIELDS if name in fields]
    result = []
    for n, line in enumerate(lines, 1):
        if line.startswith('## Log de rondas') or len(result) >= 3:
            break
        if line == '## Meta (F0b)' and n < len(lines) and not lines[n].startswith('#'):
            result.append('Meta inicial: ' + ' '.join(lines[n].split())[:130])
        if line in ('## Trabajo en vuelo (§W)', '## Cola de decisiones'):
            result.append(f'{line[3:]} · línea {n}')
    return ['Registro anterior. Verifica el estado actual.', *result] if result else []
