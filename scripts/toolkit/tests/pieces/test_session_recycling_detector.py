"""Session recycling, the detector (`supervisor-lock recycle`): triggers, the saving, the context ceiling T7 and the
blockers, in a throwaway HOME with synthetic app records and transcripts. Nothing reads the machine's own state."""
import json
import os
import subprocess
import time

from scripts.toolkit.tests.pieces import test_supervisor_lock as sl
from scripts.toolkit.tests.pieces._tied import tied_popen
from scripts.toolkit.tests.pieces.test_ask_queue import sign_stored

STAMP = '2026-12-05T10:00:00Z'


def spawn(argv, env=None):
    """A test process that never holds the runner's output open (a CI step piped to `tee` waits for every writer)."""
    return tied_popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                      env=env)


def reap(job):
    """Stop a process of `spawn` and its own process group (the `sleep` of a `bash -c`), then collect it."""
    try:
        os.killpg(job.pid, 9)
    except OSError:
        pass
    job.wait()


class Base(sl.TitlesBase):
    def setUp(self):
        super().setUp()
        self.projects = self.mkdir('projects')
        self.pause_home = self.mkdir('pause')
        self.env.update(SUPERVISOR_SESSIONS_DIR=self.mkdir('cli-sessions'), SUPERVISOR_PROJECTS_DIR=self.projects,
                        SUPERVISOR_SELFTEST_NO_REPORT='1', SUPERVISOR_SELFTEST_NO_TITLES='1',
                        PROJECT_PAUSE_BIN=str(sl.REPO_ROOT / 'global/scripts/project-pause'),
                        PROJECT_PAUSE_HOME=self.pause_home,
                        # a watcher counts only inside this test's sandbox: another run on the machine has its own
                        SUPERVISOR_SELFTEST_SANDBOX=self.tmp)
        self.record('local_sup', 'Supervisora de demo', titleSource='tool', cliSessionId='cli-sup')
        self.record('local_box', 'Sesión de preguntas de demo', titleSource='tool', cliSessionId='cli-box')
        self.record('local_closer', 'Cierre de sesiones de demo', titleSource='tool', cliSessionId='cli-closer')
        self.record('local_child', 'demo · tarea', titleSource='tool', cliSessionId='cli-child',
                    spawnedFrom={'sessionId': 'local_sup'})
        self.take_lock()
        # the scheduled status reports are not under test here: their Stop block would answer a registry that has no
        # objectives table and hide the recycling blocks these tests compare exactly
        # a fixed estimate of a fresh context (117 000 for a supervisor, 100 000 for the helpers): the figures the tests
        # compare do not move when the shipped calibration does (test_session_recycling_config covers that one)
        self.config_values = {'recycle': {'enabled': True, 'fresh_base_tokens': 97000,
                                          'pickup_tokens': {'supervisor': 20000, 'questions': 3000, 'closer': 3000}},
                              'reports': {'enabled': False}}
        self.write_config()

    def write_config(self, **recycle):
        self.config_values['recycle'].update(recycle)
        with open(os.path.join(self.config, 'supervision.json'), 'w') as handle:
            json.dump(self.config_values, handle)

    def transcript(self, cli, *records, idle_min=0):
        slug = ''.join(c if c.isalnum() or c == '-' else '-' for c in self.repo_dir)
        folder = self.mkdir(os.path.join('projects', slug))
        path = os.path.join(folder, cli + '.jsonl')
        with open(path, 'w') as handle:
            for rec in records:
                handle.write(json.dumps(rec) + '\n')
        stamp = time.time() - idle_min * 60
        os.utime(path, (stamp, stamp))
        return path

    @staticmethod
    def call(ctx, ts=STAMP):
        return {'type': 'assistant', 'timestamp': ts, 'message': {'model': 'm', 'content': [], 'usage': {
            'input_tokens': 3, 'cache_creation_input_tokens': 0, 'cache_read_input_tokens': ctx - 3}}}

    @staticmethod
    def compact(ts=STAMP):
        return {'type': 'user', 'timestamp': ts, 'isCompactSummary': True, 'message': {'content': 's'}}

    def set_context(self, ctx, who='sup', **kw):
        return self.transcript('cli-' + who, self.call(ctx), **kw)

    def recycle(self, *args, session='local_sup', check_exit=None):
        r = self.run_cli('recycle', '--dir', self.repo_dir, '--session', session, *args)
        if check_exit is not None:
            self.assertEqual(r.returncode, check_exit, (r.stdout, r.stderr))
        return r

    def rows(self, *args, session='local_sup'):
        r = self.recycle('--json', *args, session=session)
        return {row['session']: row for row in json.loads(r.stdout)['sessions']}

    def guard(self):
        r = self.run_cli('beat', '--dir', self.repo_dir, '--session', 'local_sup', '--phase', 'guardia')
        self.assertEqual(r.returncode, 0, r.stderr)

    def merge_in_progress(self):
        with open(os.path.join(self.repo_dir, '.git', 'MERGE_HEAD'), 'w') as handle:
            handle.write('0' * 40 + '\n')


class OffTest(Base):
    def test_off_by_default_changes_nothing(self):
        os.unlink(os.path.join(self.config, 'supervision.json'))
        self.set_context(400000)
        before = sorted(os.listdir(self.home))
        r = self.recycle('--wait-timeout', '99999', '--usage-pct', '99')
        self.assertEqual((r.returncode, r.stdout.split()[0]), (0, 'RECYCLE-OFF'))
        rj = self.recycle('--json')
        self.assertEqual((rj.returncode, json.loads(rj.stdout)),
                         (0, {'enabled': False, 'off': 'RECYCLE-OFF', 'max_context_tokens': 200000, 'sessions': []}))
        self.assertEqual(sorted(os.listdir(self.home)), before)
        self.assertFalse(os.path.exists(os.path.join(self.home, '.claude', 'supervisor', 'recycle-state.json')))

    def test_a_wrong_enabled_is_off(self):
        self.write_config(enabled='yes')
        self.assertEqual(self.recycle().stdout.split()[0], 'RECYCLE-OFF')


class CeilingTest(Base):
    def test_below_the_ceiling_is_not_due_and_names_the_distance(self):
        self.set_context(199999)
        r = self.recycle('--json', check_exit=0)
        row = {x['session']: x for x in json.loads(r.stdout)['sessions']}['local_sup']
        self.assertEqual((row['due'], row['tokens_to_ceiling'], row['max_context_tokens']), (False, 1, 200000))

    def test_desktop_handoff_prevents_a_clear_of_the_source(self):
        with open(os.path.join(self.config, 'resume-approval.json'), 'w') as stream:
            json.dump({'enabled': True, 'decided_by': 'him', 'fresh_context_tokens': 200000,
                       'required_sonnet': 'claude-sonnet-5-6'}, stream)
        self.set_context(260000)
        row = self.rows()['local_sup']
        self.assertEqual('handoff', row['held'])
        self.assertFalse(row['runnable'])
        result = self.recycle('--apply', '--target', 'self')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('held=handoff', result.stderr + result.stdout)

    def test_exactly_at_the_ceiling_is_due_for_a_busy_owner(self):
        self.set_context(200000)
        r = self.recycle(check_exit=1)
        self.assertEqual(r.stdout.strip(), 'RECYCLE local_sup supervisor T7 ctx=200000 saving=83000 runnable')

    def test_above_the_ceiling_with_a_merge_is_held_and_exits_10(self):
        self.set_context(260000)
        self.merge_in_progress()
        r = self.recycle(check_exit=10)
        self.assertEqual(r.stdout.strip(), 'RECYCLE local_sup supervisor T7 ctx=260000 saving=143000 held=B4')

    def test_the_ceiling_off_with_zero(self):
        self.write_config(max_context_tokens=0)
        self.set_context(400000)
        row = self.rows()['local_sup']
        self.assertEqual((row['due'], row['max_context_tokens'], row['tokens_to_ceiling']), (False, 0, None))
        self.recycle(check_exit=0)

    def test_an_invalid_ceiling_reads_200000(self):
        self.set_context(150000)
        for bad in ('big', -5, None, True):
            self.write_config(max_context_tokens=bad)
            self.assertEqual(self.rows()['local_sup']['max_context_tokens'], 200000, bad)

    def test_one_episode_per_crossing_from_below(self):
        self.write_config(min_saving_tokens={'supervisor': 40000})
        self.set_context(210000)
        first = self.rows()['local_sup']['episodes']['T7']
        self.assertEqual(self.rows()['local_sup']['episodes']['T7'], first)      # still above: the same episode
        self.set_context(120000)
        self.assertFalse(self.rows()['local_sup']['due'])                          # a reading below re-arms it
        self.set_context(215000)
        self.assertNotEqual(self.rows()['local_sup']['episodes']['T7'], first)   # the second crossing

    def test_the_first_reading_already_above_counts_as_a_crossing(self):
        self.set_context(300000)
        self.assertTrue(self.rows()['local_sup']['due'])

    def test_one_command_answers_the_ceiling_question(self):
        self.set_context(150000)
        self.set_context(120000, who='closer', idle_min=5)
        rows = self.rows()
        for sid, ctx in (('local_sup', 150000), ('local_closer', 120000)):
            row = rows[sid]
            self.assertEqual((row['ctx_now'], row['max_context_tokens'], row['tokens_to_ceiling']),
                             (ctx, 200000, 200000 - ctx))
            for key in ('due', 'trigger', 'held', 'saving', 'min_saving', 'runnable'):
                self.assertIn(key, row)
        self.assertIsNone(rows['local_sup']['trigger'])

    def test_the_ceiling_needs_the_minimum_saving(self):
        self.write_config(max_context_tokens=100000)
        self.set_context(110000)   # saving 110000 - 117000 < 0
        self.assertFalse(self.rows()['local_sup']['due'])


class TriggerTest(Base):
    def test_guard_entry_of_a_large_supervisor_is_t1(self):
        self.set_context(170000)
        self.guard()
        r = self.recycle(check_exit=1)
        self.assertEqual(r.stdout.strip(), 'RECYCLE local_sup supervisor T1 ctx=170000 saving=53000 runnable')

    def test_below_the_minimum_saving_nothing_is_due(self):
        self.set_context(140000)
        self.guard()
        self.recycle(check_exit=0)
        self.assertEqual(self.rows()['local_sup']['saving'], 23000)

    def test_the_minimum_saving_is_inclusive(self):
        self.write_config(max_context_tokens=0)
        self.guard()
        self.set_context(157000)       # 157 000 - 97 000 - 20 000 = 40 000 = the supervisor minimum
        self.assertTrue(self.rows()['local_sup']['due'])
        self.set_context(156999)
        self.assertFalse(self.rows()['local_sup']['due'])

    def test_a_short_wait_inside_the_cache_lifetime_is_not_t1(self):
        self.write_config(max_context_tokens=0)
        self.set_context(250000)
        self.assertFalse(self.rows('--wait-timeout', '600')['local_sup']['due'])
        row = self.rows('--wait-timeout', '4000')['local_sup']
        self.assertEqual((row['due'], row['trigger']), (True, 'T1'))

    def test_an_idle_helper_is_t1(self):
        self.write_config(max_context_tokens=0)
        self.set_context(140000, who='box', idle_min=61)
        row = self.rows()['local_box']
        self.assertEqual((row['due'], row['trigger'], row['saving']), (True, 'T1', 40000))

    def test_a_helper_idle_less_than_the_threshold_is_not_due(self):
        self.write_config(max_context_tokens=0)
        self.set_context(140000, who='box', idle_min=30)
        self.assertFalse(self.rows()['local_box']['due'])

    def test_rotation_ahead_is_t2_only_with_a_usage_reading(self):
        self.write_config(max_context_tokens=0)
        self.set_context(135000, who='closer', idle_min=5)
        self.assertFalse(self.rows()['local_closer']['due'])
        row = self.rows('--usage-pct', '92')['local_closer']
        self.assertEqual((row['due'], row['trigger']), (True, 'T2'))
        self.assertFalse(self.rows('--usage-pct', '89')['local_closer']['due'])

    def test_compactions_and_a_big_post_compaction_context_fire_t4_and_t5(self):
        self.write_config(max_context_tokens=0)
        self.transcript('cli-sup', self.call(280000), self.compact('2026-12-05T10:01:00Z'), self.call(150000),
                        self.compact('2026-12-05T10:05:00Z'), self.call(160000, '2026-12-05T10:06:00Z'))
        row = self.rows()['local_sup']
        self.assertEqual((row['due'], row['trigger'], row['triggers']), (True, 'T4', ['T4', 'T5']))

    def test_one_compaction_is_not_t4(self):
        self.write_config(max_context_tokens=0)
        self.transcript('cli-sup', self.call(280000), self.compact(), self.call(140000))
        self.assertEqual(self.rows()['local_sup']['triggers'], [])

    def test_a_role_not_listed_is_never_due(self):
        self.write_config(roles=['supervisor'], max_context_tokens=0)
        self.set_context(290000, who='closer', idle_min=90)
        self.assertNotIn('local_closer', self.rows())

    def test_age_is_off_by_default(self):
        self.write_config(max_context_tokens=0)
        self.set_context(120000)
        self.assertFalse(self.rows()['local_sup']['due'])

    def test_a_cycle_boundary_fires_t3_for_the_supervisor_only(self):
        self.write_config(max_context_tokens=0)
        self.set_context(170000)
        self.set_context(170000, who='box', idle_min=1)
        self.assertFalse(self.rows()['local_sup']['due'])          # first observation: no boundary yet
        self.guard()                                                # a cycle closed
        rows = self.rows()
        self.assertEqual(rows['local_sup']['triggers'], ['T1', 'T3'])
        self.assertEqual(rows['local_box']['triggers'], [])

    def test_an_unreadable_transcript_is_never_due(self):
        self.write_config(max_context_tokens=1)
        self.recycle(check_exit=0)
        self.assertFalse(self.rows()['local_sup']['due'])


class BlockerTest(Base):
    """Each blocker alone holds a due recycle (tasks 2.2). The supervisor is above the ceiling, so it is due by T7."""

    def setUp(self):
        super().setUp()
        self.set_context(260000)

    def held(self, session='local_sup'):
        return self.rows(session=session)[session]['held']

    def test_nothing_holds_it_by_default(self):
        self.assertIsNone(self.held())

    def test_b1_a_paused_project(self):
        with open(os.path.join(self.pause_home, 'demo.json'), 'w') as handle:
            json.dump({'key': 'demo', 'name': 'demo', 'checkout': os.path.realpath(self.repo_dir),
                       'paused_at': '2026-12-01T10:00:00+00:00', 'blocked': []}, handle)
        self.assertEqual(self.held(), 'B1')

    def test_b2_the_developer_wrote_here_minutes_ago(self):
        when = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() - 120))   # inside fresh_min (3)
        self.transcript('cli-sup', {'type': 'user', 'timestamp': when, 'message': {'role': 'user', 'content': 'hola'}},
                        self.call(260000, when))
        self.assertEqual(self.held(), 'B2')

    def test_b3_an_old_developer_message_nobody_answered(self):
        when = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() - 3 * 3600))
        before = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() - 4 * 3600))
        self.transcript('cli-sup', self.call(260000, before),
                        {'type': 'user', 'timestamp': when, 'message': {'role': 'user', 'content': 'hola'}})
        self.assertEqual(self.held(), 'B3')

    def test_b4_a_rebase_in_a_worktree(self):
        os.makedirs(os.path.join(self.repo_dir, '.git', 'rebase-merge'))
        self.assertEqual(self.held(), 'B4')

    def registry(self, rows):
        folder = os.path.join(self.repo_dir, '.claude', 'context', 'supervisor')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, 'SUPERVISOR-20261205.md'), 'w') as handle:
            handle.write('## Trabajo en vuelo (§W)\n| Unidad | Tipo | Dueño | Inicio | Plazo | Última señal | Estado |\n'
                         '|---|---|---|---|---|---|---|\n' + rows + '\n\n## Cola de decisiones\n')

    def test_b5_a_deploy_in_flight_but_not_a_finished_one(self):
        self.registry('| despliegue demo | deploy | local_sup | 10:00 | 11:00 | 10:05 | running |')
        self.assertEqual(self.held(), 'B5')
        self.registry('| despliegue demo | deploy | local_sup | 10:00 | 11:00 | 10:05 | hecho |')
        self.assertIsNone(self.held())

    def test_b6_a_heavy_job_the_session_waits_for(self):
        self.registry('| suite | heavy-job | local_sup | 10:00 | 11:00 | 10:05 | running |')
        self.assertEqual(self.held(), 'B6')

    def test_b6_a_subagent_without_its_result(self):
        use = {'type': 'assistant', 'timestamp': STAMP, 'message': {'model': 'm', 'usage': {
            'input_tokens': 3, 'cache_read_input_tokens': 259997}, 'content': [
                {'type': 'tool_use', 'id': 't1', 'name': 'Agent', 'input': {}}]}}
        self.transcript('cli-sup', use)
        self.assertEqual(self.held(), 'B6')
        done = {'type': 'user', 'timestamp': STAMP, 'message': {'role': 'user', 'content': [
            {'type': 'tool_result', 'tool_use_id': 't1', 'content': 'x'}]}}
        self.transcript('cli-sup', use, done)
        self.assertIsNone(self.held())

    def cli_process(self, pid, session='local_sup', cli='cli-sup'):
        with open(os.path.join(self.env['SUPERVISOR_SESSIONS_DIR'], f'{session}.json'), 'w') as handle:
            json.dump({'sessionId': cli, 'hostSessionId': session, 'pid': pid, 'cwd': self.repo_dir, 'status': 'idle',
                       'updatedAt': int(time.time() * 1000)}, handle)

    def test_b6_a_live_shell_child_but_not_the_sessions_own_watcher(self):
        import subprocess
        # this process stands for the CLI of the session: its children are what B6 looks at
        self.cli_process(os.getpid())
        keep = spawn(['bash', '-c', 'sleep 30; true # supervisor-lock wait --owner local_sup'])
        self.addCleanup(reap, keep)
        self.assertIsNone(self.held())
        job = spawn(['bash', '-c', 'sleep 30; true # heavy-job wait 123'])
        self.addCleanup(reap, job)
        time.sleep(0.3)
        self.assertEqual(self.held(), 'B6')

    def test_b8_a_questions_session_with_an_open_dialog(self):
        self.set_context(260000, who='box', idle_min=90)
        self.assertIsNone(self.held('local_box'))
        use = {'type': 'assistant', 'timestamp': STAMP, 'message': {'model': 'm', 'usage': {
            'input_tokens': 3, 'cache_read_input_tokens': 259997}, 'content': [
                {'type': 'tool_use', 'id': 'q1', 'name': 'AskUserQuestion', 'input': {}}]}}
        self.transcript('cli-box', use, idle_min=90)
        self.assertEqual(self.held('local_box'), 'B8')

    def test_b8_a_questions_session_with_an_asked_item(self):
        import subprocess
        from scripts.toolkit.paths import REPO_ROOT
        self.env['ASK_QUEUE_DIR'] = self.mkdir('askq')
        queue = str(REPO_ROOT / 'global/scripts/ask-queue')
        self.set_context(260000, who='box', idle_min=90)
        self.assertIsNone(self.held('local_box'))
        added = subprocess.run(['python3', queue, 'add', '--project', self.repo_dir, '--question', 'q?', '--default', 'No',
                                '--why', 'w', '--blocks', 'nada', '--session', 'cli-box'], capture_output=True, text=True,
                               env=self.env)
        self.assertEqual(added.returncode, 0, added.stderr)
        item = added.stdout.strip().split()[0]
        self.assertIsNone(self.held('local_box'))                      # only queued: nothing was shown to the developer yet
        sign_stored(self.env['ASK_QUEUE_DIR'], 'datum')                # only an item with a reason and a signature is shown
        shown = subprocess.run(['python3', queue, 'asked', item, '--to', 'local_box'], capture_output=True, text=True,
                               env=self.env)
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertEqual(self.held('local_box'), 'B8')

    def test_b6_the_closing_sessions_own_wait_closer_does_not_hold_it(self):
        import subprocess
        self.set_context(260000, who='closer', idle_min=90)
        self.cli_process(os.getpid(), session='local_closer', cli='cli-closer')
        watcher = spawn(['bash', '-c', 'sleep 30; true # supervisor-lock wait-closer --session local_closer'])
        self.addCleanup(reap, watcher)
        time.sleep(0.3)
        self.assertIsNone(self.held('local_closer'))

    def test_b9_a_closing_session_with_an_unfinished_closure(self):
        self.set_context(260000, who='closer', idle_min=90)
        self.assertIsNone(self.held('local_closer'))
        folder = os.path.join(self.repo_dir, '.claude', 'context', 'supervisor')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, 'SUPERVISOR-20261205.md'), 'w') as handle:
            handle.write('## Trabajo en vuelo (§W)\n| Unidad | Tipo | Dueño | Inicio | Plazo | Última señal | Estado |\n'
                         '|---|---|---|---|---|---|---|\n| cierre de una sesión | cierre | local_closer | 10:00 | 11:00 | '
                         '10:05 | en curso |\n')
        self.assertEqual(self.held('local_closer'), 'B9')

    def marker(self, sid, **fields):
        folder = self.mkdir(os.path.join('home', '.claude', 'supervisor', 'recycle'))
        with open(os.path.join(folder, sid + '.json'), 'w') as handle:
            json.dump(fields, handle)

    def test_b10_the_app_refused_recently_and_the_wait_ends(self):
        self.marker('local_sup', applied_at=time.time() - 3600, declined_at=time.time() - 1800)
        self.assertEqual(self.held(), 'B10')
        self.marker('local_sup', applied_at=time.time() - 9000, declined_at=time.time() - 121 * 60)
        self.assertIsNone(self.held())

    def test_b11_a_previous_recycle_not_picked_up(self):
        self.marker('local_sup', applied_at=time.time() - 600)
        self.assertEqual(self.held(), 'B11')
        self.marker('local_sup', applied_at=time.time() - 600, picked_up_at=time.time() - 300)
        self.assertIsNone(self.held())

    def test_b12_a_child_the_supervisor_did_not_open(self):
        self.record('local_child', 'demo · tarea', titleSource='tool', cliSessionId='cli-child',
                    spawnedFrom={'sessionId': 'local_other'})
        self.write_config(roles=['supervisor', 'questions', 'closer', 'child'])
        self.assertNotIn('local_child', self.rows())   # not a session of this lock: it is not even listed

    def remote(self, **fields):
        self.record('local_sup', 'Supervisora de demo', titleSource='tool', cliSessionId='cli-sup', **fields)
        return self.held()

    def test_b13_a_remote_control_client_is_connected(self):
        # the only form of it the app records: the session was started from Remote Control and is not detached (D17)
        self.assertEqual(self.remote(remoteControlSpawn={'ccrSessionId': 'cse_1'}), 'B13')

    def test_b13_not_a_session_detached_from_the_remote_client(self):
        self.assertIsNone(self.remote(remoteControlSpawn={'ccrSessionId': 'cse_1', 'detachedAt': 1700000000000}))

    def test_b13_not_who_steered_the_session_last(self):
        # the flag outlives the client that set it, and the app clears such a session
        self.assertIsNone(self.remote(steeredByRemoteClient=True, remoteControlEnabled=True))
