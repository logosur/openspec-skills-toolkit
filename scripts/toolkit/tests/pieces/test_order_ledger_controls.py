"""A new control starts in one project, a refusal without a declared name holds nobody, and an installation under
observation is recorded before its first file."""
import json
import os
import subprocess
import sys
import tempfile
import shutil
import time
import unittest
from pathlib import Path

from scripts.toolkit import contracts
from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests import test_installer as installer
from scripts.toolkit.tests.pieces.test_order_ledger import EXPORT, OrdersBase
from scripts.toolkit.tests.pieces.test_supervised_skills_gate import LIB


class Rollout(OrdersBase):
    def acts(self, folder=None, name='order-ledger'):
        return self.lib('rollout', 'acts', name, folder or self.repo)

    def test_only_in_the_projects_of_the_list_until_proven(self):
        self.assertTrue(self.acts())
        self.assertFalse(self.acts(self.elsewhere))
        self.assertFalse(self.acts(name='another-control'))

    def test_no_list_acts_nowhere_and_a_damaged_one_where_it_last_did(self):
        self.assertTrue(self.acts())
        os.remove(os.path.join(self.config, 'acceptance.json'))
        self.assertFalse(self.acts())
        self.write(os.path.join(self.config, 'acceptance.json'), '{')
        self.assertTrue(self.acts())
        self.assertIn('cannot be read', self.orders('controls').stdout)

    def test_proven_acts_everywhere_also_when_the_list_is_gone_and_failed_does_not(self):
        self.say(EXPORT)
        self.fill()
        self.lib('rollout', 'prove', 'order-ledger', '1', 'use')
        check = {'id': 'use', 'due': int(time.time()) + 86400, 'what': 'seen'}
        self.accept(1, checks=[check])
        self.ledger_call('check_verdict', '1', 'use', False, 'critic')
        self.assertEqual((self.acts(), self.acts(self.elsewhere)), (True, False))
        self.accept(1, checks=[check])
        self.assertEqual(self.ledger_call('check_verdict', '1', 'use', True, 'critic'), '')
        os.remove(os.path.join(self.config, 'acceptance.json'))
        self.assertTrue(self.acts(self.elsewhere))
        states = self.state_file('controls.json')
        self.write(states, '{')
        self.assertTrue(self.acts(self.elsewhere), 'the copy before it')

    def test_an_installed_text_with_the_old_sentence_is_named_and_the_test_cannot_pass(self):
        rule = os.path.join(self.home, '.claude', 'rules', 'order.md')
        self.write(rule, '# rule\nAnswer the last thing he asked first.\n')
        self.acceptance(texts_against_the_order=['answer the last thing he asked first'])
        self.assertIn(f'{rule}:2', self.orders('controls').stdout)
        self.say(EXPORT)
        self.fill()
        self.lib('rollout', 'prove', 'order-ledger', '1', 'use')
        check = {'id': 'use', 'due': int(time.time()) + 86400, 'what': 'seen'}
        self.accept(1, checks=[check])
        self.assertIn(rule, self.ledger_call('check_verdict', '1', 'use', True, 'critic'))


class Refusals(OrdersBase):
    CODE = ('import sys; sys.path.insert(0, sys.argv[1]); from supervisor import child_skills, refusal\n'
            'name, text = sys.argv[2], sys.argv[3]\n'
            'print(child_skills._deny(refusal.refusal(name, text) if name else text))\n'
            'print(child_skills.with_reason("", refusal.refusal(name, text) if name else text))\n')

    def exits(self, name, text='no'):
        done = subprocess.run([sys.executable, '-c', self.CODE, LIB, name, text], capture_output=True, text=True,
                              env=self.env, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        return [bool(line.strip()) for line in done.stdout.split('\n')[:2]]

    def names(self, *names, suffix=''):
        path = os.path.join(self.home, '.claude', 'toolkit', 'declared-controls.json' + suffix)
        self.write(path, {'controls': list(names)} if names != ('{',) else '{')

    def test_a_declared_name_acts_and_a_plain_text_or_an_unknown_name_holds_nobody(self):
        self.names('session-roles')
        self.assertEqual(self.exits('session-roles'), [True, True])
        self.assertEqual(self.exits('made-up'), [False, False])
        self.assertEqual(self.exits(''), [False, False])
        self.assertIn('made-up', self.orders('controls').stdout)

    def test_with_neither_file_readable_every_named_refusal_acts(self):
        self.assertEqual(self.exits('made-up'), [True, True])
        self.names('{')
        self.assertEqual(self.exits('session-roles'), [True, True])
        self.assertIn('names', self.orders('controls').stdout)
        self.names('session-roles', suffix='.previous')
        self.assertEqual(self.exits('made-up'), [False, False])

    def test_every_control_is_declared_and_the_repository_has_no_new_refusal_of_its_own(self):
        from scripts.toolkit import guards
        self.assertEqual(guards.problems(REPO_ROOT), [])
        self.assertEqual({'order-ledger', 'session-roles', 'supervised-skills'} - set(guards.declared(contracts.load_all())),
                         set())


class SearchByForm(unittest.TestCase):
    """The test and the installer look for the forms the host takes as a refusal."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix='forms-'))
        self.addCleanup(shutil.rmtree, self.root, True)

    def problems(self, files, listed=None, contract=None):
        from scripts.toolkit import guards
        for rel, text in files.items():
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        list_file = self.root / guards.LISTED
        list_file.parent.mkdir(parents=True, exist_ok=True)
        list_file.write_text(json.dumps({'files': listed or {}}))
        if contract:
            path = self.root / 'global/contracts/piece.yaml'
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(contract))
        return guards.problems(self.root)

    def test_each_form_is_found_in_a_new_file(self):
        forms = {'global/hooks/a': 'print({"permissionDecision": "deny"})\n',
                 'global/scripts/lib/b.py': "out = {'permissionDecision': 'ask'}\n",
                 'global/scripts/lib/c.py': "out = {'decision': 'block', 'reason': r}\n",
                 'global/hooks/d': '#!/bin/sh\nexit 2\n', 'global/hooks/e': 'sys.exit(2)\n'}
        found = '\n'.join(self.problems(forms))
        for rel in forms:
            self.assertIn(rel, found)

    def test_a_listed_file_may_only_change_when_its_contract_says_so(self):
        from scripts.toolkit import guards
        old, new = "x = {'decision': 'block'}\n", "x = {'decision': 'block'}  # more\n"
        listed = {'global/hooks/a': guards.sha(old.encode())}
        self.assertEqual(self.problems({'global/hooks/a': old}, listed), [])
        self.assertIn('global/hooks/a', '\n'.join(self.problems({'global/hooks/a': new}, listed)))
        contract = {'piece': 'piece', 'dest': 'hooks/a', 'refuses': 'unchanged', 'refuses_digest': guards.sha(new.encode())}
        self.assertEqual(self.problems({'global/hooks/a': new}, listed, contract), [])

    def test_a_control_must_say_if_it_starts_in_one_project(self):
        contract = {'piece': 'piece', 'dest': 'hooks/a', 'controls': [{'name': 'new-control'}]}
        self.assertIn('new-control', '\n'.join(self.problems({}, {}, contract)))


class Installing(installer.Sandbox):
    def locked(self):
        self.write('supervisor/locks/demo-1.json', json.dumps({'session_id': 'local_x', 'checkout': str(self.tmp)}))

    def test_a_first_install_with_no_lock_needs_no_check_and_writes_the_names(self):
        code, out = self.run_cli('install')
        self.assertEqual(code, 0, out)
        names = json.loads((self.target / 'toolkit/declared-controls.json').read_text())['controls']
        self.assertIn('order-ledger', names)
        self.assertFalse((self.target / 'state/orders/observing.json').exists())

    def test_a_change_of_a_reloaded_text_names_its_check_or_installs_nothing(self):
        self.locked()
        code, out = self.run_cli('install')
        self.assertNotEqual(code, 0, out)
        self.assertIn('--proves', out)
        self.assertFalse((self.target / 'toolkit/installed.json').exists())
        code, out = self.run_cli('install', '--proves', '7:use')
        self.assertEqual(code, 0, out)
        record = json.loads((self.target / 'state/orders/observing.json').read_text())
        self.assertEqual(record['checks'], [{'order': '7', 'check': 'use'}])
        self.assertEqual(set(record['proven']), {'text', 'full'})
        self.assertTrue(record['files'])
        states = json.loads((self.target / 'state/orders/controls.json').read_text())
        self.assertEqual(states['order-ledger']['state'], 'proving')
        self.assertEqual(states['order-ledger']['check'], 'use')


if __name__ == '__main__':
    unittest.main()
