"""The review of background work by the session that launched it (supervisor/reviews.py and hooks/task-review).

Synthetic transcripts and processes: an agent whose waits are cut into pieces of three minutes, one that writes files in
a loop, one that advances, a real test, commands in the background, and the two hooks on their real payloads."""
import fcntl
import json
import os
import subprocess
import time

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces.test_supervisor_stalls import CAPTURE, POLL, StallBase
from scripts.toolkit.tests.pieces.test_supervisor_waits import JOB_ID
from scripts.toolkit.tests.pieces.test_supervisor_waits_signal import ENTRY

HOOK = str(REPO_ROOT / 'global/hooks/task-review')
SUITE = 'python3 -m pytest tests'
GOOD = ('--doing', 'compara las capturas del tema claro, va por la tercera de ocho', '--as-ordered', 'yes', '--verdict',
        'correcto', '--did', 'pregunté al ayudante y leí el registro de capturas: acaba de guardar portada.png')


class ReviewBase(StallBase):
    def setUp(self):
        super().setUp()
        self.env.update(CLAUDE_CODE_SESSION_ID='cli-a', TASK_REVIEW_LOCK=ENTRY)

    def at(self, minutes_ago):
        return time.strftime('%H:%M', time.localtime(self.now - minutes_ago * 60))

    def life(self, age, wrote=None, last=POLL):
        """An agent born `age` minutes ago that wrote its last file `wrote` minutes ago and only waited since."""
        return [(age, 0.1, 'Read', {'file_path': '/x'})] + self.waiting(age - 9 if wrote is None else wrote, last)

    def session(self, minutes=0, ask='dict'):
        """What the watcher of the session itself tells `minutes` from now, or ''."""
        return self.py('''
            from supervisor import reviews, stalls
            result = reviews.due_now('cli-a', %r, True, NOW + %r * 60, stalls.Machine(ask=%s))[1]
            ''' % (self.repo_dir, minutes, ask))

    def supervisor(self, minutes=0, owner='local_sup'):
        return self.py('''
            from supervisor import reviews
            row = {'id': 'local_a', 'cli': 'cli-a', 'cwd': %r, 'live': True, 'transcript': None}
            result = reviews.poll({'key': 'demo'}, %r, [row], NOW + %r * 60, ask=dict)
            ''' % (self.repo_dir, owner, minutes))

    def record(self, task, *args):
        return self.cli_run('review', '--task', task, '--dir', self.repo_dir, *(args or GOOD))

    def suite(self, pid=101, age=40 * 60):
        self.running(pid, SUITE, age=age)
        self.add_proc(pid + 50, pid, ['python3', '-m', 'pytest', 'tests'], age=age)

    def hook(self, mode, event='Stop', script=HOOK, **payload):
        payload = dict({'session_id': 'cli-a', 'cwd': self.repo_dir, 'hook_event_name': event}, **payload)
        return subprocess.run([script, mode], input=json.dumps(payload), capture_output=True, text=True, timeout=60,
                              env=self.env)


class SessionReviewTest(ReviewBase):
    def test_the_review_reaches_the_session_at_fifteen_minutes_and_not_the_supervisor(self):
        self.agent('waits', self.life(14.5, 5.5))
        self.running(101, POLL, age=60)
        self.assertEqual(self.session(), '')
        text = self.session(0.6)
        self.assertIn('ayudante waits «pieza waits»: 15 min en marcha', text)
        self.assertIn(f'sin avance desde las {self.at(5.4)}', text)
        self.assertRegex(text, r'[56] min en esperas')
        self.assertIn('until curl', text)
        self.assertIn('SendMessage a waits', text)
        self.assertEqual(self.supervisor(0.7), [])
        self.assertEqual(self.session(2), '')                       # told once, not at every look

    def test_an_unattended_review_reaches_the_supervisor_after_the_grace_once(self):
        self.agent('waits', self.life(16))
        self.running(101, POLL, age=60)
        self.assertTrue(self.session())
        self.assertEqual(self.supervisor(9), [])
        line, = self.supervisor(10.1)
        self.assertTrue(line.startswith('REVIEWLATE local_a no ha revisado 1 tarea(s)'), line)
        self.assertIn('Escribe a esa sesión, no a su ayudante', line)
        self.assertEqual(self.supervisor(12), [])

    def test_an_attended_review_never_reaches_the_supervisor_and_is_due_again(self):
        self.agent('waits', self.life(15.5))                        # at 30 it would be asked for its account too
        self.running(101, POLL, age=60)
        self.assertTrue(self.session())
        done = self.record('waits')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual((self.supervisor(10.1), self.session(14)), ([], ''))
        self.assertIn('ayudante waits', self.session(15.2))

    def test_an_agent_that_advances_is_reviewed_too_every_fifteen_minutes(self):
        self.agent('writes', [(15.5 - n, 0.1, 'Write', {'file_path': f'/x/{n}.py'}) for n in range(15)]
                   + [(0.3, None, 'Read', {'file_path': '/x'})])
        self.assertIn('ayudante writes', self.session())
        self.assertEqual(self.record('writes').returncode, 0)
        self.assertEqual(self.session(14), '')
        self.assertIn('ayudante writes', self.session(15.2))

    def test_a_real_test_of_forty_minutes_asks_nothing_of_anybody(self):
        self.agent('tests', [(41, 0.1, 'Edit', {}), (40, None, 'Bash', SUITE)])
        self.suite()
        self.suite(201)                                             # and one the session itself launched
        self.usually(40 * 60)                                       # within its own limit: it takes that long
        for minutes in (0, 5, 12):
            self.assertEqual((self.session(minutes), self.supervisor(minutes)), ('', []))

    def usually(self, seconds):
        """Three good runs say how long the work that is alive now takes."""
        self.session(-40)
        self.py('''
            from supervisor.bounded import engine
            with engine.ledger(%r) as table:
                for found in table.values():
                    found['durations'] = [%r] * 3
            result = None
            ''' % (self.repo_dir, seconds))

    def test_the_time_inside_a_test_does_not_count_after_it_ends(self):
        self.agent('tests', [(5, 0.1, 'Edit', {}), (4.5, None, 'Bash', SUITE)])
        self.suite(age=270)
        for minutes in (0, 8, 16):
            self.assertEqual(self.session(minutes), '')
        for pid in (101, 151):
            subprocess.run(['rm', '-r', os.path.join(self.proc, str(pid))], check=True)
        self.assertEqual(self.session(20), '')                      # 25 min alive, 16 of them in the test
        self.assertIn('ayudante tests', self.session(27))

    def test_a_queue_is_not_a_test(self):
        self.agent('q', self.life(20, 11, CAPTURE))
        self.running(101, CAPTURE, child=102, age=120)
        self.set_heavy(queue=[self.queued(102)])
        self.assertIn('cola de heavy-job (puesto 7', self.session(ask='None'))

    def test_a_detached_test_in_the_queue_counts_and_one_that_runs_does_not(self):
        wait = f'heavy-job wait {JOB_ID} --timeout 170'
        self.agent('d', self.life(20, 11, wait))
        self.running(101, wait, age=60)
        self.add_job(state='running')
        path = os.path.join(self.jobs, JOB_ID, 'job.json')
        self.write(path, json.dumps({'id': JOB_ID, 'requested_ts': self.now, 'kind': 'e2e'}))
        self.assertEqual(self.session(), '')
        self.write(path, json.dumps({'id': JOB_ID, 'requested_ts': self.now, 'kind': 'stack'}))
        self.assertIn('ayudante d', self.session())

    def test_tasks_due_together_share_one_text(self):
        self.agent('one', self.life(16))
        self.running(101, POLL, age=60)
        self.running(201, 'python3 crawl.py', age=1000)
        os.symlink(os.path.join(self.tmp, 'tasks/b7x.output'), os.path.join(self.proc, '201', 'fd', '1'))
        self.add_proc(251, 201, ['python3', 'crawl.py'], age=1000)
        text = self.session()
        self.assertIn('2 lleva(n)', text)
        self.assertIn('orden b7x', text)
        self.assertIn('lee su salida (' + self.tmp, text)

    def test_the_own_watchers_are_not_tasks_but_an_agent_that_chains_them_is(self):
        for pid, command in ((201, 'supervisor-lock wait --owner x'), (202, 'cloud-tests wait r --timeout 3000'),
                             (203, f'heavy-job wait {JOB_ID} --timeout 3000'), (204, 'supervisor-lock review --watch')):
            self.running(pid, '~/.claude/scripts/' + command, age=1700)
        self.add_job(state='running')                               # what they wait for exists
        self.write(os.path.join(self.jobs, JOB_ID, 'job.json'),
                   json.dumps({'id': JOB_ID, 'requested_ts': self.now - 600, 'kind': 'e2e'}))
        self.set_cloud({'r': 'queued'}, key=self.py('from supervisor import projects\nresult = projects.resolve(%r)["key"]' % self.repo_dir))
        self.assertEqual(self.session(), '')
        self.agent('chains', self.life(16, last=f'heavy-job wait {JOB_ID} --timeout 170'))
        self.assertIn('1 lleva(n)', self.session())

    def test_zero_turns_it_off(self):
        self.agent('waits', self.life(16))
        self.write(os.path.join(self.env['CLAUDE_TOOLKIT_CONFIG_DIR'], 'supervision.json'), '{"task_review_min": 0}')
        self.assertEqual(self.supervisor(owner='local_a'), [])
        self.assertEqual(self.hook('gate', background_tasks=[{'id': 'x', 'status': 'running'}]).stdout, '')


class HintTest(ReviewBase):
    def test_an_agent_that_writes_files_but_repeats_the_same_order(self):
        events = [(17, 0.1, 'Read', {})]
        for n in range(5):
            events += [(16 - 3 * n, 0.2, 'Write', {'file_path': '/x/a.py'}),
                       (15 - 3 * n, 0.5, 'Bash', f'python3 render.py --try {n}')]
        self.agent('loop', events + [(0.5, None, 'Read', {})])
        self.assertIn('Pista: posible bucle: repite 5 veces la misma orden', self.session())

    def test_a_test_repeated_over_and_over_is_a_loop_not_a_long_test(self):
        self.agent('loop', [(20, 0.1, 'Edit', {})] + [(18 - 4 * n, 3.5, 'Bash', SUITE) for n in range(4)]
                   + [(1, None, 'Bash', SUITE)])
        self.suite(age=60)
        self.assertIn('posible bucle', self.session())

    def test_the_same_error_again_and_again(self):
        failed = {'is_error': True, 'content': 'Exit code 1\nError: connection refused on port 20001'}
        self.agent('err', [(17, 0.1, 'Read', {})]
                   + [(15 - 4 * n, 0.2, 'Bash', f'python3 step_{"abc"[n]}.py', failed) for n in range(3)]
                   + [(0.5, None, 'Read', {})])
        self.assertIn('el mismo error 3 veces', self.session())

    def test_dead_work(self):
        self.agent('dead', [(20, 0.1, 'Edit', {}), (18, None, 'Bash', 'python3 build_index.py')])
        self.running(201, 'python3 crawl.py', age=1000)
        text = self.session()
        self.assertIn('su orden ya no tiene proceso', text)
        self.assertIn('ningún hijo vivo', text)


class RecordTest(ReviewBase):
    def test_a_record_needs_content(self):
        self.agent('waits', self.life(16))
        self.running(101, POLL, age=60)
        self.session()
        doing, did = GOOD[1], GOOD[7]
        for args, why in (((), ''), (('--doing', doing), 'faltan datos'),
                          (('--doing', 'sigue trabajando, todo va bien y avanza', *GOOD[2:]), '--doing no dice nada'),
                          ((*GOOD[:7], 'he comprobado que está todo correcto'), '--did no dice nada'),
                          ((*GOOD[:3], 'no', *GOOD[4:]), 'no puede ser')):
            if args:
                got = self.record('waits', *args)
                self.assertEqual(got.returncode, 2, args)
                self.assertIn(why, got.stderr)
        self.assertIn('DUE', self.cli_run('review', '--dir', self.repo_dir).stdout)
        self.assertEqual(self.record('waits').returncode, 0)
        self.assertIn('mismo texto', self.record('waits').stderr)
        self.assertEqual(self.record('nobody').returncode, 1)
        saved, = json.loads(self.cli_run('review', '--dir', self.repo_dir, '--json').stdout)[0]['records']
        self.assertEqual((saved['doing'], saved['verdict'], saved['did']), (doing, 'correcto', did))


class HookTest(ReviewBase):
    FLYING = [{'id': 'waits', 'type': 'subagent', 'status': 'running', 'description': 'x'}]

    def test_a_turn_with_a_review_due_is_held_and_bounded(self):
        self.agent('waits', self.life(16))
        self.running(101, POLL, age=60)
        for _ in range(2):
            got = json.loads(self.hook('gate', background_tasks=self.FLYING).stdout)
            self.assertEqual(got['decision'], 'block')
            self.assertIn('ayudante waits', got['reason'])
        self.assertEqual(self.hook('gate', background_tasks=self.FLYING).stdout, '')

    def test_live_work_without_a_watcher_is_held_and_bounded(self):
        self.agent('young', self.life(5, 4))
        folder = os.path.join(self.env['SUPERVISOR_LOCK_HOME'], 'reviews')
        os.makedirs(folder)
        with open(os.path.join(folder, 'cli-a.watch'), 'w') as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            self.assertEqual(self.hook('gate', background_tasks=self.FLYING).stdout, '')
        for _ in range(2):
            self.assertIn('review --watch', self.hook('gate', background_tasks=self.FLYING).stdout)
        self.assertEqual(self.hook('gate', background_tasks=self.FLYING).stdout, '')

    def test_without_live_work_no_hook_starts_python(self):
        stub = os.path.join(self.tmp, 'stub')
        self.write(stub, f'open({self.tmp + "/started"!r}, "a").write("x")\n')
        self.env['TASK_REVIEW_LOCK'] = stub
        for mode, event, payload in (('gate', 'Stop', {'background_tasks': []}), ('watch', 'Stop', {'background_tasks': []}),
                                     ('watch', 'PostToolUse', {'tool_name': 'Bash', 'tool_input': {'command': 'ls'}}),
                                     ('watch', 'PostToolUse', {'tool_name': 'Agent', 'agent_id': 'a1'})):
            self.assertEqual(self.hook(mode, event, **payload).returncode, 0)
        self.assertFalse(os.path.exists(self.tmp + '/started'))
        self.hook('watch', 'PostToolUse', tool_name='Bash', tool_input={'command': 'x', 'run_in_background': True})
        self.assertTrue(os.path.exists(self.tmp + '/started'))

    def test_the_watcher_wakes_the_session_and_there_is_only_one(self):
        self.agent('waits', self.life(16))
        self.running(101, POLL, age=60)
        path = os.path.join(self.env['SUPERVISOR_LOCK_HOME'], 'reviews', 'cli-a.watch')
        os.makedirs(os.path.dirname(path))
        with open(path, 'w') as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            self.assertEqual(self.hook('watch', background_tasks=self.FLYING).returncode, 0)
        got = self.hook('watch', background_tasks=self.FLYING)
        self.assertEqual(got.returncode, 2, got.stderr)
        self.assertIn('ayudante waits', got.stderr)

    def test_cleaning_keeps_folders_and_open_cases(self):
        """What has been quiet for two days goes: neither a folder nor the ledger of a project, which has its own rule."""
        self.agent('waits', self.life(16))
        self.running(101, POLL, age=60)
        folder = os.path.join(self.env['SUPERVISOR_LOCK_HOME'], 'reviews')
        os.makedirs(os.path.join(folder, 'limits'))
        case = {'goals': {'x': {'case': {'id': 'x', 'session': 'cli-x', 'at': 1}, 'cuts': [], 'ends': [], 'durations': []}}}
        for name, data in (('goals-open.json', case), ('goals-old.json', {'goals': {}}), ('cli-x.json', {'tasks': {}})):
            self.write(os.path.join(folder, name), json.dumps(data))
        for name, days in (('limits', 3), ('goals-open.json', 40), ('goals-old.json', 40), ('cli-x.json', 3)):
            os.utime(os.path.join(folder, name), (self.now - days * 86400,) * 2)
        got = self.hook('watch', background_tasks=self.FLYING)
        self.assertEqual(got.returncode, 2, got.stderr)
        self.assertIn('ayudante waits', got.stderr)
        self.assertEqual([os.path.exists(os.path.join(folder, name)) for name in
                          ('limits', 'goals-open.json', 'goals-old.json', 'cli-x.json')], [True, True, False, False])

    def test_an_error_never_wakes_the_session(self):
        stub = os.path.join(self.tmp, 'stub')
        self.write(stub, 'import sys\nsys.exit(2)\n')
        self.env['TASK_REVIEW_LOCK'] = stub
        self.assertEqual(self.hook('watch', background_tasks=self.FLYING).returncode, 0)

    def test_a_session_outside_any_repository_is_reviewed_too(self):
        self.agent('waits', self.life(16))
        self.running(101, POLL, age=60)
        plain = os.path.join(self.tmp, 'plain')
        os.makedirs(plain)
        got = self.hook('watch', background_tasks=self.FLYING, cwd=plain)
        self.assertEqual(got.returncode, 2, got.stderr)
        self.assertIn('ayudante waits', got.stderr)

    def test_a_watcher_named_through_a_variable_is_not_a_task(self):
        self.running(101, 'L=x; $L wait --owner local_a', age=3000)
        self.assertIn('orden', self.session())
        self.add_proc(102, 101, ['python3', '/opt/scripts/supervisor-lock', 'wait', '--owner', 'local_a'], age=3000)
        self.assertEqual(self.session(), '')

    def test_a_paused_project_and_a_broken_library_ask_nothing(self):
        self.agent('waits', self.life(16))
        broken = dict(self.env)
        self.env['TASK_REVIEW_LOCK'] = self.tmp + '/none'
        self.assertEqual((self.hook('gate', background_tasks=self.FLYING).stdout,
                          self.hook('watch', background_tasks=self.FLYING).returncode), ('', 0))
        self.env = broken
        reviews = self.py('''
            from supervisor import providers, reviews
            providers.pause_of = lambda path: {'paused_at': 'x'}
            payload = {'session_id': 'cli-a', 'cwd': %r, 'background_tasks': %r}
            result = [reviews.gate(payload), reviews.watch('cli-a', %r)]
            ''' % (self.repo_dir, self.FLYING, self.repo_dir))
        self.assertEqual(reviews, ['', ''])


class SupervisorTest(ReviewBase):
    def test_its_own_tasks_come_through_its_own_watcher(self):
        self.agent('waits', self.life(16))
        self.running(101, POLL, age=60)
        line, = self.supervisor(owner='local_a')
        self.assertTrue(line.startswith('TASKREVIEW Revisión de tareas'), line)
        self.assertNotIn('\n', line)
        self.assertEqual(self.supervisor(owner='local_a', minutes=5), [])

    def test_the_real_watcher_tells_what_a_child_left_without_review(self):
        self.agent('waits', self.life(30))
        self.running(101, POLL, age=60)
        self.supervisor(-11)
        lines = self.watch()
        self.assertEqual([l.split(' ')[:2] for l in lines if l.startswith(('REVIEWLATE', 'WAITLOOP', 'SUBAGENT_SILENT'))],
                         [['REVIEWLATE', 'local_a']], lines)
