"""Workflows that run on their own: what a supervision does about them (option `actions_manual_only`).

CI workflows are started by hand (`workflow_dispatch`) and the quality gate runs locally or through the cloud runner. A
workflow with any other trigger is `AUTO`, unless the project's supervisor declared it with a real reason
(`actions_auto_allowed`, a `decide` key of the project's override: in force as written, nobody approves it). This module lists them
(`supervisor-lock workflows`) and, in the next steps of the same piece, signals them to the lock owner. The
parsing and the allow-list live in `workflow_triggers`, which the PreToolUse hook `actions-trigger-gate` shares, so
a session can neither keep nor write one without the signal and the gate seeing it.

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
    'el entorno que necesitan las pruebas en la nube cuando cambian las dependencias), lo decides tú, la supervisora del '
    'proyecto: lo declaras en `.claude/toolkit-override/supervision.json` (`actions_auto_allowed`: '
    '[{"workflow": "<fichero>", "why": "<qué hace que nada más puede>"}]), vale en cuanto está escrito y lo anotas como '
    'decisión tomada en su nombre. Si lo documentado no lo zanja, decide el panel (criterio en '
    '`reference/vigilancia.md`).')


def project_scan(project):
    """The scan of a project's checkouts (see workflow_triggers.scan); empty with the option off or no library."""
    if wt is None or not settings.ACTIONS_MANUAL_ONLY:
        return {'auto': [], 'allowed': [], 'notes': []}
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
        return wt.lines({'auto': result['auto'], 'allowed': []})
    except Exception:
        return []


def events(project):
    """[`ACTIONS <n> <paths>`] once per distinct set of offending workflows (the set's hash is the memory); [] when there
    is none, the option is off or the project is paused. Never raises."""
    try:
        from . import cloud  # lazily: cloud imports this package's lock module
        if wt is None or not settings.ACTIONS_MANUAL_ONLY or (providers.pause_of(project.get('checkout')) or providers.fallback_of(project=project.get('checkout'))):
            return []
        auto = project_scan(project)['auto']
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
        rows = '\n'.join(f'- {row["path"]} ({", ".join(row["triggers"])})' for row in auto)
        return (f'El proyecto {owner.get("project")} tiene workflows de GitHub Actions que se lanzan solos y que no has '
                f'declarado; se lanzan a mano salvo los que tú decidas:\n{rows}\n{REMEDY}\n'
                f'Este aviso sale como mucho {STOP_BLOCKS_MAX} veces por conjunto de workflows.')
    except Exception:
        util.hook_log('hook-errors.log', 'actions.stop_block failed: ' + repr(sys.exc_info()[1])[:300])
        return ''
