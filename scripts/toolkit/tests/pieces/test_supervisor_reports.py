"""Tests of the supervision reports session (change `status-report-session`).

The classes live in their own file so the big `test_supervisor_lock.py` is not touched by two changes at once; they reuse
its throwaway-HOME base and helpers. Every run uses a temp HOME, a temp config folder and a fake clock; no real session,
file of the machine or tool of the app is read or called.
"""
import datetime
import json
import os
import subprocess
import unittest
from pathlib import Path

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
        self.assertEqual(cfg['full_growth_tokens'], 40000)
        # nobody wakes a resting supervisor only to paste a report: that is opt-in
        self.assertIs(cfg['wake_supervisor_without_session'], False)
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
        self.assertEqual(cfg['full_growth_tokens'], 40000)
        self.assertEqual(self.reports({'reports': {'full_growth_tokens': 25000}})['cfg']['full_growth_tokens'], 25000)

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
               'full_tokens': 5, 'full_growth_tokens': 5, 'max_chars': 10, 'max_items': 0, 'objective_max_chars': 1.5, 'keep_days': 0,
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


PRELUDE = tsl.LOADER + """
import json, os, sys, datetime
lock = load('supervisor_lock')
reports = lock._module('reports')
render = lock._module('report_render')
"""


def sample_snapshot(**over):
    snap = {
        'version': 1, 'project': 'demo', 'slot': '2026-12-05T10:00',
        'limits': {'max_items': 8, 'max_chars': 6000, 'objective_max_chars': 240},
        'when': {'weekday': 'sábado', 'day': 5, 'month': 'diciembre', 'time': '10:00'},
        'next': {'weekday': 'sábado', 'time': '18:00'}, 'data_time': '10:02',
        'objectives': {'goal': 'Dejar la aplicación lista para publicar.',
                       'rows': [{'objective': 'Pagos con tarjeta funcionando', 'criterion': 'un pago de prueba completo',
                                 'state': 'Hecho y verificado'},
                                {'objective': 'Textos revisados', 'criterion': 'los revisa una persona',
                                 'state': 'Espera autorización'}]},
        'work': {'sessions': [{'title': 'Pagos', 'working': True, 'idle_min': 0},
                              {'title': 'Textos', 'working': False, 'idle_min': 95}],
                 'in_flight': [{'unit': 'Revisión de textos', 'state': 'en curso'}]},
        'queue': {'heavy': [{'kind': 'queued', 'label': 'pruebas completas', 'place': 2, 'minutes': 12}], 'cloud': []},
        'asks': {'presented': ['¿Publicamos ya?'], 'unpresented': 2, 'questions_title': 'Preguntas de demo'},
        'integration': {'last_commit': {'subject': 'Corrige el redondeo', 'date': '2026-12-04'},
                        'last_step': 'Integrado en la rama principal'},
        'supervision': {'state': 'working', 'heartbeat': '10:01', 'reports_session': True},
        'notes': [], 'project_section': None,
    }
    snap.update(over)
    return snap


def read_json(path):
    with open(path, encoding='utf-8') as fh:
        return json.load(fh)


class ReportsBase(tsl.Base):
    def setUp(self):
        super().setUp()
        self.env['TZ'] = 'UTC'
        self.app = self.mkdir('app')
        self.env['SUPERVISOR_APP_SESSIONS_GLOB'] = os.path.join(self.app, '*', '*', 'local_*.json')

    def app_record(self, local_id, title='Informes de la supervisión de demo', archived=False, cwd=None,
                   account='acct', **extra):
        folder = self.mkdir(os.path.join('app', account, 'org'))   # one folder per account, as the app keeps them
        with open(os.path.join(folder, local_id + '.json'), 'w') as fh:
            json.dump({'sessionId': local_id, 'title': title, 'cwd': cwd or self.tmp, 'lastActivityAt': 5,
                       'isArchived': archived, **extra}, fh)

    def config_reports(self, **values):
        with open(os.path.join(self.config, 'supervision.json'), 'w') as fh:
            json.dump({'reports': values}, fh)

    def call(self, code, env=None):
        return json.loads(self.python(PRELUDE + code, env))

    def write_lock(self, key='demo', record=True, **fields):
        checkout = fields.pop('checkout', None) or os.path.join(self.tmp, 'no-such-checkout')
        owner = {'key': key, 'project': key, 'state': 'running', 'checkout': checkout, 'phase': 'F4',
                 'started': '2026-12-01T09:00:00+00:00', 'heartbeat': '2026-12-05T10:00:00+00:00'}
        owner.update(fields)
        if owner.get('reports') and record:
            self.app_record(owner['reports'])
        folder = os.path.join(self.home, '.claude', 'supervisor', 'locks')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, key + '.json'), 'w') as fh:
            json.dump(owner, fh)
        return owner

    def reports_home(self, key='demo'):
        return os.path.join(self.home, '.claude', 'supervisor', 'reports', key)

    def pause_bin(self, paused=True):
        path = os.path.join(self.tmp, 'fake-project-pause')
        with open(path, 'w') as fh:
            fh.write(f"def paused_marker(path):\n    return {{'paused_at': '2026-12-05T08:00:00+00:00'}} if {paused} "
                     f"else None\n")
        return {'PROJECT_PAUSE_BIN': path}


class ReportSlotsTest(ReportsBase):
    def ids(self, day, zone):
        return self.call(f"""
from zoneinfo import ZoneInfo
tz = ZoneInfo({zone!r})
d = datetime.date({day[0]}, {day[1]}, {day[2]})
print(json.dumps([[e, i] for e, i in reports.slots_of_day(d, tz)]))
""")

    def test_the_default_day_has_the_three_slots(self):
        got = self.ids((2026, 12, 5), 'UTC')
        self.assertEqual([i for _, i in got], ['2026-12-05T02:00', '2026-12-05T10:00', '2026-12-05T18:00'])
        self.assertEqual([b - a for (a, _), (b, _) in zip(got, got[1:])], [8 * 3600, 8 * 3600])

    def test_the_due_slot_is_the_newest_one_that_has_passed(self):
        out = self.call("""
from zoneinfo import ZoneInfo
tz = ZoneInfo('UTC')
def at(h, m, day=5):
    return datetime.datetime(2026, 12, day, h, m, tzinfo=tz).timestamp()
got = {}
for name, now in (('before_first', at(1, 59)), ('on_first', at(2, 0)), ('mid', at(9, 59)), ('on_second', at(10, 0)),
                  ('late', at(23, 30))):
    due = reports.due_slot(now, tz)
    got[name] = [due['id'], due['next_id']]
print(json.dumps(got))
""")
        self.assertEqual(out['before_first'], ['2026-12-04T18:00', '2026-12-05T02:00'])
        self.assertEqual(out['on_first'], ['2026-12-05T02:00', '2026-12-05T10:00'])
        self.assertEqual(out['mid'], ['2026-12-05T02:00', '2026-12-05T10:00'])
        self.assertEqual(out['on_second'], ['2026-12-05T10:00', '2026-12-05T18:00'])
        self.assertEqual(out['late'], ['2026-12-05T18:00', '2026-12-06T02:00'])

    def test_dst(self):
        """The spring slot that does not exist moves to the first minute that does; the repeated autumn hour gives one
        slot, its first occurrence; no day has a repeated or a missing slot."""
        self.config_reports(timezone='Europe/Madrid')
        spring = self.ids((2026, 3, 29), 'Europe/Madrid')
        self.assertEqual([i for _, i in spring], ['2026-03-29T03:00', '2026-03-29T10:00', '2026-03-29T18:00'])
        autumn = self.ids((2026, 10, 25), 'Europe/Madrid')
        self.assertEqual([i for _, i in autumn], ['2026-10-25T02:00', '2026-10-25T10:00', '2026-10-25T18:00'])
        self.assertEqual(autumn[0][0], datetime.datetime(2026, 10, 25, 0, 0, tzinfo=datetime.timezone.utc).timestamp())  # the +02:00 02:00
        self.assertEqual(autumn[1][0] - autumn[0][0], 9 * 3600)   # the repeated hour makes the gap nine hours
        out = self.call("""
from zoneinfo import ZoneInfo
tz = ZoneInfo('Europe/Madrid')
seen = []
for d in range(1, 32):
    seen += [i for _, i in reports.slots_of_day(datetime.date(2026, 3, d), tz)]
    seen += [i for _, i in reports.slots_of_day(datetime.date(2026, 10, d), tz)]
print(json.dumps([len(seen), len(set(seen))]))
""")
        self.assertEqual(out, [186, 186])

    def test_the_configured_zone_decides_the_slot_hour(self):
        self.config_reports(timezone='Asia/Tokyo')
        out = self.call("""
tz = reports.zone()
print(json.dumps([str(tz), reports.slot_id(datetime.datetime(2026, 12, 5, 1, 0, tzinfo=datetime.timezone.utc).timestamp(), tz)]))
""")
        self.assertEqual(out, ['Asia/Tokyo', '2026-12-05T10:00'])

    def ensure(self, now, key='demo', env=None):
        return self.call(f"""
from zoneinfo import ZoneInfo
now = datetime.datetime.fromisoformat({now!r}).timestamp()
owner = json.load(open(os.path.join(os.path.expanduser('~'), '.claude', 'supervisor', 'locks', {key + '.json'!r})))
print(json.dumps(reports.ensure_one(owner, now)))
""", env)

    def test_the_slot_is_written_once_inside_its_window(self):
        self.write_lock()
        self.assertEqual(self.ensure('2026-12-05T10:05:00+00:00'), ['GENERATED demo 2026-12-05T10:00'])
        folder = self.reports_home()
        self.assertTrue(os.path.isfile(os.path.join(folder, '2026-12-05T1000.md')))
        self.assertTrue(os.path.isfile(os.path.join(folder, '2026-12-05T1000.json')))
        state = read_json(os.path.join(folder, 'state.json'))
        self.assertEqual(state['slots']['2026-12-05T10:00']['status'], 'generated')
        self.assertEqual(self.ensure('2026-12-05T10:07:00+00:00'), [])   # already there: nothing again

    def test_a_slot_whose_window_closed_is_not_written_late(self):
        self.write_lock()
        self.assertEqual(self.ensure('2026-12-05T10:16:00+00:00'), [])
        self.assertFalse(os.path.exists(self.reports_home()))

    def test_a_supervision_that_began_after_the_window_missed_nothing(self):
        self.write_lock(started='2026-12-05T10:30:00+00:00')
        self.assertEqual(self.ensure('2026-12-05T10:05:00+00:00'), [])

    def test_a_paused_project_writes_nothing_and_resumes_with_the_next_slot(self):
        self.write_lock()
        self.assertEqual(self.ensure('2026-12-05T10:05:00+00:00', env=self.pause_bin(True)), [])
        self.assertFalse(os.path.exists(self.reports_home()))
        self.assertEqual(self.ensure('2026-12-05T18:05:00+00:00', env=self.pause_bin(False)),
                         ['GENERATED demo 2026-12-05T18:00'])

    def test_with_the_option_off_nothing_is_written(self):
        self.config_reports(enabled=False)
        self.write_lock()
        self.assertEqual(self.ensure('2026-12-05T10:05:00+00:00'), [])
        self.assertFalse(os.path.exists(self.reports_home()))

    def test_a_lock_that_is_not_a_live_supervision_is_not_covered(self):
        self.write_lock(state='done')
        self.assertEqual(self.ensure('2026-12-05T10:05:00+00:00'), [])

    def test_old_slots_are_pruned_after_keep_days(self):
        self.config_reports(keep_days=2)
        self.write_lock()
        self.ensure('2026-12-01T10:05:00+00:00')
        self.assertTrue(os.path.isfile(os.path.join(self.reports_home(), '2026-12-01T1000.md')))
        self.ensure('2026-12-05T10:05:00+00:00')
        names = sorted(os.listdir(self.reports_home()))
        self.assertNotIn('2026-12-01T1000.md', names)
        self.assertIn('2026-12-05T1000.md', names)

    def test_an_older_unpublished_slot_is_marked_superseded_by_the_next(self):
        self.write_lock()
        self.ensure('2026-12-05T10:05:00+00:00')
        self.ensure('2026-12-05T18:05:00+00:00')
        state = read_json(os.path.join(self.reports_home(), 'state.json'))
        self.assertEqual(state['slots']['2026-12-05T10:00']['status'], 'superseded')
        self.assertEqual(state['slots']['2026-12-05T10:00']['superseded_by'], '2026-12-05T18:00')
        self.assertEqual(state['slots']['2026-12-05T18:00']['status'], 'generated')


class ReportCollectTest(ReportsBase):
    REGISTRY = """# Registro de la supervisión

## Meta

Dejar la aplicación lista para publicar.

## Objetivos

| Objetivo | Criterio de hecho | Estado |
|---|---|---|
| Pagos con tarjeta funcionando | un pago de prueba completo | Hecho y verificado |
| Textos revisados | los revisa una persona | En curso |

## Trabajo en vuelo

| Unidad | Estado |
|---|---|
| Revisión de textos | en curso |
| Pagos | hecho |

## Integración y despliegue

| Paso | Resultado |
|---|---|
| Integrar pagos | correcto |
"""

    def collect(self, key='demo', now='2026-12-05T10:05:00+00:00', env=None, extra=''):
        return self.call(f"""
now = datetime.datetime.fromisoformat({now!r}).timestamp()
owner = json.load(open(os.path.join(os.path.expanduser('~'), '.claude', 'supervisor', 'locks', {key + '.json'!r})))
{extra}
due = reports.due_slot(now)
print(json.dumps(reports.collect(owner, due, now), sort_keys=True))
""", env)

    def test_every_source_missing_still_gives_a_complete_snapshot(self):
        self.write_lock()
        snap = self.collect()
        for key in ('project', 'when', 'next', 'data_time', 'objectives', 'work', 'queue', 'asks', 'integration',
                    'supervision', 'notes', 'project_section', 'limits'):
            self.assertIn(key, snap)
        self.assertEqual(snap['objectives']['rows'], [])
        self.assertIsNone(snap['asks'])
        self.assertEqual(snap['when'], {'weekday': 'sábado', 'day': 5, 'month': 'diciembre', 'time': '10:00'})
        self.assertEqual(snap['next'], {'weekday': 'sábado', 'time': '18:00'})
        self.assertEqual(snap['data_time'], '10:05')
        text = self.call("""
print(json.dumps(render.render(json.loads(sys.argv[2]))))
""".replace('sys.argv[2]', repr(json.dumps(self.collect()))))
        self.assertIn(self.call('print(json.dumps(render.NO_OBJECTIVES))'), text)

    def test_every_source_present_is_carried_into_the_snapshot_and_the_text(self):
        repo = self.repo('proj')
        registry = os.path.join(self.tmp, 'SUPERVISOR-demo.md')
        with open(registry, 'w') as fh:
            fh.write(self.REGISTRY)
        self.write_lock(checkout=repo, registry=registry)
        snap = self.collect(extra="""
reports._heavy_items = lambda project: [{'kind': 'queued', 'label': 'pruebas', 'place': 2, 'minutes': 12}]
reports._cloud_items = lambda project: [{'state': 'trabajando', 'title': 'Informe'}]
reports._asks = lambda owner, project: {'presented': ['¿Publicamos?'], 'unpresented': 1, 'questions_title': 'Preguntas'}
reports._sessions = lambda owner, project, now: [{'title': 'Pagos', 'working': True, 'idle_min': 0}]
""")
        self.assertEqual(snap['queue']['heavy'][0]['place'], 2)
        self.assertEqual(snap['queue']['cloud'][0]['title'], 'Informe')
        self.assertEqual(snap['asks']['presented'], ['¿Publicamos?'])
        self.assertEqual(snap['work']['sessions'][0]['title'], 'Pagos')
        text = self.call("print(json.dumps(render.render(json.loads(%r))))" % json.dumps(snap))
        for needle in ('puesto 2', 'En la nube, trabajando: Informe', '¿Publicamos?', 'Pagos: trabajando ahora',
                       'Último cambio integrado: «i»'):
            self.assertIn(needle, text)

    def test_only_a_cloud_session_that_is_working_is_reported_as_working(self):
        def row(title, verdict, worker='idle', bucket='completed', busy=False):
            return {'title': title, 'verdict': verdict, 'worker': worker, 'bucket': bucket, 'busy': busy}
        rows = [row('Resting runner', 'RUNNER'), row('Runner with a run', 'RUNNER', busy=True),
                row('Runner in a turn', 'RUNNER', worker='running', bucket='working'),
                row('Builder', 'WORKING', worker='running', bucket='working'), row('Just stopped', 'RECENT'),
                row('Old one', 'CHECK')]
        items = self.call(f"""
lock._module('cloud').cloud_rows = lambda project: ({rows!r}, None)
print(json.dumps(reports._cloud_items({{}})))
""")
        self.assertEqual({i['title']: i['state'] for i in items},
                         {'Runner with a run': 'trabajando', 'Runner in a turn': 'trabajando', 'Builder': 'trabajando',
                          'Just stopped': 'con actividad reciente', 'Old one': 'parada'})

    def test_the_registry_gives_goal_objectives_work_and_last_step(self):
        registry = os.path.join(self.tmp, 'SUPERVISOR-demo.md')
        with open(registry, 'w') as fh:
            fh.write(self.REGISTRY)
        self.write_lock(registry=registry)
        snap = self.collect()
        self.assertEqual(snap['objectives']['goal'], 'Dejar la aplicación lista para publicar.')
        self.assertEqual([r['objective'] for r in snap['objectives']['rows']],
                         ['Pagos con tarjeta funcionando', 'Textos revisados'])
        self.assertEqual(snap['objectives']['rows'][0]['state'], 'Hecho y verificado')
        self.assertEqual([f['unit'] for f in snap['work']['in_flight']], ['Revisión de textos'])   # the done one is out
        self.assertIn('Integrar pagos', snap['integration']['last_step'])

    def test_the_registry_folder_resolves_to_its_newest_file(self):
        folder = os.path.join(self.tmp, 'registries')
        os.makedirs(folder)
        for name, body in (('SUPERVISOR-a.md', '## Meta\n\nvieja\n'), ('SUPERVISOR-b.md', '## Meta\n\nnueva\n')):
            with open(os.path.join(folder, name), 'w') as fh:
                fh.write(body)
        os.utime(os.path.join(folder, 'SUPERVISOR-a.md'), (1, 1))
        self.write_lock(registry=folder)
        self.assertEqual(self.collect()['objectives']['goal'], 'nueva')

    def test_a_source_that_raises_is_recorded_as_absent_and_the_rest_is_kept(self):
        repo = self.repo('proj')
        self.write_lock(checkout=repo)
        snap = self.collect(extra="""
def boom(*args, **kwargs):
    raise RuntimeError('source down')
reports._asks = boom
reports._heavy_items = boom
""")
        self.assertIsNone(snap['asks'])
        self.assertIsNone(snap['queue']['heavy'])
        self.assertEqual(snap['integration']['last_commit']['subject'], 'i')   # the git source still answered
        self.assertTrue(os.path.isfile(os.path.join(self.home, '.claude', 'supervisor', 'report-errors.log')))

    def test_the_last_integrated_commit_is_the_main_branch_s_not_the_checked_out_one(self):
        repo = self.repo('proj')
        git = ['git', '-C', repo, '-c', 'user.name=t', '-c', 'user.email=t@example.test']
        subprocess.run([*git, 'branch', '-M', 'main'], check=True)
        subprocess.run([*git, 'checkout', '-q', '-b', 'side'], check=True)
        subprocess.run([*git, 'commit', '-q', '--allow-empty', '-m', 'only on the side branch'], check=True)
        self.write_lock(checkout=repo)
        self.assertEqual(self.collect()['integration']['last_commit']['subject'], 'i')

    def test_an_earlier_slot_nobody_generated_leaves_no_missed_note(self):
        self.write_lock(started='2026-12-04T00:00:00+00:00')
        snap = self.collect(now='2026-12-05T10:05:00+00:00')
        self.assertEqual([n for n in snap['notes'] if n['kind'] == 'missed'], [])

    def test_a_failing_collector_never_breaks_its_caller(self):
        self.write_lock()
        out = self.call("""
now = datetime.datetime.fromisoformat('2026-12-05T10:05:00+00:00').timestamp()
owner = json.load(open(os.path.join(os.path.expanduser('~'), '.claude', 'supervisor', 'locks', 'demo.json')))
print(json.dumps({'lines': reports.ensure_for(owner, now), 'all': reports.ensure_all(now)}))
""", {'SUPERVISOR_REPORTS_RAISE': '1'})
        self.assertEqual(out, {'lines': [], 'all': []})
        log = (Path(self.home) / '.claude' / 'supervisor' / 'report-errors.log').read_text()
        self.assertIn('collector forced to fail', log)
        self.assertFalse(os.path.exists(os.path.join(self.reports_home(), '2026-12-05T1000.md')))

    def test_the_status_of_a_slot_nobody_wrote_is_missed(self):
        self.write_lock()
        out = self.call("""
now = datetime.datetime.fromisoformat('2026-12-05T10:40:00+00:00').timestamp()
owner = json.load(open(os.path.join(os.path.expanduser('~'), '.claude', 'supervisor', 'locks', 'demo.json')))
print(json.dumps(reports.slot_status(owner, now)['lines']))
""")
        self.assertIn('MISSED demo 2026-12-05T10:00', out)


class ReportAppDeathTest(ReportsBase):
    """«The report says it in words» (design D9): the deaths of the app since the previous slot, from the record
    `app-relaunch` keeps, as one plain line each in the machine queue section."""

    def death(self, hour, minute, back=None, cause='oomd', day='2026-12-05'):
        def stamp(h, m):
            import datetime
            return datetime.datetime(int(day[:4]), int(day[5:7]), int(day[8:]), h, m,
                                     tzinfo=datetime.timezone.utc).timestamp()
        death = {'at': stamp(hour, minute), 'cause': cause, 'unit': 'app-com.anthropic.Claude-4242.scope',
                 'missing_since': stamp(hour, minute) + 20}
        if back:
            death.update(back_at=stamp(*back), back_by='relaunch')
        return death

    def record(self, *deaths):
        home = self.mkdir('app-relaunch')
        with open(os.path.join(home, 'state.json'), 'w') as fh:
            json.dump({'deaths': list(deaths)}, fh)
        return {'APP_RELAUNCH_HOME': home}

    def collect(self, env=None):
        self.write_lock()
        return self.call("""
now = datetime.datetime.fromisoformat('2026-12-05T10:05:00+00:00').timestamp()
owner = json.load(open(os.path.join(os.path.expanduser('~'), '.claude', 'supervisor', 'locks', 'demo.json')))
print(json.dumps(reports.collect(owner, reports.due_slot(now), now), sort_keys=True))
""", env)

    def render(self, snap):
        return self.call(f"""
snap = json.loads({json.dumps(snap)!r})
print(json.dumps(render.render(snap)))
""")

    def test_the_report_says_it_in_words(self):
        env = self.record(self.death(5, 13, back=(5, 17)))
        snap = self.collect(env)
        self.assertEqual(snap['queue']['app_deaths'], [{'at': '05:13', 'back': '05:17', 'cause': 'oomd', 'by': 'relaunch'}])
        text = self.render(snap)
        self.assertIn('- La app se cerró por falta de memoria a las 05:13 y se relanzó a las 05:17.', text)
        # plain-words lint: no unit name, no path, no code in the whole report
        self.assertEqual(self.call(f"print(json.dumps(render.find_codes({text!r})))"), [])
        for word in ('oomd', '.scope', 'app-com', 'unknown', 'missing_since'):
            self.assertNotIn(word, text)
        self.assertEqual(self.call(f"print(json.dumps(render.shape_problems({text!r})))"), [])

    def test_only_the_deaths_since_the_previous_slot_count(self):
        env = self.record(self.death(1, 40, back=(1, 44)),        # before the 02:00 slot: it went in that report
                          self.death(9, 50))                      # after it: the app is not back yet
        deaths = self.collect(env)['queue']['app_deaths']
        self.assertEqual([d['at'] for d in deaths], ['09:50'])
        self.assertIsNone(deaths[0]['back'])
        text = self.render(self.collect(env))
        self.assertIn('- La app se cerró por falta de memoria a las 09:50 y todavía no ha vuelto.', text)

    def test_a_death_without_a_known_cause_does_not_guess_one(self):
        snap = self.collect(self.record(self.death(5, 13, back=(5, 17), cause='unknown')))
        self.assertIn('- La app se cerró a las 05:13 (no se sabe por qué) y se relanzó a las 05:17.', self.render(snap))

    def test_no_record_no_key_and_the_report_is_what_it_was(self):
        without = self.collect({'APP_RELAUNCH_HOME': os.path.join(self.tmp, 'nothing-here')})
        self.assertNotIn('app_deaths', without['queue'])
        self.assertNotIn('La app se cerró', self.render(without))
        broken = self.mkdir('broken')
        with open(os.path.join(broken, 'state.json'), 'w') as fh:
            fh.write('{no json')
        self.assertNotIn('app_deaths', self.collect({'APP_RELAUNCH_HOME': broken})['queue'])


class ReportRenderTest(ReportsBase):
    def render(self, snap, env=None):
        return self.call(f"""
snap = json.loads({json.dumps(snap)!r})
print(json.dumps(render.render(snap)))
""", env)

    def test_a_report_has_the_fixed_shape_and_the_objectives_come_first(self):
        text = self.render(sample_snapshot())
        lines = text.split('\n')
        self.assertEqual(lines[0], '# Informe de demo — sábado 5 de diciembre, 10:00')
        headings = [l for l in lines if l.startswith('## ')]
        self.assertEqual(headings, ['## 1. Objetivos', '## 2. Qué se está haciendo',
                                    '## 3. Cola de la máquina y de la nube', '## 4. Lo que espera de ti',
                                    '## 5. Integración y despliegue', '## 6. La supervisión'])
        self.assertLess(lines.index('## 1. Objetivos'), lines.index('## 2. Qué se está haciendo'))
        # the one-line summary sits between the title and the first heading
        self.assertIn('1 de 2 objetivos hechos', ' '.join(lines[1:lines.index('## 1. Objetivos')]))
        self.assertTrue(text.rstrip().endswith('Datos tomados a las 10:02. Próximo informe: sábado a las 18:00.'))
        self.assertEqual(self.call(f"print(json.dumps(render.shape_problems({text!r})))"), [])

    def test_objective_states_use_plain_words_and_done_ones_hide_their_criterion(self):
        text = self.render(sample_snapshot())
        self.assertIn('- Pagos con tarjeta funcionando — hecho y comprobado', text)
        self.assertNotIn('un pago de prueba completo', text)
        self.assertIn('- Textos revisados — pendiente de una autorización', text)
        self.assertIn('Se da por hecho cuando: los revisa una persona', text)

    def test_every_empty_part_has_its_fixed_sentence(self):
        empty = sample_snapshot(objectives={'goal': '', 'rows': []}, work={'sessions': [], 'in_flight': []},
                                queue={'heavy': [], 'cloud': []}, asks={'presented': [], 'unpresented': 0},
                                integration={'last_commit': None, 'last_step': None},
                                supervision={'state': 'working', 'heartbeat': None, 'reports_session': True})
        text = self.render(empty)
        for sentence in ('La supervisora no tiene objetivos anotados.', 'Ninguna sesión trabaja ahora en el proyecto.',
                         'No hay trabajos del proyecto en cola ni en la nube.', 'Nada espera de ti ahora.',
                         'Sin integraciones ni despliegues anotados en este ciclo.'):
            self.assertIn(sentence, text)
        self.assertEqual(self.call(f"print(json.dumps(render.shape_problems({text!r})))"), [])

    def test_no_heavy_queue_on_the_machine_is_said_so(self):
        text = self.render(sample_snapshot(queue={'heavy': None, 'cloud': None}))
        self.assertIn('Esta máquina no tiene cola de trabajos pesados.', text)

    def test_a_missing_reports_session_is_said_in_the_supervision_section(self):
        text = self.render(sample_snapshot(supervision={'state': 'working', 'heartbeat': None,
                                                        'reports_session': False}))
        self.assertIn('La supervisión aún no tiene su sesión de informes', text)

    def test_lists_fold_to_max_items(self):
        sessions = [{'title': f'Sesión {n}', 'working': False, 'idle_min': n} for n in range(12)]
        snap = sample_snapshot(work={'sessions': sessions, 'in_flight': []})
        snap['limits']['max_items'] = 5
        text = self.render(snap)
        self.assertIn('- y 7 más', text)
        self.assertIn('Sesión 4', text)
        self.assertNotIn('Sesión 5', text)

    def test_a_long_report_shrinks_the_lists_but_never_the_objectives(self):
        sessions = [{'title': 'Sesión ' + 'x' * 60 + str(n), 'working': True, 'idle_min': 0} for n in range(40)]
        snap = sample_snapshot(work={'sessions': sessions, 'in_flight': []})
        snap['limits'].update(max_chars=900, max_items=40)
        text = self.render(snap)
        self.assertLess(len(text.split('\n## 6.')[0]), 1000)
        self.assertIn('- Pagos con tarjeta funcionando — hecho y comprobado', text)
        self.assertIn('- Textos revisados — pendiente de una autorización', text)
        self.assertIn('y 40 más', text)

    def test_an_objective_longer_than_the_limit_is_cut_to_exactly_the_limit(self):
        snap = sample_snapshot()
        snap['objectives']['rows'][1]['objective'] = 'palabra ' * 100
        snap['limits']['objective_max_chars'] = 60
        line = [l for l in self.render(snap).split('\n') if l.startswith('- palabra')][0]
        text = line[2:].split(' — ')[0]
        self.assertEqual(len(text), 60)
        self.assertTrue(text.endswith('…'))

    def test_section_four_says_nothing_when_nothing_was_presented(self):
        snap = sample_snapshot(asks={'presented': [], 'unpresented': 3, 'questions_title': 'x'})
        text = self.render(snap)
        self.assertIn('3 decisiones anotadas que aún no se te han presentado', text)
        self.assertNotIn('sigue sin contestar', text)
        self.assertNotIn('siguen sin contestar', text)
        self.assertIn('nada espera de ti', text)   # the summary counts only what was presented

    def test_the_project_section_goes_last_and_a_failed_one_says_so(self):
        text = self.render(sample_snapshot(project_section={'heading': 'Del proyecto', 'text': 'Cifras de hoy.'}))
        lines = text.split('\n')
        self.assertEqual(lines.index('## 7. Del proyecto') > lines.index('## 6. La supervisión'), True)
        self.assertIn('Cifras de hoy.', text)
        failed = self.render(sample_snapshot(project_section={'heading': 'Del proyecto', 'text': ''}))
        self.assertIn('La sección propia del proyecto no se pudo generar.', failed)

    def test_notes_name_the_reports_the_developer_did_not_get(self):
        notes = [{'time': '02:00', 'kind': 'missed', 'reason': None},
                 {'time': '18:00', 'kind': 'undelivered', 'reason': 'archived'}]
        text = self.render(sample_snapshot(notes=notes))
        self.assertNotIn('no se generó', text)   # a missed slot is not announced (design D12)
        self.assertIn('El informe de las 18:00 no se pudo entregar: la sesión de informes estaba archivada.', text)

    def test_the_same_snapshot_gives_the_same_bytes_under_another_zone_and_locale(self):
        snap = sample_snapshot()
        first = self.render(snap, {'TZ': 'UTC', 'LANG': 'C', 'LC_ALL': 'C'})
        second = self.render(snap, {'TZ': 'Pacific/Auckland', 'LANG': 'tr_TR.UTF-8', 'LC_ALL': 'tr_TR.UTF-8'})
        self.assertEqual(first, second)
        self.assertEqual(first, self.render(json.loads(json.dumps(snap))))

    def test_the_render_path_reads_no_clock_no_environment_and_no_locale(self):
        source = (REPO_ROOT / 'global/scripts/lib/supervisor/report_render.py').read_text(encoding='utf-8')
        code = '\n'.join(l for l in source.split('\n') if not l.lstrip().startswith(('#', '"""')))
        for forbidden in (r'\bimport (time|datetime|os|locale|sys|random|subprocess)\b', r'\bfrom (time|datetime|os) ',
                          r'os\.environ', r'\btime\.', r'datetime\.', r'locale\.', r'\bopen\('):
            self.assertIsNone(__import__('re').search(forbidden, code), forbidden)
        self.assertNotIn('from . import', source)   # nothing of the package either


class ReportCodesTest(ReportsBase):
    def codes(self, text):
        return self.call(f"text = {text!r}\n"
                         "print(json.dumps([[text[a:b], k] for a, b, k in render.find_codes(text)]))")

    def test_internal_codes_are_found(self):
        for text, expected in (('abrir local_9f3c2d1a-77aa ahora', ['local_9f3c2d1a-77aa']),
                               ('el cambio 3fa9c2e llegó', ['3fa9c2e']),
                               ('rama feature/pagos-nuevos lista', ['feature/pagos-nuevos']),
                               ('ver /srv/proyecto/notas', ['/srv/proyecto/notas']),
                               ('ver src/app/main.py hoy', ['src/app/main.py']),
                               ('la tarea T3 y la T4.2', ['T3', 'T4.2'])):
            with self.subTest(text=text):
                self.assertEqual([c[0] for c in self.codes(text)], expected)

    def test_ordinary_words_numbers_and_dates_are_not_codes(self):
        for text in ('usamos Python3 y Node18', 'en el año 2026 y a las 10:00', 'sí y/o no', 'abierto 24/7',
                     'una decisión de 12345678 euros', 'el 05/12 por la tarde', 'tarea 3 de 5', 'versión 1.2.3',
                     'deadbeef sin números', 'Tom y Jerry'):
            with self.subTest(text=text):
                self.assertEqual(self.codes(text), [])

    def test_plain_replaces_each_code_with_an_ellipsis(self):
        out = self.call("print(json.dumps(render.plain('Pagos local_9f3c2d1a-77aa   sobre feature/x')))")
        self.assertEqual(out, 'Pagos … sobre …')

    def test_a_path_that_starts_with_a_dot_is_one_code_from_the_dot(self):
        for text, expected in (('la página .claude/worktrees/demo/x.html está', ['.claude/worktrees/demo/x.html']),
                               ('la receta .claude/panel.json y el script scripts/build.sh',
                                ['.claude/panel.json', 'scripts/build.sh']),
                               ('leer .ddev/config.yaml', ['.ddev/config.yaml'])):
            with self.subTest(text=text):
                self.assertEqual([c[0] for c in self.codes(text)], expected)

    def test_a_path_is_one_code_even_when_a_segment_looks_like_a_hash(self):
        self.assertEqual([c[0] for c in self.codes('el artefacto build/3fa9c2e/out.zip llegó')],
                         ['build/3fa9c2e/out.zip'])
        self.assertEqual([c[0] for c in self.codes('el cambio 3fa9c2e llegó')], ['3fa9c2e'])

    def test_omitting_the_codes_leaves_nothing_unreadable_behind(self):
        for text, expected in (
                ("Página: `.claude/worktrees/demo/x.html` (72 audios)", '(72 audios)'),
                ("receta `.claude/panel.json` + `scripts/build.sh`", 'receta'),
                ("receta `.claude/panel.json` + `scripts/build.sh` lista", 'receta lista'),
                ("(`/prepara-tarea` → `/gaps-spec` → `/mejora-tarea`)", ''),
                ("en verde en `feature/pagos`; luego publicar", 'en verde luego publicar'),
                ('hecho (verificado: tests/test_pagos.py)', 'hecho (verificado)'),
                ('Publicar (rama feature/pagos)', 'Publicar (rama)')):
            with self.subTest(text=text):
                shown = self.call(f"print(json.dumps(render.omit_codes({text!r})))")
                self.assertEqual(shown, expected)
                self.assertEqual(self.call(f"print(json.dumps(render.find_codes({shown!r})))"), [])
                for leftover in ('`', '→', ' .', '( ', ' ;'):
                    self.assertNotIn(leftover, shown)

    def test_omitting_the_codes_keeps_the_words_around_them(self):
        for text, expected in (
                ("pagos `feature/pagos` y `fix/tarifas`: listos", 'pagos: listos'),
                ('Pagos, en la rama feature/pagos, falta revisar', 'Pagos, en la rama, falta revisar'),
                ('las notas (docs/meta.md) y los pasos (scripts/build.sh) siguen', 'las notas y los pasos siguen'),
                ("hecho con `feature/pagos`; falta `fix/tarifas`", 'hecho falta'),   # the dangling «con» takes its ';'
                ('Tareas: (2 listas)', 'Tareas: (2 listas)'),
                ('dijo "sí" "no" y «quizá»', 'dijo "sí" "no" y «quizá»'),
                ('una nota «x» y otra `y`', 'una nota «x» y otra `y`')):
            with self.subTest(text=text):
                self.assertEqual(self.call(f"print(json.dumps(render.omit_codes({text!r})))"), expected)


class ReportCommandTest(ReportsBase):
    NOW = '2026-12-05T10:05:00+00:00'

    def report(self, *args, now=None, env=None):
        extra = ['--now', now] if now else []
        return self.run_cli('report', *args, *extra, env=env)

    def publish(self, slot='2026-12-05T10:00', by='reports', **entry):
        path = os.path.join(self.reports_home(), 'state.json')
        state = read_json(path)
        instant = datetime.datetime.fromisoformat(slot + ':00+00:00').timestamp()
        state['slots'][slot].update(status='published', published_by=by, instant=instant, **entry)
        with open(path, 'w') as fh:
            json.dump(state, fh)

    def test_help_lists_every_flag(self):
        out = self.run_cli('report', '--help').stdout
        for flag in ('--ensure', '--status', '--show', '--verify', '--lint', '--now', '--session', '--all', '--json'):
            self.assertIn(flag, out)

    def test_ensure_writes_the_due_slot_once_and_prints_it(self):
        self.write_lock()
        first = self.report('--ensure', '--all', now=self.NOW)
        self.assertEqual((first.returncode, first.stdout.strip()), (0, 'GENERATED demo 2026-12-05T10:00'))
        again = self.report('--ensure', '--all', now='2026-12-05T10:06:00+00:00')
        self.assertEqual((again.returncode, again.stdout.strip()), (0, ''))

    def test_ensure_for_one_session_covers_only_its_supervision(self):
        self.write_lock(session_id='local_sup1')
        self.write_lock('other', session_id='local_sup2')
        r = self.report('--ensure', '--session', 'local_sup2', now=self.NOW)
        self.assertEqual(r.stdout.strip(), 'GENERATED other 2026-12-05T10:00')
        self.assertFalse(os.path.exists(self.reports_home('demo')))

    def test_status_healthy_prints_ok_and_exits_zero(self):
        self.write_lock(reports='local_rep')
        self.report('--ensure', '--all', now=self.NOW)
        self.publish()
        r = self.report('--status', '--session', 'local_rep', now='2026-12-05T10:20:00+00:00')
        self.assertEqual((r.returncode, r.stdout.strip()), (0, 'OK demo 2026-12-05T10:00 by=reports'))

    def test_status_late_prints_due_and_exits_one(self):
        self.write_lock(reports='local_rep')
        self.report('--ensure', '--all', now=self.NOW)
        r = self.report('--status', '--all', now='2026-12-05T10:50:00+00:00')
        self.assertEqual(r.returncode, 1)
        self.assertIn('DUE demo 2026-12-05T10:00 attempts=0 reason=pending', r.stdout)

    def test_status_names_an_archived_reports_session(self):
        self.write_lock(reports='local_rep', record=False)
        self.report('--ensure', '--all', now=self.NOW)
        r = self.report('--status', '--all', now='2026-12-05T10:50:00+00:00')
        self.assertEqual(r.returncode, 1)
        self.assertIn('DUE demo 2026-12-05T10:00 attempts=0 reason=archived', r.stdout)
        self.assertIn('NOREPORTS demo', r.stdout)

    def test_status_inside_the_grace_is_not_late(self):
        self.write_lock(reports='local_rep')
        self.report('--ensure', '--all', now=self.NOW)
        self.assertEqual(self.report('--status', '--all', now='2026-12-05T10:30:00+00:00').returncode, 0)

    def test_status_missed_when_no_file_exists_past_the_generation_window(self):
        self.write_lock(reports='local_rep')
        r = self.report('--status', '--all', now='2026-12-05T10:40:00+00:00')
        self.assertEqual(r.returncode, 1)
        self.assertIn('MISSED demo 2026-12-05T10:00', r.stdout)

    def test_status_names_a_supervision_without_reports_session(self):
        self.write_lock()
        self.report('--ensure', '--all', now=self.NOW)
        r = self.report('--status', '--all', now='2026-12-05T10:10:00+00:00')
        self.assertEqual(r.returncode, 1)
        self.assertIn('NOREPORTS demo', r.stdout)
        self.assertIn('DUE demo 2026-12-05T10:00 attempts=0 reason=no-session', r.stdout)

    def test_status_of_a_paused_project_is_paused_and_exit_zero(self):
        self.write_lock()
        r = self.report('--status', '--all', now=self.NOW, env=self.pause_bin(True))
        self.assertEqual((r.returncode, r.stdout.strip()), (0, 'PAUSED demo'))

    def test_a_pause_that_ended_before_the_slot_is_not_a_missed_report(self):
        self.write_lock(reports='local_rep')
        history = os.path.join(self.tmp, 'pause-home', 'history')
        os.makedirs(history)
        with open(os.path.join(history, 'demo-20261205120000.json'), 'w') as fh:
            json.dump({'key': 'demo', 'paused_at': '2026-12-05T09:00:00+00:00',
                       'resumed_at': '2026-12-05T12:00:00+00:00'}, fh)
        r = self.report('--status', '--all', now='2026-12-05T12:30:00+00:00',
                        env={'PROJECT_PAUSE_HOME': os.path.join(self.tmp, 'pause-home')})
        self.assertNotIn('MISSED', r.stdout)

    def test_status_off_when_the_option_is_off(self):
        self.config_reports(enabled=False)
        self.write_lock()
        r = self.report('--status', '--all', now=self.NOW)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, 'OFF'))
        self.assertEqual(self.report(now=self.NOW).returncode, 7)

    def test_status_json_carries_the_same_lines(self):
        self.write_lock(reports='local_rep')
        self.report('--ensure', '--all', now=self.NOW)
        self.publish()
        data = json.loads(self.report('--status', '--all', '--json', now='2026-12-05T10:20:00+00:00').stdout)
        self.assertTrue(data['ok'])
        self.assertEqual(data['locks'][0]['lines'], ['OK demo 2026-12-05T10:00 by=reports'])

    def test_show_prints_the_stored_text_and_records_that_it_was_shown(self):
        self.write_lock(reports='local_rep')
        self.report('--ensure', '--all', now=self.NOW)
        r = self.report('--show', '2026-12-05T10:00', '--session', 'local_rep', now='2026-12-05T10:07:00+00:00')
        self.assertEqual(r.returncode, 0)
        with open(os.path.join(self.reports_home(), '2026-12-05T1000.md'), encoding='utf-8') as fh:
            self.assertEqual(r.stdout, fh.read())
        self.assertIn('shown_at', read_json(os.path.join(self.reports_home(), 'state.json'))['slots']['2026-12-05T10:00'])
        self.assertEqual(self.report('--show', 'latest', '--session', 'local_rep').returncode, 0)

    def test_show_of_an_unknown_slot_exits_three(self):
        self.write_lock(reports='local_rep')
        self.assertEqual(self.report('--show', '2026-01-01T10:00', '--session', 'local_rep').returncode, 3)

    def test_verify_matches_and_catches_an_edited_line(self):
        self.write_lock(reports='local_rep')
        self.report('--ensure', '--all', now=self.NOW)
        ok = self.report('--verify', '2026-12-05T10:00', '--session', 'local_rep')
        self.assertEqual((ok.returncode, ok.stdout.strip()), (0, 'VERIFY-OK'))
        path = os.path.join(self.reports_home(), '2026-12-05T1000.md')
        with open(path, encoding='utf-8') as fh:
            lines = fh.read().split('\n')
        lines[4] = lines[4] + ' editada'
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write('\n'.join(lines))
        bad = self.report('--verify', '2026-12-05T10:00', '--session', 'local_rep')
        self.assertEqual((bad.returncode, bad.stdout.strip()), (1, 'VERIFY-DIFF 5'))

    def test_verify_of_a_missing_slot_fails(self):
        self.write_lock(reports='local_rep')
        r = self.report('--verify', '2026-01-01T10:00', '--session', 'local_rep')
        self.assertEqual(r.returncode, 1)

    def test_lint_flags_codes_and_a_missing_objectives_table_and_passes_a_clean_registry(self):
        registry = os.path.join(self.tmp, 'SUPERVISOR-demo.md')
        self.write_lock(registry=registry, reports='local_rep')
        with open(registry, 'w') as fh:
            fh.write('## Meta\n\nUna meta.\n')
        r = self.report('--lint', '--session', 'local_rep')
        self.assertEqual(r.returncode, 1)
        self.assertIn('REPORTLINT no-objectives', r.stdout)
        with open(registry, 'w') as fh:
            fh.write('## Meta\n\nUna meta.\n\n## Objetivos\n\n| Objetivo | Criterio | Estado |\n|---|---|---|\n'
                     '| Cerrar T12 en feature/pagos | hecho | En curso |\n')
        r = self.report('--lint', '--session', 'local_rep')
        self.assertEqual(r.returncode, 1)
        self.assertIn('REPORTLINT internal-code objective 1', r.stdout)
        with open(registry, 'w') as fh:
            fh.write('## Meta\n\nUna meta.\n\n## Objetivos\n\n| Objetivo | Criterio | Estado |\n|---|---|---|\n'
                     '| Cerrar los pagos | un pago de prueba | En curso |\n')
        r = self.report('--lint', '--session', 'local_rep')
        self.assertEqual((r.returncode, r.stdout.strip()), (0, 'REPORTLINT-OK'))

    def test_the_report_for_now_is_printed_and_not_stored(self):
        self.write_lock(reports='local_rep')
        r = self.report('--session', 'local_rep', now=self.NOW)
        self.assertEqual(r.returncode, 0)
        self.assertTrue(r.stdout.startswith('# Informe de demo — sábado 5 de diciembre, 10:05'))
        self.assertFalse(os.path.exists(self.reports_home()))

    def test_two_processes_ensuring_at_once_write_one_report(self):
        import subprocess
        import sys
        self.write_lock()
        procs = [subprocess.Popen([sys.executable, tsl.ENTRY, 'report', '--ensure', '--all', '--now', self.NOW],
                                  stdout=subprocess.PIPE, text=True, env=self.env, cwd=self.tmp) for _ in range(2)]
        lines = [line for p in procs for line in p.communicate()[0].splitlines()]
        self.assertEqual(lines, ['GENERATED demo 2026-12-05T10:00'])
        self.assertEqual(sorted(n for n in os.listdir(self.reports_home()) if n.endswith('.md')), ['2026-12-05T1000.md'])

    def test_a_failing_generator_does_not_change_the_exit_or_the_output_of_the_command(self):
        self.write_lock()
        r = self.report('--ensure', '--all', now=self.NOW, env={'SUPERVISOR_REPORTS_RAISE': '1'})
        self.assertEqual((r.returncode, r.stdout), (0, ''))


class ReportGeneratorsTest(ReportsBase):
    """The watchdog, the watcher and the heartbeat write the due slot by themselves, silently."""

    FAKE_NOW = '2026-12-20T10:05:00+00:00'
    SLOT_ID = FAKE_NOW[:11] + '10:00'
    SLOT = SLOT_ID.replace(':', '') + '.md'

    def setUp(self):
        super().setUp()
        self.env.update(SUPERVISOR_NUDGE='', SUPERVISOR_NOTIFY='', SUPERVISOR_REPORTS_NOW=self.FAKE_NOW,
                        SUPERVISOR_SESSIONS_DIR=self.mkdir('cli-sessions'))
        self.repo_dir = self.repo('proj')
        r = self.run_cli('acquire', '--dir', self.repo_dir, '--session', 'local_sup')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.key = json.loads(self.run_cli('project', '--dir', self.repo_dir, '--json').stdout)['key']
        # `acquire` stamps `started` with the real clock; the fake clock must not be older than that, or the slot
        # counts as one the supervision began after, and nothing is generated
        lock_path = os.path.join(self.home, '.claude', 'supervisor', 'locks', self.key + '.json')
        lock = read_json(lock_path)
        lock['started'] = (datetime.datetime.fromisoformat(self.FAKE_NOW) - datetime.timedelta(days=1)).isoformat(
            timespec='seconds')
        with open(lock_path, 'w') as fh:
            json.dump(lock, fh)

    def slot_files(self):
        folder = self.reports_home(self.key)
        return sorted(n for n in os.listdir(folder) if n.endswith('.md')) if os.path.isdir(folder) else []

    def test_the_watchdog_writes_the_slot_once_across_two_runs_and_prints_nothing_new(self):
        first = self.run_cli('watchdog')
        second = self.run_cli('watchdog')
        self.assertEqual(self.slot_files(), [self.SLOT])
        self.assertEqual((first.returncode, second.returncode), (0, 0))
        self.assertNotIn('GENERATED', first.stdout + second.stdout)
        state = read_json(os.path.join(self.reports_home(self.key), 'state.json'))
        self.assertEqual(list(state['slots']), [self.SLOT_ID])

    def test_a_raising_collector_leaves_the_watchdog_output_and_exit_code_unchanged(self):
        fine = self.run_cli('watchdog')
        shutil_target = self.reports_home(self.key)
        import shutil
        shutil.rmtree(shutil_target)
        broken = self.run_cli('watchdog', env={'SUPERVISOR_REPORTS_RAISE': '1'})
        self.assertEqual((broken.returncode, broken.stdout), (fine.returncode, fine.stdout))
        self.assertEqual(self.slot_files(), [])
        log = Path(self.home) / '.claude' / 'supervisor' / 'report-errors.log'
        self.assertIn('collector forced to fail', log.read_text())

    def test_the_heartbeat_writes_the_slot_and_prints_only_its_own_line(self):
        r = self.run_cli('beat', '--dir', self.repo_dir, '--session', 'local_sup')
        self.assertEqual((r.returncode, r.stdout.strip()), (0, f'BEAT {self.key}'))
        self.assertEqual(self.slot_files(), [self.SLOT])

    def test_the_watcher_writes_the_slot_without_adding_an_event(self):
        r = self.run_cli('wait', '--dir', self.repo_dir, '--owner', 'local_sup', '--interval', '0.1', '--timeout', '1.5',
                         '--all-idle-after', '0')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.split(), ['TIMEOUT', '1.5s'])
        self.assertEqual(self.slot_files(), [self.SLOT])

    def test_the_watcher_of_a_former_owner_writes_nothing(self):
        r = self.run_cli('wait', '--dir', self.repo_dir, '--owner', 'local_old', '--interval', '0.1', '--timeout', '1',
                         '--all-idle-after', '0')
        self.assertEqual(self.slot_files(), [])

    def test_with_the_option_off_no_generator_writes_anything(self):
        self.config_reports(enabled=False)
        self.run_cli('watchdog')
        self.run_cli('beat', '--dir', self.repo_dir, '--session', 'local_sup')
        self.run_cli('wait', '--dir', self.repo_dir, '--owner', 'local_sup', '--interval', '0.1', '--timeout', '1',
                     '--all-idle-after', '0')
        self.assertEqual(self.slot_files(), [])
        self.assertFalse(os.path.exists(self.reports_home(self.key)))

    def test_a_paused_project_gets_no_slot_from_any_generator(self):
        env = self.pause_bin(True)
        self.run_cli('watchdog', env=env)
        self.run_cli('beat', '--dir', self.repo_dir, '--session', 'local_sup', env=env)
        self.assertEqual(self.slot_files(), [])


class ReportsRealLockBase(ReportsBase):
    """A real project with a lock taken through the command, then aged by editing its `started`."""

    def setUp(self):
        super().setUp()
        self.cli = self.mkdir('cli-sessions')
        self.env.update(SUPERVISOR_NUDGE='', SUPERVISOR_NOTIFY='', SUPERVISOR_SESSIONS_DIR=self.cli)
        self.repo_dir = self.repo('demo')
        r = self.run_cli('acquire', '--dir', self.repo_dir, '--session', 'local_sup')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.key = json.loads(self.run_cli('project', '--dir', self.repo_dir, '--json').stdout)['key']

    @property
    def lock_path(self):
        return os.path.join(self.home, '.claude', 'supervisor', 'locks', self.key + '.json')

    def lock(self):
        return read_json(self.lock_path)

    def edit_lock(self, **fields):
        data = self.lock()
        data.update(fields)
        with open(self.lock_path, 'w') as fh:
            json.dump(data, fh)

    def age(self, minutes):
        started = datetime.datetime.now().astimezone() - datetime.timedelta(minutes=minutes)
        self.edit_lock(started=started.isoformat(timespec='seconds'))

    def beat(self, *extra, env=None):
        return self.run_cli('beat', '--dir', self.repo_dir, '--session', 'local_sup', *extra, env=env)

    def cli_record(self, local_id, status='idle', title='x'):
        with open(os.path.join(self.cli, f'cli-{local_id}.json'), 'w') as fh:
            json.dump({'sessionId': f'cli-{local_id}', 'hostSessionId': local_id, 'cwd': self.repo_dir,
                       'pid': os.getpid(), 'status': status, 'name': title}, fh)


class ReportsLockTest(ReportsRealLockBase):
    FLAG = 'SIN SESIÓN DE INFORMES'

    def test_a_young_lock_is_not_flagged(self):
        r = self.beat()
        self.assertNotIn(self.FLAG, r.stderr)

    def test_an_older_lock_without_a_reports_session_is_flagged_everywhere(self):
        self.age(30)
        err = self.beat().stderr
        self.assertTrue([l for l in err.splitlines() if l.startswith(f'{self.FLAG}:')], err)
        listed = self.run_cli('list').stdout.strip().splitlines()[0]
        self.assertTrue(listed.endswith(self.FLAG), listed)
        status = self.run_cli('status', '--dir', self.repo_dir).stdout.strip()
        self.assertTrue(status.endswith(self.FLAG), status)
        title = self.lock().get('title') or '-'
        wd = self.run_cli('watchdog').stdout
        self.assertIn(f'NOREPORTS {self.key} {title} since {self.lock()["started"]}', wd)

    def test_an_archived_reports_session_counts_as_missing(self):
        self.age(30)
        self.app_record('local_r', archived=True, cwd=self.repo_dir)
        self.edit_lock(reports='local_r')
        self.assertIn(self.FLAG, self.beat().stderr)

    def test_a_guard_lock_is_still_a_live_supervision(self):
        self.age(30)
        self.assertEqual(self.beat('--phase', 'guardia').returncode, 0)
        self.assertIn(self.FLAG, self.beat('--phase', 'guardia').stderr)

    def test_option_off_or_paused_project_prints_nothing(self):
        self.age(30)
        for env in (self.pause_bin(True),):
            r = self.beat(env=env)
            self.assertNotIn(self.FLAG, r.stderr)
            self.assertNotIn(self.FLAG, self.run_cli('list', env=env).stdout)
            self.assertNotIn('NOREPORTS', self.run_cli('watchdog', env=env).stdout)
        self.config_reports(enabled=False)
        self.assertNotIn(self.FLAG, self.beat().stderr)
        self.assertNotIn(self.FLAG, self.run_cli('list').stdout)
        self.assertNotIn('NOREPORTS', self.run_cli('watchdog').stdout)

    def test_registering_clears_the_flag_and_shows_the_id(self):
        self.age(30)
        self.app_record('local_r', cwd=self.repo_dir)
        r = self.beat('--reports', 'local_r')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.lock()['reports'], 'local_r')
        self.assertNotIn(self.FLAG, self.beat().stderr)
        self.assertIn('reports=local_r', self.run_cli('status', '--dir', self.repo_dir).stdout)

    def test_a_new_reports_session_moves_the_old_one_to_the_previous_list(self):
        self.app_record('local_r1', cwd=self.repo_dir)
        self.app_record('local_r2', cwd=self.repo_dir)
        self.beat('--reports', 'local_r1')
        self.beat('--reports', 'local_r2')
        lock = self.lock()
        self.assertEqual((lock['reports'], lock['reports_previous']), ('local_r2', ['local_r1']))
        self.beat('--reports', 'local_r2')   # the same id again changes nothing
        self.assertEqual(self.lock()['reports_previous'], ['local_r1'])

    def test_a_claimed_refusal_is_kept_as_a_claim_and_not_as_a_refusal(self):
        self.beat('--reports-declined', 'no se pudo')
        lock = self.lock()
        self.assertEqual(lock.get('reports_declined_claim'), 'no se pudo')
        self.assertNotIn('reports_declined_at', lock)

    def test_the_hint_names_the_one_existing_session_with_the_exact_title(self):
        self.config_reports(auto_adopt=False)   # with it on, beat adopts it instead of hinting
        self.age(30)
        self.app_record('local_r', title='Informes de la supervisión de demo', cwd=self.repo_dir)
        err = self.beat().stderr
        self.assertIn('local_r', err)
        self.assertIn('--reports local_r', err)

    def test_the_hint_lists_both_ids_when_two_sessions_have_the_title(self):
        self.config_reports(auto_adopt=False)   # with it on, beat adopts it instead of hinting
        self.age(30)
        self.app_record('local_a', cwd=self.repo_dir)
        self.app_record('local_b', cwd=self.repo_dir)
        err = self.beat().stderr
        self.assertIn('local_a', err)
        self.assertIn('local_b', err)

    def test_the_hint_without_candidates_says_how_to_open_it(self):
        self.age(30)
        err = self.beat().stderr
        self.assertIn('Informes de la supervisión de demo', err)
        self.assertIn('--reports <local_id>', err)


class ReportsAdoptionTest(ReportsRealLockBase):
    def test_one_candidate_is_adopted_by_the_watchdog_with_one_log_line(self):
        self.age(30)
        self.app_record('local_r', cwd=self.repo_dir)
        out = self.run_cli('watchdog').stdout
        self.assertEqual(self.lock()['reports'], 'local_r')
        self.assertEqual([l for l in out.splitlines() if l.startswith('REPORTS-ADOPTED')],
                         [f'REPORTS-ADOPTED {self.key} local_r «Informes de la supervisión de demo»'])
        self.assertNotIn('NOREPORTS', out)

    PREFIXED = 'demo · Informes de la supervisión de demo'   # the title the child rename gives it

    def test_two_candidates_adopt_the_most_recent_and_list_the_other_untouched(self):
        self.age(30)
        self.app_record('local_a', cwd=self.repo_dir, lastActivityAt=10)
        self.app_record('local_b', title=self.PREFIXED, cwd=self.repo_dir, lastActivityAt=20)
        out = self.run_cli('watchdog').stdout
        self.assertEqual(self.lock()['reports'], 'local_b')
        self.assertIn(f'REPORTS-OTHERS {self.key} local_a', out.splitlines())
        self.assertNotIn('reports_previous', self.lock())
        self.assertNotIn('NOREPORTS', out)

    def test_one_session_listed_under_several_accounts_is_adopted_once_and_never_listed_as_other(self):
        self.age(30)
        for account, activity in (('acct', 5), ('acct-two', 9), ('acct-three', 9), ('acct-four', 1)):
            self.app_record('local_r', cwd=self.repo_dir, account=account, lastActivityAt=activity)
        out = self.run_cli('watchdog').stdout
        self.assertEqual(self.lock()['reports'], 'local_r')
        self.assertIn(f'REPORTS-ADOPTED {self.key} local_r «Informes de la supervisión de demo»', out.splitlines())
        self.assertNotIn('REPORTS-OTHERS', out)

    def test_one_session_listed_under_several_accounts_is_hinted_as_the_only_one(self):
        self.config_reports(auto_adopt=False)
        self.age(30)
        for account in ('acct', 'acct-two', 'acct-three'):
            self.app_record('local_r', cwd=self.repo_dir, account=account)
        err = self.beat().stderr
        self.assertNotIn('Hay varias', err)
        self.assertIn('Ya existe «Informes de la supervisión de demo» (local_r)', err)

    def test_two_sessions_each_listed_under_several_accounts_keep_their_order_by_last_activity(self):
        self.config_reports(auto_adopt=False)
        self.age(30)
        self.app_record('local_a', cwd=self.repo_dir, lastActivityAt=30)
        self.app_record('local_a', cwd=self.repo_dir, account='acct-two', lastActivityAt=1)
        for account in ('acct', 'acct-two', 'acct-three'):
            self.app_record('local_b', cwd=self.repo_dir, account=account, lastActivityAt=20)
        err = self.beat().stderr
        self.assertIn('la de actividad más reciente es local_a', err)
        self.assertEqual(err.count('local_b'), 1)   # named once among the others, not once per account

    def test_the_registered_one_wins_over_any_other_candidate(self):
        self.age(30)
        self.app_record('local_a', cwd=self.repo_dir, lastActivityAt=10)
        self.app_record('local_b', cwd=self.repo_dir, lastActivityAt=20)
        self.edit_lock(reports='local_a')
        out = self.run_cli('watchdog').stdout
        self.assertEqual(self.lock()['reports'], 'local_a')
        self.assertNotIn('REPORTS-ADOPTED', out)

    def test_a_session_with_the_child_title_prefix_is_adopted_and_nothing_asks_for_another(self):
        self.age(30)
        self.app_record('local_r', title=self.PREFIXED, cwd=self.repo_dir)
        out = self.run_cli('watchdog').stdout
        self.assertEqual(self.lock()['reports'], 'local_r')
        self.assertIn(f'REPORTS-ADOPTED {self.key} local_r «{self.PREFIXED}»', out.splitlines())
        self.assertNotIn('NOREPORTS', out)
        self.assertNotIn('SIN SESIÓN DE INFORMES', self.beat().stderr)

    def test_beat_adopts_it_too_instead_of_asking_to_open_one(self):
        self.age(30)
        self.app_record('local_r', title=self.PREFIXED, cwd=self.repo_dir)
        err = self.beat().stderr
        self.assertNotIn('SIN SESIÓN DE INFORMES', err)
        self.assertIn('REPORTS-ADOPTED', err)
        self.assertEqual(self.lock()['reports'], 'local_r')

    def test_a_similar_title_of_a_working_session_is_not_a_candidate(self):
        self.age(30)
        self.app_record('local_x', title='Sesión de informes de conducta', cwd=self.repo_dir)
        self.app_record('local_y', title='Informes de la supervisión de demo y más cosas', cwd=self.repo_dir)
        self.app_record('local_z', title='demo · Informes de la supervisión de otro', cwd=self.repo_dir)
        self.run_cli('watchdog')
        self.assertNotIn('reports', self.lock())

    def test_the_questions_and_closing_sessions_are_never_adopted(self):
        self.age(30)
        self.app_record('local_box', cwd=self.repo_dir)
        self.app_record('local_closer', cwd=self.repo_dir)
        self.edit_lock(mailbox='local_box', closer='local_closer')
        self.run_cli('watchdog')
        self.assertNotIn('reports', self.lock())

    def test_a_session_of_another_project_is_not_adopted(self):
        self.age(30)
        self.app_record('local_far', cwd=self.mkdir('elsewhere'))
        self.run_cli('watchdog')
        self.assertNotIn('reports', self.lock())

    def test_with_auto_adopt_off_nothing_is_adopted(self):
        self.config_reports(auto_adopt=False)
        self.age(30)
        self.app_record('local_r', cwd=self.repo_dir)
        out = self.run_cli('watchdog').stdout
        self.assertNotIn('reports', self.lock())
        self.assertIn('NOREPORTS', out)


class ReportsHelperTest(ReportsRealLockBase):
    def register(self, local_id='local_r', status='idle'):
        self.app_record(local_id, title='otro título cualquiera', cwd=self.repo_dir)
        self.cli_record(local_id, status, 'otro título cualquiera')
        self.edit_lock(reports=local_id)

    def test_the_reports_session_is_not_open_work_and_does_not_block_release(self):
        self.register(status='busy')
        opened = json.loads(self.run_cli('open', '--dir', self.repo_dir, '--json').stdout)
        self.assertEqual(opened['open'], [])
        r = self.run_cli('release', '--dir', self.repo_dir, '--session', 'local_sup', '--verdict', 'x')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_a_previous_reports_session_is_a_helper_too(self):
        self.app_record('local_old', title='otro', cwd=self.repo_dir)
        self.cli_record('local_old', 'idle', 'otro')
        self.edit_lock(reports_previous=['local_old'])
        opened = json.loads(self.run_cli('open', '--dir', self.repo_dir, '--json').stdout)
        self.assertEqual(opened['open'], [])

    def test_an_unregistered_session_is_open_work(self):
        self.app_record('local_other', title='otro título cualquiera', cwd=self.repo_dir)
        self.cli_record('local_other', 'idle', 'otro título cualquiera')
        opened = json.loads(self.run_cli('open', '--dir', self.repo_dir, '--json').stdout)
        self.assertEqual([r['id'] for r in opened['open']], ['local_other'])

    def reports_rows(self, titles, ids=()):
        """closing.is_reports_row for a row of each title (and for each registered id), against the real lock."""
        return self.call(f"""
closing = lock._module('closing')
owner = json.load(open({self.lock_path!r}))
rows = [{{'id': 'row%d' % i, 'title': t}} for i, t in enumerate({list(titles)!r})] + [{{'id': i, 'title': 'x'}} for i in {list(ids)!r}]
print(json.dumps([bool(closing.is_reports_row(r, owner)) for r in rows]))
""")

    def test_a_child_that_only_mentions_the_reports_session_stays_in_the_census(self):
        self.assertEqual(self.reports_rows(['demo · Revisar el informes de la supervisión de otro módulo',
                                            'Arreglar informes de la supervisión de demo en el registro']),
                         [False, False])

    def test_the_reports_title_alone_or_as_the_child_rename_leaves_it_is_a_helper(self):
        self.assertEqual(self.reports_rows(['Informes de la supervisión de demo',
                                            'demo · Informes de la supervisión de demo']), [True, True])

    def test_the_registered_ids_are_recognised_whatever_the_title(self):
        self.edit_lock(reports='local_r', reports_previous=['local_old'])
        self.assertEqual(self.reports_rows([], ids=['local_r', 'local_old', 'local_other']), [True, True, False])

    def test_with_the_option_off_a_session_with_the_title_is_ordinary_work(self):
        self.config_reports(enabled=False)
        self.app_record('local_r', cwd=self.repo_dir)
        self.cli_record('local_r', 'idle', 'Informes de la supervisión de demo')
        opened = json.loads(self.run_cli('open', '--dir', self.repo_dir, '--json').stdout)
        self.assertEqual([r['id'] for r in opened['open']], ['local_r'])

    def watch_while(self, local_id, flip):
        import subprocess
        import sys
        ready, hold = os.path.join(self.tmp, 'ready'), os.path.join(self.tmp, 'hold')
        open(hold, 'w').close()
        env = dict(self.env, SUPERVISOR_WAIT_READY=ready, SUPERVISOR_WAIT_HOLD=hold)
        proc = subprocess.Popen([sys.executable, tsl.ENTRY, 'wait', '--dir', self.repo_dir, '--owner', 'local_sup',
                                 '--interval', '0.2', '--timeout', '3', '--all-idle-after', '0', '--guard'],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, cwd=self.tmp)
        try:
            for _ in range(600):
                if os.path.exists(ready):
                    break
                subprocess.run(['sleep', '0.05'])
            flip()
            os.remove(hold)
            out, _ = proc.communicate(timeout=60)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
        return out.splitlines()

    def appear(self, local_id):
        self.cli_record(local_id, 'busy', 'x')
        self.app_record(local_id, title='otro título cualquiera', cwd=self.repo_dir, completedTurns=7)

    def test_the_watcher_ignores_the_registered_reports_session_without_an_exclude_flag(self):
        self.edit_lock(reports='local_r')
        lines = self.watch_while('local_r', lambda: self.appear('local_r'))
        self.assertEqual([l for l in lines if 'local_r' in l], [], lines)

    def test_the_same_new_session_unregistered_is_reported(self):
        lines = self.watch_while('local_u', lambda: self.appear('local_u'))
        self.assertIn('NEW local_u', lines)

    def test_registering_while_the_watcher_runs_hides_it_from_then_on(self):
        def flip():
            self.edit_lock(reports='local_r')
            subprocess_sleep()
            self.appear('local_r')
        import time
        subprocess_sleep = lambda: time.sleep(0.6)
        lines = self.watch_while('local_r', flip)
        self.assertEqual([l for l in lines if 'local_r' in l], [], lines)


class ReportsTitlesTest(ReportsRealLockBase):
    def setUp(self):
        super().setUp()
        self.age(30)

    def titles(self, *extra):
        return self.run_cli('titles', '--session', 'local_sup', *extra).stdout.splitlines()

    def test_a_reports_session_with_another_title_is_renamed_and_detached(self):
        self.app_record('local_r', title='otro', cwd=self.repo_dir, spawnedFrom={'sessionId': 'local_sup'})
        self.edit_lock(reports='local_r')
        lines = self.titles()
        self.assertIn('RENAME local_r reports «otro» -> «Informes de la supervisión de demo»', lines)
        self.assertIn('DETACH local_r reports (cuelga de local_sup)', lines)

    def test_a_previous_reports_session_gets_the_title_with_the_suffix(self):
        self.app_record('local_old', title='Informes de la supervisión de demo', cwd=self.repo_dir)
        self.edit_lock(reports_previous=['local_old'])
        self.assertIn('RENAME local_old reports-previous «Informes de la supervisión de demo» -> '
                      '«Informes de la supervisión de demo (anterior)»', self.titles())

    def test_the_child_rename_leaves_a_reports_session_with_the_prefix_alone(self):
        self.app_record('local_c', title='demo · Informes de la supervisión de demo', cwd=self.repo_dir,
                        spawnedFrom={'sessionId': 'local_sup'})
        self.app_record('local_e', title='Informes de la supervisión de demo', cwd=self.repo_dir,
                        spawnedFrom={'sessionId': 'local_sup'})
        lines = self.titles()
        self.assertEqual([l for l in lines if 'local_c' in l or 'local_e' in l], [], lines)

    def test_a_right_title_at_top_level_prints_nothing(self):
        self.app_record('local_r', title='Informes de la supervisión de demo', cwd=self.repo_dir)
        self.edit_lock(reports='local_r')
        self.assertEqual([l for l in self.titles() if 'local_r' in l], [])

    def test_the_session_flag_finds_the_lock_by_its_reports_id(self):
        self.app_record('local_r', title='otro', cwd=self.repo_dir)
        self.edit_lock(reports='local_r')
        r = self.run_cli('titles', '--session', 'local_r')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('RENAME local_r reports', r.stdout)

    def test_remote_control_lists_the_reports_session_when_the_option_is_on(self):
        self.app_record('local_r', title='Informes de la supervisión de demo', cwd=self.repo_dir)
        self.edit_lock(reports='local_r')
        self.write_config_rc()
        out = self.run_cli('rc').stdout
        self.assertIn('RC local_r reports', out)

    def write_config_rc(self):
        path = os.path.join(self.config, 'supervision.json')
        with open(path, 'w') as fh:
            json.dump({'remote_control_always': True}, fh)


class ReportsStopTest(ReportsRealLockBase):
    """The supervisor's Stop links: open the reports session in a developer turn, the lint gate, the ladder's rung 2."""
    TITLE = 'Informes de la supervisión de demo'
    OFFER = 'mcp__ccd_session__start_session'

    def setUp(self):
        super().setUp()
        self.app_record('local_sup', title='Supervisión de demo', cwd=self.repo_dir, cliSessionId='cli-sup')
        self.transcript = os.path.join(self.tmp, 'sup.jsonl')
        open(self.transcript, 'w').close()
        self.clock = 0.0

    PARTE = ('En espera, no parada. Esperamos a que la implementadora pase las pruebas completas; sin ese verde no se '
             'integra. Lo acabo de comprobar: su trabajo es el primero de la cola (`heavy-job status`: primero de 10) y '
             'main no se ha movido (`git log -1 origin/main`: 3f2a9c1). ' + 'Sigo mirando la cola y relanzo si muere. ' * 4)

    def stamp(self):
        import time
        self.clock = max(self.clock + 0.002, time.time())
        return datetime.datetime.fromtimestamp(self.clock, datetime.timezone.utc).strftime(
            '%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z'

    def write(self, *records):
        with open(self.transcript, 'a') as fh:
            for rec in records:
                fh.write(json.dumps({'timestamp': self.stamp(), **rec}) + '\n')

    def developer(self, text='sigue con lo que estabas haciendo'):
        self.write({'type': 'user', 'origin': {'kind': 'human'}, 'message': {'role': 'user', 'content': text}})

    def automatic(self):
        self.write({'type': 'user', 'origin': {'kind': 'task-notification'},
                    'message': {'role': 'user', 'content': '<task-notification>una tarea acabó</task-notification>'}})

    def stop(self, text=None, active=False):
        text = self.PARTE if text is None else text
        payload = {'hook_event_name': 'Stop', 'session_id': 'cli-sup', 'cwd': self.repo_dir,
                   'stop_hook_active': active, 'last_assistant_message': text, 'transcript_path': self.transcript,
                   'background_tasks': [{'status': 'running', 'command':
                                         '~/.claude/scripts/supervisor-lock wait --owner local_sup --timeout 600'}]}
        r = self.run_cli('hook', stdin=json.dumps(payload))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn('Traceback', r.stderr)
        return json.loads(r.stdout)['reason'] if r.stdout.strip() else ''

    def offer(self, ident, result, error=False, title=None):
        self.write({'type': 'assistant', 'message': {'role': 'assistant', 'content': [
            {'type': 'tool_use', 'id': ident, 'name': self.OFFER, 'input': {'title': title or self.TITLE, 'prompt': 'x'}}]}},
            {'type': 'user', 'message': {'role': 'user', 'content': [
                {'type': 'tool_result', 'tool_use_id': ident, 'content': result, 'is_error': error}]}})

    def hook_state(self):
        return read_json(os.path.join(self.home, '.claude', 'supervisor', 'reports', self.key, 'hook.json'))

    def test_a_developer_turn_without_a_reports_session_blocks_once_with_the_call(self):
        self.age(30)
        self.developer()
        reason = self.stop()
        for piece in (self.TITLE, 'start_session', 'beat --session local_sup --reports', 'detach_session', 'Messenger'):
            self.assertIn(piece, reason)
        self.assertEqual(self.stop(active=True), '')

    def test_an_automatic_turn_does_not_block_for_it(self):
        self.age(30)
        self.automatic()
        self.assertNotIn(self.TITLE, self.stop())

    def test_the_next_automatic_turn_after_a_developer_one_does_not_block_either(self):
        self.age(30)
        self.developer()
        self.assertIn(self.TITLE, self.stop())
        self.automatic()
        self.assertNotIn(self.TITLE, self.stop())

    def test_a_developer_turn_adopts_a_session_with_the_prefixed_title_instead_of_asking_for_one(self):
        self.age(30)
        self.app_record('local_r', title='demo · ' + self.TITLE, cwd=self.repo_dir)
        self.developer()
        self.assertNotIn('start_session', self.stop())
        self.assertEqual(self.lock()['reports'], 'local_r')

    def test_a_final_text_that_raises_does_not_switch_off_the_later_controls(self):
        payload = {'hook_event_name': 'Stop', 'session_id': 'cli-sup', 'cwd': self.repo_dir, 'stop_hook_active': False,
                   'last_assistant_message': self.PARTE, 'transcript_path': self.transcript, 'background_tasks': []}
        out = self.python(tsl.LOADER + f"""
import json
lock = load('supervisor_lock')
hook, language = lock._module('hook'), lock._module('language')
def over_budget(payload, session):
    raise TimeoutError('transcript scan over budget')
language.final_text = over_budget
print(json.dumps(hook.hook_decide({json.dumps(payload)!r})))
""")
        decided = json.loads(out)
        self.assertTrue(decided, 'the hook returned nothing')
        self.assertIn('sin vigilante', json.loads(decided)['reason'])

    def test_a_young_lock_or_a_registered_session_is_not_asked(self):
        self.developer()
        self.assertNotIn(self.TITLE, self.stop())
        self.age(30)
        self.app_record('local_r', cwd=self.repo_dir)
        self.edit_lock(reports='local_r')
        self.developer()
        self.assertNotIn(self.TITLE, self.stop())

    def test_the_option_off_asks_nothing(self):
        self.config_reports(enabled=False)
        self.age(30)
        self.developer()
        self.assertNotIn(self.TITLE, self.stop())

    def test_a_paused_project_asks_nothing(self):
        self.age(30)
        self.developer()
        self.env.update(self.pause_bin(True))
        self.assertEqual(self.stop(), '')

    def test_a_refusal_in_the_transcript_is_recorded_and_not_asked_again(self):
        self.age(30)
        self.developer()
        self.offer('t1', 'La app rechazó abrir la sesión: solo en un turno del desarrollador', error=True)
        self.assertNotIn(self.TITLE, self.stop())
        lock = self.lock()
        self.assertIn('rechaz', lock['reports_declined_text'])
        self.assertTrue(lock['reports_declined_at'])
        self.developer()
        self.assertNotIn(self.TITLE, self.stop())

    def test_a_refusal_of_another_session_is_not_this_ones(self):
        self.age(30)
        self.developer()
        self.offer('t1', 'rechazado', error=True, title='Otra sesión de trabajo')
        self.assertIn(self.TITLE, self.stop())
        self.assertNotIn('reports_declined_at', self.lock())

    def test_a_claimed_refusal_without_a_call_does_not_count(self):
        self.age(30)
        self.beat('--reports-declined', 'no se pudo')
        self.developer()
        self.assertIn(self.TITLE, self.stop())

    def test_the_wait_ends_on_the_next_developer_turn_after_the_delay(self):
        self.age(30)
        recent = datetime.datetime.now().astimezone() - datetime.timedelta(minutes=30)
        self.edit_lock(reports_declined_at=recent.isoformat(timespec='seconds'), reports_declined_text='no')
        self.developer()
        self.assertNotIn(self.TITLE, self.stop())
        old = datetime.datetime.now().astimezone() - datetime.timedelta(hours=3)
        self.edit_lock(reports_declined_at=old.isoformat(timespec='seconds'))
        self.developer()
        self.assertIn(self.TITLE, self.stop())

    def test_the_marker_message_is_not_a_developer_input(self):
        out = self.python(tsl.LOADER + """
import json
lock = load('supervisor_lock')
human, settings = lock._module('human_turns'), lock._module('settings')
rec = lambda text: {'type': 'user', 'origin': {'kind': 'human'}, 'message': {'content': text}}
print(json.dumps([human.human_input(rec('hola')), human.human_input(rec(settings.REPORTS_MARKER + ' demo, informe'))]))
""")
        self.assertEqual(json.loads(out), [True, False])

    # ---- the lint gate

    def registry(self, text):
        path = os.path.join(self.tmp, 'SUPERVISOR-demo.md')
        with open(path, 'w') as fh:
            fh.write(text)
        self.edit_lock(registry=path)

    BAD = '## Meta\nQue el producto salga.\n'
    CODE = ('## Objetivos\n| Objetivo | Criterio | Estado |\n|---|---|---|\n'
            '| Terminar T3.2 en local_ab12cd34 | pruebas en verde | en curso |\n')

    def test_lint_findings_block_once_per_report_turn_however_often_the_registry_changes(self):
        blocks = []
        for n in range(20):   # a supervisor rewrites its registry every round: still one block in this report turn
            self.registry((self.BAD if n % 2 else self.CODE) + f'\n<!-- ronda {n} -->\nnota {n}\n')
            reason = self.stop()
            if 'el informe a horas fijas' in reason:
                blocks.append(reason)
        self.assertEqual(len(blocks), 1, blocks)
        self.assertIn('objetivo 1', blocks[0])   # it names the concrete cell
        self.assertIn('códigos internos', blocks[0])
        self.assertIn('REPORTLINT', self.run_cli('report', '--lint', '--session', 'local_sup').stdout)   # on demand

    def test_the_next_report_turn_may_ask_again(self):
        self.registry(self.CODE)
        self.assertIn('códigos internos', self.stop())
        self.assertEqual(self.stop(), '')
        state = self.hook_state()
        state['lint_turn'] = '2000-01-01T10:00'   # the turn of an earlier slot
        with open(os.path.join(self.home, '.claude', 'supervisor', 'reports', self.key, 'hook.json'), 'w') as fh:
            json.dump(state, fh)
        self.assertIn('códigos internos', self.stop())

    LONG = ('Que la aplicación arranque en menos de dos segundos en un móvil de gama baja. Para eso se reduce el '
            'paquete inicial y las pantallas secundarias se cargan solo cuando hacen falta, sin cambiar lo que ve el '
            'usuario. También se mide en tres modelos distintos y se anota el resultado de cada uno en la tabla de '
            'seguimiento del proyecto para compararlo con la versión anterior.')
    REALISTIC = ('# Registro de la supervisión de demo\n\n## Meta (F0b)\nDejar la versión 2 publicada en '
                 'pre-producción y comprobada desde fuera (fuente: docs/meta.md).\n\n'
                 '## Objetivos (F0b)\n| Objetivo | Criterio de hecho | Estado | Fuente |\n|---|---|---|---|\n'
                 '| Que los pagos con tarjeta funcionen | Un pago de prueba completo | hecho (verificado: python3 -m '
                 'unittest tests/test_pagos.py) | docs/meta.md |\n'
                 '| Que el informe diario llegue a su hora | Tres informes seguidos | hecho (verificado: make smoke) | '
                 'orden |\n'
                 '| Revisar los textos de la tienda | Los revisa una persona | espera autorización | orden |\n'
                 '| Publicar la versión nueva cuando pasen las pruebas (rama feature/v2) | Está en pre-producción | '
                 'en curso | orden |\n'
                 f'| {LONG} | Medido en tres móviles | en curso | orden |\n\n'
                 '## Trabajo en vuelo (§W)\n| Unidad | Tipo | Dueño | Inicio | Plazo | Última señal | Estado |\n'
                 '|---|---|---|---|---|---|---|\n'
                 '| local_ab12cd34-ef56 | sesión | supervisora | 10:00 | 12:00 | 10:30 | implementando T3.2 en '
                 'feature/pagos |\n'
                 '| 3f2a9c1d | CI | nube | 09:00 | 11:00 | 10:40 | esperando |\n'
                 '| feature/textos | rama | local_99aa88bb | 08:00 | 12:00 | 10:00 | en curso |\n')

    def test_a_realistic_registry_gives_no_finding_for_what_the_report_does_not_print(self):
        self.registry(self.REALISTIC)
        r = self.run_cli('report', '--lint', '--session', 'local_sup')
        self.assertEqual((r.returncode, r.stdout.strip()), (0, 'REPORTLINT-OK'))
        self.assertEqual(self.stop(), '')
        text = self.run_cli('report', '--session', 'local_sup').stdout
        self.assertIn('- Que los pagos con tarjeta funcionen — hecho y comprobado', text)
        self.assertIn('- Publicar la versión nueva cuando pasen las pruebas (rama) — en curso', text)
        self.assertIn('Meta: Dejar la versión 2 publicada en pre-producción y comprobada desde fuera (fuente).', text)
        self.assertIn(self.LONG.split('. ')[0] + '. ', text)   # cut after a whole sentence, not in a word
        self.assertNotIn('seguimiento del proyecto', text)
        for code in ('local_', 'feature/', '3f2a9c1d', 'T3.2', 'docs/meta.md', 'tests/test_pagos.py', '…:'):
            self.assertNotIn(code, text)

    def test_a_clean_registry_and_a_missing_one_do_not_block(self):
        self.assertEqual(self.stop(), '')
        self.registry('## Objetivos\n| Objetivo | Criterio | Estado |\n|---|---|---|\n'
                      '| Que el login funcione | un usuario entra | en curso |\n')
        self.assertEqual(self.stop(), '')

    # ---- rung 2: the supervisor delivers

    def slot_in_the_past(self, minutes=50):
        instant = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=minutes)
        hhmm = instant.strftime('%H:%M')
        self.config_reports(slots=[hhmm])
        self.age(600)
        self.edit_lock(registry='')
        later = (instant + datetime.timedelta(minutes=1)).isoformat(timespec='seconds')
        r = self.run_cli('report', '--ensure', '--session', 'local_sup', '--now', later)
        self.assertEqual(r.returncode, 0, r.stderr)
        slot = instant.strftime('%Y-%m-%dT%H:%M')
        self.assertIn(f'GENERATED {self.key} {slot}', r.stdout)
        return slot

    def test_an_undelivered_slot_blocks_at_most_twice_naming_the_show_command(self):
        slot = self.slot_in_the_past()
        first = self.stop()
        self.assertIn(f'report --show {slot} --session local_sup', first)
        self.assertIn(slot[11:16], first)
        self.assertIn(f'report --show {slot}', self.stop())
        self.assertEqual(self.stop(), '')

    def test_a_final_text_with_the_stored_report_publishes_it_as_the_supervisors(self):
        slot = self.slot_in_the_past()
        stored = self.run_cli('report', '--show', slot, '--session', 'local_sup').stdout
        self.assertEqual(self.stop(self.PARTE + '\n\n' + stored), '')
        entry = read_json(os.path.join(self.home, '.claude', 'supervisor', 'reports', self.key, 'state.json'))
        entry = entry['slots'][slot]
        self.assertEqual((entry['status'], entry['published_by']), ('published', 'supervisor'))
        self.assertEqual(self.stop(), '')

    def test_the_supervisors_text_counts_also_on_a_retry(self):
        slot = self.slot_in_the_past()
        stored = self.run_cli('report', '--show', slot, '--session', 'local_sup').stdout
        self.stop(stored, active=True)
        state = read_json(os.path.join(self.home, '.claude', 'supervisor', 'reports', self.key, 'state.json'))
        self.assertEqual(state['slots'][slot]['status'], 'published')

    def test_a_slot_with_a_working_reports_session_is_not_taken_over(self):
        slot = self.slot_in_the_past()
        self.app_record('local_r', cwd=self.repo_dir)
        self.edit_lock(reports='local_r')
        self.assertEqual(self.stop(), '')
        self.assertNotIn(slot, self.stop())


def clock_env(iso):
    return {'SUPERVISOR_REPORTS_NOW': iso}


class ReportsDeliveryBase(ReportsRealLockBase):
    """A supervision with a registered reports session and a fixed past start, driven with a fake clock."""
    DAY = '2026-12-05'
    MARKER = '[informe de supervisión]'

    def setUp(self):
        super().setUp()
        self.app_record('local_r', cwd=self.repo_dir, cliSessionId='cli-r')
        self.edit_lock(reports='local_r', started='2026-12-01T09:00:00+00:00')

    def at(self, hhmm):
        return f'{self.DAY}T{hhmm}:00+00:00'

    def ensure(self, hhmm):
        r = self.run_cli('report', '--ensure', '--session', 'local_sup', '--now', self.at(hhmm))
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def revive(self, hhmm, **env):
        r = self.run_cli('revive', '--json', env=dict(clock_env(self.at(hhmm)), **env))
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        out['reports'] = [t for t in out['targets'] if t['reason'] == 'report']
        return out

    def state(self):
        return read_json(os.path.join(self.reports_home(self.key), 'state.json'))['slots']

    def stored(self, slot):
        with open(os.path.join(self.reports_home(self.key), slot.replace(':', '') + '.md'), encoding='utf-8') as fh:
            return fh.read()


class ReportsReviveTest(ReportsDeliveryBase):
    """`revive` wakes the reports session with the report itself, spaced, bounded and only for the newest slot."""

    def test_a_due_slot_is_planned_with_the_marker_and_the_stored_report_between_two_lines(self):
        self.assertIn('GENERATED', self.ensure('10:02'))
        out = self.revive('10:05')
        (target,) = out['reports']
        self.assertEqual((target['session_id'], target['slot'], target['attempt']), ('local_r', f'{self.DAY}T10:00', 1))
        message = target['message']
        self.assertTrue(message.startswith(self.MARKER))
        self.assertEqual(message.split('\n')[1], '---')
        self.assertEqual(message.split('\n')[-1], '---')
        self.assertEqual('\n'.join(message.split('\n')[2:-1]), self.stored(f'{self.DAY}T10:00').rstrip('\n'))
        first = message.split('\n')[0]
        self.assertIn('10:00', first)
        self.assertNotIn('local_', first)
        entry = read_json(os.path.join(self.home, '.claude', 'supervisor', 'revive.json'))['report:' + self.key]
        import hashlib
        self.assertEqual((entry['kind'], entry['session'], entry['cli']), ('report', 'local_r', 'cli-r'))
        self.assertEqual(entry['message_sha'], hashlib.sha256(message.strip().encode('utf-8')).hexdigest())

    def test_the_text_line_of_the_plan_names_session_lock_slot_and_attempt(self):
        self.ensure('10:02')
        r = self.run_cli('revive', env=clock_env(self.at('10:05')))
        self.assertIn(f'REPORT local_r {self.key} {self.DAY}T10:00 attempt=1/3', r.stdout)

    def test_a_busy_reports_session_is_skipped(self):
        self.ensure('10:02')
        self.cli_record('local_r', status='busy')
        out = self.revive('10:05')
        self.assertEqual(out['reports'], [])
        self.assertTrue(any(n.startswith('BUSY local_r') for n in out['notes']), out['notes'])
        self.assertEqual(self.state()[f'{self.DAY}T10:00']['attempts'], 0)

    def test_attempts_are_spaced_bounded_and_then_given_up(self):
        self.ensure('10:02')
        slot = f'{self.DAY}T10:00'
        self.assertEqual(len(self.revive('10:05')['reports']), 1)
        wait = self.revive('10:12')
        self.assertEqual(wait['reports'], [])
        self.assertTrue(any(n.startswith('WAIT-REPORT') for n in wait['notes']), wait['notes'])
        self.assertEqual([t['attempt'] for t in self.revive('10:20')['reports']], [2])
        self.assertEqual([t['attempt'] for t in self.revive('10:35')['reports']], [3])
        self.assertEqual(self.revive('10:40')['reports'], [])
        last = self.revive('10:50')
        self.assertEqual(last['reports'], [])
        self.assertTrue(any(n.startswith(f'GIVEUP-REPORT {self.key} {slot}') for n in last['notes']), last['notes'])
        self.assertEqual(self.state()[slot]['status'], 'giveup')
        self.assertEqual(self.revive('11:10')['reports'], [])
        revive_json = read_json(os.path.join(self.home, '.claude', 'supervisor', 'revive.json'))
        self.assertNotIn('report:' + self.key, revive_json)

    def test_only_the_newest_slot_is_planned_and_the_older_one_is_named_in_its_report(self):
        self.ensure('02:03')
        self.ensure('10:02')
        out = self.revive('10:05')
        self.assertEqual([t['slot'] for t in out['reports']], [f'{self.DAY}T10:00'])
        self.assertEqual(self.state()[f'{self.DAY}T02:00']['status'], 'superseded')
        self.assertIn('02:00', self.stored(f'{self.DAY}T10:00').split('## 6.')[1])

    def test_a_published_slot_plans_nothing_and_forgets_its_entry(self):
        self.ensure('10:02')
        self.revive('10:05')
        path = os.path.join(self.reports_home(self.key), 'state.json')
        state = read_json(path)
        state['slots'][f'{self.DAY}T10:00'].update(status='published', published_by='reports')
        with open(path, 'w') as fh:
            json.dump(state, fh)
        self.assertEqual(self.revive('10:25')['reports'], [])
        revive_json = read_json(os.path.join(self.home, '.claude', 'supervisor', 'revive.json'))
        self.assertNotIn('report:' + self.key, revive_json)

    def test_an_archived_or_missing_reports_session_is_not_woken(self):
        self.ensure('10:02')
        self.app_record('local_r', archived=True, cwd=self.repo_dir, cliSessionId='cli-r')
        self.assertEqual(self.revive('10:05')['reports'], [])

    def test_the_option_off_plans_nothing(self):
        self.ensure('10:02')
        self.config_reports(enabled=False)
        self.assertEqual(self.revive('10:05')['reports'], [])

    def test_an_account_without_usage_holds_the_wake_and_a_later_run_sends_it(self):
        self.ensure('10:02')
        held = self.revive('10:05', SUPERVISOR_USAGE='no')
        self.assertEqual(held['reports'], [])
        self.assertTrue(any('out of usage' in n for n in held['notes']), held['notes'])
        self.assertEqual(len(self.revive('10:20', SUPERVISOR_USAGE='yes')['reports']), 1)

    def test_a_standby_machine_wakes_nobody(self):
        self.ensure('10:02')
        self.env['MACHINE_ROLE_HOST'] = 'this-host'
        with open(os.path.join(self.config, 'machine-role.json'), 'w') as fh:
            json.dump({'hosts': {'this-host': 'standby'}, 'default': 'active'}, fh)
        held = self.revive('10:05')
        self.assertEqual(held['reports'], [])
        self.assertTrue(any('standby' in n for n in held['notes']), held['notes'])

    def test_a_paused_project_wakes_nobody_and_generates_nothing(self):
        env = self.pause_bin(True)
        self.env.update(env)
        self.assertEqual(self.ensure('10:02'), '')
        self.assertEqual(self.revive('10:05')['reports'], [])

    def test_a_fallback_episode_holds_the_wakes_and_afterwards_only_the_newest_slot_goes(self):
        self.ensure('10:02')
        script = os.path.join(self.home, '.claude', 'scripts', 'fallback-mode')
        folder = os.path.join(self.home, '.claude', 'state', 'fallback-mode')
        os.makedirs(os.path.dirname(script), exist_ok=True)
        os.makedirs(folder, exist_ok=True)
        open(script, 'w').close()
        import time
        state_file = os.path.join(folder, 'state.json')
        with open(state_file, 'w') as fh:
            json.dump({'mode': 'fallback', 'episode': 4, 'written_at': time.time()}, fh)
        self.assertEqual(self.revive('10:05')['reports'], [])
        self.ensure('18:02')
        self.assertEqual(self.revive('18:05')['reports'], [])
        os.remove(state_file)
        out = self.revive('19:15')
        self.assertEqual([t['slot'] for t in out['reports']], [f'{self.DAY}T18:00'])
        self.assertEqual(self.state()[f'{self.DAY}T10:00']['status'], 'superseded')


    def start_episode(self):
        import time
        script = os.path.join(self.home, '.claude', 'scripts', 'fallback-mode')
        folder = os.path.join(self.home, '.claude', 'state', 'fallback-mode')
        os.makedirs(os.path.dirname(script), exist_ok=True)
        os.makedirs(folder, exist_ok=True)
        open(script, 'w').close()
        with open(os.path.join(folder, 'state.json'), 'w') as fh:
            json.dump({'mode': 'fallback', 'episode': 4, 'written_at': time.time()}, fh)

    def test_a_held_report_wake_spends_no_attempt_and_leaves_its_slot_and_plan_alone(self):
        self.ensure('10:02')
        self.start_episode()
        out = self.revive('10:05')
        self.assertEqual(out['reports'], [])
        self.assertTrue(any(n.startswith(f'HOLD-REPORT local_r {self.key}') for n in out['notes']), out['notes'])
        entry = self.state()[f'{self.DAY}T10:00']
        self.assertEqual((entry['status'], entry['attempts']), ('generated', 0))
        self.assertNotIn('planned_at', entry)
        revive_json = os.path.join(self.home, '.claude', 'supervisor', 'revive.json')
        self.assertNotIn('report:' + self.key, read_json(revive_json) if os.path.exists(revive_json) else {})

    def test_a_plan_project_report_wake_still_goes_out_during_an_episode(self):
        self.ensure('10:02')
        self.start_episode()
        with open(os.path.join(self.config, 'fallback-mode.json'), 'w') as fh:
            json.dump({'plan_projects': ['demo']}, fh)
        (target,) = self.revive('10:05')['reports']
        self.assertEqual((target['session_id'], target['slot'], target['attempt']), ('local_r', f'{self.DAY}T10:00', 1))
        self.assertEqual(self.state()[f'{self.DAY}T10:00']['attempts'], 1)


    def deferred_passes(self, deferral, **env):
        """Four passes `retry_min` apart that each plan the report and then hold it back with `deferral`."""
        for hhmm in ('10:05', '10:20', '10:35', '10:50'):
            out = self.revive(hhmm, **env)
            self.assertEqual(out['reports'], [])
            self.assertTrue(any(n.startswith('DEFER local_r ') and deferral in n for n in out['notes']), out['notes'])
        entry = self.state()[f'{self.DAY}T10:00']
        self.assertEqual((entry['status'], entry['attempts']), ('generated', 0))
        self.assertNotIn('planned_at', entry)

    def test_a_wake_deferred_for_approval_spends_no_attempt_and_goes_out_once_approved(self):
        from scripts.toolkit.tests.pieces._fake_approval import FakeApproval
        approval = FakeApproval(self.tmp)
        approval.verdicts({'local_r': ['WAIT approval', '400 000 tokens']})
        self.ensure('10:02')
        self.deferred_passes('approval', SUPERVISOR_RESUME_APPROVAL=approval.path)
        approval.verdicts({})
        self.assertEqual([t['attempt'] for t in self.revive('10:51', SUPERVISOR_RESUME_APPROVAL=approval.path)
                          ['reports']], [1])
        self.assertEqual(self.state()[f'{self.DAY}T10:00']['attempts'], 1)

    def test_a_wake_deferred_by_the_cap_per_pass_spends_no_attempt(self):
        with open(os.path.join(self.config, 'supervision.json'), 'w') as fh:
            json.dump({'revive_max_per_pass': 1}, fh)
        other = self.write_lock('other', session_id='local_dead', heartbeat='2026-12-01T10:00:00+00:00')
        self.assertEqual(other['session_id'], 'local_dead')
        self.ensure('10:02')
        first = self.revive('10:05')
        self.assertEqual(first['reports'], [])
        self.assertTrue(any(n.startswith('DEFER local_r ') and 'revive_max_per_pass' in n for n in first['notes']),
                        first['notes'])
        entry = self.state()[f'{self.DAY}T10:00']
        self.assertEqual((entry['status'], entry['attempts']), ('generated', 0))
        self.assertNotIn('planned_at', entry)
        # eligible at once: the other supervisor now waits, and no retry spacing holds the report back
        self.assertEqual([t['attempt'] for t in self.revive('10:06')['reports']], [1])


class ReportsDeliveryTest(ReportsDeliveryBase):
    """The Stop of the reports session: its answer to a waking message must be the stored report."""

    def setUp(self):
        super().setUp()
        self.ensure('10:02')
        self.slot = f'{self.DAY}T10:00'
        self.transcript = os.path.join(self.tmp, 'reports-session.jsonl')
        open(self.transcript, 'w').close()
        self.n = 0

    def write(self, *records):
        with open(self.transcript, 'a') as fh:
            for rec in records:
                self.n += 1
                fh.write(json.dumps({'timestamp': f'2026-12-05T10:05:{self.n:02d}.000Z', **rec}) + '\n')

    def woken(self, text=None, wrapped=True):
        from_revive = text if text is not None else self.revive('10:05')['reports'][0]['message']
        body = f'<cross-session-message from="local_task">\n{from_revive}\n</cross-session-message>' if wrapped else from_revive
        self.write({'type': 'user', 'message': {'role': 'user', 'content': body}})
        return from_revive

    def developer(self, text='¿qué tal va?'):
        self.write({'type': 'user', 'origin': {'kind': 'human'}, 'message': {'role': 'user', 'content': text}})

    def stop(self, final, active=False):
        payload = {'hook_event_name': 'Stop', 'session_id': 'cli-r', 'cwd': self.repo_dir, 'stop_hook_active': active,
                   'last_assistant_message': final, 'transcript_path': self.transcript}
        r = self.run_cli('hook', stdin=json.dumps(payload))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn('Traceback', r.stderr)
        return json.loads(r.stdout)['reason'] if r.stdout.strip() else ''

    def entry(self):
        return self.state()[self.slot]

    def test_a_verbatim_answer_publishes_the_slot_as_the_reports_sessions(self):
        self.woken()
        answer = self.stored(self.slot).replace('\n## 1.', ' \n## 1.', 1) + '\n\n'
        self.assertEqual(self.stop(answer), '')
        self.assertEqual((self.entry()['status'], self.entry()['published_by']), ('published', 'reports'))
        status = self.run_cli('report', '--status', '--session', 'local_sup', '--now', self.at('10:30'))
        self.assertIn(f'OK {self.key} {self.slot} by=reports', status.stdout)
        self.assertEqual(status.returncode, 0)

    def test_the_unwrapped_message_is_recognised_too(self):
        self.woken(wrapped=False)
        self.assertEqual(self.stop(self.stored(self.slot)), '')
        self.assertEqual(self.entry()['published_by'], 'reports')

    def test_a_summary_is_refused_once_then_counted_as_a_failed_attempt(self):
        self.woken()
        summary = 'Resumen: todo va bien y hay dos cosas pendientes.'
        reason = self.stop(summary)
        self.assertIn('exactamente el informe', reason)
        self.assertIn('10:00', reason)
        self.assertEqual(self.entry()['status'], 'generated')
        self.assertEqual(self.entry().get('failures') or 0, 0)
        self.assertEqual(self.stop(summary, active=True), '')
        self.assertEqual(self.entry()['status'], 'generated')
        self.assertEqual(self.entry()['failures'], 1)
        status = self.run_cli('report', '--status', '--session', 'local_sup', '--now', self.at('10:05'))
        self.assertIn('reason=wrong-text', status.stdout)

    def test_the_second_try_may_be_the_right_one(self):
        self.woken()
        self.assertIn('exactamente', self.stop('otra cosa'))
        self.assertEqual(self.stop(self.stored(self.slot), active=True), '')
        self.assertEqual(self.entry()['published_by'], 'reports')

    def test_a_turn_the_developer_opened_is_not_judged(self):
        self.woken()
        self.developer()
        self.assertEqual(self.stop('Va bien, gracias.'), '')
        self.assertEqual(self.entry()['status'], 'generated')
        self.assertEqual(self.entry().get('failures') or 0, 0)

    def test_a_session_with_no_waking_message_is_not_judged(self):
        self.developer()
        self.assertEqual(self.stop('hola'), '')
        self.assertEqual(self.entry()['status'], 'generated')

    def test_a_waking_message_of_an_unknown_text_is_not_judged(self):
        self.woken(text=f'{self.MARKER} demo, informe de las 10:00. Responde.\n---\n# Otro informe\n---')
        self.assertEqual(self.stop('lo que sea'), '')
        self.assertEqual(self.entry()['status'], 'generated')

    def test_a_published_slot_is_not_judged_again(self):
        self.woken()
        self.assertEqual(self.stop(self.stored(self.slot)), '')
        self.assertEqual(self.stop('otra cosa'), '')
        self.assertEqual(self.entry()['published_by'], 'reports')

    def test_a_paused_project_is_not_judged(self):
        self.woken()
        self.env.update(self.pause_bin(True))
        self.assertEqual(self.stop('otra cosa'), '')
        self.assertEqual(self.entry()['status'], 'generated')


class ReportsLadderTest(ReportsDeliveryBase):
    """Rungs 2 and 3: the watcher tells the supervisor, then the watchdog notifies once; neither marks a slot published."""
    SLOT = '2026-12-05T10:00'

    def setUp(self):
        super().setUp()
        self.edit_lock(reports='')    # no reports session unless a test registers one
        self.notified = os.path.join(self.tmp, 'notified.log')
        path = os.path.join(self.tmp, 'notify.sh')
        with open(path, 'w') as fh:
            fh.write(f'#!/bin/sh\necho "$@" >> {self.notified}\nexit 0\n')
        os.chmod(path, 0o755)
        self.env['SUPERVISOR_NOTIFY'] = path
        self.ensure('10:02')

    def wait(self, hhmm, timeout='2', adoptable=False):
        if not adoptable:    # the watcher adopts a live session with the reports title: keep the one of setUp out of reach
            self.app_record('local_r', archived=True, cwd=self.repo_dir, cliSessionId='cli-r')
        r = self.run_cli('wait', '--dir', self.repo_dir, '--owner', 'local_sup', '--guard', '--interval', '0.1',
                         '--timeout', timeout, env=clock_env(self.at(hhmm)))
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def watchdog(self, hhmm, *flags, adoptable=False):
        if not adoptable:    # the watchdog adopts a live session with the exact title: keep the one of setUp out of reach
            self.app_record('local_r', archived=True, cwd=self.repo_dir, cliSessionId='cli-r')
        r = self.run_cli('watchdog', *flags, env=clock_env(self.at(hhmm)))
        self.assertIn(r.returncode, (0, 1), r.stderr)
        return r.stdout

    def notices(self):
        try:
            with open(self.notified, encoding='utf-8') as fh:
                return [line for line in fh.read().splitlines() if 'Informes de estado de las' in line]
        except OSError:
            return []

    # ---- rung 2

    def test_by_default_a_supervision_without_a_reports_session_is_not_woken_for_its_report(self):
        # no session, an archived one or a refused open: the report is still composed and kept in a file, and waits for
        # the supervisor's next natural turn (its Stop gate asks for it then) or for the next slot, which replaces it;
        # nothing wakes a resting supervisor
        self.assertNotIn('REPORTDUE', self.wait('10:46'))
        self.assertIn('Informe', self.stored(self.SLOT))
        self.edit_lock(reports='local_r')
        self.assertNotIn('REPORTDUE', self.wait('10:47'))
        self.edit_lock(reports='', reports_declined_at='2026-12-05T10:10:00+00:00')
        self.assertNotIn('REPORTDUE', self.wait('10:48'))

    def test_the_watcher_names_a_slot_nobody_can_deliver_once_also_on_guard(self):
        self.config_reports(wake_supervisor_without_session=True)
        out = self.wait('10:46')
        self.assertIn(f'REPORTDUE {self.SLOT} no-session', out.splitlines())
        self.assertNotIn('REPORTDUE', self.wait('10:47'))

    def test_an_adoptable_session_is_adopted_instead_of_announcing_no_session(self):
        self.app_record('local_r', title='demo · Informes de la supervisión de demo', cwd=self.repo_dir,
                        cliSessionId='cli-r')
        self.assertNotIn('REPORTDUE', self.wait('10:46', adoptable=True))
        self.assertEqual(self.lock()['reports'], 'local_r')

    def test_inside_the_grace_the_watcher_says_nothing(self):
        self.assertNotIn('REPORTDUE', self.wait('10:30'))

    def test_the_reason_is_the_one_that_applies(self):
        self.config_reports(wake_supervisor_without_session=True)
        self.app_record('local_r', archived=True, cwd=self.repo_dir)
        self.edit_lock(reports='local_r')
        self.assertIn(f'REPORTDUE {self.SLOT} archived', self.wait('10:46').splitlines())

    def test_a_working_reports_session_is_not_taken_over(self):
        self.edit_lock(reports='local_r')
        self.assertNotIn('REPORTDUE', self.wait('10:46', adoptable=True))

    def test_a_given_up_slot_is_named_with_that_reason(self):
        self.edit_lock(reports='local_r')
        path = os.path.join(self.reports_home(self.key), 'state.json')
        state = read_json(path)
        state['slots'][self.SLOT]['status'] = 'giveup'
        with open(path, 'w') as fh:
            json.dump(state, fh)
        self.assertIn(f'REPORTDUE {self.SLOT} giveup', self.wait('10:46', adoptable=True).splitlines())

    def test_a_paused_project_announces_nothing(self):
        # the watcher holds while the project is paused: it neither times out nor prints, so it is still sleeping
        import subprocess
        with self.assertRaises(subprocess.TimeoutExpired) as held:
            self.run_cli('wait', '--dir', self.repo_dir, '--owner', 'local_sup', '--guard', '--interval', '0.1',
                         '--timeout', '1', env=dict(clock_env(self.at('10:46')), **self.pause_bin(True)), timeout=6)
        self.assertNotIn('REPORTDUE', (held.exception.stdout or b'').decode() if isinstance(held.exception.stdout, bytes)
                         else (held.exception.stdout or ''))

    def test_the_option_off_announces_nothing(self):
        self.config_reports(enabled=False)
        self.assertNotIn('REPORTDUE', self.wait('10:46'))

    # ---- rung 3

    def test_the_watchdog_prints_and_notifies_once_and_never_marks_the_slot_published(self):
        self.assertNotIn('REPORTUNSEEN', self.watchdog('11:30', '--notify'))
        self.assertEqual(self.notices(), [])
        first = self.watchdog('12:01', '--notify')
        second = self.watchdog('12:06', '--notify')
        self.assertIn(f'REPORTUNSEEN {self.key} {self.SLOT}', first.splitlines())
        self.assertIn(f'REPORTUNSEEN {self.key} {self.SLOT}', second.splitlines())
        (notice,) = self.notices()
        self.assertIn('10:00', notice)
        self.assertIn('1 proyecto tiene un informe', notice)
        self.assertIn('Sin sesión de informes: demo', notice)
        entry = self.state()[self.SLOT]
        self.assertEqual(entry['status'], 'generated')
        self.assertTrue(entry['notified_at'])

    def test_one_notice_per_report_turn_for_the_whole_machine(self):
        # a second supervision with its reports session, its report unseen too: one notice names both, and only the
        # one without a session as such; a later run of the same turn sends nothing, the next turn sends one again
        self.write_lock(key='other', project='other', reports='local_o', session_id='local_osup')
        self.run_cli('report', '--ensure', '--all', '--now', self.at('10:03'))
        self.watchdog('12:01', '--notify')
        self.watchdog('12:16', '--notify')
        (notice,) = self.notices()
        self.assertIn('2 proyectos tienen un informe', notice)
        self.assertIn('Sin sesión de informes: demo.', notice)
        self.assertNotIn('Sin sesión de informes: demo, other', notice)
        self.assertTrue(read_json(os.path.join(self.reports_home('other'), 'state.json'))['slots'][self.SLOT]['notified_at'])
        self.run_cli('report', '--ensure', '--all', '--now', self.at('18:02'))
        self.watchdog('20:01', '--notify')
        self.assertEqual(len(self.notices()), 2)
        self.assertIn('18:00', self.notices()[1])

    def test_without_notify_the_watchdog_only_prints(self):
        self.assertIn('REPORTUNSEEN', self.watchdog('12:01'))
        self.assertEqual(self.notices(), [])

    def test_a_paused_project_or_the_option_off_notifies_nothing(self):
        self.env.update(self.pause_bin(True))
        self.assertNotIn('REPORTUNSEEN', self.watchdog('12:01', '--notify'))
        self.assertEqual(self.notices(), [])

    def test_a_published_slot_is_never_notified(self):
        path = os.path.join(self.reports_home(self.key), 'state.json')
        state = read_json(path)
        state['slots'][self.SLOT].update(status='published', published_by='supervisor')
        with open(path, 'w') as fh:
            json.dump(state, fh)
        self.assertNotIn('REPORTUNSEEN', self.watchdog('12:01', '--notify'))
        self.assertEqual(self.notices(), [])


class ReportsSectionsTest(ReportsRealLockBase):
    """The section a project adds: what runs, what is refused, and what happens when it fails (D13)."""
    SLOT = '2026-12-05T10:00'
    FAILED = 'La sección propia del proyecto no se pudo generar.'
    PRINT = 'import os, sys\nprint("Hoy: 3")\nprint(os.environ.get("SUPERVISOR_REPORT_NOW"))\n' \
            'print(os.environ.get("SUPERVISOR_REPORT_SLOT"))\nprint(sorted(os.environ))\nprint(os.path.realpath(os.getcwd()))\n' \
            'print(sys.argv[1:])\n'

    def setUp(self):
        super().setUp()
        self.edit_lock(started='2026-12-01T09:00:00+00:00')

    def git(self, *args):
        import subprocess
        subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', *args], cwd=self.repo_dir, check=True,
                       capture_output=True, env=self.env)

    def script(self, rel, body, commit=True, mode=None):
        path = os.path.join(self.repo_dir, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as fh:
            fh.write(body if isinstance(body, bytes) else body.encode('utf-8'))
        if commit:
            self.git('add', rel)
            self.git('commit', '-q', '-m', 'add ' + os.path.basename(rel))
        return path

    def declare(self, argv, heading='Del proyecto'):
        folder = os.path.join(self.repo_dir, '.claude', 'toolkit-override')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, 'supervision.json'), 'w') as fh:
            json.dump({'reports_sections': {'heading': heading, 'argv': argv}}, fh)

    def generate(self):
        r = self.run_cli('report', '--ensure', '--session', 'local_sup', '--now', '2026-12-05T10:02:00+00:00',
                         env=clock_env('2026-12-05T10:02:00+00:00'))
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = r.stdout.splitlines()
        self.assertTrue([l for l in lines if l.startswith('GENERATED ')], r.stdout)
        path = os.path.join(self.reports_home(self.key), self.SLOT.replace(':', '') + '.md')
        with open(path, encoding='utf-8') as fh:
            return fh.read(), lines

    def reportcmd(self, lines):
        return [l for l in lines if l.startswith('REPORTCMD ')]

    def assertAbsent(self, text, lines, reason=None):
        self.assertNotIn('## 7.', text)
        self.assertEqual(len(self.reportcmd(lines)), 1 if reason else 0, lines)
        if reason:
            self.assertTrue(self.reportcmd(lines)[0].startswith('REPORTCMD ' + reason + ' '), lines)

    def assertFailed(self, text, lines, reason):
        self.assertIn('## 7. Del proyecto\n\n' + self.FAILED, text)
        self.assertTrue(self.reportcmd(lines)[0].startswith('REPORTCMD ' + reason + ' '), lines)
        for number in range(1, 7):
            self.assertIn(f'## {number}.', text)

    def test_a_tracked_script_prints_its_text_as_section_seven(self):
        self.script('tools/section.py', self.PRINT)
        self.declare(['python3', 'tools/section.py', '$(touch pwned)'])
        text, lines = self.generate()
        section = text.split('## 7. Del proyecto\n\n', 1)[1]
        self.assertTrue(section.startswith('Hoy: 3\n2026-12-05T10:00:00+00:00\n' + self.SLOT + '\n'), section)
        self.assertEqual(self.reportcmd(lines), [])
        self.assertIn(os.path.realpath(self.repo_dir), section)
        self.assertIn("['$(touch pwned)']", section)
        self.assertFalse(os.path.exists(os.path.join(self.repo_dir, 'pwned')))   # no shell
        names = eval(section.splitlines()[3])
        self.assertLessEqual(set(names), {'PATH', 'HOME', 'LANG', 'TZ', 'SUPERVISOR_REPORT_NOW', 'SUPERVISOR_REPORT_SLOT'})
        self.assertNotIn('SUPERVISOR_REPORTS_NOW', names)

    def test_the_same_state_gives_the_same_text(self):
        self.script('tools/section.py', 'print("Hoy: 3")\n')
        self.declare(['python3', 'tools/section.py'])
        first, _ = self.generate()
        os.remove(os.path.join(self.reports_home(self.key), self.SLOT.replace(':', '') + '.md'))
        os.remove(os.path.join(self.reports_home(self.key), 'state.json'))
        second, _ = self.generate()
        self.assertEqual(first, second)

    def test_an_untracked_script_does_not_run(self):
        marker = os.path.join(self.repo_dir, 'ran')
        self.script('tools/planted.py', f'open({marker!r}, "w").close()\nprint("x")\n', commit=False)
        self.declare(['python3', 'tools/planted.py'])
        text, lines = self.generate()
        self.assertAbsent(text, lines, 'invalid')
        self.assertFalse(os.path.exists(marker))

    def test_a_path_that_escapes_the_repository_does_not_run(self):
        outside = os.path.join(self.tmp, 'other')
        marker = os.path.join(self.tmp, 'ran-outside')
        os.makedirs(outside, exist_ok=True)
        with open(os.path.join(outside, 'x.py'), 'w') as fh:
            fh.write(f'open({marker!r}, "w").close()\nprint("x")\n')
        self.script('tools/ok.py', 'print("ok")\n')
        for argv in (['python3', '../other/x.py'], ['python3', 'tools/ok.py', '../other/x.py'],
                     ['python3', os.path.join(outside, 'x.py')]):
            with self.subTest(argv=argv):
                self.declare(argv)
                text, lines = self.generate_again()
                self.assertAbsent(text, lines, 'invalid')
                self.assertFalse(os.path.exists(marker))

    def test_a_tracked_link_that_points_outside_does_not_run(self):
        outside = os.path.join(self.tmp, 'elsewhere.py')
        with open(outside, 'w') as fh:
            fh.write('print("x")\n')
        os.symlink(outside, os.path.join(self.repo_dir, 'link.py'))
        self.git('add', 'link.py')
        self.git('commit', '-q', '-m', 'link')
        self.declare(['python3', 'link.py'])
        text, lines = self.generate()
        self.assertAbsent(text, lines, 'invalid')

    def test_only_an_interpreter_of_the_allow_list_runs_as_a_program(self):
        import shutil
        self.script('tools/section.py', 'print("Hoy: 3")\n')
        for argv in (['/usr/bin/env', 'python3', 'tools/section.py'], ['cat', 'tools/section.py'],
                     [shutil.which('git'), 'tools/section.py']):
            with self.subTest(argv=argv):
                self.declare(argv)
                text, lines = self.generate_again()
                self.assertAbsent(text, lines, 'invalid')
        self.declare([shutil.which('python3'), 'tools/section.py'])
        text, lines = self.generate_again()
        self.assertIn('## 7. Del proyecto\n\nHoy: 3', text)
        self.assertEqual(self.reportcmd(lines), [])

    def generate_again(self):
        for name in (self.SLOT.replace(':', '') + '.md', 'state.json'):
            try:
                os.remove(os.path.join(self.reports_home(self.key), name))
            except OSError:
                pass
        return self.generate()

    def test_a_timeout_leaves_the_failure_sentence_and_the_rest_of_the_report(self):
        import time
        self.config_reports(section_timeout_s=1)
        self.script('tools/slow.py', 'import time\ntime.sleep(60)\nprint("late")\n')
        self.declare(['python3', 'tools/slow.py'])
        started = time.monotonic()
        text, lines = self.generate()
        self.assertLess(time.monotonic() - started, 40)
        self.assertFailed(text, lines, 'timeout')

    def test_a_failing_script_says_so(self):
        self.script('tools/bad.py', 'import sys\nprint("partial")\nsys.exit(3)\n')
        self.declare(['python3', 'tools/bad.py'])
        text, lines = self.generate()
        self.assertFailed(text, lines, 'exit')
        self.assertNotIn('partial', text)

    def test_an_output_that_is_not_utf8_says_so(self):
        self.script('tools/latin.py', 'import sys\nsys.stdout.buffer.write("caf\\xe9".encode("latin-1"))\n')
        self.declare(['python3', 'tools/latin.py'])
        text, lines = self.generate()
        self.assertFailed(text, lines, 'encoding')

    def test_an_output_past_the_cap_says_so_and_is_not_printed(self):
        self.config_reports(section_max_chars=100)
        self.script('tools/long.py', 'print("y" * 5000)\n')
        self.declare(['python3', 'tools/long.py'])
        text, lines = self.generate()
        self.assertFailed(text, lines, 'too-long')
        self.assertNotIn('yyyy', text)

    def test_an_empty_output_says_so(self):
        self.script('tools/empty.py', 'pass\n')
        self.declare(['python3', 'tools/empty.py'])
        text, lines = self.generate()
        self.assertFailed(text, lines, 'empty')

    def test_a_beat_repeats_the_signal_while_the_slot_has_no_section(self):
        self.script('tools/planted.py', 'print("x")\n', commit=False)
        self.declare(['python3', 'tools/planted.py'])
        self.generate()
        err = self.beat(env=clock_env('2026-12-05T10:30:00+00:00')).stderr
        self.assertEqual([l for l in err.splitlines() if l.startswith('REPORTCMD invalid ')],
                         [f'REPORTCMD invalid {self.key} {self.SLOT}'])

    def test_without_a_declaration_nothing_runs_and_nothing_is_printed(self):
        self.script('tools/section.py', 'print("Hoy: 3")\n')
        text, lines = self.generate()
        self.assertAbsent(text, lines)
        for number in range(1, 7):
            self.assertIn(f'## {number}.', text)


class ReportsPauseTest(ReportsDeliveryBase):
    """A paused project makes no report, wakes nobody and blocks nothing; what it skipped is never made up later."""
    stamp, write, developer, stop = (ReportsStopTest.stamp, ReportsStopTest.write, ReportsStopTest.developer,
                                     ReportsStopTest.stop)
    PARTE = ReportsStopTest.PARTE

    def setUp(self):
        super().setUp()
        self.edit_lock(reports='')
        self.app_record('local_r', archived=True, cwd=self.repo_dir, cliSessionId='cli-r')
        self.app_record('local_sup', title='Supervisión de demo', cwd=self.repo_dir, cliSessionId='cli-sup')
        self.transcript = os.path.join(self.tmp, 'sup.jsonl')
        open(self.transcript, 'w').close()
        self.clock = 0.0
        self.notified = os.path.join(self.tmp, 'notified.log')
        path = os.path.join(self.tmp, 'notify.sh')
        with open(path, 'w') as fh:
            fh.write(f'#!/bin/sh\necho "$@" >> {self.notified}\nexit 0\n')
        os.chmod(path, 0o755)
        self.env['SUPERVISOR_NOTIFY'] = path
        self.env.update(self.pause_bin(True))

    def silent(self):
        return not os.path.exists(self.reports_home(self.key)) and not os.path.exists(self.notified)

    def test_every_command_and_link_is_silent_for_a_paused_project(self):
        import subprocess
        self.assertEqual(self.ensure('10:03'), '')
        for hhmm in ('10:03', '18:03'):
            out = self.run_cli('watchdog', '--notify', env=clock_env(self.at(hhmm))).stdout
            for signal in ('NOREPORTS', 'REPORTUNSEEN', 'REPORTS-ADOPTED', 'REPORTDUE'):
                self.assertNotIn(signal, out)
        self.assertEqual(self.revive('10:05')['reports'], [])
        with self.assertRaises(subprocess.TimeoutExpired):    # the watcher holds: it neither prints nor times out
            self.run_cli('wait', '--dir', self.repo_dir, '--owner', 'local_sup', '--guard', '--interval', '0.1',
                         '--timeout', '1', env=clock_env(self.at('10:46')), timeout=6)
        self.age(30)
        self.developer()
        self.assertEqual(self.stop(), '')
        self.assertTrue(self.silent())

    def test_the_status_says_paused_and_exits_clean(self):
        r = self.run_cli('report', '--status', '--session', 'local_sup', '--now', self.at('10:50'),
                         env=clock_env(self.at('10:50')))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f'PAUSED {self.key}', r.stdout)

    def test_what_a_pause_skipped_is_not_made_up_when_it_is_lifted(self):
        self.assertEqual(self.ensure('02:03'), '')
        self.assertEqual(self.ensure('10:03'), '')
        history = os.path.join(self.tmp, 'pause-home', 'history')
        os.makedirs(history)
        with open(os.path.join(history, f'{self.key}-1.json'), 'w') as fh:    # the pause, as project-pause records it
            json.dump({'paused_at': '2026-12-04T17:00:00+00:00', 'resumed_at': f'{self.DAY}T11:00:00+00:00'}, fh)
        self.env.update(self.pause_bin(False), PROJECT_PAUSE_HOME=os.path.join(self.tmp, 'pause-home'))
        self.assertEqual(self.ensure('11:05'), '')                      # the 10:00 window is over: nothing to write
        self.assertEqual(self.state() if os.path.exists(self.reports_home(self.key)) else {}, {})
        self.assertIn(f'GENERATED {self.key} {self.DAY}T18:00', self.ensure('18:03'))
        self.assertEqual(sorted(self.state()), [f'{self.DAY}T18:00'])
        text = self.stored(f'{self.DAY}T18:00')
        section = text.split('## 6.', 1)[1].split('Datos tomados')[0]
        self.assertNotIn('10:00', section)
        self.assertNotIn('02:00', section)


class ReportsFullTest(ReportsDeliveryBase):
    """A reports session whose context is full: rotated in a developer turn, or left to session-recycling."""
    stamp, write, developer, automatic, stop = (ReportsStopTest.stamp, ReportsStopTest.write, ReportsStopTest.developer,
                                                ReportsStopTest.automatic, ReportsStopTest.stop)
    PARTE = ReportsStopTest.PARTE
    OFFER = ReportsStopTest.OFFER
    offer = ReportsStopTest.offer
    TITLE = 'Informes de la supervisión de demo'

    def setUp(self):
        super().setUp()
        self.app_record('local_sup', title='Supervisión de demo', cwd=self.repo_dir, cliSessionId='cli-sup')
        self.transcript = os.path.join(self.tmp, 'sup.jsonl')
        open(self.transcript, 'w').close()
        self.clock = 0.0
        self.projects = self.mkdir('projects')
        self.env['SUPERVISOR_PROJECTS_DIR'] = self.projects
        self.reports_log = None

    def reports_transcript(self, cli='cli-r'):
        import re
        folder = os.path.join(self.projects, re.sub(r'[^A-Za-z0-9-]', '-', self.repo_dir))
        os.makedirs(folder, exist_ok=True)
        return os.path.join(folder, cli + '.jsonl')

    def usage(self, input_tokens=0, cache_read=0, cache_creation=0, cli='cli-r', sidechain=False, stop_reason=None):
        record = {'type': 'assistant', 'timestamp': self.stamp(), 'isSidechain': sidechain,
                  'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': 'ok'}],
                              'usage': {'input_tokens': input_tokens, 'cache_read_input_tokens': cache_read,
                                        'cache_creation_input_tokens': cache_creation, 'output_tokens': 40}}}
        if stop_reason:
            record['message']['stop_reason'] = stop_reason
        with open(self.reports_transcript(cli), 'a') as fh:
            fh.write(json.dumps(record) + '\n')

    def next_turn(self, tokens, cli='cli-r'):
        """A later turn of the reports session (a report delivered to it) that ends holding `tokens`."""
        opener = {'type': 'user', 'timestamp': self.stamp(), 'origin': {'kind': 'peer'},
                  'message': {'role': 'user', 'content': '[informe de supervisión]'}}
        with open(self.reports_transcript(cli), 'a') as fh:
            fh.write(json.dumps(opener) + '\n')
        self.usage(0, tokens, 0, cli=cli, stop_reason='end_turn')

    def born(self, first_call=131000, after_first_turn=145000, cli='cli-r'):
        """A new session that is already over `full_tokens` once it has loaded what it needs."""
        self.usage(0, first_call, 0, cli=cli, stop_reason='tool_use')
        self.usage(0, after_first_turn, 0, cli=cli, stop_reason='end_turn')

    def status(self):
        r = self.run_cli('report', '--status', '--session', 'local_sup', '--now', self.at('10:10'),
                         env=clock_env(self.at('10:10')))
        return r.returncode, r.stdout.splitlines()

    def hint(self):
        return [l for l in self.beat().stderr.splitlines() if l.startswith('REPORTFULL')]

    def full_lines(self):
        return [l for l in self.status()[1] if l.startswith('FULL ')]

    def test_the_context_is_the_prompt_of_the_newest_assistant_record(self):
        self.usage(1000, 130000, 9000)
        self.assertEqual(self.full_lines(), [f'FULL {self.key} local_r ctx=140000'])

    def test_below_the_limit_it_is_not_full(self):
        self.usage(1000, 120000, 8999)
        self.assertEqual(self.full_lines(), [])
        self.assertEqual(self.hint(), [])

    def test_only_the_newest_main_record_counts(self):
        self.usage(0, 150000, 0)
        self.usage(0, 90000, 0, sidechain=True)    # a subagent's record is not the session's context
        self.assertEqual(self.full_lines(), [f'FULL {self.key} local_r ctx=150000'])
        self.usage(0, 60000, 0)                    # the session was cleared or compacted since
        self.assertEqual(self.full_lines(), [])

    def test_a_session_without_a_transcript_is_not_full(self):
        self.assertEqual(self.full_lines(), [])

    def test_full_never_makes_the_status_late(self):
        self.usage(0, 150000, 0)
        code, lines = self.status()
        self.assertEqual(code, 0, lines)

    def test_beat_names_it_on_every_beat(self):
        self.usage(0, 150000, 0)
        self.assertEqual(self.hint(), [f'REPORTFULL {self.key} local_r ctx=150000'])
        self.assertEqual(self.hint(), [f'REPORTFULL {self.key} local_r ctx=150000'])

    def test_a_developer_turn_asks_once_for_a_new_session_and_says_what_to_do_with_the_old_one(self):
        self.usage(0, 150000, 0)
        self.developer()
        reason = self.stop()
        for piece in (self.TITLE, 'start_session', 'beat --session local_sup --reports', 'detach_session', 'Messenger',
                      'local_r', '(anterior)', 'archive_session', 'set_remote_control', 'still has live work'):
            self.assertIn(piece, reason)
        for piece in ('ask-queue', 'reports-previous', 'Dejarla sin archivar', 'F4b'):   # the old one is never asked about
            self.assertNotIn(piece, reason)
        self.assertEqual(self.stop(active=True), '')

    def test_an_automatic_turn_forces_nothing_but_the_beat_still_names_it(self):
        self.usage(0, 150000, 0)
        self.automatic()
        self.assertEqual(self.stop(), '')
        self.assertEqual(len(self.hint()), 1)

    def test_a_turn_that_already_opened_the_new_session_is_not_asked_again(self):
        self.usage(0, 150000, 0)
        self.developer()
        self.offer('t1', 'Sesión abierta: local_new')
        self.assertNotIn('tokens de contexto', self.stop())

    def test_a_refusal_of_the_app_is_not_insisted_on(self):
        self.usage(0, 150000, 0)
        self.developer()
        self.offer('t1', 'La app rechazó abrir la sesión', error=True)
        self.assertNotIn('tokens de contexto', self.stop())

    def test_a_paused_project_is_not_asked_and_says_nothing(self):
        self.usage(0, 150000, 0)
        self.developer()
        self.env.update(self.pause_bin(True))
        self.assertEqual(self.stop(), '')
        self.assertEqual(self.hint(), [])
        self.assertEqual(self.full_lines(), [])

    def test_the_option_off_changes_nothing(self):
        self.config_reports(enabled=False)
        self.usage(0, 150000, 0)
        self.developer()
        self.assertNotIn('tokens de contexto', self.stop())
        self.assertEqual(self.hint(), [])

    def test_a_lower_limit_in_the_config_is_honoured(self):
        self.config_reports(full_tokens=50000)
        self.usage(0, 60000, 0)
        self.assertEqual(self.full_lines(), [f'FULL {self.key} local_r ctx=60000'])

    def test_a_session_born_over_the_limit_is_not_full(self):
        self.born()
        self.developer()
        self.assertEqual(self.full_lines(), [])
        self.assertEqual(self.hint(), [])
        self.assertNotIn('tokens de contexto', self.stop())

    def test_a_first_turn_still_running_is_not_full(self):
        self.usage(0, 131000, 0, stop_reason='tool_use')
        self.assertEqual(self.full_lines(), [])
        self.assertEqual(self.hint(), [])

    def test_it_is_full_once_it_has_grown_by_the_margin_over_its_first_turn(self):
        self.born()
        self.next_turn(184999)
        self.assertEqual(self.full_lines(), [])
        self.next_turn(185000)
        self.assertEqual(self.full_lines(), [f'FULL {self.key} local_r ctx=185000'])
        self.assertEqual(self.hint(), [f'REPORTFULL {self.key} local_r ctx=185000'])

    def test_after_a_small_first_turn_the_limit_still_rules(self):
        self.born(first_call=30000, after_first_turn=40000)
        self.next_turn(129999)    # already far past the first turn plus the margin
        self.assertEqual(self.full_lines(), [])
        self.next_turn(130000)
        self.assertEqual(self.full_lines(), [f'FULL {self.key} local_r ctx=130000'])

    def test_without_a_readable_first_turn_the_limit_alone_decides(self):
        self.usage(0, 131000, 0)    # no record says how its turn ended
        self.assertEqual(self.full_lines(), [f'FULL {self.key} local_r ctx=131000'])

    def test_the_growth_margin_of_the_config_is_honoured(self):
        self.config_reports(full_growth_tokens=5000)
        self.born()
        self.next_turn(149999)
        self.assertEqual(self.full_lines(), [])
        self.next_turn(150000)
        self.assertEqual(self.full_lines(), [f'FULL {self.key} local_r ctx=150000'])

    def test_a_replacement_born_over_the_limit_is_not_rotated_again(self):
        self.usage(0, 150000, 0)
        self.app_record('local_n', cwd=self.repo_dir, cliSessionId='cli-n')
        self.born(cli='cli-n')
        self.assertEqual(self.beat('--reports', 'local_n').returncode, 0)
        self.assertEqual(self.hint(), [])
        self.assertEqual(self.full_lines(), [])

    def test_after_the_rotation_the_new_session_is_judged_not_the_old_one(self):
        self.usage(0, 150000, 0)
        self.app_record('local_n', cwd=self.repo_dir, cliSessionId='cli-n')
        self.assertEqual(self.beat('--reports', 'local_n').returncode, 0)
        self.assertEqual(self.lock()['reports_previous'], ['local_r'])
        self.assertEqual(self.full_lines(), [])
        self.usage(0, 140000, 0, cli='cli-n')
        self.assertEqual(self.full_lines(), [f'FULL {self.key} local_n ctx=140000'])

    RECYCLING = """
import json, os, sys
key = %r
owner = json.load(open(os.path.join(os.path.expanduser('~'), '.claude', 'supervisor', 'locks', key + '.json')))
owner.setdefault('key', key)
stop = lock._module('reports_stop')
recycle = json.loads(%r)
if recycle is not None:     # a double of the settings object session-recycling builds
    reports.settings.RECYCLE = recycle
print(json.dumps({'full': reports.full_session(owner),
                  'block': stop.full_block(owner, 'local_sup', [{'type': 'user', 'origin': {'kind': 'human'},
                       'message': {'role': 'user', 'content': 'hola'}, '_ts': 1.0}], 2.0),
                  'lines': [l for l in reports.slot_status(owner, 1.0)['lines'] if l.startswith('FULL')]}))
"""

    def recycling(self, recycle):
        return self.call(self.RECYCLING % (self.key, json.dumps(recycle)))

    def test_without_session_recycling_the_full_session_rotates(self):
        self.usage(0, 150000, 0)
        control = self.recycling(None)
        self.assertEqual(control['full'], ['local_r', 150000])
        self.assertIn(self.TITLE, control['block'])
        self.assertEqual(len(control['lines']), 1)

    def test_session_recycling_never_clears_the_reports_session(self):
        # `reports` is not a recycle role (settings.RECYCLE_ROLES), so whatever recycling is configured the full reports
        # session keeps rotating through REPORTFULL: the block and the FULL line stay.
        self.usage(0, 150000, 0)
        for recycle in ({'enabled': True, 'roles': ['supervisor', 'questions', 'closer', 'child']},
                        {'enabled': True, 'roles': ['reports']}, {'enabled': False, 'roles': ['supervisor']}, 'on', []):
            with self.subTest(recycle=recycle):
                got = self.recycling(recycle)
                self.assertEqual(got['full'], ['local_r', 150000])
                self.assertIn(self.TITLE, got['block'])
                self.assertEqual(len(got['lines']), 1)


class ReportsArchivePreviousTest(ReportsDeliveryBase):
    """Earlier reports sessions are archived once a new one is registered, in any turn, without asking anybody."""
    stamp, write, developer, automatic, stop = (ReportsStopTest.stamp, ReportsStopTest.write, ReportsStopTest.developer,
                                                ReportsStopTest.automatic, ReportsStopTest.stop)
    PARTE = ReportsStopTest.PARTE
    ARCHIVE = 'mcp__ccd_session_mgmt__archive_session'

    def setUp(self):
        super().setUp()
        self.app_record('local_sup', title='Supervisión de demo', cwd=self.repo_dir, cliSessionId='cli-sup')
        self.transcript = os.path.join(self.tmp, 'sup.jsonl')
        open(self.transcript, 'w').close()
        self.clock = 0.0
        self.app_record('local_old', title='Informes de la supervisión de demo (anterior)', cwd=self.repo_dir)
        self.edit_lock(reports_previous=['local_old'])

    def hook_path(self):
        return os.path.join(self.reports_home(self.key), 'hook.json')

    def hook_state(self):
        return read_json(self.hook_path())

    def age_stamps(self, field, seconds):
        state = self.hook_state()
        state[field] = {sid: stamp - seconds for sid, stamp in state[field].items()}
        with open(self.hook_path(), 'w') as fh:
            json.dump(state, fh)

    def archive_call(self, ident, result, error=False, sid='local_old'):
        self.write({'type': 'assistant', 'message': {'role': 'assistant', 'content': [
            {'type': 'tool_use', 'id': ident, 'name': self.ARCHIVE, 'input': {'session_id': sid}}]}},
            {'type': 'user', 'message': {'role': 'user', 'content': [
                {'type': 'tool_result', 'tool_use_id': ident, 'content': result, 'is_error': error}]}})

    def test_any_turn_is_told_to_archive_the_old_session_without_asking(self):
        for turn in (self.developer, self.automatic):
            self.edit_lock(reports_previous=['local_old'])
            if os.path.exists(self.hook_path()):
                os.remove(self.hook_path())
            turn()
            reason = self.stop()
            for piece in ('local_old', 'archive_session', 'set_remote_control', 'still has live work', 'regla'):
                self.assertIn(piece, reason)
            for piece in ('ask-queue', 'reports-previous', 'Dejarla sin archivar'):
                self.assertNotIn(piece, reason)

    def test_nothing_is_said_when_every_old_session_is_archived(self):
        self.app_record('local_old', title='Informes de la supervisión de demo (anterior)', cwd=self.repo_dir, archived=True)
        self.automatic()
        self.assertNotIn('archive_session', self.stop())
        self.assertEqual(self.hook_state().get('archive_asked'), {})

    def test_a_session_whose_record_is_gone_is_not_named(self):
        self.edit_lock(reports_previous=['local_gone'])
        self.automatic()
        self.assertNotIn('local_gone', self.stop())

    def test_it_is_not_repeated_within_the_hour_and_returns_after_it(self):
        self.automatic()
        self.assertIn('local_old', self.stop())
        self.automatic()
        self.assertNotIn('archive_session', self.stop())
        self.age_stamps('archive_asked', 3601)
        self.automatic()
        self.assertIn('local_old', self.stop())

    def test_the_retry_of_the_same_turn_is_not_blocked_again(self):
        self.automatic()
        self.assertIn('local_old', self.stop())
        self.assertEqual(self.stop(active=True), '')

    def test_an_archived_session_is_forgotten_by_the_hook_state(self):
        self.automatic()
        self.stop()
        self.assertEqual(sorted(self.hook_state()['archive_asked']), ['local_old'])
        self.app_record('local_old', title='x', cwd=self.repo_dir, archived=True)
        self.automatic()
        self.stop()
        self.assertEqual(self.hook_state()['archive_asked'], {})

    def test_a_refusal_of_the_app_is_not_insisted_on_for_a_day(self):
        self.automatic()
        self.assertIn('local_old', self.stop())
        self.archive_call('a1', 'La app rechazó archivar la sesión: cannot archive', error=True)
        self.age_stamps('archive_asked', 3601)
        self.automatic()
        self.assertNotIn('archive_session', self.stop())
        self.assertEqual(sorted(self.hook_state()['archive_declined']), ['local_old'])
        self.age_stamps('archive_declined', 23 * 3600)
        self.automatic()
        self.assertNotIn('archive_session', self.stop())
        self.age_stamps('archive_declined', 2 * 3600)
        self.automatic()
        self.assertIn('local_old', self.stop())

    def test_a_successful_archive_call_is_no_refusal(self):
        self.automatic()
        self.stop()
        self.archive_call('a1', 'Archived session local_old')
        self.age_stamps('archive_asked', 3601)
        self.automatic()
        self.assertIn('local_old', self.stop())          # still there (the record says so): asked again after the hour
        self.assertEqual(self.hook_state().get('archive_declined'), {})

    def test_a_paused_project_is_left_alone(self):
        self.env.update(self.pause_bin(True))
        self.automatic()
        self.assertNotIn('archive_session', self.stop())

    def test_the_option_off_changes_nothing(self):
        self.config_reports(enabled=False)
        self.automatic()
        self.assertNotIn('archive_session', self.stop())

    def test_beat_lists_the_old_sessions_left_after_registering_the_new_one(self):
        self.app_record('local_new', cwd=self.repo_dir, cliSessionId='cli-n')
        r = self.beat('--reports', 'local_new')
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = [l for l in r.stderr.splitlines() if l.startswith('REPORTARCHIVE')]
        self.assertEqual(len(lines), 1, r.stderr)
        self.assertIn(f'REPORTARCHIVE {self.key} local_old,local_r:', lines[0])
        self.assertIn('archive_session', lines[0])
        self.assertNotIn('ask-queue', lines[0])

    def test_beat_says_nothing_once_they_are_archived(self):
        self.app_record('local_old', title='x', cwd=self.repo_dir, archived=True)
        self.assertEqual([l for l in self.beat().stderr.splitlines() if l.startswith('REPORTARCHIVE')], [])

    def test_beat_says_nothing_for_a_paused_project(self):
        self.env.update(self.pause_bin(True))
        self.assertEqual([l for l in self.beat().stderr.splitlines() if l.startswith('REPORTARCHIVE')], [])



class ReportsSwitchedOffTest(ReportsDeliveryBase):
    """Where the reports session is off (lib/helper_policy.py: here, a low-performance machine) nothing asks for one,
    adopts, wakes or rotates one, and the report still reaches the developer through the supervisor."""
    stamp, write, developer, automatic, stop = (ReportsStopTest.stamp, ReportsStopTest.write, ReportsStopTest.developer,
                                                ReportsStopTest.automatic, ReportsStopTest.stop)
    PARTE, TITLE, slot_in_the_past = ReportsStopTest.PARTE, ReportsStopTest.TITLE, ReportsStopTest.slot_in_the_past
    reports_transcript, usage = ReportsFullTest.reports_transcript, ReportsFullTest.usage
    WEAK = {'TOOLKIT_MACHINE_RAM_GIB': '15.3', 'TOOLKIT_MACHINE_THREADS': '8'}
    STRONG = {'TOOLKIT_MACHINE_RAM_GIB': '64', 'TOOLKIT_MACHINE_THREADS': '32'}

    def setUp(self):
        super().setUp()
        self.app_record('local_sup', title='Supervisión de demo', cwd=self.repo_dir, cliSessionId='cli-sup')
        self.transcript = os.path.join(self.tmp, 'sup.jsonl')
        open(self.transcript, 'w').close()
        self.clock = 0.0
        self.projects = self.mkdir('projects')
        self.env['SUPERVISOR_PROJECTS_DIR'] = self.projects
        self.env.update(self.WEAK)

    def none_registered(self):
        data = self.lock()
        data.pop('reports', None)
        with open(self.lock_path, 'w') as fh:
            json.dump(data, fh)

    def test_nothing_says_that_one_is_missing_nor_asks_to_open_or_adopts_one(self):
        self.none_registered()      # `local_r` is still there with the reports title: a candidate to adopt
        def nags():
            self.developer()
            out = [self.beat().stderr, self.run_cli('list').stdout, self.run_cli('watchdog').stdout, self.stop(),
                   self.run_cli('report', '--status', '--session', 'local_sup').stdout]
            words = ('SIN SESIÓN DE INFORMES', 'NOREPORTS', 'REPORTS-ADOPTED', 'start_session')
            return [w for w in words if any(w in text for text in out)]
        self.assertEqual(nags(), [])
        self.assertNotIn('reports', self.lock())
        self.env.update(self.STRONG)
        self.assertIn('REPORTS-ADOPTED', nags())

    def test_the_report_is_still_written_and_the_supervisor_shows_it(self):
        self.none_registered()
        slot = self.slot_in_the_past()
        for _ in range(2):
            reason = self.stop()
            self.assertIn(f'report --show {slot} --session local_sup', reason)
            self.assertIn('aquí no se usa sesión de informes, lo enseñas tú', reason)
        self.assertEqual(self.stop(), '')                       # as before: at most twice per report
        stored = self.run_cli('report', '--show', slot, '--session', 'local_sup').stdout
        self.assertIn('Informe', stored)
        self.assertNotIn('sesión de informes', stored)            # the report does not call its absence a fault either
        self.assertEqual(self.stop(self.PARTE + '\n\n' + stored), '')
        entry = self.state()[slot]
        self.assertEqual((entry['status'], entry['published_by']), ('published', 'supervisor'))

    def test_a_leftover_one_does_not_keep_the_report_from_the_supervisor(self):
        slot = self.slot_in_the_past()      # `local_r` is registered and alive, and nobody wakes it
        self.assertIn(f'report --show {slot} --session local_sup', self.stop())

    def test_the_watcher_leaves_a_resting_supervisor_alone_and_the_notice_does_not_call_it_missing(self):
        notified = os.path.join(self.tmp, 'notified.log')
        notify = os.path.join(self.tmp, 'notify.sh')
        with open(notify, 'w') as fh:
            fh.write(f'#!/bin/sh\necho "$@" >> {notified}\nexit 0\n')
        os.chmod(notify, 0o755)
        self.env['SUPERVISOR_NOTIFY'] = notify
        self.none_registered()
        self.ensure('10:02')
        waited = self.run_cli('wait', '--dir', self.repo_dir, '--owner', 'local_sup', '--guard', '--interval', '0.1',
                              '--timeout', '2', env=clock_env(self.at('10:46')))
        self.assertNotIn('REPORT', waited.stdout)
        self.run_cli('watchdog', '--notify', env=clock_env(self.at('12:01')))
        with open(notified, encoding='utf-8') as fh:
            (notice,) = [line for line in fh if 'Informes de estado de las' in line]
        self.assertIn('El informe de demo sale en la sesión supervisora', notice)
        self.assertNotIn('Sin sesión de informes', notice)

    def test_a_leftover_one_is_not_woken_rotated_nor_held_at_its_turn_end(self):
        self.env.update(clock_env(self.at('10:05')))      # just after a real slot, the real clock generates and prunes this day
        self.ensure('10:02')
        self.usage(0, 150000, 0)
        self.developer()
        self.env.update(self.STRONG)
        self.assertEqual(len(self.revive('10:05')['reports']), 1)
        self.assertIn('REPORTFULL', self.beat().stderr)
        self.env.update(self.WEAK)
        self.assertEqual(self.revive('10:25')['reports'], [])
        self.assertNotIn('REPORTFULL', self.beat().stderr)
        self.assertNotIn('tokens de contexto', self.stop())
        status = self.run_cli('report', '--status', '--session', 'local_sup', '--now', self.at('10:10'))
        self.assertNotIn('FULL', status.stdout)
        own = os.path.join(self.tmp, 'own.jsonl')
        message = f'{self.MARKER}\n---\n{self.stored(f"{self.DAY}T10:00")}\n---'
        with open(own, 'w') as fh:
            fh.write(json.dumps({'type': 'user', 'timestamp': self.stamp(), 'message': {'role': 'user', 'content': message}}))
        payload = json.dumps({'hook_event_name': 'Stop', 'session_id': 'cli-r', 'cwd': self.repo_dir, 'stop_hook_active': False,
                              'last_assistant_message': 'Un resumen.', 'transcript_path': own})
        self.assertEqual(self.run_cli('hook', stdin=payload).stdout.strip(), '')
        self.env.update(self.STRONG)
        self.assertIn('exactamente el informe', self.run_cli('hook', stdin=payload).stdout)

    def test_registering_one_is_refused_and_unregistering_it_leaves_only_its_archiving(self):
        self.assertIn('local_r sigue registrada', self.beat().stderr)
        done = self.beat('--reports', 'none')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn('sigue registrada', done.stderr)
        self.assertIn(f'REPORTARCHIVE {self.key} local_r', done.stderr)
        self.assertEqual((self.lock().get('reports'), self.lock()['reports_previous']), (None, ['local_r']))
        done = self.beat('--reports', 'local_new', '--round', '7')
        self.assertEqual(done.returncode, 10)
        self.assertIn(f'REPORTS OFF {self.key}', done.stderr)
        self.assertEqual((self.lock().get('reports'), self.lock()['round']), (None, 7))
        self.app_record('local_r', archived=True, cwd=self.repo_dir, cliSessionId='cli-r')
        self.assertNotIn('REPORT', self.beat().stderr)


if __name__ == '__main__':
    unittest.main()
