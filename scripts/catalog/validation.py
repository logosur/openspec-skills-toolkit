"""Compose checks over a single catalog snapshot."""
from __future__ import annotations

from pathlib import Path

from .content import ContentChecks
from .discovery import CatalogReader
from .global_tree import GlobalTree
from .model import GLOBAL_DIR, TREES, Finding, Report
from .parity import Parity
from .routing import Routing
from .scheduled import ScheduledTasks
from .structure import Structure


class Validator:
    def __init__(self, root: Path):
        self.root = root

    def load_approval_tools(self):
        return ScheduledTasks(Report(self.root)).load_approval_tools()

    def run(self) -> list[Finding]:
        report = Report(self.root)
        reader = CatalogReader(report)
        reader.load_exceptions()
        parity = Parity(report, reader.exceptions)
        routing = Routing(report)
        content = ContentChecks(report)
        skills = {tree: reader.discover_skills(tree) for tree in TREES}
        commands = {tree: reader.discover_commands(tree) for tree in TREES}
        rules = reader.discover_rules()

        parity.check_set_parity('command', commands)
        parity.check_set_parity('skill', skills)
        parity.check_description_parity('command', commands)
        parity.check_description_parity('skill', skills)
        parity.check_skill_groups_alive()
        for tree in TREES:
            parity.check_readme(tree, skills[tree])
            routing.check_routing(tree, skills[tree])
            routing.check_inner_frontmatter(skills[tree])
        routing.check_homonym_rules(rules, skills)
        GlobalTree(report).check()
        routing.check_global_skills(skills['.claude'], reader.discover_skills(GLOBAL_DIR))
        content.check_agnostic(rules)
        content.check_inline_code()
        ScheduledTasks(report).check_scheduled_task_approval()
        Structure(report).check()

        severity_rank = {'ERROR': 0, 'WARN': 1}
        return sorted(set(report.findings), key=lambda f: (severity_rank[f.severity], f.path, f.rule, f.message))


def validate(root: Path) -> list[Finding]:
    return Validator(Path(root).resolve()).run()
