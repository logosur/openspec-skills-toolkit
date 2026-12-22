"""Module ownership, dependency closure, hook contracts and references."""
from __future__ import annotations

import json
import re
from collections import Counter
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

import yaml

from .model import GLOBAL_DIR, Report

CITATION_RE = re.compile(r'~/\.claude/((?:rules|scripts|hooks|skills|docs)/[A-Za-z0-9_.\-/]+)')


class GlobalTree:
    """Checks of global/: manifests, orphans, hook fragments, contracts and cited pieces (task 6.1)."""

    def __init__(self, report: Report):
        self.report = report
        self.root = report.root
        self.base = report.root / GLOBAL_DIR

    def check(self) -> None:
        if not (self.base / 'modules').is_dir():
            return
        mods = {}
        for path in sorted((self.base / 'modules').glob('*.yaml')):
            rel = self.report.rel(path)
            try:
                data = yaml.safe_load(path.read_text(encoding='utf-8')) or {}
            except yaml.YAMLError as exc:
                self.report.error(rel, 'global-manifest', f'invalid YAML: {exc}')
                continue
            if not isinstance(data, dict):
                self.report.error(rel, 'global-manifest', 'expected a YAML mapping')
                continue
            for key in ('depends', 'hooks', 'settings', 'config', 'project_provided', 'files'):
                entries = data.get(key, [])
                expected = dict if key == 'files' else str
                if not isinstance(entries, list) or not all(isinstance(e, expected) for e in entries):
                    self.report.error(rel, 'global-manifest', f'invalid {key} list')
                    data[key] = []
            if data.get('name') != path.stem:
                self.report.error(rel, 'global-manifest', f'name must be {path.stem!r}')
            mods[path.stem] = (rel, data)
        try:
            TopologicalSorter({name: data.get('depends', []) for name, (_, data) in mods.items()}).prepare()
        except CycleError as exc:
            cycle = exc.args[1]
            self.report.error(mods[cycle[0]][0], 'global-manifest', 'dependency cycle: ' + ' -> '.join(cycle))

        owners: dict[str, str] = {}
        dests = {name: self.dests(rel, data, owners) for name, (rel, data) in mods.items()}
        for name, (rel, data) in mods.items():
            for dep in data.get('depends') or []:
                if dep not in mods:
                    self.report.error(rel, 'global-manifest', f'depends on unknown module {dep!r}')
            for frag in data.get('hooks') or []:
                if not (self.root / frag).is_file():
                    self.report.error(rel, 'global-manifest', f'hook fragment {frag} does not exist')
            for layer in data.get('settings') or []:
                if not (self.root / layer).is_file():
                    self.report.error(rel, 'global-manifest', f'settings layer {layer} does not exist')
            for piece in data.get('config') or []:
                if not (self.base / 'config' / f'{piece}.json').is_file():
                    self.report.error(rel, 'global-manifest', f'config piece {piece!r} has no global/config/{piece}.json')
        self.check_orphans(mods, dests)
        self.check_hooks(mods, dests)
        self.check_contracts(mods, dests)
        self.check_citations(mods, dests)

    def dests(self, rel: str, data: dict, owners: dict[str, str]) -> dict[str, Path]:
        out: dict[str, Path] = {}

        def register(destination: str, source: Path) -> None:
            dest = Path(destination).as_posix()
            if dest in owners:
                self.report.error(rel, 'global-manifest', f'duplicate destination {dest} (first in {owners[dest]})')
            else:
                owners[dest] = rel
            out[dest] = source

        for entry in data.get('files', []):
            if any(not isinstance(value, str) or not value.strip() or Path(value).is_absolute()
                   or '..' in Path(value).parts or not Path(value).parts
                   for value in (entry.get('src'), entry.get('dest'))):
                self.report.error(rel, 'global-manifest', 'expected relative src and dest inside their roots')
                continue
            exclude = entry.get('exclude', [])
            if not isinstance(exclude, list) or not all(isinstance(e, str) for e in exclude):
                self.report.error(rel, 'global-manifest', 'invalid exclude list')
                continue
            src = self.root / entry.get('src', '')
            dest = entry.get('dest', '')
            if entry.get('src', '').endswith('/'):
                if not src.is_dir():
                    self.report.error(rel, 'global-manifest', f'source directory {entry.get("src")} does not exist')
                    continue
                excludes = [e.rstrip('/') for e in exclude]
                for path in sorted(src.rglob('*')):
                    r = path.relative_to(src).as_posix()
                    if path.is_file() and '__pycache__' not in r and not any(r == e or r.startswith(e + '/') for e in excludes):
                        register(f'{dest.rstrip("/")}/{r}', path)
            elif not src.is_file():
                self.report.error(rel, 'global-manifest', f'source {entry.get("src")} does not exist')
            else:
                register(dest, src)
        return out

    def closure(self, mods: dict, name: str, seen: set | None = None) -> set[str]:
        seen = seen if seen is not None else set()
        if name in seen or name not in mods:
            return seen
        seen.add(name)
        for dep in mods[name][1].get('depends') or []:
            self.closure(mods, dep, seen)
        return seen

    def check_orphans(self, mods: dict, dests: dict) -> None:
        sources = Counter(path for installed in dests.values() for path in installed.values())
        frags = {self.root / f for _, data in mods.values() for f in data.get('hooks') or []}
        layers = {self.root / f for _, data in mods.values() for f in data.get('settings') or []}
        pieces = {p for _, data in mods.values() for p in data.get('config') or []}
        for path in sorted(self.base.rglob('*')):
            if not path.is_file() or '__pycache__' in path.parts:
                continue
            top = path.relative_to(self.base).parts[0]
            rel = self.report.rel(path)
            if top in ('modules', 'contracts', 'systemd'):   # systemd/: unit templates read by `install.sh services`
                continue
            if top == 'settings':
                if path not in frags and path not in layers:
                    self.report.error(rel, 'global-orphan', 'hook fragment or settings layer not listed by any module')
                continue
            if top == 'config':
                if path.stem not in pieces:
                    self.report.error(rel, 'global-orphan', 'config piece not listed by any module')
                continue
            owners = sources[path]
            if owners == 0:
                self.report.error(rel, 'global-orphan', 'file is not installed by any module')
            elif owners > 1:
                self.report.error(rel, 'global-orphan', f'file is installed by {owners} manifest entries')

    def check_hooks(self, mods: dict, dests: dict) -> None:
        for name, (rel, data) in mods.items():
            reach = set().union(*(dests.get(m, {}).keys() for m in self.closure(mods, name)))
            for frag in data.get('hooks') or []:
                path = self.root / frag
                if not path.is_file():
                    continue
                try:
                    block = json.loads(path.read_text(encoding='utf-8'))
                except ValueError as exc:
                    self.report.error(frag, 'global-hooks', f'invalid JSON: {exc}')
                    continue
                for entries in block.values():
                    for entry in entries or []:
                        for hook in entry.get('hooks') or []:
                            for cited in CITATION_RE.findall(hook.get('command', '')):
                                if cited not in reach:
                                    self.report.error(frag, 'global-hooks', f'command runs ~/.claude/{cited}, which module {name!r} does not install')

    def check_contracts(self, mods: dict, dests: dict) -> None:
        contracts = {}
        for path in sorted((self.base / 'contracts').glob('*.yaml')) if (self.base / 'contracts').is_dir() else []:
            try:
                data = yaml.safe_load(path.read_text(encoding='utf-8')) or {}
            except yaml.YAMLError as exc:
                self.report.error(self.report.rel(path), 'global-contract', f'invalid YAML: {exc}')
                continue
            if not isinstance(data, dict) or not isinstance(data.get('dest'), str):
                self.report.error(self.report.rel(path), 'global-contract', 'expected a mapping with a dest string')
                continue
            if data['dest'] in contracts:
                self.report.error(self.report.rel(path), 'global-contract', f"duplicate contract for {data['dest']}")
            contracts[data['dest']] = self.report.rel(path)
            if not data.get('probes'):
                self.report.error(self.report.rel(path), 'global-contract', 'contract has no probes')
        installed = {d: m for m, ds in dests.items() for d in ds}
        for dest, rel in contracts.items():
            if dest not in installed:
                self.report.error(rel, 'global-contract', f'contract for {dest}, which no module installs')
        for dest, module in sorted(installed.items()):
            if dest.startswith('hooks/') and dest not in contracts:
                self.report.error(mods[module][0], 'global-contract', f'hook {dest} has no contract in {GLOBAL_DIR}/contracts/')

    def check_citations(self, mods: dict, dests: dict) -> None:
        for name, (rel, data) in mods.items():
            reach = set().union(*(dests.get(m, {}).keys() for m in self.closure(mods, name)))
            provided = set(data.get('project_provided') or [])
            reach_dirs = {d.rsplit('/', 1)[0] for d in reach if d.startswith('skills/')}
            for dest, src in dests.get(name, {}).items():
                if not str(src).startswith(str(self.base)):
                    continue   # the OpenSpec catalog is checked by the catalog rules
                try:
                    text = src.read_text(encoding='utf-8')
                except (OSError, UnicodeDecodeError):
                    continue
                for cited in sorted(set(CITATION_RE.findall(text))):
                    cited = cited.rstrip('.`/')
                    if cited in reach or cited in provided or cited in reach_dirs:
                        continue
                    if any(d.startswith(cited + '/') for d in reach):
                        continue   # a folder (or a glob in it) the module fills, like a skill's or a package's
                    self.report.error(self.report.rel(src), 'global-citation',
                                 f'cites ~/.claude/{cited}, which module {name!r} and its dependencies do not install')
