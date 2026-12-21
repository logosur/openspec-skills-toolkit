"""Read catalog metadata and declared exceptions."""
from __future__ import annotations

import re
from pathlib import Path

import yaml

from .model import Doc, Item, Report

EXCEPTIONS_FILE = 'scripts/catalog-exceptions.yaml'
KEBAB_RE = re.compile(r'^[a-z0-9]+(?:-[a-z0-9]+)*$')
FRONTMATTER_RE = re.compile(r'\A﻿?---[ \t]*\r?\n(?:(.*?)\r?\n)?---[ \t]*(?:\r?\n|\Z)', re.DOTALL)

# File kind -> (required keys, optional keys).
FRONTMATTER_KEYS = {
    'skill': ({'name', 'description'}, {'disable-model-invocation', 'license', 'compatibility', 'metadata'}),
    'claude-command': ({'description'}, {'argument-hint'}),
    'cursor-command': ({'description'}, {'name', 'id', 'category', 'argument-hint'}),
    'cursor-rule': ({'description', 'alwaysApply'}, {'globs'}),
}

EXCEPTION_SECTIONS = (
    'claude_only_skills',
    'cursor_only_skills',
    'claude_only_commands',
    'cursor_only_commands',
    'description_divergence',
    'skill_groups',
)
DIVERGENCE_KINDS = ('command', 'skill')


class CatalogReader:
    def __init__(self, report: Report):
        self.report = report
        self.root = report.root
        self.exceptions: dict[str, dict] = {section: {} for section in EXCEPTION_SECTIONS}

    def load_exceptions(self) -> None:
        path = self.root / EXCEPTIONS_FILE
        if not path.is_file():
            return
        try:
            data = yaml.safe_load(path.read_text(encoding='utf-8'))
        except yaml.YAMLError as exc:
            self.report.error(EXCEPTIONS_FILE, 'exceptions', f'not valid YAML: {exc}')
            return
        if data is None:
            return
        if not isinstance(data, dict):
            self.report.error(EXCEPTIONS_FILE, 'exceptions', 'must be a mapping of sections to lists')
            return
        for section, entries in data.items():
            if section not in EXCEPTION_SECTIONS:
                self.report.error(EXCEPTIONS_FILE, 'exceptions',
                           f"unknown section '{section}' (allowed: {', '.join(EXCEPTION_SECTIONS)})")
                continue
            if entries is None:
                continue
            if not isinstance(entries, list):
                self.report.error(EXCEPTIONS_FILE, 'exceptions', f"section '{section}' must be a list")
                continue
            for index, entry in enumerate(entries):
                self.load_exception_entry(section, index, entry)

    def load_exception_entry(self, section: str, index: int, entry) -> None:
        label = f'{section}[{index}]'
        if not isinstance(entry, dict):
            self.report.error(EXCEPTIONS_FILE, 'exceptions', f'{label} must be a mapping with name and reason')
            return
        allowed = {'name', 'reason', 'kind'} if section == 'description_divergence' else {'name', 'reason'}
        for key in sorted(map(str, entry.keys() - allowed)):
            self.report.error(EXCEPTIONS_FILE, 'exceptions', f"{label} has unknown key '{key}' (allowed: {', '.join(sorted(allowed))})")
        name = entry.get('name')
        if not isinstance(name, str) or not name.strip():
            self.report.error(EXCEPTIONS_FILE, 'exceptions', f'{label} has no name')
            return
        reason = entry.get('reason')
        if not isinstance(reason, str) or not reason.strip():
            self.report.error(EXCEPTIONS_FILE, 'exceptions', f"{label} '{name}' has no reason; every exception must say why")
        key = name
        if section == 'description_divergence':
            kind = entry.get('kind')
            if kind not in DIVERGENCE_KINDS:
                self.report.error(EXCEPTIONS_FILE, 'exceptions', f"{label} '{name}' needs kind: command or kind: skill")
                return
            key = (kind, name)
        self.exceptions[section][key] = entry
    # -- discovery and per-file checks -----------------------------------------

    def read_doc(self, path: Path, kind: str) -> Doc:
        rel = self.report.rel(path)
        try:
            text = path.read_text(encoding='utf-8')
        except UnicodeDecodeError:
            self.report.error(rel, 'frontmatter', 'file is not valid UTF-8')
            return Doc(rel, None, '')
        match = FRONTMATTER_RE.match(text)
        if not match:
            self.report.error(rel, 'frontmatter', 'missing frontmatter block (the file must start with a --- line)')
            return Doc(rel, None, text)
        body = text[match.end():]
        try:
            meta = yaml.safe_load(match.group(1) or '')
        except yaml.YAMLError as exc:
            self.report.error(rel, 'frontmatter', f'frontmatter is not valid YAML: {exc}')
            return Doc(rel, None, body)
        if not isinstance(meta, dict):
            self.report.error(rel, 'frontmatter', 'frontmatter must be a YAML mapping')
            return Doc(rel, None, body)
        doc = Doc(rel, meta, body)
        self.check_keys(doc, kind)
        return doc

    def check_keys(self, doc: Doc, kind: str) -> None:
        required, optional = FRONTMATTER_KEYS[kind]
        allowed = ', '.join(sorted(required | optional))
        for key in sorted(map(str, doc.meta)):
            if key not in required | optional:
                self.report.error(doc.rel, 'keys', f"unknown frontmatter key '{key}' for a {kind} (allowed: {allowed})")
        for key in sorted(required):
            if doc.meta.get(key) is None or doc.meta.get(key) == '':
                self.report.error(doc.rel, 'keys', f"missing required frontmatter key '{key}' for a {kind}")
        if 'disable-model-invocation' in doc.meta and not isinstance(doc.meta['disable-model-invocation'], bool):
            self.report.error(doc.rel, 'keys', 'disable-model-invocation must be a boolean')
        description = doc.meta.get('description')
        if description is not None and not isinstance(description, str):
            self.report.error(doc.rel, 'keys', 'description must be a string')

    def check_kebab(self, rel: str, kind: str, name: str) -> None:
        if not KEBAB_RE.match(name):
            self.report.error(rel, 'name', f"{kind} name '{name}' is not kebab-case (lowercase letters, digits, single hyphens)")

    def add_skill(self, tree: str, skills: dict, key: str, folder: Path) -> None:
        doc = self.read_doc(folder / 'SKILL.md', 'skill')
        self.check_kebab(doc.rel, 'skill', folder.name)
        if doc.meta is not None and 'name' in doc.meta and doc.meta['name'] != folder.name:
            self.report.error(doc.rel, 'name', f"name '{doc.meta['name']}' does not match its folder '{folder.name}'")
        skills[key] = Item(tree, key, folder.name, doc)

    def discover_skills(self, tree: str) -> dict[str, Item]:
        base = self.root / tree / 'skills'
        skills: dict[str, Item] = {}
        if not base.is_dir():
            return skills
        groups = self.exceptions['skill_groups']
        for entry in sorted(p for p in base.iterdir() if p.is_dir() and not p.name.startswith('.')):
            if (entry / 'SKILL.md').is_file():
                self.add_skill(tree, skills, entry.name, entry)
            elif entry.name in groups:
                for sub in sorted(p for p in entry.iterdir() if p.is_dir() and not p.name.startswith('.')):
                    if (sub / 'SKILL.md').is_file():
                        self.add_skill(tree, skills, f'{entry.name}/{sub.name}', sub)
                    else:
                        self.report.error(self.report.rel(sub), 'skill-folder', 'folder inside a skill group has no SKILL.md')
            else:
                self.report.error(self.report.rel(entry), 'skill-folder',
                           f'folder has no SKILL.md and is not a declared skill group ({EXCEPTIONS_FILE}: skill_groups)')
        return skills

    def discover_commands(self, tree: str) -> dict[str, Item]:
        base = self.root / tree / 'commands'
        kind = 'claude-command' if tree == '.claude' else 'cursor-command'
        commands: dict[str, Item] = {}
        if not base.is_dir():
            return commands
        for path in sorted(base.glob('*.md')):
            doc = self.read_doc(path, kind)
            self.check_kebab(doc.rel, 'command', path.stem)
            commands[path.stem] = Item(tree, path.stem, path.stem, doc)
        return commands

    def discover_rules(self) -> dict[str, Doc]:
        base = self.root / '.cursor' / 'rules'
        if not base.is_dir():
            return {}
        return {path.stem: self.read_doc(path, 'cursor-rule') for path in sorted(base.glob('*.mdc'))}
