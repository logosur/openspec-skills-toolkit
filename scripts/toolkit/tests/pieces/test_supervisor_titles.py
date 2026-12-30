"""Session titles that do not depend on a supervisor obeying a printed line.

`supervisor-lock titles --json` lists every rename for the app's scheduled task (paused projects and sessions with no
process too), the `child` role covers the other sessions a supervisor opened, the registry of pending renames is kept
by every scan (the watchdog included), `--declined` holds a refused rename back from the task for 24 h, `titles` exits
1 when a rename has been pending too long, and the supervisor's Stop hook blocks while one of its renames is pending,
at most twice per session and title.

The helpers come from test_supervisor_lock (imported as a module, so its test classes are not collected twice).
Everything runs in a throwaway HOME with synthetic app records; nothing reads or writes the machine's own state.
"""
import json
import os
import subprocess
import sys
import time
import unittest

from scripts.toolkit.tests.pieces import test_supervisor_lock as sl


class TitlesEnforcedBase(sl.TitlesBase):
    def setUp(self):
        super().setUp()
        self.env.update(SUPERVISOR_SESSIONS_DIR=self.mkdir('cli-sessions'), SUPERVISOR_SELFTEST_NO_REPORT='1')
        self.take_lock()
        self.registry = os.path.join(self.home, '.claude', 'supervisor', 'titles-pending.json')

    def titles_json(self, *args):
        r = self.run_cli('titles', '--json', *args)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn('Traceback', r.stderr)
        return json.loads(r.stdout)

    def renames(self, *args):
        return {(x['session_id'], x['role']): x for x in self.titles_json(*args)['renames']}

    def read_registry(self):
        with open(self.registry) as fh:
            return json.load(fh)

    def write_registry(self, data):
        with open(self.registry, 'w') as fh:
            json.dump(data, fh)

    def child(self, local_id, title, **extra):
        extra.setdefault('spawnedFrom', {'sessionId': 'local_sup', 'sideSession': True})
        extra.setdefault('titleSource', 'auto')
        return self.record(local_id, title, **extra)


class JsonListingTest(TitlesEnforcedBase):
    def test_the_real_case_a_paused_supervisor_with_no_process_and_the_app_title_is_listed(self):
        # the lock already carries the right title; the app record still has the title the app gave it
        self.assertEqual(self.lock_title(), 'Supervisora de demo')
        self.record('local_sup', 'Mejora de diseño', titleSource='auto', previousTitles=[])
        fake = os.path.join(self.tmp, 'fake-pause')
        with open(fake, 'w') as fh:
            fh.write('def paused_marker(path):\n    return {"paused_at": "2026-12-01T10:00:00+01:00"}\n')
        env = {'PROJECT_PAUSE_BIN': fake}
        self.assertFalse(os.listdir(self.env['SUPERVISOR_SESSIONS_DIR']))   # no process of any session
        r = self.run_cli('titles', '--json', env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        plan = json.loads(r.stdout)
        self.assertEqual(plan['renames'], [{'session_id': 'local_sup', 'role': 'supervisor', 'project': 'demo',
                                            'current': 'Mejora de diseño', 'title': 'Supervisora de demo'}])
        self.assertNotIn('REMOTE', r.stdout)   # the task's listing never calls the cloud

    def test_a_child_of_the_supervisor_gets_the_worker_title(self):
        self.child('local_kid', 'Arreglar el login')
        self.child('local_pref', 'demo: pagos')
        self.child('local_detached', 'Informe', lineageDetached=True)   # moved to the top level: still a child
        self.child('local_fine', 'demo · ya bien')
        self.child('local_bare', 'demo tarea suelta')                 # no separator: the project is not named twice
        self.child('local_hyphen', 'demo-app ajustes')                # another word, not the project
        self.child('local_q', 'Preguntas del formulario')             # only an exact role title is left alone
        self.child('local_c', 'Cierre del sprint')
        got = self.renames()
        self.assertEqual(got[('local_bare', 'child')]['title'], 'demo · tarea suelta')
        self.assertEqual(got[('local_hyphen', 'child')]['title'], 'demo · demo-app ajustes')
        self.assertEqual(got[('local_q', 'child')]['title'], 'demo · Preguntas del formulario')
        self.assertEqual(got[('local_c', 'child')]['title'], 'demo · Cierre del sprint')
        self.assertEqual(got[('local_kid', 'child')]['title'], 'demo · Arreglar el login')
        self.assertEqual(got[('local_kid', 'child')]['current'], 'Arreglar el login')
        self.assertEqual(got[('local_pref', 'child')]['title'], 'demo · pagos')
        self.assertEqual(got[('local_detached', 'child')]['title'], 'demo · Informe')
        self.assertNotIn(('local_fine', 'child'), got)
        out = self.run_cli('titles').stdout
        self.assertIn('RENAME local_kid child «Arreglar el login» -> «demo · Arreglar el login»', out)

    def test_a_session_the_supervisor_did_not_open_is_never_listed(self):
        self.record('local_mine', 'Lo que abrió él', titleSource='auto')
        self.child('local_other', 'Hija de otra', spawnedFrom={'sessionId': 'local_someone'})
        got = self.renames()
        self.assertNotIn(('local_mine', 'child'), got)
        self.assertNotIn(('local_other', 'child'), got)

    def test_children_the_developer_titled_or_that_have_a_role_are_left_alone(self):
        self.child('local_user', 'Mi nombre', titleSource='user')
        self.child('local_task', 'Reanimar', scheduledTaskId='a-task')
        self.child('local_arch', 'Vieja', isArchived=True)
        self.child('local_box', 'Sesión de preguntas de demo')    # the registered questions session: its own role
        self.child('local_q2', 'Sesión de preguntas de demo')   # exactly a questions title, not registered
        self.child('local_closer', 'Cierre de sesiones de demo')
        self.child('local_sup2', 'Supervisora de demo')
        self.child('local_none', 'Sin origen', titleSource=None)        # a record without the field is renamable
        got = self.renames()
        self.assertEqual([k for k in got if k[1] == 'child'], [('local_none', 'child')])

    def test_the_listing_records_the_pending_renames(self):
        self.child('local_kid', 'Arreglar el login')
        self.titles_json()
        pending = self.read_registry()['pending']
        self.assertEqual(pending['local_kid']['title'], 'demo · Arreglar el login')
        self.assertEqual(pending['local_kid']['role'], 'child')


class DeclinedAndStuckTest(TitlesEnforcedBase):
    def test_declined_leaves_the_session_out_of_the_json_for_a_day(self):
        self.child('local_kid', 'Arreglar el login')
        self.assertIn(('local_kid', 'child'), self.renames())
        r = self.run_cli('titles', '--declined', 'local_kid')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('DECLINED local_kid «demo · Arreglar el login»', r.stdout)
        plan = self.titles_json()
        self.assertEqual(plan['renames'], [])
        self.assertTrue(any('local_kid' in n and 'se negó' in n for n in plan['notes']), plan['notes'])
        data = self.read_registry()
        data['declined']['local_kid']['at'] = time.time() - 25 * 3600
        self.write_registry(data)
        self.assertIn(('local_kid', 'child'), self.renames())

    def test_titles_exits_1_when_a_rename_has_been_pending_for_more_than_45_min(self):
        self.child('local_kid', 'Arreglar el login')
        r = self.run_cli('titles')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('PENDING local_kid child 0 min «demo · Arreglar el login»', r.stdout)
        data = self.read_registry()
        data['pending']['local_kid']['first_seen'] = time.time() - 46 * 60
        self.write_registry(data)
        r = self.run_cli('titles')
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('PENDING local_kid child 46 min', r.stdout)
        self.assertTrue(any('46 min' in n for n in self.titles_json()['notes']))
        # refused by the app: still listed, but the task is waiting on purpose, so it is not stuck
        self.assertEqual(self.run_cli('titles', '--declined', 'local_kid').returncode, 0)
        r = self.run_cli('titles')
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn('PENDING local_kid child 46 min', r.stdout)
        self.assertIn('la app se negó', r.stdout)
        # resolved: the entry goes and the exit code is 0 again
        self.child('local_kid', 'demo · Arreglar el login')
        r = self.run_cli('titles')
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertNotIn('local_kid', self.read_registry()['pending'])


class WatchdogRegistryTest(TitlesEnforcedBase):
    def test_the_watchdog_keeps_the_pending_renames_and_prunes_the_resolved_ones(self):
        self.record('local_sup', 'Mejora de diseño', titleSource='auto')
        self.child('local_kid', 'Arreglar el login')
        env = {'SUPERVISOR_WATCHDOG_CLOUD': '0', 'CLOUD_TESTS_API_FAKE': ''}
        r = self.run_cli('watchdog', env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn('RENAME', r.stdout + r.stderr)   # its output contract does not change
        pending = self.read_registry()['pending']
        self.assertEqual(sorted(pending), ['local_kid', 'local_sup'])
        first = pending['local_sup']['first_seen']
        self.record('local_sup', 'Supervisora de demo', titleSource='tool')
        r = self.run_cli('watchdog', env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        pending = self.read_registry()['pending']
        self.assertEqual(sorted(pending), ['local_kid'])
        self.assertLessEqual(first, pending['local_kid']['first_seen'])

    def test_a_released_lock_takes_its_pending_renames_with_it(self):
        self.child('local_kid', 'Arreglar el login')
        self.run_cli('watchdog', env={'SUPERVISOR_WATCHDOG_CLOUD': '0'})
        self.assertIn('local_kid', self.read_registry()['pending'])
        key = json.loads(self.run_cli('status', '--dir', self.repo_dir, '--json').stdout)['key']
        os.remove(os.path.join(self.home, '.claude', 'supervisor', 'locks', key + '.json'))   # the lock is gone
        self.run_cli('watchdog', env={'SUPERVISOR_WATCHDOG_CLOUD': '0'})
        self.assertEqual(self.read_registry()['pending'], {})


class StopGateTest(TitlesEnforcedBase):
    def setUp(self):
        super().setUp()
        self.record('local_sup', 'Mejora de diseño', titleSource='auto', cliSessionId='cli-sup')

    def stop(self, active=False):
        payload = {'hook_event_name': 'Stop', 'session_id': 'cli-sup', 'cwd': self.repo_dir, 'stop_hook_active': active,
                   'last_assistant_message': 'Sigo con la supervisión.',
                   'background_tasks': [{'status': 'running', 'command':
                                         '~/.claude/scripts/supervisor-lock wait --owner local_sup --timeout 600'}]}
        r = self.run_cli('hook', stdin=json.dumps(payload))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn('Traceback', r.stderr)
        return json.loads(r.stdout)['reason'] if r.stdout.strip() else ''

    def test_nothing_registered_nothing_blocked(self):
        self.assertNotIn('set_session_title', self.stop())

    def test_a_pending_rename_of_its_own_blocks_twice_then_leaves_it_to_the_task(self):
        r = self.run_cli('beat', '--dir', self.repo_dir, '--session', 'local_sup')   # beat registers its own RENAME
        self.assertIn('RENAME local_sup supervisor «Mejora de diseño» -> «Supervisora de demo»', r.stderr)
        self.assertEqual(self.stop(active=True), '')   # a retry of the same stop is never blocked again
        first = self.stop()
        self.assertIn('set_session_title', first)
        self.assertIn('local_sup', first)
        self.assertIn('«Supervisora de demo»', first)
        self.assertIn('titles --declined', first)
        self.assertIn('set_session_title', self.stop())
        self.assertNotIn('set_session_title', self.stop())   # third time: no loop if the app refuses
        self.assertEqual(self.read_registry()['blocks']['local_sup']['count'], 2)

    def test_a_child_found_by_a_scan_blocks_and_a_done_rename_does_not(self):
        self.record('local_sup', 'Supervisora de demo', titleSource='tool', cliSessionId='cli-sup')
        self.child('local_kid', 'Arreglar el login')
        self.run_cli('titles')
        reason = self.stop()
        self.assertIn('local_kid', reason)
        self.assertIn('«demo · Arreglar el login»', reason)
        self.child('local_kid', 'demo · Arreglar el login', titleSource='tool')
        self.assertNotIn('set_session_title', self.stop())
        r = self.run_cli('beat', '--dir', self.repo_dir, '--session', 'local_sup')
        self.assertNotIn('RENAME', r.stderr)

    def test_beat_shows_the_children_a_scan_found(self):
        self.child('local_kid', 'Arreglar el login')
        self.run_cli('titles')
        r = self.run_cli('beat', '--dir', self.repo_dir, '--session', 'local_sup')
        self.assertIn('RENAME local_kid child «Arreglar el login» -> «demo · Arreglar el login»', r.stderr)

    def test_titles_sync_off_switches_the_gate_off(self):
        self.run_cli('beat', '--dir', self.repo_dir, '--session', 'local_sup')
        with open(os.path.join(self.config, 'supervision.json'), 'w') as fh:
            json.dump({'titles_sync': False}, fh)
        self.assertNotIn('set_session_title', self.stop())

    def test_titles_sync_off_empties_the_task_listing(self):
        self.record('local_sup', 'Mejora de diseño', titleSource='auto')
        self.assertIn(('local_sup', 'supervisor'), self.renames())
        with open(os.path.join(self.config, 'supervision.json'), 'w') as fh:
            json.dump({'titles_sync': False}, fh)
        self.assertEqual(self.titles_json()['renames'], [])


class ScheduledTaskTextTest(unittest.TestCase):
    """The app's scheduled task is the only actor that renames sessions with no process and in paused projects: its
    prompt must keep the step that applies `titles --json`, next to the wake-ups it already did."""
    PATH = os.path.join(sl.REPO_ROOT, 'global', 'scheduled-tasks', 'reanimar-supervisoras', 'SKILL.md')

    def setUp(self):
        with open(self.PATH, encoding='utf-8') as fh:
            self.text = fh.read()
        self.head, _, self.body = self.text.partition('\n---\n')

    def test_the_task_declares_the_model_it_runs_on(self):
        # the app honours `model:` in a task's frontmatter; without it every run starts on the app's default model
        keys = dict(line.split(':', 1) for line in self.head.splitlines() if ':' in line and not line.startswith(' '))
        self.assertEqual(keys.get('model', '').strip(), 'sonnet')

    def test_the_description_names_the_renames(self):
        self.assertIn('set_session_title', self.head)
        self.assertIn('proyectos en pausa', self.head)

    def test_the_body_applies_the_json_listing_and_records_refusals(self):
        for needle in ('supervisor-lock titles --json', 'mcp__ccd_session_mgmt__set_session_title', '`session_id`',
                       '`title`', 'supervisor-lock titles --declined <session_id>', 'proyectos en pausa',
                       'no manda ningún mensaje'):
            self.assertIn(needle, self.body)

    def test_the_wake_ups_come_first_and_stay(self):
        self.assertIn('supervisor-lock revive --json', self.body)
        self.assertLess(self.body.index('revive --json'), self.body.index('titles --json'))
        self.assertIn('exactamente el texto de `message`', self.body)

    def test_the_closing_message_tells_only_what_he_has_to_know(self):
        final = self.body[self.body.index('6. Termina con una sola palabra'):]
        for part in ('renombró', 'se negó', '«Fallo:» si un envío no llegó', '«Decisión:»'):
            self.assertIn(part, final)


class SubprojectChildTest(TitlesEnforcedBase):
    def test_a_child_of_a_subproject_lock_carries_the_scoped_project_once(self):
        lock_dir = os.path.join(self.home, '.claude', 'supervisor', 'locks')
        path = os.path.join(lock_dir, os.listdir(lock_dir)[0])
        with open(path) as fh:
            lock = json.load(fh)
        lock['subproject'] = 'app'   # not declared any more: the label is its id
        with open(path, 'w') as fh:
            json.dump(lock, fh)
        self.child('local_fine', 'demo · app · login')
        self.child('local_bare', 'demo arreglos')
        self.child('local_scoped', 'demo · app: pagos')
        got = self.renames()
        self.assertNotIn(('local_fine', 'child'), got)
        self.assertEqual(got[('local_bare', 'child')]['title'], 'demo · app · arreglos')
        self.assertEqual(got[('local_scoped', 'child')]['title'], 'demo · app · pagos')
        self.assertEqual(got[('local_bare', 'child')]['project'], 'demo · app')


class RegistryRobustnessTest(TitlesEnforcedBase):
    def test_an_unreadable_record_keeps_its_pending_entry_and_its_block_count(self):
        self.record('local_sup', 'Mejora de diseño', titleSource='auto', cliSessionId='cli-sup')
        self.run_cli('titles')
        data = self.read_registry()
        first = data['pending']['local_sup']['first_seen']
        data['blocks']['local_sup'] = {'title': 'Supervisora de demo', 'count': 2, 'lock': data['pending']['local_sup']['lock']}
        self.write_registry(data)
        path = os.path.join(self.app, 'acct', 'org', 'local_sup.json')
        with open(path, 'w') as fh:
            fh.write('{"sessionId": "local_sup", "title": "Mejora')   # the app is still writing it
        for args in (('titles',), ('beat', '--dir', self.repo_dir, '--session', 'local_sup')):
            r = self.run_cli(*args)
            self.assertNotIn('Traceback', r.stderr)
            data = self.read_registry()
            self.assertEqual(data['pending']['local_sup']['first_seen'], first, args)
            self.assertEqual(data['blocks']['local_sup']['count'], 2, args)
        os.remove(path)   # gone for good: now it is pruned with its count
        self.run_cli('titles')
        data = self.read_registry()
        self.assertNotIn('local_sup', data['pending'])
        self.assertNotIn('local_sup', data['blocks'])

    def test_a_corrupt_or_empty_registry_is_rebuilt(self):
        self.child('local_kid', 'Arreglar el login')
        os.makedirs(os.path.dirname(self.registry), exist_ok=True)
        for broken in ('', '{not json', '[1, 2]', '{"pending": [], "blocks": "x"}'):
            with self.subTest(broken=broken):
                with open(self.registry, 'w') as fh:
                    fh.write(broken)
                plan = self.titles_json()
                self.assertEqual([r['session_id'] for r in plan['renames']], ['local_kid'])
                self.assertEqual(self.read_registry()['pending']['local_kid']['title'], 'demo · Arreglar el login')

    def test_two_processes_writing_the_registry_at_once_lose_nothing(self):
        code = sl.LOADER + '''
import sys
lock = load('supervisor_lock')
t = lock._module('titles')
me = sys.argv[2]
for n in range(40):
    t.registry_merge([{'session_id': f'{me}-{n}', 'lock': 'k', 'role': 'child', 'project': 'demo', 'current': 'x',
                       'title': 'demo · x'}], lambda sid, e: False)
'''
        env = dict(self.env)
        procs = [subprocess.Popen([sys.executable, '-c', code, sl.ENTRY, who], env=env, cwd=self.tmp,
                                  stderr=subprocess.PIPE, text=True) for who in ('a', 'b')]
        for proc in procs:
            _, err = proc.communicate(timeout=120)
            self.assertEqual(proc.returncode, 0, err)
        pending = self.read_registry()['pending']
        self.assertEqual(sorted(pending), sorted(f'{w}-{n}' for w in 'ab' for n in range(40)))

    def test_an_applied_rename_is_not_listed_again(self):
        self.record('local_sup', 'Mejora de diseño', titleSource='auto', cliSessionId='cli-sup')
        self.child('local_kid', 'Arreglar el login')
        plan = self.titles_json()
        self.assertEqual(len(plan['renames']), 2)
        for r in plan['renames']:   # what the task does with set_session_title
            extra = {'cliSessionId': 'cli-sup'} if r['session_id'] == 'local_sup' else {
                'spawnedFrom': {'sessionId': 'local_sup'}}
            self.record(r['session_id'], r['title'], titleSource='tool', **extra)
        self.assertEqual(self.titles_json()['renames'], [])
        self.assertEqual(self.titles_json()['renames'], [])
        self.assertEqual(self.read_registry()['pending'], {})
        r = self.run_cli('titles')
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertNotIn('RENAME', r.stdout)


if __name__ == '__main__':
    unittest.main()
