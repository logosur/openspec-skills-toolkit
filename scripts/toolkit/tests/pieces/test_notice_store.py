"""The matters of the notice center on disk (change notice-center, D1, D3, D9): limits, merge, ends, damage."""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..'))
LIB = os.path.join(REPO, 'global', 'scripts', 'lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from notices import settings  # noqa: E402
from notices.store import OPEN_MAX, Store, is_open  # noqa: E402

T0 = 1_900_000_000.0


class Base(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix='notice-store-')
        self.addCleanup(shutil.rmtree, self.root, True)
        self.now = T0
        self.cfg = {**settings.DEFAULTS, 'texts': dict(settings.TEXTS)}
        self.store = Store(os.path.join(self.root, 'state'), self.cfg, clock=lambda: self.now)

    def post(self, key='a', title='T', text='x', **fields):
        return self.store.post(key, title, text, **fields)

    def decide(self, key='a', **fields):
        return self.post(key, needs='hand:tried', **fields)


class Files(Base):
    def test_private_permissions(self):
        self.post()
        self.assertEqual(stat.S_IMODE(os.stat(self.store.root).st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(os.stat(self.store.items_dir).st_mode), 0o700)
        for name in os.listdir(self.store.items_dir):
            self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.store.items_dir, name)).st_mode), 0o600)

    def test_long_text_is_cut_and_control_characters_go(self):
        item = self.post(title='t' * 500, text='a\x1b[31m\u202eb\nc', detail='d' * 9000)
        self.assertEqual(len(item['title']), 200)
        self.assertTrue(item['title'].endswith('…'))
        self.assertEqual(item['text'], 'a[31mb\nc')
        self.assertEqual(len(item['detail']), 6000)

    def test_damaged_file_is_set_aside_and_the_rest_is_served(self):
        self.post('good')
        with open(os.path.join(self.store.items_dir, 'x.json'), 'w') as fh:
            fh.write('{')
        self.assertEqual([i['key'] for i in self.store.all()], ['good'])
        self.assertEqual(self.store.damaged(), 1)
        self.assertEqual([i['key'] for i in self.store.all()], ['good'])

    def test_damaged_file_of_a_key_does_not_stop_its_next_post(self):
        self.post('k')
        with open(self.store._path('k'), 'w') as fh:
            fh.write('[]')
        self.assertEqual(self.post('k')['count'], 1)

    def test_cap_drops_the_oldest_news_and_never_a_decision(self):
        self.decide('keep')
        for n in range(OPEN_MAX + 5):
            self.now += 0.01
            self.post(f'n{n:03}')
        keys = {i['key'] for i in self.store.open_items()}
        self.assertEqual(len(keys), OPEN_MAX)
        self.assertIn('keep', keys)
        self.assertNotIn('n000', keys)
        self.assertIn(f'n{OPEN_MAX + 4:03}', keys)

    def test_simultaneous_senders_lose_nothing(self):
        code = ('import sys; sys.path.insert(0, %r)\nfrom notices.store import Store\n'
                's = Store(%r)\nfor n in range(15): s.post(sys.argv[1] + str(n), "t", "x"); s.post("same", "t", "x", needs="hand:x")'
                % (LIB, self.store.root))
        env = {**os.environ, 'HOME': self.root, 'CLAUDE_TOOLKIT_CONFIG_DIR': self.root}
        for p in [subprocess.Popen([sys.executable, '-c', code, c], env=env) for c in 'abcd']:
            self.assertEqual(p.wait(60), 0)
        items = {i['key']: i for i in Store(self.store.root, self.cfg).all()}
        self.assertEqual(len(items), 61)
        self.assertEqual(items['same']['count'], 60)
        self.assertEqual(self.store.rev(), 120)

    def test_old_ended_matters_are_forgotten(self):
        self.decide('old')
        self.store.resolve('old')
        self.now += 4 * 86400
        self.post('new')
        self.assertEqual([i['key'] for i in self.store.all()], ['new'])


class Merge(Base):
    def test_repetition_counts_and_keeps_the_marks(self):
        self.decide(state='quiet')
        self.store.mark(['a'], shown_at=self.now, seen_at=self.now)
        for n in range(20):
            self.now += 60
            item = self.decide(state='quiet', text=f'{n} minutes')
        self.assertEqual((item['count'], item['text'], item['first_at']), (21, '19 minutes', T0))
        self.assertEqual(item['seen_at'], T0)

    def test_what_makes_it_come_back(self):
        for before, after in (({'state': 'quiet'}, {'state': 'limit'}), ({'severity': 'normal'}, {'severity': 'high'}),
                              ({'needs': ''}, {'needs': 'hand:tried'})):
            with self.subTest(after=after):
                key = str(after)
                self.post(key, **before)
                self.store.mark([key], shown_at=T0, seen_at=T0)
                item = self.post(key, **after)
                self.assertEqual((item['shown_at'], item['seen_at']), (None, None))

    def test_lower_severity_does_not_bring_it_back(self):
        self.decide(severity='high')
        self.store.mark(['a'], seen_at=T0)
        self.assertEqual(self.decide(severity='normal')['seen_at'], T0)

    def test_repeating_news_does_not_extend_its_life(self):
        self.post(ttl=600)
        self.now += 500
        self.assertEqual(self.post(ttl=600)['expires_at'], T0 + 600)
        self.now = T0 + 601
        self.assertEqual(self.store.open_items(), [])

    def test_change_of_state_starts_a_new_life(self):
        self.post(ttl=600, state='a')
        self.now += 500
        self.assertEqual(self.post(ttl=600, state='b')['expires_at'], T0 + 1100)

    def test_comes_and_goes(self):
        self.decide()
        self.store.mark(['a'], shown_at=T0, seen_at=T0)
        self.store.resolve('a')
        self.now += 300
        item = self.decide()
        self.assertTrue(is_open(item, self.now))
        self.assertEqual(item['seen_at'], T0)
        self.store.resolve('a')
        self.now += 700
        self.assertIsNone(self.decide()['seen_at'])

    def test_same_news_an_hour_later_is_stored_as_shown(self):
        self.post()
        self.store.mark(['a'], shown_at=T0)
        self.now += 3600
        self.assertEqual(self.post()['shown_at'], T0)
        self.now = T0 + 5 * 3600
        self.assertIsNone(self.post()['shown_at'])

    def test_default_lives(self):
        self.assertEqual(self.post('news')['expires_at'], T0 + 600)
        self.assertIsNone(self.decide('decision')['expires_at'])
        self.assertIsNone(self.decide('with one', ttl=600)['expires_at'])
        self.assertIsNone(self.post('open', until_resolved=True)['expires_at'])
        self.assertEqual(self.post('until', until=T0 + 5)['expires_at'], T0 + 5)

    def test_the_life_of_a_decision_runs_from_when_he_closes_it(self):
        self.decide(ttl=600)
        self.now += 90 * 86400
        self.assertEqual(len(self.store.open_items()), 1, 'nobody has seen it')
        self.store.mark(['a'], shown_at=self.now, seen_at=self.now)
        self.now += 500
        self.decide(ttl=600)
        self.now += 500
        self.assertEqual(len(self.store.open_items()), 1, 'it has happened again since')
        self.now += 100
        self.assertEqual(self.store.open_items(), [])

    def test_what_was_opened_and_not_decided_has_not_been_seen_a_day_later(self):
        for key in 'abc':
            self.decide(key, ttl=600)
            self.store.mark([key], shown_at=T0, **self.store.opened())
        self.store.mark(['b'], seen_at=T0, back_at=None, left_at=T0)
        self.now += 300
        self.assertEqual(self.decide('a', ttl=600)['seen_at'], T0, 'a repetition is not news')
        self.decide('c', ttl=600, state='worse')
        self.assertIsNone(self.store.get('c')['back_at'], 'a change starts again')
        self.now = T0 + 86399
        self.assertEqual({i['key']: i['seen_at'] for i in self.store.open_items()}, {'a': T0, 'c': None}, 'the one he left is over')
        self.now = T0 + 86400
        self.assertEqual((self.store.get('a')['seen_at'], self.store.get('a')['shown_at']), (None, None))
        self.store.mark(['a'], seen_at=self.now)
        self.assertEqual(self.store.get('a')['seen_at'], self.now, 'this time he closed it')

    def test_resolve_by_key_and_by_pattern(self):
        for key in ('r:1', 'r:2', 's:1', 'r:[x]'):
            self.decide(key)
        self.assertEqual(self.store.resolve('r:[x]'), ['r:[x]'])
        self.assertEqual(sorted(self.store.resolve('r:*')), ['r:1', 'r:2'])
        self.assertEqual(self.store.resolve('r:*'), [])
        self.assertEqual([i['key'] for i in self.store.open_items()], ['s:1'])

    def test_a_life_that_cannot_be_measured_is_over(self):
        self.post(ttl=600)
        self.now = T0 - 3600
        self.assertEqual(self.store.open_items(), [])


class Waiting(Base):
    """What tells a sender that the service is stuck."""

    def test_the_oldest_unprocessed_post_counts_even_if_it_is_repeated(self):
        self.decide()
        self.now += 15
        self.decide()
        self.assertEqual(self.store.unprocessed_since(0), T0)
        self.store.save('service.json', {'processed_rev': self.store.rev()})
        self.assertIsNone(self.store.unprocessed_since(self.store.rev()))
        self.now += 15
        self.decide()
        self.assertEqual(self.store.unprocessed_since(2), self.now)

    def test_works_needs_the_lock_and_no_backlog(self):
        import fcntl
        self.decide()
        self.assertFalse(self.store.service_works())
        with open(os.path.join(self.store.root, 'service.lock'), 'a') as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            self.assertTrue(self.store.service_works())
            self.now += 21
            self.assertFalse(self.store.service_works())
            self.store.save('service.json', {'processed_rev': self.store.rev()})
            self.assertTrue(self.store.service_works())


class Settings(unittest.TestCase):
    def test_shipped_configuration_has_every_key_and_every_text(self):
        with open(os.path.join(REPO, 'global', 'config', 'notices.json'), encoding='utf-8') as fh:
            shipped = json.load(fh)
        self.assertEqual(set(shipped), set(settings.DEFAULTS))
        self.assertEqual(set(shipped['texts']), set(settings.TEXTS))
        self.assertEqual(settings.inhibitions(shipped), [('account:usage', ['supervision:*', 'resume:*', 'routines:paused'])])

    def test_a_misspelled_placeholder_stays(self):
        cfg = {'texts': {'line': '{titel} {title}'}}
        self.assertEqual(settings.say(cfg, 'line', title='{n}'), '{titel} {n}')


if __name__ == '__main__':
    unittest.main()
