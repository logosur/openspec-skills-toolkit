"""load_checked: a wrong value in a config piece never replaces the code's default."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT

spec = importlib.util.spec_from_file_location('toolkit_config', REPO_ROOT / 'global/scripts/lib/toolkit_config.py')
toolkit_config = importlib.util.module_from_spec(spec)
spec.loader.exec_module(toolkit_config)
DEFAULTS = {'marker': '[resume]', 'window_s': 60, 'allowed': [], 'on': False}


class LoadChecked(unittest.TestCase):
    def load(self, raw):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, 'p.json'), 'w') as fh:
                fh.write(raw)
            with mock.patch.dict(os.environ, {'CLAUDE_TOOLKIT_CONFIG_DIR': tmp}):
                return toolkit_config.load_checked('p', DEFAULTS)

    def test_valid_values_replace_the_defaults(self):
        new = {'marker': '[go]', 'window_s': 5.5, 'allowed': ['a'], 'on': True}
        self.assertEqual(self.load(json.dumps(new)), new)

    def test_a_wrong_value_keeps_the_default(self):
        for key, bad in (('marker', ''), ('marker', ' '), ('marker', 3), ('window_s', -1), ('window_s', True),
                         ('window_s', '60'), ('allowed', 'a'), ('allowed', [1]), ('allowed', ['']), ('on', 'yes')):
            self.assertEqual(self.load(json.dumps({key: bad}))[key], DEFAULTS[key], (key, bad))

    def test_unknown_keys_and_a_corrupt_file_give_the_defaults(self):
        for raw in ('{broken', '[]', '{"other": 1}', ''):
            self.assertEqual(self.load(raw), DEFAULTS, raw)


class MinutesOption(unittest.TestCase):
    """A minutes option that is off by default: a number, the exact word `no-limit`, or off."""

    def test_numbers_are_minutes_and_the_exact_word_has_no_limit(self):
        self.assertEqual(toolkit_config.minutes_option(15), 15.0)
        self.assertEqual(toolkit_config.minutes_option(0.5), 0.5)
        self.assertEqual(toolkit_config.minutes_option(0), 0.0)
        self.assertEqual(toolkit_config.minutes_option('no-limit'), float('inf'))

    def test_anything_else_is_off(self):
        for bad in ('No-Limit', 'NO-LIMIT', ' no-limit', 'no limit', 'inf', '15', '', -1, True, False, None, [], {},
                    ['no-limit'], float('inf'), float('nan')):
            self.assertEqual(toolkit_config.minutes_option(bad), 0.0, bad)

    def test_hours_option_is_on_by_default_and_the_exact_word_has_no_limit(self):
        self.assertEqual(toolkit_config.hours_option(8, 3), 8.0)
        self.assertEqual(toolkit_config.hours_option(0.5, 3), 0.5)
        self.assertEqual(toolkit_config.hours_option('no-limit', 3), float('inf'))
        for bad in ('No-Limit', ' no-limit', '8', '', 0, -1, True, False, None, [], {}, ['no-limit'], float('inf'),
                    float('nan')):
            self.assertEqual(toolkit_config.hours_option(bad, 3), 3.0, bad)

    def test_load_hours_reads_the_raw_value_that_load_checked_would_drop(self):
        for raw, want in (('{"w": "no-limit"}', float('inf')), ('{"w": 7}', 7.0), ('{"w": "forever"}', 3.0),
                          ('{}', 3.0), ('{broken', 3.0)):
            with tempfile.TemporaryDirectory() as tmp:
                with open(os.path.join(tmp, 'p.json'), 'w') as fh:
                    fh.write(raw)
                with mock.patch.dict(os.environ, {'CLAUDE_TOOLKIT_CONFIG_DIR': tmp}):
                    self.assertEqual(toolkit_config.load_hours('p', 'w', 3), want, raw)

    def test_load_minutes_reads_the_raw_value_that_load_checked_would_drop(self):
        for raw, want in (('{"w": "no-limit"}', float('inf')), ('{"w": 7}', 7.0), ('{"w": "forever"}', 0.0),
                          ('{}', 0.0), ('{broken', 0.0)):
            with tempfile.TemporaryDirectory() as tmp:
                with open(os.path.join(tmp, 'p.json'), 'w') as fh:
                    fh.write(raw)
                with mock.patch.dict(os.environ, {'CLAUDE_TOOLKIT_CONFIG_DIR': tmp}):
                    self.assertEqual(toolkit_config.load_minutes('p', 'w'), want, raw)


def reference(piece, defaults=None):
    """load() as it was written with pathlib: the same folder, the same file and the same answer."""
    values, env = dict(defaults or {}), os.environ.get('CLAUDE_TOOLKIT_CONFIG_DIR')
    folder = Path(env).expanduser() if env else Path('~/.claude/toolkit/config').expanduser()
    try:
        data = json.loads((folder / f'{piece}.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return values
    if isinstance(data, dict):
        values.update(data)
    return values


def outcome(func, *args):
    try:
        return func(*args)
    except RuntimeError as exc:
        return type(exc).__name__


class Files(unittest.TestCase):
    """Every hook loads this module, so it reads without pathlib, and answers what it answered with it."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = os.path.realpath(tmp.name)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.home)
        for folder, mark in (('.claude/toolkit/config', 'home'), ('other', 'other'), ('~/other', 'literal')):
            os.makedirs(os.path.join(self.home, folder))
            self.write(f'{folder}/p.json', json.dumps({'from': mark}))

    def write(self, path, text):
        with open(os.path.join(self.home, path), 'wb') as fh:
            fh.write(text if isinstance(text, bytes) else text.encode())

    def env(self, folder=None, home=None, **more):
        values = {'HOME': self.home if home is None else home, **more}
        if folder is not None:
            values['CLAUDE_TOOLKIT_CONFIG_DIR'] = folder
        return mock.patch.dict(os.environ, values, clear=True)

    def both(self, piece='p'):
        found = outcome(toolkit_config.load, piece, {'from': 'default', 'kept': 1})
        self.assertEqual(found, outcome(reference, piece, {'from': 'default', 'kept': 1}))
        return found if isinstance(found, str) else found['from']

    def test_reading_a_piece_does_not_load_pathlib(self):
        lib = os.path.dirname(toolkit_config.__file__)
        for folder in (os.path.join(self.home, 'other'), '~/other', ''):
            code = (f'import sys; sys.path.insert(0, {lib!r}); import toolkit_config as t; t.load("p"); t.load_checked("p", {{}}); '
                    'print("pathlib" in sys.modules, type(t.config_dir()).__mro__[1].__name__, type(t.override_dir()).__mro__[1].__name__)')
            with self.env(folder):
                out = subprocess.run([sys.executable, '-S', '-c', code], capture_output=True, text=True, timeout=60, check=True).stdout
            self.assertEqual(out.split(), ['False', 'Path', 'Path'], folder)

    def test_the_folder(self):
        for folder, want in ((None, 'home'), ('', 'home'), ('~/other', 'other'), (os.path.join(self.home, 'other'), 'other'),
                             ('other', 'other'), ('other/', 'other'), (f'{self.home}/other/../other//', 'other'), ('./~/other', 'other'),
                             ('~', 'default'), (os.path.join(self.home, 'none'), 'default'), (' ', 'default'),
                             ('~nobody-by-this-name/other', 'RuntimeError')):
            with self.env(folder):
                self.assertEqual(self.both(), want, folder)
        for home in ('', '/', 'other', '/none'):
            for folder in (None, '~', '~/other'):
                with self.env(folder, home):
                    self.both()

    def test_the_file(self):
        good = b'{"from": "file"}'
        for text, want in ((good, 'file'), (b'', 'default'), (b'{broken', 'default'), (b'[]', 'default'), (b'"x"', 'default'),
                           (b'null', 'default'), (b'3', 'default'), (b'{}', 'default'), (b'\xff\xfe{}', 'default'),
                           (b'\xef\xbb\xbf' + good, 'default'), (b'{\r\n"from":\r"file"}', 'file'), ('{"from": "ñ"}'.encode(), 'ñ')):
            self.write('other/p.json', text)
            with self.env('~/other', LC_ALL='C'):
                self.assertEqual(self.both(), want, text)

    def test_a_file_that_cannot_be_read(self):
        os.mkdir(os.path.join(self.home, 'other/folder.json'))
        os.symlink('loop.json', os.path.join(self.home, 'other/loop.json'))
        self.write('other/closed.json', '{"from": "file"}')
        os.chmod(os.path.join(self.home, 'other/closed.json'), 0)
        with self.env('~/other'):
            for piece in ('folder', 'loop', 'none', 'a\0b', '', *(['closed'] if os.geteuid() else [])):
                self.assertEqual(self.both(piece), 'default', piece)
            self.assertEqual(self.both('../other/p'), 'other')
            self.assertEqual(self.both(os.path.join(self.home, '.claude/toolkit/config/p')), 'home')

    def test_what_the_functions_of_the_folders_return(self):
        with self.env():
            self.assertEqual(toolkit_config.config_dir(), Path(self.home, '.claude/toolkit/config'))
            self.assertEqual(toolkit_config.override_dir(), Path(self.home, '.config/claude-toolkit'))
        with self.env('~/other', CLAUDE_TOOLKIT_OVERRIDE='~/private'):
            self.assertEqual(toolkit_config.config_dir(), Path(self.home, 'other'))
            self.assertEqual(toolkit_config.override_dir(), Path(self.home, 'private'))
            os.mkdir(os.path.join(self.home, 'private'))
            self.write('private/p.json', '{"from": "private"}')
            self.assertEqual(self.both(), 'other')          # the installer puts the private copy over; here only its result is read
