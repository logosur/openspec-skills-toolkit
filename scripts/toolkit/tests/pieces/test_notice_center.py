"""The service of the notice center against a fake desktop (change notice-center, D4 to D7, D9)."""
import os
import unittest

from scripts.toolkit.tests.pieces.notice_fakes import T0, CenterCase


class Screen(CenterCase):
    def test_forty_matters_are_one_notice(self):
        for n in range(40):
            self.now += 0.2
            self.post(f'k{n:02}')
        self.go(40)
        self.assertEqual(len(self.desktop.sent), 1)
        self.assertIn('40', self.desktop.sent[0]['title'])
        self.assertIn('and 36 more', self.desktop.sent[0]['body'])

    def test_one_resolved_leaves_without_a_banner_and_the_last_takes_the_notice_away(self):
        self.post('a')
        self.post('b')
        self.go(30)
        self.resolve('a')
        self.assertEqual(self.on_screen(), ['Title b'])
        self.assertEqual(len(self.desktop.banners), 1)
        self.resolve('b')
        self.assertEqual(self.on_screen(), [])

    def test_a_new_one_joins_and_there_is_one_more_banner_when_the_interval_ends(self):
        self.post('a')
        self.go(60)
        self.post('b')
        self.go(30)
        self.assertEqual((self.on_screen(), len(self.desktop.banners)), (['2 matters need your decision'], 1))
        self.go(300)
        self.assertEqual((self.on_screen(), len(self.desktop.banners)), (['2 matters need your decision'], 2))

    def test_every_notice_to_decide_on_can_be_pressed_and_the_passing_one_cannot(self):
        self.post('a')
        self.news()
        self.go(30)
        self.post('b')
        self.go(31)
        for notice in self.desktop.sent:
            self.assertEqual(notice['actions'], [] if notice['transient'] else [('default', '')])

    def test_news_comes_out_once_and_goes_at_the_end_of_its_life(self):
        for key in 'xyz':
            self.news(key)
        self.go(30)
        self.assertEqual((self.on_screen(), self.desktop.sent[0]['transient']), (['3 news'], True))
        self.go(575)
        self.assertEqual((self.on_screen(), len(self.desktop.sent)), ([], 1))

    def test_an_urgent_one_is_redrawn_in_place_when_another_line_goes(self):
        self.post('a', severity='high')
        self.post('b')
        self.go(5)
        ident = self.decision_id()
        self.resolve('b')
        self.assertEqual((self.decision_id(), self.desktop.on[ident]['urgency'], len(self.desktop.banners)), (ident, 2, 1))


class Absence(CenterCase):
    def test_a_night(self):
        self.present(False)
        for n in range(60):
            self.now += 300
            self.post(f'k{n % 12}')
        for n in range(9):
            self.resolve(f'k{n}')
        self.assertEqual(self.desktop.sent, [])
        self.present(True)
        self.go(3)
        self.assertEqual([n['title'] for n in self.desktop.sent], ['3 matters need your decision'])

    def test_all_solved(self):
        self.present(False)
        self.post('a')
        self.news()
        self.now += 3600
        self.resolve('a')
        self.present(True)
        self.go(600)
        self.assertEqual(self.desktop.sent, [])

    def test_the_length_of_the_absence_decides_if_it_comes_back(self):
        self.post('a')
        self.go(30)
        for absence, banners in ((600, 1), (7200, 2)):
            self.now += 200
            self.present(False)
            self.go(absence)
            self.present(True)
            self.go(10)
            self.assertEqual(len(self.desktop.banners), banners)
        self.assertEqual(self.on_screen(), ['Title a'])


class Seen(CenterCase):
    def test_closed_is_quiet_for_a_day_and_counted_with_the_next_one(self):
        self.post('a')
        self.post('b')
        self.go(30)
        self.dismiss()
        ticks = self.ticks
        self.go(86400)
        self.assertEqual((len(self.desktop.sent), self.ticks), (1, ticks))
        self.assertEqual([bool(i['ended_at']) for i in self.store.all()], [False, False])
        self.post('c')
        self.go(30)
        self.assertEqual(self.desktop.sent[-1]['body'], 'Text c\nand 2 earlier ones you already saw')

    def test_only_a_close_by_the_person_counts(self):
        self.post('a')
        self.go(30)
        ident = self.decision_id()
        for reason in (1, 3):
            self.center.on_closed(ident, reason)
            self.assertIsNone(self.store.get('a')['seen_at'])

    def test_a_restart_of_the_desktop(self):
        self.post('a')
        self.go(30)
        self.desktop.gone = True
        self.center.on_owner(False)
        self.desktop.gone, self.desktop.on = False, {}
        self.now += 60
        self.center.on_owner(True)
        self.go(1)
        self.assertIsNone(self.store.get('a')['seen_at'])
        self.go(300)
        self.assertEqual((self.on_screen(), len(self.desktop.banners)), (['Title a'], 2))

    def test_a_restart_of_the_service_puts_it_back_without_a_banner_and_it_can_be_pressed(self):
        self.post('a')
        self.go(30)
        old = self.decision_id()
        self.center = self.new_center()
        self.assertIn(old, self.desktop.closed)
        self.assertEqual((self.on_screen(), len(self.desktop.banners)), (['Title a'], 1))
        self.click()
        self.host.run()
        self.assertEqual(self.explanations.calls, [['a']])

    def test_a_desktop_that_does_not_answer_is_tried_again(self):
        self.desktop.gone = True
        self.post('a')
        self.go(31)
        self.assertIsNone(self.store.get('a')['shown_at'])
        self.desktop.gone = False
        self.go(30)
        self.assertEqual(self.on_screen(), ['Title a'])


class Direct(CenterCase):
    def test_what_came_out_without_the_service_is_closed_and_shown_again(self):
        self.store.save('direct.json', {'id': 77, 'sent': {}})
        self.post('a')
        self.assertEqual(self.desktop.closed, [77])
        self.assertFalse(os.path.exists(os.path.join(self.store.root, 'direct.json')))
        self.go(30)
        self.assertEqual(self.on_screen(), ['Title a'])


class Checks(CenterCase):
    def setUp(self):
        super().setUp()
        self.script = os.path.join(self.root, 'probe')
        self.cfg['checks'] = [f'{self.script} still']
        self.answer(0)

    def answer(self, code):
        with open(self.script, 'w') as fh:
            fh.write(f'#!/bin/sh\necho x >> {self.root}/runs\nexit {code}\n')
        os.chmod(self.script, 0o755)

    def runs(self):
        try:
            return os.path.getsize(os.path.join(self.root, 'runs')) // 2
        except OSError:
            return 0

    def test_over_before_showing_sends_nothing(self):
        self.answer(1)
        self.post('a', check=[self.script, 'still', 'x'])
        self.go(60)
        self.assertEqual((self.desktop.sent, self.runs()), ([], 1))
        self.assertIsNotNone(self.store.get('a')['ended_at'])

    def test_no_clear_answer_keeps_it(self):
        self.answer(3)
        self.post('a', check=[self.script, 'still'])
        self.post('b', check=['/nowhere', 'still'])
        self.go(60)
        self.assertEqual(self.on_screen(), ['2 matters need your decision'])

    def test_over_while_on_screen_goes_within_the_recheck_time(self):
        self.post('a', check=[self.script, 'still'])
        self.go(60)
        self.assertEqual(self.on_screen(), ['Title a'])
        self.answer(1)
        self.go(300)
        self.assertEqual((self.on_screen(), self.runs()), ([], 2))

    def test_absent_nobody_asks(self):
        self.post('a', check=[self.script, 'still'])
        self.go(60)
        self.present(False)
        self.go(86400)
        self.assertEqual(self.runs(), 1)

    def test_an_answer_about_an_earlier_post_does_not_close_the_new_one(self):
        self.answer(1)
        self.post('a', check=[self.script, 'still'])
        self.now += 30
        self.center.tick()
        work, done = self.host.queue.pop()
        answer = work()
        self.store.post('a', 'Title a', 'again', needs='hand:x', state='other')
        done(answer)
        self.assertIsNone(self.store.get('a')['ended_at'])


class Press(CenterCase):
    def shown(self, *keys, **fields):
        for key in keys:
            self.post(key, **fields)
        self.go(30)

    def test_it_answers_at_once_and_opens_one_session(self):
        self.shown('a', 'b')
        ident = self.decision_id()
        self.desktop.on.pop(ident)
        for _ in range(5):
            self.center.on_action(ident, 'default')
        self.center.on_closed(ident, 2)
        self.assertEqual(self.on_screen(), ['Preparing the explanation…'])
        self.assertEqual(self.explanations.calls, [])
        self.host.run()
        self.assertEqual((self.explanations.calls, self.on_screen()), ([['a', 'b']], []))
        self.assertTrue(all(i['seen_at'] and not i['ended_at'] for i in self.store.all()))

    def test_pressed_and_not_decided_comes_out_again_a_day_later_whatever_became_of_its_session(self):
        self.shown('a', 'left', 'solved')
        self.click()
        self.host.run()
        self.store.mark(['left'], back_at=None, left_at=self.now)
        self.resolve('solved')
        self.go(86000)
        self.assertEqual(self.on_screen(), [])
        self.go(600)
        self.assertEqual((self.on_screen(), self.desktop.sent[-1]['body']), (['Title a'], 'Text a'))
        self.dismiss()
        self.go(30 * 86400)
        self.assertEqual(self.on_screen(), [], 'closed by him, it waits for a change')

    def test_the_close_may_be_told_before_the_press(self):
        self.shown('a')
        ident = self.decision_id()
        self.desktop.on.pop(ident)
        self.center.on_closed(ident, 2)
        self.center.on_action(ident, 'default')
        self.host.run()
        self.assertEqual(self.explanations.calls, [['a']])

    def test_already_solved(self):
        script = os.path.join(self.root, 'over')
        with open(script, 'w') as fh:
            fh.write('#!/bin/sh\nexit 0\n')
        os.chmod(script, 0o755)
        self.cfg['checks'] = [f'{script} still']
        self.shown('a', check=[script, 'still'])
        with open(script, 'w') as fh:
            fh.write('#!/bin/sh\nexit 1\n')
        self.click()
        self.host.run()
        self.assertEqual((self.explanations.calls, self.on_screen()), ([], ['Already solved']))

    def test_nothing_could_be_opened_and_a_second_press_tries_again(self):
        self.shown('a')
        self.explanations.answer = False
        self.click()
        self.host.run()
        self.go(20)
        self.assertEqual(self.on_screen(), ['The explanation could not be opened'])
        self.assertIsNone(self.store.get('a')['seen_at'])
        self.explanations.answer = True
        self.click()
        self.host.run()
        self.assertEqual((self.explanations.calls, self.on_screen()), ([['a'], ['a']], []))

    def test_what_arrives_meanwhile_waits_and_then_comes_out(self):
        self.shown('a')
        self.click()
        self.post('b')
        self.now += 40
        self.center.tick()
        self.assertEqual(self.on_screen(), ['Preparing the explanation…'])
        self.host.run()
        self.go(300)
        self.assertEqual(self.on_screen(), ['Title b'])

    def test_a_restart_in_the_middle_puts_the_notice_back(self):
        self.shown('a')
        self.click()
        self.host.queue.clear()
        self.center = self.new_center()
        self.assertEqual(self.on_screen(), ['Title a'])

    def own(self, code):
        script = os.path.join(self.root, 'login')
        with open(script, 'w') as fh:
            fh.write(f'#!/bin/sh\necho "$@" > {self.root}/ran\nexit {code}\n')
        os.chmod(script, 0o755)
        self.cfg['commands'] = [f'{script} login']
        os.environ['PATH'], path = '/nonexistent', os.environ['PATH']      # no systemd-run: it runs as it is
        self.addCleanup(os.environ.__setitem__, 'PATH', path)
        self.shown('a', action={'label': 'Sign in', 'argv': [script, 'login', 'now']})
        self.assertEqual(self.desktop.sent[-1]['actions'], [('default', ''), ('own', 'Sign in')])
        self.click('own')
        self.host.run()

    def test_its_own_button_runs_its_command_and_explains_nothing(self):
        self.own(0)
        with open(os.path.join(self.root, 'ran')) as fh:
            self.assertEqual(fh.read(), 'login now\n')
        self.assertEqual((self.explanations.calls, self.on_screen()), ([], []))

    def test_its_own_button_fails_and_says_what_to_run(self):
        self.own(4)
        self.assertEqual(self.on_screen(), ['It did not work: Sign in'])
        self.assertIn('login now', self.desktop.sent[-1]['body'])


class Quiet(CenterCase):
    def test_ten_quiet_minutes_neither_wake_nor_write(self):
        self.post('a')
        self.post('b')
        self.go(30)
        self.dismiss()
        before = {n: os.stat(os.path.join(self.store.root, n)).st_mtime_ns for n in os.listdir(self.store.root)}
        ticks = self.ticks
        self.go(600)
        self.assertEqual(self.ticks, ticks)
        self.center.tick()
        self.assertEqual(before, {n: os.stat(os.path.join(self.store.root, n)).st_mtime_ns for n in os.listdir(self.store.root)})

    def test_it_notes_what_it_has_processed(self):
        self.post('a')
        self.assertEqual(self.store.read('service.json', {})['processed_rev'], self.store.rev())


if __name__ == '__main__':
    unittest.main()
