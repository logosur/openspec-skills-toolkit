"""The use of the new account cannot be read (change account-switch-wakes): the supervisors still come back. The endpoint
refuses every question, the sessions answer or are cut by the limit, and nobody is asked."""
import json
import os
import urllib.error
from unittest import mock

from scripts.toolkit.tests.pieces.test_account_switch_hard_cases import HOUR, NOW, AccountWorld, iso, ledger

MIN = 60
START = NOW - 60      # the moment of the switch


class Unread(AccountWorld):
    def setUp(self):
        super().setUp()
        self.broken, self.usage_asked = True, 0
        self.login('new')
        for name in ('schedule_after_reset', 'schedule_early_check'):
            patch = mock.patch.object(self.mod, name)
            patch.start()
            self.addCleanup(patch.stop)

    def answer(self, url, token, *args, **kw):
        if url.endswith('/usage'):
            self.usage_asked += 1
            if self.broken:
                raise urllib.error.HTTPError(url, 429, 'slow down', {'retry-after': '30'}, None)
        return super().answer(url, token, *args, **kw)

    def reading(self, data, at, org='o2'):
        """The last reading kept of an organization."""
        os.makedirs(self.mod.STATE_DIR, exist_ok=True)
        self.mod.save(self.mod.USAGE_LAST, {org: {'at': at, 'data': data}})

    def cut(self, sid, at=None, resets=None, text=''):
        cli = sid.removeprefix('local_')
        self.say(cli, at or self.now + 30, limit=True)
        if resets or text:
            path = self.mod.transcript_paths(cli)[0]
            with open(path) as fh:
                lines = fh.read().splitlines()
            rec = json.loads(lines[-1])
            if resets:
                rec['apiErrorParams'] = {'rate_limit_info': {'resetsAt': int(resets), 'rateLimitType': 'five_hour'}}
            if text:
                rec['message']['content'][0]['text'] = text
            lines[-1] = json.dumps(rec, separators=(',', ':'))
            with open(path, 'w') as fh:
                fh.write('\n'.join(lines) + '\n')
            self.mod._TAILS.clear()

    def turns(self, *minutes, work=True):
        """Claim at each of these minutes after the switch and let what goes work; {minute: [ids]}."""
        out = {}
        for n, minute in enumerate(minutes):
            self.clock(START + minute * MIN)
            out[minute] = self.claim(f'claimer-{minute}') or self.mine(f'claimer-{minute}')
            if work:
                self.wake(out[minute])
        return out

    def mode(self):
        return (self.event()['admission'].get('unread') or {}).get('mode')


class ProbeTests(Unread):
    def test_ten_minutes_then_one_then_two_by_two_to_the_last_and_he_is_asked_nothing(self):
        self.start(supervisors=6)
        got = self.turns(1, 9, 11, 21, 31, 41, 51)
        self.assertEqual([0, 0, 1, 2, 2, 1, 0], [len(v) for v in got.values()], got)
        self.assertEqual([], self.mod.supervisors_stopped(self.event()))
        self.assertEqual({}, ledger.pending())

    def test_the_companion_of_the_probe_does_not_go_in_the_same_wave(self):
        self.start(supervisors=4)
        self.turns(11)
        self.clock(START + 13 * MIN)
        self.assertEqual([], self.mine('claimer-11'))
        self.assertEqual('answers', self.mode())

    def test_the_wait_counts_from_the_switch_and_a_dead_claimant_does_not_restart_it(self):
        self.start(supervisors=2)
        self.assertEqual([0, 0, 1], [len(v) for v in self.turns(1, 8, 10.5).values()])

    def test_two_claimants_never_send_two_probes(self):
        self.start(supervisors=4)
        got = self.turns(11, 27, work=False)      # the first one died before it sent anything
        self.assertEqual(got[11], got[27])
        self.assertEqual(1, len(got[11]))

    def test_a_probe_that_never_answers_is_followed_by_another_after_half_an_hour(self):
        self.start(supervisors=3)
        got = self.turns(11, 30, 42, 60, 73, work=False)
        self.assertEqual(got[11], got[30])
        self.assertEqual(got[42], got[60])
        self.assertEqual(3, len({*got[11], *got[42], *got[73]}), got)

    def test_the_probe_is_never_an_archived_or_a_sleeping_session(self):
        from scripts.toolkit.tests.pieces.test_asleep_by_order import declare
        self.start(supervisors=3)
        path = os.path.join(self.dirs['app'], 'b', 'o2', 'local_sup0.json')
        with open(path) as fh:
            rec = json.load(fh)
        with open(path, 'w') as fh:
            json.dump(dict(rec, isArchived=True), fh)
        declare(self.project('p-sup1'), ['*'])
        self.assertEqual(['local_sup2'], self.turns(11)[11])

    def test_a_probe_archived_before_it_was_sent_gives_its_place_at_once(self):
        self.start(supervisors=2)
        (first,) = self.turns(11, work=False)[11]
        path = os.path.join(self.dirs['app'], 'b', 'o2', first + '.json')
        with open(path) as fh:
            rec = json.load(fh)
        with open(path, 'w') as fh:
            json.dump(dict(rec, isArchived=True), fh)
        self.assertEqual(1, len(self.turns(13)[13]))

    def test_a_cut_probe_means_no_use_until_the_hour_it_gives(self):
        self.start(supervisors=3)
        (first,) = self.turns(11)[11]
        self.cut(first, resets=START + 200 * MIN)
        got = self.turns(14, 45, 199)
        self.assertEqual([[], [], []], list(got.values()))
        self.assertIn('no tiene uso hasta', self.mod.supervisors_stopped(self.event())[0]['why'])
        got = self.turns(202, 213, 224)
        self.assertEqual([1, 2], [len(v) for v in got.values() if v], 'one again, then the rest')
        self.assertEqual([], self.mod.supervisors_stopped(self.event()))

    def test_the_hour_is_read_in_the_words_of_the_error_too(self):
        self.start(supervisors=2)
        (first,) = self.turns(11)[11]
        self.cut(first, text="You've hit your weekly limit · resets Dec 31, 2030, 2am (Europe/Madrid) · out of usage credits")
        self.turns(14)
        self.assertGreater(self.event()['not_before'], START + 300 * MIN)

    def test_a_cut_probe_without_an_hour_is_tried_again_every_half_hour_one_by_one(self):
        self.start(supervisors=4)
        (first,) = self.turns(11)[11]
        self.cut(first)
        got = self.turns(15, 30, 39)
        self.assertEqual([[], [], []], list(got.values()))
        self.assertIn('se prueba otra vez', self.mod.supervisors_stopped(self.event())[0]['why'])
        (second,) = self.turns(43)[43]
        self.cut(second)
        self.assertEqual([0, 1, 2], [len(v) for v in self.turns(60, 75, 86).values()])

    def test_a_reading_that_comes_back_rules_again(self):
        self.start(supervisors=4)
        self.turns(11)
        self.broken = False
        self.accounts['new'] = (self.LARGE[0], {'five_hour': {'utilization': 70}})
        self.assertEqual([], self.turns(22)[22])
        self.accounts['new'] = (self.LARGE[0], {'five_hour': {'utilization': 30}})
        os.remove(self.mod.USAGE_CACHE)
        self.assertEqual(2, len(self.turns(33)[33]))

    def test_a_clock_that_goes_back_sends_no_second_probe_and_does_not_wait_for_ever(self):
        self.start(supervisors=2)
        first = self.turns(50, work=False)[50]
        self.assertEqual(first, self.turns(20, work=False)[20])
        self.assertEqual(1, len(self.turns(52)[52]))

    def test_an_answer_after_a_cut_opens_the_waves_again(self):
        self.start(supervisors=4)
        (first,) = self.turns(11)[11]
        self.cut(first, resets=START + 300 * MIN)
        self.turns(14)
        self.say(first.removeprefix('local_'), self.now + 60)      # he raised the plan and it goes on
        self.clock(START + 24 * MIN)
        self.assertEqual('lifted', self.mod.recheck_limit('sw1'))
        self.assertEqual(2, len(self.turns(25)[25]))

    def test_a_work_session_is_never_the_one_that_goes_without_his_yes(self):
        self.start(workers=2)
        self.assertEqual([[], []], list(self.turns(11, 45).values()))
        self.assertEqual({'local_work0', 'local_work1'}, set(ledger.pending()))

    def test_with_the_cli_in_another_account_they_come_back_too(self):
        self.login('old')
        self.start(supervisors=3)
        self.assertEqual([0, 1, 2], [len(v) for v in self.turns(7, 11, 22).values()])


class GateTests(Unread):
    def test_the_send_is_let_through_for_the_probe_and_for_nobody_else(self):
        self.start(supervisors=3)
        (probe,) = self.turns(11, work=False)[11]
        for sid in ('local_sup0', 'local_sup1', 'local_sup2'):
            with self.subTest(sid):
                self.assertEqual(sid == probe, self.gate(sid)['verdict'] in ledger.GRANTED)
        self.assertEqual({}, ledger.pending())

    def test_a_place_given_with_a_reading_is_not_used_once_it_cannot_be_read(self):
        self.broken = False
        self.start(supervisors=2)
        wave = self.turns(1, work=False)[1]
        self.assertEqual(2, len(wave))
        self.broken = True
        self.clock(START + 30 * MIN)      # past the time a good answer still serves
        self.assertEqual(ledger.WAIT, self.gate(wave[0])['verdict'])


class ReadLaterTests(Unread):
    """The list could not read the use and gave places because the account answers; the gate can read it seconds later."""

    def setUp(self):
        super().setUp()
        self.start(supervisors=4)
        self.turns(11)      # the one that tries answers
        self.wave = self.turns(22, work=False)[22]
        adm = self.event()['admission']
        self.assertEqual(('answers', False, 2), (self.mode(), adm['no_five_hour'], len(self.wave)))

    def send(self, use, n=0):
        """What the gate says to one that holds a place once another caller has stored that answer."""
        self.mod.save(self.mod.USAGE_CACHE, {'key': self.mod.token_key('new'), 'at': self.now, 'data': use})
        read = ledger.calibration
        with mock.patch.object(read, 'current_account', lambda: ('acct', read._windows_of(use), read._extra_of(use))), \
                mock.patch.object(read, '_account_switch', lambda: self.mod):
            return self.gate(self.wave[n])

    def test_a_use_read_at_the_send_without_a_five_hour_window_has_room(self):
        for n, week in enumerate((20, 99)):
            with self.subTest(week=week):
                out = self.send({'five_hour': None, 'seven_day': {'utilization': week}}, n)
                self.assertEqual((ledger.GRANT, ledger.switch_pass.REASON), (out['verdict'], out['reason']))

    def test_what_is_read_at_the_send_still_stops_it(self):
        week = {'seven_day': {'utilization': 20}}
        for name, use in (
                ('the week spent', {'five_hour': None, 'seven_day': {'utilization': 100}}),
                ('neither window', {'five_hour': None, 'extra_usage': {'utilization': 0}}),
                ('the 5-hour window at the stop', {'five_hour': {'utilization': 60}, **week}),
                ('the 5-hour window over it', {'five_hour': {'utilization': 85}, **week}),
                ('a 5-hour window without its number', {'five_hour': {'utilization': None}, **week}),
                ('extra usage about to bill', {'five_hour': None, 'seven_day': {'utilization': 99}, 'extra_usage': {'is_enabled': True}})):
            with self.subTest(name):
                self.assertEqual(ledger.WAIT, self.send(use)['verdict'])

    def test_a_place_given_with_a_reading_waits_for_the_next_list_when_the_send_cannot_read(self):
        """The other way round. The list stays without a reading too, and gives the place again knowing it."""
        self.broken = False
        wave = self.turns(33, work=False)[33]
        self.assertEqual((2, True), (len(wave), self.event()['admission']['no_five_hour']))
        self.assertEqual(ledger.GRANT, self.gate(wave[0])['verdict'])
        self.broken = True
        self.clock(START + 44 * MIN)      # past the time a good answer still serves
        self.assertEqual(ledger.WAIT, self.gate(wave[1])['verdict'])
        again = self.turns(44.5, work=False)[44.5]
        self.assertEqual(('answers', 2), (self.mode(), len(again)))
        self.assertEqual([ledger.GRANT] * 2, [self.gate(sid)['verdict'] for sid in again])


class LastReadingTests(Unread):
    def room(self, data, at=NOW - HOUR, org='o2', minute=2):
        """How many go at this minute with that last reading."""
        self.rows = []
        self.start(supervisors=4)
        self.reading(data, at, org)
        return len(self.turns(minute, work=False)[minute])

    def test_which_last_reading_is_good_enough(self):
        past, ahead = iso(NOW - 60).replace('Z', '+00:00'), iso(NOW + HOUR).replace('Z', '+00:00')
        week = {'seven_day': {'utilization': 20}}
        for name, count, data, at, org in (
                ('ten days old and low', 2, {'five_hour': {'utilization': 10}, **week}, NOW - 240 * HOUR, 'o2'),
                ('no 5-hour window', 2, {'five_hour': None, **week}, NOW - HOUR, 'o2'),
                ('a full 5-hour window that has reset', 2, {'five_hour': {'utilization': 100, 'resets_at': past}, **week}, NOW - HOUR, 'o2'),
                ('at the stop', 0, {'five_hour': {'utilization': 60, 'resets_at': ahead}, **week}, NOW - HOUR, 'o2'),
                ('the week over it', 0, {'five_hour': {'utilization': 5}, 'seven_day': {'utilization': 61}}, NOW - HOUR, 'o2'),
                ('full, without an hour', 0, {'five_hour': {'utilization': 100}, **week}, NOW - HOUR, 'o2'),
                ('full, without an hour, older than the window', 2, {'five_hour': {'utilization': 100}, **week}, NOW - 6 * HOUR, 'o2'),
                ('another organization', 0, {'five_hour': {'utilization': 10}, **week}, NOW - HOUR, 'o3'),
                ('nothing in it', 0, {}, NOW - HOUR, 'o2'), ('not a reading', 0, [3], NOW - HOUR, 'o2')):
            with self.subTest(name):
                self.assertEqual(count, self.room(data, at, org))

    def test_a_reading_is_kept_for_its_organization_when_it_is_read(self):
        self.broken = False
        self.start(supervisors=2)
        self.turns(1)
        self.assertEqual(20, self.mod.load(self.mod.USAGE_LAST, {})['o2']['data']['seven_day']['utilization'])

    def test_a_cut_counts_more_than_an_earlier_reading(self):
        self.start(supervisors=4)
        self.reading({'five_hour': {'utilization': 10}}, NOW - HOUR)
        first = self.turns(1)[1]
        self.assertEqual(2, len(first))
        for sid in first:
            self.cut(sid)
        self.assertEqual([0, 0, 1], [len(v) for v in self.turns(12, 25, 35).values()])

    def test_what_would_be_paid_as_extra_usage_is_not_tried_blindly(self):
        self.start(supervisors=2)
        self.reading({'five_hour': {'utilization': 99, 'resets_at': iso(START + 100 * MIN)}, 'extra_usage': {'is_enabled': True}}, NOW)
        self.assertEqual([0, 0, 2], [len(v) for v in self.turns(11, 90, 103).values()])
        self.assertIsNone(self.mod.spent_words(self.event()) or None)


class AskedOnceTests(Unread):
    def test_the_account_of_a_login_is_asked_once_and_remembered_while_it_cannot_be_asked(self):
        self.broken = False
        for n in range(5):
            self.clock(NOW + n * 30)
            self.assertEqual('o2', self.mod.cli_org())
        self.assertEqual(1, [what for _token, what in self.asked].count('profile'))
        self.clock(NOW + 3 * HOUR)
        self.mod.http_json.side_effect = urllib.error.URLError('down')
        self.assertEqual('o2', self.mod.cli_org())
        self.login('other')
        self.assertIsNone(self.mod.cli_org(), 'never the answer about another login')
