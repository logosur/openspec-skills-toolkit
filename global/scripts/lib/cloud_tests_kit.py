#!/usr/bin/env python3
"""cloud-tests runner kit: runs one request in one process and collects its per-test results.

The cloud runner writes this file from its brief (cloud-tests embeds it verbatim) and runs:
  python3 /tmp/cloud-tests-kit.py run /tmp/<run>.request.json
It runs the request's command with `bash -c` in its own process group (stopped at timeout_min, exit 124), with the log
in /tmp/<run>.log, and hooks that record every test without touching PYTEST_ADDOPTS or the project's files:
  - pytest: a plugin found through a pytest11 entry point of a .dist-info folder put first on PYTHONPATH;
  - jest and vitest: a NODE_OPTIONS --require preload that adds JSON output to their CLI process only (vitest only
    when the command sets no reporter, since a command-line reporter replaces the configured ones);
  - otherwise, JUnit XML files written during the run.
It writes /tmp/<run>.tests.tsv (one `outcome<TAB>id` line per test: passed, failed, error, skipped) and
/tmp/<run>.result.json, and prints that JSON as its last line. Stdlib only.

The results branch is public, so nothing reaches it unredacted: `redact <in> <out>` copies a result file (`.json`: every
string value; anything else: line by line) replacing email addresses with `<email>`, public IPv4 and IPv6 addresses with
`<ip>` and `/home/<user>` or `/Users/<user>` with `~` (the run's identity and the delivered files are kept as they are).
The runner publishes `runs/<run>.json` and `runs/<run>.tests.tsv`
only through it. The same functions are used by `cloud-tests` to redact results it reads (older files included).

A request that carries `artifacts` (a build) also has its files delivered after a green command: they are packed into
parts of PART_BYTES plus a manifest in /tmp/<run>.artifacts/ and pushed as one orphan commit to the branch
`cloud-artifacts/<run>` of the checkout's origin. The result then has `artifact_branch`, `artifacts_commit` and
`artifacts`; if the files did not arrive it has `artifacts_error` and exit 96 (built, not delivered).
"""
import glob
import hashlib
import ipaddress
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

MAX_LINES = 50000
TMP = os.environ.get('CLOUD_TESTS_KIT_TMP', '/tmp')
OUTCOMES = ('passed', 'failed', 'error', 'skipped')
PART_BYTES = 40 * 1024 * 1024       # one part of a delivered file (a module constant so tests can shrink it)
PUSH_ATTEMPTS = 3
PUSH_RETRY_S = 5
ARTIFACT_BRANCH = 'cloud-artifacts/%s'
ASSISTANT_IDENT = re.compile(r'claude|anthropic', re.I)
SKIP_DIRS = {'node_modules', '.git', '.venv', 'venv', '__pycache__', '.tox', '.mypy_cache', '.pytest_cache'}

PYTEST_PLUGIN = r'''"""cloud-tests: one outcome per test, written as TSV in CLOUD_TESTS_RESULTS_DIR (outermost session only)."""
import os

_FLAG = 'CLOUD_TESTS_PYTEST_ACTIVE'
_RANK = {'passed': 0, 'skipped': 1, 'failed': 2, 'error': 3}


class _Recorder:
    def __init__(self):
        self.out = {}

    def pytest_runtest_logreport(self, report):
        if report.when == 'call':
            outcome = 'failed' if report.failed else 'skipped' if report.skipped else 'passed'
        elif report.failed:
            outcome = 'error'
        elif report.skipped:
            outcome = 'skipped'
        else:
            return
        old = self.out.get(report.nodeid)
        if old is None or _RANK[outcome] > _RANK[old]:
            self.out[report.nodeid] = outcome

    def pytest_sessionfinish(self, session):
        folder = os.environ.get('CLOUD_TESTS_RESULTS_DIR')
        if not folder or not self.out:
            return
        try:
            os.makedirs(folder, exist_ok=True)
            name = os.path.join(folder, 'pytest-%d-%d.tsv' % (os.getpid(), int(__import__('time').time() * 1000)))
            with open(name, 'w', encoding='utf-8') as fh:
                for nodeid, outcome in self.out.items():
                    fh.write(outcome + '\t' + ' '.join(nodeid.split()) + '\n')
        except OSError:
            pass


def pytest_configure(config):
    # xdist workers and pytest runs inside a test inherit the flag: only the outermost session records
    if hasattr(config, 'workerinput') or os.environ.get(_FLAG) or not os.environ.get('CLOUD_TESTS_RESULTS_DIR'):
        return
    os.environ[_FLAG] = str(os.getpid())
    config._cloud_tests_owner = True
    config.pluginmanager.register(_Recorder(), 'cloud_tests_recorder')


def pytest_unconfigure(config):
    if getattr(config, '_cloud_tests_owner', False):
        os.environ.pop(_FLAG, None)
'''

PYTEST_ENTRY_POINTS = '[pytest11]\ncloud_tests = cloud_tests_pytest\n'
PYTEST_METADATA = 'Metadata-Version: 2.1\nName: cloud-tests-pytest\nVersion: 1\n'

NODE_PRELOAD = r''''use strict';
// cloud-tests: in the jest or vitest CLI process only, write the results as JSON in CLOUD_TESTS_RESULTS_DIR. Never throws.
try {
  const fs = require('fs');
  const path = require('path');
  const dir = process.env.CLOUD_TESTS_RESULTS_DIR;
  let main = process.argv[1] || '';
  try { main = fs.realpathSync(main); } catch (e) {}
  const jest = /[\\/]jest(-cli)?[\\/]bin[\\/]jest(\.js)?$/.test(main);
  const taken = process.argv.slice(2).some(a => a === '--json' || a === '--watch' || a === '--watchAll'
    || a.startsWith('--outputFile') || a.startsWith('--watch=') || a.startsWith('--watchAll='));
  if (dir && jest && !taken) {
    fs.mkdirSync(dir, { recursive: true });
    process.argv.push('--json', '--outputFile=' + path.join(dir, 'jest-' + process.pid + '-' + Date.now() + '.json'));
  }
  // vitest: on the command line --reporter replaces the configured reporters, so only when the command sets none
  const vitest = /[\\/]vitest[\\/]vitest\.mjs$/.test(main);
  const vtaken = process.argv.slice(2).some(a => a.startsWith('--reporter') || a.startsWith('--outputFile')
    || a === '--watch' || a === '-w' || a === 'watch' || a === 'dev' || a === '--ui' || a === 'list');
  if (dir && vitest && !vtaken) {
    fs.mkdirSync(dir, { recursive: true });
    process.argv.push('--reporter=default', '--reporter=json',
      '--outputFile.json=' + path.join(dir, 'vitest-' + process.pid + '-' + Date.now() + '.json'));
  }
} catch (e) {}
'''


def install(hooks):
    """Write the pytest plugin and the node preload under `hooks`; return the folder."""
    dist = os.path.join(hooks, 'cloud_tests_pytest-1.dist-info')
    os.makedirs(dist, exist_ok=True)
    for path, text in ((os.path.join(hooks, 'cloud_tests_pytest.py'), PYTEST_PLUGIN),
                       (os.path.join(dist, 'entry_points.txt'), PYTEST_ENTRY_POINTS),
                       (os.path.join(dist, 'METADATA'), PYTEST_METADATA),
                       (os.path.join(hooks, 'cloud_tests_node.js'), NODE_PRELOAD)):
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(text)
    return hooks


def hook_env(env, hooks, results):
    env = dict(env)
    env['CLOUD_TESTS_RESULTS_DIR'] = results
    env['PYTHONPATH'] = hooks + (os.pathsep + env['PYTHONPATH'] if env.get('PYTHONPATH') else '')
    preload = '--require ' + os.path.join(hooks, 'cloud_tests_node.js')
    env['NODE_OPTIONS'] = (env.get('NODE_OPTIONS', '') + ' ' + preload).strip()
    env.pop('CLOUD_TESTS_PYTEST_ACTIVE', None)
    return env


def _clean(text):
    return ' '.join(str(text or '').split())


def tsv_lines(path):
    out = []
    try:
        with open(path, encoding='utf-8', errors='replace') as fh:
            for line in fh:
                outcome, _, ident = line.rstrip('\n').partition('\t')
                if outcome in OUTCOMES and ident:
                    out.append((outcome, ident))
    except OSError:
        pass
    return out


def jest_lines(path, cwd):
    try:
        with open(path, encoding='utf-8', errors='replace') as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return []
    out = []
    for suite in data.get('testResults') or []:
        name = suite.get('name') or suite.get('testFilePath') or '?'
        try:
            name = os.path.relpath(name, cwd) if os.path.isabs(name) else name
        except ValueError:
            pass
        cases = suite.get('assertionResults') or []
        if not cases and suite.get('status') == 'failed':
            out.append(('error', _clean(name)))  # the file failed to run: no test inside it ran
        for case in cases:
            status = case.get('status')
            outcome = 'passed' if status == 'passed' else 'failed' if status == 'failed' else 'skipped'
            out.append((outcome, _clean(name + ' > ' + (case.get('fullName') or case.get('title') or '?'))))
    return out


def junit_lines(path):
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        return []
    out = []
    for case in root.iter('testcase'):
        kinds = [child.tag for child in case]
        outcome = ('error' if 'error' in kinds else 'failed' if 'failure' in kinds
                   else 'skipped' if 'skipped' in kinds else 'passed')
        ident = '::'.join(x for x in (case.get('classname') or case.get('file'), case.get('name')) if x)
        out.append((outcome, _clean(ident)))
    return out


def junit_candidates(roots, since, skip, limit=50, depth=7):  # Gradle: <dir>/<module>/build/test-results/<task>/
    """XML files modified at or after `since` whose root is a JUnit testsuite(s), under `roots`."""
    found = []
    for root in roots:
        if not os.path.isdir(root):
            continue
        base = root.rstrip(os.sep).count(os.sep)
        for folder, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS and os.path.join(folder, d) not in skip
                       and folder.count(os.sep) - base < depth]
            for name in files:
                if not name.endswith('.xml'):
                    continue
                path = os.path.join(folder, name)
                try:
                    if os.path.getmtime(path) < since:
                        continue
                    with open(path, 'rb') as fh:
                        head = fh.read(2048)
                except OSError:
                    continue
                if b'<testsuite' in head:
                    found.append(path)
                    if len(found) >= limit:
                        return found
    return found


def collect(results, since, cwd, junit=None, roots=None, skip=()):
    """(lines, source): the per-test lines of a run, from the hooks or else from JUnit files."""
    lines = []
    if os.path.isdir(results):
        for name in sorted(os.listdir(results)):
            path = os.path.join(results, name)
            if name.startswith('pytest-') and name.endswith('.tsv'):
                lines += tsv_lines(path)
            elif name.startswith(('jest-', 'vitest-')) and name.endswith('.json'):  # vitest's json is jest's format
                lines += jest_lines(path, cwd)
    if lines:
        return lines, 'hooks'
    if junit:
        paths = [junit if os.path.isabs(junit) else os.path.join(cwd, junit)]
    else:
        default_roots = [cwd, TMP, os.path.join(os.path.expanduser('~'), '.cache')]
        paths = junit_candidates(roots or default_roots, since, set(skip))
    for path in paths:
        lines += junit_lines(path)
    return lines, ('junit' if lines else None)


def counts_of(lines):
    counts = dict.fromkeys(OUTCOMES, 0)
    for outcome, _ in lines:
        counts[outcome] += 1
    return counts


def run_command(command, env, cwd, log_path, timeout_s):
    with open(log_path, 'wb') as log:
        proc = subprocess.Popen(['bash', '-c', command], cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT,
                                start_new_session=True)
        try:
            code = proc.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            for sig, grace in ((signal.SIGTERM, 10), (signal.SIGKILL, 5)):
                try:
                    os.killpg(proc.pid, sig)
                except OSError:
                    pass
                try:
                    proc.wait(timeout=grace)
                    break
                except subprocess.TimeoutExpired:
                    continue
            return 124
    return 128 - code if code < 0 else code


class ArtifactError(Exception):
    """The build's files could not be packed or delivered; the message is one line."""


def _one_line(text, limit=300):
    text = re.sub(r'(://)[^/@\s]+@', r'\1', ' '.join(str(text or '').split()))   # never echo credentials of a URL
    return text if len(text) <= limit else text[:limit - 3] + '...'


def _expand(patterns, cwd):
    """Sorted, deduplicated [(name, relative path, real path)] of the regular files the patterns match in the checkout."""
    root = os.path.realpath(cwd)
    found = {}
    for pattern in patterns:
        if not isinstance(pattern, str) or not pattern or os.path.isabs(pattern) or '..' in pattern.split('/'):
            raise ArtifactError(f'artifact pattern {pattern!r} must be relative and stay inside the checkout')
        matched = False
        for hit in sorted(glob.glob(os.path.join(glob.escape(root), pattern), recursive=True)):
            real = os.path.realpath(hit)
            if real != root and not real.startswith(root + os.sep):
                raise ArtifactError(f'{pattern}: a match resolves outside the checkout')
            if not os.path.isfile(real):
                continue
            matched = True
            found[os.path.relpath(hit, root)] = real
        if not matched:
            raise ArtifactError(f'no file matches {pattern}')
    files = sorted(((os.path.basename(rel), rel, real) for rel, real in found.items()))
    names = [name for name, _, _ in files]
    for name in sorted(set(names)):
        if names.count(name) > 1:
            raise ArtifactError(f'two files are named {name}: artifacts are stored by name')
    return files


def pack_artifacts(req, cwd, out):
    """Pack the files `req['artifacts']` matches under `cwd` into `out` (parts and manifest.json); return the manifest."""
    files = _expand(req.get('artifacts') or [], cwd)
    cap = int(float(req.get('max_mb') or 300) * 1024 * 1024)
    total = sum(os.path.getsize(real) for _, _, real in files)
    if total > cap:
        raise ArtifactError(f'the files add up to {total} bytes, over max_mb ({req.get("max_mb") or 300})')
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    entries = []
    for name, rel, real in files:
        digest = hashlib.sha256()
        size = 0
        parts = 0
        with open(real, 'rb') as source:
            while True:
                chunk_len = 0
                parts += 1
                if parts > 99:
                    raise ArtifactError(f'{name} needs more than 99 parts')
                with open(os.path.join(out, '%s.part.%02d' % (name, parts)), 'wb') as part:
                    while chunk_len < PART_BYTES:
                        block = source.read(min(1024 * 1024, PART_BYTES - chunk_len))
                        if not block:
                            break
                        part.write(block)
                        digest.update(block)
                        chunk_len += len(block)
                size += chunk_len
                if chunk_len < PART_BYTES:
                    break
        if parts > 1 and chunk_len == 0:      # a size that is an exact multiple leaves one empty trailing part
            os.remove(os.path.join(out, '%s.part.%02d' % (name, parts)))
            parts -= 1
        entries.append({'name': name, 'path': rel, 'bytes': size, 'sha256': digest.hexdigest(), 'parts': parts})
    manifest = {'version': 1, 'run': req['run'], 'target': req.get('target'), 'commit': req.get('sha'),
                'tree': req.get('tree'), 'files': entries}
    with open(os.path.join(out, 'manifest.json'), 'w', encoding='utf-8') as handle:
        json.dump(manifest, handle, indent=1)
    return manifest


def _git(args, cwd, check=True):
    done = subprocess.run(['git', *args], cwd=cwd, capture_output=True, text=True, timeout=600)
    if check and done.returncode != 0:
        raise ArtifactError(_one_line('git %s failed: %s' % (args[0], done.stderr or done.stdout)))
    return done


def publish_artifacts(req, out, cwd):
    """Push `out` as one orphan commit to cloud-artifacts/<run> of the checkout's origin; return the result fields."""
    try:
        with open(os.path.join(out, 'manifest.json'), encoding='utf-8') as handle:
            manifest = json.load(handle)
    except (OSError, ValueError) as error:
        raise ArtifactError(_one_line(f'no manifest to publish: {error}'))
    branch = ARTIFACT_BRANCH % req['run']
    origin = _git(['remote', 'get-url', 'origin'], cwd).stdout.strip()
    git_dir = os.path.join(out, '.git')
    try:
        _git(['init', '-q'], out)
        done = _git(['var', 'GIT_AUTHOR_IDENT'], out, check=False)
        if done.returncode != 0 or not done.stdout.strip():
            raise ArtifactError('no git identity is configured for the commit of the artifacts')
        if ASSISTANT_IDENT.search(done.stdout):
            raise ArtifactError('the git identity of the artifacts commit is the assistant\'s: the identity must be the developer\'s')
        _git(['add', '-A', '-f'], out)
        _git(['-c', 'commit.gpgsign=false', 'commit', '-q', '-m', f'cloud-artifacts {req["run"]}'], out)
        commit = _git(['rev-parse', 'HEAD'], out).stdout.strip()
        last = ''
        for attempt in range(PUSH_ATTEMPTS):
            if attempt and PUSH_RETRY_S:
                time.sleep(PUSH_RETRY_S)
            done = _git(['push', '-q', origin, f'HEAD:refs/heads/{branch}'], out, check=False)
            if done.returncode == 0:
                break
            last = done.stderr or done.stdout
        else:
            raise ArtifactError(_one_line(f'push of {branch} failed {PUSH_ATTEMPTS} times: {last}'))
    except subprocess.TimeoutExpired:
        raise ArtifactError('git timed out while publishing the artifacts')
    finally:
        shutil.rmtree(git_dir, ignore_errors=True)
    return {'artifact_branch': branch, 'artifacts_commit': commit,
            'artifacts': [{'name': f['name'], 'bytes': f['bytes'], 'sha256': f['sha256']} for f in manifest['files']]}


def deliver_artifacts(req, cwd, base):
    """Pack and publish; return the fields to add to the result. A failure is {'artifacts_error': ..., 'exit': 96}."""
    try:
        out = base + '.artifacts'
        pack_artifacts(req, cwd, out)
        return publish_artifacts(req, out, cwd)
    except ArtifactError as error:
        return {'artifacts_error': str(error), 'exit': 96}
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        return {'artifacts_error': _one_line(f'{type(error).__name__}: {error}'), 'exit': 96}


def cpu_ticks():
    """The processor time of the whole machine since it started (the `cpu` line of /proc/stat), or None."""
    try:
        with open('/proc/stat', encoding='utf-8') as fh:
            return [int(n) for n in fh.readline().split()[1:]]
    except (OSError, ValueError):
        return None


def cpu_model():
    try:
        with open('/proc/cpuinfo', encoding='utf-8') as fh:
            return next((line.split(':', 1)[1].strip() for line in fh if line.startswith('model name')), None)
    except OSError:
        return None


def cpu_shares(before, after):
    """What part of the processor was working between two `cpu_ticks`, and what part the host gave to somebody else: a slow
    run with a low `busy_pct` waits for something, and one with a high `taken_pct` had less machine than its cores say."""
    if not before or not after or len(before) < 8 or len(after) < 8:
        return {}
    user, nice, system, idle, iowait, irq, softirq, steal = (b - a for a, b in zip(before[:8], after[:8]))
    total = user + nice + system + idle + iowait + irq + softirq + steal
    if total <= 0:
        return {}
    return {'busy_pct': round(100 * (user + nice + system + irq + softirq) / total), 'taken_pct': round(100 * steal / total)}


def cmd_run(request_path):
    with open(request_path, encoding='utf-8') as fh:
        req = json.load(fh)
    rid = req['run']
    base = os.path.join(TMP, rid)
    hooks = install(base + '.hooks')
    results = base + '.results'
    os.makedirs(results, exist_ok=True)
    cwd = os.getcwd()
    timeout_s = float(req.get('timeout_min') or 60) * 60
    started, ticks = time.time(), cpu_ticks()
    code = run_command(req['command'], hook_env(os.environ, hooks, results), cwd, base + '.log', timeout_s)
    finished = time.time()
    machine = dict({'model': cpu_model()}, **cpu_shares(ticks, cpu_ticks()))
    lines, source = collect(results, started, cwd, req.get('junit'), skip=(hooks, results))
    tests_file = None
    if lines:
        with open(base + '.tests.tsv', 'w', encoding='utf-8') as fh:
            fh.writelines(outcome + '\t' + ident + '\n' for outcome, ident in lines[:MAX_LINES])
        tests_file = f'runs/{rid}.tests.tsv'
    result = {'run': rid, 'exit': code, 'duration_s': int(round(finished - started)), 'cores': os.cpu_count(),
              'machine': machine, 'tests_file': tests_file, 'tests_counts': counts_of(lines) if lines else None, 'tests_source': source,
              'log': base + '.log'}
    if code == 0 and req.get('artifacts'):
        result.update(deliver_artifacts(req, cwd, base))
    with open(base + '.result.json', 'w', encoding='utf-8') as fh:
        json.dump(result, fh)
    print(json.dumps(result))
    return 0

# ------------------------------------------------------------------------------------------------------- redaction
# The results branch is public and the output of a test run can print commit authors, git config, hosts or paths of the
# machine it ran on. These patterns are generic on purpose (the runner cannot read the developer's own denylist).

EMAIL_RE = re.compile(r'[A-Za-z0-9._%+-]+@(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}')
IPV4_RE = re.compile(r'(?<![\w.])(?:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(?!\w|\.\d)')
IPV6_RE = re.compile(r'(?<![\w:.])(?:[0-9A-Fa-f]{0,4}:){2,7}[0-9A-Fa-f]{0,4}(?![\w:])')
HOME_RE = re.compile(r'(?<![\w./~-])/(?:home|Users)/(?!<user>)[^/\s:\'"]+(?=/|\s|:|\'|"|$)', re.IGNORECASE)

# What scripts/privacy-check.py reports, copied here because the runner cannot read the repository's pattern file; a test
# fails when a copy and the pattern file differ. Whatever it flags that the patterns above leave behind is redacted by
# the second passes below: a home directory that is not at the start of a path (glued to a progress line or nested in
# another directory) and an address that is not a global one (CGNAT, benchmarking, reserved, out of range, leading zeros).
SCANNED_HOME_RE = re.compile(r'/(?:home|Users)/(?!user\b|USER\b|runner\b|<|\$|\{|\*)[A-Za-z_][\w.-]*', re.IGNORECASE)
SCANNED_IPV4_RE = re.compile(r'(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])', re.IGNORECASE)
SCANNED_IPV4_ALLOW = tuple(re.compile(a, re.IGNORECASE) for a in (
    r'^(?:0|10|127)\.', r'^169\.254\.', r'^172\.(?:1[6-9]|2\d|3[01])\.', r'^192\.168\.', r'^192\.0\.2\.',
    r'^198\.51\.100\.', r'^203\.0\.113\.', r'^255\.'))


def _public_ip(match):
    """`<ip>` for a global address; anything else (private, loopback, link-local, documentation, not an address) stays."""
    text = match.group(0)
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        return text
    return '<ip>' if address.is_global else text


def _scanned_ip(match):
    """`<ip>` for a dotted quad the scanner flags (no private, loopback, documentation or broadcast prefix)."""
    text = match.group(0)
    return text if any(a.search(text) for a in SCANNED_IPV4_ALLOW) else '<ip>'


def _nested_home(match):
    """A home directory that does not start a path keeps its surroundings and loses only the user: `/home/<user>`."""
    return match.group(0)[:match.group(0).index('/', 1) + 1] + '<user>'


def _redact_once(text):
    text = EMAIL_RE.sub('<email>', text)
    text = IPV6_RE.sub(_public_ip, text)
    text = IPV4_RE.sub(_public_ip, text)
    text = SCANNED_IPV4_RE.sub(_scanned_ip, text)
    text = HOME_RE.sub('~', text)
    return SCANNED_HOME_RE.sub(_nested_home, text)


def redact_text(text):
    """Email addresses -> <email>, public IP addresses -> <ip>, /home/<user> and /Users/<user> -> ~ (at the start of a
    path) or /home/<user> (inside one, e.g. /tmp/x/home/<name>/y). Deterministic. The passes repeat until nothing
    changes (a placeholder can end up next to text that now matches, as in an address followed by `::7`), so redacting
    a redacted text changes nothing."""
    for _ in range(8):
        again = _redact_once(text)
        if again == text:
            break
        text = again
    return text


def redact_value(value):
    """`value` (parsed JSON) with every string, in lists and objects, redacted; keys and other types are kept."""
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, list):
        return [redact_value(item) for item in value]
    if isinstance(value, dict):
        return {key: redact_value(item) for key, item in value.items()}
    return value


# Top-level fields a later step compares with something else (the run's identity, the delivered files the manifest
# lists): left as they are, so redacting a result can never break a check.
KEEP_FIELDS = ('run', 'sha', 'tree', 'suite', 'tests_file', 'finished_at', 'artifact_branch', 'artifacts_commit', 'artifacts')


def redact_result(result):
    """A result (the parsed `runs/<run>.json`) with every free-text field redacted: log_tail, summary, failures and any
    other string, except the KEEP_FIELDS. Anything that is not an object is redacted as a plain value."""
    if not isinstance(result, dict):
        return redact_value(result)
    return {key: (item if key in KEEP_FIELDS else redact_value(item)) for key, item in result.items()}


def redact_file(source, target):
    """Write the redacted copy of `source` to `target` (a `.json` file as JSON, any other one as text)."""
    with open(source, encoding='utf-8', errors='replace') as fh:
        text = fh.read()
    if source.endswith('.json'):
        out = json.dumps(redact_result(json.loads(text)), ensure_ascii=False, indent=1) + '\n'
    else:
        out = redact_text(text)
    os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
    with open(target, 'w', encoding='utf-8') as fh:
        fh.write(out)


def main(argv):
    if len(argv) == 2 and argv[0] == 'run':
        return cmd_run(argv[1])
    if len(argv) == 2 and argv[0] == 'install':
        print(install(argv[1]))
        return 0
    if len(argv) == 3 and argv[0] == 'redact':
        try:
            redact_file(argv[1], argv[2])
        except (OSError, ValueError) as error:
            print(f'redact failed: {error}', file=sys.stderr)
            return 1
        return 0
    print('usage: cloud-tests-kit.py run <request.json> | install <dir> | redact <in> <out>', file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
