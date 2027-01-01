"""How a piece tells the developer something (change notice-center, D10 to D12): the client and the stand-in."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..'))
SCRIPTS = os.path.join(REPO, 'global', 'scripts')
if os.path.join(SCRIPTS, 'lib') not in sys.path:
    sys.path.insert(0, os.path.join(SCRIPTS, 'lib'))

import notice_client  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='notice-client-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.sent = os.path.join(self.tmp, 'sent')
        self.sender = self.program('notify-send', f'for a; do printf "%s|" "$a"; done >> {self.sent}; echo >> {self.sent}; echo 7')
        env = {'PATH': f'{self.tmp}:/usr/bin:/bin', 'HOME': self.tmp, 'NOTICES_HOME': os.path.join(self.tmp, 'state'),
               'NOTICES_NOTIFY_SEND': self.sender, 'CLAUDE_TOOLKIT_CONFIG_DIR': self.tmp}
        patch = mock.patch.dict(os.environ, env, clear=True)
        patch.start()
        self.addCleanup(patch.stop)

    def program(self, name, body):
        path = os.path.join(self.tmp, name)
        with open(path, 'w') as fh:
            fh.write(f'#!/bin/sh\n{body}\n')
        os.chmod(path, 0o755)
        return path

    def items(self):
        out = subprocess.run([sys.executable, notice_client.NOTICE, 'list', '--json'], capture_output=True, text=True).stdout
        return {i['key']: i for i in json.loads(out)}

    def lines(self):
        try:
            with open(self.sent) as fh:
                return fh.read().splitlines()
        except FileNotFoundError:
            return []


class WithTheModule(Base):
    def test_every_field_arrives(self):
        check = ['/x/tool', 'still']
        with open(os.path.join(self.tmp, 'notices.json'), 'w') as fh:
            json.dump({'checks': ['/x/tool still'], 'commands': ['/x/tool still']}, fh)
        self.assertTrue(notice_client.post('k', '--title', '-text', needs='hand:tried', severity='high', state='-s', detail='-d\nmore',
                                           options=[{'label': 'Sí', 'effect': 'e'}], action={'label': 'Go', 'argv': check}, check=check,
                                           project='/p', app='App', until=time.time() + 99))
        item = self.items()['k']
        self.assertEqual([item[f] for f in ('title', 'text', 'needs', 'severity', 'state', 'detail', 'project', 'app', 'check')],
                         ['--title', '-text', 'hand:tried', 'high', '-s', '-d\nmore', '/p', 'App', check])
        self.assertEqual((item['options'][0]['label'], item['action']['label']), ('Sí', 'Go'))

    def test_resolve(self):
        notice_client.post('a', 'T', 'x', until_resolved=True)
        notice_client.post('b', 'T', 'x', ttl=60)
        self.assertTrue(notice_client.resolve('a', 'none'))
        self.assertEqual(set(self.items()), {'b'})

    def test_it_never_raises(self):
        for command, text in ((['/nonexistent'], 'x'), (None, 'a\0b')):
            with mock.patch.object(notice_client, 'NOTICE', command[0] if command else notice_client.NOTICE), \
                    mock.patch.dict(os.environ, {'PATH': '/nonexistent'}):
                self.assertFalse(notice_client.post('k', 'T', text))

    def test_it_has_a_limit(self):
        slow = self.program('slow', 'exec sleep 20')
        with mock.patch.object(notice_client, 'NOTICE', slow), mock.patch.object(notice_client, 'LIMIT_S', 0.2), \
                mock.patch.dict(os.environ, {'PATH': '/nonexistent'}):
            self.assertFalse(notice_client.post('k', 'T', 'x'))

    def test_a_broken_center_never_swallows_a_notice(self):
        self.program('notify-send', f'echo "$*" > {self.tmp}/plain')
        with mock.patch.object(notice_client, 'NOTICE', self.program('broken', 'exit 1')), \
                mock.patch.dict(os.environ, {'PATH': self.tmp + ':' + os.environ['PATH']}):
            self.assertTrue(notice_client.post('k', 'T', 'x'))
        with open(f'{self.tmp}/plain', encoding='utf-8') as got:
            self.assertEqual(got.read().strip(), '-a Claude -u normal -- T x')

    def test_a_notifier_of_the_caller_gets_it_instead(self):
        own = self.program('own', f'echo "$#:$1:$2:$3" > {self.tmp}/own-got')
        with mock.patch.dict(os.environ, {'MY_NOTIFY': f'{own} extra'}):
            self.assertTrue(notice_client.post('k', 'T', 'x', instead='MY_NOTIFY'))
        with open(os.path.join(self.tmp, 'own-got')) as fh:
            self.assertEqual(fh.read(), '3:extra:T:x\n')
        for value in ('', '"'):
            with mock.patch.dict(os.environ, {'MY_NOTIFY': value}):
                self.assertFalse(notice_client.post('k', 'T', 'x', instead='MY_NOTIFY'))
        self.assertEqual(self.items(), {})


class WithoutTheModule(Base):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(notice_client, 'NOTICE', '/nonexistent/notice')
        patch.start()
        self.addCleanup(patch.stop)
        self.desktop(1)

    def desktop(self, number):
        self.program('gdbus', f"""echo "(':1.{number}',)" """)

    def tray(self):
        """A desktop that gives each notice a number, and keeps the ones that nobody replaces."""
        os.makedirs(f'{self.tmp}/tray')
        self.program('notify-send', f"""[ "$1" = -p ] || exit 1
if [ "$2" = -r ]; then id=$3; else id=7; until mkdir {self.tmp}/tray/$id 2>/dev/null; do id=$((id + 1)); done; sleep 0.1; fi
mkdir -p {self.tmp}/tray/$id; echo "$*" > {self.tmp}/tray/$id/text; echo $id""")
        return lambda: {n: open(f'{self.tmp}/tray/{n}/text').read().split(' -- ')[1].strip() for n in os.listdir(f'{self.tmp}/tray')}

    def test_an_ordinary_notice(self):
        self.assertTrue(notice_client.post('k', 'T', 'x', app='App'))
        self.assertTrue(notice_client.post('k', 'T', 'x', needs='hand:x', severity='high', action={'label': 'Go', 'argv': ['a', 'b c']}))
        self.assertEqual(self.lines(), ['-p|-a|App|-u|normal|--|T|x|', '-p|-r|7|-a|Claude|-u|critical|--|T|x', "Go: a 'b c'|"])
        self.assertTrue(notice_client.resolve('k'))

    def test_one_that_repeats_takes_its_own_place(self):
        tray = self.tray()
        for broken in ('/nonexistent/notice', self.program('broken', 'exit 1')):
            with mock.patch.object(notice_client, 'NOTICE', broken):
                for n in range(3):
                    self.assertTrue(notice_client.post('k', f'T{n}', 'x'))
                    self.assertTrue(notice_client.post('other', 'O', 'y'))
            self.assertEqual(tray(), {'7': 'T2 x', '8': 'O y'})

    def test_it_never_takes_the_place_of_another_one(self):
        tray = self.tray()
        notice_client.post('k', 'T', 'x')
        shutil.rmtree(f'{self.tmp}/tray/7')
        self.desktop(2)         # he logged in again, and the numbers begin again
        notice_client.post('other', 'O', 'y')
        notice_client.post('k', 'T', 'x')
        self.assertEqual(tray(), {'7': 'O y', '8': 'T x'})
        self.program('gdbus', 'exit 1')
        self.program('notify-send', f'echo "$*" >> {self.tmp}/plain')
        self.assertTrue(notice_client.post('k', 'T', 'x'))
        with open(f'{self.tmp}/plain', encoding='utf-8') as got:
            self.assertEqual(got.read().strip(), '-a Claude -u normal -- T x', 'nobody says which desktop it is')

    def test_two_at_once_are_one(self):
        tray = self.tray()
        both = [threading.Thread(target=notice_client.post, args=('k', f'T{n}', 'x')) for n in range(4)]
        for one in both:
            one.start()
        for one in both:
            one.join()
        self.assertEqual(list(tray()), ['7'])

    def test_a_number_that_cannot_be_is_forgotten(self):
        tray = self.tray()
        notice_client.post('k', 'T', 'x')
        (name,) = os.listdir(f'{self.tmp}/state/claude-plain-notices')
        with open(f'{self.tmp}/state/claude-plain-notices/{name}', 'w', encoding='ascii') as place:
            place.write('99999999999')
        for _ in range(3):
            notice_client.post('k', 'T', 'x')
        self.assertEqual(sorted(tray()), ['7', '8'])

    def test_an_old_notify_send_still_tells(self):
        self.program('notify-send', f'[ "$1" = -p ] && exit 1; echo "$*" >> {self.tmp}/plain')
        self.assertTrue(notice_client.post('k', 'T', 'x'))
        with open(f'{self.tmp}/plain', encoding='utf-8') as got:
            self.assertEqual(got.read().strip(), '-a Claude -u normal -- T x')

    def test_nobody_to_send_it(self):
        with mock.patch.dict(os.environ, {'PATH': '/nonexistent'}):
            self.assertFalse(notice_client.post('k', 'T', 'x'))


class StandIn(Base):
    GATE = os.path.join(SCRIPTS, 'notify-send-gate')

    def gate(self, *args, code=0, gate=None):
        r = subprocess.run([sys.executable, gate or self.GATE, *args], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, code, r.stderr)
        return r.stdout

    def test_news_and_what_is_urgent(self):
        self.gate('-a', 'Backup', '-i', 'x', '-t', '500', '-h', 'int:x:1', 'Done', 'all well')
        self.gate('--urgency=critical', '--app-name=Backup', 'Disk full')
        items = self.items()
        self.assertEqual(items['notify-send:Backup:Done']['needs'], '')
        urgent = items['notify-send:Backup:Disk full']
        self.assertEqual((urgent['severity'], urgent['ttl'], urgent['expires_at']), ('high', 172800, None))
        self.assertTrue(urgent['needs'].startswith('hand:'))
        self.assertEqual(len(self.lines()), 2)          # only the urgent one, which has two lines: there is no service here

    def test_the_end_of_a_trouble_takes_the_place_of_the_trouble(self):
        same = ('-a', 'site-watch', '-h', 'string:x-canonical-private-synchronous:shop')
        self.gate('-u', 'critical', *same, 'The shop is down', 'x')
        self.gate(*same, 'The shop works again')
        (key, item), = self.items().items()
        self.assertEqual((key, item['title'], item['needs']), ('notify-send:site-watch:shop', 'The shop works again', ''))

    def test_what_expects_an_answer_or_is_not_known_goes_to_the_real_one(self):
        for args in (('-A', 'yes=Yes', 'T'), ('-w', 'T'), ('-p', 'T'), ('-r', '4', 'T'), ('--new-option', 'T'), ('--help',), (), ('a', 'b', 'c')):
            self.assertEqual(self.gate(*args), '7\n')
        self.assertEqual(self.lines()[0], '-A|yes=Yes|T|')
        self.assertEqual(self.items(), {})

    def test_without_the_notice_center_it_is_the_real_one(self):
        alone = os.path.join(self.tmp, 'alone')
        shutil.copytree(os.path.join(SCRIPTS, 'lib'), os.path.join(alone, 'lib'), ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copy(self.GATE, alone)
        self.assertEqual(self.gate('-u', 'critical', 'T', 'x', gate=os.path.join(alone, 'notify-send-gate')), '7\n')
        self.assertEqual(self.lines(), ['-u|critical|T|x|'])

    def test_a_store_that_fails_still_delivers(self):
        with open(os.path.join(self.tmp, 'state'), 'w'):
            pass
        self.gate('T', 'x')
        self.assertEqual(len(self.lines()), 1)

    def test_linked_as_notify_send_it_does_not_find_itself(self):
        link = os.path.join(self.tmp, 'bin-notify-send')
        os.symlink(self.GATE, link)
        with mock.patch.dict(os.environ, {'NOTICES_NOTIFY_SEND': link}):
            self.assertEqual(self.gate('-w', 'T', code=127, gate=link), '')


if __name__ == '__main__':
    unittest.main()
