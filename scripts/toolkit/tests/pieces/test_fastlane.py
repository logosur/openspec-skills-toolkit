"""Tests of `stores fastlane`: global/scripts/lib/access/fastlane_policy.py, fastlane_run.py and the command.

No real fastlane can be reached: every process that could start one gets a PATH that holds only a fake `fastlane` (or
nothing), written by the test. The fake records what it received next to its own file, because the environment
allow-list drops any variable that would tell it where. Every test has its own temporary HOME, config directory,
override directory and cache; all names are invented and keys are generated for the run.
"""
import base64
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT

LIB = str(REPO_ROOT / 'global/scripts/lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from access import fastlane_policy as policy, fastlane_run as runner, store_selftest  # noqa: E402

PEM_MARK = '-----%s PRIVATE KEY-----'    # filled at run time: a key header written out is a privacy finding
STORES = str(REPO_ROOT / 'global/scripts/stores')

# The fake. Its first statement leaves the "it started" marker; then it records what it was given and does what
# `mode.json` next to it says.
FAKE_FASTLANE = """#!{python} -I
import os
here = os.path.dirname(os.path.realpath(__file__))
with open(os.path.join(here, 'started'), 'a') as marker:
    marker.write('x')
import json, signal, stat, subprocess, sys, time
try:
    with open(os.path.join(here, 'mode.json')) as handle:
        mode = json.load(handle)
except FileNotFoundError:
    mode = {{}}
cwd = os.getcwd()
null = os.stat(os.devnull)
call = {{'argv': sys.argv[1:], 'self': os.path.abspath(__file__), 'env': dict(os.environ), 'cwd': cwd,
        'cwd_files': os.listdir(cwd), 'cwd_mode': stat.S_IMODE(os.stat(cwd).st_mode),
        'parent_files': os.listdir(os.path.dirname(cwd)),
        'parent_mode': stat.S_IMODE(os.stat(os.path.dirname(cwd)).st_mode),
        'stdin_is_null': os.fstat(0).st_rdev == null.st_rdev and stat.S_ISCHR(os.fstat(0).st_mode),
        'stdin': sys.stdin.read(), 'pid': os.getpid(), 'pgid': os.getpgid(0), 'sid': os.getsid(0)}}
call['tmp_files'] = [os.path.join(top, name) for top, _, names in os.walk(os.environ.get('TMPDIR') or '/nonexistent')
                     for name in names]
key_path = os.environ.get('APP_STORE_CONNECT_API_KEY_PATH')
if key_path:
    with open(key_path) as handle:
        call['key_file'] = {{'text': handle.read(), 'mode': stat.S_IMODE(os.stat(key_path).st_mode),
                            'dir_mode': stat.S_IMODE(os.stat(os.path.dirname(key_path)).st_mode)}}
if mode.get('child'):
    child = subprocess.Popen([sys.executable, '-I', '-c', 'import time; time.sleep(60)'],
                             stdout=None if mode['child'] == 'holds_output' else subprocess.DEVNULL)
    call['child_pid'] = child.pid
with open(os.path.join(here, 'calls.jsonl'), 'a') as handle:
    handle.write(json.dumps(call) + '\\n')
if sys.argv[1:] == ['--version'] and 'version' in mode:
    sys.stdout.write(mode['version'])
for path in mode.get('cat', []):
    with open(os.environ.get(path[1:], '') if path.startswith('$') else path) as handle:
        sys.stdout.write(handle.read())
sys.stdout.write(mode.get('print', ''))
sys.stdout.flush()
time.sleep(mode.get('sleep', 0))
sys.exit(mode.get('exit', 0))
"""


class FakeCase(unittest.TestCase):
    """A temporary directory with a `bin` that holds only the fake fastlane."""

    def setUp(self):
        self.root = Path(os.path.realpath(tempfile.mkdtemp(prefix='fastlane-test-')))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.bin = self.root / 'bin'
        self.home = self.root / 'home'
        self.tmp = self.root / 'tmp'
        for directory in (self.bin, self.home, self.tmp):
            directory.mkdir()
        self.fake = self.install_fake(self.bin)
        previous = tempfile.tempdir
        self.addCleanup(setattr, tempfile, 'tempdir', previous)
        tempfile.tempdir = str(self.tmp)      # what the code under test creates lands where the test can look

    def install_fake(self, directory):
        path = Path(directory) / 'fastlane'
        path.write_text(FAKE_FASTLANE.format(python=sys.executable))
        path.chmod(0o755)
        return str(path)

    def mode(self, **mode):
        (self.bin / 'mode.json').write_text(json.dumps(mode))

    def calls(self):
        record = self.bin / 'calls.jsonl'
        return [json.loads(line) for line in record.read_text().splitlines()] if record.exists() else []

    def only_call(self):
        calls = self.calls()
        self.assertEqual(len(calls), 1, calls)
        return calls[0]

    def assert_never_started(self):
        self.assertFalse((self.bin / 'started').exists(), 'the fake fastlane was started')
        self.assertEqual(self.calls(), [])

    def forget_calls(self):
        for name in ('started', 'calls.jsonl'):
            (self.bin / name).unlink(missing_ok=True)

    def environ(self, **extra):
        return {'PATH': str(self.bin), 'HOME': str(self.home), 'TMPDIR': str(self.tmp), **extra}

    def assert_nothing_left(self):
        self.assertEqual(os.listdir(self.tmp), [], 'a private directory or file was left behind')

AAB = 'aab:app.aab'
UPLOAD = ['upload', 'track:beta', AAB]

# Every refused request of the specification: the words after the app.
REFUSED_REQUESTS = (
    ['upload', 'track:production', AAB],
    ['upload', AAB],
    ['promote', 'from:internal', 'to:production', 'version_code:3'],
    ['promote', 'from:production', 'to:beta', 'version_code:3'],
    UPLOAD + ['rollout:0.5'],
    UPLOAD + ['release_status:inProgress'],
    UPLOAD + ['release_status:halted'],
    ['supply', 'track:production'],
    ['deliver'],
    ['upload_to_app_store', 'submit_for_review:true'],
    ['upload_to_play_store', 'track:production'],
    ['upload_to_testflight'],
    ['pilot'],
    ['precheck'],
    ['run', 'upload_to_play_store'],
    ['release'],
    ['lane', 'check_metadata'],
    # look-alikes of the valid request, and options smuggled into it
    ['upload', 'track:Production', AAB],
    ['upload', 'track:wear:internal', AAB],
    ['upload', 'track:qa-team', AAB],
    UPLOAD + ['track:internal'],
    UPLOAD + ['track:beta'],
    UPLOAD + [AAB],
    UPLOAD + ['--track', 'production'],
    UPLOAD + ['--track=production'],
    UPLOAD + ['-v'],
    UPLOAD + ['track_promote_to:production'],
    UPLOAD + ['track_promote_force:true'],
    UPLOAD + ['changes_not_sent_for_review:false'],
    UPLOAD + ['package_name:com.example.other'],
    UPLOAD + ['json_key:/x'],
    UPLOAD + ['json_key_data:x'],
    UPLOAD + ['root_url:x'],
    UPLOAD + ['metadata_path:/x'],
    UPLOAD + ['validate_only:true'],
    UPLOAD + ['skip_upload_metadata:false'],
    UPLOAD + ['apk:app.apk'],
    UPLOAD + ['production'],
    UPLOAD + [''],
    # exact names only
    ['Upload', 'track:beta', AAB],
    ['upload ', 'track:beta', AAB],
    ['up', 'track:beta', AAB],
    ['upload\n', 'track:beta', AAB],
    ['', 'track:beta', AAB],
    ['upload', 'Track:beta', AAB],
    ['upload', 'tracks:beta', AAB],
    ['upload', ' track:beta', AAB],
    ['upload', 'track=beta', AAB],
    # missing, extra and same
    ['upload', 'track:beta'],
    ['upload', 'track:beta', 'mapping:m.txt'],
    ['promote', 'from:internal', 'to:alpha'],
    ['promote', 'from:internal', 'version_code:3'],
    ['promote', 'to:alpha', 'version_code:3'],
    ['promote', 'from:beta', 'to:beta', 'version_code:3'],
    ['promote', 'from:internal', 'to:alpha', 'version_code:3', 'track:beta'],
    ['track_version_codes'],
    ['track_release_names', 'track:wear:production'],
    ['track_version_codes', 'track:production', 'package_name:com.example.other'],
    ['testflight_build_number', 'track:internal'],
    ['app_store_build_number', 'app_identifier:com.example.other'],
)

# Every refused value of the specification: the words after the app.
REFUSED_VALUES = (
    ['upload', 'track:beta\n', AAB],
    ['upload', 'track:', AAB],
    ['upload', 'track: beta', AAB],
    ['upload', 'track:beta ', AAB],
    ['upload', 'track:be\x00ta', AAB],
    ['upload', 'track:beta\x1b', AAB],
    ['upload', 'track:beta', 'aab:'],
    ['upload', 'track:beta', 'aab:my app.aab'],
    ['upload', 'track:beta', 'aab:app.aab\n'],
    ['upload', 'track:beta', 'aab:app\x00.aab'],
    ['upload', 'track:beta', 'aab:app\x1b[0m.aab'],
    ['upload', 'track:beta', 'aab:app\x7f.aab'],
    ['upload', 'track:beta', 'aab:app\x85.aab'],
    ['upload', 'track:beta', 'aab:app .aab'],
    UPLOAD + ['mapping:'],
    UPLOAD + ['release_status:'],
    UPLOAD + ['release_status:Completed'],
    UPLOAD + ['release_status:draft\n'],
    ['promote', 'from:internal', 'to:alpha', 'version_code:7\n'],
    ['promote', 'from:internal', 'to:alpha', 'version_code:٧'],
    ['promote', 'from:internal', 'to:alpha', 'version_code:７'],
    ['promote', 'from:internal', 'to:alpha', 'version_code:²'],
    ['promote', 'from:internal', 'to:alpha', 'version_code:-7'],
    ['promote', 'from:internal', 'to:alpha', 'version_code:+7'],
    ['promote', 'from:internal', 'to:alpha', 'version_code:7.0'],
    ['promote', 'from:internal', 'to:alpha', 'version_code:7,8'],
    ['promote', 'from:internal', 'to:alpha', 'version_code:1_000'],
    ['promote', 'from:internal\n', 'to:alpha', 'version_code:7'],
    ['promote', 'from:internal', 'to:Alpha', 'version_code:7'],
)


class PolicyRefusals(unittest.TestCase):
    """3.1: parsing rules and refusals (design D8)."""

    def test_every_refused_request(self):
        for words in REFUSED_REQUESTS + REFUSED_VALUES:
            with self.subTest(words=words), self.assertRaises(policy.Refused):
                policy.parse(['demo', *words])

    def test_an_option_is_refused_wherever_it_stands_even_with_too_few_words(self):
        for words in (['--help'], ['-x'], ['demo', '--help'], ['--app=demo', *UPLOAD], ['demo', '-', 'x']):
            with self.subTest(words=words), self.assertRaises(policy.Refused):
                policy.parse(words)

    def test_too_few_words_is_a_usage_error_not_a_refusal(self):
        for words in ([], ['demo'], ['deliver']):
            with self.subTest(words=words), self.assertRaises(policy.Usage):
                policy.parse(words)

    def test_the_message_names_what_was_refused(self):
        with self.assertRaises(policy.Refused) as ctx:
            policy.parse(['demo', 'upload', 'track:production', AAB])
        self.assertIn('track:production', str(ctx.exception))
        with self.assertRaises(policy.Refused) as ctx:
            policy.parse(['demo', 'lane', 'check_metadata'])
        self.assertIn('lane', str(ctx.exception))

    def test_the_accepted_sets_are_exact(self):
        self.assertEqual(set(policy.OPERATIONS), {'track_version_codes', 'track_release_names', 'upload', 'promote',
                                                  'testflight_build_number', 'app_store_build_number'})
        self.assertEqual(policy.TESTING_TRACKS, {'internal', 'alpha', 'beta'})
        self.assertEqual(policy.READ_TRACKS, {'internal', 'alpha', 'beta', 'production'})
        self.assertEqual(policy.RELEASE_STATUSES, {'completed', 'draft'})

    def test_valid_requests_parse_and_only_the_first_colon_splits(self):
        request = policy.parse(['demo', 'upload', 'track:beta', 'aab:a:b.aab'])
        self.assertEqual(request, ('demo', 'upload', 'play', {'track': 'beta', 'aab': 'a:b.aab'}))
        self.assertEqual(policy.parse(['demo', 'promote', 'version_code:7', 'to:alpha', 'from:internal']).values,
                         {'from': 'internal', 'to': 'alpha', 'version_code': '7'})
        for track in ('internal', 'alpha', 'beta', 'production'):
            self.assertEqual(policy.parse(['demo', 'track_release_names', f'track:{track}']).values, {'track': track})
        self.assertEqual(policy.parse(['phone', 'testflight_build_number']).provider, 'ios')

    def test_application_ids_are_dotted_identifiers(self):
        for good in ('com.example.app', 'com.example.my-app', 'a.b', 'com.example.app_2'):
            self.assertTrue(policy.valid_app_id(good), good)
        for bad in ('', 'app', '1com.example', '.com.example', 'com..example', 'com.example.', 'com.example.app\n',
                    'com.example app', '-com.example', 'com.example/app', 'com.exāmple', 'com.example.٧',
                    None, 12, ['com.example.app']):
            self.assertFalse(policy.valid_app_id(bad), bad)

ID = 'com.example.app'
SKIP_LISTING = ['--skip_upload_metadata', 'true', '--skip_upload_changelogs', 'true',
                '--skip_upload_images', 'true', '--skip_upload_screenshots', 'true']


def upload_argv(track, kind, path, status='completed'):
    """The exact list design D8 gives for an upload, written out here and not taken from the code under test."""
    return ['supply', '--package_name', ID, '--track', track, f'--{kind}', path, '--release_status', status,
            '--skip_upload_aab', 'false' if kind == 'aab' else 'true',
            '--skip_upload_apk', 'false' if kind == 'apk' else 'true', *SKIP_LISTING]


def promote_argv(source, target, code, status='completed'):
    return ['supply', '--package_name', ID, '--track', source, '--track_promote_to', target, '--version_code', code,
            '--track_promote_release_status', status, '--skip_upload_aab', 'true', '--skip_upload_apk', 'true',
            *SKIP_LISTING]


class PolicyArguments(unittest.TestCase):
    """3.2: the argument list of each of the six operations."""

    def argv(self, *words, files=None):
        return policy.arguments(policy.parse(['demo', *words]), ID, files or {})

    def test_play_reads(self):
        for track in ('internal', 'alpha', 'beta', 'production'):
            self.assertEqual(self.argv('track_version_codes', f'track:{track}'),
                             ['run', 'google_play_track_version_codes', f'package_name:{ID}', f'track:{track}'])
            self.assertEqual(self.argv('track_release_names', f'track:{track}'),
                             ['run', 'google_play_track_release_names', f'package_name:{ID}', f'track:{track}'])

    def test_upload_of_an_app_bundle(self):
        self.assertEqual(self.argv('upload', 'track:beta', 'aab:app.aab', files={'aab': '/w/app.aab'}),
                         upload_argv('beta', 'aab', '/w/app.aab'))

    def test_upload_of_an_apk_with_a_mapping_as_a_draft(self):
        got = self.argv('upload', 'mapping:m.txt', 'release_status:draft', 'apk:a.apk', 'track:internal',
                        files={'apk': '/w/a.apk', 'mapping': '/w/m.txt'})
        self.assertEqual(got, upload_argv('internal', 'apk', '/w/a.apk', 'draft') + ['--mapping', '/w/m.txt'])

    def test_promotion(self):
        self.assertEqual(self.argv('promote', 'from:internal', 'to:alpha', 'version_code:7'),
                         promote_argv('internal', 'alpha', '7'))
        self.assertEqual(self.argv('promote', 'from:beta', 'to:internal', 'version_code:12', 'release_status:draft'),
                         promote_argv('beta', 'internal', '12', 'draft'))

    def test_ios_reads(self):
        self.assertEqual(self.argv('testflight_build_number'),
                         ['run', 'latest_testflight_build_number', f'app_identifier:{ID}'])
        self.assertEqual(self.argv('app_store_build_number'),
                         ['run', 'app_store_build_number', f'app_identifier:{ID}'])

    def test_no_write_names_production_or_uploads_the_listing(self):
        tracks = sorted(policy.TESTING_TRACKS)
        written = [self.argv('upload', f'track:{t}', 'aab:app.aab', files={'aab': '/w/app.aab'}) for t in tracks]
        written += [self.argv('promote', f'from:{a}', f'to:{b}', 'version_code:1')
                    for a in tracks for b in tracks if a != b]
        for argv in written:
            self.assertNotIn('production', argv)
            self.assertIn(argv[argv.index('--track') + 1], policy.TESTING_TRACKS)
            for flag in SKIP_LISTING[::2]:
                self.assertEqual(argv[argv.index(flag) + 1], 'true', argv)

    def test_an_operation_without_a_list_is_refused(self):
        with self.assertRaises(policy.Refused):
            policy.arguments(policy.Request('demo', 'release', 'play', {}), ID, {})

HOSTILE = {'SUPPLY_TRACK': 'production', 'SUPPLY_TRACK_PROMOTE_TO': 'production', 'DELIVER_SUBMIT_FOR_REVIEW': 'true',
           'FASTLANE_SESSION': 'x', 'FASTLANE_USER': 'x', 'RUBYOPT': '-rx', 'RUBYLIB': '/x', 'BUNDLE_GEMFILE': '/x',
           'SPACESHIP_DEBUG': '1', 'APP_STORE_CONNECT_API_KEY_PATH': '/x', 'PILOT_USERNAME': 'x',
           'SUPPLY_JSON_KEY': '/x', 'PYTHONPATH': '/x', 'RBENV_VERSION': 'x', 'UNLISTED': 'x'}
KEPT = {'USER': 'demo', 'LOGNAME': 'demo', 'SHELL': '/bin/sh', 'LANGUAGE': 'en', 'TERM': 'dumb', 'TZ': 'UTC',
        'GEM_HOME': '/g', 'GEM_PATH': '/g', 'RBENV_ROOT': '/r', 'ASDF_DIR': '/a', 'ASDF_DATA_DIR': '/a',
        'JAVA_HOME': '/j', 'ANDROID_HOME': '/s', 'ANDROID_SDK_ROOT': '/s', 'XDG_RUNTIME_DIR': '/x',
        'SSL_CERT_FILE': '/c', 'SSL_CERT_DIR': '/c', 'http_proxy': 'http://127.0.0.1:1', 'HTTPS_PROXY': 'x',
        'https_proxy': 'x', 'HTTP_PROXY': 'x', 'no_proxy': 'x', 'NO_PROXY': 'x', 'LC_ALL': 'C.UTF-8',
        'LC_TIME': 'C.UTF-8', 'LANG': 'C.UTF-8'}
ADDED = {'FASTLANE_SKIP_UPDATE_CHECK', 'FASTLANE_OPT_OUT_USAGE', 'FASTLANE_HIDE_CHANGELOG', 'FASTLANE_DISABLE_COLORS'}


class Isolation(FakeCase):
    """3.3: private working directory, environment allow-list, binary resolution, closed stdin (design D9)."""

    def hostile_directory(self):
        project = self.root / 'project'
        (project / 'fastlane').mkdir(parents=True)
        (project / 'relative-bin').mkdir()
        for name in ('fastlane/Fastfile', 'Supplyfile', '.env'):
            (project / name).write_text('SUPPLY_TRACK=production\n')
        self.install_fake(project / 'relative-bin')
        previous = os.getcwd()
        os.chdir(project)
        self.addCleanup(os.chdir, previous)
        return project

    def test_hostile_surroundings(self):
        project = self.hostile_directory()
        # relative entries first: the empty one, `.`, and one that holds a fastlane
        path = os.pathsep.join(['', '.', 'relative-bin', str(self.bin)])
        environ = self.environ(**HOSTILE, **KEPT)
        environ['PATH'] = path
        binary = runner.find_binary(environ)
        self.assertEqual(binary, self.fake)
        result = runner.run(binary, ['supply', '--track', 'beta'], environ)
        self.assertEqual(result.status, 0, result.output)
        call = self.only_call()
        self.assertEqual(call['argv'], ['supply', '--track', 'beta'])
        self.assertEqual(call['self'], self.fake)
        self.assertFalse((project / 'relative-bin' / 'started').exists())
        self.assertEqual(call['cwd_files'], [])
        self.assertEqual(call['parent_files'], [os.path.basename(call['cwd'])])
        self.assertEqual((call['cwd_mode'], call['parent_mode']), (0o700, 0o700))
        self.assertNotIn(str(project), call['cwd'])
        self.assertFalse(os.path.exists(os.path.dirname(call['cwd'])), 'the directory is gone')
        self.assert_nothing_left()
        env = call['env']
        for name in HOSTILE:
            self.assertNotIn(name, env)
        self.assertEqual(env['PATH'], str(self.bin))
        self.assertEqual(env, {**KEPT, 'PATH': str(self.bin), 'HOME': str(self.home), 'TMPDIR': str(self.tmp),
                               **{name: '1' for name in ADDED}})

    def test_the_credential_variable_is_added(self):
        environ = self.environ(SUPPLY_JSON_KEY='/theirs')
        runner.run(self.fake, [], environ, {'SUPPLY_JSON_KEY': '/mine'})
        self.assertEqual(self.only_call()['env']['SUPPLY_JSON_KEY'], '/mine')

    def test_a_utf8_locale_is_set_when_there_is_none(self):
        for locale in ({}, {'LANG': 'C'}, {'LC_ALL': 'POSIX', 'LANG': 'en_US.UTF-8'}):
            env = runner.child_environment(self.environ(**locale))
            self.assertEqual((env['LANG'], env['LC_ALL']), ('en_US.UTF-8', 'en_US.UTF-8'), locale)
        env = runner.child_environment(self.environ(LANG='es_ES.utf8'))
        self.assertEqual((env['LANG'], env.get('LC_ALL')), ('es_ES.utf8', None))

    def test_stdin_is_closed(self):
        runner.run(self.fake, [], self.environ())
        call = self.only_call()
        self.assertEqual((call['stdin'], call['stdin_is_null']), ('', True))

    def test_both_output_streams_are_captured(self):
        script = self.root / 'both'
        script.write_text(f'#!{sys.executable} -I\nimport sys\nprint("out", flush=True)\nprint("err", file=sys.stderr)\n')
        script.chmod(0o755)
        self.assertEqual(runner.run(str(script), [], self.environ()).output.split(), ['out', 'err'])

    def test_only_an_executable_file_on_an_absolute_entry_is_found(self):
        empty = self.root / 'empty'
        (empty / 'fastlane').mkdir(parents=True)                       # a directory of that name
        plain = self.root / 'plain'
        plain.mkdir()
        (plain / 'fastlane').write_text('x')                           # not executable
        for path in ('', '.', 'bin', str(empty), str(plain), os.pathsep):
            self.assertIsNone(runner.find_binary({'PATH': path}), path)
        self.assertIsNone(runner.find_binary({}))
        self.assertEqual(runner.find_binary({'PATH': os.pathsep.join([str(empty), str(plain), str(self.bin)])}), self.fake)


def alive(pid):
    try:
        with open(f'/proc/{pid}/stat') as handle:
            return handle.read().rsplit(')', 1)[1].split()[0] != 'Z'
    except (FileNotFoundError, ProcessLookupError):
        return False


class ProcessCase(FakeCase):
    def wait_until(self, condition, what, seconds=10):
        limit = time.monotonic() + seconds
        while not condition():
            self.assertLess(time.monotonic(), limit, what)
            time.sleep(0.02)

    def assert_dead(self, call):
        for pid in (call['pid'], call.get('child_pid')):
            if pid:
                self.wait_until(lambda: not alive(pid), f'process {pid} survived')


# Runs `runner.run` in a process of its own, so a signal can be sent to it.
RUNNER_SCRIPT = """
import os, sys
sys.path.insert(0, sys.argv[1])
from access import fastlane_run
result = fastlane_run.run(sys.argv[2], [], os.environ, timeout=30)
print(result.stopped_by, result.timed_out, result.status)
"""


class Failures(ProcessCase):
    """3.4: process group, timeout and its setting, signals, absent binary, exit status."""

    def test_the_exit_status_of_fastlane_is_returned(self):
        self.mode(exit=7, print='boom\n')
        result = runner.run(self.fake, [], self.environ())
        self.assertEqual((result.status, result.output, result.timed_out, result.stopped_by), (7, 'boom\n', False, 0))
        self.assert_nothing_left()

    def test_it_runs_in_a_process_group_of_its_own(self):
        runner.run(self.fake, [], self.environ())
        call = self.only_call()
        self.assertEqual((call['pgid'], call['sid']), (call['pid'], call['pid']))
        self.assertNotEqual(call['pgid'], os.getpgid(0))

    def test_a_run_past_the_timeout_is_killed_with_its_group(self):
        self.mode(sleep=60, child=True, print='started\n')
        began = time.monotonic()
        result = runner.run(self.fake, [], self.environ(), timeout=1)
        self.assertLess(time.monotonic() - began, 20)
        self.assertTrue(result.timed_out)
        self.assertEqual(result.output, 'started\n')
        self.assertNotEqual(result.status, 0)
        call = self.only_call()
        self.assertIn('child_pid', call)
        self.assert_dead(call)
        self.assert_nothing_left()

    def test_nothing_it_started_survives_a_normal_end(self):
        for child in ('holds_output', 'detached_output'):
            self.forget_calls()
            self.mode(child=child, print='done\n')
            began = time.monotonic()
            result = runner.run(self.fake, [], self.environ(), timeout=40)
            self.assertLess(time.monotonic() - began, 20, child)
            self.assertEqual((result.status, result.output, result.timed_out), (0, 'done\n', False), child)
            self.assert_dead(self.only_call())

    def test_large_output_is_captured_whole(self):
        script = self.root / 'large'
        script.write_text(f'#!{sys.executable} -I\nfor n in range(50000):\n    print("line", n)\n')
        script.chmod(0o755)
        self.assertEqual(len(runner.run(str(script), [], self.environ()).output.splitlines()), 50000)

    def test_stop_signals_kill_the_group_and_leave_nothing(self):
        for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            with self.subTest(signal=number):
                self.forget_calls()
                self.mode(sleep=60, child=True)
                wrapper = subprocess.Popen([sys.executable, '-I', '-B', '-c', RUNNER_SCRIPT, LIB, self.fake],
                                           env=self.environ(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                self.addCleanup(wrapper.kill)
                self.wait_until(lambda: (self.bin / 'calls.jsonl').exists()
                                and (self.bin / 'calls.jsonl').read_text().endswith('\n'), 'the fake did not start')
                wrapper.send_signal(number)
                out, err = wrapper.communicate(timeout=20)
                self.assertEqual((wrapper.returncode, out.split()[:2]), (0, [str(int(number)), 'False']), err)
                call = self.only_call()
                self.assert_dead(call)
                self.assertFalse(os.path.exists(os.path.dirname(call['cwd'])))
                self.assert_nothing_left()

    def test_the_signal_handlers_are_restored(self):
        before = [signal.getsignal(n) for n in runner.STOP_SIGNALS]
        runner.run(self.fake, [], self.environ())
        self.assertEqual([signal.getsignal(n) for n in runner.STOP_SIGNALS], before)

    def test_an_absent_binary(self):
        self.assertIsNone(runner.find_binary({'PATH': str(self.home)}))
        with self.assertRaises(runner.NotStarted):
            runner.run(str(self.home / 'fastlane'), [], self.environ())
        self.assert_nothing_left()

    def test_the_timeout_setting(self):
        self.assertEqual(runner.timeout_seconds({'timeout_seconds': 1}), 1)
        self.assertEqual(runner.timeout_seconds({'timeout_seconds': 0.5}), 0.5)
        self.assertEqual(runner.timeout_seconds({'timeout_seconds': 10 ** 400}), runner.MAX_TIMEOUT)
        for section in ({}, None, [], 'x', {'timeout_seconds': 0}, {'timeout_seconds': -1}, {'timeout_seconds': True},
                        {'timeout_seconds': '5'}, {'timeout_seconds': None}, {'timeout_seconds': float('nan')},
                        {'timeout_seconds': float('inf')}, {'other': 5}):
            self.assertEqual(runner.timeout_seconds(section), 1800, section)


def body_lines(pem):
    return [line for line in pem.splitlines() if line and not line.startswith('-----')]


class KeyedClass:
    """Mixin: key pairs generated with openssl for the class."""

    @classmethod
    def setUpClass(cls):
        if shutil.which('openssl') is None:
            raise unittest.SkipTest('openssl is not installed')
        cls.keys_dir = tempfile.mkdtemp(prefix='fastlane-test-keys-')
        cls.addClassCleanup(shutil.rmtree, cls.keys_dir, True)
        cls.keys = store_selftest.generate_keys(cls.keys_dir)
        cls.google_json = Path(cls.keys.google_file).read_text()
        cls.google_pem = json.loads(cls.google_json)['private_key']
        cls.apple_pem = Path(cls.keys.apple_file).read_text()

    def assert_no_key(self, text, *pems):
        for pem in pems:
            lines = body_lines(pem)
            self.assertTrue(lines)
            for line in lines:
                if len(line) >= 8:
                    self.assertNotIn(line, text)
                    self.assertNotIn(line.replace('/', '\\/'), text)
            self.assertIsNone(re.search('-----' + '(BEGIN|END)[A-Z ]*PRIVATE KEY', text))


def made_up_pem(tail='Zq9='):
    """A key-shaped block of random lines whose last line is shorter than the 8 characters the line rule needs."""
    lines = [base64.b64encode(os.urandom(48)).decode() for _ in range(40)]
    return '\n'.join([PEM_MARK % 'BEGIN', *lines, tail, PEM_MARK % 'END']) + '\n'


class Redaction(KeyedClass, unittest.TestCase):
    """3.5: redaction, then the 60-line cut and control characters (design D11)."""

    def printed(self, text, *keys):
        lines, total = runner.clean_output(text, keys)
        return '\n'.join(lines), total

    def test_the_service_account_file_with_escaped_newlines(self):
        self.assertIn('\\n', self.google_json)
        for text in (self.google_json, f'debug: {self.google_json} end\n', self.google_json.replace('/', '\\/')):
            out, _total = self.printed(text, self.google_pem)
            self.assertIn('[redacted]', out)
            self.assert_no_key(out, self.google_pem)

    def test_the_decoded_key_with_real_newlines(self):
        for text in (self.google_pem, 'before\n' + self.google_pem.replace('\n', '\r\n') + 'after\n'):
            out, _total = self.printed(text, self.google_pem)
            self.assertIn('[redacted]', out)
            self.assert_no_key(out, self.google_pem)
            self.assertNotIn(body_lines(self.google_pem)[-1], out, 'the short last line goes with the block')

    def test_body_lines_alone_wherever_they_are_in_a_line(self):
        for line in body_lines(self.google_pem):
            if len(line) >= 8:
                for text in (f'x {line} y', f'>>{line}<<', line.replace('/', '\\/'), f'{line}\\n{line}'):
                    out, _total = self.printed(text, self.google_pem)
                    self.assertIn('[redacted]', out)
                    self.assertNotIn(line, out)

    def test_the_ios_key_and_the_json_file_made_from_it(self):
        document = json.dumps({'key_id': 'ABC', 'issuer_id': 'x', 'key': self.apple_pem})
        for text in (self.apple_pem, document, '\n'.join(body_lines(self.apple_pem))):
            out, _total = self.printed(text, self.apple_pem)
            self.assertIn('[redacted]', out)
            self.assert_no_key(out, self.apple_pem)

    def test_a_block_cut_by_the_line_limit(self):
        pem = made_up_pem()
        for keys in ((pem,), ()):                       # the block rule holds without knowing the key
            text = pem + ''.join(f'line {n}\n' for n in range(50))
            self.assertGreater(len(text.splitlines()) - 60, 1, 'the limit falls inside the block')
            out, total = self.printed(text, *keys)
            self.assertNotIn('Zq9=', out)
            self.assert_no_key(out, pem)
            self.assertEqual(total, 51, 'counted after the block became one line')

    def test_a_block_with_a_start_and_no_end_goes_to_the_end(self):
        pem = made_up_pem()
        cut = pem.split(PEM_MARK % 'END')[0]
        for text in ('before\n' + cut + 'tail of the output\n', 'before\n' + cut.replace('\n', '\\n') + ' tail'):
            out, _total = self.printed(text)
            self.assertEqual(out, 'before\n[redacted]')

    def test_text_around_two_blocks_stays(self):
        out, _total = self.printed(f'a\n{made_up_pem()}b\n{made_up_pem()}c\n')
        self.assertEqual(out, 'a\n[redacted]\nb\n[redacted]\nc')

    def test_the_last_60_lines_and_the_total(self):
        lines, total = runner.clean_output(''.join(f'\x1b[32mline {n}\x1b[0m\n' for n in range(200)))
        self.assertEqual((len(lines), total), (60, 200))
        self.assertEqual((lines[0], lines[-1]), ('?[32mline 140?[0m', '?[32mline 199?[0m'))

    def test_control_characters_are_replaced(self):
        lines, total = runner.clean_output('a\x00b\x07c\x1b\x7f\x9bd\te\rf\x0cg')
        self.assertEqual((lines, total), (['a?b?c???d\te', 'f', 'g'], 3))

    def test_output_without_key_material_is_unchanged(self):
        self.assertEqual(runner.clean_output('Result: [12, 13]\n', (self.google_pem,)), (['Result: [12, 13]'], 1))
        self.assertEqual(runner.clean_output(''), ([], 0))


class CommandCase(KeyedClass, ProcessCase):
    """`stores fastlane` as a subprocess, started from a project directory, with the fake as the only program on PATH."""

    def setUp(self):
        super().setUp()
        self.config_dir = self.root / 'config'
        self.project = self.root / 'my project'
        self.config_dir.mkdir()
        self.project.mkdir()
        for name in ('app.aab', 'app.apk', 'mapping.txt', 'a:b.aab'):
            (self.project / name).write_text('x')
        self.write_config()

    def document(self):
        return {'play': {'key_file': self.keys.google_file},
                'ios': {'key_id': store_selftest.KEY_ID, 'issuer_id': store_selftest.ISSUER_ID,
                        'key_file': self.keys.apple_file},
                'apps': {'demo': {'provider': 'play', 'id': ID}, 'phone': {'provider': 'ios', 'id': ID}}}

    def write_config(self, mutate=None, document=None, raw=None):
        document = self.document() if document is None else document
        if mutate:
            mutate(document)
        (self.config_dir / 'stores.json').write_text(raw if raw is not None else json.dumps(document))

    def environ(self, **extra):
        env = super().environ(CLAUDE_TOOLKIT_CONFIG_DIR=str(self.config_dir),
                              CLAUDE_TOOLKIT_OVERRIDE=str(self.root / 'override'),
                              XDG_CACHE_HOME=str(self.root / 'cache'), PYTHONDONTWRITEBYTECODE='1')
        env.update(extra)
        return env

    def command(self, *words):
        return [sys.executable, '-B', STORES, 'fastlane', *words]

    def stores(self, *words, **extra):
        proc = subprocess.run(self.command(*words), capture_output=True, text=True, env=self.environ(**extra),
                              cwd=self.project, timeout=60)
        self.assertNotIn('Traceback', proc.stderr, (words, proc.stderr))
        return proc

    def path_of(self, name):
        return str(self.project / name)

    def assert_exit(self, code, *words, **extra):
        proc = self.stores(*words, **extra)
        self.assertEqual(proc.returncode, code, (words, proc.stdout, proc.stderr))
        self.assert_never_started()
        return proc

    def assert_runs(self, *words, **extra):
        self.forget_calls()
        proc = self.stores(*words, **extra)
        self.assertEqual(proc.returncode, 0, (words, proc.stdout, proc.stderr))
        return self.only_call()

    def not_configured(self, *words, **extra):
        proc = self.assert_exit(5, *words, **extra)
        document = json.loads(proc.stdout)
        self.assertTrue(document['not_configured'])
        return [(m['setting'], m['why']) for m in document['missing']]


class CommandOrder(CommandCase):
    """3.6: `stores fastlane` in the order of design D7; its words are handled before argparse."""

    def assert_refused(self, *words):
        proc = self.assert_exit(6, *words)
        self.assertEqual(proc.stdout, '', words)
        self.assertEqual(len(proc.stderr.splitlines()), 1, proc.stderr)
        self.assertIn('refused', proc.stderr, words)

    def test_every_refused_request_and_value_never_starts_fastlane(self):
        argv = self.assert_runs('demo', *UPLOAD)['argv']              # the positive control: this fake can start
        self.assertEqual(argv, upload_argv('beta', 'aab', self.path_of('app.aab')))
        self.forget_calls()
        for words in REFUSED_REQUESTS + REFUSED_VALUES:
            if any('\x00' in word for word in words):
                continue                                             # no process can be given a NUL
            with self.subTest(words=words):
                self.assert_refused('demo', *words)
        self.assert_nothing_left()

    def test_options_are_refused_before_argparse_reads_them(self):
        for words in (['--help'], ['-h'], ['demo', '--help'], ['--json', 'demo', 'track_version_codes'],
                      ['demo', 'track_version_codes', 'track:beta', '--json']):
            with self.subTest(words=words):
                self.assert_refused(*words)

    def test_fastlane_is_only_a_first_word(self):
        for words in (['--json', 'fastlane', 'demo', *UPLOAD], ['fast', 'demo', *UPLOAD]):
            proc = subprocess.run([sys.executable, '-B', STORES, *words], capture_output=True, text=True,
                                  env=self.environ(), cwd=self.project, timeout=60)
            self.assertEqual(proc.returncode, 2, (words, proc.stderr))
        self.assert_never_started()

    def test_refused_even_when_nothing_is_configured_or_the_file_is_wrong(self):
        for raw in ('{}', '{not json'):
            self.write_config(raw=raw)
            self.assert_refused('demo', 'upload', 'track:production', 'aab:app.aab')
            self.assert_refused('nobody', 'upload', 'track:production', 'aab:app.aab')
        (self.config_dir / 'stores.json').unlink()
        self.assert_refused('demo', 'upload', 'track:production', 'aab:app.aab')
        self.write_config()
        self.assert_refused('demo', 'upload', 'track:production', 'aab:/no/such.txt')

    def test_too_few_words(self):
        for words in ([], ['demo'], ['deliver']):
            self.assertEqual(self.assert_exit(2, *words).stdout, '', words)

    def test_the_app(self):
        self.assertEqual(self.assert_exit(2, 'nobody', *UPLOAD).stdout, '')
        self.write_config(document={})
        self.assertEqual(self.not_configured('demo', *UPLOAD), [('apps', 'unset')])
        self.write_config(lambda c: c['apps']['demo'].pop('id'))
        self.assertEqual(self.not_configured('demo', *UPLOAD), [('apps.demo.id', 'unset')])
        self.write_config(lambda c: c['apps']['demo'].update(id='__FILL_IN__'))
        self.assertEqual(self.not_configured('demo', *UPLOAD), [('apps.demo.id', 'placeholder')])
        for bad in ('app', 'com.example.app\n', '--track', 'com.example.app --track production', 12, ['com.example.app']):
            with self.subTest(id=bad):
                self.write_config(lambda c: c['apps']['demo'].update(id=bad))
                self.assert_exit(2, 'demo', *UPLOAD)

    def test_an_operation_of_the_other_provider_is_refused_before_its_file(self):
        self.assert_refused('phone', 'upload', 'track:beta', 'aab:missing.aab')
        self.assert_refused('phone', 'track_version_codes', 'track:internal')
        self.assert_refused('demo', 'testflight_build_number')
        self.assert_refused('demo', 'app_store_build_number')

    def test_a_wrong_file(self):
        (self.project / 'dir.aab').mkdir()
        (self.project / 'app.txt').write_text('x')
        (self.project / 'APP.AAB').write_text('x')
        (self.project / 'link.aab').symlink_to('nowhere')
        for parameter in ('aab:missing.aab', 'aab:app.txt', 'aab:app.apk', 'aab:dir.aab', 'aab:APP.AAB', 'aab:link.aab',
                          'apk:app.aab', 'aab:~/app.aab'):
            with self.subTest(parameter=parameter):
                self.assertEqual(self.assert_exit(2, 'demo', 'upload', 'track:beta', parameter).stdout, '')
        for mapping in ('mapping:app.aab', 'mapping:missing.txt'):
            self.assert_exit(2, 'demo', *UPLOAD, mapping)

    def test_a_wrong_file_is_reported_before_the_credential(self):
        self.write_config(lambda c: c['play'].pop('key_file'))
        self.assert_exit(2, 'demo', 'upload', 'track:beta', 'aab:missing.aab')
        self.assertEqual(self.not_configured('demo', *UPLOAD), [('play.key_file', 'unset')])

    def test_the_credential_comes_before_fastlane_itself(self):
        proc = self.assert_exit(3, 'demo', *UPLOAD, PATH=str(self.home))
        self.assertIn('fastlane is not installed', proc.stderr)
        self.write_config(lambda c: c['play'].pop('key_file'))
        self.assert_exit(5, 'demo', *UPLOAD, PATH=str(self.home))


class CommandRuns(CommandCase):
    """What the command hands to fastlane, and what it makes of the run."""

    def test_upload_and_promotion(self):
        call = self.assert_runs('demo', 'upload', 'track:beta', 'aab:app.aab')
        self.assertEqual(call['argv'], upload_argv('beta', 'aab', self.path_of('app.aab')))
        call = self.assert_runs('demo', 'upload', 'track:internal', 'apk:app.apk', 'mapping:mapping.txt',
                                'release_status:draft')
        self.assertEqual(call['argv'], upload_argv('internal', 'apk', self.path_of('app.apk'), 'draft')
                         + ['--mapping', self.path_of('mapping.txt')])
        call = self.assert_runs('demo', 'promote', 'from:internal', 'to:alpha', 'version_code:7')
        self.assertEqual(call['argv'], promote_argv('internal', 'alpha', '7'))

    def test_only_the_first_colon_splits_and_the_path_is_absolute(self):
        call = self.assert_runs('demo', 'upload', 'track:beta', 'aab:a:b.aab')
        self.assertEqual(call['argv'], upload_argv('beta', 'aab', self.path_of('a:b.aab')))

    def test_an_absolute_path_is_passed_as_it_is(self):
        elsewhere = self.root / 'other.aab'
        elsewhere.write_text('x')
        call = self.assert_runs('demo', 'upload', 'track:beta', f'aab:{elsewhere}')
        self.assertEqual(call['argv'], upload_argv('beta', 'aab', str(elsewhere)))

    def test_reads(self):
        for track in ('production', 'internal'):
            for operation in ('track_version_codes', 'track_release_names'):
                call = self.assert_runs('demo', operation, f'track:{track}')
                self.assertEqual(call['argv'], ['run', f'google_play_{operation}', f'package_name:{ID}', f'track:{track}'])
        call = self.assert_runs('phone', 'testflight_build_number')
        self.assertEqual(call['argv'], ['run', 'latest_testflight_build_number', f'app_identifier:{ID}'])
        call = self.assert_runs('phone', 'app_store_build_number')
        self.assertEqual(call['argv'], ['run', 'app_store_build_number', f'app_identifier:{ID}'])

    def test_hostile_surroundings(self):
        (self.project / 'fastlane').mkdir()
        for name in ('fastlane/Fastfile', 'Supplyfile', '.env'):
            (self.project / name).write_text('SUPPLY_TRACK=production\n')
        (self.project / 'relative-bin').mkdir()
        self.install_fake(self.project / 'relative-bin')
        path = os.pathsep.join(['', '.', 'relative-bin', str(self.bin)])
        call = self.assert_runs('demo', *UPLOAD, PATH=path, **HOSTILE)
        self.assertFalse((self.project / 'relative-bin' / 'started').exists())
        self.assertEqual((call['self'], call['cwd_files'], call['env']['PATH']), (self.fake, [], str(self.bin)))
        for name in ('SUPPLY_TRACK', 'SUPPLY_TRACK_PROMOTE_TO', 'DELIVER_SUBMIT_FOR_REVIEW', 'FASTLANE_SESSION',
                     'RUBYOPT', 'CLAUDE_TOOLKIT_CONFIG_DIR'):
            self.assertNotIn(name, call['env'])
        self.assertEqual(call['argv'], upload_argv('beta', 'aab', self.path_of('app.aab')))
        self.assertTrue(call['stdin_is_null'])
        self.assertFalse(os.path.exists(call['cwd']))
        self.assert_nothing_left()

    def test_a_failing_run(self):
        self.mode(exit=7, print='boom\n')
        proc = self.stores('demo', *UPLOAD)
        self.assertEqual((proc.returncode, proc.stdout), (1, 'boom\n'), proc.stderr)
        self.assertIn('fastlane exited with status 7', proc.stderr)

    def test_a_run_past_the_configured_timeout(self):
        self.write_config(lambda c: c.update(fastlane={'timeout_seconds': 1}))
        self.mode(sleep=60, child=True)
        proc = self.stores('demo', *UPLOAD)
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn('did not finish in 1 s', proc.stderr)
        self.assert_dead(self.only_call())
        self.assert_nothing_left()

    def test_a_fastlane_that_cannot_be_executed(self):
        Path(self.fake).write_text('#!/nonexistent/interpreter\n')
        proc = self.assert_exit(3, 'demo', *UPLOAD)
        self.assertIn('could not be started', proc.stderr)
        self.assert_nothing_left()

    def test_long_and_coloured_output(self):
        self.mode(print=''.join(f'\x1b[32mline {n}\x1b[0m\n' for n in range(200)))
        proc = self.stores('demo', *UPLOAD)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        lines = proc.stdout.splitlines()
        self.assertEqual(lines[:-1], [f'?[32mline {n}?[0m' for n in range(140, 200)])
        self.assertEqual(lines[-1], 'last 60 of 200 lines shown')
        self.assertNotIn('\x1b', proc.stdout)


class LinkedFiles(CommandCase):
    """3.10: what a named file is, not what a link calls it; no private key leaves as a mapping."""

    def link(self, name, target):
        (self.project / name).symlink_to(target)
        return name

    def write(self, name, text):
        (self.project / name).parent.mkdir(exist_ok=True)
        (self.project / name).write_text(text)
        return name

    def assert_not_sent(self, *words):
        proc = self.assert_exit(2, 'demo', *words)              # exit 2 and no "started" marker
        self.assertEqual(proc.stdout, '', words)
        self.assert_no_key(proc.stderr, self.google_pem, self.apple_pem)
        self.assert_nothing_left()
        return proc.stderr

    def test_a_link_with_an_allowed_name_to_another_file(self):
        self.write('notes.md', 'not a key')
        targets = (self.keys.google_file, self.keys.apple_file, 'notes.md')
        for index, target in enumerate(targets):
            with self.subTest(target=index):
                for suffix in ('aab', 'apk'):
                    name = self.link(f'link{index}.{suffix}', target)
                    err = self.assert_not_sent('upload', 'track:beta', f'{suffix}:{name}')
                    self.assertIn('once links are followed', err)
                name = self.link(f'link{index}.txt', target)
                self.assertIn('once links are followed',
                              self.assert_not_sent('upload', 'track:beta', AAB, f'mapping:{name}'))

    def test_a_chain_of_links_and_a_linked_directory_end_at_the_real_file(self):
        self.link('middle.txt', self.keys.apple_file)
        self.assert_not_sent('upload', 'track:beta', AAB, 'mapping:' + self.link('outer.txt', 'middle.txt'))
        self.link('keys', os.path.dirname(self.keys.apple_file))
        self.link('inner.txt', 'keys/' + os.path.basename(self.keys.apple_file))
        self.assert_not_sent('upload', 'track:beta', AAB, 'mapping:inner.txt')

    def test_the_resolved_path_is_what_fastlane_gets(self):
        for name in ('out/real.aab', 'out/real.apk', 'out/real.txt'):
            self.write(name, 'x')
        self.link('latest.aab', 'out/real.aab')
        self.link('latest.apk', 'out/real.apk')
        self.link('latest.txt', 'out/real.txt')
        self.link('built', 'out')
        self.link('no-suffix', 'out/real.aab')                  # the typed name is not what is judged
        for parameter in ('aab:latest.aab', 'aab:built/real.aab', 'aab:no-suffix'):
            with self.subTest(parameter=parameter):
                call = self.assert_runs('demo', 'upload', 'track:beta', parameter)
                self.assertEqual(call['argv'], upload_argv('beta', 'aab', self.path_of('out/real.aab')))
        call = self.assert_runs('demo', 'upload', 'track:internal', 'apk:latest.apk', 'mapping:latest.txt')
        self.assertEqual(call['argv'], upload_argv('internal', 'apk', self.path_of('out/real.apk'))
                         + ['--mapping', self.path_of('out/real.txt')])

    def test_a_mapping_holding_a_private_key(self):
        texts = {'pem.txt': self.apple_pem,
                 'json.txt': self.google_json,                  # newlines escaped
                 'buried.txt': 'a.b -> c:\n' * 5000 + made_up_pem() + 'd -> e:\n',
                 'unended.txt': 'a -> b:\n' + PEM_MARK % 'BEGIN' + '\nAAAA\n',
                 'rsa.txt': PEM_MARK % 'BEGIN RSA' + '\n'}
        for name, text in texts.items():
            with self.subTest(name=name):
                self.write(name, text)
                err = self.assert_not_sent('upload', 'track:beta', AAB, f'mapping:{name}')
                self.assertIn('mapping:', err)
                self.assertIn('private key', err)
        self.link('linked.txt', 'pem.txt')
        self.assertIn('private key', self.assert_not_sent('upload', 'track:beta', AAB, 'mapping:linked.txt'))

    def test_a_mapping_that_only_talks_about_keys_is_sent(self):
        self.write('words.txt', 'com.example.PrivateKeyStore -> a:\n    PRIVATE KEY loadKey() -> b\n')
        call = self.assert_runs('demo', *UPLOAD, 'mapping:words.txt')
        self.assertEqual(call['argv'], upload_argv('beta', 'aab', self.path_of('app.aab'))
                         + ['--mapping', self.path_of('words.txt')])


class Credentials(CommandCase):
    """3.7: 5 against 3, the Play key read in memory only, the iOS key file private and always removed."""

    IOS_READ = ('phone', 'testflight_build_number')
    PLAY_READ = ('demo', 'track_version_codes', 'track:internal')

    def key_copy(self, source, name, mode=0o600, text=None):
        path = self.root / name
        path.write_text(Path(source).read_text() if text is None else text)
        path.chmod(mode)
        return str(path)

    def use_key(self, provider, path):
        self.write_config(lambda c: c[provider].update(key_file=path))

    def test_play_gets_the_configured_path_by_environment_only(self):
        call = self.assert_runs('demo', *UPLOAD)
        self.assertEqual(call['env']['SUPPLY_JSON_KEY'], self.keys.google_file)
        self.assertNotIn('APP_STORE_CONNECT_API_KEY_PATH', call['env'])
        for argument in call['argv']:
            self.assertNotIn(self.keys.google_file, argument)
            self.assertNotIn('json_key', argument)
        self.assertEqual(call['tmp_files'], [], 'nothing was written for the run')
        self.assert_nothing_left()
        for path in self.root.rglob('*'):                      # no copy of the key anywhere the run could write
            if path.is_file():
                text = path.read_text(errors='replace')
                for line in body_lines(self.google_pem)[:3]:
                    self.assertNotIn(line, text, path)

    def test_a_relative_or_home_key_path_is_made_absolute(self):
        self.key_copy(self.keys.google_file, 'my project/sa.json')
        self.use_key('play', 'sa.json')
        self.assertEqual(self.assert_runs(*self.PLAY_READ)['env']['SUPPLY_JSON_KEY'], self.path_of('sa.json'))
        self.key_copy(self.keys.google_file, 'home/sa.json')
        self.use_key('play', '~/sa.json')
        self.assertEqual(self.assert_runs(*self.PLAY_READ)['env']['SUPPLY_JSON_KEY'], str(self.home / 'sa.json'))

    def assert_key_file(self, call):
        path = call['env']['APP_STORE_CONNECT_API_KEY_PATH']
        self.assertEqual((call['key_file']['mode'], call['key_file']['dir_mode']), (0o600, 0o700))
        self.assertEqual(json.loads(call['key_file']['text']),
                         {'key_id': store_selftest.KEY_ID, 'issuer_id': store_selftest.ISSUER_ID, 'key': self.apple_pem})
        self.assertEqual(call['tmp_files'], [path])
        self.assertNotIn(os.path.dirname(call['cwd']) + os.sep, path)
        self.assertNotIn('SUPPLY_JSON_KEY', call['env'])
        for argument in call['argv']:
            self.assertNotIn(path, argument)
            self.assertNotIn(self.keys.apple_file, argument)
        self.assertFalse(os.path.exists(path), 'the temporary key file is still there')
        self.assertFalse(os.path.exists(os.path.dirname(path)))
        self.assert_nothing_left()

    def test_ios_success_and_failure(self):
        self.assert_key_file(self.assert_runs(*self.IOS_READ))
        self.forget_calls()
        self.mode(exit=7)
        self.assertEqual(self.stores(*self.IOS_READ).returncode, 1)
        self.assert_key_file(self.only_call())

    def test_ios_timeout(self):
        self.write_config(lambda c: c.update(fastlane={'timeout_seconds': 1}))
        self.mode(sleep=60)
        self.assertEqual(self.stores(*self.IOS_READ).returncode, 1)
        self.assert_key_file(self.only_call())

    def test_ios_stop_signals(self):
        for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            with self.subTest(signal=number):
                self.forget_calls()
                self.mode(sleep=60, child=True)
                wrapper = subprocess.Popen(self.command(*self.IOS_READ), env=self.environ(), cwd=self.project,
                                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                self.addCleanup(wrapper.kill)
                self.wait_until(lambda: (self.bin / 'calls.jsonl').exists()
                                and (self.bin / 'calls.jsonl').read_text().endswith('\n'), 'the fake did not start')
                self.assertTrue(os.path.exists(self.only_call()['env']['APP_STORE_CONNECT_API_KEY_PATH']))
                wrapper.send_signal(number)
                _out, err = wrapper.communicate(timeout=30)
                self.assertEqual(wrapper.returncode, 1, err)
                self.assertIn(f'stopped by signal {int(number)}', err)
                self.assertNotIn('Traceback', err)
                call = self.only_call()
                self.assert_dead(call)
                self.assert_key_file(call)

    def assert_redacted(self, pem, *words, code=0, **mode):
        self.forget_calls()
        self.mode(**mode)
        proc = self.stores(*words)
        self.assertEqual(proc.returncode, code, proc.stderr)
        self.only_call()
        self.assert_no_key(proc.stdout + proc.stderr, pem)
        return proc.stdout

    def test_escaped_play_key(self):
        for code in (0, 1):
            out = self.assert_redacted(self.google_pem, *self.PLAY_READ, code=code, cat=['$SUPPLY_JSON_KEY'], exit=code)
            self.assertIn('[redacted]', out)
            self.assertIn(store_selftest.CLIENT_EMAIL, out, 'the rest of the file is shown: it was printed')

    def test_play_key_with_real_newlines(self):
        out = self.assert_redacted(self.google_pem, *self.PLAY_READ, print='key:\n' + self.google_pem)
        self.assertEqual(out, 'key:\n[redacted]\n')

    def test_ios_key_and_its_temporary_file(self):
        out = self.assert_redacted(self.apple_pem, *self.IOS_READ, print=self.apple_pem,
                                   cat=['$APP_STORE_CONNECT_API_KEY_PATH'])
        self.assertEqual(out.count('[redacted]'), 2)
        self.assertIn(store_selftest.KEY_ID, out)

    def test_key_cut_by_the_line_limit(self):
        trailer = ''.join(f'line {n}\n' for n in range(50))
        self.assertGreater(len((self.google_pem + trailer).splitlines()), 60)
        out = self.assert_redacted(self.google_pem, *self.PLAY_READ, print=self.google_pem + trailer)
        self.assertIn('line 49', out)

    def test_key_not_set_or_absent(self):
        absent = str(self.root / 'absent.json')
        for value, why in ((None, 'unset'), ('', 'unset'), (absent, 'file_missing'), ('__FILL_IN__', 'placeholder')):
            self.write_config(lambda c: c['play'].pop('key_file') if value is None
                              else c['play'].update(key_file=value))
            self.assertEqual(self.not_configured(*self.PLAY_READ), [('play.key_file', why)], value)
        self.write_config(lambda c: c.pop('ios'))
        self.assertEqual(self.not_configured(*self.IOS_READ),
                         [('ios.key_id', 'unset'), ('ios.issuer_id', 'unset'), ('ios.key_file', 'unset')])
        self.write_config(lambda c: c['ios'].update(issuer_id='__FILL_IN__', key_file=absent))
        self.assertEqual(self.not_configured(*self.IOS_READ),
                         [('ios.issuer_id', 'placeholder'), ('ios.key_file', 'file_missing')])
        self.assert_nothing_left()

    def assert_wrong_key(self, provider, path):
        self.use_key(provider, path)
        proc = self.assert_exit(3, *(self.PLAY_READ if provider == 'play' else self.IOS_READ))
        self.assertEqual(proc.stdout, '')
        self.assertIn(f'{provider}.key_file', proc.stderr)
        self.assert_no_key(proc.stderr, self.google_pem, self.apple_pem)
        self.assert_nothing_left()

    def test_key_not_private(self):
        for provider, source in (('play', self.keys.google_file), ('ios', self.keys.apple_file)):
            for mode in (0o644, 0o640, 0o604):
                self.assert_wrong_key(provider, self.key_copy(source, f'{provider}-{mode:o}', mode))

    def test_key_not_parsable_or_not_a_file(self):
        (self.root / 'directory').mkdir()
        (self.root / 'dangling').symlink_to('nowhere')
        self.assert_wrong_key('play', str(self.root / 'directory'))
        self.assert_wrong_key('play', str(self.root / 'dangling'))
        self.assert_wrong_key('play', str(self.root / 'a\x00b'))
        for index, text in enumerate(('', '{not json', '[]', '{"client_email": "x"}',
                                      '{"client_email": "x", "private_key": "nope"}', '[' * 100000,
                                      '{"client_email": "x", "private_key": "PRIVATE KEY \\ud800"}')):
            with self.subTest(play=index):
                self.assert_wrong_key('play', self.key_copy(None, f'play-{index}', text=text))
        for index, text in enumerate(('', 'PRIVATE KEY', self.google_json, self.apple_pem + 'trailing words\n',
                                      self.apple_pem + self.apple_pem, self.apple_pem + '\u00e9')):
            with self.subTest(ios=index):
                self.assert_wrong_key('ios', self.key_copy(None, f'ios-{index}', text=text))

    def test_a_key_pasted_where_its_path_belongs_is_never_quoted(self):
        # one line longer than a file name can be, so the file system refuses to look the "path" up at all
        body = base64.b64encode(os.urandom(600)).decode().replace('/', 'x')
        pem = '\n'.join((PEM_MARK % 'BEGIN', body, PEM_MARK % 'END')) + '\n'
        for provider, pasted in (('play', pem), ('ios', pem), ('play', json.dumps({'private_key': pem}))):
            with self.subTest(provider=provider, json=pasted.startswith('{')):
                self.forget_calls()               # `doctor` of the subtest before asked fastlane its version
                self.use_key(provider, pasted)
                proc = self.assert_exit(3, *(self.PLAY_READ if provider == 'play' else self.IOS_READ))
                self.assertIn(f'{provider}.key_file holds a private key', proc.stderr)
                self.assertNotIn(body[:40], proc.stdout + proc.stderr)
                for extra in ((), ('--json',)):
                    doctor = subprocess.run([sys.executable, '-B', STORES, 'doctor', provider, *extra],
                                            capture_output=True, text=True, env=self.environ(), cwd=self.project,
                                            timeout=60)
                    self.assertEqual(doctor.returncode, 3, doctor.stderr)
                    self.assertIn('holds a private key', doctor.stdout)
                    self.assertNotIn(body[:40], doctor.stdout + doctor.stderr)
                    self.assertNotIn('Traceback', doctor.stderr)

    def test_openssl_is_not_needed(self):
        self.assertIsNone(shutil.which('openssl', path=self.environ()['PATH']))
        self.assert_runs(*self.IOS_READ)


class Help(CommandCase):
    """3.8: the help states the operations, the codes and the limit; `fastlane` is a section of the piece."""

    def help_text(self, word='--help'):
        proc = subprocess.run([sys.executable, '-B', STORES, word], capture_output=True, text=True, env=self.environ(),
                              cwd=self.project, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return ' '.join(proc.stdout.split())

    def test_the_help_lists_the_operations_the_codes_and_the_limit(self):
        text = self.help_text()
        self.assertEqual(self.help_text('help'), text)
        self.assertIn('stores fastlane APP OPERATION [key:value ...]', text)
        for operation in policy.OPERATIONS:
            self.assertIn(operation, text)
        self.assertEqual(len(policy.OPERATIONS), 6)
        for words in ('5 not configured', '6 refused', 'not a sandbox', 'with one exception: `stores fastlane`'):
            self.assertIn(words, text)
        self.assertNotIn('Nothing is ever changed in a store', text)
        self.assert_never_started()

    def test_the_piece_ships_an_empty_fastlane_section(self):
        shipped = json.loads((REPO_ROOT / 'global/config/stores.json').read_text())
        self.assertEqual(shipped['fastlane'], {})
        self.write_config(raw=json.dumps(shipped))
        proc = subprocess.run([sys.executable, '-B', STORES, 'apps'], capture_output=True, text=True,
                              env=self.environ(), cwd=self.project, timeout=60)
        self.assertEqual((proc.returncode, proc.stderr), (0, ''))
        probe = ('import runpy, sys; sys.path.insert(0, sys.argv[2]); script = runpy.run_path(sys.argv[1]); '
                 'print(script["DEFAULTS"]["fastlane"] == {}, script["load_config"]()[0]["fastlane"])')
        proc = subprocess.run([sys.executable, '-B', '-c', probe, STORES, LIB], capture_output=True, text=True,
                              env=self.environ(), cwd=self.project, timeout=60)
        self.assertEqual(proc.stdout, 'True {}\n', proc.stderr)

    def test_a_fastlane_section_that_is_not_an_object(self):
        self.write_config(lambda c: c.update(fastlane=5))
        self.forget_calls()
        proc = self.stores('demo', *UPLOAD)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn('"fastlane" is not an object', proc.stderr)


VERSION_OUTPUT = ('fastlane installation at path:\n/somewhere/fastlane-1.0.0\n-----\nfastlane 1.0.0\n'
                  'fastlane 2.217.0\nfastlane 9.9.9 is available\n')


def load_stores():
    loader = importlib.machinery.SourceFileLoader('stores_for_fastlane', STORES)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    with mock.patch.object(sys, 'dont_write_bytecode', True):
        loader.exec_module(module)
    return module


class Doctor(CommandCase):
    """3.9: `stores doctor` reports fastlane without changing its exit code (design D13)."""

    def setUp(self):
        super().setUp()
        openssl = self.root / 'openssl-bin'
        openssl.mkdir()
        (openssl / 'openssl').symlink_to(shutil.which('openssl'))
        self.with_fake = os.pathsep.join([str(self.bin), str(openssl)])
        self.without = str(openssl)
        self.assertIsNone(shutil.which('fastlane', path=self.without))
        # everything in place, so a doctor that exits 0 shows that an absent or broken fastlane changes nothing
        self.write_config(lambda c: c['play'].update(developer_id=store_selftest.DEVELOPER_ID))

    def doctor(self, path, *args):
        proc = subprocess.run([sys.executable, '-B', STORES, 'doctor', *args], capture_output=True, text=True,
                              env=self.environ(PATH=path), cwd=self.project, timeout=60)
        self.assertNotIn('Traceback', proc.stderr, proc.stderr)
        return proc

    def fastlane_lines(self, proc):
        return [line for line in proc.stdout.splitlines() if line.startswith('fastlane ')]

    def test_present_and_absent(self):
        self.mode(version=VERSION_OUTPUT)
        present = self.doctor(self.with_fake)
        self.assertEqual(self.fastlane_lines(present), ['fastlane ok version 2.217.0'], present.stdout)
        call = self.only_call()
        self.assertEqual((call['argv'], call['cwd_files'], call['stdin_is_null']), (['--version'], [], True))
        for name in ('SUPPLY_JSON_KEY', 'APP_STORE_CONNECT_API_KEY_PATH', 'CLAUDE_TOOLKIT_CONFIG_DIR'):
            self.assertNotIn(name, call['env'])
        self.assertEqual(call['tmp_files'], [])
        absent = self.doctor(self.without)
        self.assertEqual(self.fastlane_lines(absent), ['fastlane absent optional: only `stores fastlane` needs it'])
        self.assertEqual((present.returncode, absent.returncode), (0, 0), present.stdout + absent.stdout)
        self.assertEqual(len(self.calls()), 1, 'nothing ran without a fastlane')
        self.assert_nothing_left()

    def test_one_line_for_one_provider_and_a_failing_doctor_keeps_its_code(self):
        self.mode(version=VERSION_OUTPUT)
        self.write_config(lambda c: c['play'].pop('key_file'))
        for path in (self.with_fake, self.without):
            proc = self.doctor(path, 'play')
            self.assertEqual((proc.returncode, len(self.fastlane_lines(proc))), (3, 1), proc.stdout)

    def test_json(self):
        self.mode(version=VERSION_OUTPUT)
        self.assertEqual(json.loads(self.doctor(self.with_fake, '--json').stdout)['fastlane'],
                         {'present': True, 'version': '2.217.0'})
        self.assertEqual(json.loads(self.doctor(self.without, '--json').stdout)['fastlane'],
                         {'present': False, 'version': None})

    def test_version_unknown(self):
        for mode in ({'version': VERSION_OUTPUT, 'exit': 1}, {'version': 'no version here\n'}, {},
                     {'version': 'fastlane 2.1\nfastlane 2.1.0 \n fastlane 2.1.0\nfastlane \u0662.1.0\n'}):
            with self.subTest(mode=mode):
                self.mode(**mode)
                proc = self.doctor(self.with_fake)
                self.assertEqual((proc.returncode, self.fastlane_lines(proc)), (0, ['fastlane ok version unknown']),
                                 proc.stdout)
                document = json.loads(self.doctor(self.with_fake, '--json').stdout)
                self.assertEqual(document['fastlane'], {'present': True, 'version': None})

    def test_a_version_that_does_not_return_in_time(self):
        self.assertEqual(runner.VERSION_TIMEOUT, 15)
        self.mode(version=VERSION_OUTPUT, sleep=60, child=True)
        stores = load_stores()
        out = io.StringIO()
        with mock.patch.dict(os.environ, self.environ(PATH=self.with_fake), clear=True), \
                mock.patch.object(stores.fastlane_run, 'VERSION_TIMEOUT', 1), contextlib.redirect_stdout(out):
            code = stores.main(['doctor'])
        self.assertEqual(code, 0, out.getvalue())
        self.assertIn('fastlane ok version unknown', out.getvalue())
        self.assert_dead(self.only_call())
        self.assert_nothing_left()


if __name__ == '__main__':
    unittest.main()
