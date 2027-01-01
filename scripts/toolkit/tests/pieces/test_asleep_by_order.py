"""`asleep` of a project's own `supervision.json` (change account-switch-wakes): what the owner wants left asleep is woken by
nothing automatic, is offered in no question and is counted as stopped nowhere. A message he types there still works.

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_asleep_by_order -v   (from the repository root)
"""
import argparse
import contextlib
import io
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces import test_account_switch_hard_cases as hard
from scripts.toolkit.tests.pieces import test_revive_look as look
from scripts.toolkit.tests.pieces.test_account_switch_hard_cases import NOW, ledger
from scripts.toolkit.tests.pieces.test_resume_approval import SCRIPT
import project_override
import resume_batch as batches


def declare(directory, entries):
    folder = os.path.join(directory, '.claude', 'toolkit-override')
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, 'supervision.json'), 'w') as fh:
        json.dump({'asleep': entries}, fh)


class SwitchTests(hard.World):

    def scene(self, entries=('*',), subproject=None):
        """Three supervisors and a worker; `sup1` and its worker belong to the project that declares it."""
        self.start(supervisors=3, workers=1)
        self.quiet = self.project('p-sup1')
        if subproject:
            path = os.path.join(self.dirs['locks'], 'locks', 'p-sup1.json')
            with open(path) as fh:
                lock = json.load(fh)
            with open(path, 'w') as fh:
                json.dump(dict(lock, key='p--' + subproject, subproject=subproject, checkout=self.quiet), fh)
        declare(self.quiet, list(entries))

    def text(self, command):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(self.mod, 'read_storage', lambda: None):
            command(argparse.Namespace(json=False, notify=False, event=None, session='c0', force=False))
        return out.getvalue()

    def test_it_is_in_force_as_soon_as_it_is_written(self):
        self.assertEqual((list, project_override.RESTRICT), project_override.KEYS['supervision']['asleep'][:2])

    def check_waves(self, entries, subproject=None):
        self.scene(entries, subproject)
        woken = []
        for n in range(3):
            self.clock(NOW + n * 700)
            sent = self.claim(f'c{n}') or self.mine(f'c{n}')
            self.wake([s for s in sent if 'sup' in s])
            woken += sent
        self.assertNotIn('local_sup1', woken)
        self.assertLessEqual({'local_sup0', 'local_sup2'}, set(woken))
        self.assertEqual([], self.mod.supervisors_stopped(self.event()))
        for command in (self.mod.cmd_status, self.mod.cmd_audit):
            lines = [x for x in self.text(command).splitlines() if 'por orden' in x]
            self.assertEqual(1, len(lines), self.text(command))
            self.assertIn('Title sup1', lines[0])

    def test_no_wave_wakes_a_whole_project_left_asleep(self):
        self.check_waves(('*',))

    def test_no_wave_wakes_one_session_left_asleep(self):
        self.check_waves(('local_sup1',))

    def test_no_wave_wakes_the_supervisor_of_a_subproject_left_asleep(self):
        self.check_waves(('puzzles',), 'puzzles')

    def test_another_subproject_of_the_same_repository_is_not_touched(self):
        self.scene(('other',), 'puzzles')
        self.assertFalse(self.mod.kept_asleep('local_sup1'))

    def test_a_subproject_asleep_beside_a_live_supervisor_of_the_same_repository(self):
        """Both supervisors have the same checkout: only the one of the declared scope stays asleep."""
        self.scene(('puzzles',), 'puzzles')
        for name, scope in (('p-sup0', None), ('p-sup2', 'games')):
            path = os.path.join(self.dirs['locks'], 'locks', name + '.json')
            with open(path) as fh:
                lock = json.load(fh)
            with open(path, 'w') as fh:
                json.dump(dict(lock, key=name, subproject=scope, checkout=self.quiet), fh)
        woken = []
        for n in range(3):
            self.clock(NOW + n * 700)
            sent = self.claim(f'c{n}') or self.mine(f'c{n}')
            self.wake([s for s in sent if 'sup' in s])
            woken += sent
        self.assertNotIn('local_sup1', woken)
        self.assertLessEqual({'local_sup0', 'local_sup2'}, set(woken))

    def test_the_installation_check_fails_while_one_he_ordered_asleep_is_not_declared(self):
        self.scene(('puzzles',), 'puzzles')
        other = self.project('p-sup0')
        self.set_piece({'asleep_ordered': [self.quiet + '#puzzles', other], 'after_switch_supervisors': True})
        self.assertEqual([other], self.mod.asleep_undeclared())
        self.assertIn('MAL sin declarar dormido', self.text(self.mod.cmd_doctor))
        declare(other, ['*'])
        self.assertEqual([], self.mod.asleep_undeclared())
        self.assertNotIn('MAL sin declarar dormido', self.text(self.mod.cmd_doctor))
        self.set_piece({'asleep_ordered': [self.quiet], 'after_switch_supervisors': True})
        self.assertEqual([self.quiet], self.mod.asleep_undeclared(), 'one scope asleep is not the whole project')
        self.set_piece({'asleep_ordered': [self.quiet], 'after_switch_supervisors': False})
        self.assertEqual([], self.mod.asleep_undeclared(), 'no wave wakes anybody then')

    def test_the_remote_control_list_leaves_it_out(self):
        self.scene()
        event = dict(self.event(), remote_had=['local_sup0', 'local_sup1'])
        with mock.patch.object(self.mod, 'rc_wanted', return_value=True):
            view = self.mod.rc_view(event)
        self.assertEqual(['local_sup0', 'local_sup2'], [r['sessionId'] for r in view['owed']], 'every other supervisor has it on')
        self.assertNotIn('local_sup1', str(view), 'neither named nor counted')

    def test_no_question_offers_it_nor_counts_it_and_a_yes_to_all_does_not_wake_it(self):
        self.set_piece({'after_switch_supervisors': False})
        self.scene(())
        for cli in ('sup0', 'sup1'):       # it was already waiting for his answer when he ordered it
            self.assertEqual(ledger.WAIT, ledger.admit('revive', [f'local_{cli}'], text='sigue', now=NOW)['results'][0]['verdict'])
        batches.sync(now=NOW)
        declare(self.quiet, ['*'])
        batches.sync(now=NOW)
        self.assertEqual({'local_sup0'}, {t for b in batches.open_batches().values() for t in b['targets']})
        self.assertEqual({'local_sup0'}, set(ledger.pending()))
        self.assertEqual((ledger.DENIED, 'asleep'), tuple(self.gate('local_sup1')[k] for k in ('verdict', 'rule')))
        done = subprocess.run([sys.executable, SCRIPT, 'approve', '--target', 'local_sup0', 'local_sup1', '--order', 'todas'],
                              capture_output=True, text=True, timeout=60, env=self.typed())
        self.assertIn('APPROVED local_sup0', done.stdout, done.stderr)
        self.assertNotIn('APPROVED local_sup1', done.stdout)
        self.assertIn('local_sup1', done.stderr)

    def typed(self):
        path = os.path.join(self.tmp, 'fake-lock.py')
        with open(path, 'w') as fh:
            fh.write("import time\n\ndef session_files(sid, cwd):\n    return ['transcript']\n\n"
                     "def last_proven_human_input(path, cutoff):\n    return time.time() - 60\n")
        return dict(os.environ, SUPERVISOR_LOCK_BIN=path, CLAUDE_CODE_SESSION_ID='local_me')

    def test_a_yes_he_gave_before_is_not_delivered(self):
        self.scene(())
        ledger.record_decision('local_sup1', 'approve', at=NOW - 60, text='sigue', estimate={'tokens': hard.BIG})
        self.assertEqual(['local_sup1'], [r['target'] for r in ledger.approved_unspent(now=NOW)])
        declare(self.quiet, ['*'])
        self.assertEqual([], ledger.approved_unspent(now=NOW))

    def test_once_he_types_there_it_works_like_any_other(self):
        self.scene()
        self.say('sup1', NOW - 5)
        self.registry('sup1', cwd=self.quiet, status='busy')
        self.assertEqual(ledger.GRANT, self.gate('local_sup1')['verdict'])


class ReviveTests(look.ReviveWorld):

    def test_the_revive_task_and_the_watchdog_do_not_know_it_is_stopped(self):
        awake, _ = self.supervisor(1)
        quiet, cwd = self.supervisor(2)
        said, other = self.supervisor(3)
        self.fake.approved([self.yes(said, other, 5.0)])
        for directory in (cwd, other):
            declare(directory, ['*'])
        for path in self.locks():
            with open(path) as fh:
                lock = json.load(fh)
            with open(path, 'w') as fh:
                json.dump(dict(lock, heartbeat='2026-12-01T00:00:00+00:00'), fh)
        self.assertEqual({awake}, {t['session_id'] for t in self.plan()['targets']})
        told = self.run_cli('watchdog').stdout
        self.assertIn('DEAD', told)
        self.assertNotIn('sup-2', told)
        self.assertNotIn('sup-3', told)

    def test_no_reload_notice_is_planned_for_a_subproject_left_asleep(self):
        """After a change of the skill: not named, not asked about, not counted and not even written down as planned."""
        awake, _ = self.supervisor(1)
        quiet, cwd = self.supervisor(2)
        for path in self.locks():
            with open(path) as fh:
                lock = json.load(fh)
            # taken long ago: a lock of this very second is younger than `--skill-after 0` and is left to its own reading
            lock['started'] = '2026-12-01T00:00:00+00:00'
            if lock['session_id'] == quiet:
                lock['subproject'] = 'puzzles'
            with open(path, 'w') as fh:
                json.dump(lock, fh)
        skill = os.path.join(self.mkdir('skill'), 'SKILL.md')
        with open(skill, 'w') as fh:
            fh.write('changed')
        os.utime(skill, (1, 1))
        env = {'SUPERVISOR_SKILL_FILE': skill}

        def named(*args):
            out = self.run_cli('revive', '--skill-after', '0', '--json', *args, env=env)
            self.assertEqual(0, out.returncode, out.stderr)
            return {t['session_id'] for t in json.loads(out.stdout)['targets'] if t['reason'] == 'skill'}, out.stdout
        self.assertEqual({awake, quiet}, named('--look')[0], 'the control: the change reaches both')
        declare(cwd, ['puzzles'])
        found, text = named()
        self.assertEqual({awake}, found)
        self.assertNotIn(quiet, text)
        self.assertNotIn(quiet, json.dumps(self.fake.calls()))
        for base, _, names in os.walk(os.path.join(self.home, '.claude', 'supervisor')):
            if 'revive.log' in names:
                with open(os.path.join(base, 'revive.log')) as fh:
                    self.assertNotIn(quiet, fh.read())

    def locks(self):
        folder = os.path.join(self.home, '.claude', 'supervisor', 'locks')
        return [os.path.join(folder, name) for name in os.listdir(folder) if name.endswith('.json')]


if __name__ == '__main__':
    unittest.main()
