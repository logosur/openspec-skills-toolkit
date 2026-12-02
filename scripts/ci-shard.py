#!/usr/bin/env python3
"""Split the toolkit's unittest suite into balanced, deterministic shards for CI.

The suite is discovered exactly as the single-job workflow did (`-s scripts/toolkit/tests -t .`, run from the
repository root). Tests are grouped by test class, because a class shares its fixtures (setUpClass, temp trees),
and the classes are spread over N shards with a greedy longest-first pass over their weights.

  python3 scripts/ci-shard.py plan N                      print how the classes fall into the N shards
  python3 scripts/ci-shard.py verify N                    every discovered test is in exactly one shard (exit 1 if not)
  python3 scripts/ci-shard.py run N I [--report FILE]     run shard I of N (1-based); FILE gets the ids that ran
  python3 scripts/ci-shard.py check-reports DIR [--shards N] [--weights-out FILE]
                                                          the reports of all shards together are exactly the suite;
                                                          FILE gets the per-class seconds of that run

The balance comes from scripts/ci-shard-weights.json (seconds per class), when that file exists; without it every
test weighs the same and the split is by test count. The weights only decide who runs what: a class missing from the
file, or a stale file, makes the split less even but can never lose or duplicate a test, because the partition is
built over the classes that discovery finds, not over the file. To refresh the file, take the `ci-shard-weights`
artifact of a green CI run (written by the `validate` job) or run `python3 scripts/ci-shard.py measure FILE` (the
whole suite once on one machine; heavy).
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
import unittest
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
START_DIR = 'scripts/toolkit/tests'
WEIGHTS_FILE = HERE / 'ci-shard-weights.json'
FALLBACK_SECONDS_PER_TEST = 0.5  # used only when the weights file has no class to learn a rate from


def flatten(suite: unittest.TestSuite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item


def discover() -> list[unittest.TestCase]:
    """The same discovery as `python -m unittest discover -s scripts/toolkit/tests -t .` from the repo root."""
    # `python -m unittest` puts the repository root first on sys.path; running this file puts scripts/ there instead,
    # so `import toolkit` could resolve to a second copy of the package. Make both entry points look the same.
    sys.path[:] = [p for p in sys.path if Path(p or '.').resolve() != HERE]
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    suite = unittest.TestLoader().discover(str(ROOT / START_DIR), top_level_dir=str(ROOT))
    return list(flatten(suite))


def class_of(test_id: str) -> str:
    return test_id.rsplit('.', 1)[0]


def load_weights(path: Path = WEIGHTS_FILE) -> dict[str, dict]:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding='utf-8'))


def class_weights(groups: dict[str, list[str]], weights: dict[str, dict]) -> dict[str, float]:
    """Seconds per discovered class: measured when known, otherwise tests x the median measured rate."""
    rates = [w['seconds'] / w['tests'] for w in weights.values() if w.get('tests')]
    rate = statistics.median(rates) if rates else FALLBACK_SECONDS_PER_TEST
    out = {}
    for cls, ids in groups.items():
        known = weights.get(cls)
        out[cls] = float(known['seconds']) if known else rate * len(ids)
    return out


def partition(ids: list[str], n: int, weights: dict[str, dict] | None = None) -> list[list[str]]:
    """Split test ids into n shards: classes stay whole, heaviest first onto the lightest shard (ties: lowest index)."""
    if n < 1:
        raise ValueError('the shard count must be at least 1')
    groups: dict[str, list[str]] = defaultdict(list)
    for test_id in ids:
        groups[class_of(test_id)].append(test_id)
    weight = class_weights(groups, weights or {})
    shards: list[list[str]] = [[] for _ in range(n)]
    load = [0.0] * n
    for cls in sorted(groups, key=lambda c: (-weight[c], c)):
        target = min(range(n), key=lambda i: (load[i], i))
        shards[target].extend(sorted(groups[cls]))
        load[target] += weight[cls]
    return shards


def exact_cover(full: list[str], shards: list[list[str]]) -> list[str]:
    """Problems with the claim «the shards together are exactly `full`»; an empty list means it holds."""
    problems = []
    seen: dict[str, int] = {}
    for index, shard in enumerate(shards, 1):
        for test_id in shard:
            if test_id in seen:
                problems.append(f'duplicated: {test_id} (shards {seen[test_id]} and {index})')
            seen[test_id] = index
    for test_id in sorted(set(full) - set(seen)):
        problems.append(f'lost: {test_id}')
    for test_id in sorted(set(seen) - set(full)):
        problems.append(f'unexpected: {test_id}')
    if len(full) != len(set(full)):
        problems.append('the discovered suite itself repeats a test id')
    return problems


def shard_loads(shards: list[list[str]], weights: dict[str, dict]) -> list[float]:
    groups: dict[str, list[str]] = defaultdict(list)
    for shard in shards:
        for test_id in shard:
            groups[class_of(test_id)].append(test_id)
    weight = class_weights(groups, weights)
    return [sum(weight[c] for c in {class_of(t) for t in shard}) for shard in shards]


class RecordingResult(unittest.TextTestResult):
    """Remembers every test that started, and how long each class took (used by `run` and `measure`)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.started: list[str] = []
        self.seconds: dict[str, float] = defaultdict(float)
        self.counts: dict[str, int] = defaultdict(int)
        self._t0 = 0.0

    def startTest(self, test):
        self.started.append(test.id())
        self._t0 = time.perf_counter()
        super().startTest(test)

    def stopTest(self, test):
        cls = class_of(test.id())
        self.seconds[cls] += time.perf_counter() - self._t0
        self.counts[cls] += 1
        super().stopTest(test)


def run_tests(tests: list[unittest.TestCase]) -> RecordingResult:
    suite = unittest.TestSuite(tests)
    runner = unittest.TextTestRunner(resultclass=RecordingResult, verbosity=1)
    return runner.run(suite)


def cmd_plan(args) -> int:
    tests = discover()
    ids = [t.id() for t in tests]
    weights = load_weights()
    shards = partition(ids, args.n, weights)
    loads = shard_loads(shards, weights)
    for index, (shard, load) in enumerate(zip(shards, loads), 1):
        classes = sorted({class_of(t) for t in shard})
        print(f'shard {index}/{args.n}: {len(shard)} tests, {len(classes)} classes, ~{load:.0f}s')
        if args.verbose:
            for cls in classes:
                print(f'    {cls}')
    return 0


def cmd_verify(args) -> int:
    ids = [t.id() for t in discover()]
    problems = exact_cover(ids, partition(ids, args.n, load_weights()))
    for line in problems:
        print(line, file=sys.stderr)
    if problems:
        return 1
    print(f'ok: {len(ids)} tests, each in exactly one of {args.n} shards')
    return 0


def cmd_run(args) -> int:
    if not 1 <= args.index <= args.n:
        print(f'shard index must be 1..{args.n}', file=sys.stderr)
        return 2
    tests = discover()
    ids = [t.id() for t in tests]
    shards = partition(ids, args.n, load_weights())
    problems = exact_cover(ids, shards)  # cheap: refuse to run on a split that does not cover the suite
    if problems:
        print('\n'.join(problems), file=sys.stderr)
        return 1
    mine = set(shards[args.index - 1])
    selected = [t for t in tests if t.id() in mine]
    print(f'shard {args.index}/{args.n}: {len(selected)} of {len(ids)} tests', flush=True)
    result = run_tests(selected)
    if args.report:
        report = {
            'shard': args.index,
            'of': args.n,
            'ran': sorted(result.started),
            # measured on this runner, so a later run can rebalance (see `merge-weights`)
            'classes': {c: {'seconds': round(result.seconds[c], 2), 'tests': result.counts[c]} for c in result.seconds},
        }
        Path(args.report).write_text(json.dumps(report, indent=1), encoding='utf-8')
    if len(result.started) != len(selected):
        print(f'ran {len(result.started)} tests, expected {len(selected)}', file=sys.stderr)
        return 1
    return 0 if result.wasSuccessful() else 1


def cmd_check_reports(args) -> int:
    ids = [t.id() for t in discover()]
    reports = sorted(Path(args.directory).glob('**/*.json'))
    if not reports:
        print(f'no shard reports under {args.directory}', file=sys.stderr)
        return 1
    loaded = [(path, json.loads(path.read_text(encoding='utf-8'))) for path in reports]
    n = args.shards if args.shards else loaded[0][1].get('of')
    shards: list[list[str]] = []
    present: list[int] = []
    for path, data in loaded:
        if data.get('of') != n:
            print(f'{path}: written for {data.get("of")} shards, expected {n}', file=sys.stderr)
            return 1
        present.append(data['shard'])
        shards.append(data['ran'])
    missing = sorted(set(range(1, n + 1)) - set(present))
    if missing:
        print(f'missing reports for shards: {missing}', file=sys.stderr)
        return 1
    if len(present) != len(set(present)):
        print(f'the same shard reported twice: {sorted(present)}', file=sys.stderr)
        return 1
    problems = exact_cover(ids, shards)
    for line in problems:
        print(line, file=sys.stderr)
    if problems:
        return 1
    print(f'ok: the {n} shards ran {sum(len(s) for s in shards)} tests, exactly the {len(ids)} discovered')
    merged: dict[str, dict] = {}
    for _, data in sorted(loaded, key=lambda item: item[1]['shard']):
        classes = data.get('classes', {})
        print(f'  shard {data["shard"]}: {len(data["ran"])} tests, {sum(c["seconds"] for c in classes.values()):.0f}s of test time')
        merged.update(classes)
    if args.weights_out and merged:
        Path(args.weights_out).write_text(json.dumps(merged, indent=1, sort_keys=True) + '\n', encoding='utf-8')
        print(f'per-class seconds written to {args.weights_out}')
    return 0


def cmd_measure(args) -> int:
    result = run_tests(discover())
    data = {cls: {'seconds': round(result.seconds[cls], 2), 'tests': result.counts[cls]} for cls in result.seconds}
    Path(args.output).write_text(json.dumps(data, indent=1, sort_keys=True) + '\n', encoding='utf-8')
    return 0 if result.wasSuccessful() else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = parser.add_subparsers(dest='command', required=True)

    def shards_arg(p):
        p.add_argument('n', type=int, help='number of shards')

    p = sub.add_parser('plan', help='print the classes and load of each shard')
    shards_arg(p)
    p.add_argument('-v', '--verbose', action='store_true')
    p.set_defaults(func=cmd_plan)
    p = sub.add_parser('verify', help='check the shards are an exact cover of the suite')
    shards_arg(p)
    p.set_defaults(func=cmd_verify)
    p = sub.add_parser('run', help='run one shard')
    shards_arg(p)
    p.add_argument('index', type=int, help='shard to run, 1-based')
    p.add_argument('--report', help='write the ids that ran to this JSON file')
    p.set_defaults(func=cmd_run)
    p = sub.add_parser('check-reports', help='compare the reports of all shards with the discovered suite')
    p.add_argument('directory')
    p.add_argument('--shards', type=int, help='expected shard count (default: the one the reports declare)')
    p.add_argument('--weights-out', help='also write the per-class seconds of this run, in the weights file format')
    p.set_defaults(func=cmd_check_reports)
    p = sub.add_parser('measure', help='run the whole suite once and write per-class seconds')
    p.add_argument('output')
    p.set_defaults(func=cmd_measure)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == '__main__':
    sys.exit(main())
