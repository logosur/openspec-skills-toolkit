"""Tests for account-switch (transparent switch of the Claude account in the desktop app).

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_account_switch -v
      (ACCOUNT_SWITCH_SCRIPT=<path> tests another copy, e.g. the installed one, instead of the repo's)

The script runs as a subprocess with ACCOUNT_SWITCH_STATE and ACCOUNT_SWITCH_PROJECTS pointing to temp dirs, so
the real state and transcripts are never touched. `detect` is not run here: it starts `on-switch`, which talks to
the API and may open a terminal.
"""
import datetime
import email.message
import glob
import importlib.machinery
import io
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
from contextlib import redirect_stdout
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces.test_ask_queue import he_answers, sign_stored
from scripts.toolkit.tests.pieces._no_units import no_units

SCRIPT = os.environ.get('ACCOUNT_SWITCH_SCRIPT') or str(REPO_ROOT / 'global/scripts/account-switch')
GATE = str(REPO_ROOT / 'global/hooks/fallback-gate')
ASK_QUEUE = str(REPO_ROOT / 'global/scripts/ask-queue')
ROUTINES_SCRIPT = os.environ.get('ROUTINES_SCRIPT') or str(REPO_ROOT / 'global/scripts/routines')
LIMIT = "You've hit your weekly limit · resets Nov 5, 2am (Europe/Madrid)"


def user(text):
    return {"type": "user", "message": {"role": "user", "content": text}}


def fields_of(key, fields):
    """What a notice says about itself: its matter, whether it asks him for something, and until when it holds."""
    return {'key': key, 'asks': bool(fields.get('needs')), 'severity': fields.get('severity', 'normal'), 'until': fields.get('until')}


def answer(text, error=False):
    entry = {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}}
    if error:
        entry["isApiErrorMessage"] = True
    return entry


def zone_where_now_is(hour, minute):
    """(TZ value for a subprocess, tzinfo) of a fixed-offset zone in which the local time right now is `hour:minute`.
    The status lines say 'las HH:MM' for a moment on today's local date and 'el DD-MM a las HH:MM' for another day, so
    a test that must see one wording or the other pins the wall clock instead of depending on the hour it runs at."""
    seconds_of_day = int(time.time()) % 86400
    offset = (hour * 3600 + minute * 60 - seconds_of_day + 43200) % 86400 - 43200   # east of UTC, in -12h..+12h
    sign, magnitude = ('-' if offset >= 0 else '+'), abs(offset)   # a POSIX TZ counts the offset westwards
    posix = 'TST%s%02d:%02d:%02d' % (sign, magnitude // 3600, magnitude % 3600 // 60, magnitude % 60)
    return posix, datetime.timezone(datetime.timedelta(seconds=offset))


def local_text(moment, tzinfo, other_day):
    """What the program prints for `moment` as seen in `tzinfo`: the two documented wordings."""
    shown = datetime.datetime.fromtimestamp(moment, tzinfo)
    return shown.strftime('el %d-%m a las %H:%M' if other_day else 'las %H:%M')


def own_settings(test, home):
    """For as long as `test` lasts this process reads settings under `home` only. The program reads some of them while it
    runs (the budget of wake-ups, the resume approval), so patching only while a module loads leaves a loaded module
    reading those of whoever runs the tests."""
    own = mock.patch.dict(os.environ, {'HOME': home,
                                       'CLAUDE_TOOLKIT_CONFIG_DIR': os.path.join(home, '.claude', 'toolkit', 'config')})
    own.start()
    test.addCleanup(own.stop)


class AccountSwitchTest(unittest.TestCase):
    def setUp(self):
        self.state = tempfile.mkdtemp(prefix='account-switch-state-')
        no_units(self)   # no timer of a test is ever a real unit
        self.projects = tempfile.mkdtemp(prefix='account-switch-projects-')
        self.app = tempfile.mkdtemp(prefix='account-switch-app-')
        os.makedirs(os.path.join(self.projects, 'proj'))
        for d in (self.state, self.projects, self.app):
            self.addCleanup(shutil.rmtree, d, True)
        # the prompts of the app tasks that `arm` writes: on a machine without them installed, arm does nothing
        self.tasks = tempfile.mkdtemp(prefix='account-switch-tasks-')
        self.addCleanup(shutil.rmtree, self.tasks, True)
        self.locks_home = tempfile.mkdtemp(prefix='account-switch-locks-')   # no real supervisor lock is ever read
        self.addCleanup(shutil.rmtree, self.locks_home, True)
        self.home = tempfile.mkdtemp(prefix='account-switch-home-')   # nothing of the real HOME is read
        self.app_log = os.path.join(tempfile.mkdtemp(prefix='account-switch-applog-'), 'main.log')   # nor the app's log
        self.addCleanup(shutil.rmtree, os.path.dirname(self.app_log), True)
        self.queue = tempfile.mkdtemp(prefix='account-switch-queue-')   # nor the real ask queue
        for d in (self.home, self.queue):
            self.addCleanup(shutil.rmtree, d, True)
        own_settings(self, self.home)
        self.queue_bin = ASK_QUEUE
        # Existing tests run without credentials/usage fixtures; opt out of quota admission in the base fixture
        # (ResumeAdmissionTest tests admission with the real defaults).
        cfg_dir = os.path.join(self.home, '.claude', 'toolkit', 'config')
        os.makedirs(cfg_dir, exist_ok=True)
        with open(os.path.join(cfg_dir, 'account-switch.json'), 'w') as fh:
            json.dump({'resume_admission': {'enabled': False}}, fh)
        for name in ('resume.md', 'revive.md'):
            with open(os.path.join(self.tasks, name), 'w') as fh:
                fh.write('prompt\n')

    def transcript(self, cli_id, entries, age=600):
        path = os.path.join(self.projects, 'proj', f'{cli_id}.jsonl')
        with open(path, 'w') as fh:
            for e in entries:
                fh.write(json.dumps(e, separators=(',', ':')) + '\n')  # compact, like Claude Code writes them
        os.utime(path, (time.time() - age, time.time() - age))

    def event(self, sessions, **extra):
        data = {"id": "t", "at": time.time(), "from": ["a", "b"], "to": ["c", "d"], "claimed_by": None,
                "claimed_at": None, "done": False,
                "sessions": [{"sessionId": f"local_{c}", "cliSessionId": c, "title": c, "cwd": "/tmp", "kind": k}
                             for c, k in sessions]}
        data.update(extra)
        with open(os.path.join(self.state, 'event.json'), 'w') as fh:
            json.dump(data, fh)

    def saved_event(self):
        with open(os.path.join(self.state, 'event.json')) as fh:
            return json.load(fh)

    def env(self, **extra):
        env = {k: v for k, v in os.environ.items() if k != 'CLAUDE_CODE_SESSION_ID'}  # the real session's id
        env.update(ACCOUNT_SWITCH_STATE=self.state, ACCOUNT_SWITCH_PROJECTS=self.projects,
                   ACCOUNT_SWITCH_APP_SESSIONS=self.app, ACCOUNT_SWITCH_APP_LOG=self.app_log,
                   ACCOUNT_SWITCH_CLI_CREDENTIALS=os.path.join(self.state, 'no-credentials.json'),   # no token: no network
                   SUPERVISOR_LOCK_HOME=self.locks_home,
                   HOME=self.home, ASK_QUEUE_DIR=self.queue, ASK_QUEUE_BIN=self.queue_bin,
                   ACCOUNT_SWITCH_TASK_FILE=os.path.join(self.tasks, 'resume.md'),
                   ACCOUNT_SWITCH_FALLBACK_SCRIPT=os.path.join(self.tasks, 'no-fallback-mode'),   # module not installed
                   ACCOUNT_SWITCH_REVIVE_TASK_FILE=os.path.join(self.tasks, 'revive.md'),
                   # no supervision module and no heavy-job unless a test installs them: nothing of the machine is read
                   ACCOUNT_SWITCH_SUPERVISOR_LIB=os.path.join(self.tasks, 'no-supervision'),
                   ACCOUNT_SWITCH_HEAVY_JOB=os.path.join(self.tasks, 'no-heavy-job'))
        env.update(extra)
        return env

    def hook(self, sid='claimer', mode=None, entrypoint='claude-desktop'):
        payload = {"session_id": sid, "source": "resume"}
        if mode:
            payload["permission_mode"] = mode
        out = subprocess.run([sys.executable, SCRIPT, 'hook'], input=json.dumps(payload), capture_output=True,
                             text=True, env=self.env(CLAUDE_CODE_ENTRYPOINT=entrypoint), timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        steps = json.loads(out.stdout)["hookSpecificOutput"]["additionalContext"] if out.stdout.strip() else ""
        return self.with_list(steps, sid)

    def mine_text(self, sid, **env):
        """What `mine` prints for the claimant `sid`, with extra environment (e.g. another config dir)."""
        out = subprocess.run([sys.executable, SCRIPT, 'mine'], capture_output=True, text=True,
                             env=self.env(CLAUDE_CODE_SESSION_ID=sid, **env), timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout

    def with_list(self, steps, sid):
        """The steps a claimant is given plus what its first step makes it run: the steps carry no list and no text, `mine`
        gives both. Most tests ask what the claimant ends up knowing, so they read the two together."""
        if not steps:
            return ""
        rc, listed = self.run_rc('mine', sid=sid)
        self.assertEqual(rc, 0, listed)
        return steps + "\n" + listed

    def run_rc(self, *args, sid=None):
        """(exit code, stdout) of a subcommand, as the session `sid` (none: no CLAUDE_CODE_SESSION_ID)."""
        extra = {'CLAUDE_CODE_SESSION_ID': sid} if sid else {}
        out = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, env=self.env(**extra),
                             timeout=60)
        return out.returncode, out.stdout

    @staticmethod
    def delivery(ago=10):
        stamp = time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(time.time() - ago)) + '.123Z'
        return {"type": "user", "isMeta": True, "timestamp": stamp,
                "origin": {"kind": "peer", "from": "local_x", "body": "[cambio de cuenta] sigue"}}

    def told(self):
        """It got its notice and answered it: the notice alone settles nothing (`TwoNoticesAtMost`)."""
        return self.delivery(), self.stamped(answer('Sigo.'), 5)

    def run_cmd(self, *args, tz=None):
        env = self.env(**({'TZ': tz} if tz else {}))
        out = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, env=env,
                             timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout

    def app_folder(self, account, org, tasks=None):
        folder = os.path.join(self.app, account, org)
        os.makedirs(folder, exist_ok=True)
        if tasks is not None:
            with open(os.path.join(folder, 'scheduled-tasks.json'), 'w') as fh:
                json.dump({"scheduledTasks": tasks, "recordedSkips": {}}, fh)
        return folder

    def tasks_in(self, folder):
        with open(os.path.join(folder, 'scheduled-tasks.json')) as fh:
            return json.load(fh)["scheduledTasks"]

    def test_hands_stopped_sessions_to_one_desktop_session(self):
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.transcript('soft1', [user('x'), answer('Se ha alcanzado tu límite de uso, así que paro aquí.')])
        self.event([('hard1', 'hard'), ('soft1', 'soft')])
        text = self.hook(mode='bypassPermissions')
        self.assertIn('[cambio de cuenta]', text)
        self.assertIn('local_hard1', text)
        self.assertIn('local_soft1', text)
        self.assertIn('Bypass permissions', text)
        self.assertEqual(self.saved_event()['claimed_by'], 'claimer')
        self.assertEqual(self.hook(sid='second', mode='bypassPermissions'), '',
                         'a second session must not get it while the claim is fresh')

    def test_archived_sessions_and_resume_task_runs_are_left_alone(self):
        # 2026-11-14: after an early lift a claim would have woken an archived (finished) session and the cut runs of
        # the resume task itself
        for cli in ('hard1', 'gone1', 'task1'):
            self.transcript(cli, [user('x'), answer(LIMIT, error=True)])
        folder = self.app_folder('c', 'd')
        for cli, extra in (('hard1', {}), ('gone1', {'isArchived': True}), ('task1', {'scheduledTaskId': 'account-switch-resume'})):
            with open(os.path.join(folder, f'local_{cli}.json'), 'w') as fh:
                json.dump(dict({'sessionId': f'local_{cli}', 'cliSessionId': cli, 'title': cli,
                                'lastActivityAt': time.time() * 1000}, **extra), fh)
        self.event([('hard1', 'hard'), ('gone1', 'hard'), ('task1', 'hard')])
        text = self.hook(mode='bypassPermissions')
        self.assertIn('local_hard1', text)
        self.assertNotIn('local_gone1', text)
        self.assertNotIn('local_task1', text)
        loader = importlib.machinery.SourceFileLoader('account_switch_leave_alone', SCRIPT)
        mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(mod)
        with mock.patch.object(mod, 'APP_SESSIONS', self.app), mock.patch.object(mod, 'PROJECTS', self.projects), \
                mock.patch.object(mod, 'paused_project', lambda cwd: False):
            self.assertEqual([s['sessionId'] for s in mod.stopped_sessions(folder)], ['local_hard1'])

    def test_a_run_of_any_scheduled_task_is_never_resumed_but_an_ordinary_session_is(self):
        # a run of the revive task cut by the limit is listed as hard by its transcript; its timer recreates its work
        for cli in ('plain', 'revive', 'other-task', 'own'):
            self.transcript(cli, [user('x'), answer(LIMIT, error=True)])
        folder = self.app_folder('c', 'd')
        runs = {'plain': {}, 'revive': {'scheduledTaskId': 'some-revive-task'},
                'other-task': {'scheduledTaskId': 'another-task'}, 'own': {'scheduledTaskId': 'account-switch-resume'}}
        for cli, extra in runs.items():
            with open(os.path.join(folder, f'local_{cli}.json'), 'w') as fh:
                json.dump(dict({'sessionId': f'local_{cli}', 'cliSessionId': cli, 'title': cli,
                                'lastActivityAt': time.time() * 1000}, **extra), fh)
        mod = self.module()
        with mock.patch.object(mod, 'paused_project', lambda cwd: False):
            self.assertEqual([s['sessionId'] for s in mod.stopped_sessions(folder)], ['local_plain'])
        self.assertTrue(all(mod.is_scheduled_run(dict(r, sessionId='x')) for c, r in runs.items() if r))
        self.assertFalse(mod.is_scheduled_run({'sessionId': 'x', 'scheduledTaskId': None}))
        self.assertFalse(mod.is_scheduled_run({'sessionId': 'x'}))

    def test_a_run_of_a_scheduled_task_is_not_refreshed_and_is_left_alone(self):
        self.idle('rep', ago=1800)
        self.record('rep', scheduledTaskId='another-task')
        self.event([], at=time.time() - 60)
        self.app_log_lines(('local_rep', 55, 2))
        mod = self.module()
        event = self.saved_event()
        self.assertFalse(mod.refresh_tasks(event))
        self.assertEqual(event['sessions'], [])
        self.assertTrue(mod.leave_alone('local_rep'))
        self.record('rep')   # the same session as an ordinary one is neither
        self.assertFalse(mod.leave_alone('local_rep'))
        self.assertTrue(mod.refresh_tasks(self.saved_event()))

    def test_an_event_that_already_lists_a_scheduled_run_does_not_resume_it(self):
        # events written before the exclusion: both the claim and the list drop it
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.transcript('run1', [user('x'), answer(LIMIT, error=True)])
        self.record('hard1')
        self.record('run1', scheduledTaskId='another-task')
        self.event([('hard1', 'hard'), ('run1', 'hard')])
        text = self.hook(mode='bypassPermissions')
        self.assertIn('local_hard1 ', text)
        self.assertNotIn('local_run1', text)
        self.assertEqual([s['sessionId'] for s in self.saved_event()['sessions']], ['local_hard1'])

    def test_fresh_event_is_left_to_the_task_unless_the_session_is_in_bypass(self):
        self.transcript('soft1', [user('x'), answer('Se ha alcanzado tu límite de uso, así que paro aquí.')])
        self.event([('soft1', 'soft')])
        self.assertEqual(self.hook(sid='no-mode'), '')
        self.assertEqual(self.hook(sid='auto-one', mode='auto'), '')
        self.assertIsNone(self.saved_event()['claimed_by'])

    def test_brief_claims_even_after_a_hook_and_prints_the_steps(self):
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.event([('hard1', 'hard')], claimed_by='someone', claimed_at=time.time())
        text = self.with_list(self.run_cmd('brief', '--wait', '0'), '?')
        self.assertIn('local_hard1', text)
        self.assertTrue(self.saved_event()['claimed_by'].startswith('scheduled-task:'))

    def test_brief_offers_the_missing_connectors_even_with_no_session_stopped(self):
        gmail = {"name": "Gmail", "url": "https://gmailmcp.googleapis.com/mcp/v1", "directory": "2701e52f-uuid"}
        self.event([], connectors_missing=[gmail])
        text = self.run_cmd('brief', '--wait', '0')
        self.assertIn('suggest_connectors', text)
        self.assertIn('2701e52f-uuid', text)
        self.assertIn('No conectes nada tú', text)

    def approval_tools(self):
        import yaml
        data = yaml.safe_load((REPO_ROOT / 'scripts/approval-tools.yaml').read_text(encoding='utf-8'))
        return [entry['name'] for entry in data['tools']]

    def test_the_scheduled_brief_names_no_tool_that_asks_for_approval(self):
        """`brief --scheduled` (the scheduled task's way in) gives the missing connectors as data for the summary and
        orders no tool of scripts/approval-tools.yaml, with a session to resume or without one."""
        gmail = {"name": "Gmail", "url": "https://gmailmcp.googleapis.com/mcp/v1", "directory": "2701e52f-uuid"}
        self.event([], connectors_missing=[gmail])
        alone = self.run_cmd('brief', '--wait', '0', '--scheduled')
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.event([('hard1', 'hard')], connectors_missing=[gmail])
        steps = self.with_list(self.run_cmd('brief', '--wait', '0', '--scheduled'), '?')
        for text in (alone, steps):
            self.assertIn('Necesita decisión: conectar Gmail', text)
            self.assertNotIn('2701e52f-uuid', text)
            for tool in self.approval_tools():
                self.assertNotIn(tool, text)
        self.assertIn('local_hard1', steps)

    def test_the_scheduled_task_runs_the_scheduled_brief(self):
        task = (REPO_ROOT / 'global/scheduled-tasks/account-switch-resume/SKILL.md').read_text(encoding='utf-8')
        self.assertIn('account-switch brief --scheduled', task)

    def test_the_scheduled_task_says_what_it_no_longer_does(self):
        task = (REPO_ROOT / 'global/scheduled-tasks/account-switch-resume/SKILL.md').read_text(encoding='utf-8')
        design = (REPO_ROOT / 'openspec/changes/archive/2027-01-01-revive-task-never-prompts/design.md').read_text(encoding='utf-8')
        # Connectors: handed over in the summary, never offered from the task.
        self.assertIn('«Necesita decisión: conectar', task)
        self.assertIn('Necesita decisión: conectar', design)
        # Remote Control of a supervision's sessions: its supervisor, through RCOFF.
        self.assertRegex(task, r'Las sesiones de una supervisión lo recuperan con su supervisora[^.]*RCOFF')
        self.assertIn('restored by their supervisor', design)
        # Every session that had it: `remote-check`, which alone says when the app's switch may be used; then, for the
        # ones without a process, the short text of `remote-next`, whose turn makes the app re-link it.
        self.assertRegex(task, r'todas las sesiones abiertas que lo tenían[^.]*[.] Ejecuta `~/.claude/scripts/account-switch remote-check`')
        self.assertIn('account-switch remote-next` hasta que empiece por NONE', task)
        self.assertIn('restored by nobody after an account switch', design)

    def test_resume_steps_carry_the_connectors_step(self):
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        gmail = {"name": "Gmail", "url": "https://gmailmcp.googleapis.com/mcp/v1", "directory": "2701e52f-uuid"}
        self.event([('hard1', 'hard')], connectors_missing=[gmail])
        text = self.hook(mode='bypassPermissions')
        self.assertIn('local_hard1', text)
        self.assertIn('2701e52f-uuid', text)

    def test_steps_carry_the_deadline_of_the_claim(self):
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.event([('hard1', 'hard')])
        text = self.hook(mode='bypassPermissions')
        deadline = time.strftime('%H:%M', time.localtime(self.saved_event()['claimed_at'] + 30 * 60))
        self.assertIn(f'Vale hasta las {deadline}', text)
        self.assertIn('no envíes nada ni preguntes', text)
        self.assertLess(text.index('Vale hasta las'), text.index('\n1. Ejecuta ahora'))

    def test_brief_with_nothing_pending_says_so(self):
        self.assertIn('Nada que hacer', self.run_cmd('brief', '--wait', '0'))

    def test_arm_writes_the_task_everywhere_but_the_active_folder(self):
        other_task = {"id": "otra", "enabled": False, "filePath": "/x", "createdAt": 1}
        active = self.app_folder('acc-a', 'org-1', [other_task])
        same_account_other_org = self.app_folder('acc-a', 'org-2', [])
        old_run = dict(id='account-switch-resume', enabled=False, lastRunAt='2026-11-04T00:00:00Z',
                       filePath='/x', createdAt=1)
        other_account = self.app_folder('acc-b', 'org-3', [other_task, old_run])
        no_file_yet = self.app_folder('acc-c', 'org-4')
        with open(os.path.join(self.state, 'state.json'), 'w') as fh:
            json.dump({"account": "acc-a", "org": "org-1"}, fh)
        self.run_cmd('arm')
        self.assertEqual(self.tasks_in(active), [other_task], 'the active folder belongs to the app')
        for folder in (same_account_other_org, other_account, no_file_yet):
            task = [t for t in self.tasks_in(folder) if t['id'] == 'account-switch-resume']
            self.assertEqual(len(task), 1)
            t = task[0]
            self.assertTrue(t['enabled'])
            self.assertNotIn('lastRunAt', t)
            self.assertLessEqual(t['fireAt'], time.time() * 1000)
            self.assertEqual(t['permissionMode'], 'bypassPermissions')
        self.assertIn(other_task, self.tasks_in(other_account), 'other tasks of that account stay as they were')

    def test_arm_adds_the_revive_task_once_and_keeps_a_paused_one(self):
        # 2026-11-20: «reanimar-supervisoras» must exist in every account, or the next account switch loses it
        paused = dict(id='reanimar-supervisoras', enabled=False, cronExpression='*/15 * * * *', filePath='/x',
                      createdAt=1)
        active = self.app_folder('acc-a', 'org-1', [])
        fresh = self.app_folder('acc-b', 'org-2', [])
        kept = self.app_folder('acc-c', 'org-3', [paused])
        with open(os.path.join(self.state, 'state.json'), 'w') as fh:
            json.dump({"account": "acc-a", "org": "org-1"}, fh)
        self.run_cmd('arm')
        self.run_cmd('arm')
        self.assertEqual(self.tasks_in(active), [])
        revive = [t for t in self.tasks_in(fresh) if t['id'] == 'reanimar-supervisoras']
        self.assertEqual(len(revive), 1)
        self.assertEqual((revive[0]['cronExpression'], revive[0]['enabled'], revive[0]['permissionMode']),
                         ('*/15 * * * *', True, 'bypassPermissions'))
        self.assertTrue(revive[0]['cwd'].endswith('/.claude'))
        self.assertEqual([t for t in self.tasks_in(kept) if t['id'] == 'reanimar-supervisoras'], [paused])

    def test_arm_leaves_the_active_account_alone_when_its_org_is_unknown(self):
        a1 = self.app_folder('acc-a', 'org-1', [])
        a2 = self.app_folder('acc-a', 'org-2', [])
        with open(os.path.join(self.state, 'state.json'), 'w') as fh:
            json.dump({"account": "acc-a", "org": None}, fh)
        self.run_cmd('arm')
        self.assertEqual(self.tasks_in(a1), [])
        self.assertEqual(self.tasks_in(a2), [])

    def test_routine_or_terminal_never_claims(self):
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.event([('hard1', 'hard')])
        self.assertEqual(self.hook(entrypoint='sdk-cli'), '')
        self.assertIsNone(self.saved_event()['claimed_by'])

    def test_a_listed_session_does_not_claim(self):
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.event([('hard1', 'hard')])
        self.assertEqual(self.hook(sid='hard1', mode='bypassPermissions'), '')

    def test_resumed_sessions_drop_out_and_nothing_left_closes_the_event(self):
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True), user('[cambio de cuenta] sigue'),
                                  answer('Sigo con lo mío.')])
        self.event([('hard1', 'hard')])
        self.assertEqual(self.hook(mode='bypassPermissions'), '')
        self.assertTrue(self.saved_event()['done'])

    def test_a_working_session_is_not_resumed_twice(self):
        self.transcript('busy', [user('x'), answer('Lanzo los tests.'), user('[tool_result]')], age=10)
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.event([('busy', 'soft'), ('hard1', 'hard')], at=time.time() - 60)   # it wrote after the switch
        text = self.hook(mode='bypassPermissions')
        self.assertNotIn('local_busy', text)
        self.assertIn('local_hard1', text)

    def test_bypass_session_gets_first_minutes_when_some_were_cut_by_the_error(self):
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.event([('hard1', 'hard')])
        self.assertEqual(self.hook(sid='auto-one', mode='auto'), '')
        self.assertIn('local_hard1', self.hook(sid='bypass-one', mode='bypassPermissions'))

    def test_after_the_wait_any_desktop_session_claims(self):
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.event([('hard1', 'hard')], at=time.time() - 600)
        self.assertIn('local_hard1', self.hook(sid='auto-one', mode='auto'))

    def test_stale_or_finished_event_is_ignored(self):
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.event([('hard1', 'hard')], at=time.time() - 7 * 3600)
        self.assertEqual(self.hook(), '')
        self.event([('hard1', 'hard')], done=True)
        self.assertEqual(self.hook(), '')


    # --- a listed session receives the resume at most once per event ----------------------------------------------

    def test_claim_drops_the_sessions_that_already_hold_the_resume(self):
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.transcript('hard2', [user('x'), answer(LIMIT, error=True), *self.told()])
        self.event([('hard1', 'hard'), ('hard2', 'hard')], at=time.time() - 300)
        text = self.hook(mode='bypassPermissions')
        self.assertIn('local_hard1', text)
        self.assertNotIn('local_hard2', text)
        self.assertEqual([s['cliSessionId'] for s in self.saved_event()['sessions']], ['hard1'])

    def test_a_delivery_from_before_the_event_does_not_count(self):
        self.transcript('hard1', [self.delivery(ago=3600), user('x'), answer(LIMIT, error=True)])
        self.event([('hard1', 'hard')], at=time.time() - 300)
        self.assertIn('local_hard1', self.hook(mode='bypassPermissions'))

    def test_quoting_the_marker_is_not_a_delivery(self):
        quote = {"type": "user", "timestamp": self.delivery()["timestamp"],
                 "message": {"role": "user", "content": [{"type": "tool_result", "content": "[cambio de cuenta] sigue"}]}}
        self.transcript('hard1', [quote, user('x'), answer(LIMIT, error=True)])
        self.event([('hard1', 'hard')], at=time.time() - 300)
        self.assertIn('local_hard1', self.hook(mode='bypassPermissions'))

    # --- mine: is this still mine, and who is left? ---------------------------------------------------------------

    def claimed_event(self, sessions=(('hard1', 'hard'), ('hard2', 'hard')), **extra):
        data = dict(claimed_by='me', claimed_at=time.time() - 60, at=time.time() - 300)
        data.update(extra)
        self.event(list(sessions), **data)

    def test_mine_says_yes_to_the_fresh_claimant_and_lists_who_is_left(self):
        self.transcript('hard2', [*self.told()])
        self.claimed_event()
        rc, out = self.run_rc('mine', sid='me')
        self.assertEqual(rc, 0, out)
        deadline = time.strftime('%H:%M', time.localtime(self.saved_event()['claimed_at'] + 30 * 60))
        self.assertIn(f'Sí: el aviso es tuyo hasta las {deadline}. Faltan:', out)
        self.assertIn('   - local_hard1 · hard1', out)
        self.assertNotIn('local_hard2', out)

    def test_mine_says_nothing_is_left_when_everyone_got_it(self):
        self.transcript('hard1', [*self.told()])
        self.transcript('hard2', [*self.told()])
        self.claimed_event()
        rc, out = self.run_rc('mine', sid='me')
        self.assertEqual(rc, 0, out)
        self.assertIn('No falta ninguna: ejecuta `~/.claude/scripts/account-switch done`.', out)
        self.assertNotIn('Faltan', out)

    def test_mine_counts_the_scheduled_task_claim_as_the_claimants(self):
        self.claimed_event(claimed_by='scheduled-task:me')
        self.assertEqual(self.run_rc('mine', sid='me')[0], 0)

    def test_mine_takes_the_session_from_the_argument_too(self):
        self.claimed_event()
        self.assertEqual(self.run_rc('mine', '--session', 'me')[0], 0)

    def test_mine_says_no_with_the_reason(self):
        tail = 'No envíes nada, no preguntes al desarrollador y sigue con tu tarea.'
        cases = [
            ('lo reclamó otra sesión', dict(claimed_by='other')),
            ('tu reclamación caducó a las', dict(claimed_at=time.time() - 31 * 60)),
            ('el cambio de cuenta ya terminó', dict(done=True)),
        ]
        for reason, extra in cases:
            self.claimed_event(**extra)
            rc, out = self.run_rc('mine', sid='me')
            self.assertEqual(rc, 1, reason)
            self.assertIn(f'No: {reason}', out)
            self.assertIn(tail, out)
        os.remove(os.path.join(self.state, 'event.json'))
        rc, out = self.run_rc('mine', sid='me')
        self.assertEqual(rc, 1)
        self.assertIn('No: no hay ningún cambio de cuenta pendiente', out)

    def test_mine_without_a_session_id_is_not_the_claimant(self):
        self.claimed_event()
        self.assertEqual(self.run_rc('mine')[0], 1)

    def test_mine_never_writes_the_event(self):
        self.claimed_event()
        path = os.path.join(self.state, 'event.json')

        def snapshot():
            with open(path) as fh:
                return fh.read(), os.stat(path).st_mtime_ns

        before = snapshot()
        for sid in ('me', 'other'):
            self.run_rc('mine', sid=sid)
        self.assertEqual(snapshot(), before)

    def test_steps_tell_the_claimant_to_run_mine_before_sending(self):
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.event([('hard1', 'hard')])
        text = self.hook(mode='bypassPermissions')
        self.assertIn('account-switch mine', text)
        self.assertLess(text.index('account-switch mine'), text.index('«[cambio de cuenta]'))
        self.assertIn('\n1. Ejecuta ahora `~/.claude/scripts/account-switch mine`', text)
        self.assertIn('\n3. Al terminar', text)

    def test_the_steps_carry_no_list_and_no_text_so_the_only_way_to_them_is_mine(self):
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.event([('hard1', 'hard')])
        out = subprocess.run([sys.executable, SCRIPT, 'hook'], input=json.dumps({"session_id": 'claimer',
                             "permission_mode": 'bypassPermissions'}), capture_output=True, text=True,
                             env=self.env(CLAUDE_CODE_ENTRYPOINT='claude-desktop'), timeout=30)
        steps = json.loads(out.stdout)["hookSpecificOutput"]["additionalContext"]
        for leaked in ('local_hard1', '«[cambio de cuenta]', 'Tu proceso se cerró'):
            self.assertNotIn(leaked, steps)
        self.assertIn('Ejecuta ahora `~/.claude/scripts/account-switch mine`, antes de enviar nada', steps)
        self.assertIn('local_hard1', self.mine_text('claimer'))
        brief = self.run_cmd('brief', '--wait', '0')   # the scheduled task's way in: the same, nothing to act on yet
        self.assertIn('account-switch mine', brief)
        self.assertNotIn('local_hard1', brief)

    # --- the list is true at the moment it is asked: no session that already runs again ------------------------------

    def mine_out(self):
        rc, out = self.run_rc('mine', sid='me')
        self.assertEqual(rc, 0, out)
        return out

    def test_mine_leaves_out_a_session_that_ran_a_turn_since_the_switch_whatever_its_kind(self):
        # the revive task wakes the supervisors some minutes after the claim; the sender gets to them later still
        self.idle('boss')
        self.idle('rep')
        for cli in ('hard1', 'hard2', 'soft1'):
            self.transcript(cli, [user('x'), answer(LIMIT, error=True)])
        self.claimed_event(sessions=(('boss', 'watcher'), ('rep', 'tasks'), ('hard1', 'hard'), ('hard2', 'hard'),
                                     ('soft1', 'soft')))
        out = self.mine_out()
        for cli in ('boss', 'rep', 'hard1', 'hard2', 'soft1'):
            self.assertIn(f'local_{cli} ', out)
        woke = self.stamped(answer('Sigo con lo mío.'), 20)
        self.transcript('boss', [user('x'), woke])
        self.transcript('rep', [user('x'), woke])
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True), user('y'), woke])
        self.transcript('soft1', [user('x'), woke])
        out = self.mine_out()
        self.assertIn('   - local_hard2 · hard2', out)
        for cli in ('boss', 'rep', 'hard1', 'soft1'):
            self.assertNotIn(f'local_{cli} ', out)
        self.assertNotIn('vigilante', out)   # the watcher block is gone with its only session

    def test_mine_says_nothing_is_left_when_every_listed_session_already_ran_a_turn(self):
        self.idle('boss')
        self.claimed_event(sessions=(('boss', 'watcher'),))
        self.assertIn('Faltan', self.mine_out())
        self.transcript('boss', [user('x'), self.stamped(answer('Rearmo el vigilante.'), 30)])
        out = self.mine_out()
        self.assertIn('No falta ninguna: ejecuta `~/.claude/scripts/account-switch done`.', out)
        self.assertNotIn('Faltan', out)

    def test_a_refused_attempt_after_the_switch_is_not_a_turn(self):
        # the new account had no usage yet: the answer that came back is the limit error again
        self.transcript('hard1', [user('x'), self.stamped(answer(LIMIT, error=True), 20)])
        self.claimed_event(sessions=(('hard1', 'hard'),))
        self.assertIn('local_hard1 ', self.mine_out())

    def test_a_turn_from_before_the_switch_does_not_drop_a_session(self):
        self.idle('boss', ago=1800)   # the switch was 300 s ago
        self.claimed_event(sessions=(('boss', 'watcher'),))
        self.assertIn('local_boss ', self.mine_out())

    def test_a_questions_session_that_ran_a_turn_is_still_listed_by_mine(self):
        item = self.item()
        self.questions_event([item], claimed_by='me', claimed_at=time.time() - 60)
        self.transcript('box', [user('x'), self.stamped(answer('Sigo.'), 20)])
        out = self.mine_out()
        self.assertIn('local_box ', out)
        self.assertIn(item, out)

    def test_mine_leaves_out_what_was_archived_or_is_a_scheduled_run_after_the_claim(self):
        self.idle('boss')
        self.idle('rep')
        self.claimed_event(sessions=(('boss', 'watcher'), ('rep', 'tasks')))
        self.record('boss')
        self.record('rep')
        self.assertIn('local_boss ', self.mine_out())
        self.record('boss', isArchived=True)
        self.record('rep', scheduledTaskId='some-other-task')
        self.assertIn('No falta ninguna', self.mine_out())

    def test_the_claim_leaves_out_a_session_that_ran_a_turn_of_any_kind(self):
        self.idle('boss')
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True), user('y'),
                                  self.stamped(answer('Sigo con lo mío.'), 20)])
        self.event([('boss', 'watcher'), ('hard1', 'hard')], at=time.time() - 300)
        self.transcript('boss', [user('x'), self.stamped(answer('Rearmo.'), 20)])
        self.assertEqual(self.hook(mode='bypassPermissions'), '')
        self.assertTrue(self.saved_event()['done'])

    def test_ran_a_turn_since_ignores_the_limit_error_answers_only(self):
        mod = self.module()
        self.transcript('x1', [user('a'), self.stamped(answer(LIMIT, error=True), 20)])
        self.assertFalse(mod.ran_turn_since('x1', time.time() - 100))
        self.transcript('x1', [user('a'), self.stamped(answer(LIMIT, error=True), 20), self.stamped(answer('Hecho.'), 5)])
        self.assertTrue(mod.ran_turn_since('x1', time.time() - 100))
        self.assertFalse(mod.ran_turn_since('x1', time.time() - 1))

    # --- done: only the claimant closes the event -------------------------------------------------------------

    def test_done_from_another_session_leaves_the_event_open(self):
        self.claimed_event()
        rc, out = self.run_rc('done', sid='stale')
        self.assertEqual(rc, 1)
        self.assertIn('No: este aviso de cambio de cuenta es de otra sesión; no hace falta que hagas nada. '
                      'Sigue con tu tarea.', out)
        self.assertFalse(self.saved_event()['done'])

    def test_done_from_the_claimant_closes_it(self):
        for claimed_by in ('me', 'scheduled-task:me'):
            self.claimed_event(claimed_by=claimed_by)
            self.assertEqual(self.run_rc('done', sid='me')[0], 0)
            self.assertTrue(self.saved_event()['done'], claimed_by)

    def test_done_with_no_session_id_or_with_force_closes_it(self):
        self.claimed_event()
        self.assertEqual(self.run_rc('done')[0], 0)
        self.assertTrue(self.saved_event()['done'])
        self.claimed_event()
        self.assertEqual(self.run_rc('done', '--force', sid='stale')[0], 0)
        self.assertTrue(self.saved_event()['done'])

    def test_done_on_an_unclaimed_event_closes_it(self):
        self.event([('hard1', 'hard')])
        self.assertEqual(self.run_rc('done', sid='anyone')[0], 0)
        self.assertTrue(self.saved_event()['done'])

    # --- not_before: a new account with no usage cannot take the resume yet ------------------------------------------

    def test_a_hook_session_gets_nothing_while_the_account_has_no_usage(self):
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.event([('hard1', 'hard')], at=time.time() - 600, not_before=time.time() + 3600)
        self.assertEqual(self.hook(sid='bypass-one', mode='bypassPermissions'), '')
        self.assertIsNone(self.saved_event()['claimed_by'])

    def test_a_hook_session_takes_it_once_not_before_has_passed(self):
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.event([('hard1', 'hard')], at=time.time() - 600, not_before=time.time() - 60)
        self.assertIn('local_hard1', self.hook(sid='auto-one', mode='auto'))

    def test_brief_ignores_not_before_because_the_account_is_answering(self):
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.event([('hard1', 'hard')], not_before=time.time() + 3600)
        self.assertIn('local_hard1', self.with_list(self.run_cmd('brief', '--wait', '0'), '?'))
        event = self.saved_event()
        self.assertTrue(event['claimed_by'].startswith('scheduled-task:'))
        self.assertIsNone(event['not_before'], 'the recorded limit is over once the task runs')

    def test_the_event_ages_from_not_before(self):
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.event([('hard1', 'hard')], at=time.time() - 8 * 3600, not_before=time.time() - 600)
        self.assertIn('local_hard1', self.hook(mode='bypassPermissions'))
        self.event([('hard1', 'hard')], at=time.time() - 8 * 3600, not_before=time.time() - 7 * 3600)
        self.assertEqual(self.hook(sid='other', mode='bypassPermissions'), '')

    def test_mine_counts_the_age_from_not_before(self):
        self.claimed_event(at=time.time() - 8 * 3600, not_before=time.time() - 600)
        self.assertEqual(self.run_rc('mine', sid='me')[0], 0)
        self.claimed_event(at=time.time() - 8 * 3600)
        self.assertEqual(self.run_rc('mine', sid='me')[0], 1)

    def test_brief_waits_for_a_stale_event_only_up_to_its_wait(self):
        self.event([], at=time.time() - 8 * 3600)
        self.assertIn('Nada que hacer', self.run_cmd('brief', '--wait', '0'))

    # --- release: the claimant gives the event back ---------------------------------------------------------------

    def test_release_by_the_claimant_frees_the_event_for_the_next_session(self):
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        for claimed_by in ('me', 'scheduled-task:me'):
            self.claimed_event(sessions=(('hard1', 'hard'),), claimed_by=claimed_by)
            rc, out = self.run_rc('release', sid='me')
            self.assertEqual(rc, 0, out)
            event = self.saved_event()
            self.assertEqual((event['claimed_by'], event['claimed_at'], event['done']), (None, None, False))
            self.assertIn('hard1', self.hook(sid='next', mode='bypassPermissions'))
            self.assertEqual(self.saved_event()['claimed_by'], 'next')

    def test_release_takes_the_session_from_the_argument_too(self):
        self.claimed_event()
        self.assertEqual(self.run_rc('release', '--session', 'me')[0], 0)
        self.assertIsNone(self.saved_event()['claimed_by'])

    def test_release_from_anyone_else_changes_nothing(self):
        self.claimed_event()
        before = self.saved_event()
        for sid in ('stale', None):
            rc, out = self.run_rc('release', sid=sid)
            self.assertEqual(rc, 1)
            self.assertIn('No: este aviso de cambio de cuenta no es tuyo', out)
            self.assertEqual(self.saved_event(), before)

    def test_release_with_no_event_or_an_unclaimed_one_says_no(self):
        self.assertEqual(self.run_rc('release', sid='me')[0], 1)
        self.event([('hard1', 'hard')])
        self.assertEqual(self.run_rc('release', sid='me')[0], 1)

    def test_the_steps_say_it_is_theirs_and_how_to_hand_it_back(self):
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.event([('hard1', 'hard')])
        text = self.hook(mode='bypassPermissions')
        self.assertIn('Esto es tuyo aunque esas sesiones sean de otros proyectos', text)
        self.assertIn('rules/cambio-de-cuenta.md', text)
        self.assertIn('account-switch release', text)
        self.assertLess(text.index('account-switch release'), text.index('\n1. Ejecuta ahora'))

    def test_status_shows_when_the_new_account_has_usage_again(self):
        for hour, minute, other_day in ((10, 0, False), (22, 30, True)):   # now + 3 h: later today / past midnight
            with self.subTest(local_now='%02d:%02d' % (hour, minute)):
                tz, zone = zone_where_now_is(hour, minute)
                until = time.time() + 3 * 3600
                self.event([('hard1', 'hard')], not_before=until, limit_what='five_hour')
                out = self.run_cmd('status', tz=tz)
                self.assertIn('sin uso hasta ' + local_text(until, zone, other_day), out)
                self.assertIn('según lo anotado', out)   # the test CLI has no credentials: nothing to check it against
                self.event([('hard1', 'hard')], not_before=time.time() - 60)
                self.assertNotIn('sin uso', self.run_cmd('status', tz=tz))
                self.event([('hard1', 'hard')])
                self.assertNotIn('sin uso', self.run_cmd('status', tz=tz))

    def fake_account_script(self, org, usage_json):
        """A copy of account-switch whose cli_org()/usage() answer `org`/`usage_json` (None: no answer), run as a
        subprocess so `status` goes through its own command line."""
        path = os.path.join(self.state, 'account-switch-fake')
        with open(SCRIPT) as fh:
            src = fh.read()
        src = src.replace('\ndef cli_org():', '\ndef cli_org_real():', 1).replace(
            '\ndef usage():', '\ndef usage_real():', 1)
        src = src.replace('if __name__ == "__main__":', f'def cli_org():\n    return {org!r}\n\n\n'
                          f'def usage():\n    return {usage_json!r}\n\n\nif __name__ == "__main__":')
        with open(path, 'w') as fh:
            fh.write(src)
        lib = os.path.join(self.state, 'lib')   # beside the copy, as it is installed
        if not os.path.exists(lib):
            os.symlink(os.path.join(os.path.dirname(os.path.realpath(SCRIPT)), 'lib'), lib)
        return path

    def status_with(self, org, usage_json, tz=None, **event_extra):
        until = time.time() + 3 * 3600
        self.event([('hard1', 'hard')], not_before=until, limit_what='five_hour', **event_extra)
        script = self.fake_account_script(org, usage_json)
        out = subprocess.run([sys.executable, script, 'status'], capture_output=True, text=True,
                             env=self.env(**({'TZ': tz} if tz else {})), timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout, until

    def test_status_says_the_limit_was_lifted_when_the_usage_endpoint_shows_room(self):
        out, _ = self.status_with('d', {"five_hour": {"utilization": 17, "resets_at": None}})
        self.assertIn('Cuenta nueva: el límite anotado ya no rige; el uso real de la cuenta tiene margen '
                      '(comprobado ahora)', out)
        self.assertNotIn('sin uso hasta', out)
        event = self.saved_event()
        self.assertIsNone(event['not_before'])
        self.assertIn('limit_lifted_at', event)

    def test_status_keeps_the_limit_line_when_the_usage_endpoint_confirms_it(self):
        for hour, minute, other_day in ((10, 0, False), (23, 0, True)):   # now + 2 h: later today / past midnight
            with self.subTest(local_now='%02d:%02d' % (hour, minute)):
                tz, zone = zone_where_now_is(hour, minute)
                moment = time.time() + 7200
                resets = datetime.datetime.fromtimestamp(moment, datetime.timezone.utc).isoformat()
                out, until = self.status_with('d', {"five_hour": {"utilization": 100, "resets_at": resets}}, tz=tz)
                self.assertIn('sin uso hasta ' + local_text(moment, zone, other_day), out)
                self.assertIn('(límite de 5 horas) (comprobado ahora con el uso real)', out)
                self.assertGreater(self.saved_event()['not_before'], time.time())

    def test_status_says_it_could_not_check_when_the_cli_is_in_another_organization(self):
        for hour, minute, other_day in ((10, 0, False), (22, 30, True)):   # now + 3 h: later today / past midnight
            with self.subTest(local_now='%02d:%02d' % (hour, minute)):
                tz, zone = zone_where_now_is(hour, minute)
                out, until = self.status_with('other-org', {"five_hour": {"utilization": 17}}, tz=tz)
                self.assertIn('sin uso hasta ' + local_text(until, zone, other_day), out)
                self.assertIn('según lo anotado; sin comprobar: mira get_usage antes de darlo por vigente', out)
                self.assertEqual(self.saved_event()['not_before'], until)

    def test_a_hook_session_claims_after_the_limit_was_lifted_early(self):
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.event([('hard1', 'hard')], not_before=time.time() + 3 * 3600, limit_what='five_hour')
        script = self.fake_account_script('d', {"five_hour": {"utilization": 17}})
        out = subprocess.run([sys.executable, script, 'hook'], input=json.dumps({"session_id": 'claimer',
                             "permission_mode": 'bypassPermissions'}), capture_output=True, text=True,
                             env=self.env(CLAUDE_CODE_ENTRYPOINT='claude-desktop'), timeout=30)
        self.assertIn('account-switch mine', out.stdout)
        self.assertEqual(self.saved_event()['claimed_by'], 'claimer')
        self.assertIn('local_hard1', self.mine_text('claimer'))

    def test_mine_says_nobody_claimed_it_yet_when_there_is_no_claimant(self):
        self.event([('hard1', 'hard')])
        rc, out = self.run_rc('mine', sid='me')
        self.assertEqual(rc, 1)
        self.assertIn('No: nadie lo ha reclamado todavía', out)
        self.assertNotIn('lo reclamó otra sesión', out)

    def test_after_reset_through_the_command_line_ignores_an_unknown_event(self):
        self.event([('hard1', 'hard')])
        before = self.saved_event()
        self.assertEqual(self.run_rc('after-reset', '--event', 'nope')[0], 0)
        self.assertEqual(self.saved_event(), before)

    # -- the toolkit's version: machine values from config pieces, the routines engine optional

    def config_dir(self, **pieces):
        folder = tempfile.mkdtemp(prefix='account-switch-config-')
        self.addCleanup(shutil.rmtree, folder, True)
        for name, data in pieces.items():
            with open(os.path.join(folder, f'{name}.json'), 'w') as fh:
                fh.write(data if isinstance(data, str) else json.dumps(data))
        return folder

    def arm_cwd(self, config):
        self.app_folder('acc-a', 'org-1', [])
        other = self.app_folder('acc-b', 'org-2', [])
        with open(os.path.join(self.state, 'state.json'), 'w') as fh:
            json.dump({"account": "acc-a", "org": "org-1"}, fh)
        out = subprocess.run([sys.executable, SCRIPT, 'arm'], capture_output=True, text=True, timeout=60,
                             env=self.env(CLAUDE_TOOLKIT_CONFIG_DIR=config))
        self.assertEqual(out.returncode, 0, out.stderr)
        task = next(t for t in self.tasks_in(other) if t['id'] == 'account-switch-resume')
        self.last_task = task
        return task['cwd']

    def test_the_resume_task_runs_in_the_folder_of_the_config_piece(self):
        folder = tempfile.mkdtemp(prefix='account-switch-cwd-')
        self.addCleanup(shutil.rmtree, folder, True)
        config = self.config_dir(**{'account-switch': {'task_cwd': folder, 'task_name': 'Resume after a switch'}})
        self.assertEqual(self.arm_cwd(config), folder)
        self.assertEqual(self.last_task['displayName'], 'Resume after a switch')

    def test_without_the_config_piece_or_with_a_corrupt_one_the_task_runs_in_home(self):
        home = self.env()['HOME']
        self.assertEqual(self.arm_cwd(self.config_dir()), home)
        self.assertEqual(self.arm_cwd(self.config_dir(**{'account-switch': '{broken'})), home)
        self.assertEqual(self.arm_cwd(self.config_dir(**{'account-switch': {'task_cwd': ''}})), home)

    def test_the_marker_comes_from_the_supervision_piece_like_the_gate(self):
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.event([('hard1', 'hard')], at=time.time() - 600)
        config = self.config_dir(supervision={'account_switch_marker': '[account switch]'})
        out = subprocess.run([sys.executable, SCRIPT, 'brief', '--wait', '0'], capture_output=True, text=True,
                             timeout=60, env=self.env(CLAUDE_TOOLKIT_CONFIG_DIR=config))
        self.assertEqual(out.returncode, 0, out.stderr)
        text = out.stdout + self.mine_text('?', CLAUDE_TOOLKIT_CONFIG_DIR=config)
        self.assertIn('«[account switch] ', text)
        self.assertNotIn('[cambio de cuenta]', text)

    def test_an_empty_marker_in_the_config_keeps_the_default(self):
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.event([('hard1', 'hard')], at=time.time() - 600)
        config = self.config_dir(supervision={'account_switch_marker': ''})
        out = subprocess.run([sys.executable, SCRIPT, 'brief', '--wait', '0'], capture_output=True, text=True,
                             timeout=60, env=self.env(CLAUDE_TOOLKIT_CONFIG_DIR=config))
        self.assertIn('«[cambio de cuenta] ', out.stdout + self.mine_text('?', CLAUDE_TOOLKIT_CONFIG_DIR=config))

    # --- sessions that hold a supervision role and lost their background watcher ------------------------------------

    def lock(self, key='demo', ago=60, **fields):
        """A supervisor lock file with a heartbeat `ago` seconds old (ISO time with offset, like supervisor-lock)."""
        beat = (datetime.datetime.now().astimezone() - datetime.timedelta(seconds=ago)).isoformat(timespec='seconds')
        os.makedirs(os.path.join(self.locks_home, 'locks'), exist_ok=True)
        with open(os.path.join(self.locks_home, 'locks', key + '.json'), 'w') as fh:
            json.dump(dict({'key': key, 'project': 'demo', 'state': 'running', 'heartbeat': beat}, **fields), fh)

    def record(self, cli, **extra):
        """The app's record of the session local_<cli> in the active account folder."""
        folder = self.app_folder('c', 'd')
        with open(os.path.join(folder, f'local_{cli}.json'), 'w') as fh:
            json.dump(dict({'sessionId': f'local_{cli}', 'cliSessionId': cli, 'title': cli, 'cwd': '/work/demo',
                            'lastActivityAt': time.time() * 1000}, **extra), fh)
        return folder

    @staticmethod
    def stamped(entry, ago):
        stamp = time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(time.time() - ago)) + '.123Z'
        return dict(entry, timestamp=stamp)

    def idle(self, cli, ago=1800):
        """A session idle between turns: it answered, and nothing came after."""
        self.transcript(cli, [user('x'), self.stamped(answer('Vigilo en segundo plano.'), ago)])

    def selected(self, folder, paused=(), own=None):
        loader = importlib.machinery.SourceFileLoader('account_switch_watchers', SCRIPT)
        mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        with mock.patch.dict(os.environ, self.env()):
            loader.exec_module(mod)
            with mock.patch.object(mod, 'paused_project', lambda cwd: cwd in paused):
                return {s['sessionId']: s['kind'] for s in mod.stopped_sessions(folder, own)}

    def test_an_idle_lock_owner_and_closer_are_selected_as_watchers_but_an_ordinary_session_is_not(self):
        for cli in ('boss', 'closer', 'worker'):
            self.idle(cli)
            folder = self.record(cli)
        self.lock(session_id='local_boss', closer='local_closer')
        self.assertEqual(self.selected(folder), {'local_boss': 'watcher', 'local_closer': 'watcher'})

    def test_a_leftover_helper_is_not_resumed_in_any_kind_where_its_role_is_off(self):
        weak = mock.patch.dict(os.environ, TOOLKIT_MACHINE_RAM_GIB='15.3', TOOLKIT_MACHINE_THREADS='8')
        self.idle('boss')
        self.idle('closer')
        self.record('boss')
        folder = self.record('closer')
        self.lock(session_id='local_boss', closer='local_closer')
        with weak:
            self.assertEqual(self.selected(folder), {'local_boss': 'watcher'})
        self.transcript('closer', [user('x'), answer(LIMIT, error=True)])
        for role in ('closer', 'reports'):
            self.lock(session_id='local_boss', **{role: 'local_closer'})
            self.assertEqual(self.selected(folder), {'local_boss': 'watcher', 'local_closer': 'hard'})
            with weak:
                self.assertEqual(self.selected(folder), {'local_boss': 'watcher'})

    def test_a_watcher_quiet_for_hours_is_still_selected_while_its_heartbeat_is_fresh(self):
        self.idle('boss', ago=9 * 3600)
        folder = self.record('boss', lastActivityAt=(time.time() - 9 * 3600) * 1000)
        self.record('worker', lastActivityAt=(time.time() - 9 * 3600) * 1000)
        self.lock(session_id='local_boss', ago=120)
        self.assertEqual(self.selected(folder), {'local_boss': 'watcher'})

    def test_a_supervisor_is_selected_however_old_its_heartbeat_and_a_closer_only_while_it_beats(self):
        for cli in ('boss', 'closer'):
            self.idle(cli, ago=9 * 3600)
            folder = self.record(cli, lastActivityAt=(time.time() - 9 * 3600) * 1000)
        for beat in ({'ago': 7 * 3600}, {'ago': 9 * 24 * 3600}, {'heartbeat': 'yesterday'}, {'heartbeat': None}):
            with self.subTest(beat=beat):
                self.lock(session_id='local_boss', closer='local_closer', **beat)
                self.assertEqual(self.selected(folder), {'local_boss': 'watcher'})

    def test_a_lock_without_a_readable_heartbeat_selects_nothing(self):
        """Beside its supervisor, which needs no heartbeat."""
        self.idle('closer')
        folder = self.record('closer')
        self.lock(session_id='local_boss', closer='local_closer', heartbeat='yesterday')
        self.assertEqual(self.selected(folder), {})
        self.lock(session_id='local_boss', closer='local_closer', heartbeat=None)
        self.assertEqual(self.selected(folder), {})

    def test_a_stale_heartbeat_an_archived_or_own_session_are_left_out_but_a_paused_watcher_is_not(self):
        self.idle('closer')
        folder = self.record('closer')
        self.lock(session_id='local_other', closer='local_closer', ago=7 * 3600)
        self.assertEqual(self.selected(folder), {})   # only its supervisor comes back however stale it is
        self.idle('boss')
        folder = self.record('boss')
        self.lock(session_id='local_boss', ago=60)
        self.assertEqual(self.selected(folder), {'local_boss': 'watcher'})
        # 2026-12-10: a paused supervisor keeps its watcher armed (sleeping), and the switch killed it
        self.assertEqual(self.selected(folder, paused=('/work/demo',)), {'local_boss': 'watcher'})
        self.assertEqual(self.selected(folder, own='local_boss'), {})
        folder = self.record('boss', isArchived=True)
        self.assertEqual(self.selected(folder), {})
        folder = self.record('boss', scheduledTaskId='account-switch-resume')
        self.assertEqual(self.selected(folder), {})

    def test_a_hard_or_soft_cut_keeps_its_kind_over_watcher(self):
        self.transcript('boss', [user('x'), answer(LIMIT, error=True)])
        self.transcript('closer', [user('x'), answer('Lanzo los tests.'), user('[tool_result]')])
        self.record('boss')
        folder = self.record('closer')
        self.lock(session_id='local_boss', closer='local_closer')
        self.assertEqual(self.selected(folder), {'local_boss': 'hard', 'local_closer': 'soft'})

    def test_a_session_left_on_a_limit_error_is_listed_however_long_before_the_switch(self):
        # a weekly limit leaves sessions cut for days: the age window of ordinary sessions must not drop them
        day = 24 * 3600
        entries = {'boss': (answer(LIMIT, error=True), 29 * 3600),     # its watcher died long ago: no fresh lock
                   'closer': (answer(LIMIT, error=True), 29 * 3600),   # a fresh lock: still "hard", not "watcher"
                   'worker': (answer(LIMIT, error=True), 3 * day),
                   'ancient': (answer(LIMIT, error=True), 8 * day),    # older than the longest usage window
                   'ended': (answer('Listo.'), 29 * 3600),
                   'quoted': (answer('Hit your weekly limit es el texto del error.'), 29 * 3600),
                   'broke': (answer('API Error: 500', error=True), 29 * 3600)}
        for cli, (entry, ago) in entries.items():
            self.transcript(cli, [user('x'), self.stamped(entry, ago)], age=ago)
            folder = self.record(cli, lastActivityAt=(time.time() - ago) * 1000)
        self.lock(session_id='local_boss', ago=29 * 3600, closer='local_nobody')
        self.lock(key='other', session_id='local_closer')
        self.assertEqual(self.selected(folder), {'local_boss': 'hard', 'local_closer': 'hard', 'local_worker': 'hard'})

    def test_a_paused_project_keeps_its_cut_sessions_and_its_watcher_marked(self):
        # 2026-12-10, his order: every project, every session. A paused project only runs his own orders, so a session
        # of it cut mid-turn is listed (marked paused), and so is its supervisor idle on the watcher the switch killed.
        self.idle('boss')
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.transcript('soft1', [user('x'), answer('Lanzo los tests.'), user('[tool_result]')])
        self.record('boss')
        self.record('hard1')
        folder = self.record('soft1')
        self.lock(session_id='local_boss')
        rows = {s['sessionId']: s for s in self.module_rows(folder, paused=('/work/demo',))}
        self.assertEqual({k: (v['kind'], v.get('paused')) for k, v in rows.items()},
                         {'local_boss': ('watcher', True), 'local_hard1': ('hard', True), 'local_soft1': ('soft', True)})
        rows = {s['sessionId']: s for s in self.module_rows(folder)}
        self.assertEqual({k: (v['kind'], v.get('paused')) for k, v in rows.items()},
                         {'local_boss': ('watcher', None), 'local_hard1': ('hard', None), 'local_soft1': ('soft', None)})

    def module_rows(self, folder, paused=()):
        loader = importlib.machinery.SourceFileLoader('account_switch_paused_rows', SCRIPT)
        mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        with mock.patch.dict(os.environ, self.env()):
            loader.exec_module(mod)
            with mock.patch.object(mod, 'paused_project', lambda cwd: cwd in paused):
                return mod.stopped_sessions(folder)

    def test_a_paused_session_gets_its_own_text_with_the_pause_note(self):
        mod = self.module()
        rows = [{'sessionId': 'local_a', 'cliSessionId': 'a', 'title': 'a', 'kind': 'soft'},
                {'sessionId': 'local_b', 'cliSessionId': 'b', 'title': 'b', 'kind': 'hard', 'paused': True},
                {'sessionId': 'local_c', 'cliSessionId': 'c', 'title': 'c', 'kind': 'tasks', 'paused': True},
                {'sessionId': 'local_d', 'cliSessionId': 'd', 'title': 'd', 'kind': 'watcher'},
                {'sessionId': 'local_e', 'cliSessionId': 'e', 'title': 'e', 'kind': 'watcher', 'paused': True}]
        lines = mod.send_blocks(rows)
        self.assertEqual(self.sent_text(lines, 'local_d'), mod.supervisor_text())
        self.assertEqual(self.sent_text(lines, 'local_e'), mod.watcher_text() + mod.PAUSED_WATCHER_NOTE)
        self.assertEqual(self.sent_text(lines, 'local_a'), mod.resume_text())
        self.assertEqual(self.sent_text(lines, 'local_b'), mod.resume_text() + mod.PAUSED_NOTE)
        self.assertEqual(self.sent_text(lines, 'local_c'), mod.tasks_text() + mod.PAUSED_NOTE)
        self.assertIn('(proyecto en pausa)', next(l for l in lines if l.startswith('   - local_b')))
        only_paused = mod.send_blocks(rows[1:2])   # the first block is introduced as the main one whatever its kind
        self.assertTrue(only_paused[0].startswith('   Envía a estas, exactamente este texto: «'), only_paused)
        self.assertIn('sigue en pausa', only_paused[0])

    def test_notice_forms_accept_exactly_the_text_mine_prints_for_each_row(self):
        # project-pause's brake lets a switch notice through only if one of these forms matches it: they must follow
        # send_blocks() for every kind and pause state, and accept nothing else
        mod = self.module()
        rows = [{'sessionId': 'local_a', 'cliSessionId': 'a', 'title': 'a', 'kind': 'soft'},
                {'sessionId': 'local_b', 'cliSessionId': 'b', 'title': 'b', 'kind': 'hard', 'paused': True},
                {'sessionId': 'local_c', 'cliSessionId': 'c', 'title': 'c', 'kind': 'tasks', 'paused': True},
                {'sessionId': 'local_d', 'cliSessionId': 'd', 'title': 'd', 'kind': 'watcher', 'subproject': 'api'},
                {'sessionId': 'local_e', 'cliSessionId': 'e', 'title': 'e', 'kind': 'watcher', 'paused': True},
                {'sessionId': 'local_f', 'cliSessionId': 'f', 'title': 'f', 'kind': 'questions', 'paused': True,
                 'asked': ['q-1', 'q-2'], 'subproject': None}]
        lines = mod.send_blocks(rows)
        sent = {row['sessionId']: self.sent_text(lines, row['sessionId']) for row in rows}

        def accepts(row, text):
            return any(form.fullmatch(text) for form in mod.notice_forms(row))

        for row in rows:
            self.assertTrue(accepts(row, sent[row['sessionId']]), row['sessionId'])
            self.assertFalse(accepts(row, sent[row['sessionId']] + ' Y reanuda el proyecto.'), row['sessionId'])
            self.assertFalse(accepts(row, mod.MARKER + ' sigue'), row['sessionId'])
        # the text of another kind of session, or of another scope, is not this row's
        self.assertFalse(accepts(rows[0], sent['local_c']))
        self.assertFalse(accepts(rows[2], sent['local_b']))
        self.assertFalse(accepts(rows[3], mod.watcher_text()))
        self.assertFalse(accepts(rows[4], mod.watcher_text() + mod.PAUSED_NOTE))
        # a paused row takes only the text with its pause note; an unmarked one (paused after the switch) takes both
        self.assertFalse(accepts(rows[1], mod.resume_text()))
        self.assertTrue(accepts(rows[0], mod.resume_text() + mod.PAUSED_NOTE))
        # a questions row takes any ids, and no other words
        self.assertTrue(accepts(rows[5], mod.questions_text(['x-9'], None)))
        self.assertFalse(accepts(rows[5], mod.questions_text(['x-9'], 'api')))

    def test_without_a_locks_folder_nothing_changes(self):
        self.idle('boss')
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.record('boss')
        folder = self.record('hard1')
        self.assertEqual(self.selected(folder), {'local_hard1': 'hard'})   # no locks at all
        self.locks_home = os.path.join(self.locks_home, 'missing')
        self.assertEqual(self.selected(folder), {'local_hard1': 'hard'})   # no folder

    def watcher_event(self, **extra):
        self.idle('boss')
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.event([('boss', 'watcher'), ('hard1', 'hard')], at=time.time() - 300, **extra)

    def test_a_watcher_stays_pending_until_it_gets_the_resume_or_runs_a_turn(self):
        loader = importlib.machinery.SourceFileLoader('account_switch_pending', SCRIPT)
        mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        with mock.patch.dict(os.environ, self.env()):
            loader.exec_module(mod)
        kinds = lambda: {s['cliSessionId']: s['kind'] for s in mod.pending_sessions(self.saved_event())}
        self.watcher_event()
        self.assertEqual(kinds(), {'boss': 'watcher', 'hard1': 'hard'})
        # a turn from before the switch does not count
        self.assertEqual(kinds(), {'boss': 'watcher', 'hard1': 'hard'})
        # it received the resume and answered
        self.transcript('boss', [user('x'), *self.told()])
        self.assertEqual(kinds(), {'hard1': 'hard'})
        # it ran a turn after the switch (the app woke it by itself)
        self.transcript('boss', [user('x'), self.stamped(answer('Rearmo el vigilante.'), 100)])
        self.assertEqual(kinds(), {'hard1': 'hard'})

    def test_claim_keeps_the_watchers_in_the_event_and_the_message_carries_the_marker(self):
        self.watcher_event()
        text = self.hook(mode='bypassPermissions')
        self.assertEqual({s['cliSessionId']: s['kind'] for s in self.saved_event()['sessions']},
                         {'boss': 'watcher', 'hard1': 'hard'})
        self.assertIn('local_boss', text)
        self.assertIn('vigilante', text)
        self.assertIn('supervisor-lock wait', text)
        self.assertIn('wait-closer', text)
        lines = text.splitlines()
        plain = next(i for i, l in enumerate(lines) if l.startswith('   Envía a estas'))
        other = next(i for i, l in enumerate(lines) if l.startswith('   Y a estas otras'))
        self.assertLess(plain, other)
        self.assertIn('«[cambio de cuenta] ', lines[plain])
        self.assertIn('«[cambio de cuenta] ', lines[other])
        self.assertNotIn('vigilante en segundo plano', lines[plain])
        self.assertIn('vigilante en segundo plano', lines[other])
        self.assertTrue(lines[plain + 1].startswith('   - local_hard1'))
        self.assertTrue(lines[other + 1].startswith('   - local_boss'))

    def test_only_watchers_get_one_block_with_the_watcher_text(self):
        self.idle('boss')
        self.event([('boss', 'watcher')], at=time.time() - 300)
        text = self.hook(mode='bypassPermissions')
        self.assertEqual(text.count('«[cambio de cuenta] '), 1)
        self.assertIn('vigilante en segundo plano', text)
        self.assertNotIn('Y a estas otras', text)

    def test_a_watcher_that_ran_a_turn_since_the_switch_is_not_resumed(self):
        self.transcript('boss', [user('x'), self.stamped(answer('Rearmo el vigilante.'), 100)])
        self.event([('boss', 'watcher')], at=time.time() - 300)
        self.assertEqual(self.hook(mode='bypassPermissions'), '')
        self.assertTrue(self.saved_event()['done'])

    def test_mine_and_status_show_which_sessions_are_watchers(self):
        self.watcher_event(claimed_by='me', claimed_at=time.time() - 60)
        rc, out = self.run_rc('mine', sid='me')
        self.assertEqual(rc, 0, out)
        self.assertIn('local_boss · boss (vigilante', out)
        self.assertNotIn('local_hard1 · hard1 (vigilante', out)
        rc, out = self.run_rc('status')
        self.assertIn('watcher  local_boss', out)
        self.assertIn('hard     local_hard1', out)

    # --- idle sessions whose background tasks the account switch killed (kind "tasks") ------------------------------

    def app_log_lines(self, *rows, mode='a'):
        """Lines of the app's log, as it writes them (local time): rows are (local session id, seconds ago, live tasks)."""
        with open(self.app_log, mode) as fh:
            fh.write('2026-12-03 03:13:40 [info] [CCD] Session local_unrelated started\n')
            for local, ago, count in rows:
                stamp = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(time.time() - ago))
                fh.write(f'{stamp} [info] [CCD] Session {local} torn down with {count} live task(s) \u2014 '
                         'settling as stopped (exited)\n')

    def tasks_scene(self, **record):
        """An idle, non-supervisor session `rep` that the switch (a minute ago) left with a dead wait; its event is empty."""
        self.idle('rep', ago=1800)
        folder = self.record('rep', **record)
        self.event([], at=time.time() - 60)
        return folder

    def refreshed(self, paused=()):
        mod = self.module()
        event = self.saved_event()
        with mock.patch.object(mod, 'paused_project', lambda cwd: cwd in paused):
            mod.refresh_tasks(event)
        return {s['sessionId']: s['kind'] for s in event['sessions']}

    def test_an_idle_session_the_app_closed_with_live_tasks_is_listed_when_the_list_is_served(self):
        self.tasks_scene()
        self.app_log_lines(('local_rep', 55, 2))   # the app wrote it after `detect` had saved the event
        text = self.hook(mode='bypassPermissions')
        self.assertEqual({s['sessionId']: s['kind'] for s in self.saved_event()['sessions']}, {'local_rep': 'tasks'})
        lines = text.splitlines()
        self.assertEqual(self.sent_text(lines, 'local_rep'), self.module().tasks_text())
        self.assertIn('tareas en segundo plano', next(l for l in lines if l.startswith('   - local_rep')))

    def test_a_late_log_line_is_found_by_mine_and_status_and_persisted_for_a_second_claimer(self):
        self.tasks_scene()
        self.event([], at=time.time() - 60, claimed_by='me', claimed_at=time.time() - 30)
        rc, out = self.run_rc('mine', sid='me')
        self.assertEqual((rc, 'local_rep' in out), (0, False), out)
        self.app_log_lines(('local_rep', 50, 1))
        rc, out = self.run_rc('mine', sid='me')
        self.assertEqual(rc, 0, out)
        self.assertIn('local_rep · rep (no se cortó', out)
        self.assertIn(f'«{self.module().tasks_text()}»', out)
        self.assertEqual({s['sessionId']: s['kind'] for s in self.saved_event()['sessions']}, {'local_rep': 'tasks'})
        rc, out = self.run_rc('status')
        self.assertIn('tasks    local_rep', out)
        rc, out = self.run_rc('mine', sid='another')
        self.assertEqual(rc, 1, out)   # not the claimant: it reads and writes nothing

    def test_status_alone_also_finds_it_and_a_done_event_is_not_touched(self):
        self.tasks_scene()
        self.app_log_lines(('local_rep', 50, 3))
        self.assertIn('tasks    local_rep', self.run_cmd('status'))
        data = self.saved_event()
        data.update(done=True, sessions=[])
        with open(os.path.join(self.state, 'event.json'), 'w') as fh:
            json.dump(data, fh)
        self.run_cmd('status')
        self.assertEqual(self.saved_event()['sessions'], [])

    def test_tasks_stay_out_without_a_log_or_with_a_line_outside_the_window_or_without_live_tasks(self):
        self.tasks_scene()
        self.assertEqual(self.refreshed(), {})   # no log file
        self.app_log_lines(('local_rep', 400, 2))   # before the switch minus the lag allowed
        self.assertEqual(self.refreshed(), {})
        self.app_log_lines(('local_rep', -1800, 2), mode='w')   # half an hour after: an app restart, not the switch
        self.assertEqual(self.refreshed(), {})
        self.app_log_lines(('local_rep', 55, 0), mode='w')   # closed with nothing running
        self.assertEqual(self.refreshed(), {})
        self.app_log_lines(('local_rep', 55, 2), mode='w')
        self.assertEqual(self.refreshed(), {'local_rep': 'tasks'})
        with open(self.app_log, 'w') as fh:   # not the app's format, or not text at all
            fh.write('Session local_rep torn down\n\x00\xff garbage\n')
        self.assertEqual(self.refreshed(), {})
        os.makedirs(self.app_log + '.d')
        self.app_log = self.app_log + '.d'   # unreadable: a directory
        self.assertEqual(self.refreshed(), {})

    def test_a_line_slightly_before_the_event_still_counts(self):
        self.tasks_scene()
        self.app_log_lines(('local_rep', 100, 1))   # detect ran 40 s after the app closed the session
        self.assertEqual(self.refreshed(), {'local_rep': 'tasks'})

    def test_tasks_keep_a_paused_session_marked_and_leave_out_archived_resume_task_and_own_sessions(self):
        folder = self.tasks_scene()
        self.app_log_lines(('local_rep', 55, 2))
        mod, event = self.module(), self.saved_event()
        with mock.patch.object(mod, 'paused_project', lambda cwd: cwd == '/work/demo'):
            mod.refresh_tasks(event)
        self.assertEqual([(s['sessionId'], s['kind'], s.get('paused')) for s in event['sessions']],
                         [('local_rep', 'tasks', True)])   # 2026-12-10: what died ran on his order
        self.record('rep', isArchived=True)
        self.assertEqual(self.refreshed(), {})
        self.record('rep', scheduledTaskId='account-switch-resume')
        self.assertEqual(self.refreshed(), {})
        self.record('rep')
        mod, event = self.module(), self.saved_event()
        mod.refresh_tasks(event, own_cli='rep')
        self.assertEqual(event['sessions'], [])
        self.assertEqual(self.refreshed(), {'local_rep': 'tasks'})
        self.assertTrue(folder)

    def test_a_session_with_another_kind_keeps_it(self):
        self.idle('boss')
        self.record('boss')
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.record('hard1')
        self.event([('boss', 'watcher'), ('hard1', 'hard')], at=time.time() - 60)
        self.app_log_lines(('local_boss', 55, 2), ('local_hard1', 55, 1))
        self.assertEqual(self.refreshed(), {'local_boss': 'watcher', 'local_hard1': 'hard'})

    def test_a_tasks_session_is_dropped_once_it_ran_a_turn_or_holds_the_resume(self):
        self.tasks_scene()
        self.app_log_lines(('local_rep', 55, 2))
        self.transcript('rep', [user('x'), *self.told()])
        self.assertEqual(self.refreshed(), {})
        self.transcript('rep', [user('x'), self.stamped(answer('Relanzo la espera.'), 30)])
        self.assertEqual(self.refreshed(), {})
        self.transcript('rep', [user('x'), self.stamped(answer('Vigilo en segundo plano.'), 1800)])
        mod = self.module()
        event = self.saved_event()
        mod.refresh_tasks(event)
        self.assertEqual([s['kind'] for s in mod.pending_sessions(event)], ['tasks'])
        self.transcript('rep', [user('x'), self.stamped(answer('Relanzo la espera.'), 30)])
        self.assertEqual(mod.pending_sessions(event), [])
        self.transcript('rep', [user('x'), *self.told()])
        self.assertEqual(mod.pending_sessions(event), [])

    def test_a_tasks_session_that_already_ran_a_turn_is_not_resumed_at_claim(self):
        self.tasks_scene()
        self.app_log_lines(('local_rep', 55, 2))
        self.transcript('rep', [user('x'), self.stamped(answer('Relanzo la espera.'), 30)])
        self.assertEqual(self.hook(mode='bypassPermissions'), '')
        self.assertTrue(self.saved_event()['done'])

    def test_the_app_log_path_follows_the_apps_config_folder_by_default(self):
        mod = self.module()
        self.assertEqual(mod.APP_LOG, self.app_log)
        with mock.patch.dict(os.environ, {k: v for k, v in self.env().items() if k != 'ACCOUNT_SWITCH_APP_LOG'}):
            loader = importlib.machinery.SourceFileLoader('account_switch_default_log', SCRIPT)
            other = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
            loader.exec_module(other)
        self.assertEqual(other.APP_LOG, os.path.join(os.path.dirname(self.app), 'logs', 'main.log'))

    def test_every_resume_text_says_the_background_tasks_died_and_what_to_check(self):
        mod = self.module()
        texts = {'resume': mod.resume_text(), 'watcher': mod.watcher_text(), 'scoped': mod.watcher_text('app-web'),
                 'tasks': mod.tasks_text()}
        for kind, text in texts.items():
            self.assertTrue(text.startswith('[cambio de cuenta] '), kind)
            self.assertNotIn('\n', text, kind)
            for part in ('comandos, esperas, monitores y subagentes', 'comprueba qué estaba en vuelo',
                         'relanza las esperas que aún necesites', '`~/.claude/scripts/heavy-job jobs`',
                         '`~/.claude/scripts/cloud-tests status`', 'el estado de tus ramas',
                         'relanza o continúa los subagentes que se cortaron', 'sin preguntar si continuar'):
                self.assertIn(part, text, kind)
            self.assertNotIn('sin repetir lo hecho', text, kind)
            self.assertIn('No rehagas lo que ya esté comprobadamente terminado', text, kind)
        self.assertIn('se quedó sin uso', texts['resume'])
        self.assertNotIn('vigilante en segundo plano', texts['resume'])
        self.assertIn('vigilante en segundo plano', texts['watcher'])
        self.assertIn('`supervisor-lock wait …`', texts['watcher'])
        self.assertIn('`wait-closer --subproject app-web`', texts['scoped'])
        self.assertNotIn('vigilante', texts['tasks'])
        self.assertNotIn('se quedó sin uso', texts['tasks'])
        self.assertIsNone(mod.LIMIT_TEXT.search(texts['tasks']))
        self.assertEqual(mod.MARKER, '[cambio de cuenta]')

    def test_a_resume_text_names_only_the_scripts_installed_next_to_it(self):
        # heavy-job and cloud-tests belong to other modules: a machine without them is not sent to commands it lacks
        mod = self.module()
        with tempfile.TemporaryDirectory() as alone:
            with mock.patch.object(mod, 'SELF', os.path.join(alone, 'account-switch')):
                for text in (mod.resume_text(), mod.watcher_text(), mod.tasks_text()):
                    self.assertNotIn('heavy-job', text)
                    self.assertNotIn('cloud-tests', text)
                    self.assertIn('relanza las esperas que aún necesites, el estado de tus ramas, y relanza o continúa',
                                  text)
                open(os.path.join(alone, 'cloud-tests'), 'w').close()
                self.assertIn('`~/.claude/scripts/cloud-tests status`', mod.tasks_text())
                self.assertNotIn('heavy-job', mod.tasks_text())


    # --- the questions session of a supervision, with questions nobody answered -------------------------------------

    def ask(self, *args):
        out = subprocess.run([sys.executable, ASK_QUEUE, *args], capture_output=True, text=True, env=self.env(),
                             timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout.strip()

    def project(self, name='demo'):
        path = os.path.join(self.home, name)
        os.makedirs(path, exist_ok=True)
        return os.path.realpath(path)

    def item(self, to='local_box', project='demo', question=None, status='asked'):
        """A real queue item of `project`, asked to `to`, then left as `status`. Returns its id."""
        question = question or f'{project} {to} {status} {time.time()}'
        item = self.ask('add', '--project', self.project(project), '--question', question, '--default', 'No',
                        '--why', 'w', '--blocks', 'b')
        if status != 'open':
            sign_stored(self.queue, 'datum')     # only an item with a reason and a signature may be marked as asked
            self.ask('asked', item, '--to', to)
        if status == 'answered':
            self.assertEqual(he_answers(self.env(), item, 'si').returncode, 0)
        if status == 'closed':
            self.ask('close', item)
        return item

    def queue_file(self, project='demo'):
        found = [n for n in os.listdir(self.queue) if n.startswith(project + '-') and n.endswith('.jsonl')]
        self.assertEqual(len(found), 1, found)
        return os.path.join(self.queue, found[0])

    def module(self):
        loader = importlib.machinery.SourceFileLoader('account_switch_questions', SCRIPT)
        mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        with mock.patch.dict(os.environ, self.env()):
            loader.exec_module(mod)
        return mod

    def read_queue(self, mod):
        with mock.patch.dict(os.environ, self.env()):
            return mod.queue_items()

    def script_file(self, name, body):
        path = os.path.join(self.home, name)
        with open(path, 'w') as fh:
            fh.write(body)
        return path

    def broken_queues(self):
        """The ways the whole queue cannot be read: no script, a failing one, output that is not a JSON list."""
        return (os.path.join(self.home, 'missing'),
                self.script_file('fails', 'raise SystemExit(3)\n'),
                self.script_file('noise', 'print("not json")\n'),
                self.script_file('object', 'print("{}")\n'))

    def test_asked_reader_returns_the_items_of_every_status_by_id(self):
        mod = self.module()
        ids = {status: self.item(status=status) for status in ('open', 'asked', 'answered', 'closed')}
        found = self.read_queue(mod)
        self.assertEqual({found[i]['status']: i for i in found}, ids)
        self.assertEqual(found[ids['asked']]['asked_to'], 'local_box')

    def test_asked_reader_gives_nothing_when_the_queue_cannot_be_read_and_never_raises(self):
        self.item()
        for broken in self.broken_queues():
            self.queue_bin = broken
            self.assertEqual(self.read_queue(self.module()), {}, broken)

    def test_asked_reader_keeps_the_other_projects_when_one_queue_file_breaks_the_listing(self):
        mod = self.module()
        mine = self.item(project='demo')
        other = self.item(project='other')
        self.lock(key='demo', mailbox='local_box', checkout=self.project('demo'))
        self.lock(key='other', mailbox='local_other', checkout=self.project('other'))
        broken = self.queue_file('demo')      # a file that cannot be opened at all
        os.remove(broken)
        os.mkdir(broken)
        self.assertEqual(set(self.read_queue(mod)), {other})
        self.assertNotIn(mine, self.read_queue(mod))


    def rows(self, folder, paused=(), own=None):
        """{session id: row} of stopped_sessions, with the queue and the locks of this test."""
        mod = self.module()
        with mock.patch.dict(os.environ, self.env()), \
                mock.patch.object(mod, 'paused_project', lambda cwd: cwd in paused):
            found = mod.stopped_sessions(folder, own)
        self.assertEqual(len(found), len({s['sessionId'] for s in found}), 'a session is listed once')
        return {s['sessionId']: s for s in found}

    def dialog_open(self, cli, ago=9 * 3600):
        """A session waiting inside a question dialog: a tool call with no result."""
        call = {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": "toolu_1", "name": "AskUserQuestion", "input": {}}]}}
        self.transcript(cli, [user('x'), self.stamped(call, ago)], age=ago)

    def box(self, cli='box', quiet=False):
        """The record of the session local_<cli>, idle for 30 minutes (quiet: for 9 hours)."""
        self.idle(cli)
        extra = {'lastActivityAt': (time.time() - 9 * 3600) * 1000} if quiet else {}
        return self.record(cli, **extra)

    def demo_lock(self, key='demo', mailbox='local_box', **fields):
        self.lock(key=key, mailbox=mailbox, checkout=self.project(key), **fields)

    def test_questions_selection_lists_a_dialog_open_and_quiet_for_hours(self):
        self.dialog_open('box')
        folder = self.record('box', lastActivityAt=(time.time() - 9 * 3600) * 1000)
        self.demo_lock()
        item = self.item()
        row = self.rows(folder)['local_box']
        self.assertEqual((row['kind'], row['asked']), ('questions', [item]))

    def test_questions_selection_wins_over_a_cut_by_the_limit(self):
        self.transcript('box', [user('x'), answer(LIMIT, error=True)])
        folder = self.record('box')
        self.demo_lock()
        item = self.item(to='box')   # addressed by its CLI id
        row = self.rows(folder)['local_box']
        self.assertEqual((row['kind'], row['asked']), ('questions', [item]))

    def test_questions_selection_gives_no_row_when_nothing_is_asked_to_it(self):
        folder = self.box()
        self.demo_lock()
        self.assertEqual(self.rows(folder), {})   # no item at all
        self.item(status='open')
        self.item(to='local_elsewhere')
        self.assertEqual(self.rows(folder), {})

    def test_questions_selection_gives_no_row_for_answered_or_dismissed_items(self):
        folder = self.box()
        self.demo_lock()
        self.item(status='answered')
        self.item(status='closed')
        self.assertEqual(self.rows(folder), {})

    def test_questions_selection_gives_one_row_per_project(self):
        self.box('box')
        folder = self.box('other')
        self.demo_lock()
        self.demo_lock(key='second', mailbox='local_other')
        mine, theirs = self.item(), self.item(to='local_other', project='second')
        self.assertEqual({k: (v['kind'], v['asked']) for k, v in self.rows(folder).items()},
                         {'local_box': ('questions', [mine]), 'local_other': ('questions', [theirs])})

    def test_questions_selection_lists_a_mailbox_of_two_locks_once_with_both_ids(self):
        folder = self.box()
        self.demo_lock()
        self.demo_lock(key='second')
        ids = {self.item(), self.item(project='second')}
        rows = self.rows(folder)
        self.assertEqual(list(rows), ['local_box'])
        self.assertEqual(set(rows['local_box']['asked']), ids)

    def test_questions_selection_keeps_the_exclusions_and_drops_a_stale_lock(self):
        folder = self.box(quiet=True)
        self.item()
        self.demo_lock(ago=25 * 3600)
        self.assertEqual(self.rows(folder), {})
        self.demo_lock(heartbeat='yesterday')
        self.assertEqual(self.rows(folder), {})
        self.demo_lock(ago=20 * 3600)
        self.assertEqual(self.rows(folder)['local_box']['kind'], 'questions')
        paused = self.rows(folder, paused=('/work/demo',))['local_box']   # 2026-12-10: its lost dialog comes back too
        self.assertEqual((paused['kind'], paused.get('paused')), ('questions', True))
        self.assertEqual(self.rows(folder, own='local_box'), {})
        self.assertEqual(self.rows(self.record('box', isArchived=True)), {})
        self.assertEqual(self.rows(self.record('box', scheduledTaskId='account-switch-resume')), {})

    def test_questions_selection_leaves_the_rest_as_before_when_the_queue_cannot_be_read(self):
        self.box('box')
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        folder = self.record('hard1')
        self.demo_lock()
        self.item()
        for broken in self.broken_queues():
            self.queue_bin = broken
            self.assertEqual({k: v['kind'] for k, v in self.rows(folder).items()}, {'local_hard1': 'hard'}, broken)

    def test_questions_selection_survives_a_corrupt_queue_of_another_project(self):
        self.box('box')
        self.box('other')
        self.box('boss')
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        folder = self.record('hard1')
        self.demo_lock(session_id='local_boss')
        self.demo_lock(key='second', mailbox='local_other')
        self.item()
        theirs = self.item(to='local_other', project='second')
        broken = self.queue_file('demo')      # a file that cannot be opened at all
        os.remove(broken)
        os.mkdir(broken)
        rows = self.rows(folder)
        self.assertEqual({k: v['kind'] for k, v in rows.items()},
                         {'local_boss': 'watcher', 'local_hard1': 'hard', 'local_other': 'questions'})
        self.assertEqual(rows['local_other']['asked'], [theirs])

    def test_questions_selection_leaves_an_owner_or_closer_as_it_was(self):
        self.box('boss')
        folder = self.box('closer')
        self.demo_lock(session_id='local_boss', closer='local_closer', mailbox=None)
        self.demo_lock(key='second', mailbox='local_boss')
        self.demo_lock(key='third', mailbox='local_closer')
        self.item(to='local_boss', project='second')
        self.item(to='local_closer', project='third')
        rows = self.rows(folder)
        self.assertEqual({k: v['kind'] for k, v in rows.items()}, {'local_boss': 'watcher', 'local_closer': 'watcher'})
        self.assertNotIn('asked', rows['local_boss'])


    def questions_event(self, ids, others=(), **extra):
        """An event with the questions row of local_box (its dialog still open) and `others` [(cli, kind)]."""
        self.dialog_open('box')
        rows = [{"sessionId": f"local_{c}", "cliSessionId": c, "title": c, "cwd": "/tmp", "kind": k}
                for c, k in [*others, ('box', 'questions')]]
        rows[-1]['asked'] = list(ids)
        self.event([], at=time.time() - 300, **extra)
        data = self.saved_event()
        data['sessions'] = rows
        with open(os.path.join(self.state, 'event.json'), 'w') as fh:
            json.dump(data, fh)

    def pending(self):
        """{cli id: (kind, asked)} of what is still pending."""
        mod = self.module()
        with mock.patch.dict(os.environ, self.env()):
            return {s['cliSessionId']: (s['kind'], s.get('asked')) for s in mod.pending_sessions(self.saved_event())}

    def test_questions_pending_answered_before_the_claim_closes_the_event(self):
        self.questions_event([self.item(status='answered'), self.item(status='closed')])
        self.assertEqual(self.hook(mode='bypassPermissions'), '')
        self.assertTrue(self.saved_event()['done'])

    def test_questions_pending_partly_answered_keeps_only_the_unanswered_id(self):
        first, second = self.item(status='answered'), self.item()
        self.questions_event([first, second])
        text = self.hook(mode='bypassPermissions')
        self.assertEqual(self.saved_event()['sessions'][0]['asked'], [second])
        self.assertIn(second, text)
        self.assertNotIn(first, text)

    def test_questions_pending_adds_what_was_asked_since_and_drops_what_moved_to_another_session(self):
        first, second = self.item(), self.item()
        self.questions_event([first])
        self.assertEqual(self.pending(), {'box': ('questions', [first, second])})
        self.ask('asked', first, second, '--to', 'local_elsewhere')
        self.assertEqual(self.pending(), {})

    def test_questions_pending_keeps_a_session_that_ran_a_turn_without_the_delivery(self):
        item = self.item()
        self.questions_event([item])
        self.transcript('box', [user('x'), self.stamped(answer('Sigo.'), 100)])
        self.assertEqual(self.pending(), {'box': ('questions', [item])})

    def test_questions_pending_drops_a_delivered_or_archived_session(self):
        self.questions_event([self.item()])
        self.transcript('box', [user('x'), *self.told()])
        self.assertEqual(self.pending(), {})
        self.dialog_open('box')
        self.record('box', isArchived=True)
        self.assertEqual(self.pending(), {})

    def test_questions_pending_keeps_the_row_when_the_queue_cannot_be_read_at_claim_time(self):
        item = self.item()
        self.questions_event([item])
        self.queue_bin = self.broken_queues()[1]
        self.assertIn(item, self.hook(mode='bypassPermissions'))
        event = self.saved_event()
        self.assertEqual((event['done'], event['sessions'][0]['asked']), (False, [item]))

    def test_questions_pending_keeps_an_id_the_listing_does_not_show(self):
        item = self.item()
        self.questions_event([item])
        path = self.queue_file()
        with open(path, 'w') as fh:
            fh.write('garbage{\n')   # the listing succeeds without the item
        self.assertEqual(self.pending(), {'box': ('questions', [item])})
        os.chmod(path, 0)
        self.addCleanup(os.chmod, path, 0o600)
        self.assertEqual(self.pending(), {'box': ('questions', [item])})
        os.chmod(path, 0o600)
        os.remove(path)
        with open(path, 'wb') as fh:
            fh.write(b'\xff\xfe broken\n')   # the listing fails
        self.assertEqual(self.pending(), {'box': ('questions', [item])})

    def test_questions_pending_does_not_keep_a_watcher_that_ran_a_turn(self):
        item = self.item()
        self.questions_event([item], others=[('boss', 'watcher')])
        for cli in ('box', 'boss'):
            self.transcript(cli, [user('x'), self.stamped(answer('Sigo.'), 100)])
        self.assertEqual(self.pending(), {'box': ('questions', [item])})


    @staticmethod
    def sent_text(lines, session):
        """The text between «» of the block that lists `session` in the claim steps."""
        at = next(i for i, line in enumerate(lines) if line.startswith(f'   - {session} '))
        while lines[at].startswith('   - '):
            at -= 1
        return lines[at][lines[at].index('«[cambio de cuenta] ') + 1:lines[at].rindex('»')]

    def test_questions_steps_give_each_questions_session_its_own_text(self):
        one, two, three = self.item(), self.item(), self.item(to='local_other')
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.dialog_open('other')
        self.questions_event([one, two], others=[('hard1', 'hard'), ('other', 'questions')])
        data = self.saved_event()
        data['sessions'][1]['asked'] = [three]
        with open(os.path.join(self.state, 'event.json'), 'w') as fh:
            json.dump(data, fh)
        lines = self.hook(mode='bypassPermissions').splitlines()
        mod = self.module()
        self.assertEqual(self.sent_text(lines, 'local_hard1'), mod.resume_text())
        self.assertEqual(self.sent_text(lines, 'local_box'), mod.questions_text([one, two]))
        self.assertEqual(self.sent_text(lines, 'local_other'), mod.questions_text([three]))
        self.assertIn(f'ask-queue pending {one} {two}`', self.sent_text(lines, 'local_box'))
        self.assertIn(f'preguntas sin contestar: {one}, {two}', '\n'.join(lines))

    def test_questions_steps_with_only_a_questions_session_carry_the_mine_instruction(self):
        item = self.item()
        self.questions_event([item])
        text = self.hook(mode='bypassPermissions')
        self.assertIn('account-switch mine', text)
        first = next(line for line in text.splitlines() if line.startswith('   Envía a estas'))
        self.assertIn(self.module().questions_text([item]), first)
        self.assertEqual(text.count('«[cambio de cuenta] '), 1)
        self.assertNotIn('Sigue exactamente donde lo dejaste', text)

    def test_questions_steps_text_has_the_marker_asks_for_the_same_questions_and_is_no_limit_text(self):
        mod = self.module()
        text = mod.questions_text(['q1', 'q2'])
        self.assertTrue(text.startswith('[cambio de cuenta] '))
        for part in ('`~/.claude/scripts/ask-queue pending q1 q2`', 'sin cambiar una palabra', 'las mismas preguntas y opciones',
                     'metadata.source', 'ask-queue answer', 'missing',
                     # the ask gate's repeat backstop only reads this form; a batch can hold more than one dialog
                     '`ask-queue:<id>,<id>`', 'hasta cuatro por diálogo', 'encadenados hasta la última'):
            self.assertIn(part, text)
        self.assertNotIn('Sigue exactamente donde lo dejaste', text)
        self.assertIsNone(mod.LIMIT_TEXT.search(text))

    def test_questions_steps_leave_supervisor_closer_and_cut_sessions_as_they_were(self):
        for cli in ('boss', 'closer', 'box'):
            self.idle(cli)
            self.record(cli)
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        folder = self.record('hard1')
        self.demo_lock(session_id='local_boss', closer='local_closer')
        item = self.item()
        found = list(self.rows(folder).values())
        self.assertEqual({s['sessionId']: s['kind'] for s in found},
                         {'local_boss': 'watcher', 'local_closer': 'watcher', 'local_hard1': 'hard',
                          'local_box': 'questions'})
        self.event([], at=time.time() - 300)
        data = self.saved_event()
        data['sessions'] = found
        with open(os.path.join(self.state, 'event.json'), 'w') as fh:
            json.dump(data, fh)
        lines = self.hook(mode='bypassPermissions').splitlines()
        mod = self.module()
        self.assertEqual(self.sent_text(lines, 'local_boss'), mod.supervisor_text())
        self.assertEqual(self.sent_text(lines, 'local_closer'), mod.supervisor_text())
        self.assertEqual(self.sent_text(lines, 'local_hard1'), mod.resume_text())
        self.assertEqual(self.sent_text(lines, 'local_box'), mod.questions_text([item]))
        self.assertEqual(sum(line.startswith('   - local_box ') for line in lines), 1)

    def test_questions_mine_repeats_the_text_and_writes_nothing(self):
        item = self.item()
        self.questions_event([item], claimed_by='me', claimed_at=time.time() - 60)
        before = self.saved_event()
        rc, out = self.run_rc('mine', sid='me')
        self.assertEqual(rc, 0, out)
        self.assertIn('local_box · box (sesión de preguntas', out)
        self.assertIn(f'«{self.module().questions_text([item])}»', out)
        self.assertEqual(self.saved_event(), before)
        rc, out = self.run_rc('status')
        self.assertIn('questions  local_box', out)


    # --- 2026-12-11: the claimant by its local id, transcripts read from the end, the revive task's rescue ----------

    def test_mine_done_and_release_recognise_the_claimant_by_its_local_id(self):
        # the claim stores the CLI id (`scheduled-task:<id>`); `--session` takes the local id the session tools show
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.record('me-cli', title='claimant')
        os.rename(os.path.join(self.app, 'c', 'd', 'local_me-cli.json'), os.path.join(self.app, 'c', 'd', 'local_me.json'))
        self.event([('hard1', 'hard')], claimed_by='scheduled-task:me-cli', claimed_at=time.time() - 60)
        rc, out = self.run_rc('mine', '--session', 'local_me')
        self.assertEqual(rc, 0, out)
        self.assertTrue(out.startswith('Sí: el aviso es tuyo'), out)
        self.assertIn('local_hard1', out)
        rc, out = self.run_rc('mine', '--session', 'local_other')
        self.assertEqual(rc, 1)
        self.assertIn('lo reclamó otra sesión', out)
        rc, out = self.run_rc('release', '--session', 'local_me')
        self.assertEqual(rc, 0, out)
        self.assertIsNone(self.saved_event()['claimed_by'])
        self.event([('hard1', 'hard')], claimed_by='me-cli', claimed_at=time.time() - 60)
        self.assertEqual(self.run_rc('done', '--session', 'local_other')[0], 1)
        self.assertFalse(self.saved_event()['done'])
        self.assertEqual(self.run_rc('done', '--session', 'local_me')[0], 0)
        self.assertTrue(self.saved_event()['done'])

    def big_transcript(self, cli, tail, old_lines=3000, ago=7200):
        """A transcript with `old_lines` stamped lines `ago` seconds old (each with a long tool result), then `tail`."""
        path = os.path.join(self.projects, 'proj', f'{cli}.jsonl')
        filler = 'y' * 3000
        with open(path, 'w') as fh:
            for i in range(old_lines):
                entry = self.stamped(user(f'old {i} {filler}'), ago)
                fh.write(json.dumps(entry, separators=(',', ':')) + '\n')
            for entry in tail:
                fh.write(json.dumps(entry, separators=(',', ':')) + '\n')
        return path

    def counted(self, mod):
        """Wrap mod._lines_backwards so the test can tell how many lines a call read; returns the list of counts."""
        counts, real = [], mod._lines_backwards

        def wrapper(path, block=1 << 20):
            counts.append(0)
            for line in real(path, block):
                counts[-1] += 1
                yield line
        mod._lines_backwards = wrapper
        return counts

    def test_delivered_at_reads_only_what_was_written_since_the_switch(self):
        at = time.time() - 300
        self.big_transcript('big', [self.stamped(answer('cortada'), 400), self.delivery(ago=60),
                                    self.stamped(answer('Sigo.'), 30)])
        mod = self.module()
        counts = self.counted(mod)
        got = mod.delivered_at('big', at)
        self.assertAlmostEqual(got, time.time() - 60, delta=5)
        self.assertLess(counts[-1], 10, 'it stops at the first line older than the switch, not at the top of the file')
        self.assertIsNone(mod.delivered_at('big', time.time() - 20), 'a delivery before `since` does not count')

    def test_delivered_at_returns_the_first_delivery_since(self):
        self.transcript('two', [self.delivery(ago=200), user('x'), self.delivery(ago=50)])
        mod = self.module()
        self.assertAlmostEqual(mod.delivered_at('two', time.time() - 300), time.time() - 200, delta=5)
        self.assertAlmostEqual(mod.delivered_at('two', time.time() - 100), time.time() - 50, delta=5)

    def test_transcript_tail_reads_from_the_end_and_equals_a_whole_read(self):
        tail = [user('q'), answer('a')] * 30 + [user('x'), answer(LIMIT, error=True)]
        path = self.big_transcript('big', tail)
        mod = self.module()
        counts = self.counted(mod)
        got = mod.transcript_tail('big')
        with open(path) as fh:
            whole = [json.loads(line) for line in fh if '"type":"user"' in line or '"type":"assistant"' in line][-40:]
        self.assertEqual(got, whole)
        self.assertLessEqual(counts[-1], 40, 'it stops once it has the last 40 entries')
        self.assertEqual(mod.stop_kind(got), 'hard')
        mod.transcript_tail('big')
        self.assertEqual(len(counts), 1, 'an unchanged transcript is read once per process')

    def test_lines_backwards_handles_lines_longer_than_its_block(self):
        path = os.path.join(self.projects, 'proj', 'long.jsonl')
        lines = [b'a' * 10, b'b' * 5000, b'', b'c' * 3, b'd' * 9000]
        with open(path, 'wb') as fh:
            fh.write(b'\n'.join(lines) + b'\n')
        mod = self.module()
        self.assertEqual(list(mod._lines_backwards(path, block=64)), [x for x in reversed(lines) if x])

    def resume_task_run(self, cli, entries, created_ago=60):
        """The app's session of a run of the resume task for this switch, with its transcript."""
        self.record(cli, scheduledTaskId='account-switch-resume', createdAt=(time.time() - created_ago) * 1000)
        self.transcript(cli, entries)

    def test_rescue_due_follows_what_became_of_the_resume_task(self):
        mod = self.module()
        self.assertIsNone(mod.rescue_due(), 'no event, nothing to rescue')
        self.event([('h', 'hard')], at=time.time() - 30)
        due = mod.rescue_due()
        self.assertEqual(due['resume_task'], 'missing')
        self.assertAlmostEqual(due['due_in'], mod.RESCUE_EMPTY - 30, delta=5)
        self.assertEqual(due['command'], '~/.claude/scripts/account-switch brief --rescue --scheduled')
        self.resume_task_run('task1', [user('prompt never came')])   # 2026-12-11: spawned, never given its prompt
        self.assertEqual(mod.rescue_due()['resume_task'], 'empty')
        self.resume_task_run('task1', [user('x'), self.stamped(answer('Ejecuto brief.'), 10)])
        due = mod.rescue_due()
        self.assertEqual(due['resume_task'], 'ran')
        self.assertAlmostEqual(due['due_in'], mod.RESCUE_GRACE - 30, delta=5)
        self.event([('h', 'hard')], at=time.time() - mod.RESCUE_GRACE - 5)
        self.assertEqual(mod.rescue_due()['due_in'], 0, 'past the grace it is rescued whatever the task shows')

    def test_rescue_due_never_takes_a_live_claim_a_limited_account_or_a_finished_event(self):
        mod = self.module()
        old = time.time() - 600
        for extra in (dict(claimed_by='other', claimed_at=time.time() - 60), dict(not_before=time.time() + 3600),
                      dict(done=True), dict(at=time.time() - 7 * 3600)):
            self.event([('h', 'hard')], **dict(dict(at=old), **extra))
            self.assertIsNone(mod.rescue_due(), extra)
        self.event([('h', 'hard')], at=old, claimed_by='other', claimed_at=time.time() - mod.CLAIM_TTL - 5)
        self.assertEqual(mod.rescue_due()['due_in'], 0, 'a claim left unfinished past CLAIM_TTL is rescued')

    def test_brief_rescue_claims_an_event_nobody_took_and_gives_the_steps(self):
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.event([('hard1', 'hard')], at=time.time() - 200)
        rc, out = self.run_rc('brief', '--rescue', '--scheduled', sid='reviver')
        self.assertEqual(rc, 0, out)
        self.assertIn('CAMBIO DE CUENTA', out)
        self.assertEqual(self.saved_event()['claimed_by'], 'scheduled-task:reviver')
        rc, out = self.run_rc('mine', sid='reviver')
        self.assertEqual(rc, 0, out)
        self.assertIn('local_hard1', out)

    def test_brief_rescue_leaves_a_live_claim_and_a_task_that_still_has_time(self):
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.event([('hard1', 'hard')], at=time.time() - 200, claimed_by='task', claimed_at=time.time() - 60)
        before = self.saved_event()
        rc, out = self.run_rc('brief', '--rescue', '--scheduled', sid='reviver')
        self.assertEqual(rc, 0, out)
        self.assertIn('Nada que hacer: otra sesión ya lo está reanudando', out)
        self.assertEqual(self.saved_event(), before)
        # the task ran a turn and has RESCUE_GRACE (3 min): more than one rescue run waits, so it answers at once
        self.event([('hard1', 'hard')], at=time.time() - 5)
        self.resume_task_run('task1', [user('x'), self.stamped(answer('Ejecuto brief.'), 1)], created_ago=4)
        started = time.time()
        rc, out = self.run_rc('brief', '--rescue', '--scheduled', sid='reviver')
        self.assertLess(time.time() - started, 30)
        self.assertIn('aún tiene', out)
        self.assertIsNone(self.saved_event()['claimed_by'])

    def test_brief_rescue_by_a_listed_session_drops_its_own_row(self):
        # a supervisor listed as a watcher that is working again may rescue: it does not send to itself
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.idle('sup', ago=1800)
        self.event([('hard1', 'hard'), ('sup', 'watcher')], at=time.time() - 200)
        rc, out = self.run_rc('brief', '--rescue', sid='sup')
        self.assertEqual(rc, 0, out)
        self.assertIn('CAMBIO DE CUENTA', out)
        self.assertEqual([x['sessionId'] for x in self.saved_event()['sessions']], ['local_hard1'])

    def test_status_says_what_became_of_the_resume_task_and_who_rescues(self):
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.event([('hard1', 'hard')], at=time.time() - 200)
        self.resume_task_run('task1', [user('prompt never came')])
        out = self.run_cmd('status')
        self.assertIn('la app la arrancó sin darle su encargo', out)
        self.assertIn('lo reclamará la tarea que reanima supervisoras', out)
        self.assertIn('no está activa en esta cuenta', out)
        self.app_folder('c', 'd', tasks=[{"id": "reanimar-supervisoras", "enabled": True}])
        self.assertNotIn('no está activa en esta cuenta', self.run_cmd('status'))

    # --- open sessions that lost Remote Control at the logout (kind "remote", 2026-12-11) --------------------------

    def rc_log(self, *rows, logout_ago=116, mode='w', logout=True, init=None):
        """The app's log around a switch made a minute ago: the old account's logout `logout_ago` seconds before the
        event, then rows (seconds ago, text). `init`: (seconds ago, sessions loaded) of the new account's start."""
        def stamp(ago):
            return time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(time.time() - ago))
        lines = [(10000, '[info] [CCD] Session local_unrelated started')]
        if logout:
            lines.append((60 + logout_ago, '[info] [account] Navigated to /logout, synthesizing logged-out'))
            lines.append((60 + logout_ago, '[info] [LocalSessionManager] Account logged out, marking for re-init on next login'))
        if init:
            lines.append((init[0], '[info] [LocalSessionManager] Initialization succeeded — accountId=c, orgId=d, '
                                   f'existingSessions={init[1]}'))
            lines.append((init[0] - 9, '[info] [LocalSessionManager] Initialization succeeded — accountId=c, orgId=d, '
                                       'existingSessions=1'))
        lines += list(rows)
        with open(self.app_log, mode) as fh:
            for ago, text in sorted(lines, key=lambda r: -r[0]):
                fh.write(f'{stamp(ago)} {text}\n')

    @staticmethod
    def rc_off(sid, ago=176):
        return (ago, f'[info] Disabling remote control for session {sid}')

    @staticmethod
    def rc_on(sid, ago=30):
        return (ago, f'[info] Enabling remote control for session {sid}')

    def remote_scene(self, **record):
        """An open session `idle1`, idle for half an hour, that only lost Remote Control at the logout before a switch
        made a minute ago; the event is empty."""
        self.idle('idle1', ago=1800)
        folder = self.record('idle1', lastActivityAt=(time.time() - 1800) * 1000, **record)
        self.event([], at=time.time() - 60)
        return folder

    def remote_rows(self, paused=(), own=None, config=None):
        mod = self.module()
        if config is not None:
            path = os.path.join(self.state, 'desktop-config.json')
            with open(path, 'w') as fh:
                json.dump(config, fh)
            mod.APP_CONFIG = path
        event = self.saved_event()
        with mock.patch.object(mod, 'paused_project', lambda cwd: cwd in paused):
            mod.refresh_remote(event, own)
        return {s['sessionId']: (s['kind'], s.get('paused')) for s in event['sessions']}

    def test_an_open_idle_session_that_lost_remote_control_is_listed_and_gets_the_short_text_last(self):
        self.remote_scene()
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.record('hard1')
        self.event([('hard1', 'hard')], at=time.time() - 60)
        self.rc_log(self.rc_off('local_idle1'), self.rc_off('local_hard1'))
        text = self.hook(mode='bypassPermissions')
        self.assertEqual({s['sessionId']: s['kind'] for s in self.saved_event()['sessions']},
                         {'local_idle1': 'remote', 'local_hard1': 'hard'})
        mod = self.module()
        # `mine` hands out the real resumes only; the short texts come after, a few at a time, from remote-next
        self.assertEqual(self.sent_text(text.splitlines(), 'local_hard1'), mod.resume_text())
        self.assertNotIn(mod.remote_text(), text)
        self.assertNotIn('   - local_idle1', text)
        self.assertIn('1 que solo perdieron el Remote Control', text)
        self.assertIn('account-switch remote-next', text)
        self.assertLess(text.index('remote-next'), text.rindex('account-switch done'))   # the loop goes before done
        rc, out = self.run_rc('remote-next', '--wait', '0', sid='claimer')
        self.assertEqual(rc, 0, out)
        self.assertTrue(out.startswith('SEND:'), out)
        self.assertEqual(self.sent_text(out.splitlines(), 'local_idle1'), mod.remote_text())
        self.assertIn('solo perdió el Remote Control', next(l for l in out.splitlines() if l.startswith('   - local_idle1')))
        self.assertTrue(mod.remote_text().startswith(mod.MARKER))
        self.assertIn('contesta con una sola palabra', mod.remote_text())
        self.assertNotIn('segundo plano', mod.remote_text())
        self.assertIn('remote   local_idle1', self.run_cmd('status'))
        self.assertIn('avisada a las', self.run_cmd('status'))
        rc, out = self.run_rc('remote-next', '--wait', '0', sid='claimer')
        self.assertTrue(out.startswith('NONE:'), out)
        self.assertIn('1 avisadas', out)
        rc, out = self.run_rc('remote-next', '--wait', '0', sid='someone-else')
        self.assertEqual(rc, 1)
        self.assertIn('lo lleva otra sesión', out)

    def test_remote_stays_out_once_the_app_gave_it_back_unless_that_toggle_failed(self):
        self.remote_scene()
        self.rc_log(self.rc_off('local_idle1'), self.rc_on('local_idle1'))
        self.assertEqual(self.remote_rows(), {})
        self.rc_log(self.rc_off('local_idle1'), self.rc_on('local_idle1', 30),
                    (29, '[error] Failed to toggle remote control for local_idle1: "Previous session is unavailable"'))
        self.assertEqual(self.remote_rows(), {'local_idle1': ('remote', None)})
        self.rc_log(self.rc_off('local_idle1'), self.rc_on('local_idle1', 30),
                    (30, '[warn] Cannot toggle remote control for local_idle1: no active query'))
        self.assertEqual(self.remote_rows(), {'local_idle1': ('remote', None)})   # same second: the attempt failed
        self.rc_log(self.rc_off('local_idle1'), self.rc_on('local_idle1', 5000))   # an older one does not count
        self.assertEqual(self.remote_rows(), {'local_idle1': ('remote', None)})

    def test_remote_is_anchored_on_the_logout_and_survives_a_slow_sign_in(self):
        self.remote_scene()
        # he took twenty minutes to sign in to the new account: the burst is still this switch's
        self.rc_log(self.rc_off('local_idle1', ago=60 + 1200), logout_ago=1200)
        self.assertEqual(self.remote_rows(), {'local_idle1': ('remote', None)})
        # a session he switched off by hand long before the logout is not part of it
        self.rc_log(self.rc_off('local_idle1', ago=60 + 1800), logout_ago=600)
        self.assertEqual(self.remote_rows(), {})
        # more than an hour before the switch: another story
        self.rc_log(self.rc_off('local_idle1', ago=60 + 4000), logout_ago=4000)
        self.assertEqual(self.remote_rows(), {})
        # without the logout line, the last burst of "Disabling" lines before the switch
        self.rc_log(self.rc_off('local_idle1', ago=300), logout=False)
        self.assertEqual(self.remote_rows(), {'local_idle1': ('remote', None)})
        os.unlink(self.app_log)
        self.assertEqual(self.remote_rows(), {})   # no log: nothing, never an error

    def test_remote_follows_the_apps_setting_and_leaves_out_archived_scheduled_and_own_sessions(self):
        self.remote_scene(remoteControlUserEnabled=False)   # he switched it off in that session
        self.rc_log(self.rc_off('local_idle1'))
        self.assertEqual(self.remote_rows(), {})
        self.record('idle1', lastActivityAt=(time.time() - 1800) * 1000)
        self.assertEqual(self.remote_rows(config={'preferences': {'ccRemoteControlDefaultEnabled': False}}), {})
        self.record('idle1', lastActivityAt=(time.time() - 1800) * 1000, remoteControlUserEnabled=True)
        self.assertEqual(self.remote_rows(config={'preferences': {'ccRemoteControlDefaultEnabled': False}}),
                         {'local_idle1': ('remote', None)})
        self.record('idle1', isArchived=True)
        self.assertEqual(self.remote_rows(), {})
        self.record('idle1', scheduledTaskId='some-task')
        self.assertEqual(self.remote_rows(), {})
        self.record('idle1')
        self.assertEqual(self.remote_rows(own='idle1'), {})
        self.assertEqual(self.remote_rows(paused=('/work/demo',)), {'local_idle1': ('remote', True)})

    def test_a_remote_session_is_dropped_once_rc_is_back_or_it_ran_a_turn_or_holds_the_resume(self):
        self.remote_scene()
        self.rc_log(self.rc_off('local_idle1'))
        self.event([], at=time.time() - 60, claimed_by='me', claimed_at=time.time() - 30)
        rc, out = self.run_rc('mine', sid='me')
        self.assertEqual(rc, 0, out)
        self.assertNotIn(self.module().remote_text(), out)   # never in the list sent at once
        self.assertIn('1 que solo perdieron el Remote Control', out)
        self.assertIn('No falta ninguna de las paradas', out)
        self.assertLess(out.index('remote-next'), out.index('account-switch done'))
        self.rc_log(self.rc_off('local_idle1'), self.rc_on('local_idle1', 10))   # he opened it from his phone
        rc, out = self.run_rc('remote-next', '--wait', '0', sid='me')
        self.assertTrue(out.startswith('NONE:'), out)
        self.assertIn('1 lo recuperaron solas', out)
        for scene in ('turn', 'delivered'):
            self.rc_log(self.rc_off('local_idle1'))
            self.event([], at=time.time() - 60, claimed_by='me', claimed_at=time.time() - 30)
            self.transcript('idle1', [user('x'), self.stamped(answer('Hecho.'), 20) if scene == 'turn' else self.delivery()])
            rc, out = self.run_rc('remote-next', '--wait', '0', sid='me')
            self.assertTrue(out.startswith('NONE:'), (scene, out))
            self.assertNotIn('local_idle1', out)

    def test_a_paused_remote_session_gets_the_pause_sentence_and_the_brake_accepts_exactly_that(self):
        mod = self.module()
        rows = [{'sessionId': 'local_r', 'cliSessionId': 'r', 'title': 'r', 'kind': 'remote'},
                {'sessionId': 'local_p', 'cliSessionId': 'p', 'title': 'p', 'kind': 'remote', 'paused': True},
                {'sessionId': 'local_t', 'cliSessionId': 't', 'title': 't', 'kind': 'tasks'}]
        lines = mod.send_blocks(rows)
        self.assertEqual(self.sent_text(lines, 'local_r'), mod.remote_text())
        self.assertEqual(self.sent_text(lines, 'local_p'), mod.remote_text() + mod.PAUSED_REMOTE_NOTE)
        self.assertNotIn('termina solo lo que él te pidió', mod.remote_text() + mod.PAUSED_REMOTE_NOTE)

        def accepts(row, text):
            return any(form.fullmatch(text) for form in mod.notice_forms(row))
        self.assertTrue(accepts(rows[0], mod.remote_text()))
        self.assertTrue(accepts(rows[1], mod.remote_text() + mod.PAUSED_REMOTE_NOTE))
        self.assertFalse(accepts(rows[1], mod.remote_text()))
        self.assertFalse(accepts(rows[0], mod.resume_text()))
        self.assertFalse(accepts(rows[2], mod.remote_text()))
        self.assertFalse(accepts(rows[0], mod.remote_text() + ' Y retoma tu trabajo.'))

    # --- admission of the "remote" wakes (2026-12-11, R1/R2: never all at once) ---------------------------------------

    def many_remote(self, hours, **event):
        """Open sessions r0, r1… idle for `hours[i]` hours, that lost Remote Control at a switch a minute ago, the event
        claimed by `me`."""
        lines = []
        for i, h in enumerate(hours):
            self.idle(f'r{i}', ago=h * 3600)
            self.record(f'r{i}', lastActivityAt=(time.time() - h * 3600) * 1000)
            lines.append(self.rc_off(f'local_r{i}'))
        self.rc_log(*lines)
        self.event([], at=time.time() - 60, claimed_by='me', claimed_at=time.time() - 30, **event)

    def wakes(self):
        return {s['sessionId']: (s.get('wake'), s.get('why')) for s in self.saved_event()['sessions']
                if s['kind'] == 'remote'}

    def next_remote(self, mod, clock, wait=0):
        """`remote-next --json` in-process as the claimant `me`, with the clock `clock[0]` (pause() moves it)."""
        buf = io.StringIO()
        # the fake HOME while it runs: the configuration read at each call is the test's, not that of the machine
        with mock.patch.dict(os.environ, self.env()), \
                mock.patch.object(mod, 'now', lambda: clock[0]), mock.patch.object(mod, 'paused_project', lambda cwd: False), \
                mock.patch.object(mod, 'pause', lambda s: clock.__setitem__(0, clock[0] + s)), redirect_stdout(buf), \
                mock.patch.object(sys, 'argv', ['account-switch', 'remote-next', '--json', '--wait', str(wait),
                                                '--session', 'me']):
            code = mod.main()
        return code, json.loads(buf.getvalue())

    def fake_heavy_job(self, code):
        """A heavy-job whose `memory` answers with exit `code` and logs its arguments."""
        self.hj_log = os.path.join(self.tasks, 'heavy-job.log')
        path = os.path.join(self.tasks, 'fake-heavy-job')
        with open(path, 'w') as fh:
            fh.write(f'#!{sys.executable}\nimport sys\nopen({self.hj_log!r}, "a").write(" ".join(sys.argv[1:]) + "\\n")\n'
                     f'sys.exit({code})\n')
        os.chmod(path, 0o755)
        return path

    def test_the_admission_keys_come_from_the_piece_and_a_wrong_value_keeps_its_default(self):
        mod = self.module()
        self.assertEqual(mod.REMOTE, {'recent_h': 72, 'max_per_switch': 6, 'per_pass': 2, 'pass_min': 2, 'need_pct': 3,
                                      'loop_min': 15, 'skip_on_small_plan': True, 'give_up_min': 60})
        self.assertEqual(mod.SIDEBAR, {'apply_grace_min': 30, 'claim_min': 15})
        with open(REPO_ROOT / 'global/config/account-switch.json', encoding='utf-8') as fh:
            shipped = json.load(fh)
        self.assertEqual((shipped['remote'], shipped['sidebar']), (mod.REMOTE, mod.SIDEBAR))
        folder = os.path.join(self.home, '.claude', 'toolkit', 'config')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, 'account-switch.json'), 'w') as fh:
            json.dump({'remote': {'per_pass': 1, 'need_pct': 'x', 'skip_on_small_plan': 0, 'max_per_switch': -1},
                       'sidebar': {'apply_grace_min': 45}}, fh)
        mod = self.module()
        self.assertEqual((mod.REMOTE['per_pass'], mod.REMOTE['need_pct'], mod.REMOTE['skip_on_small_plan'],
                          mod.REMOTE['max_per_switch'], mod.SIDEBAR['apply_grace_min'], mod.SIDEBAR['claim_min']),
                         (1, 3, True, 6, 45, 15))

    def test_remote_wakes_go_most_recent_first_at_most_six_and_old_ones_never(self):
        self.many_remote([8, 1, 7, 2, 6, 3, 5, 4, 100])
        mod = self.module()
        with mock.patch.object(mod, 'paused_project', lambda cwd: False):
            event = self.saved_event()
            mod.refresh_remote(event)
        wakes = {s['sessionId']: (s.get('wake'), s.get('why')) for s in event['sessions']}
        queued = [s['sessionId'] for s in mod.remote_queue(event)]
        self.assertEqual(queued, ['local_r1', 'local_r3', 'local_r5', 'local_r7', 'local_r6', 'local_r4'])
        self.assertEqual({k for k, v in wakes.items() if v == ('deferred', 'cap')}, {'local_r2', 'local_r0'})
        self.assertEqual(wakes['local_r8'], ('deferred', 'old'))   # idle for more than 72 h before the switch
        self.assertEqual(len(wakes), 9)   # every one stays in the event, with its reason

    def test_remote_next_hands_out_two_per_pass_with_a_fake_clock_and_ends_with_none(self):
        self.many_remote([1, 2, 3])
        mod = self.module()
        clock = [time.time()]
        code, out = self.next_remote(mod, clock)
        self.assertEqual((code, out['status']), (0, 'send'))
        self.assertEqual([r['sessionId'] for r in out['rows']], ['local_r0', 'local_r1'])
        self.assertEqual({r['text'] for r in out['rows']}, {mod.remote_text()})
        # the same window: nothing more, and no row is sent twice
        code, out = self.next_remote(mod, clock)
        self.assertEqual((out['status'], out['rows']), ('wait', []))
        self.assertAlmostEqual(out['next_at'], clock[0] + 120, delta=2)
        code, out = self.next_remote(mod, clock)
        self.assertEqual(out['status'], 'wait')
        # one call that may wait waits inside, bounded, for the next pass
        code, out = self.next_remote(mod, clock, wait=200)
        self.assertEqual([r['sessionId'] for r in out['rows']], ['local_r2'])
        code, out = self.next_remote(mod, clock)
        self.assertEqual((out['status'], out['deferred']), ('none', {'sent': 3}))
        self.assertEqual({v for v in self.wakes().values()}, {('sent', None)})

    def test_remote_next_stops_after_its_time_and_leaves_the_rest_deferred(self):
        self.many_remote([1, 2, 3, 4])
        mod = self.module()
        clock = [time.time()]
        self.assertEqual(len(self.next_remote(mod, clock)[1]['rows']), 2)
        clock[0] += 16 * 60   # past remote.loop_min
        code, out = self.next_remote(mod, clock)
        self.assertEqual((out['status'], out['deferred']), ('none', {'sent': 2, 'time': 2}))
        self.assertIn('se acabó el tiempo', self.run_cmd('status'))
        # the claim's own window ends it too: past it the message gate would refuse every text
        self.many_remote([1, 2])
        event = self.saved_event()
        event['claimed_at'] = time.time() - 29 * 60
        with open(os.path.join(self.state, 'event.json'), 'w') as fh:
            json.dump(event, fh)
        mod = self.module()
        clock = [time.time() + 2 * 60]
        code, out = self.next_remote(mod, clock)
        self.assertEqual((out['status'], out['deferred']), ('none', {'time': 2}))

    def test_remote_next_asks_heavy_job_and_a_wait_defers_by_memory_and_sends_nothing(self):
        self.many_remote([1, 2, 3])
        mod = self.module()
        mod.HEAVY_JOB = self.fake_heavy_job(75)
        clock = [time.time()]
        code, out = self.next_remote(mod, clock)
        self.assertEqual((code, out['status'], out['rows']), (0, 'wait', []))
        self.assertEqual(self.wakes()['local_r0'], ('deferred', 'memory'))
        self.assertEqual(self.wakes()['local_r1'], ('deferred', 'memory'))
        self.assertEqual(self.wakes()['local_r2'], ('queued', None))
        with open(self.hj_log) as fh:
            self.assertEqual(fh.read().splitlines(), ['memory --need 6'])   # 3 % per session of the pass
        self.next_remote(mod, clock)   # the same window: heavy-job is not asked again
        with open(self.hj_log) as fh:
            self.assertEqual(len(fh.read().splitlines()), 1)
        self.assertIn('aplazada: aplazada por memoria', self.run_cmd('status'))
        # memory is back: the same sessions, most recent first
        mod.HEAVY_JOB = self.fake_heavy_job(0)
        clock[0] += 121
        code, out = self.next_remote(mod, clock)
        self.assertEqual([r['sessionId'] for r in out['rows']], ['local_r0', 'local_r1'])
        # without heavy-job the pacing alone holds
        mod.HEAVY_JOB = os.path.join(self.tasks, 'no-heavy-job')
        self.assertEqual(mod.remote_memory(3), 'GO')

    def test_no_remote_wake_at_all_on_a_small_plan_or_an_account_without_usage(self):
        for extra, why in (({'small_plan': True}, 'plan'), ({'not_before': time.time() + 3600}, 'limit')):
            self.many_remote([1, 2], **extra)
            mod = self.module()
            code, out = self.next_remote(mod, [time.time()])
            self.assertEqual((out['status'], out['rows'], out['deferred']), ('none', [], {why: 2}), why)
        # the key that turns the small-plan rule off
        self.many_remote([1, 2], small_plan=True)
        mod = self.module()
        with mock.patch.dict(mod.REMOTE, skip_on_small_plan=False):
            self.assertEqual(len(self.next_remote(mod, [time.time()])[1]['rows']), 2)

    def test_a_session_whose_supervisor_restores_remote_control_is_deferred_and_the_rest_stays_a_candidate(self):
        self.many_remote([1, 2])
        mod = self.module()
        with mock.patch.object(mod, 'supervised_rc_ids', lambda: {'local_r0'}):
            code, out = self.next_remote(mod, [time.time()])
        self.assertEqual([r['sessionId'] for r in out['rows']], ['local_r1'])
        self.assertEqual(self.wakes()['local_r0'], ('deferred', 'supervisor'))
        self.assertIn('su supervisora le devuelve el Remote Control', self.run_cmd('status'))
        # an answer that could not be had is not a supervisor: the session stays a candidate, as before this check
        self.many_remote([1])
        mod = self.module()
        with mock.patch.object(mod, 'supervised_rc_ids', lambda: None):
            self.assertEqual(len(self.next_remote(mod, [time.time()])[1]['rows']), 1)

    def test_remote_control_of_a_leftover_helper_is_left_off_and_is_no_difference(self):
        self.many_remote([1, 2])
        self.lock(session_id='local_boss', closer='local_r0')
        mod = self.module()
        with mock.patch.dict(os.environ, TOOLKIT_MACHINE_RAM_GIB='15.3', TOOLKIT_MACHINE_THREADS='8',
                             SUPERVISOR_LOCK_HOME=self.locks_home):
            code, out = self.next_remote(mod, [time.time()])
            self.assertEqual([r['sessionId'] for r in out['rows']], ['local_r1'])
            self.assertEqual(self.wakes()['local_r0'], ('deferred', 'helper'))
            self.assertIn('las sesiones de su tipo (cierre o informes) están desactivadas', self.run_cmd('status'))

    def supervised_scene(self):
        """A real supervision in a throwaway HOME (the scene of test_remote_control_always: its lock, its four sessions,
        `remote_control_always` on), reused without inheriting its tests."""
        from scripts.toolkit.tests.pieces import test_remote_control_always as rca
        scene = rca.WantedTest('test_the_option_is_off_by_default')
        scene.setUp()
        self.addCleanup(scene.doCleanups)
        return scene

    def test_supervised_rc_ids_are_exactly_what_supervisor_lock_rc_covers(self):
        scene = self.supervised_scene()
        lib = str(REPO_ROOT / 'global/scripts/lib')
        mod = self.module()
        with mock.patch.dict(os.environ, scene.env), mock.patch.object(mod, 'SUPERVISOR_LIB', lib):
            self.assertEqual(mod.supervised_rc_ids(), set(scene.wanted()))
            self.assertEqual(mod.supervised_rc_ids(), {'local_sup', 'local_box', 'local_closer', 'local_child'})
            scene.pause()                                       # a paused project: its supervisor does not do it
            self.assertEqual(mod.supervised_rc_ids(), set())
            os.unlink(os.path.join(scene.pause_home, 'demo.json'))
            scene.write_config()                                # the option off: nobody does it
            self.assertEqual(mod.supervised_rc_ids(), set())
        # the supervision module is not installed: nobody, never an error
        self.assertEqual(mod.supervised_rc_ids(), set())
        broken = os.path.join(self.tasks, 'broken-lib')
        os.makedirs(os.path.join(broken, 'supervisor'))
        with open(os.path.join(broken, 'supervisor', 'rc.py'), 'w') as fh:
            fh.write('raise ImportError("broken")\n')
        with mock.patch.object(mod, 'SUPERVISOR_LIB', broken):
            self.assertIsNone(mod.supervised_rc_ids())

    def test_audit_names_a_deferred_remote_row_as_missing_until_it_is_back(self):
        items = self.audit_scene()
        self.rc_log(self.rc_off('local_s2'), init=(70, 2))
        event = self.saved_event()
        event['sessions'].append({'sessionId': 'local_s2', 'cliSessionId': 's2', 'title': 's2', 'cwd': '/work/demo',
                                  'kind': 'remote', 'active_at': time.time() - 3600, 'wake': 'deferred', 'why': 'cap'})
        with open(os.path.join(self.state, 'event.json'), 'w') as fh:
            json.dump(event, fh)
        code, out, _ = self.audit(items, '--notify')
        self.assertEqual(code, 2, out)                     # still being given back: neither equal nor his to know
        self.assertIn('sin Remote Control: s2 (local_s2)', out)
        self.assertIn('fuera del cupo de avisos de este cambio', out)
        self.assertIn('0 de 1 sesiones abiertas lo recuperaron', out)
        self.assertFalse(self.notified.called)
        self.assertTrue(self.late_audit.called)            # when the time is over he is told
        self.rc_log(self.rc_off('local_s2'), self.rc_on('local_s2', 40), init=(70, 2))
        code, out, _ = self.audit(items)
        self.assertEqual(code, 0, out)
        self.assertIn('1 de 1 sesiones abiertas lo recuperaron', out)

    # --- account-switch audit and sidebar-plan (2026-12-11) ---------------------------------------------------------

    @staticmethod
    def scope(sections=(), group_by=None, groups=None, assignments=None):
        """One scope of the app's sidebar store: the built-in sections, his manual ones and the view of `sessions`."""
        built = [{'id': 'pinned', 'kind': 'pinned', 'sortBy': 'recency', 'ascending': False}]
        for i, (name, members) in enumerate(sections):
            built.append({'id': f'cg-{name}-{i}', 'kind': 'manual', 'name': name, 'sortBy': 'recency',
                          'ascending': False, 'members': [f'code:{m}' for m in members]})
        view = {'id': 'sessions', 'kind': 'sessions', 'sortBy': 'recency', 'ascending': False}
        if group_by:
            view['groupBy'] = group_by
        built.append(view)
        out = {'sections': built}
        if groups is not None:
            out['groups'] = {'groups': groups, 'assignments': assignments or {}, 'order': {}}
        return out

    def storage_items(self, before, after, order_for=('c',)):
        """The Local Storage items `read_storage` returns: the store with both scopes, and the projects order."""
        state = {'codeSidebarByScope': {}, 'customGroupsByScope': {}}
        for key, scope in (('a/b', before), ('c/d', after)):
            if scope is None:
                continue
            state['codeSidebarByScope'][key] = {'sections': scope['sections']}
            if 'groups' in scope:
                state['customGroupsByScope'][key] = scope['groups']
        items = {'dframe-store': json.dumps({'state': state, 'version': 0})}
        for account in order_for:
            items[f'LSS-persisted.code-projects-order.{account}'] = json.dumps({'value': ['/work/demo']})
        return items

    def test_sidebar_compare_finds_his_section_its_sessions_and_the_grouping_and_plans_only_what_is_missing(self):
        mod = self.module()
        before = self.scope([('demo', ['local_s1', 'local_s2', 'local_gone'])], group_by='folder')
        differences, plan = mod.sidebar_compare(before, self.scope(group_by='none'), {'local_s1', 'local_s2'})
        self.assertEqual(differences, ['falta la sección «demo» con sus 2 sesiones',
                                       'la lista de sesiones se agrupaba por carpeta y ahora por nada'])
        self.assertEqual(plan, {'sections': [{'name': 'demo', 'exists': False, 'sessions': ['local_s1', 'local_s2']}],
                                'view': {'group_by': 'project'}})
        # the section exists (another id) with one of the two: only the other one is planned
        differences, plan = mod.sidebar_compare(before, self.scope([('demo', ['local_s1'])], group_by='folder'),
                                                {'local_s1', 'local_s2'})
        self.assertEqual(differences, ['en la sección «demo» faltan 1 de sus 2 sesiones'])
        self.assertEqual(plan['sections'], [{'name': 'demo', 'exists': True, 'id': 'cg-demo-0', 'sessions': ['local_s2']}])
        self.assertEqual(plan['view'], {})
        # equal: nothing to say, nothing to do; a view never chosen before is not a difference
        same = self.scope([('demo', ['local_s1', 'local_s2'])], group_by='folder')
        self.assertEqual(mod.sidebar_compare(same, same, {'local_s1', 'local_s2'}), ([], {'sections': [], 'view': {}}))
        self.assertEqual(mod.sidebar_compare(self.scope(), self.scope(group_by='date'), set()),
                         ([], {'sections': [], 'view': {}}))
        # a `groupBy` the new account never stored shows grouped by project: the same as "folder" before
        self.assertEqual(mod.sidebar_compare(self.scope(group_by='folder'), self.scope(), set()),
                         ([], {'sections': [], 'view': {}}))
        self.assertEqual(mod.sidebar_compare(self.scope(group_by='date'), self.scope(), set())[0],
                         ['la lista de sesiones se agrupaba por fecha y ahora por carpeta'])
        # a new account that never opened the Code tab has no scope at all
        differences, plan = mod.sidebar_compare(before, None, {'local_s1'})
        self.assertEqual(plan['sections'], [{'name': 'demo', 'exists': False, 'sessions': ['local_s1']}])
        # custom groups and their assignments count as sections, by name
        groups = self.scope(groups=[{'id': 'cg-x', 'name': 'demo', 'mode': 'code'}],
                            assignments={'code:local_s1': 'cg-x', 'chat:other': 'cg-x'})
        self.assertEqual(mod.manual_sections(groups), {'demo': {'local_s1'}})
        # shapes it does not know are skipped, never an error
        self.assertEqual(mod.manual_sections({'sections': 'x', 'groups': []}), {})
        self.assertEqual(mod.sidebar_scopes({'dframe-store': 'not json', 'LSS-persisted.dframe-code-sections': '[]'}), {})

    def audit_scene(self):
        """A switch from a/b to c/d a minute ago, done; two folders with the same records; one listed session that ran a
        turn; one open session whose Remote Control came back; his section and grouping in both scopes."""
        old = self.app_folder('a', 'b')
        for cli in ('s1', 's2'):
            folder = self.record(cli, lastActivityAt=time.time() * 1000, createdAt=(time.time() - 7200) * 1000)
            shutil.copy2(os.path.join(folder, f'local_{cli}.json'), old)
        past = time.time() - 600
        for name in os.listdir(old):
            for where in (old, folder):
                os.utime(os.path.join(where, name), (past, past))
        self.event([('s1', 'soft')], at=time.time() - 60, claimed_by='me', claimed_at=time.time() - 50, done=True)
        self.rc_log(self.rc_off('local_s2'), self.rc_on('local_s2', 40), init=(70, 2))
        section = [('demo', ['local_s1', 'local_s2'])]
        return self.storage_items(self.scope(section, group_by='folder'), self.scope(section, group_by='folder'))

    def audit(self, items, *args):
        """(exit code, stdout, module) of `audit` run in-process with the given storage items (None: unreadable)."""
        mod = self.module()
        buf = io.StringIO()
        with mock.patch.object(mod, 'read_storage', lambda: items), mock.patch.object(mod, 'notify') as notified, \
                mock.patch.object(mod, 'schedule_late_audit') as late, redirect_stdout(buf), \
                mock.patch.object(sys, 'argv', ['account-switch', 'audit', *args]):
            code = mod.main()
        self.notified, self.late_audit = notified, late
        return code, buf.getvalue(), mod

    def resumed_check(self, rows, **event):
        """The `resumed` check of a finished switch made 600 s ago and claimed again 60 s ago."""
        data = dict({'id': 't', 'at': time.time() - 600, 'to': ['c', 'd'], 'done': True,
                     'claimed_at': time.time() - 60,
                     'sessions': [{'sessionId': f'local_{c}', 'cliSessionId': c, 'title': c, 'kind': 'soft'}
                                  for c in rows]}, **event)
        mod = self.module()
        with mock.patch.object(mod, 'APP_SESSIONS', self.app), mock.patch.object(mod, 'PROJECTS', self.projects):
            return mod.audit_resumed(data)

    def test_audit_counts_work_done_after_the_switch_and_before_a_later_claim(self):
        self.record('s1', lastActivityAt=(time.time() - 500) * 1000)
        self.transcript('s1', [user('x'), self.stamped(answer('Sigo.'), 500)])
        check = self.resumed_check(['s1'])
        self.assertEqual(check['status'], 'ok', check)

    def test_audit_counts_activity_since_the_first_claim_without_a_transcript(self):
        self.record('s1', lastActivityAt=(time.time() - 300) * 1000)
        check = self.resumed_check(['s1'], first_claimed_at=time.time() - 400)
        self.assertEqual(check['status'], 'ok', check)

    def test_audit_still_reports_a_session_that_did_nothing_since_the_switch(self):
        # s1 last worked before the switch; s2 only got the refusal of the usage limit after it
        self.record('s1', lastActivityAt=(time.time() - 900) * 1000)
        self.idle('s1', ago=900)
        self.record('s2', lastActivityAt=(time.time() - 500) * 1000)
        self.transcript('s2', [user('x'), self.stamped(answer(LIMIT, error=True), 500)])
        check = self.resumed_check(['s1', 's2'])
        self.assertEqual(check['status'], 'difference', check)
        self.assertEqual([d.split(' (')[0] for d in check['details']], ['no reanudada: s1', 'no reanudada: s2'])

    def test_audit_lists_a_deferred_remote_row_as_deferred_with_its_reason(self):
        self.record('s1', lastActivityAt=(time.time() - 900) * 1000)
        row = {'sessionId': 'local_s1', 'cliSessionId': 's1', 'title': 's1', 'kind': 'remote', 'wake': 'deferred',
               'why': 'supervisor'}
        check = self.resumed_check([], sessions=[row])
        self.assertEqual(check['status'], 'ok', check)
        self.assertIn('aplazada (su supervisora le devuelve el Remote Control, con su propia admisión): s1 (remote)',
                      check['details'])

    def test_a_later_claim_keeps_the_instant_of_the_first_one(self):
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.event([('hard1', 'hard')])
        self.hook(sid='first', mode='bypassPermissions')
        first = self.saved_event()['claimed_at']
        self.assertEqual(self.run_rc('release', sid='first')[0], 0)
        self.hook(sid='second', mode='bypassPermissions')
        saved = self.saved_event()
        self.assertEqual(saved['claimed_by'], 'second')
        self.assertGreater(saved['claimed_at'], first)
        self.assertEqual(saved['first_claimed_at'], first)

    def test_audit_says_equal_when_everything_is_as_before_and_status_shows_it(self):
        items = self.audit_scene()
        code, out, _ = self.audit(items, '--json')
        data = json.loads(out)
        self.assertEqual((code, data['result']), (0, 'igual'), out)
        self.assertEqual({c['check']: c['status'] for c in data['checks']},
                         {'records': 'ok', 'app_init': 'ok', 'resumed': 'ok', 'supervisors': 'ok', 'remote_control': 'ok', 'sidebar': 'ok',
                          'projects_order': 'ok'})
        self.assertEqual(data['sidebar_plan'], {'sections': [], 'view': {}})
        self.assertEqual(self.saved_event()['audit']['result'], 'igual')
        self.assertIn('Auditado: igual', self.run_cmd('status'))
        self.assertFalse(self.notified.called)

    def test_audit_reports_each_difference_in_plain_words_and_notifies_only_when_asked(self):
        items = self.audit_scene()
        before = self.scope([('demo', ['local_s1', 'local_s2'])], group_by='folder')
        items = self.storage_items(before, self.scope(group_by='none'), order_for=('a',))   # it kept none of it
        self.rc_log(self.rc_off('local_s2'), init=(70, 1))                       # no Remote Control, one session loaded
        os.unlink(os.path.join(self.app, 'a', 'b', 'local_s2.json'))            # a record not copied
        self.record('s1', lastActivityAt=(time.time() - 3600) * 1000, createdAt=(time.time() - 7200) * 1000)
        code, out, _ = self.audit(items)
        self.assertEqual(code, 1, out)
        for text in ('DIFERENCIA', 'a la carpeta a/b le faltan 1 registros', 'la app cargó 1 sesiones',
                     'no reanudada: s1', 'sin Remote Control: s2 (local_s2)',
                     'falta la sección «demo» con sus 2 sesiones',
                     'la lista de sesiones se agrupaba por carpeta y ahora por nada', 'la cuenta nueva no lo tiene'):
            self.assertIn(text, out)
        self.assertFalse(self.notified.called)
        code, out, mod = self.audit(items, '--notify')
        self.assertEqual(code, 1)
        self.assertTrue(self.notified.called)
        self.assertNotIn('sidebar-plan', self.notified.call_args[0][1])   # the sidebar waits for its grace
        self.assertNotIn('barra lateral', self.notified.call_args[0][1])
        self.assertIn('Auditado: 5 diferencias', self.run_cmd('status'))

    def test_audit_says_it_could_not_check_and_never_crashes_on_what_it_cannot_read(self):
        items = self.audit_scene()
        code, out, _ = self.audit(None, '--json')   # Local Storage unreadable
        data = json.loads(out)
        self.assertEqual((code, data['result']), (2, 'sin comprobar'), out)
        self.assertEqual({c['check'] for c in data['checks'] if c['status'] == 'unknown'}, {'sidebar', 'projects_order'})
        os.unlink(self.app_log)   # and no app log either
        code, out, _ = self.audit(items, '--json')
        self.assertEqual({c['check'] for c in json.loads(out)['checks'] if c['status'] == 'unknown'},
                         {'app_init', 'remote_control'})
        self.assertEqual(code, 2)
        for path in glob.glob(os.path.join(self.state, 'event.json*')):   # no switch at all: no copy of one either
            os.unlink(path)
        code, out, _ = self.audit(items)
        self.assertEqual(code, 2)
        self.assertIn('no hay ningún cambio de cuenta registrado', out)
        # the real subprocess on a storage folder that does not exist: exit 2, no traceback
        self.audit_scene()
        out = subprocess.run([sys.executable, SCRIPT, 'audit'], capture_output=True, text=True, timeout=60,
                             env=self.env(ACCOUNT_SWITCH_APP_STORAGE=os.path.join(self.state, 'no-storage')))
        self.assertEqual((out.returncode, out.stderr), (2, ''), out.stdout)

    def test_audit_waits_for_a_remote_session_just_sent_its_short_text(self):
        items = self.audit_scene()
        self.rc_log(self.rc_off('local_s2'), init=(70, 2))
        self.transcript('s2', [user('x'), self.delivery(ago=20)])
        code, out, _ = self.audit(items, '--json')
        remote = next(c for c in json.loads(out)['checks'] if c['check'] == 'remote_control')
        self.assertEqual(remote['status'], 'unknown', remote)
        event = self.saved_event()                       # an hour later it is a difference
        self.event([('s1', 'soft')], **dict({k: v for k, v in event.items() if k not in ('sessions', 'id')},
                                            at=time.time() - 3700, remote_had=['local_s2']))
        code, out, _ = self.audit(items, '--json')
        remote = next(c for c in json.loads(out)['checks'] if c['check'] == 'remote_control')
        self.assertEqual(remote['status'], 'difference', remote)

    def test_audit_loaded_real_sequence_counts_open_and_deferred_archived_as_ok(self):
        items = self.audit_scene()
        self.record('s3', isArchived=True, createdAt=(time.time() - 7200) * 1000)
        self.rc_log(
            self.rc_off('local_s2'), self.rc_on('local_s2', 40),
            (70, '[info] [LocalSessionManager] Initialization succeeded — accountId=c, orgId=d, existingSessions=99'),
            (61, f'[info] Loaded 1 persisted sessions from {self.app}/c/d '
                 '(2 archived deferred, 1 of them unopened; hint used)'),
            (61, '[info] [LocalSessionManager] Initialization succeeded — accountId=c, orgId=d, existingSessions=1'),
            (56, f'[info] Loaded 0 persisted sessions from {self.app}/c/d '
                 '(2 archived deferred, 1 of them unopened; hint used)'),
            (39, f'[info] Loaded 1 deferred archived sessions from {self.app}/c/d (after_active, 120 ms)'),
        )
        code, out, _ = self.audit(items, '--json')
        check = next(c for c in json.loads(out)['checks'] if c['check'] == 'app_init')
        self.assertEqual(check['status'], 'ok', check)
        self.assertTrue(check['details'][0].startswith('1 sesiones abiertas y 2 archivadas cargadas a las '), check)

    def test_audit_loaded_reports_difference_when_records_are_missing(self):
        items = self.audit_scene()
        self.rc_log(
            self.rc_off('local_s2'), self.rc_on('local_s2', 40),
            (61, f'[info] Loaded 1 persisted sessions from {self.app}/c/d (hint used)'),
        )
        code, out, _ = self.audit(items, '--json')
        check = next(c for c in json.loads(out)['checks'] if c['check'] == 'app_init')
        self.assertEqual((code, check['status']), (1, 'difference'), check)
        self.assertIn('la app cargó 1 sesiones', check['details'][0])

    def test_audit_loaded_falls_back_to_legacy_init_lines(self):
        items = self.audit_scene()
        code, out, _ = self.audit(items, '--json')
        check = next(c for c in json.loads(out)['checks'] if c['check'] == 'app_init')
        self.assertEqual((code, check['status']), (0, 'ok'), check)
        self.assertTrue(check['details'][0].startswith('2 sesiones cargadas a las '), check)

    def test_audit_loaded_ignores_other_account_folder(self):
        items = self.audit_scene()
        self.rc_log(
            self.rc_off('local_s2'), self.rc_on('local_s2', 40),
            (61, f'[info] Loaded 2 persisted sessions from {self.app}/a/b (hint used)'),
        )
        code, out, _ = self.audit(items, '--json')
        check = next(c for c in json.loads(out)['checks'] if c['check'] == 'app_init')
        self.assertEqual((code, check['status']), (2, 'unknown'), check)

    def test_audit_loaded_returns_unknown_when_deferred_archived_not_loaded_yet(self):
        items = self.audit_scene()
        self.rc_log(
            self.rc_off('local_s2'), self.rc_on('local_s2', 40),
            (61, f'[info] Loaded 1 persisted sessions from {self.app}/c/d '
                 '(1 archived deferred, 1 of them unopened; hint used)'),
        )
        code, out, _ = self.audit(items, '--json')
        check = next(c for c in json.loads(out)['checks'] if c['check'] == 'app_init')
        self.assertEqual((code, check['status']), (2, 'unknown'), check)
        self.assertEqual(check['details'], ['la app aún no ha cargado las archivadas'])

    def test_audit_loaded_ignores_the_same_account_in_another_folder_of_the_app(self):
        items = self.audit_scene()
        self.rc_log(
            self.rc_off('local_s2'), self.rc_on('local_s2', 40),
            (65, f'[info] Loaded 0 persisted sessions from {self.app}-other-mode/c/d'),
            (61, f'[info] Loaded 2 persisted sessions from {self.app}/c/d (0 archived deferred, 0 of them unopened)'),
        )
        code, out, _ = self.audit(items, '--json')
        check = next(c for c in json.loads(out)['checks'] if c['check'] == 'app_init')
        self.assertEqual((code, check['status']), (0, 'ok'), check)
        self.assertTrue(check['details'][0].startswith('2 sesiones abiertas y 0 archivadas cargadas a las '), check)

    def test_sidebar_plan_lists_what_to_create_and_says_when_it_cannot_tell(self):
        self.audit_scene()
        mod = self.module()
        before = self.scope([('demo', ['local_s1', 'local_s2', 'local_archived'])], group_by='folder')
        self.record('archived', isArchived=True)
        items = self.storage_items(before, self.scope([('demo', ['local_s1'])], group_by='none'))
        buf = io.StringIO()
        with mock.patch.object(mod, 'read_storage', lambda: items), redirect_stdout(buf), \
                mock.patch.object(sys, 'argv', ['account-switch', 'sidebar-plan', '--json']):
            self.assertEqual(mod.main(), 0)
        plan = json.loads(buf.getvalue())
        self.assertEqual((plan['sections'], plan['view'], plan['empty']),
                         ([{'name': 'demo', 'exists': True, 'id': 'cg-demo-0', 'sessions': ['local_s2']}],
                          {'group_by': 'project'}, False))
        out = subprocess.run([sys.executable, SCRIPT, 'sidebar-plan', '--json'], capture_output=True, text=True,
                             timeout=60, env=self.env(ACCOUNT_SWITCH_APP_STORAGE=os.path.join(self.state, 'none')))
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertEqual(json.loads(out.stdout)['status'], 'unknown')

    def test_the_audit_is_asked_once_after_the_view_fix_in_a_task_and_after_done_elsewhere(self):
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.event([('hard1', 'hard')])
        mod = self.module()
        claimed = dict(self.saved_event(), claimed_at=time.time())
        self.assertNotIn('audit --notify', mod.steps(claimed, scheduled=True))   # the task's text runs it, after 6b
        self.assertIn('account-switch audit --notify', mod.steps(claimed, scheduled=False))
        out = subprocess.run([sys.executable, SCRIPT, 'brief', '--scheduled', '--wait', '1'], capture_output=True,
                             text=True, env=self.env(CLAUDE_CODE_SESSION_ID='task1'), timeout=60)
        self.assertIn('local_hard1', self.with_list(out.stdout, 'scheduled-task:task1'))
        self.assertNotIn('audit --notify', out.stdout)

    def test_the_tasks_apply_only_the_view_and_audit_after_done(self):
        for name in ('account-switch-resume', 'reanimar-supervisoras'):
            task = (REPO_ROOT / f'global/scheduled-tasks/{name}/SKILL.md').read_text(encoding='utf-8')
            self.assertIn('account-switch sidebar-plan --json', task)
            self.assertIn('mcp__ccd_sidebar__set_view', task)
            self.assertIn('account-switch audit --notify', task)
            self.assertLess(task.index('account-switch done'), task.index('account-switch audit --notify'))
            block = task[task.index('Prohibido en esta tarea'):]
            self.assertIn('`mcp__ccd_sidebar__move_sessions`', block)
            self.assertNotIn('move_sessions', task[:task.index('Prohibido en esta tarea')])


    # --- the sidebar comes back without him: a supervisor claims the plan (2026-12-11, R3) -----------------------------

    def sidebar_cmd(self, items, *args, clock=None):
        """(exit code, stdout) of `sidebar-plan` in-process with the given storage items and clock."""
        mod = self.module()
        buf = io.StringIO()
        with mock.patch.object(mod, 'read_storage', lambda: items), mock.patch.object(mod, 'now', lambda: clock[0]), \
                mock.patch.dict(os.environ, self.env(), clear=True), redirect_stdout(buf), \
                mock.patch.object(sys, 'argv', ['account-switch', 'sidebar-plan', *args]):
            code = mod.main()
        return code, buf.getvalue()

    def test_the_sidebar_plan_goes_to_one_session_at_a_time_expires_and_is_closed_by_its_claimant(self):
        self.audit_scene()
        before = self.scope([('demo', ['local_s1', 'local_s2'])], group_by='folder')
        items = self.storage_items(before, self.scope(group_by='folder'))
        clock = [time.time()]
        code, out = self.sidebar_cmd(items, '--json', clock=clock)   # read-only without --claim
        self.assertEqual(json.loads(out)['sections'][0]['name'], 'demo')
        self.assertNotIn('sidebar', self.saved_event())
        code, out = self.sidebar_cmd(items, '--claim', '--session', 'sup-a', clock=clock)
        self.assertEqual(code, 0)
        self.assertIn('créala con mcp__ccd_sidebar__create_section', out)
        self.assertIn('local_s1, local_s2', out)
        self.assertIn('sidebar-plan --applied', out)
        code, out = self.sidebar_cmd(items, '--claim', '--json', '--session', 'sup-b', clock=clock)
        plan = json.loads(out)
        self.assertEqual((plan['sections'], plan['view'], plan['empty']), ([], {}, True))
        self.assertIn('la está aplicando sup-a hasta las', plan['holder'])
        self.assertIn('Barra lateral: la está aplicando sup-a', self.run_cmd('status'))
        self.assertEqual(self.sidebar_cmd(items, '--applied', '--session', 'sup-b', clock=clock)[0], 1)
        # claimed and never applied: offered again once the claim expires
        clock[0] += 16 * 60
        code, out = self.sidebar_cmd(items, '--claim', '--json', '--session', 'sup-b', clock=clock)
        self.assertEqual(json.loads(out)['sections'][0]['sessions'], ['local_s1', 'local_s2'])
        self.assertEqual(self.sidebar_cmd(items, '--applied', '--session', 'sup-a', clock=clock)[0], 1)
        code, out = self.sidebar_cmd(items, '--applied', '--session', 'sup-b', clock=clock)
        self.assertEqual(code, 0, out)
        code, out = self.sidebar_cmd(items, '--claim', '--session', 'sup-c', clock=clock)
        self.assertIn('Nada que hacer: ya la aplicó sup-b', out)
        self.assertIn('Barra lateral: aplicada por sup-b', self.run_cmd('status'))
        # a claim needs to know who asks
        self.assertEqual(self.sidebar_cmd(items, '--claim', clock=clock)[0], 1)

    def test_the_sidebar_plan_reuses_a_section_of_the_same_name_and_skips_what_is_filed(self):
        self.audit_scene()
        before = self.scope([('demo', ['local_s1', 'local_s2'])], group_by='folder')
        items = self.storage_items(before, self.scope([('demo', ['local_s1'])], group_by='folder'))
        code, out = self.sidebar_cmd(items, '--claim', '--session', 'sup-a', clock=[time.time()])
        self.assertIn('ya existe (id cg-demo-0): no la crees otra vez', out)
        self.assertNotIn('create_section', out)
        self.assertIn('solo estas: local_s2', out)
        # nothing missing: the claim closes itself, nothing to apply
        items = self.storage_items(before, before)
        self.event([('s1', 'soft')], at=time.time() - 60, claimed_by='me', claimed_at=time.time() - 50, done=True)
        code, out = self.sidebar_cmd(items, '--claim', '--session', 'sup-a', clock=[time.time()])
        self.assertIn('nada que hacer', out)
        self.assertEqual(self.saved_event()['sidebar']['applied_by'], 'sup-a')

    def test_a_supervisor_gets_the_sidebar_sentence_and_a_paused_one_does_not(self):
        mod = self.module()
        text = mod.supervisor_text()
        self.assertEqual(text, mod.watcher_text() + mod.SIDEBAR_NOTE)
        for part in ('account-switch sidebar-plan --claim', 'mcp__ccd_sidebar__create_section',
                     'mcp__ccd_sidebar__move_sessions', 'mcp__ccd_sidebar__set_view', 'nunca borres ni renombres',
                     'account-switch sidebar-plan --applied'):
            self.assertIn(part, text)
        self.assertNotIn('\n', text)
        rows = [{'sessionId': 'local_s', 'cliSessionId': 's', 'title': 's', 'kind': 'watcher'},
                {'sessionId': 'local_p', 'cliSessionId': 'p', 'title': 'p', 'kind': 'watcher', 'paused': True}]
        lines = mod.send_blocks(rows)
        self.assertEqual(self.sent_text(lines, 'local_s'), text)
        self.assertEqual(self.sent_text(lines, 'local_p'), mod.watcher_text() + mod.PAUSED_WATCHER_NOTE)

        def accepts(row, sent):
            return any(form.fullmatch(sent) for form in mod.notice_forms(row))
        # the brake: what it passed before, plus the new sentence; nothing else
        self.assertTrue(accepts(rows[0], text))
        self.assertTrue(accepts(rows[0], mod.watcher_text()))
        self.assertTrue(accepts(rows[0], mod.watcher_text() + mod.PAUSED_WATCHER_NOTE))
        self.assertFalse(accepts(rows[0], text + ' Y reanuda el proyecto.'))
        self.assertFalse(accepts(rows[1], text))
        self.assertFalse(accepts(rows[1], mod.watcher_text() + mod.PAUSED_WATCHER_NOTE + mod.SIDEBAR_NOTE))
        self.assertTrue(accepts(rows[1], mod.watcher_text() + mod.PAUSED_WATCHER_NOTE))

    def test_the_sidebar_is_notified_only_after_its_grace_once_and_with_the_command(self):
        items = self.audit_scene()
        before = self.scope([('demo', ['local_s1', 'local_s2'])], group_by='folder')
        items = self.storage_items(before, self.scope(group_by='folder'))
        code, out, _ = self.audit(items, '--notify')
        self.assertEqual(code, 1, out)
        self.assertFalse(self.notified.called)                    # a supervisor may still apply it
        self.assertEqual(self.late_audit.call_count, 1)           # and a timer audits again after the grace
        self.assertGreaterEqual(self.late_audit.call_args[0][1], 25 * 60)
        self.audit(items, '--notify')
        self.assertFalse(self.late_audit.called)                  # one timer per switch
        event = self.saved_event()
        event['at'] = time.time() - 31 * 60                       # the grace is over and nobody applied it
        with open(os.path.join(self.state, 'event.json'), 'w') as fh:
            json.dump(event, fh)
        code, out, _ = self.audit(items, '--notify', '--event', event['id'])
        self.assertTrue(self.notified.called)
        self.assertIn('sidebar-plan --claim', self.notified.call_args[0][1])
        self.audit(items, '--notify')
        self.assertFalse(self.notified.called)                    # told once per switch
        code, out, _ = self.audit(items, '--notify', '--event', 'another-switch')
        self.assertEqual((code, out), (0, ''))                    # a late timer of an earlier switch does nothing
        # applied by a supervisor in time: never told
        event = self.saved_event()
        event.pop('audit_notified')
        event['sidebar'] = {'claimed_by': 'sup-a', 'claimed_at': time.time(), 'applied_at': time.time(),
                            'applied_by': 'sup-a'}
        with open(os.path.join(self.state, 'event.json'), 'w') as fh:
            json.dump(event, fh)
        self.audit(items, '--notify')
        self.assertFalse(self.notified.called)

    def test_the_rule_and_the_tasks_say_who_applies_the_sidebar(self):
        rule = (REPO_ROOT / 'global/rules/cambio-de-cuenta.md').read_text(encoding='utf-8')
        self.assertIn('la supervisora que recibe el aviso (`sidebar-plan --claim`)', rule)
        self.assertNotIn('Bypass permissions con `account-switch sidebar-plan`', rule)
        self.assertRegex(rule, r'nadie lo hace en 30 min, se le avisa a él con la orden que las aplica')
        for name in ('account-switch-resume', 'reanimar-supervisoras'):
            task = (REPO_ROOT / f'global/scheduled-tasks/{name}/SKILL.md').read_text(encoding='utf-8')
            self.assertIn('las aplica una supervisora', task)
            # remote-next before done: once the switch is done the message gate refuses its texts
            self.assertLess(task.index('account-switch remote-next'), task.index('account-switch done'))
            self.assertLess(task.index('account-switch done'), task.index('account-switch audit --notify'))

    # --- the cold-wake budget on every plan (D7) -------------------------------------------------------------------

    def budget_on(self, new_grants=2):
        """Turn the budget on in the fake HOME and install a heavy-job stand-in whose `wake-admit` grants `new_grants`
        targets per call that it has not granted before (a target granted earlier stays granted, as in the ledger).
        The number lives in a file so a test changes it between calls."""
        folder = os.path.join(self.home, '.claude', 'toolkit', 'config')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, 'heavy-job.json'), 'w') as fh:
            json.dump({'wake_budget': {'enabled': True}}, fh)
        self.hj_log = os.path.join(self.tasks, 'budget.log')
        self.hj_new = os.path.join(self.tasks, 'budget-new')
        self.hj_seen = os.path.join(self.tasks, 'budget-seen')
        self.set_new_grants(new_grants)
        path = os.path.join(self.tasks, 'fake-budget-heavy-job')
        with open(path, 'w') as fh:
            fh.write(f"""#!{sys.executable}
import json, os, sys
args = sys.argv[1:]
open({self.hj_log!r}, 'a').write(' '.join(args) + '\\n')
if args[0] != 'wake-admit':
    sys.exit(0)
targets = args[args.index('--target') + 1:args.index('--json')]
room = int(open({self.hj_new!r}).read())
seen = set(open({self.hj_seen!r}).read().split()) if os.path.exists({self.hj_seen!r}) else set()
results = []
for t in targets:
    if t in seen:
        ok = True
    elif room > 0:
        room -= 1
        seen.add(t)
        ok = True
    else:
        ok = False
    results.append({{'target': t, 'verdict': 'GRANT' if ok else 'WAIT', 'reason': 'ok' if ok else 'budget'}})
open({self.hj_seen!r}, 'w').write(' '.join(sorted(seen)))
done = all(r['verdict'] == 'GRANT' for r in results)
print(json.dumps({{'enabled': True, 'source': 'account-switch', 'results': results, 'all_granted': done}}))
sys.exit(0 if done else 75)
""")
        os.chmod(path, 0o755)
        self.budget_job = path
        return path

    def set_new_grants(self, n):
        with open(self.hj_new, 'w') as fh:
            fh.write(str(n))

    def budget_log(self):
        with open(self.hj_log) as fh:
            return fh.read().splitlines()

    def budget_module(self):
        """The script as a module with the stand-in heavy-job and the budget on (in-process it would read the real
        HOME's config, so the switch is patched, not the file)."""
        mod = self.module()
        mod.HEAVY_JOB = self.budget_job
        patcher = mock.patch.object(mod, 'wake_budget_on', lambda: True)
        patcher.start()
        self.addCleanup(patcher.stop)
        return mod

    def five_stopped(self):
        for i in range(1, 6):
            self.transcript(f'hard{i}', [user('x'), answer(LIMIT, error=True)])
        return [(f'hard{i}', 'hard') for i in range(1, 6)]

    def mine_budget(self, *args):
        return self.run_rc('mine', *args, sid='me')

    def run_with_budget(self, *args, sid='me'):
        out = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, timeout=60,
                             env=self.env(CLAUDE_CODE_SESSION_ID=sid, ACCOUNT_SWITCH_HEAVY_JOB=self.budget_job))
        return out.returncode, out.stdout

    def test_a_large_plan_is_resumed_in_waves_and_nothing_is_dropped(self):
        self.budget_on(2)
        self.claimed_event(sessions=self.five_stopped(), admission={})
        rc, out = self.run_with_budget('mine')
        self.assertEqual(rc, 0, out)
        self.assertIn('   - local_hard1 · hard1', out)
        self.assertIn('   - local_hard2 · hard2', out)
        self.assertNotIn('   - local_hard3 · hard3', out)
        self.assertIn('Aplazadas por memoria', out)
        for i in (3, 4, 5):
            self.assertIn(f'- hard{i} (local_hard{i}) · aplazada: memoria', out)
        event = self.saved_event()
        rows = {r['sessionId']: r for r in event['sessions']}
        self.assertTrue(event['admission']['memory'])
        self.assertEqual({k for k, r in rows.items() if r.get('resume_why') == 'memoria'},
                         {'local_hard3', 'local_hard4', 'local_hard5'})
        self.assertEqual(len(rows), 5)   # none dropped from the list
        self.assertEqual(set(event['admission']['memory_deferred']),
                         {'local_hard3', 'hard3', 'local_hard4', 'hard4', 'local_hard5', 'hard5'})   # what fallback-gate holds
        # the first two got their text: the next wave of `mine` takes the next ones, never the ones already sent
        self.transcript('hard1', [self.delivery()])
        self.transcript('hard2', [self.delivery()])
        rc, out = self.run_with_budget('mine')
        self.assertIn('   - local_hard3 · hard3', out)
        self.assertIn('   - local_hard4 · hard4', out)
        self.assertNotIn('   - local_hard1 · hard1', out)
        self.assertIn('- hard5 (local_hard5) · aplazada: memoria', out)

    def test_the_budget_is_asked_with_the_supervisors_first(self):
        self.budget_on(1)
        self.claimed_event(sessions=[('hard1', 'hard'), ('hard2', 'hard'), ('sup', 'watcher')])
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.transcript('hard2', [user('x'), answer(LIMIT, error=True)])
        rc, out = self.run_with_budget('mine')
        self.assertEqual(rc, 0, out)
        self.assertIn('wake-admit --source account-switch --target local_sup local_hard1 local_hard2 --json',
                      self.budget_log()[0])
        self.assertIn('   - local_sup · sup', out)
        self.assertNotIn('   - local_hard1 · hard1', out)
        self.assertIn('- hard1 (local_hard1) · aplazada: memoria', out)

    def test_mine_wait_asks_again_until_a_row_is_granted(self):
        self.budget_on(0)
        self.claimed_event(sessions=self.five_stopped()[:2])
        mod = self.budget_module()
        buf = io.StringIO()
        sleeps = []

        def pause(seconds):
            sleeps.append(seconds)
            self.set_new_grants(1)   # the machine has room now

        with mock.patch.object(mod, 'pause', pause), redirect_stdout(buf), \
                mock.patch.object(sys, 'argv', ['account-switch', 'mine', '--session', 'me', '--wait', '60']):
            self.assertEqual(mod.main(), 0)
        self.assertEqual(len(sleeps), 1)
        self.assertIn('   - local_hard1 · hard1', buf.getvalue())
        self.assertNotIn('   - local_hard2 · hard2', buf.getvalue())
        self.assertIn('- hard2 (local_hard2) · aplazada: memoria', buf.getvalue())

    def test_mine_without_wait_does_not_wait_and_the_wait_is_bounded(self):
        self.budget_on(0)
        self.claimed_event(sessions=self.five_stopped()[:2])
        mod = self.budget_module()
        for argv, bound in ((['mine', '--session', 'me'], 0), (['mine', '--session', 'me', '--wait', '9999'], 100)):
            clock = [time.time()]
            buf = io.StringIO()
            with mock.patch.object(mod, 'now', lambda: clock[0]), \
                    mock.patch.object(mod, 'pause', lambda s: clock.__setitem__(0, clock[0] + s)), redirect_stdout(buf), \
                    mock.patch.object(sys, 'argv', ['account-switch', *argv]):
                start = clock[0]
                self.assertEqual(mod.main(), 0)
            self.assertAlmostEqual(clock[0] - start, bound, delta=16)
            self.assertIn('Ninguna sesión admitida en esta ola.', buf.getvalue())
            self.assertIn('aplazada: memoria', buf.getvalue())

    # --- the resume approval on every plan (change resume-cost-approval, 5.3) -------------------------------------

    def approval_on(self, verdicts=None):
        """Install the stand-in `resume-approval` (it records its calls) and answer `verdicts` {id: [verdict, reason]};
        every other target is granted."""
        from scripts.toolkit.tests.pieces._fake_approval import FakeApproval
        self.fake_approval = FakeApproval(self.tasks)
        self.fake_approval.verdicts(verdicts or {})
        config = os.path.join(self.home, '.claude', 'toolkit', 'config')   # waiting for his yes is only under `him`
        os.makedirs(config, exist_ok=True)
        with open(os.path.join(config, 'resume-approval.json'), 'w') as fh:
            json.dump({'decided_by': 'him'}, fh)
        return self.fake_approval.path

    def run_with_approval(self, *args, sid='me'):
        out = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, timeout=60,
                             env=self.env(CLAUDE_CODE_SESSION_ID=sid, SUPERVISOR_RESUME_APPROVAL=self.fake_approval.path))
        return out.returncode, out.stdout

    def test_an_expensive_row_waits_for_approval_and_the_cheap_one_goes(self):
        self.approval_on({'local_hard2': ['WAIT approval', '400 000 tokens']})
        self.claimed_event(sessions=[('hard1', 'hard'), ('hard2', 'hard')], admission={})
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.transcript('hard2', [user('x'), answer(LIMIT, error=True)])
        rc, out = self.run_with_approval('mine')
        self.assertEqual(rc, 0, out)
        self.assertIn('   - local_hard1 · hard1', out)
        self.assertNotIn('   - local_hard2 · hard2', out)
        self.assertIn('- hard2 (local_hard2) · aplazada: aprobación', out)
        self.assertIn('Aplazadas por aprobación', out)
        rows = {r['sessionId']: r for r in self.saved_event()['sessions']}
        self.assertEqual('aprobación', rows['local_hard2']['resume_why'])
        self.assertTrue(rows['local_hard2']['resume_deferred'])
        self.assertTrue(self.saved_event()['admission']['approval'])
        self.assertIn('local_hard2', self.saved_event()['admission']['approval_deferred'])   # what fallback-gate holds
        # it asks as a peek: the sender gate spends the approval at the send
        call = self.fake_approval.admits()[0]['args']
        self.assertIn('--peek', call)
        self.assertEqual('account-switch', call[call.index('--source') + 1])

    def test_a_refused_row_is_final_and_leaves_the_pending_list(self):
        self.approval_on({'local_hard2': ['DENIED', 'denied']})
        self.claimed_event(sessions=[('hard1', 'hard'), ('hard2', 'hard')], admission={})
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.transcript('hard2', [user('x'), answer(LIMIT, error=True)])
        rc, out = self.run_with_approval('mine')
        self.assertNotIn('local_hard2', out)   # a refusal is settled: nothing is owed to it, and it is not listed
        rows = {r['sessionId']: r for r in self.saved_event()['sessions']}
        self.assertEqual('denegada', rows['local_hard2']['resume_why'])
        self.transcript('hard1', [*self.told()])
        rc, out = self.run_with_approval('mine')
        self.assertIn('No falta ninguna', out)   # a refusal is not a pending resume

    def test_a_row_released_by_his_yes_goes_on_the_next_ask(self):
        self.approval_on({'local_hard1': ['WAIT approval', 'tokens']})
        self.claimed_event(sessions=[('hard1', 'hard')], admission={})
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        rc, out = self.run_with_approval('mine')
        self.assertNotIn('   - local_hard1 · hard1', out)
        self.fake_approval.verdicts({})
        rc, out = self.run_with_approval('mine')
        self.assertIn('   - local_hard1 · hard1', out)
        rows = {r['sessionId']: r for r in self.saved_event()['sessions']}
        self.assertFalse(rows['local_hard1'].get('resume_deferred'))

    def test_mine_renews_the_claim_while_rows_wait_for_approval(self):
        self.approval_on({'local_hard1': ['WAIT approval', 'tokens']})
        claimed = time.time() - 25 * 60
        self.claimed_event(sessions=[('hard1', 'hard')], claimed_at=claimed, admission={})
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.run_with_approval('mine')
        event = self.saved_event()
        self.assertEqual(event['claimed_at'], claimed)
        self.assertAlmostEqual(event['claim_renewed_at'], time.time(), delta=10)

    def run_with_both(self, *args, sid='me'):
        """The script with the stand-in budget and the stand-in approval both on (the two steps of the same pass)."""
        out = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, timeout=60,
                             env=self.env(CLAUDE_CODE_SESSION_ID=sid, ACCOUNT_SWITCH_HEAVY_JOB=self.budget_job,
                                          SUPERVISOR_RESUME_APPROVAL=self.fake_approval.path))
        return out.returncode, out.stdout

    def test_a_row_waiting_for_approval_never_spends_a_grant_of_the_memory_budget(self):
        self.budget_on(5)
        self.approval_on({'local_hard1': ['WAIT approval', '400 000 tokens']})
        self.claimed_event(sessions=[('hard1', 'hard'), ('hard2', 'hard')], admission={})
        for name in ('hard1', 'hard2'):
            self.transcript(name, [user('x'), answer(LIMIT, error=True)])
        rc, out = self.run_with_both('mine')
        self.assertEqual(0, rc, out)
        asked = ' '.join(self.budget_log())
        self.assertIn('local_hard2', asked)
        self.assertNotIn('local_hard1', asked)   # the budget was asked only for the rows the approval let through
        rows = {r['sessionId']: r for r in self.saved_event()['sessions']}
        self.assertEqual('aprobación', rows['local_hard1']['resume_why'])
        self.assertFalse(rows['local_hard2'].get('resume_deferred'))

    def test_two_reasons_in_one_pass_each_keep_their_own_notice_and_the_claim_alive(self):
        self.budget_on(0)   # the budget grants nobody: every row the approval lets through waits for memory
        self.approval_on({'local_hard1': ['WAIT approval', '400 000 tokens']})
        claimed = time.time() - 25 * 60
        self.claimed_event(sessions=[('hard1', 'hard'), ('hard2', 'hard')], claimed_at=claimed, admission={})
        for name in ('hard1', 'hard2'):
            self.transcript(name, [user('x'), answer(LIMIT, error=True)])
        rc, out = self.run_with_both('mine')
        self.assertEqual(0, rc, out)
        event = self.saved_event()
        rows = {r['sessionId']: r for r in event['sessions']}
        self.assertEqual('aprobación', rows['local_hard1']['resume_why'])   # the first reason that holds a row names it
        self.assertEqual('memoria', rows['local_hard2']['resume_why'])
        self.assertIn('Aplazadas por aprobación', out)
        self.assertIn('Aplazadas por memoria', out)
        self.assertIn('- hard1 (local_hard1) · aplazada: aprobación', out)
        self.assertIn('- hard2 (local_hard2) · aplazada: memoria', out)
        # each list holds only its own rows: the gate holds the stopped-task notice of both
        self.assertEqual(['local_hard2'], [i for i in event['admission']['memory_deferred'] if i.startswith('local_')])
        self.assertEqual(['local_hard1'], [i for i in event['admission']['approval_deferred'] if i.startswith('local_')])
        self.assertAlmostEqual(event['claim_renewed_at'], time.time(), delta=10)
        self.assertEqual(claimed, event['claimed_at'])

    def test_a_claim_renewed_while_rows_wait_for_approval_is_not_hollow_and_an_old_one_is(self):
        mod = self.module()
        self.approval_on({'local_hard1': ['WAIT approval', '400 000 tokens']})
        old = time.time() - mod.HOLLOW_CLAIM - 5
        self.claimed_event(sessions=[('hard1', 'hard')], claimed_at=old, at=time.time() - 400, admission={})
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        # nobody renewed it and its session ran no turn since it claimed: the rescue may take the event
        self.assertIsNotNone(mod.rescue_due())
        rc, out = self.run_with_approval('mine')    # the claimant is alive and its row waits for his yes
        self.assertEqual(0, rc, out)
        self.assertIsNone(mod.rescue_due(), 'a claim renewed while rows wait for his approval holds the event')
        event = self.saved_event()
        self.assertEqual(old, event['claimed_at'])
        self.assertTrue(mod.live_claim(event))

    def test_the_approval_off_changes_nothing_in_mine(self):
        self.approval_on({'local_hard1': ['WAIT approval', 'tokens']})
        self.claimed_event(sessions=[('hard1', 'hard')], admission={})
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        out = subprocess.run([sys.executable, SCRIPT, 'mine'], capture_output=True, text=True, timeout=60,
                             env=self.env(CLAUDE_CODE_SESSION_ID='me', SUPERVISOR_RESUME_APPROVAL='off')).stdout
        self.assertIn('   - local_hard1 · hard1', out)
        self.assertEqual([], self.fake_approval.calls())

    def test_remote_next_defers_a_short_text_whose_session_waits_for_approval(self):
        self.approval_on({'local_idle1': ['WAIT approval', 'tokens']})
        self.remote_scene()
        event = self.saved_event()
        event.update(claimed_by='claimer', claimed_at=time.time() - 60)
        with open(os.path.join(self.state, 'event.json'), 'w') as fh:
            json.dump(event, fh)
        self.rc_log(self.rc_off('local_idle1'))
        rc, out = self.run_with_approval('remote-next', '--wait', '0', sid='claimer')
        self.assertEqual(0, rc, out)
        self.assertTrue(out.startswith('WAIT:'), out)
        row = next(r for r in self.saved_event()['sessions'] if r['sessionId'] == 'local_idle1')
        self.assertEqual(('deferred', 'approval'), (row['wake'], row['why']))
        call = self.fake_approval.admits()[0]['args']
        self.assertEqual('rc-ping', call[call.index('--source') + 1])
        self.assertIn('--peek', call)

    def test_mine_renews_the_claim_while_rows_wait_for_memory_and_never_rewrites_claimed_at(self):
        self.budget_on(0)
        claimed = time.time() - 25 * 60
        self.claimed_event(sessions=self.five_stopped()[:2], claimed_at=claimed)
        rc, out = self.run_with_budget('mine')
        self.assertEqual(rc, 0, out)
        event = self.saved_event()
        self.assertEqual(event['claimed_at'], claimed)
        self.assertAlmostEqual(event['claim_renewed_at'], time.time(), delta=10)
        deadline = time.strftime('%H:%M', time.localtime(event['claim_renewed_at'] + 30 * 60))
        self.assertIn(f'Sí: el aviso es tuyo hasta las {deadline}.', out)
        # the original window is over, the renewed one is not: the claimant is still the claimant
        event['claimed_at'] = time.time() - 40 * 60
        with open(os.path.join(self.state, 'event.json'), 'w') as fh:
            json.dump(event, fh)
        self.assertEqual(self.run_with_budget('mine')[0], 0)
        self.assertEqual(self.run_with_budget('done')[0], 0)
        # without the renewal the same window is over
        self.claimed_event(sessions=self.five_stopped()[:2], claimed_at=time.time() - 40 * 60)
        self.assertEqual(self.run_with_budget('mine')[0], 1)

    def test_a_renewal_never_outlives_the_switch(self):
        self.budget_on(0)
        self.claimed_event(sessions=self.five_stopped()[:2], at=time.time() - 7 * 3600)
        rc, out = self.run_with_budget('mine')
        self.assertEqual(rc, 1, out)
        self.assertIn('el cambio de cuenta ya terminó', out)
        self.assertNotIn('claim_renewed_at', self.saved_event())

    def test_the_renewed_claim_still_blocks_another_claimant_and_release_clears_it(self):
        self.budget_on(0)
        mod = self.module()
        event = {'id': 't', 'at': time.time() - 3000, 'claimed_by': 'me', 'claimed_at': time.time() - 20 * 60,
                 'claim_renewed_at': time.time() - 60}
        self.assertTrue(mod.live_claim(event))
        event.pop('claim_renewed_at')
        self.assertFalse(mod.live_claim(event))   # CLAIM_TTL is 15 min: the old claim alone would not hold
        self.claimed_event(sessions=self.five_stopped()[:1], claimed_at=time.time() - 20 * 60,
                           claim_renewed_at=time.time() - 60)
        self.assertEqual(self.run_with_budget('release')[0], 0)
        self.assertNotIn('claim_renewed_at', self.saved_event())

    def test_the_audit_does_not_count_a_row_deferred_by_memory(self):
        mod = self.module()
        event = {'id': 't', 'at': time.time() - 3000, 'to': ['c', 'd'], 'done': True, 'claimed_at': time.time() - 2000,
                 'sessions': [{'sessionId': 'local_a', 'cliSessionId': 'a', 'title': 'a', 'kind': 'hard',
                               'resume_deferred': True, 'resume_why': 'memoria'}]}
        check = mod.audit_resumed(event)
        self.assertEqual(check['status'], 'ok')
        self.assertIn('aplazada (memoria)', ' '.join(check['details']))

    def test_the_steps_say_how_to_work_through_the_memory_waves_only_when_the_budget_is_in_use(self):
        mod = self.module()
        base = {'id': 't', 'at': time.time() - 60, 'claimed_at': time.time(), 'sessions': [], 'to': ['c', 'd']}
        self.assertNotIn('Admisión por memoria', mod.steps(base))
        text = mod.steps(dict(base, admission={'memory': True}))
        self.assertIn('Admisión por memoria', text)
        self.assertIn('mine --wait 100', text)
        self.assertIn('Ninguna se pierde', text)

    def test_the_budget_off_asks_nothing_and_changes_nothing(self):
        self.budget_on(0)
        os.remove(os.path.join(self.home, '.claude', 'toolkit', 'config', 'heavy-job.json'))   # off: the default
        self.claimed_event(sessions=self.five_stopped())
        rc, out = self.run_with_budget('mine')
        self.assertEqual(rc, 0, out)
        for i in range(1, 6):
            self.assertIn(f'   - local_hard{i} · hard{i}', out)
        self.assertNotIn('memoria', out)
        self.assertFalse(os.path.exists(self.hj_log))
        self.assertNotIn('memory', self.saved_event().get('admission', {}))

    def test_a_heavy_job_that_does_not_know_the_command_or_answers_no_json_grants_everything(self):
        self.budget_on(0)
        mod = self.module()
        for body in ('import sys\nsys.exit(2)\n', 'print("no json here")\n', 'import sys\nsys.exit(75)\n'):
            path = os.path.join(self.tasks, 'odd-heavy-job')
            with open(path, 'w') as fh:
                fh.write(f'#!{sys.executable}\n{body}')
            os.chmod(path, 0o755)
            with mock.patch.object(mod, 'HEAVY_JOB', path), mock.patch.object(mod, 'wake_budget_on', lambda: True):
                self.assertIsNone(mod.wake_budget(['local_a']), body)
        with mock.patch.object(mod, 'HEAVY_JOB', os.path.join(self.tasks, 'missing')), \
                mock.patch.object(mod, 'wake_budget_on', lambda: True):
            self.assertIsNone(mod.wake_budget(['local_a']))

    def test_remote_next_asks_the_budget_instead_of_its_own_memory_check_when_it_is_on(self):
        self.budget_on(1)
        self.many_remote([1, 2, 3])
        mod = self.budget_module()
        clock = [time.time()]
        code, out = self.next_remote(mod, clock)
        self.assertEqual((code, out['status']), (0, 'send'))
        self.assertEqual([r['sessionId'] for r in out['rows']], ['local_r0'])
        self.assertEqual(self.wakes()['local_r1'], ('deferred', 'memory'))
        self.assertEqual(self.wakes()['local_r2'], ('queued', None))
        self.assertEqual(self.budget_log(), ['wake-admit --source account-switch --target local_r0 local_r1 --json'])
        self.assertNotIn('memory --need', ' '.join(self.budget_log()))

    # --- 2026-12-21: the SessionStart hook and the fallback gate never race the switch -------------------------------

    def fallback_state(self, episode=7, mode='fallback'):
        path = os.path.join(self.home, '.claude', 'state', 'fallback-mode', 'state.json')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as fh:
            json.dump({'mode': mode, 'episode': episode, 'since': time.time() - 3600, 'entered_key': 'K1',
                       'reason': {'kind': 'window', 'window': 'five_hour', 'utilization': 95},
                       'written_at': time.time()}, fh)
        return os.path.dirname(path)

    def gate_config(self, **extra):
        config_dir = os.path.join(self.home, '.claude', 'toolkit', 'config')
        os.makedirs(config_dir, exist_ok=True)
        with open(os.path.join(config_dir, 'fallback-mode.json'), 'w') as fh:
            json.dump({'enabled': True, 'provider': {'model': 'm:cloud'},
                       'held_prompt_prefixes': ['<scheduled-task'], **extra}, fh)
        return config_dir

    def gate(self, event='UserPromptSubmit', session='S', prompt=None, tool='Read', tool_input=None, origin=None):
        payload = {'hook_event_name': event, 'session_id': session, 'cwd': self.home}
        if event == 'UserPromptSubmit':
            payload.update(prompt=prompt, origin={'kind': origin} if origin else None)
        else:
            payload.update(tool_name=tool, tool_input=tool_input or {})
        env = {k: v for k, v in self.env().items()
               if not k.startswith(('CLAUDE_FALLBACK', 'FALLBACK_MODE_'))
               and k not in ('CLAUDE_PROJECT_DIR', 'FALLBACK_MODE_NOW')}
        env.update(CLAUDE_TOOLKIT_CONFIG_DIR=os.path.join(self.home, '.claude', 'toolkit', 'config'),
                   FALLBACK_MODE_HOME=os.path.join(self.home, '.claude', 'state', 'fallback-mode'),
                   FALLBACK_MODE_ACCOUNT_SWITCH=SCRIPT)
        out = subprocess.run([sys.executable, GATE], input=json.dumps(payload), capture_output=True, text=True,
                             env=env, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stderr, '', out.stderr)
        return json.loads(out.stdout) if out.stdout.strip() else None

    def test_a_scheduled_task_session_does_not_claim_at_session_start(self):
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.event([('hard1', 'hard')], at=time.time() - 200)
        for task, cli in (('account-switch-resume', 'resumer'), ('reanimar-supervisoras', 'reviver')):
            with self.subTest(task=task):
                self.record(cli, scheduledTaskId=task)
                self.assertEqual(self.hook(sid=cli, mode='bypassPermissions'), '')
                self.assertIsNone(self.saved_event()['claimed_by'])
        self.assertIn('local_hard1', self.hook(sid='ordinary', mode='bypassPermissions'))
        self.assertEqual(self.saved_event()['claimed_by'], 'ordinary')

    def test_this_sessions_claim_leaves_the_revive_prompt_the_switch_budget_and_another_sessions_the_revival_budget(self):
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        self.event([('hard1', 'hard')], at=time.time() - 200)
        self.record('reviver', scheduledTaskId='reanimar-supervisoras')
        state_dir = self.fallback_state(episode=7)
        self.gate_config()
        # the revive task's SessionStart does not claim: the rescue is still due and its prompt passes
        self.assertEqual(self.hook(sid='reviver', mode='bypassPermissions'), '')
        self.assertIsNone(self.saved_event()['claimed_by'])
        prompt = '<scheduled-task name="reanimar-supervisoras" file="x">\nsynthetic brief'
        self.assertIsNone(self.gate(prompt=prompt, session='reviver'))
        self.assertFalse(os.path.exists(os.path.join(state_dir, 'held-7.jsonl')))
        with open(os.path.join(state_dir, 'sessions', 'reviver.json')) as fh:
            record = json.load(fh)
        self.assertTrue(record['switch'], 'while the rescue is due its turn is the switch\'s: no budget')
        # another session's live claim ends the rescue: the prompt is still the revival task's (it wakes the dead
        # supervisors of an episode), but its turn carries the hand-off budget and no longer the switch's freedom
        self.assertIn('local_hard1', self.hook(sid='other', mode='bypassPermissions'))
        self.assertEqual(self.saved_event()['claimed_by'], 'other')
        self.assertIsNone(self.gate(prompt=prompt, session='reviver'))
        self.assertFalse(os.path.exists(os.path.join(state_dir, 'held-7.jsonl')))
        with open(os.path.join(state_dir, 'sessions', 'reviver.json')) as fh:
            record = json.load(fh)
        self.assertFalse(record['switch'])
        self.assertTrue(record['noticed'])
        # an ordinary scheduled task is held whoever claims the switch
        other_task = '<scheduled-task name="other-scheduled-task" file="x">\nsynthetic brief'
        self.assertEqual(self.gate(prompt=other_task, session='reviver')['decision'], 'block')
        self.assertTrue(os.path.exists(os.path.join(state_dir, 'held-7.jsonl')))

    def test_a_hollow_claim_does_not_hold_the_event_for_the_rescue(self):
        mod = self.module()
        self.transcript('hard1', [user('x'), answer(LIMIT, error=True)])
        old = time.time() - mod.HOLLOW_CLAIM - 5
        self.event([('hard1', 'hard')], at=time.time() - 400, claimed_by='hollow', claimed_at=old)
        self.assertIsNotNone(mod.rescue_due(), 'a session that claimed and ran no turn holds nothing')
        rc, out = self.run_rc('brief', '--rescue', '--scheduled', sid='reviver')
        self.assertEqual(rc, 0, out)
        self.assertIn('CAMBIO DE CUENTA', out)
        self.assertEqual(self.saved_event()['claimed_by'], 'scheduled-task:reviver')
        # a claimant that has answered since it claimed keeps its live claim
        self.transcript('talker', [user('x'), self.stamped(answer('Sigo con lo mío.'), 5)])
        self.event([('hard1', 'hard')], at=time.time() - 400, claimed_by='talker', claimed_at=old)
        self.assertIsNone(mod.rescue_due())

    def test_a_switch_task_prompt_before_the_episode_is_still_a_switch_session(self):
        self.event([('hard1', 'hard')], at=time.time() - 200)
        self.gate_config(handoff_max_calls=2)
        state_dir = self.fallback_state(episode=6, mode='anthropic')
        for task, session in (('account-switch-resume', 'resume-session'),
                              ('reanimar-supervisoras', 'revive-session')):
            with self.subTest(task=task):
                self.fallback_state(episode=6, mode='anthropic')
                denials = os.path.join(state_dir, 'denials.log')
                if os.path.exists(denials):
                    os.unlink(denials)
                prompt = f'<scheduled-task name="{task}" file="x">\nsynthetic brief'
                self.assertIsNone(self.gate(prompt=prompt, session=session))
                self.fallback_state(episode=7)
                for _ in range(5):
                    self.assertIsNone(self.gate(event='PreToolUse', tool='Bash',
                                                tool_input={'command': 'true'}, session=session))
                path = os.path.join(state_dir, 'sessions', f'{session}.json')
                with open(path) as fh:
                    record = json.load(fh)
                self.assertEqual((record['noticed'], record['switch'], record['calls']), (True, True, 0))
                self.assertFalse(os.path.exists(os.path.join(state_dir, 'denials.log')))
                denied = self.gate(event='PreToolUse', tool='Agent', tool_input={'prompt': 'x'}, session=session)
                self.assertIn('subagents', denied['hookSpecificOutput']['permissionDecisionReason'])

    def test_a_regular_session_prompt_before_the_episode_still_gets_the_notice(self):
        self.gate_config()
        self.fallback_state(episode=6, mode='anthropic')
        self.assertIsNone(self.gate(prompt='synthetic typed question', origin='human', session='regular'))
        self.fallback_state(episode=7)
        out = self.gate(event='PreToolUse', tool='Bash', tool_input={'command': 'true'}, session='regular')
        self.assertIn('Fallback mode is active', out['hookSpecificOutput']['permissionDecisionReason'])


class HookCostTest(unittest.TestCase):
    """The SessionStart hook has 10 s and an account holds thousands of app records: it parses only what it needs."""
    setUp = AccountSwitchTest.setUp
    event = AccountSwitchTest.event
    env = AccountSwitchTest.env

    def module(self):
        loader = importlib.machinery.SourceFileLoader('account_switch_hook_cost', SCRIPT)
        mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        with mock.patch.dict(os.environ, self.env(), clear=True):
            loader.exec_module(mod)
        return mod

    def test_with_nothing_to_hand_out_no_app_record_is_looked_up(self):
        mod = self.module()
        for done in (None, True):
            if done:
                self.event([('hard1', 'hard')], done=True)
            with mock.patch.dict(os.environ, {'CLAUDE_CODE_ENTRYPOINT': 'claude-desktop'}), \
                    mock.patch.object(sys, 'stdin', io.StringIO('{"session_id": "claimer"}')), \
                    mock.patch.object(mod, 'task_run_of') as looked_up:
                self.assertEqual(mod.cmd_hook(None), 0)
            looked_up.assert_not_called()

    def test_only_the_record_that_names_the_session_is_parsed(self):
        mod = self.module()
        folder = os.path.join(self.app, 'c', 'd')
        os.makedirs(folder)
        for cli, extra in (('other1', {}), ('other2', {}), ('claimer', {'scheduledTaskId': 'account-switch-resume'})):
            with open(os.path.join(folder, f'local_{cli}.json'), 'w') as fh:
                json.dump(dict({'sessionId': f'local_{cli}', 'cliSessionId': cli}, **extra), fh)
        parsed, load = [], mod.load
        with mock.patch.object(mod, 'load', lambda path, default: parsed.append(path) or load(path, default)):
            self.assertEqual(mod.task_run_of('claimer'), 'account-switch-resume')
        self.assertEqual([os.path.basename(p) for p in parsed if p.startswith(folder)], ['local_claimer.json'])


class SubprojectAccountSwitchTest(unittest.TestCase):
    """Where a repository declares subprojects, every lock is one supervisor: its owner, closer and questions session are
    kept apart, and each one gets the text of its own scope (supervisor-subprojects, task 6.2). The fixtures are borrowed
    from AccountSwitchTest, so the legacy cases above stay the only ones that run twice."""

    for _name in ('setUp', 'transcript', 'event', 'saved_event', 'env', 'hook', 'with_list', 'run_rc', 'app_folder', 'lock', 'record',
                  'stamped', 'idle', 'rows', 'dialog_open', 'box', 'project', 'ask', 'item', 'queue_file', 'module', 'sent_text'):
        locals()[_name] = AccountSwitchTest.__dict__[_name]
    del _name

    queue_bin = ASK_QUEUE

    def three_locks(self):
        """demo (main), demo--app-web and demo--marketing: each with its owner, closer and questions session."""
        folder = None
        for cli in ('boss', 'closer', 'web', 'web_closer', 'web_box', 'mkt', 'mkt_closer', 'mkt_box', 'worker'):
            folder = self.box(cli)
        self.lock(key='demo', session_id='local_boss', closer='local_closer', subproject=None)
        self.lock(key='demo--app-web', session_id='local_web', closer='local_web_closer', mailbox='local_web_box',
                  subproject='app-web')
        self.lock(key='demo--marketing', session_id='local_mkt', closer='local_mkt_closer', mailbox='local_mkt_box',
                  subproject='marketing')
        return folder

    def scope_item(self, item, scope):
        """Record `scope` (a subproject id, None for main) on the queue item `item`, as ask-queue add does."""
        path = self.queue_file('demo')
        with open(path) as fh:
            rows = [json.loads(line) for line in fh if line.strip()]
        for row in rows:
            if row['id'] == item:
                row['subproject'] = scope
        with open(path, 'w') as fh:
            fh.write(''.join(json.dumps(row) + '\n' for row in rows))

    def test_three_owners_and_two_closers_are_all_watchers_of_their_own_scope(self):
        found = self.rows(self.three_locks())
        self.assertEqual({k: (v['kind'], v.get('subproject', 'none')) for k, v in found.items()},
                         {'local_boss': ('watcher', None), 'local_closer': ('watcher', None),
                          'local_web': ('watcher', 'app-web'), 'local_web_closer': ('watcher', 'app-web'),
                          'local_mkt': ('watcher', 'marketing'), 'local_mkt_closer': ('watcher', 'marketing')})
        self.assertNotIn('local_worker', found)

    def test_each_scope_gets_its_own_watcher_text_in_its_own_block(self):
        found = list(self.rows(self.three_locks()).values())
        self.event([], at=time.time() - 300)
        data = self.saved_event()
        data['sessions'] = found
        with open(os.path.join(self.state, 'event.json'), 'w') as fh:
            json.dump(data, fh)
        lines = self.hook(mode='bypassPermissions').splitlines()
        mod = self.module()
        self.assertEqual(self.sent_text(lines, 'local_boss'), mod.supervisor_text())
        self.assertEqual(self.sent_text(lines, 'local_closer'), mod.supervisor_text())
        self.assertEqual(self.sent_text(lines, 'local_web'), mod.supervisor_text('app-web'))
        self.assertEqual(self.sent_text(lines, 'local_web_closer'), mod.supervisor_text('app-web'))
        self.assertEqual(self.sent_text(lines, 'local_mkt'), mod.supervisor_text('marketing'))
        self.assertEqual(self.sent_text(lines, 'local_mkt_closer'), mod.supervisor_text('marketing'))
        self.assertEqual(sum(line.startswith('   - local_web ') for line in lines), 1)

    def test_a_scoped_watcher_text_rearms_its_own_wait_and_main_keeps_the_legacy_text(self):
        mod = self.module()
        self.assertIn('`supervisor-lock wait --subproject app-web …`', mod.watcher_text('app-web'))
        self.assertIn('`wait-closer --subproject app-web`', mod.watcher_text('app-web'))
        self.assertNotIn('--subproject', mod.watcher_text())
        self.assertIn('`supervisor-lock wait …`', mod.watcher_text())

    def test_two_questions_sessions_keep_their_own_pending_ids(self):
        folder = self.three_locks()
        for cli in ('web_box', 'mkt_box'):
            self.dialog_open(cli)
        web, mkt = self.item(to='local_web_box'), self.item(to='local_mkt_box')
        self.scope_item(web, 'app-web')
        self.scope_item(mkt, 'marketing')
        found = self.rows(folder)
        self.assertEqual((found['local_web_box']['kind'], found['local_web_box']['asked']), ('questions', [web]))
        self.assertEqual((found['local_mkt_box']['kind'], found['local_mkt_box']['asked']), ('questions', [mkt]))
        mod = self.module()
        self.assertIn(f'ask-queue pending {web} --subproject app-web`', mod.questions_text([web], 'app-web'))
        self.assertIn(f'ask-queue pending {mkt} --subproject marketing`', mod.questions_text([mkt], 'marketing'))
        self.assertIn('--subproject main`', mod.questions_text([web], None))
        self.assertNotIn('--subproject', mod.questions_text([web]))

    def test_an_item_of_another_scope_does_not_make_a_questions_session_pending(self):
        folder = self.three_locks()
        self.dialog_open('web_box')
        mine, theirs = self.item(to='local_web_box'), self.item(to='local_web_box')
        self.scope_item(mine, 'app-web')
        self.scope_item(theirs, 'marketing')
        self.assertEqual(self.rows(folder)['local_web_box']['asked'], [mine])
        self.scope_item(mine, 'marketing')
        self.assertNotIn('local_web_box', self.rows(folder))

    def test_the_questions_row_of_a_scoped_lock_sends_its_scoped_text(self):
        folder = self.three_locks()
        self.dialog_open('web_box')
        web = self.item(to='local_web_box')
        self.scope_item(web, 'app-web')
        found = list(self.rows(folder).values())
        self.event([], at=time.time() - 300)
        data = self.saved_event()
        data['sessions'] = found
        with open(os.path.join(self.state, 'event.json'), 'w') as fh:
            json.dump(data, fh)
        lines = self.hook(mode='bypassPermissions').splitlines()
        self.assertEqual(self.sent_text(lines, 'local_web_box'), self.module().questions_text([web], 'app-web'))

    def scoped_map(self):
        mod = self.module()
        with mock.patch.dict(os.environ, self.env()):
            return mod.lock_scopes()

    def test_a_stale_scoped_lock_does_not_take_over_a_session_id_of_a_live_one(self):
        # review fix: a mailbox id reused by the live lock of app-web must not be mapped to the stale lock of marketing,
        # which sorts after it and used to win
        folder = self.three_locks()
        self.dialog_open('web_box')
        self.lock(key='demo--marketing', session_id='local_mkt', closer='local_mkt_closer', mailbox='local_web_box',
                  subproject='marketing', ago=30 * 3600)
        self.assertEqual(self.scoped_map()['local_web_box'], 'app-web')
        item = self.item(to='local_web_box')
        self.scope_item(item, 'app-web')
        self.assertEqual(self.rows(folder)['local_web_box']['asked'], [item])
        self.assertEqual(self.rows(folder)['local_web_box']['subproject'], 'app-web')

    def test_a_scope_of_a_stale_lock_alone_maps_nothing(self):
        """Nothing but its supervisor, which the test below covers."""
        self.three_locks()
        self.lock(key='demo--marketing', session_id='', closer='local_mkt', mailbox='local_mkt_box', subproject='marketing',
                  ago=30 * 3600)
        found = self.scoped_map()
        self.assertNotIn('local_mkt', found)
        self.assertNotIn('local_mkt_box', found)
        self.assertEqual(found['local_web'], 'app-web')

    def test_a_stale_lock_maps_its_supervisor_and_nothing_else(self):
        self.three_locks()
        self.lock(key='demo--marketing', session_id='local_mkt', closer='local_mkt_closer', mailbox='local_mkt_box',
                  subproject='marketing', ago=30 * 3600)
        found = self.scoped_map()
        self.assertEqual(found['local_mkt'], 'marketing')
        self.assertFalse({'local_mkt_box', 'local_mkt_closer'} & set(found))
        self.assertEqual(found['local_web'], 'app-web')

    def test_when_two_live_locks_share_a_session_id_the_most_recently_beaten_wins_whatever_the_file_order(self):
        self.three_locks()
        self.lock(key='demo--app-web', session_id='local_web', closer='local_web_closer', mailbox='local_shared',
                  subproject='app-web', ago=900)
        self.lock(key='demo--marketing', session_id='local_mkt', closer='local_mkt_closer', mailbox='local_shared',
                  subproject='marketing', ago=30)
        self.assertEqual(self.scoped_map()['local_shared'], 'marketing')
        self.lock(key='demo--app-web', session_id='local_web', closer='local_web_closer', mailbox='local_shared',
                  subproject='app-web', ago=5)
        self.assertEqual(self.scoped_map()['local_shared'], 'app-web')

    def test_a_legacy_item_without_a_scope_is_main_s_and_only_main_s_questions_session_presents_it(self):
        # spec: an item with no `subproject` field belongs to main
        folder = self.three_locks()
        self.lock(key='demo', session_id='local_boss', closer='local_closer', mailbox='local_main_box', subproject=None)
        for cli in ('main_box', 'web_box'):
            self.dialog_open(cli)
        folder = self.record('main_box')
        main_item, web_item = self.item(to='local_main_box'), self.item(to='local_web_box')
        found = self.rows(folder)
        self.assertEqual(found['local_main_box']['asked'], [main_item])
        self.assertIsNone(found['local_main_box']['subproject'])
        self.assertNotIn('local_web_box', found, 'a legacy item belongs to main, not to the scope of the mailbox')
        self.assertNotIn(web_item, [i for row in found.values() for i in row.get('asked', [])])

    def test_a_repository_without_scoped_locks_keeps_the_legacy_rows_and_texts(self):
        folder = self.box('boss')
        self.lock(session_id='local_boss')
        found = self.rows(folder)
        self.assertEqual(found['local_boss']['kind'], 'watcher')
        self.assertNotIn('subproject', found['local_boss'])
        mod = self.module()
        self.assertNotIn('--subproject', mod.questions_text(['x']))


class ResumeAdmissionTest(unittest.TestCase):
    def setUp(self):
        no_units(self)
        self.state = tempfile.mkdtemp(prefix='account-switch-adm-state-')
        self.home = tempfile.mkdtemp(prefix='account-switch-adm-home-')
        self.addCleanup(shutil.rmtree, self.state, True)
        self.addCleanup(shutil.rmtree, self.home, True)
        own_settings(self, self.home)

    def module(self):
        spec = importlib.util.spec_from_loader('account_switch_adm',
                                               importlib.machinery.SourceFileLoader('account_switch_adm', SCRIPT))
        mod = importlib.util.module_from_spec(spec)
        with mock.patch.dict(os.environ, {'HOME': self.home, 'ACCOUNT_SWITCH_STATE': self.state}):
            spec.loader.exec_module(mod)
        return mod

    def _make_event(self, sessions, at=None):
        t = (time.time() - 60) if at is None else at
        ev = {'id': 'ev-adm', 'at': t, 'from': ['a', 'o1'], 'to': ['b', 'o2'],
              'claimed_by': 'caller', 'claimed_at': t, 'done': False, 'sessions': sessions}
        os.makedirs(self.state, exist_ok=True)
        with open(os.path.join(self.state, 'event.json'), 'w') as fh:
            json.dump(ev, fh)
        return ev

    def _sessions(self):
        return [
            {'sessionId': 'local_s1', 'cliSessionId': 'cli_s1', 'title': 'A worker', 'kind': 'hard'},
            {'sessionId': 'local_sup1', 'cliSessionId': 'cli_sup1', 'title': 'B supervisor', 'kind': 'watcher'},
            {'sessionId': 'local_s2', 'cliSessionId': 'cli_s2', 'title': 'C worker', 'kind': 'soft'},
            {'sessionId': 'local_sup2', 'cliSessionId': 'cli_sup2', 'title': 'D supervisor', 'kind': 'watcher'},
        ]

    def test_pro_zero_pct_admits_only_two_supervisors_first_and_defers_rest(self):
        mod = self.module()
        ev = self._make_event(self._sessions())
        with mock.patch.object(mod, 'cli_profile', return_value=({'uuid': 'o2', 'organization_type': 'claude_pro'}, 'p@e')), \
             mock.patch.object(mod, 'usage', return_value={'five_hour': {'utilization': 0}}), \
             mock.patch.object(mod, 'settled', return_value=False), \
             mock.patch.object(mod, 'lock_roles', return_value={}):
            mod.admit_resume(ev)
        admitted = [s['sessionId'] for s in ev['sessions'] if not s.get('resume_deferred')]
        deferred = [s['sessionId'] for s in ev['sessions'] if s.get('resume_deferred')]
        self.assertEqual(admitted, ['local_sup1', 'local_sup2'])
        self.assertEqual(deferred, ['local_s1', 'local_s2'])
        for s in ev['sessions']:
            if s['sessionId'] in deferred:
                self.assertEqual(s.get('resume_why'), 'cupo')

    def test_pro_at_70_pct_admits_none_and_defers_all_with_reason(self):
        mod = self.module()
        ev = self._make_event(self._sessions())
        with mock.patch.object(mod, 'cli_profile', return_value=({'uuid': 'o2', 'organization_type': 'claude_pro'}, 'p@e')), \
             mock.patch.object(mod, 'usage', return_value={'five_hour': {'utilization': 70}}), \
             mock.patch.object(mod, 'settled', return_value=False), \
             mock.patch.object(mod, 'lock_roles', return_value={}):
            mod.admit_resume(ev)
        admitted = [s['sessionId'] for s in ev['sessions'] if not s.get('resume_deferred')]
        self.assertEqual(admitted, [])
        self.assertTrue(all(s.get('resume_deferred') and s.get('resume_why') == 'cupo' for s in ev['sessions']))

    def test_max_plan_admits_all_as_before(self):
        mod = self.module()
        ev = self._make_event(self._sessions())
        with mock.patch.object(mod, 'cli_profile', return_value=({'uuid': 'o2', 'organization_type': 'claude_max'}, 'm@e')), \
             mock.patch.object(mod, 'usage', return_value={'five_hour': {'utilization': 70}}), \
             mock.patch.object(mod, 'settled', return_value=False), \
             mock.patch.object(mod, 'lock_roles', return_value={}):
            mod.admit_resume(ev)
        self.assertTrue(all(not s.get('resume_deferred') for s in ev['sessions']))

    def test_missing_usage_reading_behaves_like_low_cap_pro(self):
        mod = self.module()
        ev = self._make_event(self._sessions())
        with mock.patch.object(mod, 'cli_profile', return_value=(None, None)), \
             mock.patch.object(mod, 'usage', return_value=None), \
             mock.patch.object(mod, 'settled', return_value=False), \
             mock.patch.object(mod, 'lock_roles', return_value={}):
            mod.admit_resume(ev)
        admitted = [s['sessionId'] for s in ev['sessions'] if not s.get('resume_deferred')]
        self.assertEqual(len(admitted), 2)
        self.assertEqual(admitted, ['local_sup1', 'local_sup2'])

    def test_audit_does_not_count_deferred_sessions_as_difference(self):
        mod = self.module()
        ev = self._make_event(self._sessions())
        ev['done'] = True
        for s in ev['sessions']:
            s['resume_deferred'] = True
            s['resume_why'] = 'cupo'
        check = mod.audit_resumed(ev)
        self.assertEqual(check['status'], 'ok')

    def test_revive_admission_cap_respects_plan_and_30_min_window(self):
        mod = self.module()
        self._make_event(self._sessions(), at=time.time() - 300)
        with mock.patch.object(mod, 'cli_profile', return_value=({'uuid': 'o2', 'organization_type': 'claude_pro'}, 'p@e')), \
             mock.patch.object(mod, 'usage', return_value={'five_hour': {'utilization': 10}}):
            cap, note = mod.revive_admission_cap()
            self.assertEqual(cap, 2)
            self.assertIsNotNone(note)
        with mock.patch.object(mod, 'cli_profile', return_value=({'uuid': 'o2', 'organization_type': 'claude_pro'}, 'p@e')), \
             mock.patch.object(mod, 'usage', return_value={'five_hour': {'utilization': 70}}):
            cap, _note = mod.revive_admission_cap()
            self.assertEqual(cap, 0)
        with mock.patch.object(mod, 'cli_profile', return_value=({'uuid': 'o2', 'organization_type': 'claude_max'}, 'm@e')), \
             mock.patch.object(mod, 'usage', return_value={'five_hour': {'utilization': 70}}):
            cap, _note = mod.revive_admission_cap()
            self.assertIsNone(cap)
        self._make_event(self._sessions(), at=time.time() - 31 * 60)
        with mock.patch.object(mod, 'cli_profile', return_value=({'uuid': 'o2', 'organization_type': 'claude_pro'}, 'p@e')), \
             mock.patch.object(mod, 'usage', return_value={'five_hour': {'utilization': 10}}):
            cap, _note = mod.revive_admission_cap()
            self.assertIsNone(cap)


class ModuleTest(unittest.TestCase):
    """The script loaded as a module, with the network, notifications, systemd and sleeps replaced."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='account-switch-mod-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        own_settings(self, self.mkdir('home'))
        self.state = self.mkdir('state')
        self.projects = self.mkdir('projects')
        self.app = self.mkdir('app')
        os.makedirs(os.path.join(self.projects, 'proj'))
        self.credentials = os.path.join(self.tmp, 'credentials.json')
        env = dict(ACCOUNT_SWITCH_STATE=self.state, ACCOUNT_SWITCH_PROJECTS=self.projects,
                   ACCOUNT_SWITCH_APP_SESSIONS=self.app, ACCOUNT_SWITCH_CLI_CREDENTIALS=self.credentials,
                   ACCOUNT_SWITCH_APP_LOG=os.path.join(self.tmp, 'no-main.log'),
                   ACCOUNT_SWITCH_FALLBACK_SCRIPT=os.path.join(self.tmp, 'no-fallback-mode'),   # module not installed
                   SUPERVISOR_LOCK_HOME=self.mkdir('locks-home'))
        with mock.patch.dict(os.environ, env):
            loader = importlib.machinery.SourceFileLoader('account_switch_under_test', SCRIPT)
            spec = importlib.util.spec_from_loader(loader.name, loader)
            self.mod = importlib.util.module_from_spec(spec)
            loader.exec_module(self.mod)
        self.over = []      # the matters a test ended
        self.mod.notices_over = lambda *keys: self.over.extend(keys)

    def mkdir(self, name):
        path = os.path.join(self.tmp, name)
        os.makedirs(path)
        return path

    def write_credentials(self, token, expires_in):
        with open(self.credentials, 'w') as fh:
            json.dump({"claudeAiOauth": {"accessToken": token, "expiresAt": int((time.time() + expires_in) * 1000)}}, fh)

    def fake_claude(self):
        """A `claude` first on the PATH that writes a fresh token and leaves a mark, like `claude auth status`."""
        bindir = self.mkdir('bin')
        self.called = os.path.join(self.tmp, 'claude-called')
        script = os.path.join(bindir, 'claude')
        with open(script, 'w') as fh:
            fh.write('#!/bin/sh\necho "$@" >> "%s"\n'
                     'printf \'{"claudeAiOauth": {"accessToken": "fresh", "expiresAt": %d}}\' > "%s"\n'
                     % (self.called, (time.time() + 8 * 3600) * 1000, self.credentials))
        os.chmod(script, 0o755)
        self.mod.CLI_PATH = bindir

    def test_routines_import_leaves_the_app_tasks_of_this_piece_in_the_app(self):
        """Both app tasks this piece arms are in the set `routines import` never adopts, whatever its config says."""
        env = {'HOME': self.tmp, 'CLAUDE_TOOLKIT_CONFIG_DIR': self.mkdir('config')}
        with mock.patch.dict(os.environ, env):
            loader = importlib.machinery.SourceFileLoader('routines_for_account_switch', ROUTINES_SCRIPT)
            spec = importlib.util.spec_from_loader(loader.name, loader)
            routines = importlib.util.module_from_spec(spec)
            loader.exec_module(routines)
        self.assertLessEqual({self.mod.TASK_ID, self.mod.REVIVE_TASK_ID}, set(routines.TOOLKIT_APP_TASKS))

    # --- the toolkit's version -------------------------------------------------------------------------------------

    def test_the_helpers_other_pieces_import_are_there(self):
        # supervisor-lock, session-nudge and cloud-tests load this file as a module and call these
        for name in ('load', 'STATE', 'cli_org', 'usage', 'usage_limit', 'transcript_limit'):
            self.assertTrue(hasattr(self.mod, name), name)
        self.assertIsInstance(self.mod.load(os.path.join(self.tmp, 'missing.json'), {}), dict)

    def test_without_the_routines_engine_no_routines_login_is_asked(self):
        self.mod.ROUTINES = os.path.join(self.tmp, 'no-routines')
        self.mod.cli_org = lambda: 'org-new'
        self.mod.routines_org = lambda: self.fail('the routines token is not looked at without the engine')
        self.assertEqual(self.mod.needed_logins('org-new'), [])
        self.assertEqual(self.mod.needed_logins('org-other'), ['cli'])

    def test_with_the_routines_engine_its_token_is_checked(self):
        engine = os.path.join(self.tmp, 'routines')
        with open(engine, 'w') as fh:
            fh.write('#!/bin/sh\n')
        os.chmod(engine, 0o755)
        self.mod.ROUTINES = engine
        self.mod.cli_org = lambda: 'org-new'
        self.mod.routines_org = lambda: 'org-old'
        self.assertEqual(self.mod.needed_logins('org-new'), ['routines'])

    def test_login_without_the_routines_engine_does_not_run_it(self):
        self.mod.ROUTINES = os.path.join(self.tmp, 'no-routines')
        self.mod.cli_org = lambda: 'org-new'
        self.mod.plan_warning = lambda: ''
        self.mod.missing_connectors = lambda org: None
        ran = []
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=lambda *a, **k: ran.append(a)), \
                mock.patch.object(self.mod.sys.stdin, 'isatty', return_value=False), \
                redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_login(mock.Mock(org='org-new')), 0)
        self.assertEqual(ran, [])

    # --- cli_token -------------------------------------------------------------------------------------------------

    def test_an_expired_cli_token_is_refreshed_by_the_cli(self):
        self.write_credentials('old', -60)
        self.fake_claude()
        self.assertEqual(self.mod.cli_token(), 'fresh')
        with open(self.called) as fh:
            self.assertEqual(fh.read().strip(), 'auth status --json')

    def test_a_token_about_to_expire_is_refreshed_too(self):
        self.write_credentials('old', 60)
        self.fake_claude()
        self.assertEqual(self.mod.cli_token(), 'fresh')

    def test_a_valid_cli_token_does_not_call_the_cli(self):
        self.write_credentials('good', 3600)
        self.fake_claude()
        self.assertEqual(self.mod.cli_token(), 'good')
        self.assertFalse(os.path.exists(self.called))

    def test_no_credentials_means_no_token_and_no_cli_call(self):
        self.fake_claude()
        self.assertIsNone(self.mod.cli_token())
        self.assertFalse(os.path.exists(self.called))

    def test_a_cli_that_fails_leaves_the_old_token(self):
        self.write_credentials('old', -60)
        bindir = self.mkdir('bin')
        with open(os.path.join(bindir, 'claude'), 'w') as fh:
            fh.write('#!/bin/sh\nexit 1\n')
        os.chmod(os.path.join(bindir, 'claude'), 0o755)
        self.mod.CLI_PATH = bindir
        self.assertEqual(self.mod.cli_token(), 'old')

    def test_the_profile_and_the_connectors_use_the_refreshed_token(self):
        self.write_credentials('old', -60)
        self.fake_claude()
        seen = []

        def fake_http(url, token, data=None, beta=None):
            seen.append(token)
            return {}, {"organization": {"uuid": "o"}, "account": {"email": "e"}, "data": []}

        self.mod.http_json = fake_http
        self.assertEqual(self.mod.cli_org(), 'o')
        self.write_credentials('old', -60)
        self.assertEqual(self.mod.account_connectors(), {})
        self.assertEqual(seen, ['fresh', 'fresh'])

    # --- usage: one cache shared by every caller, robust to 429 ------------------------------------------------------

    def fake_usage_endpoint(self, *answers):
        """http_json replaced by one that gives `answers` in turn (an exception is raised); returns the call list."""
        calls, queue = [], list(answers)

        def fake_http(url, token, data=None, beta=None):
            calls.append(url)
            answer = queue.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return {}, answer

        self.mod.http_json = fake_http
        return calls

    @staticmethod
    def too_many(retry_after='0'):
        headers = email.message.Message()
        if retry_after is not None:
            headers['retry-after'] = retry_after
        return urllib.error.HTTPError('https://api.anthropic.com/api/oauth/usage', 429, 'Too Many Requests', headers,
                                      None)

    def seed_usage_cache(self, data, age, token='tok', **extra):
        """A cache entry for `token` whose answer is `age` seconds old (as the script itself writes it)."""
        key = self.mod.hashlib.sha256(token.encode()).hexdigest()[:16]
        self.mod._save_usage_cache(dict({"key": key, "at": time.time() - age, "data": data}, **extra))

    def usage_cache(self):
        with open(self.mod.USAGE_CACHE) as fh:
            return json.load(fh)

    def test_the_usage_cache_lives_in_the_state_dir(self):
        self.assertEqual(os.path.dirname(self.mod.USAGE_CACHE), self.state)

    def test_a_200_refreshes_the_cache_without_storing_the_token(self):
        self.write_credentials('secret-token', 3600)
        self.seed_usage_cache({"five_hour": {"utilization": 5}}, age=120, token='secret-token')
        calls = self.fake_usage_endpoint({"five_hour": {"utilization": 42}})
        self.assertEqual(self.mod.usage(), {"five_hour": {"utilization": 42}})
        self.assertEqual(len(calls), 1)
        cache = self.usage_cache()
        self.assertEqual(cache["data"], {"five_hour": {"utilization": 42}})
        self.assertAlmostEqual(cache["at"], time.time(), delta=5)
        self.assertNotIn("not_before", cache)
        with open(self.mod.USAGE_CACHE) as fh:
            self.assertNotIn('secret-token', fh.read())

    def test_a_fresh_answer_is_served_without_the_network(self):
        self.write_credentials('tok', 3600)
        calls = self.fake_usage_endpoint({"five_hour": {"utilization": 42}})
        for _ in range(5):
            self.assertEqual(self.mod.usage(), {"five_hour": {"utilization": 42}})
        self.assertEqual(len(calls), 1)

    def test_a_429_serves_the_last_good_answer_and_sets_the_back_off(self):
        self.write_credentials('tok', 3600)
        self.seed_usage_cache({"five_hour": {"utilization": 7}}, age=5 * 60)
        calls = self.fake_usage_endpoint(self.too_many('0'))
        self.assertEqual(self.mod.usage(), {"five_hour": {"utilization": 7}})
        self.assertEqual(len(calls), 1)
        self.assertAlmostEqual(self.usage_cache()["not_before"], time.time() + self.mod.USAGE_BACKOFF, delta=5)
        self.assertEqual(self.usage_cache()["data"], {"five_hour": {"utilization": 7}})   # the good answer is kept

    def test_a_longer_retry_after_wins_and_a_bad_one_falls_back_to_the_minimum(self):
        self.write_credentials('tok', 3600)
        self.fake_usage_endpoint(self.too_many('90'))
        self.assertIsNone(self.mod.usage())
        self.assertAlmostEqual(self.usage_cache()["not_before"], time.time() + 90, delta=5)
        os.unlink(self.mod.USAGE_CACHE)
        self.fake_usage_endpoint(self.too_many('Wed, 26 Nov 2026 04:31:00 GMT'))
        self.assertIsNone(self.mod.usage())
        self.assertAlmostEqual(self.usage_cache()["not_before"], time.time() + self.mod.USAGE_BACKOFF, delta=5)

    def test_during_the_back_off_nothing_asks_the_network(self):
        self.write_credentials('tok', 3600)
        self.seed_usage_cache({"five_hour": {"utilization": 7}}, age=5 * 60, not_before=time.time() + 30)
        calls = self.fake_usage_endpoint()
        self.assertEqual(self.mod.usage(), {"five_hour": {"utilization": 7}})
        self.seed_usage_cache(None, age=0, not_before=time.time() + 30)
        self.assertIsNone(self.mod.usage())
        self.assertEqual(calls, [])

    def test_a_429_with_no_recent_good_answer_is_none(self):
        self.write_credentials('tok', 3600)
        calls = self.fake_usage_endpoint(self.too_many(), self.too_many())
        self.assertIsNone(self.mod.usage())   # nothing cached
        self.seed_usage_cache({"five_hour": {"utilization": 7}}, age=self.mod.USAGE_STALE + 60)
        self.assertIsNone(self.mod.usage())   # cached, but too old
        self.assertEqual(len(calls), 2)

    def test_other_errors_fall_back_to_the_last_good_answer_without_a_back_off(self):
        self.write_credentials('tok', 3600)
        self.seed_usage_cache({"five_hour": {"utilization": 7}}, age=5 * 60)
        self.fake_usage_endpoint(urllib.error.URLError('down'))
        self.assertEqual(self.mod.usage(), {"five_hour": {"utilization": 7}})
        self.assertNotIn("not_before", self.usage_cache())

    def test_the_answer_of_another_account_is_never_served(self):
        self.write_credentials('new-account', 3600)
        self.seed_usage_cache({"five_hour": {"utilization": 100}}, age=10, token='old-account',
                              not_before=time.time() + 30)
        calls = self.fake_usage_endpoint({"five_hour": {"utilization": 3}}, self.too_many())
        self.assertEqual(self.mod.usage(), {"five_hour": {"utilization": 3}})
        self.assertEqual(len(calls), 1)
        self.seed_usage_cache({"five_hour": {"utilization": 100}}, age=120, token='old-account')
        self.assertIsNone(self.mod.usage())   # a 429 for the new account does not fall back to the old one

    def test_an_unwritable_cache_does_not_break_usage(self):
        self.write_credentials('tok', 3600)
        self.mod.USAGE_CACHE = os.path.join(self.tmp, 'no-such-dir', 'usage-cache.json')
        self.mod.STATE_DIR = os.path.join(self.tmp, 'file-not-dir')
        open(self.mod.STATE_DIR, 'w').close()
        self.fake_usage_endpoint({"five_hour": {"utilization": 42}})
        self.assertEqual(self.mod.usage(), {"five_hour": {"utilization": 42}})

    # --- account_limit ---------------------------------------------------------------------------------------------

    @staticmethod
    def iso(ahead):
        return datetime.datetime.fromtimestamp(time.time() + ahead, datetime.timezone.utc).isoformat()

    def usage_answer(self, five=0, week=0, five_in=3600, week_in=86400, extra=None):
        return {"five_hour": {"utilization": five, "resets_at": self.iso(five_in)},
                "seven_day": {"utilization": week, "resets_at": self.iso(week_in)},
                "seven_day_opus": None, "extra_usage": extra or {"is_enabled": False, "spend_limit_reached": False}}

    def use_usage(self, answer, org='o'):
        self.mod.cli_org = lambda: org
        self.mod.usage = lambda: answer

    def refused(self, cli_id, resets_in, entrypoint='claude-desktop', ago=0, kind='five_hour'):
        stamp = time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(time.time() - ago)) + '.123Z'
        entry = {"type": "assistant", "timestamp": stamp, "isApiErrorMessage": True, "apiError": "usage_limit_reached",
                 "entrypoint": entrypoint, "apiErrorParams": {"rate_limit_info": {
                     "status": "rejected", "resetsAt": int(time.time() + resets_in), "rateLimitType": kind}}}
        with open(os.path.join(self.projects, 'proj', f'{cli_id}.jsonl'), 'w') as fh:
            fh.write(json.dumps(entry, separators=(',', ':')) + '\n')

    def test_usage_with_the_five_hour_window_full_is_a_limit_until_its_reset(self):
        self.use_usage(self.usage_answer(five=100, five_in=3600))
        limit = self.mod.account_limit('o', time.time() - 3600)
        self.assertEqual((limit['what'], limit['source']), ('five_hour', 'usage'))
        self.assertAlmostEqual(limit['until'], time.time() + 3600, delta=5)

    def test_the_latest_reset_of_the_exhausted_windows_wins(self):
        self.use_usage(self.usage_answer(five=100, week=100.0, five_in=3600, week_in=86400))
        limit = self.mod.account_limit('o', time.time() - 3600)
        self.assertEqual(limit['what'], 'seven_day')
        self.assertAlmostEqual(limit['until'], time.time() + 86400, delta=5)

    def test_usage_below_the_limit_is_not_limited_and_the_transcripts_are_not_asked(self):
        self.use_usage(self.usage_answer(five=81, week=48))
        self.refused('s1', 3600)
        self.assertIsNone(self.mod.account_limit('o', time.time() - 3600))

    def test_a_window_already_reset_is_not_a_limit(self):
        self.use_usage(self.usage_answer(five=100, five_in=-60))
        self.assertIsNone(self.mod.account_limit('o', time.time() - 3600))

    def test_extra_usage_on_keeps_the_account_working_until_its_spend_limit(self):
        self.use_usage(self.usage_answer(five=100, extra={"is_enabled": True, "spend_limit_reached": False}))
        self.assertIsNone(self.mod.account_limit('o', time.time() - 3600))
        self.use_usage(self.usage_answer(five=100, extra={"is_enabled": True, "spend_limit_reached": True}))
        self.assertEqual(self.mod.account_limit('o', time.time() - 3600)['what'], 'five_hour')

    def test_a_failed_usage_request_falls_back_to_the_transcripts(self):
        self.use_usage(None)
        self.refused('s1', 7200)
        limit = self.mod.account_limit('o', time.time() - 3600)
        self.assertEqual((limit['what'], limit['source']), ('five_hour', 'transcripts'))
        self.assertAlmostEqual(limit['until'], time.time() + 7200, delta=5)

    def test_another_account_than_the_cli_one_is_read_from_the_transcripts(self):
        self.use_usage(self.usage_answer(), org='other')
        self.mod.usage = mock.Mock(side_effect=AssertionError('must not ask the usage of another account'))
        self.refused('s1', 7200, kind='seven_day')
        limit = self.mod.account_limit('o', time.time() - 3600)
        self.assertEqual((limit['what'], limit['source']), ('seven_day', 'transcripts'))

    def test_transcripts_ignore_old_entries_other_entrypoints_and_past_resets(self):
        self.use_usage(None)
        self.refused('before', 7200, ago=7200)             # refused before the switch
        self.refused('cli', 7200, entrypoint='sdk-cli')    # not the desktop app
        self.refused('past', -60)                          # already reset
        self.assertIsNone(self.mod.account_limit('o', time.time() - 3600))

    def test_transcripts_not_touched_since_the_switch_are_not_read(self):
        self.use_usage(None)
        self.refused('s1', 7200)
        path = os.path.join(self.projects, 'proj', 's1.jsonl')
        os.utime(path, (time.time() - 7200, time.time() - 7200))
        self.assertIsNone(self.mod.account_limit('o', time.time() - 3600))

    def test_the_latest_reset_among_the_refused_turns_wins(self):
        self.use_usage(None)
        self.refused('a', 3600)
        self.refused('b', 9000, kind='seven_day')
        limit = self.mod.account_limit('o', time.time() - 3600)
        self.assertEqual(limit['what'], 'seven_day')
        self.assertAlmostEqual(limit['until'], time.time() + 9000, delta=5)

    # --- on-switch: a new account that is itself out of usage ------------------------------------------------------

    def write_event(self, **extra):
        data = {"id": "100", "at": time.time(), "from": ["a", "b"], "to": ["c", "d"], "claimed_by": None,
                "claimed_at": None, "done": False,
                "sessions": [{"sessionId": "local_h", "cliSessionId": "h", "title": "h", "cwd": "/tmp", "kind": "hard"}]}
        data.update(extra)
        with open(os.path.join(self.state, 'event.json'), 'w') as fh:
            json.dump(data, fh)

    def saved_event(self):
        with open(os.path.join(self.state, 'event.json')) as fh:
            return json.load(fh)

    def on_switch(self, limits, logins=(), run=None, arm=None, warning=""):
        """Run cmd_on_switch with `limits` as the successive answers of account_limit; (notifications, subprocess
        argument lists)."""
        notes, scheduled = [], []
        self.mod.notify = lambda title, text, key, **fields: notes.append((title, text, fields_of(key, fields)))
        self.mod.needed_logins = lambda org: list(logins)
        self.mod.plan_warning = lambda: warning
        self.mod.missing_connectors = lambda org: None
        self.mod.account_limit = mock.Mock(side_effect=list(limits))
        self.mod.cmd_arm = arm or (lambda args: 0)
        with mock.patch.object(self.mod.time, 'sleep'), mock.patch.object(self.mod.shutil, 'which', return_value=None), \
                mock.patch.object(self.mod.subprocess, 'run',
                                  side_effect=run or (lambda cmd, **kw: scheduled.append(cmd))):
            self.assertEqual(self.mod.cmd_on_switch(mock.Mock()), 0)
        return notes, scheduled

    def test_on_switch_runs_fallback_tick_fresh_before_arming_resume(self):
        self.write_event()
        script = os.path.join(self.tmp, 'fallback-mode')
        log = os.path.join(self.tmp, 'fallback-calls')
        with open(script, 'w') as fh:
            fh.write('import sys\nwith open(%r, "a") as log:\n    log.write(" ".join(sys.argv[1:]) + "\\n")\n' % log)
        real_run = subprocess.run
        order = []

        def run(cmd, **kwargs):
            if len(cmd) > 1 and cmd[1] == script:
                order.append('fallback')
                result = real_run(cmd, **kwargs)
                self.assertEqual(result.returncode, 0)
                return result
            return None

        with mock.patch.object(self.mod, 'FALLBACK_SCRIPT', script, create=True):
            self.on_switch([None, None], run=run, arm=lambda args: order.append('arm') or 0)
        self.assertEqual(order, ['fallback', 'arm'])
        with open(log) as fh:
            self.assertEqual(fh.read().splitlines(), ['tick --fresh'])

    def test_on_switch_without_fallback_script_still_arms_resume(self):
        self.write_event()
        armed = []
        with mock.patch.object(self.mod, 'FALLBACK_SCRIPT', os.path.join(self.tmp, 'missing'), create=True):
            _, scheduled = self.on_switch([None, None], arm=lambda args: armed.append(True) or 0)
        self.assertEqual(armed, [True])
        self.assertEqual(scheduled, [])

    def test_on_switch_with_the_new_account_out_of_usage_says_so_first_and_schedules_the_check(self):
        until = time.time() + 3 * 3600
        self.write_event()
        notes, scheduled = self.on_switch([{"until": until, "what": "five_hour", "source": "usage"}, None])
        first, text, about = notes[0]
        self.assertEqual((about['key'], about['asks'], about['until']), ('account:usage', False, until),
                         'nothing can be decided about it: it goes away at that hour')
        head = text.splitlines()[0]
        self.assertIn('La cuenta nueva también está sin uso', head)
        self.assertIn('límite de 5 horas', head)
        self.assertIn(time.strftime('%H:%M', time.localtime(until)), head)
        self.assertIn('ninguna sesión puede continuar hasta entonces', head)
        self.assertIn('cambiar a ella', head)
        self.assertNotIn('se reanudarán solas', text)
        event = self.saved_event()
        self.assertEqual((event['not_before'], event['limit_what']), (until, 'five_hour'))
        self.assertEqual(len(scheduled), 2)   # the at-reset timer and the first early check
        cmd = scheduled[0]
        self.assertEqual(cmd[0], 'systemd-run')
        self.assertIn('--on-calendar=' + time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(until + 60)), cmd)
        self.assertIn('--timer-property=AccuracySec=15s', cmd)
        self.assertTrue(any(c.startswith('--unit=account-switch-100-reset') for c in cmd))
        self.assertEqual(cmd[-3:], ['after-reset', '--event', '100'])
        self.assertTrue(any(c.startswith('--setenv=ACCOUNT_SWITCH_STATE=') for c in cmd))
        early = scheduled[1]
        self.assertIn('--on-active=300', early)
        self.assertTrue(any(c.startswith('--unit=account-switch-100-early-') for c in early))
        self.assertEqual(early[-4:], ['after-reset', '--event', '100', '--early'])
        self.assertEqual(len(notes), 1, 'the watchdog says nothing more while he waits for the reset')

    def test_the_limit_message_carries_the_date_when_it_is_not_today(self):
        until = time.time() + 30 * 3600
        self.write_event()
        notes, _ = self.on_switch([{"until": until, "what": "seven_day", "source": "usage"}])
        head = notes[0][1].splitlines()[0]
        self.assertIn('límite semanal', head)
        self.assertIn(time.strftime('el %d-%m a las %H:%M', time.localtime(until)), head)

    def questions_rows(self):
        row = {"sessionId": "local_q", "cliSessionId": "q", "title": "q", "cwd": "/tmp", "kind": "questions",
               "asked": ["q1"]}
        self.write_event(sessions=[row])

    def test_questions_notice_counts_the_questions_sessions(self):
        self.questions_rows()
        notes, _ = self.on_switch([None, None])   # the switch and the watchdog
        text = notes[0][1]
        self.assertIn('Sesiones de preguntas con preguntas sin contestar: 1. Se les pedirá que vuelvan a presentarlas.', text)
        self.assertNotIn('se reanudarán solas', text)
        self.assertNotIn('vigilante', text)

    def test_questions_notice_is_left_out_while_the_new_account_has_no_usage(self):
        self.questions_rows()
        notes, _ = self.on_switch([{"until": time.time() + 3600, "what": "five_hour", "source": "usage"}, None])
        self.assertNotIn('Sesiones de preguntas', notes[0][1])

    def test_on_switch_without_a_limit_keeps_the_old_text_and_schedules_nothing(self):
        self.write_event()
        notes, scheduled = self.on_switch([None, None])
        self.assertIn('se reanudarán solas', notes[0][1])
        self.assertEqual(scheduled, [])
        self.assertNotIn('not_before', self.saved_event())
        self.assertEqual(notes[-1][0], 'Claude: el cambio de cuenta no se ha completado solo')

    def test_on_switch_records_a_small_plan_so_no_remote_session_is_woken(self):
        self.write_event()
        self.on_switch([None, None], warning='La cuenta nueva es de un plan pequeño.')
        self.assertIs(self.saved_event()['small_plan'], True)
        self.write_event()
        self.on_switch([None, None])
        self.assertIs(self.saved_event()['small_plan'], False)

    def test_on_switch_that_needs_a_login_does_not_ask_for_the_limit_yet(self):
        self.write_event()
        notes, _ = self.on_switch([None], logins=['cli'])
        self.assertIn('Se abre una terminal', notes[0][1])
        self.assertEqual((notes[0][2]['key'], notes[0][2]['asks']), ('account:incomplete', True))
        self.assertEqual(self.mod.account_limit.call_count, 1, 'only the watchdog asks')

    def test_the_watchdog_finds_the_limit_the_cut_task_left_in_the_transcripts(self):
        until = time.time() + 2 * 3600
        self.write_event()
        notes, scheduled = self.on_switch([None, {"until": until, "what": "five_hour", "source": "transcripts"}])
        self.assertEqual(len(notes), 2)
        title, text, about = notes[1]
        self.assertEqual((about['key'], about['until']), ('account:usage', until))
        self.assertIn('se cortó', text)
        self.assertIn(time.strftime('%H:%M', time.localtime(until)), text)
        self.assertNotIn('no ha arrancado', text)
        self.assertEqual(self.saved_event()['not_before'], until)
        self.assertEqual(len(scheduled), 2)

    def test_the_watchdog_says_nothing_when_a_session_claimed_the_event(self):
        self.write_event(claimed_by='someone', claimed_at=time.time())
        notes, scheduled = self.on_switch([None])
        self.assertEqual(len(notes), 1)
        self.assertEqual(self.mod.account_limit.call_count, 1)

    def test_the_watchdog_asks_again_only_when_no_not_before_is_recorded(self):
        # a not_before already in the past (a short limit) still falls through to the generic notice
        self.write_event(not_before=time.time() - 10)
        notes, _ = self.on_switch([None])
        self.assertEqual(notes[-1][0], 'Claude: el cambio de cuenta no se ha completado solo')
        self.assertEqual(self.mod.account_limit.call_count, 1)

    # --- after-reset -----------------------------------------------------------------------------------------------

    def after_reset(self, limit=None, event_id='100', account=('c', 'd'), transcripts=()):
        """Run cmd_after_reset; (notifications, systemd-run argument lists)."""
        with open(os.path.join(self.state, 'state.json'), 'w') as fh:
            json.dump({"account": account[0], "org": account[1]}, fh)
        for cli_id, entries in transcripts:
            with open(os.path.join(self.projects, 'proj', f'{cli_id}.jsonl'), 'w') as fh:
                for e in entries:
                    fh.write(json.dumps(e, separators=(',', ':')) + '\n')
        notes, scheduled = [], []
        self.mod.notify = lambda title, text, key, **fields: notes.append((title, text, fields_of(key, fields)))
        self.mod.account_limit = mock.Mock(return_value=limit)
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=lambda cmd, **kw: scheduled.append(cmd)):
            self.assertEqual(self.mod.cmd_after_reset(mock.Mock(event=event_id, early=False)), 0)
        return notes, scheduled

    def stopped_transcript(self):
        return ('h', [user('x'), answer(LIMIT, error=True)])

    def test_after_reset_with_sessions_still_stopped_tells_him_to_write_in_any_session(self):
        before = time.time() - 120
        self.write_event(not_before=before)
        notes, scheduled = self.after_reset(transcripts=[self.stopped_transcript()])
        self.assertEqual(len(notes), 1)
        title, text, about = notes[0]
        self.assertEqual((about['key'], about['asks'], about['severity']), ('account:incomplete', True, 'high'))
        self.assertIn('account:usage', self.over)
        self.assertIn('ha vuelto', text)
        self.assertIn(time.strftime('%H:%M', time.localtime(before)), text)
        self.assertIn('1 sesiones siguen paradas', text)
        self.assertIn('Abre una sesión nueva en la app (mejor en Bypass permissions)', text)
        self.assertIn('las reanuda ella sola', text)
        self.assertNotIn('en cualquier sesión', text)
        self.assertEqual(scheduled, [])
        self.assertFalse(self.saved_event()['done'])
        # the question to account_limit starts at the recorded not_before
        self.assertEqual(self.mod.account_limit.call_args[0], ('d', before))

    def test_after_reset_with_nothing_left_closes_the_event_quietly(self):
        self.write_event(not_before=time.time() - 120)
        notes, _ = self.after_reset(transcripts=[('h', [user('x'), answer(LIMIT, error=True),
                                                         user('[cambio de cuenta] sigue'), answer('Sigo.')])])
        self.assertEqual(notes, [])
        self.assertTrue(self.saved_event()['done'])

    def test_after_reset_limited_again_moves_not_before_reschedules_and_tells_him(self):
        old = time.time() - 120
        until = time.time() + 2 * 86400
        self.write_event(not_before=old)
        notes, scheduled = self.after_reset(limit={"until": until, "what": "seven_day", "source": "usage"},
                                            transcripts=[self.stopped_transcript()])
        event = self.saved_event()
        self.assertEqual((event['not_before'], event['limit_what']), (until, 'seven_day'))
        self.assertEqual(len(scheduled), 2)
        self.assertIn('--on-calendar=' + time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(until + 60)), scheduled[0])
        self.assertEqual(len(notes), 1)
        self.assertIn('límite semanal', notes[0][1])
        self.assertIn(time.strftime('el %d-%m a las %H:%M', time.localtime(until)), notes[0][1])
        self.assertFalse(event['done'])

    def test_after_reset_leaves_other_events_done_ones_and_fresh_claims_alone(self):
        for extra, kwargs in [(dict(), dict(event_id='999')),
                              (dict(done=True), {}),
                              (dict(claimed_by='s', claimed_at=time.time() - 60), {}),
                              (dict(), dict(account=('x', 'y')))]:
            self.write_event(not_before=time.time() - 120, **extra)
            before = self.saved_event()
            notes, scheduled = self.after_reset(transcripts=[self.stopped_transcript()], **kwargs)
            self.assertEqual((notes, scheduled), ([], []), (extra, kwargs))
            self.assertEqual(self.saved_event(), before)
        self.assertEqual(self.mod.account_limit.call_count, 0)

    def test_after_reset_takes_over_a_claim_that_expired(self):
        self.write_event(not_before=time.time() - 120, claimed_by='s', claimed_at=time.time() - 20 * 60)
        notes, _ = self.after_reset(transcripts=[self.stopped_transcript()])
        self.assertEqual(len(notes), 1)

    # --- recheck_limit ---------------------------------------------------------------------------------------------

    def recheck(self, org='d', usage=None, force=False, event_id='100', **event_extra):
        """recheck_limit with the CLI in `org` and the usage endpoint answering `usage`; (result, usage calls)."""
        event_extra.setdefault('not_before', time.time() + 3 * 3600)
        self.write_event(**event_extra)
        self.mod.cli_org = lambda: org
        self.mod.usage = mock.Mock(return_value=usage)
        return self.mod.recheck_limit(event_id, force=force), self.mod.usage.call_count

    def test_recheck_lifts_the_limit_when_the_usage_endpoint_shows_room(self):
        result, calls = self.recheck(usage={"five_hour": {"utilization": 17}})
        self.assertEqual((result, calls), ('lifted', 1))
        event = self.saved_event()
        self.assertIsNone(event['not_before'])
        self.assertAlmostEqual(event['limit_lifted_at'], time.time(), delta=5)
        self.assertAlmostEqual(event['limit_checked_at'], time.time(), delta=5)

    def test_recheck_moves_not_before_to_the_limit_that_holds_now(self):
        resets = time.time() + 5000
        iso = datetime.datetime.fromtimestamp(resets, datetime.timezone.utc).isoformat()
        result, _ = self.recheck(usage={"seven_day": {"utilization": 100, "resets_at": iso}}, limit_what='five_hour')
        self.assertEqual(result, 'limited')
        event = self.saved_event()
        self.assertAlmostEqual(event['not_before'], resets, delta=1)
        self.assertEqual(event['limit_what'], 'seven_day')
        self.assertIn('limit_checked_at', event)

    def test_recheck_is_unknown_for_another_organization_or_without_an_answer(self):
        before = time.time() + 3 * 3600
        for org, usage in [('other-org', {"five_hour": {"utilization": 17}}), ('d', None)]:
            result, calls = self.recheck(org=org, usage=usage, not_before=before)
            self.assertEqual(result, 'unknown', org)
            event = self.saved_event()
            self.assertEqual(event['not_before'], before)
            self.assertIn('limit_checked_at', event)
        self.assertEqual(self.mod.usage.call_count, 1, 'only the case in the right organization asks, and gets no answer')

    def test_recheck_is_none_without_a_future_not_before_or_for_another_event(self):
        for extra in (dict(not_before=None), dict(not_before=time.time() - 5)):
            result, calls = self.recheck(usage={"five_hour": {"utilization": 17}}, **extra)
            self.assertEqual((result, calls), ('none', 0), extra)
        self.assertEqual(self.recheck(usage={"five_hour": {"utilization": 17}}, event_id='999')[0], 'none')
        self.assertIn('not_before', self.saved_event())
        self.assertIsNotNone(self.saved_event()['not_before'])

    def test_recheck_is_throttled_to_once_a_minute_unless_forced(self):
        usage = {"five_hour": {"utilization": 100,
                               "resets_at": datetime.datetime.fromtimestamp(time.time() + 5000,
                                                                           datetime.timezone.utc).isoformat()}}
        result, calls = self.recheck(usage=usage, limit_checked_at=time.time() - 10)
        self.assertEqual((result, calls), ('unknown', 0))
        result, calls = self.recheck(usage=usage, limit_checked_at=time.time() - 10, force=True)
        self.assertEqual((result, calls), ('limited', 1))
        result, calls = self.recheck(usage=usage, limit_checked_at=time.time() - 61)
        self.assertEqual((result, calls), ('limited', 1))

    def test_recheck_does_not_write_the_event_when_another_one_replaced_it_meanwhile(self):
        self.write_event(not_before=time.time() + 3600)

        def swap():
            self.write_event(id='200', not_before=time.time() + 3600)
            return {"five_hour": {"utilization": 17}}

        self.mod.cli_org = lambda: 'd'
        self.mod.usage = swap
        self.assertEqual(self.mod.recheck_limit('100', force=True), 'none')
        self.assertEqual(self.saved_event()['id'], '200')
        self.assertIsNotNone(self.saved_event()['not_before'])

    def test_recheck_swallows_errors_from_the_network_calls(self):
        self.write_event(not_before=time.time() + 3600)
        self.mod.cli_org = mock.Mock(side_effect=RuntimeError('boom'))
        self.assertEqual(self.mod.recheck_limit('100', force=True), 'unknown')

    # --- after-reset --early ---------------------------------------------------------------------------------------

    def after_reset_early(self, outcome, **event_extra):
        """cmd_after_reset --early with recheck_limit answering `outcome` (and, for "lifted", clearing not_before like
        the real one); (notifications, systemd-run argument lists)."""
        self.write_event(**event_extra)

        def fake(event_id, force=False):
            if outcome == 'lifted':
                late = self.saved_event()
                late['not_before'] = None
                with open(os.path.join(self.state, 'event.json'), 'w') as fh:
                    json.dump(late, fh)
            return outcome

        with open(os.path.join(self.state, 'state.json'), 'w') as fh:
            json.dump({"account": 'c', "org": 'd'}, fh)
        with open(os.path.join(self.projects, 'proj', 'h.jsonl'), 'w') as fh:
            for e in self.stopped_transcript()[1]:
                fh.write(json.dumps(e, separators=(',', ':')) + '\n')
        notes, scheduled = [], []
        self.mod.notify = lambda title, text, key, **fields: notes.append((title, text, fields_of(key, fields)))
        self.mod.account_limit = mock.Mock(return_value=None)
        self.mod.recheck_limit = mock.Mock(side_effect=fake)
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=lambda cmd, **kw: scheduled.append(cmd)):
            self.assertEqual(self.mod.cmd_after_reset(mock.Mock(event='100', early=True)), 0)
        self.assertEqual(self.mod.recheck_limit.call_args[1].get('force'), True)
        self.assertEqual(self.mod.account_limit.call_count, 0, 'the early check asks only the usage endpoint')
        return notes, scheduled

    def test_after_reset_early_with_the_limit_lifted_tells_him_the_sessions_wait(self):
        notes, scheduled = self.after_reset_early('lifted', not_before=time.time() + 3 * 3600)
        self.assertEqual(scheduled, [])
        self.assertEqual(len(notes), 1)
        title, text, about = notes[0]
        self.assertEqual((title, about['key'], about['asks']), ('Claude: la cuenta ya tiene uso', 'account:incomplete', True))
        self.assertIn('El límite de la cuenta nueva se levantó antes de tiempo (cambio de plan o renovación)', text)
        self.assertNotIn('se renovó a las', text)
        self.assertIn('1 sesiones siguen paradas', text)

    def test_after_reset_early_lifted_with_nothing_left_closes_the_event(self):
        self.write_event(not_before=time.time() + 3 * 3600)
        self.mod.recheck_limit = lambda event_id, force=False: 'lifted'
        with open(os.path.join(self.state, 'state.json'), 'w') as fh:
            json.dump({"account": 'c', "org": 'd'}, fh)
        notes = []
        self.mod.notify = lambda *a, **k: notes.append(a)
        with mock.patch.object(self.mod.subprocess, 'run') as run:
            self.assertEqual(self.mod.cmd_after_reset(mock.Mock(event='100', early=True)), 0)
        self.assertEqual((notes, run.call_count), ([], 0))
        self.assertTrue(self.saved_event()['done'])

    def test_after_reset_early_still_limited_schedules_another_check(self):
        notes, scheduled = self.after_reset_early('limited', not_before=time.time() + 3 * 3600)
        self.assertEqual(notes, [])
        self.assertEqual(len(scheduled), 1)
        self.assertIn('--on-active=300', scheduled[0])
        self.assertEqual(scheduled[0][-4:], ['after-reset', '--event', '100', '--early'])
        self.assertFalse(self.saved_event()['done'])

    def test_after_reset_early_stops_polling_when_the_reset_is_near(self):
        notes, scheduled = self.after_reset_early('unknown', not_before=time.time() + 4 * 60)
        self.assertEqual((notes, scheduled), ([], []))

    def test_after_reset_early_respects_the_usual_guards(self):
        self.write_event(not_before=time.time() + 3600, done=True)
        self.mod.recheck_limit = mock.Mock(return_value='lifted')
        self.assertEqual(self.mod.cmd_after_reset(mock.Mock(event='100', early=True)), 0)
        self.write_event(not_before=time.time() + 3600, claimed_by='s', claimed_at=time.time() - 60)
        self.assertEqual(self.mod.cmd_after_reset(mock.Mock(event='100', early=True)), 0)
        self.assertEqual(self.mod.recheck_limit.call_count, 0)

    def test_claim_problem_with_no_claimant_says_nobody_took_it_yet(self):
        self.write_event()
        event = self.saved_event()
        self.assertIn('nadie lo ha reclamado todavía', self.mod.claim_problem(event, 'me'))
        event['claimed_by'] = 'other'
        self.assertEqual(self.mod.claim_problem(event, 'me'), 'lo reclamó otra sesión')

    # --- 2026-12-11: the revive task rescues before he is told --------------------------------------------------------

    def arm_revive(self, enabled=True):
        folder = os.path.join(self.app, 'c', 'd')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, 'scheduled-tasks.json'), 'w') as fh:
            json.dump({"scheduledTasks": [{"id": "reanimar-supervisoras", "enabled": enabled}]}, fh)

    def test_the_watchdog_leaves_it_to_the_revive_task_and_schedules_the_last_resort(self):
        self.write_event()
        self.arm_revive()
        notes, scheduled = self.on_switch([None, None])
        self.assertNotIn('Abre una sesión', ' '.join(n[1] for n in notes))
        self.assertEqual(len(notes), 1, 'only the switch notice: no request to open a session')
        self.assertIn('No tienes que hacer nada', notes[0][1])
        self.assertEqual(len(scheduled), 1)
        self.assertEqual(scheduled[0][-3:], ['rescue-check', '--event', '100'])
        self.assertTrue(any(c.startswith('--unit=account-switch-100-rescue-') for c in scheduled[0]))
        self.assertEqual(self.saved_event()['resume_task'], 'missing')

    def test_the_watchdog_tells_him_at_once_when_no_revive_task_can_rescue(self):
        self.write_event()
        self.arm_revive(enabled=False)
        notes, scheduled = self.on_switch([None, None])
        self.assertEqual(notes[-1][0], 'Claude: el cambio de cuenta no se ha completado solo')
        self.assertIn('la app no llegó a arrancar la tarea', notes[-1][1])
        self.assertIn('no está activa en esta cuenta', notes[-1][1])
        self.assertEqual(scheduled, [])

    def rescue_check(self, account=('c', 'd'), transcripts=()):
        with open(os.path.join(self.state, 'state.json'), 'w') as fh:
            json.dump({"account": account[0], "org": account[1]}, fh)
        for cli_id, entries in transcripts:
            with open(os.path.join(self.projects, 'proj', f'{cli_id}.jsonl'), 'w') as fh:
                for e in entries:
                    fh.write(json.dumps(e, separators=(',', ':')) + '\n')
        notes = []
        self.mod.notify = lambda title, text, key, **fields: notes.append((title, text, fields_of(key, fields)))
        self.assertEqual(self.mod.cmd_rescue_check(mock.Mock(event='100')), 0)
        return notes

    def test_rescue_check_tells_him_only_when_the_rescue_failed_too(self):
        self.write_event()
        notes = self.rescue_check(transcripts=[self.stopped_transcript()])
        self.assertEqual(len(notes), 1)
        self.assertIn('tampoco lo ha conseguido', notes[0][1])
        self.assertEqual((notes[0][2]['key'], notes[0][2]['asks']), ('account:incomplete', True))
        for extra, kwargs in [(dict(claimed_by='s', claimed_at=time.time() - 60), {}), (dict(done=True), {}),
                              (dict(not_before=time.time() + 600), {}), (dict(), dict(account=('x', 'y')))]:
            self.write_event(**extra)
            self.assertEqual(self.rescue_check(transcripts=[self.stopped_transcript()], **kwargs), [], extra)

    def test_rescue_check_closes_quietly_an_event_with_nothing_left(self):
        self.write_event()
        notes = self.rescue_check(transcripts=[('h', [user('x'), answer(LIMIT, error=True),
                                                      user('[cambio de cuenta] sigue'), answer('Sigo.')])])
        self.assertEqual(notes, [])
        self.assertTrue(self.saved_event()['done'])

    def test_after_reset_with_the_revive_task_armed_asks_nothing_of_him(self):
        self.write_event(not_before=time.time() - 120)
        self.arm_revive()
        notes, scheduled = self.after_reset(transcripts=[self.stopped_transcript()])
        self.assertEqual(len(notes), 1)
        self.assertIn('No tienes que hacer nada', notes[0][1])
        self.assertNotIn('Abre una sesión', notes[0][1])
        self.assertEqual((notes[0][2]['key'], notes[0][2]['asks']), ('account:switch', False))
        self.assertEqual(scheduled[0][-3:], ['rescue-check', '--event', '100'])

    def test_after_reset_without_an_event_does_nothing(self):
        notes, scheduled = self.after_reset()
        self.assertEqual((notes, scheduled), ([], []))


if __name__ == '__main__':
    unittest.main()
