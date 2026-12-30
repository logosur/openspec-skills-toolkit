"""Structure ratchet of the supervision code: what is over the limits today is saved by name and may only shrink.

    python3 -m scripts.catalog.structure                       what is new, worse, or better and not recorded
    python3 -m scripts.catalog.structure --record              save the improvements; refuses anything new or worse
    python3 -m scripts.catalog.structure --record --accept WHY save also what is new or worse, with its reason

The validator runs the first form. Change `supervision-structure`, design D1, D2 and D9.
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from collections import Counter
from pathlib import Path

from .model import Report

BASELINE_FILE = 'scripts/structure-baseline.json'
PACKAGE = 'global/scripts/lib/supervisor'
HOOKS = 'global/hooks'
SKIPPED = {'selftest'}   # a script of cases, not product code
MAX_LINES = 60
MAX_BRANCHES = 15
BRANCHES = (ast.If, ast.For, ast.While, ast.ExceptHandler, ast.IfExp, ast.comprehension, ast.BoolOp)
BROAD = ('Exception', 'BaseException')
TRACES = ('log', 'Raise', 'traceback', 'stderr', 'fail_open')   # a handler that names one of these leaves a trace
# the modules that find out what is happening: each of their calls that acts is counted (design D9)
OBSERVERS = ('watch', 'conditions', 'detectors', 'census', 'transcripts', 'human_turns', 'machine_queue', 'cloud',
             'interrupted', 'verdicts', 'closable', 'questions_wake', 'askdue', 'backlog', 'waits', 'stalls', 'reviews',
             'unshown', 'actions', 'rc', 'recycle')
ACTING = ('notify', 'record_apierr_wake', 'adopt_one', 'beat_owner')
ADMISSIONS = ('admit', 'admit_one')   # they spend unless asked to only look (`peek=True`)
LOCK_OWNER = 'lock'   # the one module that writes a lock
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


def name_of(node: ast.AST) -> str:
    """The identifier a node names; for any other node its kind, so that a `raise` reads `Raise`."""
    if isinstance(node, ast.Name):
        return node.id
    return node.attr if isinstance(node, ast.Attribute) else type(node).__name__


def is_silent(handler: ast.ExceptHandler) -> bool:
    kinds = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
    broad = any(kind is None or name_of(kind) in BROAD for kind in kinds)
    names = {name_of(node) for statement in handler.body for node in ast.walk(statement)}
    return broad and not any(f'_{trace}_' in f'_{name}_' for name in names for trace in TRACES)


def has_one_job(tree: ast.Module) -> bool:
    doc = ast.get_docstring(tree) or ''
    if not doc.startswith('Job:'):
        return False
    sentence = re.split(r'\.(?=\s+[A-Z]|\s*$)|\n\n', doc[len('Job:'):])[0]
    return bool(sentence.strip()) and not re.search(r'\band\b|;', sentence, re.IGNORECASE)


def is_lock_store(node: ast.AST) -> bool:
    return isinstance(node, ast.Call) and name_of(node.func) == 'Store'


def lock_changes(tree: ast.AST) -> list[str]:
    """`lock write` or `lock delete` for each such call on a lock store, however the module holds it."""
    held = {'store', 'locked', 'st'}   # the names a store keeps when a function receives it
    for node in ast.walk(tree):
        if isinstance(node, ast.withitem) and is_lock_store(node.context_expr) and node.optional_vars:
            held.add(name_of(node.optional_vars))
        elif isinstance(node, ast.Assign) and is_lock_store(node.value):
            held |= {name_of(target) for target in node.targets}
    return [f'lock {node.func.attr}' for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr in ('write', 'delete') and (is_lock_store(node.func.value) or name_of(node.func.value) in held)]


def only_looks(call: ast.Call) -> bool:
    """Signal 0 asks whether a process exists; a peek asks what an admission would answer."""
    if ast.unparse(call.func) in ('os.kill', 'os.killpg'):
        return len(call.args) > 1 and isinstance(call.args[1], ast.Constant) and call.args[1].value == 0
    return any(word.arg == 'peek' and isinstance(word.value, ast.Constant) and word.value.value is True
               for word in call.keywords)


def acting_calls(tree: ast.AST) -> list[str]:
    """One name per call that stops a process, writes a lock, notifies a person or spends something."""
    found = lock_changes(tree)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if ast.unparse(node.func) in ('os.kill', 'os.killpg'):
            if not only_looks(node):
                found.append(ast.unparse(node.func))
        elif name_of(node.func) in ADMISSIONS:
            if not only_looks(node):
                found.append(name_of(node.func))
        elif name_of(node.func) in ACTING:
            found.append(name_of(node.func))
    return found


def state_names(tree: ast.Module) -> set[str]:
    """The first name of every path the module joins onto the state folder, written there or in a module constant."""
    constants = {name_of(target): node.value.value for node in tree.body
                 if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) for target in node.targets}
    found = set()
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and ast.unparse(node.func) == 'os.path.join' and len(node.args) > 1
                and isinstance(node.args[0], ast.Call) and ast.unparse(node.args[0].func) in ('home', 'util.home')):
            part = node.args[1]
            first = part.value if isinstance(part, ast.Constant) else constants.get(name_of(part))
            if isinstance(first, str):
                found.add(first)
    return found


def single_writer(trees: dict[str, ast.Module]) -> dict[str, int]:
    """`<state name>: <module>` for each builder of a name that has several, and each lock written away from its owner."""
    builders: dict[str, list[str]] = {}
    for module, tree in trees.items():
        for name in state_names(tree):
            builders.setdefault(name, []).append(module)
    found = {f'{name}: {module}': 1 for name, modules in builders.items() if len(modules) > 1 for module in modules}
    for module, tree in trees.items():
        if module != LOCK_OWNER:
            for change, count in Counter(lock_changes(tree)).items():
                found[f'{change}: {module}'] = count
    return found


def measure(root: Path) -> dict[str, dict[str, int]]:
    texts = sources(root)
    trees = {name: ast.parse(text) for name, text in texts.items()}
    package = {name: tree for name, tree in trees.items() if '/' not in name}
    modules = set(package)
    out = {'cycle': cycle_imports({name: sibling_imports(trees[name], modules) - {name} for name in modules}),
           'lines': {}, 'branches': {}, 'silent-except': {}, 'second-home': {}, 'single writer': single_writer(package),
           'job': {name: 1 for name, tree in package.items()
                   if not has_one_job(tree) and (name != '__init__' or texts[name].strip())},
           'observer acts': {f'{name}: {call}': count for name in OBSERVERS if name in package
                             for call, count in Counter(acting_calls(package[name])).items()}}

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
