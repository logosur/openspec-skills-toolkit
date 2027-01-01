"""Orders of his that must stay in force: what is read, what counts as not met, who hears of it, and that an order rules over the machine."""
import contextlib
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..'))
LIB = os.path.join(ROOT, 'global', 'scripts', 'lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)
import helper_policy   # noqa: E402
import standing_orders   # noqa: E402

REPORTS_OFF = {'since': '2027-01-01', 'requires': 'reports sessions off', 'read': {'config': 'supervision', 'key': 'reports_sessions'},
               'expect': 'off'}


class StandingOrders(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.config, self.state = os.path.join(self.tmp, 'config'), os.path.join(self.tmp, 'approval')
        for folder in (self.config, self.state, os.path.join(self.tmp, 'home', 'locks')):
            os.makedirs(folder)
        self.env = {'CLAUDE_TOOLKIT_CONFIG_DIR': self.config, 'SUPERVISOR_LOCK_HOME': os.path.join(self.tmp, 'home'),
                    'RESUME_APPROVAL_STATE': self.state, 'TOOLKIT_MACHINE_RAM_GIB': '64', 'TOOLKIT_MACHINE_THREADS': '24'}
        patched = mock.patch.dict(os.environ, self.env)
        patched.start()
        self.addCleanup(patched.stop)

    def write(self, path, data):
        with open(path, 'w') as fh:
            json.dump(data, fh)
        return path

    def orders(self, *orders, **more):
        self.write(os.path.join(self.config, 'standing-orders.json'), dict(more, orders=list(orders)))

    def met(self, order):
        self.orders(order)
        return standing_orders.check()[0]['met']

    def test_an_order_rules_over_a_large_machine(self):
        self.assertTrue(helper_policy.decide('k', 'reports').on, 'with nothing written the size of the machine decides')
        self.orders(REPORTS_OFF)
        said = helper_policy.decide('k', 'reports')
        self.assertEqual((False, 'order'), (said.on, said.source))
        self.assertTrue(helper_policy.decide('k', 'closer').on, 'an order rules only what it names')

    def test_a_value_left_on_auto_or_changed_is_not_met(self):
        self.assertFalse(self.met(REPORTS_OFF))
        for value, met in (('on', False), ('auto', False), ('off', True)):
            self.write(os.path.join(self.config, 'supervision.json'), {'reports_sessions': value})
            self.assertEqual(met, self.met(REPORTS_OFF), value)

    def test_the_helpers_in_use_are_named(self):
        self.write(os.path.join(self.tmp, 'home', 'locks', 'proj.json'), {})
        order = {'since': '2027-01-01', 'requires': 'r', 'read': {'check': 'helpers_on', 'of': 'reports'}, 'expect': []}
        self.orders(order)
        self.assertEqual(['(una nueva)', 'proj'], standing_orders.check()[0]['found'])
        self.write(os.path.join(self.config, 'supervision.json'), {'reports_sessions': 'off'})
        self.assertTrue(self.met(order))

    def test_a_json_setting(self):
        path = self.write(os.path.join(self.tmp, 's.json'), {'a': {'b': ''}, 'n': 30, 'yes': True})
        for key, expect, met in (('a.b', '', True), ('n', 30, True), ('n', 36500, False), ('gone', '', False), ('yes', 1, False)):
            self.assertEqual(met, self.met({'since': '2027-01-01', 'read': {'json': path, 'key': key}, 'expect': expect}), key)
        self.assertFalse(self.met({'since': 'x', 'read': {'check': 'nonsense'}, 'expect': 0}), 'not known is not met')

    def test_questions_about_resumes(self):
        order = {'since': '2027-01-01', 'read': {'check': 'resume_questions'}, 'expect': 0}
        self.assertTrue(self.met(order))
        path, now = os.path.join(self.state, 'batches.json'), time.time()
        for batch, met in (({'status': 'answered', 'created': now - 90000}, True), ({'status': 'answered', 'created': now}, False),
                           ({'status': 'open', 'created': now - 90000}, False)):
            self.write(path, {'b': batch})
            self.assertEqual(met, self.met(order), batch)
        self.write(path, {'b': {'status': 'answered', 'created': now}})
        later = time.strftime('%Y-%m-%dT%H:%M', time.localtime(now + 120))
        self.assertTrue(self.met(dict(order, since=later)), 'what was asked before the order is not against it')

    def test_the_daily_check_and_its_signal(self):
        self.assertEqual([], standing_orders.daily())
        self.orders(REPORTS_OFF, signal_to=self.tmp)
        now = time.time()
        self.assertIn('ORDERUNMET 2027-01-01 reports sessions off', standing_orders.daily(now)[0])
        heard = []

        def announce(key, name, items, again, _now):
            heard.append(key)
            return [text for _, text in items]
        root = {'key': 'root', 'checkout': self.tmp, 'subproject': None}
        self.assertEqual(1, len(standing_orders.events(root, announce)))
        self.assertEqual([], standing_orders.events(dict(root, checkout='/elsewhere'), announce))
        self.assertEqual([], standing_orders.events(dict(root, subproject='x'), announce))
        self.assertEqual(['root'], heard)
        self.write(os.path.join(self.config, 'supervision.json'), {'reports_sessions': 'off'})
        self.assertEqual([], standing_orders.daily(now + 60), 'an unmet one is checked at every pass until it is met')
        self.assertEqual([], standing_orders.events(root, announce))
        self.write(os.path.join(self.config, 'supervision.json'), {'reports_sessions': 'on'})
        self.assertEqual([], standing_orders.daily(now + 3600), 'when all are met, once a day')
        self.assertEqual(1, len(standing_orders.daily(now + 90000)))

    def test_a_broken_or_emptied_list_does_not_pass_for_none(self):
        script = os.path.join(ROOT, 'global', 'scripts', 'standing-orders')
        path = os.path.join(self.config, 'standing-orders.json')

        def run():
            return subprocess.run([sys.executable, script, 'check'], capture_output=True, text=True)

        self.orders()
        self.assertEqual(0, run().returncode, 'a machine that never had a list')
        self.write(os.path.join(self.config, 'supervision.json'), {'reports_sessions': 'off'})
        self.orders(REPORTS_OFF, signal_to=self.tmp)
        self.assertEqual(0, run().returncode)
        for broken in ('{', '[]', '{"orders": []}', None):
            with self.subTest(broken=broken):
                if broken is None:
                    os.remove(path)
                else:
                    pathlib.Path(path).write_text(broken)
                done = run()
                self.assertEqual(1, done.returncode, done.stdout)
                self.assertIn('ORDERUNMET', done.stdout)
                self.assertTrue(standing_orders.daily(), 'the root hears of it at the next pass')
                self.assertEqual(os.path.realpath(self.tmp), standing_orders.signal_to())
                self.assertFalse(helper_policy.decide('k', 'reports').on, 'and the order still rules')
        self.orders(signal_to=self.tmp, retired=[dict(REPORTS_OFF, why='he lifted it')])
        self.assertEqual((0, 'no standing orders listed\n'), (run().returncode, run().stdout))

    def test_a_damaged_config_is_not_read_as_the_default_in_force(self):
        order = {'since': '2027-01-01', 'read': {'config': 'heavy-job', 'key': 'default_slots'}, 'expect': 'auto'}
        pathlib.Path(self.config, 'heavy-job.json').write_text('{')
        self.assertFalse(self.met(order))

    def test_nothing_refused_or_paused_is_down_to_be_woken(self):
        order = {'since': '2027-01-01', 'read': {'check': 'held_resumable'}, 'expect': []}
        self.assertTrue(self.met(order))
        self.write(os.path.join(self.state, 'approvals.json'), [{'target': 'local_no', 'decision': 'deny', 'at': time.time()}])
        self.assertTrue(self.met(order), 'refused and left alone')
        self.write(os.path.join(self.tmp, 'home', 'revive.json'),
                   {'p': {'session': 'local_no', 'kind': 'project', 'planned_at': time.time()}})
        self.orders(order)
        self.assertEqual(['local_no'], standing_orders.check()[0]['found'])

    def test_the_command(self):
        script = os.path.join(ROOT, 'global', 'scripts', 'standing-orders')
        self.orders(REPORTS_OFF)
        self.assertEqual(1, subprocess.run([sys.executable, script, 'check'], capture_output=True).returncode)
        self.write(os.path.join(self.config, 'supervision.json'), {'reports_sessions': 'off'})
        done = subprocess.run([sys.executable, script, 'check'], capture_output=True, text=True)
        self.assertEqual((0, 'OK 2027-01-01 reports sessions off\n'), (done.returncode, done.stdout))

    def test_the_installer_names_what_is_not_in_force(self):
        from scripts.toolkit import cli
        target = pathlib.Path(self.tmp, 'claude')
        (target / 'toolkit').mkdir(parents=True)
        os.symlink(os.path.join(ROOT, 'global', 'scripts'), target / 'scripts')
        os.symlink(self.config, target / 'toolkit' / 'config')
        self.orders(REPORTS_OFF)
        plan = types.SimpleNamespace(target=target, configs={'standing-orders': {'orders': [REPORTS_OFF]}})
        for value, said in (('on', 'WARN ORDERUNMET 2027-01-01'), ('off', 'every standing order is in force')):
            self.write(os.path.join(self.config, 'supervision.json'), {'reports_sessions': value})
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                cli.report_standing_orders(plan)
            self.assertIn(said, out.getvalue())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.report_standing_orders(types.SimpleNamespace(target=target, configs={}))
        self.assertEqual('', out.getvalue())


if __name__ == '__main__':
    unittest.main()
