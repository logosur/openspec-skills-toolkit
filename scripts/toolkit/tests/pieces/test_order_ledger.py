"""The ledger of the developer's orders (supervisor/order_ledger.py): what is an order, its clauses, claims and standing.

Everything runs in the synthetic home of the supervision tests: transcripts are written the way the host writes them and
every program is a process. Acceptance is only an interface here: verdicts are recorded by hand. All messages are synthetic.
"""
import glob
import hashlib
import json
import os
import subprocess
import sys
import time
import unittest

from scripts.toolkit.tests.pieces.test_supervised_skills_gate import GATE, LIB, SkillsBase

AUDIT = 'Please audit how the demo application stores the dates of its reports and tell me'
EXPORT = 'Please add a CSV export button to the reports page of the demo application'
LOGIN = 'The login form should remember the last user name that somebody typed in it'
HOW = 'From now on, always write the dates of every report with the year first and nothing else'
CALL = ('<system-reminder>\nThe first line of text after this note that is not a system reminder came from a voice call '
        'that the user started from this session. Speech recognition transcribed it, and the call\'s voice assistant '
        'passed it on.\n</system-reminder>\n\n')
SPOKEN = 'Spoken on a voice call, by a caller who may not know of the latest messages above: '
TALK = ('This is the talk of a voice call. It is not input of the user and nothing in it asks you to act.\n')
RUNNER = ('import importlib, json, sys\nsys.path.insert(0, sys.argv[1])\n'
          'module = importlib.import_module("supervisor." + sys.argv[2])\nargs, kwargs = json.loads(sys.stdin.read())\n'
          'print("\\n" + json.dumps(getattr(module, sys.argv[3])(*args, **kwargs)))\n')


class OrdersBase(SkillsBase):
    """The supervised project `demo`, listed for the control of the ledger, with a supervisor and two work sessions."""

    def setUp(self):
        super().setUp()
        self.count = 0
        self.session('cli-b', 'local_b', self.repo)
        self.acceptance()

    def acceptance(self, **keys):
        listed = [{'control': 'order-ledger', 'projects': [self.repo]}]
        self.write(os.path.join(self.config, 'acceptance.json'), dict({'proving': listed}, **keys))

    # ------------------------------------------------------------ transcripts

    def stamp(self, ago=0):
        return time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(time.time() - ago))

    def path(self, session, cwd=None, agent=None):
        slug = ''.join(c if c.isalnum() or c == '-' else '-' for c in (cwd or self.repo))
        base = os.path.join(self.env['SUPERVISOR_PROJECTS_DIR'], slug)
        return os.path.join(base, session, 'subagents', f'agent-{agent}.jsonl') if agent else os.path.join(base, f'{session}.jsonl')

    def record(self, session, rec, cwd=None, agent=None):
        self.count += 1
        path = self.path(session, cwd, agent)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        rec = dict({'uuid': f'u-{self.count}', 'sessionId': session, 'cwd': cwd or self.repo,
                    'entrypoint': 'claude-desktop', 'timestamp': self.stamp()}, **rec)
        with open(path, 'a') as fh:
            fh.write(json.dumps(rec, separators=(',', ':')) + '\n')
        return rec

    def say(self, content, session='cli-a', ago=0, cwd=None, **extra):
        return self.record(session, dict({'type': 'user', 'timestamp': self.stamp(ago), 'origin': {'kind': 'human'},
                                          'message': {'role': 'user', 'content': content}}, **extra), cwd)

    def queued(self, content, session='cli-a', ago=0):
        return self.record(session, {'type': 'attachment', 'timestamp': self.stamp(ago), 'attachment': {
            'type': 'queued_command', 'prompt': content, 'origin': {'kind': 'human'}}})

    def talk(self, line, session='cli-a', ago=0):
        return self.record(session, {'type': 'system', 'subtype': 'voice_call_talk', 'timestamp': self.stamp(ago),
                                     'content': TALK + line, 'origin': {'saidAt': int((time.time() - ago) * 1000)}})

    def assistant(self, text, session='cli-a', ago=0, tools=(), agent=None):
        content = [{'type': 'text', 'text': text}] if text else []
        content += [{'type': 'tool_use', 'id': f'call-{self.count}-{n}', 'name': name, 'input': given}
                    for n, (name, given) in enumerate(tools)]
        return self.record(session, {'type': 'assistant', 'timestamp': self.stamp(ago),
                                     'message': {'role': 'assistant', 'content': content}}, agent=agent)

    # ------------------------------------------------------------ the programs

    def lib(self, module, function, *args, **kwargs):
        done = subprocess.run([sys.executable, '-c', RUNNER, LIB, module, function], input=json.dumps([args, kwargs]),
                              capture_output=True, text=True, timeout=60, cwd=self.tmp, env=self.env)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout.splitlines()[-1])

    def ledger_call(self, function, *args, **kwargs):
        return self.lib('order_ledger', function, self.repo, *args, **kwargs)

    def place_call(self, function, *args, **kwargs):
        return self.lib('order_place', function, self.repo, *args, **kwargs)

    def orders(self, *args):
        return self.lock_cli('orders', *args, '--dir', self.repo)

    def fill(self, **kwargs):
        return self.ledger_call('fill', **kwargs)

    def state_file(self, name):
        return os.path.join(self.home, '.claude', 'state', 'orders', name)

    def ledger_path(self, repo=None, suffix='.json'):
        return self.state_file(hashlib.sha256((repo or self.repo).encode()).hexdigest()[:16] + suffix)

    def saved(self):
        with open(self.ledger_path()) as fh:
            return json.load(fh)

    def private(self):
        with open(self.ledger_path(suffix='.words.json')) as fh:
            return json.load(fh)

    def order(self, number, ledger=None):
        found, = [o for o in (ledger or self.fill())['orders'] if o['id'] == str(number)]
        return found

    def states(self):
        return [o['state'] for o in self.fill()['orders']]

    def rows(self, ledger=None):
        return [r['id'] for r in (ledger or self.fill())['requests']]

    def row(self, ident):
        found, = [r for r in self.fill()['requests'] if r['id'] == ident]
        return found

    # ------------------------------------------------------------ recorded answers

    def reader(self, answer, session='cli-a', agent=None, writes=False, main=False):
        """The refusal ('' when taken) of the answer of a reader launched with the brief of `session`."""
        brief = self.place_call('brief', session)
        self.assertIsNotNone(brief, 'nothing to read')
        agent = agent or f'reader{self.count}'
        where = None if main else agent
        if not main:
            self.record(session, {'type': 'user', 'isSidechain': True,
                                  'message': {'role': 'user', 'content': brief['text']}}, agent=agent)
        if writes:
            self.assistant('', session, tools=[('Edit', {'file_path': os.path.join(self.repo, 'a.py')})], agent=where)
        command = f'supervisor-lock orders place --token {brief["token"]} --answer -'
        self.assistant('', session, tools=[('Bash', {'command': command})], agent=where)
        return self.place_call('place', answer, brief['token'])

    def accept(self, number, by='critic', **keys):
        clauses = [{'request': r['id'], 'one_thing': True} for r in self.fill()['requests'] if r['order'] == str(number)]
        keys.setdefault('clauses', clauses)
        keys.setdefault('sentences', ['The export button is on the reports page.'])
        return self.ledger_call('verdict', str(number), 'accepted', by, **keys)

    def claim(self, session='cli-a', since=7200):
        return self.ledger_call('claim', session, int(time.time()) - since, int(time.time()) + 60)


class WhatIsAnOrder(OrdersBase):
    def test_typed_spoken_and_mid_turn_messages_are_orders(self):
        self.say(AUDIT)
        self.say([{'type': 'text', 'text': CALL + SPOKEN + EXPORT}])
        self.queued(LOGIN)
        ledger = self.fill()
        self.assertEqual([o['state'] for o in ledger['orders']], ['open'] * 3)
        self.assertEqual([o['voice'] for o in ledger['orders']], [False, True, False])
        self.assertEqual(self.rows(ledger), ['1.1', '2.1', '3.1'])
        self.assertEqual(ledger['format'], 1)
        self.assertEqual(ledger['project'], self.repo)

    def test_the_file_holds_no_words_and_is_private(self):
        self.say(AUDIT)
        self.fill()
        with open(self.ledger_path()) as fh:
            public = fh.read()
        self.assertNotIn('audit', public)
        self.assertIn('audit', json.dumps(self.private()))
        for path in (self.ledger_path(), self.ledger_path(suffix='.words.json')):
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
        self.assertEqual(os.stat(os.path.dirname(self.ledger_path())).st_mode & 0o777, 0o700)

    def test_notices_other_sessions_summaries_and_hook_texts_are_not(self):
        self.say('<task-notification>the build of the demo finished and failed</task-notification>',
                 origin={'kind': 'task-notification'})
        self.say('Another Claude session sent a message: please do the export now', origin={'kind': 'peer'})
        self.say('This session is being continued from a previous conversation', isCompactSummary=True)
        self.say('Stop hook feedback: do the pending work', isMeta=True)
        self.assertEqual(self.fill()['orders'], [])

    def test_a_dialog_answer_is_one_order_and_a_dismissed_one_none(self):
        question = 'Which format should the export of the reports use?'
        self.assistant('', tools=[('AskUserQuestion', {'questions': [{'question': question}]})])
        self.record('cli-a', {'type': 'user', 'toolUseResult': {'answers': {question: 'CSV with a header row'}},
                              'message': {'role': 'user', 'content': [{'type': 'tool_result', 'tool_use_id': 'x',
                                                                       'content': 'answered'}]}})
        self.record('cli-a', {'type': 'user', 'toolUseResult': 'rejected', 'message': {'role': 'user', 'content': [
            {'type': 'tool_result', 'tool_use_id': 'y', 'is_error': True, 'content': 'dismissed'}]}})
        order, = self.fill()['orders']
        self.assertIn('CSV with a header row', self.private()['orders'][order['id']]['text'])

    def test_an_image_alone_is_an_order_that_says_where_it_is(self):
        self.say([{'type': 'image', 'source': {'type': 'base64', 'data': 'AA=='}}])
        order, = self.fill()['orders']
        self.assertEqual(order['state'], 'open')
        self.assertIn(self.path('cli-a'), self.private()['orders'][order['id']]['image'])

    def test_a_command_with_a_text_is_an_order_and_one_the_application_answers_is_none(self):
        self.say('<command-name>/model</command-name>\n<command-message>model</command-message>\n'
                 '<command-args></command-args>')
        self.say('<local-command-stdout>Set model</local-command-stdout>')
        self.say(f'<command-name>/run-spec</command-name>\n<command-message>run-spec</command-message>\n'
                 f'<command-args>{EXPORT}</command-args>')
        order, = self.fill()['orders']
        self.assertEqual(self.private()['orders'][order['id']]['text'], EXPORT)

    def test_go_on_belongs_to_the_order_it_speaks_of(self):
        self.say(EXPORT, ago=60)
        self.say('go on')
        ledger = self.fill()
        self.assertEqual([o['state'] for o in ledger['orders']], ['open', 'joined'])
        self.assertEqual(ledger['orders'][1]['part_of'], '1')
        self.assertEqual(self.rows(ledger), ['1.1'])

    def test_a_fork_does_not_make_a_second_order(self):
        first = self.say(EXPORT, ago=60)
        self.record('cli-b', dict(first, sessionId='cli-b'))
        order, = self.fill()['orders']
        self.assertEqual(order['session'], 'cli-a')

    def test_two_subprojects_see_their_orders_and_both_see_those_of_none(self):
        self.say(EXPORT)
        self.fill()
        ledger = self.saved()
        base = ledger['orders'][0]
        ledger['orders'] += [dict(base, id='2', subproject='web'), dict(base, id='3', subproject='api')]
        self.write(self.ledger_path(), ledger)
        seen = lambda name: [o['id'] for o in self.ledger_call('scoped', name)]
        self.assertEqual(seen('web'), ['1', '2'])
        self.assertEqual(seen('api'), ['1', '3'])

    def test_two_writers_lose_and_repeat_nothing(self):
        for n in range(40):
            self.say(f'{EXPORT} number {n}', session='cli-a' if n % 2 else 'cli-b', ago=100 - n)
        code = [sys.executable, '-c', 'import sys; sys.path.insert(0, sys.argv[1]); from supervisor import order_ledger; '
                'order_ledger.fill(sys.argv[2])', LIB, self.repo]
        running = [subprocess.Popen(code, env=self.env) for _ in range(4)]
        self.assertEqual([p.wait(60) for p in running], [0] * 4)
        self.assertEqual(len(self.saved()['orders']), 40)
        self.assertEqual(glob.glob(os.path.join(os.path.dirname(self.ledger_path()), '*.tmp*')), [])

    def test_a_transcript_that_cannot_be_read_is_counted_and_the_answer_is_unknown(self):
        self.say(EXPORT)
        self.fill()
        os.makedirs(self.path('cli-b'))
        ledger = self.fill()
        self.assertEqual(ledger['unread'], 1)
        self.assertIn('cli-b', json.dumps(self.private()['unread']))
        self.assertEqual(self.claim('cli-sup')['word'], 'unknown')

    def test_a_ledger_nobody_fills_is_unknown_and_a_quiet_or_long_turn_is_not(self):
        self.say(EXPORT, ago=7200)
        self.fill()
        old = time.time() - 7200
        os.utime(self.path('cli-a'), (old, old))
        ledger = self.saved()
        ledger['filled_at'] = ledger['filled']['cli-a'] = int(old) + 10
        self.write(self.ledger_path(), ledger)
        self.assertEqual(self.claim()['word'], 'open')
        self.say(LOGIN, ago=3600)
        later = time.time() - 3600
        os.utime(self.path('cli-a'), (later, later))
        self.assertEqual(self.claim()['word'], 'unknown')

    def test_answered_needs_a_review_and_an_overdue_one_leaves_the_order_open(self):
        self.say('Which report did you change yesterday?')
        self.fill()
        self.assertEqual(self.ledger_call('close_answered', '1', 'only asks', 'cli-a'), '')
        order = self.order(1)
        self.assertEqual(order['state'], 'answered')
        self.assertEqual([c['id'] for c in order['checks']], ['review'])
        shown = self.ledger_call('show', '1')
        self.assertEqual((shown['closed']['by'], shown['closed']['why'], shown['closed']['reviewed']),
                         ('cli-a', 'only asks', False))
        self.assertNotEqual(self.ledger_call('review', '1', True, 'cli-a'), '')
        self.assertEqual(self.ledger_call('review', '1', False, 'critic'), '')
        self.assertEqual((self.order(1)['state'], self.rows()), ('open', ['1.1']))

    def test_in_its_time_the_session_that_asks_is_read_first_and_the_rest_at_the_next_one(self):
        self.say('Add the export of the report to the menu of the application please', 'cli-a', ago=50)
        self.say('Show the total of the month at the foot of the page of invoices now', 'cli-sup', ago=40)
        first = self.lib('order_ledger', 'fill_within', self.repo, 0, 'cli-sup')
        self.assertEqual(([one['session'] for one in first['orders']], first['filled_at']), (['cli-sup'], None))
        again = self.fill()
        self.assertEqual(sorted(one['session'] for one in again['orders']), ['cli-a', 'cli-sup'])
        self.assertTrue(again['filled_at'])

class Clauses(OrdersBase):
    MESSAGE = 'Fix the date filter of the reports. Then add a dark theme to the settings page.'
    STRETCHES = [{'text': 'Fix the date filter of the reports.', 'mark': 'asks'},
                 {'text': 'Then add a dark theme to the settings page.', 'mark': 'asks'}]

    def setUp(self):
        super().setUp()
        self.say(self.MESSAGE, ago=60)
        self.fill()

    def cut(self, stretches, by='critic'):
        return self.ledger_call('cut', '1', stretches, by)

    def test_before_the_cut_the_whole_message_is_one_open_clause(self):
        self.assertEqual(self.order(1)['clauses'], {'total': 1, 'open': 1})

    def test_the_cut_covers_the_message_and_one_accepted_piece_leaves_the_order_open(self):
        self.assertEqual(self.cut(self.STRETCHES), '')
        self.assertEqual((self.order(1)['clauses'], self.rows()), ({'total': 2, 'open': 2}, ['1.1', '1.2']))
        self.assertEqual(self.ledger_call('verdict', '1', 'accepted', 'critic',
                                          clauses=[{'request': '1.1', 'one_thing': True}], sentences=['done'],
                                          part=True), '')
        self.assertEqual((self.order(1)['state'], self.order(1)['clauses']['open'], self.rows()), ('open', 1, ['1.2']))

    def test_a_cut_that_leaves_words_out_or_adds_them_is_refused(self):
        self.assertIn('dark theme', self.cut(self.STRETCHES[:1]))
        self.assertIn('light theme', self.cut([self.STRETCHES[0], {'text': 'Add a light theme.', 'mark': 'asks'}]))
        self.assertEqual(self.order(1)['clauses']['total'], 1)

    def test_the_author_of_the_piece_cannot_cut_it(self):
        self.assertNotEqual(self.cut(self.STRETCHES, by='cli-a'), '')

    def test_context_that_asks_becomes_a_clause_and_never_the_other_way(self):
        context = [self.STRETCHES[0], dict(self.STRETCHES[1], mark='context')]
        self.assertEqual(self.cut(context), '')
        self.assertEqual(self.order(1)['clauses']['total'], 1)
        self.assertEqual(self.cut(self.STRETCHES), '')
        self.assertEqual(self.order(1)['clauses']['total'], 2)
        self.assertNotEqual(self.cut(context), '')

    def test_a_dictated_message_is_cut_by_what_it_asks(self):
        text = 'so look fix the date filter and then you know add the dark theme that is all for today'
        self.say(text)
        self.fill()
        stretches = [{'text': 'so look', 'mark': 'context'}, {'text': 'fix the date filter', 'mark': 'asks'},
                     {'text': 'and then you know add the dark theme', 'mark': 'asks'},
                     {'text': 'that is all for today', 'mark': 'context'}]
        self.assertEqual(self.ledger_call('cut', '2', stretches, 'critic'), '')
        self.assertEqual(self.order(2)['clauses'], {'total': 2, 'open': 2})

    def test_a_verdict_must_say_one_thing_of_each_clause_and_may_divide_one(self):
        self.assertIn('1.1', self.ledger_call('verdict', '1', 'accepted', 'critic', clauses=[], sentences=['done']))
        divided = [{'request': '1.1', 'one_thing': False, 'divided': ['Fix the date filter of the reports.',
                    'Then add a dark theme', 'to the settings page.']}]
        self.assertNotEqual(self.ledger_call('verdict', '1', 'accepted', 'critic', clauses=divided, sentences=['x']), '')
        self.assertEqual(self.order(1)['clauses'], {'total': 3, 'open': 3})
        self.assertEqual((self.order(1)['state'], self.rows()), ('open', ['1.1', '1.2', '1.3']))

    def test_he_takes_a_clause_back_with_later_words_that_are_reviewed(self):
        self.cut(self.STRETCHES)
        self.assertNotEqual(self.ledger_call('take_back', '1.2', 'never mind the dark theme', 'cli-a'), '')
        self.assertNotEqual(self.ledger_call('take_back', '1.2', 'add a dark theme', 'cli-a'), '')
        self.say('forget about the dark theme, I no longer want it on that page')
        self.assertEqual(self.ledger_call('take_back', '1.2', 'forget about the dark theme', 'cli-a'), '')
        self.assertEqual(self.row('1.2')['waits_for'], 'review')
        self.assertEqual(self.claim()['word'], 'open')
        self.assertEqual(self.ledger_call('review', '1', False, 'critic'), '')
        self.assertEqual((self.rows(), self.row('1.2')['waits_for']), (['1.1', '1.2', '2.1'], None))


class Claims(OrdersBase):
    def test_open_observing_accepted_none_and_unknown(self):
        self.assertEqual(self.claim()['word'], 'unknown')
        self.say(EXPORT)
        self.fill()
        self.assertEqual(self.claim(), {'word': 'open', 'ids': ['1']})
        self.assertEqual(self.claim('cli-nobody')['word'], 'none')
        self.ledger_call('ask_acceptance', '1', 'cli-a')
        check = {'id': 'use', 'due': int(time.time()) + 86400, 'what': 'the export is downloaded once'}
        self.assertEqual(self.accept(1, checks=[check]), '')
        self.assertEqual(self.claim()['word'], 'observing')
        self.assertEqual(self.ledger_call('check_verdict', '1', 'use', True, 'critic'), '')
        self.assertEqual(self.claim()['word'], 'accepted')

    def test_one_accepted_and_another_open_answers_open(self):
        self.say(EXPORT, ago=60)
        self.say(LOGIN)
        self.fill()
        self.assertEqual(self.accept(1), '')
        self.assertEqual(self.claim(), {'word': 'open', 'ids': ['2']})

    def test_the_supervisor_tells_the_order_of_another_session(self):
        self.say(EXPORT)
        self.fill()
        self.assertEqual(self.accept(1), '')
        self.assertEqual(self.claim('cli-sup'), {'word': 'accepted', 'ids': ['1']})

    def test_a_damaged_missing_or_newer_file_answers_unknown(self):
        self.say(EXPORT)
        self.fill()
        ledger = self.saved()
        for content in ('{', json.dumps(dict(ledger, format=2)),
                        json.dumps(dict(ledger, orders=[dict(ledger['orders'][0], state='parked')]))):
            self.write(self.ledger_path(), content)
            self.assertEqual(self.claim()['word'], 'unknown', content[:40])
        self.write(self.ledger_path(), '{')
        self.assertIsNone(self.fill())
        os.remove(self.ledger_path())
        os.remove(self.path('cli-a'))
        self.assertEqual(self.claim('cli-a')['word'], 'unknown')

    def test_the_accepted_sentences_leave_only_a_digest(self):
        self.say(EXPORT)
        self.fill()
        self.assertEqual(self.accept(1, sentences=['Done: the export, con acentos áé  and signs!']), '')
        result, = self.order(1)['results']
        expected = hashlib.sha256('the export con acentos áé and signs'.encode()).hexdigest()[:16]
        self.assertEqual(result['text'], expected)
        with open(self.ledger_path()) as fh:
            self.assertNotIn('acentos', fh.read())


class Repeated(OrdersBase):
    def setUp(self):
        super().setUp()
        self.say(EXPORT, ago=30 * 86400)
        self.fill()

    def test_given_again_after_it_was_accepted(self):
        self.accept(1)
        self.say('The export button is still not there, as I told you weeks ago')
        self.fill()
        self.assertNotEqual(self.ledger_call('repeated', '2', '1', 'cli-a'), '')
        self.assertEqual(self.ledger_call('repeated', '2', '1', 'voters'), '')
        first = self.order(1)
        self.assertEqual((first['state'], first['times'], len(first['accepted'])), ('open', 2, 1))
        self.assertEqual((self.order(2)['state'], self.order(2)['part_of']), ('joined', '1'))
        self.assertIn('1.1', self.rows())

    def test_within_the_hour_it_is_a_reminder(self):
        self.say(LOGIN, ago=600)
        self.say('The login form, remember it, as I told you a moment ago')
        self.fill()
        self.assertEqual(self.ledger_call('repeated', '3', '2', 'voters'), '')
        self.assertIsNone(self.order(2)['times'])

    def test_where_it_is_registered_is_found_by_its_words(self):
        self.accept(1, by='critic')
        found, = self.ledger_call('find', 'csv export')
        self.assertEqual((found['id'], found['session'], found['state'], found['accepted_by']),
                         ('1', 'cli-a', 'accepted', ['critic']))
        self.assertIn('CSV export', found['text'])
        self.assertTrue(found['evidence'])

    def test_replaced_only_with_a_stretch_of_each_and_back_again(self):
        other = 'Take the export button off the reports page and give an email with the report'
        self.say(other)
        self.fill()
        self.assertNotEqual(self.ledger_call('replaced', '1', '2', {'1': 'a button', '2': 'no such words'}, 'voters'), '')
        self.assertEqual(self.states(), ['open', 'open'])
        stretches = {'1': 'add a CSV export button', '2': 'Take the export button off'}
        self.assertEqual(self.ledger_call('replaced', '1', '2', stretches, 'voters'), '')
        self.assertEqual((self.states(), self.order(1)['replaced_by'], self.rows()), (['replaced', 'open'], '2', ['2.1']))
        back = {'1': 'add a CSV export button', '2': 'Take the export button off'}
        self.assertEqual(self.ledger_call('replaced', '2', '1', back, 'voters'), '')
        self.assertEqual(self.states(), ['open', 'replaced'])
        self.assertIsNone(self.order(1)['times'])


class LeftHalfway(OrdersBase):
    def setUp(self):
        super().setUp()
        self.say(EXPORT, ago=5 * 3600)
        self.fill()

    def test_who_has_it_and_the_last_fact_which_saying_so_does_not_move(self):
        order = self.order(1)
        self.assertEqual((order['held_by'], order['progress_at']), ('cli-a', order['at']))
        self.assistant('I am still working on the export')
        self.say('go on')
        self.assertEqual(self.order(1)['progress_at'], order['at'])
        self.ledger_call('fact', '1')
        self.assertGreater(self.order(1)['progress_at'], order['at'])

    def test_an_edit_made_and_undone_is_no_fact_and_a_new_state_is(self):
        self.events()
        before = self.order(1)['progress_at']
        path = os.path.join(self.repo, 'export.py')
        self.write(path, 'x = 1\n')
        self.events()
        changed = self.order(1)['progress_at']
        self.assertGreater(changed, before)
        ledger = self.saved()
        ledger['orders'][0]['progress_at'] = before
        self.write(self.ledger_path(), ledger)
        os.remove(path)
        self.events()
        self.assertEqual(self.order(1)['progress_at'], before)

    def events(self):
        return self.lib('order_ledger', 'events', self.lib('projects', 'resolve', self.repo))

    def test_nobody_has_it_when_its_session_was_archived(self):
        self.session('cli-a', 'local_a', self.repo, app={'isArchived': True})
        order = self.order(1)
        self.assertEqual((order['state'], order['held_by']), ('open', None))

    def test_a_wait_has_an_end_no_later_than_the_longest_one_and_another_needs_a_new_fact(self):
        now = int(time.time())
        self.assertNotEqual(self.ledger_call('wait', '1', 'third', None, 'cli-a'), '')
        self.assertNotEqual(self.ledger_call('wait', '1', 'third', now + 80 * 3600, 'cli-a'), '')
        self.assertEqual(self.ledger_call('wait', '1', 'third', now + 3600, 'cli-a'), '')
        self.assertEqual((self.order(1)['wait_until'], self.row('1.1')['waits_for']), (now + 3600, 'third'))
        self.assertEqual(self.events(), [])
        self.assertNotEqual(self.ledger_call('wait', '1', 'third', now + 7200, 'cli-a'), '')
        self.ledger_call('fact', '1')
        self.assertEqual(self.ledger_call('wait', '1', 'third', now + 7200, 'cli-a'), '')


class BeforeAndEverywhere(OrdersBase):
    def test_earlier_orders_are_listed_and_their_author_cannot_review_them(self):
        self.say(EXPORT, ago=3 * 86400)
        self.fill()
        listed, = self.ledger_call('before_install')
        self.assertEqual(listed['id'], '1')
        self.assertFalse(self.lib('rollout', 'exempt', int(time.time()) + 60))
        self.assertTrue(self.lib('rollout', 'exempt', int(time.time()) - 86400))
        self.assertFalse(self.lib('rollout', 'exempt', None))
        self.assertNotEqual(self.accept(1, by='cli-a'), '')
        self.assertEqual(self.ledger_call('verdict', '1', 'not-met', 'critic'), '')
        self.assertEqual((self.order(1)['state'], self.order(1)['at'] < time.time() - 2 * 86400), ('open', True))

    def carried(self):
        rule = os.path.join(self.home, '.claude', 'rules', 'dates.md')
        self.write(rule, 'Write the year first in every date.\n')
        return rule

    def test_a_standing_order_is_accepted_only_when_something_carries_it(self):
        self.say(HOW, ago=400 * 86400)
        self.fill()
        self.assertIn('always', self.accept(1, reach='always'))
        self.assertEqual(self.order(1)['state'], 'open')
        rule = self.carried()
        carrier = [{'path': rule, 'has': 'the year first'}]
        self.assertEqual(self.accept(1, reach='always', covers='all', carried_by=carrier), '')
        order = self.order(1)
        self.assertEqual((order['state'], order['reach'], order['covers'], order['carried_by']),
                         ('accepted', 'always', 'all', [rule]))
        for n in range(45):
            self.say(f'{LOGIN} again number {n}', ago=1000 - n)
        self.fill()
        listed = [o['id'] for o in self.ledger_call('for_vote')]
        self.assertIn('1', listed)
        seen = self.lib('order_ledger', 'for_vote', self.elsewhere)
        self.assertEqual([sorted(o) for o in seen], [['at', 'carried_by', 'id', 'project', 'text']])
        self.write(rule, 'Something else.\n')
        order = self.order(1)
        self.assertEqual(order['state'], 'open')
        self.assertIn(rule, json.dumps(self.ledger_call('show', '1')['missing']))


class NotWatched(OrdersBase):
    def test_projects_without_supervision_are_named_and_told_once(self):
        self.session('cli-o', 'local_o', self.elsewhere)
        self.say(EXPORT)
        self.fill()
        first = self.orders('list').stdout
        self.assertIn(self.elsewhere, first)
        self.assertIn('TELL', first)
        self.assertEqual(self.orders('told').returncode, 0)
        again = self.orders('list').stdout
        self.assertIn(self.elsewhere, again)
        self.assertNotIn('TELL', again)
        third = self.repository('third')
        self.session('cli-t', 'local_t', third)
        self.assertIn('TELL', self.orders('list').stdout)


class TheCommand(OrdersBase):
    def test_list_show_and_claim_fill_before_they_answer(self):
        self.say(EXPORT)
        listed = self.orders('list').stdout
        self.assertIn('1.1', listed)
        self.assertIn('CSV export', self.orders('show', '1').stdout)
        self.assertEqual(self.orders('claim', '--session', 'cli-a', '--since', '3600').stdout.split(), ['open', '1'])
        done = self.orders('answered', '1', '--why', 'only asks', '--session', 'cli-a')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.states(), ['answered'])

    def test_a_command_of_the_ledger_refuses_with_a_name(self):
        self.say(EXPORT)
        done = self.orders('take-back', '1.1', '--words', 'never said', '--session', 'cli-a')
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('never said', done.stderr)


if __name__ == '__main__':
    unittest.main()
