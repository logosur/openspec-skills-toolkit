"""The message of a stopped supervisor and the notices to the owner (R4, R6; design D5, D6). Functions of their
arguments."""
import importlib
import unittest

from scripts.toolkit.tests.pieces.test_work_role import library

NOW = 2_000_000_000.0
MARKER = '[wake]'


def module(name):
    return importlib.import_module(f'{library().__name__}.{name}')


def attempt(**saved):
    base = {'open_order': 'python3 build.py', 'commands': ['sh watch.sh'], 'helpers': ['census helper'],
            'git_open': ['MERGE_HEAD in /repo/main'], 'changed': {'/repo/main': ['a.py', 'b.py']}, 'notices': [],
            'alarms': ['session beta: no step for 20 min']}
    return {'id': 'r-1-1', 'session': 'local_a', 'project': '/repo/main', 'at': NOW, 'last_step': NOW - 20 * 60,
            'nth': 1, 'saved': dict(base, **saved)}


class MessageTest(unittest.TestCase):
    def setUp(self):
        self.texts = module('recovery.texts')

    def test_what_it_says(self):
        text = self.texts.message(attempt(), NOW, MARKER)
        self.assertTrue(text.startswith(MARKER))
        for part in ('The recovery task stopped your turn, not the developer', '20 min', 'python3 build.py',
                     'sh watch.sh', 'census helper', 'MERGE_HEAD in /repo/main', 'a.py', 'session beta',
                     'take a census', 'set your watcher', 'supervisor-lock recover --show r-1-1'):
            with self.subTest(part):
                self.assertIn(part, text)

    def test_nothing_running_says_nothing_of_it(self):
        text = self.texts.message(attempt(open_order=None, commands=[], helpers=[], git_open=[], changed={},
                                          alarms=[]), NOW, MARKER)
        self.assertNotIn('Running', text)
        self.assertNotIn('Git left open', text)

    def test_forty_things_fit_and_the_rest_is_counted(self):
        many = [f'command number {at} with a long enough line to fill the message up quickly' for at in range(40)]
        text = self.texts.message(attempt(commands=many), NOW, MARKER)
        self.assertLessEqual(len(text), 2500)
        self.assertRegex(text, r'and \d+ more')
        self.assertIn('supervisor-lock recover --show r-1-1', text)
        self.assertIn('set your watcher', text)

    def test_show_gives_everything(self):
        many = [f'command {at}' for at in range(40)]
        self.assertIn('command 39', self.texts.show(attempt(commands=many), NOW, MARKER))


class NoticeTest(unittest.TestCase):
    def setUp(self):
        self.texts = module('recovery.texts')

    def test_each_outcome_says_what_happened(self):
        for what, part in (('still', 'has not moved'), ('no-result', 'no result'), ('not-executed', 'did not stop'),
                           ('not-stopped', 'could not be stopped'), ('unknown', 'could not be told'),
                           ('false-stop', 'was working'), ('held', 'waits'), ('budget', 'no more attempts'),
                           ('person', 'waits for you'), ('act-too-long', 'git push'), ('unreadable', 'could not be read'),
                           ('late', 'not proven'), ('second', 'second time'), ('third', 'find the cause')):
            with self.subTest(what):
                title, text = self.texts.notice(what, 'alpha', {'command': 'git push', 'cause': 'pause',
                                                                'minutes': 45})
                self.assertIn('alpha', title)
                self.assertIn(part, text)

    def test_the_project_is_named_by_its_folder(self):
        title, _ = self.texts.notice('still', '/srv/repo/alpha', {})
        self.assertTrue(title.endswith('alpha'))
        self.assertNotIn('/', title)


if __name__ == '__main__':
    unittest.main()
