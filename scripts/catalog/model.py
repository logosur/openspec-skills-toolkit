"""Catalog records and diagnostics shared by independent checks."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

TREES = ('.claude', '.cursor')
GLOBAL_DIR = 'global'


@dataclass(frozen=True)
class Finding:
    severity: str  # ERROR or WARN
    path: str
    rule: str
    message: str

    def line(self) -> str:
        message = re.sub(r'\s*\n\s*', ' ', self.message)
        return f'{self.severity} {self.path}: [{self.rule}] {message}'


@dataclass
class Doc:
    rel: str
    meta: dict | None  # None when the frontmatter is missing or invalid
    body: str

    def description(self):
        return None if self.meta is None else self.meta.get('description')


@dataclass
class Item:
    """A skill (key = path under skills/) or a command (key = file stem)."""
    tree: str
    key: str
    name: str
    doc: Doc


class Report:
    def __init__(self, root: Path):
        self.root = root
        self.findings: list[Finding] = []

    def error(self, path: str, rule: str, message: str) -> None:
        self.findings.append(Finding('ERROR', path, rule, message))

    def warn(self, path: str, rule: str, message: str) -> None:
        self.findings.append(Finding('WARN', path, rule, message))

    def rel(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()
