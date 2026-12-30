"""What the ledger of orders raises and what it refuses: pending checks of real use, silence, work left halfway, the
closing of a session and the release of a supervision, and the announcement of texts under observation in this project."""
import glob
import json
import os
import time
import unittest

from scripts.toolkit.tests.pieces.test_order_ledger import EXPORT, LOGIN, OrdersBase

DAY = 86400


class Checks(OrdersBase):
    def setUp(self):
        super().setUp()
        self.say(EXPORT, ago=3 * DAY)
        self.fill()

    def events(self, repo=None):
        return self.lib('order_ledger', 'events', self.lib('projects', 'resolve', repo or self.repo))

    def pending(self, due=None):
        check = {'id': 'use', 'due': due or int(time.time()) + DAY, 'what': 'see the export downloaded'}
        return self.accept(1, checks=[check])

    def expire(self):
        ledger = self.saved()
        ledger['orders'][0]['checks'][0]['due'] = int(time.time()) - 3600
        self.write(self.ledger_path(), ledger)

    def release(self, *extra):
        return self.lock_cli('release', '--dir', self.repo, '--session', 'local_sup', '--open-ok', 'test', *extra)

    def test_a_deadline_beyond_the_limit_or_none_refuses_the_verdict(self):
        for due in (None, int(time.time()) + 40 * DAY, int(time.time()) - 5):
            refused = self.accept(1, checks=[{'id': 'use', 'due': due, 'what': 'x'}])
            self.assertIn('use', refused)
        self.assertEqual(self.order(1)['state'], 'open')

    def test_the_release_is_refused_over_a_pending_check_and_forced_keeps_it(self):
        self.pending()
        done = self.release()
        self.assertNotEqual(done.returncode, 0, done.stdout)
        self.assertIn('use', done.stdout + done.stderr)
        done = self.release('--force-close', 'the check needs days of use')
        self.assertEqual(done.returncode, 0, done.stderr)
        closed, = glob.glob(os.path.join(self.sup, 'closed', '*.json'))
        with open(closed) as fh:
            self.assertIn('the check needs days of use', fh.read())
        self.assertEqual(self.order(1)['state'], 'observing')

    def test_a_late_check_is_raised_once_and_again_after_its_period(self):
        self.pending()
        self.assertEqual(self.events(), [])
        self.expire()
        line, = self.events()
        self.assertTrue(line.startswith('ORDER_LATE 1 check '), line)
        self.assertIn('see the export downloaded', line)
        self.assertEqual(self.events(), [])
        said, = glob.glob(os.path.join(self.sup, 'announced', '*.orders.json'))
        with open(said) as fh:
            data = json.load(fh)
        self.write(said, {key: value - 7 * 3600 for key, value in data.items()})
        self.assertEqual(len(self.events()), 1)

    def test_a_check_seen_at_last_closes_and_one_not_met_opens_again(self):
        self.pending()
        self.assertEqual(self.ledger_call('check_verdict', '1', 'use', False, 'critic'), '')
        self.assertEqual((self.order(1)['state'], self.order(1)['checks']), ('open', []))

    def test_a_paused_project_stays_overdue_and_wakes_nobody(self):
        self.pending()
        self.expire()
        self.env['PROJECT_PAUSE_BIN'] = os.path.join(self.tmp, 'paused')
        self.write(self.env['PROJECT_PAUSE_BIN'], 'def paused_marker(path):\n    return {"order": "x"}\n')
        self.assertEqual(self.events(), [])
        self.assertEqual(self.order(1)['state'], 'observing')

    def test_when_the_inventory_raises_the_ledger_raises_nothing_and_an_unknown_value_is_the_ledger(self):
        self.pending()
        self.expire()
        self.acceptance(raised_by='inventory')
        self.assertEqual(self.events(), [])
        self.assertEqual((self.saved()['raised_by'], self.order(1)['state']), ('inventory', 'observing'))
        self.acceptance(raised_by='somebody')
        self.assertEqual(len(self.events()), 1)

    def test_a_project_outside_the_list_raises_nothing(self):
        self.acceptance(proving=[])
        self.assertEqual(self.events(), [])

    def test_late_orders_without_a_supervisor_are_said_in_the_listing(self):
        os.remove(self.lock_file)
        self.assertIn('nobody watches', self.orders('list').stdout)


class Silence(Checks):
    def test_nobody_took_it(self):
        line, = self.events()
        self.assertTrue(line.startswith('ORDER_LATE 1 nobody '), line)
        self.assertIn(self.stamp(3 * DAY)[:10], line)

    def test_left_halfway_after_a_fact(self):
        self.ledger_call('fact', '1')
        self.assertEqual(self.events(), [])
        ledger = self.saved()
        ledger['orders'][0]['progress_at'] -= 3 * 3600
        self.write(self.ledger_path(), ledger)
        line, = self.events()
        self.assertTrue(line.startswith('ORDER_LATE 1 halfway '), line)

    def test_an_acceptance_without_a_verdict_is_raised_and_a_withdrawn_one_accepts_nothing(self):
        self.ledger_call('ask_acceptance', '1', 'cli-a')
        ledger = self.saved()
        ledger['orders'][0]['asked_at'] -= 2 * 3600
        self.write(self.ledger_path(), ledger)
        line, = self.events()
        self.assertTrue(line.startswith('ORDER_LATE 1 request '), line)
        self.assertIn('acceptor', line)
        self.assertNotEqual(self.ledger_call('withdraw_request', '1', '', 'cli-a'), '')
        self.assertEqual(self.ledger_call('withdraw_request', '1', 'the branch changed', 'cli-a'), '')
        self.assertEqual((self.order(1)['state'], self.order(1)['asked_at']), ('open', None))
        self.assertIn('the branch changed', json.dumps(self.ledger_call('show', '1')))

    def test_the_signal_reaches_a_wait_and_an_unread_message_too(self):
        self.assertIsNone(self.order(1)['read_at'])
        kinds = [line.split()[2] for line in self.events()]
        self.assertIn('nobody', kinds)


class Closing(OrdersBase):
    def test_a_session_with_an_unanswered_request_cannot_close(self):
        self.say(EXPORT, ago=60)
        self.say(LOGIN)
        self.fill()
        refused = self.lib('order_ledger', 'open_of', 'cli-a', self.repo)
        self.assertEqual([one['request'] for one in refused['unanswered']], ['1.1', '2.1'])
        done = self.lock_cli('release', '--dir', self.repo, '--session', 'local_sup', '--open-ok', 'test')
        self.assertNotEqual(done.returncode, 0, done.stdout)
        self.assertIn('1.1', done.stdout + done.stderr)

    def test_the_closable_report_keeps_that_session_out(self):
        self.say(EXPORT)
        self.fill()
        self.assertIn('1.1', self.lib('order_ledger', 'closing_block', self.repo, 'local_a'))
        self.assertEqual(self.lib('order_ledger', 'closing_block', self.repo, 'local_b'), '')
        self.acceptance(proving=[])
        self.assertEqual(self.lib('order_ledger', 'closing_block', self.repo, 'local_a'), '')


class Observation(OrdersBase):
    """A change of the supervision texts under its real test in one project is not announced to the others (D5)."""

    def setUp(self):
        super().setUp()
        self.rules = self.mkdir('home/.claude/rules')
        self.rule = os.path.join(self.rules, 'one.md')
        self.write(self.rule, 'old text\n')
        self.supervision(reload_globs=['~/.claude/rules/*.md'], text_reload_globs=['~/.claude/rules/*.md'],
                         skill_file=os.path.join(self.home, '.claude/skills/supervisa-sesiones/SKILL.md'))
        self.proven = self.digest()
        time.sleep(0.02)

    def digest(self):
        return self.lib('lint', 'reload_digest', False)

    def lock_of(self, checkout, seen_hash):
        return {'checkout': checkout, 'skill_seen': time.time() - 30, 'skill_text_hash': seen_hash,
                'skill_seen_hash': None}

    def observe(self, project=None):
        self.write(self.rule, 'new text\n')
        record = {'files': {self.rule: 'x'}, 'at': time.time() + 1, 'project': project or self.repo,
                  'checks': [{'order': '1', 'check': 'use'}],
                  'proven': {'text': self.proven, 'full': 'f'}, 'installed': {'text': self.digest(), 'full': 'g'}}
        self.write(self.state_file('observing.json'), record)

    def newer(self, checkout, seen_hash):
        return self.lib('lint', 'skill_newer', self.lock_of(checkout, seen_hash))

    def test_another_project_that_has_the_proven_version_is_not_told(self):
        self.observe()
        self.assertIsNone(self.newer(self.elsewhere, self.proven))
        self.assertIsNone(self.newer(self.elsewhere, self.digest()))
        self.assertIsNotNone(self.newer(self.repo, self.proven))

    def test_one_that_owes_more_or_never_loaded_is_told(self):
        self.observe()
        self.assertIsNotNone(self.newer(self.elsewhere, 'an-older-digest'))
        self.assertIsNotNone(self.lib('lint', 'skill_newer', {'checkout': self.elsewhere}))

    def test_a_rule_changed_by_its_owner_meanwhile_is_told(self):
        self.observe()
        other = os.path.join(self.rules, 'owner.md')
        self.write(other, 'mine\n')
        os.utime(other, (time.time() + 5, time.time() + 5))
        self.assertIsNotNone(self.newer(self.elsewhere, self.proven))

    def test_when_every_check_passes_the_record_closes_and_the_others_are_told(self):
        self.say(EXPORT)
        self.fill()
        self.observe()
        record = self.state_file('observing.json')
        check = {'id': 'use', 'due': int(time.time()) + DAY, 'what': 'seen'}
        self.assertEqual(self.accept(1, checks=[check]), '')
        self.assertEqual(self.ledger_call('check_verdict', '1', 'use', False, 'critic'), '')
        self.assertTrue(os.path.exists(record))
        self.assertEqual(self.accept(1, checks=[check]), '')
        self.assertEqual(self.ledger_call('check_verdict', '1', 'use', True, 'critic'), '')
        self.assertFalse(os.path.exists(record))
        self.assertIsNotNone(self.newer(self.elsewhere, self.proven))


if __name__ == '__main__':
    unittest.main()
