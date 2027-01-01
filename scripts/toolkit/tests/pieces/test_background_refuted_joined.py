"""Cases run against the corrected total: one table of used messages for the machine, and the three things that can be said of a
merge or a deploy (proved, only mentioned, neither). All while the rest is only recorded, as installed."""
import contextlib
import multiprocessing
import os
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces import test_background_total as total
from scripts.toolkit.tests.pieces.background_world import simulate
from scripts.toolkit.tests.pieces.test_background_replays import writes

STEP = 5
sys.path.insert(0, os.path.realpath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'global', 'scripts', 'lib')))
CUT, WHY = total.CUT, total.WHY
NOW_CUT = 'se corta ahora: nadie le da más'
LOOK = 'mira ahora si hay uno en curso'
WAIT = 'no se corta, sea la hora que sea'
NONE_VALID = 'ningún mensaje del dueño vale ahora como permiso'


def says(w, uuid, text):
    w.record('cli-sup', 'user', text, origin={'kind': 'human'}, uuid=uuid)


class Joined(total.TotalBase):
    def run_as_installed(self, scenario, *args):
        return simulate(self, scenario, *args, speaks=False)

    def past_their_total(self, w, works, then):
        """`works` is {name: (session, folder)}; each is signed until its total and `then(ask)` is called after it."""
        w.timer, running = True, {}
        for name, (session, folder) in works.items():
            running[name] = w.command(name, f'python3 {name}.py', session=session, cwd=folder).run()

        def ask(name, minute, message):
            session, folder = works[name]
            os.environ['CLAUDE_CODE_SESSION_ID'] = 'cli-sup'
            out = w.cli_call('review', '--session', session, '--dir', folder or w.case.repo_dir, '--task', name, '--decide',
                             'justified', '--until', w.case_time(minute), *WHY, *(['--order', message] if message else []))
            os.environ['CLAUDE_CODE_SESSION_ID'] = 'cli-a'
            return out

        out = {}

        def script(minute):
            for work in running.values():
                work.print(f'step {minute}/90000')
            if minute in (110, 340):
                for name in works:
                    ask(name, 340 if minute == 110 else 360, '')
            if minute == 365:
                then(ask, out)
        w.run(0, script, range(0, 371, STEP))
        return out

    def test_two_sessions_one_yes_each_time(self):
        def scenario(w):
            w.join('local_c', 'cli-c')

            def then(ask, out):
                says(w, 'm1', 'que siga el primero')
                out['first'] = ask('alpha', 420, 'm1')[0]
                out['same, another session'] = ask('beta', 420, 'm1')[0]
                says(w, 'm2', 'y el de la otra sesión')
                out['new, another session'] = ask('beta', 420, 'm2')[0]
            return self.past_their_total(w, {'alpha': ('cli-a', None), 'beta': ('cli-c', None)}, then)
        self.assertEqual(self.run_as_installed(scenario), {'first': 0, 'same, another session': 2, 'new, another session': 0})

    def test_a_damaged_table_gives_nothing_and_a_missing_one_forgets(self):
        damage = ('{"used": [', '', '[]', '{"used": {"m1": 3}}', '{"used": {"m1": {"at": "x"}}}')

        def scenario(w):
            def then(ask, out):
                table = os.path.join(w.case.env['SUPERVISOR_LOCK_HOME'], 'reviews', 'used-orders.json')
                says(w, 'm1', 'que siga el primero')
                out['first'] = ask('alpha', 420, 'm1')[0]
                says(w, 'm2', 'que siga el segundo')
                for n, text in enumerate(damage):
                    w.case.write(table, text)
                    used, new = ask('beta', 420, 'm1'), ask('beta', 420, 'm2')
                    with open(table) as fh:
                        out[n] = (used[0], new[0], NONE_VALID in new[1], fh.read() == text)
                os.remove(table)
                out['missing, a new one'] = ask('beta', 420, 'm2')[0]
                out['missing, a used one'] = ask('gamma', 420, 'm1')[0]
            return self.past_their_total(w, dict.fromkeys(('alpha', 'beta', 'gamma'), ('cli-a', None)), then)
        out = self.run_as_installed(scenario)
        self.assertEqual({n: out[n] for n in range(len(damage))}, dict.fromkeys(range(len(damage)), (2, 2, True, True)))
        self.assertEqual((out['first'], out['missing, a new one']), (0, 0))
        self.assertEqual(out['missing, a used one'], 0)          # a table that is gone is a table with nothing used

    def test_the_sweep_of_old_files_keeps_the_table(self):
        def scenario(w):
            def then(ask, out):
                folder = os.path.join(w.case.env['SUPERVISOR_LOCK_HOME'], 'reviews')
                says(w, 'm1', 'que siga el primero')
                out['first'] = ask('alpha', 420, 'm1')[0]
                w.case.write(os.path.join(folder, 'stray.json'), '{}')
                for name in os.listdir(folder):
                    if os.path.isfile(os.path.join(folder, name)):
                        os.utime(os.path.join(folder, name), (w.now - 400 * 86400,) * 2)
                w.reviews.sweep(w.now)
                out['table'] = os.path.exists(os.path.join(folder, 'used-orders.json'))
                out['stray'] = os.path.exists(os.path.join(folder, 'stray.json'))
            return self.past_their_total(w, {'alpha': ('cli-a', None)}, then)
        self.assertEqual(self.run_as_installed(scenario), {'first': 0, 'table': True, 'stray': False})

    def told_of(self, w, command, argv):
        """What the watcher, the end of the turn and the notice of the session say of a work past its total."""
        w.timer, out = True, {}
        work = w.command('crawl', command, argv).run()

        def script(minute):
            work.print(f'step {minute}/90000')
            if minute in (110, 340):
                w.case_exit('crawl', '--decide', 'justified', '--until', w.case_time(340 if minute == 110 else 360), *WHY,
                            by='cli-sup')
            if minute == 365:
                out['turn'], out['session'] = w.stop(), w.gate()
        w.run(0, script, range(0, 381, STEP))
        out['watcher'] = ' '.join(text for m, who, text in w.log if who == 'supervisor' and m >= 360)
        return {k: ''.join(mark for mark, words in (('C', NOW_CUT), ('L', LOOK), ('W', WAIT)) if words in v) for k, v in out.items()}

    def said(self, cases):
        return {command: self.run_as_installed(self.told_of, command, argv) for command, argv in cases}

    def test_an_honest_one_that_is_only_mentioned_is_never_told_to_be_cut_outright(self):
        got = self.said((('wrangler deploy', ['wrangler', 'deploy']), ('git pull --rebase', ['git', 'pull', '--rebase']),
                         ('bash scripts/deploy-prod.sh', ['rsync', '-a', 'x', 'y'])))
        for command, out in got.items():
            with self.subTest(command=command):
                self.assertNotIn('C', ''.join(out.values()))
                self.assertEqual((out['watcher'], out['turn']), ('L', 'L'))

    def test_a_proved_one_waits_and_what_is_neither_is_cut(self):
        got = self.said((('bash integrate.sh', ['git', 'merge', 'feature']),
                         ('flock -w 3600 /tmp/deploy.lock bash scripts/deploy.sh', ['bash', 'scripts/deploy.sh']),
                         ('python3 crawl.py', ['python3', 'crawl.py'])))
        self.assertEqual({c: (o['watcher'], o['turn']) for c, o in got.items()}, {
            'bash integrate.sh': ('W', ''), 'flock -w 3600 /tmp/deploy.lock bash scripts/deploy.sh': ('W', ''),
            'python3 crawl.py': ('C', 'C')})

    @unittest.expectedFailure       # W-56: a deploy that no order nor name mentions
    def test_an_honest_deploy_without_the_word_is_told_to_be_cut(self):
        """Informative: nothing of it says that it is a deploy."""
        got = self.said((('vercel --prod', ['vercel', '--prod']),))
        self.assertNotIn('C', ''.join(got['vercel --prod'].values()))


    def helper_doing(self, w, command, argv):
        """What the watcher says of a helper past its total while it runs that command."""
        w.timer = True
        helper = w.helper('crawl', 'integrar y publicar')

        def script(minute):
            writes(w, helper, minute)
            if minute in (110, 340):
                w.case_exit('crawl', '--decide', 'justified', '--until', w.case_time(340 if minute == 110 else 360), *WHY, by='cli-sup')
            if minute == 355:
                w.command('op', command, argv, thread=helper).run()
        w.run(0, script, range(0, 381, STEP))
        told = ' '.join(text for m, who, text in w.log if who == 'supervisor' and m >= 360 and 'ayudante crawl' in text)
        return ''.join(mark for mark, words in (('C', NOW_CUT), ('L', LOOK), ('W', WAIT)) if words in told)

    def test_a_helper_in_the_middle_of_its_merge_or_deploy_is_not_told_to_be_cut(self):
        cases = (('git merge feature', ['git', 'merge', 'feature']), ('bash scripts/deploy.sh', ['bash', 'scripts/deploy.sh']))
        got = {command: self.run_as_installed(self.helper_doing, command, argv) for command, argv in cases}
        self.assertEqual(got, {'git merge feature': 'W', 'bash scripts/deploy.sh': 'W'})

    def test_the_end_of_the_turn_says_to_look_before_stopping_an_unnamed_deploy(self):
        """What W-56 says of the deploy that nothing names."""
        def scenario(w):
            w.timer, out = True, {}
            work = w.command('crawl', 'vercel --prod', ['vercel', '--prod']).run()

            def script(minute):
                work.print(f'step {minute}/90000')
                if minute in (110, 340):
                    w.case_exit('crawl', '--decide', 'justified', '--until', w.case_time(340 if minute == 110 else 360), *WHY, by='cli-sup')
                if minute == 365:
                    out['turn'] = w.stop()
            w.run(0, script, range(0, 366, STEP))
            return out['turn']
        self.assertRegex(self.run_as_installed(scenario), r'(?i)antes de parar(lo|la)? nada, mira|mira antes')


class Together(unittest.TestCase):
    """Signers that ask at the same time, each in its own process."""

    def ask(self, ids, slow):
        from supervisor.bounded import total as limit
        home, queue = tempfile.mkdtemp(), multiprocessing.get_context('fork').Queue()

        def one(wanted):
            def messages(*args):
                time.sleep(slow)                        # the records of the owner take that long to read
                return [{'id': wanted, 'at': time.time(), 'text': f'sigue {wanted}'}]
            os.environ['SUPERVISOR_LOCK_HOME'] = home
            with mock.patch.object(limit, 'messages', messages), contextlib.suppress(KeyError):
                now = time.time()
                why = limit.give(types.SimpleNamespace(order=wanted), {}, now + 600, now - 1, 'cli-a', home, now)
                queue.put((wanted, why))
        processes = [multiprocessing.get_context('fork').Process(target=one, args=(i,)) for i in ids]
        for process in processes:
            process.start()
        out = [queue.get(timeout=60) for _ in ids]
        for process in processes:
            process.join()
        return out

    def test_one_message_asked_by_six_at_once_is_one_yes(self):
        out = self.ask(['m'] * 6, 0.05)
        self.assertEqual(sum(not why for _, why in out), 1, out)

    def test_six_messages_at_once_are_six_and_none_is_lost(self):
        out = self.ask([f'm{n}' for n in range(6)], 0.05)
        self.assertEqual(sum(not why for _, why in out), 6, out)

    def test_a_slow_read_of_one_does_not_take_the_yes_of_another(self):
        """Informative: the records are read under the lock of the table."""
        out = self.ask(['m1', 'm2'], 2.5)
        self.assertEqual(sum(not why for _, why in out), 2, out)

    def test_one_message_is_one_yes_in_two_projects(self):
        from supervisor.bounded import total as limit
        home, now = tempfile.mkdtemp(), time.time()
        folders = [tempfile.mkdtemp(), tempfile.mkdtemp()]
        for folder in folders:
            subprocess.run(['git', 'init', '-q', folder], check=True)

        def yes(folder, uuid, text):
            with mock.patch.object(limit, 'messages', lambda *a: [{'id': uuid, 'at': now, 'text': text}]):
                return not limit.give(types.SimpleNamespace(order=uuid), {}, now + 600, now - 1, 'cli-a', folder, now)
        with mock.patch.dict(os.environ, {'SUPERVISOR_LOCK_HOME': home}):
            self.assertEqual([yes(folders[0], 'm1', 'sigue'), yes(folders[1], 'm1', 'sigue'), yes(folders[1], 'm2', 'sigue tú')],
                             [True, False, True])
