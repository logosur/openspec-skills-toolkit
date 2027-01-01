"""Fixes of the second audit of the supervision module (2026-12): speed of the role lookup, reload detection,
NOWAKE, gates that never crash, subproject scope errors, the per-repository work mode and the propagation of rule
changes to sessions without a supervisor.

Every run uses a throwaway HOME (see test_supervisor_lock.Base)."""
import json
import os
import resource
import subprocess
import sys
import time
import unittest
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces import test_supervisor_lock as sl

LIB = str(REPO_ROOT / 'global/scripts/lib')
STOP_GATE = str(REPO_ROOT / 'global/hooks/supervisor-stop-gate')
FILLER = 'x' * 6000


class AppIndexBase(sl.TitlesBase):
    """A supervised project and a large pile of app records, none of which names the session under test."""

    def setUp(self):
        super().setUp()
        self.cli = self.mkdir('cli-sessions')
        self.env.update(SUPERVISOR_SESSIONS_DIR=self.cli, ASK_GATE_DIR=self.mkdir('ask-gate'),
                        ASK_GATE_XPROJECT_LOG=os.path.join(self.tmp, 'no-xproject.log'))
        self.take_lock()

    def pile(self, count, newest_title=None, newest_cli='cli-target'):
        """`count` old app records plus (optionally) one fresh record for CLI session `newest_cli`."""
        folder = self.mkdir(os.path.join('app', 'acct', 'org'))
        old = time.time() - 86400
        for n in range(count):
            path = os.path.join(folder, f'local_{n:06d}.json')
            with open(path, 'w') as fh:
                json.dump({'sessionId': f'local_{n:06d}', 'cliSessionId': f'cli-old-{n}', 'title': f'old {n}',
                           'cwd': self.repo_dir, 'isArchived': False, 'filler': FILLER}, fh)
            os.utime(path, (old, old))
        if newest_title:
            self.record('local_target', newest_title, cliSessionId=newest_cli, isArchived=False)

    def ask(self, session):
        payload = {'hook_event_name': 'PreToolUse', 'tool_name': 'AskUserQuestion', 'session_id': session,
                   'cwd': self.repo_dir, 'tool_input': {
                       'questions': [{'question': '¿Qué opción prefieres?', 'options': []}],
                       'metadata': {'source': 'ask-queue:' + self.admitted_question('¿Qué opción prefieres?')}}}
        # CPU seconds of the hook process (user + system), not wall time: the suite also runs on a busy machine
        before = resource.getrusage(resource.RUSAGE_CHILDREN)
        r = self.run_cli('hook', stdin=json.dumps(payload))
        after = resource.getrusage(resource.RUSAGE_CHILDREN)
        elapsed = (after.ru_utime - before.ru_utime) + (after.ru_stime - before.ru_stime)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn('Traceback', r.stderr)
        return r.stdout.strip(), elapsed


class RoleLookupSpeedTest(AppIndexBase):
    def test_six_thousand_records_do_not_slow_a_session_without_a_cli_name(self):
        self.pile(6000, 'Sesión de preguntas de demo')
        out, elapsed = self.ask('cli-target')
        self.assertEqual(out, '', 'the questions session was not recognised through the index')
        self.assertLess(elapsed, 1.0, f'the hook used {elapsed:.2f} CPU s')
        # a second call reads no record file: the index answers
        out, elapsed = self.ask('cli-target')
        self.assertEqual(out, '')
        self.assertLess(elapsed, 1.0)

    def test_a_session_nobody_recorded_is_judged_supervised_within_the_second(self):
        self.pile(6000, 'Sesión de preguntas de demo')
        out, elapsed = self.ask('cli-unknown')
        self.assertEqual(json.loads(out)['hookSpecificOutput']['permissionDecision'], 'deny')
        self.assertLess(elapsed, 1.0, f'the hook used {elapsed:.2f} CPU s')

    def test_the_index_follows_a_changed_record(self):
        self.pile(50, 'Sesión de preguntas de demo')
        self.assertEqual(self.ask('cli-target')[0], '')
        path = self.record('local_target', 'Otra cosa', cliSessionId='cli-target', isArchived=False)
        later = time.time() + 5
        os.utime(path, (later, later))
        out, _ = self.ask('cli-target')
        self.assertEqual(json.loads(out)['hookSpecificOutput']['permissionDecision'], 'deny')

    def test_the_role_is_computed_once_per_hook_run(self):
        out = self.python(sl.LOADER + '''
lock = load('supervisor_lock')
roles = lock._module('session_roles')
calls = []
real = roles._session_role
roles._session_role = lambda s, c: (calls.append(s), real(s, c))[1]
roles.MEMO = {}
for _ in range(3):
    roles.session_role('cli-x', '/nowhere')
roles.MEMO = None
for _ in range(2):
    roles.session_role('cli-x', '/nowhere')
print(len(calls))
''')
        self.assertEqual(out.strip(), '3')   # 1 inside the memo, 2 outside it

    def test_a_dead_hook_leaves_a_timeout_line(self):
        fake_home = self.mkdir('gate-home')
        scripts = self.mkdir('gate-home/.claude/scripts')
        with open(os.path.join(scripts, 'supervisor-lock'), 'w') as fh:
            fh.write('import time\ntime.sleep(30)\n')
        env = dict(self.env, HOME=fake_home, SUPERVISOR_STOP_GATE_TIMEOUT='1')
        env.pop('SUPERVISOR_LOCK_HOME', None)
        started = time.monotonic()
        r = subprocess.run([STOP_GATE], input='{"hook_event_name": "Stop", "session_id": "s"}', capture_output=True,
                           text=True, env=env, timeout=20)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout, '')
        self.assertLess(time.monotonic() - started, 10)
        with open(os.path.join(fake_home, '.claude', 'supervisor', 'hook.log')) as fh:
            lines = fh.read().splitlines()
        self.assertEqual(len(lines), 1, lines)
        self.assertRegex(lines[0], r'hook-timeout supervisor-lock hook 1$')

    def test_a_hook_that_finishes_leaves_no_timeout_line_and_keeps_its_output(self):
        fake_home = self.mkdir('gate-home')
        scripts = self.mkdir('gate-home/.claude/scripts')
        with open(os.path.join(scripts, 'supervisor-lock'), 'w') as fh:
            fh.write('print("{\\"decision\\": \\"block\\"}", end="")\n')
        env = dict(self.env, HOME=fake_home)
        r = subprocess.run([STOP_GATE], input='{}', capture_output=True, text=True, env=env, timeout=20)
        self.assertEqual(r.stdout, '{"decision": "block"}')
        self.assertFalse(os.path.exists(os.path.join(fake_home, '.claude', 'supervisor', 'hook.log')))


AUDIT = '''import os, sys
_log = open(os.environ['AUDIT_LOG'], 'a')
sys.addaudithook(lambda event, args: event in ('open', 'os.scandir') and args and isinstance(args[0], str)
                 and print(event, args[0], file=_log, flush=True))
'''


class HookRecordReadsTest(AppIndexBase):
    """What one hook run reads of the app records: the number that made it outlast its timeout."""

    def setUp(self):
        super().setUp()
        self.pile(200)
        self.folder = os.path.join(self.app, 'acct', 'org')
        for n in range(190):
            path = os.path.join(self.folder, f'local_{n:06d}.json')
            with open(path) as fh:
                rec = json.load(fh)
            with open(path, 'w') as fh:   # `isArchived` among the first keys, as the app writes it
                json.dump({'isArchived': True, **{k: v for k, v in rec.items() if k != 'isArchived'}}, fh)
        self.record('local_sup', 'Supervisora de demo', cliSessionId='cli-sup', isArchived=False)
        self.ask('cli-nobody')   # a miss reads every record into the index

    def stop(self, session='cli-sup'):
        site = self.mkdir('audit-site')
        with open(os.path.join(site, 'sitecustomize.py'), 'w') as fh:
            fh.write(AUDIT)
        log = os.path.join(self.tmp, 'audit.log')
        if os.path.exists(log):
            os.remove(log)
        payload = {'hook_event_name': 'Stop', 'session_id': session, 'cwd': self.repo_dir, 'background_tasks': [
            {'status': 'running', 'command': 'supervisor-lock wait --owner local_sup'}]}
        r = self.run_cli('hook', stdin=json.dumps(payload), env={'PYTHONPATH': site, 'AUDIT_LOG': log})
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(log) as fh:
            events = [line.rstrip('\n').split(' ', 1) for line in fh]
        listed = sum(1 for event, path in events if event == 'os.scandir' and path == self.folder)
        opened = [os.path.basename(path) for event, path in events
                  if event == 'open' and os.path.dirname(path) == self.folder]
        return r.stdout, listed, opened

    def archived_among(self, opened):
        return sorted({name for name in opened if name.startswith('local_000') and int(name[6:12]) < 190})

    def test_a_stop_lists_the_record_folder_once_and_opens_no_archived_record(self):
        for session in ('cli-sup', 'cli-a-session-nobody-recorded'):
            _, listed, opened = self.stop(session)
            self.assertLessEqual(listed, 1, f'{session}: the record folder was listed {listed} times')
            self.assertEqual(self.archived_among(opened), [], session)

    def test_the_decision_is_the_one_taken_without_an_index(self):
        with_index = self.stop()[0]
        os.remove(os.path.join(self.home, '.claude', 'supervisor', 'app-index.json'))
        self.assertEqual(self.stop()[0], with_index)

    def test_a_record_that_is_open_again_is_read_again(self):
        self.record('local_000003', 'vuelta', cliSessionId='cli-old-3', isArchived=False)
        _, _, opened = self.stop()
        self.assertEqual(self.archived_among(opened), ['local_000003.json'])


class ReloadDigestTest(sl.TitlesBase):
    """SKILL_CHANGED follows the CONTENT of everything a reload covers, not only the mtime of the skill files."""

    def setUp(self):
        super().setUp()
        self.skill_dir = self.mkdir('skills/supervisa-sesiones')
        self.skill = os.path.join(self.skill_dir, 'SKILL.md')
        self.rules = self.mkdir('rules')
        self.rule = os.path.join(self.rules, 'regla.md')
        for path in (self.skill, self.rule):
            with open(path, 'w') as fh:
                fh.write('v1\n')
            os.utime(path, (1_000_000_000, 1_000_000_000))
        self.env.update(SUPERVISOR_SKILL_FILE=self.skill, SUPERVISOR_RELOAD_GLOBS=os.path.join(self.rules, '*.md'),
                        SUPERVISOR_SESSIONS_DIR=self.mkdir('cli-sessions'))
        self.take_lock()
        self.seen()

    def seen(self):
        r = self.run_cli('beat', '--dir', self.repo_dir, '--session', 'local_sup', '--skill-seen')
        self.assertEqual(r.returncode, 0, r.stderr)

    def wait(self):
        r = self.run_cli('wait', '--dir', self.repo_dir, '--owner', 'local_sup', '--timeout', '1', '--interval', '0.2')
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def write(self, path, text, keep_mtime=True):
        with open(path, 'w') as fh:
            fh.write(text)
        if keep_mtime:
            os.utime(path, (1_000_000_000, 1_000_000_000))

    def lock(self):
        return json.loads(self.run_cli('status', '--dir', self.repo_dir, '--json').stdout)

    def test_the_lock_records_the_digest_next_to_the_mtime(self):
        owner = self.lock()
        self.assertRegex(owner['skill_seen_hash'], r'^[0-9a-f]{64}$')
        self.assertEqual(owner['skill_seen'], 1_000_000_000)
        self.assertTrue(self.wait().startswith('TIMEOUT'))

    def test_a_rule_that_changes_with_its_old_mtime_is_a_change(self):
        self.write(self.rule, 'v2 with another text\n')   # cp -p / a restore: the mtime does not move
        self.assertTrue(self.wait().startswith('SKILL_CHANGED'), 'a content change under an old mtime was missed')
        self.seen()
        self.assertTrue(self.wait().startswith('TIMEOUT'))

    def test_a_skill_rollback_with_an_old_mtime_is_a_change(self):
        self.write(self.skill, 'an older version\n')
        self.assertTrue(self.wait().startswith('SKILL_CHANGED'))

    def test_a_rule_touched_without_a_content_change_is_not(self):
        later = time.time() + 100
        os.utime(self.rule, (later, later))   # a rule touched, its content the same
        self.assertTrue(self.wait().startswith('TIMEOUT'))

    def test_a_change_of_the_supervision_config_is_a_change(self):
        self.write(os.path.join(self.config, 'supervision.json'), json.dumps({'titles_sync': False}), keep_mtime=False)
        self.assertTrue(self.wait().startswith('SKILL_CHANGED'))

    def test_a_lock_from_before_the_digest_still_judges_by_mtime(self):
        path = os.path.join(self.home, '.claude', 'supervisor', 'locks')
        key = self.lock()['key']
        with open(os.path.join(path, key + '.json')) as fh:
            owner = json.load(fh)
        owner.pop('skill_seen_hash')
        with open(os.path.join(path, key + '.json'), 'w') as fh:
            json.dump(owner, fh)
        self.assertTrue(self.wait().startswith('TIMEOUT'))
        later = time.time() + 100
        os.utime(self.skill, (later, later))
        self.assertTrue(self.wait().startswith('SKILL_CHANGED'))

    def test_what_changes_during_the_load_proof_is_not_recorded_as_seen(self):
        """The digest is taken once, before the proof: a file changed while the proof runs stays unseen."""
        out = self.python(sl.LOADER + f'''
import sys
lock = load('supervisor_lock')
lint = lock._module('lint')
real = lint.skill_load_proof
def slow_proof(session):
    with open({self.rule!r}, 'w') as fh:
        fh.write('changed while the proof ran\\n')
    return real(session)
lint.skill_load_proof = slow_proof
sys.argv = ['supervisor-lock', 'beat', '--dir', {self.repo_dir!r}, '--session', 'local_sup', '--skill-seen']
try:
    lock.main()
except SystemExit as exc:
    print('exit', exc.code)
''', env={'SUPERVISOR_SKILL_FILE': self.skill, 'SUPERVISOR_RELOAD_GLOBS': os.path.join(self.rules, '*.md')})
        self.assertIn('exit 0', out)
        self.assertTrue(self.wait().startswith('SKILL_CHANGED'), 'a change made during the proof was recorded as seen')


class ScriptOnlyReloadSplitTest(sl.TitlesBase):
    """Live active supervisors only get SKILL_CHANGED on text they load; script-only changes only rearm a running watcher."""

    def setUp(self):
        super().setUp()
        self.claude = os.path.join(self.home, '.claude')
        self.skill_dir = self.mkdir(os.path.join('home', '.claude', 'skills', 'supervisa-sesiones'))
        self.ref_dir = self.mkdir(os.path.join('home', '.claude', 'skills', 'supervisa-sesiones', 'reference'))
        self.other_skill_dir = self.mkdir(os.path.join('home', '.claude', 'skills', 'otra-skill'))
        self.rules_dir = self.mkdir(os.path.join('home', '.claude', 'rules'))
        self.scripts_dir = self.mkdir(os.path.join('home', '.claude', 'scripts'))
        self.pkg_dir = self.mkdir(os.path.join('home', '.claude', 'scripts', 'lib', 'supervisor'))
        self.cli_dir = self.mkdir('cli-sessions')
        self.projects_dir = self.mkdir('projects')

        self.skill = os.path.join(self.skill_dir, 'SKILL.md')
        self.ref = os.path.join(self.ref_dir, 'vigilancia.md')
        self.other_skill = os.path.join(self.other_skill_dir, 'SKILL.md')
        self.rule = os.path.join(self.rules_dir, 'regla.md')
        self.entry_script = os.path.join(self.scripts_dir, 'supervisor-lock')
        self.watch_py = os.path.join(self.pkg_dir, 'watch.py')

        self.old = time.time() - 3600
        for path, text in ((self.skill, '# skill v1\n'), (self.ref, '# ref v1\n'),
                           (self.other_skill, '# other v1\n'), (self.rule, '# rule v1\n'),
                           (self.entry_script, '#!/usr/bin/env python3\n# v1\n'), (self.watch_py, '# watch v1\n')):
            with open(path, 'w') as fh:
                fh.write(text)
            os.utime(path, (self.old, self.old))

        self.env.update(SUPERVISOR_SESSIONS_DIR=self.cli_dir, SUPERVISOR_PROJECTS_DIR=self.projects_dir)
        with open(os.path.join(self.cli_dir, 'sup.json'), 'w') as fh:
            json.dump({'pid': os.getpid(), 'cwd': self.repo_dir, 'sessionId': 'cli-sup',
                       'hostSessionId': 'local_sup', 'name': 'sup', 'status': 'busy'}, fh)
        self.record('local_sup', 'Supervisora de demo', titleSource='tool', cliSessionId='cli-sup')
        self.write_transcript(load_ago=1800)
        self.take_lock()
        r = self.run_cli('beat', '--dir', self.repo_dir, '--session', 'local_sup', '--skill-seen')
        self.assertEqual(r.returncode, 0, r.stderr)

    def write_transcript(self, load_ago):
        from datetime import datetime, timezone
        slug = ''.join(c if c.isalnum() or c == '-' else '-' for c in self.repo_dir)
        folder = os.path.join(self.projects_dir, slug)
        os.makedirs(folder, exist_ok=True)
        stamp = lambda ago: datetime.fromtimestamp(time.time() - ago, tz=timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')
        recs = [
            {'type': 'assistant', 'timestamp': stamp(load_ago), 'message': {'role': 'assistant', 'content': [
                {'type': 'tool_use', 'name': 'Skill', 'id': 's1', 'input': {'skill': 'supervisa-sesiones'}}]}},
            {'type': 'user', 'timestamp': stamp(load_ago - 1), 'message': {'role': 'user', 'content': [
                {'type': 'tool_result', 'tool_use_id': 's1', 'content': 'Launching skill: supervisa-sesiones'}]}},
        ]
        with open(os.path.join(folder, 'cli-sup.jsonl'), 'w') as fh:
            for rec in recs:
                fh.write(json.dumps(rec) + '\n')

    def wait_once(self, *extra):
        r = self.run_cli('wait', '--dir', self.repo_dir, '--owner', 'local_sup', '--timeout', '1',
                         '--interval', '0.1', '--all-idle-after', '0', *extra)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def stop_hook(self):
        task = {'id': 'w1', 'type': 'shell', 'status': 'running', 'description': 'vigilante',
                'command': '~/.claude/scripts/supervisor-lock wait --owner local_sup --timeout 600'}
        payload = {'hook_event_name': 'Stop', 'session_id': 'cli-sup', 'cwd': self.repo_dir,
                   'stop_hook_active': False, 'background_tasks': [task]}
        r = self.run_cli('hook', stdin=json.dumps(payload), env={'SUPERVISOR_SELFTEST_NO_REPORT': '1',
                                                                 'SUPERVISOR_SELFTEST_NO_TITLES': '1'})
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def start_watcher(self, *extra, timeout='10'):
        ready = os.path.join(self.tmp, f'ready-{time.monotonic_ns()}')
        proc = subprocess.Popen(
            [sys.executable, sl.ENTRY, 'wait', '--dir', self.repo_dir, '--owner', 'local_sup',
             '--timeout', timeout, '--interval', '0.1', '--all-idle-after', '0', *extra],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            env=dict(self.env, SUPERVISOR_WAIT_READY=ready), cwd=self.tmp,
        )
        self.addCleanup(lambda: proc.poll() is None and (proc.kill(), proc.wait()))
        deadline = time.monotonic() + 15
        while not os.path.exists(ready) and proc.poll() is None and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertIsNone(proc.poll(), 'watcher exited before baseline was ready')
        return proc

    def test_a_change_waits_until_the_text_has_been_quiet(self):
        with open(os.path.join(self.config, 'supervision.json'), 'w') as fh:
            json.dump({'skill_quiet_min': 12}, fh)
        with open(self.rule, 'w') as fh:
            fh.write('# rule v2\n')
        self.assertTrue(self.wait_once().startswith('TIMEOUT'), 'a text still being edited asked for a reload')
        self.assertNotIn('en disco', self.stop_hook())
        quiet = time.time() - 13 * 60
        os.utime(self.rule, (quiet, quiet))
        self.assertTrue(self.wait_once().startswith('SKILL_CHANGED'))
        self.assertIn('en disco', self.stop_hook())

    def test_script_only_change_does_not_trigger_skill_changed_or_stop_reload_block(self):
        with open(self.watch_py, 'w') as fh:
            fh.write('# watch v2\n')
        with open(self.entry_script, 'w') as fh:
            fh.write('#!/usr/bin/env python3\n# v2\n')
        self.assertTrue(self.wait_once().startswith('TIMEOUT'))
        self.assertEqual(self.stop_hook(), '')

    def test_script_change_while_watcher_runs_emits_watcher_rearm_only(self):
        proc = self.start_watcher()
        with open(self.watch_py, 'w') as fh:
            fh.write('# watch v2\n')
        out, err = proc.communicate(timeout=15)
        self.assertEqual(proc.returncode, 0, err)
        line = out.strip()
        self.assertTrue(line.startswith('WATCHER_REARM '), line)
        self.assertNotIn('SKILL_CHANGED', line)
        self.assertIn('do not re-invoke supervisa-sesiones', line)
        self.assertIn('supervisor-lock wait --owner local_sup', line)
        # rearming immediately after starts on the new scripts and stays quiet (no loop)
        self.assertTrue(self.wait_once().startswith('TIMEOUT'))

    def test_guard_watcher_also_emits_watcher_rearm_with_guard_flag(self):
        proc = self.start_watcher('--guard')
        with open(self.entry_script, 'w') as fh:
            fh.write('#!/usr/bin/env python3\n# v2\n')
        out, err = proc.communicate(timeout=15)
        self.assertEqual(proc.returncode, 0, err)
        line = out.strip()
        self.assertTrue(line.startswith('WATCHER_REARM '), line)
        self.assertIn('--guard', line)

    def test_touching_a_script_without_content_change_does_not_rearm(self):
        proc = self.start_watcher(timeout='1')
        later = time.time() + 100
        os.utime(self.watch_py, (later, later))
        out, err = proc.communicate(timeout=15)
        self.assertEqual(proc.returncode, 0, err)
        self.assertTrue(out.strip().startswith('TIMEOUT '), out)

    def test_text_changes_still_trigger_skill_changed_and_stop_block_and_outrank_rearm(self):
        for label, path in (('skill', self.skill), ('reference', self.ref), ('rule', self.rule)):
            with self.subTest(changed=label):
                with open(path, 'a') as fh:
                    fh.write('# edited\n')
                self.assertTrue(self.wait_once().startswith('SKILL_CHANGED '), label)
                stop = json.loads(self.stop_hook())
                self.assertEqual(stop.get('decision'), 'block', label)
                self.assertIn('La skill supervisa-sesiones', stop.get('reason', ''))
                # reload clears it again
                self.write_transcript(load_ago=1)
                time.sleep(0.05)
                os.utime(path, (time.time() - 5, time.time() - 5))
                r = self.run_cli('beat', '--dir', self.repo_dir, '--session', 'local_sup', '--skill-seen')
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertTrue(self.wait_once().startswith('TIMEOUT'), label)
        # when both a script and a rule change during a wait, SKILL_CHANGED wins over WATCHER_REARM
        proc = self.start_watcher()
        with open(self.watch_py, 'a') as fh:
            fh.write('# both\n')
        with open(self.rule, 'a') as fh:
            fh.write('# both\n')
        out, err = proc.communicate(timeout=15)
        self.assertEqual(proc.returncode, 0, err)
        self.assertTrue(out.strip().startswith('SKILL_CHANGED '), out)

    def test_another_skill_changing_does_not_trigger_skill_changed_or_stop_block(self):
        with open(self.other_skill, 'w') as fh:
            fh.write('# another skill v2\n')
        self.assertTrue(self.wait_once().startswith('TIMEOUT'))
        self.assertEqual(self.stop_hook(), '')

    def test_beat_skill_seen_proof_ignores_script_changes_for_active_supervisor_but_enforces_text(self):
        # transcript has a Skill load 30 min ago; a script newer than that does not reject beat --skill-seen
        with open(self.watch_py, 'w') as fh:
            fh.write('# newer script\n')
        now = time.time()
        os.utime(self.watch_py, (now - 30, now - 30))
        r = self.run_cli('beat', '--dir', self.repo_dir, '--session', 'local_sup', '--skill-seen')
        self.assertEqual(r.returncode, 0, r.stderr)
        # a rule newer than the Skill load IS rejected until the skill is invoked again
        with open(self.rule, 'w') as fh:
            fh.write('# newer rule\n')
        os.utime(self.rule, (now - 10, now - 10))
        r = self.run_cli('beat', '--dir', self.repo_dir, '--session', 'local_sup', '--skill-seen')
        self.assertEqual(r.returncode, 8, r.stderr)
        self.assertIn('SKILL SEEN REFUSED', r.stderr)


class NoWakeTest(unittest.TestCase):
    """The NOWAKE rule: see also the self-test case that runs `wait` end to end."""

    def test_the_rule_names_only_the_session_nothing_will_wake(self):
        sys.path.insert(0, LIB)
        try:
            import importlib
            lock = sl.load_entry('supervisor_lock_nowake')
            watch = lock._module('watch')
        finally:
            sys.path.remove(LIB)
        row = lambda **kw: dict({'live': True, 'transcript': None, 'status': 'idle', 'idle_s': 3000, 'cli': 'c', 'cwd': '/x',
                                 'awaiting': False}, **kw)
        # without a readable transcript there is nothing to judge: no line
        self.assertIsNone(watch.nowake_line('local_a', row(), {}, time.time(), 1200))
        self.assertIsNone(watch.nowake_line('local_a', row(status='busy', transcript='/none'), {}, time.time(), 1200))
        self.assertIsNone(watch.nowake_line('local_a', row(idle_s=60, transcript='/none'), {}, time.time(), 1200))
        self.assertIsNone(watch.nowake_line('local_a', row(transcript='/none'), {('HANDOFF', 'local_a'): 'x'}, time.time(), 1200))


class GateNeverCrashesTest(unittest.TestCase):
    """cross-project-message-gate, ask-queue-prompt and supervisor-stop-gate never print a traceback."""

    def setUp(self):
        import shutil
        import tempfile
        self.tmp = tempfile.mkdtemp(prefix='gate-crash-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.state, self.registry = self.mkdir('state'), self.mkdir('registry')
        self.a, self.b = self.repo('project-a'), self.repo('project-b')

    def mkdir(self, name):
        path = os.path.join(self.tmp, name)
        os.makedirs(path)
        return path

    def repo(self, name):
        path = self.mkdir(name)
        subprocess.run(['git', 'init', '-q', path], check=True)
        return os.path.realpath(path)

    TARGET = 'eeeeeeee-3333-4333-8333-333333333333'
    SENDER = 'cccccccc-1111-4111-8111-111111111111'

    def send(self):
        from scripts.toolkit.tests.pieces import test_cross_project_message_gate as gate
        env = gate.gate_env(self.tmp, CROSS_PROJECT_GATE_STATE=self.state, CROSS_PROJECT_GATE_REGISTRY=self.registry,
                            CROSS_PROJECT_GATE_APP_SESSIONS=self.mkdir('app'))
        payload = {'tool_name': 'SendMessage', 'session_id': self.SENDER, 'cwd': self.a, 'permission_mode': 'default',
                   'tool_input': {'to': self.TARGET, 'message': 'hola'}}
        r = subprocess.run([sys.executable, gate.HOOK], input=json.dumps(payload), capture_output=True, text=True, env=env,
                           timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn('Traceback', r.stderr)
        log = os.path.join(self.state, 'decisions.log')
        text = ''
        if os.path.exists(log):
            with open(log) as fh:
                text = fh.read()
        return json.loads(r.stdout)['hookSpecificOutput'] if r.stdout.strip() else None, text

    def row(self, name, cwd):
        with open(os.path.join(self.registry, name + '.json'), 'w') as fh:
            json.dump({'pid': os.getpid(), 'sessionId': self.TARGET, 'cwd': cwd, 'name': name}, fh)

    def test_a_corrupt_registry_row_before_the_recipient_is_known_allows_and_logs(self):
        with open(os.path.join(self.registry, 'bad.json'), 'w') as fh:
            fh.write('[1, 2, 3]')   # valid json that is not a row
        out, log = self.send()
        self.assertIsNone(out)
        self.assertIn('gate-error', log)
        self.assertIn('gate-error\t' + self.TARGET, log)
        self.assertRegex(log, r'(TypeError|AttributeError)')

    def test_an_error_after_the_recipient_is_known_to_be_in_another_project_denies(self):
        self.row('target', self.b)
        with open(os.path.join(self.state, self.SENDER + '.json'), 'w') as fh:
            fh.write('[]')   # a state file that is not an object
        out, log = self.send()
        self.assertEqual(out['permissionDecision'], 'deny')
        self.assertIn('fallo interno', out['permissionDecisionReason'])
        self.assertIn('project-b', out['permissionDecisionReason'])
        self.assertIn('gate-error', log)

    def test_the_prompt_hook_survives_a_corrupt_queue_and_registry(self):
        hook = str(REPO_ROOT / 'global/hooks/ask-queue-prompt')
        home = self.mkdir('home')
        env = dict(os.environ, HOME=home, ASK_QUEUE_DIR=self.mkdir('queue'), SUPERVISOR_SESSIONS_DIR=self.registry,
                   RULES_SEEN_DIR=self.mkdir('seen'), RULES_SEEN_CLAUDE_DIR=self.mkdir('claude'))
        with open(os.path.join(self.registry, 'x.json'), 'w') as fh:
            fh.write('not json at all {{{')
        with open(os.path.join(self.tmp, 'queue', 'queue.jsonl'), 'w') as fh:
            fh.write('{broken\n[1]\n')
        payload = {'hook_event_name': 'UserPromptSubmit', 'session_id': 's1', 'cwd': self.a, 'prompt': 'hola'}
        r = subprocess.run([sys.executable, hook], input=json.dumps(payload), capture_output=True, text=True, env=env,
                           timeout=30)
        self.assertEqual(r.returncode, 0)
        self.assertNotIn('Traceback', r.stderr)

    def test_the_stop_hook_survives_a_corrupt_lock_and_transcript(self):
        home = self.mkdir('home')
        locks = os.path.join(home, '.claude', 'supervisor', 'locks')
        os.makedirs(locks)
        with open(os.path.join(locks, 'x.json'), 'w') as fh:
            fh.write('{"session_id": 7, "key": [], "heartbeat": {}}')
        transcript = os.path.join(self.tmp, 't.jsonl')
        with open(transcript, 'w') as fh:
            fh.write('{"type": "assistant"\n\x00\x01 garbage\n')
        env = dict(os.environ, HOME=home, SUPERVISOR_LOCK_HOME=os.path.join(home, '.claude', 'supervisor'),
                   SUPERVISOR_SESSIONS_DIR=self.registry, CLAUDE_TOOLKIT_CONFIG_DIR=self.mkdir('cfg'))
        scripts = os.path.join(home, '.claude', 'scripts')
        os.makedirs(scripts)
        os.symlink(str(REPO_ROOT / 'global/scripts/supervisor-lock'), os.path.join(scripts, 'supervisor-lock'))
        os.symlink(str(REPO_ROOT / 'global/scripts/lib'), os.path.join(scripts, 'lib'))
        for event in ({'hook_event_name': 'Stop', 'session_id': 's', 'cwd': self.a, 'transcript_path': transcript},
                      {'hook_event_name': 'SessionStart', 'session_id': 's', 'cwd': self.a}):
            r = subprocess.run([STOP_GATE], input=json.dumps(event), capture_output=True, text=True, env=env, timeout=30)
            self.assertEqual(r.returncode, 0)
            self.assertNotIn('Traceback', r.stderr)
            self.assertNotIn('Traceback', r.stdout)


class ScopeAndModeTest(sl.SubprojectAcquireBase):
    """A subproject lock shows the repository's work mode, and an invalid declaration is not silent."""

    def lines(self):
        r = self.run_cli('list')
        self.assertEqual(r.returncode, 0, r.stderr)
        return [ln for ln in r.stdout.splitlines() if ln.split(' ')[0] in ('HELD', 'STALE', 'MINE')]

    def test_every_scoped_lock_of_the_repository_shows_its_mode(self):
        self.acquire_all()
        r = self.run_cli('mode', '--dir', self.repo_path, '--set', 'publish-first', '--order', 'the developer asked for it')
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = self.lines()
        self.assertEqual(len(lines), 3)
        for line in lines:
            self.assertIn('mode=publish-first', line)

    def test_an_invalid_declaration_marks_the_locks_and_reaches_the_errors_log(self):
        self.acquire_all()
        self.assertFalse(any('SCOPE-LOST' in ln for ln in self.lines()))
        self.configure({'demo-repo': {'app-web': self.declaration(['app']), 'marketing': self.declaration(['app/sub'])}})
        lines = self.lines()
        self.assertEqual(len(lines), 3, lines)
        self.assertTrue(all('SCOPE-LOST' in ln for ln in lines), lines)
        listed = json.loads(self.run_cli('list', '--json').stdout)['locks']
        self.assertTrue(all(row.get('scope_lost') is True for row in listed))
        log = os.path.join(self.home, '.claude', 'supervisor', 'hook-errors.log')
        with open(log) as fh:
            text = fh.read()
        self.assertIn('subprojects-invalid demo-repo', text)
        self.assertIn('overlap', text)
        # the same error is written once per hour, not once per call
        self.lines()
        with open(log) as fh:
            self.assertEqual(fh.read().count('subprojects-invalid'), 1)

    def test_a_valid_declaration_leaves_the_locks_unmarked(self):
        self.acquire_all()
        self.assertFalse(any('SCOPE-LOST' in ln for ln in self.lines()))
        self.assertFalse(os.path.exists(os.path.join(self.home, '.claude', 'supervisor', 'hook-errors.log')))


class ProjectPauseResumeTest(unittest.TestCase):
    """`project-pause resume` tells a supervisor what its skill changed while the project was paused."""

    CAMBIOS = ('# cambios\n\n```markdown\n## <versión o fecha del cambio>: <título corto>\n```\n\n'
               '## 2026-12-02: auditoría\n\n1. paso\n\n## 2026-11-28: más viejo\n\n## 2026-11-20: antiguo\n')

    def setUp(self):
        import importlib.machinery
        import importlib.util
        import shutil
        import tempfile
        self.tmp = tempfile.mkdtemp(prefix='pause-changes-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cambios = os.path.join(self.tmp, 'cambios.md')
        with open(self.cambios, 'w') as fh:
            fh.write(self.CAMBIOS)
        os.environ['PROJECT_PAUSE_CAMBIOS'] = self.cambios
        self.addCleanup(os.environ.pop, 'PROJECT_PAUSE_CAMBIOS', None)
        loader = importlib.machinery.SourceFileLoader('project_pause_changes', str(REPO_ROOT / 'global/scripts/project-pause'))
        self.mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(self.mod)
        self.data = {'key': 'k', 'name': 'demo', 'paused_at': '2026-11-22T10:00:00+01:00', 'sessions': [],
                     'supervisors': [{'session': 'local_sup'}], 'blocked': []}

    def epoch(self, day):
        return time.mktime(time.strptime(day + ' 12:00', '%Y-%m-%d %H:%M'))

    def test_only_the_sections_dated_on_or_after_the_last_load_count(self):
        found = self.mod.changes_since(self.epoch('2026-11-28'))
        self.assertEqual(found, [('2026-11-28', 'más viejo'), ('2026-12-02', 'auditoría')])   # the template is skipped
        self.assertEqual(self.mod.changes_since(self.epoch('2026-12-03')), [])
        self.assertEqual(self.mod.changes_since(None), [])

    def test_the_resume_text_of_a_supervisor_lists_them_and_other_sessions_get_nothing(self):
        self.mod.supervisor_seen = lambda sid: self.epoch('2026-11-28')
        text = self.mod.resume_text(self.data, 'local_sup')
        self.assertIn('2026-12-02: auditoría', text)
        self.assertIn('2026-11-28: más viejo', text)
        self.assertNotIn('antiguo', text)
        self.assertIn('cambios.md', text)
        self.assertNotIn('cambios', self.mod.resume_text(self.data, 'local_worker'))

    def test_without_a_recorded_load_the_pause_date_is_the_floor(self):
        self.mod.supervisor_seen = lambda sid: None
        text = self.mod.resume_text(self.data, 'local_sup')
        self.assertIn('2026-11-28', text)
        self.assertIn('el inicio de la pausa', text)
        self.assertNotIn('antiguo', text)


class SlowUsageWatchTest(sl.TitlesBase):
    """usage-watch may take seconds on a loaded machine. The gate kills the hook at its limit, so the hook cuts the
    script off first and still answers with everything else."""

    def test_the_stop_decision_survives_a_usage_watch_slower_than_the_gate(self):
        self.env.update(SUPERVISOR_SESSIONS_DIR=self.mkdir('cli-sessions'), SUPERVISOR_SELFTEST_NO_REPORT='1')
        self.env.pop('SUPERVISOR_STOP_GATE_TIMEOUT', None)
        self.take_lock()
        self.run_cli('beat', '--dir', self.repo_dir, '--session', 'local_sup', '--phase', 'F6')
        self.record('local_sup', 'Supervisora de demo', cliSessionId='cli-sup')
        change = os.path.join(self.repo_dir, 'openspec', 'changes', 'alpha')
        os.makedirs(change)
        with open(os.path.join(change, 'tasks.md'), 'w') as fh:
            fh.write('- [ ] the only open task\n')
        scripts = os.path.join(self.home, '.claude', 'scripts')
        os.makedirs(scripts, exist_ok=True)
        for name, target in (('supervisor-lock', str(REPO_ROOT / 'global/scripts/supervisor-lock')),):
            if not os.path.exists(os.path.join(scripts, name)):
                os.symlink(target, os.path.join(scripts, name))
        with open(os.path.join(scripts, 'usage-watch'), 'w') as fh:
            fh.write('import time\ntime.sleep(20)\n')
        payload = {'hook_event_name': 'Stop', 'session_id': 'cli-sup', 'cwd': self.repo_dir, 'stop_hook_active': False,
                   'background_tasks': [{'id': 'w1', 'type': 'shell', 'status': 'running',
                                         'command': 'supervisor-lock wait --owner local_sup --timeout 600'}]}
        done = subprocess.run(['bash', STOP_GATE], input=json.dumps(payload), capture_output=True, text=True,
                              env=self.env, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('alpha', done.stdout, 'the gate killed the hook: the turn ended unchecked')
        self.assertEqual(json.loads(done.stdout)['decision'], 'block')


class AppIndexTest(unittest.TestCase):
    def setUp(self):
        import shutil
        import tempfile
        self.tmp = tempfile.mkdtemp(prefix='appindex-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        sys.path.insert(0, LIB)
        self.addCleanup(sys.path.remove, LIB)
        from supervisor import appindex
        self.index = appindex
        self.pattern = os.path.join(self.tmp, 'app', '*', '*', 'local_*.json')
        self.dir = os.path.join(self.tmp, 'app', 'acct', 'org')
        os.makedirs(self.dir)
        self.state = os.path.join(self.tmp, 'index.json')

    def record(self, local, cli, title, **extra):
        path = os.path.join(self.dir, local + '.json')
        with open(path, 'w') as fh:
            json.dump(dict({'sessionId': local, 'cliSessionId': cli, 'title': title}, **extra), fh)
        return path

    def test_lookup_by_cli_follows_changes_and_deletions(self):
        path = self.record('local_1', 'cli-1', 'uno')
        hits = self.index.by_cli('cli-1', self.pattern, self.state)
        self.assertEqual([(h['local'], h['title'], h['archived']) for h in hits], [('local_1', 'uno', False)])
        self.record('local_1', 'cli-1', 'dos with more text', isArchived=True)
        later = time.time() + 5
        os.utime(path, (later, later))
        hits = self.index.by_cli('cli-1', self.pattern, self.state)
        self.assertEqual([(h['title'], h['archived']) for h in hits], [('dos with more text', True)])
        os.remove(path)
        self.assertEqual(self.index.by_cli('cli-1', self.pattern, self.state), [])

    def test_an_archived_copy_found_first_does_not_hide_the_live_one(self):
        old = self.record('local_old', 'cli-1', 'old', isArchived=True)
        live = self.record('local_live', 'cli-1', 'live')
        newer = time.time() + 5
        os.utime(old, (newer, newer))   # the archived copy is the newest file
        hits = self.index.by_cli('cli-1', self.pattern, self.state)
        self.assertIn('local_live', [h['local'] for h in hits])

    def test_saving_removes_only_the_stale_half_written_indexes(self):
        old = time.time() - self.index.TMP_STALE_S - 60
        stale, fresh = self.state + '.111.tmp', self.state + '.222.tmp'
        others = [os.path.join(self.tmp, n) for n in ('usage-cache.json.111.tmp', 'index.json.bak', 'index.json.x.tmp')]
        for path in [stale, fresh] + others:
            with open(path, 'w') as fh:
                fh.write('{')
            if path != fresh:
                os.utime(path, (old, old))
        self.record('local_1', 'cli-1', 'uno')
        self.index.by_cli('cli-1', self.pattern, self.state)
        self.assertFalse(os.path.exists(stale), 'the leftover of a killed writer stayed')
        self.assertEqual([p for p in [fresh, self.state] + others if not os.path.exists(p)], [])

    def test_a_known_id_is_answered_without_reading_the_other_files(self):
        self.record('local_1', 'cli-1', 'uno')
        self.index.by_cli('cli-1', self.pattern, self.state)
        self.record('local_2', 'cli-2', 'dos')
        with open(os.path.join(self.dir, 'local_2.json'), 'w') as fh:
            fh.write('{ this file must not be read')
        self.assertEqual(len(self.index.by_cli('cli-1', self.pattern, self.state)), 1)

    def test_the_budget_stops_a_cold_refresh_and_the_next_call_continues(self):
        for n in range(30):
            self.record(f'local_{n:02d}', f'cli-{n:02d}', f't{n}')
        self.assertEqual(self.index.by_cli('cli-nothing', self.pattern, self.state, budget=-1), [])
        self.assertFalse(os.path.exists(self.state))   # nothing was read, nothing saved
        self.assertEqual(self.index.by_cli('cli-nothing', self.pattern, self.state, budget=60), [])
        with open(self.state) as fh:
            self.assertEqual(len(json.load(fh)['entries']), 30)

    def test_a_slow_listing_does_not_leave_the_budget_without_time_to_read(self):
        self.record('local_1', 'cli-1', 'uno')
        real = self.index.glob.glob

        def slow(*args, **kwargs):
            time.sleep(0.3)
            return real(*args, **kwargs)
        with mock.patch.object(self.index.glob, 'glob', slow):
            hits = self.index.by_cli('cli-1', self.pattern, self.state, budget=0.2)
        self.assertEqual([h['local'] for h in hits], ['local_1'])

    def test_a_run_lists_once_however_many_sessions_it_looks_up(self):
        self.record('local_1', 'cli-1', 'uno')
        real, listed = self.index.os.scandir, []

        def counting(path='.'):
            listed.append(os.fspath(path))
            return real(path)
        with mock.patch.object(self.index.os, 'scandir', counting):
            with self.index.one_run():
                for n in range(3):
                    self.assertEqual(self.index.by_cli(f'cli-unknown-{n}', self.pattern, self.state), [])
                self.assertEqual(len(self.index.by_cli('cli-1', self.pattern, self.state)), 1)
        self.assertEqual(listed.count(self.dir), 1, listed)

    def test_the_next_run_and_a_waiting_process_see_a_new_record(self):
        self.record('local_1', 'cli-1', 'uno')
        with self.index.one_run():
            self.assertEqual(self.index.by_cli('cli-2', self.pattern, self.state), [])
        self.assertIsNone(self.index.scan_paths(self.pattern, self.state))   # outside a run nothing is left out
        self.record('local_2', 'cli-2', 'dos')
        with self.index.one_run():
            self.assertEqual(len(self.index.by_cli('cli-2', self.pattern, self.state)), 1)

    def test_a_scan_leaves_out_only_what_the_index_knows_archived_as_it_is_now(self):
        gone = self.record('local_gone', 'cli-1', 'a', isArchived=True)
        back = self.record('local_back', 'cli-2', 'b', isArchived=True)
        self.index.by_cli('cli-nothing', self.pattern, self.state)
        self.record('local_back', 'cli-2', 'b again, open', isArchived=False)
        new = self.record('local_new', 'cli-3', 'c', isArchived=True)   # not in the index yet: it is read
        with self.index.one_run():
            paths = self.index.scan_paths(self.pattern, self.state)
        self.assertEqual(paths, sorted([back, new]))
        self.assertNotIn(gone, paths)

    def test_garbage_in_the_index_or_the_records_is_never_an_error(self):
        with open(self.state, 'w') as fh:
            fh.write('[not an index')
        with open(os.path.join(self.dir, 'local_bad.json'), 'w') as fh:
            fh.write('{broken')
        self.record('local_ok', 'cli-ok', 'ok')
        self.assertEqual([h['local'] for h in self.index.by_cli('cli-ok', self.pattern, self.state)], ['local_ok'])
        self.assertEqual(self.index.by_cli(None, self.pattern, self.state), [])
        self.assertIsNone(self.index.by_local('local_nothing', self.pattern))


if __name__ == '__main__':
    unittest.main()
