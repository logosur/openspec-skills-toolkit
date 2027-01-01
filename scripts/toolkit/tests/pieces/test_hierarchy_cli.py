"""The commands of the hierarchy from `supervisor-lock` itself (change supervision-hierarchy, H3, H4, H20, H22, H37)."""
import json
import os
import subprocess
import sys
import time

from scripts.toolkit.tests.pieces import test_ask_queue, test_supervisor_lock as base
from scripts.toolkit.tests.pieces.test_supervisor_lock import ENTRY, LOADER  # noqa: F401


class HierarchyCli(base.SubprojectSessionsBase):
    def setUp(self):
        super().setUp()
        self.acquire('main', 'local_root')
        self.session('local_root')
        self.env['CLAUDE_CODE_SESSION_ID'] = 'cli_local_root'

    def cmd(self, *args, code=0):
        r = self.run_cli(*args)
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        self.assertNotIn('Traceback', r.stderr)
        return r.stdout + r.stderr

    def support(self, *extra, goal='tidy the readme'):
        said = self.cmd('mission', 'open', '--goal', goal, '--source', 'order:message 1', '--kind', 'support', '--finish',
                        'file:README.md', '--dir', self.repo_path, *extra)
        return next(line.split()[1] for line in said.splitlines() if line.startswith('OPENED'))

    def carried(self, local, *extra, **given):
        """A support mission that this session carries."""
        made = self.support(*extra, **given)
        folder = os.path.join(self.home, '.claude', 'supervisor', 'missions')
        path = next(os.path.join(at, name) for at, _, names in os.walk(folder) for name in names if name == f'{made}.json')
        with open(path) as fh:
            record = json.load(fh)
        record['carrier'] = {**(record.get('carrier') or {}), 'kind': 'session', 'id': local}
        with open(path, 'w') as fh:
            json.dump(record, fh)
        return made


class MissionTest(HierarchyCli):
    def test_it_opens_and_lists(self):
        made = self.support()
        self.assertIn(made, self.cmd('mission', 'list', '--dir', self.repo_path))

    def test_what_is_missing_exits_two_and_writes_nothing(self):
        said = self.cmd('mission', 'open', '--goal', 'x', '--source', 'order:m', '--kind', 'support', '--dir', self.repo_path, code=2)
        self.assertIn('finish', said)
        self.assertNotIn('M1', self.cmd('mission', 'list', '--dir', self.repo_path))

    def test_a_mission_that_is_not_there(self):
        self.cmd('mission', 'show', 'M99', '--dir', self.repo_path, code=2)


class AuditTest(HierarchyCli):
    def asleep(self, *entries):
        folder = os.path.join(self.repo_path, '.claude', 'toolkit-override')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, 'supervision.json'), 'w') as fh:
            json.dump({'asleep': list(entries)}, fh)

    def test_what_he_left_asleep_is_only_said(self):
        self.session('local_idle', os.path.join(self.repo_path, 'marketing'))
        self.session('local_other')
        self.assertIn('PROPOSE local_idle', self.cmd('mission', 'audit', '--dir', self.repo_path))
        self.asleep('marketing')
        said = self.cmd('mission', 'audit', '--dir', self.repo_path)
        self.assertNotIn('PROPOSE local_idle', said)
        self.assertEqual(said.count('LEFT OUT'), 1)
        self.assertIn('LEFT OUT marketing', said)
        self.assertIn('PROPOSE local_other', said)
        self.assertNotIn('NOT KNOWN', said)

    def test_the_lock_of_a_scope_asleep_is_not_a_finding(self):
        self.acquire('marketing', 'local_gone')
        self.asleep('marketing')
        self.assertNotIn('LOCK marketing', self.cmd('mission', 'audit', '--dir', self.repo_path))


class RoleTest(HierarchyCli):
    def role(self, session):
        return json.loads(self.cmd('role', '--session', session, '--json'))['in_project']

    def test_the_root_from_its_lock(self):
        self.assertEqual(self.role('local_root')['role'], 'root')
        self.assertIn('en el proyecto: root', self.cmd('role', '--session', 'local_root'))

    def test_who_carries_a_mission(self):
        self.session('local_w')
        made = self.carried('local_w')
        said = self.role('cli_local_w')
        self.assertEqual((said['role'], said['owner'], said['mission'], said['finish']),
                         ('support', 'root', made, ['file:README.md']))
        self.assertGreater(said['deadline'], time.strftime('%Y-%m-%d'))

    def test_a_session_nobody_gave_anything(self):
        self.session('local_w')
        self.assertEqual(self.role('local_w')['role'], 'none')


class SessionsTest(HierarchyCli):
    def rows(self):
        out = self.cmd('sessions', '--dir', self.repo_path)
        return {line.split(' | ')[0]: line for line in out.splitlines() if line.startswith('local_')}

    def test_the_five_columns_of_each_row(self):
        self.session('local_w')
        self.session('local_idle')
        made = self.carried('local_w')
        rows = self.rows()
        self.assertIn(' | role=root owner=- mission=- finish=- deadline=-', rows['local_root'])
        self.assertIn(f' | role=support owner=root mission={made} finish=file:README.md deadline=20', rows['local_w'])
        self.assertIn(' | role=none owner=- mission=-', rows['local_idle'])
        found = {row['id']: row for row in json.loads(self.cmd('sessions', '--dir', self.repo_path, '--json'))}
        self.assertEqual((found['local_w']['role'], found['local_w']['mission']), ('support', made))
        self.assertEqual(found['local_idle']['role'], 'none')

    def test_a_record_that_cannot_be_read_does_not_cost_the_listing(self):
        self.session('local_w')
        made = self.support()
        folder = os.path.join(self.home, '.claude', 'supervisor', 'missions')
        path = next(os.path.join(at, name) for at, _, names in os.walk(folder) for name in names if name == f'{made}.json')
        with open(path, 'w') as fh:
            fh.write('{')
        self.assertIn('role=unknown', self.rows()['local_w'])


class RootGateTest(HierarchyCli):
    def setUp(self):
        super().setUp()
        folder = os.path.join(self.home, '.claude', 'supervisor', 'root-gate')
        os.makedirs(folder, exist_ok=True)
        now = time.time()
        rows = [{'at': now - 30 * 3600, 'action': 'count', 'cls': 'inline', 'word': 'python3', 'sign': 'write'},
                {'at': now - 60, 'action': 'would-deny', 'cls': 'merge', 'word': 'git', 'sign': ''}]
        with open(os.path.join(folder, self.base['key'] + '.jsonl'), 'w') as fh:
            fh.write(''.join(json.dumps(row) + '\n' for row in rows))

    def test_the_report_of_a_period(self):
        said = self.cmd('root-gate', '--report', '--dir', self.repo_path)
        self.assertIn('would-deny merge: 1', said)
        self.assertNotIn('inline', said)
        self.assertIn('count inline: 1', self.cmd('root-gate', '--report', '--hours', '48', '--dir', self.repo_path))

    def test_by_itself_it_says_the_mode(self):
        self.assertIn('count', self.cmd('root-gate', '--dir', self.repo_path))


class GuardTest(HierarchyCli):
    def beat(self, session, *extra, code=0):
        return self.cmd('beat', '--dir', self.repo_path, '--session', session, *extra, code=code)

    def test_a_scope_has_no_guard(self):
        self.acquire('app-web', 'local_app')
        said = self.beat('local_app', '--subproject', 'app-web', '--phase', 'guardia', code=7)
        self.assertIn('release --session local_app --handover', said)
        self.assertFalse(self.scoped_record('app-web').get('phase'))

    def test_the_root_with_an_open_mission(self):
        made = self.support()
        self.assertIn(made, self.beat('local_root', '--phase', 'guardia', code=7))
        self.cmd('mission', 'park', made, '--minutes', '120', '--why', 'the other one goes first', '--dir', self.repo_path)
        said = self.run_cli('beat', '--dir', self.repo_path, '--session', 'local_root', '--phase', 'guardia').stderr
        self.assertNotIn(made, said)

    def test_a_round_needs_its_free_line(self):
        said = self.beat('local_root', '--round', '3')
        self.assertIn('RONDA 3 SIN CERRAR', said)
        self.assertIn('Control de la supervisora en `count`', said)
        self.assertNotIn('round_done', self.scoped_record('main'))
        self.assertNotIn('SIN CERRAR', self.beat('local_root', '--round', '3', '--saw', 'nada'))
        self.assertEqual(self.scoped_record('main')['round_done']['saw'], 'nada')
        self.assertNotIn('Control de la', self.beat('local_root'))

    def test_the_round_names_the_questions_without_a_reason(self):
        """Nobody shows him one of those (I2): the root gives each its reason, or closes it, and none is lost in a list."""
        folder = self.env.setdefault('ASK_QUEUE_DIR', os.path.join(self.home, '.claude', 'state', 'ask-queue'))
        self.env['ASK_QUEUE_BIN'] = test_ask_queue.SCRIPT
        cli = lambda *args: subprocess.run([sys.executable, test_ask_queue.SCRIPT, *args], env=self.env, capture_output=True, text=True)  # noqa: E731
        self.assertNotIn('SIN MOTIVO', self.beat('local_root', '--round', '1', '--saw', 'nada'))
        for name in ('first', 'second'):
            done = cli('add', '--project', self.repo_path, '--question', f'{name}?', '--default', 'd', '--why', 'w', '--blocks', 'b')
            self.assertEqual(done.returncode, 0, done.stderr)
        name, = (one for one in os.listdir(folder) if one.endswith('.jsonl'))
        with open(os.path.join(folder, name)) as fh:
            first, second = (json.loads(line)['id'] for line in fh)
        said = self.beat('local_root', '--round', '2', '--saw', 'nada')
        self.assertRegex(said, f'PREGUNTAS SIN MOTIVO: 2\\. .*{first} {second}')
        self.assertEqual(cli('close', first, '--note', 'decided: d').returncode, 0)
        said = self.beat('local_root', '--round', '3')
        self.assertRegex(said, f'PREGUNTAS SIN MOTIVO: 1\\. .*{second}')
        self.assertNotIn(first, said)

    def failed(self, folder, why, minutes=5, tail=True):
        """A dialog that was denied because the control itself failed, as the gate writes it."""
        folder_of_log = self.env.setdefault('ASK_GATE_DIR', os.path.join(self.home, 'gate'))
        os.makedirs(folder_of_log, exist_ok=True)
        row = [time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(time.time() - 60 * minutes)), 'cli-1', 'deny-error', 'AskUserQuestion',
               f'Spend 12 dollars?: {why}', *([folder] if tail else [])]
        with open(os.path.join(folder_of_log, 'decisions.log'), 'a') as fh:
            fh.write('\t'.join(row) + '\n')

    def started(self, minutes):
        """The lock, as if its round were that old."""
        lock = self.scoped_record('main')
        stamp = time.strftime('%Y-%m-%dT%H:%M:%S%z', time.localtime(time.time() - 60 * minutes))
        lock['started'] = stamp
        if lock.get('round_done'):
            lock['round_done']['at'] = stamp
        self.write_scoped_record('main', lock)

    def test_the_round_tells_once_that_the_control_of_questions_failed(self):
        self.env['ASK_QUEUE_BIN'] = test_ask_queue.SCRIPT
        self.started(30)
        self.failed(self.repo_path, 'no answer in 4 s', minutes=9)
        self.failed(self.repo_path, 'KeyError: id')
        self.failed(self.repo_path, 'of a former version', minutes=4, tail=False)
        said = self.beat('local_root', '--round', '1', '--saw', 'nada')
        self.assertRegex(said, 'CONTROL DE PREGUNTAS CON FALLOS: 2 .*Spend 12 dollars.: KeyError: id')
        self.assertNotIn('CON FALLOS', self.beat('local_root', '--round', '2', '--saw', 'nada'))

    def test_a_failure_in_another_project_is_not_told_here(self):
        self.env['ASK_QUEUE_BIN'] = test_ask_queue.SCRIPT
        self.started(30)
        self.failed(self.home, 'KeyError: id')
        self.assertNotIn('CON FALLOS', self.beat('local_root', '--round', '1', '--saw', 'nada'))


class ScopeTest(HierarchyCli):
    def bare(self, scope, session):
        return self.run_cli('acquire', '--dir', self.repo_path, '--session', session, '--subproject', scope)

    def test_it_needs_a_mission(self):
        r = self.bare('app-web', 'local_app')
        self.assertEqual(r.returncode, 12, r.stdout + r.stderr)
        self.assertIn('mission open --scope app-web', r.stderr)
        made = self.support('--scope', 'app-web')
        self.assertEqual(self.bare('app-web', 'local_app').returncode, 0)
        self.cmd('mission', 'park', made, '--minutes', '120', '--why', 'the other one goes first', '--dir', self.repo_path)
        self.assertEqual(self.bare('app-web', 'local_app').returncode, 0)          # it holds the lock already
        self.assertEqual(self.bare('marketing', 'local_mkt').returncode, 12)

    def test_a_record_that_cannot_be_read_refuses_nobody(self):
        made = self.support()
        folder = os.path.join(self.home, '.claude', 'supervisor', 'missions', self.base['key'])
        with open(os.path.join(folder, f'{made}.json'), 'w') as fh:
            fh.write('{')
        self.assertEqual(self.bare('marketing', 'local_mkt').returncode, 0)

    def test_a_root_that_is_relieved_lists_what_it_leaves(self):
        self.session('local_child', status='busy')
        said = self.cmd('release', '--dir', self.repo_path, '--session', 'local_root', '--handover')
        self.assertIn('OPEN local_child', said)
        self.assertIn('the next supervisor', said)
        self.assertEqual(self.bare('main', 'local_next').returncode, 0)

    def test_what_it_has_passes_to_the_root(self):
        self.acquire('marketing', 'local_mkt')
        self.session('local_mkt')
        self.session('local_child', os.path.join(self.repo_path, 'marketing'), status='busy')
        key, home = self.base['key'], os.path.join(self.home, '.claude')
        queue = os.path.join(home, 'state', 'ask-queue')
        os.makedirs(queue, exist_ok=True)
        ask = self.run_python_queue()
        path = ask(f'queue_path({self.repo_path!r})')
        rows = [{'id': 'q1', 'question': 'one?', 'status': 'open', 'project': self.repo_path, 'subproject': 'marketing'},
                {'id': 'q2', 'question': 'two?', 'status': 'asked', 'project': self.repo_path, 'subproject': 'marketing'},
                {'id': 'q3', 'question': 'old?', 'status': 'closed', 'project': self.repo_path, 'subproject': 'marketing'},
                {'id': 'q4', 'question': 'of another', 'status': 'open', 'project': self.repo_path, 'subproject': 'app-web'}]
        with open(path, 'w') as fh:
            fh.write(''.join(json.dumps(one) + '\n' for one in rows))
        sup = os.path.join(home, 'supervisor')
        later = time.time() + 3600
        for name, data in (('backlog', {'launch': {'kind': 'tercero', 'why': 'the printer answers on Monday', 'until': later}}),
                           ('holds', {'local_child': {'reason': 'a rule', 'until_epoch': later, 'until': 'x'}})):
            os.makedirs(os.path.join(sup, name), exist_ok=True)
            with open(os.path.join(sup, name, f'{key}--marketing.json'), 'w') as fh:
                json.dump(data, fh)
        said = self.cmd('release', '--dir', self.repo_path, '--session', 'local_mkt', '--subproject', 'marketing', '--handover')
        for part in ('QUESTION q1 open', 'QUESTION q2 asked', 'PARKED launch', 'HOLD local_child', 'OPEN local_child'):
            self.assertIn(part, said)
        for part in ('q3', 'q4'):
            self.assertNotIn(part, said)
        with open(path) as fh:
            scopes = {one['id']: one['subproject'] for one in map(json.loads, fh)}
        self.assertEqual(scopes, {'q1': None, 'q2': None, 'q3': 'marketing', 'q4': 'app-web'})
        with open(os.path.join(sup, 'backlog', f'{key}.json')) as fh:
            self.assertIn('launch', json.load(fh))
        with open(os.path.join(sup, 'holds', f'{key}.json')) as fh:
            self.assertIn('local_child', json.load(fh))
        self.assertFalse(os.path.exists(os.path.join(sup, 'locks', f'{key}--marketing.json')))
        self.assertIn('local_child', self.cmd('sessions', '--dir', self.repo_path))

    def run_python_queue(self):
        """Evaluate an expression of the ask-queue script of the synthetic machine."""
        from scripts.toolkit.tests.pieces.test_mission_cmd import ASK_QUEUE
        self.env.update(ASK_QUEUE_BIN=ASK_QUEUE)
        self.env.setdefault('ASK_QUEUE_DIR', os.path.join(self.home, '.claude', 'state', 'ask-queue'))
        code = ('import importlib.util as u, importlib.machinery as m, sys; l = m.SourceFileLoader("q", sys.argv[1]); '
                'q = u.module_from_spec(u.spec_from_loader("q", l)); l.exec_module(q); print(eval("q." + sys.argv[2]))')
        import subprocess, sys
        return lambda text: subprocess.run([sys.executable, '-c', code, ASK_QUEUE, text], env=self.env, capture_output=True,
                                           text=True, check=True).stdout.strip()
