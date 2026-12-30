"""The sources of the supervision inventory: one thing of each type is planted, and it must have a row.

Nothing here knows how a source works: every test plants something in the machine (a synthetic /proc, records of sessions,
transcripts, a fake container engine, job folders, ledgers) and reads the rows of one pass."""
import json
import os
import textwrap
import time

from scripts.toolkit.tests.pieces import test_supervisor_stalls as stalls_base
from scripts.toolkit.tests.pieces.test_supervisor_waits import JOB_ID, RUN_ID, bash_argv
from scripts.toolkit.tests.pieces.test_supervisor_waits_signal import spawn, stop

FAKE_CLOUD = '''
import json, os
STATE_DIR = os.environ["CLOUD_TESTS_STATE"]
def github_slug(url):
    return url.rstrip("/").split("github.com/")[-1].removesuffix(".git") if "github.com/" in url else None
def sid_key(sid):
    return str(sid or "").split("_")[-1]
def iso_epoch(text):
    from datetime import datetime
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None
def active_cloud_sessions():
    with open(os.environ["FAKE_CLOUD_SESSIONS"]) as fh:
        return json.load(fh)
'''


class InventoryBase(stalls_base.StallBase):
    """A supervised project with a child session at rest, a live supervisor with its watcher, and nothing wrong."""

    def setUp(self):
        super().setUp()
        self.docker = os.path.join(self.tmp, 'docker')
        self.containers()
        self.cloud_list = os.path.join(self.tmp, 'cloud-sessions.json')
        self.cloud_module = os.path.join(self.tmp, 'cloud-module')
        self.write(self.cloud_module, FAKE_CLOUD)
        self.write(self.cloud_list, '[]')
        self.notices = os.path.join(self.tmp, 'notices.log')
        self.notifier = os.path.join(self.tmp, 'notify')
        self.set_notifier(0)
        self.env.update(SUPERVISOR_DOCKER=self.docker, SUPERVISOR_CLOUD_TESTS=self.cloud_module,
                        FAKE_CLOUD_SESSIONS=self.cloud_list, SUPERVISOR_NOTIFY=self.notifier)
        self.supervisor()
        self.set_config(mode='on')

    # ------------------------------------------------------------ planting

    def set_config(self, **inventory):
        self.write(os.path.join(self.env['CLAUDE_TOOLKIT_CONFIG_DIR'], 'supervision.json'),
                   json.dumps({'inventory': inventory}))

    def set_notifier(self, code):
        self.write(self.notifier, f'#!/bin/sh\nprintf "%s|%s\\n" "$1" "$2" >> {self.notices}\nexit {code}\n')
        os.chmod(self.notifier, 0o755)

    def notified(self):
        try:
            with open(self.notices) as fh:
                return fh.read()
        except OSError:
            return ''

    def supervisor(self, events=None, watcher=True):
        """The live session that holds the lock, at rest with its watcher armed unless `events` say otherwise."""
        proc = spawn(['sleep', '600'])
        self.addCleanup(stop, proc)
        self.sup_pid = proc.pid
        self.add_session(proc.pid, session='cli-sup', host='local_sup', cwd=self.repo_dir)
        self.supervisor_did(events or [(1, None, 'text', 'vigilando')])
        if watcher:
            self.add_wait(self.sup_pid + 1_000_000, self.sup_pid, '~/.claude/scripts/supervisor-lock wait --owner local_sup',
                          age=300, cwd=self.repo_dir)

    def supervisor_did(self, events):
        return self.place(os.path.join(self.folder(), 'cli-sup.jsonl'), events)

    def session(self, name, events, live=True, cwd=None):
        """Another session: `cli-<name>`, `local_<name>`; without `live` only its app record is left."""
        cwd = cwd or self.repo_dir
        self.write(os.path.join(self.tmp, 'app', 'one', 'two', f'local_{name}.json'),
                   json.dumps({'sessionId': f'local_{name}', 'cliSessionId': f'cli-{name}', 'cwd': cwd, 'originCwd': cwd,
                               'title': f'sesión {name}', 'isArchived': False, 'lastActivityAt': (self.now - 60) * 1000}))
        self.place(os.path.join(self.folder(), f'cli-{name}.jsonl'), events)
        if live:
            proc = spawn(['sleep', '600'])
            self.addCleanup(stop, proc)
            self.add_session(proc.pid, session=f'cli-{name}', host=f'local_{name}', cwd=cwd)
            return proc.pid
        return None

    def carries(self, pid, session, **more):
        """What the process has in its environment."""
        pairs = dict({'CLAUDE_CODE_SESSION_ID': session}, **more)
        self.write(os.path.join(self.proc, str(pid), 'environ'), ''.join(f'{k}={v}\0' for k, v in pairs.items()))

    def set_cpu(self, pid, seconds):
        path = os.path.join(self.proc, str(pid), 'stat')
        with open(path) as fh:
            head, _, tail = fh.read().rpartition(')')
        fields = tail.split()
        fields[11] = str(int(seconds * os.sysconf('SC_CLK_TCK')))
        self.write(path, f'{head}) ' + ' '.join(fields) + '\n')

    def end(self, pid):
        """The process is gone."""
        import shutil
        shutil.rmtree(os.path.join(self.proc, str(pid)))

    def containers(self, *found, code=0, raw=None):
        lines = '\n'.join(json.dumps(dict({'State': 'running', 'Command': 'srv', 'Labels': ''}, **c)) for c in found)
        self.write(os.path.join(self.tmp, 'docker.out'), raw if raw is not None else lines + '\n')
        self.write(self.docker, f'#!/bin/sh\ncat {self.tmp}/docker.out\necho broken engine >&2\nexit {code}\n')
        os.chmod(self.docker, 0o755)

    def stack(self, folder, name='web', cid='c0ffee01'):
        return {'ID': cid, 'Names': name, 'Image': 'nginx', 'Labels':
                f'com.docker.compose.project=demo,com.docker.compose.project.working_dir={folder}'}

    # ------------------------------------------------------------ passes

    def passes(self, *minutes, before=''):
        """The data each pass leaves, one pass at each of those minutes from NOW."""
        return self.py(textwrap.dedent(before) + textwrap.dedent('''
            from supervisor.inventory import run
            result = [run.one_pass(NOW + m * 60) for m in %r]
            ''' % (list(minutes),)))

    def rows(self, minute=0, **kw):
        return self.passes(minute, **kw)[0]['rows']

    def one(self, rows, kind, **match):
        """The only row of a kind."""
        found = [r for r in rows.values() if r['kind'] == kind and all(r.get(k) == v for k, v in match.items())]
        self.assertEqual(len(found), 1, f'{kind} {match}: ' + json.dumps(list(rows.values()), indent=1)[:3000])
        return found[0]

    def reason(self, row):
        return (row.get('alarm') or {}).get('reason')

    def assertQuiet(self, rows):
        self.assertEqual({i: r['alarm'] for i, r in rows.items() if r.get('alarm')}, {})


class NothingWrongTest(InventoryBase):
    def test_a_healthy_project_has_rows_and_no_alarm(self):
        rows = self.rows()
        self.assertEqual(self.one(rows, 'session')['id'], 'session:local_a')
        self.assertEqual(self.one(rows, 'supervisor')['id'], 'session:local_sup')
        self.assertQuiet(rows)


class SessionsTest(InventoryBase):
    def test_a_session_nobody_registered_belongs_to_the_supervisor(self):
        self.session('hand', [(3, 0.1, 'Edit', {'file_path': '/x/a.py'}), (2, None, 'text', 'listo')])
        row = self.one(self.rows(), 'session', id='session:local_hand')
        self.assertEqual((row['project'], row['answers']), (self.key, 'local_sup'))

    def test_an_open_turn_without_a_result(self):
        self.main_transcript([(20, 0.1, 'Edit', {'file_path': '/x/a.py'}), (19.5, None, 'mcp__tool__ask', {'q': 'x'})])
        row = self.one(self.rows(), 'session')
        self.assertEqual((row['state'], self.reason(row)), ('working', 'overdue'))
        self.assertAlmostEqual(row['progress'], self.now - 19.9 * 60, delta=5)

    def test_a_session_that_only_reads_new_things_advances(self):
        self.main_transcript([(40 - i, 0.1, 'Read', {'file_path': f'/x/{i}.py'}) for i in range(0, 40, 2)]
                             + [(0.5, None, 'Read', {'file_path': '/x/last.py'})])
        self.assertQuiet(self.rows())

    def test_a_session_that_repeats_itself_does_not(self):
        loop = [('Bash', 'cat /x/state-%d.log'), ('Bash', 'git status'), ('Read', {'file_path': '/x/a.py'})]
        events = [(24 - i, 0.1, loop[i % 3][0], loop[i % 3][1] % i if '%d' in loop[i % 3][1] else loop[i % 3][1])
                  for i in range(24)]
        self.main_transcript(events + [(0.2, None, 'Read', {'file_path': '/x/a.py'})])
        row = self.one(self.rows(), 'session')
        self.assertEqual((self.reason(row), row['repeats']), ('overdue', True))

    def test_answers_are_not_progress(self):
        self.main_transcript([(30, 0.1, 'Edit', {'file_path': '/x/a.py'}), (12, None, 'text', 'todo va bien, sigo'),
                              (6, None, 'text', 'sigo avanzando'), (5, None, 'mcp__tool__ask', {'q': 'x'})])
        self.assertEqual(self.reason(self.one(self.rows(), 'session')), 'overdue')

    def test_a_helper_that_works_is_not_the_progress_of_its_session(self):
        self.main_transcript([(20, 0.1, 'Edit', {'file_path': '/x/a.py'}), (19.5, None, 'mcp__tool__ask', {'q': 'x'})])
        self.agent('good', [(1, 0.1, 'Write', {'file_path': '/x/b.py'}), (0.2, None, 'Read', {'file_path': '/x'})])
        rows = self.rows()
        self.assertEqual(self.reason(self.one(rows, 'session')), 'overdue')
        self.assertIsNone(self.reason(self.one(rows, 'helper')))

    def test_finished_and_never_closed(self):
        self.main_transcript([(71, 0.1, 'Edit', {'file_path': '/x/a.py'}), (70, None, 'text', 'terminado')])
        row = self.one(self.rows(), 'session')
        self.assertEqual((row['state'], self.reason(row)), ('resting', 'overdue'))

    def test_cut_in_the_middle(self):
        self.session('cut', [(20, 0.1, 'Edit', {'file_path': '/x/a.py'}), (19, None, 'Bash', 'make all')], live=False)
        row = self.one(self.rows(), 'session', id='session:local_cut')
        self.assertEqual((row['state'], self.reason(row)), ('cut', 'overdue'))

    def test_an_open_dialog_is_asking(self):
        self.main_transcript([(30, 0.1, 'Edit', {'file_path': '/x/a.py'}), (29, None, 'AskUserQuestion', {'questions': []})])
        row = self.one(self.rows(), 'session')
        self.assertEqual((row['state'], self.reason(row)), ('asking', None))

    def test_the_supervisor_is_judged_although_its_watcher_beats(self):
        self.supervisor_did([(20, 0.1, 'Edit', {'file_path': '/x/a.py'}), (19.5, None, 'mcp__tool__ask', {'q': 'x'})])
        self.assertEqual(self.cli_run('beat', '--dir', self.repo_dir, '--session', 'local_sup').returncode, 0)
        self.assertEqual(self.reason(self.one(self.rows(), 'supervisor')), 'overdue')

    def test_a_supervisor_without_a_watcher(self):
        self.end(self.sup_pid + 1_000_000)
        self.supervisor_did([(20, None, 'text', 'hecho')])
        self.assertEqual(self.reason(self.one(self.rows(), 'supervisor')), 'overdue')

    def test_at_rest_where_nobody_supervises(self):
        self.assertEqual(self.cli_run('release', '--session', 'local_sup', '--dir', self.repo_dir,
                                      '--verdict', 'DONE').returncode, 0)
        self.main_transcript([(1500, None, 'text', 'terminado')])
        row = self.one(self.rows(), 'session', id='session:local_a')
        self.assertIsNone(self.reason(row))
        self.assertIsNone(row['deadline'])
        self.assertTrue(row['why_no_deadline'])


class HelpersTest(InventoryBase):
    def test_a_helper_silent_for_fifteen_hours(self):
        self.agent('old', [(901, 0.1, 'Edit', {'file_path': '/x/a.py'}), (900, None, 'mcp__tool__ask', {'q': 'x'})])
        row = self.one(self.rows(), 'helper')
        self.assertEqual((row['id'], self.reason(row), row['launched_by']), ('helper:old', 'overdue', 'local_a'))

    def test_a_helper_that_ended_has_no_row(self):
        self.agent('done', [(10, 0.1, 'Edit', {'file_path': '/x/a.py'}), (9, None, 'text', 'hecho')])
        self.assertEqual([r for r in self.rows().values() if r['kind'] == 'helper'], [])

    def test_a_helper_of_a_session_that_is_gone(self):
        self.session('cut', [(40, None, 'Agent', {'prompt': 'x'})], live=False)
        base = os.path.join(self.folder(), 'cli-cut', 'subagents', 'agent-lost.jsonl')
        self.place(base, [(35, 0.1, 'Edit', {'file_path': '/x/a.py'}), (30, None, 'Bash', 'make all')])
        row = self.one(self.rows(), 'helper')
        self.assertEqual((self.reason(row), row['launched_by'], row['answers']), ('dead', 'local_cut', 'local_sup'))


class ProcessesTest(InventoryBase):
    def orphan(self, pid=700, argv=('python3', 'loader.py'), cwd=None, age=3000):
        self.add_proc(pid, 1, list(argv), age=age, cwd=cwd or self.repo_dir)
        return pid

    def test_a_program_nobody_foresaw(self):
        self.orphan(argv=['weirdd', 'serve'])
        row = self.one(self.rows(), 'process')
        self.assertEqual((self.reason(row), row['project'], row['answers']), ('no-owner', self.key, 'local_sup'))
        self.assertIn('weirdd', row['label'])

    def test_one_row_for_a_tree(self):
        self.orphan()
        self.add_proc(701, 700, ['python3', 'part'], cwd=self.repo_dir)
        self.add_proc(702, 701, ['sleep', '9'], cwd=self.repo_dir)
        self.assertTrue(self.one(self.rows(), 'process')['id'].startswith('process:700-'))

    def test_the_folder_is_gone(self):
        self.orphan(cwd=self.repo_dir + '/copy (deleted)')
        row = self.one(self.rows(), 'process')
        self.assertEqual(self.reason(row), 'no-owner')
        self.assertTrue(row['folder_gone'])

    def test_it_carries_a_live_session_and_no_project(self):
        self.carries(self.orphan(cwd=self.mkdir('elsewhere')), 'cli-a')
        row = self.one(self.rows(), 'process')
        self.assertEqual((row['launched_by'], row['answers']), ('local_a', 'local_a'))
        self.assertNotEqual(self.reason(row), 'no-owner')

    def test_it_carries_a_session_that_ended(self):
        self.carries(self.orphan(), 'cli-gone')
        row = self.one(self.rows(), 'process')
        self.assertEqual((self.reason(row), row['launched_by']), ('no-owner', 'cli-gone'))

    def test_what_is_left_out_is_counted(self):
        for n in range(20):
            self.orphan(1000 + n, argv=['desktop', str(n)], cwd='/')
        data = self.passes(0)[0]
        self.assertEqual([r for r in data['rows'].values() if r['kind'] == 'process'], [])
        self.assertGreaterEqual(sum(data['skipped']['processes'].values()), 20)

    def test_a_class_with_a_reason_is_counted_and_not_listed(self):
        self.set_config(mode='on', ignored=[{'pattern': 'pumpd --serve', 'reason': 'part of the queue'}])
        self.orphan(argv=['pumpd', '--serve'])
        data = self.passes(0)[0]
        self.assertEqual([r for r in data['rows'].values() if r['kind'] == 'process'], [])
        self.assertEqual(data['skipped']['processes'].get('part of the queue'), 1)

    def test_no_secret_is_kept(self):
        self.carries(self.orphan(argv=['sync', '--token', 'hunter2hunter2', 'KEY=abcd1234', 'sk-' + 'ant-' + '0123456789abcdef0123']),
                     'cli-a', OTHER_SECRET='swordfish')
        self.passes(0)
        kept = ''
        for base, _, names in os.walk(self.env['SUPERVISOR_LOCK_HOME']):
            for name in names:
                with open(os.path.join(base, name), errors='replace') as fh:
                    kept += fh.read()
        kept += self.cli_run('inventory', '--all').stdout + self.cli_run('inventory', '--all', '--json').stdout
        self.assertIn('sync', kept)
        for secret in ('hunter2', 'abcd1234', 'sk-ant', 'swordfish'):
            self.assertNotIn(secret, kept)


class CommandsTest(InventoryBase):
    def test_a_command_below_a_session(self):
        self.running(101, 'python3 export.py', age=60)
        row = self.one(self.rows(), 'command')
        self.assertEqual((row['launched_by'], row['answers'], self.reason(row)), ('local_a', 'local_a', None))

    def test_a_test_is_what_executes_and_not_what_it_is_called(self):
        self.running(101, 'python3 make-test-build.py', age=60)
        self.running(201, 'python3 -m pytest tests', age=60)
        self.add_proc(202, 201, ['python3', '-m', 'pytest', 'tests'], age=60)
        rows = self.rows()
        self.assertTrue(self.one(rows, 'command')['id'].startswith('command:101-'))
        self.assertTrue(self.one(rows, 'test')['id'].startswith('command:201-'))

    def test_a_service_follows_its_session(self):
        self.running(101, 'npm run dev', age=8000)
        self.assertQuiet({i: r for i, r in self.rows().items() if r['kind'] == 'service'})
        self.main_transcript([(90, None, 'text', 'arrancado')])
        self.assertEqual(self.reason(self.one(self.rows(), 'service')), 'overdue')


class ContainersTest(InventoryBase):
    def test_the_stack_of_a_helper_that_ended(self):
        folder = os.path.join(self.mkdir('demo/.copies/one'))
        self.agent('done', [(10, 0.1, 'Edit', {'file_path': folder + '/a.py'}), (9, None, 'text', 'hecho')])
        self.main_transcript([(1500, None, 'text', 'ok')])
        self.containers(self.stack(folder), self.stack(folder, 'db', 'c0ffee02'))
        row = self.one(self.rows(), 'container')
        self.assertEqual((row['id'], self.reason(row), row['project']), (f'container:{folder}', 'no-owner', self.key))

    def test_the_stack_of_a_live_session(self):
        folder = self.mkdir('demo/.copies/two')
        self.session('web', [(2, 0.1, 'Edit', {'file_path': folder + '/a.py'}), (1, None, 'Bash', 'ls')], cwd=folder)
        self.containers(self.stack(folder))
        row = self.one(self.rows(), 'container')
        self.assertEqual((row['answers'], self.reason(row)), ('local_web', None))

    def test_a_container_without_a_folder(self):
        self.containers({'ID': 'c0ffee03', 'Names': 'loose', 'Image': 'redis'})
        row = self.one(self.rows(), 'container')
        self.assertEqual((row['id'], self.reason(row)), ('container:c0ffee03', 'no-owner'))


class JobsTest(InventoryBase):
    def job(self, state, **more):
        self.add_job(state=state)
        self.write(os.path.join(self.jobs, JOB_ID, 'job.json'),
                   json.dumps(dict({'id': JOB_ID, 'requested_ts': self.now - 600, 'cwd': self.repo_dir, 'label': 'render',
                                    'kind': 'render', 'session': 'cli-a', 'argv': ['ffmpeg']}, **more)))

    def test_a_job_in_the_queue(self):
        self.job('queued')
        row = self.one(self.rows(), 'job')
        self.assertEqual((row['id'], row['state'], row['launched_by'], self.reason(row)),
                         (f'job:{JOB_ID}', 'queued', 'local_a', None))

    def test_a_job_whose_runner_died(self):
        self.job('dead')
        self.assertEqual(self.reason(self.one(self.rows(), 'job')), 'dead')

    def test_a_finished_job_has_no_row(self):
        self.job('finished')
        self.assertEqual([r for r in self.rows().values() if r['kind'] == 'job'], [])

    def test_a_dead_holder_of_the_queue(self):
        self.set_heavy(slots=[{'pid': 987_654, 'label': 'suite', 'kind': 'test', 'slot': 1}])
        self.assertEqual(self.reason(self.one(self.rows(), 'job')), 'dead')

    def test_a_job_that_cannot_be_read(self):
        self.job('queued')
        self.write(os.path.join(self.jobs, '20261201-111111-ffffff', 'job.json'), '{broken')
        rows = self.rows()
        self.assertEqual(self.one(rows, 'job')['id'], f'job:{JOB_ID}')
        self.assertIn('20261201-111111-ffffff', self.one(rows, 'record')['id'])


class CloudTest(InventoryBase):
    def ledger(self, **run):
        self.write(os.path.join(self.cloud_state_dir, 'proj-1.json'),
                   json.dumps({'project': 'proj-1', 'checkout': self.repo_dir, 'runs': {RUN_ID: dict(
                       {'run': RUN_ID, 'suite': 'unit', 'requester': 'local_a', 'created': self.now - 300}, **run)}}))

    def test_a_run_past_its_deadline(self):
        self.ledger(state='sent', dispatched=self.now - 4000, deadline=self.now - 60)
        row = self.one(self.rows(), 'cloud-run')
        self.assertEqual((row['id'], self.reason(row), row['project']), (f'run:{RUN_ID}', 'overdue', self.key))

    def test_a_run_in_time_and_one_that_ended(self):
        self.ledger(state='sent', dispatched=self.now - 100, deadline=self.now + 900)
        self.assertIsNone(self.reason(self.one(self.rows(), 'cloud-run')))
        self.ledger(state='done')
        self.assertEqual([r for r in self.rows().values() if r['kind'] == 'cloud-run'], [])

    def test_a_state_from_a_newer_version(self):
        self.ledger(state='teleported')
        self.assertEqual(self.reason(self.one(self.rows(), 'cloud-run')), 'unknown-state')

    def test_a_cloud_session_that_stopped_giving_signs(self):
        at = time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime(self.now - 40 * 60))
        self.write(self.cloud_list, json.dumps([
            {'id': 'session_one', 'title': 'arreglo', 'environment_kind': 'anthropic_cloud', 'session_status': 'active',
             'status': 'active', 'worker_status': 'running', 'status_bucket': 'working', 'last_event_at': at,
             'config': {'sources': [{'url': 'https://github.com/acme/widgets.git'}]}}]))
        row = self.one(self.rows(), 'cloud-session')
        self.assertEqual((row['id'], self.reason(row)), ('cloud:session_one', 'overdue'))
