"""Tests of global/scripts/lib/access/setup_check.py (what is missing in the `mailbox` and `stores` setup) and of
the assistant global/scripts/access-setup.

Every test has its own temporary HOME, config directory, override directory and cache; all names are invented. No
real configuration is read and nothing can open a desktop application: the commands are run with a PATH that holds
only a fake `xdg-open`.
"""
import builtins
import contextlib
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

import yaml

from scripts.toolkit import apply as apply_mod, cli, contracts, modules, plan as plan_mod
from scripts.toolkit.overlay import Override
from scripts.toolkit.paths import REPO_ROOT

LIB = str(REPO_ROOT / 'global/scripts/lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from access import output, settings, setup_check  # noqa: E402

FILL = settings.PLACEHOLDER
SCRIPT = str(REPO_ROOT / 'global/scripts/access-setup')
MAILBOX = str(REPO_ROOT / 'global/scripts/mailbox')
STORES = str(REPO_ROOT / 'global/scripts/stores')
FAKE_OPENER = """#!{python}
import json, os, sys, time
here = os.path.dirname(os.path.realpath(__file__))
with open(os.path.join(here, 'opened.jsonl'), 'a') as handle:
    handle.write(json.dumps({{'args': sys.argv[1:], 'pid': os.getpid(), 'sid': os.getsid(0)}}) + '\\n')
try:
    with open(os.path.join(here, 'mode')) as handle:
        mode = handle.read()
except FileNotFoundError:
    mode = 'ok'
if mode == 'hang':
    time.sleep(60)
sys.exit(3 if mode == 'fail' else 0)
"""


def pairs(items):
    return [(item['setting'], item['why']) for item in items]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='access-setup-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = Path(self.tmp, 'home')
        self.cfg = Path(self.tmp, 'cfg')
        self.override = Path(self.tmp, 'override')
        for path in (self.home, self.cfg, self.override / 'config'):
            path.mkdir(parents=True)
        patch = mock.patch.dict(os.environ, {
            'HOME': str(self.home), 'CLAUDE_TOOLKIT_CONFIG_DIR': str(self.cfg),
            'CLAUDE_TOOLKIT_OVERRIDE': str(self.override), 'XDG_CACHE_HOME': str(Path(self.tmp, 'cache'))})
        patch.start()
        self.addCleanup(patch.stop)      # patch.dict restores the whole environment, popped keys included
        for name in ('DISPLAY', 'WAYLAND_DISPLAY'):
            os.environ.pop(name, None)

    def key(self, name='key.json'):
        path = Path(self.tmp, name)
        path.write_text('synthetic content that nothing here may read\n')
        os.chmod(path, 0o600)
        return str(path)


class MissingItems(Base):
    def stores(self, document, invalid=False):
        return pairs(setup_check.missing_items('stores', document, invalid))

    def mailbox(self, document, invalid=False):
        return pairs(setup_check.missing_items('mailbox', document, invalid))

    def test_empty(self):
        for document in ({}, {'accounts': {}, 'apps': {}}, {'accounts': [], 'apps': 'text'}):
            self.assertEqual(self.mailbox(document), [('accounts', 'unset')], document)
            self.assertEqual(self.stores(document), [('apps', 'unset')], document)
        self.assertEqual(pairs(setup_check.check('mailbox')), [('accounts', 'unset')])
        self.assertEqual(pairs(setup_check.check('stores')), [('apps', 'unset')])

    def test_placeholders(self):
        self.assertEqual(self.mailbox({'accounts': {'main': {'address': f'{FILL} address', 'connector': {}}}}),
                         [('accounts', 'placeholder'), ('accounts.main.address', 'placeholder')])
        self.assertEqual(self.stores({'apps': {'my-app': {'provider': 'play', 'id': FILL}}}),
                         [('apps', 'placeholder'), ('apps.my-app.id', 'placeholder')])
        # a usable entry next to an unfilled one: only the unfilled value is reported
        self.assertEqual(self.mailbox({'accounts': {'a': {'address': 'user@example.com'}, 'b': {'address': FILL}}}),
                         [('accounts.b.address', 'placeholder')])
        app = {'provider': 'ios', 'id': 'com.example.app'}
        self.assertEqual(self.stores({'apps': {'p': app}, 'ios': {'key_id': FILL, 'issuer_id': 'x', 'key_file': FILL}}),
                         [('ios.key_id', 'placeholder'), ('ios.key_file', 'placeholder')])

    def test_an_app_without_id(self):
        key = self.key()
        self.assertEqual(self.stores({'apps': {'demo': {'provider': 'play'}}, 'play': {'key_file': key}}),
                         [('apps.demo.id', 'unset')])
        # an entry that is wrong in another way is not "missing"
        self.assertEqual(self.stores({'apps': {'odd': {'provider': 'amazon'}}}), [('apps', 'unset')])

    def test_file_absent(self):
        absent = str(Path(self.tmp, 'absent'))
        self.assertEqual(self.stores({'apps': {'demo': {'provider': 'play', 'id': 'com.example.app'}},
                                      'play': {'key_file': absent}}), [('play.key_file', 'file_missing')])
        account = {'address': 'user@example.com', 'imap': {'host': 'mail.example.com', 'credentials_file': absent}}
        self.assertEqual(self.mailbox({'accounts': {'work': account}}),
                         [('accounts.work.imap.credentials_file', 'file_missing')])
        account['imap'] = {}
        self.assertEqual(self.mailbox({'accounts': {'work': account}}),
                         [('accounts.work.imap.host', 'unset'), ('accounts.work.imap.credentials_file', 'unset')])
        # an account with a second backend is never reported for imap
        account['backends'] = ['imap', 'local']
        self.assertEqual(self.mailbox({'accounts': {'work': account}}), [])

    def test_anything_at_the_path_is_not_absent(self):
        link = Path(self.tmp, 'dangling')
        link.symlink_to(Path(self.tmp, 'nowhere'))
        for path in (self.tmp, str(link)):
            self.assertEqual(self.stores({'apps': {'demo': {'provider': 'play', 'id': 'com.example.app'}},
                                          'play': {'key_file': path}}), [], path)
        self.assertTrue(settings.is_absent(Path(self.key(), 'below-a-file')))

    def test_one_provider_only(self):
        document = {'apps': {'demo': {'provider': 'play', 'id': 'com.example.app'}}, 'play': {'key_file': self.key()}}
        self.assertEqual(self.stores(document), [])
        document = {'apps': {'phone': {'provider': 'ios', 'id': 'com.example.app'}}}
        self.assertEqual(self.stores(document),
                         [('ios.key_id', 'unset'), ('ios.issuer_id', 'unset'), ('ios.key_file', 'unset')])

    def test_complete_with_the_files_read_from_the_override(self):
        (self.override / 'config/stores.json').write_text(json.dumps({
            'apps': {'demo': {'provider': 'play', 'id': 'com.example.app'},
                     'phone': {'provider': 'ios', 'id': 'com.example.app'}},
            'play': {'key_file': self.key('play.json')},
            'ios': {'key_id': 'k', 'issuer_id': 'i', 'key_file': self.key('ios.p8')}}))
        (self.cfg / 'mailbox.json').write_text(json.dumps({'accounts': {
            'hosted': {'address': 'user@example.com', 'connector': {}},
            'work': {'address': 'user@example.com',
                     'imap': {'host': 'mail.example.com', 'credentials_file': self.key('mail.env')}}}}))
        self.assertEqual(setup_check.check('stores'), [])
        self.assertEqual(setup_check.check('mailbox'), [])

    def test_invalid_piece(self):
        (self.cfg / 'stores.json').write_text('{not json')
        self.assertEqual(pairs(setup_check.check('stores')), [('apps', 'invalid_config')])
        (self.override / 'config/stores.json').write_text(json.dumps(
            {'apps': {'demo': {'provider': 'play', 'id': 'com.example.app'}}, 'play': {'key_file': self.key()}}))
        self.assertEqual(setup_check.check('stores'), [], 'something usable is left')

    def test_no_file_content_is_read(self):
        key, env = self.key('key.json'), self.key('mail.env')
        (self.cfg / 'stores.json').write_text(json.dumps(
            {'apps': {'demo': {'provider': 'play', 'id': 'com.example.app'}}, 'play': {'key_file': key}}))
        (self.cfg / 'mailbox.json').write_text(json.dumps({'accounts': {'work': {
            'address': 'user@example.com', 'imap': {'host': 'mail.example.com', 'credentials_file': env}}}}))
        opened, real_open, real_os_open = [], io.open, os.open

        def spy(real):
            def wrapper(path, *args, **kwargs):
                opened.append(str(path))
                return real(path, *args, **kwargs)
            return wrapper

        with mock.patch.object(builtins, 'open', spy(real_open)), mock.patch.object(io, 'open', spy(real_open)), \
                mock.patch.object(os, 'open', spy(real_os_open)):
            self.assertEqual(setup_check.check('stores') + setup_check.check('mailbox'), [])
        self.assertIn(str(self.cfg / 'stores.json'), opened, 'the spy sees the reads')
        self.assertNotIn(key, opened)
        self.assertNotIn(env, opened)


class NotConfiguredLine(Base):
    """The one line of exit code 5 (design D1)."""

    MISSING = [{'setting': 'play.key_file', 'why': 'file_missing'}]

    def report(self, piece='stores', missing=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as ctx:
            setup_check.report(piece, missing or self.MISSING)
        self.assertEqual(ctx.exception.code, output.NOT_CONFIGURED)
        return out.getvalue(), err.getvalue()

    def record(self, raw):
        path = self.home / '.claude/state/access-setup/skipped.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        return path

    def test_one_compact_json_line_and_one_human_line(self):
        out, err = self.report()
        self.assertEqual(out, '{"missing":[{"setting":"play.key_file","why":"file_missing"}],"not_configured":true,'
                              '"piece":"stores","setup":"access-setup stores","skipped":false}\n')
        self.assertEqual(err.count('\n'), 1)
        self.assertIn('play.key_file (file_missing)', err)
        self.assertIn('access-setup stores', err)
        self.assertEqual(os.listdir(self.home), [], 'reporting writes nothing')

    def test_a_recorded_skip_changes_only_the_skipped_field(self):
        before = self.report()
        self.record(b'{"stores": "2000-01-01"}')
        after = self.report()
        self.assertEqual(after[0], before[0].replace('"skipped":false', '"skipped":true'))
        self.assertEqual(after[1], before[1])
        self.assertFalse(json.loads(self.report('mailbox')[0])['skipped'], 'the record is per piece')

    def test_an_unreadable_record_is_no_record(self):
        for raw in (b'{broken', b'[]', b'"stores"', b'', b'\xff\xfe', b'[' * 100000):
            self.record(raw)
            self.assertEqual(setup_check.skip_record(), {}, raw[:20])
            self.assertFalse(json.loads(self.report()[0])['skipped'])
        path = self.record(b'{}')
        path.unlink()
        path.mkdir()
        self.assertEqual(setup_check.skip_record(), {})

    def test_the_line_carries_names_only_even_with_an_odd_entry_name(self):
        missing = setup_check.missing_items('stores', {'apps': {'two\nlines': {'provider': 'play', 'id': FILL + ' secretish'}}})
        out, err = self.report(missing=missing)
        self.assertEqual(len(out.splitlines()), 1)
        self.assertEqual(err.count('\n'), 1)
        self.assertNotIn('secretish', out + err)


class CliBase(Base):
    """Runs the commands as processes. PATH holds only the fake opener, so no real application can be started."""

    def setUp(self):
        super().setUp()
        self.bin = Path(self.tmp, 'bin')
        self.bin.mkdir()
        opener = self.bin / 'xdg-open'
        opener.write_text(FAKE_OPENER.format(python=sys.executable))
        opener.chmod(0o755)
        os.environ['PATH'] = str(self.bin)

    def run_script(self, script, *args, **env):
        environment = {**os.environ, **env}
        environment = {key: value for key, value in environment.items() if value is not None}
        return subprocess.run([sys.executable, script, *args], capture_output=True, text=True, env=environment,
                              cwd=str(self.home), timeout=40, stdin=subprocess.DEVNULL)

    def setup_cmd(self, *args, **env):
        proc = self.run_script(SCRIPT, *args, **env)
        self.assertNotIn('Traceback', proc.stderr)
        return proc

    def opened(self):
        record = self.bin / 'opened.jsonl'
        return [json.loads(line) for line in record.read_text().splitlines()] if record.exists() else []

    def snapshot(self):
        """Every entry of the temporary tree with its bytes, the fake opener's folder aside."""
        found = {}
        for path in sorted(Path(self.tmp).rglob('*')):
            if path != self.bin and self.bin not in path.parents:
                found[str(path)] = path.read_bytes() if path.is_file() else None
        return found

    def piece(self, directory, name, document):
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f'{name}.json'
        path.write_text(document if isinstance(document, str) else json.dumps(document))
        return path


class CheckMode(CliBase):
    def test_empty_machine(self):
        before = self.snapshot()
        proc = self.setup_cmd('--check', DISPLAY=':synthetic')
        self.assertEqual(proc.returncode, 5, proc.stderr)
        self.assertEqual(proc.stdout.splitlines(),
                         ['mailbox: missing accounts (unset)', 'stores: missing apps (unset)'])
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.opened(), [])

    def test_one_provider_only(self):
        self.piece(self.cfg, 'stores', {'apps': {'demo': {'provider': 'play', 'id': 'com.example.app'}},
                                        'play': {'key_file': self.key()}, 'ios': {}})
        proc = self.setup_cmd('stores', '--check')
        self.assertEqual((proc.returncode, proc.stdout), (0, 'stores: configured\n'), proc.stderr)
        self.assertNotIn('ios', proc.stdout + proc.stderr)

    def test_json_document(self):
        self.piece(self.cfg, 'stores', {'apps': {'demo': {'provider': 'play', 'id': 'com.example.app'}},
                                        'play': {'key_file': str(Path(self.tmp, 'absent'))}})
        proc = self.setup_cmd('--check', '--json')
        self.assertEqual(proc.returncode, 5, proc.stderr)
        self.assertEqual(len(proc.stdout.splitlines()), 1)
        self.assertEqual(json.loads(proc.stdout), {'pieces': {
            'mailbox': {'missing': [{'setting': 'accounts', 'why': 'unset'}], 'skipped': False},
            'stores': {'missing': [{'setting': 'play.key_file', 'why': 'file_missing'}], 'skipped': False}}})
        proc = self.setup_cmd('stores', '--check', '--json')
        self.assertEqual(list(json.loads(proc.stdout)['pieces']), ['stores'])

    def test_a_broken_layer_is_reported_in_one_line(self):
        broken = self.piece(self.override / 'config', 'stores', '{not json')
        proc = self.setup_cmd('stores', '--check')
        self.assertEqual(proc.returncode, 5)
        self.assertEqual(proc.stdout, 'stores: missing apps (invalid_config)\n')
        self.assertEqual(proc.stderr.count('\n'), 1)
        self.assertIn(str(broken), proc.stderr)

    def test_usage_errors_write_nothing(self):
        before = self.snapshot()
        for args in (['--json'], ['--check', '--skip'], ['other'], ['stores', 'mailbox'], ['--che'], ['--nope'],
                     ['stores', '--json', '--skip']):
            proc = self.setup_cmd(*args, DISPLAY=':synthetic')
            self.assertEqual((proc.returncode, proc.stdout), (2, ''), (args, proc.stderr))
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.opened(), [])

    def test_help(self):
        proc = self.setup_cmd('--help')
        self.assertEqual(proc.returncode, 0)
        self.assertIn('access-setup [mailbox|stores] [--check [--json]] [--skip] [--no-open]', proc.stdout)


class Skip(CliBase):
    def record_path(self):
        return self.home / '.claude/state/access-setup/skipped.json'

    def test_skip_then_need(self):
        proc = self.setup_cmd('mailbox', '--skip', DISPLAY=':synthetic')
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(list(json.loads(self.record_path().read_text())), ['mailbox'])
        self.assertRegex(json.loads(self.record_path().read_text())['mailbox'], r'\A\d{4}-\d{2}-\d{2}\Z')
        self.assertEqual(list(self.override.rglob('*.json')), [], 'a skip creates no piece')
        self.assertEqual(list(self.cfg.iterdir()), [])
        self.assertEqual(self.opened(), [])
        need = self.run_script(MAILBOX, 'search', 'work')
        self.assertEqual(need.returncode, 5, need.stderr)
        self.assertIn('"skipped":true', need.stdout)
        other = self.run_script(STORES, 'tracks', 'demo')
        self.assertEqual(other.returncode, 5, other.stderr)
        self.assertIn('"skipped":false', other.stdout)

    def test_the_check_says_it_and_stays_5(self):
        self.setup_cmd('mailbox', '--skip')
        proc = self.setup_cmd('--check')
        self.assertEqual(proc.returncode, 5)
        self.assertEqual(proc.stdout.splitlines(),
                         ['mailbox: missing accounts (unset) [setup skipped]', 'stores: missing apps (unset)'])
        pieces = json.loads(self.setup_cmd('--check', '--json').stdout)['pieces']
        self.assertEqual([pieces['mailbox']['skipped'], pieces['stores']['skipped']], [True, False])

    def test_without_a_piece_both_are_recorded_and_others_are_kept(self):
        path = self.record_path()
        path.parent.mkdir(parents=True)
        path.write_text('{"other": "2000-01-01"}')
        self.assertEqual(self.setup_cmd('--skip').returncode, 0)
        record = json.loads(path.read_text())
        self.assertEqual(sorted(record), ['mailbox', 'other', 'stores'])
        self.assertEqual(record['other'], '2000-01-01')
        self.assertEqual(list(path.parent.iterdir()), [path], 'no temporary file is left')

    def test_an_unreadable_record_is_rewritten(self):
        path = self.record_path()
        path.parent.mkdir(parents=True)
        for raw in ('{broken', '[]', ''):
            path.write_text(raw)
            self.assertEqual(self.setup_cmd('stores', '--skip').returncode, 0, raw)
            self.assertEqual(list(json.loads(path.read_text())), ['stores'], raw)

    def test_a_record_that_cannot_be_written_is_an_error(self):
        self.record_path().mkdir(parents=True)
        proc = self.setup_cmd('stores', '--skip')
        self.assertEqual((proc.returncode, proc.stdout), (1, ''))
        self.assertEqual(proc.stderr.count('\n'), 1)
        self.assertEqual(list(self.record_path().parent.iterdir()), [self.record_path()])

    def test_skip_works_where_nothing_may_be_created(self):
        proc = self.setup_cmd('stores', '--skip', CLAUDE_TOOLKIT_OVERRIDE='')
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(self.record_path().is_file())


def leaves(document, prefix=()):
    if isinstance(document, dict) and document:
        return {key: value for name, inner in document.items() for key, value in leaves(inner, (*prefix, name)).items()}
    return {prefix: document}


class CreatePiece(CliBase):
    def target(self, name):
        return self.override / 'config' / f'{name}.json'

    def effective(self, name):
        return settings.load(name, {})[0]

    def assert_no_set_value_changed(self, before, after):
        now = leaves(after)
        for key, value in leaves(before).items():
            if value not in ('', None, {}):
                self.assertEqual(now.get(key), value, key)

    def create(self, name, installed, *args):
        """Run the default mode over an installed piece; the document written and the process."""
        self.piece(self.cfg, name, installed)
        before = self.effective(name)
        proc = self.setup_cmd(name, *args)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assert_no_set_value_changed(before, self.effective(name))
        return json.loads(self.target(name).read_text()), proc

    def test_first_setup(self):
        shutil.rmtree(self.override)
        override = Path(self.tmp, 'new', 'override')
        old = os.umask(0)
        self.addCleanup(os.umask, old)
        proc = self.setup_cmd('stores', CLAUDE_TOOLKIT_OVERRIDE=str(override))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        path = override / 'config/stores.json'
        self.assertEqual(proc.stdout.splitlines(), [f'edit {path}', 'stores: missing apps (unset)'])
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        for directory in (override / 'config', override, override.parent):
            self.assertEqual(directory.stat().st_mode & 0o777, 0o700, directory)
        document = json.loads(path.read_text())
        self.assertEqual(document['apps']['my-app']['provider'], 'play')
        for key, value in leaves(document).items():
            self.assertTrue(key[-1] == 'provider' or value.startswith(FILL), key)
        self.assertFalse(self.target('mailbox').exists())
        self.assertEqual(os.listdir(self.cfg), [], 'only the override is written')

    def test_the_default_override_is_under_the_home(self):
        proc = self.setup_cmd(CLAUDE_TOOLKIT_OVERRIDE=None, CLAUDE_TOOLKIT_CONFIG_DIR=None)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        base = self.home / '.config/claude-toolkit/config'
        self.assertEqual(sorted(path.name for path in base.iterdir()), ['mailbox.json', 'stores.json'])
        for name in ('mailbox', 'stores'):
            self.assertIn(f'edit {base / name}.json', proc.stdout)

    def test_a_fresh_template_is_not_configured_for_an_access(self):
        self.assertEqual(self.setup_cmd().returncode, 0)
        for name, script, args in (('mailbox', MAILBOX, ['search', 'main']), ('stores', STORES, ['tracks', 'my-app'])):
            for key, value in leaves(json.loads(self.target(name).read_text())).items():
                self.assertTrue(key[-1] == 'provider' or value.startswith(FILL), key)
            proc = self.run_script(script, *args)
            self.assertEqual(proc.returncode, 5, (name, proc.stderr))
            document = json.loads(proc.stdout)
            self.assertLessEqual({one['why'] for one in document['missing']}, {'placeholder', 'unset'}, name)
        self.assertIn('stores: missing apps (placeholder)', self.setup_cmd('--check').stdout)

    def test_an_existing_file_is_never_rewritten(self):
        for content in ('{"apps": {}, "note": "the owner\'s"}\n', '{not json'):
            path = self.piece(self.override / 'config', 'stores', content)
            os.chmod(path, 0o640)
            os.utime(path, (1_000_000_000, 1_000_000_000))
            proc = self.setup_cmd('stores')
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn(f'edit {path}', proc.stdout)
            self.assertEqual(path.read_text(), content)
            self.assertEqual((path.stat().st_mode & 0o777, path.stat().st_mtime), (0o640, 1_000_000_000))

    def test_partly_configured_holds_only_the_missing_setting(self):
        app = {'provider': 'play', 'id': 'com.example.app'}
        document, _ = self.create('stores', {'play': {}, 'ios': {}, 'apps': {'demo': app}})
        self.assertEqual(list(document), ['play'])
        self.assertEqual(list(document['play']), ['key_file'])
        self.assertTrue(document['play']['key_file'].startswith(FILL))
        listing = self.run_script(STORES, 'apps')
        self.assertIn('demo play com.example.app', listing.stdout)

    def test_an_absent_file_keeps_its_current_path(self):
        absent = str(Path(self.tmp, 'absent'))
        document, _ = self.create('stores', {'apps': {'demo': {'provider': 'play', 'id': 'com.example.app'}},
                                             'play': {'key_file': absent, 'developer_id': '1'}})
        self.assertEqual(document, {'play': {'key_file': absent}})

    def test_an_app_without_id_and_a_name_with_dots(self):
        document, _ = self.create('stores', {'apps': {'my.demo': {'provider': 'ios', 'name': 'Demo'}},
                                             'ios': {'key_id': 'k'}})
        # `key_id` is set and stays where it is; only what is missing is written
        self.assertEqual(sorted(document), ['apps', 'ios'])
        self.assertEqual(list(document['apps']['my.demo']), ['id'])
        self.assertTrue(document['apps']['my.demo']['id'].startswith(FILL))
        self.assertEqual(sorted(document['ios']), ['issuer_id', 'key_file'])
        self.assertTrue(all(value.startswith(FILL) for value in document['ios'].values()))

    def test_imap_settings_and_existing_placeholders(self):
        absent = str(Path(self.tmp, 'absent'))
        installed = {'accounts': {
            'a.b': {'address': 'user@example.com', 'imap': {'credentials_file': absent}},
            'other': {'address': f'{FILL} mine', 'connector': {}}}}
        document, _ = self.create('mailbox', installed)
        account = document['accounts']['a.b']
        self.assertEqual(sorted(document['accounts']), ['a.b', 'other'])
        self.assertTrue(account['imap']['host'].startswith(FILL))
        self.assertEqual(account['imap']['credentials_file'], absent)
        self.assertEqual(document['accounts']['other'], {'address': f'{FILL} mine'})

    def test_settings_without_an_entry_get_an_example_beside_them(self):
        key = self.key()
        document, _ = self.create('stores', {'apps': {}, 'play': {'key_file': key}})
        self.assertEqual(list(document), ['apps'])
        self.assertEqual(list(document['apps']), ['my-app'])

    def test_the_example_never_takes_a_used_name(self):
        document, _ = self.create('stores', {'apps': {'my-app': {'provider': 'amazon', 'id': 'x'}}})
        self.assertEqual(list(document['apps']), ['my-app-new'])

    def test_a_complete_piece_creates_nothing_and_loses_its_skip_record(self):
        self.piece(self.cfg, 'stores', {'apps': {'demo': {'provider': 'play', 'id': 'com.example.app'}},
                                        'play': {'key_file': self.key()}})
        self.assertEqual(self.setup_cmd('--skip').returncode, 0)
        proc = self.setup_cmd('stores', DISPLAY=':synthetic')
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, f'stores: configured; override file: {self.target("stores")}\n')
        self.assertFalse(self.target('stores').exists())
        self.assertEqual(self.opened(), [])
        record = json.loads((self.home / '.claude/state/access-setup/skipped.json').read_text())
        self.assertEqual(list(record), ['mailbox'])

    def test_where_the_override_is_not_read_nothing_is_written(self):
        self.assertEqual(self.setup_cmd('--skip').returncode, 0)
        before = self.snapshot()
        for env in ({'CLAUDE_TOOLKIT_OVERRIDE': ''}, {'CLAUDE_TOOLKIT_OVERRIDE': None}):
            for args in (['stores'], []):
                proc = self.setup_cmd(*args, DISPLAY=':synthetic', **env)
                self.assertEqual((proc.returncode, proc.stdout), (3, ''), (env, proc.stderr))
                self.assertIn('CLAUDE_TOOLKIT_OVERRIDE', proc.stderr)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.opened(), [])

    def test_no_open_creates_without_opening(self):
        proc = self.setup_cmd('mailbox', '--no-open', DISPLAY=':synthetic')
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(self.target('mailbox').is_file())
        self.assertEqual(self.opened(), [])

    def test_a_file_that_cannot_be_created_is_an_error(self):
        blocked = Path(self.key('a-file'))
        proc = self.setup_cmd('stores', CLAUDE_TOOLKIT_OVERRIDE=str(blocked))
        self.assertEqual((proc.returncode, proc.stdout), (1, ''))
        # the layer that cannot be read is named first, then the one line of the failure
        self.assertEqual(len(proc.stderr.splitlines()), 2, proc.stderr)
        self.assertIn('access-setup: cannot write', proc.stderr.splitlines()[1])
        self.assertEqual(blocked.read_text(), 'synthetic content that nothing here may read\n')


class Opening(CliBase):
    """`xdg-open` is always the fake one, or nothing at all: PATH holds no other directory."""

    DESKTOP = {'DISPLAY': ':synthetic'}

    def mode(self, name):
        (self.bin / 'mode').write_text(name)

    def run_mailbox(self, *args, **env):
        proc = self.setup_cmd('mailbox', *args, **env)
        path = self.override / 'config/mailbox.json'
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn(f'edit {path}', proc.stdout.splitlines())
        return proc, str(path)

    def test_the_opener_receives_the_path(self):
        for env in (self.DESKTOP, {'WAYLAND_DISPLAY': 'synthetic-0'}):
            proc, path = self.run_mailbox(**env)
            self.assertEqual(self.opened()[-1]['args'], [path], env)
            self.assertEqual(proc.stderr, '')
        self.assertEqual(len(self.opened()), 2, 'an existing file is opened again')
        self.assertNotEqual(self.opened()[0]['sid'], os.getsid(0), 'started apart from this session')

    def test_each_piece_with_something_missing_is_opened(self):
        self.assertEqual(self.setup_cmd(**self.DESKTOP).returncode, 0)
        base = self.override / 'config'
        self.assertEqual([call['args'] for call in self.opened()],
                         [[str(base / 'mailbox.json')], [str(base / 'stores.json')]])

    def test_a_headless_session_or_no_open_opens_nothing(self):
        for args, env in (([], {}), ([], {'DISPLAY': ''}), (['--no-open'], self.DESKTOP)):
            proc, _ = self.run_mailbox(*args, **env)
            self.assertEqual(proc.stderr, '', (args, env))
        self.assertEqual(self.opened(), [])

    def test_a_failing_opener_is_reported(self):
        self.mode('fail')
        proc, _ = self.run_mailbox(**self.DESKTOP)
        self.assertEqual(proc.stderr, 'access-setup: not opened: xdg-open failed with status 3\n')
        self.assertEqual(len(self.opened()), 1)

    def test_an_absent_opener_is_reported(self):
        empty = Path(self.tmp, 'empty-bin')
        empty.mkdir()
        proc, _ = self.run_mailbox(PATH=str(empty), **self.DESKTOP)
        self.assertEqual(proc.stderr, 'access-setup: not opened: xdg-open is not installed\n')
        self.assertEqual(self.opened(), [])

    def test_an_opener_that_cannot_start_is_reported(self):
        (self.bin / 'xdg-open').write_text('#!/nonexistent/interpreter\n')
        proc, _ = self.run_mailbox(**self.DESKTOP)
        self.assertIn('not opened: xdg-open could not be started', proc.stderr)

    def test_a_hanging_opener_is_waited_for_only_so_long(self):
        self.mode('hang')
        started = time.monotonic()
        try:
            proc, _ = self.run_mailbox(**self.DESKTOP)
            elapsed = time.monotonic() - started
            self.assertGreaterEqual(elapsed, 4.5)
            self.assertLess(elapsed, 20)
            self.assertEqual(proc.stderr, '')
            os.kill(self.opened()[0]['pid'], 0)      # left running, not killed
        finally:
            for call in self.opened():
                with contextlib.suppress(ProcessLookupError):
                    os.kill(call['pid'], signal.SIGKILL)      # the fake this test started, by its own pid


class Contract(CliBase):
    def contract(self):
        return yaml.safe_load((REPO_ROOT / 'global/contracts/access-setup.yaml').read_text())

    def test_the_module_installs_the_script(self):
        files = {entry.dest: entry for entry in modules.load('access').files}
        entry = files['scripts/access-setup']
        self.assertEqual((entry.mode, str(entry.src)), (0o755, SCRIPT))
        self.assertIn('scripts/lib/access/setup_check.py', files)
        self.assertTrue(os.access(SCRIPT, os.X_OK))

    def test_the_probes_are_closed_and_only_read(self):
        contract = self.contract()
        self.assertEqual([contract[key] for key in ('piece', 'dest', 'config', 'kind')],
                         ['access-setup', 'scripts/access-setup', 'stores', 'cli'])
        for probe in contract['probes']:
            self.assertEqual(probe['env']['CLAUDE_TOOLKIT_OVERRIDE'], '', probe['name'])
            # help, --check or a usage error: nothing that creates, records or opens
            args = probe['args']
            self.assertTrue(args == ['--help'] or '--check' in args or args == ['no-such-piece'], args)
            self.assertNotIn('--skip', args)
        self.assertTrue(any(p.get('corrupt_config') and p['exit'] == [5] for p in contract['probes']))
        self.assertTrue(any(p['exit'] == [0, 5] for p in contract['probes']))
        self.assertTrue(any(p['exit'] == [2] for p in contract['probes']))

    def test_the_probes_pass_against_the_installed_copy(self):
        target = self.home / '.claude'
        plan = plan_mod.build(target, modules.load_many(['access']), Override(root=None))
        for dest, desired in plan.desired.items():
            apply_mod.write_atomic(target / dest, desired.content, desired.mode)
        os.environ.pop('CLAUDE_TOOLKIT_CONFIG_DIR')
        before = self.snapshot()
        ran, failures = contracts.run_probes(target, {'probed'},
                                             {'files': {'scripts/access-setup': {'source': 'probed'}}})
        self.assertEqual([failure.render() for failure in failures], [])
        self.assertEqual(ran, len(self.contract()['probes']))
        after = {path: data for path, data in self.snapshot().items() if '__pycache__' not in path}
        self.assertEqual(after, before, 'the probes write nothing')


class SkillText(unittest.TestCase):
    """4.1: the skill's short body points to `setup.md`, installed beside it, which says what to do on 5 and 6."""

    FOLDER = REPO_ROOT / 'global/skills/cuentas-externas'

    def skill(self):
        text = (self.FOLDER / 'SKILL.md').read_text(encoding='utf-8')
        front, body = re.match(r'---\n(.*?)\n---\n(.*)', text, re.S).groups()
        return yaml.safe_load(front), body

    def test_the_body_points_to_the_file_and_did_not_grow(self):
        body = self.skill()[1]
        self.assertLessEqual(len(body), 1862, len(body))
        self.assertIn('Con salida 5 o 6, y antes de `stores fastlane`, lee `setup.md`', body)

    def test_the_read_only_sentences_name_the_exception(self):
        front, body = self.skill()
        self.assertIn('solo lectura salvo `stores fastlane`', front['description'])
        self.assertLessEqual(len(front['description']), 1024)
        paragraphs = body.strip().split('\n\n')
        self.assertIn('salvo `stores fastlane`', paragraphs[1])         # the "read only" one
        self.assertIn('Salvo `stores fastlane`', paragraphs[-1])

    def test_the_file_says_what_a_session_does(self):
        text = ' '.join((self.FOLDER / 'setup.md').read_text(encoding='utf-8').split())
        for needed in ('Code 5', 'Code 6', '`access-setup <piece>`', '`access-setup <piece> --skip`',
                       'Stop what needs that access', 'in plain words', 'Carry on with the work',
                       'Ask again the next time', 'Never ask for a password or a key in the conversation',
                       'Never fill a placeholder with a guess', 'the `missing` list says what to add',
                       '`mailbox doctor`', 'Do not work around the refusal', 'no direct `fastlane`',
                       'no edit of the config or of the wrapper', '`stores --help`'):
            self.assertIn(needed, text)

    def test_the_module_installs_both_files_in_one_folder(self):
        files = {entry.dest: str(entry.src) for entry in modules.load('access').files}
        for name in ('SKILL.md', 'setup.md'):
            self.assertEqual(files.get(f'skills/cuentas-externas/{name}'), str(self.FOLDER / name))


class ExceptionNamed(unittest.TestCase):
    """4.2: whatever says the access pieces only read names the one command that writes."""

    def text(self, name):
        return (REPO_ROOT / name).read_text(encoding='utf-8')

    def test_the_module_summary_and_notes(self):
        manifest = yaml.safe_load(self.text('global/modules/access.yaml'))
        self.assertIn('`stores fastlane`', manifest['summary'])
        writing = [note for note in manifest['notes'] if 'only read' in note]
        self.assertTrue(writing)
        for note in writing:
            self.assertIn('`stores fastlane`', note)

    def test_the_readme_module_row_and_the_example(self):
        row = next(line for line in self.text('README.md').splitlines() if line.startswith('| `access` |'))
        self.assertIn('`stores fastlane`', row)
        paragraphs = self.text('examples/override-full/README.md').split('\n\n')
        said = [paragraph for paragraph in paragraphs if '`access` installs' in paragraph]
        self.assertEqual(len(said), 1)
        self.assertIn('`stores fastlane`', said[0])


class InstallerReport(Base):
    """The installer's own check, run in process over a throwaway HOME and target."""

    def setUp(self):
        super().setUp()
        shutil.rmtree(self.override)
        os.environ.pop('CLAUDE_TOOLKIT_CONFIG_DIR')
        os.environ.pop('CLAUDE_CONFIG_DIR', None)
        self.target = self.home / '.claude'

    def install(self, *args, module='access', override=''):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = cli.main(['install', '--modules', module, '--override', str(override),
                             '--target', str(self.target), *args])
        return code, out.getvalue()

    def report(self, text):
        return [line for line in text.splitlines() if line.startswith('access   ')]

    def expected(self, *items):
        script = self.target / 'scripts/access-setup'
        return [f'access   {item}' for item in items] + [
            f'access   set it up with `{script}` (--skip records that you will not)']

    def files(self):
        return {str(path): path.read_bytes() for path in sorted(Path(self.tmp).rglob('*')) if path.is_file()}

    def test_an_empty_home(self):
        code, out = self.install()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.report(out), self.expected('mailbox: missing accounts (unset)',
                                                        'stores: missing apps (unset)'))
        self.assertEqual(out.splitlines()[-3:], self.report(out), 'the install ends with it')
        self.assertTrue((self.target / 'scripts/access-setup').is_file())
        self.assertFalse((self.target / 'state').exists())
        self.assertFalse((self.home / '.config').exists())

    def test_already_installed_runs_no_piece_and_writes_nothing(self):
        self.assertEqual(self.install()[0], 0)
        before = self.files()
        with mock.patch.object(subprocess, 'Popen', side_effect=AssertionError('a process was started')):
            code, out = self.install()
        self.assertEqual(code, 0, out)
        self.assertIn('already installed', out)
        self.assertEqual(len(self.report(out)), 3, out)
        self.assertEqual(self.files(), before)

    def test_it_reads_the_override_given_to_the_install(self):
        override = Path(self.tmp, 'given')
        (override / 'config').mkdir(parents=True)
        (override / 'config/stores.json').write_text(json.dumps({
            'apps': {'demo': {'provider': 'play', 'id': 'com.example.app'}},
            'play': {'key_file': str(Path(self.tmp, 'absent'))}}))
        code, out = self.install(override=override)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.report(out), self.expected('mailbox: missing accounts (unset)',
                                                        'stores: missing play.key_file (file_missing)'))
        self.assertNotIn(str(Path(self.tmp, 'absent')), '\n'.join(self.report(out)))

    def test_nothing_missing_prints_nothing(self):
        override = Path(self.tmp, 'complete')
        (override / 'config').mkdir(parents=True)
        (override / 'config/mailbox.json').write_text(json.dumps(
            {'accounts': {'hosted': {'address': 'user@example.com', 'connector': {}}}}))
        (override / 'config/stores.json').write_text(json.dumps(
            {'apps': {'demo': {'provider': 'play', 'id': 'com.example.app'}}, 'play': {'key_file': self.key()}}))
        code, out = self.install(override=override)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.report(out), [])

    def test_a_check_that_raises_is_one_note(self):
        with mock.patch.object(setup_check, 'missing_items', side_effect=RuntimeError('synthetic detail')):
            code, out = self.install()
            again, second = self.install()
        for status, text in ((code, out), (again, second)):
            self.assertEqual(status, 0, text)
            self.assertEqual(self.report(text), [])
            self.assertEqual([line for line in text.splitlines() if 'access setup' in line],
                             ['note     the access setup was not checked (RuntimeError)'])
            self.assertNotIn('synthetic detail', text)
        self.assertTrue((self.target / 'scripts/access-setup').is_file())

    def test_a_dry_run_does_not_check(self):
        code, out = self.install('--dry-run')
        self.assertEqual(code, 0, out)
        self.assertEqual(self.report(out), [])
        self.assertIn('dry run: nothing written', out)

    def test_a_refused_install_does_not_check(self):
        self.assertEqual(self.install()[0], 0)
        (self.target / 'scripts/access-setup').write_text('edited in place\n')
        code, out = self.install()
        self.assertEqual(code, 4, out)
        self.assertEqual(self.report(out), [])

    def test_without_the_module(self):
        code, out = self.install(module='core')
        self.assertEqual(code, 0, out)
        self.assertEqual(self.report(out), [])
        self.assertNotIn('access setup', out)


if __name__ == '__main__':
    unittest.main()
