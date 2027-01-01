"""A question stored as blocking nothing while some work says that it waits for it is refused: it would never be due, and a
step that only the developer can give would stay out of sight (change supervision-hierarchy)."""
import json
import os
import subprocess
import sys
import unittest

from scripts.toolkit.tests.pieces import test_ask_queue
from scripts.toolkit.tests.pieces.test_question_queue import QuestionBase

QUESTION = 'Which phone goes on the page?'


class BlocksTest(QuestionBase):
    def setUp(self):
        super().setUp()
        self.env['SUPERVISOR_LOCK_HOME'] = self.home = os.path.join(self.tmp, 'supervisor')
        self.run_plain(['git', 'init', '-q', self.project])

    def mission(self, name='m-a', key=None, **fields):
        key = key or self.project_key()
        folder = os.path.join(self.home, 'missions', key)
        os.makedirs(folder, exist_ok=True)
        rec = {'version': 1, 'id': name, 'key': key, 'goal': 'The contact page', 'state': 'open', 'wait': None,
               'remaining': None, **fields}
        with open(os.path.join(folder, name + '.json'), 'w') as fh:
            fh.write(json.dumps(rec))
        return os.path.join(folder, name + '.json')

    def project_key(self):
        code = ('import sys; sys.path.insert(0, sys.argv[1]); from supervisor import projects; '
                'print(projects.resolve(sys.argv[2])["key"])')
        lib = os.path.join(os.path.dirname(test_ask_queue.SCRIPT), 'lib')
        return self.run_plain([sys.executable, '-c', code, lib, self.project])

    def run_plain(self, command):
        done = subprocess.run(command, env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def tasks(self, line, name='contact'):
        folder = os.path.join(self.project, 'openspec', 'changes', name)
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, 'tasks.md'), 'w') as fh:
            fh.write('# Tasks\n\n' + line + '\n')

    def add(self, blocks='nada', *flags):
        return self.run_cli('add', '--project', self.project, '--question', QUESTION, '--default', 'leave the gap', '--why',
                            'only he knows it', '--blocks', blocks, *flags)

    def refused(self, done, name):
        self.assertEqual((done.returncode, done.stdout), (2, ''), done.stderr)
        self.assertIn('--blocks', done.stderr)
        self.assertIn(name, done.stderr)
        self.assertNotIn('Traceback', done.stderr)

    def test_a_mission_that_waits_for_it(self):
        for fields in ({'wait': {'kind': 'third', 'id': 'ask:contact-phone', 'until': None}}, {'goal': f'The page. {QUESTION}'},
                       {'state': 'done', 'remaining': [{'who': 'ask:contact-phone', 'what': 'proofs'}]}):
            self.mission(**fields)
            for blocks in ('nada', 'nothing yet', ''):
                self.refused(self.add(blocks, '--key', 'contact-phone'), 'm-a')
            self.assertEqual(self.items(), [])
        self.assertEqual(self.add('the contact page', '--key', 'contact-phone').returncode, 0)
        self.assertEqual(len(self.items()), 1)

    def test_an_item_already_stored_does_not_stop_blocking(self):
        item = self.add('the contact page').stdout.strip()
        self.mission(remaining=[{'who': f'ask:{item}', 'what': 'proofs'}], state='done')
        self.refused(self.add(), 'm-a')
        self.assertEqual(self.items()[0]['blocks'], 'the contact page')

    def test_an_open_task_that_waits_for_it(self):
        self.tasks('- [ ] 4.2 Put the phone (waits for ask:contact-phone)')
        self.refused(self.add('nada', '--key', 'contact-phone'), 'contact')
        self.tasks('- [x] 4.2 Put the phone (waits for ask:contact-phone)')
        self.assertEqual(self.add('nada', '--key', 'contact-phone').returncode, 0)

    def test_nobody_waits(self):
        self.mission('m-closed', state='closed', wait={'kind': 'third', 'id': 'ask:contact-phone'})
        self.mission('m-other', wait={'kind': 'third', 'id': 'ask:contact-phone-2'})
        self.mission('m-else', key='another-key', wait={'kind': 'third', 'id': 'ask:contact-phone'})
        self.tasks('- [ ] 4.2 Put the phone in the page of contact-phone-numbers')
        self.assertEqual(self.add('nada', '--key', 'contact-phone').returncode, 0)

    def test_a_damaged_record_hides_nothing_and_breaks_nothing(self):
        path = self.mission('m-bad')
        with open(path, 'w') as fh:
            fh.write('{"id": "m-bad", "wait": {"id": "ask:contact-ph')
        self.assertEqual(self.add('nada', '--key', 'contact-phone').returncode, 0)
        with open(path, 'w') as fh:
            fh.write('{"id": "m-bad", "wait": {"id": "ask:contact-phone"')
        self.refused(self.add('nada', '--key', 'contact-phone'), 'm-bad')


if __name__ == '__main__':
    unittest.main()
