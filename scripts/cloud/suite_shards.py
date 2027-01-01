#!/usr/bin/env python3
"""Run the unittest files of a tests folder in parallel worker processes, as the cloud full suite does.

`unittest discover -s scripts/toolkit/tests -t .` runs every test in one process, one after the other. This splits the
same files into N shards and runs each shard in its own process, so a pass takes about 1/N of the time on N cores.

  python3 scripts/cloud/suite_shards.py plan [--shards N]
  python3 scripts/cloud/suite_shards.py run  [--shards N] [--timeout SECONDS]

The planner (`plan`, and the first half of `run`):
  - lists the files `unittest discover` would load under --tests-dir: `test*.py` with an importable name, in the
    start folder and in sub-folders that are packages (have an `__init__.py`);
  - weighs a file by its number of test methods (every `def test...` the file defines, counted from its syntax tree
    without importing it; a file that does not parse weighs 1 and fails loudly in its shard);
  - gives the heaviest file to the lightest shard, one by one (ties go to the lowest shard, so the plan is
    deterministic for the same files);
  - verifies that every file is in exactly one shard and raises `PlanError` otherwise: a test can't be lost or run twice
    without the planner stopping.

The runner (`run`):
  - starts one process per shard (`python3 -m unittest <modules>`), each in its own session with its own log, its own
    HOME and TMPDIR (a copy of the git configuration, the same user-site packages), so two shards never share state;
  - bounds every shard by --timeout: one that overstays is killed, with its whole process group, and reported by name;
  - waits for all of them (a failed shard stops nobody), then prints the shards' output one after another, complete;
  - says how long the tests of each file took (`seconds per file`, the slowest first, in every shard's own clock) and how
    much processor all of them used out of what the machine had: what to look at before changing the split;
  - counts the tests `discover` finds, in a process of its own, and fails when the shards ran another number (the
    guard that proves no test was lost);
  - ends with the lines run_step of scripts/cloud/full-suite.sh reads: `Ran <N> tests in <S>s` and, on failure,
    `FAILED (failures=<F>, errors=<E>)` (`OK` when green), with `, skipped=<K>` added when tests were skipped: a skipped
    test counts as run for `Ran` and for discover alike, so only that number shows a shard that started skipping.
    A shard that timed out or died without a result counts as one error.
Exit status: 0 only when every shard passed and the guard matched; 1 otherwise; 2 for a planner or usage error.
"""
from __future__ import annotations

import argparse
import ast
import os
import re
import resource
import shutil
import signal
import site
import subprocess
import sys
import tempfile
import time
from pathlib import Path

DEFAULT_TESTS_DIR = 'scripts/toolkit/tests'
DEFAULT_TIMEOUT_S = 2100
COUNT_TIMEOUT_S = 600
KILL_GRACE_S = 5
VALID_MODULE = re.compile(r'^[_a-zA-Z][_a-zA-Z0-9]*$')
RAN = re.compile(r'^Ran (\d+) tests? in ', re.M)
RESULT = re.compile(r'^(?:FAILED|OK) \((.*)\)\s*$', re.M)
COUNT_LINE = re.compile(r'^DISCOVER_COUNT (\d+)\s*$', re.M)
# What `python3 -m unittest --durations 0` (Python 3.12 or later) adds before the result, and one of its lines.
DURATIONS = re.compile(r'^Slowest test durations\n-{70}\n(.*?)^-{70}\n', re.M | re.S)
DURATION = re.compile(r'^(\d+(?:\.\d+)?)s\s+\S+ \(([\w.]+)\)', re.M)
COUNT_CODE = ('import sys, unittest\n'
              's = unittest.defaultTestLoader.discover(sys.argv[1], top_level_dir=sys.argv[2])\n'
              'print("DISCOVER_COUNT", s.countTestCases())\n')


class PlanError(Exception):
    """The plan does not cover the files exactly once each."""


# ------------------------------------------------------------------------------------------------------------ planner

def discover_files(root: Path, tests_dir: str) -> list[str]:
    """The test files `unittest discover -s tests_dir` loads, as paths relative to root, sorted."""
    start = (root / tests_dir)
    if not start.is_dir():
        raise PlanError(f'{tests_dir} is not a folder under {root}')
    found: list[str] = []

    def walk(folder: Path, is_start: bool) -> None:
        for entry in sorted(folder.iterdir(), key=lambda p: p.name):
            if entry.is_file() and entry.name.startswith('test') and entry.suffix == '.py' \
                    and VALID_MODULE.match(entry.stem):
                found.append(entry.relative_to(root).as_posix())
            elif entry.is_dir() and (entry / '__init__.py').is_file() and VALID_MODULE.match(entry.name):
                walk(entry, False)

    walk(start, True)
    return sorted(found)


def weigh(path: Path) -> int:
    """The weight of a test file: how many test methods it defines (at least 1)."""
    try:
        tree = ast.parse(path.read_text(encoding='utf-8'))
    except (OSError, SyntaxError, ValueError):
        return 1
    count = sum(1 for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith('test'))
    return max(count, 1)


def split(weights: dict[str, int], shards: int) -> list[list[str]]:
    """Heaviest file first, each to the lightest shard so far; at most one shard per file, none empty."""
    shards = max(1, min(shards, len(weights))) if weights else 1
    plan: list[list[str]] = [[] for _ in range(shards)]
    load = [0] * shards
    for name in sorted(weights, key=lambda n: (-weights[n], n)):
        index = min(range(shards), key=lambda i: (load[i], i))
        plan[index].append(name)
        load[index] += weights[name]
    return [sorted(shard) for shard in plan]


def verify_plan(files: list[str], plan: list[list[str]]) -> None:
    """Every file of `files` is in exactly one shard, and the shards hold nothing else."""
    seen: dict[str, int] = {}
    problems = []
    for index, shard in enumerate(plan, 1):
        for name in shard:
            if name in seen:
                problems.append(f'{name} is in shard {seen[name]} and in shard {index}')
            seen.setdefault(name, index)
    problems += [f'{name} is in no shard' for name in sorted(set(files) - set(seen))]
    problems += [f'{name} is in shard {seen[name]} but discover does not find it' for name in sorted(set(seen) - set(files))]
    if problems:
        raise PlanError('the shard plan does not cover the test files exactly once: ' + '; '.join(problems))


def make_plan(root: Path, tests_dir: str, shards: int) -> tuple[list[list[str]], dict[str, int]]:
    files = discover_files(root, tests_dir)
    if not files:
        raise PlanError(f'no test file under {tests_dir}')
    weights = {name: weigh(root / name) for name in files}
    plan = split(weights, shards)
    verify_plan(files, plan)
    return plan, weights


def module_name(path: str, top: str) -> str:
    rel = os.path.relpath(path, top) if top not in ('', '.') else path
    return rel[:-3].replace(os.sep, '.').replace('/', '.')


# ------------------------------------------------------------------------------------------------------------ runner

class Job:
    def __init__(self, name: str, argv: list[str], env: dict[str, str], log: Path, timeout: float, cwd: Path):
        self.name, self.argv, self.env, self.log, self.timeout, self.cwd = name, argv, env, log, timeout, cwd
        self.proc: subprocess.Popen | None = None
        self.started = 0.0
        self.elapsed = 0.0
        self.code: int | None = None
        self.timed_out = False
        self.killed_at: float | None = None

    def start(self) -> None:
        with open(self.log, 'wb') as out:
            self.proc = subprocess.Popen(self.argv, cwd=self.cwd, env=self.env, stdin=subprocess.DEVNULL, stdout=out,
                                         stderr=subprocess.STDOUT, start_new_session=True)
        self.started = time.monotonic()

    def poll(self, now: float) -> bool:
        """True when the job is over. Past its timeout it gets SIGTERM, then SIGKILL, on its own process group."""
        if self.code is not None:
            return True
        code = self.proc.poll()
        if code is not None:
            self.code, self.elapsed = code, now - self.started
            return True
        if not self.timed_out and now - self.started > self.timeout:
            self.timed_out = True
            self.killed_at = now
            self._signal(signal.SIGTERM)
        elif self.timed_out and now - self.killed_at > KILL_GRACE_S:
            self._signal(signal.SIGKILL)
        return False

    def _signal(self, sig: int) -> None:
        try:
            os.killpg(self.proc.pid, sig)   # the group this job started: the tests' own children go with it
        except (ProcessLookupError, PermissionError):
            pass

    def text(self) -> str:
        return self.log.read_text(encoding='utf-8', errors='replace') if self.log.exists() else ''


def shard_env(base: Path, index: int, isolate: bool) -> dict[str, str]:
    env = dict(os.environ)
    env.setdefault('PYTHONUNBUFFERED', '1')
    if not isolate:
        return env
    home, tmp = base / f'home-{index}', base / f'tmp-{index}'
    home.mkdir(parents=True)
    tmp.mkdir(parents=True)
    real_home = Path(os.environ.get('HOME') or os.path.expanduser('~'))
    env.setdefault('PYTHONUSERBASE', site.getuserbase())   # packages installed for the user stay importable
    for name in ('.gitconfig',):
        if (real_home / name).is_file():
            shutil.copy2(real_home / name, home / name)
    if (real_home / '.config' / 'git').is_dir():
        shutil.copytree(real_home / '.config' / 'git', home / '.config' / 'git')
    env['HOME'], env['TMPDIR'] = str(home), str(tmp)
    return env


def parse_log(text: str) -> tuple[int | None, int, int, int]:
    """(tests ran or None when the run printed no result, failures, errors, skipped) of one unittest log."""
    ran = RAN.findall(text)
    counts = {'failures': 0, 'errors': 0, 'skipped': 0}
    last = RESULT.findall(text)
    if last:
        for key, value in re.findall(r'(failures|errors|skipped)=(\d+)', last[-1]):
            counts[key] = int(value)
    return (int(ran[-1]) if ran else None), counts['failures'], counts['errors'], counts['skipped']


def take_durations(text: str, modules: dict[str, str]) -> tuple[str, dict[str, float]]:
    """A shard's log without its list of durations, and the seconds the tests of each file took ({} without a list).
    `modules`: {module: file}. The set-up of a class or of a module is in no test, so it is not counted here."""
    seconds: dict[str, float] = {}
    for block in DURATIONS.findall(text):
        for value, test in DURATION.findall(block):
            name = next((modules[m] for m in (test.rsplit('.', n)[0] for n in range(1, test.count('.') + 1))
                         if m in modules), None)
            if name:
                seconds[name] = seconds.get(name, 0.0) + float(value)
    return DURATIONS.sub('', text), seconds


def run_jobs(jobs: list[Job], on_done) -> None:
    pending: list[Job] = []
    try:
        for job in jobs:
            job.start()
            pending.append(job)
        while pending:
            now = time.monotonic()
            for job in list(pending):
                if job.poll(now):
                    pending.remove(job)
                    on_done(job)
            if pending:
                time.sleep(0.2)
    finally:
        for job in pending:   # an interrupted run leaves no worker behind
            job._signal(signal.SIGKILL)


def children_cpu() -> float:
    """The processor seconds of the children waited for so far, with theirs."""
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def run(args, out=sys.stdout) -> int:
    root = Path(args.root).resolve()
    try:
        plan, weights = make_plan(root, args.tests_dir, args.shards)
    except PlanError as exc:
        print(f'suite-shards: {exc}', file=sys.stderr)
        return 2
    work = Path(tempfile.mkdtemp(prefix='suite-shards-'))
    try:
        return _run(args, root, plan, weights, work, out)
    finally:
        if not os.environ.get('SUITE_SHARDS_KEEP'):
            shutil.rmtree(work, ignore_errors=True)


def _run(args, root: Path, plan, weights, work: Path, out) -> int:
    count = len(plan)
    top = args.top
    jobs: list[Job] = []
    timed = ['--durations', '0'] if sys.version_info >= (3, 12) else []
    modules_of = {module_name(name, top): name for files in plan for name in files}
    for index, files in enumerate(plan, 1):
        modules = [module_name(name, top) for name in files]
        jobs.append(Job(f'shard {index}/{count}', [sys.executable, '-m', 'unittest', *timed, *modules],
                        shard_env(work, index, not args.shared_home), work / f'shard-{index}.log', args.timeout, root))
        print(f'suite-shards: shard {index}/{count}: {len(files)} files, weight {sum(weights[f] for f in files)}',
              file=out, flush=True)
    counter = None
    if args.expect_tests is None:
        counter = Job('discover count', [sys.executable, '-c', COUNT_CODE, args.tests_dir, top],
                      shard_env(work, 0, not args.shared_home), work / 'count.log', COUNT_TIMEOUT_S, root)
        jobs.append(counter)
    started, used = time.monotonic(), children_cpu()

    def done(job: Job) -> None:
        state = 'timed out' if job.timed_out else 'ok' if job.code == 0 else f'FAILED (exit {job.code})'
        print(f'suite-shards: {job.name} finished in {job.elapsed:.0f}s: {state}', file=out, flush=True)

    run_jobs(jobs, done)
    wall, used = time.monotonic() - started, children_cpu() - used

    ran_total = failures_total = errors_total = skipped_total = 0
    bad: list[str] = []
    seconds: dict[str, float] = {}
    for job in jobs:
        if job is counter:
            continue
        text, took = take_durations(job.text(), modules_of)
        seconds.update(took)
        print(f'=== {job.name}: {job.elapsed:.0f}s', file=out)
        out.write(text if text.endswith('\n') or not text else text + '\n')
        ran, failures, errors, skipped = parse_log(text)
        if job.timed_out:
            print(f'suite-shards: {job.name} TIMED OUT after {job.timeout:.0f}s and was killed; it is reported as failed',
                  file=out)
        if ran is None or job.timed_out or (job.code != 0 and not failures and not errors):
            errors += 1   # no result, or a failing exit with nothing counted: it must not look green
        if job.timed_out or job.code != 0:
            bad.append(job.name + (' (timed out)' if job.timed_out else ''))
        ran_total += ran or 0
        failures_total += failures
        skipped_total += skipped
        errors_total += errors

    if seconds:
        slowest = sorted(seconds.items(), key=lambda item: (-item[1], item[0]))
        shown = ', '.join(f'{Path(name).stem.removeprefix("test_")} {took:.0f}' for name, took in slowest if took >= 1)
        print(f'suite-shards: seconds per file (1 or more): {shown or "none"}', file=out)
    cores = os.cpu_count() or 1
    print(f'suite-shards: processor: {used:.0f}s used of {cores * wall:.0f}s ({cores} cores for {wall:.0f}s)', file=out)

    expected = args.expect_tests
    if counter is not None:
        found = COUNT_LINE.findall(counter.text())
        if counter.code == 0 and found:
            expected = int(found[-1])
        else:
            print(f'suite-shards: GUARD could not count the tests discover finds (exit {counter.code}); counter output:\n'
                  f'{counter.text()}', file=out)
    if expected is None or expected != ran_total:
        shown = 'unknown' if expected is None else expected
        print(f'suite-shards: GUARD FAILED: the shards ran {ran_total} tests and discover finds {shown}', file=out)
        errors_total += 1
        bad.append('guard')
    else:
        print(f'suite-shards: guard ok: the shards ran the {ran_total} tests discover finds', file=out)

    print(f'suite-shards: {count} shards, {len(bad)} problem(s){": " + ", ".join(bad) if bad else ""}', file=out)
    # skipped tests are counted by `Ran` and by discover alike, so the guard can't see them: the total is on the last line
    skips = f', skipped={skipped_total}' if skipped_total else ''
    print(f'\nRan {ran_total} tests in {wall:.3f}s\n', file=out)
    if bad or failures_total or errors_total:
        print(f'FAILED (failures={failures_total}, errors={errors_total}{skips})', file=out, flush=True)
        return 1
    print(f'OK ({skips[2:]})' if skips else 'OK', file=out, flush=True)
    return 0


def plan_command(args) -> int:
    root = Path(args.root).resolve()
    try:
        plan, weights = make_plan(root, args.tests_dir, args.shards)
    except PlanError as exc:
        print(f'suite-shards: {exc}', file=sys.stderr)
        return 2
    for index, files in enumerate(plan, 1):
        print(f'shard {index}/{len(plan)}: {len(files)} files, weight {sum(weights[f] for f in files)}')
        for name in files:
            print(f'  {weights[name]:5d} {name}')
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = parser.add_subparsers(dest='cmd', required=True)
    for name in ('plan', 'run'):
        p = sub.add_parser(name)
        p.add_argument('--root', default=str(Path(__file__).resolve().parents[2]), help='the repository root')
        p.add_argument('--tests-dir', default=DEFAULT_TESTS_DIR, help='start folder of discover, relative to root')
        p.add_argument('--top', default='.', help='top-level folder of discover (-t), relative to root')
        p.add_argument('--shards', type=int, default=os.cpu_count() or 1)
        if name == 'run':
            p.add_argument('--timeout', type=float, default=DEFAULT_TIMEOUT_S, help='seconds a shard may run')
            p.add_argument('--shared-home', action='store_true', help='keep the real HOME and TMPDIR in every shard')
            p.add_argument('--expect-tests', type=int, default=None,
                           help='the count discover finds, instead of counting it (for the tests of this script)')
    args = parser.parse_args(argv)
    if args.shards < 1:
        parser.error('--shards must be at least 1')
    if args.cmd == 'run':
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))   # run_jobs' `finally` then stops the workers
    return plan_command(args) if args.cmd == 'plan' else run(args)


if __name__ == '__main__':
    sys.exit(main())
