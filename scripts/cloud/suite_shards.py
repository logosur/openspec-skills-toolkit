#!/usr/bin/env python3
"""Run the unittest files of a tests folder in parallel worker processes, as the cloud full suite does.

`unittest discover -s scripts/toolkit/tests -t .` runs every test in one process, one after the other. This splits the
same files into N shards and runs each shard in its own process, so a pass takes about 1/N of the time on N cores.

  python3 scripts/cloud/suite_shards.py plan [--shards N] [FILE...]
  python3 scripts/cloud/suite_shards.py run  [--shards N] [--workers N] [--timeout SECONDS] [FILE...]
  python3 scripts/cloud/suite_shards.py names

With more shards than workers (`--workers`), that many run at a time and the next one starts as soon as one ends. With
`--shards 0` every file is a shard of its own: a split made beforehand is as good as its guess of what each file takes,
and this one needs none, except to start the longest ones first.

With files (the tests a change reaches: `affected.run` of the recipe), only those run, and the guard asks for every test
they hold. A file that `discover` would not load stops it before anything runs: it is never left out in silence.

The planner (`plan`, and the first half of `run`):
  - lists the files `unittest discover` would load under --tests-dir: `test*.py` with an importable name, in the
    start folder and in sub-folders that are packages (have an `__init__.py`);
  - weighs a file by the seconds its tests took in the run that `suite-seconds.json` keeps, and one that is not there by
    its number of test methods (every `def test...` the file defines, counted from its syntax tree without importing it;
    a file that does not parse weighs 1 and fails loudly in its shard);
  - gives the heaviest file to the lightest shard, one by one (ties go to the lowest shard, so the plan is
    deterministic for the same files);
  - verifies that every file is in exactly one shard and raises `PlanError` otherwise: a test can't be lost or run twice
    without the planner stopping.

The runner (`run`):
  - starts one process per shard (the `shard` subcommand: what `python3 -m unittest <modules>` does, writing down how each
    test ended and the seconds it took), each in its own session with its own log, its own
    HOME and TMPDIR (a copy of the git configuration, the same user-site packages), so two shards never share state;
  - starts the heaviest shard first, as many at a time as --workers says (all of them without it);
  - bounds every shard by --timeout: one that overstays is killed, with its whole process group, and reported by name;
  - waits for all of them (a failed shard stops nobody), then prints the shards' output one after another, complete;
  - with --record FILE, writes how every test ended (`{"tests": {"<module>.<Class>.<method>": "passed"}}`), for
    `behavior_check run --all --ran FILE`, which then has no need to run the contract tests a second time;
  - says how long the tests of each file took (`seconds per file`, the slowest first, in every shard's own clock) and how
    much processor all of them used out of what the machine had: what to look at before changing the split;
  - asks `discover` which tests there are, in a process of its own, and fails when the shards ran another number or
    other ones, with their names (the guard that proves no test was lost);
  - prints a short mark of the list of tests that ended. `names` prints the list `discover` finds in a checkout, running
    none, and its mark: the same mark in two runs, or in a run and a list, is the same tests;
  - ends with the lines run_step of scripts/cloud/full-suite.sh reads: `Ran <N> tests in <S>s` and, on failure,
    `FAILED (failures=<F>, errors=<E>)` (`OK` when green), with `, skipped=<K>` added when tests were skipped: a skipped
    test counts as run for `Ran` and for discover alike, so only that number shows a shard that started skipping. The same
    with `, expected failures=<X>`: tests that fail and are declared so. They are no failures, and they did not pass.
    A shard that timed out or died without a result counts as one error.
Before that it names the files of the shards that ended red (`red files`).
Exit status: 0 only when every shard passed and the guard matched; 1 otherwise; 2 for a planner or usage error.
"""
from __future__ import annotations

import argparse
import ast
import faulthandler
import hashlib
import json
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
import unittest
from pathlib import Path

DEFAULT_TESTS_DIR = 'scripts/toolkit/tests'
SECONDS_FILE = Path(__file__).resolve().parent / 'suite-seconds.json'
DEFAULT_TIMEOUT_S = 2100
COUNT_TIMEOUT_S = 600
KILL_GRACE_S = 5
VALID_MODULE = re.compile(r'^[_a-zA-Z][_a-zA-Z0-9]*$')
RAN = re.compile(r'^Ran (\d+) tests? in ', re.M)
RESULT = re.compile(r'^(?:FAILED|OK) \((.*)\)\s*$', re.M)
COUNT_LINE = re.compile(r'^DISCOVER_COUNT (\d+)\s*$', re.M)
COUNT_CODE = ('import sys, unittest\n'
              'def ids(s):\n'
              '    for t in s:\n'
              '        yield from ids(t) if isinstance(t, unittest.TestSuite) else (t.id(),)\n'
              's = unittest.defaultTestLoader.discover(sys.argv[1], top_level_dir=sys.argv[2])\n'
              'open(sys.argv[3], "w", encoding="utf-8").write("\\n".join(sorted(ids(s))))\n'
              'print("DISCOVER_COUNT", s.countTestCases())\n')
# the same for some files: loaded by name as their shards load them, for `discover` takes a folder and not a list
COUNT_SOME_CODE = COUNT_CODE.replace('discover(sys.argv[1], top_level_dir=sys.argv[2])', 'loadTestsFromNames(sys.argv[4:])')
NAMES_SHOWN = 20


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


def known_seconds(path: Path = SECONDS_FILE) -> dict[str, int]:
    """{test file: seconds its tests took} of the run that was kept; {} without one. It only decides the order."""
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        return {name: max(1, round(took)) for name, took in data['seconds'].items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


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


def chosen_files(root: Path, asked: list[str], files: list[str]) -> list[str]:
    """The files of `files` (all that discover loads) that were asked for, once each. One that is not there is an error."""
    named = {name: Path(os.path.relpath(root / name, root)).as_posix() for name in asked}
    unknown = [name for name, path in named.items() if path not in files]
    if unknown:
        raise PlanError('not a test file that discover loads: ' + ', '.join(unknown))
    return sorted(set(named.values()))


def make_plan(root: Path, tests_dir: str, shards: int, asked: list[str] | None = None) -> tuple[list[list[str]], dict[str, int]]:
    files = discover_files(root, tests_dir)
    if not files:
        raise PlanError(f'no test file under {tests_dir}')
    if asked:
        files = chosen_files(root, asked, files)
    known = known_seconds()
    weights = {name: known.get(name) or weigh(root / name) for name in files}
    plan = split(weights, shards or len(files))
    verify_plan(files, plan)
    return plan, weights


def module_name(path: str, top: str) -> str:
    rel = os.path.relpath(path, top) if top not in ('', '.') else path
    return rel[:-3].replace(os.sep, '.').replace('/', '.')


# ------------------------------------------------------------------------------------------------------- one shard

class RecordingResult(unittest.TextTestResult):
    """The result `python3 -m unittest` prints, which also keeps how each test ended and the seconds it took."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.ended: dict[str, str] = {}
        self.took: dict[str, float] = {}
        self._since = 0.0

    def startTest(self, test):
        self._since = time.perf_counter()
        super().startTest(test)

    def stopTest(self, test):
        self.took[test.id()] = round(time.perf_counter() - self._since, 3)
        super().stopTest(test)

    def _end(self, test, how):
        if self.ended.get(test.id()) != 'failed':
            self.ended[test.id()] = how

    def addSuccess(self, test):
        super().addSuccess(test)
        self.ended.setdefault(test.id(), 'passed')

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self._end(test, 'failed')

    def addError(self, test, err):
        super().addError(test, err)
        self._end(test, 'failed')

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            self._end(test, 'failed')

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self._end(getattr(test, 'test_case', test), 'skipped')   # a skipped subtest marks its test

    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err)
        self._end(test, 'expected failure')

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        self._end(test, 'unexpected success')


def shard_command(args) -> int:
    """Run the modules as `python3 -m unittest` does, from the current folder, and write the record. The SIGTERM of a job
    past its time first prints where every thread is: the test that hung."""
    faulthandler.register(signal.SIGTERM, all_threads=True, chain=True)
    sys.path[0] = os.getcwd()   # what `-m` puts there; a script puts its own folder
    runner = unittest.TextTestRunner(resultclass=RecordingResult)
    result = unittest.main(module=None, argv=['python3 -m unittest', *args.modules], testRunner=runner, exit=False).result
    Path(args.record).write_text(json.dumps({'tests': result.ended, 'seconds': result.took}), encoding='utf-8')
    return 0 if result.wasSuccessful() else 1


# ------------------------------------------------------------------------------------------------------------ runner

class Job:
    def __init__(self, name: str, argv: list[str], env: dict[str, str], log: Path, timeout: float, cwd: Path):
        self.name, self.argv, self.env, self.log, self.timeout, self.cwd = name, argv, env, log, timeout, cwd
        self.record = log.with_suffix('.json')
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

    def recorded(self) -> tuple[dict[str, str], dict[str, float]]:
        """How each of its tests ended and the seconds it took; nothing of a job that was cut."""
        try:
            data = json.loads(self.record.read_text(encoding='utf-8'))
            return data['tests'], data['seconds']
        except (OSError, ValueError, KeyError):
            return {}, {}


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


def parse_log(text: str) -> tuple[int | None, int, int, int, int]:
    """(tests ran or None when the run printed no result, failures, errors, skipped, expected failures) of one unittest log."""
    ran = RAN.findall(text)
    counts = {'failures': 0, 'errors': 0, 'skipped': 0, 'expected failures': 0}
    last = RESULT.findall(text)
    if last:
        for key, value in re.findall(r'(expected failures|failures|errors|skipped)=(\d+)', last[-1]):
            counts[key] = int(value)
    return (int(ran[-1]) if ran else None), *counts.values()


def file_of_test(test: str, modules: dict[str, str]) -> str | None:
    """The file of `modules` ({module: file}) a test id belongs to. The set-up of a class or of a module is in no test."""
    return next((modules[m] for m in (test.rsplit('.', n)[0] for n in range(1, test.count('.') + 1)) if m in modules), None)


def run_jobs(jobs: list[Job], on_done, workers: int | None = None) -> None:
    """Run the jobs in their order, `workers` at a time (all at once without it)."""
    waiting, pending = list(jobs), []
    try:
        while waiting or pending:
            while waiting and (workers is None or len(pending) < workers):
                waiting[0].start()
                pending.append(waiting.pop(0))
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


def counter_job(args, root: Path, work: Path, modules: list[str] | None = None) -> Job:
    """The process that asks which tests there are, all that `discover` finds or those of some `modules`: their number in
    its log, their names in `names.txt`."""
    return Job('discover count', [sys.executable, '-c', COUNT_SOME_CODE if modules else COUNT_CODE, args.tests_dir, args.top,
                                  str(work / 'names.txt'), *(modules or [])],
               shard_env(work, 0, not getattr(args, 'shared_home', False)), work / 'count.log', COUNT_TIMEOUT_S, root)


def discovered(job: Job, work: Path) -> set[str] | None:
    """The names `discover` finds, or None when it did not end well or its list is not as long as its count."""
    found = COUNT_LINE.findall(job.text())
    if job.code != 0 or not found:
        return None
    try:
        names = (work / 'names.txt').read_text(encoding='utf-8').split('\n')
    except OSError:
        return None
    names = {name for name in names if name}
    return names if len(names) == int(found[-1]) else None


def digest(names) -> str:
    """One short mark for a list of tests: two runs with the same mark ran the same tests."""
    return hashlib.sha256('\n'.join(sorted(names)).encode()).hexdigest()[:16]


def some(names) -> str:
    names = sorted(names)
    more = f' and {len(names) - NAMES_SHOWN} more' if len(names) > NAMES_SHOWN else ''
    return ', '.join(names[:NAMES_SHOWN]) + more


def children_cpu() -> float:
    """The processor seconds of the children waited for so far, with theirs."""
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def run(args, out=sys.stdout) -> int:
    root = Path(args.root).resolve()
    try:
        plan, weights = make_plan(root, args.tests_dir, args.shards, args.files)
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
    modules_of = {module_name(name, top): name for files in plan for name in files}
    names: dict[Job, list[str]] = {}
    for index, files in enumerate(plan, 1):
        modules = [module_name(name, top) for name in files]
        job = Job(f'shard {index}/{count}', [], shard_env(work, index, not args.shared_home), work / f'shard-{index}.log',
                  args.timeout, root)
        job.argv = [sys.executable, str(Path(__file__).resolve()), 'shard', '--record', str(job.record), *modules]
        jobs.append(job)
        names[jobs[-1]] = files
        if args.shards:
            print(f'suite-shards: shard {index}/{count}: {len(files)} files, weight {sum(weights[f] for f in files)}',
                  file=out, flush=True)
    counter = None
    if args.expect_tests is None:
        counter = counter_job(args, root, work, sorted(modules_of) if args.files else None)
        jobs.insert(0, counter)
    workers = args.workers or len(jobs)
    print(f'suite-shards: {count} shards, {workers} at a time', file=out, flush=True)
    started, used = time.monotonic(), children_cpu()

    def file_of(job: Job) -> str:
        files = names.get(job, [])
        return f' ({files[0]})' if len(files) == 1 else ''

    def unrecorded(job: Job) -> bool:
        """It left in the middle with a good exit code: it says nothing of its tests."""
        return job is not counter and job.code == 0 and not job.record.exists()

    def done(job: Job) -> None:
        state = 'timed out' if job.timed_out else 'FAILED (it ended before its tests did)' if unrecorded(job) else \
            'ok' if job.code == 0 else f'FAILED (exit {job.code})'
        print(f'suite-shards: {job.name} finished in {job.elapsed:.0f}s: {state}{file_of(job)}', file=out, flush=True)

    run_jobs(jobs, done, workers)
    wall, used = time.monotonic() - started, children_cpu() - used

    ran_total = failures_total = errors_total = skipped_total = expected_total = 0
    bad: list[str] = []
    red: list[str] = []
    seconds: dict[str, float] = {}
    ended: dict[str, str] = {}
    for job in jobs:
        if job is counter:
            continue
        text = job.text()
        tests, took = job.recorded()
        ended.update(tests)
        for test, value in took.items():
            name = file_of_test(test, modules_of)
            if name:
                seconds[name] = seconds.get(name, 0.0) + value
        print(f'=== {job.name}: {job.elapsed:.0f}s', file=out)
        out.write(text if text.endswith('\n') or not text else text + '\n')
        ran, failures, errors, skipped, foreseen = parse_log(text)
        if job.timed_out:
            print(f'suite-shards: {job.name} TIMED OUT after {job.timeout:.0f}s and was killed; it is reported as failed',
                  file=out)
        if ran is None or job.timed_out or (job.code != 0 and not failures and not errors):
            errors += 1   # no result, or a failing exit with nothing counted: it must not look green
        if job.timed_out or job.code != 0 or unrecorded(job):
            bad.append(job.name + (' (timed out)' if job.timed_out else ''))
            red += names[job]
        ran_total += ran or 0
        failures_total += failures
        skipped_total += skipped
        expected_total += foreseen
        errors_total += errors

    if args.record:
        Path(args.record).write_text(json.dumps({'tests': ended}, indent=0, sort_keys=True), encoding='utf-8')
    if seconds:
        slowest = sorted(seconds.items(), key=lambda item: (-item[1], item[0]))
        shown = ', '.join(f'{Path(name).stem.removeprefix("test_")} {took:.0f}' for name, took in slowest if took >= 1)
        print(f'suite-shards: seconds per file (1 or more): {shown or "none"}', file=out)
    cores = os.cpu_count() or 1
    print(f'suite-shards: processor: {used:.0f}s used of {cores * wall:.0f}s ({cores} cores for {wall:.0f}s)', file=out)

    where = ' in these files' if args.files else ''
    expected, absent, extra = args.expect_tests, set(), set()
    if counter is not None:
        known = discovered(counter, work)
        if known is not None:
            expected, absent, extra = len(known), known - set(ended), set(ended) - known
        else:
            print(f'suite-shards: GUARD could not count the tests discover finds (exit {counter.code}); counter output:\n'
                  f'{counter.text()}', file=out)
    print(f'suite-shards: list of the {len(ended)} tests that ended: {digest(ended)}', file=out)
    if not ran_total or expected != ran_total or absent or extra:   # nothing ran: zero of zero is not all of them
        shown = 'unknown' if expected is None else expected
        print(f'suite-shards: GUARD FAILED: the shards ran {ran_total} tests and discover finds {shown}{where}', file=out)
        if absent:
            print(f'suite-shards: GUARD never ended ({len(absent)}): {some(absent)}', file=out)
        if extra:
            print(f'suite-shards: GUARD not in discover ({len(extra)}): {some(extra)}', file=out)
        errors_total += 1
        bad.append('guard')
    else:
        print(f'suite-shards: guard ok: the shards ran the {ran_total} tests discover finds{where}', file=out)

    print(f'suite-shards: {count} shards, {len(bad)} problem(s){": " + ", ".join(bad) if bad else ""}', file=out)
    if red:
        print(f'suite-shards: red files: {", ".join(red)}', file=out)
    # skipped tests are counted by `Ran` and by discover alike, so the guard can't see them: the total is on the last line
    skips = f', skipped={skipped_total}' if skipped_total else ''
    skips += f', expected failures={expected_total}' if expected_total else ''
    print(f'\nRan {ran_total} tests in {wall:.3f}s\n', file=out)
    if bad or failures_total or errors_total:
        print(f'FAILED (failures={failures_total}, errors={errors_total}{skips})', file=out, flush=True)
        return 1
    print(f'OK ({skips[2:]})' if skips else 'OK', file=out, flush=True)
    return 0


def names_command(args) -> int:
    """Print the tests `discover` finds, one per line, and the mark of the list on stderr. It runs none of them."""
    work = Path(tempfile.mkdtemp(prefix='suite-shards-'))
    try:
        job = counter_job(args, Path(args.root).resolve(), work)
        run_jobs([job], lambda _: None)
        names = discovered(job, work)
        if names is None:
            print(f'suite-shards: discover could not list the tests (exit {job.code}):\n{job.text()}', file=sys.stderr)
            return 1
        print('\n'.join(sorted(names)))
        broken = {name for name in names if name.startswith('unittest.loader._FailedTest.')}
        if broken:
            print(f'suite-shards: did not load ({len(broken)}): {some(broken)}\n{job.text()}', file=sys.stderr)
            return 1
        print(f'suite-shards: list of {len(names)} tests: {digest(names)}', file=sys.stderr)
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


def plan_command(args) -> int:
    root = Path(args.root).resolve()
    try:
        plan, weights = make_plan(root, args.tests_dir, args.shards, args.files)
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
    p = sub.add_parser('shard', help='run some test modules in this process and record them (what `run` starts)')
    p.add_argument('--record', required=True)
    p.add_argument('modules', nargs='+')
    for name in ('plan', 'names', 'run'):
        p = sub.add_parser(name)
        p.add_argument('--root', default=str(Path(__file__).resolve().parents[2]), help='the repository root')
        p.add_argument('--tests-dir', default=DEFAULT_TESTS_DIR, help='start folder of discover, relative to root')
        p.add_argument('--top', default='.', help='top-level folder of discover (-t), relative to root')
        p.add_argument('--shards', type=int, default=os.cpu_count() or 1, help='parts to split the files into; 0: one per file')
        if name != 'names':
            p.add_argument('files', nargs='*', metavar='FILE', help='only these test files, relative to root (all without it)')
        if name == 'run':
            p.add_argument('--timeout', type=float, default=DEFAULT_TIMEOUT_S, help='seconds a shard may run')
            p.add_argument('--workers', type=int, default=0, help='shards that run at a time; 0: all of them')
            p.add_argument('--shared-home', action='store_true', help='keep the real HOME and TMPDIR in every shard')
            p.add_argument('--record', default='', help='a file to write how every test ended in')
            p.add_argument('--expect-tests', type=int, default=None,
                           help='the count discover finds, instead of counting it (for the tests of this script)')
    args = parser.parse_args(argv)
    if args.cmd == 'shard':
        return shard_command(args)
    if args.shards < 0 or getattr(args, 'workers', 0) < 0:
        parser.error('--shards and --workers must be at least 0')
    if args.cmd == 'run':
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))   # run_jobs' `finally` then stops the workers
    return {'plan': plan_command, 'names': names_command, 'run': run}[args.cmd](args)


if __name__ == '__main__':
    sys.exit(main())
