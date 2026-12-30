#!/usr/bin/env python3
"""Validate the OpenSpec toolkit catalog (.claude/ and .cursor/ trees).

Checks command and skill parity between the two trees, frontmatter validity and
keys, skill names, README coverage, the declared exceptions in
scripts/catalog-exceptions.yaml and the routing contract for model-invocable
skill descriptions, and the `catalog-agnostic` rule (no project-owned stack, path, port or
command in the catalog, patterns in scripts/agnostic-patterns.yaml) and the `inline-code` rule (no `code` span left
open in a line of the catalog) and the `scheduled-task-approval` rule (no scheduled task of global/ tells the model to
call a tool that asks the developer for approval, list in scripts/approval-tools.yaml) and the `structure` rule (the
supervision code may only get simpler than scripts/structure-baseline.json). Prints one line per finding
plus a summary line, and exits 1
when there is at least one ERROR (warnings never change the exit code).

Usage: python3 scripts/validate-toolkit.py [--root DIR]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Public names also used by callers loading this script by path.
from scripts.catalog.content import AGNOSTIC_FILE
from scripts.catalog.discovery import EXCEPTIONS_FILE
from scripts.catalog.model import TREES
from scripts.catalog.parity import mentions
from scripts.catalog.routing import description_similarities
from scripts.catalog.scheduled import APPROVAL_FILE, FORBIDDEN_BLOCK_MARKER
from scripts.catalog.validation import Validator, validate


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Validate the OpenSpec toolkit catalog.')
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parent.parent,
                        help='repository root (default: the parent of this script\'s folder)')
    args = parser.parse_args(argv)
    findings = validate(args.root)
    for finding in findings:
        print(finding.line())
    errors = sum(1 for f in findings if f.severity == 'ERROR')
    warnings = len(findings) - errors
    print(f'validate-toolkit: {errors} error(s), {warnings} warning(s)')
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main())
