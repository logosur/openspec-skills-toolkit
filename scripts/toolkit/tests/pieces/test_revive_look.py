"""Looking at the revive plan changes nothing, and what he approved leaves first (change account-switch-wakes).

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_revive_look -v   (from the repository root)

`supervisor-lock revive` writes the plan the sender gate obeys and charges an attempt for each name on it, so a session that
only wanted to look took the next pass away from the task that sends. The registry, the locks, the app records and the
approval are synthetic: no real session is read or written to.
"""
import json
import os
import time

from scripts.toolkit.tests.pieces._fake_approval import FakeApproval
from scripts.toolkit.tests.pieces.test_supervisor_lock import ApiErrorBase

# what may differ after a look: the record of the calls of the stand-in itself
OWN = ('calls.jsonl',)


class ReviveWorld(ApiErrorBase):

    def setUp(self):
        super().setUp()
        self.fake = FakeApproval(self.tmp)
        self.env['SUPERVISOR_RESUME_APPROVAL'] = self.fake.path

    def supervision(self, **values):
        directory = self.mkdir('config-look')
        with open(os.path.join(directory, 'supervision.json'), 'w') as fh:
            json.dump(values, fh)
        self.env['CLAUDE_TOOLKIT_CONFIG_DIR'] = directory

    def supervisor(self, n, ago=7200):
        """A supervisor of its own project whose process died `ago` seconds since."""
        sid = f'local_s{n}'
        cwd = self.repo(f'sup-{n}')
        self.session(sid, f'cli-s{n}', cwd, f'Supervisora sup-{n}', [self.said(ago)], live=False)
        out = self.run_cli('acquire', '--dir', cwd, '--session', sid)
        self.assertEqual(0, out.returncode, out.stdout + out.stderr)
        return sid, cwd

    def yes(self, sid, cwd, at):
        return {'target': sid, 'text': f'[cambio de cuenta] sigue, {sid}', 'batch': 'b1', 'project': os.path.basename(cwd),
                'cwd': cwd, 'decision': 'approve', 'at': at, 'expires': time.time() + 3600}

    def tree(self):
        found = {}
        for base, _, names in os.walk(self.tmp):
            for name in names:
                path = os.path.join(base, name)
                if name in OWN or os.sep + '.git' + os.sep in path or '__pycache__' in path:
                    continue
                with open(path, 'rb') as fh:
                    found[path] = (os.stat(path).st_mtime_ns, fh.read())
        return found


class LookTests(ReviveWorld):

    def due(self):
        """One of each: a session an API error cut, a question that is owed and a wake he approved."""
        cut = self.repo('proj-cut')
        self.session('local_cut', 'cli-cut', cut, 'proj-cut · tarea', [self.error(300)], live=False)
        asks = self.repo('proj-a')
        self.session('local_q', 'cli-q', asks, 'Preguntas de la supervisión de proj-a', [self.said(9000)], live=False)
        self.fake.wakes([{'session': 'local_q', 'batch': 'b1', 'project': 'proj-a', 'cwd': asks, 'requested_at': 1.0,
                          'delivered_at': None, 'text': '[reanudación] hay una tanda: `resume-approval show b1 --dialog`.'}])
        said, cwd = self.supervisor(1)
        self.fake.approved([self.yes(said, cwd, 5.0)])
        return {'local_cut', 'local_q', said}

    def look(self, *args):
        out = self.run_cli('revive', '--look', *args)
        self.assertEqual(0, out.returncode, out.stderr)
        return out.stdout

    def test_a_look_names_what_would_be_woken_and_changes_no_file(self):
        names = self.due()
        before = self.tree()
        shown = json.loads(self.look('--json'))
        self.assertEqual(names, {t['session_id'] for t in shown['targets']}, shown)
        self.look()
        self.assertEqual(before, self.tree())

    def test_a_look_takes_nothing_from_the_pass_that_sends(self):
        names = self.due()
        for _ in range(4):   # more looks than the attempts of a wake
            self.look()
        planned = self.plan()['targets']
        self.assertEqual(names, {t['session_id'] for t in planned})
        self.assertEqual({1}, {t['attempt'] for t in planned})

    def test_a_look_asks_for_no_admission(self):
        self.due()
        self.look()
        self.assertEqual([], self.fake.admits())
        self.assertFalse([c for c in self.fake.calls() if '--refresh' in c['args'] or '--done' in c['args']])

    def test_a_look_after_a_plan_says_that_it_is_on_its_way_and_keeps_the_plan(self):
        self.due()
        self.plan()
        before = self.tree()
        self.assertIn('WAIT', self.look())
        self.assertEqual(before, self.tree())

    def test_a_look_while_memory_holds_the_pass_does_not_lengthen_the_hold(self):
        self.due()
        gate = os.path.join(self.tmp, 'fake-memory')
        with open(gate, 'w') as fh:
            fh.write('#!/bin/sh\necho \'{"verdict": "WAIT", "text": "low"}\'\n')
        os.chmod(gate, 0o755)
        self.env['SUPERVISOR_MEMORY_GATE'] = gate
        before = self.tree()
        self.assertIn('HOLD-MEMORY', self.look())
        self.assertEqual(before, self.tree())

    def test_the_help_says_which_one_changes_nothing_and_which_one_charges(self):
        text = ' '.join(self.run_cli('revive', '--help').stdout.split())
        self.assertRegex(text, r'--look .*changes nothing')
        self.assertRegex(text, r'--plan .*writes the plan and spends an attempt')


class ApprovedFirstTests(ReviveWorld):
    """He approves the supervisors of a switch when the task that claimed it has finished (`done`): only this task can
    deliver them. With `revive_max_per_pass` at P, N of them leave in ceil(N / P) passes, whatever else is due."""

    PER_PASS = 2

    def setUp(self):
        super().setUp()
        self.supervision(revive_max_per_pass=self.PER_PASS)
        for n in range(4):
            self.session(f'local_w{n}', f'cli-w{n}', self.repo(f'proj-{n}'), f'proj-{n} · tarea', [self.error(300 + n)],
                         live=False)
        rows = []
        for n in range(2):
            cwd = self.repo(f'asks-{n}')
            self.session(f'local_q{n}', f'cli-q{n}', cwd, f'Preguntas de la supervisión de asks-{n}', [self.said(9000)],
                         live=False)
            rows.append({'session': f'local_q{n}', 'batch': f'b{n}', 'project': f'asks-{n}', 'cwd': cwd, 'requested_at': 1.0,
                         'delivered_at': None, 'text': f'[reanudación] hay una tanda: `resume-approval show b{n} --dialog`.'})
        self.fake.wakes(rows)

    def passes(self, rows, answer='delivered'):
        """The targets of each pass until every approved one was sent, a quarter of an hour between two passes. A session
        that is sent to starts, and its approval is spent."""
        left, out = list(rows), []
        while left:
            self.assertLess(len(out), 10, out)
            self.fake.approved(left)
            sids = [t['session_id'] for t in self.plan()['targets']]
            out.append(sids)
            for sid in sids:
                self.assertEqual(0, self.run_cli('revive', '--sent', sid, '--delivery', answer).returncode)
            left = [r for r in left if r['target'] not in sids]
            self.age_plans(900)
        return out

    def test_every_supervisor_approved_after_the_claimer_finished_leaves_within_the_stated_passes(self):
        rows = [self.yes(*self.supervisor(n), at=100.0 + n) for n in range(5)]
        sent = self.passes(rows)
        self.assertEqual([['local_s0', 'local_s1'], ['local_s2', 'local_s3'], ['local_s4', 'local_q0']], sent)

    def test_without_a_cap_they_all_leave_in_one_pass_and_first(self):
        self.supervision()
        rows = [self.yes(*self.supervisor(n), at=100.0 + n) for n in range(5)]
        (only,) = self.passes(rows)
        self.assertEqual([f'local_s{n}' for n in range(5)], only[:5])
        self.assertIn('local_q0', only)

    def test_one_that_does_not_start_does_not_take_the_turn_of_one_nobody_tried(self):
        rows = [self.yes(*self.supervisor(n), at=100.0 + n) for n in range(4)]
        self.fake.approved(rows)
        first = [t['session_id'] for t in self.plan()['targets']]
        for sid in first:
            self.run_cli('revive', '--sent', sid, '--delivery', 'error')
        self.age_plans(900)
        self.assertEqual((['local_s0', 'local_s1'], ['local_s2', 'local_s3']),
                         (first, [t['session_id'] for t in self.plan()['targets']]))

    def test_an_approved_supervisor_that_another_reason_names_goes_first_too(self):
        dead = self.supervisor(0)
        path = os.path.join(self.home, '.claude', 'supervisor', 'locks')
        for name in os.listdir(path):
            with open(os.path.join(path, name)) as fh:
                owner = json.load(fh)
            owner['heartbeat'] = self.stamp(7200)
            with open(os.path.join(path, name), 'w') as fh:
                json.dump(owner, fh)
        self.fake.approved([self.yes(*dead, at=100.0)])
        (first, _) = self.plan()['targets']
        self.assertEqual(('local_s0', 'dead'), (first['session_id'], first['reason']))

    def test_an_approved_session_that_supervises_nothing_keeps_its_place(self):
        cwd = self.repo('proj-work')
        self.session('local_work', 'cli-work', cwd, 'proj-work · tarea', [self.said(9000)], live=False)
        self.fake.approved([self.yes('local_work', cwd, 1.0)])
        self.assertEqual(['local_q0', 'local_q1'], [t['session_id'] for t in self.plan()['targets']])
