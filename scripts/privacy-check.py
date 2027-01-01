#!/usr/bin/env python3
"""Fail when publishable content of this repository carries personal data.

Two layers of patterns:

* generic shapes (public IPv4, emails, UUIDs, home paths, dated orders, secrets),
  read from scripts/privacy-patterns.yaml and run everywhere, CI included;
* a private denylist (real names of people, clients, projects, hosts...), read from the
  local override and never committed: $CLAUDE_TOOLKIT_OVERRIDE/privacy-denylist.txt,
  else ~/.config/claude-toolkit/privacy-denylist.txt. Every guillemet quote of five
  words or more found in the override's text files (files/, append/, archive/) is
  denied too, so a literal quote kept in a private rule cannot leak into the public
  version of that rule. Quotes already present in the published baseline
  (--quotes-baseline, default origin/main and origin/develop) are generic phrases and are ignored.

Scopes: the working tree (tracked + untracked, not ignored) by default; --staged for
the index; --message FILE for a commit message; --range A..B for the messages and
added lines of commits about to be pushed.

Private findings never print the denied term, only the denylist entry number, so the
output is safe to paste into a log.

Exit codes: 0 clean, 1 findings, 2 usage or setup error (e.g. --require-private with
no denylist).

Usage:
  python3 scripts/privacy-check.py [--root DIR] [--staged | --message FILE | --range A..B]
                                   [--denylist FILE] [--override DIR] [--require-private]
"""
from __future__ import annotations

import argparse
import fnmatch
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import yaml

try:
    from re import _constants as sre, _parser as sre_parser
except ImportError:  # Python < 3.11
    import sre_constants as sre
    import sre_parse as sre_parser

PATTERNS_FILE = 'scripts/privacy-patterns.yaml'
ALLOW_FILE = 'scripts/privacy-allow.yaml'
MAX_BYTES = 2 * 1024 * 1024
QUOTE_RE = re.compile(r'«([^«»\n]{12,400})»')
QUOTE_MIN_WORDS = 5
TEXT_SUFFIXES = {'', '.md', '.mdc', '.txt', '.yaml', '.yml', '.json', '.py', '.sh', '.html', '.toml'}
# The only non-ASCII characters that re.IGNORECASE matches with an ASCII letter.
ASCII_FOLDS = (('\u0130', 'i'), ('\u0131', 'i'), ('\u017f', 's'), ('\u212a', 'k'))


@dataclass(frozen=True)
class Finding:
    where: str
    line: int
    rule: str
    detail: str

    def render(self) -> str:
        loc = f'{self.where}:{self.line}' if self.line else self.where
        return f'ERROR {loc} [{self.rule}] {self.detail}'


@dataclass(frozen=True)
class Pattern:
    id: str
    regex: re.Pattern
    allow: tuple
    synthetic_ok: bool


def load_patterns(root: Path) -> list[Pattern]:
    data = yaml.safe_load((root / PATTERNS_FILE).read_text(encoding='utf-8')) or {}
    out = []
    for p in data.get('patterns', []):
        flags = 0 if p.get('case_sensitive') else re.IGNORECASE
        out.append(Pattern(
            id=p['id'],
            regex=re.compile(p['regex'], flags),
            allow=tuple(re.compile(a, re.IGNORECASE) for a in p.get('allow', [])),
            synthetic_ok=bool(p.get('synthetic_ok')),
        ))
    return out


def load_allowlist(root: Path) -> list[dict]:
    path = root / ALLOW_FILE
    if not path.is_file():
        return []
    data = yaml.safe_load(path.read_text(encoding='utf-8')) or {}
    entries = data.get('allow', []) or []
    for e in entries:
        if not e.get('reason'):
            raise SystemExit(f'privacy-check: {ALLOW_FILE}: entry {e!r} has no reason')
    return entries


def override_dir(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit).expanduser()
    env = os.environ.get('CLAUDE_TOOLKIT_OVERRIDE')
    if env:
        return Path(env).expanduser()
    return Path('~/.config/claude-toolkit').expanduser()


def is_text(data: bytes) -> bool:
    return b'\0' not in data[:8192]


def normalize(text: str) -> str:
    return ' '.join(text.split()).lower()  # str.split() cuts on exactly what \s matches


def fold(text: str) -> str:
    """Lower-cased text in which `in` finds every ASCII string that re.IGNORECASE would.

    No character turns into or out of a line break, so its lines pair up with those of `text`.
    """
    if not text.isascii():
        for char, ascii_char in ASCII_FOLDS:
            text = text.replace(char, ascii_char)
    return text.lower()


def required_literals(nodes) -> set[str] | None:
    """Lower-case ASCII strings of which every match contains at least one, or None if unknown.

    Only what must be consumed counts: literals, groups, repeats of one or more and
    alternations whose every branch has one. Anything else is skipped, which can only
    widen the search.
    """
    choices: list[set[str]] = []
    run = ''
    for op, arg in [*nodes, (None, None)]:
        if op is sre.LITERAL and arg < 128:
            run += chr(arg).lower()
            continue
        if run:
            choices.append({run})
            run = ''
        found = None
        if op is sre.SUBPATTERN:
            found = required_literals(arg[3])
        elif op in (sre.MAX_REPEAT, sre.MIN_REPEAT) and arg[0] >= 1:
            found = required_literals(arg[2])
        elif op is sre.BRANCH:
            branches = [required_literals(branch) for branch in arg[1]]
            if all(branches):
                found = set().union(*branches)
        if found:
            choices.append(found)
    return max(choices, key=lambda c: min(map(len, c)), default=None)


def literals_of(regex: re.Pattern) -> tuple[str, ...] | None:
    found = required_literals(sre_parser.parse(regex.pattern, regex.flags))
    return tuple(sorted(found)) if found else None


def quote_key(quote: str) -> str | None:
    """A word that a text must hold to hold the quote: the inner words of a match are whole words."""
    return max(quote.split(' ')[1:-1], key=len, default=None)


def quotes_in(keyed: list[tuple[str, str | None]], flat: str) -> list[str]:
    """The quotes that occur in a normalized text."""
    words = set(flat.split(' '))
    return [q for q, key in keyed if (key is None or key in words) and q in flat]


def load_private(denylist: Path | None, override: Path) -> tuple[list[tuple[int, re.Pattern]], list[str]]:
    """Return (numbered denylist regexes, normalized private quotes)."""
    terms: list[tuple[int, re.Pattern]] = []
    if denylist and denylist.is_file():
        for n, raw in enumerate(denylist.read_text(encoding='utf-8').splitlines(), 1):
            line = raw.strip()
            if not line or line.startswith('#'):
                continue
            if line.startswith('re:'):
                terms.append((n, re.compile(line[3:], re.IGNORECASE)))
            else:
                terms.append((n, re.compile(r'(?<![A-Za-z0-9])' + re.escape(line) + r'(?![A-Za-z0-9])', re.IGNORECASE)))
    quotes: set[str] = set()
    for path in (p for sub in ('files', 'append', 'archive') if (override / sub).is_dir()
                 for p in (override / sub).rglob('*')):
        if True:
            if not path.is_file() or path.suffix not in TEXT_SUFFIXES:
                continue
            try:
                data = path.read_bytes()
            except OSError:
                continue
            if len(data) > MAX_BYTES or not is_text(data):
                continue
            for m in QUOTE_RE.finditer(data.decode('utf-8', 'replace')):
                q = normalize(m.group(1))
                if len(q.split()) >= QUOTE_MIN_WORDS:
                    quotes.add(q)
    return terms, sorted(quotes)


def published_blobs(root: Path, rev: str) -> set[bytes]:
    """The text files at REV (the already-published baseline); empty if REV is unknown."""
    try:
        names = git(root, 'ls-tree', '-r', '-z', '--name-only', rev).split('\0')
    except subprocess.CalledProcessError:
        return set()
    found = set()
    specs = [f'{rev}:{name}' for name in names if name]
    for spec, blob in zip(specs, read_blobs(root, specs)):
        if blob is None:
            blob = subprocess.run(['git', '-C', str(root), 'show', spec], capture_output=True).stdout
        if len(blob) <= MAX_BYTES and is_text(blob):
            found.add(blob)
    return found


def allowed(entries: list[dict], where: str, rule: str, text: str) -> bool:
    for e in entries:
        if not fnmatch.fnmatch(where, e.get('path', '*')):
            continue
        if e.get('pattern', '*') not in ('*', rule):
            continue
        if e.get('match') and not re.search(e['match'], text, re.IGNORECASE):
            continue
        return True
    return False


def synthetic_uuid(value: str) -> bool:
    return len(set(value.replace('-', '').lower())) <= 4


class Checker:
    def __init__(self, patterns, allow_entries, terms, quotes):
        self.allow_entries = allow_entries
        self.quotes = quotes
        # In report order: the generic patterns, then the private terms (number, None, term).
        self.rules = [(literals_of(p.regex), p, None) for p in patterns]
        self.rules += [(literals_of(term), n, term) for n, term in terms]
        self.keyed_quotes = [(q, quote_key(q)) for q in quotes]
        self.findings: list[Finding] = []

    def check_path(self, where: str, path_text: str) -> None:
        """Check a file name (or a symlink target): names can leak as much as content."""
        before = len(self.findings)
        self.check_text(where, path_text, [0])
        for i in range(before, len(self.findings)):
            f = self.findings[i]
            self.findings[i] = Finding(f.where, 0, f.rule, f.detail + ' (in the path)')

    def check_text(self, where: str, text: str, line_offsets: list[int] | None = None) -> None:
        lines = text.splitlines()
        for i, rules in sorted(self.candidates(text).items()):
            line = lines[i]
            lineno = line_offsets[i] if line_offsets else i + 1
            for _, p, term in rules:
                if term is not None:  # the private layer is never allowlisted
                    if term.search(line):
                        self.findings.append(Finding(where, lineno, 'private', f'matches private denylist entry #{p}'))
                    continue
                for m in p.regex.finditer(line):
                    value = m.group(0)
                    if any(a.search(value) for a in p.allow):
                        continue
                    if p.synthetic_ok and synthetic_uuid(value):
                        continue
                    if allowed(self.allow_entries, where, p.id, value):
                        continue
                    self.findings.append(Finding(where, lineno, p.id, f'matches {value!r}'))
        if self.quotes:
            for q in quotes_in(self.keyed_quotes, normalize(text)):
                self.findings.append(Finding(where, 0, 'private-quote',
                                             f'contains a quote kept in the private override ({len(q.split())} words)'))

    def candidates(self, text: str) -> dict[int, list[tuple]]:
        """Line index -> the rules that can match it, in report order.

        A rule only skips a line that lacks a string every match of it contains; the regex
        itself always runs on the single line.
        """
        folded = fold(text)
        folded_lines = None
        holding: dict[str, list[int]] = {}  # literal -> lines that contain it
        out: dict[int, list[tuple]] = {}
        for rule in self.rules:
            literals = rule[0]
            if literals:
                present = [literal for literal in literals if literal in folded]
                if not present:
                    continue
            if folded_lines is None:
                folded_lines = folded.splitlines()
            if not literals:
                numbers = range(len(folded_lines))
            else:
                for literal in present:
                    if literal not in holding:
                        holding[literal] = [i for i, line in enumerate(folded_lines) if literal in line]
                numbers = holding[present[0]] if len(present) == 1 else set().union(*(holding[x] for x in present))
            for i in numbers:
                out.setdefault(i, []).append(rule)
        return out


def git(root: Path, *args: str) -> str:
    return subprocess.run(['git', '-C', str(root), *args], check=True, capture_output=True, text=True).stdout


def read_blobs(root: Path, specs: list[str]) -> list[bytes | None]:
    """The bytes of many blobs from one `git cat-file --batch`; None where only `git show` can answer."""
    asked = [spec for spec in specs if '\n' not in spec]
    out = subprocess.run(['git', '-C', str(root), 'cat-file', '--batch'], capture_output=True,
                         input=b''.join(os.fsencode(spec) + b'\n' for spec in asked)).stdout
    found, pos = {}, 0
    for spec in asked:
        end = out.find(b'\n', pos)
        if end < 0:
            break
        header, pos = out[pos:end], end + 1
        if header.endswith((b' missing', b' ambiguous')):
            continue
        fields = header.split()
        if len(fields) != 3:
            break  # an answer this does not know: `git show` takes over
        _, kind, size = fields
        if kind == b'blob' and pos + int(size) < len(out):
            found[spec] = out[pos:pos + int(size)]
        pos += int(size) + 1
    return [found.get(spec) for spec in specs]


def scan_tree(root: Path, checker: Checker, staged: bool) -> None:
    if staged:
        names = git(root, 'diff', '--cached', '--name-only', '--diff-filter=ACMR', '-z').split('\0')
    else:
        names = git(root, 'ls-files', '-co', '--exclude-standard', '-z').split('\0')
    names = [name for name in names if name]
    blobs = read_blobs(root, [f':{name}' for name in names]) if staged else [None] * len(names)
    for name, data in zip(names, blobs):
        checker.check_path(name, name)
        if staged:
            if data is None:
                try:
                    data = subprocess.run(['git', '-C', str(root), 'show', f':{name}'], check=True,
                                          capture_output=True).stdout
                except subprocess.CalledProcessError:
                    continue
        else:
            path = root / name
            if path.is_symlink():
                checker.check_path(name, os.readlink(path))
                continue
            if not path.is_file():
                continue
            data = path.read_bytes()
        if len(data) > MAX_BYTES or not is_text(data):
            continue
        checker.check_text(name, data.decode('utf-8', 'replace'))


def scan_range(root: Path, checker: Checker, rev_range: str) -> None:
    for sha in filter(None, git(root, 'rev-list', rev_range).split()):
        checker.check_text(f'commit {sha[:12]} message', git(root, 'log', '-1', '--format=%B', sha))
        diff = git(root, 'show', '--format=', '--unified=0', '--no-color', sha)
        for name in filter(None, git(root, 'show', '--format=', '--name-only', sha).splitlines()):
            checker.check_path(f'commit {sha[:12]} {name}', name)
        for path, added, offsets in added_lines(diff):
            checker.check_text(f'commit {sha[:12]} {path}', '\n'.join(added), offsets)


def added_lines(diff: str):
    """Yield (path, added lines, their line numbers in the new file) per file of a diff."""
    path, added, offsets, next_line = None, [], [], 0
    for raw in diff.splitlines():
        if raw.startswith('+++ '):
            if path and added:
                yield path, added, offsets
            path = raw[6:] if raw.startswith('+++ b/') else None
            added, offsets = [], []
        elif raw.startswith('@@'):
            m = re.search(r'\+(\d+)', raw)
            next_line = int(m.group(1)) if m else 0
        elif raw.startswith('+') and path:
            added.append(raw[1:])
            offsets.append(next_line)
            next_line += 1
    if path and added:
        yield path, added, offsets


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--root', default=None)
    scope = ap.add_mutually_exclusive_group()
    scope.add_argument('--staged', action='store_true')
    scope.add_argument('--message', metavar='FILE')
    scope.add_argument('--range', metavar='A..B')
    ap.add_argument('--denylist', metavar='FILE')
    ap.add_argument('--override', metavar='DIR')
    ap.add_argument('--quotes-baseline', default='origin/main,origin/develop', metavar='REV[,REV]',
                    help='ignore private quotes already present in these published revisions ("" to disable)')
    ap.add_argument('--require-private', action='store_true',
                    help='exit 2 when no private denylist is available (local use before a commit)')
    args = ap.parse_args(argv)

    root = Path(args.root or Path(__file__).resolve().parent.parent).resolve()
    override = override_dir(args.override)
    denylist = Path(args.denylist).expanduser() if args.denylist else override / 'privacy-denylist.txt'
    if args.require_private and not denylist.is_file():
        print(f'privacy-check: no private denylist at {denylist}', file=sys.stderr)
        return 2
    terms, quotes = load_private(denylist, override)
    if quotes and args.quotes_baseline:
        blobs = set().union(*(published_blobs(root, rev) for rev in args.quotes_baseline.split(',') if rev))
        keyed = [(q, quote_key(q)) for q in quotes]
        published = set()
        for blob in blobs:
            published.update(quotes_in(keyed, normalize(blob.decode('utf-8', 'replace'))))
        quotes = [q for q in quotes if q not in published]
    checker = Checker(load_patterns(root), load_allowlist(root), terms, quotes)

    if args.message:
        checker.check_text('commit message', Path(args.message).read_text(encoding='utf-8'))
    elif args.range:
        scan_range(root, checker, args.range)
    else:
        scan_tree(root, checker, args.staged)

    for f in checker.findings:
        print(f.render())
    layer = f'private denylist: {len(terms)} terms, {len(quotes)} quotes' if terms or quotes else 'generic patterns only'
    print(f'privacy-check: {len(checker.findings)} finding(s) ({layer})')
    return 1 if checker.findings else 0


if __name__ == '__main__':
    sys.exit(main())
