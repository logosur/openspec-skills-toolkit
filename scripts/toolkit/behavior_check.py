"""Behaviour contracts: what a piece promised, the tests that prove it, and the checks that stop a change from dropping
either without the developer's approval.

    python3 -m scripts.toolkit.behavior_check check [--base REF] [--cloud]
    python3 -m scripts.toolkit.behavior_check run (--base REF | --all | CONTRACT ...)
    python3 -m scripts.toolkit.behavior_check list [CONTRACT ...]
    python3 -m scripts.toolkit.behavior_check waive --contract C --behavior B [--test ID] --reason TEXT [--base REF]
    python3 -m scripts.toolkit.behavior_check approve WAIVER_ID --note '<his order>'

Registry: scripts/toolkit/behaviors/<contract>.yaml (one file per piece or module; see behaviors/README.md):

    contract: accounts
    summary: one line
    paths: [globs of the files whose change can break these behaviours]
    behaviors:
      - id: AS-DETECT                   # stable, unique in the registry
        statement: one line that a test can fail
        since: "<commit> <date>"
        tests: ["scripts/toolkit/tests/pieces/test_x.py::Class::test_method", ...]

`check` fails (exit 1) when (a) a behaviour has no test, or a named test does not exist, is skipped or is an expected
failure; (b) with --base, against the merge-base of REF and HEAD: a behaviour or a whole contract disappeared, a
behaviour lost a test, or a listed test lost more than half of its assertions (or all of them), unless a waiver names it.

A waiver (behaviors/waivers.yaml) is an entry anyone can write, and is valid only while the developer approved its exact
content: `approve` records its digest in the machine's state, and only when he wrote in the calling Claude session within
the last PRESENCE_MIN minutes (the presence check of `project-pause resume` and `heavy-job priority`). The cloud has no
machine state, so `check --cloud` reports a waiver it cannot verify without failing; the install gate, which runs on the
machine, refuses an unapproved one.

`run` executes the tests of the contracts a change touches (every test of each, not a selection) and fails on a skip or
an expected failure too, since a skipped test proves nothing.

Exit codes: 0 green, 1 red, 2 usage or an unreadable base.
"""
from __future__ import annotations

import argparse
import ast
import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import unittest
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .paths import REPO_ROOT

REGISTRY_REL = 'scripts/toolkit/behaviors'
WAIVERS_NAME = 'waivers.yaml'
SNAPSHOT_REL = 'toolkit/behavior-contracts.json'   # under the install target: what the last install was checked against
PRESENCE_MIN = 20
TEST_ID = re.compile(r'^(?P<path>[\w./-]+\.py)::(?P<cls>[A-Za-z_]\w*)::(?P<method>test\w*)$')
ID_RE = re.compile(r'^[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+$')
CONTRACT_KEYS = {'contract', 'summary', 'paths', 'behaviors'}
BEHAVIOR_KEYS = {'id', 'statement', 'since', 'tests'}
WAIVER_KEYS = {'id', 'contract', 'behavior', 'what', 'test', 'reason', 'order', 'statement', 'tests'}
WAIVER_WHAT = ('behavior', 'test', 'assertions')
SKIP_DECORATORS = {'skip', 'skipIf', 'skipUnless'}


# ------------------------------------------------------------------------------------------------------------ trees

class Tree:
    """The files of the repository as of the working tree (`rev` None) or of a commit."""

    def __init__(self, root: Path = REPO_ROOT, rev: str | None = None):
        self.root, self.rev = Path(root), rev
        self._cache: dict[str, str | None] = {}

    def read(self, rel: str) -> str | None:
        if rel not in self._cache:
            if self.rev is None:
                try:
                    self._cache[rel] = (self.root / rel).read_text(encoding='utf-8')
                except (OSError, UnicodeDecodeError):
                    self._cache[rel] = None
            else:
                r = subprocess.run(['git', '-C', str(self.root), 'show', f'{self.rev}:{rel}'], capture_output=True)
                self._cache[rel] = r.stdout.decode('utf-8', 'replace') if r.returncode == 0 else None
        return self._cache[rel]

    def list(self, rel_dir: str) -> list[str]:
        if self.rev is None:
            folder = self.root / rel_dir
            return sorted(p.name for p in folder.iterdir() if p.is_file()) if folder.is_dir() else []
        r = subprocess.run(['git', '-C', str(self.root), 'ls-tree', '--name-only', f'{self.rev}:{rel_dir}'],
                           capture_output=True, text=True)
        return sorted(r.stdout.split()) if r.returncode == 0 else []


def git(root: Path, *args: str) -> str | None:
    r = subprocess.run(['git', '-C', str(root), *args], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def merge_base(root: Path, base: str) -> str | None:
    """The commit a change forked from: comparing with the tip of `base` would call everything main added since a
    removal. A head already on `base` is compared with its first parent (its last commit is the change)."""
    base_sha = git(root, 'rev-parse', '--verify', '-q', f'{base}^{{commit}}')
    head = git(root, 'rev-parse', '--verify', '-q', 'HEAD^{commit}')
    if not base_sha or not head:
        return None
    fork = git(root, 'merge-base', base_sha, head)
    if fork and fork == head:
        return git(root, 'rev-parse', '--verify', '-q', f'{head}^1^{{commit}}') or fork
    return fork


def changed_files(root: Path, since: str) -> list[str]:
    out = git(root, 'diff', '--name-only', '--no-renames', since) or ''
    untracked = git(root, 'ls-files', '-o', '--exclude-standard') or ''
    return sorted({p for p in (out + '\n' + untracked).split('\n') if p})


# --------------------------------------------------------------------------------------------------------- registry

@dataclass
class Registry:
    contracts: dict[str, dict] = field(default_factory=dict)   # name -> {'file', 'paths', 'behaviors': {id: {...}}}
    waivers: list[dict] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    def behavior(self, contract: str, bid: str) -> dict | None:
        return (self.contracts.get(contract) or {}).get('behaviors', {}).get(bid)


def load_registry(tree: Tree) -> Registry:
    reg = Registry()
    seen_ids: dict[str, str] = {}
    for name in tree.list(REGISTRY_REL):
        if not name.endswith('.yaml') or name == WAIVERS_NAME:
            continue
        rel = f'{REGISTRY_REL}/{name}'
        try:
            data = yaml.safe_load(tree.read(rel) or '')
        except yaml.YAMLError as exc:
            reg.problems.append(f'{rel}: not valid YAML ({exc.__class__.__name__})')
            continue
        if not isinstance(data, dict) or not isinstance(data.get('contract'), str):
            reg.problems.append(f'{rel}: needs a mapping with `contract`')
            continue
        extra = set(data) - CONTRACT_KEYS
        if extra:
            reg.problems.append(f'{rel}: unknown keys {sorted(extra)}')
        cname = data['contract']
        if name != f'{cname}.yaml':
            reg.problems.append(f'{rel}: the file must be named {cname}.yaml')
        if cname in reg.contracts:
            reg.problems.append(f'{rel}: contract {cname} is declared twice')
            continue
        paths = data.get('paths')
        if not isinstance(paths, list) or not paths or not all(isinstance(p, str) and p for p in paths):
            reg.problems.append(f'{rel}: `paths` must be a non-empty list of globs')
            paths = []
        behaviors: dict[str, dict] = {}
        for item in data.get('behaviors') or []:
            if not isinstance(item, dict) or not isinstance(item.get('id'), str):
                reg.problems.append(f'{rel}: a behaviour without an `id`')
                continue
            bid = item['id']
            if not ID_RE.match(bid):
                reg.problems.append(f'{rel}: {bid}: an id is upper case words joined by `-` (AS-DETECT)')
            if bid in seen_ids:
                reg.problems.append(f'{rel}: {bid} is already used in {seen_ids[bid]}')
                continue
            seen_ids[bid] = rel
            extra = set(item) - BEHAVIOR_KEYS
            if extra:
                reg.problems.append(f'{rel}: {bid}: unknown keys {sorted(extra)}')
            for key in ('statement', 'since'):
                if not isinstance(item.get(key), str) or not item[key].strip():
                    reg.problems.append(f'{rel}: {bid}: `{key}` is missing')
            tests = item.get('tests')
            if not isinstance(tests, list) or not all(isinstance(t, str) for t in tests):
                tests = []
            behaviors[bid] = {'statement': (item.get('statement') or '').strip(), 'since': item.get('since'),
                              'tests': list(dict.fromkeys(tests))}
        if not behaviors:
            reg.problems.append(f'{rel}: a contract needs at least one behaviour')
        reg.contracts[cname] = {'file': rel, 'paths': paths, 'behaviors': behaviors}
    raw = tree.read(f'{REGISTRY_REL}/{WAIVERS_NAME}')
    if raw is not None:
        try:
            data = yaml.safe_load(raw) or {}
        except yaml.YAMLError:
            data = None
        if not isinstance(data, dict) or not isinstance(data.get('waivers', []), list):
            reg.problems.append(f'{REGISTRY_REL}/{WAIVERS_NAME}: needs `waivers:` with a list')
        else:
            for w in data.get('waivers') or []:
                problem = waiver_problem(w)
                if problem:
                    reg.problems.append(f'{REGISTRY_REL}/{WAIVERS_NAME}: {problem}')
                else:
                    reg.waivers.append(w)
    return reg


def waiver_problem(w) -> str:
    if not isinstance(w, dict):
        return 'a waiver must be a mapping'
    if set(w) - WAIVER_KEYS:
        return f'{w.get("id")}: unknown keys {sorted(set(w) - WAIVER_KEYS)}'
    for key in ('id', 'contract', 'behavior', 'what', 'reason', 'order'):
        if not isinstance(w.get(key), str) or not w[key].strip():
            return f'{w.get("id", "?")}: `{key}` is missing'
    if w['what'] not in WAIVER_WHAT:
        return f'{w["id"]}: `what` is one of {", ".join(WAIVER_WHAT)}'
    if w['what'] != 'behavior' and not isinstance(w.get('test'), str):
        return f'{w["id"]}: a `{w["what"]}` waiver names its `test`'
    return ''


def waiver_digest(w: dict) -> str:
    """What the developer approves: the whole entry, the copied statement and tests of what it waives included, so one
    approval cannot cover another removal."""
    canon = json.dumps({k: w.get(k) for k in sorted(WAIVER_KEYS)}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canon.encode('utf-8')).hexdigest()


# ------------------------------------------------------------------------------------------------------------- tests

@dataclass
class TestInfo:
    exists: bool
    status: str = 'ok'      # ok | skipped | xfail | may-skip | missing | unreadable
    asserts: int = 0
    detail: str = ''


def _decorator_names(node) -> set[str]:
    names = set()
    for dec in getattr(node, 'decorator_list', []):
        target = dec.func if isinstance(dec, ast.Call) else dec
        if isinstance(target, ast.Attribute):
            names.add(target.attr)
        elif isinstance(target, ast.Name):
            names.add(target.id)
    return names


def _count_asserts(fn) -> int:
    count = 0
    for node in ast.walk(fn):
        if isinstance(node, ast.Assert):
            count += 1
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and (
                node.func.attr.startswith('assert') or node.func.attr == 'fail'):
            count += 1
    return count


def _calls_skip(fn) -> tuple[bool, bool]:
    """(an unconditional skipTest as a top-level statement, a skipTest anywhere)."""
    def is_skip(node):
        return (isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Attribute) and node.value.func.attr == 'skipTest')
    top = any(is_skip(stmt) for stmt in fn.body)
    anywhere = any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == 'skipTest'
                   for n in ast.walk(fn))
    return top, anywhere


class TestIndex:
    def __init__(self, tree: Tree):
        self.tree = tree
        self._modules: dict[str, ast.Module | None] = {}

    def module(self, path: str):
        if path not in self._modules:
            text = self.tree.read(path)
            try:
                self._modules[path] = ast.parse(text) if text is not None else None
            except SyntaxError:
                self._modules[path] = None
        return self._modules[path]

    def info(self, test_id: str) -> TestInfo:
        m = TEST_ID.match(test_id)
        if not m:
            return TestInfo(False, 'missing', detail='not of the form path.py::Class::test_method')
        mod = self.module(m['path'])
        if mod is None:
            text = self.tree.read(m['path'])
            return TestInfo(False, 'unreadable' if text is not None else 'missing',
                            detail='the file does not parse' if text is not None else 'no such file')
        classes = {n.name: n for n in mod.body if isinstance(n, ast.ClassDef)}
        cls = classes.get(m['cls'])
        if cls is None:
            return TestInfo(False, 'missing', detail=f'no class {m["cls"]}')
        chain, todo = [], [cls]
        while todo:   # the class, then its bases defined in the same file, in order
            current = todo.pop(0)
            if current in chain:
                continue
            chain.append(current)
            for base in current.bases:
                if isinstance(base, ast.Name) and base.id in classes:
                    todo.append(classes[base.id])
        for owner in chain:
            fn = next((n for n in owner.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                       and n.name == m['method']), None)
            if fn is None:
                continue
            decorators = _decorator_names(fn) | set().union(*(_decorator_names(c) for c in chain))
            info = TestInfo(True, asserts=_count_asserts(fn))
            top, anywhere = _calls_skip(fn)
            if decorators & SKIP_DECORATORS or top:
                info.status = 'skipped'
            elif 'expectedFailure' in decorators:
                info.status = 'xfail'
            elif anywhere:
                info.status = 'may-skip'
            return info
        external = [b for c in chain for b in c.bases if not (isinstance(b, ast.Name) and b.id in classes)
                    and not (isinstance(b, ast.Attribute) and b.attr == 'TestCase')
                    and not (isinstance(b, ast.Name) and b.id == 'TestCase')]
        why = f'no method {m["method"]} in {m["cls"]} or its bases in this file'
        if external:
            why += ' (a base from another module is not followed: name the class that defines it)'
        return TestInfo(False, 'missing', detail=why)


# ---------------------------------------------------------------------------------------------------------- checking

@dataclass
class Finding:
    level: str          # RED | WARN | WAIVED | UNVERIFIED
    contract: str
    behavior: str
    text: str
    kind: str = ''      # behavior | test | assertions, for the diff findings a waiver can name
    test: str = ''

    def render(self) -> str:
        where = '/'.join(x for x in (self.contract, self.behavior) if x)
        return f'{self.level:<10} {where}: {self.text}'


def static_findings(reg: Registry, index: TestIndex) -> list[Finding]:
    out = [Finding('RED', '', '', p) for p in reg.problems]
    for cname, contract in sorted(reg.contracts.items()):
        for bid, b in contract['behaviors'].items():
            if not b['tests']:
                out.append(Finding('RED', cname, bid, 'no test protects it'))
            for test in b['tests']:
                info = index.info(test)
                if not info.exists:
                    out.append(Finding('RED', cname, bid, f'{test}: {info.detail}'))
                elif info.status in ('skipped', 'xfail'):
                    out.append(Finding('RED', cname, bid, f'{test}: is {"skipped" if info.status == "skipped" else "an expected failure"}'
                                                          ': a test that does not run proves nothing'))
                elif info.status == 'may-skip':
                    out.append(Finding('WARN', cname, bid, f'{test}: can skip itself; `run` fails if it does'))
    return out


def diff_findings(base: Registry, head: Registry, base_index: TestIndex, head_index: TestIndex) -> list[Finding]:
    out = []
    for cname, contract in sorted(base.contracts.items()):
        now = head.contracts.get(cname)
        for bid, b in contract['behaviors'].items():
            hb = (now or {}).get('behaviors', {}).get(bid)
            if hb is None:
                gone = 'its contract file is gone' if now is None else 'it is no longer in the registry'
                out.append(Finding('RED', cname, bid, f'the behaviour disappeared ({gone}): «{b["statement"]}»',
                                   kind='behavior'))
                continue
            for test in b['tests']:
                if test not in hb['tests']:
                    out.append(Finding('RED', cname, bid, f'lost its test {test}', kind='test', test=test))
                    continue
                before, after = base_index.info(test), head_index.info(test)
                if not before.exists or not after.exists:
                    continue   # a missing test is a static finding of the head
                if before.asserts and (after.asserts == 0 or after.asserts * 2 < before.asserts):
                    out.append(Finding('RED', cname, bid, f'{test}: its assertions went from {before.asserts} to '
                                                          f'{after.asserts}', kind='assertions', test=test))
                elif after.asserts < before.asserts:
                    out.append(Finding('WARN', cname, bid, f'{test}: its assertions went from {before.asserts} to '
                                                           f'{after.asserts}'))
    return out


def approvals_path() -> Path:
    """The developer's approvals live in the machine's state, outside the repository: no commit can carry one. There is
    deliberately no variable to point elsewhere."""
    return Path(os.environ.get('HOME') or os.path.expanduser('~')) / '.claude' / 'state' / 'behavior-contracts' / 'approved.json'


def read_approvals() -> dict:
    try:
        data = json.loads(approvals_path().read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def apply_waivers(findings: list[Finding], reg: Registry, base: Registry | None, strict: bool) -> list[Finding]:
    """Turn each RED diff finding a valid waiver names into WAIVED (strict: approved by the developer) or UNVERIFIED
    (not strict: the cloud cannot read his approvals). A waiver must also still describe what the base had."""
    approvals = read_approvals() if strict else {}
    out = []
    for f in findings:
        if f.level != 'RED' or not f.kind:
            out.append(f)
            continue
        match = next((w for w in reg.waivers if w['contract'] == f.contract and w['behavior'] == f.behavior
                      and w['what'] == f.kind and (f.kind == 'behavior' or w.get('test') == f.test)), None)
        if match is None:
            out.append(f)
            continue
        old = base.behavior(f.contract, f.behavior) if base else None
        if f.kind == 'behavior' and old and (match.get('statement') != old['statement']
                                             or list(match.get('tests') or []) != old['tests']):
            out.append(Finding('RED', f.contract, f.behavior, f'{f.text}; waiver {match["id"]} does not copy the '
                                                              'statement and tests it removes (use `waive`)'))
            continue
        if not strict:
            out.append(Finding('UNVERIFIED', f.contract, f.behavior, f'{f.text}; waiver {match["id"]} needs the '
                                                                     "developer's approval, checked at install"))
            continue
        entry = approvals.get(match['id'])
        if isinstance(entry, dict) and entry.get('digest') == waiver_digest(match):
            out.append(Finding('WAIVED', f.contract, f.behavior, f'{f.text}; waiver {match["id"]} approved: '
                                                                 f'«{entry.get("note", "")}»'))
        else:
            out.append(Finding('RED', f.contract, f.behavior, f'{f.text}; waiver {match["id"]} is not approved by the '
                                                              'developer (`approve`, on his order)'))
    return out


def check(head_tree: Tree, base_tree: Tree | None, strict: bool) -> list[Finding]:
    head = load_registry(head_tree)
    head_index = TestIndex(head_tree)
    findings = static_findings(head, head_index)
    if base_tree is not None:
        base = load_registry(base_tree)
        findings += apply_waivers(diff_findings(base, head, TestIndex(base_tree), head_index), head, base, strict)
    return findings


def red(findings: list[Finding]) -> bool:
    return any(f.level == 'RED' for f in findings)


# ------------------------------------------------------------------------------------------------- snapshot (install)

def inventory(tree: Tree) -> dict:
    """What a later check needs of this tree: every contract, behaviour, test and assertion count."""
    reg, index = load_registry(tree), TestIndex(tree)
    return {name: {'behaviors': {bid: {'statement': b['statement'], 'tests': {t: index.info(t).asserts for t in b['tests']}}
                                 for bid, b in c['behaviors'].items()}}
            for name, c in reg.contracts.items()}


def snapshot_findings(snapshot: dict, head_tree: Tree, strict: bool = True) -> list[Finding]:
    """The diff checks against the inventory the last install recorded, instead of a git base."""
    head, head_index = load_registry(head_tree), TestIndex(head_tree)
    out = []
    base = Registry()
    for cname, c in sorted(snapshot.items()):
        base.contracts[cname] = {'behaviors': {bid: {'statement': b['statement'], 'tests': list(b['tests'])}
                                               for bid, b in c.get('behaviors', {}).items()}}
        now = head.contracts.get(cname)
        for bid, b in c.get('behaviors', {}).items():
            hb = (now or {}).get('behaviors', {}).get(bid)
            if hb is None:
                out.append(Finding('RED', cname, bid, f'the behaviour disappeared since the last install: '
                                                      f'«{b["statement"]}»', kind='behavior'))
                continue
            for test, before in b['tests'].items():
                if test not in hb['tests']:
                    out.append(Finding('RED', cname, bid, f'lost its test {test} since the last install', kind='test',
                                       test=test))
                    continue
                after = head_index.info(test)
                if after.exists and before and (after.asserts == 0 or after.asserts * 2 < before):
                    out.append(Finding('RED', cname, bid, f'{test}: its assertions went from {before} to {after.asserts} '
                                                          'since the last install', kind='assertions', test=test))
    return apply_waivers(out, head, base, strict)


def install_gate(target: Path, root: Path | None = None) -> tuple[list[Finding], dict]:
    """(findings, the inventory to record after a successful install) for installing the tree at `root` (this
    repository) into `target`: the static checks, and the diff against what the last install recorded there."""
    tree = Tree(root or REPO_ROOT)
    findings = static_findings(load_registry(tree), TestIndex(tree))
    snap_file = Path(target) / SNAPSHOT_REL
    try:
        previous = json.loads(snap_file.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        previous = None
    if isinstance(previous, dict) and isinstance(previous.get('contracts'), dict):
        findings += snapshot_findings(previous['contracts'], tree)
    return findings, inventory(tree)


def record_snapshot(target: Path, inv: dict, version: str) -> None:
    path = Path(target) / SNAPSHOT_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps({'toolkit_version': version, 'contracts': inv}, indent=1, sort_keys=True) + '\n',
                   encoding='utf-8')
    os.replace(tmp, path)


# ---------------------------------------------------------------------------------------------------------- running

def contracts_touched(reg: Registry, files: list[str]) -> list[str]:
    touched = []
    for name, c in sorted(reg.contracts.items()):
        tests = {t.split('::', 1)[0] for b in c['behaviors'].values() for t in b['tests']}
        if any(any(fnmatch.fnmatchcase(f, g) for g in c['paths']) or f in tests or f == c['file'] for f in files):
            touched.append(name)
    return touched


def unittest_name(test_id: str) -> str:
    m = TEST_ID.match(test_id)
    return f'{m["path"][:-3].replace("/", ".")}.{m["cls"]}.{m["method"]}'


class _StrictResult(unittest.TextTestResult):
    """A skip or an expected failure of a contract test is a failure: it proves nothing."""

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.failures.append((test, f'skipped: {reason} (a contract test must run)'))

    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err)
        self.failures.append((test, 'expected failure (a contract test must pass)'))

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        self.failures.append((test, 'unexpected success'))


def run_tests(test_ids: list[str], root: Path = REPO_ROOT) -> bool:
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    suite = unittest.defaultTestLoader.loadTestsFromNames([unittest_name(t) for t in test_ids])
    result = unittest.TextTestRunner(stream=sys.stderr, resultclass=_StrictResult, verbosity=1).run(suite)
    return result.wasSuccessful()


# ------------------------------------------------------------------------------------------------- waive and approve

def developer_present() -> tuple[bool, object]:
    """(True, seconds) when the developer wrote in the calling Claude session within PRESENCE_MIN minutes: the presence
    check of project-pause resume, read with supervisor-lock's transcript readers of the installed toolkit."""
    import importlib.machinery
    import importlib.util
    scripts = Path(os.environ.get('HOME') or os.path.expanduser('~')) / '.claude' / 'scripts'
    try:
        sys.path.insert(0, str(scripts / 'lib'))
        from developer_presence import ordered_here
        loader = importlib.machinery.SourceFileLoader('supervisor_lock_for_contracts', str(scripts / 'supervisor-lock'))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        lock = importlib.util.module_from_spec(spec)
        loader.exec_module(lock)
        return ordered_here(lock, PRESENCE_MIN)
    except Exception as exc:   # noqa: BLE001  (unknown counts as no)
        return False, f'no se pudo comprobar ({exc.__class__.__name__})'


def approve(waiver_id: str, note: str, tree: Tree, presence=developer_present) -> tuple[bool, str]:
    if not note.strip():
        return False, '--note needs his order, in his words'
    reg = load_registry(tree)
    w = next((x for x in reg.waivers if x['id'] == waiver_id), None)
    if w is None:
        return False, f'no waiver {waiver_id} in {REGISTRY_REL}/{WAIVERS_NAME}'
    ok, why = presence()
    if not ok:
        return False, f'not approved: only the developer approves a waiver, and {why}'
    path = approvals_path()
    data = read_approvals()
    data[waiver_id] = {'digest': waiver_digest(w), 'note': note.strip(), 'at': time.strftime('%Y-%m-%dT%H:%M:%S')}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False) + '\n', encoding='utf-8')
    os.replace(tmp, path)
    return True, f'{waiver_id}: approved'


def waive(args, root: Path) -> tuple[bool, str]:
    """Append a waiver entry with the statement and tests copied from the base, ready for his approval."""
    since = merge_base(root, args.base)
    if since is None:
        return False, f'base {args.base} not found here (fetch it first)'
    old = load_registry(Tree(root, since)).behavior(args.contract, args.behavior)
    if old is None:
        return False, f'{args.contract}/{args.behavior} is not in the registry at {args.base}'
    what = 'behavior' if not args.test else ('assertions' if args.assertions else 'test')
    entry = {'id': f'{args.behavior}-{what}-{time.strftime("%Y%m%d")}', 'contract': args.contract,
             'behavior': args.behavior, 'what': what, 'reason': args.reason, 'order': args.order}
    if args.test:
        entry['test'] = args.test
    if what == 'behavior':
        entry.update(statement=old['statement'], tests=old['tests'])
    path = root / REGISTRY_REL / WAIVERS_NAME
    try:
        data = yaml.safe_load(path.read_text(encoding='utf-8')) or {}
    except OSError:
        data = {}
    data.setdefault('waivers', []).append(entry)
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=120), encoding='utf-8')
    return True, f'{entry["id"]}: written; it counts only once he approves it (`approve {entry["id"]} --note ...`)'


# ------------------------------------------------------------------------------------------------------------- main

def main(argv=None, root: Path | None = None, presence=None) -> int:
    ap = argparse.ArgumentParser(prog='behavior_check', description=__doc__.split('\n\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('check')
    p.add_argument('--base', help='compare with the merge-base of this ref and HEAD (e.g. origin/main)')
    p.add_argument('--cloud', action='store_true', help='report waivers it cannot verify instead of failing')
    p = sub.add_parser('run')
    p.add_argument('--base')
    p.add_argument('--all', action='store_true')
    p.add_argument('contracts', nargs='*')
    p = sub.add_parser('list')
    p.add_argument('contracts', nargs='*')
    p = sub.add_parser('waive')
    p.add_argument('--contract', required=True)
    p.add_argument('--behavior', required=True)
    p.add_argument('--test')
    p.add_argument('--assertions', action='store_true')
    p.add_argument('--reason', required=True)
    p.add_argument('--order', required=True, help="his order, in his words")
    p.add_argument('--base', default='origin/main')
    p = sub.add_parser('approve')
    p.add_argument('waiver')
    p.add_argument('--note', required=True)
    args = ap.parse_args(argv)
    root = Path(root or REPO_ROOT)

    if args.cmd == 'check':
        base_tree = None
        if args.base:
            since = merge_base(root, args.base)
            if since is None:
                print(f'behavior-check: base {args.base} not found here (fetch it first)', file=sys.stderr)
                return 2
            base_tree = Tree(root, since)
        findings = check(Tree(root), base_tree, strict=not args.cloud)
        for f in findings:
            print(f.render())
        reg = load_registry(Tree(root))
        n = sum(len(c['behaviors']) for c in reg.contracts.values())
        verdict = 'RED' if red(findings) else 'GREEN'
        print(f'behavior-check: {verdict} contracts={len(reg.contracts)} behaviors={n} '
              f'findings={sum(f.level == "RED" for f in findings)}' + (f' base={args.base}' if args.base else ''))
        return 1 if red(findings) else 0

    reg = load_registry(Tree(root))
    if args.cmd == 'list':
        for name in args.contracts or sorted(reg.contracts):
            for b in (reg.contracts.get(name) or {}).get('behaviors', {}).values():
                for t in b['tests']:
                    print(t)
        return 0
    if args.cmd == 'run':
        if args.all:
            names = sorted(reg.contracts)
        elif args.base:
            since = merge_base(root, args.base)
            if since is None:
                print(f'behavior-check: base {args.base} not found here (fetch it first)', file=sys.stderr)
                return 2
            names = contracts_touched(reg, changed_files(root, since))
        else:
            names = args.contracts
        unknown = [n for n in names if n not in reg.contracts]
        if unknown:
            print(f'behavior-check: unknown contract {", ".join(unknown)}', file=sys.stderr)
            return 2
        tests = list(dict.fromkeys(t for n in names for b in reg.contracts[n]['behaviors'].values() for t in b['tests']))
        print(f'behavior-check: run contracts={",".join(names) or "-"} tests={len(tests)}')
        if not tests:
            return 0
        return 0 if run_tests(tests, root) else 1
    if args.cmd == 'waive':
        ok, msg = waive(args, root)
        print(msg)
        return 0 if ok else 1
    if args.cmd == 'approve':
        ok, msg = approve(args.waiver, args.note, Tree(root), presence or developer_present)
        print(msg)
        return 0 if ok else 1
    return 2


if __name__ == '__main__':
    sys.exit(main())
