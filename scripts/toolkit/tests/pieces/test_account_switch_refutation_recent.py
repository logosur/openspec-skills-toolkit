"""Refutation of «only what is settled leaves the list» (a session cut inside a turn moments before the switch).

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_account_switch_refutation_recent -v   (from the repository root)
The list is the one `detect` makes; every send is judged by the real message gate.
"""
import json
import os
import subprocess
import time
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces import test_account_switch_hard_cases as hard
from scripts.toolkit.tests.pieces.test_account_switch_hard_cases import HOUR, NOW, ledger
from scripts.toolkit.tests.pieces.test_account_switch_refutation_wakes import MIN, Steps, cli, sid

DAY = 24 * HOUR
TAKEN = 'Message queued for session X: that session is busy, or its host is away. (delivery: queued; message_id: 1)'
REFUSED = ('Message not delivered to session X: it is not in Bypass permissions. (delivery: undelivered; message_id: 1)',
           '{"success":false,"message":"Not delivered to Claude Desktop session X"}')


def call(at):
    return {'type': 'assistant', 'timestamp': hard.iso(at), 'message': {'model': 'claude-opus-5-5', 'stop_reason': 'tool_use',
            'content': [{'type': 'tool_use', 'id': 't', 'name': 'Bash', 'input': {}}]}}


def result(at):
    return {'type': 'user', 'timestamp': hard.iso(at), 'message': {'content': [{'type': 'tool_result', 'content': 'ok'}]}}


def block(at, kind='text', stop=None):
    """One block of an answer, as the CLI writes them: a line each, before the tool call of the same answer."""
    return {'type': 'assistant', 'timestamp': hard.iso(at), 'message': {'model': 'claude-opus-5-5', 'stop_reason': stop,
            'content': [{'type': kind, kind: 'I run the tests now.'}]}}


SHAPES = {'result': lambda at: [call(at - 20), result(at)], 'call': lambda at: [result(at - 20), call(at)],
          'text before its call': lambda at: [call(at - 30), result(at - 20), block(at, 'text', 'tool_use')],
          'thinking': lambda at: [call(at - 30), result(at - 20), block(at, 'thinking')]}


class Recent(Steps):

    def setUp(self):
        super().setUp()
        self.sends, self.trace = [], []
        self.answers = True
        self.app = None      # what the app answers to a send, in the conversation of the sender: a text, or None for no answer to read

    def send(self, caller, target, text=None, cwd=None):
        """With `app`, the call has its id and its conversation, as the real one, and the app's answer is written after it."""
        if self.app is None:
            return super().send(caller, target, text, cwd)
        self.calls = getattr(self, 'calls', 0) + 1
        path, real = os.path.join(self.tmp, f'sender-{caller}.jsonl'), json.dumps
        named = {'transcript_path': path, 'tool_use_id': f'call{self.calls}'}
        with mock.patch.object(json, 'dumps', lambda o, **kw: real(dict(o, **named) if 'tool_input' in (o or ()) else o, **kw)):
            said = super().send(caller, target, text, cwd)
        if said is None:
            part = {'type': 'tool_result', 'tool_use_id': named['tool_use_id'], 'content': [{'type': 'text', 'text': self.app}]}
            with open(path, 'a') as fh:
                fh.write(json.dumps({'type': 'user', 'timestamp': hard.iso(self.now + 1), 'message': {'content': [part]}},
                                    separators=(',', ':')) + '\n')
        return said

    def again(self):
        super().again()
        for name in os.listdir(os.path.join(self.dirs['locks'], 'locks')):   # no supervisor of the case before
            os.remove(os.path.join(self.dirs['locks'], 'locks', name))

    def path(self, n):
        name = cli(n)
        return os.path.join(self.dirs['projects'], self.project('p-' + name).replace('/', '-').strip('-'), name + '.jsonl')

    def write(self, n, entries, raw='', mtime=None):
        with open(self.path(n), 'a') as fh:
            for entry in entries:
                fh.write(json.dumps(entry, separators=(',', ':')) + '\n')
            fh.write(raw)
        at = mtime if mtime is not None else self.now
        os.utime(self.path(n), (at, at))
        self.mod._TAILS.clear()

    def make(self, n, supervisor=True, entries=(), **kw):
        with mock.patch.object(hard, 'BIG', 300000):
            self.session(cli(n), supervisor=supervisor)
        last = max([hard_at(e) for e in entries] or [NOW - 600])
        self.write(n, entries, mtime=kw.pop('mtime', last), **kw)
        if not supervisor:
            ledger.record_decision(sid(n), 'approve', at=self.now, estimate={'tokens': 300000})

    def process(self, n, born, alive=True):
        """The record of its process in the CLI's registry."""
        with open(os.path.join(self.dirs['sessions'], f'{n}.json'), 'w') as fh:
            json.dump({'pid': os.getpid() if alive else 2 ** 22 + 1, 'sessionId': cli(n), 'startedAt': born * 1000}, fh)

    def switch(self, at=NOW, **kw):
        self.clock(at)
        return self.detect(**kw)

    def send_all(self, caller):
        for s in self.mine(caller):
            said = self.send(caller, s)
            self.trace.append((round(self.now - NOW), s[-2:], said and said[:90]))
            if said is None:
                self.sends.append(s)
                self.land(s) if self.answers else self.only_land(s)

    def only_land(self, s):
        self.write(int(s[-12:], 16), [{'type': 'user', 'isMeta': True, 'timestamp': hard.iso(self.now + 1),
                                       'origin': {'kind': 'peer', 'body': '[cambio de cuenta] sigue'}}])

    def work(self, caller, until, events=()):
        """The prompt of the task to the letter, with what happens meanwhile: `events` is [(second, function)]."""
        events = sorted(events, key=lambda e: e[0])
        self.send_all(caller)
        while self.now - NOW < until:
            while events and self.now - NOW >= events[0][0]:
                events.pop(0)[1]()
            status = self.next_remote(caller, wait=100)['status']
            if status == 'mine':
                self.send_all(caller)
            elif status not in ('wait', 'send'):
                self.done(caller)
                return status
            self.clock(self.now + 10)
        return 'too long'

    def rescues(self, until, every=15 * MIN):
        n = 0
        while self.now - NOW < until:
            n += 1
            self.clock(self.now + every)
            if self.take(f'r{n}', False):
                self.work(f'r{n}', self.now - NOW + 10 * MIN)

    def whole(self, claim_at=30, until=45 * MIN, events=()):
        for at, happens in sorted(events, key=lambda e: e[0]):
            if at <= claim_at:
                self.clock(NOW + at)
                happens()
        events = [e for e in events if e[0] > claim_at]
        self.clock(NOW + claim_at)
        status = self.take() and self.work('task', until / 2, events)
        self.rescues(until)
        return status


def hard_at(entry):
    return hard.switch_event._iso_epoch(entry['timestamp']) if hasattr(hard, 'switch_event') else \
        __import__('calendar').timegm(time.strptime(entry['timestamp'][:19], '%Y-%m-%dT%H:%M:%S'))


class Cases(Recent):

    def each(self, supervisor):
        for shape, entries in SHAPES.items():
            for before in (5, 119, 121, 0, -2):
                with self.subTest(shape=shape, before=before, supervisor=supervisor):
                    self.again()
                    self.sends, self.trace = [], []
                    self.use()
                    self.make(0, supervisor, entries(NOW - before))
                    event = self.switch()     # -2: the process wrote that line two seconds after the switch was noticed, and died
                    listed = [s['kind'] for s in event['sessions']]
                    status = self.whole(until=20 * MIN)
                    self.assertEqual([sid(0)], self.sends, (listed, status, self.trace))

    def test_1_supervisor_cut(self):
        self.each(True)

    def test_1_worker_cut(self):
        self.each(False)

    def relaunched(self, entries, written, supervisor=True, claim_at=20):
        self.use()
        self.make(0, supervisor, entries)
        kinds = [s['kind'] for s in self.switch()['sessions']]
        self.whole(claim_at, 30 * MIN, [(at, lambda e=e: self.write(0, [e])) for at, e in written])
        self.assertEqual([], self.sends, (kinds, self.trace))

    def test_2_relaunched_and_it_answers_soon(self):
        self.relaunched([call(NOW - 20), result(NOW - 3)], [(10, result(NOW + 10)), (40, call(NOW + 40)), (200, result(NOW + 200))])

    def test_2_relaunched_listed_as_a_watcher(self):
        """Its last entry was the call of a tool, so the list took it for a supervisor at rest."""
        self.relaunched([result(NOW - 20), call(NOW - 3)], [(10, result(NOW + 10)), (40, call(NOW + 40))])

    def test_2_relaunched_and_it_thinks_for_three_minutes(self):
        """Silent for longer than the two minutes, in a process that was born after the switch and lives."""
        self.process(0, NOW + 5)
        self.relaunched([call(NOW - 20), result(NOW - 3)], [(10, result(NOW + 10)), (200, call(NOW + 200))])

    def test_2_the_same_silence_is_a_cut_without_such_a_process(self):
        for name, born, alive in (('born before', NOW - 60, True), ('dead', NOW + 5, False)):
            with self.subTest(name):
                self.again()
                self.sends, self.trace = [], []
                self.use()
                self.process(0, born, alive)
                self.make(0, True, [call(NOW - 20), result(NOW - 3)])
                self.switch()
                self.whole(20, 30 * MIN, [(10, lambda: self.write(0, [result(NOW + 10)]))])
                self.assertEqual([sid(0)], self.sends, self.trace)

    def test_2_a_silence_without_end_is_sent_one_at_fifteen_minutes(self):
        """Its process lives and never answers: the doubt has a limit, and the switch ends."""
        for supervisor in (True, False):
            with self.subTest(supervisor=supervisor):
                self.again()
                self.sends, self.trace = [], []
                self.use()
                self.process(0, NOW + 5)
                self.make(0, supervisor, [call(NOW - 20), result(NOW - 3)])
                self.switch()
                self.whole(20, 60 * MIN, [(10, lambda: self.write(0, [result(NOW + 10)]))])
                self.assertEqual([sid(0)], self.sends, self.trace)
                (at,) = [at for at, _, said in self.trace if said is None]
                self.assertGreaterEqual(at, 15 * MIN)
                self.assertLess(at, 30 * MIN)
                self.assertTrue(self.event()['done'])

    def ended(self, supervisor, late):
        """The app says that it closed it with a task in the background."""
        self.use()
        end = block(NOW - 3, 'text', 'end_turn')
        self.make(0, supervisor, [call(NOW - 20), result(NOW - 8)] + ([] if late else [end]))
        log = os.path.join(self.tmp, 'main.log')
        with open(log, 'w') as fh:
            fh.write(time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(NOW - 1))
                     + f' [info] Session {sid(0)} torn down with 1 live task(s)\n')
        with mock.patch.object(self.mod, 'APP_LOG', log):
            torn = self.mod.torn_down_sessions()
            kinds = [s['kind'] for s in self.switch()['sessions']]
            if late:
                self.write(0, [end], mtime=NOW + 1)
            self.whole(until=40 * MIN)
        self.assertEqual([sid(0)], self.sends, (torn, kinds, self.trace, self.event()['done']))

    def test_3_ended_by_itself_with_a_background_task(self):
        for supervisor in (False, True):
            for late in (False, True):
                with self.subTest(supervisor=supervisor, last_line_written_after_the_list=late):
                    self.again()
                    self.sends, self.trace = [], []
                    self.ended(supervisor, late)

    def test_4_back_within_ten_minutes(self):
        for answers in (True, False):
            for second in (60, 140, 420):
                with self.subTest(second=second, the_first_notice_is_answered=answers):
                    self.again()
                    self.sends, self.trace, self.answers = [], [], answers
                    self.use()
                    self.make(0, True, [call(NOW - 20), result(NOW - 3)])
                    self.make(1, True, [call(NOW - 20), result(NOW - 300)])
                    self.switch()
                    for n in (0, 1):
                        name = f'local_{cli(n)}.json'
                        os.makedirs(os.path.join(self.dirs['app'], 'a', 'o1'), exist_ok=True)
                        with open(os.path.join(self.dirs['app'], 'b', 'o2', name)) as fh, \
                                open(os.path.join(self.dirs['app'], 'a', 'o1', name), 'w') as out:
                            out.write(fh.read())
                    self.clock(NOW + 8)
                    self.write(0, [result(NOW + 8)])
                    self.clock(NOW + 20)
                    self.take()
                    self.work('task', second - 10)
                    first = list(self.sends)
                    self.clock(NOW + second)
                    self.accounts['new'] = ({'uuid': 'o1', 'organization_type': 'claude_max'}, self.accounts['new'][1])
                    for path in hard.glob.glob(self.mod.USAGE_CACHE):
                        os.remove(path)
                    self.sends, self.answers = [], True
                    listed = [s['sessionId'] for s in self.detect('a', 'o1', ('b', 'o2'))['sessions']]
                    self.clock(NOW + second + 20)
                    self.take('second')
                    self.work('second', second + 20 * MIN)
                    self.rescues(50 * MIN)
                    self.assertEqual(listed, sorted(self.sends), (first, self.trace))
                    self.assertIn(sid(0), self.sends if not (first and answers) else [*self.sends, sid(0)])
                    self.assertTrue(self.event()['done'])

    def test_5_the_gate_holds_the_one_in_doubt(self):
        self.use()
        self.make(0, True, [call(NOW - 20), result(NOW - 3)])
        self.switch()
        self.clock(NOW + 8)
        self.write(0, [result(NOW + 8)])
        self.clock(NOW + 20)
        self.take()
        self.assertEqual([], self.mine('task'))
        self.assertIsNotNone(self.send('task', sid(0)), 'the gate lets through a notice that the list holds')

    def test_5_then_another_claims_it(self):
        self.use()
        self.make(0, True, [call(NOW - 20), result(NOW - 3)])
        self.switch()
        self.clock(NOW + 8)
        self.write(0, [result(NOW + 8)])
        self.clock(NOW + 20)
        self.take()
        self.assertEqual([], self.mine('task'))
        self.rescues(60 * MIN)
        self.assertEqual([sid(0)], self.sends, self.trace)
        self.assertTrue(self.event()['done'])

    def test_6_transcripts_that_cannot_be_read(self):
        half = '{"type":"assistant","timestamp":"' + hard.iso(NOW - 1) + '","message":{"content":[{"type":"te'
        cases = {'half line after a result': ([call(NOW - 20), result(NOW - 3)], half, 1),
                 'half line of the final answer': ([call(NOW - 20), result(NOW - 3)], half, 1),
                 'half line after an ended turn': ([block(NOW - 3, 'text', 'end_turn')], half, 1)}
        for supervisor in (True, False):
            for name, (entries, raw, expected) in cases.items():
                with self.subTest(name, supervisor=supervisor):
                    self.again()
                    self.sends, self.trace = [], []
                    self.use()
                    self.make(0, supervisor, entries, raw=raw)
                    if not supervisor and 'ended' in name:
                        expected = 0
                    kinds = [s['kind'] for s in self.switch()['sessions']]
                    self.whole()
                    self.assertEqual([sid(0)] * expected, self.sends, (kinds, self.trace))
                    self.assertTrue(self.event()['done'])

    def test_6_truncated_or_unreadable_after_the_list(self):
        for supervisor in (True, False):
            for how in ('empty', 'garbage', 'unreadable'):
                with self.subTest(how, supervisor=supervisor):
                    self.again()
                    self.sends, self.trace = [], []
                    self.use()
                    self.make(0, supervisor, [call(NOW - 20), result(NOW - 3)])
                    self.switch()
                    path = self.path(0)
                    if how != 'unreadable':
                        with open(path, 'w') as fh:
                            fh.write('' if how == 'empty' else '\x00\x01{]\n' * 50)
                        os.utime(path, (NOW - 3, NOW - 3))
                        self.whole()
                    else:
                        os.rename(path, path + '.kept')
                        os.mkdir(path)      # nobody can read it, root neither
                        self.land = lambda s: None
                        try:
                            self.whole()
                        finally:
                            os.rmdir(path)
                            os.rename(path + '.kept', path)
                            del self.land
                    self.assertEqual(2 if how == 'unreadable' else 1, len(self.sends), self.trace)   # no answer can be seen

    def test_6_a_notice_that_never_lands_is_sent_twice_at_most(self):
        """The app took it, and it is not seen in the conversation."""
        self.use()
        self.app = TAKEN
        self.make(0, True, [call(NOW - 300), result(NOW - 290)])
        self.land = lambda s: None
        self.switch()
        self.whole()
        self.assertEqual([sid(0)] * 2, self.sends, self.trace)
        self.assertTrue(self.event()['done'])

    def test_1_an_error_of_the_api_after_the_switch_is_not_coming_back(self):
        """The token of the old account is refused (401) just after the switch: the session is as stopped as before."""
        for supervisor in (True, False):
            for before in (False, True):
                with self.subTest(supervisor=supervisor, error_before_the_switch=before):
                    self.again()
                    self.sends, self.trace = [], []
                    self.use()
                    at = NOW - 2 if before else NOW + 5
                    error = dict(block(at, 'text', 'stop_sequence'), isApiErrorMessage=True)
                    error['message']['content'][0]['text'] = 'API Error: 401 authentication_error'
                    self.make(0, supervisor, [call(NOW - 20), result(NOW - 8)] + ([error] if before else []))
                    self.switch()
                    self.whole(until=40 * MIN, events=[] if before else [(5, lambda: self.write(0, [error]))])
                    self.assertEqual([sid(0)], self.sends, self.trace)

    def test_7_a_date_of_the_file_in_the_future(self):
        for ahead in (90, 10 * MIN, 3 * HOUR, 30 * DAY):
            with self.subTest(ahead=ahead):
                self.again()
                self.sends, self.trace = [], []
                self.use()
                self.make(0, True, [call(NOW - 20), result(NOW - 3)], mtime=NOW + ahead)
                self.switch()
                status = self.whole(until=60 * MIN)
                self.assertEqual([sid(0)], self.sends, (status, self.trace, self.event()['done'], self.supervisors_left()))

    def test_8_one_in_doubt_for_ever_ends(self):
        self.use()
        self.make(0, True, [call(NOW - 20), result(NOW - 3)], mtime=NOW + 400 * DAY)
        self.make(1, True, [call(NOW - 20), result(NOW - 3)])
        self.switch()
        status = self.whole(until=60 * MIN)
        seen = {}
        for days in (0.1, 1, 3, 6.9, 7.1, 15):
            self.clock(NOW + days * DAY)
            event = self.event()
            seen[days] = (event['done'], self.mod.event_expired(event), bool(self.mod.rescue_due(event)))
        self.assertEqual([True, True], [seen[7.1][0] or seen[7.1][1], seen[15][0] or seen[15][1]])
        self.assertIn(sid(1), self.sends)
        self.assertNotEqual('too long', status, 'the task that claimed it never ends')
        self.assertTrue(seen[1][0] or seen[1][1], 'open for a day because of one file')

    def test_8_the_late_notice_names_it_and_the_audit_ends(self):
        self.use()
        self.answers = False
        self.make(0, True, [call(NOW - 20), result(NOW - 3)], mtime=NOW + 400 * DAY)
        self.switch()
        self.whole(until=20 * MIN)
        self.clock(NOW + 40 * MIN)
        with mock.patch.object(self.mod, 'catch_up', lambda: None):
            self.assertIn(sid(0), ' '.join(self.mod.supervisors_notice()))
        found = self.mod.audit_supervisors(self.event())
        self.assertEqual('difference', found['status'])

    def test_8_the_next_switch_replaces_it(self):
        self.use()
        self.make(0, True, [call(NOW - 20), result(NOW - 3)], mtime=NOW + 400 * DAY)
        self.switch()
        self.clock(NOW + 20)
        self.take()
        old = self.event()['id']
        self.clock(NOW + HOUR)
        os.makedirs(os.path.join(self.dirs['app'], 'a', 'o1'), exist_ok=True)
        self.detect('a', 'o1', ('b', 'o2'))
        self.assertNotEqual(old, self.event()['id'])



class TwoNoticesAtMost(Recent):
    """A notice settles nothing: the answer after it does. The second one is the last."""

    def setUp(self):
        super().setUp()
        self.answers = False      # the message arrives, and its process dies before it answers

    def one(self, supervisor):
        self.again()
        self.sends, self.trace = [], []
        self.use()
        self.make(0, supervisor, [call(NOW - 300), result(NOW - 290)])
        self.switch()

    def supervisor_of(self, checkout):
        """The lock of a live supervisor of this repository."""
        subprocess.run(['git', '-C', checkout, 'init', '-q'], check=True)
        with open(os.path.join(self.dirs['locks'], 'locks', 'hers.json'), 'w') as fh:
            json.dump({'key': 'hers', 'project': 'hers', 'session_id': 'local_hers', 'checkout': checkout,
                       'heartbeat': hard.iso(self.now)}, fh)

    def row(self):
        (row,) = self.event()['sessions'] + self.event().get('woken', [])
        return row

    def test_unanswered_twice_it_is_named_and_the_switch_ends(self):
        for supervisor in (True, False):
            for lands in (True, False):
                with self.subTest(supervisor=supervisor, lands=lands):
                    self.one(supervisor)
                    self.app = TAKEN
                    with mock.patch.object(self, 'only_land', self.only_land if lands else lambda s: None):
                        self.whole(until=40 * MIN)
                    self.assertEqual([sid(0)] * 2, self.sends, self.trace)
                    first, second = [at for at, _, said in self.trace if said is None]
                    self.assertGreaterEqual(second - first, 10 * MIN)
                    event = self.event()
                    self.assertTrue(event['done'])
                    self.assertEqual('perdida', self.mod.not_now(self.row(), event['at']))
                    self.notes.clear()
                    self.clock(NOW + 50 * MIN)
                    with mock.patch.object(self.mod, 'catch_up', lambda: None):
                        for _ in range(2):
                            self.assertIn(sid(0), ' '.join(self.mod.supervisors_notice()))
                    self.assertEqual(1, len(self.notes), 'he is told once')
                    self.assertIn('no recuperada', str(self.notes))
                    found = [c for c in (self.mod.audit_supervisors(event), *self.mod.audit_unanswered(event))
                             if c['status'] == 'difference']
                    self.assertEqual([['supervisors'], ['unanswered']][not supervisor], [c['check'] for c in found])

    @unittest.expectedFailure      # as in main
    def test_unanswered_twice_where_a_supervisor_looks_after_it_only_she_is_told(self):
        from supervisor import providers
        for supervised in ('its project', 'another project', None):
            he_hears = supervised != 'its project'
            with self.subTest(supervised=supervised):
                self.one(False)
                cwd = self.row()['cwd']
                if supervised:
                    self.supervisor_of(cwd if supervised == 'its project' else self.project('elsewhere'))
                self.app = TAKEN
                self.whole(until=40 * MIN)
                self.notes.clear()
                self.clock(NOW + 50 * MIN)
                with mock.patch.object(self.mod, 'catch_up', lambda: None):
                    lines = ' '.join(self.mod.supervisors_notice())
                event = self.event()
                self.assertEqual((he_hears,) * 3, tuple(sid(0) in str(x) for x in (self.notes, lines, self.mod.audit_unanswered(event))))
                self.assertEqual(not he_hears, 'decide la supervisora' in str(self.mod.audit_resumed(event)))
                with mock.patch.object(providers, 'account_switch_module', lambda: self.mod):
                    self.assertEqual({sid(0): 'switch'}, {i: c['reason'] for i, c in providers.switch_cuts().items()})
                    self.write(0, [call(self.now)])
                    self.assertEqual({}, providers.switch_cuts(), 'until it moves')
                self.assertNotIn(sid(0), str(self.mod.audit_resumed(event)))

    def test_done_waits_for_the_answer_or_the_second_notice(self):
        for supervisor in (True, False):
            with self.subTest(supervisor=supervisor):
                self.one(supervisor)
                self.clock(NOW + 30)
                self.take()
                self.send_all('task')
                self.assertEqual([sid(0)], self.sends)
                for minute in (1, 6, 9):
                    self.clock(NOW + minute * MIN)
                    self.assertIn('no ha terminado', self.done())
                self.assertFalse(self.event().get('done'))
                self.write(0, [call(self.now)])
                self.done()
                self.assertTrue(self.event()['done'])

    def test_the_gate_lets_no_third_one_go(self):
        self.one(False)
        self.app = TAKEN
        self.clock(NOW + 30)
        self.take()
        self.assertIsNone(self.send('task', sid(0)))
        self.assertIsNotNone(self.send('task', sid(0)), 'nor a second one at once')
        self.clock(NOW + 11 * MIN)
        self.assertIsNone(self.send('task', sid(0)))
        for minute in (12, 22):
            self.clock(NOW + minute * MIN)
            self.assertIn('no recibe ahora', self.send('task', sid(0)))
        self.assertEqual(2, len(self.event()['sessions'][0]['sent']))

    def test_one_the_app_refused_is_no_notice_and_is_tried_until_the_hour_is_over(self):
        for supervisor in (True, False):
            for self.app in REFUSED:
                with self.subTest(supervisor=supervisor, app=self.app):
                    self.one(supervisor)
                    self.notes.clear()
                    with mock.patch.object(self, 'only_land', lambda s: None):
                        self.whole(until=90 * MIN)
                    left = [at for at, _, said in self.trace if said is None]
                    self.assertGreaterEqual(len(left), 4, self.trace)
                    self.assertTrue(all(b - a >= 10 * MIN for a, b in zip(left, left[1:])), left)
                    self.assertLess(left[-1], 75 * MIN, 'and not for ever')
                    event = self.event()
                    self.assertEqual([], self.mod.notices(self.row(), event['at']))
                    self.assertEqual('perdida', self.mod.not_now(self.row(), event['at']))
                    with mock.patch.object(self.mod, 'catch_up', lambda: None):
                        self.mod.supervisors_notice()
                    self.assertIn('la app no entregó', str(self.notes))
                    self.assertNotIn('no ha contestado', str(self.notes))

    def test_the_second_one_is_not_asked_about_again(self):
        self.assertGreaterEqual(self.mod.ANSWER_WAIT, ledger.RETURN_S)
        self.one(False)
        self.whole(until=40 * MIN)
        self.assertEqual(2, len(self.sends))
        self.assertEqual({}, ledger.pending(), 'he said yes to it once')

    def test_a_long_thought_after_the_notice_is_no_silence(self):
        self.one(True)
        self.process(0, NOW + 40)
        self.whole(until=30 * MIN, events=[(9 * MIN, lambda: self.write(0, [call(NOW + 9 * MIN)]))])
        self.assertEqual([sid(0)], self.sends, self.trace)
        self.assertTrue(self.event()['done'])

    def test_a_later_cut_by_the_limit_counts_anew(self):
        self.one(False)
        self.whole(until=20 * MIN)
        self.assertEqual(2, len(self.sends))
        self.say(cli(0), self.now, limit=True)
        self.clock(self.now + MIN)
        self.assertEqual([], self.mod.notices(self.row(), self.event()['at']))


class RunningAtTheSwitch(Recent):
    """Only what the switch stopped is sent its notice: the app's own log says which processes lived, and its interruption is not his."""

    def setUp(self):
        super().setUp()
        self.log = os.path.join(self.tmp, 'main.log')
        patched = mock.patch.object(self.mod, 'APP_LOG', self.log)
        patched.start()
        self.addCleanup(patched.stop)

    def closes(self, n, at, how='query iterator completed'):
        with open(self.log, 'a') as fh:
            fh.write(time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(at)) + f' [info] Session {sid(n)} {how}\n')

    def another_closes(self):
        """The log can be read: it shows what the app closed at the switch."""
        self.closes(8, NOW - 2)

    def stopped(self, at):
        return {'type': 'user', 'timestamp': hard.iso(at),
                'message': {'content': [{'type': 'text', 'text': '[Request interrupted by user for tool use]'}]}}

    def sent(self, entries, *log, supervisor=False, until=40 * MIN, others=False):
        self.again()
        self.sends, self.trace = [], []
        open(self.log, 'w').close()
        self.use()
        self.make(0, supervisor, entries)
        for line in log:
            self.closes(0, *line)
        if others:
            self.another_closes()
        self.switch()
        self.whole(until=until)
        return self.sends

    def named(self):
        return [s['sessionId'] for s in self.mod.found_late()]

    def test_a_command_of_forty_minutes_whose_process_the_app_closed(self):
        old = [result(NOW - 41 * MIN), call(NOW - 40 * MIN)]
        for how in ('query iterator completed', 'torn down with 2 live task(s) — settling as stopped'):
            self.assertEqual([sid(0)], self.sent(old, (NOW - 2, how)), self.trace)
            self.assertEqual([], self.named())
        for when in (NOW - 30 * MIN, NOW + 30 * MIN):      # closed by something else
            self.assertEqual([], self.sent(old, (when,), others=True))
            self.assertEqual([sid(0)], self.named())
            self.assertIn('parada antes del cambio', str(self.mod.audit_resumed(self.event())))
            self.assertNotEqual('difference', self.mod.audit_resumed(self.event())['status'])

    @unittest.expectedFailure      # as in main
    def test_a_log_that_shows_nothing_of_the_switch_proves_nothing(self):
        """Nobody knows whether the switch stopped it: a difference, and the owner hears its name once when nobody supervises it."""
        old = [result(NOW - 41 * MIN), call(NOW - 40 * MIN)]
        for lines in ((), ((NOW - 30 * MIN,),)):
            for supervised in (False, True):
                with self.subTest(lines=lines, supervised=supervised), \
                        mock.patch.object(self.mod, 'left_to_her', lambda event, s: supervised):
                    self.assertEqual([], self.sent(old, *lines))
                    self.assertEqual([sid(0)], self.named(), 'its supervisor hears of it')
                    found = self.mod.audit_resumed(self.event())
                    self.assertEqual('difference', found['status'])
                    self.assertIn(sid(0), str(found['details']))
                    self.notes.clear()
                    for _ in range(3):
                        self.mod.tell_stopped()
                    self.assertEqual(0 if supervised else 1, len([n for n in self.notes if sid(0) in str(n)]), self.notes)

    def test_a_log_that_cannot_be_read_proves_nothing(self):
        folder = os.path.join(self.tmp, 'log-folder')
        os.mkdir(folder)
        for where in (folder, os.path.join(self.tmp, 'no-log')):
            with self.subTest(where=where), mock.patch.object(self.mod, 'APP_LOG', where):
                self.assertEqual([], self.sent([result(NOW - 41 * MIN), call(NOW - 40 * MIN)], others=True))
                self.assertEqual(['unread'], [s['unproven'] for s in self.mod.found_late()])
                self.assertEqual('difference', self.mod.audit_resumed(self.event())['status'])

    def test_a_log_that_was_read_and_rotates_still_counts(self):
        self.assertEqual([], self.sent([result(NOW - 41 * MIN), call(NOW - 40 * MIN)], others=True))
        open(self.log, 'w').close()
        event = self.event()
        self.mod.refresh_stopped(event)      # a later pass, while the switch is open
        self.assertEqual([(sid(0), 'stopped')], [(s['sessionId'], s['unproven']) for s in event['found_late']])
        self.assertEqual('ok', self.mod.audit_resumed(self.event())['status'])
        self.assertEqual([], self.mod.audit_found_late(self.event()))

    def test_the_logout_may_be_long_before_the_new_account_signs_in(self):
        gone = NOW - 25 * MIN
        entries = [result(gone - 20 * MIN), call(gone - 19 * MIN)]
        out = mock.patch.object(self.mod, 'logout_moment', lambda *a: gone)
        with out:
            self.assertEqual([sid(0)], self.sent(entries, (gone + 1,)), self.trace)
            self.assertEqual([sid(0)], self.sent([call(gone - 20), result(gone - 3)]), self.trace)

    def test_the_log_that_says_it_comes_later(self):
        self.sent([], until=0)
        self.again()
        self.sends, self.trace = [], []
        open(self.log, 'w').close()
        self.use()
        self.make(0, False, [result(NOW - 41 * MIN), call(NOW - 40 * MIN)])
        self.assertEqual([], self.switch()['sessions'])
        self.assertEqual([sid(0)], self.named())
        self.closes(0, NOW - 1)
        self.whole()
        self.assertEqual([sid(0)], self.sends, self.trace)
        self.assertEqual([], self.named())

    def test_an_interruption_is_the_apps_only_in_the_moment_it_closes_it(self):
        turn = [result(NOW - 90), call(NOW - 60)]
        self.assertEqual([sid(0)], self.sent([*turn, result(NOW - 2), self.stopped(NOW - 2)], (NOW - 2,)), self.trace)
        self.assertEqual([sid(0)], self.sent([*turn, result(NOW - 2), self.stopped(NOW - 2)]), self.trace)      # no log to read
        self.assertEqual([], self.sent([*turn, self.stopped(NOW - 40)], (NOW - 2,)), 'his, and its process went on alive')
        self.assertEqual([], self.named())
        self.assertEqual([sid(0)], self.sent([*turn, self.stopped(NOW - 40)], (NOW - 2,), supervisor=True), 'its watcher died')
        self.assertEqual('watcher', (self.event()['sessions'] + self.event().get('woken', []))[0]['kind'])

    def test_what_the_pause_stopped_minutes_before(self):
        entries = [result(NOW - 6 * MIN), call(NOW - 5 * MIN)]
        with mock.patch.object(self.mod, 'paused_project', lambda cwd: True):
            for paused_at, expected in ((NOW - 5 * MIN, []), (NOW - 60 * MIN, [sid(0)])):
                with mock.patch.object(self.mod, 'paused_since', lambda cwd: paused_at):
                    self.assertEqual(expected, self.sent(entries, (NOW - 2,)), self.trace)

    def test_the_mark_of_the_pause_says_since_when(self):
        marker = mock.Mock(paused_marker=lambda cwd: {'paused_at': hard.iso(NOW)},
                           parse_iso=lambda text: __import__('datetime').datetime.fromisoformat(text.replace('Z', '+00:00')))
        with mock.patch.object(self.mod, '_PAUSE', [marker]):
            self.assertEqual(NOW, self.mod.paused_since(self.tmp))
        with mock.patch.object(self.mod, '_PAUSE', [mock.Mock(paused_marker=lambda cwd: None)]):
            self.assertEqual(0, self.mod.paused_since(self.tmp))

    def test_a_prompt_answered_in_the_first_seconds_is_a_turn(self):
        prompt = {'type': 'user', 'timestamp': hard.iso(NOW + 1), 'message': {'content': 'go on'}}
        self.assertEqual([], self.sent([call(NOW - 20), result(NOW - 3), prompt, block(NOW + 3, 'text', 'end_turn')]))
        self.assertEqual([], self.sent([call(NOW - 20), result(NOW - 3), prompt, call(NOW + 3)]), 'a turn since the switch, not a cut')
        self.assertEqual([sid(0)], self.sent([call(NOW - 20), result(NOW - 3), call(NOW + 3)]))
        self.assertEqual([], self.sent([call(NOW - 20), result(NOW - 3), call(NOW + 30)]), 'a dead process writes no longer')

    @unittest.expectedFailure      # as in main
    def test_a_supervisor_asleep_or_archived_looks_after_nothing(self):
        """Whoever may be told, only what its watcher says counts (`hers_to_hear`), and it has to be one that runs."""
        from supervisor import interrupted
        cut = {'id': sid(0), 'reason': 'switch', 'since': NOW, 'text': ''}
        lock = {'checkout': self.tmp, 'session_id': sid(7), 'heartbeat': hard.iso(self.now)}
        cases = (('alive', lock, None, True), ('not its own', lock, 'hers', False), ('asleep or archived', lock, 'alone', False),
                 ('in pause', lock, 'paused', False), ('dead for days', dict(lock, heartbeat=hard.iso(self.now - 2 * 86400)), None, False))
        for name, owner, why, expected in cases:
            with self.subTest(name), mock.patch.object(self.mod, 'supervisor_locks', lambda: [owner]), \
                    mock.patch.object(self.mod, 'cuts_to_tell', lambda event: [cut]), \
                    mock.patch.object(interrupted, 'hers_to_hear', lambda *a: set() if why == 'hers' else {sid(0)}), \
                    mock.patch.object(self.mod, 'paused_project', lambda cwd: why == 'paused'), \
                    mock.patch.object(self.mod, 'leave_alone', lambda s, cwd=None: why == 'alone' and s == sid(7)):
                event = {'id': 'sw1', 'at': NOW}
                self.mod.look_at_hers(event)
                self.assertEqual(expected, self.mod.left_to_her(event, {'sessionId': sid(0)}))


if __name__ == '__main__':
    unittest.main()
