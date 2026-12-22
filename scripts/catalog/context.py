"""Measure installed Claude text offline. The unit is a Unicode character, not a billed token."""
from __future__ import annotations

import argparse
from pathlib import Path

import yaml

from scripts.toolkit import modules
from .discovery import FRONTMATTER_RE


def measure(files: dict[str, Path]) -> dict[str, int]:
    counts = dict(always=0, skill_descriptions=0, command_descriptions=0,
                  commands=0, skill_entries=0, references=0)
    for dest, path in files.items():
        if not dest.endswith('.md'):
            continue
        if dest == 'CLAUDE.md' or dest.startswith('rules/'):
            counts['always'] += len(path.read_text(encoding='utf-8'))
            continue
        if not dest.startswith(('skills/', 'commands/')):
            continue
        text = path.read_text(encoding='utf-8')
        command = dest.startswith('commands/')
        if not command and not dest.endswith('/SKILL.md'):
            counts['references'] += len(text)
            continue
        counts['commands' if command else 'skill_entries'] += len(text)
        match = FRONTMATTER_RE.match(text)
        if not match:
            raise ValueError(f'missing frontmatter in {dest}')
        meta = yaml.safe_load(match[1])
        if meta.get('disable-model-invocation') is not True:
            counts['command_descriptions' if command else 'skill_descriptions'] += len(meta['description'])
    return counts


def installed(names: list[str]) -> dict[str, Path]:
    return {f.dest: f.src for module in modules.load_many(names) for f in module.files}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--all', action='store_true', help='include optional modules')
    parser.add_argument('--files', nargs='+', help='measure one route using installed paths, each once')
    args = parser.parse_args()
    files = installed(modules.available() if args.all else modules.DEFAULT_MODULES)
    if args.files:
        missing = set(args.files) - files.keys()
        if missing:
            parser.error('not installed: ' + ', '.join(sorted(missing)))
        counts = {name: len(files[name].read_text(encoding='utf-8')) for name in args.files}
        counts['total'] = sum(counts.values())
    else:
        counts = measure(files)
    for key, count in counts.items():
        print(f'{key:<40} {count:>8} chars')


if __name__ == '__main__':
    main()
