"""What a watcher at rest reads: one listing of the app's folders per pass, and no record read again.

The app keeps one record per session and account folder, tens of thousands in all. The watcher runs for hours, so what
it reads again in every pass is what it costs. Counts, never seconds."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.toolkit.paths import REPO_ROOT

LIB = REPO_ROOT / 'global/scripts/lib'
ACCOUNTS = ('one', 'two', 'three')

# runs N passes of the readers the watcher uses, over a state nobody touches, and says what was read
DRIVER = '''
import builtins, collections, json, os, sys
sys.path.insert(0, sys.argv[1])
from supervisor import askdue, census, late_answers
app, passes, questions, folder = sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), sys.argv[5]
seen = collections.Counter()
real_scandir, real_open = os.scandir, builtins.open

def scandir(path='.'):
    if str(path).startswith(app + os.sep) and str(path).endswith(os.sep + 'org'):
        seen['listings'] += 1
    return real_scandir(path)

def opened(path, *args, **kw):
    if str(path).startswith(app + os.sep):
        seen['opens'] += 1
    return real_open(path, *args, **kw)

os.scandir, builtins.open = scandir, opened
owner = {'checkout': os.path.dirname(app), 'mailbox': None}
for _ in range(passes):
    census.begin_pass()
    list(census.read_json_files(census.app_glob(), live_only=True))
    list(census.read_json_files(census.app_glob(), live_only=True))
    for n in range(questions):
        item = {'id': f'Q{n}', 'asked_to': 'local_asked' if n % 2 else '0f0f0f0f-0000-0000-0000-000000000000',
                'question': 'x'}
        late_answers.look(item, 0.0, folder)
    askdue.archived_box(owner)
    census.end_pass()
seen['lookups_by_content'] = int('resume_cost' in sys.modules)   # reads every record to find one
print(json.dumps(seen))
'''


class AtRestTest(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='watcher-rest-'))
        self.addCleanup(lambda: __import__('shutil').rmtree(self.tmp, ignore_errors=True))
        self.app = os.path.join(self.tmp, 'app')
        for account in ACCOUNTS:
            folder = Path(self.app, account, 'org')
            folder.mkdir(parents=True)
            self.record(folder, 'local_asked', False, 'work')
            self.record(folder, 'local_old', True, 'old work')
            self.record(folder, 'local_plain', True, 'more old work')

    def record(self, folder, sid, archived, title):
        (folder / f'{sid}.json').write_text(json.dumps(
            {'sessionId': sid, 'cliSessionId': f'cli-{sid}', 'cwd': self.tmp, 'isArchived': archived, 'title': title,
             'rest': 'x' * 5000}))

    def read(self, passes, questions=4):
        env = dict(os.environ, HOME=os.path.join(self.tmp, 'home'), PYTHONDONTWRITEBYTECODE='1',
                   SUPERVISOR_LOCK_HOME=os.path.join(self.tmp, 'lock'),
                   SUPERVISOR_SESSIONS_DIR=os.path.join(self.tmp, 'cli'),
                   SUPERVISOR_PROJECTS_DIR=os.path.join(self.tmp, 'projects'),
                   SUPERVISOR_APP_SESSIONS_GLOB=os.path.join(self.app, '*', '*', 'local_*.json'))
        done = subprocess.run([sys.executable, '-c', DRIVER, str(LIB), self.app, str(passes), str(questions), self.tmp],
                              capture_output=True, text=True, timeout=120, env=env)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_passes_over_an_unchanged_state_read_no_record_again(self):
        two, six = self.read(2), self.read(6)
        self.assertEqual(six['opens'], two['opens'])
        self.assertEqual(six.get('lookups_by_content', 0), 0)

    def test_each_pass_lists_each_account_folder_once_whatever_asks(self):
        for questions in (1, 8):
            two, six = self.read(2, questions), self.read(6, questions)
            self.assertEqual(six['listings'] - two['listings'], 4 * len(ACCOUNTS), f'{questions} questions')

    def test_the_search_for_a_questions_session_opens_no_whole_record_of_another_title(self):
        # live reading: the head of the three records and the open one parsed; the search: the head of the two archived
        self.assertEqual(self.read(1, 0)['opens'], (3 + 1 + 2) * len(ACCOUNTS))


if __name__ == '__main__':
    unittest.main()
