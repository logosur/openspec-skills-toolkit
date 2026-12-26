"""Closing sessions are off on a low-performance machine unless the developer asks for them (lib/closer_policy.py,
lib/supervisor/closer_switch.py): what decides it, the command that changes it, and that while they are off nothing
registers, opens, waits for, renames or wakes one, and the supervisor closes the sessions itself.

Everything runs in the synthetic home of the child-skills tests; the machine measures come from the environment."""
import importlib.util
import json
import os
import subprocess
import sys
import time
import unittest
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces.test_supervised_skills_gate import ENTRY, LIB, SkillsBase

WEAK = {'TOOLKIT_MACHINE_RAM_GIB': '15.3', 'TOOLKIT_MACHINE_THREADS': '8'}
STRONG = {'TOOLKIT_MACHINE_RAM_GIB': '64', 'TOOLKIT_MACHINE_THREADS': '32'}
TITLE = 'Cierre de sesiones de demo'
START = 'mcp__ccd_session__start_session'


def policy(config=None):
    """The module, with `config` as the supervision config."""
    with mock.patch.object(sys, 'path', [LIB, *sys.path]):
        spec = importlib.util.spec_from_file_location('closer_policy_test', os.path.join(LIB, 'closer_policy.py'))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    mod.load_checked = lambda piece, defaults: dict(defaults, **(config or {}))
    return mod


class PolicyTest(unittest.TestCase):
    def on(self, ram, threads, config=None, key=None):
        with mock.patch.dict(os.environ, {'TOOLKIT_MACHINE_RAM_GIB': ram, 'TOOLKIT_MACHINE_THREADS': threads}):
            return policy(config).decide(key).on

    def test_either_measure_at_its_threshold_turns_them_off_and_an_unknown_one_does_not_count(self):
        for ram, threads, expected in (('64', '32', True), ('16', '32', False), ('16.5', '9', True), ('64', '8', False),
                                       ('15.3', 'unknown', False), ('unknown', '8', False), ('unknown', '32', True),
                                       ('64', 'unknown', True), ('unknown', 'unknown', True)):
            self.assertEqual(self.on(ram, threads), expected, (ram, threads))

    def test_the_config_settles_it_or_moves_the_thresholds(self):
        self.assertTrue(self.on('8', '4', {'closer_sessions': 'on'}))
        self.assertFalse(self.on('64', '32', {'closer_sessions': 'off'}))
        self.assertFalse(self.on('8', '4', {'closer_sessions': 'perhaps'}))      # any other word is `auto`
        self.assertTrue(self.on('15.3', '8', {'closer_weak_ram_gib': 8, 'closer_weak_threads': 4}))
        self.assertFalse(self.on('64', '16', {'closer_weak_threads': 16}))
        self.assertTrue(self.on('8', '4', {'closer_weak_ram_gib': 0, 'closer_weak_threads': 0}))

    def test_the_real_machine_is_measured(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith('TOOLKIT_MACHINE_')}
        with mock.patch.dict(os.environ, env, clear=True):
            mod = policy()
            self.assertEqual(mod.threads(), os.cpu_count())
            if os.path.exists('/proc/meminfo'):
                self.assertGreater(mod.ram_gib(), 0.1)

    def test_the_public_config_and_the_defaults_of_both_readers_agree(self):
        with open(REPO_ROOT / 'global/config/supervision.json') as fh:
            shipped = json.load(fh)
        defaults = policy().DEFAULTS
        self.assertEqual({k: shipped[k] for k in defaults}, defaults)
        out = subprocess.run([sys.executable, '-c', 'import json; from supervisor import settings; '
                              'print(json.dumps(settings.DEFAULTS))'], capture_output=True, text=True, cwd=LIB, check=True)
        self.assertEqual({k: json.loads(out.stdout)[k] for k in defaults}, defaults)


class CloserBase(SkillsBase):
    def setUp(self):
        super().setUp()
        self.env.update(STRONG)
        self.session('cli-closer', 'local_closer', self.repo, title=TITLE)
        self.session('cli-a', 'local_a', self.repo, pid=os.getpid(), status='busy')      # at work: nothing to close yet
        with open(self.lock_file) as fh:
            self.key = json.load(fh)['key']

    def tearDown(self):
        self.assertEqual(self.errors(), '')        # nothing here may pass because a control failed open

    def weak(self):
        self.env.update(WEAK)

    def registered(self):
        with open(self.lock_file) as fh:
            return json.load(fh).get('closer')

    def beat(self, *args):
        return self.lock_cli('beat', '--dir', self.repo, '--session', 'local_sup', *args)

    def typed(self, minutes_ago=1, human=True):
        """The transcript of the supervisor's session, whose last message he typed (or a notice wrote)."""
        stamp = time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(time.time() - minutes_ago * 60))
        text = 'activa la sesión de cierre' if human else '<task-notification> done'
        record = {'type': 'user', 'timestamp': stamp, 'message': {'role': 'user', 'content': [{'type': 'text', 'text': text}]}}
        if human:
            record['origin'] = {'kind': 'human'}
        self.write(os.path.join(self.tmp, 'projects', 'slug', 'cli-sup.jsonl'), json.dumps(record) + '\n')
        self.env['CLAUDE_CODE_SESSION_ID'] = 'cli-sup'

    def closer(self, *args):
        return self.lock_cli('closer', *args, '--dir', self.repo, '--session', 'local_sup')

    def order(self, what):
        self.typed()
        done = self.closer(what, '--order', 'su orden')
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def ask(self, expression):
        """What an expression over the supervision package and this lock (`lock`) gives, as JSON."""
        code = ('import json, sys; from supervisor import (census, closable, closing, lock as lock_mod, projects, rc, '
                'recycle, recycle_apply, revival, titles); '
                f'lock = json.load(open({self.lock_file!r})); project = projects.resolve({self.repo!r}); '
                f'print(json.dumps({expression}))')
        done = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, timeout=60, cwd=LIB, env=self.env)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)


class CommandTest(CloserBase):
    def test_status_says_which_one_holds_and_why(self):
        self.assertIn(f'CLOSER ON {self.key} by=machine', self.closer().stdout)
        self.weak()
        out = self.closer('status').stdout
        self.assertIn(f'CLOSER OFF {self.key} by=machine', out)
        self.assertIn('15.3 GiB of RAM', out)
        self.assertIn('8 CPU threads', out)
        self.supervision(closer_sessions='on')
        self.assertIn(f'CLOSER ON {self.key} by=config', self.closer().stdout)

    def test_only_his_order_typed_in_that_session_switches_them(self):
        self.weak()
        for prepare, args, code, words in (
                (lambda: None, ('on',), 2, '--order is required'),
                (lambda: None, ('on', '--order', 'x'), 3, 'REFUSED'),                                    # no session id
                (lambda: self.typed(human=False), ('on', '--order', 'x'), 3, 'nothing was changed'),    # a notice
                (lambda: self.typed(minutes_ago=300), ('on', '--order', 'x'), 3, 'nothing was changed')):
            prepare()
            done = self.closer(*args)
            self.assertEqual((done.returncode, words in done.stderr), (code, True), done.stderr)
            self.assertIn('CLOSER OFF', self.closer().stdout)
        out = self.order('on')
        self.assertIn(f'CLOSER ON {self.key} by=order', out)
        self.assertIn(TITLE, out)                      # the next step names the title to open it with
        self.assertIn('--closer <its id>', out)
        self.assertEqual(self.beat('--closer', 'local_closer').returncode, 0)
        out = self.order('off')
        self.assertIn(f'CLOSER OFF {self.key} by=order', out)
        self.assertIn('local_closer', out)
        self.assertIn('--closer none', out)

    def test_an_order_is_of_one_supervision_and_beats_the_config(self):
        self.supervision(closer_sessions='off')
        self.order('on')
        self.assertIn('CLOSER ON', self.closer().stdout)
        other = self.lock_cli('closer', '--dir', self.elsewhere, '--session', 'local_sup').stdout
        self.assertIn('by=config', other)
        self.assertIn('CLOSER OFF', other)
        self.write(os.path.join(self.sup, 'closers', self.key + '.json'), 'not json')
        self.assertIn('by=config', self.closer().stdout)     # an unreadable order is no order


class OffTest(CloserBase):
    def test_a_closing_session_is_not_registered_and_the_beat_still_counts(self):
        self.weak()
        done = self.beat('--closer', 'local_closer', '--round', '7')
        self.assertEqual(done.returncode, 10)
        self.assertIn(f'CLOSER OFF {self.key}', done.stderr)
        self.assertIsNone(self.registered())
        with open(self.lock_file) as fh:
            self.assertEqual(json.load(fh)['round'], 7)
        self.assertNotIn('CLOSER', self.beat().stderr)       # nothing nags about the one that is missing
        self.env.update(STRONG)
        self.assertEqual(self.beat('--closer', 'local_closer').returncode, 0)
        self.assertEqual(self.registered(), 'local_closer')

    def test_a_leftover_one_is_told_to_the_supervisor_until_it_is_unregistered(self):
        self.lock(closer='local_closer')
        self.assertNotIn('CLOSER', self.beat().stderr)
        self.weak()
        done = self.beat()
        self.assertEqual(done.returncode, 0)
        self.assertIn('local_closer sigue registrada', done.stderr)
        self.assertEqual(self.beat('--closer', 'none').returncode, 0)
        self.assertIsNone(self.registered())
        self.assertNotIn('CLOSER', self.beat().stderr)

    def test_its_watcher_ends_at_once_and_does_not_ask_to_be_armed_again(self):
        self.lock(closer='local_closer')
        wait = ('wait-closer', '--dir', self.repo, '--session', 'local_closer', '--timeout', '1', '--interval', '1')
        self.assertIn('TIMEOUT', self.lock_cli(*wait).stdout)
        self.weak()
        done = self.lock_cli(*wait)
        self.assertEqual(done.returncode, 0)
        self.assertIn(f'CLOSER OFF {self.key}', done.stdout)
        self.assertIn('sin armar ningún vigilante', done.stdout)

    def test_a_watcher_already_waiting_notices_the_order_that_turns_them_off(self):
        self.lock(closer='local_closer')
        waiting = subprocess.Popen([sys.executable, ENTRY, 'wait-closer', '--dir', self.repo, '--session', 'local_closer',
                                    '--timeout', '40', '--interval', '1'], stdout=subprocess.PIPE, text=True, env=self.env)
        self.addCleanup(waiting.kill)
        time.sleep(2)
        self.assertIsNone(waiting.poll())
        self.order('off')
        self.assertIn('CLOSER OFF', waiting.communicate(timeout=30)[0])

    def test_its_turn_ends_without_a_watcher_and_its_texts_say_so(self):
        self.lock(closer='local_closer')
        self.load('supervisa-sesiones', session='cli-closer')
        self.assertIn('wait-closer', self.stop(session='cli-closer'))
        self.assertNotIn('desactivadas', self.start(session='cli-closer'))
        self.weak()
        self.assertIsNone(self.stop(session='cli-closer'))
        self.assertIn('Las sesiones de cierre están desactivadas en demo', self.start(session='cli-closer'))
        text = self.ask("recycle_apply.helper_text(lock, 'local_closer', 'closer')")
        self.assertIn('desactivadas', text)
        self.assertNotIn('wait-closer', text)

    def test_the_finished_sessions_and_the_leftover_one_are_the_supervisors(self):
        self.lock(closer='local_closer')
        old = {'lastActivityAt': int((time.time() - 7200) * 1000)}
        self.session('cli-closer', 'local_closer', self.repo, title=TITLE, app=old, pid=os.getpid(), status='idle')
        report = "[e['id'] for e in closable.closable_report(project, lock)[0]]"
        opened = "[r['id'] for r in census.open_sessions(project, lock)]"
        attending = 'closing.closer_attending(lock)'
        self.assertNotIn('local_closer', self.ask(report))
        self.assertNotIn('local_closer', self.ask(opened))
        self.assertTrue(self.ask(attending))
        self.weak()
        self.assertIn('local_closer', self.ask(report))
        self.assertIn('local_closer', self.ask(opened))
        self.assertFalse(self.ask(attending))

    def test_nothing_renames_recycles_or_restores_the_leftover_one(self):
        self.lock(closer='local_closer')
        roles = '[role for role, _, _ in titles.expected_titles(lock)]'
        covered = 'str(rc.sessions_of(lock, titles.app_records()))'
        self.assertIn('closer', self.ask(roles))
        self.assertIn('local_closer', self.ask(covered))
        self.weak()
        self.assertNotIn('closer', self.ask(roles))
        self.assertNotIn('local_closer', self.ask(covered))


class OpenGateTest(CloserBase):
    def setUp(self):
        super().setUp()
        self.load('supervisa-sesiones', 'multiagente')

    def opens(self, title=TITLE, session='cli-sup', **extra):
        return self.tool(START, session=session, tool_input={'title': title, 'prompt': 'x'}, **extra)

    def test_nobody_opens_one_while_they_are_off(self):
        self.assertIsNone(self.opens())
        self.weak()
        for session in ('cli-sup', 'cli-a'):
            reason = self.opens(session=session)
            self.assertIn('Las sesiones de cierre están desactivadas en demo', reason)
            self.assertIn('supervisor-lock closer on --order', reason)
        self.assertIsNone(self.opens('Preguntas de la supervisión de demo'))
        self.assertIsNone(self.opens('Arregla el cierre de la caja'))
        self.assertIsNone(self.opens(cwd=self.elsewhere, session='cli-elsewhere'))    # no supervision there
        self.order('on')
        self.assertIsNone(self.opens())


if __name__ == '__main__':
    unittest.main()
