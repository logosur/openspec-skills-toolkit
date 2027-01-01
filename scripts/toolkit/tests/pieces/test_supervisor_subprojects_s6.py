"""Section 6 of supervisor-subprojects, on the supervisor-lock side: revival, watchdog, unattended tracking and the
fallback hand-off treat every scoped lock as one supervisor.

The helpers (synthetic repositories, the lock fixtures, the census fixtures) are those of test_supervisor_lock. The
module is imported, not its classes, so unittest discovers each class of that file only once.
"""
import json
import os
import subprocess
import sys
import time
import unittest
from datetime import datetime, timedelta

from scripts.toolkit.tests.pieces import test_supervisor_lock as base

ENTRY = base.ENTRY
LOADER = base.LOADER
SCOPES = ('main', 'app-web', 'marketing')
START = 'FALLBACK 7 five_hour=unknown seven_day=unknown paid=unknown extra=unknown'   # a reading without figures


def iso_ago(seconds):
    return (datetime.now() - timedelta(seconds=seconds)).astimezone().isoformat(timespec='seconds')


class RevivalBase(base.SubprojectSessionsBase):
    """Three scopes of `demo-repo`, each able to hold a lock whose owner is `local_<scope>`."""

    def key(self, scope):
        return self.base['key'] + ('' if scope == 'main' else '--' + scope)

    def age(self, seconds, scopes=SCOPES):
        for scope in scopes:
            record = self.scoped_record(scope)
            record['heartbeat'] = iso_ago(seconds)
            self.write_scoped_record(scope, record)

    def revive(self, *args, usage='yes'):
        r = self.run_cli('revive', '--json', *args, env={'SUPERVISOR_USAGE': usage})
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def revive_state(self):
        with open(os.path.join(self.home, '.claude', 'supervisor', 'revive.json')) as fh:
            return json.load(fh)

    def write_revive_state(self, state):
        with open(os.path.join(self.home, '.claude', 'supervisor', 'revive.json'), 'w') as fh:
            json.dump(state, fh)


class SubprojectRevivalTest(RevivalBase):
    def test_three_dead_locks_yield_three_scoped_targets(self):
        self.acquire_all()
        self.age(1200)
        plan = self.revive()
        by_key = {t['key']: t for t in plan['targets']}
        self.assertEqual(sorted(by_key), sorted(self.key(scope) for scope in SCOPES))
        for scope in SCOPES:
            target = by_key[self.key(scope)]
            self.assertEqual((target['session_id'], target['reason'], target['attempt']),
                             ('local_' + scope, 'dead', 1))
        main_text = by_key[self.key('main')]['message']
        self.assertNotIn('--subproject', main_text)
        self.assertNotIn('Tu cerrojo es el de', main_text)
        self.assertEqual(by_key[self.key('main')]['project'], 'demo-repo')
        for scope in ('app-web', 'marketing'):
            target = by_key[self.key(scope)]
            self.assertEqual(target['project'], f'demo-repo · {scope}')
            self.assertIn(f'Tu cerrojo es el de «{target["project"]}»', target['message'])
            self.assertIn(f'`supervisor-lock wait --subproject {scope}`', target['message'])
            self.assertEqual(target['message'].count('--subproject'), 1)

    def test_whoever_ended_its_mission_is_not_woken_nor_told_dead(self):
        self.acquire_all()
        made = self.scope_mission('app-web')
        path = os.path.join(self.home, '.claude', 'supervisor', 'missions', self.base['key'], made + '.json')
        with open(path) as fh:
            mission = json.load(fh)
        mission.update(state='done', carrier={'kind': 'session', 'id': 'local_app-web'})
        with open(path, 'w') as fh:
            json.dump(mission, fh)
        self.age(1200)
        plan = self.revive()
        self.assertEqual(sorted(t['key'] for t in plan['targets']), sorted(self.key(s) for s in ('main', 'marketing')))
        self.assertIn(f'ENDED local_app-web {self.key("app-web")}', '\n'.join(plan['notes']))
        self.assertNotIn(self.key('app-web'), self.revive_state())
        out = self.run_cli('watchdog', env={'SUPERVISOR_WATCHDOG_CLOUD': '0'})
        self.assertIn(f'DEAD {self.key("marketing")} ', out.stdout)
        self.assertNotIn(self.key('app-web'), out.stdout)

    def test_attempts_and_waits_are_kept_per_scoped_key(self):
        self.acquire_all()
        self.age(1200)
        self.revive()
        state = self.revive_state()
        self.assertEqual(sorted(state), sorted(self.key(scope) for scope in SCOPES))
        self.assertEqual({k: (v['session'], v['attempts']) for k, v in state.items()},
                         {self.key(scope): ('local_' + scope, 1) for scope in SCOPES})
        # only app-web becomes due again: the others still wait, and the retry counts do not leak across keys
        state[self.key('app-web')]['planned_at'] = time.time() - 3600
        self.write_revive_state(state)
        plan = self.revive()
        self.assertEqual([(t['key'], t['attempt']) for t in plan['targets']], [(self.key('app-web'), 2)])
        waiting = [line for line in plan['notes'] if line.startswith('WAIT ')]
        self.assertEqual(sorted(line.split()[2] for line in waiting), sorted(self.key(s) for s in ('main', 'marketing')))
        self.assertEqual({k: v['attempts'] for k, v in self.revive_state().items()},
                         {self.key('main'): 1, self.key('app-web'): 2, self.key('marketing'): 1})

    def test_a_dead_scope_does_not_mark_a_healthy_sibling(self):
        self.acquire_all()
        self.session('local_marketing', os.path.join(self.repo_path, 'marketing'), status='busy', updated=2 ** 42)
        self.age(1200, ('main', 'app-web'))
        plan = self.revive()
        self.assertEqual(sorted(t['key'] for t in plan['targets']), sorted(self.key(s) for s in ('main', 'app-web')))
        self.assertNotIn(self.key('marketing'), self.revive_state())
        out = self.run_cli('watchdog', '--notify', env={'SUPERVISOR_WATCHDOG_CLOUD': '0', 'SUPERVISOR_NOTIFY': 'true'})
        self.assertIn(f'DEAD {self.key("app-web")} ', out.stdout)
        self.assertNotIn(f'DEAD {self.key("marketing")}', out.stdout)
        self.assertEqual(self.scoped_record('app-web').get('alerted_at'), None)   # inside the reviver's grace
        self.assertNotIn('alert_kind', self.scoped_record('marketing'))
        self.assertNotIn('alerted_at', self.scoped_record('marketing'))

    def test_alert_state_of_an_exhausted_scope_stays_in_its_own_lock(self):
        self.acquire_all()
        self.age(3600, ('app-web',))
        self.session('local_main', status='busy', updated=2 ** 42)
        self.session('local_marketing', os.path.join(self.repo_path, 'marketing'), status='busy', updated=2 ** 42)
        notices = os.path.join(self.tmp, 'notices.log')
        notify = os.path.join(self.tmp, 'notify')
        with open(notify, 'w') as fh:
            fh.write(f'#!/bin/sh\necho "$1 | $2" >> {notices}\n')
        os.chmod(notify, 0o755)
        env = {'SUPERVISOR_WATCHDOG_CLOUD': '0', 'SUPERVISOR_NOTIFY': notify}
        r = self.run_cli('watchdog', '--notify', env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('alerted_at', self.scoped_record('app-web'))
        self.assertEqual(self.scoped_record('app-web')['alert_kind'], 'DEAD')
        for scope in ('main', 'marketing'):
            self.assertNotIn('alerted_at', self.scoped_record(scope))
        with open(notices) as fh:
            lines = fh.read().splitlines()
        self.assertEqual(len([line for line in lines if 'Supervisión parada' in line]), 1)
        self.assertIn('Supervisión parada: demo-repo · app-web', lines[-1])

    def test_missing_mailbox_warnings_are_per_lock(self):
        self.acquire_all()
        for scope in ('main', 'app-web'):
            r = self.run_cli('beat', '--dir', self.repo_path, '--session', 'local_' + scope, '--subproject', scope,
                             '--mailbox', f'local_box_{scope}')
            self.assertEqual(r.returncode, 0, r.stderr)
        for scope in SCOPES:
            record = self.scoped_record(scope)
            record['started'] = iso_ago(7200)
            self.write_scoped_record(scope, record)
            self.session('local_' + scope, os.path.join(self.repo_path, scope if scope != 'main' else ''),
                         status='busy', updated=2 ** 42)
        notices = os.path.join(self.tmp, 'notices.log')
        notify = os.path.join(self.tmp, 'notify')
        with open(notify, 'w') as fh:
            fh.write(f'#!/bin/sh\necho "$1 | $2" >> {notices}\n')
        os.chmod(notify, 0o755)
        env = {'SUPERVISOR_WATCHDOG_CLOUD': '0', 'SUPERVISOR_NOTIFY': notify}
        # a live owner needs a fresh heartbeat or the watchdog reports it as silent instead
        for scope in SCOPES:
            record = self.scoped_record(scope)
            record['heartbeat'] = iso_ago(5)
            self.write_scoped_record(scope, record)
        r = self.run_cli('watchdog', '--notify', env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        flagged = [line.split()[1] for line in r.stdout.splitlines() if line.startswith('NOMAILBOX ')]
        self.assertEqual(flagged, [self.key('marketing')])
        with open(notices) as fh:
            lines = fh.read().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertIn('demo-repo · marketing', lines[0].split(' | ')[0])
        self.assertIn('Sesión de preguntas de demo-repo · marketing', lines[0])
        self.assertIn('nomailbox_alerted_at', self.scoped_record('marketing'))
        for scope in ('main', 'app-web'):
            self.assertNotIn('nomailbox_alerted_at', self.scoped_record(scope))

    def test_unattended_tracking_keeps_one_entry_per_scoped_key(self):
        self.acquire_all()
        for scope in ('app-web', 'marketing'):
            self.session('local_' + scope, os.path.join(self.repo_path, scope.replace('app-web', 'app')))
        self.session('local_main')
        folder = os.path.join(self.home, '.claude', 'supervisor')
        os.makedirs(os.path.join(folder, 'closable'), exist_ok=True)
        stamp = time.time()
        seen = {}
        for scope in ('app-web', 'marketing'):
            key = self.key(scope)
            with open(os.path.join(folder, 'closable', key + '.json'), 'w') as fh:
                json.dump({'owner': 'local_' + scope, 'time': stamp,
                           'closable': [{'id': 'local_done_' + scope, 'title': 'done ' + scope}]}, fh)
            seen[key] = {'local:local_done_' + scope: stamp - 3 * 3600}
        with open(os.path.join(folder, 'unattended.json'), 'w') as fh:
            json.dump(seen, fh)
        plan = self.revive()
        targets = {t['key']: t for t in plan['targets'] if t['reason'] == 'unattended'}
        self.assertEqual(sorted(targets), sorted(self.key(s) for s in ('app-web', 'marketing')))
        for scope in ('app-web', 'marketing'):
            target = targets[self.key(scope)]
            self.assertEqual(target['session_id'], 'local_' + scope)
            self.assertIn(f'sin atender esto de demo-repo · {scope}', target['message'])
            self.assertIn('local_done_' + scope, target['message'])
            self.assertIn(f'`supervisor-lock wait --subproject {scope}`', target['message'])
        state = self.revive_state()
        self.assertEqual(sorted(state), sorted(targets))
        with open(os.path.join(folder, 'unattended.json')) as fh:
            self.assertEqual(sorted(json.load(fh)), sorted(self.key(s) for s in SCOPES))

    def test_a_repository_without_subprojects_keeps_the_legacy_revive_text(self):
        self.configure({})
        repo = self.repo('plain-repo')
        r = self.run_cli('acquire', '--dir', repo, '--session', 'local_plain')
        self.assertEqual(r.returncode, 0, r.stderr)
        key = self.base_project(repo)['key']
        path = os.path.join(self.home, '.claude', 'supervisor', 'locks', key + '.json')
        with open(path) as fh:
            record = json.load(fh)
        record['heartbeat'] = iso_ago(1200)
        with open(path, 'w') as fh:
            json.dump(record, fh)
        (target,) = self.revive()['targets']
        self.assertEqual((target['key'], target['project']), (key, 'plain-repo'))
        self.assertNotIn('--subproject', target['message'])
        self.assertNotIn('Tu cerrojo es el de', target['message'])
        self.assertIn('vuelve a armar tu vigilante (`supervisor-lock wait`)', target['message'])


class SubprojectFallbackTest(base.SubprojectSessionsBase):
    """One machine-wide fallback episode, seen by three locks with their own markers and their own FALLBACK_END."""

    def setUp(self):
        super().setUp()
        self.script = os.path.join(self.home, '.claude', 'scripts', 'fallback-mode')
        self.state_dir = os.path.join(self.home, '.claude', 'state', 'fallback-mode')
        os.makedirs(os.path.dirname(self.script), exist_ok=True)
        with open(self.script, 'w') as fh:
            fh.write('# test double: only its presence matters\n')
        os.makedirs(self.state_dir, exist_ok=True)
        self.worktrees = {
            'app-web': self.worktree('app-web/launch', 'demo-repo-wt-app'),
            'marketing': self.worktree('marketing/launch', 'demo-repo-wt-mkt'),
        }

    def write_state(self, mode='fallback', episode=7):
        with open(os.path.join(self.state_dir, 'state.json'), 'w') as fh:
            json.dump({'mode': mode, 'episode': episode, 'written_at': time.time()}, fh)

    def write_run(self, run_id, status, cwd, branch, outcome=None):
        folder = os.path.join(self.state_dir, 'runs', run_id)
        os.makedirs(folder)
        with open(os.path.join(folder, 'run.json'), 'w') as fh:
            json.dump({'id': run_id, 'status': status, 'project': self.repo_path, 'cwd': cwd, 'branch': branch,
                       'episode': 7}, fh)
        if outcome:
            with open(os.path.join(folder, 'result.json'), 'w') as fh:
                json.dump({'outcome': outcome}, fh)

    def watcher(self, scope):
        args = ['wait', '--dir', self.repo_path, '--owner', 'local_' + scope, '--subproject', scope,
                '--interval', '0.05', '--timeout', '1', '--all-idle-after', '0']
        return subprocess.Popen([sys.executable, ENTRY, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, env=self.env, cwd=self.tmp)

    def finish(self, proc):
        out, err = proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 0, err)
        return out.strip()

    def markers(self):
        folder = os.path.join(self.home, '.claude', 'supervisor', 'fallback')
        return sorted(os.listdir(folder)) if os.path.isdir(folder) else []

    def test_each_lock_signals_the_same_episode_with_its_own_marker(self):
        self.acquire_all()
        self.write_state()
        outs = {scope: self.finish(self.watcher(scope)) for scope in SCOPES}
        self.assertEqual(outs, {scope: START for scope in SCOPES})
        self.assertEqual(self.markers(), sorted(f'{self.base["key"]}{"" if s == "main" else "--" + s}.json' for s in SCOPES))
        with open(os.path.join(self.state_dir, 'state.json')) as fh:
            self.assertEqual(json.load(fh)['episode'], 7)
        self.assertEqual(sorted(os.listdir(self.state_dir)).count('state.json'), 1)   # one machine state, no per-lock copy
        # a second wait of one scope holds on the episode and does not announce it again
        again = self.watcher('app-web')
        time.sleep(0.4)
        self.assertIsNone(again.poll())
        again.terminate()
        again.wait(timeout=10)

    def test_fallback_end_lists_only_the_outcomes_of_its_own_lock(self):
        self.acquire_all()
        self.write_run('20261201-000001-aaaaaa', 'done', self.worktrees['app-web'], 'app-web/launch', 'done')
        self.write_run('20261201-000002-bbbbbb', 'pending', self.worktrees['marketing'], 'marketing/launch')
        self.write_run('20261201-000003-cccccc', 'failed', self.repo_path + '-gone', 'marketing/old')
        self.session('local_app', os.path.join(self.repo_path, 'app'))
        self.session('local_mkt', os.path.join(self.repo_path, 'marketing'))
        self.session('local_main_held')
        with open(os.path.join(self.state_dir, 'held-7.jsonl'), 'w') as fh:
            for sid in ('local_app', 'local_mkt', 'local_main_held', 'local_unknown'):
                fh.write(json.dumps({'session_id': sid, 'prompt': 'synthetic'}) + '\n')
        self.write_state()
        procs = {scope: self.watcher(scope) for scope in SCOPES}
        for scope in SCOPES:
            self.assertEqual(self.finish(procs[scope]), START)
        # while the episode lasts each lock hears only of the runs that ended in its own scope, one per wake; a run
        # of another scope is never its signal (the main lock has none)
        self.assertEqual(self.finish(self.watcher('app-web')), 'FALLBACK_RUN 20261201-000001-aaaaaa done')
        self.assertEqual(self.finish(self.watcher('marketing')), 'FALLBACK_RUN 20261201-000003-cccccc failed')
        waiting = {scope: self.watcher(scope) for scope in SCOPES}   # nothing is repeated: the three hold
        time.sleep(0.4)
        for scope in SCOPES:
            self.assertIsNone(waiting[scope].poll(), scope)
        self.session('local_app', os.path.join(self.repo_path, 'app'))   # a child ends its turn: still no other signal
        time.sleep(0.4)
        for scope in SCOPES:
            self.assertIsNone(waiting[scope].poll(), scope)
        self.write_state(mode='anthropic')
        outs = {scope: self.finish(waiting[scope]) for scope in SCOPES}
        self.assertEqual(outs['app-web'], 'FALLBACK_END 7 runs=20261201-000001-aaaaaa:done held=local_app')
        self.assertEqual(outs['marketing'],
                         'FALLBACK_END 7 runs=20261201-000002-bbbbbb:pending,20261201-000003-cccccc:failed '
                         'held=local_mkt')
        self.assertEqual(outs['main'], 'FALLBACK_END 7 runs=none held=local_main_held')
        self.assertNotIn('local_app', outs['main'] + outs['marketing'])
        self.assertNotIn('local_mkt', outs['main'] + outs['app-web'])

    def test_an_unscoped_repository_reports_every_run_and_held_session(self):
        self.configure({})
        self.write_run('20261201-000001-aaaaaa', 'done', self.worktrees['app-web'], 'app-web/launch', 'done')
        self.write_run('20261201-000002-bbbbbb', 'pending', self.worktrees['marketing'], 'marketing/launch')
        with open(os.path.join(self.state_dir, 'held-7.jsonl'), 'w') as fh:
            for sid in ('local_a', 'local_b'):
                fh.write(json.dumps({'session_id': sid}) + '\n')
        self.write_state()
        self.assertEqual(self.finish(self.run_wait()), START)
        self.assertEqual(self.finish(self.run_wait()), 'FALLBACK_RUN 20261201-000001-aaaaaa done')
        waiting = self.run_wait()
        time.sleep(0.4)
        self.write_state(mode='anthropic')
        self.assertEqual(self.finish(waiting),
                         'FALLBACK_END 7 runs=20261201-000001-aaaaaa:done,20261201-000002-bbbbbb:pending '
                         'held=local_a,local_b')

    def run_wait(self):
        return subprocess.Popen([sys.executable, ENTRY, 'wait', '--dir', self.repo_path, '--interval', '0.05',
                                 '--timeout', '1', '--all-idle-after', '0'], stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, env=self.env, cwd=self.tmp)


if __name__ == '__main__':
    unittest.main()
