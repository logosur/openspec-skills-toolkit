"""load_checked: a wrong value in a config piece never replaces the code's default."""
import importlib.util
import json
import os
import tempfile
import unittest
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
