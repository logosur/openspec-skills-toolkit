"""The six cases of proportionate-effort, end to end: the real command and hooks over a synthetic machine.

The lines of the root are read as its watcher reads them (`mission_watch.news`, then `mark`); the last test runs the
watcher itself."""
import json
import os
import re
import subprocess
import sys
import time
import unittest

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces.test_supervisor_reviews import ENTRY, ReviewBase

GATE = str(REPO_ROOT / 'global/hooks/supervised-skills-gate')
RUN = '20270101-101010-ab12'
BATCH = 'python3 -m unittest ' + ' '.join(f'tests.test_{n}' for n in range(15))
ASKED = ('--needed', 'yes', '--elsewhere', 'no', '--cheaper', 'no', '--if-stopped', 'the export is lost')


class CasesTest(ReviewBase):
    def setUp(self):
        super().setUp()
        self.add_session(400, session='cli-sup', host='local_sup', cwd=self.repo_dir)      # the root's own CLI session
        app = os.path.join(self.tmp, 'app', 'a', 'b')
        os.makedirs(app, exist_ok=True)
        self.write(os.path.join(app, 'local_a.json'),
                   json.dumps({'sessionId': 'local_a', 'cliSessionId': 'cli-a', 'cwd': self.repo_dir}))

    def mission(self, *argv, session='cli-sup', code=0):
        """One `mission` command: the hook sees who runs it, then the command runs."""
        command = ' '.join(('supervisor-lock', 'mission', *argv))
        payload = {'session_id': session, 'cwd': self.repo_dir, 'hook_event_name': 'PreToolUse', 'tool_name': 'Bash',
                   'tool_input': {'command': command}}
        subprocess.run([sys.executable, GATE], input=json.dumps(payload), capture_output=True, text=True, timeout=60,
                       env=self.env)
        got = subprocess.run([sys.executable, ENTRY, 'mission', *argv, '--dir', self.repo_dir], capture_output=True,
                             text=True, timeout=60, cwd=self.tmp, env=dict(self.env, CLAUDE_CODE_SESSION_ID=session))
        self.assertEqual(got.returncode, code, got.stdout + got.stderr)
        return got.stdout + got.stderr

    def open(self, *extra, code=0):
        out = self.mission('open', '--goal', 'export', '--source', 'backlog:x', '--finish', 'commit', '--kind', 'support',
                           '--session', 'local_a', '--size', 'small', *extra, code=code)
        if code:
            return code, out
        made = re.search(r'm-[0-9a-f]{8}', out).group(0)
        # the session takes it, as the link of a launch would record it
        path = os.path.join(self.env['SUPERVISOR_LOCK_HOME'], 'missions', self.key, f'{made}.json')
        with open(path) as fh:
            record = json.load(fh)
        record['carrier'] = {'kind': 'session', 'id': 'local_a'}
        self.write(path, json.dumps(record))
        return made, out

    def says(self, *rows, path=None):
        """Records the carrier writes now: (message, tokens, command, prompt)."""
        stamp = time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(time.time() + 1))
        with open(path or os.path.join(self.folder(), 'cli-a.jsonl'), 'a') as fh:
            for message, tokens, command, prompt in rows:
                name, given = ('Agent', {'prompt': prompt}) if prompt else ('Bash', {'command': command})
                fh.write(json.dumps({'type': 'assistant', 'timestamp': stamp, 'message': {
                    'id': message, 'role': 'assistant', 'content': [{'type': 'tool_use', 'id': message, 'name': name,
                                                                     'input': given}],
                    'usage': {'input_tokens': tokens, 'output_tokens': 0}}}) + '\n')

    def news(self):
        """The `BUDGET` lines the watcher of the root is given, recorded as told."""
        return self.py('''
            from supervisor import mission_watch
            found = mission_watch.news(%r)
            mission_watch.mark(%r, found)
            result = [one.text for one in found if one.kind == 'BUDGET']
            ''' % (self.key, self.key))

    def holding(self):
        """The `BUDGET` lines that would hold the end of the turn of the root."""
        return self.py('''
            from supervisor import effort, mission_watch
            result = [one.text for one in mission_watch.findings(%r) if one.kind == 'BUDGET' and effort.HOLDS in one.facts]
            ''' % self.key)

    def hold(self):
        got = subprocess.run([sys.executable, ENTRY, 'hook'], input=json.dumps(
            {'session_id': 'cli-sup', 'cwd': self.repo_dir, 'hook_event_name': 'Stop'}), capture_output=True, text=True,
            timeout=60, env=dict(self.env, CLAUDE_CODE_SESSION_ID='cli-sup'))
        self.assertEqual(got.returncode, 0, got.stderr)
        return got.stdout

    def review(self):
        """What the review hook of the carrier wakes it with about its tasks in the background."""
        return self.hook('watch', 'PostToolUse', tool_name='Bash', tool_input={'command': 'x', 'run_in_background': True}).stderr

    def cloud(self):
        """A cloud suite that usually takes 29 minutes, and the command that waits for a run of it."""
        folder = self.mkdir('cloud')
        run = {'suite': 'all', 'result': {'exit': 0, 'duration_s': 29 * 60}}
        self.write(os.path.join(folder, f'{self.key}.json'),
                   json.dumps({'runs': {RUN: {'suite': 'all'}, 'b': run, 'c': run, 'd': run}}))
        self.env['CLOUD_TESTS_STATE'] = folder
        return f'cloud-tests wait {RUN} --timeout 3600'

    def test_c1_the_complete_suite_in_a_small_change(self):
        self.assertIn('touched', self.open('--damage', 'low', '--check', 'full', code=3)[1])
        mid = self.open('--damage', 'low')[0]
        self.running(101, self.cloud(), age=60)
        self.assertIn(f'BUDGET {mid} task', self.review())
        self.assertIn('Budget: 45 min', self.mission('show', mid, session='cli-a'))
        self.mission('budget', mid, '--lower', '--minutes', '15', '--why', 'three programs', session='cli-a')
        self.assertIn('carrier cli-a: three programs', self.mission('budget', mid))

    def test_c2_a_helper_asks_again_about_one_wait(self):
        mid = self.open('--damage', 'low')[0]
        path = self.agent('helper', [(1, 0.1, 'Read', {'file_path': '/x'})])
        self.says(*[(f'm{n}', 163_000, f'cloud-tests result {RUN}', None) for n in range(3)], path=path)
        [line] = self.news()
        self.assertIn(f'asked 3 times about {RUN}', line)
        self.assertIn(mid, line)

    def test_c3_fifteen_test_files_in_one_process(self):
        self.open('--damage', 'low')
        self.running(101, BATCH, age=60)
        self.assertIn('15 test files in one process: split them in parallel', self.review())

    def test_c4_standing_watchers(self):
        tick = os.sysconf('SC_CLK_TCK')
        for number in range(9):
            pid = 500 + number
            self.add_proc(pid, 1, ['python3', '/opt/supervisor-lock', 'wait', '--owner', f'local_{number}'], age=900)
            stat = os.path.join(self.proc, str(pid), 'stat')
            with open(stat) as fh:
                fields = fh.read().split()
            fields[13] = str(350 * tick)                    # its CPU time
            self.write(stat, ' '.join(fields) + '\n')
        [line] = self.news()
        self.assertIn('9 standing watchers use 3.5 cores', line)
        self.assertIn('mission of support', line)
        self.assertEqual(self.holding(), [])

    def test_c5_a_third_round_of_refutation(self):
        self.open('--damage', 'low')
        self.says(*[(f'm{n}', 1000, None, 'Try to break it.\nReview: the parser') for n in range(2)])
        [line] = self.news()
        self.assertIn('«the parser»: 2 of 1 rounds', line)
        self.assertEqual(self.holding(), [line])            # twice what is allowed: it asks for an exit

    def test_c6_a_long_complete_suite_and_a_service_are_left_alone(self):
        mid = self.open('--damage', 'high')[0]
        wait = self.cloud()
        path = os.path.join(self.env['CLOUD_TESTS_STATE'], f'{self.key}.json')
        with open(path) as fh:
            text = fh.read()
        self.write(path, text.replace(str(29 * 60), str(60 * 60)))      # it usually takes an hour
        self.running(101, wait, age=50 * 60)
        self.running(102, 'npm run dev', age=100 * 60)
        self.assertNotIn(f'BUDGET {mid}', self.session())
        self.assertEqual(self.holding(), [])

    def test_c6_what_is_not_cut(self):
        mid = self.open('--damage', 'high')[0]
        self.assertIn('check full', self.mission('budget', mid))
        self.running(101, self.cloud(), age=35 * 60)        # a normal cloud suite, well inside its usual length
        self.assertNotIn(f'BUDGET {mid}', self.session())
        for cut in (('--drops', 'a page', '--check', 'touched'), ('--drops', 'the backup before the migration')):
            self.assertIn('damage `high`', self.mission('budget', mid, '--decide', 'cut', *ASKED, '--minutes', '10', *cut,
                                                        session='cli-sup', code=3))

    def test_the_watcher_of_the_root_prints_them(self):
        self.open('--damage', 'low')
        self.says(*[(f'm{n}', 1000, None, 'Try to break it.\nReview: the parser') for n in range(2)])
        self.assertTrue([line for line in self.watch() if line.startswith('BUDGET')])


if __name__ == '__main__':
    unittest.main()
