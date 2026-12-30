"""Structure ratchet of the supervision code: what is over the limits today is saved by name and may only shrink.

    python3 -m scripts.catalog.structure                       what is new, worse, or better and not recorded
    python3 -m scripts.catalog.structure --record              save the improvements; refuses anything new or worse
    python3 -m scripts.catalog.structure --record --accept WHY save also what is new or worse, with its reason

The validator runs the first form. Change `supervision-structure`, design D1 and D2.
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path

from .model import Report

BASELINE_FILE = 'scripts/structure-baseline.json'
PACKAGE = 'global/scripts/lib/supervisor'
HOOKS = 'global/hooks'
SKIPPED = {'selftest'}   # a script of cases, not product code
MAX_LINES = 60
MAX_BRANCHES = 15
BRANCHES = (ast.If, ast.For, ast.While, ast.ExceptHandler, ast.IfExp, ast.comprehension, ast.BoolOp)
TRACES = ('log', 'Raise', 'traceback', 'stderr', 'fail_open')   # a handler with one of these leaves a trace
# question: (how its answer looks in the code, the module that answers it). A match anywhere else is counted.
HOMES = {
    'every lock on disk': (r"'locks', '\*\.json'", 'lock_store'),
    'announced files': (r"'announced'", 'told'),
    'is a pid alive': (r'\bpid_alive\(|os\.kill\([^,]+, 0\)', 'liveness'),
    'is the project held': (r'pause_of\(', 'held'),
    'is the developer present': (r'human_seen_since\(|human_turns\.typed_since\(', 'presence'),
    'who may be woken': (r'revive\.json', 'wake_plan'),
}
HOW = 'python3 -m scripts.catalog.structure --record'


def sources(root: Path) -> dict[str, str]:
    """{name: text} of the modules of the package and of the hooks written in Python, whatever they are called."""
    found = {path.stem: path.read_text(encoding='utf-8') for path in sorted((root / PACKAGE).glob('*.py'))
             if path.stem not in SKIPPED}
    for path in sorted((root / HOOKS).glob('*')):
        if path.is_file():
            text = path.read_text(encoding='utf-8', errors='replace')
            if 'python' in text.split('\n', 1)[0]:
                found['hooks/' + path.name] = text
    return found


def functions(node: ast.AST, prefix: str = ''):
    """(qualified name, node) of every function, nested ones included."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            name = prefix + child.name
            if not isinstance(child, ast.ClassDef):
                yield name, child
            yield from functions(child, name + '.')
        else:
            yield from functions(child, prefix)


def sibling_imports(tree: ast.AST, modules: set[str]) -> set[str]:
    """Also the ones inside functions: that is how a cycle hides."""
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level == 1:
            found |= {node.module.split('.')[0]} if node.module else {alias.name for alias in node.names}
    return found & modules


def reachable(graph: dict[str, set[str]], start: str) -> set[str]:
    seen, todo = set(), [start]
    while todo:
        new = graph[todo.pop()] - seen
        seen |= new
        todo += new
    return seen


def cycle_imports(graph: dict[str, set[str]]) -> dict[str, int]:
    reached = {module: reachable(graph, module) for module in graph}
    return {f'{a} -> {b}': 1 for a in graph for b in graph[a] if a in reached[b]}


def is_silent(handler: ast.ExceptHandler) -> bool:
    broad = handler.type is None or isinstance(handler.type, ast.Name) and handler.type.id in ('Exception', 'BaseException')
    body = ast.dump(ast.Module(handler.body, []))
    return broad and not any(word in body for word in TRACES)


def measure(root: Path) -> dict[str, dict[str, int]]:
    texts = sources(root)
    trees = {name: ast.parse(text) for name, text in texts.items()}
    modules = {name for name in trees if '/' not in name}
    out = {'cycle': cycle_imports({name: sibling_imports(trees[name], modules) - {name} for name in modules}),
           'lines': {}, 'branches': {}, 'silent-except': {}, 'second-home': {}}

    def note(check: str, key: str, value: int, limit: int = 0) -> None:
        if value > limit:
            out[check][key] = value
    for name, tree in trees.items():
        for qualified, node in functions(tree):
            note('lines', f'{name}.{qualified}', node.end_lineno - node.lineno + 1, MAX_LINES)
            note('branches', f'{name}.{qualified}', sum(isinstance(n, BRANCHES) for n in ast.walk(node)), MAX_BRANCHES)
        note('silent-except', name, sum(is_silent(n) for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler)))
        for question, (pattern, home) in HOMES.items():
            if name != home:
                note('second-home', f'{question}: {name}', len(re.findall(pattern, texts[name])))
    return out


def differences(saved: dict, current: dict) -> tuple[dict[str, str], dict[str, str]]:
    """({entry: text} new or worse, {entry: text} better), an entry being `<check> <key>`."""
    worse, better = {}, {}
    for check in sorted(set(saved) | set(current)):
        was, now = saved.get(check, {}), current.get(check, {})
        for key in sorted(set(was) | set(now)):
            before, after = was.get(key, 0), now.get(key, 0)
            if after > before:
                worse[f'{check} {key}'] = f'{before} -> {after}' if before else f'new, {after}'
            elif after < before:
                better[f'{check} {key}'] = f'{before} -> {after}'
    return worse, better


def orphans(saved: dict) -> list[str]:
    """Accepted entries that no longer exist in the baseline."""
    alive = {f'{check} {key}' for check, table in saved.get('measures', {}).items() for key in table}
    return sorted(entry for group in saved.get('accepted', []) for entry in group['entries'] if entry not in alive)


def read_baseline(root: Path) -> dict:
    return json.loads((root / BASELINE_FILE).read_text(encoding='utf-8'))


def record(root: Path, current: dict, reason: str | None = None) -> dict[str, str]:
    """Saves the present measures. Returns what is new or worse and has no reason; then nothing is written."""
    path = root / BASELINE_FILE
    saved = read_baseline(root) if path.is_file() else {'accepted': [], 'measures': current}
    worse, _ = differences(saved['measures'], current)
    if worse and not reason:
        return worse
    accepted = saved.get('accepted', []) + ([{'reason': reason, 'entries': sorted(worse)}] if worse else [])
    alive = {f'{check} {key}' for check, table in current.items() for key in table}
    accepted = [{'reason': group['reason'], 'entries': [e for e in group['entries'] if e in alive]} for group in accepted]
    data = {'accepted': [group for group in accepted if group['entries']], 'measures': current}
    path.write_text(json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False) + '\n', encoding='utf-8')
    return {}


class Structure:
    def __init__(self, report: Report):
        self.report = report
        self.root = report.root

    def check(self, current: dict | None = None) -> None:
        """Nothing to say about a catalog that does not carry the supervision package."""
        if not (self.root / PACKAGE).is_dir():
            return
        if not (self.root / BASELINE_FILE).is_file():
            self.report.error(BASELINE_FILE, 'structure', f'missing: `{HOW}` writes it')
            return
        saved = read_baseline(self.root)
        worse, better = differences(saved['measures'], current or measure(self.root))
        for entry, change in worse.items():
            self.report.error(BASELINE_FILE, 'structure', f'worse: {entry} ({change}); the structure may only improve')
        for entry, change in better.items():
            self.report.error(BASELINE_FILE, 'structure', f'better and not recorded: {entry} ({change}); run `{HOW}`')
        for entry in orphans(saved):
            self.report.error(BASELINE_FILE, 'structure', f'accepted entry that no longer applies: {entry}; run `{HOW}`')


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--record', action='store_true')
    parser.add_argument('--accept', metavar='WHY', help='with --record: the reason to save what is new or worse')
    args = parser.parse_args(argv)
    current = measure(args.root)
    if args.record:
        refused = record(args.root, current, args.accept)
        for entry, change in refused.items():
            print(f'REFUSED {entry} ({change}): improve it, or give the reason with --accept')
        if refused:
            return 1
    report = Report(args.root)
    Structure(report).check(current)
    for finding in report.findings:
        print(finding.line())
    totals = {check: f'{len(table)} ({sum(table.values())})' for check, table in current.items()}
    print('structure: ' + ', '.join(f'{check} {total}' for check, total in totals.items()) + ' — entries (sum)')
    return 1 if report.findings else 0


if __name__ == '__main__':
    sys.exit(main())
