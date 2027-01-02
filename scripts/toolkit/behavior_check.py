"""Behaviour contracts: what a piece promised, the tests that prove it, and the checks that stop a change from dropping
either without the developer's approval.

    python3 -m scripts.toolkit.behavior_check check [--base REF] [--cloud]
    python3 -m scripts.toolkit.behavior_check run (--base REF | --all | CONTRACT ...)
    python3 -m scripts.toolkit.behavior_check list [CONTRACT ...]
    python3 -m scripts.toolkit.behavior_check waive --contract C --behavior B [--test ID] --reason TEXT [--base REF]
    python3 -m scripts.toolkit.behavior_check waive --suite-test ID [--skip | --assertions] --reason TEXT --order TEXT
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

The suite ratchet covers everything else: with --base, every unittest method the cloud full suite runs (SUITE_ROOTS) is
compared with its state at the merge-base. A test that is gone (unless the same Class::method moved to another file with
at least half of its assertions: a warning), one that ran and is now skipped or an expected failure, and one whose
assertions went to none or below half are red, unless a waiver names that test. A test already skipped at the base is only
counted (`legacy_skips`). A test a registered behaviour names is reported once, by its behaviour. The install gate keeps
the same inventory in its snapshot.

A waiver (behaviors/waivers.yaml) is an entry anyone can write, and is valid only while the developer approved its exact
content: `approve` records its digest in the machine's state, and only when he wrote in the calling Claude session within
the last PRESENCE_MIN minutes (the presence check of `project-pause resume` and `heavy-job priority`). The cloud has no
machine state, so `check --cloud` reports a waiver it cannot verify without failing; the install gate, which runs on the
machine, refuses an unapproved one.

`run` executes the tests of the contracts a change touches (every test of each, not a selection) and fails on a skip or
an expected failure too, since a skipped test proves nothing.

`check --cloud` first fetches a base that is a remote-tracking ref (origin/main): a cloud runner is reused and fetches
only the commit under test, and a stale base hides what the change removed. Without --cloud nothing uses the network.

Exit codes: 0 green, 1 red, 2 usage, an unreadable base or one that could not be refreshed.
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
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import efficiency, import_cycles, proof_controls as proof
from .paths import REPO_ROOT

REGISTRY_REL = 'scripts/toolkit/behaviors'
WAIVERS_NAME = 'waivers.yaml'
SNAPSHOT_REL = 'toolkit/behavior-contracts.json'   # under the install target: what the last install was checked against
PRESENCE_MIN = 20
FETCH_TIMEOUT_S = 120
TEST_ID = re.compile(r'^(?P<path>[\w./-]+\.py)::(?P<cls>[A-Za-z_]\w*)::(?P<method>test\w*)$')
ID_RE = re.compile(r'^[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+$')
CONTRACT_KEYS = {'contract', 'summary', 'paths', 'behaviors'}
BEHAVIOR_KEYS = {'id', 'statement', 'since', 'tests', 'source', 'savings'}
WAIVER_KEYS = {'id', 'contract', 'behavior', 'what', 'test', 'reason', 'order', 'statement', 'tests'}
SUITE_KINDS = ('suite-test', 'suite-skip', 'suite-assertions')
WAIVER_WHAT = ('behavior', 'test', 'assertions') + SUITE_KINDS
# What the cloud full suite runs (scripts/cloud/full-suite.sh): the ratchet protects every test method found here. A name
# ending in `/` is a discovery root (`unittest discover`: test*.py files, only inside packages); any other is one file.
# A new place that holds tests goes here, and in full-suite.sh.
SUITE_ROOTS = ('scripts/test_validate_toolkit.py', 'scripts/test_privacy_check.py', 'scripts/toolkit/tests/')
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

    def files(self, roots) -> list[str]:
        """Every file under the roots (a name ending in `/` is a folder, any other a file), as a sorted list of paths."""
        if self.rev is None:
            found = set()
            for root in roots:
                if root.endswith('/'):
                    for folder, dirs, names in os.walk(self.root / root.rstrip('/')):
                        dirs[:] = [d for d in dirs if d != '__pycache__']
                        found.update(str(Path(folder, n).relative_to(self.root)) for n in names)
                elif (self.root / root).is_file():
                    found.add(root)
            return sorted(found)
        r = subprocess.run(['git', '-C', str(self.root), 'ls-tree', '-r', '-z', '--name-only', self.rev, '--',
                            *[root.rstrip('/') for root in roots]], capture_output=True)
        return sorted(p for p in r.stdout.decode('utf-8', 'replace').split('\0') if p) if r.returncode == 0 else []

    def prefetch(self, paths) -> None:
        """Read many files of a commit with one `git cat-file --batch` instead of one `git show` each."""
        todo = [p for p in dict.fromkeys(paths) if p not in self._cache]
        if self.rev is None or not todo:
            return
        r = subprocess.run(['git', '-C', str(self.root), 'cat-file', '--batch'], capture_output=True,
                           input=''.join(f'{self.rev}:{p}\n' for p in todo).encode('utf-8'))
        data, pos, got = r.stdout, 0, {}
        try:
            for p in todo:
                end = data.index(b'\n', pos)
                header = data[pos:end].split()
                pos = end + 1
                if len(header) == 3 and header[1] == b'blob':
                    size = int(header[2])
                    got[p] = data[pos:pos + size].decode('utf-8', 'replace')
                    pos += size + 1
                else:
                    got[p] = None
        except ValueError:
            return   # unreadable answer: the files are read one by one when asked for
        self._cache.update(got)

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


def refresh_base(root: Path, base: str) -> str:
    """Fetch `base` again when it is a remote-tracking ref. Returns '' when there was nothing to fetch or it worked,
    else why it failed."""
    ref = git(root, 'rev-parse', '--symbolic-full-name', base) or ''
    if not ref.startswith('refs/remotes/'):
        return ''
    name = ref.removeprefix('refs/remotes/')
    remotes = sorted((git(root, 'remote') or '').split(), key=len, reverse=True)   # a remote name may hold a `/`
    remote = next((r for r in remotes if name.startswith(r + '/')), None)
    if remote is None:
        return f'no configured remote for {ref}'
    try:
        r = subprocess.run(['git', '-C', str(root), 'fetch', '--quiet', '--no-tags', remote,
                            f'+refs/heads/{name.removeprefix(remote + "/")}:{ref}'], capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, env=dict(os.environ, GIT_TERMINAL_PROMPT='0'),
                           timeout=FETCH_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return f'git fetch took more than {FETCH_TIMEOUT_S} s'
    if r.returncode == 0:
        return ''
    return next(iter(r.stderr.strip().splitlines()), f'git fetch exited {r.returncode}')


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
    index = TestIndex(tree)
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
            record = behaviors[bid] = {'statement': str(item.get('statement') or '').strip(),
                                       'since': item.get('since'), 'tests': list(dict.fromkeys(tests))}
            if 'savings' in item:
                try:
                    record['savings'] = efficiency.evidence(item['savings'])
                except ValueError as exc:
                    reg.problems.append(f'{rel}: {bid}: {exc}')
                if 'source' not in item:
                    reg.problems.append(f'{rel}: {bid}: a savings claim needs a public source')
            if 'source' in item:
                section = proof.source_section(tree, item['source'], bid)
                if not section:
                    reg.problems.append(f'{rel}: {bid}: missing or invalid public source section')
                    continue
                record.update(source=item['source'], section=section, witnesses={})
                for test in record['tests']:
                    m = TEST_ID.fullmatch(test)
                    mark = m and proof.witness(index.module(m['path']), m['cls'], m['method'])
                    if not mark or not index.info(test).asserts:
                        reg.problems.append(f'{rel}: {bid}: needs a direct witness with assertions: {test}')
                    else:
                        record['witnesses'][test] = mark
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
    suite = w.get('what') in SUITE_KINDS   # a suite waiver names a test of the suite, no contract or behaviour
    for key in ('id', 'what', 'reason', 'order') + (() if suite else ('contract', 'behavior')):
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


def _class_chain(cls, classes: dict) -> list:
    """The class, then its bases defined in the same file, in order."""
    chain, todo = [], [cls]
    while todo:
        current = todo.pop(0)
        if current in chain:
            continue
        chain.append(current)
        for base in current.bases:
            if isinstance(base, ast.Name) and base.id in classes:
                todo.append(classes[base.id])
    return chain


def _method_info(chain, fn) -> TestInfo:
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


# What `TestIndex.test_methods` found, by the hash of the file's text: it depends on nothing else, and an install in
# the same process (the test suite runs a hundred) would otherwise read the whole suite again each time.
_METHODS_OF_TEXT: dict[str, dict] = {}
_PARSED_TEXT: dict = {}   # the same for the syntax tree of the files a behaviour names (a hash of None is the missing file)


class TestIndex:
    def __init__(self, tree: Tree):
        self.tree = tree
        self._modules: dict[str, ast.Module | None] = {}
        self._infos: dict[str, TestInfo] = {}

    def module(self, path: str, shared: bool = True):
        """The syntax tree of a file. `shared` keeps it for the next index of this process (the few files a behaviour
        names); the whole suite is read once per text through `test_methods` and is not kept."""
        if path not in self._modules:
            text = self.tree.read(path)
            key = hashlib.sha1(text.encode('utf-8', 'surrogatepass')).hexdigest() if text is not None else None
            if key in _PARSED_TEXT:
                self._modules[path] = _PARSED_TEXT[key]
            else:
                try:
                    parsed = ast.parse(text) if text is not None else None
                except (SyntaxError, ValueError):
                    parsed = None
                if shared:
                    _PARSED_TEXT[key] = parsed
                self._modules[path] = parsed
        return self._modules[path]

    def info(self, test_id: str) -> TestInfo:
        if test_id not in self._infos:
            self._infos[test_id] = self._info(test_id)
        return self._infos[test_id]

    def _info(self, test_id: str) -> TestInfo:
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
        chain = _class_chain(cls, classes)
        for owner in chain:
            fn = next((n for n in owner.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                       and n.name == m['method']), None)
            if fn is not None:
                return _method_info(chain, fn)
        external = [b for c in chain for b in c.bases if not (isinstance(b, ast.Name) and b.id in classes)
                    and not (isinstance(b, ast.Attribute) and b.attr == 'TestCase')
                    and not (isinstance(b, ast.Name) and b.id == 'TestCase')]
        why = f'no method {m["method"]} in {m["cls"]} or its bases in this file'
        if external:
            why += ' (a base from another module is not followed: name the class that defines it)'
        return TestInfo(False, 'missing', detail=why)

    def test_methods(self, path: str) -> dict[str, TestInfo] | None:
        """Every test method of a file as `Class::method` -> info, or None when the file does not parse. A class counts
        when its chain reaches a base that is not defined in the file (TestCase or a shared base of another module); a
        method is listed under the class that defines it, and again under each subclass of the same file."""
        text = self.tree.read(path)
        key = hashlib.sha1(text.encode('utf-8', 'surrogatepass')).hexdigest() if text is not None else None
        if key in _METHODS_OF_TEXT:
            return dict(_METHODS_OF_TEXT[key])
        found = self._test_methods(path)
        if key is not None and found is not None:
            _METHODS_OF_TEXT[key] = found
        return dict(found) if found is not None else None

    def _test_methods(self, path: str) -> dict[str, TestInfo] | None:
        mod = self.module(path, shared=False)
        if mod is None:
            return None
        classes = {n.name: n for n in mod.body if isinstance(n, ast.ClassDef)}
        out = {}
        for name, cls in classes.items():
            chain = _class_chain(cls, classes)
            if not any(not (isinstance(b, ast.Name) and (b.id in classes or b.id == 'object'))
                       for c in chain for b in c.bases):
                continue   # a class that never reaches a test case base does not run by itself
            for owner in chain:
                for fn in owner.body:
                    if (isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and fn.name.startswith('test')
                            and f'{name}::{fn.name}' not in out):
                        out[f'{name}::{fn.name}'] = _method_info(chain, fn)
        return out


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


def requirement_findings(name, old, current):
    if current is None:
        return []  # removed behaviours already require approval
    removed = set(old.get('paths', ())) - set(current['paths'])
    found = [Finding('RED', name, '', f'lost test trigger {pattern}') for pattern in sorted(removed)]
    for bid, before in old['behaviors'].items():
        after = current['behaviors'].get(bid)
        if after is not None:
            found.extend(Finding('RED', name, bid, reason) for reason in proof.drift(before, after))
    return found


def diff_findings(base: Registry, head: Registry, base_index: TestIndex, head_index: TestIndex) -> list[Finding]:
    out = []
    for cname, contract in sorted(base.contracts.items()):
        now = head.contracts.get(cname)
        out += requirement_findings(cname, contract, now)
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


# ------------------------------------------------------------------------------------------------------ suite ratchet

@dataclass
class Suite:
    """Every test method the suite runs at a tree: `path::Class::method` -> info, and the test files that do not parse."""
    tests: dict[str, TestInfo] = field(default_factory=dict)
    broken: set[str] = field(default_factory=set)

    def to_dict(self) -> dict:
        return {'tests': {tid: [i.asserts, i.status] for tid, i in sorted(self.tests.items())},
                'broken': sorted(self.broken)}

    @classmethod
    def from_dict(cls, data) -> 'Suite | None':
        if not isinstance(data, dict) or not isinstance(data.get('tests'), dict):
            return None
        tests = {tid: TestInfo(True, status=str(v[1]), asserts=int(v[0])) for tid, v in data['tests'].items()
                 if isinstance(v, list) and len(v) == 2 and isinstance(v[0], int)}
        return cls(tests, set(data.get('broken') or []))


def suite_files(tree: Tree, roots) -> list[str]:
    """The test files `unittest discover` finds under the roots: `test*.py`, and only inside packages."""
    listing = tree.files(roots)
    packages = {os.path.dirname(p) for p in listing if os.path.basename(p) == '__init__.py'}
    found = []
    for root in roots:
        if not root.endswith('/'):
            if root in listing:
                found.append(root)
            continue
        top = root.rstrip('/')
        for path in listing:
            if not path.startswith(top + '/') or not fnmatch.fnmatchcase(os.path.basename(path), 'test*.py'):
                continue
            folder = os.path.dirname(path)
            while folder in packages and folder != top:
                folder = os.path.dirname(folder)
            if folder == top and top in packages:
                found.append(path)
    return sorted(dict.fromkeys(found))


def suite_inventory(tree: Tree, index: TestIndex | None = None, roots=None) -> Suite:
    """The inventory of the suite at a tree: what the ratchet compares between two of them."""
    roots = roots or SUITE_ROOTS
    index = index or TestIndex(tree)
    files = suite_files(tree, roots)
    tree.prefetch(files)
    suite = Suite()
    for path in files:
        methods = index.test_methods(path)
        if methods is None:
            suite.broken.add(path)
            continue
        for key, info in methods.items():
            suite.tests[f'{path}::{key}'] = info
    return suite


def suite_diff(base: Suite, head: Suite, registered: set[str], since: str = '') -> tuple[list[Finding], int]:
    """(findings, legacy skips) of the suite at the head against the base. A test a registered behaviour names is that
    behaviour's finding, not this one. `since` closes each line when the base is the last install, not a commit."""
    out, legacy = [], 0
    by_name: dict[str, list[str]] = {}
    for tid in head.tests:
        by_name.setdefault(tid.split('::', 1)[1], []).append(tid)
    for path in sorted(head.broken - set(base.broken)):
        n = sum(t.startswith(path + '::') for t in base.tests)
        cannot = f' ({n} tests of the base cannot run)' if n else ''
        out.append(Finding('RED', 'suite', '', f'{path}: does not parse{cannot}{since}', kind='suite-test', test=path))
    for tid, before in sorted(base.tests.items()):
        if tid in registered or tid.split('::', 1)[0] in head.broken:
            continue
        after = head.tests.get(tid)
        if after is None:
            path, name = tid.split('::', 1)
            moved = sorted(c for c in by_name.get(name, []) if c.split('::', 1)[0] != path and c not in base.tests
                           and head.tests[c].asserts * 2 >= before.asserts)
            if not moved:
                out.append(Finding('RED', 'suite', '', f'{tid}: the test is gone{since}', kind='suite-test', test=tid))
                continue
            after = head.tests[moved[0]]
            out.append(Finding('WARN', 'suite', '', f'{tid}: moved to {moved[0].split("::", 1)[0]}'))
        ran = before.status in ('ok', 'may-skip')
        if after.status in ('skipped', 'xfail'):
            if ran:
                out.append(Finding('RED', 'suite', '', f'{tid}: ran before and is now '
                                   f'{"skipped" if after.status == "skipped" else "an expected failure"}{since}',
                                   kind='suite-skip', test=tid))
            else:
                legacy += 1
        elif after.status == 'may-skip' and before.status == 'ok':
            out.append(Finding('WARN', 'suite', '', f'{tid}: can now skip itself'))
        if before.asserts and (after.asserts == 0 or after.asserts * 2 < before.asserts):
            out.append(Finding('RED', 'suite', '', f'{tid}: its assertions went from {before.asserts} to {after.asserts}{since}',
                               kind='suite-assertions', test=tid))
        elif after.asserts < before.asserts:
            out.append(Finding('WARN', 'suite', '', f'{tid}: its assertions went from {before.asserts} to {after.asserts}'))
    return out, legacy


def registered_tests(reg: Registry) -> set[str]:
    return {t for c in reg.contracts.values() for b in c['behaviors'].values() for t in b['tests']}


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


def _waives(w: dict, f: Finding) -> bool:
    if f.kind in SUITE_KINDS:
        return w['what'] == f.kind and w.get('test') == f.test
    return (w.get('contract') == f.contract and w.get('behavior') == f.behavior and w['what'] == f.kind
            and (f.kind == 'behavior' or w.get('test') == f.test))


def apply_waivers(findings: list[Finding], reg: Registry, base: Registry | None, strict: bool) -> list[Finding]:
    """Turn each RED diff finding a valid waiver names into WAIVED (strict: approved by the developer) or UNVERIFIED
    (not strict: the cloud cannot read his approvals). A waiver must also still describe what the base had."""
    approvals = read_approvals() if strict else {}
    out = []
    for f in findings:
        if f.level != 'RED' or not f.kind:
            out.append(f)
            continue
        match = next((w for w in reg.waivers if _waives(w, f)), None)
        if match is None:
            out.append(f)
            continue
        old = base.behavior(f.contract, f.behavior) if base else None
        # Only the order of the tests is free: the registry keeps its own and the record of an install is sorted.
        if f.kind == 'behavior' and old and (match.get('statement') != old['statement']
                                             or sorted(match.get('tests') or [], key=str) != sorted(old['tests'])):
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


def check(head_tree: Tree, base_tree: Tree | None, strict: bool, stats: dict | None = None,
          roots=None) -> list[Finding]:
    """The findings of the head, and of the head against the base. `stats`, when given, receives `suite_tests` (how many
    test methods the head suite holds) and `legacy_skips` (tests skipped at the base too, not this change's fault)."""
    head = load_registry(head_tree)
    head_index = TestIndex(head_tree)
    findings = static_findings(head, head_index)
    head_suite = suite_inventory(head_tree, head_index, roots) if base_tree is not None or stats is not None else None
    legacy = 0
    if base_tree is not None:
        base = load_registry(base_tree)
        findings.extend(Finding("RED", "supervision-efficiency", "SE-IMPORTS", text)
                        for text in import_cycles.regressions(base_tree, head_tree))
        base_index = TestIndex(base_tree)
        suite_found, legacy = suite_diff(suite_inventory(base_tree, base_index, roots), head_suite, registered_tests(base))
        findings += apply_waivers(diff_findings(base, head, base_index, head_index) + suite_found, head, base, strict)
    if stats is not None:
        stats.update(suite_tests=len(head_suite.tests), legacy_skips=legacy)
    return findings


def red(findings: list[Finding]) -> bool:
    return any(f.level == 'RED' for f in findings)


# ------------------------------------------------------------------------------------------------- snapshot (install)

def inventory(tree: Tree, reg: Registry | None = None, index: TestIndex | None = None) -> dict:
    """What a later check needs of this tree: every contract, behaviour, test and assertion count. `reg` and `index`
    are the ones already built for this tree, when the caller has them."""
    reg, index = reg or load_registry(tree), index or TestIndex(tree)
    result = {}
    for name, contract in reg.contracts.items():
        rows = {bid: dict(b, tests={t: index.info(t).asserts for t in b['tests']})
                for bid, b in contract['behaviors'].items()}
        result[name] = {'paths': contract['paths'], 'behaviors': rows}
    return result


def snapshot_findings(snapshot: dict, head_tree: Tree, strict: bool = True, suite: dict | None = None,
                      roots=None, head: Registry | None = None, head_index: TestIndex | None = None) -> list[Finding]:
    """The diff checks against the inventory the last install recorded, instead of a git base. `suite` is the suite part
    of that record; a snapshot from before the ratchet has none, and then only the contracts are compared."""
    head, head_index = head or load_registry(head_tree), head_index or TestIndex(head_tree)
    out = []
    base = Registry()
    for cname, c in sorted(snapshot.items()):
        base.contracts[cname] = {'behaviors': {bid: {'statement': b['statement'], 'tests': list(b['tests'])}
                                               for bid, b in c.get('behaviors', {}).items()}}
        now = head.contracts.get(cname)
        out += requirement_findings(cname, c, now)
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
    recorded = Suite.from_dict(suite)
    if recorded is not None:
        registered = {t for c in snapshot.values() for b in c.get('behaviors', {}).values() for t in b['tests']}
        found, _ = suite_diff(recorded, suite_inventory(head_tree, head_index, roots), registered,
                              ' since the last install')
        out += found
    return apply_waivers(out, head, base, strict)


def install_gate(target: Path, root: Path | None = None, roots=None) -> tuple[list[Finding], dict]:
    """(findings, the inventory to record after a successful install) for installing the tree at `root` (this
    repository) into `target`: the static checks, and the diff against what the last install recorded there. The
    inventory is `{'contracts': …, 'suite': …}`."""
    tree = Tree(root or REPO_ROOT)
    reg, index = load_registry(tree), TestIndex(tree)   # one of each: every step below reads the same tree
    findings = static_findings(reg, index)
    snap_file = Path(target) / SNAPSHOT_REL
    try:
        previous = json.loads(snap_file.read_text(encoding='utf-8'))
    except FileNotFoundError:
        if snap_file.is_symlink():
            findings.append(Finding('RED', '', '', 'broken behaviour snapshot link'))
    except (OSError, ValueError):
        findings.append(Finding('RED', '', '', 'unreadable behaviour snapshot; restore it before installing'))
    else:
        if proof.valid_snapshot(previous):
            findings += snapshot_findings(previous['contracts'], tree, suite=previous.get('suite'), roots=roots,
                                          head=reg, head_index=index)
        else:
            findings.append(Finding('RED', '', '', 'invalid behaviour snapshot; restore it before installing'))
    return findings, {'contracts': inventory(tree, reg, index),
                      'suite': suite_inventory(tree, index, roots=roots).to_dict()}


def snapshot_current(target: Path, inv: dict) -> bool:
    """True when the snapshot at `target` already holds exactly this inventory: an install with nothing to do then has
    nothing to record, and writes nothing."""
    try:
        previous = json.loads((Path(target) / SNAPSHOT_REL).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return False
    wanted = json.loads(json.dumps(inv))
    return (isinstance(previous, dict) and previous.get('contracts') == wanted['contracts']
            and previous.get('suite') == wanted['suite'])


def record_snapshot(target: Path, inv: dict, version: str) -> None:
    path = Path(target) / SNAPSHOT_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps({'toolkit_version': version, 'contracts': inv['contracts'], 'suite': inv['suite']},
                              indent=1, sort_keys=True) + '\n', encoding='utf-8')
    os.replace(tmp, path)


# ---------------------------------------------------------------------------------------------------------- running

def contracts_touched(reg: Registry, files: list[str]) -> list[str]:
    touched = []
    for name, c in sorted(reg.contracts.items()):
        tests = {t.split('::', 1)[0] for b in c['behaviors'].values() for t in b['tests']}
        sources = {b['source'].partition('#')[0] for b in c['behaviors'].values() if 'source' in b}
        if any(any(fnmatch.fnmatchcase(f, g) for g in c['paths']) or f in tests or f in sources or f == c['file']
               for f in files):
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


PARTS_AT_A_TIME = 3   # it also runs on the machine of whoever asks: few, never as many as it has processors
PART_CODE = ('import sys, pathlib; sys.path.append(sys.argv[2]); from scripts.toolkit.behavior_check import run_tests\n'
             'ok = run_tests(sys.argv[3:], pathlib.Path.cwd())\n'
             'pathlib.Path(sys.argv[1]).write_text("passed" if ok else "failed")\n')


def run_in_parts(test_ids: list[str], root: Path = REPO_ROOT) -> bool:
    """`run_tests` with the tests of each file in a process of its own, a few at a time. What a part printed comes out
    whole when it ends, and a part that left before saying how it ended is red whatever its exit code."""
    files: dict[str, list[str]] = {}
    for test_id in test_ids:
        files.setdefault(test_id.split('::')[0], []).append(test_id)
    if len(files) < 2:
        return run_tests(test_ids, root)
    with tempfile.TemporaryDirectory(prefix='behavior-check-') as work:
        def part(item) -> tuple[str, str, str, float]:
            (name, ids), said, started = item[1], Path(work) / str(item[0]), time.monotonic()
            done = subprocess.run([sys.executable, '-c', PART_CODE, str(said), str(REPO_ROOT), *ids], cwd=root,
                                  stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                  errors='replace')
            how = said.read_text() if said.exists() else f'left before its tests ended (exit {done.returncode})'
            return name, 'failed' if how == 'passed' and done.returncode else how, done.stdout, time.monotonic() - started

        bad = []
        with ThreadPoolExecutor(PARTS_AT_A_TIME) as pool:
            longest_first = sorted(files.items(), key=lambda item: -len(item[1]))
            for name, how, text, took in pool.map(part, enumerate(longest_first)):
                print(f'=== {name}: {len(files[name])} contract tests, {took:.0f}s: {how}\n{text}', file=sys.stderr, flush=True)
                if how != 'passed':
                    bad.append(f'{name} ({how})')
    print(f'behavior-check: {len(files) - len(bad)} of {len(files)} files passed their contract tests'
          + (': not ' + ', '.join(bad) if bad else ''))
    return not bad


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


def waive_suite(args, root: Path, since: str) -> tuple[bool, str]:
    """One entry per suite test (or per test file that does not parse), each naming an id the base has."""
    base = suite_inventory(Tree(root, since))
    what = 'suite-skip' if args.skip else 'suite-assertions' if args.assertions else 'suite-test'
    unknown = [t for t in args.suite_test if t not in base.tests and t not in base.broken
               and not (what == 'suite-test' and any(k.startswith(t + '::') for k in base.tests))]
    if unknown:
        return False, f'not a test of the suite at {args.base}: {", ".join(unknown)}'
    path = root / REGISTRY_REL / WAIVERS_NAME
    try:
        data = yaml.safe_load(path.read_text(encoding='utf-8')) or {}
    except OSError:
        data = {}
    known = {w.get('id') for w in data.get('waivers') or [] if isinstance(w, dict)}
    written = []
    for tid in dict.fromkeys(args.suite_test):
        wid = f'SUITE-{what[6:].upper()}-{hashlib.sha1(tid.encode("utf-8")).hexdigest()[:8]}-{time.strftime("%Y%m%d")}'
        if wid not in known:
            data.setdefault('waivers', []).append({'id': wid, 'what': what, 'test': tid, 'reason': args.reason,
                                                   'order': args.order})
            written.append(wid)
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=120), encoding='utf-8')
    return True, (f'{", ".join(written) or "nothing new"}: written; each counts only once he approves it '
                  '(`approve <id> --note ...`)')


def waive(args, root: Path) -> tuple[bool, str]:
    """Append a waiver entry with the statement and tests copied from the base, ready for his approval."""
    since = merge_base(root, args.base)
    if since is None:
        return False, f'base {args.base} not found here (fetch it first)'
    if args.suite_test:
        return waive_suite(args, root, since)
    if not args.contract or not args.behavior:
        return False, 'name --contract and --behavior, or --suite-test'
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

def tests_ran(test_ids: list[str], record: Path) -> bool:
    """The same verdict as `run_tests`, without running them again: `record` says how each test of the suite ended in a run
    of this same code (`scripts/cloud/suite_shards.py run --record`). One that is not there did not run: it is red."""
    try:
        ended = json.loads(record.read_text(encoding='utf-8'))['tests']
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f'behavior-check: {record} is not a record of a run: {exc}', file=sys.stderr)
        return False
    bad = [(t, ended.get(unittest_name(t), 'not run')) for t in test_ids]
    bad = [(t, how) for t, how in bad if how != 'passed']
    for test_id, how in bad:
        print(f'FAIL: {test_id}: {how} (a contract test must run and pass)')
    print(f'behavior-check: {len(test_ids) - len(bad)} of {len(test_ids)} contract tests passed in the recorded run')
    if bad:
        print(f'FAILED (failures={len(bad)})')
    return not bad


def main(argv=None, root: Path | None = None, presence=None) -> int:
    ap = argparse.ArgumentParser(prog='behavior_check', description=__doc__.split('\n\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('check')
    p.add_argument('--base', help='compare with the merge-base of this ref and HEAD (e.g. origin/main)')
    p.add_argument('--cloud', action='store_true', help='report waivers it cannot verify instead of failing')
    p = sub.add_parser('run')
    p.add_argument('--base')
    p.add_argument('--all', action='store_true')
    p.add_argument('--ran', metavar='FILE', help='take how the tests ended from the record of a run instead of running them')
    p.add_argument('contracts', nargs='*')
    p = sub.add_parser('list')
    p.add_argument('contracts', nargs='*')
    p = sub.add_parser('waive')
    p.add_argument('--contract')
    p.add_argument('--behavior')
    p.add_argument('--test')
    p.add_argument('--suite-test', action='append', help='a test of the suite, path::Class::method (repeat it)')
    p.add_argument('--assertions', action='store_true')
    p.add_argument('--skip', action='store_true', help='with --suite-test: waive its being skipped')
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
            why = refresh_base(root, args.base) if args.cloud else ''
            if why:
                print(f'behavior-check: base {args.base} could not be refreshed, and a stale one would hide what the '
                      f'change removed: {why}', file=sys.stderr)
                return 2
            since = merge_base(root, args.base)
            if since is None:
                print(f'behavior-check: base {args.base} not found here (fetch it first)', file=sys.stderr)
                return 2
            base_tree = Tree(root, since)
        stats: dict = {}
        findings = check(Tree(root), base_tree, strict=not args.cloud, stats=stats)
        for f in findings:
            print(f.render())
        reg = load_registry(Tree(root))
        n = sum(len(c['behaviors']) for c in reg.contracts.values())
        verdict = 'RED' if red(findings) else 'GREEN'
        legacy = f' legacy_skips={stats["legacy_skips"]}' if stats['legacy_skips'] else ''
        print(f'behavior-check: {verdict} contracts={len(reg.contracts)} behaviors={n} suite_tests={stats["suite_tests"]}'
              f'{legacy} findings={sum(f.level == "RED" for f in findings)}' + (f' base={args.base} base_sha={since[:12]}' if args.base else ''))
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
        return 0 if (tests_ran(tests, Path(args.ran)) if args.ran else run_in_parts(tests, root)) else 1
    if args.cmd == 'waive':
        if args.skip and not args.suite_test:
            print('--skip goes with --suite-test')
            return 1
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
