"""The override layer: override.yaml, files/, append/, config/, hooks/, removals.

Precedence for a destination (highest first): override files/<dest>; toolkit file followed
by override append/<dest>; toolkit file. `remove:` drops a toolkit destination.
"""
from __future__ import annotations

import fnmatch
import json
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import settings_layer

SKIP_NAMES = {'__pycache__', '.DS_Store', '.git'}


class OverrideError(Exception):
    pass


@dataclass
class Override:
    root: Path | None
    modules: list[str] | None = None
    remove: list[str] = field(default_factory=list)
    excluded: list[str] = field(default_factory=list)
    equivalence: list[dict] = field(default_factory=list)
    files: dict[str, Path] = field(default_factory=dict)
    appends: dict[str, Path] = field(default_factory=dict)
    configs: dict[str, dict] = field(default_factory=dict)
    hooks: list[Path] = field(default_factory=list)
    settings: dict = field(default_factory=lambda: {'defaults': {}, 'managed': {}})   # the override's settings.json
    include: list[str] = field(default_factory=list)     # destinations installed although they look like leftovers
    machine: dict = field(default_factory=dict)          # what this machine relies on outside ~/.claude (doctor, services)
    warnings: list[str] = field(default_factory=list)

    def included(self, dest: str) -> bool:
        return any(fnmatch.fnmatch(dest, g) for g in self.include)

    def removed(self, dest: str) -> bool:
        return any(dest == r.rstrip('/') or dest.startswith(r.rstrip('/') + '/') or fnmatch.fnmatch(dest, r)
                   for r in self.remove)

    def is_excluded(self, dest: str) -> bool:
        return any(fnmatch.fnmatch(dest, g) or dest.startswith(g.rstrip('*').rstrip('/') + '/')
                   if g.endswith('/**') else fnmatch.fnmatch(dest, g) for g in self.excluded)


def _tree(base: Path) -> dict[str, Path]:
    out: dict[str, Path] = {}
    if not base.is_dir():
        return out
    for path in sorted(base.rglob('*')):
        rel = path.relative_to(base)
        if any(p in SKIP_NAMES for p in rel.parts) or path.suffix == '.pyc':
            continue
        if path.is_symlink():
            raise OverrideError(f'{path}: symlinks are never installed; copy the file instead')
        if path.is_file():
            out[rel.as_posix()] = path
    return out


def _leftover(dest: str, path: Path) -> str | None:
    """Why an override file is probably not meant to be installed, or None: an editor or hand backup (`*.bak*`), or an
    empty file under agents/ (an agent with no definition is loaded by Claude Code as an agent with an empty prompt)."""
    if fnmatch.fnmatch(path.name, '*.bak*'):
        return 'a backup copy (*.bak*)'
    if dest.startswith('agents/') and path.stat().st_size == 0:
        return 'an empty agent definition'
    return None


def _machine(meta: dict, where: Path) -> dict:
    """`machine:` of override.yaml, checked: what this machine relies on that the toolkit does not install."""
    raw = meta.get('machine') or {}
    if not isinstance(raw, dict):
        raise OverrideError(f'{where}: machine must be a mapping')
    bins = []
    for item in raw.get('bin') or []:
        entry = {'name': item} if isinstance(item, str) else dict(item or {})
        name = str(entry.get('name') or '')
        if not name or '/' in name:
            raise OverrideError(f'{where}: machine.bin entries need a plain file name (a file of ~/.local/bin), got {name!r}')
        entry['name'] = name
        entry['requires'] = [str(x) for x in entry.get('requires') or []]
        bins.append(entry)
    tools = raw.get('tools') or {}
    if isinstance(tools, list):
        tools = {str(t): '' for t in tools}
    if not isinstance(tools, dict):
        raise OverrideError(f'{where}: machine.tools must be a list or a mapping of binary -> why')
    services = [str(x) for x in raw.get('services') or []]
    return {'bin': bins, 'tools': {str(k): str(v or '') for k, v in tools.items()}, 'services': services}


def load(root: Path | None) -> Override:
    if root is None:
        return Override(root=None)
    meta_path = root / 'override.yaml'
    meta = yaml.safe_load(meta_path.read_text(encoding='utf-8')) if meta_path.is_file() else {}
    meta = meta or {}
    if meta.get('schema', 1) != 1:
        raise OverrideError(f'{meta_path}: unsupported schema {meta.get("schema")!r}')
    ov = Override(root=root, modules=meta.get('modules'), remove=list(meta.get('remove') or []),
                  excluded=list(meta.get('excluded') or []), equivalence=list(meta.get('equivalence') or []))
    ov.include = [str(x) for x in meta.get('include') or []]
    ov.machine = _machine(meta, meta_path)
    ov.files = _tree(root / 'files')
    ov.appends = _tree(root / 'append')
    for kind, tree in (('files', ov.files), ('append', ov.appends)):
        for dest in sorted(tree):
            why = _leftover(dest, tree[dest])
            if why and not ov.included(dest):
                del tree[dest]
                ov.warnings.append(f'override {kind}/{dest} is {why} and was not installed; list it under `include:` in override.yaml to install it')
    try:
        ov.settings = settings_layer.combine([settings_layer.load_layer(root / 'settings.json')])
    except settings_layer.LayerError as exc:
        raise OverrideError(str(exc)) from exc
    for path in sorted((root / 'config').glob('*.json')) if (root / 'config').is_dir() else []:
        try:
            ov.configs[path.stem] = json.loads(path.read_text(encoding='utf-8'))
        except json.JSONDecodeError as exc:
            raise OverrideError(f'{path}: invalid JSON ({exc})') from exc
    ov.hooks = sorted((root / 'hooks').glob('*.json')) if (root / 'hooks').is_dir() else []
    return ov
