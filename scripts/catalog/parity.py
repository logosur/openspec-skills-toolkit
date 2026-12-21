"""Cross-editor parity, exception usage and documentation coverage."""
from __future__ import annotations

import re

from .discovery import EXCEPTIONS_FILE
from .model import TREES, Item, Report


def mentions(text: str, name: str) -> bool:
    """True when `name` appears as a token: `name`, name/, /name or (name/...) - never inside a word."""
    for match in re.finditer(rf'(?<![\w-]){re.escape(name)}(?![\w-])', text):
        before = text[match.start() - 1] if match.start() > 0 else ''
        after = text[match.end()] if match.end() < len(text) else ''
        if before in ('`', '/', '(', '[') or after in ('`', '/'):
            return True
    return False


class Parity:
    def __init__(self, report: Report, exceptions: dict):
        self.report = report
        self.root = report.root
        self.exceptions = exceptions

    def dead_exception(self, section: str, name: str, why: str) -> None:
        self.report.error(EXCEPTIONS_FILE, 'exceptions', f"{section} entry '{name}' matches nothing ({why}); remove the entry")

    def check_set_parity(self, kind: str, items: dict[str, dict[str, Item]]) -> None:
        claude, cursor = items['.claude'], items['.cursor']
        suffix = '.md' if kind == 'command' else ''
        for present, missing, other in (('.claude', '.cursor', cursor), ('.cursor', '.claude', claude)):
            section = f"{present.lstrip('.')}_only_{kind}s"
            declared = self.exceptions[section]
            here = items[present]
            for key in sorted(here.keys() - other.keys()):
                if key in declared:
                    continue
                self.report.error(here[key].doc.rel, f'{kind}-parity',
                           f"{kind} '{key}{suffix}' exists in {present} but is missing from {missing} "
                           f"(declare it in {EXCEPTIONS_FILE}: {section} if intentional)")
            for name in sorted(declared):
                if name not in here:
                    self.dead_exception(section, name, f'no {kind} of that name in {present}')
                elif name in other:
                    self.dead_exception(section, name, f'it also exists in {missing}')

    def check_description_parity(self, kind: str, items: dict[str, dict[str, Item]]) -> None:
        claude, cursor = items['.claude'], items['.cursor']
        declared = self.exceptions['description_divergence']
        for key in sorted(claude.keys() & cursor.keys()):
            a, b = claude[key].doc, cursor[key].doc
            if a.meta is None or b.meta is None or a.description() == b.description():
                continue
            if (kind, key) in declared:
                continue
            self.report.error(a.rel, 'description-parity',
                       f"{kind} '{key}' has a different description in each tree "
                       f"(declare it in {EXCEPTIONS_FILE}: description_divergence if intentional): "
                       f".claude: {a.description()!r} | .cursor: {b.description()!r}")
        for entry_kind, name in sorted(k for k in declared if k[0] == kind):
            if name not in claude or name not in cursor:
                self.dead_exception('description_divergence', name, f'no {kind} of that name in both trees')
                continue
            a, b = claude[name].doc, cursor[name].doc
            if a.meta is not None and b.meta is not None and a.description() == b.description():
                self.dead_exception('description_divergence', name, 'the descriptions are equal')

    def check_skill_groups_alive(self) -> None:
        for name in sorted(self.exceptions['skill_groups']):
            folders = [self.root / tree / 'skills' / name for tree in TREES]
            if not any(f.is_dir() and not (f / 'SKILL.md').is_file() for f in folders):
                self.dead_exception('skill_groups', name, 'no skills folder of that name without a SKILL.md')

    def check_readme(self, tree: str, skills: dict[str, Item]) -> None:
        if not skills:
            return
        readme = self.root / tree / 'skills' / 'README.md'
        rel = self.report.rel(readme)
        if not readme.is_file():
            self.report.error(rel, 'readme-coverage', 'skills README is missing')
            return
        text = readme.read_text(encoding='utf-8')
        for key in sorted(skills):
            name = skills[key].name
            if not mentions(text, name):
                self.report.error(rel, 'readme-coverage',
                           f"skill '{key}' is not mentioned in {rel} (write it as `{name}` or link {name}/SKILL.md)")
