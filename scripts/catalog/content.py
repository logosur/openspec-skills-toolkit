"""Portable catalog references, project-specific literals and Markdown checks."""
from __future__ import annotations

import re
from pathlib import Path

import yaml

from .model import Report

AGNOSTIC_FILE = 'scripts/agnostic-patterns.yaml'
FENCE_RE = re.compile(r'^\s*(?:>\s*)*(`{3,}|~{3,})')
INLINE_CODE_SUFFIXES = {'.md', '.mdc'}
AGNOSTIC_ROOTS = ('.claude/commands', '.claude/skills', '.cursor/commands', '.cursor/skills', '.cursor/rules',
                  '.claude/scripts', '.cursor/scripts', 'docs/openspec')
AGNOSTIC_SUFFIXES = {'.md', '.mdc', '.sh', '.py', '.yaml', '.yml'}
UNSHIPPED = 'unshipped-reference'
REF_RE = re.compile(r'`([\w./<>-]*(?:\.mdc|(?:\.claude|\.cursor)/(?:skills|scripts)/[\w./<>-]+))`')


class ContentChecks:
    def __init__(self, report: Report):
        self.report = report
        self.root = report.root

    def load_agnostic(self):
        """Return (patterns, exceptions) from AGNOSTIC_FILE, or None when it is absent or broken."""
        path = self.root / AGNOSTIC_FILE
        if not path.is_file():
            return None
        try:
            data = yaml.safe_load(path.read_text(encoding='utf-8')) or {}
        except yaml.YAMLError as exc:
            self.report.error(AGNOSTIC_FILE, 'catalog-agnostic', f'not valid YAML: {exc}')
            return None
        patterns, ids = [], set()
        for index, entry in enumerate(data.get('patterns') or []):
            label = f'patterns[{index}]'
            if not isinstance(entry, dict) or not entry.get('id') or not entry.get('regex') or not entry.get('why'):
                self.report.error(AGNOSTIC_FILE, 'catalog-agnostic', f'{label} needs id, regex and why')
                continue
            try:
                regex = re.compile(entry['regex'], re.IGNORECASE)
                allow = [re.compile(a, re.IGNORECASE) for a in entry.get('allow') or []]
            except re.error as exc:
                self.report.error(AGNOSTIC_FILE, 'catalog-agnostic', f"{label} '{entry['id']}' has an invalid regex: {exc}")
                continue
            ids.add(entry['id'])
            patterns.append((entry['id'], regex, allow, entry['why']))
        exceptions = []
        for index, entry in enumerate(data.get('exceptions') or []):
            label = f'exceptions[{index}]'
            if not isinstance(entry, dict):
                self.report.error(AGNOSTIC_FILE, 'catalog-agnostic', f'{label} must be a mapping')
                continue
            for key in sorted(map(str, entry.keys() - {'pattern', 'path', 'reason', 'contains'})):
                self.report.error(AGNOSTIC_FILE, 'catalog-agnostic', f"{label} has unknown key '{key}'")
            if entry.get('pattern') not in ids | {UNSHIPPED} or not entry.get('path'):
                self.report.error(AGNOSTIC_FILE, 'catalog-agnostic', f'{label} needs a known pattern id and a path')
                continue
            if not isinstance(entry.get('reason'), str) or not entry['reason'].strip():
                self.report.error(AGNOSTIC_FILE, 'catalog-agnostic', f"{label} has no reason; every exception must say why")
            exceptions.append(entry)
        return patterns, exceptions

    def agnostic_files(self):
        for base in AGNOSTIC_ROOTS:
            root = self.root / base
            if root.is_dir():
                for path in sorted(root.rglob('*')):
                    if path.is_file() and path.suffix in AGNOSTIC_SUFFIXES:
                        yield path

    def reference_is_shipped(self, ref: str, rules: dict) -> bool:
        if '<' in ref or ref == '.mdc':
            return True  # placeholder or output path
        if ref.endswith('.mdc'):
            return Path(ref).stem in rules
        return (self.root / ref).exists()

    def check_agnostic(self, rules: dict) -> None:
        loaded = self.load_agnostic()
        if loaded is None:
            return
        patterns, exceptions = loaded
        used = [False] * len(exceptions)

        def excused(rule_id: str, rel: str, line: str) -> bool:
            hit = False
            for i, exc in enumerate(exceptions):
                if exc['pattern'] == rule_id and exc['path'] == rel and exc.get('contains', '') in line:
                    used[i] = hit = True
            return hit

        for path in self.agnostic_files():
            rel = self.report.rel(path)
            for number, line in enumerate(path.read_text(encoding='utf-8', errors='replace').splitlines(), 1):
                for rule_id, regex, allow, why in patterns:
                    for match in regex.finditer(line):
                        if any(a.search(match.group(0)) for a in allow) or excused(rule_id, rel, line):
                            continue
                        self.report.error(f'{rel}:{number}', 'catalog-agnostic', f"{rule_id}: '{match.group(0).strip()}' - {why}")
                        break
                for match in REF_RE.finditer(line):
                    ref = match.group(1)
                    if self.reference_is_shipped(ref, rules) or excused(UNSHIPPED, rel, line):
                        continue
                    self.report.error(f'{rel}:{number}', 'catalog-agnostic',
                               f"{UNSHIPPED}: '{ref}' is cited but the catalog does not ship it; "
                               'point at the project override or drop the reference')
        for exc, was_used in zip(exceptions, used):
            if not was_used:
                self.report.error(AGNOSTIC_FILE, 'catalog-agnostic',
                           f"exception for '{exc['pattern']}' in {exc['path']} matches nothing; remove the entry")

    # -- inline code -----------------------------------------------------------

    def check_links(self, path: Path, number: int, line: str) -> None:
        for target in re.findall(r'\]\((references/[^)#]+)', line):
            if '..' in Path(target).parts or not (path.parent / target).is_file():
                self.report.error(f'{self.report.rel(path)}:{number}', 'skill-reference',
                                  f'missing or invalid skill reference {target}')

    def check_inline_code(self) -> None:
        """Rule inline-code: outside a fenced block, a line of the catalog closes every `code` span it opens. An odd
        number of backticks is what a cut-off reference looks like (`(override ` with the section name gone)."""
        for path in self.agnostic_files():
            if path.suffix not in INLINE_CODE_SUFFIXES:
                continue
            rel = self.report.rel(path)
            fence = None
            for number, line in enumerate(path.read_text(encoding='utf-8', errors='replace').splitlines(), 1):
                opener = FENCE_RE.match(line)
                if opener:
                    mark = opener.group(1)
                    if fence is None:
                        fence = mark
                    elif mark[0] == fence[0] and len(mark) >= len(fence):
                        fence = None
                    continue
                if fence is None and path.name == 'SKILL.md':
                    self.check_links(path, number, line)
                if fence is None and line.count('`') % 2:
                    self.report.error(f'{rel}:{number}', 'inline-code',
                               'odd number of backticks: a `code` span is opened and never closed (a cut-off '
                               'reference?); close it, or move a literal backtick into a fenced block')
