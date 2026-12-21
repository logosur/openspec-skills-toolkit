"""The non-hook keys of settings.json: toolkit base layer + the override's settings.json (defaults and managed)."""
from __future__ import annotations

import json
import unittest

from scripts.toolkit import settings_layer
from scripts.toolkit.tests import test_installer as base


def layer(defaults=None, managed=None):
    return {'defaults': defaults or {}, 'managed': managed or {}}


class PureMerge(unittest.TestCase):
    def test_defaults_add_only_what_is_absent_and_merge_objects_leaf_by_leaf(self):
        live = {'model': 'mine', 'env': {'A': '1'}}
        spec = layer(defaults={'model': 'other', 'env': {'A': 'x', 'B': '2'}, 'theme': 'dark'})
        changes = settings_layer.plan(live, spec)
        self.assertEqual(sorted(c.label() for c in changes), ['env.B', 'theme'])
        settings_layer.apply(live, changes)
        self.assertEqual(live, {'model': 'mine', 'env': {'A': '1', 'B': '2'}, 'theme': 'dark'})

    def test_managed_replaces_a_different_value_and_a_list_as_a_whole(self):
        live = {'model': 'mine', 'permissions': {'allow': ['a'], 'deny': ['z']}}
        spec = layer(managed={'model': 'sonnet', 'permissions': {'allow': ['b', 'c']}})
        changes = settings_layer.plan(live, spec)
        self.assertEqual({c.label(): c.op for c in changes}, {'model': 'set', 'permissions.allow': 'set'})
        settings_layer.apply(live, changes)
        self.assertEqual(live['permissions'], {'allow': ['b', 'c'], 'deny': ['z']})

    def test_a_managed_key_wins_over_the_same_default_and_equal_values_are_no_change(self):
        spec = layer(defaults={'model': 'a'}, managed={'model': 'b'})
        self.assertEqual([c.after for c in settings_layer.plan({}, spec)], ['b'])
        self.assertEqual(settings_layer.plan({'model': 'b'}, spec), [])

    def test_later_layers_win(self):
        merged = settings_layer.combine([layer({'a': 1, 'o': {'x': 1}}), layer({'a': 2, 'o': {'y': 2}})])
        self.assertEqual(merged['defaults'], {'a': 2, 'o': {'x': 1, 'y': 2}})

    def test_revert_keeps_a_value_changed_after_install(self):
        live = {'model': 'mine'}
        changes = settings_layer.plan(live, layer(defaults={'theme': 'dark'}, managed={'model': 'sonnet'}))
        settings_layer.apply(live, changes)
        live['theme'] = 'light'
        records = settings_layer.merge_records([], changes)
        live, report = settings_layer.revert(live, records)
        self.assertEqual(live, {'model': 'mine', 'theme': 'light'})
        self.assertTrue(any('theme (changed after install)' in line for line in report))

    def test_touching_a_path_twice_keeps_the_first_before(self):
        first = settings_layer.plan({'model': 'mine'}, layer(managed={'model': 'a'}))
        second = settings_layer.plan({'model': 'a'}, layer(managed={'model': 'b'}))
        records = settings_layer.merge_records(settings_layer.merge_records([], first), second)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]['before'], {'value': 'mine'})
        self.assertEqual(records[0]['after'], 'b')


class Installed(base.Sandbox):
    modules = 'core'

    def override_settings(self, data) -> None:
        self.write('settings.json', data if isinstance(data, str) else json.dumps(data), self.override)

    def test_a_fresh_machine_gets_the_authorship_keys_from_the_toolkit_base(self):
        code, out = self.run_cli('install')
        self.assertEqual(code, 0, out)
        self.assertIn('setting-add', out)
        self.assertEqual(self.settings()['attribution'], {'commit': '', 'pr': '', 'sessionUrl': False})
        self.assertIs(self.settings()['includeCoAuthoredBy'], False)

    def test_what_the_user_set_is_never_overwritten_by_a_default(self):
        self.write('settings.json', json.dumps({'includeCoAuthoredBy': True, 'attribution': {'commit': 'mine'}, 'model': 'x'}))
        code, out = self.run_cli('install')
        self.assertEqual(code, 0, out)
        live = self.settings()
        self.assertIs(live['includeCoAuthoredBy'], True)
        self.assertEqual(live['attribution'], {'commit': 'mine', 'pr': '', 'sessionUrl': False})
        self.assertEqual(live['model'], 'x')

    def test_override_defaults_and_managed_then_idempotent_then_uninstall_restores(self):
        secret = 'token-value-that-must-not-be-printed'
        original = {'model': 'mine', 'theme': 'light', 'env': {'KEEP': '1'}}
        self.write('settings.json', json.dumps(original))
        self.override_settings({
            'defaults': {'theme': 'dark', 'autoCompactWindow': 320000, 'env': {'KEEP': 'no', 'NEW': secret}},
            'managed': {'model': 'sonnet', 'outputStyle': 'concise'},
        })
        code, out = self.run_cli('install', override=True)
        self.assertEqual(code, 0, out)
        self.assertNotIn(secret, out)                       # key paths only, never values
        self.assertIn('setting-set', out)
        live = self.settings()
        self.assertEqual((live['model'], live['outputStyle'], live['theme']), ('sonnet', 'concise', 'light'))
        self.assertEqual(live['env'], {'KEEP': '1', 'NEW': secret})
        self.assertEqual(live['autoCompactWindow'], 320000)
        before = base.snapshot(self.target)
        code, out = self.run_cli('install', override=True)
        self.assertIn('already installed', out)
        self.assertEqual(base.snapshot(self.target), before)
        code, out = self.run_cli('uninstall')
        self.assertEqual(code, 0, out)
        self.assertEqual(self.settings(), original)
        self.assertEqual(list(self.target.glob('backups/*/settings.json'))[0].read_text(), json.dumps(original))

    def test_a_managed_value_follows_the_override_and_uninstall_goes_back_to_the_first_value(self):
        self.write('settings.json', json.dumps({'model': 'mine'}))
        self.override_settings({'managed': {'model': 'a'}})
        self.run_cli('install', override=True)
        self.override_settings({'managed': {'model': 'b'}})
        code, out = self.run_cli('install', override=True)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.settings()['model'], 'b')
        self.run_cli('uninstall')
        self.assertEqual(self.settings(), {'model': 'mine'})

    def test_uninstall_keeps_a_value_the_user_changed_after_install(self):
        self.override_settings({'defaults': {'theme': 'dark'}})
        self.run_cli('install', override=True)
        live = self.settings()
        live['theme'] = 'light'
        self.write('settings.json', json.dumps(live))
        code, out = self.run_cli('uninstall')
        self.assertIn('kept      settings.json theme (changed after install)', out)
        self.assertEqual(self.settings(), {'theme': 'light'})

    def test_dry_run_lists_keys_and_writes_nothing(self):
        self.override_settings({'managed': {'model': 'sonnet'}})
        code, out = self.run_cli('install', '--dry-run', override=True)
        self.assertEqual(code, 0, out)
        self.assertIn('setting-add model', out)
        self.assertEqual(list(self.target.iterdir()), [])

    def test_invalid_override_settings_stop_with_exit_2_and_nothing_written(self):
        for bad, why in (('{not json', 'not valid JSON'), ('[1]', 'not a JSON object'),
                         ('{"model": "x"}', 'unknown top-level key'),
                         ('{"defaults": {"hooks": {}}}', '"hooks" cannot be set here'),
                         ('{"managed": []}', 'must be a JSON object')):
            with self.subTest(bad=bad):
                self.override_settings(bad)
                code, out = self.run_cli('install', override=True)
                self.assertEqual(code, 2, out)
                self.assertIn(why, out)
                self.assertEqual(list(self.target.iterdir()), [])

    def test_invalid_live_settings_still_stop_with_exit_2(self):
        self.write('settings.json', '{broken')
        code, out = self.run_cli('install')
        self.assertEqual(code, 2, out)
        self.assertEqual((self.target / 'settings.json').read_text(), '{broken')



class SupervisionRetries(base.Sandbox):
    """The supervision module raises the CLI's API retries (CLAUDE_CODE_MAX_RETRIES) as a default: a network drop of a
    few minutes no longer kills a turn, the machine's own env keys stay, and its own value or the override's wins."""
    modules = 'core,supervision'

    def test_a_fresh_env_gets_the_retries_and_keeps_the_machine_keys(self):
        self.write('settings.json', json.dumps({'env': {'API_TIMEOUT_MS': '3000000',
                                                        'CLAUDE_CODE_AUTO_COMPACT_WINDOW': '320000'}}))
        code, out = self.run_cli('install')
        self.assertEqual(code, 0, out)
        self.assertIn('setting-add env.CLAUDE_CODE_MAX_RETRIES', out)
        self.assertEqual(self.settings()['env'], {'API_TIMEOUT_MS': '3000000', 'CLAUDE_CODE_AUTO_COMPACT_WINDOW': '320000',
                                                  'CLAUDE_CODE_MAX_RETRIES': '15'})
        self.run_cli('uninstall')
        self.assertEqual(self.settings()['env'], {'API_TIMEOUT_MS': '3000000', 'CLAUDE_CODE_AUTO_COMPACT_WINDOW': '320000'})

    def test_the_machine_value_is_kept_and_an_override_can_set_another(self):
        self.write('settings.json', json.dumps({'env': {'CLAUDE_CODE_MAX_RETRIES': '8'}}))
        self.run_cli('install')
        self.assertEqual(self.settings()['env']['CLAUDE_CODE_MAX_RETRIES'], '8')
        self.write('settings.json', json.dumps({'managed': {'env': {'CLAUDE_CODE_MAX_RETRIES': '12'}}}), self.override)
        code, out = self.run_cli('install', override=True)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.settings()['env']['CLAUDE_CODE_MAX_RETRIES'], '12')


if __name__ == '__main__':
    unittest.main()
