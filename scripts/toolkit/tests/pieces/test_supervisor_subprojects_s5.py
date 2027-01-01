"""Backlog partition and the repository integration lock of `supervisor-lock` (change supervisor-subprojects, section 5).

The synthetic repository is `demo-repo` with the subprojects `app-web` (path `app`) and `marketing` (path `marketing`);
every path is inside a temporary HOME, so no real state is read or written.
"""
import json
import os
import subprocess
import sys
import time
import unittest

from scripts.toolkit.tests.pieces import test_supervisor_lock as base
from scripts.toolkit.tests.pieces.test_supervisor_lock import ENTRY, LOADER


class BacklogBase(base.SubprojectAcquireBase):
    """`demo-repo` with globs for the central OpenSpec tree and the three supervisors' scopes."""

    def setUp(self):
        super().setUp()
        self.configure({'demo-repo': {
            'app-web': self.declaration(['app'], changes=['app-web-*']),
            'marketing': self.declaration(['marketing'], changes=['marketing-*']),
        }})

    def change(self, slug, tree='', tasks=('1.1 first task',), done=()):
        """Write `<tree>/openspec/changes/<slug>/tasks.md` with open and done tasks."""
        folder = os.path.join(self.repo_path, tree, 'openspec', 'changes', slug)
        os.makedirs(folder, exist_ok=True)
        lines = [f'- [ ] {t}' for t in tasks] + [f'- [x] {t}' for t in done]
        with open(os.path.join(folder, 'tasks.md'), 'w') as fh:
            fh.write('\n'.join(lines) + '\n')

    def backlog(self, scope=None, *extra, expect=(0, 7)):
        args = ['backlog', '--dir', self.repo_path, '--json']
        if scope is not None:
            args += ['--subproject', scope]
        r = self.run_cli(*args, *extra)
        self.assertIn(r.returncode, expect, r.stderr)
        return json.loads(r.stdout) if r.stdout.strip() else None

    def ids(self, scope=None, kind='work'):
        return sorted(i['id'] for i in self.backlog(scope)[kind])

    def park_file(self, scope):
        key = self.base['key'] + ('' if scope == 'main' else '--' + scope)
        return os.path.join(self.home, '.claude', 'supervisor', 'backlog', key + '.json')

    def parks(self, scope):
        try:
            with open(self.park_file(scope)) as fh:
                return json.load(fh)
        except FileNotFoundError:
            return None

    def park(self, scope, change, session=None):
        return self.run_cli('backlog', '--dir', self.repo_path, '--subproject', scope, '--session',
                            session or 'local_' + scope, '--park', change, '--as', 'tercero',
                            '--why', 'depende de un tercero que todavía no ha respondido')


class SubprojectBacklogTest(BacklogBase):
    def owner(self, declaration, folder, slug):
        r = self.module_run(f'''
import json
lock = load('supervisor_lock')
sub = lock._module('subprojects')
print(json.dumps(sub.change_owner({declaration!r}, {folder!r}, {slug!r})))
''')
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_a_containing_path_wins_over_a_slug_glob(self):
        declaration = {'app-web': {'paths': ['app'], 'changes': []},
                       'marketing': {'paths': ['marketing'], 'changes': ['app-web-*']}}
        self.assertEqual(self.owner(declaration, 'app/web/openspec/changes/app-web-ui', 'app-web-ui'), 'app-web')
        self.assertEqual(self.owner(declaration, 'openspec/changes/app-web-ui', 'app-web-ui'), 'marketing')

    def test_the_first_matching_glob_wins_and_unmatched_changes_are_main(self):
        declaration = {'app-web': {'paths': ['app'], 'changes': ['app-*', 'shared-*']},
                       'marketing': {'paths': ['marketing'], 'changes': ['app-web-*', 'shared-*']}}
        self.assertEqual(self.owner(declaration, 'openspec/changes/app-web-ui', 'app-web-ui'), 'app-web')
        self.assertEqual(self.owner(declaration, 'openspec/changes/shared-x', 'shared-x'), 'app-web')
        self.assertIsNone(self.owner(declaration, 'openspec/changes/shared-foundations', 'other'))
        self.assertIsNone(self.owner(declaration, '/abs/openspec/changes/x', 'x'))   # never from a path outside

    def test_central_changes_are_partitioned_by_globs_and_unmatched_belong_to_main(self):
        for slug in ('app-web-ui', 'marketing-launch', 'shared-foundations'):
            self.change(slug)
        self.assertEqual(self.ids('app-web'), ['app-web-ui'])
        self.assertEqual(self.ids('marketing'), ['marketing-launch'])
        self.assertEqual(self.ids('main'), ['app-web-ui', 'marketing-launch', 'shared-foundations'])

    def test_nested_openspec_trees_of_declared_paths_are_discovered_with_their_source_directory(self):
        self.change('app-web-ui')
        self.change('web-shell', tree='app')
        self.change('landing', tree='marketing')
        web = {i['id']: i for i in self.backlog('app-web')['work']}
        self.assertEqual(sorted(web), ['app-web-ui', 'app:web-shell'])
        self.assertEqual(web['app:web-shell']['dir'], 'app/openspec/changes/web-shell')
        self.assertEqual(web['app-web-ui']['dir'], 'openspec/changes/app-web-ui')
        self.assertEqual(self.ids('marketing'), ['marketing:landing'])
        self.assertEqual(self.ids('main'), ['app-web-ui', 'app:web-shell', 'marketing:landing'])

    def test_a_nested_change_belongs_to_its_path_even_when_a_sibling_glob_matches_its_slug(self):
        self.change('marketing-launch', tree='app')
        self.assertEqual(self.ids('app-web'), ['app:marketing-launch'])
        self.assertEqual(self.ids('marketing'), [])

    def test_done_changes_and_the_archive_do_not_count(self):
        self.change('app-web-done', tasks=(), done=('1.1 finished',))
        self.change('archive', tasks=('1.1 not a change',))
        self.assertEqual(self.ids('app-web'), [])

    def test_without_declarations_the_listing_is_the_legacy_one(self):
        self.configure({})
        self.change('app-web-ui')
        self.change('web-shell', tree='app')
        work = self.backlog()['work']
        self.assertEqual([i['id'] for i in work], ['app-web-ui'])
        self.assertEqual(sorted(work[0]), ['digest', 'first', 'id', 'open'])
        self.assertEqual(self.run_cli('backlog', '--dir', self.repo_path).stdout.splitlines()[-1],
                         'BACKLOG work=1 parked=0')


class SubprojectBacklogCliTest(BacklogBase):
    def setUp(self):
        super().setUp()
        self.acquire_all()
        self.change('app-web-ui')
        self.change('marketing-launch')
        self.change('shared-foundations')

    def test_two_disjoint_backlogs_and_the_exit_code_of_each(self):
        self.assertEqual(self.ids('app-web'), ['app-web-ui'])
        self.assertEqual(self.ids('marketing'), ['marketing-launch'])
        self.assertEqual(self.ids('main'), ['app-web-ui', 'marketing-launch', 'shared-foundations'])
        for scope, work in (('app-web', 1), ('marketing', 1), ('main', 3)):
            text = self.run_cli('backlog', '--dir', self.repo_path, '--subproject', scope)
            self.assertEqual(text.returncode, 7, text.stderr)
            self.assertEqual(text.stdout.splitlines()[-1], f'BACKLOG work={work} parked=0')

    def test_a_scope_with_no_work_exits_zero(self):
        os.remove(os.path.join(self.repo_path, 'openspec/changes/marketing-launch/tasks.md'))
        r = self.run_cli('backlog', '--dir', self.repo_path, '--subproject', 'marketing')
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_parks_are_stored_under_the_scoped_key_and_independent(self):
        r = self.park('app-web', 'app-web-ui')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(list(self.parks('app-web')), ['app-web-ui'])
        self.assertIsNone(self.parks('marketing'))
        self.assertIsNone(self.parks('main'))
        self.assertEqual(self.ids('app-web'), [])
        self.assertEqual(self.ids('app-web', 'parked'), ['app-web-ui'])
        self.assertEqual(self.ids('marketing'), ['marketing-launch'])
        self.assertEqual(self.ids('marketing', 'parked'), [])
        self.assertEqual(self.run_cli('backlog', '--dir', self.repo_path, '--subproject', 'app-web').returncode, 0)

    def test_the_session_selects_its_own_scope_without_naming_it(self):
        r = self.run_cli('backlog', '--dir', self.repo_path, '--session', 'local_marketing', '--park',
                         'marketing-launch', '--as', 'tercero', '--why', 'depende de un tercero que no responde aún')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(list(self.parks('marketing')), ['marketing-launch'])

    def test_a_park_of_another_scope_is_refused_and_writes_nothing(self):
        r = self.park('app-web', 'marketing-launch')
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn('NOT FOUND marketing-launch', r.stderr)
        self.assertIn('app-web', r.stderr)
        self.assertIsNone(self.parks('app-web'))
        self.assertIsNone(self.parks('marketing'))
        r = self.park('app-web', 'shared-foundations')
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIsNone(self.parks('main'))
        unpark = self.run_cli('backlog', '--dir', self.repo_path, '--subproject', 'marketing', '--session',
                              'local_app-web', '--unpark', 'marketing-launch')
        self.assertEqual(unpark.returncode, 5, unpark.stderr)   # a session owns only its own lock

    def test_a_scope_is_refused_guard_whatever_its_backlog_says(self):
        """A scope never goes on guard (H10), whatever its backlog says: it hands over, and no work of another scope is named."""
        for park in (False, True):
            if park:
                self.assertEqual(self.park('app-web', 'app-web-ui').returncode, 0)
            r = self.run_cli('beat', '--dir', self.repo_path, '--session', 'local_app-web', '--phase', 'guardia')
            self.assertEqual(r.returncode, 7, r.stderr)
            self.assertIn('--handover', r.stderr)
            self.assertNotIn('marketing-launch', r.stderr)
            self.assertNotIn('shared-foundations', r.stderr)
        other = self.run_cli('beat', '--dir', self.repo_path, '--session', 'local_marketing', '--phase', 'guardia')
        self.assertEqual(other.returncode, 7, other.stderr)
        self.assertIn('--handover', other.stderr)
        self.assertNotIn('app-web-ui', other.stderr)
        self.assertNotIn('shared-foundations', other.stderr)

    def test_the_idle_block_and_the_guard_block_read_the_scoped_backlog(self):
        body = f'''
import json
lock = load('supervisor_lock')
bl = lock._module('backlog')
rows = json.load(open({os.path.join(self.home, '.claude', 'supervisor', 'locks', self.base['key'] + '--app-web.json')!r}))
view = bl.owner_scope(rows)
work, parked = bl.backlog_state(rows['key'], rows['checkout'], project=view)
print(json.dumps([[w['id'] for w in work], view['subproject']]))
'''
        r = self.module_run(body)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), [['app-web-ui'], 'app-web'])

    def test_usage_findings_belong_to_main_or_an_unscoped_view_only(self):
        script = os.path.join(self.home, '.claude', 'scripts', 'usage-watch')
        os.makedirs(os.path.dirname(script))
        with open(script, 'w') as fh:
            fh.write('import json\nprint(json.dumps([{"id": "u1", "rule": "r", "proposal": {"text": "do it"}}]))\n')
        for scope, expected in (('app-web', ['app-web-ui']), ('marketing', ['marketing-launch']),
                                ('main', ['app-web-ui', 'marketing-launch', 'shared-foundations', 'u1'])):
            self.assertEqual(self.ids(scope), expected, scope)


class IntegrationBase(BacklogBase):
    def setUp(self):
        super().setUp()
        self.acquire_all()
        self.app_dir = os.path.join(self.repo_path, 'app')
        self.mkt_dir = os.path.join(self.repo_path, 'marketing')
        os.makedirs(self.app_dir, exist_ok=True)
        os.makedirs(self.mkt_dir, exist_ok=True)
        self.marks = os.path.join(self.tmp, 'marks.log')

    def writer(self, name, hold=0.0, code=0):
        """A command that appends `start` and `end` lines with timestamps, sleeping `hold` seconds in between."""
        script = (f'import sys, time\n'
                  f'def mark(w):\n'
                  f'    open({self.marks!r}, "a").write("%s %s %.6f\\n" % ({name!r}, w, time.time()))\n'
                  f'mark("start"); time.sleep({hold}); mark("end"); sys.exit({code})\n')
        return [sys.executable, '-c', script]

    def integrate(self, scope, command, directory=None, session=None, timeout=60, **kw):
        directory = directory or {'app-web': self.app_dir, 'marketing': self.mkt_dir, 'main': self.repo_path}[scope]
        return self.popen(['integrate', '--dir', directory, '--session', session or 'local_' + scope,
                           '--subproject', scope, '--timeout', str(timeout), '--', *command], **kw)

    def popen(self, args, **kw):
        return subprocess.Popen([sys.executable, ENTRY, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, env=self.env, cwd=self.tmp, **kw)

    def finish(self, proc, timeout=60):
        out, err = proc.communicate(timeout=timeout)
        return proc.returncode, out, err

    def intervals(self):
        spans = {}
        with open(self.marks) as fh:
            for line in fh:
                name, what, stamp = line.split()
                spans.setdefault(name, {})[what] = float(stamp)
        return spans

    def wait_for_mark(self, text, seconds=20):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if os.path.exists(self.marks):
                with open(self.marks) as fh:
                    if text in fh.read():
                        return
            time.sleep(0.02)
        self.fail(f'{text!r} never appeared in the marks')

    def lock_texts(self):
        folder = os.path.join(self.home, '.claude', 'supervisor', 'locks')
        texts = {}
        for name in sorted(os.listdir(folder)):
            with open(os.path.join(folder, name)) as fh:
                texts[name] = fh.read()
        return texts


class SubprojectIntegrationTest(IntegrationBase):
    def test_two_supervisors_integrate_one_after_the_other(self):
        first = self.integrate('app-web', self.writer('app-web', hold=1.0))
        self.wait_for_mark('app-web start')
        second = self.integrate('marketing', self.writer('marketing', hold=0.3))
        codes = [self.finish(first), self.finish(second)]
        self.assertEqual([c[0] for c in codes], [0, 0], codes)
        spans = self.intervals()
        self.assertGreaterEqual(spans['marketing']['start'], spans['app-web']['end'])
        self.assertIn('INTEGRATE WAIT', codes[1][2])

    def test_three_scopes_of_one_repository_share_one_mutex(self):
        procs = [self.integrate(scope, self.writer(scope, hold=0.4)) for scope in ('app-web', 'marketing', 'main')]
        self.assertEqual([self.finish(p)[0] for p in procs], [0, 0, 0])
        spans = sorted(self.intervals().values(), key=lambda s: s['start'])
        for earlier, later in zip(spans, spans[1:]):
            self.assertGreaterEqual(later['start'], earlier['end'])

    def lock_path(self, repo, scope=None):
        r = self.module_run(f'''
import json
lock = load('supervisor_lock')
projects, integration = lock._module('projects'), lock._module('integration')
print(json.dumps(integration.integration_lock_path(projects.resolve_supervision({repo!r}, {scope!r}))))
''')
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_different_repositories_use_different_mutexes_named_by_the_base_key(self):
        other = self.repo('other-repo')
        mine = self.lock_path(self.repo_path, 'app-web')
        theirs = self.lock_path(other)
        self.assertNotEqual(mine, theirs)
        self.assertEqual(os.path.basename(mine), self.base['key'] + '.lock')
        self.assertNotIn('--app-web', mine)
        self.assertEqual(os.path.dirname(mine), os.path.dirname(theirs))

    def test_an_unrelated_repository_does_not_wait_for_the_mutex(self):
        other = self.repo('other-repo')
        r = self.run_cli('acquire', '--dir', other, '--session', 'local_other')
        self.assertEqual(r.returncode, 0, r.stderr)
        slow = self.integrate('app-web', self.writer('app-web', hold=6.0))
        self.wait_for_mark('app-web start')
        quick = self.popen(['integrate', '--dir', other, '--session', 'local_other', '--timeout', '30', '--',
                            *self.writer('other')])
        self.assertEqual(self.finish(quick)[0], 0)
        self.assertEqual(self.finish(slow)[0], 0)
        spans = self.intervals()
        # the other repository's command ran and finished while app-web still held its own repository's mutex
        self.assertLess(spans['other']['end'], spans['app-web']['end'])

    def test_the_child_failure_is_returned_and_releases_the_mutex(self):
        failing = self.integrate('app-web', self.writer('app-web', code=23))
        self.assertEqual(self.finish(failing)[0], 23)
        ok = self.integrate('marketing', self.writer('marketing'), timeout=30)
        self.assertEqual(self.finish(ok)[0], 0)
        self.assertEqual(sorted(self.intervals()), ['app-web', 'marketing'])

    def test_a_failure_while_a_sibling_waits_still_lets_the_sibling_run(self):
        failing = self.integrate('app-web', self.writer('app-web', hold=0.8, code=23))
        self.wait_for_mark('app-web start')
        ok = self.integrate('marketing', self.writer('marketing'))
        self.assertEqual(self.finish(failing)[0], 23)
        self.assertEqual(self.finish(ok)[0], 0)
        spans = self.intervals()
        self.assertGreaterEqual(spans['marketing']['start'], spans['app-web']['end'])

    def test_a_killed_child_reports_its_signal_and_releases_the_mutex(self):
        command = [sys.executable, '-c', 'import os, signal; os.kill(os.getpid(), signal.SIGTERM)']
        self.assertEqual(self.finish(self.integrate('app-web', command))[0], 128 + 15)
        self.assertEqual(self.finish(self.integrate('marketing', self.writer('marketing'), timeout=30))[0], 0)

    def test_a_command_that_cannot_start_returns_127_and_releases_the_mutex(self):
        code, _, err = self.finish(self.integrate('app-web', ['/nonexistent/binary']))
        self.assertEqual(code, 127)
        self.assertIn('COULD NOT START', err)
        self.assertEqual(self.finish(self.integrate('marketing', self.writer('marketing'), timeout=30))[0], 0)

    def test_the_wait_times_out_without_starting_the_command(self):
        holder = self.integrate('app-web', self.writer('app-web', hold=2.0))
        self.wait_for_mark('app-web start')
        code, _, err = self.finish(self.integrate('marketing', self.writer('marketing'), timeout=0.5))
        self.assertEqual(code, 10)
        self.assertIn('INTEGRATE TIMEOUT', err)
        self.finish(holder)
        self.assertNotIn('marketing', self.intervals())

    def test_the_command_runs_from_the_invocation_worktree_and_streams_its_output(self):
        code, out, _ = self.finish(self.integrate('app-web', [sys.executable, '-c',
                                                            'import os; print(os.getcwd())']))
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), self.app_dir)

    def test_a_missing_command_or_a_stranger_is_refused_before_anything_runs(self):
        code, _, err = self.finish(self.integrate('app-web', []))
        self.assertEqual(code, 2)
        self.assertIn('USAGE', err)
        code, _, err = self.finish(self.integrate('app-web', self.writer('x'), session='local_marketing'))
        self.assertEqual(code, 5)
        self.assertIn('NOT OWNER', err)
        self.assertFalse(os.path.exists(self.marks))

    def test_cross_scope_worktree_is_refused_before_exec(self):
        before = self.lock_texts()
        code, _, err = self.finish(self.integrate('app-web', self.writer('app-web'), directory=self.mkt_dir))
        self.assertEqual(code, 2)
        self.assertIn('WRONG SCOPE', err)
        self.assertIn('marketing', err)
        self.assertFalse(os.path.exists(self.marks))
        self.assertEqual(self.lock_texts(), before)
        # the session alone (no --subproject) is refused for the same reason: it is the owner of app-web
        proc = self.popen(['integrate', '--dir', self.mkt_dir, '--session', 'local_app-web', '--',
                           *self.writer('app-web')])
        code, _, err = self.finish(proc)
        self.assertEqual(code, 2)
        self.assertIn('WRONG SCOPE', err)
        self.assertFalse(os.path.exists(self.marks))
        self.assertEqual(self.lock_texts(), before)

    def test_a_directory_outside_the_repository_is_refused(self):
        code, _, err = self.finish(self.integrate('app-web', self.writer('app-web'), directory=self.tmp))
        self.assertIn(code, (2, 5))
        self.assertFalse(os.path.exists(self.marks))

    def test_the_wrapper_does_not_change_any_lock(self):
        before = self.lock_texts()
        self.assertEqual(self.finish(self.integrate('app-web', self.writer('app-web')))[0], 0)
        self.assertEqual(self.lock_texts(), before)

    def test_an_unknown_subproject_exits_two(self):
        proc = self.popen(['integrate', '--dir', self.repo_path, '--session', 'local_x', '--subproject', 'nope', '--',
                           *self.writer('x')])
        code, _, err = self.finish(proc)
        self.assertEqual(code, 2)
        self.assertIn('UNKNOWN SUBPROJECT nope', err)

    def test_without_declared_subprojects_the_wrapper_still_serializes_by_repository(self):
        self.configure({})
        legacy = self.repo('legacy-repo')
        self.assertEqual(self.run_cli('acquire', '--dir', legacy, '--session', 'local_legacy').returncode, 0)
        out = self.popen(['integrate', '--dir', legacy, '--session', 'local_legacy', '--', *self.writer('legacy')])
        self.assertEqual(self.finish(out)[0], 0)
        self.assertEqual(os.listdir(os.path.join(self.home, '.claude', 'supervisor', 'integration')),
                         [self.base_project(legacy)['key'] + '.lock'])

    def test_mutex_does_not_grant_authorization(self):
        """The wrapper runs exactly the command it is given, with the caller's environment and nothing added, and it
        never parses or rewrites it: an authorization hook still sees the whole command text and decides."""
        probe = [sys.executable, '-c',
                 'import json, os, sys; print(json.dumps([sys.argv[1:], dict(os.environ)]))', '--flag', 'a b']
        code, out, _ = self.finish(self.integrate('app-web', probe))
        self.assertEqual(code, 0)
        argv, env = json.loads(out)
        self.assertEqual(argv, ['--flag', 'a b'])
        self.assertEqual(env, self.env)
        hook = str(base.REPO_ROOT / 'global/hooks/commit-authorship-gate')
        for command in ('git commit --no-verify -m x', 'git commit --author "X <x@example.org>" -m x'):
            payload = {'hook_event_name': 'PreToolUse', 'tool_name': 'Bash',
                       'tool_input': {'command': f'~/.claude/scripts/supervisor-lock integrate --session s -- {command}'}}
            r = subprocess.run([sys.executable, hook], input=json.dumps(payload), capture_output=True, text=True,
                               env=self.env, timeout=30)
            self.assertIn('deny', r.stdout, (command, r.stdout, r.stderr))

    def test_help_documents_the_lock_and_the_scope_requirement(self):
        r = self.run_cli('integrate', '--help')
        self.assertEqual(r.returncode, 0, r.stderr)
        for word in ('--subproject', '--dir', 'integration lock', 'authorizes nothing'):
            self.assertIn(word, ' '.join(r.stdout.split()))


if __name__ == '__main__':
    unittest.main()
