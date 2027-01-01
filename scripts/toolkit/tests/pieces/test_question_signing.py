"""Who signs a question that nothing can prove, how its text is written again, and what his later answer does (I18-I21), with the
real command and the real hook over a throw-away home."""
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
import unittest

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces import test_question_queue as queue

WATCH = '''
import json, sys
sys.path.insert(0, sys.argv[1])
from supervisor import askdue
project = {'kind': 'git', 'key': 'demo', 'name': 'project', 'checkout': sys.argv[2], 'common_dir': None}
print(json.dumps([askdue.sign_events(project), askdue.sign_events(project), askdue._changed_lines(project, None)]))
'''


class SigningBase(queue.QuestionBase):
    def root(self, hours_ago=0, **extra):
        self.write_lock('demo', self.project, heartbeat=queue.iso(hours_ago), session_id='cli-root', title='the root', **extra)

    def asks(self, *flags, agent='', **more):
        """The id of a datum that `agent` adds and nobody has signed."""
        done = self.put('--reason', 'datum', '--tried', 'looked in the notes', '--looked', self.rule, *flags, agent=agent, **more)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('nobody signed it', done.stderr)
        return done.stdout.strip()

    def item(self):
        return self.items()[0]

    def watch(self):
        done = subprocess.run([sys.executable, '-c', WATCH, str(REPO_ROOT / 'global/scripts/lib'), self.project], env=self.env,
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def refused(self, done, *told):
        self.assertEqual(done.returncode, 2, done.stdout)
        for one in told:
            self.assertIn(one, done.stderr)
        self.assertNotIn('signed', self.item())


class LostLineTest(SigningBase):
    """A line counts as told once it is out, whatever fails before."""
    BREAK = """
import sys
sys.path.insert(0, sys.argv.pop(1))
what = sys.argv.pop(1)
from supervisor import askdue, projects, providers
project = {'kind': 'git', 'key': 'demo', 'name': 'project', 'checkout': sys.argv[3], 'common_dir': None}
projects.resolve = lambda directory: project
def broken(*_, **__):
    raise OSError('synthetic')
if what == 'mark':
    module = providers.ask_queue_module()
    module.modify_item = broken
    providers.ask_queue_module = lambda: module
elif what == 'order':
    import time
    from supervisor import order_rows
    for ago in (20, 10):
        order_rows.add('demo', 'publish the page of the shop today', time.time() - ago)
elif what:
    setattr(askdue, what, broken)
from supervisor import cli
cli.main()
"""

    def wait(self, what='', **output):
        done = subprocess.run([sys.executable, '-c', self.BREAK, str(REPO_ROOT / 'global/scripts/lib'), what, 'wait', '--dir', self.project,
                               '--owner', 'cli-root', '--timeout', '3', '--interval', '0.5'], env=self.env, text=True, timeout=60,
                              **(output or {'capture_output': True}))
        if not output:
            self.assertNotIn('Traceback', done.stderr)
        return done.stdout

    def test_an_output_that_breaks_tells_nothing_and_the_next_wait_tells_all(self):
        due = self.asks(question='Which hour for the shop?')
        self.assertEqual(self.sign(due).returncode, 0)        # before the project has its root
        self.root()
        unsigned = self.asks(question='Which phone for the shop?')
        self.edit(order='publish it', order_proved=True)
        reader, writer = os.pipe()
        os.close(reader)
        try:
            self.wait('order', stdout=writer, stderr=subprocess.DEVNULL)
        finally:
            os.close(writer)
        self.assertFalse([one for one in self.items() if one.get('sign_told')])
        told, again = self.wait(), self.wait()
        for line in ('ORDER o-', f'ASKDUE sign late {unsigned} ', 'ASKDUE 1 '):
            with self.subTest(line):
                self.assertIn(line, told)
                self.assertNotIn(line, again)
        self.assertTrue([one for one in self.items() if one.get('sign_told')])

    def test_a_log_that_cannot_be_written_takes_no_signal_with_it(self):
        self.root()
        for name in ('wait-errors.log', 'askdue-errors.log'):
            os.makedirs(os.path.join(self.lock_home, name))
        for what in ('askdue_events', '_due_lines', 'mark'):
            with self.subTest(what):
                self.assertIn(f"{self.asks(question=f'Which hour for {what}?')} ", self.wait(what))

    def test_what_fails_afterwards_takes_no_signal_with_it(self):
        for what in ('askdue_events', '_due_lines', 'mark'):
            with self.subTest(what):
                self.root()
                item_id = self.asks(question=f'Which phone for {what}?')
                self.edit(order='publish it', order_proved=True)        # one that is marked once it is told
                self.assertIn(f'{item_id} ', self.wait(what))


class WhoSignsTest(SigningBase):
    def test_who_asks_does_not_sign_and_another_does(self):
        item_id = self.asks(agent='worker')
        self.refused(self.sign(item_id, agent='worker'), 'este mismo agente')
        self.refused(self.sign(item_id, agent=''), 'un subagente')
        self.assertEqual(self.sign(item_id, agent='another').returncode, 0)
        self.assertEqual(self.item()['signed']['agent'], 'another')

    def test_a_signature_that_no_hook_saw_is_none(self):
        item_id = self.asks()
        done = self.run_cli('sign', item_id, '--why', 'the other agent signed it, agent_id=another')
        self.refused(done, 'ningún control vio quién la firma')
        self.seen('sign', 'q20270101-other1', agent='another')          # one for another item
        self.refused(self.run_cli('sign', item_id, '--why', 'nobody can determine it'), 'ningún control')

    def test_two_agents_at_once_are_nobody(self):
        item_id = self.asks(agent='worker')
        self.seen('sign', item_id, '--why', 'nobody here can determine it', agent='another')
        self.refused(self.sign(item_id, agent='worker'), 'ningún control vio')

    def test_an_item_added_out_of_sight_says_so(self):
        done = self.run_cli('add', '--project', self.project, '--question', 'Which phone?', '--default', 'Not done', '--why', 'w',
                            '--blocks', 'b', '--reason', 'datum', '--tried', 'looked in the notes', '--looked', self.rule)
        self.refused(self.sign(done.stdout.strip()), 'no consta quién la registró')

    def test_it_says_why_and_shows_the_whole_item_and_the_criterion(self):
        item_id = self.asks()
        shown = self.run_cli('sign', item_id)
        self.assertEqual(shown.returncode, 0)
        for part in ('Which phone goes on the page?', 'looked in the notes', self.rule, 'El miedo a hacerlo mal no es motivo'):
            self.assertIn(part, shown.stdout)
        self.refused(self.sign(item_id, why='no'), '--why')

    def test_with_a_root_the_root_signs(self):
        self.root()
        item_id = self.asks(agent='worker')
        self.refused(self.sign(item_id, agent='another'), 'the root')
        self.assertEqual(self.sign(item_id, agent='', session='cli-root').returncode, 0)

    def test_the_root_does_not_sign_its_own(self):
        self.env['CLAUDE_CODE_SESSION_ID'] = 'cli-root'
        self.root()
        command = ('add', '--project', self.project, '--question', 'Which phone?', '--default', 'Not done', '--why', 'w', '--blocks',
                   'b', '--reason', 'datum', '--tried', 'looked in the notes', '--looked', self.rule)
        self.seen(*command, session='cli-root')
        item_id = self.run_cli(*command).stdout.strip()
        self.refused(self.sign(item_id, agent='', session='cli-root'), 'no quien pregunta')
        self.assertEqual(self.sign(item_id, agent='another', session='cli-root').returncode, 0)

    def test_the_root_dies_with_two_unsigned_items(self):
        self.root()
        items = [self.asks(question=f'Which {one} goes on the page?', agent='worker') for one in ('phone', 'name')]
        for one in items:
            self.refused(self.sign(one, agent='another'), 'the root')
        self.root(hours_ago=48)
        for one in items:
            self.assertEqual(self.sign(one, agent='another').returncode, 0)
        self.assertEqual(len([i for i in self.items() if i.get('signed')]), 2)

    def test_a_root_asleep_by_order_lets_another_sign(self):
        self.root()
        item_id = self.asks(agent='worker')
        os.makedirs(os.path.join(self.project, '.claude', 'toolkit-override'))
        with open(os.path.join(self.project, '.claude', 'toolkit-override', 'supervision.json'), 'w') as fh:
            json.dump({'asleep': ['*']}, fh)
        done = self.sign(item_id, agent='another')
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_a_signature_does_not_cover_another_text(self):
        item_id = self.asks()
        self.sign(item_id)
        self.assertEqual(self.run_cli('reword', item_id, '--question', 'Which phone do the clients call?').returncode, 0)
        item = self.item()
        self.assertEqual((item['question'], item['former_texts'][0]['question']),
                         ('Which phone do the clients call?', 'Which phone goes on the page?'))
        self.assertNotIn('signed', item)
        self.assertEqual(self.run_cli('asked', item_id).returncode, 2)
        self.assertEqual(self.run_cli('reword', item_id, '--question', 'Which of the queued jobs goes first in the queue?').returncode, 2)

    def test_who_writes_it_again_does_not_sign_it(self):
        item_id = self.asks(agent='worker')
        command = ('reword', item_id, '--question', 'Which phone do the clients call?')
        self.seen(*command, agent='another')
        self.run_cli(*command)
        self.refused(self.sign(item_id, agent='another'), 'este mismo agente')
        self.assertEqual(self.sign(item_id, agent='third').returncode, 0)


class WatcherTest(SigningBase):
    def test_the_root_is_told_the_same_round_and_after_an_hour_first_with_its_age(self):
        fresh, old = self.asks(question='First?'), self.asks(question='Second?')
        (one, two), again, _ = self.watch()
        self.assertIn(f'ASKDUE sign {fresh} (', one)
        self.assertIn(f'ASKDUE sign {old} (', two)
        self.assertEqual(again, [])
        path = os.path.join(self.state, next(n for n in os.listdir(self.state) if n.endswith('.jsonl')))
        with open(path) as fh:
            rows = [json.loads(line) for line in fh]
        rows[1]['ts'] = (datetime.now(timezone.utc) - timedelta(minutes=61)).isoformat()
        with open(path, 'w') as fh:
            fh.writelines(json.dumps(row) + '\n' for row in rows)
        late = self.watch()[0]
        self.assertEqual(len(late), 1)
        self.assertIn(f'ASKDUE sign late {old} (1 h sin firma', late[0])

    def test_one_that_blocks_an_order_of_his_waits_one_round(self):
        self.talk(self.typed('Publish it today, with the phone on it'))
        item_id = self.asks('--order', 'Publish it today, with the phone on it')
        self.assertEqual(self.listing('--due', '--project', self.project), [])
        lines = self.watch()[0]
        self.assertIn('bloquea una orden suya', lines[0])
        self.assertEqual([i['id'] for i in self.listing('--due', '--project', self.project)], [item_id])

    def test_an_order_that_he_did_not_give_does_not_skip_the_signature(self):
        self.asks('--order', 'words that nobody can find')
        self.watch()
        self.assertEqual(self.listing('--due', '--project', self.project), [])


class AnswerTest(SigningBase):
    def test_his_later_answer_replaces_the_default_and_is_told(self):
        item_id = self.asks()
        self.run_cli('close', item_id, '--note', 'the gap was left')
        self.assertEqual(self.answer(item_id, '611 111 111').returncode, 0)
        item = self.item()
        self.assertEqual((item['status'], item['answer'], item['formerly'][0]['note']), ('answered', '611 111 111', 'the gap was left'))
        self.assertTrue(item['formerly'][0]['closed_ts'])
        changed = self.watch()[2]
        self.assertEqual(len(changed), 1)
        self.assertIn('deshazlo', changed[0])
        self.assertEqual(self.watch()[2], [])

    def test_the_same_answer_twice_is_one(self):
        item_id = self.asks()
        for _ in range(2):
            self.answer(item_id, 'yes')
        self.assertNotIn('formerly', self.item())

    def test_ask_me_later_closes_nothing(self):
        item_id = self.asks()
        self.assertEqual(self.answer(item_id, 'Preguntarme más tarde').returncode, 2)
        self.assertEqual(self.item()['status'], 'open')


if __name__ == '__main__':
    unittest.main()
