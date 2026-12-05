"""Tests of the supervision reports session (change `status-report-session`).

The classes live in their own file so the big `test_supervisor_lock.py` is not touched by two changes at once; they reuse
its throwaway-HOME base and helpers. Every run uses a temp HOME, a temp config folder and a fake clock; no real session,
file of the machine or tool of the app is read or called.
"""
import json
import os
import unittest

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces import test_project_override as tpo
from scripts.toolkit.tests.pieces import test_supervisor_lock as tsl

DEFAULT_SLOTS = ['02:00', '10:00', '18:00']


class ReportsSettingsTest(tsl.Base):
    def reports(self, raw=None):
        if raw is not None:
            with open(os.path.join(self.config, 'supervision.json'), 'w') as fh:
                fh.write(raw if isinstance(raw, str) else json.dumps(raw))
        return json.loads(self.python(tsl.LOADER + '''
import json
s = load('supervisor_lock')._module('settings')
print(json.dumps({'cfg': s.REPORTS, 'on': s.REPORTS_ON, 'marker': s.REPORTS_MARKER, 'titles': list(s.REPORTS_TITLES),
                  'title': s.reports_title('p'), 'scoped': s.reports_title('p', 'web')}))
'''))

    def test_defaults_are_the_documented_object_and_on(self):
        got = self.reports()
        self.assertIs(got['on'], True)
        cfg = got['cfg']
        self.assertEqual(cfg['slots'], DEFAULT_SLOTS)
        self.assertEqual((cfg['poll_s'], cfg['generate_grace_min'], cfg['deliver_grace_min'], cfg['notify_after_min']),
                         (60, 15, 45, 120))
        self.assertEqual((cfg['retry_min'], cfg['max_attempts'], cfg['full_tokens'], cfg['max_chars'], cfg['max_items'],
                          cfg['objective_max_chars']), (15, 3, 130000, 6000, 8, 240))
        self.assertEqual(got['title'], 'Informes de la supervisión de p')
        self.assertEqual(got['scoped'], 'Informes de la supervisión de p · web')
        self.assertEqual(got['titles'], ['informes de la supervisión'])
        self.assertEqual(got['marker'], '[informe de supervisión]')

    def test_the_shipped_piece_equals_the_defaults(self):
        shipped = json.loads((REPO_ROOT / 'global/config/supervision.json').read_text(encoding='utf-8'))
        self.assertEqual(self.reports(json.dumps(shipped)), self.reports('{}'))
        self.assertEqual(shipped['reports']['slots'], DEFAULT_SLOTS)

    def test_valid_values_are_read(self):
        got = self.reports({'reports': {'enabled': True, 'slots': ['18:30', '06:15'], 'timezone': 'Europe/Madrid',
                                        'session_title': 'Reports of {project}', 'max_items': 3,
                                        'marker': '[x]', 'session_titles': ['reports of']}})
        cfg = got['cfg']
        self.assertEqual(cfg['slots'], ['06:15', '18:30'])
        self.assertEqual((cfg['timezone'], cfg['max_items']), ('Europe/Madrid', 3))
        self.assertEqual((got['title'], got['marker'], got['titles']), ('Reports of p', '[x]', ['reports of']))
        # the object replaces the shipped one as a whole: the keys it leaves out keep their defaults one by one
        self.assertEqual(cfg['poll_s'], 60)
        self.assertEqual(cfg['full_tokens'], 130000)

    def test_invalid_slot_lists_give_the_default_three(self):
        for bad in (['25:00', '10:00', '10:00'], ['10:00', '10:00'], [], ['9:00'], ['10:60'], ['ab:cd'], 'x', None,
                    [1000], ['10:00', 3], {'a': 1}):
            with self.subTest(bad=bad):
                self.assertEqual(self.reports({'reports': {'slots': bad}})['cfg']['slots'], DEFAULT_SLOTS)

    def test_slots_come_out_sorted_and_unique(self):
        self.assertEqual(self.reports({'reports': {'slots': ['20:00', '08:00', '14:00']}})['cfg']['slots'],
                         ['08:00', '14:00', '20:00'])

    def test_numbers_out_of_range_keep_their_default(self):
        bad = {'poll_s': 0, 'generate_grace_min': -3, 'deliver_grace_min': 'x', 'retry_min': True, 'max_attempts': 0,
               'full_tokens': 5, 'max_chars': 10, 'max_items': 0, 'objective_max_chars': 1.5, 'keep_days': 0,
               'section_timeout_s': None, 'section_max_chars': [3]}
        cfg = self.reports({'reports': bad})['cfg']
        default = self.reports('{}')['cfg']
        self.assertEqual(cfg, default)

    def test_a_last_resort_that_comes_before_the_supervisor_rung_gives_both_defaults(self):
        cfg = self.reports({'reports': {'deliver_grace_min': 100, 'notify_after_min': 30}})['cfg']
        self.assertEqual((cfg['deliver_grace_min'], cfg['notify_after_min']), (45, 120))

    def test_option_off_and_wrong_types(self):
        self.assertIs(self.reports({'reports': {'enabled': False}})['on'], False)
        # a wrong `enabled` is off, never on by accident
        for bad in ('yes', 1, None, [True]):
            with self.subTest(bad=bad):
                self.assertIs(self.reports({'reports': {'enabled': bad}})['on'], False)
        # a wrong shape of the whole object (or of a text key) keeps the defaults
        self.assertEqual(self.reports({'reports': 'on'}), self.reports('{}'))
        self.assertEqual(self.reports({'reports': {'marker': '', 'session_title': '  ', 'session_titles': [''],
                                                   'previous_suffix': 3, 'auto_adopt': 'x'}}), self.reports('{}'))


class ReportsSectionsKeyTest(tpo.Base):
    KEY = 'reports_sections'

    def test_the_key_is_listed_as_declare(self):
        table = json.loads(self.cli('keys', '--json').stdout)
        self.assertEqual(table['supervision'][self.KEY]['class'], 'declare')

    def test_a_valid_shape_is_read_as_soon_as_it_is_written(self):
        value = {'heading': 'Del proyecto', 'argv': ['python3', 'tools/section.py']}
        self.write('supervision', {self.KEY: value})
        self.assertEqual(tpo.po.get('supervision', self.KEY, self.repo), value)

    def test_three_invalid_shapes_count_as_absent(self):
        for bad in ({'heading': '', 'argv': ['a']},
                    {'heading': 'x' * 81, 'argv': ['a']},
                    {'heading': 'ok', 'argv': []},
                    {'heading': 'ok', 'argv': ['a', 3]},
                    {'heading': 'ok', 'argv': 'python3 x.py'},
                    {'argv': ['a']},
                    ['python3', 'x.py'], 'x', True):
            with self.subTest(bad=bad):
                self.write('supervision', {self.KEY: bad})
                self.assertIsNone(tpo.po.get('supervision', self.KEY, self.repo))
                self.assertEqual(self.cli('check').returncode, 1)


if __name__ == '__main__':
    unittest.main()
