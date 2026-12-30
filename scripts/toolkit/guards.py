"""The refusals of the toolkit have a name (order-ledger D16) and an installation under observation is recorded before
its first file (D5). The test of the repository and the installer ask the same functions."""
from __future__ import annotations

import fnmatch
import glob
import hashlib
import importlib.util
import json
import os
import re
import time
from pathlib import Path

import yaml

from .paths import CONFIG_REL, REPO_ROOT

LISTED = 'scripts/toolkit/refusals_listed.yaml'
REFUSAL_MODULE = 'global/scripts/lib/supervisor/refusal.py'
NAMES_REL = 'toolkit/declared-controls.json'
STATES_REL = 'state/orders/controls.json'
OBSERVING_REL = 'state/orders/observing.json'
RELOAD_PREFIX = '~/.claude/'
PERMISSION = re.compile(r'permissionDecision[\'"]?\]?\s*[:=]\s*[\'"]?(?:deny|ask)\b')
BLOCK = re.compile(r'[\'"]decision[\'"]\]?\s*[:=]\s*[\'"]block')
EXIT_2 = re.compile(r'(?:\bexit 2\b|\bexit\(2\)|\breturn 2\b|SystemExit\(2\))')


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_contracts(root: Path) -> list[dict]:
    found = []
    for path in sorted((root / 'global' / 'contracts').glob('*.yaml')):
        found.append(yaml.safe_load(path.read_text(encoding='utf-8')) or {})
    return found


def controls(contracts: list[dict]) -> list[tuple[str, dict]]:
    """(piece, control) for every control a contract declares."""
    return [(str(c.get('piece')), one) for c in contracts for one in c.get('controls') or [] if isinstance(one, dict)]


def declared(contracts: list[dict]) -> list[str]:
    return sorted({str(one['name']) for _, one in controls(contracts) if one.get('name')})


# ---------------------------------------------------------------- the search by form

def _hook_scripts(root: Path) -> set[str]:
    """The names of the scripts the settings of a module run as a hook."""
    names = set()
    for path in (root / 'global' / 'settings').glob('*.json'):
        names.update(re.findall(r'\.claude/scripts/([A-Za-z0-9_.-]+)', path.read_text(encoding='utf-8')))
    return names


def refuses(rel: str, text: str, hook_scripts: set[str]) -> bool:
    """True when the file has a form the host takes as a refusal."""
    if PERMISSION.search(text) or BLOCK.search(text):
        return True
    hook = rel.startswith('global/hooks/') or rel.startswith('global/scripts/') and rel.split('/')[-1] in hook_scripts
    return bool(hook and EXIT_2.search(text))


def refusing_files(root: Path) -> dict[str, str]:
    """{path in the repository: digest} of every file of `global` with such a form, the module of `refusal` aside."""
    hook_scripts, found = _hook_scripts(root), {}
    for path in sorted((root / 'global').rglob('*')):
        rel = path.relative_to(root).as_posix()
        if not path.is_file() or rel == REFUSAL_MODULE or '__pycache__' in path.parts \
                or rel.startswith(('global/contracts/', 'global/rules/', 'global/skills/')):
            continue
        data = path.read_bytes()
        if refuses(rel, data.decode('utf-8', 'replace'), hook_scripts):
            found[rel] = sha(data)
    return found


def _accepted(rel: str, digest: str, contracts: list[dict]) -> bool:
    """A listed file that changed: a contract says `refuses: unchanged`, or its new names, for this very content."""
    known = declared(contracts)
    for contract in contracts:
        says, at = contract.get('refuses'), contract.get('refuses_digest')
        mine = at.get(rel) if isinstance(at, dict) else at if f'global/{contract.get("dest")}' == rel else None
        if mine == digest and (says == 'unchanged' or isinstance(says, list) and says and set(says) <= set(known)):
            return True
    return False


def problems(root: Path = REPO_ROOT) -> list[str]:
    contracts = load_contracts(root)
    found = []
    for piece, one in controls(contracts):
        if not one.get('name') or not (one.get('starts_in_one_project') is True or str(one.get('why') or '').strip()):
            found.append(f'contract {piece}: the control {one.get("name")} does not say `starts_in_one_project: true` '
                         'or why it cannot')
    listed = (yaml.safe_load((root / LISTED).read_text(encoding='utf-8')) or {}).get('files') or {}
    for rel, digest in refusing_files(root).items():
        if rel not in listed:
            found.append(f'{rel}: refuses on its own and is not in {LISTED}: give the refusal a name with '
                         '`refusal(control, text)`')
        elif listed[rel] != digest and not _accepted(rel, digest, contracts):
            found.append(f'{rel}: a listed file changed and no contract says `refuses: unchanged` or its new names with '
                         f'its digest (refuses_digest: {digest})')
    return found


# ---------------------------------------------------------------- the installation

def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_private(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_name(f'{path.name}.{os.getpid()}.tmp')
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w', encoding='utf-8') as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def write_names(target: Path, contracts: list[dict]) -> None:
    """The declared names, before the gates, keeping the file before."""
    path, names = target / NAMES_REL, {'controls': declared(contracts)}
    before = _read_json(path)
    if before == names:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    if before:
        _write_private(path.with_name(path.name + '.previous'), before)
    _write_private(path, names)


def forget_names(target: Path) -> None:
    for name in (NAMES_REL, NAMES_REL + '.previous'):
        (target / name).unlink(missing_ok=True)


def _digest_module():
    path = REPO_ROOT / 'global/scripts/lib/supervisor/reloaddigest.py'
    spec = importlib.util.spec_from_file_location('toolkit_reloaddigest', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _local(target: Path, pattern: str) -> str:
    """A pattern of the supervision config, under the target of this installation."""
    if pattern.startswith(RELOAD_PREFIX):
        return str(target / pattern[len(RELOAD_PREFIX):])
    return os.path.expanduser(pattern)


def _matches(path: str, patterns: list[str]) -> bool:
    parts = path.split('/')
    return any(len(parts) == len(one.split('/')) and all(map(fnmatch.fnmatch, parts, one.split('/')))
               for one in patterns)


def _digests(target: Path, config: dict, after: dict[str, bytes | None]) -> dict[str, str]:
    """The two digests of what a reload covers, as `lint` computes them, with `after` in the place of the files."""
    reloaddigest = _digest_module()
    skill = _local(target, config.get('skill_file', ''))
    extra = [skill, str(target / CONFIG_REL / 'supervision.json')]
    found = {}
    for kind, key in (('text', 'text_reload_globs'), ('full', 'reload_globs')):
        patterns = [_local(target, one) for one in config.get(key, [])]
        patterns.append(os.path.join(glob.escape(os.path.dirname(skill)), 'reference', '*.md'))
        files = set(reloaddigest.files(patterns, extra))
        files |= {path for path in after if path in extra or _matches(path, patterns)}
        total = hashlib.sha256()
        for path in sorted(files):
            if path in after:
                data = after[path]
                if data is None:
                    continue
            else:
                try:
                    data = Path(path).read_bytes()
                except OSError:
                    total.update(path.encode('utf-8', 'replace') + b'\0' + b'unreadable')
                    continue
            total.update(path.encode('utf-8', 'replace') + b'\0')
            total.update(hashlib.sha256(data).digest())
        found[kind] = total.hexdigest()
    return found


def _locks(target: Path) -> bool:
    home = os.environ.get('SUPERVISOR_LOCK_HOME')
    home = Path(os.path.expanduser(home)) if home else target / 'supervisor'
    return any((home / 'locks').glob('*.json'))


def observation(plan, proves: list[str]) -> tuple[str, dict | None]:
    """(why the installation is refused, or ''; what `record` writes before the first file)."""
    checks = []
    for one in proves or []:
        order, _, check = one.partition(':')
        if not order or not check:
            return f'--proves {one}: write it as <order>:<check>', None
        checks.append({'order': order, 'check': check})
    config = plan.configs.get('supervision') or {}
    target = plan.target
    after = {str(target / a.dest): None if a.kind == 'remove' else a.desired.content
             for a in plan.actions if a.kind in ('create', 'update', 'remove')}
    reload = [_local(target, one) for one in config.get('reload_globs', [])]
    changed = {path: data for path, data in after.items() if _matches(path, reload)}
    if not changed:
        return '', {'checks': checks, 'observe': None}
    before = _digests(target, config, {})
    installed = _digests(target, config, after)
    open_record = _read_json(target / OBSERVING_REL)
    if open_record and installed == open_record.get('proven'):
        return '', {'checks': checks, 'observe': {}}   # back to the last proven version: the observation ends
    if not checks:
        if not _locks(target):
            return '', {'checks': checks, 'observe': None}
        return (f'{len(changed)} file(s) that a supervisor reloads would change and no check says when the new version is '
                'proven: pass --proves <order>:<check> (the real test, recorded in the ledger of orders)'), None
    proving = (plan.configs.get('acceptance') or {}).get('proving') or []
    projects = sorted({os.path.realpath(os.path.expanduser(one)) for entry in proving if isinstance(entry, dict)
                       for one in entry.get('projects') or [] if isinstance(one, str)})
    record = {'at': int(time.time()), 'project': None, 'projects': projects,
              'files': {**open_record.get('files', {}),
                        **{path: sha(data) if data is not None else '' for path, data in changed.items()}},
              'checks': [*open_record.get('checks', []), *[c for c in checks if c not in open_record.get('checks', [])]],
              'passed': open_record.get('passed', []),
              'proven': open_record.get('proven') or before, 'installed': installed}
    return '', {'checks': checks, 'observe': record}


def record(target: Path, contracts: list[dict], found: dict) -> None:
    """What is written before the first file: the names, the observation and the states of the new controls."""
    write_names(target, contracts)
    observe = found.get('observe')
    if observe == {}:
        (target / OBSERVING_REL).unlink(missing_ok=True)
    elif observe:
        _write_private(target / OBSERVING_REL, observe)
    path = target / STATES_REL
    states = _read_json(path)
    before = json.dumps(states, sort_keys=True)
    check = found['checks'][0] if found.get('checks') else None
    for _, one in controls(contracts):
        name = one['name']
        if one.get('proven') and name not in states:
            states[name] = {'since': int(time.time()), 'state': 'proven'}
        elif not one.get('proven') and check and (states.get(name) or {}).get('state') != 'proven':
            states[name] = {'since': (states.get(name) or {}).get('since') or int(time.time()), 'state': 'proving',
                            'order': check['order'], 'check': check['check'], 'project': None}
    if found.get('checks') and json.dumps(states, sort_keys=True) != before:
        _write_private(path, states)
        _write_private(path.with_name(path.name + '.previous'), states)
