"""Workflows that run on their own: what a supervision does about them (option `actions_manual_only`).

CI workflows are started by hand (`workflow_dispatch`) and the quality gate runs locally or through the cloud runner. A
workflow with any other trigger is `AUTO`, unless the project's supervisor declared it with a real reason
(`actions_auto_allowed`, a `grant-each` key of the project's override) and the developer approved that entry (his
decision; the entries already declared before it keep working). This module lists them
(`supervisor-lock workflows`), signals them to the lock owner and registers each declared entry that waits for his
approval once in `ask-queue` (non-blocking, default «No aprobarla»), so none waits silently. The parsing and the
allow-list live in `workflow_triggers`, which the PreToolUse hook `actions-trigger-gate` shares, so a session can
neither keep nor write one without the signal and the gate seeing it.

With the option off (the toolkit's default) nothing here reports anything.
"""
import contextlib
import fcntl
import json
import os
import sys

from . import projects, providers, settings, util

try:
    import workflow_triggers as wt
except ImportError:  # a copy without the library: nothing is checked
    wt = None


STOP_BLOCKS_MAX = 2                 # Stop blocks per distinct set of offending workflows
ACTIONS_POLL_S = 120                # how often `wait` rescans the workflows
ANNOUNCE_ONCE_S = 10 ** 9           # a set is announced once (the 48 h memory of announce_once only forgets it later)
NO_ACTIONS_ENV = 'SUPERVISOR_SELFTEST_NO_ACTIONS'   # the self-test switches the Stop gate off, as with the titles gate

REMEDY = (
    'Para cada workflow AUTO: (1) quita sus disparadores automáticos (borra el workflow o deja solo `workflow_dispatch`); '
    '(2) corrige la documentación del proyecto que diga que la puerta de calidad corre en GitHub; (3) publica con el '
    'flujo normal del proyecto; (4) desactívalo en GitHub (`gh workflow disable <fichero>`); (5) la puerta de calidad '
    'sigue corriendo en local o con `cloud-tests`. Si lo que hace un workflow no tiene otro medio (por ejemplo, construir '
    'el entorno que necesitan las pruebas en la nube cuando cambian las dependencias), tú, la supervisora del proyecto, lo '
    'declaras con su motivo en `.claude/toolkit-override/supervision.json` (`actions_auto_allowed`: '
    '[{"workflow": "<fichero>", "why": "<qué hace que nada más puede>"}]; si dudas si declararla, decide el panel), pero '
    'solo vale cuando el desarrollador aprueba '
    'esa entrada (`project-override approve --entry <fichero>`, que solo se ejecuta por orden suya): la detección se '
    'la registra una vez en '
    '`ask-queue` para su tanda final, con «No aprobarla» por defecto, y tú no la vuelves a registrar. Mientras tanto el '
    'workflow se queda manual (pasos 1 a 4) y el resto sigue. Criterio en `reference/vigilancia.md`.')

# why only he can answer it (interruption-control, I3): the rule that reserves each exception to him
ASK_RULE = os.path.normpath(os.path.join(os.path.dirname(os.path.realpath(__file__)), '..', '..', '..', 'rules',
                                         'override-de-proyecto.md'))
ASK_RULE_SAYS = 'Las concesiones requieren aprobación del dueño para el fichero exacto'
ASK_TRIED = 'read the workflow and the exception that the project declares: it has no approval of his'
ASK_DEFAULT = 'No aprobarla'
ASK_TIMEOUT_S = 20


def project_scan(project):
    """The scan of a project's checkouts (see workflow_triggers.scan); empty with the option off or no library."""
    if wt is None or not settings.ACTIONS_MANUAL_ONLY:
        return {'auto': [], 'allowed': [], 'pending': [], 'notes': []}
    return wt.scan(wt.roots_of(project), settings.ACTIONS_EXEMPT_PATHS)


def cmd_workflows(args):
    """`workflows [--json]`: AUTO and ALLOWED lines for the project of --dir; exit 1 when any workflow is AUTO."""
    if wt is None:
        util.die('supervisor-lock workflows: the library workflow_triggers is not installed', 2)
    project = projects.resolve(args.dir)
    result = project_scan(project)
    if not settings.ACTIONS_MANUAL_ONLY:
        result['notes'].append('actions_manual_only is off (config piece supervision): nothing was checked')
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    else:
        for line in wt.lines(result):
            print(line)
        for note in result['notes']:
            print(f'NOTE {note}', file=sys.stderr if result['auto'] else sys.stdout)
        if not result['auto'] and settings.ACTIONS_MANUAL_ONLY:
            print('OK no workflow runs on its own')
    return 1 if result['auto'] else 0


# ---------------------------------------------------------------- signal and Stop gate

def registry_path():
    return os.path.join(util.home(), 'actions-pending.json')


@contextlib.contextmanager
def registry_locked():
    """The registry of Stop blocks under its own flock; yields the data to change in place."""
    os.makedirs(util.home(), exist_ok=True)
    with open(registry_path() + '.lock', 'a') as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            data = util.read_json(registry_path(), {})
            data = data if isinstance(data, dict) else {}
            if not isinstance(data.get('blocks'), dict):
                data['blocks'] = {}
            before = json.dumps(data, sort_keys=True)
            yield data
            if json.dumps(data, sort_keys=True) != before:
                util.write_json_atomic(registry_path(), data)
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def beat_lines(owner):
    """The AUTO lines `beat` shows its owner (stderr); empty with the option off. Never raises."""
    try:
        if wt is None or not settings.ACTIONS_MANUAL_ONLY or not os.path.isdir(owner.get('checkout') or ''):
            return []
        result = project_scan(projects.resolve(owner['checkout']))
        return wt.lines({'auto': result['auto'], 'allowed': [], 'pending': result.get('pending') or []})
    except Exception:
        return []


def _ask_queue_bin():
    return os.path.expanduser(os.environ.get('ASK_QUEUE_BIN', '~/.claude/scripts/ask-queue'))


def ask_text(project, row):
    """(question, why) of the ask-queue item for a declared workflow that waits for the developer's approval: plain
    Spanish that reads on its own in the final batch (dialogos-de-preguntas-legibles)."""
    name = project.get('name') or os.path.basename(project.get('checkout') or '') or 'este proyecto'
    question = (
        f'La supervisión del proyecto «{name}» pide que uno de sus flujos de GitHub Actions (los trabajos que GitHub '
        f'ejecuta en sus servidores; este está en el fichero «{row["workflow"]}») se siga lanzando solo, cuando pasa '
        f'algo en el repositorio, en vez de arrancarse a mano.\n\n'
        f'El motivo que da: «{row["why"]}».\n\n'
        'Decidiste aprobar tú cada excepción nueva o cambiada a la regla de lanzarlos a mano: solo vale con '
        'tu aprobación. Mientras no la apruebes, ese flujo se queda manual y nada más se para.\n\n'
        'Si la apruebas, la sesión de preguntas ejecuta por orden tuya '
        f'`project-override approve --project "{project.get("checkout")}" --note \'<tus palabras>\' --entry '
        f'"{row["workflow"]}" supervision`, que aprueba solo esta excepción, tal como está escrita ahora, y nada más de '
        'los ajustes del proyecto; el flujo puede volver a lanzarse solo. Si no, sigue manual; quitar la excepción es '
        'borrar su línea.')
    why = ('Decisión del desarrollador: una excepción nueva o cambiada al control de los '
           'workflows de GitHub Actions solo vale cuando él la aprueba.')
    return question, why


def register_pending(project, pending):
    """Register in ask-queue, once per declared entry (workflow and reason), each exception that waits for the
    developer's approval: non-blocking (`--blocks nada`), default «No aprobarla», for his final batch. The memory is
    `asked` in the registry, so an item he answered or closed is never registered again for the same entry; a changed
    reason is a new entry. A failed registration is retried at the next scan. Never raises."""
    try:
        if not pending:
            return
        import hashlib
        import subprocess
        key = project.get('key') or project.get('checkout') or ''
        with registry_locked() as data:
            asked = data.setdefault('asked', {})
            seen = set(asked.get(key) or []) if isinstance(asked.get(key), list) else set()
        for row in pending:
            mark = hashlib.sha256(json.dumps({'workflow': row['workflow'], 'why': row['why'], 'file': row.get('file')},
                                             sort_keys=True, ensure_ascii=False).encode('utf-8', 'surrogatepass')
                                  ).hexdigest()[:16]
            if mark in seen:
                continue
            question, why = ask_text(project, row)
            done = subprocess.run(
                [sys.executable, _ask_queue_bin(), 'add', '--project', project.get('checkout') or '', '--question',
                 question, '--default', ASK_DEFAULT, '--default-kind', 'not-done', '--why', why, '--blocks',
                 'nada: el workflow se queda manual mientras tanto', '--key', f'actions-exception:{row["workflow"]}:{mark}',
                 '--reason', 'authorization', '--tried', ASK_TRIED, '--rule', ASK_RULE, '--says', ASK_RULE_SAYS],
                capture_output=True, text=True, timeout=ASK_TIMEOUT_S, env={**os.environ, 'ASK_QUEUE_PROGRAM': 'supervisor-lock'})
            if done.returncode != 0:
                util.hook_log('wait-errors.log', f'actions.register_pending: ask-queue exited {done.returncode}: '
                              + (done.stderr or '')[-300:])
                continue
            with registry_locked() as data:
                asked = data.setdefault('asked', {})
                current = asked.get(key) if isinstance(asked.get(key), list) else []
                asked[key] = sorted(set(current) | {mark})
            seen.add(mark)
    except Exception:
        util.hook_log('wait-errors.log', 'actions.register_pending failed: ' + repr(sys.exc_info()[1])[:300])


def events(project):
    """[`ACTIONS <n> <paths>`] once per distinct set of offending workflows (the set's hash is the memory); [] when there
    is none, the option is off or the project is paused. Registers the declared exceptions that wait for the developer's
    approval (`register_pending`). Never raises."""
    try:
        from . import cloud  # lazily: cloud imports this package's lock module
        if wt is None or not settings.ACTIONS_MANUAL_ONLY or (providers.pause_of(project.get('checkout')) or providers.fallback_of(project=project.get('checkout'))):
            return []
        result = project_scan(project)
        register_pending(project, result.get('pending'))
        auto = result['auto']
        if not auto:
            return []
        paths = ','.join(row['path'] for row in auto)
        return cloud.announce_once(project['key'], 'actions', [(wt.digest(auto), f'ACTIONS {len(auto)} {paths}')],
                                   ANNOUNCE_ONCE_S)
    except Exception:
        util.hook_log('wait-errors.log', 'actions.events failed: ' + repr(sys.exc_info()[1])[:300])
        return []


def stop_block(owner, local):
    """Stop-hook reason for a lock owner whose project keeps a workflow that runs on its own, or ''. Each distinct set
    of offending workflows blocks at most STOP_BLOCKS_MAX times, so a session that cannot fix it never loops. A paused
    project is skipped. Never raises."""
    try:
        if wt is None or not settings.ACTIONS_MANUAL_ONLY or os.environ.get(NO_ACTIONS_ENV):
            return ''
        if not os.path.isdir(owner.get('checkout') or '') or (providers.pause_of(owner.get('checkout')) or providers.fallback_of(project=owner.get('checkout'))):
            return ''
        auto = project_scan(projects.resolve(owner['checkout']))['auto']
        if not auto:
            return ''
        digest, key = wt.digest(auto), owner.get('key')
        with registry_locked() as data:
            block = data['blocks'].get(key)
            count = block.get('count', 0) if isinstance(block, dict) and block.get('digest') == digest else 0
            if count >= STOP_BLOCKS_MAX:
                return ''
            data['blocks'][key] = {'digest': digest, 'count': count + 1}
        rows = '\n'.join(f'- {row["path"]} ({", ".join(row["triggers"])})'
                         + (' — declarado, espera la aprobación del desarrollador' if 'pending' in row else '')
                         for row in auto)
        return (f'El proyecto {owner.get("project")} tiene workflows de GitHub Actions que se lanzan solos sin una '
                f'excepción en vigor; se lanzan a mano salvo los que el desarrollador aprueba:\n{rows}\n{REMEDY}\n'
                f'Este aviso sale como mucho {STOP_BLOCKS_MAX} veces por conjunto de workflows.')
    except Exception:
        util.hook_log('hook-errors.log', 'actions.stop_block failed: ' + repr(sys.exc_info()[1])[:300])
        return ''
