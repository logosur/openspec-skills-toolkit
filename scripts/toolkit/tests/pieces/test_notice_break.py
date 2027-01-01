"""Cases written to break the notice center by someone who had not written it: ends and clocks, senders at once, a service that
dies, answers given elsewhere. Each one is a way in which a notice was lost, came late or was old."""
import fcntl
import json
import os
import resource
import signal
import subprocess
import sys
import threading
import time
import unittest

from scripts.toolkit.tests.pieces import test_notice_client as client
from scripts.toolkit.tests.pieces import test_notice_desktop as desktop
from scripts.toolkit.tests.pieces.notice_fakes import LIB, CenterCase
from scripts.toolkit.tests.pieces.test_notice_cli import SCRIPT, Base as CliBase


class Case(CenterCase):
    def tool(self, code):
        path = os.path.join(self.root, 'tool')
        with open(path, 'w') as fh:
            fh.write(f'#!/bin/sh\nexit {code}\n')
        os.chmod(path, 0o755)
        self.cfg['checks'] = [f'{path} still']
        return [path, 'still']

    def worse(self, **fields):
        self.store.post('a', 'Worse', 'x', state='limit', severity='high', needs='hand:x', **fields)

    def opening(self):
        """Pressed, checked and with its explanation under way: what ends it."""
        self.post('a', state='quiet')
        self.go(30)
        self.click()
        work, done = self.host.queue.pop(0)
        done(work())
        return self.host.queue.pop(0)[1]


class Ends(Case):
    def test_expires_between_the_check_and_the_showing(self):
        self.post('a', until=self.now + 32, check=self.tool(0))
        self.now += 30
        self.center.tick()
        work, done = self.host.queue.pop()
        answer = work()
        self.now += 3
        done(answer)
        self.go(900)
        self.assertEqual((self.desktop.sent, self.center.next_at), ([], None))

    def test_expires_while_its_explanation_is_prepared(self):
        self.post('a', until=self.now + 40)
        self.go(30)
        self.click()
        self.now += 20
        self.host.run()
        self.assertEqual(self.explanations.calls, [])

    def test_clock_forward_an_hour(self):
        self.post('a')
        self.now += 3600
        self.center.tick()
        self.go(60)
        self.assertEqual(self.on_screen(), ['Title a'])

    def test_clock_back_an_hour(self):
        self.post('a')
        self.now -= 3600
        self.center.tick()
        self.go(60)
        self.assertEqual(self.on_screen(), ['Title a'])

    def test_clock_back_with_one_on_screen(self):
        self.post('a')
        self.go(30)
        self.now -= 3600
        self.post('b')
        self.go(400)
        self.assertEqual(len(self.desktop.banners), 2)

    def test_clock_back_two_minutes_keeps_an_urgent_stray(self):
        self.post('notify-send:x:Disk full', ttl=86400, severity='high')
        self.now -= 120
        self.center.tick()
        self.go(600)
        self.assertEqual(len(self.desktop.sent), 1)

    def test_nine_checks_that_time_out(self):
        check = self.tool(3)
        for n in range(9):
            self.store.post(f'k{n}', f'T{n}', 'x', needs='hand:x', check=check)
        self.now += 30
        self.center.tick()
        for _ in range(12):     # four at a time, ten seconds each, as the host of desktop.py
            batch, self.host.queue[:] = self.host.queue[:4], self.host.queue[4:]
            answers = [work() for work, _ in batch]
            self.now += 10
            for (_, done), answer in zip(batch, answers):
                done(answer)
        self.assertEqual(len(self.desktop.sent), 1)


class Again(Case):
    """Found in a second reading, after the corrections of the first."""

    def over_and_back(self):
        self.post('a')
        self.go(30)
        self.store.resolve('a')
        self.now += 0.05
        self.store.post('a', 'Title a', 'Text a', needs='hand:tried')
        self.center.tick()

    def test_closed_after_it_was_over_and_back_with_the_same_words(self):
        self.over_and_back()
        self.dismiss()
        self.assertTrue(self.store.get('a')['seen_at'])
        self.go(4000)
        self.assertEqual(self.on_screen(), [])

    def test_pressed_after_it_was_over_and_back_with_the_same_words(self):
        self.over_and_back()
        self.click()
        self.host.run()
        self.go(4000)
        self.assertEqual(self.on_screen(), [])

    def test_closing_does_not_see_what_got_worse_and_has_not_come_out(self):
        for words, severity in ((('Title a', 'Much worse'), 'normal'), (('Title a', 'Text a'), 'normal'), (('Title a', 'Text a'), 'high')):
            for others in ((), ('b',), ('b', 'c')):
                for first in (True, False):
                    with self.subTest(words=words, severity=severity, others=others, first=first):
                        self.setUp()
                        for key in (('a', *others) if first else (*others, 'a')):
                            self.post(key, state='quiet')
                            self.now += 1
                        self.go(30)
                        self.now += 20
                        self.store.post('a', *words, needs='hand:tried', state='limit', severity=severity)
                        self.center.tick()
                        told = [n for n in self.desktop.on.values() if 'Much worse' in n['body']]
                        self.dismiss()
                        self.assertEqual(bool(self.store.get('a')['seen_at']), bool(told), 'seen only if the notice said it')
                        if not told:
                            self.go(400)
                            self.assertEqual(self.on_screen(), ['Title a'])

    def test_a_round_cut_by_the_desktop_does_not_count_when_it_returns(self):
        check = self.tool(0)
        self.post('a', check=check)
        self.now += 30
        self.center.tick()
        self.center.on_owner(False)
        self.host.run()
        self.tool(1)
        self.now += 7200
        self.center.on_owner(True)
        self.assertEqual(self.desktop.sent, [], 'with an answer of two hours ago')
        self.host.run()
        self.assertEqual(self.desktop.sent, [])

    def test_an_urgent_one_does_not_wait_for_the_checks_of_the_seen_ones(self):
        check = self.tool(1)
        seen = [f'k{n}' for n in range(9)]
        for key in seen:
            self.store.post(key, key, 'x', needs='hand:x', check=check)
        self.store.mark(seen, shown_at=self.now, seen_at=self.now)
        self.store.post('new', 'New', 'x', needs='hand:x', severity='high')
        self.now += 5
        self.center.tick()
        self.assertEqual([n['title'] for n in self.desktop.banners], ['New'])
        self.host.run()
        self.assertEqual(list(self.desktop.on.values())[0]['body'], 'x', 'those that were over are not counted')
        self.assertEqual(len(self.desktop.banners), 1)


class Together(CliBase):
    def test_post_against_resolve(self):
        self.service()
        commands = [('post', 'k', 'T', 'x', '--needs', 'hand:x'), ('resolve', 'k')] * 3
        running = [subprocess.Popen([sys.executable, SCRIPT, *c], env=self.env, stdout=subprocess.DEVNULL) for c in commands]
        self.assertEqual([p.wait(60) for p in running], [0] * 6)
        with open(os.path.join(self.state, 'rev.json')) as fh:
            self.assertEqual(self.listed('--all')['k']['rev'], json.load(fh)['rev'])
        self.notice('resolve', 'k')
        self.assertEqual(self.listed(), {})

    def test_at_once_without_a_service_share_one_notice(self):
        running = [subprocess.Popen([sys.executable, SCRIPT, 'post', f'k{n}', 'T', 'x', '--needs', 'hand:x'], env=self.env,
                                    stdout=subprocess.DEVNULL) for n in range(8)]
        self.assertEqual([p.wait(60) for p in running], [0] * 8)
        sent = [line for line in self.read('sent').splitlines() if line.startswith('-p')]
        self.assertEqual(sum('-r 41' not in line for line in sent), 1, sent)

    def test_two_senders_asking_do_not_see_a_service(self):
        from notices.store import Store
        os.makedirs(self.state, exist_ok=True)
        store, wrong, end = Store(self.state, {}), [], time.monotonic() + 2

        def ask():
            while time.monotonic() < end:
                wrong.extend([1] * store.service_alive())
        threads = [threading.Thread(target=ask) for _ in range(2)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(len(wrong), 0)

    def test_a_sender_asking_does_not_stop_the_start(self):
        os.makedirs(self.state, exist_ok=True)
        lock = open(os.path.join(self.state, 'service.lock'), 'a')
        fcntl.flock(lock, fcntl.LOCK_EX)
        threading.Timer(0.6, lock.close).start()
        done = subprocess.run([sys.executable, SCRIPT, 'serve'], env=self.env, capture_output=True, text=True, timeout=30)
        self.assertNotIn('another one is serving', done.stderr)     # the only other 78 is a machine without Gio


class Killed(Case):
    def test_sender_killed_while_writing(self):
        code = ('import sys; sys.path.insert(0, sys.argv[1]); from notices.store import Store\n'
                's = Store(sys.argv[2], {"news_ttl_s": 600, "flap_s": 1, "repeat_s": 1}); n = 0\n'
                'while True:\n n += 1; s.post(f"k{n % 5}", "T" * 150, "x" * 900, needs="hand:x"); print(n, flush=True)\n')
        for turn in range(8):
            sender = subprocess.Popen([sys.executable, '-c', code, LIB, self.store.root], stdout=subprocess.PIPE)
            sender.stdout.readline()
            time.sleep(0.02 + turn * 0.003)
            sender.send_signal(signal.SIGKILL)
            sender.wait()
            sender.stdout.close()
            self.store.post('mine', 'Mine', 'x', needs='hand:x')
            self.assertEqual((self.store.damaged(), self.store.get('mine')['rev']), (0, self.store.rev()))

    def test_shown_directly_and_answered_before_the_service_returns(self):
        self.store.post('a', 'A', 'x', needs='hand:x')
        self.desktop.on[41] = {'id': 41, 'title': 'A', 'transient': False}
        self.store.save('direct.json', {'id': 41, 'sent': {'a': ['', self.now]}})
        self.store.resolve('a')
        self.center = self.new_center()
        self.go(60)
        self.assertEqual(self.on_screen(), [])

    def test_one_solved_and_one_new_while_it_was_down(self):
        self.post('a')
        self.post('b')
        self.go(30)
        self.store.resolve('a')
        self.store.post('c', 'C', 'x', needs='hand:x')
        self.now += 60
        self.center = self.new_center()
        self.go(400)
        self.assertEqual(self.on_screen(), ['2 matters need your decision'])

    def test_killed_after_showing_and_before_noting_it(self):
        self.store.post('a', 'A', 'x', needs='hand:x')
        self.now += 30
        real, self.store.mark = self.store.mark, lambda *a, **k: sys.exit(1)
        with self.assertRaises(SystemExit):
            self.center.tick()
        self.store.mark = real
        self.center = self.new_center()
        self.go(400)
        self.assertEqual(self.on_screen(), ['A'])


class DiskFull(desktop.DesktopTest):
    def test_every_start_leaves_one_more(self):
        server = desktop.Server(self.address)
        self.notice('post', 'a', 'Title a', 'x' * 500, '--needs', 'hand:x')
        for _ in range(3):
            service = subprocess.Popen([sys.executable, SCRIPT, 'serve'], env=self.env, stderr=subprocess.DEVNULL,
                                       preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_FSIZE, (500, 500)))
            self.attend(3)
            service.terminate()
            service.wait(10)
        self.assertEqual(len(server.on), 1)

    def test_a_start_that_fails_ends_the_service(self):
        server = desktop.Server(self.address)
        os.makedirs(self.env['NOTICES_HOME'], exist_ok=True)
        with open(os.path.join(self.env['NOTICES_HOME'], 'service.json'), 'w') as fh:
            fh.write('{"slots": []}')
        service = self.serve()
        self.until(lambda: service.poll() is not None, 4)
        self.decide('a')
        self.serve()
        self.until(lambda: server.on)


for name in [n for n in dir(desktop.DesktopTest) if n.startswith('test_')]:
    setattr(DiskFull, name, None)       # only its fixture


class Elsewhere(Case):
    def test_solved_while_prepared(self):
        for opened in (True, False):
            with self.subTest(opened=opened):
                done = self.opening()
                self.resolve('a')
                done(opened)
                self.go(4000)
                self.assertEqual((self.on_screen(), self.center.preparing), ([], None))

    def test_worse_while_prepared(self):
        done = self.opening()
        self.worse()
        self.center.tick()
        done(True)
        self.go(4000)
        self.assertEqual(self.on_screen(), ['Worse'])

    def test_solved_and_back_while_prepared(self):
        done = self.opening()
        self.store.resolve('a')
        self.now += 5
        self.worse()
        self.center.tick()
        done(True)
        self.go(4000)
        self.assertEqual(self.on_screen(), ['Worse'])

    def test_an_old_check_does_not_end_a_newer_post(self):
        check = self.tool(1)
        self.post('a', state='quiet')
        self.go(30)
        self.store.post('a', 'Title a', 'x', state='quiet', needs='hand:x', check=check)
        self.center.tick()
        self.click()
        work, done = self.host.queue.pop(0)
        answer = work()
        self.worse()
        done(answer)
        self.host.run()
        self.assertIsNone(self.store.get('a')['ended_at'])

    def test_held_while_on_screen_comes_back(self):
        self.post('supervision:x')
        self.go(30)
        self.news('account:usage', until_resolved=True)
        self.resolve('account:usage')
        self.go(4000)
        self.assertIn('Title supervision:x', self.on_screen())

    def test_solved_and_back_without_having_been_closed(self):
        self.post('a')
        self.go(30)
        self.resolve('a')
        self.now += 300
        self.post('a')
        self.go(4000)
        self.assertEqual(self.on_screen(), ['Title a'])

    def test_seen_and_then_over_is_not_counted(self):
        self.post('a', check=self.tool(0))
        self.go(30)
        self.dismiss()
        self.tool(1)
        self.go(86400)
        self.post('b')
        self.go(30)
        self.assertNotIn('already saw', self.desktop.sent[-1]['body'])


class Opening(Case):
    def test_solved_while_it_prepares_and_nobody_told_the_center(self):
        """The session finds out by itself: he is told that it is solved, and no session stays open."""
        self.post('a', state='quiet')
        self.go(30)
        self.explanations.answer = None
        self.click()
        self.host.run()
        self.assertEqual(self.desktop.sent[-1]['title'], self.cfg['texts']['solved_title'])
        self.assertIsNone(self.store.get('a')['seen_at'], 'nobody has seen an explanation')


class Restarted(desktop.DesktopTest):
    def test_a_compositor_that_starts_again_while_he_is_away_does_not_silence_it(self):
        server = desktop.Server(self.address, idle_ms=10 ** 7)
        self.serve()
        self.until(lambda: server.idle_watch or server.active_watch)
        self.decide('a')
        self.attend(1)
        self.assertEqual(server.on, {})
        for name in server.names:
            desktop.Gio.bus_unown_name(name)
        server.bus.close_sync(None)
        self.attend(0.5)
        other = desktop.Server(self.address)        # its clock of use starts at zero: somebody is there
        self.until(lambda: other.on)


for name in [n for n in dir(desktop.DesktopTest) if n.startswith('test_')]:
    setattr(Restarted, name, None)


class Slow(client.Base):
    def test_a_sender_never_waits_long(self):
        os.environ['NOTICE_BIN'] = self.program('slow', 'exec sleep 30')
        self.program('notify-send', 'exec sleep 30')
        started = time.monotonic()
        code = f'import sys; sys.path.insert(0, {LIB!r}); import notice_client; notice_client.post("k", "T", "x", needs="hand:x")'
        subprocess.run([sys.executable, '-c', code], timeout=60)
        self.assertLess(time.monotonic() - started, 7)


class StandIn(client.Base):
    def test_a_center_that_fails_is_asked_once(self):
        first, runs = os.path.join(self.tmp, 'first'), os.path.join(self.tmp, 'runs')
        os.makedirs(first)
        os.symlink(client.StandIn.GATE, os.path.join(first, 'notify-send'))
        # the sixth call succeeds only so that this test ends
        os.environ['NOTICE_BIN'] = self.program('broken', f'echo x >> {runs}; [ $(wc -l < {runs}) -ge 6 ]')
        os.environ['PATH'] = f'{first}:/usr/bin:/bin'
        subprocess.run(['notify-send', 'Title', 'text'], capture_output=True, timeout=60)
        time.sleep(1)
        with open(runs) as fh:
            self.assertEqual(len(fh.read().split()), 1)


if __name__ == '__main__':
    unittest.main()
