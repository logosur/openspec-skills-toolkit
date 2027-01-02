"""Every session of a supervised project has a mission with an end, also the ones the developer opens (own_sessions)."""
import importlib
import json
import os
import subprocess
import sys
import time
import unittest

from scripts.toolkit.tests.pieces.test_hierarchy_watch import WatchBase
from scripts.toolkit.tests.pieces.test_mission_cmd import CommandBase, command, missions
from scripts.toolkit.tests.pieces.test_mission_progress import iso
from scripts.toolkit.tests.pieces.test_supervisor_lock import ENTRY
from scripts.toolkit.tests.pieces.test_work_role import library

own, watching, closing_, lock_mod = (importlib.import_module(f'{library().__name__}.{name}')
                                     for name in ('own_sessions', 'mission_watch', 'closable', 'lock'))


class OwnBase(CommandBase):
    """A repository supervised by `local_sup`, with app records, CLI records and transcripts written by the test."""

    def setUp(self):
        super().setUp()
        self.session('local_sup', cli='cli-sup')
        self.cli_('acquire', '--dir', self.repo, '--session', 'local_sup')

    def cli_(self, *args, code=0):
        done = subprocess.run([sys.executable, ENTRY, *args], capture_output=True, text=True, env=dict(os.environ),
                              timeout=120, cwd=self.repo)
        self.assertEqual(done.returncode, code, done.stdout + done.stderr)
        return done.stdout + done.stderr

    def session(self, local, cli=None, cwd=None, status=None, ago_h=0, **record):
        cli, cwd = cli or f'cli-{local}', cwd or self.repo
        at = int((time.time() - ago_h * 3600) * 1000)
        self.write(os.path.join(self.home, 'app'), f'{local}.json', json.dumps(
            {'sessionId': local, 'cliSessionId': cli, 'cwd': cwd, 'title': local, 'lastActivityAt': at,
             'createdAt': at, **record}))
        if status:
            self.write(os.path.join(self.home, 'cli-sessions'), f'{local}.json', json.dumps(
                {'sessionId': cli, 'hostSessionId': local, 'cwd': cwd, 'pid': os.getpid(), 'status': status}))

    def typed(self, cli, text, ago_s=3600):
        when = time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(time.time() - ago_s))
        row = {'type': 'user', 'timestamp': when, 'origin': {'kind': 'human'}, 'message': {'role': 'user', 'content': text}}
        path = os.path.join(self.home, 'projects', 'demo', f'{cli}.jsonl')
        self.write(os.path.dirname(path), os.path.basename(path), json.dumps(row) + '\n')
        os.utime(path, (time.time() - ago_s,) * 2)

    def lines(self):
        return [one.text for one in watching.findings(self.key, clocks=False, look=False) if one.kind == 'NOMISSION']

    def find(self, key, now):
        return watching.findings(key, now, clocks=False, look=False)

    def owner(self):
        return dict(lock_mod.Store().read(self.key), key=self.key)


class NoDismissalTest(OwnBase):
    def test_a_session_of_his_is_said_so_and_holds_every_turn_until_it_has_a_mission(self):
        self.session('local_own', ago_h=3)
        self.typed('cli-local_own', 'make the video of the poster')
        self.session('local_child', ago_h=3, spawnedFrom={'sessionId': 'local_sup'})
        self.typed('cli-local_child', 'and this one')
        said = self.lines()
        self.assertIn(f'NOMISSION session local_own {own.OWN_WORDS}', said)
        self.assertIn('NOMISSION session local_child', said)
        self.assertEqual(own.held(self.owner(), 'local_sup', 'before', self.find, watching.ports()), 'before')       # not yet `round_min`
        later = time.time() + 3 * 3600
        text = own.held(self.owner(), 'local_sup', '', self.find, watching.ports(), now=later)
        self.assertEqual(text, own.held(self.owner(), 'local_sup', '', self.find, watching.ports(), now=later))     # every turn, not once a round
        self.assertIn('mission open', text)
        self.assertIn("--source 'order:make the video of the poster'", text)
        self.assertIn('--carrier local_own', text)
        self.assertNotIn('local_child', text)
        self.open('--carrier', 'local_own', '--finish', 'commit', slug=None, source='order:make the video of the poster')
        self.assertEqual(own.held(self.owner(), 'local_sup', '', self.find, watching.ports(), now=later), '')

    def test_the_stop_hook_of_the_root_asks_it(self):
        with open(os.path.join(os.path.dirname(own.__file__), 'hook.py')) as fh:
            self.assertIn('own_sessions.held(owner, local, mission_watch.stop_block(owner, local),', fh.read())


class FinishTest(OwnBase):
    def test_a_file_that_is_already_there_is_no_finish(self):
        self.write(self.repo, 'out.pdf', 'done before\n')
        self.assertIn('already there', self.open('--finish', 'file:out.pdf', slug=None, code=3))
        os.utime(os.path.join(self.repo, 'out.pdf'), (time.time() - 3600,) * 2)
        self.session('local_w')
        self.assertIn('already there', self.open('--finish', 'file:out.pdf', '--carrier', 'local_w', slug=None, code=3))
        self.assertEqual(missions.all(self.key), [])
        self.open('--finish', 'file:next.pdf', slug=None)

    def test_not_closed_while_its_carrier_works_or_has_a_newer_message_of_his(self):
        self.session('local_w', status='busy')
        made = self.open('--finish', 'commit', '--carrier', 'local_w', slug=None)
        close = ('close', made['id'], '--why', 'enough', '--his-words', 'stop it here please', '--dir', self.repo)
        self.assertIn('still working', self.run_(*close, code=3))
        self.session('local_w', status='idle')
        self.typed('cli-local_w', 'now render the video too', ago_s=0)
        plain = ('close', made['id'], '--why', 'enough', '--dir', self.repo)
        self.assertIn('he wrote in its carrier', self.run_(*plain, code=3))
        self.typed('cli-local_w', 'thanks, stop it here please', ago_s=0)
        self.run_(*close, '--session', 'cli-local_w')


class ExcludeTest(WatchBase):
    def test_a_session_that_works_cannot_be_excluded_and_it_is_said_once(self):
        self.session('local_work', turns=3, status='busy')
        self.session('local_q')
        self.acquire()
        lines = self.watch('--exclude', 'local_work', timeout='1')
        self.assertIn('EXCLUDE_IGNORED', self.words(lines))
        self.assertNotIn('EXCLUDE_IGNORED', self.words(self.watch('--exclude', 'local_work', timeout='1')))

    def test_a_helper_stays_excluded(self):
        project = {'key': 'k', 'checkout': self.repo_dir}
        rows = {'local_sup': {'id': 'local_sup', 'title': 'x'}, 'local_w': {'id': 'local_w', 'title': 'y'}}
        self.assertEqual(own.excluded_work(watching.ports(), project, 'local_sup', rows, {'local_sup', 'local_w', 'local_gone'}), {'local_w'})


class HoldTest(OwnBase):
    def hold(self, reason, code=0):
        return self.cli_('hold', '--dir', self.repo, '--session', 'local_sup', '--target', 'local_w', '--reason', reason,
                         code=code)

    def closable(self):
        return self.cli_('closable', '--dir', self.repo)

    def test_no_wait_leans_on_an_approval_nobody_asked(self):
        self.session('local_w', ago_h=5)
        self.assertIn('archive_session', self.hold('el poster lo aprueba el desarrollador', code=2))
        self.assertIn('archive_session', self.hold('ask-queue nope: espera su respuesta', code=2))

    def test_a_wait_falls_when_he_writes_there_after_it(self):
        self.session('local_w', ago_h=5)
        self.typed('cli-local_w', 'make the video', ago_s=5 * 3600)
        self.hold('the rule of the project keeps it until the run ends')
        self.assertIn('HOLD local_w', self.closable())
        path = closing_.holds_path(self.key)
        with open(path) as fh:
            holds = json.load(fh)
        holds['local_w']['at_epoch'] = time.time() - 2 * 3600
        with open(path, 'w') as fh:
            json.dump(holds, fh)
        self.typed('cli-local_w', 'approved', ago_s=3600)
        shown = self.closable()
        self.assertIn('CLOSABLE local_w', shown)
        self.assertNotIn('HOLD local_w', shown)


class ChildrenTest(OwnBase):
    def test_a_child_in_another_folder_is_seen_by_the_project_of_its_mother(self):
        other = os.path.join(self.home, 'elsewhere')
        os.makedirs(other)
        self.git(other, 'init', '-q', '-b', 'main')
        self.write(other, 'README.md', 'other\n')
        self.commit(other, 'start')
        self.session('local_mother', ago_h=5)
        self.session('local_kid', cwd=other, ago_h=5, spawnedFrom={'sessionId': 'local_mother'})
        self.session('local_grandkid', cwd=other, ago_h=5, parentSessionId='local_kid')
        self.session('local_stranger', cwd=other, ago_h=5)
        said = '\n'.join(self.lines())
        self.assertIn('local_kid', said)
        self.assertIn('local_grandkid', said)
        self.assertNotIn('local_stranger', said)
        shown = self.cli_('closable', '--dir', self.repo)
        self.assertIn('CLOSABLE local_kid', shown)
        self.assertIn('look and close only', shown)
        self.assertIn('child of local_mother', self.cli_('sessions', '--dir', self.repo))
        # a living supervisor of that folder answers for it
        self.session('local_theirs', cwd=other, status='idle')
        self.cli_('acquire', '--dir', other, '--session', 'local_theirs')
        self.assertNotIn('local_kid', '\n'.join(self.lines()))


if __name__ == '__main__':
    unittest.main()
